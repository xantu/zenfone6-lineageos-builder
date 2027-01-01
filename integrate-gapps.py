#!/usr/bin/env python3
"""Package an I01WD OTA with reusable release keys and optional MindTheGapps."""

import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile

import release_keys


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


def set_version(target, base, version):
    props_path = target / "SYSTEM/product/etc/build.prop"
    props = props_path.read_text()
    display = base.split(".", 1)[0] + "-" + base.split("-", 1)[1]
    new_display = version.split(".", 1)[0] + "-" + version.split("-", 1)[1]
    for key, old_version, new_version in (
        ("ro.lineage.version", base, version),
        ("ro.lineage.display.version", display, new_display),
    ):
        old = f"{key}={old_version}\n"
        if props.count(old) != 1:
            raise ValueError(f"Unexpected base build: missing {old.strip()}")
        props = props.replace(old, f"{key}={new_version}\n")
    props_path.write_text(props)


def verify_ota(ota, certificate):
    """Verify the recovery whole-file signature against the selected OTA key."""
    length = ota.stat().st_size
    with ota.open("rb") as stream:
        stream.seek(-6, os.SEEK_END)
        signature_start, magic, comment_size = struct.unpack("<HHH", stream.read(6))
        if magic != 0xFFFF or not 6 < signature_start <= comment_size < length - 22:
            raise ValueError("Invalid OTA signature footer")
        with tempfile.TemporaryDirectory(dir=ota.parent) as temp:
            temp = Path(temp)
            stream.seek(length - signature_start)
            (temp / "signature").write_bytes(stream.read(signature_start - 6))
            stream.seek(0)
            remaining = length - comment_size - 2
            with (temp / "content").open("wb") as content:
                while remaining:
                    chunk = stream.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise ValueError("Truncated signed OTA")
                    content.write(chunk)
                    remaining -= len(chunk)
            release_keys.openssl("cms", "-verify", "-binary", "-inform", "DER",
                                 "-in", temp / "signature", "-content", temp / "content",
                                 "-nointern", "-certfile", certificate, "-CAfile", certificate,
                                 "-purpose", "any", "-out", os.devnull)


