import sys
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ConfigError
from failback_files import fenced, manifest, mapped_manifest, plan


class FailbackFileTests(unittest.TestCase):
    def test_plan_uses_read_only_source_and_final_delete(self):
        value = plan("10.80.0.10", "emr_files", "10.0.20.10", "final")
        self.assertIn("ro,nosuid,nodev", value["source_mount"])
        self.assertTrue(all("--delete" in command for command in value["copies"]))
        self.assertEqual(value["target"], "10.0.20.10:/")

    def test_public_target_is_rejected(self):
        with self.assertRaises(ConfigError):
            plan("10.80.0.10", "emr_files", "8.8.8.8", "precopy")

    def test_manifest_changes_with_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "images" / "a.txt"
            path.parent.mkdir()
            path.write_text("one")
            before = manifest(directory)
            path.write_text("two")
            self.assertNotEqual(before["manifest_sha256"], manifest(directory)["manifest_sha256"])

    def test_mapped_manifest_ignores_unrelated_efs_directories(self):
        with tempfile.TemporaryDirectory() as source, tempfile.TemporaryDirectory() as target:
            for root in (Path(source), Path(target)):
                for name in ("images", "certificates"):
                    path = root / name / "item.txt"
                    path.parent.mkdir()
                    path.write_text(name)
            unrelated = Path(target) / "pvc-dynamic" / "cache.bin"
            unrelated.parent.mkdir()
            unrelated.write_text("must not affect failback validation")
            self.assertEqual(mapped_manifest(source), mapped_manifest(target))

    def test_final_copy_requires_a_fresh_write_fence_for_the_project(self):
        now = datetime(2026, 9, 22, 0, 30, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            value = {"schema_version": 1, "direction": "failback", "project_id": "emr-dr",
                     "checks": {"source_write_fenced": {"passed": True,
                                "observed_at": "2026-09-22T00:00:00Z", "evidence": "argo/appEnabled=false"}}}
            path.write_text(json.dumps(value))
            fenced(path, "emr-dr", now)
            value["checks"]["source_write_fenced"]["observed_at"] = "2026-09-21T20:00:00Z"
            path.write_text(json.dumps(value))
            with self.assertRaises(ConfigError):
                fenced(path, "emr-dr", now)


if __name__ == "__main__":
    unittest.main()
