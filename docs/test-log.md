# Test log

All tests were done on 2026-12-19 with firmware V1STS35H.71-19-14.

- **Phone:** XT2205-1, unlocked bootloader, slot a. Its kernel log mentions
  KernelSU, so its `boot` may not be stock.
- **Emulator:** QEMU with the phone's stock kernel, see the README.

## Images

| # | SHA-256 starts with | Ramdisk (bytes) | Change | Result on the phone |
|---|---|---|---|---|
| 1 | `5a55aa53` | 47,557,386 | first complete image | switched off before the logo |
| 2 | `9b6f044a` | 27,584,575 | zstd, fewer tools | not flashed, over the size limit |
| 3 | `ddb10b29` | 27,584,571 | font trimming had failed | not flashed, over the size limit |
| 4 | `30f2e0e0` | 25,340,011 | CJK fonts trimmed | bootloader refused it, nothing written |
| 5 | `41208e01` | 25,340,011 | image 4 padded with zeros | **PBRP starts**, stuck at the splash screen |
| 6 | `c96377c7` | 25,335,023 | service list, keyring, vibration | storage unlocks; PIN only with a manual redirect; Android starts |
| 7 | `1ff7635d` | 25,357,811 | Gatekeeper storage folder (`--P0`) | first start failed, second start worked; **PIN unlock works without help** |

Image 7, first start: the owner reported that recovery did not boot, and the
phone was not visible over USB. Nothing was logged and the cause is not known.
Recovery was then chosen again from the bootloader, without flashing anything,
and it started and unlocked. The owner then restarted into recovery again and
reports that it opened. If the failure comes back, note what the screen shows.

After image 1 the stock `vendor_boot.img` was flashed back and the phone worked
again.

After these tests the owner flashed a custom kernel (`5.10.240-android12-9-tesla`).
Android runs with it and image 7. Its first start restarted itself after 20
seconds, cause unknown. **PBRP has not been tested with this kernel**, and
recovery uses the same kernel as Android.

## Features on the phone

| Feature | Result | Seen with image |
|---|---|---|
| Display, touch, brightness | works | 5, 6 |
| Battery level, CPU temperature sensors | works | 5 |
| adb | works | 5, 6 |
| TEE, KeyMint, Gatekeeper services start | works | 5, 6 |
| Metadata decryption (`/data` mounts) | works | 5 with the service list added by hand, 6 |
| System and user DE keys | works | 6 |
| PIN unlock, user files readable | works | 6 with the storage redirected by hand, 7 without |
| Vibration, short pulse per tap | works | 6 |
| MTP | starts; copying files not tried | 6 |
| Android starts and accepts the PIN | works (reported by the owner) | 6, 7 |

Not tried on the phone: pattern or password unlock, zip install, backup and restore, wiping, formatting, sideload,
fastbootd, slot switching, USB OTG, slot b, XT2205-2 and -3.

## Features in the emulator

| Feature | Result | Image |
|---|---|---|
| `features.sh` | 24 of 25; `mobicore running` needs the real TEE | 7 |
| Zip install | works | 7 |
| Normal Android boot | same as stock up to encrypting `/data` (needs the TEE) | an early build; 2 to 7 reach the mount step before it |
| Slot switching from the Reboot menu | works | 3 |
| Fastbootd starts | works | 4 |
| Format Data | works | 1 |
| Backup, damage, restore of `boot_a` | byte for byte identical | 1 |
| adb push, USB modes (MTP, adb, sideload, fastboot) appear | works | 1 |

The emulator has no Motorola bootloader and no TEE. It could not show problems 2
to 7 in [porting-notes.md](porting-notes.md): all of them only appeared on the
phone or during flashing.
