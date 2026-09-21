"""Check mock Terraform JSONL plans; never contacts a provider or cloud API."""
from __future__ import annotations

import argparse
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", required=True, type=Path, help="terraform test -json -verbose JSONL")
    args = parser.parse_args()
    try:
        plans, resources = check(args.json)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"PASS: {plans} mock plans, {resources} resource changes; resource/output policies passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
