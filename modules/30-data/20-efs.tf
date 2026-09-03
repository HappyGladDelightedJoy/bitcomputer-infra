# 애플리케이션 원본 이미지 저장소 (ReadWriteMany)
#
# EBS(ReadWriteOnce)로는 Spring이 쓰는 original/과 flask-radiology가 쓰는
# overlay/를 같은 디렉터리 트리에서 동시에 쓸 수 없다. 용량이 작아
# (X-ray 원본 1장 46KB) 단가 차이는 이 규모에서 무의미하다.
resource "aws_efs_file_system" "main" {
  encrypted        = true
  performance_mode = "generalPurpose"

  # 트래픽이 예측 불가능한 소규모 워크로드라 처리량을 미리 프로비저닝하지 않고
  # elastic으로 맡긴다.
  throughput_mode = "elastic"

  lifecycle_policy {
    transition_to_ia = var.efs_transition_to_ia
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-efs"
  })
}

resource "aws_efs_mount_target" "main" {
  for_each = toset(var.private_data_subnet_ids)

  file_system_id  = aws_efs_file_system.main.id
  subnet_id       = each.value
  security_groups = [var.data_sg_id]
}
