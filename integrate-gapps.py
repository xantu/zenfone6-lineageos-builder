#!/usr/bin/env python3
"""Integrate a pinned MindTheGapps ZIP into an I01WD OTA before signing."""

import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
import zipfile


ANDROID = Path.cwd()
HOST = ANDROID / "out/host/linux-x86"
TARGET_FILES = ANDROID / (
    "out/target/product/I01WD/obj/PACKAGING/target_files_intermediates/"
    "lineage_I01WD-target_files"
)
GAPPS_SHA256 = "3e4cbb79d9b5caf74ebbbfaacf2097a59c48ad9432eaeff4c879842fda3bbd75"
GAPPS_NAME = "MindTheGapps-17.0.0-arm64-20261127_104311.zip"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(tool, *args, capture_output=False):
    env = dict(os.environ)
    java = ANDROID / "prebuilts/jdk/jdk25/linux-x86/bin"
    env["PATH"] = f"{HOST / 'bin'}:{java}:{env['PATH']}"
    return subprocess.run([HOST / "bin" / tool, *args], cwd=ANDROID, env=env,
                          check=True, text=True, capture_output=capture_output)


def stage_gapps(target, gapps, base):
    meta = target / "META"
    system = target / "SYSTEM"
    product_props = system / "product/etc/build.prop"
    props = product_props.read_text()
    display = base.split(".", 1)[0] + "-" + base.split("-", 1)[1]
    for key, version in (("ro.lineage.version", base), ("ro.lineage.display.version", display)):
        old = f"{key}={version}\n"
        if props.count(old) != 1:
            raise ValueError(f"Unexpected base build: missing {old.strip()}")
        props = props.replace(old, old.replace("-I01WD", "-gapps-I01WD"))
    system_props = (system / "build.prop").read_text().splitlines()
    if not {"ro.build.version.sdk=37", "ro.product.cpu.abi=arm64-v8a"}.issubset(system_props):
        raise ValueError("Expected an ARM64 Android 17 base")
    if (system / "system_ext/priv-app/Provision").exists():
        raise ValueError("Unexpected stock Provision app in the base target files")

    fs_entries = {}
    with zipfile.ZipFile(gapps) as archive, \
            (meta / "apkcerts.txt").open("a") as apkcerts, \
            (meta / "apexkeys.txt").open("a") as apexkeys:
        package_props = archive.read("build.prop").decode().splitlines()
        if not {"arch=arm64", "version=37"}.issubset(package_props):
            raise ValueError("Expected MindTheGapps for ARM64 SDK 37")
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            if entry.is_dir() or path.parts[:2] not in (
                ("system", "product"), ("system", "system_ext"),
            ):
                continue
            # Match the I01WD branch of the MindTheGapps installer.
            if path.parts[2:4] == ("priv-app", "VelvetTitan"):
                continue
            if ".." in path.parts:
                raise ValueError(f"Invalid archive path: {entry.filename}")
            out = system.joinpath(*path.parts[1:])
            for parent in reversed(out.parents):
                if parent.is_relative_to(system) and not parent.exists():
                    parent.mkdir(mode=0o755)
                    fs_entries[f"system/{parent.relative_to(system)}"] = "755"
            with archive.open(entry) as source, out.open("xb") as dest:
                shutil.copyfileobj(source, dest)
            out.chmod(0o644)
            fs_entries[str(path)] = "644"
            if out.suffix == ".apk":
                print(f'name="{out.name}" certificate="PRESIGNED" private_key="" '
                      f'partition="{path.parts[1]}"', file=apkcerts)
            elif out.suffix == ".apex":
                print(f'name="{out.name}" public_key="PRESIGNED" private_key="PRESIGNED" '
                      f'container_certificate="PRESIGNED" container_private_key="PRESIGNED" '
                      f'partition="{path.parts[1]}"', file=apexkeys)

    product_props.write_text(props)
    with (meta / "filesystem_config.txt").open("a") as config:
        for path, mode in sorted(fs_entries.items()):
            print(f"{path} 0 0 {mode} capabilities=0x0", file=config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gapps", type=Path)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--base-ota")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.gapps.is_file() or sha256(args.gapps) != GAPPS_SHA256:
        parser.exit(1, f"Mount the unmodified {GAPPS_NAME} at {args.gapps} "
                       f"(expected SHA-256 {GAPPS_SHA256}).\n")
    if args.check_only:
        return
    match = re.fullmatch(r"lineage-(\d+\.\d+-\d{8}-UNOFFICIAL(?:-[A-Za-z0-9]+)?-I01WD)\.zip",
                         args.base_ota or "")
    if not match or args.output is None:
        parser.error("integration needs --base-ota with the new OTA filename and --output")
    base = match[1]
    final_ota = args.output / f"lineage-{base.removesuffix('-I01WD')}-gapps-I01WD.zip"
    if final_ota.exists():
        raise FileExistsError(final_ota)
    with tempfile.TemporaryDirectory(prefix=".gapps-", dir=args.output) as temp:
        temp = Path(temp)
        target = temp / "target"
        shutil.copytree(TARGET_FILES, target, symlinks=True)
        stage_gapps(target, args.gapps, base)
        for image in ("system.img", "vbmeta.img"):
            (target / "IMAGES" / image).unlink()

        # Releasetools scans PRODUCT/apex even when product is inside system.
        product = target / "PRODUCT"
        product.mkdir()
        (product / "apex").symlink_to("../SYSTEM/product/apex")
        run("add_img_to_target_files", "-p", HOST, "--add_missing", target)
        (product / "apex").unlink()
        product.rmdir()
        if b"com.google.android.gmssystem" not in (target / "META/apex_info.pb").read_bytes():
            raise ValueError("Google Play services APEX missing from target metadata")

        images = target / "IMAGES"
        vbmeta = run("avbtool", "info_image", "--image", images / "vbmeta.img", capture_output=True)
        if not re.search(r"^Flags:\s+0$", vbmeta.stdout, re.MULTILINE):
            raise ValueError("Expected AVB with verification and hashtrees enabled")
        run("avbtool", "verify_image", "--image", images / "vbmeta.img", "--key",
            ANDROID / "external/avb/test/data/testkey_rsa4096.pem")
        run("host_init_verifier", target / "SYSTEM/product/etc/init/gapps.rc")
        target_zip = temp / "target_files.zip"
        run("soong_zip", "-L", "0", "-d", "-C", target, "-D", target, "-o", target_zip)
        ota = temp / final_ota.name
        run("ota_from_target_files", "-p", HOST, target_zip, ota)
        with zipfile.ZipFile(ota) as archive:
            bad_entry = archive.testzip()
            if bad_entry is not None:
                raise ValueError(f"Bad OTA ZIP member: {bad_entry}")
        digest = sha256(ota)
        ota.replace(final_ota)
        final_ota.with_suffix(".zip.sha256sum").write_text(f"{digest}  {final_ota.name}\n")
        print(f"Built {final_ota}", flush=True)


if __name__ == "__main__":
    main()
