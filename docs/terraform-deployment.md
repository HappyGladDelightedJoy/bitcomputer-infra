# Terraform deployment runbook

The deployment workflow is dormant until this change is separately promoted to
`main`. Merging it into `feat/dev-layers` runs offline validation only. Main
promotion is outside this change. No AWS rollout was performed while implementing
the pipeline. Keep the existing main-only OIDC trust and its repository-ID subject
customization; do not add a GitHub Environment to the deployment job.

## One-time prerequisites

1. A human applies `00-bootstrap` using its local state and retains that state
   securely. The private state bucket and Terraform OIDC role must already exist.
2. Configure these **repository variables**, using bootstrap output values:

   | Variable | Meaning |
   | --- | --- |
   | `AWS_ROLE_ARN` | Existing main-only Terraform execution role ARN |
   | `AWS_ACCOUNT_ID` | Expected 12-digit AWS account |
   | `TF_STATE_BUCKET` | Existing private bootstrap state/plan bucket |
   | `TF_STATE_REGION` | Region of that bucket, normally `ap-northeast-2` |

   The workflow obtains short-lived credentials only after checking main, required
   configuration, environment and dispatch inputs. The existing role allows a
   3,600-second session; the workflow requests that duration. Deployments exceeding
   this limit need an explicitly reviewed operational change, not a silent role edit.

3. Resolve any existing local state **before** using CI. Have an operator back up,
   inspect and intentionally migrate/import the correct environment state into
   `dev/main/terraform.tfstate` or `prod/main/terraform.tfstate` in the bootstrap
   bucket. Review lineage, account, VPC and resources. The pipeline never migrates
   state, changes backend keys or treats denied state reads as empty state.
4. Review tracked `deployment/dev.json` and `deployment/prod.json` on main. They
   contain ordinary inputs from each existing `terraform.tfvars.example`; omitted
   ordinary inputs use the root's Terraform defaults. Keep ordinary settings
   consistent between stages. Add approved ordinary inputs here when needed;
   unknown names and environment mismatches fail. The four stage flags and
   `alb_arn` are controlled by the stage selector and cannot be placed in this JSON.
5. Ensure the runner has Terraform 1.16.0, Python 3.9+, current AWS CLI v2 with EKS
   capability support, and `gh`. The workflow pins Terraform; Ubuntu supplies the
   other tools. AWS API incompatibilities fail closed. Workflow permissions are
   `contents: read`, `actions: read`, and job-scoped `id-token: write`.

## Plan, review, then select that saved plan for apply

Choose **Terraform deployment → Run workflow → main**. Select `plan`, the
environment and its next stage. Leave saved run selectors blank for plan. An edge
plan accepts `alb_arn`; leaving it blank retains an ALB already recorded by an edge
deployment. Other stages reject an ALB argument.

Equivalent GitHub CLI dispatches, executed by an authorized operator:

```sh
gh workflow run terraform-deploy.yml --ref main \
  -f action=plan -f environment=prod -f stage=foundation
```

Wait for that plan run to finish successfully. The job summary lists only resource
addresses/actions and a private S3 review location. Download and inspect the **full
review text** with your authorized AWS identity, then explicitly select the exact
run ID and attempt for apply:

```sh
aws s3 cp "s3://STATE_BUCKET/pipeline/prod/123/1/review.txt" ./review.txt
gh workflow run terraform-deploy.yml --ref main \
  -f action=apply -f environment=prod \
  -f plan_run_id=123 -f plan_run_attempt=1
```

The human apply dispatch is approval. Apply ignores the UI stage selector because
the saved plan owns its stage. Leave the ALB field blank. The originating plan must
be a successful, completed `workflow_dispatch` attempt from this repository's
`.github/workflows/terraform-deploy.yml`, on main and at the **same source commit**
as apply. If main advances, create and review a new plan. A failed run, an unrelated
workflow, an apply-only run, a wrong attempt, or a missing private manifest cannot
be used as a plan origin.

The script interfaces used by CI are:

```sh
python scripts/deploy.py plan --environment prod --stage foundation
python scripts/deploy.py apply --environment prod --plan-run-id 123 --plan-run-attempt 1
```

These require the workflow environment (`AWS_ACCOUNT_ID`, `TF_STATE_BUCKET`,
`TF_STATE_REGION`, `GITHUB_REPOSITORY`, `GITHUB_REF`, `GITHUB_SHA`, `GITHUB_RUN_ID`,
`GITHUB_RUN_ATTEMPT`, `GH_TOKEN`) and short-lived AWS credentials. `AWS_ROLE_ARN` is
consumed by the workflow only. `--check-only` validates dispatch/configuration
without any AWS, Terraform or GitHub calls. The script intentionally rejects local
state, an existing backend, `.terraform`, and local tfvars in the selected root;
use a fresh CI checkout. Never run deployment against a developer's initialized
working directory.

