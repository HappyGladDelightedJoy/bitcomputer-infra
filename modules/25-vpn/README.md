# GCP HA VPN 연결

`enabled=false`가 기본입니다. prod VPC와 RDS는 그대로 두고 VGW 1개, GCP interface별 Customer Gateway/VPN 연결 2개, IKEv2 터널 4개를 만듭니다. TGW 없이 연결하므로 ECMP 부하 분산은 하지 않습니다.

- `peer_interfaces`: 먼저 만든 GCP HA gateway의 0·1 public IP. VPN 종단 IP이며 워크로드 인터넷 egress를 여는 주소가 아닙니다.
- `remote_cidrs`: 반환 경로를 둘 RFC1918 CIDR. prod에서는 Cloud SQL PSA 범위를 data route table에만 적용합니다.
- `shared_secrets`: 터널 이름별 PSK. Git에 넣지 않는 tfvars와 접근 통제된 state에서 관리합니다.
- `gcp_handoff`: GCP peer IP와 BGP 설정. PSK는 포함하지 않습니다.

`environments/prod/32-gcp-vpn.tf`가 연결합니다. RDS SG의 별도 규칙은 PSA → TCP 3306만 허용합니다. `private_app_subnet_cidrs`를 늘리지 않으므로 Redis/MQ/EFS 허용 대상은 바뀌지 않습니다.

적용 순서와 실제 복제는 [AWS–GCP 복제 런북](../../gcp/docs/aws-gcp-replication-poc.md)을 따릅니다.
