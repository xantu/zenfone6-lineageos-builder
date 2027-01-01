# LineageOS 24 for the ASUS ZenFone 6 (I01WD / ZS630KL)

An unofficial Android 17 (LineageOS 24) port for the 2019 ASUS ZenFone 6, plus
a Docker builder that uses the official ASUS stock firmware to build a flashable
ROM.

This port was 100% vibe coded. Use at your own risk. I highly recommend **not** using it on your main phone.

## Download

Prebuilt ZIPs are on the
[releases page](https://github.com/xantu/zenfone6-lineageos-builder/releases/latest):

- `lineage-24.0-<YYYYMMDD>-xantu-UNOFFICIAL.zip`: without Google apps
- `lineage-24.0-<YYYYMMDD>-xantu-UNOFFICIAL-gapps.zip`: with MindTheGapps

New releases are `user` builds signed with this builder's private release keys. They need
an unlocked bootloader. To build the ROM yourself instead, see
[Build with Docker](#build-with-docker).

The new release-signed `user` ZIPs have passed build/signature checks but are
not yet boot-tested. The feature list below reflects earlier `userdebug` builds.

Changing from the old test-key builds (or another builder's keys) requires a
clean installation and a data wipe; back up first. Do not relock the bootloader.

## Features

**Working**

- Boot, display, touch, adaptive brightness, double-tap to wake
- Flip camera (automatic and manual angle)
- Photo and video with main and ultrawide cameras
- Fingerprint sensor
- Notification LED
- Smart Key
- Wi-Fi, Bluetooth
- Mobile data, calls and SMS
- GPS, compass, rotation, proximity
- Speakers, earpiece, microphone, 3.5 mm and USB-C headphones
- File-based encryption, SELinux enforcing, Verified Boot
- Optional Google apps (MindTheGapps), integrated at build time

**Not working / known issues**

- VoLTE and Wi-Fi calling
- Motion sensors occasionally time out when the camera starts
- Legacy Google hotword enrollment helpers crash

**Not tested yet**: ANT+, aptX, USB OTG, microSD, NFC, 
MMS, USB/Bluetooth tethering, long-term battery life
and stability.

## Repositories

| Repository | Content | Origin |
| --- | --- | --- |
| [zenfone6-lineageos-builder](https://github.com/xantu/zenfone6-lineageos-builder) (this repo) | Pinned Repo manifest, patches for 10 LineageOS/AOSP projects, stock firmware extraction, Docker builder | New |
| [android_device_asus_I01WD](https://github.com/xantu/android_device_asus_I01WD) | Device tree | Fork of OmniROM's [zenfone6](https://github.com/omnirom/android_device_asus_zenfone6) tree (`android-14.0`), ported to LineageOS 24 |
| [android_device_asus_sm8150-common](https://github.com/xantu/android_device_asus_sm8150-common) | Common SM8150 tree | Fork of OmniROM's [sm8150-common](https://github.com/omnirom/android_device_asus_sm8150-common) tree (`android-14.0`) |
| [android_kernel_asus_sm8150](https://github.com/xantu/android_kernel_asus_sm8150) (`zs630kl`) | Linux 4.14.357 kernel | LineageOS's maintained [Xiaomi SM8150 kernel](https://github.com/LineageOS/android_kernel_xiaomi_sm8150) (`lineage-24.0`, OpenELA 4.14), with the ASUS ZS630KL drivers from ASUS's kernel source release and fixes from the LineageOS 17.1 and OmniROM ZenFone 6 kernels |

Proprietary system and vendor files are extracted from the ASUS
WW-18.0610.2106.156 (Android 11) stock firmware you supply.
The patches in [patches/](patches) cover changes that can't live in a device
tree, such as Smart Key app launch (frameworks, Lineage SDK, LineageParts),
high-frame-rate video and lens switching in Aperture, legacy memtrack/power HALs,
and build fixes for the old kernel.

## Build with Docker

**Requirements**: x86-64 Linux with Docker, **32 GB RAM plus swap**
(at least 16 GiB of available swap recommended).
You will need roughly **400 GB of free disk space**.

1. Download the full ASUS stock OTA
   `UL-ASUS_I01WD-ASUS-18.0610.2106.156-1.1.1-user.zip` from
   [ASUS support](https://www.asus.com/supportonly/zenfone%206%20(zs630kl)/helpdesk_bios/).
   SHA-256:
   `69b14a70b3daa3ee1bd0c66dd81da3847250f9df85ce5d7cf1fbc2705b6a1c01`

2. Pull the builder image:

   ```sh
   docker pull ghcr.io/xantu/zenfone6-lineageos-builder
   ```

3. Create a cache directory, then run:

   ```sh
   mkdir -p lineage-cache
   docker run --rm \
       --mount "type=bind,src=$PWD/lineage-cache,dst=/work" \
       --mount "type=bind,src=$PWD/UL-ASUS_I01WD-ASUS-18.0610.2106.156-1.1.1-user.zip,dst=/stock.zip,readonly" \
       ghcr.io/xantu/zenfone6-lineageos-builder
   ```

The flashable ZIP and its `.sha256sum` appear in `lineage-cache/roms/`.
The UTC date is used in the version name. Rebuilding on the same day replaces
that day's matching output only after successful packaging. Development/key
options do not change the filename; keep development outputs separate.

**Signing**: the default is a `user` build with freshly generated private
release keys for APKs, APEXes, OTA/payload signing and AVB. Keys are generated
only when missing, and reused from `lineage-cache/keys/`. Back up this directory
securely: losing or changing the keys prevents normal signed updates. Private
keys are unencrypted for unattended builds; never publish them or put them in
Git, the image or a release. ASUS/Google presigned packages retain their original
signatures. Each builder generates different keys.

**Options** (after the image name): `--userdebug` enables a development build;
`--test-keys` skips release signing and uses the public development keys.
Both are opt-in and can be combined. Use `--no-swap` with Docker's equal memory
and memory-plus-swap limits to forbid swapping for this container only:

```sh
docker run --rm --memory=32g --memory-swap=32g \
    --mount "type=bind,src=$PWD/lineage-cache,dst=/work" \
    --mount "type=bind,src=$PWD/UL-ASUS_I01WD-ASUS-18.0610.2106.156-1.1.1-user.zip,dst=/stock.zip,readonly" \
    ghcr.io/xantu/zenfone6-lineageos-builder --no-swap
```

This requires cgroup v2. The builder checks the zero-swap limit rather than
disabling host swap. Compilation defaults to eight jobs. On our 32 GB host,
zero-swap rebuilds were OOM-killed during Soong analysis (one at about 28 GiB;
a second hit a 24 GiB cap even with incremental analysis disabled).
32 GB without swap is **not verified as sufficient**; keep swap available for
normal builds. The command above is an optional no-swap experiment, not a
guaranteed working configuration.

**With Google apps**: download the latest Android 17 ARM64 MindTheGapps zip from https://wiki.lineageos.org/gapps/,
mount it and add `--with-gapps` after the image name:

```sh
docker run --rm \
    --mount "type=bind,src=$PWD/lineage-cache,dst=/work" \
    --mount "type=bind,src=$PWD/UL-ASUS_I01WD-ASUS-18.0610.2106.156-1.1.1-user.zip,dst=/stock.zip,readonly" \
    --mount "type=bind,src=$PWD/MindTheGapps-17.0.0-arm64-20261127_104311.zip,dst=/gapps.zip,readonly" \
    ghcr.io/xantu/zenfone6-lineageos-builder --with-gapps
```

**Rebuilding**: run `docker pull` to update the builder image, then run the
same command again. It pulls the latest pinned sources
from this repository, reuses everything already downloaded and built, and only
syncs if the pins changed. Rerun it to resume an interrupted download. Keep the
cache directory dedicated to the builder.

## Build without Docker

Set up a [LineageOS build environment](https://wiki.lineageos.org/devices/I01WD/build/)
(the [Dockerfile](Dockerfile) lists the Ubuntu packages), plus Git LFS and
Python 3.11+. Then, in an empty directory:

```sh
repo init -u https://github.com/xantu/zenfone6-lineageos-builder.git -b main \
    --git-lfs --depth=1 --partial-clone --clone-filter=blob:none
GIT_LFS_SKIP_SMUDGE=1 repo sync -c -j4 --optimized-fetch --no-tags --no-clone-bundle
git -C external/chromium-webview/prebuilt/arm lfs pull
git -C external/chromium-webview/prebuilt/arm64 lfs pull
python3 .repo/manifests/port.py apply --all-pins

export TARGET_BUILD_VARIANT=user TARGET_UNOFFICIAL_BUILD_ID=xantu
stock=/absolute/path/to/UL-ASUS_I01WD-ASUS-18.0610.2106.156-1.1.1-user.zip
python3 .repo/manifests/extract-stock.py "$stock"
bash .repo/manifests/build.sh android-smali smali-baksmali zipalign
export JAVA_HOME="$PWD/prebuilts/jdk/jdk21/linux-x86"
export PATH="$JAVA_HOME/bin:$PWD/out/host/linux-x86/bin:$PATH"
python3 .repo/manifests/patch-motor.py
bash .repo/manifests/build.sh bacon

# Generate once and validate/reuse on later builds; store outside the source tree.
keys=/absolute/private/path/to/i01wd-keys
python3 .repo/manifests/release_keys.py --keys "$keys"
mkdir -p roms
python3 .repo/manifests/integrate-gapps.py \
    --base-ota "lineage-24.0-$(date -u +%Y%m%d)-UNOFFICIAL-xantu-I01WD.zip" \
    --keys "$keys" --output "$PWD/roms"
```

Use the actual date in `--base-ota`. Unsigned/development intermediates remain
in `out/target/product/I01WD/`; distribute only the final signed ZIP in `roms/`.
The packaging command signs target files with `sign_target_files_apks -o`,
replaces APK/APEX and AVB keys, then uses `ota_from_target_files -k` to sign
the OTA and A/B payload. For GApps, use the same command with the GApps ZIP:

```sh
python3 .repo/manifests/integrate-gapps.py /path/to/MindTheGapps-17.0.0-arm64-20261127_104311.zip \
    --base-ota "lineage-24.0-$(date -u +%Y%m%d)-UNOFFICIAL-xantu-I01WD.zip" \
    --keys "$keys" --output "$PWD/roms"
```

For development, set `TARGET_BUILD_VARIANT=userdebug` before compilation.
To opt out of release signing, replace `--keys "$keys"` with `--test-keys`
in the packaging command (no key generation needed).

`port.py` applies the patches without committing them. Run
`python3 .repo/manifests/port.py unapply` before a later `repo sync`.
