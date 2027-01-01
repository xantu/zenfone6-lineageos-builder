#!/bin/bash
# Run from the synced Android root.
set -o pipefail
export USE_CCACHE=0 SOONG_GOMEMLIMIT=8GiB SOONG_GOGC=20
export SOONG_INCREMENTAL_ANALYSIS=false
export ZS630KL_ENFORCE_AVB=true
export TARGET_BUILD_VARIANT="${TARGET_BUILD_VARIANT:-user}"
case "$TARGET_BUILD_VARIANT" in
    user|userdebug) ;;
    *) echo "TARGET_BUILD_VARIANT must be user or userdebug" >&2; exit 1 ;;
esac
export ZS630KL_BOOT_DIAGNOSTICS=$([[ $TARGET_BUILD_VARIANT == userdebug ]] && echo true || echo false)
source build/envsetup.sh || exit
lunch "lineage_I01WD-cp2a-$TARGET_BUILD_VARIANT" || exit
if [ "$#" -eq 0 ]; then
    set -- bootimage
fi
mka "$@" -j"${BUILD_JOBS:-8}"
