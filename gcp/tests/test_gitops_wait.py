from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
try:
    import wait_sync as waiter
except ImportError:
    waiter = None


def application(name, children=(), health='Healthy', revision='a' * 40):
    return {'metadata': {'name': name}, 'spec': {'source': {'repoURL': 'https://git-proxy/repo', 'targetRevision': 'main'}},
            'status': {'sync': {'status': 'Synced', 'revision': revision},
            'health': {'status': health}, 'resources': [
                {'group': 'argoproj.io', 'kind': 'Application', 'name': child, 'namespace': 'argocd'}
                for child in children]}}


def records():
    return {'items': [application('gcp-dr-root', ('gcp-dr-bitcomputer', 'gcp-dr-external-secrets')),
                      application('gcp-dr-bitcomputer'), application('gcp-dr-external-secrets')]}


class GitOpsWaitTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(waiter, 'GCP sync waiter is missing')

    def test_waits_until_new_child_recovers_without_requiring_app_workloads(self):
        bad = records()
        bad['items'][0]['status']['resources'].append(
            {'group': 'argoproj.io', 'kind': 'Application', 'name': 'new-child'})
        good = records()
        good['items'][0] = bad['items'][0]
        good['items'].append(application('new-child'))
        snapshots = iter([bad, good])
        pauses = []
        result = waiter.wait_for_sync(lambda: next(snapshots), timeout=60, interval=1,
                                      sleep=pauses.append, clock=lambda: 0, report=lambda _: None)
        self.assertEqual(result['result'], 'synced')
        self.assertIn('new-child', result['applications'])
        self.assertEqual(pauses, [1])

    def test_old_healthy_revision_does_not_pass_reviewed_revision(self):
        pending = waiter.pending_applications(records(), revision='b' * 40)
        self.assertTrue(any('revision' in line for line in pending))

    def test_multisource_child_values_must_reach_reviewed_git_revision(self):
        data = records()
        child = data['items'][1]
        child['spec'] = {'sources': [
            {'repoURL': 'registry/charts', 'chart': 'emr-gcp-dr', 'targetRevision': '0.1.0'},
            {'repoURL': 'https://git-proxy/repo', 'targetRevision': 'main', 'ref': 'values'}]}
        child['status']['sync'] = {'status': 'Synced', 'revisions': ['0.1.0', 'b' * 40]}
        self.assertTrue(any('gcp-dr-bitcomputer' in line and 'revision' in line
                            for line in waiter.pending_applications(data, revision='a' * 40)))
        child['status']['sync']['revisions'][1] = 'a' * 40
        self.assertEqual(waiter.pending_applications(data, revision='a' * 40), [])
        child['spec']['sources'][1]['repoURL'] = 'https://unrelated/repo'
        child['status']['sync']['revisions'][1] = 'c' * 40
        self.assertEqual(waiter.pending_applications(data, revision='a' * 40), [])

    def test_timeout_explains_failed_nested_application(self):
        data = records()
        data['items'][1]['status']['resources'] = [
            {'group': 'argoproj.io', 'kind': 'Application', 'name': 'nested'}]
        failed = application('nested', health='Degraded')
        failed['status']['conditions'] = [{'type': 'ComparisonError', 'message': 'repository unavailable'}]
        data['items'].append(failed)
        with self.assertRaisesRegex(ValueError, 'nested.*Degraded.*ComparisonError'):
            waiter.wait_for_sync(lambda: data, timeout=1, clock=iter([0, 2]).__next__, report=lambda _: None)

    def test_failed_operation_and_missing_root_children_are_pending(self):
        data = records()
        data['items'][1]['status']['operationState'] = {'phase': 'Failed'}
        self.assertTrue(any('Failed' in line for line in waiter.pending_applications(data)))
        self.assertTrue(waiter.pending_applications({'items': [application('gcp-dr-root')]}))


if __name__ == '__main__':
    unittest.main()
