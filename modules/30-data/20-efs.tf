# 애플리케이션 원본 이미지 저장소 (ReadWriteMany)
#
# 여러 노드/AZ의 Spring과 flask-radiology가 original/·overlay/를 함께 읽고
# 쓰도록 EFS(ReadWriteMany)를 사용한다. 단일 노드에 연결되는 EBS와 접근 범위가 다르다. 용량이 작아
# (X-ray 원본 1장 46KB) 단가 차이는 이 규모에서 무의미하다.
resource "aws_efs_file_system" "main" {
  encrypted        = true
  performance_mode = var.efs_performance_mode

  # 트래픽이 예측 불가능한 소규모 워크로드라 처리량을 미리 프로비저닝하지 않고
  # elastic으로 맡긴다.
  throughput_mode = var.efs_throughput_mode

  lifecycle_policy {
    transition_to_ia = var.efs_transition_to_ia
  }

  lifecycle_policy {
    transition_to_primary_storage_class = "AFTER_1_ACCESS"
  }

  lifecycle {
    prevent_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-efs"
  })
}

resource "aws_efs_mount_target" "main" {
  # Subnet ID는 첫 apply 전에는 unknown이다. AZ 순서가 고정된 목록의 인덱스를
  # 키로 사용해야 VPC와 EFS를 같은 최초 plan/apply에서 생성할 수 있다.
  for_each = { for index, subnet_id in var.private_data_subnet_ids : tostring(index) => subnet_id }

  file_system_id  = aws_efs_file_system.main.id
  subnet_id       = each.value
  security_groups = [var.efs_security_group_id]
}


# Failback 파일 복사는 EFS 루트의 고정 경로에 쓰고, Kubernetes는 같은 경로를
# access point로 마운트한다. 동적 provisioner의 임의 디렉터리에 의존하지 않는다.
resource "aws_efs_access_point" "failback" {
  for_each       = toset(["images", "certificates"])
  file_system_id = aws_efs_file_system.main.id

  posix_user {
    uid = 1000
    gid = 1000
  }

  root_directory {
    path = "/${each.key}"
    creation_info {
      owner_uid   = 1000
      owner_gid   = 1000
      permissions = "0755"
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-${each.key}"
  })
}
