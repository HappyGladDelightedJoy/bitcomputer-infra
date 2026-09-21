import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError, read_config, validate_config
from cluster import command_plan
from fixtures import config


class ClusterPolicyTests(unittest.TestCase):
    def settings(self):
        value = config()
        template = read_config(Path(__file__).resolve().parents[1] / 'gke/cluster-dr.yaml')
        value['cluster']['provisioning'] = copy.deepcopy(template['cluster']['provisioning'])
        return value

    def test_explicit_yaml_policies_generate_existing_private_commands(self):
        value = self.settings()
        self.assertEqual(command_plan(value, 'create'), command_plan(config(), 'create'))
        self.assertIn('provisioning', validate_config(value)['cluster'])

    def test_creation_version_is_only_applied_to_creation(self):
        value = self.settings()
        value['cluster']['provisioning']['version'] = '1.34.4-gke.1234567'
        self.assertIn('--cluster-version=1.34.4-gke.1234567', command_plan(value, 'create')[0])
        self.assertNotIn('--cluster-version', str(command_plan(value, 'activate')))

    def test_policy_typos_and_public_access_are_rejected(self):
        for key, setting in [('version', '--quiet'), ('private_endpoint', False), ('addons', ['Bogus']), ('managed_prometheus', True), ('loging', ['SYSTEM'])]:
            with self.subTest(key=key):
                value = self.settings()
                value['cluster']['provisioning'][key] = setting
                with self.assertRaises(ConfigError):
                    command_plan(value, 'create')

    def test_operational_system_logging_can_be_disabled_without_workload_telemetry(self):
        value = self.settings()
        value['cluster']['provisioning']['logging'] = ['NONE']
        self.assertIn('--logging=NONE', command_plan(value, 'create')[0])


if __name__ == '__main__':
    unittest.main()
