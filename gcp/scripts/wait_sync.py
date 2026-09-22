"""Wait for the DR root and its child Applications without requiring active workloads."""
import argparse
import json
from pathlib import Path
import re
import sys
import time

from common import CommandError, kube_context, read_config, require, run_json, validate_config

ROOT_APP = 'gcp-dr-root'
REQUIRED_APPS = {ROOT_APP, 'gcp-dr-bitcomputer', 'gcp-dr-external-secrets'}


def application_tree(snapshot):
    require(isinstance(snapshot, dict) and isinstance(snapshot.get('items'), list), 'Application 목록 응답 오류')
    apps = {a['metadata']['name']: a for a in snapshot['items']}
    expected, visited = set(REQUIRED_APPS), set()
    while expected - visited:
        name = sorted(expected - visited)[0]
        visited.add(name)
        for resource in apps.get(name, {}).get('status', {}).get('resources', []):
            if resource.get('group') == 'argoproj.io' and resource.get('kind') == 'Application':
                require(resource.get('namespace', 'argocd') == 'argocd', '다른 namespace의 자식 Application은 지원하지 않습니다')
                expected.add(resource['name'])
    return apps, expected


def pending_applications(snapshot, revision=None):
    apps, expected = application_tree(snapshot)
    root_source = apps.get(ROOT_APP, {}).get('spec', {}).get('source', {})
    pending = []
    for name in sorted(expected):
        state = apps.get(name, {}).get('status', {})
        sync = state.get('sync', {})
        health = state.get('health', {}).get('status', 'Missing')
        phase = state.get('operationState', {}).get('phase', '')
        conditions = [c.get('type', '') for c in state.get('conditions', []) if c.get('type', '').endswith('Error')]
        wrong_revision = name == ROOT_APP and revision is not None and sync.get('revision') != revision
        if revision is not None and name != ROOT_APP and root_source.get('repoURL'):
            spec = apps.get(name, {}).get('spec', {})
            sources = spec.get('sources') or [spec.get('source', {})]
            revisions = (sync.get('revisions') or []) if spec.get('sources') else [sync.get('revision')]
            for index, source in enumerate(sources):
                if (not source.get('chart') and source.get('repoURL') == root_source['repoURL']
                        and source.get('targetRevision') == root_source.get('targetRevision')):
                    wrong_revision |= index >= len(revisions) or revisions[index] != revision
        if (sync.get('status') != 'Synced' or health != 'Healthy' or phase in ('Running', 'Failed', 'Error', 'Terminating')
                or conditions or wrong_revision):
            pending.append(f"{name}: sync={sync.get('status', 'Missing')}, health={health}, operation={phase or '-'}, "
                           f"conditions={','.join(conditions) or '-'}" + ('; revision 불일치' if wrong_revision else ''))
    return pending


def wait_for_sync(observe, *, revision=None, timeout=1200, interval=15, sleep=time.sleep, clock=time.monotonic, report=print):
    require(timeout > 0 and interval > 0, '대기 시간은 양수여야 합니다')
    require(revision is None or re.fullmatch(r'[0-9a-f]{40}', revision), '검토 Git revision 형식 오류')
    deadline = clock() + timeout
    while True:
        snapshot = observe()
        pending = pending_applications(snapshot, revision)
        if not pending:
            return {'result': 'synced', 'applications': sorted(application_tree(snapshot)[1])}
        message = ' | '.join(pending)
        remaining = deadline - clock()
        require(remaining > 0, 'GitOps 동기화 시간 초과: ' + message)
        report('GitOps 대기: ' + message)
        sleep(min(interval, remaining))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--kubeconfig', required=True)
    parser.add_argument('--revision')
    parser.add_argument('--timeout', type=int, default=1200)
    args = parser.parse_args()
    config = validate_config(read_config(args.config))
    require(Path(args.kubeconfig).is_file(), '전용 kubeconfig가 필요합니다')
    command = ['kubectl', f'--context={kube_context(config)}', f'--kubeconfig={args.kubeconfig}',
               '--request-timeout=30s', '-n', 'argocd', 'get', 'applications.argoproj.io', '-o=json']
    print(json.dumps(wait_for_sync(lambda: run_json(command, timeout=40), revision=args.revision, timeout=args.timeout), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, CommandError) as exc:
        print('GitOps 대기 실패: ' + str(exc), file=sys.stderr)
        sys.exit(1)
