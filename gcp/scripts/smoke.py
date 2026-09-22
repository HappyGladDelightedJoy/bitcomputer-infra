#!/usr/bin/env python3
"""Read-only GKE capacity and rollout checks; not a replication or business test."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shlex
import sys

from cluster import base_command, validate_live_cluster, scaling_matches
from common import CommandError, ConfigError, kube_context, read_config, require, run_json, validate_config


def kubectl(config, kubeconfig, resource, *, namespaced=False):
    command = ["kubectl", f"--kubeconfig={Path(kubeconfig).resolve()}", f"--context={kube_context(config)}", "--request-timeout=30s"]
    if namespaced:
        command.append(f"--namespace={config['kubernetes']['namespace']}")
    return command + ["get", resource, "-o", "json"]


def items(value, kind):
    require(isinstance(value, dict) and isinstance(value.get("items"), list), f"{kind}: 목록 응답이 아닙니다")
    require(all(isinstance(item, dict) for item in value["items"]), f"{kind}: 잘못된 항목")
    return value["items"]


def inspect_cluster(config, mode, kubeconfig, cloud=run_json):
    config = validate_config(config)
    require(mode in ("platform", "active", "standby"), "지원하지 않는 smoke mode")
    live = cloud(base_command(config, "describe"))
    validate_live_cluster(config, live)
    if mode == "standby":
        require(not (live["nodePools"][0].get("autoscaling") or {}).get("enabled", False), "standby에서 autoscaling이 켜져 있습니다")
    else:
        require(scaling_matches(config, live), 'autoscaling 활성화 또는 존별 최소/최대 설정 불일치')
    nodes = items(cloud(kubectl(config, kubeconfig, "nodes")), "Node")
    if mode == "standby":
        require(not nodes, "아직 Node가 남아 있습니다. 축소 완료 후 다시 확인하세요")
        return {"result": "standby", "nodes": 0, "business_verified": False}
    counts = Counter()
    for node in nodes:
        metadata = node.get("metadata") or {}
        ready = any(condition.get("type") == "Ready" and condition.get("status") == "True" for condition in (node.get("status") or {}).get("conditions", []))
        require(ready and not metadata.get("deletionTimestamp"), f"Node가 Ready가 아닙니다: {metadata.get('name')}")
        counts[(metadata.get("labels") or {}).get("topology.kubernetes.io/zone")] += 1
    cluster = config["cluster"]
    expected = cluster["initial_nodes_per_zone"] if mode == "platform" else cluster["active_nodes_per_zone"]
    require(set(counts) == set(cluster["node_locations"]) and all(counts[zone] >= expected for zone in cluster["node_locations"]), "존별 Ready 노드 수가 부족하거나 예상하지 않은 존의 노드가 있습니다")
    result = {"result": "ready", "nodes_by_zone": dict(counts), "business_verified": False}
    if mode == "platform":
        return result
    deployments = items(cloud(kubectl(config, kubeconfig, "deployments", namespaced=True)), "Deployment")
    by_name = {item.get("metadata", {}).get("name"): item for item in deployments}
    for deployment_name in config["kubernetes"]["required_deployments"]:
        require(deployment_name in by_name, f"Deployment가 없습니다: {deployment_name}")
        deployment = by_name[deployment_name]
        desired = deployment.get("spec", {}).get("replicas", 1)
        status = deployment.get("status") or {}
        require(type(desired) is int and desired > 0, f"Deployment 목표 replica가 0입니다: {deployment_name}")
        require(status.get("observedGeneration", 0) >= deployment.get("metadata", {}).get("generation", 1), f"새 Deployment generation이 반영되지 않았습니다: {deployment_name}")
        require(all(status.get(field, 0) == desired for field in ("replicas", "readyReplicas", "availableReplicas", "updatedReplicas")) and status.get("unavailableReplicas", 0) == 0, f"Deployment 롤아웃 미완료: {deployment_name}")
    claims = items(cloud(kubectl(config, kubeconfig, "persistentvolumeclaims", namespaced=True)), "PVC")
    claims_by_name = {item.get("metadata", {}).get("name"): item for item in claims}
    for claim_name in config["kubernetes"]["required_claims"]:
        require(claims_by_name.get(claim_name, {}).get("status", {}).get("phase") == "Bound", f"필수 PVC가 Bound 상태가 아닙니다: {claim_name}")
    result["deployments"] = config["kubernetes"]["required_deployments"]
    result["claims"] = config["kubernetes"]["required_claims"]
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--mode", choices=("platform", "active", "standby"), required=True)
    parser.add_argument("--kubeconfig", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args(argv)
    config = validate_config(read_config(args.config))
    if not args.execute:
        print("DRY RUN: 조회만 수행하며 AWS·DNS·DB 승격은 변경하지 않습니다")
        print(shlex.join(base_command(config, "describe")))
        print(shlex.join(kubectl(config, args.kubeconfig, "nodes")))
        if args.mode == "active":
            for kind in ("deployments", "persistentvolumeclaims"):
                print(shlex.join(kubectl(config, args.kubeconfig, kind, namespaced=True)))
        return
    require(args.confirm_project == config["infrastructure"]["project_id"], "--confirm-project가 대상 프로젝트와 다릅니다")
    print(json.dumps(inspect_cluster(config, args.mode, args.kubeconfig), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ConfigError, CommandError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
