# Bastion 이미지 준비

운영 VPC에서는 도구를 다운로드하지 않습니다. `bastion_image`에는 **검증한 이미지 한 개의 경로**를 넣습니다. `gcp/00-bootstrap`이 AWS `00-bootstrap` 처럼 DR 철거와 분리된 이미지 제작 VPC·subnet·IAM을 소유하고, `gcp/image-build/bastion.pkr.hcl`이 그 경계에서 임시 VM을 만들어 고정 Bastion 이미지를 생성합니다.

빌드 VPC는 운영 DR VPC와 peering·route·VPN을 만들지 않습니다. 기본 라우트·Cloud NAT·Private Google Access·VM 공인 IP도 없으며, IAP 대역의 TCP 22 인바운드만 임시 VM 전용 서비스 계정으로 허용합니다. 도구는 인터넷에서 받지 않고 Packer 실행 PC가 검증한 오프라인 bundle을 IAP 터널로 올립니다.

## 책임과 준비 조건

| 입력 | 운영자가 준비할 사항 |
| --- | --- |
| 기반 이미지 | Linux amd64 Debian/Ubuntu의 `projects/PROJECT/global/images/NAME` 경로. family/latest 금지. 이름 재사용·삭제를 제한하고 이미지 ID·생성 시각도 검토 기록에 보관 |
| 기반 OS 패키지 | Python **3.11 이상 정확한 패치 버전**, `google-guest-agent`, `google-compute-engine-oslogin`, `ca-certificates`, sudo·SSH·tar. PyYAML 6.0.3과 `nfs-common` 및 전이 의존성은 검토한 오프라인 패키지로 설치 |
| 빌드 네트워크 | `terraform output -json bastion_image_build`이 제공하는 bootstrap subnet·zone. Packer는 VM 공인 IP 없이 IAP TCP forwarding을 사용 |
| 빌드 인증 | Terraform이 만든 builder SA는 공식 Packer 빌더에 필요한 Compute·image·OS Login·IAP 역할을 갖고, 운영자는 키 없이 단기 가장. 별도 VM SA는 project role이 없으며 builder만 actAs 가능 |
| 실행 환경 | Packer 1.14 이상 2.0 미만의 승인된 정확한 버전과 체크섬을 작업 기록에 고정. googlecompute 플러그인은 레시피에서 **1.2.6** 고정. 실행 호스트의 Google API 접근 필요 |
| 출력 | 존재하지 않는 고유 이미지 이름. 이미지에 사용자 ADC·SA JSON 키·SSH 개인키·kubeconfig·로그인 캐시가 없어야 함 |

기반 이미지는 정확한 이미지 이름으로 고정합니다. PyYAML wheel과 `nfs-common`·`libevent-core-2.1-7`을 포함한 Debian 패키지 폐쇄 집합은 승인된 저장소의 서명과 해시를 검토한 뒤 bundle에 넣습니다. 이 레시피는 `apt`, `pip`, `curl`, `gcloud components install`을 실행하지 않습니다. 패키지가 빠졌거나 버전이 다르면 빌드를 실패시킵니다.

빌드 VM의 메타데이터 서비스는 GCE 특수 경로이며 일반 인터넷 egress가 아닙니다. Packer 실행 주체, 임시 빌드 VM, 런타임 Bastion의 서비스 계정은 모두 분리됩니다. Terraform과 Packer는 서비스 계정 JSON 키나 SSH 개인키를 만들거나 저장하지 않습니다.

Packer가 이름이 매번 바뀌는 임시 VM을 생성한 뒤 IAP·OS Login으로 접속하므로 builder SA의 Packer 관리형 역할은 project 범위입니다. 이 예외는 `*-image-builder` 서비스 계정에만 허용하고, IAP 권한은 `destination.port == 22` 조건을 강제합니다. 일반 사용자·그룹이나 다른 서비스 계정의 project 범위 OS Login/IAP 권한은 plan 정책 검사에서 거부합니다. 임시 VM에 연결하는 별도 VM SA에는 project role을 부여하지 않습니다.

## 검증한 오프라인 묶음

