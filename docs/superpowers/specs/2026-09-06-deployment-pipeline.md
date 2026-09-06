# Terraform deployment and handoff specification

The user authorized reverting PR #11 and implementing the remaining infra deployment work by PR and merge into `feat/dev-layers`. The default branch and every existing sibling branch must remain unchanged. AWS resources must not be deployed during this coding task.

## Binding constraints

- AWS first; no GCP or NAT changes.
- The saved-plan workflow's bootstrap AWS OIDC trust remains main-only. Push/PR checks are offline. The separately preserved experimental dev manual workflow requires its own role/trust and Environment, which this task does not provision.
- A human runs 00-bootstrap with local state, mirrors external images/charts, creates EKS with eksctl, authorizes CodeConnections, creates the Argo CD capability, and applies the three GitOps bootstrap manifests.
- The new Terraform deployment workflow performs real Terraform plan and explicitly selected saved-plan apply only when promoted to main. Main promotion is outside this change; the independently added dev manual operations workflow is preserved unchanged.
- Stable S3 backend keys: dev/main/terraform.tfstate and prod/main/terraform.tfstate; use_lockfile=true and encrypt=true. No automatic state migration.
- Phases are foundation, cluster, delivery, edge. They cumulatively enable Karpenter/Bastion access, then Argo CD access, then CloudFront. A lower phase must never silently remove earlier resources.
- State, binary plans, raw output JSON and secret values must not be uploaded to GitHub artifacts or committed. Saved plans may use the existing private bootstrap S3 bucket under pipeline/. GitHub receives only a resource/action review summary and explicitly whitelisted nonsecret handoff files.
- Apply binds the saved plan to the successful main plan run, attempt, source commit, environment, backend, AWS account, expiry and file hashes; no re-plan during apply. Terraform state locking and stale-plan checks stay enabled.
- Output handoff fills eksctl and GitOps resource values while preserving app image tags and Helm chart versions. Secrets Manager values remain manual; only secret ARNs are exported.
- Only bitcomputer-infra is changed by this task. The code may prepare a GitOps PR when explicitly run with a scoped token, but this coding session will not change another repository. App image promotion remains app-repository work.

## Behavior

Terraform deployment (`terraform-deploy.yml`) accepts plan/apply, environment, phase and the saved plan run selector. Repository variables supply the Terraform role, expected account, state bucket and state bucket region. Tracked environment JSON contains nonsecret ordinary Terraform inputs; phase flags are generated cumulatively. Missing/mismatched settings fail before Terraform modifies resources. Plan/apply share a per-environment concurrency group and do not cancel active operations.

Concurrent target-branch integration preserves `infra.yml` and its experimental dev manual plan/apply/cluster/capability jobs and dev templates. The former `terraform-validate.yml` is removed; its offline Terraform/Python/Helm checks run in `infra.yml`'s `Terraform schema and mock plans` job for main and feat/dev-layers PRs and feat/dev-layers pushes. The saved-plan/handoff guarantees below belong to Terraform deployment; the separate dev path does not acquire them by this merge. No manual AWS job is dispatched during integration.

Plan checks caller account and existing state, EKS ACTIVE plus matching VPC/OIDC after foundation, Argo CD capability ACTIVE plus matching role/access entry and AVAILABLE CodeConnections for delivery, and an ACTIVE internal application load balancer in the correct VPC for edge. A plan containing any deletion/replacement is rejected by this normal deployment path and left for an explicitly reviewed maintenance procedure. This also protects imported/older state without the new phase output.

Apply rechecks prerequisites, initializes the same backend, applies only the verified saved binary plan, and produces local outputs for the handoff renderer. Plan review is visible as addresses/actions and downloadable full text through S3. Plan expiry is 24 hours. Approval is the human's apply dispatch selecting that exact plan run; it is not a GitHub Environment approval and therefore does not change OIDC subject claims.

The handoff renderer consumes Terraform output JSON and the saved deployment context, produces nonsecret output data, environment-specific eksctl files, and an overlay against an explicitly supplied GitOps checkout. It must fail on incompatible GitOps layouts rather than pretend an unused values key configures a resource. It supports prod and dev with isolated paths. It creates a reviewable patch/PR rather than running kubectl or eksctl. Bootstrap stays manual. GitOps image placeholders can remain for the app pipeline, but infra-owned placeholders cannot remain in completed handoff files.

## Completion evidence

Run focused behavioral tests, all existing Terraform schema/mock tests, YAML/workflow validation, and an independent code review. Create a PR targeting feat/dev-layers, wait for CI, merge the tested head, and confirm other existing branches are unchanged. Report actual deployment prerequisites honestly; no AWS rollout is performed.
