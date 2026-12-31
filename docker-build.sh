#!/bin/bash
set -euo pipefail
port=/opt/i01wd
output=/output
mode=managed
with_gapps=false
for arg in "$@"; do
    case "$arg" in
        --offline) [[ $mode == managed ]] && { mode=offline; continue; } ;;
        --with-gapps) [[ $with_gapps == false ]] && { with_gapps=true; continue; } ;;
    esac
    echo "Usage: docker run [mounts] IMAGE [--offline] [--with-gapps]" >&2
    exit 1
done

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
            if [[ -e vendor/asus/.git ]]; then
                apk=I01WD/proprietary/priv-app/MotorService/MotorService.apk
                staged=$(git -C vendor/asus diff --cached --name-only -- "$apk")
                if [[ -n $staged ]]; then
                    echo "MotorService has staged changes; refusing to update this checkout" >&2
                    exit 1
                fi
                motor_changes=$(git -C vendor/asus diff --name-only -- "$apk")
                if [[ -n $motor_changes ]]; then
                    (motor_tools; python3 "$port/patch-motor.py" --reuse)
                    git -C vendor/asus restore --source=HEAD --worktree -- "$apk"
                fi
            fi
            python3 "$port/port.py" unapply --resume
        fi
        touch .i01wd-syncing
        git -C "$port" merge --ff-only origin/main
    fi
    if [[ ! -d .repo || -e .i01wd-syncing ]]; then
        git ls-remote --exit-code https://github.com/xantu/android_kernel_asus_sm8150 refs/heads/zs630kl >/dev/null
        touch .i01wd-syncing
        if [[ -f .repo/project.list ]] && grep -Fxq vendor/asus .repo/project.list \
                && [[ -e vendor/asus/.git ]]; then
            legacy=/work/legacy-vendor-asus
            if [[ -e $legacy || -L $legacy ]]; then
                echo "Move $legacy aside before migrating the old vendor checkout" >&2
                exit 1
            fi
            gitdir=
            if [[ -L vendor/asus/.git ]]; then
                gitdir=$(readlink -f vendor/asus/.git)
                [[ -d $gitdir ]] || { echo "Invalid legacy Git directory: $gitdir" >&2; exit 1; }
                ln -sfn "$gitdir" vendor/asus/.git
            fi
            mv vendor/asus "$legacy"
            if [[ -n $gitdir ]]; then
                ln -sfn "$(realpath --relative-to="$legacy" "$gitdir")" "$legacy/.git"
            fi
            echo "Preserved the previous vendor checkout at $legacy"
        fi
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
export TARGET_UNOFFICIAL_BUILD_ID="docker$(date -u +%Y%m%d%H%M%S)"
bash "$port/build.sh" android-smali smali-baksmali zipalign
motor_tools
python3 "$port/patch-motor.py"
bash "$port/build.sh" bacon

product=out/target/product/I01WD
shopt -s nullglob
packages=("$product"/lineage-*-UNOFFICIAL-"$TARGET_UNOFFICIAL_BUILD_ID"-I01WD.zip)
if [[ ${#packages[@]} != 1 ]]; then
    echo "Expected exactly one new I01WD OTA for $TARGET_UNOFFICIAL_BUILD_ID" >&2
    exit 1
fi
ota=${packages[0]##*/}
(cd "$product"; unzip -tq "$ota"; sha256sum -c "$ota.sha256sum")
if [[ $with_gapps == true ]]; then
    python3 /opt/i01wd/integrate-gapps.py /gapps.zip --base-ota "$ota" --output "$output"
    exit
fi
# The build's OTA names can share an inode. Export an independent copy.
cp --reflink=auto "$product/$ota" "$product/$ota.sha256sum" "$output/"
cd "$output"
sha256sum -c "$ota.sha256sum"
echo "Built $output/$ota"
