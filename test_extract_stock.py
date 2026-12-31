import contextlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


spec = importlib.util.spec_from_file_location("extract_stock", Path(__file__).with_name("extract-stock.py"))
extract_stock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extract_stock)


class StockExtractionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.previous_cwd = Path.cwd()
        self.addCleanup(os.chdir, self.previous_cwd)
        os.chdir(self.temp.name)
        device = Path("device/asus/I01WD")
        device.mkdir(parents=True)
        self.stock_list = device / "proprietary-files-stock-system.txt"
        self.stock_list.write_text("system/etc/example.xml\n")
        extractor = device / "extract-vendor-blobs.py"
        extractor.write_text(
            "#!/usr/bin/env python3\n"
            "import os\n"
            "from pathlib import Path\n"
            "stage = Path(os.environ['I01WD_VENDOR_STAGE'])\n"
            "(stage / 'proprietary/system/etc').mkdir(parents=True)\n"
            "(stage / 'proprietary/system/etc/example.xml').write_text('stock')\n"
            "for name in ('Android.bp', 'Android.mk', 'I01WD-blobs-vendor.mk', 'BoardConfigVendor.mk'):\n"
            "    (stage / name).write_text('generated')\n"
        )
        extractor.chmod(0o755)
        self.output = Path("vendor/asus/I01WD-blobs")

    def extract(self):
        with mock.patch.object(extract_stock, "verify"), \
             mock.patch.object(extract_stock, "extract_stock"), \
             mock.patch("sys.argv", ["extract-stock.py", "stock.zip"]), \
             contextlib.redirect_stdout(io.StringIO()):
            extract_stock.main()

    def test_fresh_and_reused_cache(self):
        self.extract()
        example = self.output / "proprietary/system/etc/example.xml"
        self.assertEqual(example.read_text(), "stock")
        timestamp = example.stat().st_mtime_ns
        (self.output / "stale").write_text("obsolete")
        sibling = self.output.parent / "keep"
        sibling.write_text("untouched")

        self.extract()

        self.assertEqual(example.stat().st_mtime_ns, timestamp)
        self.assertFalse((self.output / "stale").exists())
        self.assertEqual(sibling.read_text(), "untouched")

    def test_missing_stock_input_preserves_previous_output(self):
        self.extract()
        example = self.output / "proprietary/system/etc/example.xml"
        self.stock_list.write_text("system/etc/missing.xml\n")

        with self.assertRaisesRegex(SystemExit, "Missing stock system input"):
            self.extract()

        self.assertEqual(example.read_text(), "stock")


if __name__ == "__main__":
    unittest.main()
