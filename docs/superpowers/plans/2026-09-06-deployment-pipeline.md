# Terraform Deployment Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Revert PR #11 and complete the infra-owned staged Terraform deployment and GitOps handoff automation.

**Architecture:** Main-only manually selected saved-plan deployment uses the existing S3 state bucket and preserves manual bootstrap. A tested renderer turns successful apply outputs into environment-specific eksctl and GitOps configuration without changing image versions.

**Tech Stack:** Terraform 1.16.0, Python 3 standard library (PyYAML only for YAML handoff), GitHub Actions, AWS CLI v2, gh CLI.

**Spec:** docs/superpowers/specs/2026-09-06-deployment-pipeline.md

## Global Constraints

- AWS first; no GCP or NAT changes.
- The saved-plan workflow's bootstrap AWS OIDC trust remains main-only. Push/PR checks are offline; the preserved experimental dev manual workflow requires separately provisioned dev role/trust and Environment settings.
- A human runs 00-bootstrap with local state, mirrors external images/charts, creates EKS with eksctl, authorizes CodeConnections, creates the Argo CD capability, and applies the three GitOps bootstrap manifests.
- Stable S3 backend keys: dev/main/terraform.tfstate and prod/main/terraform.tfstate; use_lockfile=true and encrypt=true. No automatic state migration.
- Only bitcomputer-infra is changed by this task. The code may prepare a GitOps PR when explicitly run with a scoped token, but this coding session will not change another repository. App image promotion remains app-repository work.
- State, binary plans, raw output JSON and secret values must not be uploaded to GitHub artifacts or committed.

## Preparation (controller)

- [x] Check clean feat/dev-layers at f7eed2e; capture remote branch heads.
- [x] Create feat/dev-layers-deployment-pipeline and revert 75d2a80 with a new commit, restoring the three PR #11 files.
- [ ] Save this spec and plan; inspect each shared interface before dispatch.

### Task 1: Main-only staged saved-plan deployment

**Files:** Create .github/workflows/terraform-deploy.yml, scripts/deploy.py, scripts/deploy_contract.py, deployment/dev.json, deployment/prod.json, tests/test_deploy.py, tests/test_deploy_contract.py, docs/terraform-deployment.md. Modify .github/workflows/infra.yml (validate job after concurrent target-branch integration), .gitignore, environments/{dev,prod}/40-outputs.tf. Use additional focused scripts/deploy_*.py only if needed to separate AWS/plan transport concerns; list them in report.

**Interfaces:**
- Consumes ordinary environment inputs from deployment/{environment}.json with the same names/default values as the existing terraform.tfvars.example; stage-controlled flags are not operator overrides in this file.
- CLI: `python scripts/deploy.py plan --environment prod --stage foundation`; apply: `python scripts/deploy.py apply --environment prod --plan-run-id 123 --plan-run-attempt 1`. `--alb-arn` is only used for edge plan. Workflow passes all untrusted inputs through env or argv, never interpolated shell source.
- Environment contract: AWS_ROLE_ARN (workflow only), AWS_ACCOUNT_ID, TF_STATE_BUCKET, TF_STATE_REGION, GITHUB_REPOSITORY, GITHUB_REF, GITHUB_SHA, GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT, GH_TOKEN. Standard AWS credentials are supplied by configure-aws-credentials only after main/input guard.
- Produces on successful apply: build/deploy/outputs.json (raw Terraform output, local only) and build/deploy/context.json with environment, stage, account_id, region, cluster_name, project_name, source_sha, plan_run_id. Task 2 consumes these exact files. No raw outputs may be artifact uploaded.
- Add Terraform output `deployment_contract` containing environment/project/region/cluster name, stage flags and ALB ARN, and `argocd_connection_arn` for prerequisites. Reuse existing nonsecret VPC/role/cluster outputs. No resources change except the explicit revert.

- [ ] **Step 1: Write behavioral tests before implementation.**

```python
def test_phase_cannot_regress(self):
    with self.assertRaises(ValueError):
        stage_variables('foundation', current_stage='cluster', alb_arn='')

def test_delivery_enables_prior_flags(self):
    values = stage_variables('delivery', current_stage='cluster', alb_arn='')
    self.assertTrue(values['enable_karpenter'])
    self.assertTrue(values['enable_bastion_cluster_access'])
    self.assertTrue(values['enable_argocd_cluster_access'])
    self.assertFalse(values['enable_cloudfront'])
```

Implement and test the following negative paths through real Python orchestration with fake AWS/Terraform/gh command boundaries: non-main (no credential/AWS calls), wrong account, missing configuration, wrong environment/backend, stage regression, pending/mismatched EKS or capability, missing OIDC, unavailable CodeConnections, wrong VPC/public ALB, failed Terraform commands, and delete/replacement plan. Saved-plan tests reject wrong repo/workflow/event/branch/SHA/attempt/conclusion/environment, expired/tampered files, and re-run apply without a matching successful plan. A successful fake plan/apply checks actual command ordering, backend flags, cumulative variables, and that apply receives the saved plan rather than a fresh plan.

