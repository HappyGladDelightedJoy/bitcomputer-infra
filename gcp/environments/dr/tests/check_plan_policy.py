"""Check mock Terraform JSONL plans; never contacts a provider or cloud API."""
from __future__ import annotations

import argparse
import copy
import ipaddress
import json
from pathlib import Path
import re
import sys


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def check_resource(resource: dict) -> None:
    kind, address = resource["type"], resource["address"]
    after = resource.get("change", {}).get("after") or {}
    require(kind not in {
        "google_compute_router_nat", "google_container_cluster",
        "google_container_node_pool", "google_secret_manager_secret_version",
    }, f"Forbidden Terraform resource/ownership: {address}")
    require(resource.get("provider_name", "").rsplit("/", 1)[-1] not in {"helm", "kubernetes"},
            f"Forbidden provider ownership: {address}")
    if kind == "google_compute_instance":
        require(all(not nic.get("access_config") for nic in after.get("network_interface", [])),
                f"Public VM IP: {address}")
        require(not (after.get("metadata") or {}).get("startup-script")
                and not after.get("metadata_startup_script"), f"Startup installer: {address}")
    elif kind == "google_sql_database_instance":
        settings = after["settings"][0]
        require(after.get("deletion_protection") and settings.get("deletion_protection_enabled")
                and not settings["ip_configuration"][0].get("ipv4_enabled"),
                f"Unprotected/public SQL: {address}")
    elif kind == "google_storage_bucket":
        require(not after.get("force_destroy") and after.get("uniform_bucket_level_access")
                and after.get("public_access_prevention") == "enforced"
                and after["versioning"][0]["enabled"], f"Unsafe bucket: {address}")
    elif kind == "google_filestore_instance":
        require(after.get("deletion_protection_enabled"), f"Unprotected Filestore: {address}")
        rules = after["file_shares"][0]["nfs_export_options"]
        admin = [r for r in rules if r["squash_mode"] == "NO_ROOT_SQUASH"]
        require(len(admin) == 1 and len(admin[0]["ip_ranges"]) == 1
                and ipaddress.ip_network(admin[0]["ip_ranges"][0]).prefixlen == 32,
                f"Filestore admin must be exactly one /32: {address}")
        networks = [ipaddress.ip_network(c) for rule in rules for c in rule["ip_ranges"]]
        require(len(networks) <= 64, f"Too many Filestore client CIDRs: {address}")
        if after["tier"] in {"BASIC_HDD", "BASIC_SSD"}:
            require(all(not a.overlaps(b) for i, a in enumerate(networks)
                        for b in networks[i + 1:]), f"Overlapping Basic Filestore exports: {address}")
    elif kind == "google_compute_firewall":
        require(not (after.get("direction") == "EGRESS" and after.get("allow")
                     and "0.0.0.0/0" in (after.get("destination_ranges") or [])),
                f"General internet egress: {address}")
    if kind == "google_project_iam_member":
        role = after.get("role")
        if role in {"roles/compute.osAdminLogin", "roles/iap.tunnelResourceAccessor"}:
            machine_builder = (
                address.startswith('google_project_iam_member.bastion_image_builder[')
                and re.fullmatch(
                    r"serviceAccount:[a-z][a-z0-9-]*-image-builder@"
                    r"[a-z][a-z0-9-]*[a-z0-9][.]iam[.]gserviceaccount[.]com",
                    after.get("member", ""),
                ) is not None
            )
            if role == "roles/iap.tunnelResourceAccessor":
                machine_builder = machine_builder and (
                    len(after.get("condition") or []) == 1
                    and after["condition"][0].get("expression") == "destination.port == 22"
                )
            require(machine_builder, f"Instance access expanded to project scope: {address}")
    if kind == "google_iap_tunnel_instance_iam_member":
        require(after.get("role") == "roles/iap.tunnelResourceAccessor"
                and len(after.get("condition") or []) == 1
                and after["condition"][0].get("expression") == "destination.port == 22",
                f"IAP must be SSH-only: {address}")
    if kind.endswith("_iam_member"):
        require(after.get("member") not in {"allUsers", "allAuthenticatedUsers"}
                and after.get("role") not in {"roles/owner", "roles/editor"},
                f"Overbroad IAM: {address}")


