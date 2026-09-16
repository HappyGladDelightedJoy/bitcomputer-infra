# 기존 서비스가 만든 로그 그룹을 같은 state로 인수한다. 먼저 실재 여부를 확인한다.
# 새 환경의 RDS는 사전 생성하므로 기본값은 빈 집합이다.
import {
  for_each = var.existing_rds_log_types
  to       = module.data.aws_cloudwatch_log_group.rds[each.value]
  id       = "/aws/rds/instance/${local.name_prefix}-rds/${each.value}"
}

# MQ는 broker ID가 확정된 다음 apply에서 설정한다. 자동 생성된 그룹을 중복 생성하지 않는다.
import {
  for_each = var.mq_log_group_name == "" ? {} : { general = var.mq_log_group_name }
  to       = module.data.aws_cloudwatch_log_group.mq_general[0]
  id       = each.value
}

# Session Manager 기본 설정 문서는 콘솔에서 한 번 저장하면 계정·리전에 생긴다.
# 있으면 중복 생성하지 않고 인수한다.
import {
  for_each = var.enable_observability_pipeline && var.import_session_manager_preferences ? toset(["SSM-SessionManagerRunShell"]) : toset([])
  to       = module.platform.aws_ssm_document.session_manager_preferences[0]
  id       = each.value
}
