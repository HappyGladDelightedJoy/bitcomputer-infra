from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TerraformLayoutTests(unittest.TestCase):
    def test_single_dr_state_separates_pilot_light_and_activation_by_number(self):
        names = {path.name for path in (ROOT / "environments" / "dr").glob("*.tf")}
        expected = {
            "30-pilot-network.tf",
            "31-pilot-security.tf",
            "32-pilot-vpn.tf",
            "33-pilot-sql.tf",
            "34-pilot-dms.tf",
            "60-activation-data.tf",
            "70-activation-platform.tf",
            "80-activation-gitops.tf",
            "90-activation-app.tf",
            "95-outputs.tf",
        }
        self.assertLessEqual(expected, names)
        self.assertNotIn("30-modules.tf", names)

    def test_data_modules_are_split_by_lifecycle(self):
        modules = {path.name for path in (ROOT / "modules").iterdir() if path.is_dir()}
        self.assertLessEqual({"30-sql", "35-dms", "65-redis", "66-filestore"}, modules)
        self.assertNotIn("30-data", modules)

    def test_dms_replaces_native_external_replica(self):
        source = "\n".join(path.read_text(encoding="utf-8") for path in ROOT.rglob("*.tf"))
        self.assertIn('resource "google_database_migration_service_migration_job"', source)
        self.assertRegex(source, r'type\s*=\s*"CONTINUOUS"')
        self.assertRegex(source, r"desired_state\s*=\s*var[.]desired_state")
        self.assertNotIn('resource "google_sql_source_representation_instance"', source)
        self.assertNotIn("master_instance_name", source)

    def test_cloud_sql_retains_full_row_binlogs_for_failback(self):
        source = (ROOT / "modules" / "30-sql" / "10-sql.tf").read_text(encoding="utf-8")
        self.assertIn('name  = "binlog_row_image"', source)
        self.assertIn('value = "full"', source)
        self.assertIn('name  = "binlog_expire_logs_seconds"', source)
        self.assertIn('transaction_log_retention_days = var.transaction_log_retention_days', source)

    def test_strict_pilot_light_and_activation_profiles_are_explicit(self):
        deployment = ROOT / "deployment" / "dr"
        pilot = (deployment / "pilot-light.tfvars.example").read_text(encoding="utf-8")
        active = (deployment / "activation.tfvars.example").read_text(encoding="utf-8")
        for setting in ("bastion_enabled", "edge_enabled", "redis_enabled", "filestore_enabled", "gitops_enabled"):
            self.assertRegex(pilot, rf"(?m)^{setting}\s*=\s*false$")
            self.assertRegex(active, rf"(?m)^{setting}\s*=\s*true$")
        self.assertNotIn("google_container_cluster", "\n".join(path.read_text(encoding="utf-8") for path in ROOT.rglob("*.tf")))


if __name__ == "__main__":
    unittest.main()