def check_outputs(value: object) -> None:
    if isinstance(value, dict):
        require(not {"password", "shared_secret", "auth_string", "client_key"}.intersection(value),
                "Secret field in Terraform outputs.")
        for child in value.values():
            check_outputs(child)
    elif isinstance(value, list):
        for child in value:
            check_outputs(child)
    elif isinstance(value, str):
        require("TEST-ONLY-" not in value, "Secret fixture leaked into Terraform outputs.")


def check(path: Path) -> tuple[int, int]:
    plans = resources = 0
    summary = None
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            message = json.loads(line)
            if message.get("type") == "test_summary":
                summary = message.get("test_summary")
            plan = message.get("test_plan")
            if plan is None:
                continue
            plans += 1
            for resource in plan.get("resource_changes", []):
                resources += 1
                check_resource(resource)
            check_outputs(plan.get("output_changes", {}))
    require(summary is not None and summary.get("status") == "pass"
            and summary.get("failed", 0) == 0 and summary.get("errored", 0) == 0,
            "Terraform test summary did not pass.")
    require(plans > 0 and resources > 0, "No Terraform test plans/resources inspected.")
    return plans, resources


DMS_START_ADDRESS = "module.dms.google_database_migration_service_migration_job.continuous[0]"
SQL_INSTANCE_ADDRESS = "module.sql.google_sql_database_instance.mysql[0]"


def require_lifecycle_output(plan: dict, expected_role: str) -> None:
    outputs = plan.get("planned_values", {}).get("outputs", {})
    handoff = outputs.get("handoff", {}).get("value") or {}
    sql = handoff.get("sql") or {}
    dms = handoff.get("dms") or {}
    require(
        sql.get("role") == expected_role,
        f"Lifecycle plan must declare Cloud SQL role {expected_role}.",
    )
    require(
        dms.get("desired_state") == "RUNNING",
        "Lifecycle plan must keep the DMS desired state RUNNING.",
    )


def require_sql_runtime(plan: dict, expected_role: str) -> dict:
    matches = [
        resource for resource in plan.get("resource_changes", [])
        if resource.get("address") == SQL_INSTANCE_ADDRESS
        and resource.get("type") == "google_sql_database_instance"
    ]
    require(len(matches) == 1, "Lifecycle plan must contain the managed Cloud SQL instance.")
    change = matches[0].get("change", {})
    after = change.get("after") or {}
    settings = after.get("settings") or []
    require(len(settings) == 1, "Lifecycle plan must contain one Cloud SQL settings block.")
    backups = settings[0].get("backup_configuration") or []
    require(len(backups) == 1, "Lifecycle plan must contain one Cloud SQL backup block.")
    backup = backups[0]
    require(backup.get("binary_log_enabled") is True, "Cloud SQL binary logging must remain enabled.")

    if expected_role == "replica":
        require(
            change.get("actions") == ["no-op"],
            "DMS start plan must not change the Cloud SQL replica.",
        )
        require(
            after.get("instance_type") == "READ_REPLICA_INSTANCE"
            and bool(after.get("master_instance_name")),
            "DMS start requires an actual READ_REPLICA_INSTANCE with a master.",
        )
        require(backup.get("enabled") is False, "DMS replica automated backups must remain disabled.")
    else:
        require(
            after.get("instance_type") == "CLOUD_SQL_INSTANCE"
            and after.get("master_instance_name") in (None, ""),
            "Promotion reconciliation requires an actual CLOUD_SQL_INSTANCE without a master.",
        )
        require(backup.get("enabled") is True, "Promoted Cloud SQL automated backups must be enabled.")
    return matches[0]