- [ ] **Step 2: Run `python -m unittest discover -s tests -p 'test_deploy*.py' -v` and record the expected missing-module failure.**
- [ ] **Step 3: Implement contract and orchestration.**

```python
STAGES = ('foundation', 'cluster', 'delivery', 'edge')
def stage_variables(stage, current_stage, alb_arn):
    level = STAGES.index(stage)
    if current_stage is not None and level < STAGES.index(current_stage):
        raise ValueError('A deployment phase cannot regress')
    return dict(enable_karpenter=level >= 1,
                enable_bastion_cluster_access=level >= 1,
                enable_argocd_cluster_access=level >= 2,
                enable_cloudfront=level >= 3,
                alb_arn=alb_arn if level >= 3 else '')
```

Retain an existing edge ALB ARN when re-planning edge without a new ARN. Validate configured environment equals selected root. Preserve all ordinary settings between phases. Backend is generated only for a fresh CI checkout, with bucket/key/region/encrypt/use_lockfile, and init -reconfigure -lockfile=readonly; reject existing local state/config rather than migrate. Read existing state without treating permission/transport errors as empty state. Phase inference from prior contract is supplemented by rejecting all delete/replacement plans so older or partially applied state stays protected.

Save plan files in the existing private bucket under pipeline/{environment}/{run_id}/{run_attempt}/. Store plan binary, full review text and metadata with SHA-256 and 24-hour expiry. Never log raw JSON/plan values or put these on GitHub artifacts. Summary exposes resource addresses/actions and the S3 review location. Apply verifies the successful originating run via gh API, exact terraform-deploy.yml path, workflow_dispatch event, main branch, same repository and current source SHA, attempt and completion, then verifies all manifest fields/files. Apply rechecks readiness and lets Terraform reject stale plans under the state lock. Use one per-environment concurrency group with cancel-in-progress:false.

Foundation requires bootstrap state bucket reachable; later phases require successful foundation state plus AWS prerequisites from the spec. Resolve EKS OIDC provider ARN from the issuer and assert existence. For delivery verify capability type/role/status, access entry, and the current CodeConnections API status. For edge verify ALB type=application, scheme=internal, state=active, VPC, account and region. Match EKS VPC/cluster identifiers to existing Terraform outputs.

- [ ] **Step 4: Run covering tests, check workflow syntax, and update the runbook with variables, plan review/apply commands, local state migration prerequisite, manual steps and main promotion prerequisite.**
- [ ] **Step 5: Commit only owned files.**

```text
git add .github/workflows scripts/deploy*.py deployment tests/test_deploy*.py docs/terraform-deployment.md environments/dev/40-outputs.tf environments/prod/40-outputs.tf .gitignore
git commit -m "feat: add staged Terraform saved-plan deployment"
```

### Task 2: Verified output handoff and GitOps PR preparation

**Files:** Create scripts/handoff.py, scripts/handoff_gitops.py, tests/test_handoff.py, deployment/handoff.json.example, requirements-ci.txt. Modify scripts/deploy.py (read-only export mode), tests/test_deploy.py (export coverage), .github/workflows/terraform-deploy.yml to render after successful apply and optionally prepare a GitOps PR, .github/workflows/infra.yml validate job to install pinned YAML dependency and Helm and run tests, docs/terraform-deployment.md, docs/2026-09-06-data-completion.md. Do not modify app/GitOps repositories during implementation.

**Interfaces:**
- Consumes build/deploy/outputs.json and build/deploy/context.json from Task 1. CLI `python scripts/handoff.py --outputs build/deploy/outputs.json --context build/deploy/context.json --out build/handoff` creates only whitelisted output files.
- Optional `--gitops-dir PATH` patches an explicitly supplied disposable GitOps checkout, creating environment-isolated configuration under clusters/{environment}/ and envs/{environment}/values.yaml. Use GitOps main as PR base; require the expected Helm-chart layout. Template source snapshot for offline integration: work/deployment-scaling-review-20260906/bitcomputer-gitops/source (outside repository, read-only).
- `--settings deployment/handoff.json` optionally supplies Identity Center instance/region/admin identity and eksctl-created llm-gateway IAM role. Missing manual identity data yields a clearly named requirements.json, never a supposedly complete capability YAML. After cluster stage the workflow can resolve the deterministic CloudFormation/eksctl service-account role through AWS, without Kubernetes API access. Document the lookup.
- GitHub App repository variable GITOPS_APP_ID and secret GITOPS_APP_PRIVATE_KEY opt in to cross-repo PR preparation. If not configured, produce the complete nonsecret handoff artifact and explain configuration needed in summary. No blind success for a missing GitOps layout. Do not use the infra GITHUB_TOKEN as if it has cross-repo write permission.

