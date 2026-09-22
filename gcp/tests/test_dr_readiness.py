from datetime import datetime, timezone
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError
from dr_readiness import evaluate, required_checks

NOW = datetime(2026, 9, 21, 0, 0, tzinfo=timezone.utc)


def evidence(direction='failover'):
    return {'schema_version': 1, 'direction': direction, 'project_id': 'emr-dr-example',
            'aws_available': direction == 'failback', 'decision': {'approved_by': 'exercise-operator', 'approved_at': '2026-09-21T00:00:00Z',
             'rpo_accepted': True, 'rpo_statement': 'synthetic run position/checksum recorded; loss estimate approved'},
            'checks': {key: {'passed': True, 'observed_at': '2026-09-21T00:00:00Z', 'evidence': 'evidence/run-001/' + key}
                       for key in required_checks(direction)}}


class ReadinessTests(unittest.TestCase):
    def test_failover_can_be_evaluated_without_any_aws_api(self):
        result = evaluate(evidence(), 'emr-dr-example', NOW)
        self.assertEqual(result['target'], 'gcp')
        self.assertEqual(result['result'], 'operator-evidence-complete')
        self.assertEqual(result['project_id'], 'emr-dr-example')
        self.assertEqual(result['evaluated_at'], '2026-09-21T00:00:00Z')

    def test_dns_switch_is_not_a_write_fence(self):
        value = evidence()
        value['checks']['source_write_fenced']['passed'] = False
        with self.assertRaises(ConfigError):
            evaluate(value, 'emr-dr-example', NOW)

    def test_failback_requires_new_gcp_data_and_files_in_aws(self):
        value = evidence('failback')
        evaluate(value, 'emr-dr-example', NOW)
        for key in ('gcp_writes_reconciled', 'final_delta_applied', 'files_consistent'):
            changed = evidence('failback')
            changed['checks'].pop(key)
            with self.subTest(key=key), self.assertRaises(ConfigError):
                evaluate(changed, 'emr-dr-example', NOW)

    def test_failback_requires_aws_to_be_available(self):
        value = evidence('failback')
        value['aws_available'] = False
        with self.assertRaises(ConfigError):
            evaluate(value, 'emr-dr-example', NOW)

    def test_stale_future_missing_or_cross_project_evidence_is_rejected(self):
        for timestamp in ('2026-09-20T20:00:00Z', '2026-09-22T00:00:00Z', 'invalid'):
            value = evidence()
            value['checks']['source_write_fenced']['observed_at'] = timestamp
            with self.subTest(timestamp=timestamp), self.assertRaises((ConfigError, ValueError)):
                evaluate(value, 'emr-dr-example', NOW)
        with self.assertRaises(ConfigError):
            evaluate(evidence(), 'other-project', NOW)
        value = evidence()
        value['decision']['rpo_accepted'] = False
        with self.assertRaises(ConfigError):
            evaluate(value, 'emr-dr-example', NOW)


if __name__ == '__main__':
    unittest.main()
