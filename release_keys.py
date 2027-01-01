#!/usr/bin/env python3
"""Generate or validate persistent I01WD release keys from target-files metadata."""

import argparse
import os
from pathlib import Path, PurePosixPath
import shlex
import subprocess
import tempfile


SPECIAL = {"PRESIGNED", "EXTERNAL"}


def openssl(*args):
    return subprocess.run(["openssl", *map(str, args)], check=True,
                          stdout=subprocess.PIPE).stdout


def records(path):
    return [dict(token.split("=", 1) for token in shlex.split(line))
            for line in path.read_text().splitlines() if line.strip()]


def key_path(keys, kind, source):
    path = PurePosixPath(source)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe signing key path: {source}")
    return keys / kind / path


def certificate_mappings(target, keys):
    sources = set()
    for entry in records(target / "META/apkcerts.txt"):
        cert = entry["certificate"]
        if cert not in SPECIAL:
            sources.add(cert.removesuffix(".x509.pem"))
    for entry in records(target / "META/apexkeys.txt"):
        cert = entry["container_certificate"]
        if cert not in SPECIAL:
            sources.add(cert.removesuffix(".x509.pem"))
    # OTA signing is always the releasekey, even if no APK uses testkey.
    sources.add("build/make/target/product/security/testkey")
    return {source: (keys / "releasekey" if source.endswith("/testkey")
                     or source.endswith("/devkey") else key_path(keys, "certs", source))
            for source in sorted(sources)}


def payload_mappings(target, keys):
    return {entry["name"]: key_path(keys, "apex", entry["private_key"])
            for entry in records(target / "META/apexkeys.txt")
            if entry["container_certificate"] not in SPECIAL}


def ensure_certificate(prefix):
    cert = Path(f"{prefix}.x509.pem")
    private = Path(f"{prefix}.pk8")
    if cert.exists() != private.exists():
        raise ValueError(f"Incomplete key pair at {prefix}; restore it from backup")
    if not cert.exists():
        prefix.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=prefix.parent) as temp:
            temp = Path(temp)
            openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                    "-out", temp / "key.pem")
            openssl("req", "-new", "-x509", "-sha256", "-days", "10000",
                    "-key", temp / "key.pem", "-subj", "/CN=I01WD release signing/",
                    "-out", temp / "cert.pem")
            openssl("pkcs8", "-topk8", "-nocrypt", "-outform", "DER",
                    "-in", temp / "key.pem", "-out", temp / "key.pk8")
            (temp / "key.pk8").replace(private)
            (temp / "cert.pem").replace(cert)
    pub = openssl("pkey", "-inform", "DER", "-in", private, "-pubout")
    if pub != openssl("x509", "-in", cert, "-pubkey", "-noout"):
        raise ValueError(f"Certificate does not match private key at {prefix}")
    private.chmod(0o600)


def ensure_payload(path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            private = Path(temp) / "key.pem"
            openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:4096",
                    "-out", private)
            private.replace(path)
    openssl("pkey", "-in", path, "-check", "-noout")
    path.chmod(0o600)


def generate(target, keys):
    os.umask(0o077)
    keys.mkdir(parents=True, exist_ok=True, mode=0o700)
    keys.chmod(0o700)
    for prefix in set(certificate_mappings(target, keys).values()):
        ensure_certificate(prefix)
    for path in set(payload_mappings(target, keys).values()) | {keys / "avb.pem"}:
        ensure_payload(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path(
        "out/target/product/I01WD/obj/PACKAGING/target_files_intermediates/"
        "lineage_I01WD-target_files"))
    parser.add_argument("--keys", type=Path, required=True)
    args = parser.parse_args()
    generate(args.target, args.keys.resolve())
    print(f"Release keys ready at {args.keys}; back them up securely.")


if __name__ == "__main__":
    main()
