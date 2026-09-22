# GCP DR 운영 입력

`deployment/operations-inputs.json`은 팀 공용 GCP 프로젝트에 확정된 **비민감 운영값**과 아직 실환경 확인이 필요한 동적값을 분리한다. Terraform이 자동으로 읽는 파일은 아니며, PoC 이름·과거 VPN 주소·과거 RDS IP를 운영값으로 재사용하지 않기 위한 검토 기준이다. 암호, VPN PSK, 키, 토큰은 이 파일에 넣지 않는다.

## 현재 확정한 값

| 구분 | 값 | 근거 |
|---|---|---|
| GCP 프로젝트·리전 | `kdt4-4`, `asia-northeast3` | 팀 공용 DR 프로젝트 |
| 리소스·클러스터 이름 | `emr-platform-dr` | AWS의 `emr-platform-prod`와 같은 prefix, DR suffix |
| 운영자 | `user:ba019@bespin.email` | 현재 프로젝트 운영 계정 |
| Artifact Registry | `emr-images`, `emr-mirror`, `emr-charts` | 앱·외부 이미지·OCI Helm 차트 분리 |
| GCP 네트워크 | app `10.80.0.0/20`, Pod `10.84.0.0/14`, Service `10.88.0.0/20`, PSA `10.90.0.0/16`, master `172.20.0.0/28` | AWS `10.0.0.0/16`과 비중복 |
| AWS 허용 범위 | data subnet `10.0.20.0/24`, `10.0.21.0/24`, `10.0.22.0/24` | DB 복제에 필요한 최소 범위 |
| 서비스 도메인 | `www.bespin-global.cloud` | 수동 Route 53 전환 대상 |
| 데이터 | DB `bitcomputer`, MySQL `8.4`, GCP REGIONAL/HA 정책 | 현재 AWS prod와 GCP DR 설계 |
| Bastion 이미지 | `projects/kdt4-4/global/images/emr-platform-bastion-20260921-v1` | 격리 제작망에서 오프라인 bundle 검증·설치와 새 VM `check-system` 완료 |
| GKE 생성 버전 | `1.35.8-gke.1036000` | 2026-09-21 `asia-northeast3` Regular 기본 버전; 생성 직전 재확인 |
| GitHub 숫자 ID | org `322084619`, EMR `1353378773`, GitOps `1353378926` | 이름 변경 공격을 막는 WIF 조건 |

## 아직 실환경에서 채울 값

| 단계 | 필요한 값 | 값의 출처 |
|---|---|---|
| VPN | AWS VPN 외부 IP, 터널별 BGP /30·ASN | 양쪽 gateway 생성 후 출력 |
| 데이터 | 현재 RDS private IP, 전용 복제 사용자 | AWS state/DB 운영 확인 |
| 릴리스 | 앱·SQL proxy·ESO·Argo CD 이미지 digest | 검증 후 Artifact Registry 게시 결과 |
| 런타임 시크릿 | DB 사용자/암호, JWT, Redis 암호·CA | GCP Secret Manager의 `emr-platform-dr-app` |

준비 상태는 클라우드 호출 없이 확인한다.

```powershell
python gcp/scripts/operations_inputs.py --input gcp/deployment/operations-inputs.json status
```

Bootstrap 입력은 저장소 밖이나 `gcp/build/operator` 아래에 생성하고 검토한 뒤 사용한다. 출력 파일은 덮어쓰지 않는다.

```powershell
New-Item -ItemType Directory -Force gcp/build/operator | Out-Null
python gcp/scripts/operations_inputs.py --input gcp/deployment/operations-inputs.json render-bootstrap --output gcp/build/operator/bootstrap.tfvars.json
terraform -chdir=gcp/00-bootstrap plan -var-file=../build/operator/bootstrap.tfvars.json
```

`ready=true`는 해당 단계에 필요한 비민감 입력이 채워졌다는 의미다. 리소스가 현재 존재하거나 실제 서비스가 작동한다는 증거는 아니다. 현재 `foundation`과 `cluster` 입력은 준비됐고, VPN·데이터·릴리스는 동적값이 채워지기 전까지 `ready=false`다.

## 2026-09-21 실환경 확인

- `00-bootstrap` 47개 리소스를 적용하고 state를 `gs://kdt4-4-terraform-state/gcp/bootstrap/default.tfstate`로 이전했다. DR root는 별도 `gcp/dr` prefix를 사용한다.
- 운영 DR VPC와 분리된 제작망에서 `emr-platform-bastion-20260921-v1` 이미지를 만들었다. 임시 VM·disk 정리와 이미지 부팅 후 `check-system`을 확인했다.
- 과거 `emr-poc-0920-*` 리소스나 state 값은 운영 state로 import하거나 운영 입력으로 복사하지 않는다.
- GKE Regular 기본 버전 `1.35.8-gke.1036000`을 확인해 입력에 고정했다. 실제 생성 직전에 다시 조회한다.
- 적용 전 운영 Bootstrap plan은 47개 생성, 변경 0개, 삭제 0개였고 정책 검사를 통과했다. 민감하지 않은 최종 이미지 self-link만 운영 입력에 기록하고 access token·SSH 키·빌드 bundle은 저장소에 넣지 않는다.
- AWS CLI 자격 증명은 현재 로컬에 없어 RDS private IP와 새 VPN peer 값은 확인하지 못했다.
