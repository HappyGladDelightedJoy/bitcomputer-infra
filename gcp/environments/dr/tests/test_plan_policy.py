import copy
"""Policy regression tests use planned values, not Terraform source text."""
import json
from pathlib import Path
import tempfile
import unittest

import check_plan_policy
from check_plan_policy import check, check_outputs, check_resource


def resource(kind, after):
    return {"type": kind, "address": f"{kind}.test", "change": {"after": after}}


class PlanPolicyTests(unittest.TestCase):
    def dms_start_checker(self):
        checker = getattr(check_plan_policy, "check_dms_start_plan", None)
        self.assertIsNotNone(checker, "DMS start plan checker is required")
        return checker

    def dms_promotion_checker(self):
        checker = getattr(check_plan_policy, "check_dms_promotion_plan", None)
        self.assertIsNotNone(checker, "DMS promotion reconciliation checker is required")
        return checker

    @staticmethod
    def plan_change(kind, address, before, after, actions=("update",)):
        return {
            "type": kind,
            "address": address,
            "change": {
                "actions": list(actions),
                "before": before,
                "after": after,
            },
        }

    @staticmethod
    def lifecycle_plan(changes, role, desired_state="RUNNING", sql_backup_enabled=None):
        changes = list(changes)
        sql_address = "module.sql.google_sql_database_instance.mysql[0]"
        if sql_backup_enabled is None:
            sql_backup_enabled = role == "primary"
        if not any(change.get("address") == sql_address for change in changes):
            sql = {
                "instance_type": "CLOUD_SQL_INSTANCE" if role == "primary" else "READ_REPLICA_INSTANCE",
                "master_instance_name": None if role == "primary" else "source-master",
                "settings": [{"backup_configuration": [{
                    "enabled": sql_backup_enabled,
                    "binary_log_enabled": True,
                    "retained_backups": 7,
                }]}],
            }
            changes.append(PlanPolicyTests.plan_change(
                "google_sql_database_instance", sql_address, sql, sql, ("no-op",),
            ))
        return {
            "resource_changes": changes,
            "planned_values": {
                "outputs": {
                    "handoff": {
                        "value": {
                            "sql": {"role": role},
                            "dms": {"desired_state": desired_state},
                        }
                    }
                }
            },
        }

    def test_dms_start_plan_allows_only_not_started_to_running(self):
        checker = self.dms_start_checker()
        address = "module.dms.google_database_migration_service_migration_job.continuous[0]"
        plan = self.lifecycle_plan([self.plan_change(
            "google_database_migration_service_migration_job", address,
            {"desired_state": "NOT_STARTED"}, {"desired_state": "RUNNING"},
        )], "replica")
        self.assertEqual(checker(plan), address)

    def test_dms_start_plan_rejects_cloud_sql_drift(self):
        checker = self.dms_start_checker()
        address = "module.dms.google_database_migration_service_migration_job.continuous[0]"
        plan = self.lifecycle_plan([
            self.plan_change(
                "google_database_migration_service_migration_job",
                address,
                {"desired_state": "NOT_STARTED"},
                {"desired_state": "RUNNING"},
            ),
            self.plan_change(
                "google_sql_database_instance",
                "module.sql.google_sql_database_instance.mysql[0]",
                {
                    "instance_type": "READ_REPLICA_INSTANCE",
                    "master_instance_name": "source-master",
                    "settings": [{"tier": "db-custom-2-7680", "backup_configuration": [{
                        "enabled": False, "binary_log_enabled": True,
                    }]}],
                },
                {
                    "instance_type": "READ_REPLICA_INSTANCE",
                    "master_instance_name": "source-master",
                    "settings": [{"tier": "db-custom-4-15360", "backup_configuration": [{
                        "enabled": False, "binary_log_enabled": True,
                    }]}],
                },
            ),
        ], "replica")
        with self.assertRaisesRegex(ValueError, "Cloud SQL replica"):
            checker(plan)

    def test_dms_start_plan_rejects_other_dms_argument_change(self):
        checker = self.dms_start_checker()
        address = "module.dms.google_database_migration_service_migration_job.continuous[0]"
        change = self.plan_change(
            "google_database_migration_service_migration_job", address,
            {"desired_state": "NOT_STARTED", "display_name": "expected"},
            {"desired_state": "RUNNING", "display_name": "unexpected"},
        )
        with self.assertRaisesRegex(ValueError, "desired_state"):
            checker(self.lifecycle_plan([change], "replica"))

    def test_dms_start_plan_rejects_replace_delete_or_wrong_transition(self):
        checker = self.dms_start_checker()
        address = "module.dms.google_database_migration_service_migration_job.continuous[0]"
        cases = (
            self.plan_change(
                "google_database_migration_service_migration_job", address,
                {"desired_state": "NOT_STARTED"}, {"desired_state": "RUNNING"},
                ("delete", "create"),
            ),
            self.plan_change(
                "google_database_migration_service_migration_job", address,
                {"desired_state": "RUNNING"}, {"desired_state": "NOT_STARTED"},
            ),
        )
        for change in cases:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "DMS start"):
                checker(self.lifecycle_plan([change], "replica"))

    def test_dms_start_plan_requires_one_real_change(self):
        checker = self.dms_start_checker()
        with self.assertRaisesRegex(ValueError, "one DMS"):
            checker(self.lifecycle_plan([], "replica"))

    def test_dms_promotion_plan_allows_only_sql_backup_restore(self):
        checker = self.dms_promotion_checker()
        address = "module.sql.google_sql_database_instance.mysql[0]"
        before = {
            "name": "emr-platform-dr-mysql",
            "instance_type": "CLOUD_SQL_INSTANCE",
            "master_instance_name": None,
            "settings": [{"tier": "db-custom-2-7680", "backup_configuration": [{
                "enabled": False, "binary_log_enabled": True, "retained_backups": 7,
            }]}],
        }
        after = {
            "name": "emr-platform-dr-mysql",
            "instance_type": "CLOUD_SQL_INSTANCE",
            "master_instance_name": None,
            "settings": [{"tier": "db-custom-2-7680", "backup_configuration": [{
                "enabled": True, "binary_log_enabled": True, "retained_backups": 7,
            }]}],
        }
        plan = self.lifecycle_plan([self.plan_change(
            "google_sql_database_instance", address, before, after,
        )], "primary")
        self.assertEqual(checker(plan), address)

    def test_dms_promotion_restores_service_selected_backup_time(self):
        checker = self.dms_promotion_checker()
        before = {"instance_type": "CLOUD_SQL_INSTANCE", "master_instance_name": None, "settings": [{"backup_configuration": [{
            "enabled": True, "start_time": "00:31", "binary_log_enabled": True,
        }]}]}
        after = copy.deepcopy(before)
        after["settings"][0]["backup_configuration"][0]["start_time"] = "18:00"
        resource = {"address": check_plan_policy.SQL_INSTANCE_ADDRESS,
                    "type": "google_sql_database_instance",
                    "change": {"actions": ["update"], "before": before, "after": after}}
        checker(self.lifecycle_plan([resource], "primary"))
        after["settings"][0]["backup_configuration"][0]["start_time"] = "12:00"
        with self.assertRaises(ValueError):
            checker(self.lifecycle_plan([resource], "primary"))

    def test_dms_promotion_plan_allows_noop_after_service_restores_pitr(self):
        checker = self.dms_promotion_checker()
        self.assertEqual(checker(self.lifecycle_plan([], "primary")), "no-op")

    def test_dms_promotion_plan_rejects_replica_noop_or_backup_policy_drift(self):
        checker = self.dms_promotion_checker()
        replica_plan = self.lifecycle_plan([], "primary")
        replica = replica_plan["resource_changes"][-1]["change"]["after"]
        replica["instance_type"] = "READ_REPLICA_INSTANCE"
        replica["master_instance_name"] = "source-master"
        replica["settings"][0]["backup_configuration"][0]["enabled"] = False
        replica_plan["resource_changes"][-1]["change"]["before"] = dict(replica)
        with self.assertRaisesRegex(ValueError, "CLOUD_SQL_INSTANCE"):
            checker(replica_plan)

        address = "module.sql.google_sql_database_instance.mysql[0]"
        before = {
            "instance_type": "CLOUD_SQL_INSTANCE",
            "master_instance_name": None,
            "settings": [{"backup_configuration": [{
                "enabled": False, "binary_log_enabled": True, "retained_backups": 7,
            }]}],
        }
        after = {
            "instance_type": "CLOUD_SQL_INSTANCE",
            "master_instance_name": None,
            "settings": [{"backup_configuration": [{
                "enabled": True, "binary_log_enabled": True, "retained_backups": 14,
            }]}],
        }
        with self.assertRaisesRegex(ValueError, "backup enabled"):
            checker(self.lifecycle_plan([self.plan_change(
                "google_sql_database_instance", address, before, after,
            )], "primary"))

    def test_dms_plan_checks_declared_lifecycle_outputs(self):
        start = self.dms_start_checker()
        promote = self.dms_promotion_checker()
        dms = self.plan_change(
            "google_database_migration_service_migration_job",
            "module.dms.google_database_migration_service_migration_job.continuous[0]",
            {"desired_state": "NOT_STARTED"}, {"desired_state": "RUNNING"},
        )
        with self.assertRaisesRegex(ValueError, "replica"):
            start(self.lifecycle_plan([dms], "primary"))
        with self.assertRaisesRegex(ValueError, "primary"):
            promote(self.lifecycle_plan([], "replica"))

    def test_dms_promotion_plan_rejects_other_resource_or_sql_change(self):
        checker = self.dms_promotion_checker()
        sql_address = "module.sql.google_sql_database_instance.mysql[0]"
        base = {
            "name": "emr-platform-dr-mysql",
            "instance_type": "CLOUD_SQL_INSTANCE",
            "master_instance_name": None,
            "settings": [{"tier": "db-custom-2-7680", "backup_configuration": [{
                "enabled": False, "binary_log_enabled": True,
            }]}],
        }
        wrong_sql = {
            "name": "emr-platform-dr-mysql",
            "instance_type": "CLOUD_SQL_INSTANCE",
            "master_instance_name": None,
            "settings": [{"tier": "db-custom-4-15360", "backup_configuration": [{
                "enabled": True, "binary_log_enabled": True,
            }]}],
        }
        with self.assertRaisesRegex(ValueError, "only Cloud SQL backup"):
            checker(self.lifecycle_plan([self.plan_change(
                "google_sql_database_instance", sql_address, base, wrong_sql,
            )], "primary"))
        with self.assertRaisesRegex(ValueError, "only the Cloud SQL"):
            checker(self.lifecycle_plan([self.plan_change(
                "google_database_migration_service_migration_job",
                "module.dms.google_database_migration_service_migration_job.continuous[0]",
                {"desired_state": "RUNNING"}, {"desired_state": "RUNNING"},
            )], "primary"))

    def test_project_level_operator_access_is_rejected(self):
        for role in ("roles/compute.osAdminLogin", "roles/iap.tunnelResourceAccessor"):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "project scope"):
                check_resource(resource("google_project_iam_member", {"role": role}))

    def test_ephemeral_image_builder_machine_access_is_narrowly_allowed(self):
        oslogin = resource("google_project_iam_member", {
            "role": "roles/compute.osAdminLogin",
            "member": "serviceAccount:emr-platform-image-builder@unit-test-project.iam.gserviceaccount.com",
            "condition": [],
        })
        oslogin["address"] = 'google_project_iam_member.bastion_image_builder["roles/compute.osAdminLogin"]'
        check_resource(oslogin)

        iap = resource("google_project_iam_member", {
            "role": "roles/iap.tunnelResourceAccessor",
            "member": "serviceAccount:emr-platform-image-builder@unit-test-project.iam.gserviceaccount.com",
            "condition": [{"expression": "destination.port == 22"}],
        })
        iap["address"] = 'google_project_iam_member.bastion_image_builder["roles/iap.tunnelResourceAccessor"]'
        check_resource(iap)

        iap["change"]["after"]["condition"] = []
        with self.assertRaisesRegex(ValueError, "project scope"):
            check_resource(iap)

        oslogin["change"]["after"]["member"] = "serviceAccount:unrelated@unit-test-project.iam.gserviceaccount.com"
        with self.assertRaisesRegex(ValueError, "project scope"):
            check_resource(oslogin)

    def test_iap_requires_ssh_condition_at_new_module_address(self):
        grant = resource("google_iap_tunnel_instance_iam_member", {
            "role": "roles/iap.tunnelResourceAccessor",
            "condition": [{"expression": "destination.port == 22"}],
        })
        grant["address"] = 'module.bastion_access.google_iap_tunnel_instance_iam_member.ssh["group:ops@example.invalid"]'
        check_resource(grant)
        grant["change"]["after"]["condition"] = []
        with self.assertRaisesRegex(ValueError, "SSH-only"):
            check_resource(grant)

    def test_nat_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Forbidden"):
            check_resource(resource("google_compute_router_nat", {}))

    def test_public_vm_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Public VM"):
            check_resource(resource("google_compute_instance", {
                "network_interface": [{"access_config": [{"nat_ip": "203.0.113.1"}]}],
            }))

    def test_basic_filestore_overlap_is_rejected(self):
        rules = [
            {"squash_mode": "ROOT_SQUASH", "ip_ranges": ["10.80.0.0/20"]},
            {"squash_mode": "NO_ROOT_SQUASH", "ip_ranges": ["10.80.0.2/32"]},
        ]
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            check_resource(resource("google_filestore_instance", {
                "tier": "BASIC_HDD", "deletion_protection_enabled": True,
                "file_shares": [{"nfs_export_options": rules}],
            }))

    def test_filestore_without_admin_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "admin"):
            check_resource(resource("google_filestore_instance", {
                "tier": "BASIC_HDD", "deletion_protection_enabled": True,
                "file_shares": [{"nfs_export_options": [
                    {"squash_mode": "ROOT_SQUASH", "ip_ranges": ["10.80.0.0/20"]},
                ]}],
            }))

    def test_private_filestore_with_disjoint_admin_is_allowed(self):
        check_resource(resource("google_filestore_instance", {
            "tier": "BASIC_HDD", "deletion_protection_enabled": True,
            "file_shares": [{"nfs_export_options": [
                {"squash_mode": "ROOT_SQUASH", "ip_ranges": ["10.84.0.0/14"]},
                {"squash_mode": "NO_ROOT_SQUASH", "ip_ranges": ["10.80.0.2/32"]},
            ]}],
        }))

    def test_secret_output_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Secret field"):
            check_outputs({"handoff": {"after": {"auth_string": "never-log-this"}}})

    def test_summary_and_actual_plan_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plans.jsonl"
            path.write_text(json.dumps({
                "test_plan": {"resource_changes": [
                    resource("google_compute_network", {"auto_create_subnetworks": False}),
                ]},
            }) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "summary"):
                check(path)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({
                    "type": "test_summary",
                    "test_summary": {"status": "pass", "failed": 0, "errored": 0},
                }) + "\n")
            self.assertEqual(check(path), (1, 1))


if __name__ == "__main__":
    unittest.main()
