import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ConfigError, write_json
from handoff import build_config
from fixtures import DEPLOYMENT, HANDOFF


class HandoffTests(unittest.TestCase):
    def test_only_registered_fields_reach_operational_config(self):
        raw = copy.deepcopy(HANDOFF)
        raw["password"] = "never-export-this"
        raw["redis"]["auth_string"] = "never-export-this"
        raw["secrets"]["value"] = "never-export-this"
        result = build_config({"handoff": {"value": raw, "sensitive": False}, "db_password": {"value": "never-export-this", "sensitive": True}}, DEPLOYMENT)
        self.assertNotIn("never-export-this", json.dumps(result))
        self.assertEqual(result["infrastructure"]["artifact_registry"]["charts"], "asia-northeast3-docker.pkg.dev/emr-dr-example/emr-charts")
        self.assertEqual(result["cluster"]["active_nodes_per_zone"], 1)

    def test_wrong_project_is_rejected_before_writing(self):
        deployment = copy.deepcopy(DEPLOYMENT)
        deployment["project_id"] = "another-project"
        with self.assertRaisesRegex(ConfigError, "project"):
            build_config({"handoff": {"value": HANDOFF}}, deployment)

    def test_missing_handoff_never_falls_back_to_other_outputs(self):
        with self.assertRaises(ConfigError):
            build_config({"password": {"value": "secret"}}, DEPLOYMENT)

    def test_foreign_network_is_rejected(self):
        raw = copy.deepcopy(HANDOFF)
        raw["network"] = "projects/another-project/global/networks/emr-platform-dr-vpc"
        with self.assertRaises(ConfigError):
            build_config({"handoff": {"value": raw}}, DEPLOYMENT)

    def test_bastion_public_ip_is_rejected(self):
        raw = copy.deepcopy(HANDOFF)
        raw["bastion"]["private_ip"] = "8.8.8.8"
        with self.assertRaises(ConfigError):
            build_config({"handoff": {"value": raw}}, DEPLOYMENT)

    def test_zones_must_belong_to_the_selected_region(self):
        deployment = copy.deepcopy(DEPLOYMENT)
        deployment["cluster"]["node_locations"] = ["us-central1-a"]
        with self.assertRaises(ConfigError):
            build_config({"handoff": {"value": HANDOFF}}, deployment)

    def test_booleans_and_negative_counts_are_not_node_counts(self):
        for invalid in (True, -1, 0, "1"):
            deployment = copy.deepcopy(DEPLOYMENT)
            deployment["cluster"]["active_nodes_per_zone"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ConfigError):
                build_config({"handoff": {"value": HANDOFF}}, deployment)

    def test_optional_data_resources_can_be_absent(self):
        raw = copy.deepcopy(HANDOFF)
        raw.update(sql=None, redis=None, filestore=None)
        self.assertIsNone(build_config({"handoff": {"value": raw}}, DEPLOYMENT)["infrastructure"]["sql"])

    def test_existing_file_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cluster.json"
            path.write_text("old", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_json(path, {"new": True})
            self.assertEqual(path.read_text(), "old")

    def test_utf8_document_is_round_trippable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cluster.json"
            write_json(path, {"label": "진료"})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"label": "진료"})


if __name__ == "__main__":
    unittest.main()
