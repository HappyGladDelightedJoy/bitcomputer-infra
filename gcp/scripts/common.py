"""Validated, non-secret input contract for local GCP operations."""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from cluster_policy import validate_policy


class ConfigError(ValueError):
    pass


class CommandError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ConfigError(message)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"JSON 파일을 읽을 수 없습니다: {path}") from exc


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def yaml_module():
    try:
        import yaml
        return yaml
    except ImportError as exc:
        raise ConfigError("YAML 설정에는 PyYAML 6.0.3이 필요합니다. 로컬/제작 환경에서 gcp/requirements.txt로 준비하고 Bastion 이미지에 포함하세요.") from exc


def read_config(path):
    if Path(path).suffix.lower() == '.json':
        return read_json(path)
    yaml = yaml_module()

    class UniqueLoader(yaml.SafeLoader):
        pass

    def mapping(loader, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            require(isinstance(key, str), "YAML 키는 문자열이어야 합니다")
            require(key not in result, f"중복 YAML 키: {key}")
            result[key] = loader.construct_object(value_node, deep=deep)
        return result

    UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    try:
        value = yaml.load(Path(path).read_text(encoding='utf-8-sig'), Loader=UniqueLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"YAML 파일을 읽을 수 없습니다: {path}") from exc
    require(isinstance(value, dict), "YAML 설정은 객체여야 합니다")
    return value


def write_config(path, value):
    if Path(path).suffix.lower() == '.json':
        return write_json(path, value)
    rendered = yaml_module().safe_dump(value, allow_unicode=True, sort_keys=False)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
        stream.write(rendered)


def name(value, field):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,61}[a-z0-9]|[a-z]", value), f"잘못된 {field}")
    return value


def integer(value, field, minimum, maximum):
    require(type(value) is int and minimum <= value <= maximum, f"{field}: {minimum}~{maximum} 정수가 필요합니다")
    return value


