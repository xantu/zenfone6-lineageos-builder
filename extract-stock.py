#!/usr/bin/env python3
"""Prepare I01WD system and vendor inputs from ASUS WW-18.0610.2106.156."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zipfile


STOCK = "69b14a70b3daa3ee1bd0c66dd81da3847250f9df85ce5d7cf1fbc2705b6a1c01"
VENDOR = "c7cea1dce3c938d7158403a6b325ed677b99dfcd31e0ddcb404623074e2d7d58"
SYSTEM = "03991b46660f5b55284f4c8d6b72a92b03a5bd72ee206d76bf340e35fb8acabf"
HEADER = struct.Struct(">4sQQI")


def verify(path, expected):
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    if digest != expected:
        raise SystemExit(f"{path}: expected SHA-256 {expected}, got {digest}")


def dump_image(image, source, destination):
    # debugfs may return zero despite dump errors. Non-root chown failures are
    # expected because Android assigns ownership during image packaging. User
    # namespaces (rootless containers) report them as "Invalid argument".
    dump = subprocess.run(["debugfs", "-R", f"rdump {source} {destination}", image],
                          stderr=subprocess.PIPE, text=True, check=True)
    ownership = tuple(f"{command}: {error} while changing ownership of "
                      for command in ("rdump", "dump_file")
                      for error in ("Operation not permitted", "Invalid argument"))
    for line in dump.stderr.splitlines():
        if not line.startswith(("debugfs ", *ownership)):
            raise SystemExit(f"debugfs: {line}")


def extract_stock(stock, work):
    payload = work / "payload.bin"
    with zipfile.ZipFile(stock) as ota, ota.open("payload.bin") as src, payload.open("wb") as dst:
        magic, version, size, signature_size = HEADER.unpack(src.read(HEADER.size))
        if (magic, version, size, signature_size) != (b"CrAU", 2, 153384, 267):
            raise SystemExit("Unexpected ASUS payload header")
        manifest = src.read(size)
        # ASUS used protobuf field 15 for a literal before Android assigned it to
        # dynamic partitions. Normalize only the pinned OTA's temporary copy.
        marker = b"\x7a\x04ASUS"
        if manifest.count(marker) != 1:
            raise SystemExit("Unexpected ASUS payload manifest")
        manifest = manifest.replace(marker, b"")
        dst.write(HEADER.pack(magic, version, len(manifest), signature_size))
        dst.write(manifest)
        shutil.copyfileobj(src, dst, 1024 * 1024)

    subprocess.run(["prebuilts/extract-tools/linux-x86/bin/ota_extractor",
                    f"--payload={payload}", "--partitions=system,vendor", f"--output_dir={work}"],
                   check=True)
    image = work / "vendor.img"
    verify(image, VENDOR)
    vendor = work / "vendor"
    vendor.mkdir()
    dump_image(image, "/", vendor)

    image = work / "system.img"
    verify(image, SYSTEM)
    dump_image(image, "/system", work)
    if not (work / "system/system_ext").is_dir():
        raise SystemExit("Stock system dump is missing system_ext")
    for name in ("payload.bin", "vendor.img", "system.img"):
        (work / name).unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("--check-only", action="store_true", help="check the ZIP before source sync")
    args = parser.parse_args()
    verify(args.stock, STOCK)
    if args.check_only:
        return
    if not Path("device/asus/I01WD/extract-vendor-blobs.py").is_file():
        raise SystemExit("Run from the patched Android source root")
    out = Path("out")
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        work = Path(temp).resolve()
        if any(c.isspace() for c in str(work)):
            raise SystemExit("Use an Android build path without whitespace")
        extract_stock(args.stock, work)
        stage = work / "I01WD-blobs"
        subprocess.run(["./extract-vendor-blobs.py", work], cwd="device/asus/I01WD", check=True,
                       env=dict(os.environ, I01WD_VENDOR_STAGE=str(stage)))
        # ExtractUtils can report a missing file and return without writing makefiles.
        makefiles = ("Android.bp", "Android.mk", "I01WD-blobs-vendor.mk", "BoardConfigVendor.mk")
        if not all((stage / name).is_file() for name in makefiles):
            raise SystemExit("Incomplete vendor extraction; see extract-utils output above")
        stock_list = Path("device/asus/I01WD/proprietary-files-stock-system.txt")
        for line in stock_list.read_text().splitlines():
            path = line.strip()
            if not path or path.startswith("#"):
                continue
            path = path.removeprefix("-").split(";", 1)[0].split("|", 1)[0]
            if not (stage / "proprietary" / path).is_file():
                raise SystemExit(f"Missing stock system input: {path}")
        # Preserve the timestamps of identical inputs for incremental builds.
        Path("vendor/asus").mkdir(parents=True, exist_ok=True)
        subprocess.run(["rsync", "-rcp", "--delay-updates", "--delete-delay",
                        f"{stage}/", "vendor/asus/I01WD-blobs/"], check=True)
    print("ASUS WW-18.0610.2106.156: verified stock ZIP, system and vendor images; inputs generated")


if __name__ == "__main__":
    main()
