#!/usr/bin/env python3
"""Boot a vendor_boot image together with the stock boot.img kernel in QEMU.

    run.py <boot.img> <vendor_boot.img> <disk-dir> <virtio-modules-dir> <work-dir> [--normal] [--digest "..."]

The image under test is used unmodified: like the real bootloader, the vendor
ramdisk is followed by the generic ramdisk from boot.img. A third, test-only
archive replaces the MediaTek module list (that hardware does not exist here)
with virtio drivers and opens a serial shell and adb over TCP.
"""
import argparse, os, struct, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from extract_firmware import cpio, parse_vendor_boot, unpack_ramdisk

MODS = ["virtio_dma_buf", "virtio_pci", "virtio-gpu", "virtio_input", "failover", "net_failover", "virtio_net"]


def newc(files):
    out = bytearray()
    for i, (name, mode, data) in enumerate(files + [("TRAILER!!!", 0, b"")]):
        nm = name.encode() + b"\0"
        out += b"070701" + b"".join(b"%08X" % v for v in (300000 + i, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nm), 0)) + nm
        out += b"\0" * (-len(out) % 4) + data
        out += b"\0" * (-len(out) % 4)
    return bytes(out)


def one_plane(so):
    """PBRP drives the screen as two half-width planes unless the display driver
    reports otherwise; virtio-gpu has only one. Change that default (the only
    32-bit 2 in libminuitwrp's .data) in the test copy of the library."""
    shoff, = struct.unpack("<Q", so[40:48]); n, sx = struct.unpack("<HH", so[60:64])
    sec = [struct.unpack("<IIQQQQIIQQ", so[shoff + i * 64:shoff + i * 64 + 64]) for i in range(n)]
    names = so[sec[sx][4]:]
    off, size = next((s[4], s[5]) for s in sec if names[s[0]:].startswith(b".data\0"))
    hit = [o for o in range(off, off + size - 3, 4) if so[o:o + 4] == b"\2\0\0\0"]
    assert len(hit) == 1, f"cannot identify the plane count: {hit}"
    return so[:hit[0]] + b"\1" + so[hit[0] + 1:]


