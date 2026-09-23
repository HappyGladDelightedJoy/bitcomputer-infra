"""Cumulative local deployment phases, analogous to scripts/deploy_contract.py."""
import copy

STAGES = ('connection', 'standby', 'foundation', 'cluster', 'delivery')
FLAGS = ('bastion_enabled', 'redis_enabled', 'filestore_enabled', 'edge_enabled',
         'certificate_enabled', 'gitops_enabled', 'gitops_repository_enabled',
         'enable_workload_identity_bindings')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sql_phase(live):
    require(live.get('state') == 'RUNNABLE', 'Cloud SQL이 RUNNABLE 상태가 아닙니다')
    if live.get('instanceType') == 'READ_REPLICA_INSTANCE':
        return 'REPLICATING'
    require(live.get('instanceType') == 'CLOUD_SQL_INSTANCE' and not live.get('masterInstanceName'),
            '독립 primary/복제본 역할을 확인할 수 없습니다')
    return 'PROMOTED'


def stage_variables(stage, phase):
    require(stage in STAGES and phase in ('REPLICATING', 'PROMOTED'), '지원하지 않는 단계/DB 역할')
    require(stage != 'delivery' or phase == 'PROMOTED', '앱 활성화 입력에는 먼저 수동 DB 승격이 필요합니다')
    active = STAGES.index(stage) >= STAGES.index('foundation')
    bindings = STAGES.index(stage) >= STAGES.index('cluster')
    return dict(bastion_enabled=active, redis_enabled=active, filestore_enabled=active,
                edge_enabled=active, certificate_enabled=True, gitops_enabled=True,
                gitops_repository_enabled=stage != 'connection',
                enable_workload_identity_bindings=bindings, dms_lifecycle_phase=phase)


def check_forward(prior, desired):
    for key in FLAGS:
        require(not prior.get(key) or desired[key], f'{key}를 끄는 단계 역행은 지원하지 않습니다')
    require(prior.get('dms_lifecycle_phase') != 'PROMOTED' or desired['dms_lifecycle_phase'] == 'PROMOTED',
            '승격된 DB를 복제본 입력으로 되돌릴 수 없습니다')


def backup_only(change):
    before, after = copy.deepcopy(change.get('before') or {}), copy.deepcopy(change.get('after') or {})
    try:
        old_backup = before['settings'][0]['backup_configuration'][0]
        new_backup = after['settings'][0]['backup_configuration'][0]
        old_enabled, new_enabled = old_backup.pop('enabled'), new_backup.pop('enabled')
        old_time, new_time = old_backup.pop('start_time', None), new_backup.pop('start_time', None)
    except (KeyError, IndexError, TypeError, AttributeError):
        return False
    # DMS promotion can enable backups with a service-selected time.
    time_restore = old_time != new_time and new_time == '18:00'
    return (type(old_enabled) is bool and new_enabled is True
            and (old_time == new_time or time_restore)
            and (old_enabled is False or time_restore) and before == after)

def review_plan(plan, stage, phase, project, name, region):
    require(not plan.get('errored'), '오류가 있는 Terraform plan')
    require(all(c.get('status') == 'pass' for c in plan.get('checks', [])),
            'Terraform check가 실패했거나 아직 확인되지 않았습니다')
    values = {k: v.get('value') for k, v in plan.get('variables', {}).items()}
    for key, expected in dict(project_id=project, name=name, region=region,
                              **stage_variables(stage, phase)).items():
        require(values.get(key) == expected, f'plan 입력 불일치: {key}')
    require(all(values.get(k) is True for k in ('vpn_enabled', 'sql_enabled', 'dms_enabled', 'dms_connectivity_verified')),
            '기존 VPN·SQL·DMS 입력 또는 연결 검증 기록이 누락되었습니다')
    require(values.get('sql_create_database') is False, '복제 대상 DB를 새로 생성할 수 없습니다')
    tunnels = values.get('tunnels') or {}
    require(len(tunnels) in (2, 4) and len(values.get('peer_interfaces') or {}) == len(tunnels)
            and set(values.get('shared_secrets') or {}) == set(tunnels)
            and bool(values.get('external_source')) and bool(values.get('replication_password')),
            'VPN·복제 입력 파일이 누락되었습니다')
    changes = []
    for item in plan.get('resource_changes', []):
        if item.get('mode') == 'data':
            continue
        change = item.get('change') or {}
        actions = change.get('actions', [])
        if actions in ([], ['no-op']):
            continue
        address = item['address']
        require(actions in (['create'], ['update']), f'삭제·교체·알 수 없는 동작 차단: {address}')
        require(not address.startswith(('module.network.', 'module.vpn.', 'module.dms.')),
                f'기존 Pilot Light 리소스 변경 차단: {address}')
        if address.startswith('module.sql.'):
            require(phase == 'PROMOTED' and actions == ['update'] and backup_only(change),
                    'SQL 변경은 승격 후 백업 활성화·선언된 백업 시각(18:00) 복원만 허용합니다')
        changes.append({'address': address, 'actions': actions})
    return changes
