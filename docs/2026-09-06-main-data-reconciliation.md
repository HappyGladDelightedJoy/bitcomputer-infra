# Concurrent main data integration reconciliation

This merge reconciles selected `feat/dev-layers` commit `9a2b31e` with concurrent
main commit `4e6ad6b` (PR #12). It preserves the selected branch's resource
addresses, deployed names, dev/prod defaults, service-specific security groups,
cluster-phase switches and handoff contract. No AWS operation or state migration
was performed. Git history reconciliation does not reconcile live Terraform state.

## Compatible main interfaces

Both environment roots now forward `rds_parameter_group_family`, `rds_db_name`,
`rds_master_username`, `rds_master_user_secret_kms_key_id`, `efs_performance_mode`
and `efs_throughput_mode`. The module accepts main callers that omit the unused
legacy `vpc_id` input. Subnet ID validation and RabbitMQ 4.2/m7g validation are
retained from main, with the latter conditional on the engine version.

The prod example includes main's explicit `8.4.11` / `mysql8.4` profile. The
existing engine default remains `8.4`; copying the example explicitly opts into
the patch version. Region availability and upgrade behavior must be checked in a
separately authorized live plan. Family and engine major/minor must match. The
historical parameter-group name retains its `mysql84` suffix even if a different
family is explicitly selected; changing family still needs replacement review.

The new module outputs preserve main's interfaces: `rds_endpoint`, `rds_db_name`,
`rds_kms_key_arn`, `efs_dns_name`, `s3_logs_bucket_id`, `s3_logs_bucket_arn`,
`s3_logs_bucket_domain_name`, `s3_xray_bucket_id`, `s3_xray_bucket_arn`,
`redis_replication_group_id`, `mq_amqp_endpoints`, `mq_master_secret_arn` and
`backup_plan_arn`. Existing outputs are unchanged. MQ's new output remains a
list of per-instance endpoint lists; the existing `mq_amqps_endpoint` remains a
hostname. The logs ARN alias also waits for the delivery bucket policy.
These are module interfaces; the root's established output whitelist/handoff
schema is unchanged.

## Differences from main and why they remain

| Area | Main `4e6ad6b` | Reconciled behavior |
|---|---|---|
| RDS subnet group name | `<prefix>-rds-subnet-group` | Keep `<prefix>-rds`; avoid replacing the selected branch's subnet group. |
| RDS parameter group name | `<prefix>-rds-pg` | Keep `<prefix>-rds-mysql84`; family becomes configurable. |
| RDS log addresses | `rds_error`, `rds_slowquery` | Keep `rds["error"]`, `rds["slowquery"]` and the root's existing log-import contract. Same service log names and retention capability. |
| DB identity | Configurable, defaults `bitcomputer` / `admin` | Configurable, defaults `bitcomputer` / `emr_admin`; avoid a username-triggered replacement. Changing DB name also requires adapting the loader/app/handoff consumer. |
| RDS password secret | Storage CMK always reused for the secret | Null defaults to the existing AWS-managed secret key. Set `rds_master_user_secret_kms_key_id` explicitly to use a CMK (including the storage key). The `rds_kms_key_arn` alias describes storage only. Existing secret encryption changes need separate migration review. |
| RDS topology/deletion | Multi-AZ and deletion protection hard-coded true | Preserve configurable dev Single-AZ/prod Multi-AZ and existing protection switches; `prevent_destroy`, encrypted storage, private access, final snapshot and deferred apply remain. |
| Final RDS snapshot | Fixed `<prefix>-rds-final` | Keep timestamped name and existing ignore_changes, avoiding snapshot name collisions and recurring diffs. |
| EFS | Configurable performance/throughput; provisioned throughput commented out | Same defaults and configurable `generalPurpose`/`maxIO`, `elastic`/`bursting`; reject unsupported provisioned configuration and maxIO+elastic early. Keep encrypted storage, IA/re-access policies, indexed mount targets, dedicated SG and prevent_destroy. CSI still owns access points. |
| Redis subnet group | `<prefix>-redis-subnet-group` | Keep `<prefix>-redis`. |
| Redis replica default | 2 replicas (3 nodes) | Keep prod 1 replica (2 nodes), dev 0; retain snapshot/maintenance settings, at-rest encryption and the current app's non-TLS connection contract. Main's explicit auto-minor-upgrade/deferred-apply settings are included. |
| Redis log retention input | Declared but only referenced inside commented-out resources | Not introduced as a misleading no-op input. No active Redis log resource/interface is lost. |
| MQ broker/admin names | `<prefix>-rabbitmq` / `admin` | Keep `<prefix>-mq` / `emradmin`, existing secret names/password flow, AWS-owned encryption, maintenance/general logs and deletion protection. Retention still uses the actual broker log group's explicit import. |
| S3 | New `30-s3-log.tf` / `30-s3-xray.tf`, additional Purpose tags, different lifecycle rule IDs | Keep one resource set in `30-log-s3.tf` / `35-xray-s3.tf`, existing names/tags/rule IDs, versioning, AES256, private access, prevent_destroy and ALB/CloudFront delivery policies. Duplicate auto-added files are removed. |
| S3 retention | Logs IA 30 / Glacier 90 / expire 365; X-ray previous versions 90 | Preserve logs IA 30 / no Glacier / expire 90 and X-ray previous versions 30. Main's longer profile remains available through inputs. Current X-ray objects do not expire. Versioning dependencies and minimum-storage validations remain. |
| Backup names | `<prefix>-vault`, `<prefix>-plan`, `<prefix>-backup-role` | Keep `<prefix>`, `<prefix>-backup-plan`, `<prefix>-backup`. |
| Backup selection | `main` selects tagged EBS only | Keep `main` selecting explicit RDS/EFS ARNs and separate `ebs` selecting the current account/region volumes AND environment tag. This retains main's EBS capability plus existing database/filesystem protection. |
| Backup retention/restore | 30 days; restore attachment commented out | Keep 7-day default, configurable schedule/windows/retention and separate active restore role. The 30-day profile remains supported. |
| Terraform/provider locks | AWS 6.62.0, random 3.9.0, random `>=3.6.0,<4.0.0` | Same versions. Keep semantically equivalent `~>3.6` and the selected branch's additional verified Windows hashes. |

The auto-merged prod files had two `module "data"` blocks and two
`rds_engine_version` declarations; each is consolidated into the established
wiring. The caller-identity data source moves from `10-rds.tf` to main's
`00-data.tf` without changing its Terraform address. No unrelated platform,
shared ECR/IRSA, saved-plan workflow or CI helper behavior changes.

## Live state boundary

If only the selected branch was deployed, this merge intentionally preserves
its resource addresses and default identities. A real state-backed plan is still
required before applying any changes.

If main's data implementation was already deployed, do not assume these files
can be applied directly: the subnet/parameter group, MQ and Backup name
differences above may propose replacements. Its RDS log addresses require an
explicit reviewed migration to the keyed addresses. Its `aws_backup_selection.main`
address represents EBS, whereas this branch uses that address for RDS/EFS and
`aws_backup_selection.ebs` for EBS. Those differing meanings must be reconciled
against actual state before planning a migration. No universal `moved` blocks
are added because they would conflict with existing selected-branch state.

Review state ownership, resource names, master username/secret key, backups and
provider replacement actions separately. The saved-plan deletion/replacement
guard and all existing `prevent_destroy` protections remain in place. No real
plan/apply, import, state move, credentials lookup or AWS CLI call was run here.
