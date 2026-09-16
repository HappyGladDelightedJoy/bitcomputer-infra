import unittest

from scripts.deploy_contract import stage_variables, infer_stage, review_actions


class ContractTests(unittest.TestCase):
    def test_phase_cannot_regress(self):
        with self.assertRaises(ValueError):
            stage_variables('foundation', current_stage='cluster', alb_arn='')

    def test_delivery_enables_prior_flags(self):
        self.assertEqual(stage_variables('delivery', 'cluster', ''), {
            'enable_karpenter': True, 'enable_bastion_cluster_access': True,
            'enable_argocd_cluster_access': True, 'enable_cloudfront': False, 'alb_arn': '',
            'mq_log_group_name': ''})

    def test_edge_requires_alb(self):
        with self.assertRaises(ValueError):
            stage_variables('edge', 'delivery', '')

    def test_the_mq_log_group_is_carried_through_every_phase(self):
        name = '/aws/amazonmq/broker/b-1234/general'
        alb = 'arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:loadbalancer/app/internal/123'
        for stage in ('foundation', 'cluster', 'delivery', 'edge'):
            with self.subTest(stage=stage):
                variables = stage_variables(stage, None, alb if stage == 'edge' else '', name)
                self.assertEqual(variables['mq_log_group_name'], name)

    def test_only_a_broker_general_log_group_can_be_imported(self):
        for name in ('/aws/amazonmq/broker/b-1234/audit', '/aws/rds/instance/db/error', 'b-1234'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                stage_variables('foundation', None, '', name)

    def test_partial_flags_infer_highest_phase(self):
        self.assertEqual(infer_stage({'enable_cloudfront': True}), 'edge')
        self.assertEqual(infer_stage({'enable_bastion_cluster_access': True}), 'cluster')
        self.assertIsNone(infer_stage(None))

    def test_delete_and_both_replacement_orders_fail(self):
        for actions in [['delete'], ['delete', 'create'], ['create', 'delete']]:
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                review_actions({'resource_changes': [{'address': 'aws_db_instance.db',
                                                      'change': {'actions': actions}}]})

    def test_review_excludes_values(self):
        result = review_actions({'resource_changes': [
            {'address': 'aws_db_instance.db', 'change': {'actions': ['create'],
                                                       'after': {'password': 'secret-value'}}}]})
        self.assertEqual(result, [{'address': 'aws_db_instance.db', 'actions': ['create']}])


if __name__ == '__main__':
    unittest.main()