- [ ] **Step 1: Write failing renderer tests.**

```python
def test_secret_outputs_are_not_exported(self):
    outputs = {'password': {'sensitive': True, 'value': 'never-copy'}}
    with self.assertRaises(ValueError):
        render_handoff(outputs, context_for('prod'), Path(self.tmp))

def test_image_tags_survive_infra_handoff(self):
    before = {'apps': {'frontend': {'image': {'tag': 'sha-abcdef0'}}}}
    after = update_values(before, valid_outputs(), valid_context())
    self.assertEqual(after['apps'], before['apps'])
```

Cover stage-dependent required outputs, sensitive required value rejection, missing/null/REPLACE inputs, hostname-only MQ and Secrets Manager ARN mapping, three AZ/subnet mapping, correct dev/prod paths/cluster names/account ARNs, repeated generation, no leftover infra placeholders, chart/image version preservation, incompatible GitOps layout, and files containing only allowed fields. Exercise real current GitOps templates in a temporary fixture and inspect Helm rendering if the installed helm executable is available.

- [ ] **Step 2: Run `python -m unittest discover -s tests -p 'test_handoff*.py' -v` and record the expected failure.**
- [ ] **Step 3: Implement nonsecret renderer, isolated GitOps overlay and optional PR wiring.**

```python
def update_values(values, outputs, context):
    result = copy.deepcopy(values)
    result.setdefault('config', {}).update(
        MYSQL_HOST=required_output(outputs, 'rds_address'),
        REDIS_HOST=required_output(outputs, 'redis_primary_endpoint'),
        RABBITMQ_HOST=required_output(outputs, 'mq_amqps_endpoint'),
        SPRING_RABBITMQ_HOST=required_output(outputs, 'mq_amqps_endpoint'))
    return result
```

Also map rds/mq secretArn, EFS fileSystemId, llmGateway roleArn once available. Generate eksctl cluster config from existing infra template with exact VPC/subnets/account/environment substitutions; optionally enable the observability addon and system-node CloudWatch policy only if Terraform setting is enabled. Produce capability config only with explicit Identity Center settings. Infra must not invent identities.

Against the current GitOps chart layout, clone bootstrap/argocd/platform definitions to clusters/{env}/ with same in-cluster names scoped to that actual cluster. Rewrite owned repoURL, cluster ARN, source paths, env values reference, ECR account/region, LBC vpc/cluster, Karpenter role/profile/queue and selectors, ESO region/secret prefix. Preserve versions. Ensure root Application source points at clusters/{env}/argocd. Update env/{env} values and provide actual chart-consumed ALB log attributes/backup tag inputs; if templates lack those knobs, add compatible small template changes to the generated GitOps patch and require a new chart tag in the handoff requirements. Do not falsely claim setting an unused values key enables logs. Keep prod and dev roots isolated.

For optional PR creation, use an App installation token scoped to bitcomputer-gitops, checkout its main without executing its code, apply renderer, create an explicitly named infra handoff branch and PR using a maintained PR action or gh with a body file. No auto-merge. Keep app image tags unchanged; protect pending PR source ordering by using the latest main and an environment-specific branch that cannot be silently overwritten by an older apply run. Handoff steps share the deployment concurrency window. A rerun must not repeat terraform apply merely to repair a failed PR export: add `python scripts/deploy.py export --environment prod` and workflow action export. It uses the same main/account/backend guards, requires an existing state with valid deployment_contract, infers the actual phase, checks the corresponding prerequisites, initializes the backend and reads current outputs without plan/apply. Export context uses plan_run_id=null and source_sha as the generator commit; document that this is current-state export, not proof that this commit applied the state. Reject stage/ALB/run selectors for export. Test the command path contains no plan/apply and rejects missing/foreign state. Preserve apply context semantics. The renderer accepts the nullable plan_run_id and reports the correct provenance.

- [ ] **Step 4: Run covering renderer tests and all Python tests, integrate existing offline Terraform validation, and update the Korean runbook with generated file paths, manual bootstrap commands, PR configuration, app→GitOps remaining ownership and no-NAT connectivity.**
- [ ] **Step 5: Commit only owned files.**

```text
git add scripts/handoff*.py tests/test_handoff*.py deployment/handoff.json.example requirements-ci.txt .github/workflows docs/terraform-deployment.md docs/2026-09-06-data-completion.md
git commit -m "feat: render environment handoffs and prepare GitOps PRs"
```

## Integration (controller)

- [ ] Review each task diff for spec and quality; fix blocking findings through its implementer.
- [ ] Run all Python tests, Terraform fmt/schema/mock tests, workflow validation and git diff --check.
- [ ] Independent whole-branch review; address findings.
- [ ] PR to feat/dev-layers; verify exact tested head and passing GitHub CI before merge.
- [ ] Verify resulting branch, untouched sibling refs, clean local tree and actual GitHub author attribution.
