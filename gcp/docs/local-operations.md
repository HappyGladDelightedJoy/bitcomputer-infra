# AWS 방식에 맞춘 GCP 로컬 실행

이 절차는 **VPN·Cloud SQL·DMS CDC를 이미 구축한 Pilot Light**에서 시작합니다. 기존 Terraform 모듈, GCS state, Bastion의 GKE 생성 코드, Argo CD bootstrap을 그대로 사용합니다. 초기 Pilot Light 생성과 데이터 동기화 검증은 [기존 런북](gitops-pilot-light.md)을 따릅니다.

이 도구의 로컬 테스트와 Terraform mock 테스트는 실제 배포 성공을 의미하지 않습니다. 최초 사용 시 실환경 리허설이 필요합니다. DB 승격, 앱 쓰기 허용, GitOps 병합, Route 53 전환은 사람이 결정합니다.

## 무엇이 달라지는가

| 단계 | AWS 운영과 공통인 부분 | GCP에서 남는 차이 |
| --- | --- | --- |
| 로컬 입력 | 한 번 준비한 입력을 반복 사용 | 기존 tfvars 경로와 적용 순서를 한 번 등록 |
| 인프라 | 단계별 plan 검토 후 저장된 plan apply | GCS backend와 실제 SQL 역할 확인 |
| 클러스터 | Terraform output으로 YAML 생성, Bastion 실행 | SSM 대신 IAP, eksctl 대신 기존 GKE 스크립트 |
| 권한 후속 적용 | 클러스터 생성 후 Terraform apply | GKE Workload Identity 연결 |
| GitOps | 초기 설치 후 선언된 설정으로 운영 | 직접 운영하는 Argo CD, Developer Connect Git proxy |
| 서비스 전환 | 검증 후 사람이 전환 | DMS 승격과 AWS 쓰기 통제 확인 필요 |

새 workflow나 별도의 state를 만들지 않습니다. Terraform 리소스 주소도 유지합니다. AWS 코드와 사용자 PC의 기존 tfvars·backend는 이 변경에서 수정하지 않습니다.

## 1. 로컬 준비를 한 번 등록

VS Code PowerShell에서 저장소 루트로 이동합니다. `python`, `terraform`, `gcloud`, `gh`가 PATH에 있어야 합니다. GCP 사용자 로그인·ADC, GitHub 읽기 인증과 IAP 권한도 필요합니다.

```powershell
Set-Location C:\work\HappyGladDelightedJoy\bitcomputer-infra
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
python -m pip install -r gcp/requirements.txt
```

`gcp/deployment/operations-inputs.json`은 기존 [운영 입력 안내](operational-inputs.md)에 따라 준비합니다. 프로젝트, state bucket, 도메인, 고정 Bastion 이미지, GKE 버전 등을 한 번 확정합니다. `local.json`에는 비밀값 대신 이 파일과 tfvars의 **경로·순서만** 저장합니다.

아래 파일명은 등록 예입니다. 지금 CDC를 정상 운영하는 데 사용한 **실제 파일 경로와 순서**로 바꿉니다. 비밀번호나 VPN PSK를 화면에 출력할 필요는 없습니다. 자동으로 읽히는 `terraform.tfvars`나 `*.auto.tfvars`도 빠짐없이 등록해야 합니다.

```powershell
$register = @(
  'gcp/scripts/local_inputs.py', 'register',
  '--var-file', 'C:/work/HappyGladDelightedJoy/bitcomputer-infra/gcp/environments/dr/terraform.tfvars',
  '--var-file', 'C:/work/HappyGladDelightedJoy/private/gcp-vpn-handoff.tfvars.json',
  '--var-file', 'C:/work/HappyGladDelightedJoy/private/gcp-vpn-secrets.tfvars',
  '--var-file', 'C:/work/HappyGladDelightedJoy/private/gcp-dms-source.tfvars',
  '--var-file', 'C:/work/HappyGladDelightedJoy/private/gcp-dms-secret.tfvars',
  '--var-file', 'C:/work/HappyGladDelightedJoy/bitcomputer-infra/gcp/deployment/dr/dms-replicating.tfvars.example'
)
python @register
if ($LASTEXITCODE -ne 0) { throw '입력 등록 실패' }
python gcp/scripts/local_inputs.py init
if ($LASTEXITCODE -ne 0) { throw 'backend 확인·초기화 실패' }
python gcp/scripts/local_inputs.py status
if ($LASTEXITCODE -ne 0) { throw '현재 상태 확인 실패' }
```

