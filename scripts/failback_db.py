#!/usr/bin/env python3
"""Operate the pre-created GCP→AWS DMS task; dry-run unless --execute is given."""
import argparse
import json
import re
import shutil
import subprocess
import sys


class FailbackError(ValueError):
    pass


def arn(value, kind):
    if not isinstance(value, str) or not re.fullmatch(r"arn:aws[a-z-]*:dms:[a-z0-9-]+:\d{12}:[a-z-]+:[A-Za-z0-9._-]+", value):
        raise FailbackError(f"invalid {kind} ARN")
    return value


def commands(task_arn, instance_arn, source_arn, target_arn, start_type="start-replication"):
    for value, kind in ((task_arn, "task"), (instance_arn, "instance"), (source_arn, "source endpoint"), (target_arn, "target endpoint")):
        arn(value, kind)
    if start_type not in {"start-replication", "resume-processing", "reload-target"}:
        raise FailbackError("invalid DMS start type")
    return {
        "test-source": ["aws", "dms", "test-connection", "--replication-instance-arn", instance_arn, "--endpoint-arn", source_arn],
        "test-target": ["aws", "dms", "test-connection", "--replication-instance-arn", instance_arn, "--endpoint-arn", target_arn],
        "status": ["aws", "dms", "describe-replication-tasks", "--filters", f"Name=replication-task-arn,Values={task_arn}", "--output", "json"],
        "start": ["aws", "dms", "start-replication-task", "--replication-task-arn", task_arn, "--start-replication-task-type", start_type, "--output", "json"],
        "stop": ["aws", "dms", "stop-replication-task", "--replication-task-arn", task_arn, "--output", "json"],
    }


def execute(command):
    executable = shutil.which(command[0])
    if not executable:
        raise FailbackError("aws CLI not found")
    result = subprocess.run([executable, *command[1:]], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise FailbackError(f"AWS DMS command failed ({result.returncode})")
    return json.loads(result.stdout or "null")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("test-source", "test-target", "status", "start", "stop"))
    parser.add_argument("--task-arn", required=True)
    parser.add_argument("--instance-arn", required=True)
    parser.add_argument("--source-arn", required=True)
    parser.add_argument("--target-arn", required=True)
    parser.add_argument("--start-type", default="start-replication")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-task")
    args = parser.parse_args(argv)
    try:
        plan = commands(args.task_arn, args.instance_arn, args.source_arn, args.target_arn, args.start_type)
        if not args.execute:
            print(json.dumps({"mode": "dry-run", "command": plan[args.operation]}, indent=2))
            return 0
        if args.confirm_task != args.task_arn:
            raise FailbackError("--confirm-task must exactly match --task-arn")
        print(json.dumps(execute(plan[args.operation]), indent=2))
        return 0
    except (FailbackError, json.JSONDecodeError) as exc:
        print(f"failback DB operation blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
