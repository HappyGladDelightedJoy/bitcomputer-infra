"""The reviewed source, not a stale or platform-dependent ZIP, must deploy."""
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/package_edge_log_sanitizer.py"
spec = importlib.util.spec_from_file_location("package_edge_log_sanitizer", SCRIPT)
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class PackageTests(unittest.TestCase):
    def test_archive_is_reproducible_across_checkout_newlines(self):
        unix = package.archive_bytes(b"# example\nprint('safe')\n")
        windows = package.archive_bytes(b"# example\r\nprint('safe')\r\n")
        self.assertEqual(unix, windows)
        with zipfile.ZipFile(io.BytesIO(unix)) as archive:
            self.assertEqual(archive.namelist(), ["edge_log_sanitizer.py"])
            entry = archive.infolist()[0]
            self.assertEqual(entry.date_time, (2026, 9, 17, 0, 0, 0))
            self.assertEqual(entry.create_system, 3)
            self.assertEqual(entry.compress_type, zipfile.ZIP_STORED)
            self.assertEqual(archive.read(entry), b"# example\nprint('safe')\n")

    def test_committed_archive_matches_current_source(self):
        source = ROOT / "modules/60-observability/assets/edge_log_sanitizer.py"
        archive = source.with_suffix(".zip")
        self.assertEqual(archive.read_bytes(), package.archive_bytes(source.read_bytes()))
        check = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)


if __name__ == "__main__":
    unittest.main()
