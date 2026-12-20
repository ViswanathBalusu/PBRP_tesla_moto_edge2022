#!/usr/bin/env bash
# Build PBRP for tesla on Ubuntu 22.04 (WSL2 is fine, WSL1 is not).
#
#   tools/build.sh setup    install packages (needs root)
#   tools/build.sh sync     download / update the PBRP 12.1 sources (~40 GB)
#   tools/build.sh build    copy this tree in and build vendor_boot.img
#
# Sources live in $PB_SRC (default ~/pbrp). Keep them on the Linux filesystem:
# /mnt/c and /mnt/e are case-insensitive and far too slow.
set -eo pipefail
TREE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
PB_SRC=${PB_SRC:-$HOME/pbrp}
JOBS=${JOBS:-$(nproc)}

setup() {
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    apt-get install -y -q bc bison build-essential ccache curl flex g++-multilib gcc-multilib git git-lfs gnupg \
        gperf imagemagick lib32ncurses5-dev lib32readline-dev lib32z1-dev libelf-dev liblz4-tool libncurses5 \
        libncurses5-dev libsdl1.2-dev libssl-dev libxml2 libxml2-utils lzop openjdk-11-jdk-headless pngcrush python2 \
        python3 python3-fonttools python3-lz4 rsync schedtool squashfs-tools unzip f2fs-tools xsltproc zip zlib1g-dev zstd
    curl -fsSL https://storage.googleapis.com/git-repo-downloads/repo -o /usr/local/bin/repo
    chmod 755 /usr/local/bin/repo
    command -v python >/dev/null || ln -s /usr/bin/python3 /usr/local/bin/python
}

sync() {
    mkdir -p "$PB_SRC"; cd "$PB_SRC"
    [ ! -d bootable/recovery/gui ] || { restore_fonts; restore_vibrator; }
    git config --global user.name  >/dev/null || git config --global user.name builder
    git config --global user.email >/dev/null || git config --global user.email builder@localhost
    git config --global color.ui false
    repo init -q --depth=1 -u https://github.com/PitchBlackRecoveryProject/manifest_pb -b android-12.1 </dev/null
    repo sync -c -j"${SYNC_JOBS:-8}" --force-sync --no-clone-bundle --no-tags --optimized-fetch --prune --retry-fetches=5
}

# The Chinese/Japanese/Korean fonts take 2.3 MB of the ramdisk. Keep only the
# characters the menus use. (File names in those scripts show blank boxes.)
FONTS="DroidSansFallback.ttf NotoSansCJKjp-Regular.ttf"
restore_fonts() { ( cd "$PB_SRC/bootable/recovery/gui/theme/common/fonts" && git checkout -q -- $FONTS ); }
subset_fonts() {
    restore_fonts
    local theme="$PB_SRC/bootable/recovery/gui/theme" f
    cat "$theme"/common/languages/*.xml "$theme"/common/portrait.xml "$theme"/portrait_hdpi/ui.xml > /tmp/pb-ui-text
    for f in $FONTS; do
        python3 -m fontTools.subset "$theme/common/fonts/$f" --text-file=/tmp/pb-ui-text --unicodes=U+0020-024F,U+2000-206F,U+3000-30FF \
            --output-file=/tmp/"$f" && cp /tmp/"$f" "$theme/common/fonts/$f"
    done
}

EVENTS=minuitwrp/events.cpp
restore_vibrator() { ( cd "$PB_SRC/bootable/recovery" && git checkout -q -- "$EVENTS" ); }
patch_vibrator() { restore_vibrator; python3 "$TREE/tools/patch_vibrator.py" "$PB_SRC/bootable/recovery/$EVENTS"; }

build() {
    cd "$PB_SRC"
    mkdir -p device/motorola/tesla
    rsync -a --delete --exclude .git --exclude out --exclude tools "$TREE/" device/motorola/tesla/
    # Files coming from a Windows drive have no meaningful mode bits.
    find device/motorola/tesla -type f -exec chmod 644 {} +
    find device/motorola/tesla/recovery/root -path '*/bin/*' -type f -exec chmod 755 {} +
    subset_fonts
    patch_vibrator
    export ALLOW_MISSING_DEPENDENCIES=true LC_ALL=C
    source build/envsetup.sh
    lunch pb_tesla-eng
    m installclean   # otherwise files dropped from the config stay in the image
    mka -j"$JOBS" vendorbootimage
    mkdir -p "$TREE/out"
    python3 "$TREE/tools/shrink_ramdisk.py" "$OUT/vendor_boot.img" "$OUT/vendor_boot-zstd.img" external/avb/avbtool.py
    cp "$OUT/vendor_boot-zstd.img" "$TREE/out/PBRP-tesla-vendor_boot.img"
    ls -l "$TREE/out"
}

case "$1" in
    setup|sync|build) "$1" ;;
    *) sed -n '2,10p' "$0"; exit 1 ;;
esac