def private_ipv4(value, field):
    try:
        address = ipaddress.IPv4Address(value)
    except (ipaddress.AddressValueError, TypeError) as exc:
        raise ConfigError(f"잘못된 {field}") from exc
    require(any(address in ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")), f"{field}: RFC1918 주소가 필요합니다")
    return str(address)


def resource_path(value, expected, field):
    require(isinstance(value, str), f"잘못된 {field}")
    for prefix in ("https://www.googleapis.com/compute/v1/", "https://compute.googleapis.com/compute/v1/"):
        value = value.removeprefix(prefix)
    require(re.fullmatch(expected, value) is not None, f"{field}: project/region 또는 리소스 경로가 일치하지 않습니다")
    return value


def service_account(value, project, field):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]@" + re.escape(project) + r"\.iam\.gserviceaccount\.com", value), f"잘못된 {field}")
    return value


def select(value, keys, field):
    require(isinstance(value, dict), f"{field}: 객체가 필요합니다")
    require(all(key in value for key in keys), f"{field}: 필수 항목이 누락됐습니다")
    return {key: value[key] for key in keys}


def sanitize_handoff(raw):
    keys = ("schema_version", "project_id", "region", "cluster_name", "network", "subnetwork", "pod_range_name", "service_range_name", "master_ipv4_cidr_block", "node_service_account", "node_network_tag", "bastion", "artifact_registry", "sql", "redis", "filestore", "app_bucket", "secrets")
    result = select(raw, keys, "handoff")
    require(type(result["schema_version"]) is int and result["schema_version"] == 1, "지원하지 않는 handoff schema_version")
    project = result["project_id"]
    require(isinstance(project, str) and re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project), "잘못된 project_id")
    region = result["region"]
    require(isinstance(region, str) and re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", region), "잘못된 region")
    for field in ("cluster_name", "pod_range_name", "service_range_name", "node_network_tag"):
        name(result[field], field)
    require(result["pod_range_name"] != result["service_range_name"], "Pod/Service range 이름이 같을 수 없습니다")
    result["network"] = resource_path(result["network"], rf"projects/{re.escape(project)}/global/networks/[a-z][a-z0-9-]*", "network")
    result["subnetwork"] = resource_path(result["subnetwork"], rf"projects/{re.escape(project)}/regions/{re.escape(region)}/subnetworks/[a-z][a-z0-9-]*", "subnetwork")
    try:
        control = ipaddress.IPv4Network(result["master_ipv4_cidr_block"])
    except (ValueError, TypeError) as exc:
        raise ConfigError("잘못된 master_ipv4_cidr_block") from exc
    require(control.prefixlen == 28, "제어 영역 CIDR은 /28이어야 합니다")
    private_ipv4(str(control.network_address), "master_ipv4_cidr_block")
    service_account(result["node_service_account"], project, "node_service_account")
    bastion = select(result["bastion"], ("name", "zone", "private_ip"), "bastion")
    name(bastion["name"], "bastion.name")
    require(isinstance(bastion["zone"], str) and re.fullmatch(re.escape(region) + r"-[a-z]", bastion["zone"]), "bastion.zone: region 불일치")
    bastion["private_ip"] = private_ipv4(bastion["private_ip"], "bastion.private_ip")
    require(ipaddress.ip_address(bastion["private_ip"]) not in control, "Bastion IP와 제어 영역 CIDR이 겹칩니다")
    result["bastion"] = bastion
    registry = select(result["artifact_registry"], ("images", "mirror", "charts"), "artifact_registry")
    for value in registry.values():
        require(isinstance(value, str) and re.fullmatch(re.escape(region) + r"-docker\.pkg\.dev/" + re.escape(project) + r"/[a-z][a-z0-9-]*", value), "Artifact Registry project/region이 일치하지 않습니다")
    result["artifact_registry"] = registry
    secret = select(result["secrets"], ("app_secret_id", "eso_service_account"), "secrets")
    name(secret["app_secret_id"], "app_secret_id")
    service_account(secret["eso_service_account"], project, "eso_service_account")
    result["secrets"] = secret
    require(isinstance(result["app_bucket"], str) and re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", result["app_bucket"]), "잘못된 app_bucket")
    if result["sql"] is not None:
        sql = select(result["sql"], ("instance_name", "connection_name", "private_ip", "database_name", "role"), "sql")
        name(sql["instance_name"], "sql.instance_name")
        require(sql["connection_name"] == f"{project}:{region}:{sql['instance_name']}", "SQL connection_name 불일치")
        sql["private_ip"] = private_ipv4(sql["private_ip"], "sql.private_ip")
        require(isinstance(sql["database_name"], str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", sql["database_name"]), "잘못된 database_name")
        require(sql["role"] in ("primary", "replica", "external_replica"), "잘못된 sql.role")
        result["sql"] = sql
    if result["redis"] is not None:
        redis = select(result["redis"], ("host", "port"), "redis")
        redis["host"] = private_ipv4(redis["host"], "redis.host")
        integer(redis["port"], "redis.port", 1, 65535)
        result["redis"] = redis
    if result["filestore"] is not None:
        storage = select(result["filestore"], ("ip_address", "file_share"), "filestore")
        storage["ip_address"] = private_ipv4(storage["ip_address"], "filestore.ip_address")
        require(isinstance(storage["file_share"], str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,15}", storage["file_share"]), "잘못된 file_share")
        result["filestore"] = storage
    return result


def sanitize_settings(cluster, kubernetes, infra):
    require(isinstance(cluster, dict), "cluster: 객체가 필요합니다")
    provisioning = validate_policy(cluster.get('provisioning'), require)
    cluster = select(cluster, ("name", "node_pool", "node_locations", "release_channel", "machine_type", "disk_size_gb", "max_pods_per_node", "initial_nodes_per_zone", "active_nodes_per_zone", "autoscaling"), "cluster")
    require(cluster["name"] == infra["cluster_name"], "cluster name 불일치")
    require(cluster["node_pool"] == "default-pool", "관리 대상 node_pool은 default-pool입니다")
    zones = cluster["node_locations"]
    require(isinstance(zones, list) and 1 <= len(zones) <= 3 and all(isinstance(zone, str) and re.fullmatch(re.escape(infra["region"]) + r"-[a-z]", zone) for zone in zones), "node_locations: region 내 1~3개 존이 필요합니다")
    require(len(set(zones)) == len(zones), "node_locations 중복")
    require(cluster["release_channel"] in ("regular", "stable"), "release_channel은 regular 또는 stable이어야 합니다")
    name(cluster["machine_type"], "machine_type")
    integer(cluster["disk_size_gb"], "disk_size_gb", 20, 1024)
    integer(cluster["max_pods_per_node"], "max_pods_per_node", 8, 110)
    integer(cluster["initial_nodes_per_zone"], "initial_nodes_per_zone", 1, 10)
    integer(cluster["active_nodes_per_zone"], "active_nodes_per_zone", 1, 10)
    scaling = select(cluster["autoscaling"], ("enabled", "min_nodes_per_zone", "max_nodes_per_zone"), "autoscaling")
    require(type(scaling["enabled"]) is bool, "autoscaling.enabled는 bool이어야 합니다")
    low = integer(scaling["min_nodes_per_zone"], "min_nodes_per_zone", 1, 10)
    high = integer(scaling["max_nodes_per_zone"], "max_nodes_per_zone", 1, 100)
    require(low <= cluster["active_nodes_per_zone"] <= high, "활성 노드 수는 autoscaling 최소·최대 범위 안이어야 합니다")
    cluster["autoscaling"] = scaling
    cluster['provisioning'] = provisioning
    kube = select(kubernetes, ("namespace", "required_deployments", "required_claims"), "kubernetes")
    name(kube["namespace"], "namespace")
    for field in ("required_deployments", "required_claims"):
        require(isinstance(kube[field], list), f"{field}: 배열이 필요합니다")
        for item in kube[field]:
            name(item, field)
        require(len(set(kube[field])) == len(kube[field]), f"{field}: 중복")
    require(bool(kube["required_deployments"]), "검증할 Deployment를 지정해야 합니다")
    return cluster, kube


def validate_config(value):
    require(isinstance(value, dict) and type(value.get("schema_version")) is int and value["schema_version"] == 1, "지원하지 않는 config schema_version")
    infra = sanitize_handoff(value.get("infrastructure"))
    cluster, kube = sanitize_settings(value.get("cluster"), value.get("kubernetes"), infra)
    return {"schema_version": 1, "infrastructure": infra, "cluster": cluster, "kubernetes": kube}


def kube_context(config):
    infra = config["infrastructure"]
    return f"gke_{infra['project_id']}_{infra['region']}_{infra['cluster_name']}"


def run_json(argv, *, env=None, timeout=1800, expect_json=True):
    executable = shutil.which(argv[0])
    if not executable:
        raise CommandError(f"실행 파일을 찾을 수 없습니다: {argv[0]}")
    mutation = (argv[:3] == ['gcloud', 'container', 'clusters'] and len(argv) > 3
                and argv[3] in ('create', 'update', 'resize', 'delete', 'get-credentials'))
    live = mutation or not expect_json
    if live:
        print('실행 중: ' + ' '.join(argv[:4]), flush=True)
    try:
        result = subprocess.run([executable, *argv[1:]], check=False,
                                stdout=subprocess.PIPE if expect_json else None,
                                stderr=None if live else subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CommandError(f"명령 실행 실패: {argv[0]}") from exc
    if result.returncode:
        detail = (result.stderr or "위 터미널 오류를 확인하세요").strip()[:2000]
        raise CommandError(f"{argv[0]} 실패({result.returncode}): {detail}")
    if not expect_json or not result.stdout.strip():
        return None
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise CommandError(f"{argv[0]} 응답이 JSON이 아닙니다") from exc