Terraform apply 및 IAP 전송·Bastion 실행은 표준 출력과 오류를 터미널에 실시간 표시합니다. plan/output의 JSON 캡처와 비공개 진단 파일은 유지합니다. Bastion 번들은 Python UTF-8과 unbuffered 출력을 사용하며 Python 3.11 문법을 지원합니다.

등록은 기존 파일을 덮어쓰지 않습니다. `init`은 지정 프로젝트의 bucket과 `gcp/dr` prefix를 사용하며, 이미 다른 backend에 연결돼 있으면 멈춥니다. 자동 state 이전은 없습니다. `status`의 `REPLICATING`은 SQL 역할 판별 결과이며 **CDC의 최신성·무손실을 보증하지 않습니다.** DMS 상태와 실제 복제 지연은 별도로 확인합니다.

## 2. 장애 전에 Git 연결·인증서 준비

```powershell
python gcp/scripts/local_inputs.py plan --stage connection
if ($LASTEXITCODE -ne 0) { throw 'connection plan 실패' }
```

출력된 plan 디렉터리의 `review.json`에서 리소스 주소와 변경 유형을 확인합니다. 상세 속성은 같은 디렉터리의 저장된 plan을 `terraform show`로 확인합니다. 상세 출력에는 민감값이 포함될 수 있으므로 촬영하지 않습니다. 다음 공통 apply 명령을 각 단계에서 사용합니다.

```powershell
$planDir = Read-Host '방금 생성·검토한 plan 디렉터리 전체 경로'
python gcp/scripts/local_inputs.py apply --plan-dir "$planDir" --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw 'apply 실패: 다음 단계로 진행하지 마세요' }
python gcp/scripts/local_inputs.py status
```

GCP 콘솔의 Developer Connect 연결에서 GitHub App 승인을 완료합니다. 인증용 DNS는 다음 도구로 먼저 검토한 뒤 등록합니다. zone ID와 AWS profile은 실제 값을 한 번 지정합니다. 계정과 공개 Hosted Zone을 확인하고, Terraform output의 인증 CNAME만 CREATE합니다. 기존 값이 같으면 재사용하고 다르면 덮어쓰지 않습니다. 서비스 트래픽 레코드는 변경하지 않습니다.

```powershell
$zoneId = Read-Host '해당 도메인의 Route 53 공개 Hosted Zone ID'
$awsProfile = 'clip-migration'
$certArgs = @('gcp/scripts/preparation.py', 'certificate', '--zone-id', $zoneId, '--aws-profile', $awsProfile)
python @certArgs
if ($LASTEXITCODE -ne 0) { throw '인증 준비 확인 실패: 출력 원인 확인' }
python @certArgs --execute --confirm-project kdt4-4
```

DNS 등록 후 발급이 진행 중이면 도구는 실패 상태로 멈추며 인증 레코드를 지우지 않습니다. Certificate Manager 발급 완료 후 같은 명령을 다시 실행합니다. ACTIVE가 확인돼야 인증서 준비 완료입니다. 이 사전 준비 명령에만 AWS STS 계정 조회가 필요하며 GCP 일반 plan/apply는 AWS에 의존하지 않습니다.

```powershell
python gcp/scripts/local_inputs.py plan --stage standby
if ($LASTEXITCODE -ne 0) { throw 'standby plan 실패' }
```

위 공통 apply를 실행한 뒤 Git proxy를 활성화·검증합니다.

```powershell
python gcp/scripts/local_inputs.py git-proxy --execute --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw 'Git proxy 검증 실패' }
```

이 단계에서는 GKE·Bastion·Redis·Filestore·서비스 글로벌 IP·Cloud Armor를 생성하지 않습니다. 인증서와 Git 연결만 사전 준비해 장애 중 외부 승인 절차를 줄입니다. `certificate_enabled`의 기본값은 false이므로 기존 사용자의 동작은 바뀌지 않습니다.

### 기존 Git proxy URI 오류에서 재개

Google provider 7.46.1은 `gitProxyUri`를 노출하지 않습니다. Terraform은 `google_project`로 조회한 숫자 project number를 사용하고, `git-proxy`가 Developer Connect의 실제 URI와 다시 대조합니다. project ID로 조립한 이전 output이 state에 남아 있으면 코드 업데이트만으로 검사가 통과하지 않습니다.

