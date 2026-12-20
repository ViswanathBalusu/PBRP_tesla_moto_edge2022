#!/usr/bin/env python3
"""Regenerate every stock-derived file in this tree from an unpacked tesla
factory firmware folder (the one containing boot.img, vendor_boot.img and
super.img_sparsechunk.*).

    pip install lz4
    python tools/extract_firmware.py <firmware-folder> [--work DIR] [--7z PATH]

7-Zip is used to read the ext4 vendor image.
"""
import argparse, bisect, glob, os, shutil, struct, subprocess, sys, tempfile

import lz4.block

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REC = os.path.join(ROOT, "recovery", "root")
KO_TOUCH = ["sensors_class.ko", "mmi_relay.ko", "touchscreen_mmi.ko", "goodix_brl_mmi.ko"]
KO_HAPTIC = ["aw86715.ko"]
KO_THERMAL = ["soc_temp_lvts.ko"]  # CPU temperature


def lz4_legacy(d):
    assert d[:4] == b"\x02\x21\x4c\x18", "vendor ramdisk is not legacy lz4"
    p, out = 4, []
    while p + 4 <= len(d):
        n, = struct.unpack("<I", d[p:p + 4]); p += 4
        if n == 0x184C2102:
            continue
        if n == 0 or n > len(d) - p:
            break
        out.append(lz4.block.decompress(d[p:p + n], uncompressed_size=8 << 20)); p += n
    return b"".join(out)


def unpack_ramdisk(d):
    if d[:4] == b"\x28\xb5\x2f\xfd":
        return subprocess.run(["zstd", "-dcq"], input=d, stdout=subprocess.PIPE, check=True).stdout
    return lz4_legacy(d)


def cpio(d):
    p, files = 0, {}
    while p + 110 <= len(d):
        if d[p:p + 6] != b"070701":
            p += 4
            continue
        h = [int(d[p + 6 + 8 * i:p + 14 + 8 * i], 16) for i in range(13)]
        name = d[p + 110:p + 110 + h[11] - 1].decode()
        q = (p + 110 + h[11] + 3) & ~3
        if name != "TRAILER!!!":
            files[name] = (h[1], d[q:q + h[6]])
        p = (q + h[6] + 3) & ~3
    return files


def parse_vendor_boot(path):
    """Return (header dict, first ramdisk, dtb) of a v4 vendor_boot image."""
    d = open(path, "rb").read()
    assert d[:8] == b"VNDRBOOT", "not a vendor_boot image"
    ver, page, kaddr, raddr, rsize = struct.unpack("<5I", d[8:28])
    assert ver == 4, f"unexpected vendor_boot header v{ver}"
    cmdline = d[28:2076].rstrip(b"\0").decode()
    tags, = struct.unpack("<I", d[2076:2080])
    hsize, dsize, daddr = struct.unpack("<IIQ", d[2096:2112])
    tsize, tnum, tent, bcsize = struct.unpack("<4I", d[2112:2128])
    up = lambda n: (n + page - 1) // page * page
    ro = up(hsize); do = ro + up(rsize); to = do + up(dsize)
    frags = []
    for i in range(tnum):
        e = d[to + i * tent:to + (i + 1) * tent]
        s, o, t = struct.unpack("<3I", e[:12])
        frags.append((t, e[12:44].rstrip(b"\0").decode(), d[ro + o:ro + o + s]))
    hdr = dict(version=ver, page=page, kernel=kaddr, ramdisk=raddr, tags=tags, dtb=daddr,
               cmdline=cmdline, bootconfig=bcsize)
    return hdr, frags, d[do:do + dsize]


