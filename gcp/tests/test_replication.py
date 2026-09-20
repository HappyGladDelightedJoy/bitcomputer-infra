"""Offline contract tests: no cloud or database dependencies."""
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "replication.py"


def valid_input():
    return {
        "project": "example-dr", "replica": "dr-replica", "source": "aws-source",
        "rds_endpoint": "db.abc.ap-northeast-2.rds.amazonaws.com",
        "source_host": "10.20.1.7", "aws_cidrs": ["10.20.0.0/16"],
        "psa_cidr": "10.90.0.0/16", "databases": ["bitcomputer"],
        "method": "managed_import", "required_retention_hours": 48,
        "evidence": {
            "project": "example-dr", "replica": "dr-replica", "source": "aws-source",
            "replica_master": "aws-source", "source_host": "10.20.1.7",
            "rds_endpoint": "db.abc.ap-northeast-2.rds.amazonaws.com",
            "resolved_ipv4": ["10.20.1.7"], "aws_cidrs": ["10.20.0.0/16"],
            "psa_cidr": "10.90.0.0/16", "source_selected_databases": ["bitcomputer"],
            "source_scope_verified": True, "all_user_databases_confirmed": False,
            "user_database_inventory": ["bitcomputer"], "binlog_format": "ROW", "log_bin": True,
            "backup_retention_days": 7, "binlog_retention_hours": 72, "gtid_mode": "OFF",
            "privileges": ["REPLICATION SLAVE", "EXECUTE", "SELECT", "SHOW VIEW",
                           "REPLICATION CLIENT", "RELOAD", "TRIGGER", "LOCK TABLES"],
            "tls_trust_verified": True, "vpn_forward_verified": True,
            "vpn_return_psa_verified": True, "firewall_3306_verified": True,
            "version_compatible": True, "external_replica_configured": True,
            "target_empty": True, "replication_not_started": True,
            "dump_prepared": False,
        },
    }


