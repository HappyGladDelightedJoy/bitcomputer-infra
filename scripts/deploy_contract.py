"""Pure deployment policy shared by plan and apply; no credentials or I/O."""
import re

STAGES = ('foundation', 'cluster', 'delivery', 'edge')
STAGE_FLAGS = ('enable_karpenter', 'enable_bastion_cluster_access',
               'enable_argocd_cluster_access', 'enable_cloudfront')
# Deployment inputs the scripts own; deployment/<env>.json may not set them, because plan
# and apply derive them from the same state and AWS reads. Hand-written tfvars files are
# refused separately in local_inputs.load().
CONTROLLED_VARIABLES = (*STAGE_FLAGS, 'alb_arn', 'mq_log_group_name')
MQ_LOG_GROUP = re.compile(r'/aws/amazonmq/broker/b-[a-z0-9-]+/general')


def stage_variables(stage, current_stage=None, alb_arn='', mq_log_group_name=''):
    level = STAGES.index(stage)
    if current_stage is not None and level < STAGES.index(current_stage):
        raise ValueError('A deployment phase cannot regress')
    if level == 3 and not alb_arn:
        raise ValueError('Edge requires an internal application load balancer ARN')
    if level < 3 and alb_arn:
        raise ValueError('ALB ARN is only accepted for edge')
    # Amazon MQ names the group after the broker it created, so only that shape can be imported.
    if mq_log_group_name and MQ_LOG_GROUP.fullmatch(mq_log_group_name) is None:
        raise ValueError('The MQ log group name must be a broker general log group')
    return dict(enable_karpenter=level >= 1,
                enable_bastion_cluster_access=level >= 1,
                enable_argocd_cluster_access=level >= 2,
                enable_cloudfront=level >= 3,
                alb_arn=alb_arn if level >= 3 else '',
                mq_log_group_name=mq_log_group_name)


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
        # The address and the action words are the two things this boundary already
        # publishes, so naming them in the refusal leaks nothing and is the only way
        # to tell which resource has to be reviewed.
        where = f"{resource['address']} ({', '.join(actions)})"
        if 'delete' in actions:
            raise ValueError(f'Delete/replacement requires a separately reviewed maintenance procedure: {where}')
        if any(action not in ('no-op', 'read', 'create', 'update') for action in actions):
            raise ValueError(f'Unsupported plan action: {where}')
        if actions != ['no-op']:
            result.append({'address': resource['address'], 'actions': actions})
    return result
