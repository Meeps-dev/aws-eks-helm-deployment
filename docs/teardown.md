# Destination teardown runbook

**Status:** Stockholm teardown completed and independently verified on 7 December 2026. The reviewed saved plan removed 57 Terraform resources with zero additions or changes; the application state is empty. See the [teardown report](evidence/day105/terraform-teardown.txt) and [final AWS verification](evidence/day105/final-aws-verification.txt).

The encrypted private manual database snapshot and secured, versioned S3 state backend are retained. Actual restored-database TLS, required schema objects, saved records and full `users`/`posts` table hashes were verified before source RDS deletion. Temporary verification resources were removed. Retained storage can continue to incur charges; settled billing remains pending refresh. The sequence below records the Stockholm procedure. London source-account cleanup remains unverified.

## 1. Preserve and identify

- Preserve raw evidence and screenshots, recorded image digests/tags, Helm history, final local reports and repository changes. Verify required backups/exports before deleting data; keep state and plans private.
- **Retention decision recorded on 6 December 2026: a verified backup is required before RDS deletion.** The module sets `skip_final_snapshot = true`, `delete_automated_backups = true`, `deletion_protection = false`. Preserve an independent backup and verify recovery before deleting RDS; record the backup's retention, encryption dependencies and ongoing cost. An available snapshot alone does not establish that recovery was verified. This decision does not authorize backup creation or resource deletion in the final review.
- Check the actual AWS identity and the destination private Terraform root. Do not use the reusable tracked Terraform directory to destroy the live environment.

```bash
cd ~/aws-eks-helm-deployment
export MEEPS_EKS_AUTO_REFRESH=1
source scripts/eks-env.sh
aws sts get-caller-identity --query Account --output text
printf '%s\n' "$AWS_REGION" "$TF_ROOT"
terraform -chdir="$TF_ROOT" state list
```

Required account `753833838884`, Region `eu-north-1`, root `.migration/753833838884-eu-north-1/infrastructure/terraform/environments/dev`. Verify the separately managed backend bucket and key before planning. Capture a private pre-destroy inventory of resource IDs, ARNs, volumes, snapshots, security groups, routes, ENIs, logs, IAM resources, NAT and EIPs so deletion can be checked against known identities.

## 2. Delete Kubernetes-created load balancers first

While the cluster and AWS Load Balancer Controller remain healthy, inspect Helm releases, Ingress and TargetGroupBindings. Identify the application ALB/target group/listener/SG identifiers from the live binding and AWS inventory. Review any unexpected Ingress or Kustomize-owned resources before deleting anything.

```bash
source scripts/load-eks-context.sh
helm list -A
kubectl get ingress -A
kubectl get targetgroupbinding -A
```

After evidence/data preservation and explicit authorization, remove the application through its Helm owner:

```bash
helm uninstall users-posts-dev -n meeps-dev --wait --timeout 10m
kubectl get ingress -A
kubectl get targetgroupbinding -A
```

Inspect the saved ALB and target group ARNs with the AWS ELBv2 APIs; wait until the ALB, listeners and target groups are deleted. Verify controller-created support security groups and associated ENIs are removed or understood. Keep the controller running during this reconciliation. Do not delete finalizers, controller roles or the cluster to force a stuck deletion. Investigate Ingress finalizers, controller logs and IAM permissions first. Check for and remove only confirmed temporary objects or a separately installed schema release.

## 3. Remove controller and remaining platform workloads

After all controller-managed application load balancers are confirmed gone, uninstall the `aws-load-balancer-controller` Helm release in `kube-system` if present. Remove separately applied temporary validation workloads and application platform objects only after their consumers are gone. Confirm whether any Kustomize resources were actually applied; the intended live owner was Helm.

Secrets Store CSI, Pod Identity associations, managed add-ons and IAM prerequisites are Terraform-owned in the destination. Allow the reviewed Terraform dependency graph to remove them; do not manually delete those AWS resources merely to satisfy a checklist. Keep identity permissions available until dependent cleanup completes.

## 4. Explicit ECR retention choice

The destination was rebuilt with a Terraform-managed `aws_ecr_repository.application[0]` and `aws_ecr_lifecycle_policy.application[0]`. Verify actual addresses in `terraform state list`. `force_delete = false` means a populated repository can block destruction. The lifecycle policy expires untagged images after seven days and preserves tagged images.

