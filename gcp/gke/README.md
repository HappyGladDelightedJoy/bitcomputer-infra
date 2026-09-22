# GKE 클러스터 설정

AWS의 `eksctl/cluster-prod.yaml`과 같은 역할로 `cluster-dr.yaml`을 관리한다.
이 YAML은 프로젝트 운영 스키마이며 eksctl·Config Connector·Kubernetes 리소스가 아니다.
`kubectl apply -f`로 클러스터를 만들지 않는다.

```text
로컬 Terraform apply → terraform output -json
cluster-dr.yaml의 로컬 사본 + Terraform output
  → handoff.py → build/cluster-dr.yaml
  → IAP로 Bastion에 전달
  → cluster.py → gcloud → GKE 생성
```

설정 변경은 템플릿에서, 환경별 project_id는 Git에서 제외되는
`cluster-dr.local.yaml`에서 관리한다. 출력 파일은 덮어쓰지 않는다.
네트워크·노드 서비스 계정·Bastion 주소는 Terraform 출력에서만 가져온다.
원본 state/전체 출력은 Bastion에 전달하지 않는다.

| 항목 | 이전 | 현재 |
|---|---|---|
| 설정 원본 | `deployment/dr.json.example` | `gke/cluster-dr.yaml` |
| 생성된 운영 설정 | `build/dr-config.json` | `build/cluster-dr.yaml` |
| 실행 | Python → gcloud | 동일. YAML을 읽어 기존 명령 생성 |
| AWS 대응 | JSON 중심 | YAML 템플릿 → output 반영 → Bastion 실행 |
| 추가 도구 | Python | Python + PyYAML 6.0.3 |

기존 JSON 운영 파일도 지원한다. 앱 이미지·Terraform state·IAM·네트워크·노드 정책은
이 변경으로 달라지지 않는다. Bastion 이미지 제작 시 PyYAML을 미리 포함하거나
검증한 wheel을 별도 전달해 오프라인 설치한다. 운영 VPC에서 PyPI에 접속하지 않는다.

`create`는 기존 클러스터를 검증하며 모든 설정을 자동 업데이트하는 명령이 아니다.
YAML 변경만으로 실행 중 클러스터가 바뀌지 않는다. strict Pilot Light에는 GKE가
없고 DR 선언 뒤 `create`한다. `standby`는 리허설 중 자동 확장을 끄고 노드를 0개로
낮추는 임시 기능이며, failback 완료 후에는 `delete`로 control plane까지 제거한다.
`activate`는 기존 클러스터를 YAML의 존별 노드 수와 자동 확장 범위로 복구한다.
기본값은 3개 존 × 1개이며 활성화 최대는 3개 존 × 3개다.

`cluster.provisioning`에 생성 버전, 필수 애드온, Gateway, 노드 이미지·디스크,
사설 endpoint·Shielded VM 정책과 시스템 로그 설정을 명시한다. 사설/인증 정책은
현재 DR 안전 기준과 다른 값을 거부한다. SYSTEM/NONE 외 앱 관측은 추가하지 않는다.
기존 JSON에 provisioning이 없으면 종전 기본 정책으로 읽는다.

정확한 생성 버전은 로컬 PC에서 다음 조회 후 채널 내 제공되는 값을 설정한다.
템플릿의 `version: null`은 미선택 상태이며 **신규 실제 생성은 차단**한다.
조회·기존 클러스터 재사용·활성화·대기에는 재생성이 필요하지 않다.

```sh
gcloud container get-server-config --project=PROJECT_ID --region=asia-northeast3 --format=json
```

`release_channel`은 생성 뒤 GKE 업그레이드 정책이며 생성 버전을 영구 고정하지 않는다.
생성 이후 업그레이드는 유지보수 계획과 GKE 지원 버전을 확인해 별도 진행한다.

실행 명령과 IAP 전송은 [런북](../docs/runbook.md)의 5~6절을 따른다.
