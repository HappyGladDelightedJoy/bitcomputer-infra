#!/usr/bin/env python3
"""Build reviewed schema-only MySQL commands without reading or printing passwords."""
import argparse
import json
import re
import sys


class SchemaError(ValueError):
    pass


def safe_name(value):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", value or ""):
        raise SchemaError("invalid database name")
    return value


def plan(database, source_host, target_host):
    database = safe_name(database)
    for host in (source_host, target_host):
        if not isinstance(host, str) or not host or any(char.isspace() for char in host):
            raise SchemaError("invalid MySQL host")
    return {
        "dump": ["mysqldump", "--host", source_host, "--user", "${MYSQL_SOURCE_USER}", "--password", "--single-transaction", "--no-data", "--routines", "--triggers", "--events", "--set-gtid-purged=OFF", database],
        "review": "Review CREATE/ALTER statements and DMS unsupported objects before loading the empty target.",
        "load": ["mysql", "--host", target_host, "--user", "${MYSQL_TARGET_USER}", "--password", database],
    }


def schema_only(sql):
    forbidden = re.compile(r"(?im)^\s*(INSERT|REPLACE|LOAD\s+DATA|CREATE\s+DATABASE|DROP\s+DATABASE)\b")
    if forbidden.search(sql):
        raise SchemaError("dump contains data or database-level destructive statements")
    if "CREATE TABLE" not in sql.upper():
        raise SchemaError("schema dump has no CREATE TABLE")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--source-host", required=True)
    parser.add_argument("--target-host", required=True)
    parser.add_argument("--review-dump")
    args = parser.parse_args(argv)
    try:
        if args.review_dump:
            schema_only(open(args.review_dump, encoding="utf-8").read())
        print(json.dumps(plan(args.database, args.source_host, args.target_host), indent=2))
        return 0
    except (OSError, SchemaError) as exc:
        print(f"schema preparation blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