class ReplicationTests(unittest.TestCase):
    def run_plan(self, data, extra=()):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            source = root / "input.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), "--input", str(source),
                                     "--output", str(root / "plan"), *extra],
                                    capture_output=True, text=True)
            files = {p.name: json.loads(p.read_text(encoding="utf-8"))
                     for p in (root / "plan").glob("*.json")}
            return result, files

    def assert_rejected(self, data, extra=()):
        result, files = self.run_plan(data, extra)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(files, {})
        self.assertEqual(json.loads(result.stderr)["status"], "rejected")
        self.assertNotIn("SECRET-CANARY", result.stdout + result.stderr)

    def test_managed_import_without_gtid_produces_safe_api_bodies(self):
        result, files = self.run_plan(valid_input())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(files["startExternalSync.json"],
                         {"syncMode": "ONLINE", "skipVerification": False})
        self.assertEqual(files["verifyExternalSyncSettings.json"], {
            "syncMode": "ONLINE", "verifyConnectionOnly": False,
            "verifyReplicationOnly": False, "selectedObjects": [{"database": "bitcomputer"}]})
        self.assertIn("/v1/projects/example-dr/instances/dr-replica/startExternalSync",
                      files["plan.json"]["start_url"])
        self.assertFalse(files["plan.json"]["live_readiness_verified"])
        self.assertTrue(files["plan.json"]["warnings"])

    def test_missing_or_unverified_evidence_blocks_artifacts(self):
        for field in valid_input()["evidence"]:
            data = valid_input()
            del data["evidence"][field]
            with self.subTest(field=field):
                self.assert_rejected(data)
        data = valid_input()
        data["evidence"]["tls_trust_verified"] = None
        self.assert_rejected(data)

    def test_identity_and_network_scope_must_match(self):
        for field in ("project", "replica", "source", "replica_master", "source_host",
                      "rds_endpoint", "psa_cidr", "aws_cidrs"):
            data = valid_input()
            data["evidence"][field] = "SECRET-CANARY"
            with self.subTest(field=field):
                self.assert_rejected(data)

    def test_dns_and_private_aws_ip_are_checked(self):
        for ip in ("10.21.1.7", "8.8.8.8", "::1", "SECRET-CANARY"):
            data = valid_input()
            data["source_host"] = data["evidence"]["source_host"] = ip
            data["evidence"]["resolved_ipv4"] = [ip]
            self.assert_rejected(data)
        data = valid_input()
        data["evidence"]["resolved_ipv4"] = ["10.20.1.8"]
        self.assert_rejected(data)

    def test_psa_overlap_is_rejected(self):
        data = valid_input()
        data["psa_cidr"] = data["evidence"]["psa_cidr"] = "10.20.0.0/16"
        self.assert_rejected(data)

    def test_binlog_backup_retention_and_privileges(self):
        for field, value in (("log_bin", False), ("binlog_format", "MIXED"), ("backup_retention_days", 0),
                             ("binlog_retention_hours", 47), ("privileges", ["REPLICATION SLAVE"])):
            data = valid_input()
            data["evidence"][field] = value
            self.assert_rejected(data)

    def test_each_required_readiness_statement_is_checked(self):
        for field in ("tls_trust_verified", "vpn_forward_verified", "vpn_return_psa_verified",
                      "firewall_3306_verified", "version_compatible", "external_replica_configured",
                      "target_empty", "replication_not_started", "source_scope_verified"):
            data = valid_input()
            data["evidence"][field] = False
            self.assert_rejected(data)

    def test_dump_method_requires_gtid_and_prepared_initial_data(self):
        data = valid_input()
        data["method"] = "dump_file"
        self.assert_rejected(data)
        data["evidence"]["gtid_mode"] = "ON"
        self.assert_rejected(data)
        data["evidence"]["dump_prepared"] = True
        result, _ = self.run_plan(data)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_verify_selection_cannot_configure_actual_source_scope(self):
        data = valid_input()
        data["evidence"]["source_selected_databases"] = []
        self.assert_rejected(data)
        data["evidence"]["all_user_databases_confirmed"] = True
        result, files = self.run_plan(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("selectedObjects", files["verifyExternalSyncSettings.json"])
        data["evidence"]["user_database_inventory"] = ["bitcomputer", "other"]
        self.assert_rejected(data)

    def test_sql_identifiers_and_unknown_fields_are_rejected_without_echo(self):
        for name in ("db_name", "db%", "db,other", "db;SECRET-CANARY"):
            data = valid_input()
            data["databases"] = [name]
            self.assert_rejected(data)
        for field in ("password", "token", "activate", "overwrite", "skipVerification"):
            data = valid_input()
            data[field] = "SECRET-CANARY"
            self.assert_rejected(data)
        data = valid_input()
        data["evidence"]["password"] = "SECRET-CANARY"
        self.assert_rejected(data)

    def test_execute_or_write_actions_are_not_available(self):
        self.assert_rejected(valid_input(), ("--execute", "SECRET-CANARY"))

    def test_errors_do_not_echo_input_path_or_malformed_json(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--input", "SECRET-CANARY",
                                 "--output", "unused"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("SECRET-CANARY", result.stderr + result.stdout)

    def test_dump_file_accepts_replication_only_privileges(self):
        data = valid_input()
        data["method"] = "dump_file"
        data["evidence"].update(gtid_mode="ON", dump_prepared=True,
                                privileges=["REPLICATION SLAVE", "EXECUTE"])
        result, _ = self.run_plan(data)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "input.json"
            source.write_text(json.dumps(valid_input()), encoding="utf-8")
            marker = Path(root) / "startExternalSync.json"
            marker.write_text("existing", encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), "--input", str(source),
                                     "--output", root], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(marker.read_text(encoding="utf-8"), "existing")

    def test_malformed_json_and_network_path_are_safely_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "input.json"
            source.write_text('{"password":"SECRET-CANARY"', encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), "--input", str(source),
                                     "--output", str(Path(root) / "plan")], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("SECRET-CANARY", result.stdout + result.stderr)
        self.assert_rejected(valid_input(), ("--output", "//SECRET-CANARY/share"))

    def test_example_remains_unverified(self):
        example = SCRIPT.parent.parent / "deployment" / "replication-input.json.example"
        self.assert_rejected(json.loads(example.read_text(encoding="utf-8")))

    def test_project_id_longer_than_thirty_characters_is_rejected(self):
        data = valid_input()
        data["project"] = data["evidence"]["project"] = "p" * 31
        self.assert_rejected(data)

    def test_pure_path_guard_rejects_all_unc_and_device_prefixes(self):
        module = runpy.run_path(str(SCRIPT))
        self.assertIn("validate_local_path", module)
        for path in ("//host/share/input.json", r"\\host\share\input.json",
                     r"/\host/share/input.json", r"\/host/share/input.json",
                     r"\\?\C:\input.json", r"\\.\pipe\input",
                     r"/\?\UNC\host\share\input.json"):
            with self.subTest(path=path):
                with self.assertRaises(module["InvalidEvidence"]):
                    module["validate_local_path"](path)

    def test_pure_path_guard_accepts_local_path_forms(self):
        module = runpy.run_path(str(SCRIPT))
        self.assertIn("validate_local_path", module)
        for path in ("input.json", "plans/output", r"C:\plans\input.json", "C:/plans/input.json"):
            with self.subTest(path=path):
                module["validate_local_path"](path)


if __name__ == "__main__":
    unittest.main()
