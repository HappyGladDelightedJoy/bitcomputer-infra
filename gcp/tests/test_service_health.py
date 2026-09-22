from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from service_health import inspect_resources, inspect_http, curl_command


def condition(kind, generation=1):
    return {'type': kind, 'status': 'True', 'observedGeneration': generation}


class ServiceHealthTests(unittest.TestCase):
    def records(self):
        apps = {'items': [{'metadata': {'name': name}, 'status': {'sync': {'status': 'Synced'},
                'health': {'status': 'Healthy'}}} for name in ('gcp-dr-root', 'gcp-dr-bitcomputer', 'gcp-dr-external-secrets')]}
        eso = {'items': [{'metadata': {'name': 'emr-dr'}, 'status': {'conditions': [condition('Ready')]}}]}
        gateway = {'items': [{'metadata': {'name': 'emr', 'generation': 1},
                   'status': {'conditions': [condition('Accepted'), condition('Programmed')]}}]}
        route = {'items': [{'metadata': {'name': 'emr', 'generation': 1},
                 'status': {'parents': [{'parentRef': {'name': 'emr'},
                    'conditions': [condition('Accepted'), condition('ResolvedRefs')]}]}}]}
        return apps, eso, gateway, route

    def test_resources_and_stale_gateway(self):
        self.assertTrue(inspect_resources(*self.records()))
        records = self.records()
        records[2]['items'][0]['metadata']['generation'] = 2
        with self.assertRaises(ValueError):
            inspect_resources(*records)

    def test_missing_application_and_rejected_route_are_not_ready(self):
        for index in range(4):
            records = self.records()
            records[index]['items'] = []
            with self.assertRaises(ValueError):
                inspect_resources(*records)

    def test_http_uses_real_origin_but_candidate_ip_before_dns_switch(self):
        calls = []
        def request(path):
            calls.append(path)
            return {'/': (307, '', {'location': '/login'}), '/login': (200, 'BitComputer EMR', {}),
                    '/api/csrf': (401, '', {})}[path]
        self.assertTrue(inspect_http(request))
        command = curl_command('www.example.com', '34.1.2.3', '/api/csrf', 'headers', 'body')
        self.assertEqual(command[:2], ['curl', '--disable'])
        self.assertIn('www.example.com:443:34.1.2.3', command)
        self.assertIn('Origin: https://www.example.com', command)
        self.assertNotIn('--insecure', command)
        self.assertNotIn('--location', command)
        with self.assertRaises(ValueError):
            curl_command('www.example.com', '127.0.0.1', '/', 'headers', 'body')
        with self.assertRaises(ValueError):
            inspect_http(lambda path: (403, '', {}))


if __name__ == '__main__':
    unittest.main()
