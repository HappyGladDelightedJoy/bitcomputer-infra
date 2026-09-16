"""Offline checks for the post-build verification script and its workflow wiring."""
import email.message
import io
import json
from pathlib import Path
import sys
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import smoke  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CLUSTER = 'emr-platform-prod'
ALB = 'arn:aws:elasticloadbalancing:ap-northeast-2:987622176301:loadbalancer/app/k8s-gw/1'
DOMAIN = 'd3umjwq5oufkmz.cloudfront.net'
HOST = json.loads((Path(__file__).resolve().parents[1] / 'deployment/prod.json')
                  .read_text(encoding='utf-8'))['dns_record_name']
HEALTHY = """application root Synced Healthy
application platform-karpenter Synced Healthy
application platform-external-secrets Synced Healthy
application platform-external-secrets-store Synced Healthy
application platform-aws-load-balancer-controller Synced Healthy
application platform-gateway-api-crds Synced Healthy
application platform-karpenter-resources Synced Healthy
application platform-bitcomputer Synced Healthy
child platform-aws-load-balancer-controller
child platform-bitcomputer
child platform-external-secrets
child platform-external-secrets-store
child platform-gateway-api-crds
child platform-karpenter
child platform-karpenter-resources
node ip-10-0-10-1 True
node ip-10-0-11-2 True
pod spring-boot-1 Running
pod frontend-1 Running
job seed-sha-9249391 1
"""


class FakeAws:
    """Replays canned AWS responses and records every call."""

    def __init__(self, overrides=None):
        self.calls = []
        self.overrides = dict(overrides or {})

    def canned(self, service, operation):
        return {
            ('eks', 'describe-cluster'): {'cluster': {'status': 'ACTIVE'}},
            ('elbv2', 'describe-load-balancers'): {'LoadBalancers': [
                {'LoadBalancerArn': ALB, 'Scheme': 'internal'},
                {'LoadBalancerArn': ALB + '-other', 'Scheme': 'internet-facing'}]},
            ('elbv2', 'describe-tags'): {'TagDescriptions': [
                {'Tags': [{'Key': 'elbv2.k8s.aws/cluster', 'Value': CLUSTER}]}]},
            ('elbv2', 'describe-target-groups'): {'TargetGroups': [
                {'TargetGroupArn': 'tg-1', 'TargetGroupName': 'k8s-spring'}]},
            ('elbv2', 'describe-target-health'): {'TargetHealthDescriptions': [
                {'TargetHealth': {'State': 'healthy'}}, {'TargetHealth': {'State': 'healthy'}}]},
            ('resourcegroupstaggingapi', 'get-resources'): {'ResourceTagMappingList': [
                {'ResourceARN': 'arn:aws:cloudfront::987622176301:distribution/E1ABCDEF23456'}]},
            ('cloudfront', 'get-distribution'): {'Distribution': {'DomainName': DOMAIN}},
            ('ec2', 'describe-instances'): {'Reservations': [{'Instances': [{'InstanceId': 'i-0bastion'}]}]},
            ('ssm', 'send-command'): {'Command': {'CommandId': 'c-1'}},
            ('ssm', 'get-command-invocation'): {'Status': 'Success', 'StandardOutputContent': HEALTHY},
        }.get((service, operation), {})

    def __call__(self, argv):
        service, operation = argv[1], argv[2]
        self.calls.append(argv)
        response = self.overrides.get((service, operation), self.canned(service, operation))
        if callable(response):
            response = response(argv)
        return json.dumps(response)


def target_health(*states):
    return {'TargetHealthDescriptions': [{'TargetHealth': {'State': state}} for state in states]}


def message(**headers):
    """A real header container, so case handling is exercised as urllib returns it."""
    built = email.message.Message()
    for name, value in headers.items():
        built[name] = value
    return built


class FakeHttp:
    """Answers by path so a check can be flipped without touching the others."""

    def __init__(self, csrf=401, login=200, root=307, title=smoke.EXPECTED_TITLE):
        self.requests = []
        self.csrf, self.login, self.root, self.title = csrf, login, root, title

    def __call__(self, url, headers=None):
        self.requests.append((url, dict(headers or {})))
        if url.endswith('/api/csrf'):
            return self.csrf, '', message()
        if url.endswith('/login'):
            return self.login, f'<title>{self.title}</title>', message()
        # CloudFront answers with a lowercase header name and a relative target.
        return self.root, '', message(location='/login')


