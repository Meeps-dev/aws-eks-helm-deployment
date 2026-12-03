# Historical account-rebuild runbook — 2 December 2026

> Archived before the approved application resource naming cutover. Account IDs,
> regions, source paths, release names and commands below describe the earlier
> rebuild/recovery workflow. They are not current deployment instructions. Use
> [the active runbook](../runbooks/aws-account-migration.md) and
> [current naming standard](../standards/eks-helm-naming-and-tags.md).

The original runbook follows as a dated engineering record.

---

# AWS account migration and recovery

Prepared on 2 December 2026. The user confirmed destination `753833838884` and
a fresh deployment after losing root MFA access to the old account. Target:
before Friday, 4 December 2026 (Africa/Lagos). Old database records are not
recovered; old-account recovery is optional and must not block the rebuild.

The fresh rebuild is verified: two API replicas and two controller replicas are
ready, database migrations and verified TLS passed, and records persisted after
an API restart. The final full Terraform plan reported no changes. See
[the sanitized verification record](../evidence/migration-2026-12-02/rebuild-validation.txt).

This runbook separates rebuilding infrastructure
from recovering application data. The preparation script makes local files;
it does not authenticate, create AWS resources, transfer data, or apply Terraform.

## Source and destination

| Item | Source | Destination |
| --- | --- | --- |
| Account | `256748318717`, from local project configuration | `753833838884`, from the supplied screenshots |
| Region | London, `eu-west-2` | Stockholm, `eu-north-1` |
| CLI profile to use | `migration-source` | `meeps-753833838884` |
| Access status | User reports that sign-in to the closed account fails; live resources have not been confirmed | Confirmed destination `753833838884`; profile `meeps-753833838884` was verified by STS on 2 December 2026. The earlier `migration-destination` profile reaches another account |
| Plan evidence | Photo shows a Free plan end date of 30 November 2026 and $113.74 remaining at the time of the photo | Screenshots show $100 and a plan end date of 1 June 2027 |

The images are historical evidence, not a current inventory or proof that either
account is accessible. The source plan may have expired while credit remained.
Do not close either account or run a destroy command to resolve the access issue.

The user explicitly confirmed `753833838884`; do not deploy to `169344407463`.
The separate destination login `meeps-753833838884` was verified to reach the confirmed account.
Verify STS returns `753833838884` before any cloud mutation.

## AWS plan and cost checks

- AWS says previous or existing customers are ineligible for another Free plan
  or Free Tier credits. The new console's displayed balance does not settle
  eligibility. Confirm with AWS before relying on it to fund this migration.
  Credits cannot be transferred between accounts.
- After Free plan expiration, AWS retains data for 90 days. Recovering access
  during that period requires upgrading the old account to Paid. Such an
  upgrade enables billing; inspect its actual credit expiry and resources
  before deciding. The remaining credit balance and plan duration are separate.
- The new AWS experience lists managed EKS, ECR, RDS, VPC, IAM and Secrets
  Manager as supported Free Tier services. It restricts regional resources to
  the project's assigned region. Use Stockholm for this destination.
- EKS standard-support control planes cost $0.10 per cluster-hour: $2.40 a day
  or $72 for 30 days, before worker nodes, EBS, NAT, ALB, RDS, logs, IPv4 and
  transfer. Extended support costs $0.60 per cluster-hour. A $100 balance does
  not fund six months of this stack running continuously. Check the selected
  Kubernetes version's support dates before creation.
- The new experience applies managed protective policies, including restrictions
  on outside-organization access to services such as ECR, S3, KMS and Secrets
  Manager. Do not assume native cross-account replication or cross-region
  snapshot copying will work. Client-mediated transfer with separate sessions
  avoids relying on those assumptions. Do not activate advanced features merely
  to bypass a failed operation; review that account change separately.

