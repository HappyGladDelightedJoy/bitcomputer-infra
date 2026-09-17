"""Firehose transform: forward only bounded operational values, never raw messages.

No AWS SDK, secrets access, network requests, payload logging, or runtime dependencies.
Invalid records return ProcessingFailed and remain in the AWS failure backup only.
"""
import base64
import gzip
import io
import json
import math
import os
from datetime import datetime, timezone

MAX_RAW_BYTES = 1024 * 1024
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
METHODS = {'GET', 'HEAD', 'POST', 'PUT', 'DELETE', 'CONNECT', 'OPTIONS', 'TRACE', 'PATCH'}
WAF_ACTIONS = {'ALLOW', 'BLOCK', 'COUNT', 'CAPTCHA', 'CHALLENGE', 'EXCLUDED_AS_COUNT'}
RULE_TYPES = {'REGULAR', 'RATE_BASED', 'GROUP', 'MANAGED_RULE_GROUP'}


def number(value, low, high):
    if isinstance(value, bool):
        raise ValueError('invalid numeric type')
    n = float(value)
    if not math.isfinite(n) or n < low or n > high:
        raise ValueError('numeric value outside allowed range')
    return n


def safe_method(value):
    # Arbitrary attacker-controlled method strings must not become log contents.
    return value if isinstance(value, str) and value in METHODS else 'OTHER'


def cloudfront(row):
    date, time = row.get('date'), row.get('time')
    if not isinstance(date, str) or not isinstance(time, str):
        raise ValueError('missing event time')
    at = datetime.strptime(date + 'T' + time, '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc)
    status = number(row.get('sc-status'), 0, 599)
    if not status.is_integer():
        raise ValueError('invalid status')
    return {
        'timestamp': int(at.timestamp() * 1000),
        'message': 'CloudFront access summary',
        'sanitization': 'edge-allowlist-v1',
        'http': {'method': safe_method(row.get('cs-method')), 'status_code': int(status)},
        'duration_ms': number(row.get('time-taken'), 0, 86400) * 1000,
    }


def waf(row):
    at = number(row.get('timestamp'), 1, 4102444800000)
    action = row.get('action')
    if not isinstance(action, str) or action not in WAF_ACTIONS:
        raise ValueError('unsupported WAF action')
    request = row.get('httpRequest')
    if not isinstance(request, dict):
        raise ValueError('missing WAF request metadata')
    result = {
        'timestamp': int(at),
        'message': 'WAF decision summary',
        'sanitization': 'edge-allowlist-v1',
        'http': {'method': safe_method(request.get('httpMethod'))},
        'waf': {'action': action},
    }
    country = request.get('country')
    if isinstance(country, str) and len(country) == 2 and country.isascii() and country.isalpha() and country.isupper():
        result['country_code'] = country
    rule_type = row.get('terminatingRuleType')
    if isinstance(rule_type, str) and rule_type in RULE_TYPES:
        result['waf']['rule_type'] = rule_type
    return result


def decode(raw):
    payload = base64.b64decode(raw, validate=True)
    if payload.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
            payload = stream.read(MAX_RAW_BYTES + 1)
    if len(payload) > MAX_RAW_BYTES:
        raise ValueError('record too large')
    text = payload.decode('utf-8')
    # CloudFront may batch newline-delimited JSON; CloudWatch wraps WAF messages.
    objects = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not objects or not all(isinstance(row, dict) for row in objects):
        raise ValueError('invalid record shape')
    return objects


def sanitize(raw, kind):
    rows = decode(raw)
    messages = []
    for row in rows:
        if kind == 'waf':
            if row.get('messageType') == 'CONTROL_MESSAGE':
                continue
            if row.get('messageType') != 'DATA_MESSAGE' or not isinstance(row.get('logEvents'), list):
                raise ValueError('invalid CloudWatch envelope')
            for item in row['logEvents']:
                messages.append(waf(json.loads(item['message'])))
        elif kind == 'cloudfront':
            messages.append(cloudfront(row))
        else:
            raise ValueError('unsupported source')
    return b''.join((json.dumps(row, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8') for row in messages)


def handler(event, context):
    kind = os.environ.get('LOG_KIND')
    output = []
    # Start with the original encoded payload budget. A failed result retains the
    # source data for AWS-only failure handling, never an Ok raw pass-through.
    budget = sum(len(record.get('data', '')) + 256 for record in event['records'])
    for record in event['records']:
        raw = record.get('data', '')
        result = {'recordId': record['recordId'], 'result': 'ProcessingFailed', 'data': raw}
        try:
            clean = sanitize(raw, kind)
            encoded = base64.b64encode(clean).decode('ascii')
            next_budget = budget - len(raw) + len(encoded)
            if next_budget > MAX_RESPONSE_BYTES:
                raise ValueError('response too large')
            budget = next_budget
            result.update(result='Ok' if clean else 'Dropped', data=encoded)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError, EOFError, OSError):
            # Do not print exceptions: input-derived exception text may contain PHI.
            pass
        output.append(result)
    # Counts only: enables an AWS metric filter without exposing any input values.
    print(json.dumps({'sanitizer_failed_records': sum(item['result'] == 'ProcessingFailed' for item in output)}))
    return {'records': output}
