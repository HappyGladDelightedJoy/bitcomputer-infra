import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError, read_json
from operations_inputs import readiness, render_bootstrap, validate


PROFILE = Path(__file__).resolve().parents[1] / 'deployment' / 'operations-inputs.json'


class OperationsInputsTests(unittest.TestCase):
    def test_checked_in_profile_tracks_static_and_remaining_dynamic_values(self):
        profile = validate(read_json(PROFILE))
        status = readiness(profile)
        self.assertEqual(profile['project_id'], 'kdt4-4')
        self.assertEqual(profile['name'], 'emr-platform-dr')
        self.assertEqual(profile['github']['owner_id'], '322084619')
        self.assertEqual(profile['github']['repositories']['emr']['id'], '1353378773')
        self.assertEqual(profile['github']['repositories']['gitops']['id'], '1353378926')
        self.assertEqual(
            profile['dynamic']['bastion_image'],
            'projects/kdt4-4/global/images/emr-platform-bastion-20260921-v1',
        )
        self.assertEqual(profile['dynamic']['gke_version'], '1.35.8-gke.1036000')
        self.assertTrue(status['bootstrap']['ready'])
        self.assertTrue(status['foundation']['ready'])
        self.assertFalse(status['vpn']['ready'])
        self.assertFalse(status['data']['ready'])
        self.assertTrue(status['cluster']['ready'])
        self.assertEqual(status['cluster']['missing'], [])
        self.assertFalse(status['release']['ready'])

    def test_profile_rejects_secrets_poc_names_and_overlapping_networks(self):
        source = read_json(PROFILE)
        cases = []
        with_secret = json.loads(json.dumps(source))
        with_secret['vpn_psk'] = 'do-not-store-here'
        cases.append(with_secret)
        with_poc_name = json.loads(json.dumps(source))
        with_poc_name['name'] = 'emr-poc-0920'
        cases.append(with_poc_name)
        with_overlap = json.loads(json.dumps(source))
        with_overlap['network']['app_cidr'] = '10.0.20.0/24'
        cases.append(with_overlap)
        with_mutable_gke_version = json.loads(json.dumps(source))
        with_mutable_gke_version['dynamic']['gke_version'] = 'latest'
        cases.append(with_mutable_gke_version)
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ConfigError):
                    validate(case)

    def test_bootstrap_renderer_writes_only_non_secret_terraform_inputs(self):
        profile = validate(read_json(PROFILE))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'terraform.tfvars.json'
            render_bootstrap(profile, target)
            value = json.loads(target.read_text(encoding='utf-8'))
            self.assertEqual(value['project_id'], 'kdt4-4')
            self.assertEqual(value['state_bucket_name'], 'kdt4-4-terraform-state')
            self.assertTrue(value['github_ci_enabled'])
            self.assertEqual(value['github_repositories']['gitops']['id'], '1353378926')
            serialized = json.dumps(value).lower()
            for forbidden in ('password', 'private_key', 'psk', 'token'):
                self.assertNotIn(forbidden, serialized)


if __name__ == '__main__':
    unittest.main()
