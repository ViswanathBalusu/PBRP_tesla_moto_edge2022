# PBRP device tree for the Motorola Edge 2022 (tesla)

[![Build PBRP](https://github.com/ViswanathBalusu/PBRP_tesla_moto_edge2022/actions/workflows/build.yml/badge.svg)](https://github.com/ViswanathBalusu/PBRP_tesla_moto_edge2022/actions/workflows/build.yml)

Unofficial. Flash at your own risk.

| | |
|---|---|
| Models | XT2205-1 / -2 / -3 |
| SoC | MediaTek Dimensity 1050 (MT6879) |
| Based on firmware | V1STS35H.71-19-14 (Android 15, vendor Android 12) |
| Recovery location | `vendor_boot` (header v4). There is no `recovery` partition |
| Storage | UFS, A/B, virtual A/B with compression |
| Encryption | FBE v2 + metadata encryption, hardware-wrapped keys, Trustonic KeyMint |

`vendor_boot` also holds the kernel modules and first-stage files that start
Android. A bad image therefore stops Android from booting as well, until the
stock `vendor_boot.img` is flashed back.

## Status

PBRP starts on an XT2205-1. Display, touch, brightness, vibration, adb, storage
decryption and PIN unlock work there, and Android still starts with it
installed. The first start of the current image failed for an unknown reason; it
has not been seen since (see the test log). Zip install, backup and restore,
slot switching and fastbootd are tested in the emulator only.

- [docs/porting-notes.md](docs/porting-notes.md): every problem, its cause and the fix
- [docs/test-log.md](docs/test-log.md): every image and what was tested with it

## Daily builds

GitHub Actions builds the image every day from the latest PBRP `android-12.1`
sources. Open the newest green run under
[Actions](https://github.com/ViswanathBalusu/PBRP_tesla_moto_edge2022/actions/workflows/build.yml)
and download `PBRP-tesla-vendor_boot` (needs a GitHub login, kept for 30 days).
`sources.xml` in it lists the exact commits, `SHA256SUMS` the checksum.

Every build has passed `verify_image.py`, but **no daily build has been started
on a phone**. Only the images in the [test log](docs/test-log.md) have.

GitHub stops scheduled builds after 60 days without a commit; they can be turned
on again on the Actions page.

## Build

Needs Ubuntu 22.04 (a WSL2 distro works, WSL1 does not).

```bash
tools/build.sh setup     # packages, as root
tools/build.sh sync      # PBRP 12.1 sources
tools/build.sh build     # result: out/PBRP-tesla-vendor_boot.img
python3 tools/verify_image.py out/PBRP-tesla-vendor_boot.img
```

Do not flash an image that `verify_image.py` rejects.

## Moving to a newer firmware

Kernel modules must match the kernel in `boot.img`, so rebuild after every OTA:

```bash
pip install lz4
python tools/extract_firmware.py <unpacked firmware folder>
```

This refreshes the dtb, kernel modules, first-stage files, touch firmware and
TEE blobs. Files written by hand (`*.mk`, `init.recovery.*.rc`,
`recovery.fstab`, `twrp.flags`) are left alone.

Then set `MIN_CONTENT` in `tools/shrink_ramdisk.py` to the size of `vendor_boot`
in the new `vbmeta.img` (`avbtool.py info_image --image vbmeta.img`), and update
the checksums the image is compared with:

```bash
python tools/verify_image.py --save-stock <firmware>/vendor_boot.img
```

## Flash

The bootloader must be unlocked; unlocking wipes the phone. The firmware
version on the phone must be the one the image was built from.

```
adb reboot bootloader
fastboot getvar current-slot
fastboot flash vendor_boot_a out/PBRP-tesla-vendor_boot.img     (or _b, the current slot)
```

Then choose Recovery Mode in the bootloader menu. `fastboot boot` cannot be
used to try it first, because recovery is not in `boot`.

To undo, flash `vendor_boot.img` from the factory firmware to the same slot. If
the phone hangs, hold power + volume down to reach the bootloader.

Do not use PBRP's options that install or repack recovery. They write to the
boot partitions and do not apply the size rules this phone needs.

## Rules for changes

The reasons are in [docs/porting-notes.md](docs/porting-notes.md).

- The ramdisk must not be larger than stock, and the image content must not be
  shorter than stock. `verify_image.py` checks both.
- Never map USB storage to `/dev/block/sdX`: `sda` and `sdb` hold the preloader,
  and formatting them would hard-brick the phone.
- Never write 1 to the vibrator's `aw_activate` without writing 0 afterwards.
- Do not set `BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT`.

## Testing without the phone

`tools/emulator` boots the built image in QEMU with the phone's own kernel
(from `boot.img`), its real partition layout and the factory system images.
Writes go to a temporary snapshot, so wiping and flashing there is harmless.

```bash
python3 tools/emulator/make_disk.py <firmware> disk
python3 tools/emulator/run.py <firmware>/boot.img out/PBRP-tesla-vendor_boot.img disk <virtio modules> work
python3 tools/emulator/ctl.py work shot screen.png
adb connect 127.0.0.1:5555 && adb push tools/emulator/features.sh /tmp/ && adb shell sh /tmp/features.sh
```

The virtio modules are Google's, from
`kernel/prebuilts/common-modules/virtual-device/5.10/arm64` (android-12.1.0_r4).
`run.py --normal` boots Android instead of recovery, to check that the image
does not break it.

QEMU has neither the phone's bootloader nor its MediaTek hardware. Whether the
image is accepted and starts, decryption, the panel, touch, vibration,
brightness, CPU temperature and the USB port can only be tested on the phone.

## Proprietary files

The kernel modules, dtb, first-stage files, touch firmware and the files under
`recovery/root/vendor` and `recovery/root/system/{bin,lib64}` come unchanged from
Motorola's firmware and belong to Motorola, MediaTek, Trustonic, Goodix and
others. They are here only because recovery cannot work without them.
