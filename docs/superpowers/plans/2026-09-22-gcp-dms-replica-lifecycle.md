# GCP DMS Replica Lifecycle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Model the DMS-managed Cloud SQL replica phase explicitly so starting continuous replication cannot re-enable backups on a read replica.

**Architecture:** Terraform continues to own the existing Cloud SQL instance and DMS job in one `gcp/dr` state. One `dms_lifecycle_phase` input (`PREPARED`, `REPLICATING`, `PROMOTED`) derives both the SQL role declaration and the DMS desired state, so impossible combinations cannot be selected. Dedicated real-plan policies accept only the DMS start transition and, after promotion, only the Cloud SQL backup restoration.

**Tech Stack:** Terraform 1.16, Google provider, Python 3.12 `unittest`, Google Database Migration Service, Cloud SQL for MySQL.

**Spec:** `gcp/docs/runbook.md`

## Global Constraints

- Do not use `ignore_changes`, `-target`, `-refresh=false`, manual state edits, or manual DMS start as a workaround.
- Do not modify live GCP resources until the corrected plan contains only the intended DMS state transition.
- Keep MySQL binary logging enabled in both primary and DMS replica phases.
- Keep Cloud SQL deletion protection and private IP behavior unchanged.
- Do not run general Terraform apply while DMS is actively replicating; restore primary backup settings only after promotion.

## Review Focus

- REPLICATING/PROMOTED without SQL and DMS ownership must fail input validation.
- DMS start plans containing a Cloud SQL update must fail the start-plan policy.
- Replica mode must disable automated backups while retaining binary logging.
- Promotion must have an explicit path back to primary mode and backup restoration.

---

### Task 1: Reproduce the lifecycle mismatch

**Files:**
- Modify: `gcp/environments/dr/tests/data.tftest.hcl`
- Modify: `gcp/environments/dr/tests/replication_validation.tftest.hcl`

**Interfaces:**
- Consumes: existing `google_sql_database_instance.mysql` and DR variables.
- Produces: failing assertions for replica backup behavior and invalid lifecycle combinations.

- [x] Add a module test that expects replica mode to render `backup_configuration.enabled=false`, `binary_log_enabled=true`, and output role `replica`.
- [x] Add a root test that expects REPLICATING without prerequisites to fail and valid lifecycle phases to plan.
- [x] Run only these Terraform tests and confirm they fail because the phase input does not exist.

### Task 2: Implement explicit replica lifecycle

**Files:**
- Modify: `gcp/modules/30-sql/variables.tf`
- Modify: `gcp/modules/30-sql/10-sql.tf`
- Modify: `gcp/modules/30-sql/outputs.tf`
- Modify: `gcp/environments/dr/variables.tf`
- Modify: `gcp/environments/dr/33-pilot-sql.tf`
- Modify: `gcp/environments/dr/terraform.tfvars.example`
- Add: `gcp/deployment/dr/dms-replicating.tfvars.example`
- Add: `gcp/deployment/dr/dms-promoted.tfvars.example`
- Modify: `gcp/deployment/dr/activation.tfvars.example`

**Interfaces:**
- Consumes: `dms_lifecycle_phase` from the DR root.
- Produces: module input `dms_replica_mode: bool`, role-aware backup settings, and role output.

- [x] Add `dms_replica_mode` to the SQL module with default `false`.
- [x] Set automated backups to `!var.dms_replica_mode` while retaining binary logging.
- [x] Derive the non-secret role output from the declared phase.
- [x] Add root validations requiring SQL+DMS ownership and verified connectivity for REPLICATING/PROMOTED.
- [x] Pass the phase to the module and document the demote/start/promote transitions in tfvars profiles.
- [x] Re-run the focused Terraform tests and confirm they pass.

### Task 3: Block unsafe DMS start plans

**Files:**
- Modify: `gcp/environments/dr/tests/test_plan_policy.py`
- Modify: `gcp/environments/dr/tests/check_plan_policy.py`

**Interfaces:**
- Consumes: `terraform show -json` for a saved real plan and the expected DMS migration-job address.
- Produces: CLI policy modes that permit only the migration-job `NOT_STARTED -> RUNNING` update and only the post-promotion Cloud SQL backup restoration.

- [x] Write Python tests for allowed DMS start and promotion reconciliation plans plus rejected SQL drift, replacement, deletion, and missing-DMS plans.
- [x] Run the tests and confirm failure because the start-plan checker is absent.
- [x] Implement the start-plan checker and CLI flag without weakening existing mock-plan policies.
- [x] Re-run the plan-policy tests and confirm they pass.

### Task 4: Correct the operational runbook

**Files:**
- Modify: `gcp/docs/runbook.md`
- Modify: `gcp/docs/failover-failback-poc.md`
- Modify: `gcp/docs/aws-intent-and-dr-readiness.md`

**Interfaces:**
- Consumes: the lifecycle variables and start-plan checker from Tasks 2-3.
- Produces: exact demote, verify, safe plan/apply, no-apply-during-CDC, promote, and backup-restoration order.

- [x] State that DMS demotion intentionally creates backup drift and replica mode must be set before the start plan.
- [x] Add the exact real-plan JSON policy command and expected one-resource result.
- [x] State that promotion precedes returning to primary mode and restoring backups.
- [x] Remove wording that describes the demoted destination as backup-enabled.

### Task 5: Verify the complete change

**Files:**
- Verify all modified files.

**Interfaces:**
- Consumes: repository validation commands.
- Produces: reviewable evidence that the fix is formatted, validated, and regression-safe.

- [x] Run `terraform fmt -check -recursive gcp`.
- [x] Run the GCP Python and DR policy suites.
- [x] Run SQL module and DR Terraform tests with isolated `TF_DATA_DIR` and `-backend=false` initialization.
- [x] Run `gcp/scripts/validate.py` with the pinned Terraform binary.
- [x] Generate a fresh live plan with the private inputs only after offline tests pass; confirm the policy reports exactly one DMS migration-job update and zero SQL changes.
- [x] Do not apply the live plan in this implementation task; return the verified command sequence to the operator.
