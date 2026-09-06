resource "aws_efs_file_system" "main" {
  encrypted = true

  performance_mode = var.efs_performance_mode
  throughput_mode  = var.efs_throughput_mode

  # 이해못해서 주석처리한 옵션
  # throughput_mode = "provisioned" 인 경우에만 provisioned_throughput_in_mibps 지정
  # provisioned_throughput_in_mibps = var.efs_throughput_mode == "provisioned" ? var.efs_provisioned_throughput_mibps : null

  # 자주 안 쓰는 이미지를 IA 로 내려 비용 절감, "재접근 시 자동 복귀" - prod와의 차이.
  lifecycle_policy {
    transition_to_ia = var.efs_transition_to_ia
  }
  lifecycle_policy {
    transition_to_primary_storage_class = "AFTER_1_ACCESS"
  }

  # 실수 삭제 방지. 진짜 지우려면 코드에서 이 블록을 먼저 제거해야 함
  lifecycle {
    prevent_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-efs"
  })
}

# AZ 별 Mount Target
# - private data 서브넷 3개(a/b/c)에 각 1개
# - 노드가 AZ 를 옮겨다녀도 같은 AZ 의 MT 에 붙어 통신

resource "aws_efs_mount_target" "main" {
  for_each = {
    for index, subnet_id in var.private_data_subnet_ids :
    tostring(index) => subnet_id
  }

  file_system_id  = aws_efs_file_system.main.id
  subnet_id       = each.value
  security_groups = [var.efs_security_group_id]
}

# =========================
# EFS Access Point
# - PVC/PV 에서 이 AP 를 참조해 마운트하면
#   AP 가 강제한 UID/GID/서브디렉터리로만 접근 가능
# - 여러 워크로드가 같은 EFS 를 공유할 때 격리 수단
# 참조용
/*
resource "aws_efs_access_point" "main" {
  file_system_id = aws_efs_file_system.main.id

  posix_user {
    uid = var.efs_access_point_uid
    gid = var.efs_access_point_gid
  }

  root_directory {
    path = var.efs_access_point_path

    creation_info {
      owner_uid   = var.efs_access_point_uid
      owner_gid   = var.efs_access_point_gid
      permissions = "0755"
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-efs-accesspoint"
  })
}

*/