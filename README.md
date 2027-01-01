# LineageOS 24 for the ASUS ZenFone 6 (I01WD / ZS630KL)

An unofficial Android 17 (LineageOS 24) port for the 2019 ASUS ZenFone 6, plus
a Docker builder that uses the official ASUS stock firmware to build a flashable
ROM.

This port was 100% vibe coded. Use at your own risk. I highly recommend **not** using it on your main phone.

## Download

Get these from the
[releases page](https://github.com/xantu/zenfone6-lineageos-builder/releases/latest):

- One ROM ZIP (check it with its `.sha256sum` file):
  - `lineage-24.0-<YYYYMMDD>-UNOFFICIAL-xantu-I01WD.zip`: without Google apps
  - `lineage-24.0-<YYYYMMDD>-UNOFFICIAL-xantu-I01WD-gapps.zip`: with MindTheGapps
    (no separate GApps install needed)
- `boot.img`: Lineage Recovery
- `copy-partitions-20261011-xantu-signed.zip`: LineageOS's
  [copy-partitions](https://wiki.lineageos.org/devices/I01WD/install/) script,
  re-signed so this ROM's recovery accepts it

## Install on the phone

For **I01WD / ZS630KL only**, with an unlocked bootloader and ASUS Android 11
firmware `18.0610.2106.156`. You need the current
[Android Platform Tools](https://developer.android.com/tools/releases/platform-tools).
**This erases all data on the phone. Do not relock the bootloader.**

1. Power off the phone, then hold **Volume Up + Power** to enter Fastboot Mode
   and connect it to your computer via USB. Flash the recovery:

   ```sh
   fastboot flash boot boot.img
   ```

2. Use the volume buttons to select **Recovery mode** and press Power.
3. Copy the firmware to the other slot (only needed once): select
   **Apply update > Apply from ADB** and run
   `adb -d sideload copy-partitions-20261011-xantu-signed.zip`.
   Then select **Advanced > Reboot to recovery**.
4. Select **Factory reset > Format data / factory reset**.
5. Return to the main menu, select **Apply update > Apply from ADB** and run
   `adb -d sideload lineage-24.0-<YYYYMMDD>-UNOFFICIAL-xantu-I01WD-gapps.zip`
   (or the plain ZIP). Wait for "Install completed with status 0".
6. Select **Reboot system now**. The first boot can take a few minutes.

A clean install is required when changing ROMs, signing keys or GApps variants.
Updating an installed build in place is not validated yet.

## Features

**Working**

- Boot, display, touch, adaptive brightness, double-tap to wake
- Gesture navigation with per-edge back gesture off switch and adjustable
  back gesture height (Settings > System > Gestures > Navigation mode > gear icon)
- Flip camera (automatic and manual angle)
- Photo and video with main and ultrawide cameras
- Fingerprint sensor
- Notification LED
- Smart Key
- Wi-Fi, Bluetooth, ANT+ (install ANT Radio Service and ANT+ Plugins Service
  from the Play Store)
- Mobile data, calls and SMS
- GPS, compass, rotation, proximity
- Speakers, earpiece, microphone, 3.5 mm and USB-C headphones
- File-based encryption, SELinux enforcing, Verified Boot
- Optional Google apps (MindTheGapps), integrated at build time

**Not working / known issues**

- VoLTE and Wi-Fi calling
- Motion sensors occasionally time out when the camera starts
- Legacy Google hotword enrollment helpers crash

**Not tested yet**: aptX, USB OTG, microSD, NFC, 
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

**Requirements**: x86-64 Linux with Docker, **48 GB RAM** (I was building it with 32 GB RAM and 16 GB swap) and around **350 GB free disk space**.

1. Download the full ASUS stock OTA
   `UL-ASUS_I01WD-ASUS-18.0610.2106.156-1.1.1-user.zip` from
   [ASUS support](https://www.asus.com/supportonly/zenfone%206%20(zs630kl)/helpdesk_bios/).
   SHA-256:
   `69b14a70b3daa3ee1bd0c66dd81da3847250f9df85ce5d7cf1fbc2705b6a1c01`

2. Create a cache directory, then run:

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

Recovery only installs ZIPs signed with the same keys, so install your own
build with the `boot.img` extracted from your ZIP using
[payload-dumper-go](https://github.com/ssut/payload-dumper-go):

```sh
unzip -p ROM.zip payload.bin > payload.bin
payload-dumper-go -p boot payload.bin
```

Also sign copy-partitions with your `lineage-cache/keys/releasekey`
(`signapk.jar -w`).

**Options** (after the image name): `--userdebug` enables a development build;
`--test-keys` skips release signing and uses the public development keys.
Both are opt-in and can be combined. Compilation defaults to eight jobs.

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
