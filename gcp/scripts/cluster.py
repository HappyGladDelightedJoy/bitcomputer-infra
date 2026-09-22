#!/usr/bin/env python3
"""Plan or explicitly execute private GKE operations from the Bastion."""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys

from common import CommandError, ConfigError, read_config, require, run_json, validate_config


def base_command(config, action):
    infra = config["infrastructure"]
    return ["gcloud", "container", "clusters", action, infra["cluster_name"], f"--project={infra['project_id']}", f"--region={infra['region']}", "--format=json"]


def command_plan(config, operation):
    config = validate_config(config)
    infra, cluster = config["infrastructure"], config["cluster"]
    policy = cluster["provisioning"]
    pool = f"--node-pool={cluster['node_pool']}"
    if operation in ("plan", "create"):
        return [base_command(config, "create") + [
            f"--network={infra['network']}", f"--subnetwork={infra['subnetwork']}",
            "--enable-ip-alias", f"--cluster-secondary-range-name={infra['pod_range_name']}",
            f"--services-secondary-range-name={infra['service_range_name']}",
            "--enable-private-nodes", "--enable-private-endpoint", "--enable-ip-access", "--no-enable-dns-access",
            f"--master-ipv4-cidr={infra['master_ipv4_cidr_block']}",
            "--enable-master-authorized-networks", "--enable-authorized-networks-on-private-endpoint",
            "--no-enable-google-cloud-access", f"--master-authorized-networks={infra['bastion']['private_ip']}/32",
            f"--node-locations={','.join(cluster['node_locations'])}",
            f"--num-nodes={cluster['initial_nodes_per_zone']}", f"--machine-type={cluster['machine_type']}",
            f"--disk-size={cluster['disk_size_gb']}", f"--disk-type={policy['disk_type']}", f"--image-type={policy['node_image']}",
            f"--max-pods-per-node={cluster['max_pods_per_node']}", f"--release-channel={cluster['release_channel']}",
            f"--service-account={infra['node_service_account']}", "--scopes=https://www.googleapis.com/auth/cloud-platform",
            f"--tags={infra['node_network_tag']}", f"--workload-pool={infra['project_id']}.svc.id.goog", "--workload-metadata=GKE_METADATA",
            f"--gateway-api={policy['gateway_channel']}", f"--addons={','.join(policy['addons'])}",
            "--enable-shielded-nodes", "--shielded-secure-boot", "--shielded-integrity-monitoring",
            "--no-enable-basic-auth", "--no-issue-client-certificate", "--no-enable-autoscaling", "--no-enable-autoprovisioning",
            f"--logging={','.join(policy['logging'])}", f"--monitoring={','.join(policy['monitoring'])}", "--no-enable-managed-prometheus", "--quiet",
        ] + ([f"--cluster-version={policy['version']}"] if policy["version"] else [])]
    if operation == "status":
        return [base_command(config, "describe")]
    if operation == "credentials":
        return [base_command(config, "get-credentials") + ["--internal-ip"]]
    if operation == "delete":
        return [base_command(config, "delete") + ["--quiet"]]
    if operation == "reconcile-scaling":
        scaling = cluster["autoscaling"]
        flags = (["--enable-autoscaling", f"--min-nodes={scaling['min_nodes_per_zone']}",
                  f"--max-nodes={scaling['max_nodes_per_zone']}"] if scaling['enabled']
                 else ["--no-enable-autoscaling"])
        return [base_command(config, "update") + [pool, *flags, "--quiet"]]
    require(operation in ("activate", "standby"), "지원하지 않는 operation")
    count = 0 if operation == "standby" else cluster["active_nodes_per_zone"]
    commands = [base_command(config, "update") + [pool, "--no-enable-autoscaling", "--quiet"],
                base_command(config, "resize") + [pool, f"--num-nodes={count}", "--quiet"]]
    scaling = cluster["autoscaling"]
    if operation == "activate" and scaling["enabled"]:
        commands.append(base_command(config, "update") + [pool, "--enable-autoscaling", f"--min-nodes={scaling['min_nodes_per_zone']}", f"--max-nodes={scaling['max_nodes_per_zone']}", "--quiet"])
    return commands


def matches_resource(value, expected):
    if not isinstance(value, str):
        return False
    for prefix in ("https://www.googleapis.com/compute/v1/", "https://compute.googleapis.com/compute/v1/"):
        value = value.removeprefix(prefix)
    return value == expected or value == expected.rsplit("/", 1)[-1]


