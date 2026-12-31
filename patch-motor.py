#!/usr/bin/env python3
"""Prepare the pinned MotorService prebuilt locally. Soong signs the result."""

import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile


APK = Path("vendor/asus/I01WD/proprietary/priv-app/MotorService/MotorService.apk")
ORIGINAL = "896712a578ddc270e1632ec482afe7285cc97481b273cef4a449586cc13976b1"
VIDEO1_CODE = "3588313269df1e845cea9e84a5d9234a40c38dc5298f4486e5c33a2855239d28"


def replace_once(path, pattern, replacement):
    text, count = re.subn(pattern, replacement, path.read_text())
    if count != 1:
        raise SystemExit(f"{path}: expected one matching site, found {count}")
    path.write_text(text)


def adapt(smali):
    motor = smali / "com/asus/motorservice"
    replace_once(motor / "t.smali", r"invoke-static \{\}, Landroid/security/KeyStore;->getApplicationContext",
                 "invoke-virtual {p1}, Landroid/content/Context;->getApplicationContext")
    count = 0
    for path in smali.rglob("*.smali"):
        text, hits = re.subn(
            r"invoke-virtual (\{[^}]+\}), Landroid/content/Context;->registerReceiver\(",
            r"invoke-static \1, Lcom/asus/motorservice/ReceiverCompat;->register(Landroid/content/Context;",
            path.read_text())
        if hits:
            path.write_text(text)
            count += hits
    if count != 8:
        raise SystemExit(f"Expected eight receiver registrations, found {count}")
    (motor / "ReceiverCompat.smali").write_bytes(Path(__file__).with_name("ReceiverCompat.smali").read_bytes())

    # Without the guard the bundled observer is never cached and leaks Binder proxies.
    for name in ("fa", "oa"):
        replace_once(smali / f"b/b/a/a/e/e/{name}.smali",
                     r"(?m)^    invoke-virtual .*ContentResolver;->registerContentObserver\(.*$",
                     r"""    :try_start_zf6
\g<0>
    :try_end_zf6
    .catch Ljava/lang/SecurityException; {:try_start_zf6 .. :try_end_zf6} :catch_zf6
    :catch_zf6""")

    # The ZenUI settings page doesn't exist. Keep the close action only.
    replace_once(motor / "r.smali",
                 r'(?s)    new-instance p1, Landroid/content/Intent;\s+const-string v0, '
                 r'"com.android.settings.action.FLIP_ADVANCED_SETTINGS".*?(?=    return-void)', "")
    replace_once(motor / "t.smali",
                 r"(?m)^    invoke-virtual \{v3, v2\}, Landroid/widget/FrameLayout;->setOnClickListener.*$",
                 r"""\g<0>
    const v2, 0x7f090092
    invoke-virtual {v3, v2}, Landroid/widget/FrameLayout;->findViewById(I)Landroid/view/View;
    move-result-object v2
    check-cast v2, Landroid/widget/ImageView;
    const v4, 0x01080038
    invoke-virtual {v2, v4}, Landroid/widget/ImageView;->setImageResource(I)V
    invoke-virtual {v3}, Landroid/widget/FrameLayout;->getContext()Landroid/content/Context;
    move-result-object v2
    const v4, 0x01040000
    invoke-virtual {v2, v4}, Landroid/content/Context;->getString(I)Ljava/lang/String;
    move-result-object v2
    invoke-virtual {v3, v2}, Landroid/widget/FrameLayout;->setContentDescription(Ljava/lang/CharSequence;)V""")


def verify_code(dex, work):
    # DEX layout varies with assembly order. Compare all disassembled classes instead.
    check = work / "check"
    subprocess.run(["smali-baksmali", "d", "--api", "29", dex, "-o", check], check=True)
    digest = hashlib.sha256()
    for path in sorted(check.rglob("*.smali")):
        digest.update(path.relative_to(check).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    if digest.hexdigest() != VIDEO1_CODE:
        raise SystemExit("MotorService code differs from the device-tested revision")


def keep_entry(name):
    return name != "classes.dex" and not re.fullmatch(r"META-INF/(MANIFEST\.MF|CERT\.(SF|RSA))", name)


def verify_existing(work):
    vendor = Path("vendor/asus")
    original = subprocess.check_output(["git", "-C", vendor, "show", f"HEAD:{APK.relative_to(vendor)}"])
    if hashlib.sha256(original).hexdigest() != ORIGINAL:
        raise SystemExit("Unexpected MotorService original in the vendor checkout")
    with zipfile.ZipFile(io.BytesIO(original)) as src, zipfile.ZipFile(APK) as current:
        # The original video1 adaptation kept the original META-INF entries.
        unsigned = [name for name in src.namelist() if keep_entry(name)] + ["classes.dex"]
        if (sorted(current.namelist()) not in (sorted(unsigned), sorted(src.namelist()))
                or any(current.read(n) != src.read(n) for n in current.namelist() if n != "classes.dex")):
            raise SystemExit("Modified MotorService resources; refusing to overwrite the APK")
    verify_code(APK, work)
    subprocess.run(["zipalign", "-c", "-p", "4", APK], check=True)
    print("MotorService: verified existing adaptation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse", action="store_true", help="accept a verified previous adaptation")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=APK.parent) as scratch:
        work = Path(scratch)
        if hashlib.sha256(APK.read_bytes()).hexdigest() != ORIGINAL:
            if args.reuse:
                return verify_existing(work)
            raise SystemExit("Expected the original, unmodified MotorService.apk from the pinned vendor revision")
        smali = work / "smali"
        dex = work / "classes.dex"
        subprocess.run(["smali-baksmali", "d", "--api", "29", APK, "-o", smali], check=True)
        adapt(smali)
        subprocess.run(["android-smali", "a", smali, "--api", "29", "-j", "1", "-o", dex], check=True)
        verify_code(dex, work)
        with zipfile.ZipFile(APK) as src, zipfile.ZipFile(work / "input.apk", "w") as dest:
            for entry in src.infolist():
                if entry.filename == "classes.dex":
                    dest.write(dex, "classes.dex", compress_type=zipfile.ZIP_STORED)
                elif keep_entry(entry.filename):
                    dest.writestr(entry, src.read(entry))
        result = work / "MotorService.apk"
        subprocess.run(["zipalign", "-p", "4", work / "input.apk", result], check=True)
        subprocess.run(["zipalign", "-c", "-p", "4", result], check=True)
        result.replace(APK)
    print("MotorService: verified video1 code; ready for platform signing by Soong")


if __name__ == "__main__":
    main()
