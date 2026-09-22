import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from common import ConfigError, read_config, write_config
from handoff import build_config, main as handoff_main
from cluster import command_plan, main as cluster_main
from fixtures import DEPLOYMENT, HANDOFF


class YamlConfigTests(unittest.TestCase):
    def test_yaml_handoff_and_cluster_dry_run_preserve_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, settings, target = root / 'output.json', root / 'cluster.yaml', root / 'rendered.yaml'
            source.write_text(json.dumps({'handoff': {'value': HANDOFF}}), encoding='utf-8')
            write_config(settings, DEPLOYMENT)
            with patch('sys.argv', ['handoff.py', '--terraform-output', str(source), '--deployment', str(settings), '--output', str(target)]), contextlib.redirect_stdout(io.StringIO()):
                handoff_main()
            expected = build_config({'handoff': {'value': HANDOFF}}, DEPLOYMENT)
            self.assertEqual(read_config(target), expected)
            self.assertTrue(target.read_text(encoding='utf-8').startswith('schema_version:'))
            for operation in ('create', 'activate', 'standby', 'credentials', 'status', 'delete'):
                with self.subTest(operation=operation), patch('cluster.run_json') as cloud, contextlib.redirect_stdout(io.StringIO()):
                    cluster_main([operation, '--config', str(target)])
                    cloud.assert_not_called()
                self.assertEqual(command_plan(read_config(target), operation), command_plan(expected, operation))

    def test_rejects_duplicate_keys_unsafe_tags_and_non_mapping(self):
        for text in ('cluster: 1\ncluster: 2\n', '!!python/object/apply:os.system [echo unsafe]', '- item\n', 'cluster: ['):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'invalid.yaml'
                path.write_text(text, encoding='utf-8')
                with self.assertRaises(ConfigError):
                    read_config(path)

    def test_json_compatibility_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            for extension in ('json', 'yaml'):
                path = Path(directory) / ('config.' + extension)
                write_config(path, DEPLOYMENT)
                self.assertEqual(read_config(path), DEPLOYMENT)
                with self.assertRaises(FileExistsError):
                    write_config(path, {})

    def test_checked_in_template_has_three_zones(self):
        template = Path(__file__).resolve().parents[1] / 'gke/cluster-dr.yaml'
        value = read_config(template)
        self.assertEqual(value['cluster']['node_locations'], ['asia-northeast3-a', 'asia-northeast3-b', 'asia-northeast3-c'])


if __name__ == '__main__':
    unittest.main()