def validate_live_cluster(config, live):
    require(isinstance(live, dict), "클러스터 조회 결과가 객체가 아닙니다")
    infra, desired = config["infrastructure"], config["cluster"]
    require(live.get("name") == infra["cluster_name"] and live.get("location", live.get("zone")) == infra["region"], "조회된 cluster/region이 다릅니다")
    require(live.get("status") == "RUNNING", "클러스터가 RUNNING 상태가 아닙니다")
    require(not (live.get("autoscaling") or {}).get("enableNodeAutoprovisioning", False), "관리 범위 밖의 노드 자동 프로비저닝이 켜져 있습니다")
    for field in ("network", "subnetwork"):
        require(matches_resource(live.get(field), infra[field]), f"기존 클러스터의 {field}가 다릅니다")
    require(set(live.get("locations", [])) == set(desired["node_locations"]), "기존 node locations가 다릅니다")
    private = live.get("privateClusterConfig") or {}
    require(private.get("enablePrivateNodes") is True and private.get("enablePrivateEndpoint") is True, "클러스터가 private nodes/private endpoint 구성이 아닙니다")
    require(private.get("masterIpv4CidrBlock") == infra["master_ipv4_cidr_block"], "기존 control plane CIDR이 다릅니다")
    endpoints = live.get("controlPlaneEndpointsConfig") or {}
    require(not (endpoints.get("ipEndpointsConfig") or {}).get("enablePublicEndpoint", False), "공용 제어 영역 endpoint가 활성화되어 있습니다")
    require(not (endpoints.get("dnsEndpointConfig") or {}).get("allowExternalTraffic", False), "DNS endpoint 외부 접근이 활성화되어 있습니다")
    policy = live.get("ipAllocationPolicy") or {}
    require(policy.get("useIpAliases") is True and policy.get("clusterSecondaryRangeName") == infra["pod_range_name"] and policy.get("servicesSecondaryRangeName") == infra["service_range_name"], "기존 Pod/Service range가 다릅니다")
    require((live.get("workloadIdentityConfig") or {}).get("workloadPool") == f"{infra['project_id']}.svc.id.goog", "기존 Workload Identity pool이 다릅니다")
    authorized = live.get("masterAuthorizedNetworksConfig") or {}
    require(authorized.get("enabled") is True and authorized.get("privateEndpointEnforcementEnabled") is True, "사설 제어 영역 authorized networks가 적용되지 않았습니다")
    require(not authorized.get("gcpPublicCidrsAccessEnabled", False), "Google Cloud 외부 IP 전체 허용은 지원하지 않습니다")
    require({item.get("cidrBlock") for item in authorized.get("cidrBlocks", [])} == {f"{infra['bastion']['private_ip']}/32"}, "제어 영역은 지정 Bastion /32만 허용해야 합니다")
    pools = live.get("nodePools", [])
    require(isinstance(pools, list) and len(pools) == 1 and pools[0].get("name") == desired["node_pool"], "관리 대상 외 node pool이 있거나 default-pool이 없습니다")
    pool = pools[0]
    require(pool.get("status") == "RUNNING", "Node pool이 RUNNING 상태가 아닙니다")
    node = pool.get("config") or {}
    require(node.get("serviceAccount") == infra["node_service_account"], "기존 node service account가 다릅니다")
    require((node.get("workloadMetadataConfig") or {}).get("mode") == "GKE_METADATA", "Node pool의 GKE metadata server가 활성화되지 않았습니다")
    require(node.get("machineType") == desired["machine_type"], "기존 node machine type이 다릅니다")
    require(infra["node_network_tag"] in node.get("tags", []), "Node firewall tag가 없습니다")


def scaling_matches(config, live):
    desired = config['cluster']['autoscaling']
    actual = live['nodePools'][0].get('autoscaling') or {}
    return (actual.get('enabled', False) == desired['enabled'] and
            (not desired['enabled'] or
             (actual.get('minNodeCount') == desired['min_nodes_per_zone'] and
              actual.get('maxNodeCount') == desired['max_nodes_per_zone'] and
              not actual.get('totalMinNodeCount') and not actual.get('totalMaxNodeCount'))))


