import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError
from mirror import copy_plan, copy_images
from fixtures import HANDOFF


class MirrorTests(unittest.TestCase):
    def manifest(self):
        return {'images': [{'source': 'ghcr.io/example/tool@sha256:' + 'a' * 64,
                            'repository': 'mirror', 'name': 'tool', 'tag': 'v1'}]}

    def test_plan_is_digest_pinned_and_project_bound(self):
        plan = copy_plan(HANDOFF, self.manifest())
        self.assertEqual(plan[0][0:2], ['crane', 'copy'])
        self.assertEqual(plan[0][3], HANDOFF['artifact_registry']['mirror'] + '/tool:v1')

    def test_mutable_source_and_escape_are_rejected(self):
        for field, value in [('source', 'ghcr.io/example/tool:latest'), ('name', '../../evil'),
                             ('repository', 'other'), ('tag', 'latest')]:
            raw = self.manifest()
            raw['images'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ConfigError):
                copy_plan(HANDOFF, raw)

    def test_digest_is_rechecked_after_copy(self):
        calls = []
        def runner(command):
            calls.append(command)
            return 'sha256:' + 'a' * 64 if command[1] == 'digest' else ''
        result = copy_images(HANDOFF, self.manifest(), runner)
        self.assertEqual(len(calls), 2)
        self.assertTrue(result[0].endswith('@sha256:' + 'a' * 64))
        with self.assertRaises(ConfigError):
            copy_images(HANDOFF, self.manifest(), lambda cmd: 'sha256:' + 'b' * 64)
