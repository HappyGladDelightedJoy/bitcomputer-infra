#!/usr/bin/env python3
"""Build or execute an atomic GCP A→AWS CloudFront CNAME failback change."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


class CutoverError(ValueError):
    pass


def approved_readiness(evidence, now=None):
    now = now or datetime.now(timezone.utc)
    if (evidence.get("result") != "operator-evidence-complete"
            or evidence.get("direction") != "failback" or evidence.get("target") != "aws"
            or not evidence.get("project_id")):
        raise CutoverError("approved failback readiness result is required")
    try:
        observed = datetime.fromisoformat(evidence["evaluated_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise CutoverError("readiness evaluation time is invalid") from exc
    if observed.tzinfo is None or not 0 <= (now - observed).total_seconds() <= 3600:
        raise CutoverError("readiness result must be evaluated within the last hour")
    return True


def change_batch(record_name, current_record, cloudfront_domain, expected_gcp_ip=None):
    name = record_name.rstrip(".") + "."
    if current_record.get("Name") != name or current_record.get("Type") != "A":
        raise CutoverError("current Route 53 record is not the reviewed GCP A record")
    values = [item.get("Value") for item in current_record.get("ResourceRecords", [])]
    if expected_gcp_ip is not None and values != [expected_gcp_ip]:
        raise CutoverError("current Route 53 value differs from the reviewed GCP entry IP")
    if not re.fullmatch(r"[a-z0-9.-]+[.]cloudfront[.]net[.]?", cloudfront_domain):
        raise CutoverError("invalid CloudFront domain")
    target = cloudfront_domain.rstrip(".") + "."
    return {"Comment": "Manual GCP to AWS failback", "Changes": [
        {"Action": "DELETE", "ResourceRecordSet": current_record},
        {"Action": "CREATE", "ResourceRecordSet": {"Name": name, "Type": "CNAME", "TTL": 60, "ResourceRecords": [{"Value": target}]}},
    ]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zone-id", required=True)
    parser.add_argument("--record-name", required=True)
    parser.add_argument("--current-record", required=True)
    parser.add_argument("--cloudfront-domain", required=True)
    parser.add_argument("--expected-gcp-ip", required=True)
    parser.add_argument("--readiness-evidence", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-record")
    args = parser.parse_args(argv)
    try:
        evidence = json.loads(Path(args.readiness_evidence).read_text(encoding="utf-8-sig"))
        approved_readiness(evidence)
        current = json.loads(Path(args.current_record).read_text(encoding="utf-8-sig"))
        batch = change_batch(args.record_name, current, args.cloudfront_domain, args.expected_gcp_ip)
        if not args.execute:
            print(json.dumps({"mode": "dry-run", "change_batch": batch, "rollback_record": current}, indent=2))
            return 0
        if args.confirm_record != args.record_name:
            raise CutoverError("--confirm-record must exactly match --record-name")
        aws = shutil.which("aws")
        if not aws:
            raise CutoverError("aws CLI not found")
        command = [aws, "route53", "change-resource-record-sets", "--hosted-zone-id", args.zone_id,
                   "--change-batch", json.dumps(batch), "--output", "json"]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            raise CutoverError(f"Route 53 change failed ({result.returncode})")
        response = json.loads(result.stdout)
        change_id = response.get("ChangeInfo", {}).get("Id")
        if not change_id:
            raise CutoverError("Route 53 returned no change id")
        waited = subprocess.run([aws, "route53", "wait", "resource-record-sets-changed", "--id", change_id],
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        if waited.returncode:
            raise CutoverError("Route 53 change did not reach INSYNC")
        rollback = {"Comment": "Rollback AWS to GCP after failed failback", "Changes": [
            {"Action": "DELETE", "ResourceRecordSet": batch["Changes"][1]["ResourceRecordSet"]},
            {"Action": "CREATE", "ResourceRecordSet": current},
        ]}
        print(json.dumps({"change_id": change_id, "status": "INSYNC", "rollback_change_batch": rollback}, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Route 53 cutover blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
