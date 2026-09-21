"""Validated creation policy; defaults preserve pre-YAML operational files."""
import copy
import re

DEFAULTS = {
    'version': None, 'private_nodes': True, 'private_endpoint': True,
    'dns_access': False, 'shielded_nodes': True, 'secure_boot': True,
    'integrity_monitoring': True, 'basic_auth': False, 'client_certificate': False,
    'node_autoprovisioning': False, 'node_image': 'COS_CONTAINERD',
    'disk_type': 'pd-balanced', 'gateway_channel': 'standard',
    'addons': ['HttpLoadBalancing', 'HorizontalPodAutoscaling', 'GcePersistentDiskCsiDriver', 'GcpFilestoreCsiDriver'],
    'logging': ['SYSTEM'], 'monitoring': ['SYSTEM'], 'managed_prometheus': False,
}


def validate_policy(raw, require):
    policy = copy.deepcopy(DEFAULTS if raw is None else raw)
    require(isinstance(policy, dict) and set(policy) == set(DEFAULTS), 'provisioning 필드 누락/오타: 템플릿의 전체 정책을 지정하세요')
    version = policy['version']
    require(version is None or isinstance(version, str) and re.fullmatch(r'1\.[0-9]+\.[0-9]+-gke\.[0-9]+', version), 'GKE 생성 버전은 정확한 1.x.y-gke.z 또는 null이어야 합니다')
    for key, expected in DEFAULTS.items():
        if type(expected) is bool:
            require(policy[key] is expected, f'provisioning.{key}: 사설 DR 보안/운영 정책을 변경할 수 없습니다')
    for key in ('node_image', 'disk_type', 'gateway_channel'):
        require(policy[key] == DEFAULTS[key], f'지원하지 않는 provisioning.{key}')
    require(isinstance(policy['addons'], list) and set(policy['addons']) == set(DEFAULTS['addons']) and len(policy['addons']) == len(DEFAULTS['addons']), 'DR 필수 addons 목록이 다릅니다')
    for key in ('logging', 'monitoring'):
        require(policy[key] in (['SYSTEM'], ['NONE']), f'{key}: SYSTEM 또는 NONE만 지원합니다')
    return policy
