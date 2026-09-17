#!/usr/bin/env python3
"""Build/check the reviewed, dependency-free Lambda archive without AWS access.

Run from any directory. Check mode never writes; source changes require an explicit
rebuild and a reviewed ZIP diff. Store bytes without compression so zlib versions
cannot change the artifact; normalize checkout newlines and fix ZIP metadata.
"""
import argparse
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "modules/60-observability/assets/edge_log_sanitizer.py"
ARCHIVE = SOURCE.with_suffix(".zip")


def archive_bytes(source):
    content = source.replace(b"\r\n", b"\n")
    entry = zipfile.ZipInfo("edge_log_sanitizer.py", date_time=(2026, 9, 17, 0, 0, 0))
    entry.create_system = 3
    entry.external_attr = 0o100644 << 16
    entry.compress_type = zipfile.ZIP_STORED
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(entry, content)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed ZIP differs from source")
    args = parser.parse_args()
    expected = archive_bytes(SOURCE.read_bytes())
    if args.check:
        if not ARCHIVE.exists() or ARCHIVE.read_bytes() != expected:
            print("Sanitizer ZIP is missing/stale; run python scripts/package_edge_log_sanitizer.py", file=sys.stderr)
            return 1
        print("PASS: sanitizer ZIP matches the reviewed source")
        return 0
    ARCHIVE.write_bytes(expected)
    print("Wrote modules/60-observability/assets/edge_log_sanitizer.zip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
