#!/usr/bin/env python3
"""Validate the non-secret GCP DR input inventory and report stage readiness."""
from __future__ import annotations

import argparse
import ipaddress
import json
import re

from common import ConfigError, read_json, require, write_json


FORBIDDEN_KEYS = ("password", "private_key", "client_key", "shared_secret", "psk", "token")
GCP_CIDR_KEYS = ("app_cidr", "pod_cidr", "service_cidr", "psa_cidr", "master_cidr", "image_build_cidr")
REQUIRED_DIGESTS = ("frontend", "springBoot", "sqlProxy", "externalSecrets", "argocd", "argocdRedis")


def _walk_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key).lower()
            yield from _walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_keys(child)


def _network(value, label):
    try:
        result = ipaddress.ip_network(value, strict=True)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label}은 올바른 CIDR이어야 합니다") from exc
    require(result.version == 4 and result.is_private, f"{label}은 사설 IPv4 CIDR이어야 합니다")
    return result


def validate(value):
    require(isinstance(value, dict), "운영 입력은 JSON object여야 합니다")
    require(value.get("schema_version") == 1, "지원하는 schema_version은 1입니다")
    for key in _walk_keys(value):
        require(not any(fragment in key for fragment in FORBIDDEN_KEYS), f"비밀값 필드는 운영 입력에 둘 수 없습니다: {key}")

    project_id = value.get("project_id", "")
    require(re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project_id) is not None, "유효한 project_id가 필요합니다")
    for key in ("project_name", "name", "cluster_name"):
        candidate = value.get(key, "")
        require(candidate and "poc" not in candidate.lower(), f"{key}에는 PoC 이름을 사용할 수 없습니다")
    require(value.get("region") == "asia-northeast3", "DR region은 asia-northeast3이어야 합니다")
    require(str(value.get("zone", "")).startswith("asia-northeast3-"), "zone은 DR region에 속해야 합니다")

    github = value.get("github", {})
    require(str(github.get("owner_id", "")).isdigit(), "GitHub owner numeric ID가 필요합니다")
    repositories = github.get("repositories", {})
    require(set(repositories) == {"emr", "gitops"}, "GitHub emr/gitops 저장소가 필요합니다")
    for repository in repositories.values():
        require(str(repository.get("id", "")).isdigit(), "GitHub repository numeric ID가 필요합니다")
        require(re.fullmatch(r"[^/ ]+/[^/ ]+", repository.get("name", "")) is not None, "GitHub owner/repository 이름이 필요합니다")

    network = value.get("network", {})
    gcp_networks = [_network(network.get(key), f"network.{key}") for key in GCP_CIDR_KEYS]
    for index, left in enumerate(gcp_networks):
        for right in gcp_networks[index + 1:]:
            require(not left.overlaps(right), f"GCP CIDR이 중복됩니다: {left}, {right}")
    aws = value.get("aws_source", {})
    aws_vpc = _network(aws.get("vpc_cidr"), "aws_source.vpc_cidr")
    for cidr in aws.get("data_cidrs", []):
        subnet = _network(cidr, "aws_source.data_cidrs")
        require(subnet.subnet_of(aws_vpc), f"AWS data CIDR은 AWS VPC에 포함돼야 합니다: {subnet}")
    for cidr in gcp_networks:
        require(not cidr.overlaps(aws_vpc), f"GCP와 AWS CIDR이 중복됩니다: {cidr}, {aws_vpc}")

    dynamic = value.get("dynamic", {})
    bastion_image = dynamic.get("bastion_image")
    require(
        bastion_image is None or re.fullmatch(r"projects/[a-z][a-z0-9-]+/global/images/[a-z][a-z0-9-]*", bastion_image) is not None,
        "bastion_image는 family가 아닌 immutable image self-link여야 합니다",
    )
    gke_version = dynamic.get("gke_version")
    verified_at = dynamic.get("gke_version_verified_at")
    require(
        (gke_version is None and verified_at is None)
        or (
            re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+-gke[.][0-9]+", str(gke_version)) is not None
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", str(verified_at)) is not None
        ),
        "GKE 버전은 확인일과 함께 정확한 x.y.z-gke.build 형식이어야 합니다",
    )
    digests = dynamic.get("image_digests", {})
    require(set(digests) == set(REQUIRED_DIGESTS), "필수 이미지 digest inventory가 필요합니다")
    for digest in digests.values():
        require(digest is None or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is not None, "이미지는 sha256 digest로 고정해야 합니다")
    return value


def _stage(*missing):
    values = [item for item in missing if item]
    return {"ready": not values, "missing": values}


def readiness(value):
    validate(value)
    dynamic = value["dynamic"]
    foundation = _stage(None if dynamic.get("bastion_image") else "dynamic.bastion_image")
    vpn = _stage(
        None if len(dynamic.get("vpn_peer_interfaces", {})) in (2, 4) else "dynamic.vpn_peer_interfaces",
        None if len(dynamic.get("vpn_tunnels", {})) in (2, 4) else "dynamic.vpn_tunnels",
    )
    data = _stage(
        None if vpn["ready"] else "vpn",
        None if dynamic.get("rds_private_source_ip") else "dynamic.rds_private_source_ip",
        None if dynamic.get("replication_username") else "dynamic.replication_username",
    )
    cluster = _stage(
        None if foundation["ready"] else "foundation",
        None if dynamic.get("gke_version") else "dynamic.gke_version",
    )
    release = _stage(*[f"dynamic.image_digests.{name}" for name in REQUIRED_DIGESTS if not dynamic["image_digests"].get(name)])
    return {
        "bootstrap": {"ready": True, "missing": []},
        "foundation": foundation,
        "vpn": vpn,
        "data": data,
        "cluster": cluster,
        "release": release,
    }


def render_bootstrap(value, output):
    validate(value)
    rendered = {
        "project_id": value["project_id"],
        "region": value["region"],
        "project_name": value["project_name"],
        "bastion_image_build_operators": value["bastion_image_build_operators"],
        "bastion_image_build_subnet_cidr": value["network"]["image_build_cidr"],
        "bastion_image_build_zone": value["zone"],
        "state_bucket_name": value["state_bucket_name"],
        "tools_bucket_name": value["tools_bucket_name"],
        "repository_names": value["repository_names"],
        "github_ci_enabled": True,
        "github_owner_id": value["github"]["owner_id"],
        "github_repositories": value["github"]["repositories"],
    }
    write_json(output, rendered)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("status")
    render = subparsers.add_parser("render-bootstrap")
    render.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    value = validate(read_json(args.input))
    if args.command == "status":
        print(json.dumps(readiness(value), indent=2, ensure_ascii=False))
    else:
        render_bootstrap(value, args.output)


if __name__ == "__main__":
    try:
        main()
    except (ConfigError, FileExistsError) as exc:
        raise SystemExit(str(exc))
