#!/usr/bin/env python3
"""Convert Terraform output to a non-secret, validated GKE operations file."""
import argparse
import json
import sys

from common import ConfigError, read_json, read_config, require, sanitize_handoff, sanitize_settings, write_config


def build_config(terraform_output, deployment):
    require(isinstance(terraform_output, dict) and isinstance(terraform_output.get("handoff"), dict), "Terraform handoff output이 없습니다")
    infra = sanitize_handoff(terraform_output["handoff"].get("value"))
    require(isinstance(deployment, dict) and type(deployment.get("schema_version")) is int and deployment["schema_version"] == 1, "지원하지 않는 deployment schema_version")
    for field in ("project_id", "region"):
        require(deployment.get(field) == infra[field], f"deployment {field}와 Terraform output이 다릅니다")
    cluster, kube = sanitize_settings(deployment.get("cluster"), deployment.get("kubernetes"), infra)
    return {"schema_version": 1, "infrastructure": infra, "cluster": cluster, "kubernetes": kube}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terraform-output", required=True)
    parser.add_argument("--deployment", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    value = build_config(read_json(args.terraform_output), read_config(args.deployment))
    write_config(args.output, value)
    print(json.dumps({"result": "written", "path": args.output, "project_id": value["infrastructure"]["project_id"]}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ConfigError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