Official references: [Free Tier FAQ](https://aws.amazon.com/free/free-tier-faqs/),
[Free Tier terms](https://aws.amazon.com/free/terms/),
[supported services](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html),
[project regions](https://docs.aws.amazon.com/accounts/latest/reference/project-regions.html),
[project protective policies](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html),
[EKS pricing](https://aws.amazon.com/eks/pricing/), and
[EKS version support](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html).

## 1. Restore separate authenticated sessions

Use AWS CLI v2.32 or later. Sign in through the browser and select the intended
account or project; do not paste access keys or session tokens into chat.

```bash
aws login --profile migration-source --region eu-west-2
aws sts get-caller-identity --profile migration-source --region eu-west-2

aws login --profile meeps-753833838884 --region eu-north-1
aws sts get-caller-identity --profile meeps-753833838884 --region eu-north-1
```

For the destination, select **Cloud Engineering**. The returned account IDs must
match the table. If the old account is suspended, signing in does not itself
reopen access: use AWS Billing/Support to determine the recovery options. Do not
upgrade its plan automatically.

Run destination operations in a dedicated shell. Clear stale credential
environment variables before relying on `AWS_PROFILE`; verify identity again.
The generated `destination-env.sh` selects the destination and clears common
source credential and Terraform-directory overrides; review it before sourcing.
Keep source and destination kubeconfigs, Terraform working directories, and
state separate. Console-login credential support in Terraform depends on its
AWS SDK versions; use the CLI's supported credential-process/export mechanism
if needed without printing or committing its output.

See [AWS CLI sign-in](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html)
and [connecting a coding tool to a project](https://docs.aws.amazon.com/accounts/latest/reference/connect-ai-coding-tool.html).

If the old browser sign-in fails, capture the exact error and distinguish a
password/MFA problem from account suspension or closure. The CLI login command
does not reopen a closed account. For a self-closed account, AWS's reopening
procedure uses the root-user console within the 90-day post-closure period.
If sign-in itself is unavailable, follow the account/billing Support form linked
in [AWS sign-in troubleshooting](https://docs.aws.amazon.com/signin/latest/userguide/troubleshooting-sign-in-issues.html#troubleshooting-sign-in-support).
For Free plan expiry, confirm the separate Paid-plan recovery process and billing
implications described above with AWS. No recovery outcome is confirmed yet.

## 2. Source recovery is optional for this fresh rebuild

The user chose to continue with fresh data and keep recovery separate. The
remaining steps in this section apply only if old-account access is recovered.
They do not block destination deployment.

After source access works, record the actual EKS cluster and node groups, VPC,
NAT/ALB resources, RDS instance and snapshots, ECR repository and image digests,
Secrets Manager metadata, IAM bindings, and state bucket/key. Inspect billing
across the account's regions; the console's currently selected region does not
prove other regions are empty.

Save a restricted, private backup of the source Terraform state and its backend
configuration. State can contain secrets; do not commit or print it. Preserve
source account IDs and ARNs in historical evidence.

Recover the private PostgreSQL `users_posts` database before any source cleanup.
This repository's RDS configuration has `skip_final_snapshot = true` and
`delete_automated_backups = true`; destroying it is not a backup procedure.
Choose one data path after checking access and encryption:

- Prefer a private logical PostgreSQL dump transferred through an approved
  private-network connection or pod/job, followed by a restore into the new
  database. Freeze writes for the final dump or reconcile changes before cutover.
  Keep dumps outside Git and verify restore, schema revision, ownership, row
  counts and representative records. A dump file existing is not restore proof.
- A manual RDS snapshot can be shared and copied where account policies allow.
  Snapshots encrypted with the default AWS KMS key cannot be shared directly;
  customer-managed key access and copying may be required. The existing RDS
  module creates a fresh database and has no snapshot-restore input, so do not
  restore a second instance and then assume Terraform owns it.

See [RDS account migration](https://repost.aws/knowledge-center/account-transfer-rds)
and [snapshot sharing restrictions](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ShareSnapshot.html).

## 3. Prepare an isolated destination configuration

From the repository root, generate a draft without live AWS calls:

```bash
python3 scripts/prepare-account-migration.py \
  --account-id 753833838884 \
  --region eu-north-1 \
  --profile meeps-753833838884 \
  --repository-name users-posts-app
```

Review the ignored `.migration/753833838884-eu-north-1/` directory. It contains
a copied Terraform development root and modules under `infrastructure/terraform`,
destination `backend.hcl` and `local.auto.tfvars.json`, manifest overrides in
`manifests/helm-values.json` and `manifests/secretproviderclass.yaml`,
`manifests/controller-values.json`, `destination-env.sh`, and `migration.json`.
The original source working directory and backend remain separate.

The draft intentionally lacks a destination administrator IAM ARN and approved
public-endpoint CIDRs. Terraform planning must remain blocked until both are
supplied. Use the destination's actual IAM principal ARN, not an STS
`assumed-role` session ARN, and restrict the endpoint to your approved public
IPv4 address as a `/32`. Supply `--admin-arn` and repeat `--endpoint-cidr` as needed
when preparing the ready configuration. Confirm both in the generated files.

The script deliberately refuses to overwrite an existing output directory.
Review or move that draft to a separate private location before regenerating;
do not delete a prepared directory containing state, credentials or backups.
Regeneration copies the current repository again, so review any changes made
since the first draft.

Create a destination-owned state bucket separately, with encryption, versioning,
public-access blocking and state-lock permissions. Check the generated bucket
name and region before initializing the copied development root. Use a new
Terraform data directory and run from the copied development root:

```bash
terraform init -reconfigure -backend-config=backend.hcl
```

Do not use `-migrate-state` or copy source resource state into the destination
backend. Old resources remain owned by the source state; new resources need a
new state.

Review the generated availability-zone names against live destination
availability, then review the destination-only plan, service availability and
budget before apply. The preparation script itself performs no deployment.

## 4. Rebuild users-posts-app and its dependencies

The application source and Docker build context are in
`application/users-posts-app/`; the destination ECR repository is
`users-posts-app`. Build from the source directory and publish a newly verified
image digest. Historical evidence may refer to previous directory and image names.

1. Verify EKS version/add-on availability and RDS PostgreSQL `15.20`/
   `db.t4g.micro` orderability in Stockholm. The snapshot retains the project
   version pins until those checks succeed. The generated configuration enables
   `create_ecr_repository = true` for its new, empty state; leave the source
   root at its existing default. Create the reviewed destination network, IAM,
   EKS, ECR, RDS and workload identity resources. Check that every resulting ARN belongs to the destination.
   Verify the public endpoint restriction and Kubernetes standard support.
2. Push or rebuild the required application image into the new ECR repository.
   A new repository starts empty. Verify the destination digest and architecture
   before updating Helm overrides; rebuilding can change the digest. Check
   immutable tags, scanning and lifecycle rules independently of image copying.
   The local Dockerfile uses public Python, Debian packages and PyPI, so rebuilding
   does not require access to the old ECR repository. The local code and Alembic
   migrations are present. No database dump was found in the repository scan;
   Docker volumes, other computer folders and AWS snapshots remain unchecked.
3. Restore the database data, or explicitly choose a fresh development database
   if none needs preserving. Validate Alembic revision and schema before running
   migrations, and handle restored table ownership/grants for `meeps_app`.
4. Initialize destination credentials and the application secret with the new
   private RDS hostname, port, database and application user. Terraform initially
   creates an application secret placeholder; it does not recover secret values
   or bootstrap the database role. The current credential bootstrap expects a
   secret version with `database_url` initially set to `NOT_CONFIGURED`; review
   that initialization securely before using the adapted bootstrap. Verify Pod
   Identity, its association, and CSI
   secret access before deploying the API. Keep the RDS administrator secret
   separate from the application's credentials.
5. Replace the London RDS CA bundle with the official Stockholm bundle (or an
   appropriate official global bundle). Update the ConfigMap key, mounted path,
   database URL `sslrootcert`, and any bootstrap/validation code that refers to
   `eu-west-2-bundle.pem`. Keep `sslmode=verify-full` and validate hostname and
   certificate checks. The credential bootstrap now accepts
   `--ca-file /mnt/rds-ca/eu-north-1-bundle.pem`; use the generated Stockholm
   CA ConfigMap and the temporary `kubernetes/platform/tests/database-bootstrap.yaml`
   pod with its verified destination image. It needs no CSI secret mount.
   Remove the bootstrap pod after credential validation.
6. Review the generated SecretProviderClass and Helm/controller overrides.
   Update region, image repository/digest, controller VPC ID, workload role
   bindings, endpoints and any certificate/WAF ARNs from destination outputs.
   Do not apply source manifests unchanged or treat preparation placeholders as
   deployed resource IDs.

Use the CA guidance in [RDS TLS certificates](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html).

## 5. Use an isolated destination Kubernetes context

Use `source scripts/eks-env.sh` for the active destination. All standard
entrypoints now read the tracked `scripts/eks-target.json`. The private
`destination-env.sh` remains a compatibility entrypoint. The loader sets the
explicit `MEEPS_EKS_*` target values and loads the access wrappers. The helper validates the destination account, Region,
Terraform variables, state and kubeconfig before any endpoint update. After the
verified migration, its private environment enables automatic restricted `/32`
refreshes for hotspot changes. To restore the terminal:

```bash
source scripts/eks-env.sh
kubectl config current-context
```

To recreate the destination kubeconfig explicitly:

```bash
export MEEPS_EKS_AUTO_REFRESH=0
export AWS_PROFILE=meeps-753833838884
export AWS_REGION=eu-north-1
export AWS_DEFAULT_REGION=eu-north-1
export KUBECONFIG="$PWD/.migration/753833838884-eu-north-1/kubeconfig"

aws eks update-kubeconfig \
  --profile meeps-753833838884 \
  --region eu-north-1 \
  --name meeps-eks-helm-dev-eks \
  --role-arn arn:aws:iam::753833838884:role/meeps-eks-helm-dev-admin-role \
  --alias users-posts-app-stockholm \
  --kubeconfig "$KUBECONFIG"

kubectl --kubeconfig "$KUBECONFIG" config current-context
```

Cluster-creator Kubernetes administration is disabled in this project, so the
admin-role assumption is required for API access. Confirm that role ARN from
Terraform outputs. Confirm the actual destination cluster name first; replace
the example name if different. Verify the kubeconfig cluster ARN/account and
endpoint before each deployment. Pass the explicit kubeconfig to Helm as well.

## 6. Validate, cut over, then review source cleanup

Verify node/add-on readiness, controller identity, CSI mounts, destination image
pulls, private RDS connectivity with verified TLS, migration success, API
`/health` and `/ready`, and users/posts CRUD with persistence after pod restart.
Compare restored data and Alembic revision with the source backup. Enable ingress
only when needed, and verify its ALB, DNS and any TLS certificate in Stockholm.

Save sanitized evidence and review destination costs. Retain the source and
backups until the restored application passes these checks and any final writes
are accounted for. Cleanup is a separate reviewed destructive action. Remove
Kubernetes-created ALBs through their Ingress/controller before destroying EKS,
as described in [the cost and cleanup plan](../cost-security-notes/eks-helm-cost-and-cleanup.md).
Confirm RDS backups and ownership of both Terraform states before destruction.
Finally verify orphaned NAT gateways, IPv4 addresses, volumes, load balancers,
snapshots and other billable resources; closing a browser or changing profiles
does not remove them.

## Open the rebuilt API locally

From the repository root, use the new account environment and start a local
port-forward in a terminal:

```bash
source scripts/eks-env.sh
kubectl -n meeps-dev port-forward service/meeps-api 8000:80
```

While that command runs, open `http://localhost:8000/docs`. The application is
running with fresh data; the verification created one example user and post.
The EKS nodes, NAT gateway and RDS instance consume account credits while they
remain provisioned. Keep the private migration directory and both state stores;
do not regenerate it over the deployed environment.

## Subsequent application releases

Use `application/users-posts-app/scripts/package.sh --tag UNIQUE_TAG`, then
`deploy.sh --image-digest` with the verified digest. The maintained deploy command
uses a separate schema Helm release while keeping the API Deployment enabled.
The two-phase same-release deployment earlier in this runbook was for the initial
fresh bootstrap; do not repeat that phase sequence for application upgrades.
Use `rollback.sh --revision` for a successful API release revision; it does not
run database downgrades. See `scripts/README.md` for the current commands.
