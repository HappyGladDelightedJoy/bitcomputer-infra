import unittest

from scripts.deploy_contract import stage_variables, infer_stage, review_actions


class ContractTests(unittest.TestCase):
    def test_phase_cannot_regress(self):
        with self.assertRaises(ValueError):
            stage_variables('foundation', current_stage='cluster', alb_arn='')

    def test_delivery_enables_prior_flags(self):
        self.assertEqual(stage_variables('delivery', 'cluster', ''), {
            'enable_karpenter': True, 'enable_bastion_cluster_access': True,
            'enable_argocd_cluster_access': True, 'enable_cloudfront': False, 'alb_arn': ''})

    def test_edge_requires_alb(self):
        with self.assertRaises(ValueError):
            stage_variables('edge', 'delivery', '')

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
