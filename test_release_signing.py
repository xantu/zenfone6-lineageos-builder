import importlib.util
from pathlib import Path
import tempfile
import unittest

import release_keys


spec = importlib.util.spec_from_file_location("package_rom", Path(__file__).with_name("integrate-gapps.py"))
package_rom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package_rom)


class ReleaseSigningTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_versions_and_unexpected_base(self):
        props = self.root / "SYSTEM/product/etc/build.prop"
        props.parent.mkdir(parents=True)
        base = "24.0-20270101-UNOFFICIAL-xantu-I01WD"
        original = (f"ro.lineage.version={base}\n"
                    "ro.lineage.display.version=24-20270101-UNOFFICIAL-xantu-I01WD\n")
        for suffix in ("", "-gapps"):
            props.write_text(original)
            version = "24.0-20270101-xantu-UNOFFICIAL" + suffix
            package_rom.set_version(self.root, base, version)
            self.assertIn(f"ro.lineage.version={version}\n", props.read_text())
            self.assertIn(f"ro.lineage.display.version=24-20270101-xantu-UNOFFICIAL{suffix}\n",
                          props.read_text())
        with self.assertRaisesRegex(ValueError, "Unexpected base build"):
            package_rom.set_version(self.root, "wrong-base", "wrong-version")
        self.assertIn(version, props.read_text())

    def test_key_reuse_and_incomplete_pair_is_not_replaced(self):
        prefix = self.root / "keys/releasekey"
        release_keys.ensure_certificate(prefix)
        before = {file: file.read_bytes() for file in prefix.parent.iterdir()}
        release_keys.ensure_certificate(prefix)
        self.assertEqual(before, {file: file.read_bytes() for file in prefix.parent.iterdir()})
        private = Path(f"{prefix}.pk8")
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        Path(f"{prefix}.x509.pem").unlink()
        with self.assertRaisesRegex(ValueError, "Incomplete key pair"):
            release_keys.ensure_certificate(prefix)
        self.assertEqual(private.read_bytes(), before[private])

    def test_apex_and_presigned_key_mappings(self):
        meta = self.root / "META"
        meta.mkdir()
        (meta / "apkcerts.txt").write_text(
            'name="App.apk" certificate="build/make/target/product/security/platform.x509.pem"\n'
            'name="Google.apk" certificate="PRESIGNED"\n')
        (meta / "apexkeys.txt").write_text(
            'name="runtime.apex" private_key="bionic/apex/runtime.pem" '
            'container_certificate="bionic/apex/runtime.x509.pem"\n'
            'name="Google.apex" private_key="PRESIGNED" container_certificate="PRESIGNED"\n')
        keys = self.root / "keys"
        certificates = release_keys.certificate_mappings(self.root, keys)
        self.assertEqual(certificates["bionic/apex/runtime"], keys / "certs/bionic/apex/runtime")
        self.assertEqual(certificates["build/make/target/product/security/testkey"], keys / "releasekey")
        self.assertNotIn("PRESIGNED", certificates)
        self.assertEqual(release_keys.payload_mappings(self.root, keys),
                         {"runtime.apex": keys / "apex/bionic/apex/runtime.pem"})
        with self.assertRaisesRegex(ValueError, "Unsafe signing key path"):
            release_keys.key_path(keys, "certs", "../escape")


if __name__ == "__main__":
    unittest.main()
