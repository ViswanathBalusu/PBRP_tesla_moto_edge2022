# Porting notes

What had to be solved to run PBRP on the Motorola Edge 2022, how each cause was
found, and where the fix lives. Results per image are in [test-log.md](test-log.md).

Values marked *firmware* belong to V1STS35H.71-19-14 and can change with an OTA.

## How this phone boots

- There is no `recovery` and no `init_boot` partition. `boot` holds the kernel
  (GKI 5.10.240-android12-9) and the generic ramdisk. `vendor_boot` (header v4,
  64 MiB, one platform ramdisk) holds the dtb, kernel modules, first-stage files
  and recovery.
- Normal Android loads the same `vendor_boot` ramdisk, so a bad image stops
  Android too.
- The bootloader (`lk.img`) loads the ramdisk at the fixed address `0x66f00000`
  *(firmware)*.
- The kernel can unpack gzip, lz4 and zstd ramdisks. xz, lzma, bzip2 and lzo are
  turned off.

## Problems and fixes

### 1. Android would not start: modules in the wrong ramdisk section

`BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT` puts the kernel modules in a
recovery-only section, which a normal boot does not load. It is left out, so
everything is in the single platform ramdisk, as on stock.
Caught before flashing. Checked by `verify_image.py`.

### 2. Phone switched off before the logo: ramdisk too large

The first flashed image had a 47,557,386-byte ramdisk; stock has 26,484,065
*(firmware)*. Every other header field was the same. A 25.3 MB ramdisk starts.

The exact limit is not known. The bootloader's own maximum is 64 MiB, so the
likely cause is that the memory free at `0x66f00000` is smaller than that. The
rule used here is simply "not larger than stock".

| Saving | Where |
|---|---|
| zstd -19 instead of lz4 | `tools/shrink_ramdisk.py` |
| CJK fonts cut to the characters the menus use | `subset_fonts` in `tools/build.sh` |
| no bash, nano, time zone data, libxml2, lpdump | `TW_EXCLUDE_*` in `BoardConfig.mk` |

Side effects: Chinese, Japanese and Korean *file names* show as boxes, and
`bootctl` is missing because it is only installed together with lpdump. The
Reboot menu still switches slots.

`TW_EXTRA_LANGUAGES` does not help: PBRP copies those fonts either way.

### 3. "Preflash validation failed": image content too short

Before writing, the bootloader reads the `vendor_boot` entry in the phone's
`vbmeta`. It refuses the image when the size recorded there (26,742,784 bytes,
*firmware*) is larger than the new image's content. An unlocked phone accepts a
different hash, but not a shorter image. Nothing is written when this happens.

`shrink_ramdisk.py` pads the content with zeros to `MIN_CONTENT`.

### 4. Stuck on the splash screen: keystore2 kept crashing

Log: `Check failed: serviceManager.get() Failed to get ServiceManager`.
keystore2 looks up `android.hidl.manager` in the framework service list, and
recovery had none. Fixed by `recovery/root/system/etc/vintf/manifest.xml`.

### 5. System keys would not load: no fscrypt keyring

Log: `Unable to find device keyring: Required key not available`. The
`Failed to install fscrypt key: Invalid argument` lines after it are misleading:
they come from PBRP retrying with the wrong key type.

Android's init creates this keyring while mounting `/data`; recovery has to ask
for it. Fixed by `install_keyring` in `init.recovery.tesla.crypto.rc`.

### 6. Every PIN was rejected: Gatekeeper had no storage

Log: `No suitable auth token found` from keystore2, and from the TEE
`Failed to mount partition 0`. PBRP shows the same error for a wrong PIN, so
look for the TEE lines to tell them apart.

`mcDriverDaemon` keeps that storage in `Store_0.tf`. It picks the folder itself:
on a `test-keys` build on secure hardware it uses `/mnt/vendor/tzapp`, otherwise
`/data/vendor/mcRegistry`, where stock's file is. PBRP is a `test-keys` build.
Fixed by `--P0 /data/vendor/mcRegistry/TbStorage` in the crypto rc file.

Two details that matter when debugging:

- After one failed access the TEE does not try again until the phone restarts.
- The daemon refuses a folder on tmpfs and waits, because it expects `/data` to
  be mounted later. A copy in `/tmp` therefore never works.

### 7. Vibration: wrong names, and it never stops by itself

The aw86715 driver has `aw_duration` and `aw_activate` in
`/sys/class/leds/vibrator`, where PBRP expects `duration` and `activate`. It
also ignores the duration: **after writing 1 to `aw_activate` the motor runs
until 0 is written.** During testing it ran for about 45 seconds.

`tools/patch_vibrator.py` changes the names and makes PBRP end each pulse. It
stops with an error if the PBRP source no longer matches.

## Safety decisions

- **`/dev/block/sda` and `sdb` are the preloader LUNs.** USB storage is matched
  by controller path, never `/dev/block/sdX`.
- **Stored keys are not changed by unlocking.** The metadata key is opened with
  key creation and formatting turned off, and PBRP's vold writes upgraded key
  blobs to `/tmp`. The metadata key files had the same checksums before and
  after an unlock on the phone.
- **The TEE daemon runs without stock's `--sfs-reformat`**, so recovery does not
  ask it to wipe damaged secure storage.
- **The real Gatekeeper storage is used, not a copy**, so wrong-PIN counting
  keeps working across recovery and Android.
- **Touch, vibration and temperature modules load from an rc file**, not in
  first-stage init, where a failing module is fatal.

## Known gaps

- `mtk_plpath_utils` exits with status 127 on the phone, so the
  `preloader_raw_a/b` links are missing. Those are for preloader updates; do not
  install full OTA packages from this recovery until it is fixed.
- The `mode`, `ref` and `per_boot_ref` files in `/data/unencrypted` are rewritten
  on unlock, as Android itself does on every boot.
- keystore2 logs error -67 once while creating a key during unlock. Unlocking
  continues and succeeds.

## Not caused by PBRP: mcDriverDaemon crash at shutdown

Android saves a crash report for `mcDriverDaemon` at some restarts: `thread::join
failed: Resource deadlock would occur`, in `signal_handler` ->
`SecureWorld::stop`. When told to stop, one of its threads waits for itself.

Four were recorded on 2026-12-19 (17:31:06, 17:35:45, 17:52:39, 18:36:44). The
first is 78 seconds before PBRP was first flashed. The first three happened with
the stock `vendor_boot`, all four with the stock kernel. PIN unlock kept working.

## Debugging on the phone

Recovery starts adb even when the screen is stuck:

```bash
adb shell cat /tmp/recovery.log
adb shell logcat -d | grep -E "keystore2|TeeMcDaemon|Trustonic|fscrypt"
adb shell cat /proc/keys                        # must list a keyring "fscrypt"
```

These logs contain the serial number. Remove it before sharing them.