def check_dms_start_plan(plan: dict) -> str:
    require_lifecycle_output(plan, "replica")
    require_sql_runtime(plan, "replica")
    changes = [
        resource for resource in plan.get("resource_changes", [])
        if resource.get("change", {}).get("actions") not in (None, [], ["no-op"])
    ]
    require(len(changes) > 0, "DMS start plan must contain one DMS migration job update.")
    require(len(changes) == 1, "DMS start plan may change only the DMS migration job.")
    resource = changes[0]
    require(
        resource.get("address") == DMS_START_ADDRESS
        and resource.get("type") == "google_database_migration_service_migration_job",
        "DMS start plan may change only the DMS migration job.",
    )
    change = resource.get("change", {})
    require(change.get("actions") == ["update"], "DMS start must be an in-place update.")
    before = change.get("before") or {}
    after = change.get("after") or {}
    require(
        before.get("desired_state") == "NOT_STARTED"
        and after.get("desired_state") == "RUNNING",
        "DMS start must transition desired_state from NOT_STARTED to RUNNING.",
    )
    before_without_state = copy.deepcopy(before)
    after_without_state = copy.deepcopy(after)
    before_without_state.pop("desired_state", None)
    after_without_state.pop("desired_state", None)
    require(
        before_without_state == after_without_state,
        "DMS start may change only desired_state.",
    )
    return DMS_START_ADDRESS


def _without_backup_enabled(value: dict) -> tuple[dict, bool | None]:
    normalized = copy.deepcopy(value)
    settings = normalized.get("settings") or []
    require(len(settings) == 1, "Promotion plan must contain one Cloud SQL settings block.")
    backups = settings[0].pop("backup_configuration", None) or []
    require(len(backups) == 1, "Promotion plan must contain one Cloud SQL backup block.")
    backup = backups[0]
    enabled = backup.pop("enabled", None)
    settings[0]["backup_configuration"] = [backup]
    return normalized, enabled


def check_dms_promotion_plan(plan: dict) -> str:
    require_lifecycle_output(plan, "primary")
    require_sql_runtime(plan, "primary")
    changes = [
        resource for resource in plan.get("resource_changes", [])
        if resource.get("change", {}).get("actions") not in (None, [], ["no-op"])
    ]
    if not changes:
        return "no-op"
    require(len(changes) == 1, "Promotion reconciliation may change only the Cloud SQL instance.")
    resource = changes[0]
    require(
        resource.get("address") == SQL_INSTANCE_ADDRESS
        and resource.get("type") == "google_sql_database_instance",
        "Promotion reconciliation may change only the Cloud SQL instance.",
    )
    change = resource.get("change", {})
    require(change.get("actions") == ["update"], "Promotion reconciliation must be an in-place SQL update.")
    before_without_enabled, before_enabled = _without_backup_enabled(change.get("before") or {})
    after_without_enabled, after_enabled = _without_backup_enabled(change.get("after") or {})
    require(
        before_without_enabled == after_without_enabled,
        "Promotion reconciliation may change only Cloud SQL backup enabled.",
    )
    require(
        before_enabled is False and after_enabled is True,
        "Promotion reconciliation must restore Cloud SQL automated backups.",
    )
    return SQL_INSTANCE_ADDRESS


def read_json_input(source: str) -> dict:
    if source == "-":
        return json.load(sys.stdin)
    with Path(source).open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--json", type=Path, help="terraform test -json -verbose JSONL")
    source.add_argument(
        "--dms-start-plan",
        help="terraform show -json plan output path, or - to read from stdin without persisting secrets",
    )
    source.add_argument(
        "--dms-promotion-plan",
        help="terraform show -json promotion reconciliation plan, or - to read from stdin",
    )
    args = parser.parse_args()
    try:
        if args.dms_start_plan is not None:
            address = check_dms_start_plan(read_json_input(args.dms_start_plan))
            print(f"PASS: DMS start plan changes only {address} from NOT_STARTED to RUNNING.")
            return 0
        if args.dms_promotion_plan is not None:
            address = check_dms_promotion_plan(read_json_input(args.dms_promotion_plan))
            if address == "no-op":
                print("PASS: promotion plan declares primary/RUNNING and changes no resources.")
            else:
                print(f"PASS: promotion plan restores backups only on {address}.")
            return 0
        plans, resources = check(args.json)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"PASS: {plans} mock plans, {resources} resource changes; resource/output policies passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