현재 `standby`까지 적용한 운영자는 최신 코드에서 `plan --stage standby`를 다시 실행하고 저장된 plan을 검토·apply합니다. 이 수정 자체는 project 조회와 output 갱신이며 연결/link 재생성을 요구하지 않습니다. 다른 변경이나 삭제·교체가 보이면 중단합니다. 이미 foundation 이상을 진행한 환경은 현재 stage를 유지해야 하며 standby로 되돌리지 않습니다. 이전 코드에서 만든 plan은 재사용하지 않습니다.

```powershell
$planText = (python gcp/scripts/local_inputs.py plan --stage standby) -join [Environment]::NewLine
if ($LASTEXITCODE -ne 0) { throw 'standby plan 실패' }
$planDir = [string](($planText | ConvertFrom-Json).plan_directory)
if ([string]::IsNullOrWhiteSpace($planDir)) { throw 'plan 경로가 없습니다' }
Get-Content -LiteralPath (Join-Path $planDir 'review.json')
```

검토 후 별도로 실행합니다.

```powershell
python gcp/scripts/local_inputs.py apply --plan-dir "$planDir" --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw 'output 갱신 apply 실패' }
python gcp/scripts/local_inputs.py git-proxy
if ($LASTEXITCODE -ne 0) { throw 'Git proxy 검증 실패' }
```

마지막 명령은 읽기 전용 검사입니다. 이미 활성화한 proxy를 다시 만들거나 승인할 필요가 없습니다. 아직 비활성인 신규 연결에만 기존 `--execute --confirm-project` 명령을 사용합니다.

## 3. 게시 실행 ID 두 개로 release 준비

기존 EMR `GCP DR artifacts`와 GitOps `GCP GitOps artifacts`의 **main / workflow_dispatch / publish=true 실행이 성공**한 뒤 실행 ID 두 개를 지정합니다. ID는 GitHub Actions 실행 URL의 `/actions/runs/숫자` 또는 아래 목록에서 확인합니다. push/PR 검사나 publish=false 실행에는 필요한 게시 Artifact가 없으므로 사용할 수 없습니다. 아직 게시한 적이 없다면 기존 workflow를 수동 실행합니다. 이 도구는 새 게시 실행·GitOps PR·병합을 하지 않습니다.

```powershell
gh run list --repo HappyGladDelightedJoy/bitcomputer-emr --workflow gcp-artifacts.yml --branch main --event workflow_dispatch --limit 10 --json databaseId,conclusion,headSha,createdAt
gh run list --repo HappyGladDelightedJoy/bitcomputer-gitops --workflow gcp-artifacts.yml --branch main --event workflow_dispatch --limit 10 --json databaseId,conclusion,headSha,createdAt
$appRun = Read-Host '사용할 EMR 게시 성공 실행 ID'
$platformRun = Read-Host '사용할 GitOps 게시 성공 실행 ID'
if ($appRun -notmatch '^[1-9][0-9]*$' -or $platformRun -notmatch '^[1-9][0-9]*$') { throw '숫자 실행 ID 두 개가 필요합니다' }
$prepareArgs = @('gcp/scripts/release_prepare.py', '--app-run', $appRun, '--platform-run', $platformRun, '--confirm-redis-tls')
python @prepareArgs
if ($LASTEXITCODE -ne 0) { throw '릴리스 자동 준비 실패' }
```

`gh`에는 두 저장소 Actions 읽기 권한이 필요합니다. 도구는 고정한 실행의 상태·workflow 경로·main branch·조직/저장소 numeric ID·source SHA를 확인하고, `gcp-dr-published-digests`와 `gcp-platform-published-digests`를 **Artifact ID로** 다운로드합니다. ZIP SHA-256을 확인하고 메모리에서 `published.json`만 읽습니다. 저장소 코드를 다운로드해 실행하거나 ZIP을 디스크에 풀지 않습니다. EMR receipt의 SHA는 선택한 실행의 SHA와 같아야 합니다.

