#!/bin/bash
set -euo pipefail
port=/opt/i01wd
output=/output
mode=managed
with_gapps=false
test_keys=false
no_swap=false
export TARGET_BUILD_VARIANT=user
for arg in "$@"; do
    case "$arg" in
        --offline) [[ $mode == managed ]] && { mode=offline; continue; } ;;
        --with-gapps) [[ $with_gapps == false ]] && { with_gapps=true; continue; } ;;
        --userdebug) [[ $TARGET_BUILD_VARIANT == user ]] && { export TARGET_BUILD_VARIANT=userdebug; continue; } ;;
        --test-keys) [[ $test_keys == false ]] && { test_keys=true; continue; } ;;
        --no-swap) [[ $no_swap == false ]] && { no_swap=true; continue; } ;;
    esac
    echo "Usage: docker run [mounts] IMAGE [--offline] [--with-gapps] [--userdebug] [--test-keys] [--no-swap]" >&2
    exit 1
done

if [[ $no_swap == true ]]; then
    cgroup=$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup)
    bounded=false
    path="/sys/fs/cgroup${cgroup:-}"
    while [[ $path == /sys/fs/cgroup* ]]; do
        if [[ -r $path/memory.swap.max && $(cat "$path/memory.swap.max") == 0 ]]; then
            bounded=true
            break
        fi
        [[ $path == /sys/fs/cgroup ]] && break
        path=${path%/*}
    done
    # Docker can expose the container's cgroup directly at the mount root.
    if [[ -r /sys/fs/cgroup/memory.swap.max && $(cat /sys/fs/cgroup/memory.swap.max) == 0 ]]; then
        bounded=true
    fi
    if [[ $bounded != true ]]; then
        echo "--no-swap requires a cgroup v2 zero-swap limit: use docker run --memory=32g --memory-swap=32g" >&2
        exit 1
    fi
fi

if (( EUID == 0 )); then
    workspace=/work
    if [[ $mode == offline ]]; then
        workspace=$PWD
    fi
    if ! mountpoint -q "$workspace"; then
        echo "Mount a writable cache directory owned by your user at $workspace" >&2
        exit 1
    fi
    read -r uid gid < <(stat -c '%u %g' "$workspace")
    if [[ $uid == 0 ]]; then
        echo "The mounted directory must be owned by a non-root user; create it before docker run" >&2
        exit 1
    fi
    if ! getent group "$gid" >/dev/null; then
        groupadd -g "$gid" i01wd
    fi
    if ! getent passwd "$uid" >/dev/null; then
        useradd -M -u "$uid" -g "$gid" -d /tmp i01wd
    fi
    exec setpriv --reuid "$uid" --regid "$gid" --clear-groups --no-new-privs bash "$0" "$@"
fi

if [[ ! -r /stock.zip ]]; then
    echo "Mount the original ASUS ZIP at /stock.zip" >&2
    exit 1
fi
if [[ $with_gapps == true ]]; then
    python3 /opt/i01wd/integrate-gapps.py --check-only /gapps.zip
fi
export HOME
HOME=$(mktemp -d)
git config --global user.name "I01WD Builder"
git config --global user.email "builder@localhost"
git lfs install --skip-smudge

motor_tools() {
    export JAVA_HOME="$PWD/prebuilts/jdk/jdk21/linux-x86"
    export PATH="$JAVA_HOME/bin:$PWD/out/host/linux-x86/bin:$PATH"
}

if [[ $mode == managed ]]; then
    cd /work
    if ! mountpoint -q . || [[ ! -w . ]]; then
        echo "Mount a writable, dedicated cache volume at /work" >&2
        exit 1
    fi
    exec 9<.
    flock -n 9 || { echo "Another build is using this cache" >&2; exit 1; }
    python3 "$port/extract-stock.py" --check-only /stock.zip
    port=/work/port
    if [[ ! -d $port/.git ]]; then
        git clone --single-branch -b main https://github.com/xantu/zenfone6-lineageos-builder.git "$port"
    else
        if ! git -C "$port" diff --quiet HEAD; then
            echo "The managed integration checkout at $port has local edits" >&2
            exit 1
        fi
        git -C "$port" fetch origin main
    fi
    output=/work/roms
    mkdir -p android "$output"
    cd android
    if [[ $(git -C "$port" rev-parse HEAD) != "$(git -C "$port" rev-parse origin/main)" ]]; then
        git -C "$port" merge-base --is-ancestor HEAD origin/main
        if [[ -d .repo && ! -e .i01wd-syncing ]]; then
            python3 "$port/port.py" unapply --resume
        fi
        touch .i01wd-syncing
        git -C "$port" merge --ff-only origin/main
    fi
    if [[ ! -d .repo || -e .i01wd-syncing ]]; then
        git ls-remote --exit-code https://github.com/xantu/android_kernel_asus_sm8150 refs/heads/zs630kl >/dev/null
        touch .i01wd-syncing
        repo init -u "file://$port" -b refs/heads/main --depth=1 \
            --partial-clone --clone-filter=blob:none --git-lfs --no-clone-bundle
        cmp "$port/default.xml" .repo/manifests/default.xml
        GIT_LFS_SKIP_SMUDGE=1 repo sync -c -j4 --optimized-fetch --no-manifest-update --no-tags --no-clone-bundle
        rm .i01wd-syncing
    fi
    python3 "$port/port.py" apply --resume --all-pins
else
    if [[ ! -d .repo || ! -w . || ! -w /output ]] || ! mountpoint -q . || ! mountpoint -q /output; then
        echo "Offline mode needs a pinned checkout mounted as the working directory and /output mounted" >&2
        exit 1
    fi
    exec 9<.
    flock -n 9 || { echo "Another build is using this checkout" >&2; exit 1; }
    python3 "$port/port.py" apply --resume --all-pins
fi

if [[ -L out && ! -d out ]]; then
    echo "Missing out symlink target; mount the external build directory too" >&2
    exit 1
fi
python3 "$port/port.py" verify --all-pins
for arch in arm arm64; do
    (
        cd "external/chromium-webview/prebuilt/$arch"
        git lfs pull
        git show HEAD:webview.apk | awk -F: '/^oid sha256:/ {print $2 "  webview.apk"}' | sha256sum -c -
    )
done
python3 "$port/extract-stock.py" /stock.zip
export TARGET_UNOFFICIAL_BUILD_ID=xantu
bash "$port/build.sh" android-smali smali-baksmali zipalign
motor_tools
python3 "$port/patch-motor.py"
bash "$port/build.sh" bacon

product=out/target/product/I01WD
props="$product/obj/PACKAGING/target_files_intermediates/lineage_I01WD-target_files/SYSTEM/product/etc/build.prop"
version=$(awk -F= '$1 == "ro.lineage.version" {print $2}' "$props")
ota="lineage-$version.zip"
if [[ ! $version =~ ^[0-9]+\.[0-9]+-[0-9]{8}-UNOFFICIAL-xantu-I01WD$ || ! -f $product/$ota ]]; then
    echo "Missing or unexpected I01WD OTA for the built version: $version" >&2
    exit 1
fi
(cd "$product"; unzip -tq "$ota"; sha256sum -c "$ota.sha256sum")
if [[ $with_gapps == true ]]; then
    gapps_args=(/gapps.zip)
else
    gapps_args=()
fi
if [[ $mode == managed ]]; then
    sign_args=(--keys /work/keys)
else
    sign_args=(--keys /output/keys)
fi
if [[ $test_keys == true ]]; then
    sign_args=(--test-keys)
fi
python3 "$port/integrate-gapps.py" "${gapps_args[@]}" --base-ota "$ota" \
    --output "$output" "${sign_args[@]}"
