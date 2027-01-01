#!/usr/bin/env python3
"""Adapt pinned stock MotorService and ANT prebuilts for the current framework."""

import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile


MOTOR = Path("vendor/asus/I01WD-blobs/proprietary/system/priv-app/MotorService/MotorService.apk")
ANT = Path("vendor/asus/I01WD-blobs/proprietary/system_ext/app/AntHalService-Soong/AntHalService-Soong.apk")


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
    if count != 9:
        raise SystemExit(f"Expected nine receiver registrations, found {count}")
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
    const v2, 0x7f090095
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


def adapt_ant(smali):
    service = smali / "com/dsi/ant/server/AntService.smali"
    replace_once(service, r"(?m)^(\.method public onCreate\(\)V\n)    \.registers 3$",
                 r"\1    .registers 4")
    text = service.read_text()
    old = ("    invoke-virtual {p0, v1, v0}, Landroid/app/Service;"
           "->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;)"
           "Landroid/content/Intent;")
    # Preserve the legacy exported behavior for cross-process ANT and Bluetooth broadcasts.
    new = ("    const/4 v2, 0x2\n\n"
           "    invoke-virtual {p0, v1, v0, v2}, Landroid/app/Service;"
           "->registerReceiver(Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;I)"
           "Landroid/content/Intent;")
    if text.count(old) != 2:
        raise SystemExit("Expected two ANT receiver registrations")
    service.write_text(text.replace(old, new))


def axml_strings(data, pool):
    count, _, flags, start = struct.unpack_from("<IIII", data, pool + 8)
    utf8 = flags & 0x100
    strings = []
    for i in range(count):
        pos = pool + start + struct.unpack_from("<I", data, pool + 28 + 4 * i)[0]
        if utf8:
            pos += 2 if data[pos] & 0x80 else 1
            length = data[pos]
            if length & 0x80:
                length = ((length & 0x7f) << 8) | data[pos + 1]
                pos += 1
            strings.append(data[pos + 1:pos + 1 + length].decode())
        else:
            length = struct.unpack_from("<H", data, pos)[0]
            if length & 0x8000:
                length = ((length & 0x7fff) << 16) | struct.unpack_from("<H", data, pos + 2)[0]
                pos += 2
            strings.append(data[pos + 2:pos + 2 + 2 * length].decode("utf-16-le"))
    return strings


def adapt_ant_manifest(manifest):
    # ANT Radio Service has no UI to request the runtime permission, so make it install-time.
    data = bytearray(manifest)
    strings = resources = None
    sites = []
    pos = struct.unpack_from("<H", data, 2)[0]
    while pos < len(data):
        kind, header, size = struct.unpack_from("<HHI", data, pos)
        if kind == 0x0001:
            strings = axml_strings(data, pos)
        elif kind == 0x0180:
            resources = struct.unpack_from(f"<{(size - header) // 4}I", data, pos + header)
        elif kind == 0x0102 and strings[struct.unpack_from("<I", data, pos + 20)[0]] == "permission":
            start, attr_size, count = struct.unpack_from("<HHH", data, pos + 24)
            attrs = {}
            for i in range(count):
                attr = pos + 16 + start + i * attr_size
                name, raw = struct.unpack_from("<II", data, attr + 4)
                if name < len(resources):
                    attrs[resources[name]] = (attr, raw)
            if strings[attrs[0x01010003][1]] == "com.dsi.ant.permission.ANTRADIO":
                sites.append(attrs[0x01010009][0])
        pos += size
    if len(sites) != 1:
        raise SystemExit(f"Expected one ANTRADIO permission definition, found {len(sites)}")
    data_type, value = struct.unpack_from("<BI", data, sites[0] + 15)
    if (data_type, value) != (0x11, 1):
        raise SystemExit("ANTRADIO is not the expected dangerous permission")
    struct.pack_into("<I", data, sites[0] + 16, 0)
    return bytes(data)


def verify_code(dex, work, expected, label):
    # DEX layout varies with assembly order. Compare all disassembled classes instead.
    check = work / "check"
    subprocess.run(["smali-baksmali", "d", "--api", "29", dex, "-o", check], check=True)
    digest = hashlib.sha256()
    for path in sorted(check.rglob("*.smali")):
        digest.update(path.relative_to(check).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    if digest.hexdigest() != expected:
        raise SystemExit(f"{label} code differs from the expected stock adaptation")


def keep_entry(name):
    return name != "classes.dex" and not re.fullmatch(r"META-INF/(MANIFEST\.MF|CERT\.(SF|RSA))", name)


def prepare(apk, original, adapted_code, adapt_code, label, manifest=None):
    with tempfile.TemporaryDirectory(dir=apk.parent) as scratch:
        work = Path(scratch)
        if hashlib.sha256(apk.read_bytes()).hexdigest() != original:
            raise SystemExit(f"Expected the original {label} APK extracted from the pinned stock firmware")
        smali = work / "smali"
        dex = work / "classes.dex"
        subprocess.run(["smali-baksmali", "d", "--api", "29", apk, "-o", smali], check=True)
        adapt_code(smali)
        subprocess.run(["android-smali", "a", smali, "--api", "29", "-j", "1", "-o", dex], check=True)
        verify_code(dex, work, adapted_code, label)
        with zipfile.ZipFile(apk) as src, zipfile.ZipFile(work / "input.apk", "w") as dest:
            for entry in src.infolist():
                if entry.filename == "classes.dex":
                    dest.write(dex, "classes.dex", compress_type=zipfile.ZIP_STORED)
                elif manifest and entry.filename == "AndroidManifest.xml":
                    adapt_manifest, adapted_manifest = manifest
                    data = adapt_manifest(src.read(entry))
                    if hashlib.sha256(data).hexdigest() != adapted_manifest:
                        raise SystemExit(f"{label} manifest differs from the expected stock adaptation")
                    dest.writestr(entry, data)
                elif keep_entry(entry.filename):
                    dest.writestr(entry, src.read(entry))
        result = work / apk.name
        subprocess.run(["zipalign", "-p", "4", work / "input.apk", result], check=True)
        subprocess.run(["zipalign", "-c", "-p", "4", result], check=True)
        result.replace(apk)
    print(f"{label}: verified stock adaptation; ready for platform signing by Soong")


def main():
    prepare(MOTOR,
            "4f06485579382f2aa13b4f4536f04e73fbf2a0f8f6d8220b71100c48c35a6826",
            "1cb3f42f175a98cc72c1ed3d81ef6aad14f81d9912e6e28c3d6ed186b0de2eaa",
            adapt, "MotorService")
    prepare(ANT,
            "9c3e9151e783eda0457f6a90ce1a6293072e7e172d56a9054ab56c421d0a39b3",
            "feb994ee31020fae64a9dc0b93a395b7f2ee5e9062aaac572be1fc0514c11890",
            adapt_ant, "AntHalService",
            (adapt_ant_manifest, "da5c26e72480e9c01cedee80bb594845aa319e9f2a078a94f68b3b45e5bd2fdc"))


if __name__ == "__main__":
    main()
