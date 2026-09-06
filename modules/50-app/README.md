# 50-app

AWS 측 앱 전용 권한을 관리한다. Kubernetes 리소스는 GitOps가 소유한다.

`enable_app_s3_access=false`, `workload_s3_access={}`가 기본이다. 현재 GitOps는
X-ray 가중치를 이미지에서 복사하고 결과를 EFS에 저장하므로 S3 권한을 자동 부여하지 않는다.

클러스터/OIDC 생성 후 필요한 namespace, ServiceAccount, read_prefixes/write_prefixes를
넣는다. 각 역할은 정확한 sub와 sts.amazonaws.com aud에만 신뢰를 부여한다.
ListBucket/GetObject/PutObject도 지정 prefix로 제한하고 DeleteObject는 부여하지 않는다.
출력의 role_arn과 ServiceAccount 이름을 GitOps에 연결해야 실제 Pod에서 사용할 수 있다.

[입력 예시와 GitOps 인계](../../docs/2026-09-06-data-completion.md#s3-소비자가-생길-때의-gitops-연결)