이어서 기존 builder로 릴리스를 구성하고 실제 이미지 6개·차트 3개, 차트 immutable tags, GKE 버전, Bastion 이미지 READY를 확인합니다. 모두 통과한 뒤 `gcp/deployment/release.json`과 실행·Artifact 출처인 `release.sources.json`을 저장합니다. 같은 입력의 재실행은 재검증만 하며 기존 파일을 덮어쓰지 않습니다. 다른 릴리스/실행을 선택하면 중단합니다. 변경을 검토하려면 저장소 밖 비공개 디렉터리의 새 `--out` 경로를 사용하고, 이후 명령의 `--release`도 그 파일을 명시합니다. Artifact가 만료되면 승인한 버전을 기존 게시 workflow로 다시 게시·재사용한 새 성공 실행을 선택합니다. 가장 최신 실행을 자동 선택하지 않습니다.

`--confirm-redis-tls`는 해당 앱의 Redis AUTH/TLS 호환 검사를 확인했다는 뜻입니다. 이 도구가 앱 테스트·Pod pull 권한·실제 업무 성공을 대신하지 않습니다. 단계 6-4 촬영은 선택한 실행 ID·검증 요약·완료 경로만 보여주면 됩니다. DB/JWT 시크릿과 파일 복구는 다음 별도 단계입니다.

차트 세 개의 실제 digest도 선택한 게시 결과와 대조합니다. 릴리스와 출처 파일은 같은 잠금으로 보호하며 저장 직전·직후 내용을 확인합니다. 강제 종료로 `release.json.lock`이 남았다면 기록된 PID의 작업이 실행 중인지 확인합니다. 살아 있는 작업의 잠금은 지우지 말고, 종료가 확인된 경우에만 해당 로컬 잠금을 정리한 뒤 같은 실행 ID로 재시도합니다. 이는 Terraform state lock과 별개입니다.

### 기존 JSON을 이미 내려받은 경우

수동 JSON 경로도 호환을 위해 유지합니다. 아직 파일을 받지 않았다면 위 자동 준비만 실행하면 되며 아래를 중복 실행하지 않습니다. 이미 받은 경우 경로를 실제 파일로 바꿉니다.

```powershell
$releaseArgs = @(
  'gcp/scripts/release_inputs.py',
  '--profile', 'gcp/deployment/operations-inputs.json',
  '--app-receipt', 'C:/work/HappyGladDelightedJoy/private/app-publish.json',
  '--platform-receipt', 'C:/work/HappyGladDelightedJoy/private/platform-publish.json',
  '--out', 'gcp/deployment/release.json',
  '--confirm-redis-tls'
)
python @releaseArgs
if ($LASTEXITCODE -ne 0) { throw 'release 생성 실패' }
```

프로젝트·registry·digest·서비스 목록·동일 앱 SHA를 검사합니다. 앱 차트 버전은 게시 결과에서 읽습니다. 플랫폼 차트 버전은 기존 bootstrap이 지원하는 버전으로 제한합니다. `--confirm-redis-tls`는 게시한 앱의 Redis AUTH/TLS 호환 검사를 확인했다는 뜻입니다. 이어서 실제 존재 여부를 확인합니다.

```powershell
python gcp/scripts/preparation.py verify-release --release gcp/deployment/release.json
if ($LASTEXITCODE -ne 0) { throw '이미지·차트·GKE 버전·Bastion 이미지 사전 검사 실패' }
```

이미지 6개의 digest와 차트 3개 버전이 Artifact Registry에서 조회되는지 확인하며, 차트 저장소 immutable tags, GKE 생성 가능한 버전, 고정 Bastion 이미지 READY를 검사합니다. 실제 Pod pull 권한·앱 실행·이미지 서명 검증을 대신하지 않습니다. 릴리스 변경 시와 Failover 시작 직전 다시 검사합니다.

앱 DB 사용자, Secret Manager의 앱 설정, 파일 복구본과 GCP 배포용 GitHub 설정은 기존 사전 준비 절차를 따라야 합니다. 이 도구가 앱 비밀번호를 만들거나 기존 데이터를 복사하지 않습니다.

## 4. DR 선언 후 기반 리소스 apply

```powershell
python gcp/scripts/local_inputs.py plan --stage foundation
if ($LASTEXITCODE -ne 0) { throw 'foundation plan 실패' }
```

공통 apply를 실행합니다. Bastion·Redis·Filestore·진입점 준비 리소스를 생성합니다. 실제 SQL이 replica이면 그 상태를 유지합니다. 이 명령은 DMS를 승격하지 않습니다. GCP plan/apply는 AWS API와 AWS remote state 조회를 전제로 하지 않습니다.

