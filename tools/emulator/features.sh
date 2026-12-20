#!/system/bin/sh
# Feature checks; runs inside the booted recovery (emulator or a real phone).
# Only creates and removes its own test files; never wipes or flashes anything.
T=0; F=0
ck() { T=$((T+1)); if eval "$2" >/tmp/ck.out 2>&1; then echo "ok   $1"; else F=$((F+1)); echo "FAIL $1 :: $(tail -n 2 /tmp/ck.out | tr '\n' ' ')"; fi; }
ck "slot detected"              '[ "$(getprop ro.boot.slot_suffix)" = _a -o "$(getprop ro.boot.slot_suffix)" = _b ]'
ck "fscrypt keyring exists"     'grep "keyring *fscrypt" /proc/keys'
ck "service list for keystore2" 'grep IServiceManager /system/etc/vintf/manifest.xml'
ck "vibrator control names"     'strings /system/lib64/libminuitwrp.so 2>/dev/null | grep leds/vibrator/aw_activate || grep -c leds/vibrator/aw_activate /system/lib64/libminuitwrp.so'
ck "boot control HAL running"   '[ "$(getprop init.svc.boot-hal-1-2)" = running ]'
ck "by-name links"              '[ -e /dev/block/by-name/boot_a -a -e /dev/block/by-name/vendor_boot_b ]'
for p in system vendor product system_ext; do
  ck "logical $p mapped"        "ls /dev/block/mapper/${p}_[ab]"
done
twrp mount system >/dev/null 2>&1; twrp mount vendor >/dev/null 2>&1
ck "mount system (Android 15)"  'grep -h ro.system.build.version.release= /system_root/system/build.prop | grep 15'
ck "mount vendor"               'grep -h ro.product.vendor.device=tesla /vendor/build.prop || grep -h ro.product.vendor /vendor/build.prop | grep -i tesla'
ck "/data mounted"              'grep " /data f2fs" /proc/mounts'
ck "/data write/read"           'echo hi > /data/.pbtest && grep hi /data/.pbtest; r=$?; rm -f /data/.pbtest; [ $r = 0 ]'
ck "persist mounted"            'grep " /mnt/vendor/persist " /proc/mounts'
ck "TEE app partition mounted"  'grep " /mnt/vendor/tzapp " /proc/mounts'
ck "touch modules loaded"       'grep goodix_brl_mmi /proc/modules'
ck "haptic module loaded"       'grep aw86715 /proc/modules'
ck "backup boot"                'twrp backup B pbtest && find /data/media /sdcard /tmp -path "*pbtest*" -name "boot*win*" | grep win'
ck "backup checksum"            'd=$(dirname $(find /data/media /sdcard -path "*pbtest*" -name "boot*win" | head -1)); a=$(cat $d/boot*.win | md5sum); b=$(md5sum < /dev/block/by-name/boot$(getprop ro.boot.slot_suffix)); echo "$a $b"; [ "$a" = "$b" ]'
find /data/media /sdcard -type d -name pbtest 2>/dev/null | head -1 | while read d; do rm -r "$d"; done
ck "tools: magiskboot/lptools/resetprop/unzip/zip/fsck.f2fs" 'for x in magiskboot lptools resetprop unzip zip fsck.f2fs; do which $x || { echo "missing $x"; exit 1; }; done'
ck "USB gadget configured"      '[ -d /config/usb_gadget/g1 ] && ls /config/usb_gadget/g1/functions | grep ffs.adb && ls /config/usb_gadget/g1/functions | grep ffs.mtp'
ck "recovery did not crash"     '[ "$(getprop twrp.crash_counter)" = 0 ]'
ck "keymint running"            '[ "$(getprop init.svc.vendor.keymint-trustonic)" = running ]'
ck "mobicore running"           '[ "$(getprop init.svc.mobicore)" = running ]'
twrp umount system >/dev/null 2>&1; twrp umount vendor >/dev/null 2>&1
echo "$((T-F))/$T passed"