1. 별도 준비 호스트에서 공식 배포 파일과 게시된 체크섬/서명을 검증합니다. Linux amd64용 Google Cloud SDK와 **같은 SDK 릴리스의 gke-gcloud-auth-plugin 구성 요소**, kubectl, Helm 3를 준비합니다. SDK 구성 요소 설치가 필요하면 이 준비 단계에서 끝냅니다. kubectl 버전은 선택한 GKE 버전과 지원 범위가 맞아야 합니다.
2. 다음 구조를 만듭니다. SDK는 `bin/gcloud` 한 파일이 아니라 필요한 `lib`, 구성 요소 메타데이터 등을 포함한 완전한 디렉터리입니다. SDK 내부 Python 대신 기반 이미지의 `/usr/bin/python3`를 사용합니다. 심볼릭 링크는 검토한 실제 파일로 정규화하며 모든 일반 파일의 해시를 기록합니다.

   ```text
   reviewed-bundle/
     google-cloud-sdk/bin/gcloud
     google-cloud-sdk/bin/gke-gcloud-auth-plugin
     google-cloud-sdk/lib/...  (나머지 SDK 파일 전체)
     kubectl
     helm
     offline/python/PyYAML-6.0.3-....whl
     offline/deb/libevent-core-2.1-7_....deb
     offline/deb/nfs-common_....deb
     offline/deb/...  (nfs-common의 나머지 검토한 의존성)
   reviewed-manifest.json     (묶음 디렉터리 밖)
   ```

3. `image-build/manifest.example.json`을 복사하고 **모든** `REPLACE_...`를 실제 값으로 교체합니다. `offline_packages`에는 검토한 wheel과 Debian 패키지를 모두 열거합니다. 예제는 실행 가능한 잠금 파일이 아니며 임의의 유효한 해시를 제공하지 않습니다. `versions`에는 실행 결과 그대로 gcloud·Python은 `X.Y.Z`, plugin은 실제 build suffix를 포함한 값, kubectl·Helm은 `vX.Y.Z`를 기록합니다. `os_packages`는 완성 이미지에서 기대하는 정확한 `dpkg` 버전입니다.
4. `files`에는 SDK 내부 파일을 포함해 **전체** 상대 경로 → 소문자 SHA256 매핑을 넣습니다. 다음 코드는 사전 검증한 바이트의 목록 생성만 하며, 출처 검증을 대신하지 않습니다. 원본 다운로드 URL·체크섬/서명 검토 기록은 별도 보관하고 완성된 manifest를 함께 승인합니다.

   ```sh
   python3 - /absolute/path/reviewed-bundle <<'PY'
   import hashlib, json, pathlib, sys
   root = pathlib.Path(sys.argv[1])
   files = {}
   for path in sorted(root.rglob('*')):
       if path.is_symlink():
           raise SystemExit(f'링크를 정규화한 뒤 재검토하세요: {path}')
       if path.is_file():
           with path.open('rb') as stream:
               files[path.relative_to(root).as_posix()] = hashlib.file_digest(stream, 'sha256').hexdigest()
   print(json.dumps(files, indent=2))
   PY
   ```

5. 로컬에서 **실행 파일을 실행하지 않는** 검사를 수행합니다. 파일 변조·누락·추가 파일·경로 이탈·링크·필수 도구 누락·잘못된 버전 형식이면 중지합니다. manifest도 검토 대상이므로 공격자가 묶음과 manifest를 함께 바꾸지 못하게 저장합니다.

   ```sh
   python3 gcp/image-build/bundle.py verify \
     --bundle /absolute/path/reviewed-bundle \
     --manifest /absolute/path/reviewed-manifest.json
   ```

## Bootstrap 제작망에서 빌드

Bootstrap apply 전 `bastion_image_build_operators`에 실제 user/group principal을 넣습니다. 이 값이 비어 있으면 project 관리자 외에 builder SA를 가장할 주체가 없습니다. apply 후 output을 보고 `image-build/build.pkrvars.hcl.example`을 저장소 밖으로 복사해 project·zone·subnet·VM SA와 OS Login 입력을 채웁니다. `source_image`는 manifest와 정확히 같아야 합니다. builder SA의 access token은 파일에 저장하지 않고 환경 변수로만 전달합니다.

```powershell
$build = terraform -chdir=gcp/00-bootstrap output -json bastion_image_build | ConvertFrom-Json
$build | Format-List
$env:PKR_VAR_builder_access_token = (gcloud auth print-access-token `
  --impersonate-service-account=$build.builder_service_account).Trim()
