import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import release_prepare as prep
import test_release_inputs as fixtures


def archive(value, name='published.json'):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as zipped:
        zipped.writestr(name, json.dumps(value))
    return buffer.getvalue()


class ReleasePreparationTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ReleaseInputTests()
        fixture.setUp()
        self.profile, self.app, self.platform = fixture.profile, fixture.app, fixture.platform
        self.profile['github'] = {'owner_id': '3', 'repositories': {
            'emr': {'name': 'team/emr', 'id': '1'}, 'gitops': {'name': 'team/gitops', 'id': '2'}}}
        self.calls = []
        self.responses = {}
        for index, (kind, receipt) in enumerate((('emr', self.app), ('gitops', self.platform)), 1):
            repo = 'team/' + kind
            run_id, artifact_id = index * 10, index * 100
            sha = 'a' * 40 if kind == 'emr' else 'b' * 40
            zipped = archive(receipt)
            self.responses[f'repos/{repo}/actions/runs/{run_id}'] = {
                'id': run_id, 'status': 'completed', 'conclusion': 'success',
                'event': 'workflow_dispatch', 'head_branch': 'main', 'head_sha': sha,
                'path': '.github/workflows/gcp-artifacts.yml', 'run_attempt': 1,
                'repository': {'id': index, 'full_name': repo, 'owner': {'id': 3}},
                'head_repository': {'id': index}}
            self.responses[f'repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100'] = {
                'total_count': 1, 'artifacts': [{'id': artifact_id, 'name': prep.ARTIFACTS[kind],
                    'expired': False, 'size_in_bytes': len(zipped),
                    'digest': 'sha256:' + hashlib.sha256(zipped).hexdigest(),
                    'workflow_run': {'id': run_id, 'head_sha': sha}}]}
            self.responses[f'repos/{repo}/actions/artifacts/{artifact_id}/zip'] = zipped

    def api(self, path, binary=False):
        self.calls.append((path, binary))
        return copy.deepcopy(self.responses[path])

    def test_explicit_runs_download_verified_receipts_and_preserve_existing_release(self):
        release, sources = prep.fetch_release(self.profile, '10', '20', self.api)
        self.assertEqual(release['app_revision'], 'a' * 40)
        self.assertEqual(sources['runs']['emr']['artifact_id'], 100)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'release.json'
            checks = []
            operator = SimpleNamespace(profile=self.profile)
            verify = lambda op, value, sources: checks.append(value)
            prep.save_release(operator, release, sources, out, verify)
            before = out.stat().st_mtime_ns
            prep.save_release(operator, release, sources, out, verify)
            self.assertEqual(out.stat().st_mtime_ns, before)
            self.assertEqual(len(checks), 2)
            changed = dict(release, version='99.0.0')
            with self.assertRaises(ValueError):
                prep.save_release(operator, changed, sources, out, verify)
            self.assertEqual(json.loads(out.read_text())['version'], release['version'])

    def test_verification_failure_does_not_write_release(self):
        release, sources = prep.fetch_release(self.profile, '10', '20', self.api)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'release.json'
            def fail(*args):
                raise ValueError('registry artifact missing')
            with self.assertRaises(ValueError):
                prep.save_release(SimpleNamespace(), release, sources, out, fail)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_different_file_created_during_verification_is_rejected(self):
        release, sources = prep.fetch_release(self.profile, '10', '20', self.api)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'release.json'
            def other_writer(*args):
                out.write_text(json.dumps(dict(release, version='99.0.0')))
            with self.assertRaises(ValueError):
                prep.save_release(SimpleNamespace(), release, sources, out, other_writer)

    def test_chart_tag_must_match_selected_receipt_digest(self):
        release, sources = prep.fetch_release(self.profile, '10', '20', self.api)
        calls = []
        def cloud(*args):
            calls.append(args)
            return {'image_summary': {'digest': 'sha256:' + '0' * 64}}
        registries = {'charts': self.registry_charts()}
        operator = SimpleNamespace(cloud=cloud, outputs=lambda: {'handoff': {'value': {'artifact_registry': registries}}})
        with patch('release_prepare.verify_release'), self.assertRaises(ValueError):
            prep.verify_selected_release(operator, release, sources)
        self.assertEqual(len(calls), 1)

    def registry_charts(self):
        return 'asia-northeast3-docker.pkg.dev/kdt4-4/emr-charts'

    def test_concurrent_preparation_cannot_mix_release_and_sources(self):
        release, sources = prep.fetch_release(self.profile, '10', '20', self.api)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'release.json'
            def competing_writer(*args):
                with self.assertRaisesRegex(ValueError, '잠금'):
                    prep.save_release(SimpleNamespace(), dict(release, version='99.0.0'), sources,
                                      out, lambda *args: None)
            prep.save_release(SimpleNamespace(), release, sources, out, competing_writer)
            self.assertEqual(json.loads(out.read_text())['version'], release['version'])

    def test_rejects_failed_fork_wrong_workflow_branch_repository_and_run(self):
        path = 'repos/team/emr/actions/runs/10'
        original = copy.deepcopy(self.responses[path])
        for changes in ({'conclusion': 'failure'}, {'status': 'in_progress'}, {'event': 'pull_request'},
                        {'head_branch': 'feature'}, {'path': '.github/workflows/other.yml'},
                        {'head_repository': {'id': 999}}, {'id': 30},
                        {'repository': {'id': 1, 'full_name': 'else/emr', 'owner': {'id': 3}}}):
            self.responses[path] = dict(original, **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                prep.fetch_release(self.profile, '10', '20', self.api)
        self.responses[path] = original
        for run in ('latest', '../20', '-1', '0'):
            with self.subTest(run=run), self.assertRaises(ValueError):
                prep.fetch_release(self.profile, run, '20', self.api)

    def test_expired_duplicate_wrong_source_digest_and_oversized_artifacts_fail(self):
        path = 'repos/team/emr/actions/runs/10/artifacts?per_page=100'
        original = copy.deepcopy(self.responses[path])
        for changes in ({'expired': True}, {'digest': 'sha256:' + '0' * 64},
                        {'workflow_run': {'id': 99, 'head_sha': 'a' * 40}},
                        {'size_in_bytes': prep.MAX_ARCHIVE + 1}):
            bad = copy.deepcopy(original)
            bad['artifacts'][0].update(changes)
            self.responses[path] = bad
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                prep.fetch_release(self.profile, '10', '20', self.api)
        bad = copy.deepcopy(original)
        bad['artifacts'] *= 2
        bad['total_count'] = 2
        self.responses[path] = bad
        with self.assertRaises(ValueError):
            prep.fetch_release(self.profile, '10', '20', self.api)

    def test_receipt_must_match_selected_app_commit(self):
        path = 'repos/team/emr/actions/runs/10'
        self.responses[path]['head_sha'] = 'f' * 40
        self.responses['repos/team/emr/actions/runs/10/artifacts?per_page=100']['artifacts'][0]['workflow_run']['head_sha'] = 'f' * 40
        with self.assertRaises(ValueError):
            prep.fetch_release(self.profile, '10', '20', self.api)

    def test_zip_only_reads_single_root_receipt_without_extracting_files(self):
        self.assertEqual(prep.read_receipt(archive({'ok': True})), {'ok': True})
        for payload in (archive({}, '../published.json'), archive([], 'published.json'), b'not zip'):
            with self.assertRaises(ValueError):
                prep.read_receipt(payload)
        with self.assertRaises(ValueError):
            prep.read_receipt(archive({'value': 'x' * (prep.MAX_RECEIPT + 1)}))


if __name__ == '__main__':
    unittest.main()
