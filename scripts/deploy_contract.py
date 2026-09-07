"""Pure deployment policy shared by plan and apply; no credentials or I/O."""

STAGES = ('foundation', 'cluster', 'delivery', 'edge')
STAGE_FLAGS = ('enable_karpenter', 'enable_bastion_cluster_access',
               'enable_argocd_cluster_access', 'enable_cloudfront')


def stage_variables(stage, current_stage=None, alb_arn=''):
    level = STAGES.index(stage)
    if current_stage is not None and level < STAGES.index(current_stage):
        raise ValueError('A deployment phase cannot regress')
    if level == 3 and not alb_arn:
        raise ValueError('Edge requires an internal application load balancer ARN')
    if level < 3 and alb_arn:
        raise ValueError('ALB ARN is only accepted for edge')
    return dict(enable_karpenter=level >= 1,
                enable_bastion_cluster_access=level >= 1,
                enable_argocd_cluster_access=level >= 2,
                enable_cloudfront=level >= 3,
                alb_arn=alb_arn if level >= 3 else '')


def infer_stage(contract):
    if contract is None:
        return None
    for flag, stage in [('enable_cloudfront', 'edge'),
                        ('enable_argocd_cluster_access', 'delivery'),
                        ('enable_karpenter', 'cluster'),
                        ('enable_bastion_cluster_access', 'cluster')]:
        if contract.get(flag) is True:
            return stage
    return 'foundation'


def review_actions(plan):
    """Only addresses/actions may escape the private plan storage boundary."""
    result = []
    for resource in plan.get('resource_changes', []):
        actions = resource['change']['actions']
        if 'delete' in actions:
            raise ValueError('Delete/replacement requires a separately reviewed maintenance procedure')
        if any(action not in ('no-op', 'read', 'create', 'update') for action in actions):
            raise ValueError('Unsupported plan action')
        if actions != ['no-op']:
            result.append({'address': resource['address'], 'actions': actions})
    return result
