import copy
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile


SCRIPT = Path(__file__).resolve().parents[1] / 'image-build' / 'bundle.py'
PACKER = Path(__file__).resolve().parents[1] / 'image-build' / 'bastion.pkr.hcl'


class ImageBundleTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.exists(), 'offline bundle installer is missing')
        spec = importlib.util.spec_from_file_location('image_bundle', SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = {
            'schema_version': 1,
            'source_image': 'projects/build-project/global/images/reviewed-base-v1',
            'platform': 'linux-amd64',
            'versions': {'gcloud': '540.0.0', 'gke-gcloud-auth-plugin': '0.5.10',
                         'kubectl': 'v1.34.1', 'helm': 'v3.19.0',
                         'python': '3.11.9', 'pyyaml': '6.0.3'},
            'os_packages': {'nfs-common': '1:2.6.2-4',
                            'rsync': '3.2.7-1',
                            'google-guest-agent': '20250901.00-0',
                            'google-compute-engine-oslogin': '20250901.00-0',
                            'ca-certificates': '20250419'},
            'offline_packages': {
                'pyyaml_wheel': 'offline/python/PyYAML-6.0.3-cp311-cp311-linux_x86_64.whl',
                'debs': [
                    'offline/deb/libevent-core-2.1-7_2.1.12-stable-8_amd64.deb',
                    'offline/deb/libnfsidmap1_1%3a2.6.2-4_amd64.deb',
                    'offline/deb/nfs-common_1%3a2.6.2-4_amd64.deb',
                    'offline/deb/rsync_3.2.7-1_amd64.deb',
                ],
            },
            'files': {},
        }
        for name in ['google-cloud-sdk/bin/gcloud',
                     'google-cloud-sdk/bin/gke-gcloud-auth-plugin', 'kubectl', 'helm']:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'test fixture only')
            self.manifest['files'][name] = hashlib.sha256(path.read_bytes()).hexdigest()
        wheel = self.root / self.manifest['offline_packages']['pyyaml_wheel']
        wheel.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(wheel, 'w') as archive:
            archive.writestr('yaml/__init__.py', "__version__ = '6.0.3'\n")
            archive.writestr('pyyaml-6.0.3.dist-info/METADATA', 'Version: 6.0.3\n')
        for name in self.manifest['offline_packages']['debs']:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'test deb fixture')
        for name in [self.manifest['offline_packages']['pyyaml_wheel'],
                     *self.manifest['offline_packages']['debs']]:
            path = self.root / name
            self.manifest['files'][name] = hashlib.sha256(path.read_bytes()).hexdigest()

    def test_complete_bundle_verifies_without_executing_tools(self):
        self.module.verify_bundle(self.root, self.manifest)

    def test_gke_plugin_exact_build_suffix_is_supported(self):
        self.manifest['versions']['gke-gcloud-auth-plugin'] = '0.1.0-gke.3-75-ge286783f0'
        self.module.verify_bundle(self.root, self.manifest)

    def test_tampering_missing_and_extra_files_fail_closed(self):
        for mutation in ['tamper', 'missing', 'extra']:
            with self.subTest(mutation=mutation):
                path = self.root / 'kubectl'
                path.write_bytes(b'test fixture only')
                if mutation == 'tamper':
                    path.write_bytes(b'changed')
                elif mutation == 'missing':
                    path.unlink()
                else:
                    (self.root / 'credentials.json').write_text('unexpected')
                with self.assertRaises(ValueError):
                    self.module.verify_bundle(self.root, self.manifest)

    def test_unsafe_paths_and_placeholder_hashes_are_rejected(self):
        for path, digest in [('../escape', 'a' * 64), ('/etc/passwd', 'a' * 64),
                             ('C:\\escape', 'a' * 64), ('kubectl', 'REPLACE_SHA256')]:
            manifest = copy.deepcopy(self.manifest)
            manifest['files'][path] = digest
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.module.verify_bundle(self.root, manifest)

    def test_mutable_base_missing_tool_and_wrong_runtime_are_rejected(self):
        cases = []
        for value in ['projects/build/global/images/family/debian', 'debian-12']:
            manifest = copy.deepcopy(self.manifest)
            manifest['source_image'] = value
            cases.append(manifest)
        for key, value in [('python', '3.10.12'), ('pyyaml', '6.0.2'),
                           ('gcloud', 'latest'), ('helm', 'v4.0.0')]:
            manifest = copy.deepcopy(self.manifest)
            manifest['versions'][key] = value
            cases.append(manifest)
        manifest = copy.deepcopy(self.manifest)
        del manifest['files']['google-cloud-sdk/bin/gke-gcloud-auth-plugin']
        cases.append(manifest)
        for manifest in cases:
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                self.module.verify_bundle(self.root, manifest)

    def test_system_validation_checks_exact_versions_and_required_mount(self):
        outputs = {
            ('python3', '--version'): 'Python 3.11.9',
            ('python3', '-c', 'import yaml; print(yaml.__version__)'): '6.0.3',
            ('gcloud', 'version', '--format=json'): '{"Google Cloud SDK":"540.0.0"}',
            ('gke-gcloud-auth-plugin', '--version'): 'Kubernetes v0.5.10',
            ('kubectl', 'version', '--client=true', '-o', 'json'): '{"clientVersion":{"gitVersion":"v1.34.1"}}',
            ('helm', 'version', '--template', '{{.Version}}'): 'v3.19.0',
            ('mount.nfs', '-V'): 'mount.nfs: (linux nfs-utils 2.6.2)',
            ('rsync', '--version'): 'rsync  version 3.2.7  protocol version 31',
        }
        for package, version in self.manifest['os_packages'].items():
            outputs[('dpkg-query', '-W', '-f=${Status}|${Version}', package)] = 'install ok installed|' + version
        self.module.validate_system(self.manifest, lambda command: outputs[tuple(command)])
        outputs[('helm', 'version', '--template', '{{.Version}}')] = 'v3.20.0'
        with self.assertRaises(ValueError):
            self.module.validate_system(self.manifest, lambda command: outputs[tuple(command)])

    def test_offline_packages_are_required_and_installed_without_network(self):
        manifest = copy.deepcopy(self.manifest)
        del manifest['offline_packages']
        with self.assertRaises(ValueError):
            self.module.verify_bundle(self.root, manifest)

        commands = []
        destination = self.root / 'site-packages'
        self.module.install_offline_packages(
            self.root,
            self.manifest,
            site_packages=destination,
            runner=lambda command: commands.append(command),
        )
        self.assertEqual(commands[0][0:2], ['dpkg', '--install'])
        self.assertTrue((destination / 'yaml' / '__init__.py').is_file())
        self.assertTrue((destination / 'pyyaml-6.0.3.dist-info' / 'METADATA').is_file())

    def test_wheel_path_traversal_is_rejected(self):
        wheel = self.root / self.manifest['offline_packages']['pyyaml_wheel']
        with zipfile.ZipFile(wheel, 'w') as archive:
            archive.writestr('../escape', 'bad')
            archive.writestr('yaml/__init__.py', "__version__ = '6.0.3'\n")
            archive.writestr('pyyaml-6.0.3.dist-info/METADATA', 'Version: 6.0.3\n')
        with self.assertRaises(ValueError):
            self.module.install_pyyaml_wheel(wheel, self.root / 'unsafe-site')

    def test_missing_required_debs_are_rejected(self):
        for missing_package in ['nfs-common', 'libevent-core', 'rsync']:
            manifest = copy.deepcopy(self.manifest)
            manifest['offline_packages']['debs'] = [
                path for path in manifest['offline_packages']['debs']
                if missing_package not in Path(path).name
            ]
            with self.subTest(missing_package=missing_package), self.assertRaises(ValueError):
                self.module.verify_bundle(self.root, manifest)


class PackerIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = PACKER.read_text(encoding='utf-8')

    def test_packer_uses_iap_without_public_or_general_egress(self):
        for key in ['use_iap', 'omit_external_ip', 'use_internal_ip']:
            self.assertRegex(self.source, rf'(?m)^\s*{key}\s*=\s*true\s*$')
        self.assertNotIn('source_image_family', self.source)

    def test_short_lived_runner_token_and_build_vm_identity_are_distinct_inputs(self):
        self.assertIn('variable "builder_access_token"', self.source)
        self.assertRegex(self.source, r'(?m)^\s*access_token\s*=\s*var[.]builder_access_token\s*$')
        self.assertNotIn('impersonate_service_account', self.source)
        self.assertIn('variable "build_vm_service_account"', self.source)
        self.assertRegex(self.source, r'(?m)^\s*service_account_email\s*=\s*var[.]build_vm_service_account\s*$')

    def test_api_token_uses_explicit_expiring_oslogin_key(self):
        self.assertIn('variable "oslogin_ssh_username"', self.source)
        self.assertIn('variable "oslogin_ssh_private_key_file"', self.source)
        self.assertRegex(self.source, r'(?m)^\s*ssh_username\s*=\s*var[.]oslogin_ssh_username\s*$')
        self.assertRegex(self.source, r'(?m)^\s*ssh_private_key_file\s*=\s*var[.]oslogin_ssh_private_key_file\s*$')
        self.assertRegex(self.source, r'(?m)^\s*oslogin_ssh_username\s*=\s*var[.]oslogin_ssh_username\s*$')
        self.assertRegex(self.source, r'(?m)^\s*access_token\s*=\s*var[.]builder_access_token\s*$')

    def test_temporary_builder_is_hardened_and_self_cleaning(self):
        for key, value in [
            ('enable_secure_boot', 'true'),
            ('enable_vtpm', 'true'),
            ('enable_integrity_monitoring', 'true'),
            ('max_run_duration_in_seconds', '3600'),
            ('instance_termination_action', '"DELETE"'),
        ]:
            self.assertRegex(self.source, rf'(?m)^\s*{key}\s*=\s*{value}\s*$')


if __name__ == '__main__':
    unittest.main()