def stage_gapps(target, gapps):
    meta = target / "META"
    system = target / "SYSTEM"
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

    with (meta / "filesystem_config.txt").open("a") as config:
        for path, mode in sorted(fs_entries.items()):
            print(f"{path} 0 0 {mode} capabilities=0x0", file=config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gapps", type=Path, nargs="?")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--base-ota")
    parser.add_argument("--output", type=Path)
    signing = parser.add_mutually_exclusive_group()
    signing.add_argument("--keys", type=Path)
    signing.add_argument("--test-keys", action="store_true")
    args = parser.parse_args()
    if args.gapps is not None and (not args.gapps.is_file() or sha256(args.gapps) != GAPPS_SHA256):
        parser.exit(1, f"Mount the unmodified {GAPPS_NAME} at {args.gapps} "
                       f"(expected SHA-256 {GAPPS_SHA256}).\n")
    if args.check_only:
        if args.gapps is None:
            parser.error("--check-only requires a GApps ZIP")
        return
    match = re.fullmatch(r"lineage-(\d+\.\d+)-(\d{8})-UNOFFICIAL-xantu-I01WD\.zip",
                         args.base_ota or "")
    if not match or args.output is None:
        parser.error("integration needs --base-ota with the new OTA filename and --output")
    base = args.base_ota.removeprefix("lineage-").removesuffix(".zip")
    version = f"{match[1]}-{match[2]}-xantu-UNOFFICIAL"
    if args.gapps is not None:
        version += "-gapps"
    final_ota = args.output / f"lineage-{version}.zip"
    keys = (args.keys or args.output.parent / "keys").resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    if final_ota.exists():
        print(f"Replacing {final_ota} after successful packaging", flush=True)
    with tempfile.TemporaryDirectory(prefix=".package-", dir=args.output) as temp:
        temp = Path(temp)
        target = temp / "target"
        shutil.copytree(TARGET_FILES, target, symlinks=True)
        set_version(target, base, version)
        if args.gapps is not None:
            stage_gapps(target, args.gapps)
        for image in ("system.img", "vbmeta.img"):
            (target / "IMAGES" / image).unlink()

        # Do not trust the upstream public recovery certificate in a release.
        if not args.test_keys:
            misc = target / "META/misc_info.txt"
            misc.write_text(re.sub(r"^extra_recovery_keys=.*$", "extra_recovery_keys=",
                                   misc.read_text(), flags=re.MULTILINE))

        # Releasetools scans PRODUCT/apex even when product is inside system.
        product = target / "PRODUCT"
        product.mkdir()
        (product / "apex").symlink_to("../SYSTEM/product/apex")
        run("add_img_to_target_files", "-p", HOST, "--add_missing", target)
        if args.gapps is not None and b"com.google.android.gmssystem" not in (target / "META/apex_info.pb").read_bytes():
            raise ValueError("Google Play services APEX missing from target metadata")

        target_zip = temp / "target_files.zip"
        run("soong_zip", "-L", "0", "-d", "-C", target, "-D", target, "-o", target_zip)
        package_key = ANDROID / "build/make/target/product/security/testkey"
        if not args.test_keys:
            release_keys.generate(target, keys)
            sign_args = ["-o", "-p", str(HOST)]
            for source, dest in release_keys.certificate_mappings(target, keys).items():
                sign_args.extend(["-k", f"{source}={dest}"])
            for name, dest in release_keys.payload_mappings(target, keys).items():
                sign_args.extend(["--extra_apex_payload_key", f"{name}={dest}"])
            sign_args.extend(["--avb_vbmeta_key", str(keys / "avb.pem"),
                              "--avb_vbmeta_algorithm", "SHA256_RSA4096"])
            if "build_type=userdebug\n" in (target / "META/misc_info.txt").read_text():
                sign_args.append("--allow_gsi_debug_sepolicy")
            signed_zip = temp / "signed-target_files.zip"
            run("sign_target_files_apks", *sign_args, target_zip, signed_zip)
            target_zip = signed_zip
            package_key = keys / "releasekey"

        images = temp / "verify"
        images.mkdir()
        with zipfile.ZipFile(target_zip) as archive:
            for image in ("boot", "dtbo", "system", "vendor", "vbmeta"):
                with archive.open(f"IMAGES/{image}.img") as source, \
                        (images / f"{image}.img").open("wb") as dest:
                    shutil.copyfileobj(source, dest)
            props = archive.read("SYSTEM/product/etc/build.prop").decode()
            if f"ro.lineage.version={version}\n" not in props:
                raise ValueError("Packaged version does not match the OTA name")
            expected_tag = "test-keys" if args.test_keys else "release-keys"
            if f"ro.build.tags={expected_tag}\n" not in archive.read("SYSTEM/build.prop").decode():
                raise ValueError(f"Expected {expected_tag} in signed target files")
        vbmeta = run("avbtool", "info_image", "--image", images / "vbmeta.img", capture_output=True)
        if not re.search(r"^Flags:\s+0$", vbmeta.stdout, re.MULTILINE):
            raise ValueError("Expected AVB with verification and hashtrees enabled")
        run("avbtool", "verify_image", "--image", images / "vbmeta.img", "--key",
            (ANDROID / "external/avb/test/data/testkey_rsa4096.pem"
             if args.test_keys else keys / "avb.pem"))
        if args.gapps is not None:
            run("host_init_verifier", target / "SYSTEM/product/etc/init/gapps.rc")
        ota = temp / final_ota.name
        run("ota_from_target_files", "-p", HOST, "-k", package_key, target_zip, ota)
        with zipfile.ZipFile(ota) as archive:
            bad_entry = archive.testzip()
            if bad_entry is not None:
                raise ValueError(f"Bad OTA ZIP member: {bad_entry}")
        verify_ota(ota, Path(f"{package_key}.x509.pem"))
        digest = sha256(ota)
        ota.replace(final_ota)
        final_ota.with_suffix(".zip.sha256sum").write_text(f"{digest}  {final_ota.name}\n")
        print(f"Built {final_ota}", flush=True)


if __name__ == "__main__":
    main()