def execute_operation(config, operation, cloud=run_json, *, confirm_project=None, confirm_no_production_traffic=False, confirm_failback_complete=False, kubeconfig=None):
    config = validate_config(config)
    require(operation != "plan", "plan은 실행할 수 없습니다")
    infra = config["infrastructure"]
    require(confirm_project == infra["project_id"], "--confirm-project 값이 대상 project_id와 같아야 합니다")
    if operation in ("standby", "delete"):
        require(
            confirm_no_production_traffic,
            f"{operation}에는 --confirm-no-production-traffic 확인이 필요합니다",
        )
    if operation == "delete":
        require(confirm_failback_complete, "delete에는 --confirm-failback-complete 확인이 필요합니다")
    commands = command_plan(config, operation)
    describe = base_command(config, "describe")
    if operation == "create":
        existing = cloud(["gcloud", "container", "clusters", "list", f"--project={infra['project_id']}", "--format=json"])
        require(isinstance(existing, list), "클러스터 목록 응답이 배열이 아닙니다")
        candidates = [item for item in existing if item.get("name") == infra["cluster_name"]]
        if candidates:
            require(len(candidates) == 1 and candidates[0].get("location", candidates[0].get("zone")) == infra["region"], "동일 이름 클러스터가 다른 location에 있습니다")
            validate_live_cluster(config, cloud(describe))
            return {"result": "already-exists", "cluster": infra["cluster_name"]}
        require(config['cluster']['provisioning']['version'] is not None,
                '신규 생성 전 YAML provisioning.version에 해당 리전에서 확인한 정확한 GKE 버전을 지정하세요')
        cloud(commands[0])
        validate_live_cluster(config, cloud(describe))
        return {"result": "created", "cluster": infra["cluster_name"]}
    live = cloud(describe)
    validate_live_cluster(config, live)
    if operation == "reconcile-scaling":
        if not scaling_matches(config, live):
            cloud(commands[0])
            live = cloud(describe)
            validate_live_cluster(config, live)
            require(scaling_matches(config, live), 'autoscaling 정책 적용을 확인하지 못했습니다')
        return {'result': 'scaling-reconciled', 'cluster': infra['cluster_name']}
    if operation == "delete":
        cloud(commands[0], expect_json=False)
        return {"result": "deleted", "cluster": infra["cluster_name"]}
    if operation == "status":
        return {"result": "valid", "cluster": infra["cluster_name"], "status": live["status"]}
    if operation == "credentials":
        require(kubeconfig is not None, "credentials에는 전용 --kubeconfig 경로가 필요합니다")
        target = Path(kubeconfig)
        require(not target.is_symlink(), "kubeconfig는 symlink일 수 없습니다")
        target = target.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        environment = os.environ.copy()
        environment["KUBECONFIG"] = str(target)
        cloud(commands[0], env=environment, expect_json=False)
        if target.exists():
            target.chmod(0o600)
        return {"result": "credentials-written", "kubeconfig": str(target)}
    for command in commands:
        cloud(command)
    validate_live_cluster(config, cloud(describe))
    count = 0 if operation == "standby" else config["cluster"]["active_nodes_per_zone"]
    return {"result": "capacity-requested", "mode": operation, "nodes_per_zone": count, "zone_count": len(config["cluster"]["node_locations"]), "next": "smoke.py로 Ready/업무 상태를 별도 검증하세요"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("plan", "create", "credentials", "reconcile-scaling", "activate", "standby", "status", "delete"))
    parser.add_argument("--config", required=True)
    parser.add_argument("--execute", action="store_true", help="생략하면 API 호출 없이 명령만 표시")
    parser.add_argument("--confirm-project")
    parser.add_argument("--confirm-no-production-traffic", action="store_true")
    parser.add_argument("--confirm-failback-complete", action="store_true")
    parser.add_argument("--kubeconfig")
    args = parser.parse_args(argv)
    config = validate_config(read_config(args.config))
    if not args.execute:
        nodes = 0 if args.operation in ("standby", "delete") else config["cluster"]["active_nodes_per_zone"] if args.operation == "activate" else config["cluster"]["initial_nodes_per_zone"]
        print(f"DRY RUN: {config['infrastructure']['project_id']} / {config['infrastructure']['cluster_name']}")
        print(f"regional 노드 수: 존별 {nodes} × {len(config['cluster']['node_locations'])}개 존 (자동 확장 활성 시 범위 내 변동)")
        for command in command_plan(config, args.operation):
            print(shlex.join(command))
        if args.operation == "credentials":
            print("실행 시 --kubeconfig로 전용 파일을 지정하세요.")
        return
    result = execute_operation(
        config,
        args.operation,
        confirm_project=args.confirm_project,
        confirm_no_production_traffic=args.confirm_no_production_traffic,
        confirm_failback_complete=args.confirm_failback_complete,
        kubeconfig=args.kubeconfig,
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ConfigError, CommandError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