def build(aws=None, http=None):
    return smoke.Smoke('prod', root=ROOT, command=aws or FakeAws(), http=http or FakeHttp(),
                       sleep=lambda _seconds: None, out=io.StringIO())


class SmokeTests(unittest.TestCase):
    def test_a_healthy_environment_passes_every_check(self):
        runner = build()
        self.assertEqual(runner.run(), 0)
        self.assertTrue(all(ok for _name, ok, _detail in runner.results))

    def test_cors_rejection_fails_the_run(self):
        http = FakeHttp(csrf=403)
        runner = build(http=http)
        self.assertEqual(runner.run(), 1)
        failed = {name: detail for name, ok, detail in runner.results if not ok}
        self.assertIn('/api/csrf with Origin', failed)
        self.assertIn('CORS is blocking', failed['/api/csrf with Origin'])

    def test_the_browser_checks_use_the_custom_domain(self):
        """The allow list names that host alone; the CloudFront domain would answer 403."""
        http = FakeHttp()
        runner = build(http=http)
        runner.run()
        hosts = {url.split('/')[2] for url, _headers in http.requests}
        self.assertEqual(hosts, {HOST})
        self.assertIn(f'ok   cloudfront: {HOST}', runner.out.getvalue())

    def test_an_environment_without_a_custom_domain_falls_back_to_cloudfront(self):
        http = FakeHttp()
        runner = build(http=http)
        runner.config.pop('dns_record_name')
        runner.run()
        hosts = {url.split('/')[2] for url, _headers in http.requests}
        self.assertEqual(hosts, {DOMAIN})

    def test_a_late_dns_record_is_retried_before_it_counts_as_a_failure(self):
        """The record is seconds old at this point; one miss is not a broken deployment."""
        waits = []
        http = FakeHttp(login=503)
        runner = build(http=http)
        runner.sleep = waits.append

        def recover(url, headers=None):
            if len(http.requests) >= 3:
                http.login = 200
            return FakeHttp.__call__(http, url, headers)

        runner._http = recover
        runner.run()
        output = runner.out.getvalue()
        self.assertIn('ok   /login', output)
        self.assertEqual(output.count('/login:'), 1)
        retries = [wait for wait in waits if wait == smoke.HTTP_RETRY_SECONDS]
        self.assertEqual(retries, [smoke.HTTP_RETRY_SECONDS])

    def test_a_host_that_never_answers_fails_once_after_every_attempt(self):
        waits = []
        runner = build(http=FakeHttp(login=503))
        runner.sleep = waits.append
        runner.run()
        output = runner.out.getvalue()
        self.assertIn('FAIL /login', output)
        self.assertEqual(output.count('/login:'), 1)
        retries = [wait for wait in waits if wait == smoke.HTTP_RETRY_SECONDS]
        self.assertEqual(retries, [smoke.HTTP_RETRY_SECONDS] * (smoke.HTTP_ATTEMPTS - 1))

    def test_the_csrf_check_always_sends_an_origin_header(self):
        # Without Origin a wrong allow list still answers 401 and the check would
        # pass falsely. This is the 2026-09-08 regression; keep it guarded.
        http = FakeHttp()
        build(http=http).run()
        sent = [headers for url, headers in http.requests if url.endswith('/api/csrf')]
        self.assertEqual(sent, [{'Origin': f'https://{HOST}'}])

    def test_the_entrypoint_check_does_not_follow_the_redirect(self):
        http = FakeHttp()
        build(http=http).run()
        paths = [url for url, _headers in http.requests]
        self.assertEqual(paths.count(f'https://{HOST}/'), 1)
        self.assertIn(f'https://{HOST}/login', paths)

    def test_a_missing_login_title_fails(self):
        runner = build(http=FakeHttp(title='Some Other App'))
        self.assertEqual(runner.run(), 1)
        self.assertIn('/login', [name for name, ok, _detail in runner.results if not ok])

    def test_an_unhealthy_target_names_the_target_group(self):
        aws = FakeAws({('elbv2', 'describe-target-health'): {'TargetHealthDescriptions': [
            {'TargetHealth': {'State': 'unhealthy'}}]}})
        runner = build(aws=aws)
        self.assertEqual(runner.run(), 1)
        detail = dict((name, detail) for name, ok, detail in runner.results if not ok)['alb targets']
        self.assertIn('k8s-spring=unhealthy', detail)

    def alb_result(self, aws):
        runner = build(aws=aws)
        runner.run(skip_workloads=True)
        return next((ok, detail) for name, ok, detail in runner.results if name == 'alb targets')

    def test_draining_and_initial_targets_beside_a_healthy_one_pass_and_are_counted(self):
        # A rolling restart or Karpenter consolidation leaves the old pod IPs draining
        # for the 300s deregistration delay while the new pods already serve.
        # 2026-09-14 prod build: smoke failed twice on this and had to be rerun.
        aws = FakeAws({('elbv2', 'describe-target-health'):
                       target_health('healthy', 'draining', 'healthy', 'draining', 'initial')})
        ok, detail = self.alb_result(aws)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, '2 targets healthy, 2 draining, 1 initial')

    def test_an_unhealthy_target_fails_even_beside_a_healthy_one(self):
        aws = FakeAws({('elbv2', 'describe-target-health'): target_health('healthy', 'draining', 'unhealthy')})
        ok, detail = self.alb_result(aws)
        self.assertFalse(ok)
        self.assertEqual(detail, 'k8s-spring=unhealthy')

    def test_a_group_left_with_only_draining_targets_fails(self):
        aws = FakeAws({('elbv2', 'describe-target-health'): target_health('draining', 'initial')})
        ok, detail = self.alb_result(aws)
        self.assertFalse(ok)
        self.assertEqual(detail, 'k8s-spring has no healthy target (1 draining, 1 initial)')

    def test_an_unused_group_fails(self):
        aws = FakeAws({('elbv2', 'describe-target-health'): target_health('unused')})
        ok, detail = self.alb_result(aws)
        self.assertFalse(ok)
        self.assertIn('k8s-spring=unused', detail)

    def test_every_target_group_needs_its_own_healthy_target(self):
        # Healthy targets in one group do not cover a group that has none.
        groups = {'tg-1': target_health('healthy', 'draining'), 'tg-2': target_health('draining')}
        aws = FakeAws({
            ('elbv2', 'describe-target-groups'): {'TargetGroups': [
                {'TargetGroupArn': 'tg-1', 'TargetGroupName': 'k8s-spring'},
                {'TargetGroupArn': 'tg-2', 'TargetGroupName': 'k8s-frontend'}]},
            ('elbv2', 'describe-target-health'): lambda argv: groups[argv[argv.index('--target-group-arn') + 1]],
        })
        ok, detail = self.alb_result(aws)
        self.assertFalse(ok)
        self.assertEqual(detail, 'k8s-frontend has no healthy target (1 draining)')

    def test_an_ambiguous_alb_fails_only_that_check(self):
        aws = FakeAws({('elbv2', 'describe-load-balancers'): {'LoadBalancers': [
            {'LoadBalancerArn': ALB, 'Scheme': 'internal'},
            {'LoadBalancerArn': ALB + '-two', 'Scheme': 'internal'}]}})
        runner = build(aws=aws)
        self.assertEqual(runner.run(), 1)
        failed = [name for name, ok, _detail in runner.results if not ok]
        self.assertEqual(failed, ['alb targets'])

    def test_workloads_can_be_skipped(self):
        aws = FakeAws()
        runner = build(aws=aws)
        self.assertEqual(runner.run(skip_workloads=True), 0)
        self.assertNotIn('ssm', [argv[1] for argv in aws.calls])

    def test_the_bastion_command_reads_only(self):
        aws = FakeAws()
        build(aws=aws).run()
        sent = [argv for argv in aws.calls if argv[1:3] == ['ssm', 'send-command']]
        commands = json.loads(sent[0][sent[0].index('--parameters') + 1])['commands']
        body = '\n'.join(commands)
        self.assertIn(f'--name {CLUSTER}', body)
        for verb in ('apply', 'delete', 'patch', 'edit', 'scale', 'rollout'):
            self.assertNotIn(f'kubectl {verb}', body)
            self.assertNotIn(f'kubectl -n argocd {verb}', body)

    def test_a_failed_bastion_command_is_reported_not_raised(self):
        aws = FakeAws({('ssm', 'get-command-invocation'): {'Status': 'Failed'}})
        runner = build(aws=aws)
        self.assertEqual(runner.run(), 1)
        self.assertIn('workloads', [name for name, ok, _detail in runner.results if not ok])

    def test_an_explicit_domain_skips_discovery(self):
        aws = FakeAws()
        runner = build(aws=aws)
        self.assertEqual(runner.run(domain_override='example.cloudfront.net'), 0)
        self.assertNotIn('resourcegroupstaggingapi', [argv[1] for argv in aws.calls])

    def test_an_invalid_domain_is_rejected(self):
        runner = build()
        self.assertEqual(runner.run(domain_override='HTTPS://Evil Domain'), 1)
        self.assertIn('cloudfront', [name for name, ok, _detail in runner.results if not ok])


