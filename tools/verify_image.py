#!/usr/bin/env python3
"""Check a built PBRP vendor_boot image against the stock one before flashing.

    python tools/verify_image.py <built vendor_boot.img> [stock vendor_boot.img]
    python tools/verify_image.py --save-stock <stock vendor_boot.img>

Without a stock image it uses the checksums in tools/stock_vendor_boot.json,
which --save-stock writes. Run that after moving to a newer firmware.

vendor_boot also boots Android, so everything the normal boot path reads must
be identical to stock. Exits non-zero if anything is wrong.
"""
import hashlib, json, os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_firmware import cpio, parse_vendor_boot, unpack_ramdisk

TOUCH = ["sensors_class", "mmi_relay", "touchscreen_mmi", "goodix_brl_mmi", "aw86715", "soc_temp_lvts"]
PART = 67108864
STOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stock_vendor_boot.json")
DEP = "lib/modules/modules.dep"
bad = []


def check(ok, msg):
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        bad.append(msg)


def needed(b):
    if b[:4] != b"\x7fELF" or b[4] != 2:
        return []
    off, = struct.unpack("<Q", b[32:40]); n, = struct.unpack("<H", b[56:58])
    seg = [struct.unpack("<IIQQQQQQ", b[off + 56 * i:off + 56 * i + 56]) for i in range(n)]
    dyn = [s for s in seg if s[0] == 2]
    if not dyn:
        return []
    e = [struct.unpack("<QQ", b[o:o + 16]) for o in range(dyn[0][2], dyn[0][2] + dyn[0][5], 16)]
    strtab = next(v for t, v in e if t == 5)
    base = next(s[2] + strtab - s[3] for s in seg if s[0] == 1 and s[3] <= strtab < s[3] + s[5])
    return [b[base + v:b.index(b"\0", base + v)].decode() for t, v in e if t == 1]


def load(path):
    hdr, frags, dtb = parse_vendor_boot(path)
    files = {}
    for _, _, data in frags:
        files.update(cpio(unpack_ramdisk(data)))
    return hdr, frags, dtb, files


sha = lambda b: hashlib.sha256(b).hexdigest()


def content_size(path):
    """Size of the image without padding, from its AVB footer."""
    with open(path, "rb") as f:
        f.seek(-64, 2); foot = f.read(64)
    return struct.unpack(">Q", foot[12:20])[0] if foot[:4] == b"AVBf" else 0


def stock_facts(path):
    hdr, frags, dtb, files = load(path)
    return dict(header=hdr, dtb=sha(dtb), sections=[[t, n] for t, n, _ in frags],
                ramdisk_size=sum(len(d) for _, _, d in frags), content_size=content_size(path),
                modules_dep=files[DEP][1].decode().splitlines(),
                files={k: [m, sha(d)] for k, (m, d) in sorted(files.items())
                       if k.startswith(("first_stage_ramdisk/", "lib/modules/")) and m & 0o170000 == 0o100000})


