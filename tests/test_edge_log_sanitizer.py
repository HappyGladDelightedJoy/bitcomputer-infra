import base64
import contextlib
import gzip
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'modules/60-observability/assets/edge_log_sanitizer.py'
spec = importlib.util.spec_from_file_location('sanitizer', PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def encoded(value, zipped=False):
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return base64.b64encode(gzip.compress(raw) if zipped else raw).decode()


def cf(**extra):
    return {'date': '2026-09-17', 'time': '11:06:04', 'cs-method': 'PUT', 'sc-status': '503', 'time-taken': '0.125', **extra}


def waf(**extra):
    return {'timestamp': 1789643164000, 'action': 'BLOCK', 'terminatingRuleType': 'REGULAR', 'httpRequest': {'httpMethod': 'PUT', 'country': 'KR', 'uri': '/patients/SECRET'}, **extra}


def envelope(*rows):
    return {'messageType': 'DATA_MESSAGE', 'owner': '123456789012', 'logGroup': 'aws-waf-logs-test', 'logEvents': [{'id': 'secret-id', 'timestamp': 1, 'message': json.dumps(row)} for row in rows]}


def run(kind, data):
    with patch.dict(os.environ, {'LOG_KIND': kind}), contextlib.redirect_stdout(io.StringIO()):
        return module.handler({'records': [{'recordId': 'r1', 'data': data}]}, None)['records'][0]


class SanitizerTests(unittest.TestCase):
    def test_cloudfront_allowlist_removes_uri_ip_query_cookie_identifiers_and_extras(self):
        raw = encoded(cf(**{'cs-uri-stem': '/patients/SECRET', 'c-ip': '10.2.3.4', 'cs-uri-query': 'name=SECRET', 'cs(Cookie)': 'SECRET', 'x-edge-request-id': 'SECRET', 'extra': {'patient': 'SECRET'}}))
        result = run('cloudfront', raw)
        self.assertEqual(result['result'], 'Ok')
        clean = base64.b64decode(result['data']).decode()
        self.assertNotIn('SECRET', clean)
        self.assertNotIn('10.2.3.4', clean)
        row = json.loads(clean)
        self.assertEqual(set(row), {'timestamp', 'message', 'sanitization', 'http', 'duration_ms'})
        self.assertEqual(row['http'], {'method': 'PUT', 'status_code': 503})
        self.assertEqual(row['duration_ms'], 125)

    def test_cloudwatch_gzip_waf_multiple_messages_strip_nested_identifiers(self):
        row = waf(terminatingRuleId='SECRET', labels=[{'name': 'SECRET'}], matchedData=['SECRET'])
        result = run('waf', encoded(envelope(row, row), True))
        self.assertEqual(result['result'], 'Ok')
        clean = base64.b64decode(result['data']).decode()
        self.assertNotIn('SECRET', clean)
        self.assertNotIn('secret-id', clean)
        self.assertEqual(len(clean.splitlines()), 2)
        self.assertEqual(json.loads(clean.splitlines()[0])['waf'], {'action': 'BLOCK', 'rule_type': 'REGULAR'})

    def test_attacker_controlled_method_never_passes_through(self):
        result = run('cloudfront', encoded(cf(**{'cs-method': 'PATIENT_SECRET'})))
        self.assertEqual(json.loads(base64.b64decode(result['data']))['http']['method'], 'OTHER')

    def test_unknown_waf_string_fields_do_not_pass_through(self):
        row = waf(terminatingRuleType='SECRET', httpRequest={'httpMethod':'SECRET','country':'SECRET'})
        result = run('waf', encoded(envelope(row), True))
        clean = base64.b64decode(result['data']).decode()
        self.assertNotIn('SECRET', clean)
        self.assertNotIn('country_code', clean)

    def test_malformed_or_wrong_source_is_failed_not_raw_success(self):
        for kind, raw in [('waf',encoded(cf())),('cloudfront',encoded({'patient':'SECRET'})),('other',encoded(cf())),('cloudfront','%%%'),('waf',encoded(envelope(waf(action='SECRET')),True))]:
            with self.subTest(kind=kind, raw=raw):
                result = run(kind,raw)
                self.assertEqual(result['result'],'ProcessingFailed')
                self.assertEqual(result['data'],raw)

    def test_failure_never_writes_payload_to_stdout(self):
        output=io.StringIO()
        with patch.dict(os.environ, {'LOG_KIND':'waf'}), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            module.handler({'records':[{'recordId':'r1','data':encoded(envelope({'patient':'SECRET'}),True)}]},None)
        self.assertEqual(json.loads(output.getvalue()),{'sanitizer_failed_records':1})

    def test_control_messages_are_dropped(self):
        result=run('waf',encoded({'messageType':'CONTROL_MESSAGE','logEvents':[]},True))
        self.assertEqual(result['result'],'Dropped')

    def test_nonfinite_invalid_numeric_and_bad_dates_fail_closed(self):
        for values in [{'time-taken':'NaN'},{'sc-status':'200.5'},{'date':'SECRET'},{'sc-status':True}]:
            self.assertEqual(run('cloudfront',encoded(cf(**values)))['result'],'ProcessingFailed')

    def test_zero_status_and_duration_are_valid_observations(self):
        row=json.loads(base64.b64decode(run('cloudfront',encoded(cf(**{'sc-status':'000','time-taken':'0'})))['data']))
        self.assertEqual(row['http']['status_code'],0)
        self.assertEqual(row['duration_ms'],0)

    def test_cloudfront_ndjson_batch_preserves_both_events(self):
        raw=(json.dumps(cf())+'\n'+json.dumps(cf())+'\n').encode()
        result=run('cloudfront',encoded(raw))
        self.assertEqual(len(base64.b64decode(result['data']).splitlines()),2)

    def test_decompression_and_response_limits_fail_closed(self):
        raw=encoded(b'x'*(module.MAX_RAW_BYTES+1),True)
        self.assertEqual(run('waf',raw)['result'],'ProcessingFailed')
        with patch.object(module,'MAX_RESPONSE_BYTES',10):
            self.assertEqual(run('cloudfront',encoded(cf()))['result'],'ProcessingFailed')


if __name__=='__main__':
    unittest.main()
