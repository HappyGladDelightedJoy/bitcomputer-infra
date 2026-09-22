#!/usr/bin/env python3
"""Validate operator evidence before a manual traffic cutover; never call cloud APIs."""
import argparse
from datetime import datetime, timezone
import json
import sys

from common import ConfigError, read_json, require


def required_checks(direction):
    require(direction in ('failover', 'failback'), 'failover 또는 failback을 지정하세요')
    checks = {'source_write_fenced', 'replication_position_reviewed', 'target_db_writable', 'files_consistent',
              'secrets_ready', 'artifacts_available_without_aws', 'gitops_synced', 'credentials_refreshed',
              'core_workflow_passed', 'https_entry_ready', 'dns_change_approved'}
    if direction == 'failback':
        checks.update({'gcp_writes_reconciled', 'final_delta_applied', 'aws_core_workflow_passed'})
    return checks


def fresh(value, now):
    require(isinstance(value, str), '증거 시각이 필요합니다')
    observed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(observed.tzinfo is not None and 0 <= (now - observed).total_seconds() <= 3600,
            '증거와 승인은 최근 1시간 UTC 시각이어야 합니다')


def evaluate(document, project, now=None):
    now = now or datetime.now(timezone.utc)
    require(document.get('schema_version') == 1 and document.get('project_id') == project, '증거 schema/project 불일치')
    direction = document['direction']
    if direction == 'failover':
        require(document.get('aws_available') is False,
                'failover 증거는 AWS 업무 경로 장애를 명시해야 합니다')
    else:
        require(document.get('aws_available') is True,
                'failback은 AWS 업무 경로 복구가 확인된 뒤에만 가능합니다')
    decision = document.get('decision', {})
    require(bool(decision.get('approved_by')) and decision.get('rpo_accepted') is True
            and bool(decision.get('rpo_statement')), '담당자 승인과 데이터 손실 범위 수용 기록이 필요합니다')
    fresh(decision.get('approved_at'), now)
    for key in sorted(required_checks(direction)):
        item = document.get('checks', {}).get(key, {})
        require(item.get('passed') is True and bool(item.get('evidence')), f'확인되지 않은 전환 조건: {key}')
        fresh(item.get('observed_at'), now)
    return {'result': 'operator-evidence-complete', 'direction': direction,
            'target': 'gcp' if direction == 'failover' else 'aws', 'project_id': project,
            'evaluated_at': now.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'note': '입력 증거의 형식·누락만 검사했습니다. 증거 진위·실제 데이터 정합성·DNS 변경 성공을 보장하지 않습니다.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True)
    parser.add_argument('--project', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(evaluate(read_json(args.evidence), args.project), ensure_ascii=False, indent=2))
        return 0
    except (ConfigError, KeyError, TypeError, ValueError, OSError) as exc:
        print(f'전환 보류: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
