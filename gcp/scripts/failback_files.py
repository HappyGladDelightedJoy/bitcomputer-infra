#!/usr/bin/env python3
"""Copy Filestore data to fixed EFS paths over HA VPN; dry-run by default."""
import argparse
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from common import ConfigError, read_json, require
from dr_readiness import fresh


MAPPINGS = {"images": "images", "certificates": "certificates"}


def private_ip(value, field):
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ConfigError(f"invalid {field}") from exc
    require(address.version == 4 and address.is_private, f"{field} must be an RFC1918 IPv4 address")
    return str(address)


def plan(source_ip, source_share, target_ip, phase):
    source_ip = private_ip(source_ip, "Filestore IP")
    target_ip = private_ip(target_ip, "EFS mount target IP")
    require(source_share.replace("_", "").isalnum() and len(source_share) <= 16, "invalid Filestore share")
    require(phase in {"precopy", "final"}, "phase must be precopy or final")
    delete = "--delete-delay" if phase == "precopy" else "--delete"
    return {
        "source_mount": ["mount", "-t", "nfs", "-o", "ro,nosuid,nodev", f"{source_ip}:/{source_share}", "${SOURCE_MOUNT}"],
        "target_mount": ["mount", "-t", "nfs4", "-o", "nfsvers=4.1,nosuid,nodev", f"{target_ip}:/", "${TARGET_MOUNT}"],
        "copies": [["rsync", "-aH", "--numeric-ids", delete, "--itemize-changes", f"${{SOURCE_MOUNT}}/{source}/", f"${{TARGET_MOUNT}}/{target}/"]
                   for source, target in MAPPINGS.items()],
        "target": f"{target_ip}:/",
    }


def manifest(root):
    rows = []
    root = Path(root)
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        require(not path.is_symlink(), f"symlink is not allowed in failback data: {path}")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        rows.append(f"{path.relative_to(root).as_posix()}\0{path.stat().st_size}\0{digest}")
    encoded = "\n".join(rows).encode()
    return {"file_count": len(rows), "manifest_sha256": hashlib.sha256(encoded).hexdigest()}


def mapped_manifest(root):
    """Hash only the two application paths copied between Filestore and EFS."""
    root = Path(root)
    rows = []
    file_count = 0
    for logical, directory in sorted(MAPPINGS.items()):
        mapped = manifest(root / directory)
        file_count += mapped["file_count"]
        rows.append(f"{logical}\0{mapped['file_count']}\0{mapped['manifest_sha256']}")
    encoded = "\n".join(rows).encode()
    return {"file_count": file_count, "manifest_sha256": hashlib.sha256(encoded).hexdigest()}


def fenced(evidence, project, now=None):
    value = read_json(evidence)
    check = value.get("checks", {}).get("source_write_fenced", {})
    require(value.get("schema_version") == 1 and value.get("direction") == "failback"
            and value.get("project_id") == project and check.get("passed") is True and bool(check.get("evidence")),
            "final copy requires recorded GCP write-fence evidence")
    fresh(check.get("observed_at"), now or datetime.now(timezone.utc))


def run(command):
    executable = shutil.which(command[0])
    require(executable is not None, f"missing executable: {command[0]}")
    result = subprocess.run([executable, *command[1:]], capture_output=True, text=True, encoding="utf-8", errors="replace")
    require(result.returncode == 0, f"{command[0]} failed ({result.returncode})")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-ip", required=True)
    parser.add_argument("--source-share", required=True)
    parser.add_argument("--target-ip", required=True)
    parser.add_argument("--phase", choices=("precopy", "final"), required=True)
    parser.add_argument("--write-fence-evidence")
    parser.add_argument("--project")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-target")
    args = parser.parse_args(argv)
    try:
        commands = plan(args.source_ip, args.source_share, args.target_ip, args.phase)
        if args.phase == "final":
            require(args.write_fence_evidence and args.project,
                    "final copy requires --write-fence-evidence and --project")
            fenced(args.write_fence_evidence, args.project)
        if not args.execute:
            print(json.dumps({"mode": "dry-run", "phase": args.phase, **commands}, indent=2))
            return 0
        require(os.name == "posix" and os.geteuid() == 0, "execute on the reviewed GCP bastion as root")
        require(args.confirm_target == commands["target"], "--confirm-target must exactly match the EFS target")
        with tempfile.TemporaryDirectory(prefix="emr-filestore-") as source, tempfile.TemporaryDirectory(prefix="emr-efs-") as target:
            source_cmd = [part.replace("${SOURCE_MOUNT}", source) for part in commands["source_mount"]]
            target_cmd = [part.replace("${TARGET_MOUNT}", target) for part in commands["target_mount"]]
            run(source_cmd)
            try:
                run(target_cmd)
                try:
                    for copy in commands["copies"]:
                        run([part.replace("${SOURCE_MOUNT}", source).replace("${TARGET_MOUNT}", target) for part in copy])
                    source_manifest = mapped_manifest(source)
                    target_manifest = mapped_manifest(target)
                finally:
                    run(["umount", target])
            finally:
                run(["umount", source])
        output = {"phase": args.phase, "final_delta": args.phase == "final",
                  "source_manifest_sha256": source_manifest["manifest_sha256"],
                  "target_manifest_sha256": target_manifest["manifest_sha256"],
                  "source_file_count": source_manifest["file_count"], "target_file_count": target_manifest["file_count"]}
        require(output["source_manifest_sha256"] == output["target_manifest_sha256"], "post-copy checksum mismatch")
        print(json.dumps(output, indent=2))
        return 0
    except (ConfigError, OSError) as exc:
        print(f"file failback blocked: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
