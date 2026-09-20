# GCP DR HA and replication preparation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Follow the approved spec and local-only boundary.

**Goal:** Preserve AWS availability/private-network/manual-DR intent in GCP, with replication preparation that does not execute a PoC.
**Architecture:** Existing numbered Terraform modules, GCS bootstrap/dr states, Bastion-managed regional GKE, pre-published Artifact Registry images and OCI charts, native Cloud SQL external replication over VPN/PSA.
**Tech Stack:** Terraform 1.16 + hashicorp/google, Helm 3, Python stdlib + PyYAML in chart tests.
**Spec:** ../specs/2026-09-20-gcp-dr-ha-replication-design.md

## Global Constraints

- Edit only the existing feat/gcp-dr-pilot-light worktree. Do not revert other work. No cloud apply/API mutation, PoC, DB reads/writes, image publish, push, PR or merge.
- Keep NAT/public workload egress disabled, private GKE/API and current identity boundaries. No automatic promotion, DNS change or failback.
- Preserve AWS source files, state addresses, GCP two-state layout, explicit opt-in service creation, and data deletion protection.
- New DR data defaults support HA; existing Basic/Zonal PoC choices remain explicit and valid. Location/tier changes are migration, not automatic data transfer.
- Comments concise; readable Korean runbook. Tests use rendered resources or real Python behavior; cloud providers are mocked.

## Task 1: Data HA and instance-scoped replication monitoring

Ownership: gcp/modules/30-data/**, gcp/modules/60-observability/**, gcp/environments/dr/{25-service-variables.tf,30-modules.tf,outputs.tf,terraform.tfvars.example}, corresponding Terraform tests and new examples. Do not edit Python/chart files.

- [x] Add failing mock tests for REGIONAL SQL primary/replica, different zones, STANDARD_HA Redis, REGIONAL Filestore location and valid/invalid capacity, legacy explicit ZONAL/BASIC/BASIC_HDD, instance-scoped replica alerts.
- [x] Implement configurable sql_availability_type, secondary_zone, redis_tier. HA defaults REGIONAL/STANDARD_HA; secondary zone defaults another zone in the region. Use SQL location_preference and Redis location_id/alternative_location_id only as supported.
- [x] Support REGIONAL Filestore location=region. Capacity supports Seoul lower band 1024..9984 multiples of 256 and upper band 10240..102400 multiples of 2560; Basic rules remain. Keep deletion protection and NFS least privilege.
- [x] Add service_handoff.filestore_location while retaining filestore_zone compatibility. New chart consumer uses location first. Validate root and child input constraints consistently.
- [x] Add SQL-instance-scoped replication lag/stopped/missing telemetry alerts for replicas only, using verified Cloud Monitoring metric semantics. No promotion action. Preserve existing CPU alert and scope it to the instance. Configurable threshold if useful.
- [x] Update example defaults for new production DR and provide explicit old PoC override example. No enabled flags changed from false.
- [x] Run fmt, validate and affected mocked tests; report red/green evidence and resource migration risks.

## Task 2: Active app HA and regional storage handoff

Ownership: gcp/deployment/chart/**, gcp/scripts/service.py, gcp/tests/test_service.py, gcp/chart-tests/**, gcp/deployment/{dr,release}.json.example. Requires Task 1 location contract only; no Terraform edits.

- [x] Add failing render tests for HPA/PDB only when appEnabled, replicas omitted with HPA, explicit replicas when HPA off, zone/host spread, regional and legacy zone CSI handles; Python handoff/render tests.
- [x] Add autoscaling defaults enabled/min=2/max=6/CPU=70 and PDB minAvailable=1 per app. Preserve prepare (no workloads/HPA/PDB) and safe activation guards. HPA targets existing CPU requests; validate min/max and chart input types.
- [x] Zone maxSkew=1 DoNotSchedule with nodeTaintsPolicy=Honor, without minDomains or required zone affinity; hostname soft spreading. Document real outage behavior/limits later; do not promise immediate rescheduling.
- [x] Support filestore.location in generated values and CSI handle; accept legacy filestore.zone; reject another region/location mismatch in service.py. Keep stable PV identity/migration warning.
- [x] For regional location, reject Helm rendering below GKE 1.33.4-gke.1172000, the minimum in the specific GKE CSI support table. Test the previous/first supported builds and a later minor. Document conflicting generic Filestore page and require a later mount PoC.
- [x] New dr.json.example uses zones a,b,c and autoscaling on at activation. Existing explicitly configured 2-zone/standby behavior stays valid.
- [x] Bump local DR chart version for changed behavior; release examples must stay coherent. Render chart + run affected Python tests.

## Task 3: Offline replication preparation

Ownership: new gcp/scripts/replication.py, gcp/tests/test_replication.py, gcp/deployment/replication*.example and gcp/docs/replication*.md. No Terraform/chart changes.

- [x] Write tests first for a local evidence validator/request planner, no live cloud or database calls.
- [x] Validate project/instance/source identity, IPv4 in allowed AWS CIDRs, RDS DNS resolution evidence equals Terraform source host, ROW binlog, nonzero backups, sufficient retention, TLS trust, replication privileges, bidirectional VPN/PSA routes. Distinguish errors/warnings and unverified evidence.
- [x] Managed import does not require GTID=ON; dump-file path method requires GTID. Empty standalone primary cannot become a ready replica by a config flag. Reject activation/write actions altogether.
- [x] Generate documented SQL Admin verifyExternalSyncSettings and startExternalSync request files from non-secret input only when checks pass. No tokens/passwords/user data in artifacts. No --execute option. Use allowlisted fields; paths and SQL identifiers validated. Planner output is not evidence that replication runs.
- [x] Add source preflight SQL template (read-only) and operator instructions for RDS source setup separately; do not execute them. Include source endpoint failover IP refresh without automatic destructive replacement.
- [x] Document commit-ack-to-target-visible latency PoC (one monotonic observer, synthetic data, percentiles/errors/missing/checksum) but do not run it or claim measured seconds.
- [x] Run focused unit tests and write report.

## Task 4: Integration, operational documentation, final validation

Ownership: coordinator: gcp/docs/{runbook,design,network-and-modules,service-deployment,verification}.md, README links and new gcp/docs/aws-intent-and-dr-readiness.md. Shared plan/spec only coordinator.

- [x] Explain AWS intent → GCP resources; subnet is regional rather than one-per-AZ; HA in standby has continuing costs; Cloud CDN optional; artifact inventory/app-only reuse and release pinning.
- [x] Specify AWS VPN/RDS SG/source changes still performed in their AWS state by owner; this GCP branch does not automatically alter AWS. Provide exact CIDR direction requirements and PSA custom route relationships.
- [x] Add independent file replication/checksum + DB-reference consistency prerequisites, Redis/session policy, secrets version/CA refresh, single writer + failback steps. No unsupported automatic data migration claims.
- [x] State rollout sequence and before/after migration concerns for existing PoC. Add no-PoC status and links to primary docs.
- [x] Integrate task reviews, run full local validate.py including actual Helm render and mocked provider tests. Review complete diff. Leave local changes for user review; no PR or cloud operations.
