# Data Layer Completion Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task in this session. User has authorized implementation, PR creation and merge into feat/dev-layers.

**Goal:** Adapt the data branch into the existing Terraform modules and complete their environment, access and operations wiring.

**Architecture:** Keep resource identities and module ownership. Use explicit stage flags for EKS and already-created service resources. AWS owns service log creation where applicable; Terraform imports before managing retention.

**Tech Stack:** Terraform 1.16.x, AWS provider 6.62.0, random 3.9.0, Python 3.9+, GitHub Actions.

**Spec:** `docs/2026-09-06-data-completion.md`

## Global Constraints

- PR base: `feat/dev-layers`; do not change any other existing branch.
- No AWS plan/apply; mock all AWS provider operations during tests.
- No new NAT, public Bastion, Kubernetes provider, or duplicate EKS/ALB ownership.
- Preserve RDS/MQ usernames, resource addresses, bucket names and GitOps outputs.

## Task 1: Adapt data resources

Files: `modules/30-data/*.tf`, `environments/prod/tests/data.tftest.hcl`.
Inputs: existing SG/KMS/subnet inputs plus retention/window/lifecycle variables.
Outputs: existing endpoints plus resource ARNs, log paths, backup/restore roles and tags.

- [x] Add a failing plan assertion for EFS promotion and `log_output=FILE`:
  ```hcl
  condition = contains([for p in aws_db_parameter_group.main.parameter : "${p.name}=${p.value}"], "log_output=FILE")
  ```
- [x] Run `terraform -chdir=environments/prod test` and retain the expected failure.
- [x] Port parameter/lifecycle/window settings, protected data resources, explicit and tag-based backup selections.
- [x] Test default and custom policies, single-node MQ, RDS/EFS target retention, EBS tag scope and restore separation.

## Task 2: Private access and operational connections

Files: `modules/40-platform/50-bastion-tools.tf`, `modules/40-platform/60-access-logs.tf`, `modules/50-app/*.tf`, `modules/20-security/70-waf-logging.tf`, new tests under `environments/prod/tests`.
Inputs: optional S3 bundle key/SHA, S3 bucket ARN, workload map, existing role and WebACL.
Outputs: tool bucket/document names, IRSA roles and exact ServiceAccount names, log targets.

- [x] Add tests for empty/disabled stages and enabled least-privilege policies.
- [x] Implement SSM `aws:downloadContent` followed by a verified offline install, CloudFront v2 log delivery and WAF logging.
- [x] Add IAM roles with `aud=sts.amazonaws.com` and exact `sub=system:serviceaccount:<namespace>:<name>` trust.
- [x] Verify no existing ServiceAccount gets new AWS permissions by default.

## Task 3: Roots, CI and documentation

Files: `environments/{prod,dev}/*.tf`, examples, `scripts/validate.py`, `.github/workflows/terraform-validate.yml`, docs.

- [x] Connect new module inputs/outputs in prod and complete dev; use distinct dev names and backup tag values.
- [x] Add a dev root mock plan that requires data outputs and no cluster lookup in foundation.
- [x] Configure PR checks with `permissions: contents: read`, Terraform 1.16.0 and `python scripts/validate.py`.
- [x] Document import, tool upload/install, GitOps SA/ALB logging handoff, full data retention profile and remaining manual execution.

## Task 4: Verification and PR merge

- [x] Run `terraform fmt -check`, all three roots' init/validate, all mock plans, YAML syntax and `git diff --check`.
- [x] Request an independent code review and resolve actionable findings.
- [ ] Commit/push only the new PR source branch, open PR with base `feat/dev-layers`, and merge the reviewed head after required checks pass.
- [ ] Compare all original remote heads with the before snapshot; only `feat/dev-layers` may differ.
