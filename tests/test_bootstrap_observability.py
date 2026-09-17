"""00-bootstrap carries what the observability flags need before they can be turned on.

The Collector mirrors must exist before the gitops mirror workflow pushes to them, and
the Terraform role must be able to pass the stream, Firehose, Flow Logs and CloudTrail
roles. Everything else the observability layer creates is inside PowerUserAccess.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / '00-bootstrap'
COLLECTOR_MIRRORS = ['emr/mirror/otel-collector-contrib', 'emr/mirror/opentelemetry-collector']
OBSERVABILITY_SERVICES = {
    'streams.metrics.cloudwatch.amazonaws.com',
    'firehose.amazonaws.com',
    'vpc-flow-logs.amazonaws.com',
    'cloudtrail.amazonaws.com',
}


def read(name):
    return (BOOTSTRAP / name).read_text(encoding='utf-8')


class CollectorMirrorTests(unittest.TestCase):
    def test_collector_mirrors_are_immutable(self):
        ecr = read('50-ecr.tf')
        for name in COLLECTOR_MIRRORS:
            with self.subTest(name=name):
                self.assertRegex(ecr, rf'"{re.escape(name)}"\s*=\s*"IMMUTABLE"')

    def test_mirror_role_follows_the_repository_list(self):
        # A hand-written ARN list here would silently leave new mirrors unpushable.
        mirror = read('37-github-oidc-mirror.tf')
        self.assertIn('if startswith(name, "emr/mirror/")', mirror)
        self.assertIn('resources = local.mirror_repositories', mirror)


class TerraformRolePermissionTests(unittest.TestCase):
    def setUp(self):
        self.permissions = read('40-github-actions-permissions.tf')

    def test_observability_roles_can_be_passed_only_as_project_roles(self):
        block = re.search(r'sid\s*=\s*"PassProjectRolesToApprovedServices"(.*?)\n  \}\n', self.permissions, re.S).group(1)
        services = set(re.findall(r'"([a-z0-9.-]+\.amazonaws\.com)"', block))
        self.assertLessEqual(OBSERVABILITY_SERVICES, services)
        self.assertIn('resources = local.github_actions_project_role_arns', block)

    def test_non_iam_observability_actions_come_from_power_user_access(self):
        # vpce:AllowMultiRegion, metric streams, Firehose, Secrets Manager, SNS, CloudTrail
        # and Flow Logs are not granted anywhere else; removing this breaks them all.
        self.assertIn('policy_arn = "arn:aws:iam::aws:policy/PowerUserAccess"', self.permissions)

    def test_edge_roles_have_separate_exact_prod_role_and_service_grants(self):
        edge = (ROOT / 'modules/60-observability/27-sanitized-edge-logs.tf').read_text(encoding='utf-8')
        expected = (
            ('PassEdgeSanitizerRoleToLambda', 'edge-log-sanitizer', 'lambda.amazonaws.com'),
            ('PassWafSubscriptionRoleToLogs', 'waf-sanitized-log-subscription', 'logs.amazonaws.com'),
        )
        for sid, suffix, service in expected:
            with self.subTest(sid=sid):
                match = re.search(r'sid\s*=\s*"' + sid + r'"(.*?)\n  \}\n', self.permissions, re.S)
                self.assertIsNotNone(match, 'New role must be passable through the normal CI deployment role')
                block = match.group(1)
                self.assertRegex(block, r'actions\s*=\s*\["iam:PassRole"\]')
                resources = re.search(r'resources\s*=\s*\[(.*?)\]', block, re.S).group(1)
                self.assertEqual(re.findall(r'"([^"]+)"', resources), [
                    'arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-prod-' + suffix
                ])
                self.assertEqual(set(re.findall(r'"([a-z0-9.-]+\.amazonaws\.com)"', block)), {service})
                self.assertIn('variable = "iam:PassedToService"', block)
                self.assertIn('test     = "StringEquals"', block)
                self.assertIn('"${var.name_prefix}-' + suffix + '"', edge)

    def test_edge_services_do_not_expand_project_wide_passrole(self):
        block = re.search(r'sid\s*=\s*"PassProjectRolesToApprovedServices"(.*?)\n  \}\n', self.permissions, re.S).group(1)
        services = set(re.findall(r'"([a-z0-9.-]+\.amazonaws\.com)"', block))
        self.assertTrue(services.isdisjoint({'lambda.amazonaws.com', 'logs.amazonaws.com'}))


if __name__ == '__main__':
    unittest.main()