class ReportTests(unittest.TestCase):
    def parse(self, output):
        runner = build()
        runner.report(output)
        return {name: ok for name, ok, _detail in runner.results}

    def test_healthy_output_passes(self):
        self.assertTrue(all(self.parse(HEALTHY).values()))

    def test_a_missing_application_fails(self):
        trimmed = '\n'.join(line for line in HEALTHY.splitlines() if 'platform-karpenter ' not in line)
        self.assertFalse(self.parse(trimmed)['argocd applications'])

    def test_an_application_root_adds_is_expected_without_a_code_change(self):
        added = HEALTHY.replace('child platform-bitcomputer\n', 'child platform-bitcomputer\nchild platform-otel-gateway\n')
        added = added.replace('application platform-bitcomputer Synced Healthy\n',
                              'application platform-bitcomputer Synced Healthy\n'
                              'application platform-otel-gateway Synced Healthy\n')
        self.assertTrue(self.parse(added)['argocd applications'])

    def test_a_child_root_lists_but_argo_has_not_created_fails(self):
        listed = HEALTHY.replace('child platform-bitcomputer\n', 'child platform-bitcomputer\nchild platform-otel-gateway\n')
        self.assertFalse(self.parse(listed)['argocd applications'])

    def test_root_without_children_fails_rather_than_passing_vacuously(self):
        bare = '\n'.join(line for line in HEALTHY.splitlines() if not line.startswith('child '))
        self.assertFalse(self.parse(bare)['argocd applications'])

    def test_a_degraded_application_fails(self):
        degraded = HEALTHY.replace('application root Synced Healthy', 'application root Synced Degraded')
        self.assertFalse(self.parse(degraded)['argocd applications'])

    def test_a_not_ready_node_fails(self):
        self.assertFalse(self.parse(HEALTHY.replace('node ip-10-0-10-1 True',
                                                    'node ip-10-0-10-1 False'))['nodes'])

    def test_a_pending_pod_fails(self):
        self.assertFalse(self.parse(HEALTHY.replace('pod frontend-1 Running',
                                                    'pod frontend-1 Pending'))['pods'])

    def test_an_unfinished_job_fails(self):
        self.assertFalse(self.parse(HEALTHY.replace('job seed-sha-9249391 1',
                                                    'job seed-sha-9249391 <none>'))['jobs'])

    def test_empty_output_fails_rather_than_passing_vacuously(self):
        self.assertFalse(any(self.parse('').values()))


class WorkflowTests(unittest.TestCase):
    def workflow(self):
        return yaml.load((ROOT / '.github/workflows/infra.yml').read_text(encoding='utf-8'),
                         Loader=yaml.BaseLoader)

    def test_smoke_is_a_dispatch_operation(self):
        options = self.workflow()['on']['workflow_dispatch']['inputs']['operation']['options']
        self.assertIn('smoke', options)

    def test_the_smoke_job_holds_no_write_credentials_beyond_oidc_read(self):
        job = self.workflow()['jobs']['verify']
        self.assertEqual(job['permissions'], {'contents': 'read', 'id-token': 'write'})

    def test_smoke_does_not_pass_through_the_apply_approval_gate(self):
        # The gate exists for mutation. A read-only check must not consume an approval.
        condition = self.workflow()['jobs']['approval']['if']
        self.assertIn("inputs.operation == 'apply'", condition)
        self.assertNotIn('smoke', condition)

    def test_deploy_never_runs_for_smoke(self):
        condition = self.workflow()['jobs']['deploy']['if']
        self.assertNotIn('smoke', condition)


if __name__ == '__main__':
    unittest.main()
