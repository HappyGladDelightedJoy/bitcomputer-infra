import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'tests')]
from service import build_values
from platform_addons import eso_values
from test_service import fixture, release


def render(values, chart=None, namespace='bitcomputer', kube_version='1.35.8-gke.1036000', server_version=None):
    helm = os.environ['HELM_BINARY']
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'values.json'
        path.write_text(json.dumps(values), encoding='utf-8')
        chart_path = Path(chart or os.environ['GCP_CHART_PATH'])
        if server_version is not None:
            values = copy.deepcopy(values)
            values['filestore']['gkeVersion'] = server_version
            path.write_text(json.dumps(values), encoding='utf-8')
        result = subprocess.run([helm, 'template', 'emr-dr', str(chart_path),
                                 '--namespace', namespace, '--kube-version', kube_version, '-f', str(path)],
                                text=True, encoding='utf-8', capture_output=True, check=True)
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.docs = render(build_values(fixture(), release()))

    def item(self, kind, name):
        return next(d for d in self.docs if d['kind'] == kind and d['metadata']['name'] == name)

    def test_only_two_core_apps_and_private_mirrored_images(self):
        deployments = [d for d in self.docs if d['kind'] == 'Deployment']
        self.assertEqual({d['metadata']['name'] for d in deployments}, {'spring-boot', 'frontend'})
        for deploy in deployments:
            spec = deploy['spec']['template']['spec']
            for container in spec['containers'] + spec.get('initContainers', []):
                self.assertTrue(container['image'].startswith('asia-northeast3-docker.pkg.dev/emr-dr-example/'))
                self.assertIn('@sha256:', container['image'])
        self.assertNotIn('ebs.csi.aws.com', str(self.docs))
        self.assertNotIn('efs.csi.aws.com', str(self.docs))

    def test_secrets_not_in_frontend_or_configmap(self):
        front = self.item('Deployment', 'frontend')['spec']['template']['spec']
        self.assertNotIn('envFrom', front['containers'][0])
        self.assertFalse(front['automountServiceAccountToken'])
        data = self.item('ConfigMap', 'emr-dr-config')['data']
        self.assertNotIn('MYSQL_PASSWORD', data)
        self.assertNotIn('JWT_SECRET', data)
        self.assertEqual(data['SPRING_PROFILES_ACTIVE'], 'docker,dr')
        self.assertEqual(data['SPRING_JPA_HIBERNATE_DDL_AUTO'], 'validate')
        self.assertEqual(data['SPRING_SQL_INIT_MODE'], 'never')

    def test_proxy_and_redis_keep_tls_and_ca_verification(self):
        spec = self.item('Deployment', 'spring-boot')['spec']['template']['spec']
        proxy = spec['initContainers'][0]
        self.assertEqual(proxy['restartPolicy'], 'Always')
        self.assertIn('--private-ip', proxy['args'])
        self.assertIn('--address=127.0.0.1', proxy['args'])
        self.assertNotIn('fsGroup', spec['securityContext'])
        data = self.item('ConfigMap', 'emr-dr-config')['data']
        self.assertEqual(data['SPRING_DATA_REDIS_SSL_ENABLED'], 'true')
        self.assertEqual(data['EMR_REDIS_SSL_VERIFY_MODE'], 'CA')

    def test_mysql_84_auth_uses_public_key_retrieval_only_on_proxy_loopback(self):
        data = self.item('ConfigMap', 'emr-dr-config')['data']
        url = data['SPRING_DATASOURCE_URL']
        self.assertTrue(url.startswith('jdbc:mysql://127.0.0.1:3306/emr?'))
        self.assertIn('sslMode=DISABLED', url)
        self.assertIn('allowPublicKeyRetrieval=true', url)

    def test_https_deployment_marks_auth_cookie_secure(self):
        data = self.item('ConfigMap', 'emr-dr-config')['data']
        self.assertEqual(data['AUTH_COOKIE_SECURE'], 'true')

    def test_pdf_and_images_use_retained_shared_storage(self):
        spec = self.item('Deployment', 'spring-boot')['spec']['template']['spec']
        mounts = spec['containers'][0]['volumeMounts']
        self.assertEqual({m['subPath'] for m in mounts if m['name'] == 'files'}, {'certificates', 'images'})
        pv = self.item('PersistentVolume', 'bitcomputer-emr-files')
        self.assertEqual(pv['spec']['persistentVolumeReclaimPolicy'], 'Retain')
        self.assertEqual(pv['spec']['csi']['driver'], 'filestore.csi.storage.gke.io')
        ca = self.item('ExternalSecret', 'emr-dr')['spec']['data'][-1]
        self.assertEqual(ca['remoteRef']['property'], 'REDIS_CA_PEM')

    def test_gateway_routes_and_backend_health_checks(self):
        gateway = self.item('Gateway', 'emr-dr')
        self.assertEqual(gateway['spec']['gatewayClassName'], 'gke-l7-global-external-managed')
        self.assertEqual([l['port'] for l in gateway['spec']['listeners']], [443])
        route = self.item('HTTPRoute', 'emr-dr')
        self.assertEqual(route['spec']['rules'][0]['backendRefs'][0]['name'], 'spring-boot')
        self.assertEqual(self.item('HealthCheckPolicy', 'frontend')['spec']['default']['config']['httpHealthCheck']['port'], 3000)

    def test_both_backends_sample_every_request_for_access_logging(self):
        for name in ('frontend', 'spring-boot'):
            logging = self.item('GCPBackendPolicy', name)['spec']['default']['logging']
            self.assertTrue(logging['enabled'])
            self.assertEqual(logging['sampleRate'], 1_000_000)

    def test_prepare_renders_no_application_pods(self):
        data = fixture()
        data['handoff']['value']['sql']['role'] = 'external_replica'
        docs = render(build_values(data, release(), activate=False))
        self.assertFalse(any(d['kind'] in ('Deployment', 'Job', 'StatefulSet', 'HorizontalPodAutoscaler', 'PodDisruptionBudget') for d in docs))
        self.assertTrue(any(d['kind'] == 'ExternalSecret' for d in docs))

    def test_active_apps_have_cpu_hpa_and_disruption_budget(self):
        for name in ('frontend', 'spring-boot'):
            deployment = self.item('Deployment', name)
            self.assertNotIn('replicas', deployment['spec'])
            hpa = self.item('HorizontalPodAutoscaler', name)
            self.assertEqual(hpa['apiVersion'], 'autoscaling/v2')
            self.assertEqual(hpa['spec']['scaleTargetRef'], {'apiVersion': 'apps/v1', 'kind': 'Deployment', 'name': name})
            self.assertEqual((hpa['spec']['minReplicas'], hpa['spec']['maxReplicas']), (2, 6))
            self.assertEqual(hpa['spec']['metrics'], [{'type': 'Resource', 'resource': {
                'name': 'cpu', 'target': {'type': 'Utilization', 'averageUtilization': 70}}}])
            for container in deployment['spec']['template']['spec']['containers']:
                self.assertIn('cpu', container['resources']['requests'])
            pdb = self.item('PodDisruptionBudget', name)
            self.assertEqual(pdb['spec']['minAvailable'], 1)
            self.assertEqual(pdb['spec']['selector']['matchLabels'], {'app': name})

    def test_disabled_hpa_preserves_explicit_replica_count(self):
        values = build_values(fixture(), release())
        values.update(autoscaling={'enabled': False}, replicas=3)
        docs = render(values)
        self.assertFalse(any(d['kind'] == 'HorizontalPodAutoscaler' for d in docs))
        self.assertEqual([d['spec']['replicas'] for d in docs if d['kind'] == 'Deployment'], [3, 3])
        self.assertEqual(len([d for d in docs if d['kind'] == 'PodDisruptionBudget']), 2)

    def test_spread_excludes_tainted_zones_without_requiring_three_domains(self):
        for name in ('frontend', 'spring-boot'):
            spec = self.item('Deployment', name)['spec']['template']['spec']
            self.assertEqual(len(spec['topologySpreadConstraints']), 2)
            zone, host = spec['topologySpreadConstraints']
            self.assertEqual((zone['topologyKey'], zone['maxSkew'], zone['whenUnsatisfiable']),
                             ('topology.kubernetes.io/zone', 1, 'DoNotSchedule'))
            self.assertEqual(zone['nodeTaintsPolicy'], 'Honor')
            self.assertNotIn('minDomains', zone)
            self.assertNotIn('affinity', spec)
            self.assertEqual((host['topologyKey'], host['whenUnsatisfiable']), ('kubernetes.io/hostname', 'ScheduleAnyway'))
            self.assertEqual(zone['labelSelector'], host['labelSelector'])

    def test_regional_and_legacy_zone_handles_preserve_pv_identity(self):
        for location in ('asia-northeast3', 'asia-northeast3-a'):
            values = build_values(fixture(), release())
            if location == 'asia-northeast3':
                values['filestore']['location'] = location
            else:
                values['filestore'].pop('location')
            docs = render(values, server_version='v1.34.0-gke.1')
            pv = next(d for d in docs if d['kind'] == 'PersistentVolume')
            self.assertEqual(pv['metadata']['name'], 'bitcomputer-emr-files')
            self.assertEqual(pv['spec']['csi']['volumeHandle'], f'modeInstance/{location}/emr-dr-files/emr')

    def test_regional_filestore_requires_supported_actual_gke_build(self):
        values = build_values(fixture(), release())
        values['filestore']['location'] = 'asia-northeast3'
        values.setdefault('gateway', {}).setdefault('cdn', {})['enabled'] = False
        for version in ('1.33.3-gke.9999999', '1.33.4-gke.1171999', '1.33.4-gke.999999', '1.33.4', '1.34.0'):
            with self.subTest(version=version):
                with self.assertRaises(subprocess.CalledProcessError) as error:
                    render(values, server_version=version)
                self.assertIn('REGIONAL Filestore requires GKE', error.exception.stderr)
        for version in ('1.33.4-gke.1172000', '1.33.4-gke.1172001', '1.33.5-gke.1', '1.34.0-gke.1'):
            with self.subTest(version=version):
                render(values, server_version=version)
        values['filestore'].pop('location')
        render(values)

    def test_invalid_ha_chart_inputs_fail_before_render(self):
        for patch in ({'appEnabled': 'true'}, {'replicas': True}, {'autoscaling': {'enabled': 'false'}},
                      {'autoscaling': {'minReplicas': 0}}, {'autoscaling': {'minReplicas': '2'}},
                      {'autoscaling': {'maxReplicas': False}}, {'autoscaling': {'maxReplicas': 2.5}},
                      {'autoscaling': {'minReplicas': 7, 'maxReplicas': 6}},
                      {'autoscaling': {'targetCPUUtilizationPercentage': 0}}):
            values = build_values(fixture(), release())
            values.update(patch)
            with self.subTest(patch=patch), self.assertRaises(subprocess.CalledProcessError):
                render(values)

    def test_actual_eso_chart_uses_mirror_for_all_three_deployments(self):
        data = release()
        data['externalSecrets'] = {'version': '2.10.0', 'image':
            'asia-northeast3-docker.pkg.dev/emr-dr-example/emr-mirror/external-secrets@sha256:' + 'd' * 64}
        values = eso_values(fixture(), data)
        docs = render(values, os.environ['ESO_CHART_PATH'], 'external-secrets')
        deployments = [d for d in docs if d['kind'] == 'Deployment']
        self.assertEqual(len(deployments), 3)
        for deploy in deployments:
            for c in deploy['spec']['template']['spec']['containers']:
                self.assertTrue(c['image'].startswith('asia-northeast3-docker.pkg.dev/emr-dr-example/emr-mirror/'))
                self.assertIn('@sha256:', c['image'])
        account = next(d for d in docs if d['kind'] == 'ServiceAccount' and d['metadata']['name'] == 'external-secrets')
        self.assertTrue(account['metadata']['annotations']['iam.gke.io/gcp-service-account'].endswith('.iam.gserviceaccount.com'))


if __name__ == '__main__':
    unittest.main()
