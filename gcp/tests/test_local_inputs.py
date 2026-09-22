import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import sanitize_handoff
from fixtures import HANDOFF
from local_inputs import LocalInputs, register


class LocalInputTests(unittest.TestCase):
    def test_current_dms_replica_role_can_be_handed_off(self):
        value = copy.deepcopy(HANDOFF)
        value['sql']['role'] = 'replica'
        self.assertEqual(sanitize_handoff(value)['sql']['role'], 'replica')

    def test_registration_preserves_order_and_does_not_copy_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            files = [base / 'base.tfvars', base / 'vpn.tfvars']
            for file in files:
                file.write_text('secret = "do-not-copy"')
            target = base / 'local.json'
            profile = Path(__file__).resolve().parents[1] / 'deployment/operations-inputs.json'
            register(target, profile, files)
            raw = target.read_text(encoding='utf-8')
            self.assertNotIn('do-not-copy', raw)
            self.assertEqual(json.loads(raw)['var_files'], [str(p) for p in files])
            with self.assertRaises(FileExistsError):
                register(target, profile, files)

    def test_saved_plan_stops_if_sources_or_inputs_changed(self):
        op = object.__new__(LocalInputs)
        op.project = 'kdt4-4'
        op.root = Path('.')
        op.fingerprints = lambda: {'file': 'changed'}
        op.outputs = lambda: self.fail('cloud must not be called for a changed plan')
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'plan.tfplan').write_text('saved plan')
            import local_inputs
            (folder / 'manifest.json').write_text(json.dumps({'project_id': op.project,
                'plan_hash': local_inputs.digest(folder / 'plan.tfplan'), 'source_hash': 'source',
                'inputs': {'file': 'old'}}))
            with patch('local_inputs.source_digest', return_value='source'), self.assertRaises(ValueError):
                op.apply(folder, 'kdt4-4')


if __name__ == '__main__':
    unittest.main()
