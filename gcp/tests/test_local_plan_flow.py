import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fixtures import HANDOFF
from local_inputs import LocalInputs, register
import test_local_deployment as contract_tests


class LocalPlanFlowTests(unittest.TestCase):
    def setup_operator(self, directory):
        root = Path(directory)
        tfroot = root / 'gcp/environments/dr'
        (tfroot / '.terraform').mkdir(parents=True)
        (tfroot / '.terraform/terraform.tfstate').write_text(json.dumps({'backend': {
            'type': 'gcs', 'config': {'bucket': 'kdt4-4-terraform-state', 'prefix': 'gcp/dr'}}}))
        source_profile = Path(__file__).resolve().parents[1] / 'deployment/operations-inputs.json'
        profile = root / 'profile.json'
        profile.write_bytes(source_profile.read_bytes())
        first, second = root / 'base.tfvars', root / 'sensitive.tfvars'
        first.write_text('vpn_enabled = true')
        second.write_text('replication_password = "DO_NOT_PRINT"')
        config = root / 'local.json'
        register(config, profile, [first, second])
        handoff = copy.deepcopy(HANDOFF)
        handoff.update(project_id='kdt4-4', dms={'job': 'existing'})
        handoff['sql']['role'] = 'replica'
        self.live = {'name': handoff['sql']['instance_name'], 'state': 'RUNNABLE', 'instanceType': 'READ_REPLICA_INSTANCE'}
        self.commands = []
        self.plan_data = contract_tests.LocalDeploymentTests().plan()

        def command(argv):
            self.commands.append(argv)
            if argv[0] == 'gcloud':
                if 'sql' in argv:
                    return json.dumps(self.live)
                if 'migration-jobs' in argv:
                    return json.dumps({'state': 'COMPLETED'})
                return json.dumps({'installationState': {'stage': 'COMPLETE'}})
            if 'output' in argv:
                return json.dumps({'handoff': {'value': handoff}})
            if 'plan' in argv:
                path = Path(next(a[5:] for a in argv if a.startswith('-out=')))
                path.write_text('saved plan')
            if 'show' in argv:
                return json.dumps(self.plan_data)
            return ''

        return LocalInputs(config, root=root, command=command), [first, second]

    def test_full_plan_apply_uses_registered_order_and_saved_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            operator, files = self.setup_operator(directory)
            folder = operator.plan('foundation')
            plan_command = next(c for c in self.commands if c[0] == 'terraform' and 'plan' in c)
            variables = [c for c in plan_command if c.startswith('-var-file=')]
            self.assertEqual(variables[:2], ['-var-file=' + str(p) for p in files])
            self.assertTrue(variables[-1].endswith('stage.tfvars.json'))
            operator.apply(folder, 'kdt4-4')
            self.assertEqual(self.commands[-1][-1], str(folder / 'plan.tfplan'))
            self.assertIn('apply', self.commands[-1])
            self.assertFalse(any(c[0] == 'aws' for c in self.commands))
            self.assertNotIn('DO_NOT_PRINT', (folder / 'review.json').read_text())

    def test_live_role_change_after_plan_stops_apply(self):
        with tempfile.TemporaryDirectory() as directory:
            operator, _ = self.setup_operator(directory)
            folder = operator.plan('foundation')
            self.live['instanceType'] = 'CLOUD_SQL_INSTANCE'
            with self.assertRaises(ValueError):
                operator.apply(folder, 'kdt4-4')
            self.assertFalse(any('apply' in c for c in self.commands))

    def test_backend_mismatch_stops_before_cloud_or_terraform(self):
        with tempfile.TemporaryDirectory() as directory:
            operator, _ = self.setup_operator(directory)
            (operator.tfroot / '.terraform/terraform.tfstate').write_text(json.dumps({'backend': {
                'type': 'gcs', 'config': {'bucket': 'other-bucket', 'prefix': 'gcp/dr'}}}))
            with self.assertRaises(ValueError):
                operator.plan('foundation')
            self.assertEqual(self.commands, [])

    def test_edit_during_plan_does_not_get_a_valid_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            operator, files = self.setup_operator(directory)
            original = operator.command
            def change_during_plan(argv):
                result = original(argv)
                if 'plan' in argv:
                    files[0].write_text('changed_during_plan = true')
                return result
            operator.command = change_during_plan
            with self.assertRaises(ValueError):
                operator.plan('foundation')
            self.assertEqual(list(operator.work.rglob('manifest.json')), [])


if __name__ == '__main__':
    unittest.main()
