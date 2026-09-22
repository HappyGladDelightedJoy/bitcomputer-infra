import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import cluster
import bastion_operations as ops
from common import ConfigError
from fixtures import config, live_cluster
from test_cluster import FakeCloud
from test_smoke import nodes, deployments
from smoke import inspect_cluster


class ScalingRecoveryTests(unittest.TestCase):
    def settings(self):
        value = config()
        value['cluster']['autoscaling']['enabled'] = True
        return value

    def scaled(self):
        live = live_cluster()
        live['nodePools'][0]['autoscaling'] = {'enabled': True, 'minNodeCount': 1, 'maxNodeCount': 3}
        live['currentNodeCount'] = 6
        return live

    def test_reconcile_enables_policy_without_forced_resize(self):
        cloud = FakeCloud([live_cluster(), {}, self.scaled()])
        result = cluster.execute_operation(self.settings(), 'reconcile-scaling', cloud,
                                          confirm_project='emr-dr-example')
        self.assertEqual(result['result'], 'scaling-reconciled')
        self.assertIn('--enable-autoscaling', cloud.calls[1])
        self.assertIn('--min-nodes=1', cloud.calls[1])
        self.assertIn('--max-nodes=3', cloud.calls[1])
        self.assertFalse(any('resize' in cmd or '--no-enable-autoscaling' in cmd for cmd in cloud.calls))

    def test_reconcile_matching_policy_is_read_only(self):
        cloud = FakeCloud([self.scaled()])
        cluster.execute_operation(self.settings(), 'reconcile-scaling', cloud, confirm_project='emr-dr-example')
        self.assertEqual(len(cloud.calls), 1)

    def test_smoke_rejects_disabled_or_wrong_bounds_in_platform_and_active(self):
        for mode in ('platform', 'active'):
            for scaling in ({'enabled': False}, {'enabled': True, 'minNodeCount': 1, 'maxNodeCount': 10}):
                live = self.scaled()
                live['nodePools'][0]['autoscaling'] = scaling
                with self.subTest(mode=mode, scaling=scaling), self.assertRaisesRegex(ConfigError, 'autoscaling'):
                    inspect_cluster(self.settings(), mode, 'config', FakeCloud([live, nodes(), deployments(), {'items': []}]))

    def test_cluster_path_reconciles_before_platform_check(self):
        commands = ops.remote_commands('cluster', 'emr-dr-example')
        actions = [cmd[2] for cmd in commands if cmd[1] == 'scripts/cluster.py']
        self.assertEqual(actions, ['create', 'reconcile-scaling', 'credentials'])

    def test_bootstrap_and_resume_wait_for_reviewed_revision(self):
        for operation in ('bootstrap', 'resume'):
            commands = ops.remote_commands(operation, 'emr-dr-example', revision='a' * 40)
            self.assertEqual(commands[-1][1], 'scripts/wait_sync.py')
            self.assertIn('a' * 40, commands[-1])


if __name__ == '__main__':
    unittest.main()
