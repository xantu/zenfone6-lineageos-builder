#!/bin/bash
# Run from the synced Android root.
set -o pipefail
export USE_CCACHE=0 SOONG_GOMEMLIMIT=8GiB SOONG_GOGC=20
export ZS630KL_ENFORCE_AVB=true ZS630KL_BOOT_DIAGNOSTICS=true
source build/envsetup.sh || exit
lunch lineage_I01WD-cp2a-userdebug || exit
if [ "$#" -eq 0 ]; then
    set -- bootimage
fi
mka "$@" -j16
