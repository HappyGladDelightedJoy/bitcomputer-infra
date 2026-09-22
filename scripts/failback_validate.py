#!/usr/bin/env python3
"""Combine offline DMS, business-row and file evidence into a failback verdict."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys


class ValidationError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ValidationError(message)


def dms_statistics(dms):
    """Normalize either reviewed flat evidence or AWS CLI task/table output."""
    tasks = dms.get("ReplicationTasks")
    if tasks is None:
        return dms.get("ReplicationTaskStats", dms)
    require(isinstance(tasks, list) and len(tasks) == 1,
            "DMS evidence must contain exactly one replication task")
    stats = dict(tasks[0].get("ReplicationTaskStats", {}))
    tables = dms.get("TableStatistics")
    require(isinstance(tables, list) and len(tables) > 0,
            "DMS table validation evidence is missing")
    for field in ("ValidationFailedRecords", "ValidationPendingRecords"):
        values = [table.get(field) for table in tables]
        require(all(isinstance(value, int) and value >= 0 for value in values),
                f"DMS {field} evidence is invalid")
        stats[field] = sum(values)
    return stats


def evaluate(dms, business, files):
    stats = dms_statistics(dms)
    require(stats.get("FullLoadProgressPercent") == 100, "DMS full load is incomplete")
    require(stats.get("TablesErrored") == 0, "DMS reports table errors or the statistic is missing")
    require(stats.get("ValidationFailedRecords") == 0, "DMS row validation failed or the statistic is missing")
    require(stats.get("ValidationPendingRecords") == 0, "DMS row validation is pending or the statistic is missing")
    source_latency = dms.get("CDCLatencySource")
    target_latency = dms.get("CDCLatencyTarget")
    require(all(isinstance(value, (int, float)) and value >= 0 for value in (source_latency, target_latency)),
            "both CDC latency measurements are required")
    require(source_latency <= 5 and target_latency <= 5,
            "CDC latency is above the 5 second cutover bound")
    require(business.get("passed") is True and business.get("orphan_count") == 0, "business relationship validation failed")
    require(files.get("source_manifest_sha256") == files.get("target_manifest_sha256"), "file manifests differ")
    require(files.get("final_delta") is True, "final delta copy evidence is missing")
    return {
        "result": "failback-data-validated",
        "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "dms": {"full_load": 100, "validation_failed": 0, "cdc_latency_bound_seconds": 5},
        "business": {"orphan_count": 0},
        "files": {"manifest_sha256": files["target_manifest_sha256"], "final_delta": True},
    }


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def merge_dms_evidence(task, tables=None, source_latency=None, target_latency=None):
    merged = dict(task)
    if tables is not None:
        merged["TableStatistics"] = tables.get("TableStatistics", tables)
    if source_latency is not None:
        merged["CDCLatencySource"] = source_latency
    if target_latency is not None:
        merged["CDCLatencyTarget"] = target_latency
    return merged


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dms", required=True)
    parser.add_argument("--dms-tables", help="raw aws dms describe-table-statistics JSON")
    parser.add_argument("--cdc-latency-source", type=float)
    parser.add_argument("--cdc-latency-target", type=float)
    parser.add_argument("--business", required=True)
    parser.add_argument("--files", required=True)
    args = parser.parse_args(argv)
    try:
        if (args.cdc_latency_source is None) != (args.cdc_latency_target is None):
            raise ValidationError("source and target CDC latency must be supplied together")
        dms = merge_dms_evidence(
            load(args.dms),
            load(args.dms_tables) if args.dms_tables else None,
            args.cdc_latency_source,
            args.cdc_latency_target,
        )
        print(json.dumps(evaluate(dms, load(args.business), load(args.files)), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"failback validation blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
