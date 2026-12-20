#!/usr/bin/env python3
"""Create a virtual tesla UFS: lu_a/lu_b (preloader boot LUNs) and lu_user with
the real partition table, filled from the factory firmware.

    make_disk.py <firmware-folder> <output-folder>
"""
import glob, os, struct, subprocess, sys, uuid, zlib
fw, out = sys.argv[1:3]
BS, G = 4096, 1 << 30
os.makedirs(out, exist_ok=True)
p = lambda n: os.path.join(fw, n)

for lu in "ab":
    with open(f"{out}/lu_{lu}.img", "wb") as f:
        f.write(open(p("preloader.img"), "rb").read()); f.truncate(4 << 20)

# --- partition table: names and offsets from PGPT; the bootloader normally
# fills in userdata/flashinfo, so do that here.
d = open(p("PGPT"), "rb").read(); h = d.index(b"EFI PART")
n, sz = struct.unpack("<II", d[h + 80:h + 88])
size = 24 * G; last = size // BS - 6
parts, raw = {}, []
for k in range(n):
    e = bytearray(d[2 * BS + k * sz:2 * BS + (k + 1) * sz])
    if len(e) < sz or e[:16] == bytes(16):
        raw.append(bytes(sz)); continue
    name = e[56:128].decode("utf-16le").rstrip("\0"); a, b = struct.unpack("<QQ", e[32:48])
    if name == "userdata": a, b = parts["super"][1] + 1, last - 4097
    if name == "flashinfo": a, b = last - 4096, last
    e[32:48] = struct.pack("<QQ", a, b); parts[name] = (a, b); raw.append(bytes(e))
ent = b"".join(raw)
def hdr(cur, bak, lba):
    x = struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, 0, 0, cur, bak, 6, last,
                    uuid.UUID(int=1).bytes_le, lba, n, sz, zlib.crc32(ent))
    return x[:16] + struct.pack("<I", zlib.crc32(x)) + x[20:]
end = size // BS - 1
f = open(f"{out}/lu_user.img", "wb"); f.truncate(size)
mbr = bytearray(BS); mbr[446:462] = struct.pack("<B3sB3sII", 0, b"\0\2\0", 0xEE, b"\xff\xff\xff", 1, min(end, 0xFFFFFFFF)); mbr[510:512] = b"\x55\xaa"
f.write(mbr); f.seek(BS); f.write(hdr(1, end, 2)); f.seek(2 * BS); f.write(ent)
f.seek((end - 4) * BS); f.write(ent); f.seek(end * BS); f.write(hdr(end, 1, end - 4))

def put(part, path):
    a, b = parts[part]; data = open(path, "rb").read()
    assert len(data) <= (b - a + 1) * BS, part
    f.seek(a * BS); f.write(data)
for name in ("boot", "vendor_boot", "dtbo", "vbmeta", "vbmeta_system", "logo", "lk", "tee"):
    put(name + "_a", p(name + ".img")); put(name + "_b", p(name + ".img"))

base = parts["super"][0] * BS
for c in sorted(glob.glob(os.path.join(glob.escape(fw), "super.img_sparsechunk.*")), key=lambda s: int(s.rsplit(".", 1)[1])):
    s = open(c, "rb"); _, _, _, fhs, chs, bs, _, tc, _ = struct.unpack("<IHHHHIIII", s.read(28)); s.seek(fhs); pos = 0
    for _ in range(tc):
        t, _, cnt, ts = struct.unpack("<HHII", s.read(chs)[:12]); o = s.tell()
        if t == 0xCAC1:
            f.seek(base + pos); left = cnt * bs
            while left: b = s.read(min(left, 32 << 20)); f.write(b); left -= len(b)
        elif t == 0xCAC2:
            v = s.read(4)
            if v != bytes(4): f.seek(base + pos); f.write(v * (cnt * bs // 4))
        pos += cnt * bs; s.seek(o + ts - chs)
f.close()

def mkfs(part, *cmd):
    a, b = parts[part]; t = f"{out}/fs.tmp"
    with open(t, "wb") as x: x.truncate((b - a + 1) * BS)
    subprocess.run([*cmd, t], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["dd", f"if={t}", f"of={out}/lu_user.img", f"bs={BS}", f"seek={a}", "conv=notrunc,sparse", "status=none"], check=True)
    os.remove(t)
for x in ("metadata", "persist", "tzapp_a", "nvdata", "nvcfg", "protect1", "protect2", "prodpersist"):
    mkfs(x, "mkfs.ext4", "-q", "-b", "4096")
mkfs("userdata", "mkfs.f2fs", "-q", "-O", "encrypt,extra_attr,quota,project_quota,verity")
print({k: v for k, v in parts.items() if k in ("misc", "boot_a", "super", "userdata")})