Redis 생성 후 기존 GCP 앱 시크릿에 실제 AUTH·CA를 반영합니다. 사전에 `MYSQL_USER`, `MYSQL_PASSWORD`, `JWT_SECRET`을 Secret Manager의 `emr-platform-dr-app`에 준비해야 합니다. AWS처럼 운영자가 앱 값을 준비하고 ESO가 동기화합니다. GCP Terraform은 앱 시크릿 컨테이너/IAM을 관리합니다.

```powershell
python gcp/scripts/preparation.py redis-secret
if ($LASTEXITCODE -ne 0) { throw '앱 시크릿·Redis 준비 확인 실패' }
python gcp/scripts/preparation.py redis-secret --execute --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw 'Redis 시크릿 반영 실패' }
```

기존 JSON의 모든 필드를 보존하고 Redis 암호·CA 두 필드만 갱신합니다. 같으면 새 버전을 만들지 않습니다. 값은 stdout·진단 파일·CLI 인자로 내보내지 않고 stdin으로 전달합니다. 작업 중 다른 운영자는 같은 Secret을 변경하지 않아야 합니다. 적용 전후 버전을 확인하지만 Secret Manager의 add-version에는 이 도구가 사용하는 원자적 compare-and-swap이 없으므로 동시 쓰기를 자동 잠그지는 않습니다. 이미 앱이 실행 중이라면 환경변수 Secret 갱신 후 별도 rollout restart가 필요합니다.

## 5. 로컬 명령으로 Bastion에서 GKE 생성

```powershell
python gcp/scripts/bastion_operations.py cluster
if ($LASTEXITCODE -ne 0) { throw 'Bastion 실행 준비 실패' }
python gcp/scripts/bastion_operations.py cluster --execute --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw 'GKE 생성·플랫폼 검사 실패' }
```

첫 명령은 실행 내용을 출력합니다. 두 번째 명령은 Terraform output으로 cluster YAML을 만들고 IAP로 파일을 전달한 뒤 `cluster.py create` → `reconcile-scaling` → credentials → 플랫폼 smoke 순서로 실행합니다. 자동 확장은 YAML의 활성화 여부와 존별 최소/최대값을 적용하며, `resize`로 기존 노드 수를 강제로 줄이지 않습니다. 이미 같은 정책이면 조회만 합니다. 플랫폼·active smoke는 실제 자동 확장 정책도 확인합니다. Terraform tfvars·state·plan·로컬 인증 파일은 전달하지 않습니다. 이미 생성 중인 클러스터가 있으면 완료 상태를 확인한 뒤 재실행합니다.

## 6. 클러스터 권한 연결과 GitOps 초기 설치

```powershell
python gcp/scripts/local_inputs.py plan --stage cluster
if ($LASTEXITCODE -ne 0) { throw 'cluster plan 실패' }
```

공통 apply 후 검토할 GitOps YAML을 생성합니다.

```powershell
python gcp/scripts/bastion_operations.py render --release gcp/deployment/release.json
if ($LASTEXITCODE -ne 0) { throw 'GitOps 렌더 실패' }
```

출력 디렉터리의 8개 YAML을 GitOps 저장소의 같은 상대 경로로 반영하고 PR 검토·병합합니다. 이 단계는 `appEnabled=false`입니다. 도구가 PR이나 병합을 자동 실행하지 않습니다. 병합 후 검토한 main의 40자리 SHA를 사용합니다.

```powershell
$gitopsSha = Read-Host '검토·병합한 GitOps main의 40자리 SHA'
$bootstrapArgs = @(
  'gcp/scripts/bastion_operations.py', 'bootstrap',
  '--release', 'gcp/deployment/release.json',
  '--reviewed-gitops-sha', $gitopsSha,
  '--execute', '--confirm-project', 'kdt4-4'
)
python @bootstrapArgs
if ($LASTEXITCODE -ne 0) { throw 'GitOps 초기 설치 실패' }
```