- **Delete:** preserve digest/tag and scan evidence, then authorize removal of the exact repository's images; confirm it is empty before the reviewed destroy plan. Do not use a broad force-delete command.
- **Retain:** explicitly approve ongoing storage cost, preserve the lifecycle policy and only needed images, and separately review transferring both the repository and lifecycle policy out of this destroy scope. Back up private state and document the retained ownership/configuration. Do not toggle `create_ecr_repository` or casually run state-removal commands; a state ownership change requires its own reviewed procedure.

Do not proceed with an ambiguous ECR plan.

## 5. Review and execute the destination destroy plan

After Kubernetes cleanup, select the destination using `scripts/eks-env.sh` and STS verification, not a loader that assumes the EKS cluster must still be active. Recheck the selected backend and active private root. Save a plan under an ignored private directory, never in tracked evidence. Do not use `-target` to bypass dependencies.

```bash
# Run only after the preceding ownership, backup and ECR gates pass.
source scripts/eks-env.sh
D="$(git rev-parse --absolute-git-dir)/day105-teardown"
mkdir -p "$D"
chmod 700 "$D"
terraform -chdir="$TF_ROOT" plan -destroy -out="$D/destroy.tfplan"
terraform -chdir="$TF_ROOT" show -no-color "$D/destroy.tfplan" > "$D/destroy-plan.txt"
```

Review the exact saved plan, confirm all intended destruction, no unexpected creates/updates, and no protected bootstrap-state deletion. Only after explicit approval apply the saved plan:

```bash
terraform -chdir="$TF_ROOT" apply "$D/destroy.tfplan"
```

This is irreversible for resources without backups. A fresh plan is required if the state or configuration changes. Preserve independent bootstrap state and the versioned S3 backend; do not destroy or force-empty it as part of normal workload cleanup.

## 6. Verify resource deletion and residual spend

Do not infer deletion solely from Terraform success. Check the destination account and Region against the saved identifiers:

| Resource | Verification |
| --- | --- |
| EKS and managed node group | EKS cluster absent, node group removed; verify owned EC2 instances and volumes |
| ALB/listeners/target groups | Application-owned objects absent; no controller-owned orphan resources |
| NAT/EIP | Owned NAT removed and its allocated EIP released; check other public IPv4 usage |
| RDS | Instance absent; verify desired backup/snapshot retention |
| VPC, SGs and ENIs | Owned VPC, routes, groups and interfaces removed; investigate unexpected survivors |
| IAM/Pod Identity | Owned temporary role/policy/association cleanup verified |
| CloudWatch | Intended control-plane log groups removed or explicitly retained |
| Secrets Manager | Confirm active vs scheduled-deletion status; application secret has a seven-day recovery window |
| ECR | Deleted or explicitly retained with lifecycle policy and recorded image inventory |
| S3/bootstrap state | Intentionally retained unless separately authorized; verify encryption, versioning and ownership |

Use the following read-only regional checks as a starting point; they list account resources, not necessarily all owned by this lab:

```bash
aws eks list-clusters --region eu-north-1
aws elbv2 describe-load-balancers --region eu-north-1
aws elbv2 describe-target-groups --region eu-north-1
aws ec2 describe-nat-gateways --region eu-north-1
aws rds describe-db-instances --region eu-north-1
aws ec2 describe-addresses --region eu-north-1
```

Check EC2 instances, volumes, ENIs, snapshots, log groups and IAM using the saved owned IDs/tags. Do not delete unrelated account resources just because a global list is nonempty. AWS deletion/secret recovery and Cost Explorer reporting can lag.

## 7. Final evidence and closeout

Record a dated report under `docs/evidence/day105/` with sanitized plan summary, apply result, post-destroy inventory for each owned resource, ECR/state/backup retention decisions, remaining billable resources, budget/notification review and estimated final Cost Explorer figures. Verify the latest staged secret scan and hosted CI. Recheck billing after data refresh; a $0.00 net figure after credits is not proof that usage stopped.

Source-account London access, inventory, costs and cleanup remain unverified. Do not claim that destroying Stockholm also destroyed London.

See [cost review](cost-security-notes/eks-helm-cost.md), [security decisions](cost-security-notes/eks-helm-security.md), [existing cleanup plan](cost-security-notes/eks-helm-cost-and-cleanup.md), and [ownership boundaries](architecture/ownership-boundaries.md).