def main():
    ap = argparse.ArgumentParser()
    for a in ("boot", "vendor_boot", "disk", "mods", "work"):
        ap.add_argument(a)
    ap.add_argument("--normal", action="store_true", help="boot Android instead of recovery")
    ap.add_argument("--digest", default="", help="extra androidboot.vbmeta.* arguments")
    ap.add_argument("--reboot", action="store_true", help="let the machine restart instead of exiting")
    ap.add_argument("--port", type=int, default=5555, help="host port for adb")
    ap.add_argument("--qemu-root", default="/root/emu/noble")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    b = open(a.boot, "rb").read()
    ks, rs = struct.unpack("<II", b[8:16]); up = lambda n: (n + 4095) & ~4095
    kernel, generic = b[4096:4096 + ks], b[4096 + up(ks):4096 + up(ks) + rs]
    hdr, frags, _ = parse_vendor_boot(a.vendor_boot)
    stock = {}
    for f in frags:
        stock.update(cpio(unpack_ramdisk(f[2])))
    R = lambda n: open(os.path.join(a.mods, n + ".ko"), "rb").read()
    lst = "".join(m + ".ko\n" for m in MODS).encode()
    dep = stock["lib/modules/modules.dep"][1].decode()
    dep += "".join(f"/lib/modules/{m}.ko:\n" for m in MODS)
    emu_rc = b"""
on init
    setprop sys.usb.controller dummy_udc.0
    setprop service.adb.tcp.port 5555
on boot
    exec u:r:recovery:s0 root root -- /system/bin/ifconfig eth0 10.0.2.15 netmask 255.255.255.0 up
service emu_sh /system/bin/sh
    console
    user root
    seclabel u:r:recovery:s0
"""
    F = 0o100644
    ko = {m: R(m) for m in MODS}
    if "system/lib64/libminuitwrp.so" in stock:
        # This driver labels every buffer B8G8R8X8 (2) whatever was requested;
        # PBRP requests XBGR8888, i.e. R8G8B8X8 (134). Without this, red and
        # blue are swapped in screenshots.
        old, new = struct.pack("<II", 0x5280004A, 0x5280002B), struct.pack("<II", 0x528010CA, 0x5280002B)
        assert ko["virtio-gpu"].count(old) == 1, "unexpected virtio-gpu.ko"
        ko["virtio-gpu"] = ko["virtio-gpu"].replace(old, new)
    over = [(f"lib/modules/{m}.ko", F, ko[m]) for m in MODS]
    over += [("lib/modules/modules.load", F, lst), ("lib/modules/modules.load.recovery", F, lst),
             ("lib/modules/modules.dep", F, dep.encode())]
    ui = "system/lib64/libminuitwrp.so"
    if ui in stock and not a.normal:
        over.append((ui, F, one_plane(stock[ui][1])))
    if not a.normal:
        over.append(("system/etc/init/emu.rc", F, emu_rc))
    open(f"{a.work}/kernel.gz", "wb").write(kernel)
    subprocess.run(f"gzip -dc {a.work}/kernel.gz > {a.work}/Image", shell=True, check=True)
    import lz4.block
    over = newc(over); L = b"\x02\x21\x4c\x18"
    for i in range(0, len(over), 8 << 20):
        c = lz4.block.compress(over[i:i + (8 << 20)], store_size=False); L += struct.pack("<I", len(c)) + c
    open(f"{a.work}/initrd", "wb").write(b"".join(f[2] for f in frags) + generic + L)
    cmd = (hdr["cmdline"].replace("loglevel=4", "loglevel=7") + " console=ttyAMA0 androidboot.console=ttyAMA0 "
           "androidboot.hardware=mt6879 androidboot.slot_suffix=_a androidboot.boot_devices=4010000000.pcie "
           "androidboot.serialno=EMU0001 androidboot.verifiedbootstate=orange androidboot.vbmeta.device_state=unlocked "
           "androidboot.selinux=permissive printk.devkmsg=on firmware_class.path=/vendor/firmware " + a.digest)
    if a.normal:
        cmd += " androidboot.force_normal_boot=1"
    t = os.path.basename(os.path.abspath(a.work)); W, D = f"/run-{t}/w", f"/run-{t}/d"
    q = ["chroot", a.qemu_root, "qemu-system-aarch64", "-M", "virt", "-cpu", "max,pauth-impdef=on", "-smp", "6", "-m", "6144",
         "-accel", "tcg,thread=multi", "-kernel", f"{W}/Image", "-initrd", f"{W}/initrd", "-append", cmd, "-display", "none",
         "-device", "virtio-gpu-pci,xres=1080,yres=2400", "-device", "qemu-xhci,id=x,p2=8,p3=8",
         "-device", "usb-bot,id=ufs,bus=x.0,port=1"]
    for i, n in enumerate(("lu_a", "lu_b", "lu_user")):
        q += ["-drive", f"if=none,id=d{i},file={D}/{n}.img,format=raw,snapshot=on,cache=unsafe",
              "-device", f"scsi-hd,bus=ufs.0,scsi-id=0,lun={i},drive=d{i},logical_block_size=4096,physical_block_size=4096"]
    q += ["-device", "virtio-multitouch-pci", "-device", "virtio-keyboard-pci",
          "-netdev", f"user,id=n,hostfwd=tcp:127.0.0.1:{a.port}-10.0.2.15:5555", "-device", "virtio-net-pci,netdev=n,romfile=",
          "-monitor", f"unix:{W}/mon,server,nowait", "-qmp", f"unix:{W}/qmp,server,nowait", "-serial", f"unix:{W}/ser,server,nowait,logfile={W}/serial.log"]
    if not a.reboot:
        q.append("-no-reboot")
    for src, dst in ((a.work, W[1:]), (a.disk, D[1:])):
        t = f"{a.qemu_root}/{dst}"; os.makedirs(t, exist_ok=True)
        subprocess.run(["umount", t], stderr=subprocess.DEVNULL); subprocess.run(["mount", "--bind", os.path.abspath(src), t], check=True)
    subprocess.run(["mount", "-t", "tmpfs", "tmpfs", f"{a.qemu_root}/dev/shm"], stderr=subprocess.DEVNULL)
    os.execvp(q[0], q)


if __name__ == "__main__":
    main()