```

OS Login용 별도 SSH 키를 만들고 공개키만 1시간 TTL로 운영자 프로필에 등록합니다. `gcloud compute os-login describe-profile`의 POSIX username과 개인키 경로를 pkrvars에 넣습니다. Packer의 Compute API는 builder SA 단기 token을 사용하고, IAP 터널과 SSH는 운영자 OS Login identity를 사용합니다. 개인키와 token은 저장소·manifest·이미지에 넣지 않습니다.

로컬 gcloud·Packer는 Google API와 IAP 서비스에 접속할 수 있어야 하지만, 이 경로는 빌드 VPC나 운영 DR VPC에 인터넷 egress를 추가하지 않습니다. `packer init`의 플러그인 다운로드도 제작 PC에서만 수행합니다.

```sh
packer init gcp/image-build/bastion.pkr.hcl
packer fmt -check gcp/image-build/bastion.pkr.hcl
packer validate -var-file=/absolute/path/build.pkrvars.hcl gcp/image-build/bastion.pkr.hcl
# 아래 명령만 실제 GCE 임시 VM/디스크 및 커스텀 이미지를 생성하며 비용이 발생합니다.
packer build -var-file=/absolute/path/build.pkrvars.hcl gcp/image-build/bastion.pkr.hcl
```

빌드 성공·실패와 관계없이 등록한 OS Login 키를 fingerprint로 제거하고 로컬 개인키도 삭제합니다. access token 환경 변수도 즉시 지웁니다.

파일은 SSH로 전달되고 VM에서 다시 전부 SHA256을 확인한 뒤 `/opt/bastion-tools`에 설치합니다. `/usr/local/bin`에 명령을 노출하고 gcloud는 시스템 Python으로 실행합니다. 검증은 정확한 도구 버전·Python·PyYAML·OS 패키지 버전과 `mount.nfs -V`를 확인합니다. root 설치 후 Packer의 OS Login 사용자로 같은 검사를 다시 실행합니다. 하나라도 실패하면 이미지 생성 단계로 진행하지 않습니다. `/usr/local/share/bastion-image/manifest.json`과 `bundle.py`는 이미지에 남고 업로드 임시 디렉터리는 제거됩니다.

완료 후 `bastion-build-manifest.json`, 원본 manifest의 SHA256, 기반 이미지 ID, Packer/플러그인 버전, 소스 커밋, 빌드 로그를 함께 보관합니다. 출력 이미지는 `projects/BUILD_PROJECT/global/images/IMAGE_NAME`이며 Terraform이 만들거나 삭제하지 않습니다. 이는 입력·버전·내용을 고정한 반복 가능한 절차이며 GCE 디스크의 바이트 단위 동일성을 보장하지는 않습니다.

Packer는 성공 시 임시 VM·disk를 제거하고, VM에는 1시간 최대 수명과 `DELETE` 종료 정책을 두었습니다. 실패 시에도 Packer 기본 cleanup을 사용하며, 실행 중단 후에는 `bastion-image-build` 이름/라벨의 임시 instance·disk가 남지 않았는지 확인합니다. 완성 image는 bootstrap state가 소유하지 않으므로 DR state 철거와 함께 삭제되지 않습니다.

## 배포 전 실제 이미지 검증과 적용

새 이미지의 임시 테스트 VM에서 OS Login 일반 사용자로 아래 검사를 수행합니다. 버전 검사는 빌드 때 실행되지만 **새 VM 부팅·IAP·GKE 연결 성공을 대신하지 않습니다**.

```sh
python3 /usr/local/share/bastion-image/bundle.py check-system \
  --manifest /usr/local/share/bastion-image/manifest.json
gcloud container clusters create --help
```

IAP SSH, 런타임 SA 메타데이터 인증, GKE 인증 plugin, Private Google Access, 실제 Filestore NFSv3 마운트는 별도 테스트 환경에서 확인합니다. 이미지와 사용자 홈에 인증 캐시/키/kubeconfig가 없는지도 검사합니다. 다른 프로젝트에서 쓸 때 필요한 이미지 읽기 권한을 미리 부여합니다.

승인한 경로를 `environments/dr/terraform.tfvars`의 `bastion_image`에 넣습니다. 교체 plan에서 Bastion 교체가 나오면 작업 파일을 GCS/로컬에 보관하고, 교체 후 handoff와 GKE authorized networks의 Bastion IP를 다시 확인합니다. GKE 노드의 `COS_CONTAINERD` 이미지는 별개이며 AWS AMI ID를 GCE 이미지로 사용할 수 없습니다.

공식 자료: [Packer Google Compute builder](https://developer.hashicorp.com/packer/integrations/hashicorp/googlecompute/latest/components/builder/googlecompute), [Google Cloud CLI 설치](https://docs.cloud.google.com/sdk/docs/install), [GKE 클라이언트 인증](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cluster-access-for-kubectl), [OS Login](https://docs.cloud.google.com/compute/docs/oslogin/set-up-oslogin).