## Stage gates and manual work

| Stage | Terraform flags enabled | Required manual readiness |
| --- | --- | --- |
| foundation | None of the four stage flags | Bootstrap bucket reachable; correct account and remote state |
| cluster | Karpenter and Bastion cluster access | Applied foundation outputs; manually created EKS ACTIVE in its VPC; matching IAM OIDC provider |
| delivery | Cluster flags plus Argo CD cluster access | Argo CD capability ACTIVE, type ARGOCD, expected role and access entry; live CodeConnections status AVAILABLE |
| edge | Delivery flags plus CloudFront | Active internal application ALB in the expected account, region and VPC |

After foundation, a human mirrors external images/charts and prepares the bastion
bundle. A human creates EKS with eksctl, including its OIDC provider, then requests
the cluster plan/apply. Authorize CodeConnections in AWS, configure Identity Center
and create the Argo CD capability manually before delivery. The capability creates
its own access entry; Terraform attaches its access policy in delivery. Apply the
three GitOps bootstrap manifests manually after the nonsecret handoff has been
reviewed. Allow the GitOps controller to create the internal ALB before edge.
Secrets Manager **values** remain manual; handoff may contain secret ARNs only.
Neither this workflow nor the handoff runs eksctl or kubectl.

Stages cumulatively preserve prior flags. A lower phase than the existing state
contract fails. Every plan containing deletion or replacement also fails, including
older/imported or partially applied state without the new contract. Handle such
changes in a separate, explicitly reviewed maintenance procedure. A failed partial
apply is not a reason to regress phases or delete remote state: inspect it and
produce a fresh reviewed plan. Apply rechecks all phase prerequisites and Terraform
rejects stale plans under the backend state lock.

## Private storage and handoff boundary

Backend configuration uses the stable environment key, bucket region,
`encrypt=true`, and `use_lockfile=true`. Initialization is always
`init -reconfigure -lockfile=readonly`; plan/apply retain locking and a five-minute
lock wait. Plan and apply share one environment concurrency group with
`cancel-in-progress: false`.

Binary plan, full review text and manifest are stored only in the existing private
bucket at `pipeline/{environment}/{run_id}/{run_attempt}/`. The manifest binds the
repository/workflow, source SHA, environment, backend, account, stage, identity,
attempt, SHA-256 file hashes and a 24-hour expiry. Manifest upload is last. Apply
verifies both private files and applies the original binary without re-planning.
Expiry is enforced by the application; it does not delete objects. Keep access to
the bucket restricted and manage retention separately, respecting saved-plan
review/audit requirements. Hashes detect file corruption; the private bucket and
its write permissions are the trust boundary for manifests and plans.

Terraform command output is captured, and raw values never enter GitHub logs or
artifacts. External command failures report a sanitized error. Do not enable
Terraform debug logs or upload `build/`. On successful apply, the script writes:

- `build/deploy/outputs.json`: raw Terraform output, local only.
- `build/deploy/context.json`: environment, stage, account_id, region,
  cluster_name, project_name, source_sha and plan_run_id.

Failed external commands retain their command arguments, exit code, stdout and
stderr in `build/deploy/failure-logs/` with restricted local file permissions. The
script attempts one private upload to
`pipeline/{environment}/{current_run_id}/{attempt}/failure-logs/` in the same state
bucket and prints only the S3 URI. Download that object with an authorized AWS
identity for diagnosis; treat its contents as sensitive. If credentials, S3 or
upload fails, the original command failure/exit code is preserved and the console
reports the local private file path instead. That fallback is available only while
the runner filesystem exists. Failure reporting never creates a plan manifest or
uploads logs to GitHub artifacts, and its own upload failure does not recurse.

The handoff renderer consumes these files and must explicitly whitelist nonsecret
deliverables before any artifact upload. The `deployment_contract` Terraform
output also carries `enable_cloudwatch_observability` for eksctl rendering. App
image tags and Helm chart versions are owned by their existing pipelines.

## Offline verification

```sh
python -m unittest discover -s tests -p 'test_deploy*.py' -v
python scripts/validate.py
actionlint
```

The Python tests replace only AWS/Terraform/gh command boundaries and test real
orchestration and generated files. Terraform validation uses provider mocks and
never contacts the account or backend. No deployment credentials are needed for
feature-branch/PR validation.
