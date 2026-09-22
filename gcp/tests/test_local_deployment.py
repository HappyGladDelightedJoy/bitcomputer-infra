import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
try:
    import local_contract as contract
except ModuleNotFoundError:
    contract = None


class LocalDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(contract, 'local_contract stage orchestration is missing')

    def test_prep_keeps_runtime_off_and_preserves_replica(self):
        flags = contract.stage_variables('standby', 'REPLICATING')
        self.assertTrue(flags['gitops_repository_enabled'])
        self.assertTrue(flags['certificate_enabled'])
        for flag in ('bastion_enabled', 'redis_enabled', 'filestore_enabled', 'edge_enabled',
                     'enable_workload_identity_bindings'):
            self.assertFalse(flags[flag])
        self.assertEqual(flags['dms_lifecycle_phase'], 'REPLICATING')
        self.assertNotIn('shared_secrets', flags)

    def test_foundation_does_not_pretend_to_promote_sql(self):
        self.assertEqual(contract.stage_variables('foundation', 'REPLICATING')['dms_lifecycle_phase'], 'REPLICATING')
        with self.assertRaises(ValueError):
            contract.stage_variables('delivery', 'REPLICATING')

    def test_live_sql_role_not_network_health_decides_phase(self):
        self.assertEqual(contract.sql_phase({'state': 'RUNNABLE', 'instanceType': 'READ_REPLICA_INSTANCE'}), 'REPLICATING')
        self.assertEqual(contract.sql_phase({'state': 'RUNNABLE', 'instanceType': 'CLOUD_SQL_INSTANCE'}), 'PROMOTED')
        for live in ({}, {'state': 'PENDING_CREATE', 'instanceType': 'CLOUD_SQL_INSTANCE'},
                     {'state': 'RUNNABLE', 'instanceType': 'CLOUD_SQL_INSTANCE', 'masterInstanceName': 'source'}):
            with self.assertRaises(ValueError):
                contract.sql_phase(live)

    def test_step_down_is_rejected(self):
        prior = contract.stage_variables('cluster', 'REPLICATING')
        with self.assertRaises(ValueError):
            contract.check_forward(prior, contract.stage_variables('standby', 'REPLICATING'))
        contract.check_forward(prior, contract.stage_variables('delivery', 'PROMOTED'))

    def plan(self):
        values = dict(contract.stage_variables('foundation', 'REPLICATING'),
                      project_id='kdt4-4', name='emr-platform-dr', region='asia-northeast3',
                      vpn_enabled=True, sql_enabled=True, dms_enabled=True,
                      dms_connectivity_verified=True, sql_create_database=False,
                      tunnels={'a': {}, 'b': {}}, peer_interfaces={'0': '1.1.1.1', '1': '2.2.2.2'},
                      external_source={'host': '10.0.20.10'}, replication_password='secret',
                      shared_secrets={'a': 'secret', 'b': 'secret'})
        return {'variables': {k: {'value': v} for k, v in values.items()}, 'resource_changes': [], 'applyable': True}

    def test_missing_overlay_stops_before_apply(self):
        for key, value in [('vpn_enabled', False), ('dms_enabled', False), ('sql_enabled', False),
                           ('tunnels', {}), ('shared_secrets', {}), ('external_source', None)]:
            plan = self.plan()
            plan['variables'][key]['value'] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                contract.review_plan(plan, 'foundation', 'REPLICATING', 'kdt4-4', 'emr-platform-dr', 'asia-northeast3')

    def test_protected_pilot_changes_and_replacements_block(self):
        for address, actions in [('module.vpn.x', ['update']), ('module.dms.x', ['create']),
                                 ('module.platform.x', ['delete', 'create']), ('module.network.x', ['delete'])]:
            plan = self.plan()
            plan['resource_changes'] = [{'address': address, 'mode': 'managed', 'change': {'actions': actions}}]
            with self.subTest(address=address), self.assertRaises(ValueError):
                contract.review_plan(plan, 'foundation', 'REPLICATING', 'kdt4-4', 'emr-platform-dr', 'asia-northeast3')

    def test_safe_plan_summary_has_no_values_or_credentials(self):
        plan = self.plan()
        plan['resource_changes'] = [{'address': 'module.platform.bastion', 'mode': 'managed',
                                     'change': {'actions': ['create'], 'after': {'password': 'secret'}}}]
        summary = contract.review_plan(plan, 'foundation', 'REPLICATING', 'kdt4-4', 'emr-platform-dr', 'asia-northeast3')
        self.assertEqual(summary, [{'address': 'module.platform.bastion', 'actions': ['create']}])
        self.assertNotIn('secret', str(summary))

    def test_check_failures_and_wrong_project_are_not_ignored(self):
        for edit in ('checks', 'identity'):
            plan = self.plan()
            if edit == 'checks':
                plan['checks'] = [{'status': 'fail'}]
            else:
                plan['variables']['project_id']['value'] = 'other-project'
            with self.assertRaises(ValueError):
                contract.review_plan(plan, 'foundation', 'REPLICATING', 'kdt4-4', 'emr-platform-dr', 'asia-northeast3')


if __name__ == '__main__':
    unittest.main()