def main(built, stock=None):
    bh, bf, bd, B = load(built)
    S = stock_facts(stock) if stock else json.load(open(STOCK))
    sh, A = S["header"], S["files"]
    size = os.path.getsize(built)
    print("header")
    check(size <= PART, f"image fits the partition ({size} <= {PART})")
    for k in ("version", "page", "kernel", "ramdisk", "tags", "dtb", "bootconfig"):
        check(bh[k] == sh[k], f"{k} = {bh[k]:#x}")
    check(bh["cmdline"].startswith(sh["cmdline"]), f"cmdline: {bh['cmdline']}")
    check(sha(bd) == S["dtb"], "dtb identical to stock")
    check([[t, n] for t, n, _ in bf] == S["sections"], f"ramdisk table {[(t, n) for t, n, _ in bf]} matches stock")

    bs, ss = sum(len(f[2]) for f in bf), S["ramdisk_size"]
    # The bootloader needs one free block at a fixed address for the ramdisk. A
    # 47.6 MB one did not start on the phone (it died before the logo).
    check(bs <= ss, f"ramdisk not larger than stock ({bs} <= {ss})")
    # The bootloader refuses to flash content shorter than the vbmeta entry.
    content = content_size(built), S["content_size"]
    check(content[0] >= content[1] > 0, f"content at least as long as stock ({content[0]} >= {content[1]})")

    print("normal boot path")
    P = {}  # only platform sections are guaranteed to be loaded for a normal boot
    for t, _, data in bf:
        if t == 1:
            P.update(cpio(unpack_ramdisk(data)))
    for p in ("first_stage_ramdisk/", "lib/modules/"):
        a = {k: v[1] for k, v in A.items() if k.startswith(p)}
        b = {k: sha(v[1]) for k, v in P.items() if k.startswith(p) and v[0] & 0o170000 == 0o100000}
        diff = [k for k in a if b.get(k) != a[k] and k != DEP]
        check(not diff, f"{len(a)} stock files under {p} unchanged {diff[:5] or ''}")
        extra = [k for k in b if k not in a and not (p == "lib/modules/" and k[12:-3] in TOUCH)]
        check(not extra, f"nothing unexpected added under {p} {extra[:5] or ''}")
    check(set(S["modules_dep"]) <= set(P.get(DEP, (0, b""))[1].decode().splitlines()), "stock modules.dep lines kept")
    for k, (m, _) in A.items():
        if k.startswith("first_stage_ramdisk/system/bin/") and not B.get(k, (0,))[0] & 0o111:
            check(False, f"{k} is executable")

    print("recovery")
    for k in ["system/bin/recovery", "system/bin/init", "system/bin/linker64", "system/bin/adbd", "system/bin/fastbootd",
              "system/bin/keystore2", "system/bin/hwservicemanager", "system/bin/servicemanager", "system/bin/modprobe",
              "system/bin/android.hardware.boot@1.2-service", "system/etc/recovery.fstab", "system/etc/twrp.flags",
              "init.recovery.mt6879.rc", "init.recovery.usb.rc", "init.recovery.tesla.touch.rc",
              "init.recovery.tesla.crypto.rc", "vendor/bin/mcDriverDaemon",
              "vendor/firmware/goodix_firmware.bin"] + [f"lib/modules/{m}.ko" for m in TOUCH]:
        check(k in B, k)
    for k, (m, _) in B.items():
        if re.match(r"(system|vendor)/bin/", k) and m & 0o170000 == 0o100000 and not m & 0o111:
            check(False, f"{k} is not executable")
    # These were missing once; /data stayed locked and vibration was dead.
    has = lambda k, t: t in B.get(k, (0, b""))[1]
    check(has("system/etc/vintf/manifest.xml", b"IServiceManager"), "service list lets keystore2 start")
    check(has("init.recovery.tesla.crypto.rc", b"\n    install_keyring\n"), "fscrypt keyring is created")
    check(has("init.recovery.tesla.crypto.rc", b"--P0 /data/vendor/mcRegistry/TbStorage "), "Gatekeeper storage is stock's folder (PIN check)")
    check(has("system/lib64/libminuitwrp.so", b"leds/vibrator/aw_activate"), "vibrator uses the aw86715 control names")
    impl = [k for k in B if re.search(r"hw/android\.hardware\.boot@1\.0-impl", k)]
    check(impl == ["system/lib64/hw/android.hardware.boot@1.0-impl-1.2-mtkimpl.so"], f"only the MediaTek boot HAL: {impl}")
    libs = {os.path.basename(k) for k in B if "/lib64/" in k and not k.startswith("first_stage")}
    for k, (m, d) in B.items():
        if m & 0o170000 == 0o100000 and not k.startswith(("first_stage", "lib/modules")):
            miss = [n for n in needed(d) if n not in libs]
            # Only binaries this port depends on are fatal; report the rest.
            if miss and (k.startswith("vendor/") or "keystore2" in k or "boot@" in k or k.endswith(("/recovery", "plpath_utils"))):
                check(False, f"{k} needs {miss}")
            elif miss:
                print(f"  note  {k} needs {miss}")
    f = B.get("system/etc/twrp.flags", (0, b""))[1] + B.get("system/etc/recovery.fstab", (0, b""))[1]
    live = b"\n".join(l for l in f.splitlines() if not l.startswith(b"#"))
    check(not re.search(rb"/dev/block/sd[a-z]", live), "no raw /dev/block/sdX in the partition list")
    print("\nFAILED: %d problem(s)" % len(bad) if bad else "\nAll checks passed")
    return bool(bad)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--save-stock"]:
        with open(STOCK, "w", newline="\n") as f:
            json.dump(stock_facts(sys.argv[2]), f, indent=1)
            f.write("\n")
    else:
        sys.exit(main(*sys.argv[1:3]))