실제 Developer Connect 링크·proxy 및 검토 SHA의 파일과 생성 결과가 같은지 확인한 뒤 실행합니다. 기존 root Application이 이미 있으면 기존 운영 상태를 확인하고 `bootstrap` 대신 `resume`을 사용합니다. 두 작업 모두 root가 검토 SHA를 읽고 필수 Application 및 root에서 발견한 자식·하위 Application이 `Synced/Healthy`가 될 때까지 최대 20분 기다립니다. 같은 Git 저장소·브랜치를 읽는 자식의 values revision도 확인하며 OCI 차트 버전은 Git SHA와 비교하지 않습니다. 이 대기는 `appEnabled=false`에서도 사용하며 앱 Deployment나 Gateway를 요구하지 않습니다. 실패하면 미완료 앱의 sync·health·operation·오류 condition 종류를 출력합니다. 구체적인 원문 오류는 해당 Application의 conditions에서 확인합니다. 제한 시간 초과는 bootstrap을 되돌리지 않으므로 원인을 해결한 후 `resume`으로 재확인합니다. Argo 인수 후 별도 Helm 명령으로 같은 앱을 수정하지 않습니다.

## 7. DB 승격·쓰기 승인 후 앱 활성화

기존 failover 런북에서 AWS 쓰기 차단 또는 재개 방지, 마지막 복제 시각과 RPO 판단, DMS 승격을 수행합니다. 실제 DMS가 COMPLETED이고 SQL이 독립 primary가 되어야 다음 단계가 가능합니다. 앱 DB 권한·필수 시크릿·파일 준비도 확인합니다.

```powershell
python gcp/scripts/local_inputs.py plan --stage delivery
if ($LASTEXITCODE -ne 0) { throw 'delivery plan 실패' }
```

공통 apply로 승격 후 SQL 백업 설정을 반영합니다. DMS가 승격하면서 백업을 이미 켜고 임의 시각을 지정할 수 있습니다. 승격 완료 뒤에는 백업 활성화와 선언된 UTC 18:00 복원만 허용하며, DB 사양·보존 기간·다른 SQL 속성 변경은 계속 차단합니다. 수동 plan 검사 도구도 같은 정책을 사용합니다. 이전에 생성한 plan은 재사용하지 않습니다.

### Filestore 디렉터리 준비

앱 활성화 전에 아래 명령을 실행합니다. Terraform handoff의 Filestore IP·공유 이름을 읽어 IAP로 Bastion에서 실행하므로 주소를 직접 입력하지 않습니다.

~~~powershell
python gcp/scripts/bastion_operations.py files --execute --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw '파일 준비 실패: 앱 활성화를 진행하지 마세요' }
~~~

GKE에는 ROOT_SQUASH가 적용되고 Bastion 고정 IP /32에만 NO_ROOT_SQUASH가 허용됩니다. 따라서 GKE의 root Job으로 mkdir/chown을 실행하면 Permission denied가 발생합니다. 권한 정책을 완화하지 말고 위 Bastion 명령을 사용합니다. Bastion 고정 이미지의 nfs-common·sudo·setpriv가 필요하며 런타임 인터넷 설치는 하지 않습니다.

도구는 certificates·images 두 디렉터리만 UID/GID 1000, 모드 0770으로 준비합니다. 하위 기존 파일에는 재귀 chown/chmod를 수행하지 않습니다. 심볼릭 링크는 거부하고 UID 1000으로 임시 파일 생성·삭제를 검사합니다. 명령 실패는 즉시 반환하며 마운트를 해제합니다. 성공 시 PASS를 출력합니다. 기존 이미지·PDF 복구는 별도이며 이 명령이 복구를 대신하지 않습니다.

실패한 일회성 Kubernetes Job은 complete 조건만 기다리면 Failed 이후에도 timeout까지 대기합니다. Job/Pod 상태·이벤트와 kubectl logs로 원인을 확인하고, 이 디렉터리 준비에는 Job을 재생성하지 않습니다.

앱 DB 사용자·권한과 Redis 시크릿까지 준비된 뒤 앱 쓰기 권한을 GCP에 부여하기로 결정하고 실행합니다.

```powershell
$activeArgs = @(
  'gcp/scripts/bastion_operations.py', 'render-active',
  '--release', 'gcp/deployment/release.json',
  '--confirm-project', 'kdt4-4', '--confirm-write-authority'
)
python @activeArgs
if ($LASTEXITCODE -ne 0) { throw '앱 활성화 values 생성 실패' }
```

생성된 `envs/gcp-dr/values.yaml`만 검토해 GitOps PR로 반영합니다. `appEnabled=true`가 되고 Argo CD가 동기화합니다. flag 확인은 사람의 판단 기록이며 실제 AWS 쓰기 차단을 수행하거나 보증하지 않습니다.

