"""Validate local non-secret evidence and write SQL Admin request plans only."""
from __future__ import annotations

import argparse
import ipaddress
import json
from pathlib import Path
import re
import sys


CONFIG_FIELDS = set("project replica source rds_endpoint source_host aws_cidrs psa_cidr "
                    "databases method required_retention_hours evidence".split())
EVIDENCE_FIELDS = set("project replica source replica_master source_host rds_endpoint "
                      "resolved_ipv4 aws_cidrs psa_cidr source_selected_databases "
                      "source_scope_verified all_user_databases_confirmed user_database_inventory "
                      "binlog_format log_bin backup_retention_days binlog_retention_hours gtid_mode "
                      "privileges tls_trust_verified vpn_forward_verified vpn_return_psa_verified "
                      "firewall_3306_verified version_compatible external_replica_configured "
                      "target_empty replication_not_started dump_prepared".split())
REQUIRED_TRUE = ("source_scope_verified tls_trust_verified vpn_forward_verified "
                 "vpn_return_psa_verified firewall_3306_verified version_compatible "
                 "external_replica_configured target_empty replication_not_started").split()
PRIVILEGES = {"REPLICATION SLAVE", "EXECUTE", "SELECT", "SHOW VIEW",
              "REPLICATION CLIENT", "RELOAD", "TRIGGER", "LOCK TABLES"}


class InvalidEvidence(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise InvalidEvidence(code)


def names(value, allow_empty=False):
    require(isinstance(value, list) and (allow_empty or bool(value)), "database_list")
    require(all(isinstance(n, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", n)
                for n in value), "database_identifier")
    require(len(set(value)) == len(value), "duplicate_database")
    require(not set(value) & {"mysql", "sys", "performance_schema", "information_schema"},
            "system_database")
    return set(value)


def validate(data):
    require(isinstance(data, dict) and set(data) == CONFIG_FIELDS, "input_schema")
    e = data["evidence"]
    require(isinstance(e, dict) and set(e) == EVIDENCE_FIELDS, "evidence_schema")
    for field in ("project", "replica", "source"):
        pattern = r"[a-z][a-z0-9-]{4,28}[a-z0-9]" if field == "project" else r"[a-z][a-z0-9-]{0,61}[a-z0-9]|[a-z]"
        require(isinstance(data[field], str)
                and re.fullmatch(pattern, data[field]), "identity_format")
    require(data["source"] != data["replica"], "identity_collision")
    require(isinstance(data["rds_endpoint"], str)
            and re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.[a-z0-9-]+\.rds\.amazonaws\.com",
                             data["rds_endpoint"]), "rds_endpoint")
    for field in ("project", "replica", "source", "source_host", "rds_endpoint", "aws_cidrs", "psa_cidr"):
        require(e[field] == data[field], "identity_or_network_mismatch")
    require(e["replica_master"] == data["source"], "replica_source_mismatch")
    try:
        host = ipaddress.IPv4Address(data["source_host"])
        require(isinstance(data["aws_cidrs"], list) and data["aws_cidrs"], "aws_cidrs")
        aws = [ipaddress.IPv4Network(c) for c in data["aws_cidrs"]]
        psa = ipaddress.IPv4Network(data["psa_cidr"])
        private = [ipaddress.IPv4Network(c) for c in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
        require(all(any(c.subnet_of(p) for p in private) for c in [*aws, psa]), "private_cidrs")
        require(any(host in c for c in aws), "source_outside_aws")
        require(not any(psa.overlaps(c) for c in aws), "psa_overlap")
        require(e["resolved_ipv4"] == [str(host)], "dns_ip_mismatch")
    except (ValueError, TypeError):
        raise InvalidEvidence("network_evidence") from None
    requested = names(data["databases"])
    selection = names(e["source_selected_databases"], allow_empty=True)
    inventory = names(e["user_database_inventory"])
    require(requested <= inventory, "database_inventory")
    require(type(e["all_user_databases_confirmed"]) is bool, "scope_confirmation")
    if selection:
        require(selection == requested, "source_selection_mismatch")
    else:
        require(e["all_user_databases_confirmed"] is True and requested == inventory,
                "all_database_scope_unconfirmed")
    for field in REQUIRED_TRUE:
        require(e[field] is True, "unverified_" + field)
    require(e["log_bin"] is True and e["binlog_format"] == "ROW", "row_binlog_required")
    require(type(e["backup_retention_days"]) is int and e["backup_retention_days"] > 0,
            "backups_required")
    required = data["required_retention_hours"]
    require(type(required) is int and required >= 1, "retention_budget")
    require(type(e["binlog_retention_hours"]) is int and e["binlog_retention_hours"] >= required,
            "insufficient_retention")
    needed = PRIVILEGES if data["method"] == "managed_import" else {"REPLICATION SLAVE", "EXECUTE"}
    require(isinstance(e["privileges"], list)
            and all(isinstance(p, str) and p in PRIVILEGES for p in e["privileges"])
            and needed <= set(e["privileges"]), "replication_privileges")
    require(e["gtid_mode"] in ("ON", "OFF", "ON_PERMISSIVE", "OFF_PERMISSIVE"), "gtid_evidence")
    require(type(e["dump_prepared"]) is bool, "dump_evidence")
    require(data["method"] in ("managed_import", "dump_file"), "import_method")
    if data["method"] == "dump_file":
        require(e["gtid_mode"] == "ON" and e["dump_prepared"] is True, "dump_gtid_and_initial_data")
    else:
        require(e["dump_prepared"] is False, "managed_import_initial_state")
    return bool(selection)


def plan(data):
    selected = validate(data)
    verify = {"syncMode": "ONLINE", "verifyConnectionOnly": False, "verifyReplicationOnly": False}
    if selected:
        verify["selectedObjects"] = [{"database": name} for name in data["databases"]]
    base = f'https://sqladmin.googleapis.com/v1/projects/{data["project"]}/instances/{data["replica"]}'
    return {
        "verifyExternalSyncSettings.json": verify,
        "startExternalSync.json": {"syncMode": "ONLINE", "skipVerification": False},
        "plan.json": {
            "status": "local_evidence_accepted", "live_readiness_verified": False,
            "method": "POST", "verify_url": base + "/verifyExternalSyncSettings",
            "start_url": base + "/startExternalSync",
            "warnings": ["Operator evidence is not a live audit; recheck freshness before manual use.",
                         "No requests executed. Review API errors and warnings before any future start."]},
    }


class QuietParser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidEvidence("cli_arguments")


def validate_local_path(path):
    normalized = path.replace("\\", "/")
    require(not normalized.startswith("//") and "://" not in normalized
            and not any(ord(c) < 32 for c in path), "local_path_required")


def main(argv=None):
    try:
        parser = QuietParser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--input", required=True)
        parser.add_argument("--output", required=True, help="New local directory; never overwritten")
        args = parser.parse_args(argv)
        for path in (args.input, args.output):
            validate_local_path(path)
        data = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
        artifacts = plan(data)
        output = Path(args.output)
        output.mkdir(parents=False, exist_ok=False)
        for filename, value in artifacts.items():
            with (output / filename).open("x", encoding="utf-8") as stream:
                json.dump(value, stream, indent=2)
                stream.write("\n")
        print(json.dumps({"status": "planned", "live_readiness_verified": False}))
        return 0
    except InvalidEvidence as exc:
        print(json.dumps({"status": "rejected", "error": str(exc)}), file=sys.stderr)
    except (OSError, ValueError, TypeError, RecursionError):
        print(json.dumps({"status": "rejected", "error": "local_input_or_output"}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
