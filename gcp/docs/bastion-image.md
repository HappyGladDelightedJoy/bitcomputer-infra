# Bastion 이미지 준비

운영 VPC에서는 설치 프로그램을 인터넷에서 내려받지 않습니다. `bastion_image`에는 `.../images/family/...` 대신 검증한 **이미지 한 개의 경로**를 넣습니다. Terraform은 이미지 빌드나 도구 다운로드를 수행하지 않습니다.

## 이미지에 포함할 항목

| 항목 | 용도 |
| --- | --- |
| 지원되는 Debian/Ubuntu 계열 OS, Google guest environment·OS Login | IAP SSH, 메타데이터 자격 증명 |
| Google Cloud CLI | GKE 생성·노드 관리, Artifact Registry/GCS 접근 |
| `gke-gcloud-auth-plugin` | kubectl의 GKE 인증 |
| kubectl | 선택한 GKE 버전과 지원 범위 안의 클라이언트 |
| Helm 3 | Artifact Registry OCI 차트 설치 |
| Python 3.11 이상 | 저장소 운영 스크립트, 추가 pip 패키지는 없음 |
| `nfs-common` (Debian/Ubuntu) | Filestore NFSv3 마운트의 `mount.nfs`; 불변 이미지에 미리 설치 |
| tar, gzip, CA 인증서, 필요 시 MySQL/Redis 클라이언트 | 파일 전달·TLS 연결 점검 |

도구마다 버전·배포 파일 SHA256을 이미지 빌드 기록에 남깁니다. gcloud는 `clusters create`의 private endpoint / authorized networks 옵션을 지원하는 버전이어야 합니다. `nfs-common`은 이미지 제작 중 설치하며 인터넷이 차단된 운영 VPC에서 런타임에 설치하지 않습니다. node OS 이미지는 이 Bastion 이미지와 별개인 GKE `COS_CONTAINERD`입니다.

## 준비 방법

기존에 승인된 커스텀 이미지가 있으면 도구와 OS Login을 확인한 뒤 그 이미지 경로를 재사용합니다. 없다면 운영망과 분리한 이미지 제작 환경에서 아래 절차를 한 번 수행합니다.

1. 인터넷이 있는 제작 환경에서 Linux amd64용 도구·의존 패키지를 공식 배포처에서 받아 버전/해시를 검증합니다. 운영 VM에서 `curl ... | sh`, `apt update`, `gcloud components install`을 실행하는 절차로 바꾸지 않습니다.
2. Google guest environment가 있는 OS의 제작용 VM 또는 디스크에 도구를 설치합니다. 인터넷을 전혀 쓰지 않는 제작 VM이라면 검증한 파일을 IAP SCP나 별도 부착 디스크로 전달하고 오프라인으로 설치합니다. CLI가 실행 중에 추가 패키지를 요청하지 않는지 확인합니다.
3. 아래 명령을 실제 이미지에서 실행하고, 일반 OS Login 사용자의 PATH에서도 실행되는지 확인합니다.

   ```sh
   python3 --version
   gcloud version
   gke-gcloud-auth-plugin --version
   kubectl version --client
   helm version --short
   command -v mount.nfs
   gcloud container clusters create --help
   ```

4. 사용자 ADC·서비스 계정 JSON 키·로그인 캐시·SSH 개인키·kubeconfig를 이미지에 포함하지 않습니다. 런타임 gcloud 인증은 Bastion에 연결된 서비스 계정으로 받습니다.
5. 제작 VM을 중지하고 디스크에서 이름이 고정된 커스텀 이미지를 생성합니다. 예: `projects/PROJECT_ID/global/images/emr-dr-bastion-YYYYMMDD-v1`. 프로젝트가 다르면 대상 프로젝트의 Compute Engine 서비스 에이전트에 이미지 읽기 권한이 필요합니다.
6. 이 경로를 `environments/dr/terraform.tfvars`의 `bastion_image`에 넣습니다. 이미지 교체 plan에 Bastion 교체가 나오면 작업 파일을 GCS/로컬에 보관하고, 교체 후 handoff와 GKE authorized networks의 Bastion IP를 다시 확인합니다.

이미지 제작 환경과 이미지는 이 브랜치의 두 Terraform root가 자동 관리하지 않습니다. 기존 AWS AMI를 GCE 이미지로 지정할 수 없으며, 실행 파일도 Windows용 대신 Linux용을 준비해야 합니다.

공식 자료: [Google Cloud CLI 설치](https://docs.cloud.google.com/sdk/docs/install), [GKE 클라이언트 인증](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-access-for-kubectl), [커스텀 이미지 생성](https://docs.cloud.google.com/compute/docs/images/create-custom), [OS Login 설정](https://docs.cloud.google.com/compute/docs/oslogin/set-up-oslogin).