```powershell
python gcp/scripts/bastion_operations.py smoke --execute --confirm-project kdt4-4
if ($LASTEXITCODE -ne 0) { throw '서비스 구조 검사 실패' }
```

smoke는 root와 자식 Application 동기화를 먼저 기다린 뒤 Node·Deployment·PVC, 자동 확장 정책, 앱 ExternalSecret, Gateway Accepted/Programmed, HTTPRoute Accepted/ResolvedRefs를 확인합니다. 이어서 **로컬 PC**에서 GCP 글로벌 IP로 직접 연결하면서 실제 도메인을 TLS SNI·Host·Origin으로 사용해 `/` → `/login` 307, 로그인 페이지 200, Origin이 있는 `/api/csrf` 401을 검사합니다. TLS 검증은 끄지 않으며 DNS 전환 전에도 GCP만 검사합니다. Gateway의 실제 백엔드 target health 개별 조회 대신 이 HTTPS 경로로 기본 접근을 확인합니다. `--reviewed-gitops-sha`를 smoke에도 지정하면 root의 해당 commit 반영까지 기다립니다.

HTTP 검사만 다시 실행할 수도 있습니다.

```powershell
python gcp/scripts/service_health.py http
```

이 범위는 AWS smoke처럼 실제 계정 로그인·환자 저장·PDF 생성까지 자동 검사하지 않습니다. 사람이 실제 도메인을 GCP IP로 연결한 테스트 환경에서 로그인과 핵심 업무를 확인한 뒤 Route 53을 전환합니다. Argo가 원하는 Git commit을 읽었는지도 먼저 확인합니다. Healthy만으로 최신 commit 적용을 증명하지 않습니다.

서비스 DNS는 사람 승인 후 별도로 변경합니다. 기존 AWS 서비스 CNAME을 기록하고, 같은 이름의 GCP IP A 레코드로 DELETE+CREATE하는 Route 53 change batch를 검토합니다. 인증용 CNAME은 유지합니다. `scripts/route53_cutover.py`는 반대 방향인 Failback 전용이며 이 단계에서 호출하지 않습니다. Route 53 INSYNC와 실제 DNS 응답을 확인하고 기존 TTL에 따른 캐시 잔존을 고려합니다. GCP 서비스 운영 중 AWS prod Terraform의 CloudFront DNS 관리는 실행하지 않습니다. 되돌아온 AWS apply가 서비스 레코드를 되돌리거나 충돌시키지 않도록 Failback 절차에서 DNS 소유권과 state를 먼저 점검합니다.

## 재실행 규칙

- plan 이후 입력 파일·소스·plan 내용·DB 역할이 달라지면 apply를 중단합니다. 최신 상태로 다시 plan하고 검토합니다.
- 기존 VPN·DMS·네트워크 변경과 삭제·교체는 이 간소화 경로에서 차단합니다. 필요한 변경은 별도 검토합니다.
- 완료한 단계의 활성화 플래그를 되돌리는 실행은 차단합니다. 기존 수동 단계용 overlay를 추가로 섞지 않습니다.
- 원본 입력 파일과 진단 로그·plan은 로컬 비공개 자료입니다. Git 커밋·화면 촬영 대상으로 사용하지 않습니다.
- 인증, GitHub 승인, Secret 준비 등 첫 설치 작업과 반복 failover 단계를 구분합니다. 초기 준비를 끝내도 클러스터·스토리지 생성 시간은 그대로 필요합니다.

### 승격·DNS 확인 시 주의

- DMS 승격 명령에는 지원하지 않는 --async를 넣지 않습니다. 요청 후 describe로 DMS COMPLETED와 Cloud SQL RUNNABLE·CLOUD_SQL_INSTANCE·masterInstanceName 없음까지 확인합니다. 요청을 반복하지 않습니다.
- Route 53 INSYNC는 권한 DNS 반영 완료입니다. 이전 CloudFront CNAME TTL이 남아 있으면 재귀 DNS는 계속 이전 응답을 반환할 수 있습니다. 로컬 DNS 캐시 삭제가 1.1.1.1의 캐시까지 지우지는 않습니다.
- 이전 TTL 만료 후 GCP IP 응답과 일반 브라우저 업무 동작을 확인합니다. 강제 IP 매핑 테스트 브라우저와 구분하고 DNS 변경 요청을 반복하지 않습니다.
