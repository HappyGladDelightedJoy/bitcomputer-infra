#!/usr/bin/env python3
"""Run read-only EMR relationship checks with a MySQL login-path; dry-run by default."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


QUERY = Path(__file__).with_name("failback_business.sql")


class BusinessValidationError(ValueError):
    pass


def command(host, database, login_path):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]+", host or ""):
        raise BusinessValidationError("invalid MySQL host")
    for value, label in ((database, "database"), (login_path, "login path")):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value or ""):
            raise BusinessValidationError(f"invalid {label}")
    if not QUERY.is_file():
        raise BusinessValidationError("relationship query is missing")
    return ["mysql", f"--login-path={login_path}", "--host", host, "--database", database,
            "--batch", "--raw", "--skip-column-names", "--execute", QUERY.read_text(encoding="utf-8")]


def parse(text):
    checks = {}
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) != 2 or not re.fullmatch(r"[a-z_]+[.][a-z_]+", fields[0]):
            raise BusinessValidationError("unexpected relationship query output")
        try:
            count = int(fields[1])
        except ValueError as exc:
            raise BusinessValidationError("orphan count is not an integer") from exc
        if count < 0 or fields[0] in checks:
            raise BusinessValidationError("invalid or duplicate relationship result")
        checks[fields[0]] = count
    if not checks:
        raise BusinessValidationError("relationship query returned no checks")
    total = sum(checks.values())
    return {"passed": total == 0, "orphan_count": total, "checks": checks}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--database", default="bitcomputer")
    parser.add_argument("--login-path", default="failback-target")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-host")
    args = parser.parse_args(argv)
    try:
        planned = command(args.host, args.database, args.login_path)
        if not args.execute:
            print(json.dumps({"mode": "dry-run", "command": [*planned[:-1], "<reviewed relationship query>"]}, indent=2))
            return 0
        if args.confirm_host != args.host:
            raise BusinessValidationError("--confirm-host must exactly match --host")
        mysql = shutil.which("mysql")
        if not mysql:
            raise BusinessValidationError("mysql CLI not found")
        result = subprocess.run([mysql, *planned[1:]], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if result.returncode:
            raise BusinessValidationError(f"relationship query failed ({result.returncode})")
        output = parse(result.stdout)
        print(json.dumps(output, indent=2))
        return 0 if output["passed"] else 3
    except (OSError, BusinessValidationError) as exc:
        print(f"business validation blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
