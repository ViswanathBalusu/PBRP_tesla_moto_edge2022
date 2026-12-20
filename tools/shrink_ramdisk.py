#!/usr/bin/env python3
"""Recompress the ramdisk of a v4 vendor_boot image with zstd.

    shrink_ramdisk.py <in.img> <out.img> <avbtool.py>

The build system only offers lz4 or gzip here; the tesla kernel also has
CONFIG_RD_ZSTD. Everything else in the image is kept byte for byte, apart from
the sizes and the AVB footer.
"""
import os, struct, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_firmware import parse_vendor_boot, unpack_ramdisk

PART = 67108864
# The bootloader refuses to flash ("Preflash validation failed") when the image
# content is shorter than the vendor_boot entry in the phone's vbmeta.
MIN_CONTENT = 26742784
src, dst, avb = sys.argv[1:4]
_, frags, dtb = parse_vendor_boot(src)
assert len(frags) == 1 and frags[0][0] == 1, "expected one platform ramdisk"
raw = unpack_ramdisk(frags[0][2])
with tempfile.TemporaryDirectory() as t:
    open(f"{t}/rd", "wb").write(raw)
    # level 19 keeps the window at 8 MiB, which the kernel can always handle
    subprocess.run(["zstd", "-q", "-19", "-T0", f"{t}/rd", "-o", f"{t}/rd.zst"], check=True)
    rd = open(f"{t}/rd.zst", "rb").read()
d = open(src, "rb").read()
hsize, = struct.unpack("<I", d[2096:2100]); old, = struct.unpack("<I", d[24:28])
up = lambda n: (n + 4095) & ~4095
pad = lambda b: b + bytes(-len(b) % 4096)
table = bytearray(d[up(hsize) + up(old) + up(len(dtb)):][:struct.unpack("<I", d[2112:2116])[0]])
table[0:4] = struct.pack("<I", len(rd))
hdr = bytearray(d[:up(hsize)]); hdr[24:28] = struct.pack("<I", len(rd))
body = bytes(hdr) + pad(rd) + pad(dtb) + pad(bytes(table))
open(dst, "wb").write(body.ljust(MIN_CONTENT, b"\0"))
subprocess.run([sys.executable, avb, "add_hash_footer", "--image", dst, "--partition_size", str(PART),
                "--partition_name", "vendor_boot", "--algorithm", "NONE"], check=True)
assert unpack_ramdisk(parse_vendor_boot(dst)[1][0][2]) == raw, "round trip failed"
print(f"ramdisk {old} -> {len(rd)} bytes")