def dump_super(src, name, dst):
    """Copy one logical partition out of the split sparse super image."""
    files = sorted(glob.glob(os.path.join(glob.escape(src), "super.img_sparsechunk.*")),
                   key=lambda s: int(s.rsplit(".", 1)[1]))
    assert files, "no super.img_sparsechunk.* in firmware folder"
    fh, ext = [open(f, "rb") for f in files], []
    for i, f in enumerate(fh):
        magic, _, _, fhs, chs, bs, _, tc, _ = struct.unpack("<IHHHHIIII", f.read(28))
        assert magic == 0xED26FF3A
        f.seek(fhs); pos = 0
        for _ in range(tc):
            t, _, n, ts = struct.unpack("<HHII", f.read(chs)[:12]); o = f.tell()
            if t == 0xCAC1:
                ext.append((pos, n * bs, i, o, None))
            elif t == 0xCAC2:
                ext.append((pos, n * bs, i, None, f.read(4)))
            pos += n * bs; f.seek(o + ts - chs)
    ext.sort(key=lambda e: e[:3]); st = [e[0] for e in ext]

    def rd(o, n):
        buf = bytearray(n); k = max(bisect.bisect_right(st, o) - 1, 0)
        while k < len(ext) and ext[k][0] < o + n:
            s, L, i, fo, fill = ext[k]; a, b = max(s, o), min(s + L, o + n)
            if a < b:
                if fo is not None:
                    fh[i].seek(fo + a - s); buf[a - o:b - o] = fh[i].read(b - a)
                elif fill != b"\0\0\0\0":
                    buf[a - o:b - o] = fill * ((b - a) // 4)
            k += 1
        return bytes(buf)

    h = rd(4096 * 3, 65536); hs, = struct.unpack("<I", h[8:12])
    T = [struct.unpack("<III", h[80 + 12 * i:92 + 12 * i]) for i in range(2)]
    tab = lambda i: [h[hs + T[i][0] + k * T[i][2]:][:T[i][2]] for k in range(T[i][1])]
    E = [struct.unpack("<QIQI", e[:24]) for e in tab(1)]
    for p in tab(0):
        if p[:36].rstrip(b"\0").decode() == name:
            fe, ne = struct.unpack("<II", p[40:48])
            with open(dst, "wb") as w:
                for ns, _, td, _ in E[fe:fe + ne]:
                    o, left = td * 512, ns * 512
                    while left:
                        c = min(left, 64 << 20); w.write(rd(o, c)); o += c; left -= c
            return
    sys.exit(f"{name} not found in super")


def put(rel, data):
    path = os.path.join(REC, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("firmware"); ap.add_argument("--work")
    ap.add_argument("--7z", dest="sz", default=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe")
    a = ap.parse_args()
    work = a.work or tempfile.mkdtemp(prefix="tesla_fw_")
    os.makedirs(work, exist_ok=True)

    hdr, frags, dtb = parse_vendor_boot(os.path.join(a.firmware, "vendor_boot.img"))
    print("vendor_boot:", {k: hex(v) if isinstance(v, int) else v for k, v in hdr.items()}, "dtb", len(dtb))
    os.makedirs(os.path.join(ROOT, "prebuilt"), exist_ok=True)
    open(os.path.join(ROOT, "prebuilt", "dtb.img"), "wb").write(dtb)
    rd = cpio(b"".join(lz4_legacy(f[2]) for f in frags))

    # Start from a clean slate for folders that are 100% stock-derived.
    for d in ("lib/modules", "first_stage_ramdisk", "vendor/app", "vendor/bin", "vendor/lib64", "vendor/firmware"):
        shutil.rmtree(os.path.join(REC, *d.split("/")), ignore_errors=True)

    # 1. Everything the *normal* Android boot needs, byte for byte.
    n = 0
    for name, (mode, data) in rd.items():
        if mode & 0o170000 == 0o100000 and name.startswith(("first_stage_ramdisk/", "lib/modules/")):
            put(name, data); n += 1
    print(n, "first-stage files and kernel modules")

    # 2. MediaTek boot-control (slot switching) pieces from stock recovery.
    for f in ("system/lib64/hw/android.hardware.boot@1.0-impl-1.2-mtkimpl.so", "system/lib64/libmtk_bsg.so",
              "system/bin/mtk_plpath_utils"):
        put(f, rd[f][1])

    # 3. Touch, haptics and TEE pieces from vendor.
    img = os.path.join(work, "vendor_a.img"); out = os.path.join(work, "vendor")
    if not os.path.exists(img):
        print("dumping vendor_a from super ..."); dump_super(a.firmware, "vendor_a", img)
    subprocess.run([a.sz, "x", "-y", "-bso0", "-bsp0", f"-o{out}", img, "bin", "lib64", "lib/modules", "etc/vintf",
                    "etc/ueventd.rc", "firmware", "app/mcRegistry"], check=True)
    v = lambda p: open(os.path.join(out, *p.split("/")), "rb").read()
    vermagic = lambda b: b[b.index(b"vermagic="):].split(b"\0", 1)[0]
    want = vermagic(rd["lib/modules/mediatek-drm.ko"][1])
    for ko in KO_TOUCH + KO_HAPTIC + KO_THERMAL:
        b = v("lib/modules/" + ko)
        assert vermagic(b) == want, f"{ko}: kernel mismatch {vermagic(b)} != {want}"
        put("lib/modules/" + ko, b)
    L = "/lib/modules/"
    dep = rd["lib/modules/modules.dep"][1].decode().rstrip("\n") + "\n"
    assert L + "mtk_disp_notify.ko:" in dep, "modules.dep path style changed"
    notify = L + "mtk_disp_notify.ko"
    base = f"{L}mmi_relay.ko {L}sensors_class.ko {notify}"
    dep += (f"{L}sensors_class.ko:\n{L}mmi_relay.ko:\n{L}touchscreen_mmi.ko: {base}\n"
            f"{L}goodix_brl_mmi.ko: {L}touchscreen_mmi.ko {base}\n{L}aw86715.ko:\n{L}soc_temp_lvts.ko:\n")
    put("lib/modules/modules.dep", dep.encode())

    for f in ("bin/mcDriverDaemon", "bin/hw/android.hardware.security.keymint-service.trustonic",
              "bin/hw/android.hardware.gatekeeper@1.0-service", "lib64/libMcClient.so",
              "lib64/android.hardware.gatekeeper@1.0.so", "lib64/libcppbor_external.so",
              "lib64/hw/android.hardware.gatekeeper@1.0-impl.so", "lib64/hw/gatekeeper.trustonic.so",
              "lib64/hw/gatekeeper.default.so", "lib64/hw/libMcGatekeeper.so", "lib64/hw/libSoftGatekeeper.so",
              "lib64/hw/kmsetkey.trustonic.so", "etc/ueventd.rc", "etc/vintf/manifest.xml",
              "etc/vintf/manifest/android.hardware.security.keymint-service.trustonic.xml",
              "etc/vintf/manifest/android.hardware.security.secureclock-service.trustonic.xml",
              "etc/vintf/manifest/android.hardware.security.sharedsecret-service.trustonic.xml",
              "firmware/goodix_firmware.bin", "firmware/goodix_cfg_group.bin"):
        put("vendor/" + f, v(f))
    for f in glob.glob(os.path.join(out, "firmware", "haptic_ram*.bin")) + \
             glob.glob(os.path.join(out, "firmware", "aw86715_ram*.bin")):
        put("vendor/firmware/" + os.path.basename(f), open(f, "rb").read())
    reg = os.path.join(out, "app", "mcRegistry")
    for f in sorted(os.listdir(reg)):
        if f == "08080000000000000000000000000000.tlbin":  # 6 MB, not used by keymint or gatekeeper
            continue
        put("vendor/app/mcRegistry/" + f, open(os.path.join(reg, f), "rb").read())
    print("done; work dir:", work)


if __name__ == "__main__":
    main()
