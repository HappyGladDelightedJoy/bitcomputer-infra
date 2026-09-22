"""Policy regression tests use planned values, not Terraform source text."""
import json
from pathlib import Path
import tempfile
import unittest

from check_plan_policy import check, check_outputs, check_resource


def resource(kind, after):
    return {"type": kind, "address": f"{kind}.test", "change": {"after": after}}


class PlanPolicyTests(unittest.TestCase):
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
