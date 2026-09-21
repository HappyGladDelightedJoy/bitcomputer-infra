#!/usr/bin/env python3
"""Explicit Filestore backups and offline retention review; never deletes backups."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import re
import sys

from common import CommandError, ConfigError, name, read_json, require, run_json


MANAGER = "gcp-dr-file-backup"


def source_path(args):
    for field in ("project", "instance", "location", "backup_region"):
        name(getattr(args, field), field)
    require(re.fullmatch(r"[a-z][a-z0-9_]{0,62}", args.file_share) is not None, "Invalid file share")
    require(re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", args.backup_region) is not None, "Backup location must be a region")
    require(re.fullmatch(r"[a-z]+-[a-z]+[0-9]+(?:-[a-z])?", args.location) is not None, "Invalid source location")
    return f"projects/{args.project}/locations/{args.location}/instances/{args.instance}"


def commands(args):
    source_path(args)
    name(args.backup_name, "backup_name")
    base = ["gcloud", "filestore"]
    scope = [f"--project={args.project}", "--format=json"]
    location_flag = "--instance-zone" if re.search(r"-[a-z]$", args.location) else "--instance-location"
    return {
        "source": base + ["instances", "describe", args.instance, f"--location={args.location}"] + scope,
        "inventory": base + ["backups", "list", f"--region={args.backup_region}"] + scope,
        "create": base + ["backups", "create", args.backup_name, f"--instance={args.instance}",
                          f"--file-share={args.file_share}", f"{location_flag}={args.location}",
                          f"--region={args.backup_region}", f"--labels=managed-by={MANAGER}", "--quiet"] + scope,
        "verify": base + ["backups", "describe", args.backup_name, f"--region={args.backup_region}"] + scope,
    }


def backup_path(args):
    return f"projects/{args.project}/locations/{args.backup_region}/backups/{args.backup_name}"


def validate_source(value, args):
    require(isinstance(value, dict) and value.get("name") == source_path(args), "Source instance identity mismatch")
    require(value.get("state") == "READY", "Source instance must be READY")
    require(any(share.get("name") == args.file_share for share in value.get("fileShares", [])), "Source file share missing")


def verify_backup(value, args):
    require(isinstance(value, dict) and value.get("name") == backup_path(args), "Backup identity mismatch")
    require(value.get("sourceInstance") == source_path(args) and value.get("sourceFileShare") == args.file_share,
            "Backup source instance/share mismatch")
    require(value.get("state") == "READY", "Backup is not READY; do not retry create or prune, inspect operation")
    require(value.get("labels", {}).get("managed-by") == MANAGER, "Backup ownership label missing")
    return value


def create(args, runner=run_json):
    plan = commands(args)
    if not args.execute:
        return {"mode": "dry-run", "source": source_path(args), "commands": plan, "cloud_calls": 0}
    require(args.confirm_source == source_path(args), "--confirm-source must exactly match the complete source resource path")
    validate_source(runner(plan["source"]), args)
    inventory = runner(plan["inventory"])
    require(isinstance(inventory, list), "Backup inventory must be a JSON list")
    for backup in inventory:
        require(isinstance(backup, dict), "Malformed backup inventory")
        require(backup.get("name") != backup_path(args), "Backup name already exists; inspect it instead of retrying create")
        if backup.get("sourceInstance") == source_path(args) and backup.get("sourceFileShare") == args.file_share:
            require(backup.get("state") == "READY", "A backup for this source is not READY; inspect before starting another")
    # gcloud waits for the operation by default. A nonzero exit or timeout stops here.
    runner(plan["create"])
    value = verify_backup(runner(plan["verify"]), args)
    return {"mode": "created-and-verified", "backup": value["name"], "source": value["sourceInstance"], "state": value["state"]}


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ConfigError("Invalid backup createTime") from exc
    require(result.tzinfo is not None, "Backup createTime must have a timezone")
    return result


def retention(inventory, args, now=None):
    """Only suggest old owned backups after preserving minimum count and a recent READY copy."""
    source = source_path(args)
    require(isinstance(inventory, list), "Inventory must be a JSON list")
    require(type(args.keep_days) is int and args.keep_days >= 1, "keep-days must be positive")
    require(type(args.keep_count) is int and args.keep_count >= 1, "keep-count must be positive")
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=args.keep_days)
    matched, ignored = [], []
    prefix = f"projects/{args.project}/locations/{args.backup_region}/backups/"
    seen = set()
    for value in inventory:
        require(isinstance(value, dict), "Malformed backup inventory")
        identifier = value.get("name", "")
        owned = (isinstance(identifier, str) and re.fullmatch(re.escape(prefix) + r"[a-z][a-z0-9-]*", identifier)
                 and value.get("sourceInstance") == source and value.get("sourceFileShare") == args.file_share
                 and value.get("labels", {}).get("managed-by") == MANAGER)
        if not owned:
            ignored.append(identifier)
            continue
        require(identifier not in seen, "Duplicate backup identity in inventory")
        seen.add(identifier)
        require(value.get("state") == "READY", "Owned backup is not READY; retention review blocked")
        created = timestamp(value.get("createTime"))
        require(created <= now, "Future backup createTime; refresh inventory and check clock")
        matched.append((created, identifier))
    matched.sort(reverse=True)
    recent_ready = bool(matched and matched[0][0] >= cutoff)
    candidates = [identifier for index, (created, identifier) in enumerate(matched)
                  if recent_ready and index >= args.keep_count and created < cutoff]
    return {"mode": "retention-review-only", "source": source, "delete_executed": False,
            "candidates_for_manual_review": candidates,
            "protected": [identifier for _, identifier in matched if identifier not in candidates],
            "ignored": ignored, "recent_ready_backup": recent_ready,
            "note": "Offline evidence may be stale. Refresh and verify restore evidence before any separately approved deletion."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("create", "retention"))
    for field in ("project", "instance", "location", "file-share", "backup-region"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--backup-name")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-source")
    parser.add_argument("--inventory", help="Local gcloud backups list --format=json export; never queried automatically")
    parser.add_argument("--keep-days", type=int, default=30)
    parser.add_argument("--keep-count", type=int, default=7)
    args = parser.parse_args(argv)
    try:
        if args.operation == "create":
            require(args.backup_name is not None, "create requires --backup-name")
            result = create(args)
        else:
            require(not args.execute, "retention is review-only; --execute is not supported")
            require(args.inventory is not None, "retention requires a local --inventory JSON export")
            result = retention(read_json(args.inventory), args)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (ConfigError, CommandError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
