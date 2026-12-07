# AWS Migration and Project Change Handover

**Project:** Users and Posts API (`users-posts-app`)  
**Repository:** `aws-eks-helm-deployment`  
**Prepared for:** Technical Lead / Senior Cloud Engineer  
**Date:** 2 December 2026, Africa/Lagos  
**Scope:** Account rebuild, application reorganization, operational script updates, resource renaming, live cutover and documentation through the completed naming cutover.

**Dated addendum:** Section 13 records the subsequent 3 December 2026 source
cleanup. The original cutover observations below remain the 2 December record.

## 1. Executive summary

The application was rebuilt and deployed into AWS account **`753833838884`**, in **Stockholm (`eu-north-1`)**, after access to the previous account became unavailable. The owner chose a fresh destination deployment so project delivery could continue without waiting for source-account recovery.

This was a **rebuild and redeployment from local source**, rather than an in-place transfer of AWS resources. The old account's database records, ECR images, secrets and Terraform resource state were not transferred. A new private PostgreSQL database was initialized, the application image was rebuilt and published to destination ECR, and the infrastructure was provisioned against independent destination state.

Subsequent work standardized the application name, reorganized its directory, updated the operating scripts, and replaced the overloaded `meeps-api` resource identity with separate names for each component. The renamed release was deployed alongside the original destination release, verified, and then the obsolete release and workload identity were retired.

At the last recorded verification:

| Check | Recorded result |
| --- | --- |
| Application Helm release | `users-posts-dev` deployed |
| API Deployment | `users-posts-api`, two ready replicas |
| Service | `users-posts-svc`, routing verified |
| Database connection | PostgreSQL TLS verified; `sslmode=verify-full` |
| Destination data preservation during renaming | Passed, including persistence after restart |
| Old destination release and identity | Retired |
| Final full Terraform plan | No changes, exit code `0` |
| Operational script tests | 161 passed |
| Application tests | 29 passed |

The detailed final evidence was recorded at **`2026-12-02T13:03:34+01:00`**. This handover was compiled from repository configuration and saved evidence; preparing it did not perform a new deployment or a fresh AWS inventory. Operational status and versions below describe that checkpoint.

## 2. Source, destination and data boundaries

| Item | Previous environment | Current destination |
| --- | --- | --- |
| AWS account | `256748318717`, identified from existing project configuration | `753833838884`, explicitly selected by the owner and verified with STS |
| AWS Region | London, `eu-west-2` | Stockholm, `eu-north-1` |
| Account access | Sign-in unavailable; reported Free Plan expiration and lost root MFA access | Authenticated through named profile `meeps-753833838884` |
| Infrastructure | Live source inventory was not recovered or confirmed | Newly provisioned from Terraform configuration |
| Application image | Source registry access was not required | Rebuilt from local source and published to new ECR |
| PostgreSQL records | Not recovered or copied | Fresh database at rebuild; later destination records preserved during naming cutover |
| Secret values | Not copied | Destination application credentials initialized separately |
| Terraform state | Original source ownership retained separately | Independent destination backend and bootstrap state |

Source-account recovery was kept outside the delivery path. No source-account teardown, account closure, billing-plan upgrade or resource modification was performed as part of this work. Abandoning the source account for delivery does not establish that its resources have been deleted or that its billing position is resolved.

Two different data events must be distinguished:

1. **Account rebuild:** fresh destination data; original old-account records were not recovered.
2. **Naming cutover:** all captured baseline destination records were retained. The baseline contained two users and one post. A new verification user and post were also created and remained available after an API rollout restart.

Alembic rebuilt/validated the schema; it did not recover source-account application records.

## 3. Destination infrastructure and state changes

### 3.1 Independent Terraform working environment

A separate working environment was created under the Git-ignored directory:

```text
.migration/753833838884-eu-north-1/
├── bootstrap-state/
├── infrastructure/terraform/environments/dev/
├── infrastructure/terraform/modules/
├── manifests/
├── kubeconfig
├── config-backups/
└── migration and verification metadata
```

The preparation helper copies configuration and provider checksums while excluding source state, credentials, local variables, saved plans and `.terraform` backend metadata. It rejects an existing destination directory rather than overwriting a deployed environment. Region replacement in SecretProviderClass preparation now works independently of the source Region.

The deployed private Terraform tree contains **copies** of the modules, not symlinks to the tracked source. Relevant identity/default changes were synchronized into that active tree before planning and applying. Future source changes must likewise be reviewed and synchronized deliberately; editing the tracked module alone does not update the copied working configuration.

### 3.2 State bootstrap and backend

Added `infrastructure/terraform/bootstrap-state/` as a separate Terraform root. Its successful initial apply added **five resources**, with no changes or deletions.

| Setting | Destination value/control |
| --- | --- |
| State bucket | `meeps-terraform-state-753833838884-eu-north-1` |
| Application state key | `aws-eks-helm-deployment/dev/terraform.tfstate` |
| Bucket encryption | AES256 server-side encryption |
| Recovery | S3 versioning enabled |
| Access | Public access blocked; bucket-owner-enforced ownership |
| Destruction safeguards | `force_destroy=false`; lifecycle `prevent_destroy=true` |
| Application backend locking | S3 lockfile enabled with `use_lockfile=true` |
| Bootstrap backend | Separate local state, retained privately |

The source resource state was not copied into the destination backend, and Terraform `-migrate-state` was not used to imply an account transfer. Both the private bootstrap state and the destination application backend must be preserved.

### 3.3 Provisioned application infrastructure

The initial destination infrastructure apply added **57 resources**, with zero changes and zero deletions at that stage. This is an apply result, not a claim that the environment consists of only 57 AWS objects; managed services also create supporting resources.

| Component | Configuration used in the rebuild |
| --- | --- |
| Network | VPC `10.60.0.0/16`; public, private EKS and isolated RDS subnet tiers |
| Availability Zones | `eu-north-1a`, `eu-north-1b` |
| Outbound connectivity | One development NAT gateway and Elastic IP |
| EKS | `meeps-eks-helm-dev-eks`, Kubernetes `1.36`, standard support policy |
| Compute | Managed node group `meeps-eks-helm-dev-ng`; two Linux AMD64 `t3.small` On-Demand nodes |
| Node security | Private subnets, no public IP or SSH key; IMDSv2 required; metadata hop limit `1`; encrypted 30 GiB GP3 root volumes |
| ECR | New `users-posts-app` repository in the destination account |
| RDS | `meeps-eks-helm-dev-postgres`; private PostgreSQL `15.20`; `db.t4g.micro`; encrypted 20 GiB GP3 storage; database `users_posts` |
| Database availability | Single-AZ development configuration |
| Database network access | PostgreSQL access restricted to the configured EKS security-group boundary |
| IAM/workload access | EKS administrator role/access entry, controller IAM/IRSA prerequisites and application Pod Identity |
| Logging | EKS control-plane logging with short development retention |

EKS private endpoint access remains enabled. Public API endpoint access is restricted to approved IPv4 `/32` addresses. Hotspot address changes were handled through the guarded Terraform endpoint-refresh flow, rather than opening the API to a broad CIDR.

Cluster-creator Kubernetes administration is disabled; API access uses the dedicated EKS administrator role and access-policy association. The configured kubeconfig assumes that role. Database ingress is bounded by the selected EKS cluster/workload security group, not a separate per-Pod security-group boundary.

Tracked Terraform defaults, Availability Zones and backend/variable examples were updated to the destination account and Stockholm. The AWS provider now supports an explicit expected-account guard, defaulting to the selected destination. The deployed destination configuration sets `create_ecr_repository=true`; the reusable source default remains `false` for configurations that only look up an existing repository. That switch must not be toggled casually against an established state.

### 3.4 Add-ons and load balancer controller

The rebuild used these recorded pins:

| Component | Version |
| --- | --- |
| VPC CNI | `v1.22.4-eksbuild.14` |
| CoreDNS | `v1.14.7-eksbuild.35` |
| kube-proxy | `v1.36.0-eksbuild.65` |
| EKS Pod Identity Agent | `v1.4.1-eksbuild.3` |
| Managed Secrets Store CSI/ASCP provider | `v3.2.0-eksbuild.1` |
| AWS Load Balancer Controller chart/application | `3.6.3` / `v3.6.3` |

The controller was installed as a separate Helm release and verified at two ready replicas during the rebuild. Its development values now select `eu-north-1`. These were deployment pins, not a claim that every version was newly upgraded during renaming.

Application ingress remained disabled. The completed work did not establish a public application ALB, DNS endpoint or ACM certificate route.

## 4. Application layout, naming and image delivery

### 4.1 Directory and local-development changes

The source originally lived directly under `application/`. It was reorganized so the final layout is:

```text
application/
└── users-posts-app/
    ├── app/
    ├── alembic/
    ├── tests/
    ├── scripts/
    │   └── legacy-ec2/
    ├── Dockerfile
    ├── compose.yaml
    ├── requirements.txt
    └── application configuration files
```

The Dockerfiles, dependency files, tests, Alembic history and application configuration moved with the application. Build contexts, script wrappers, CI working directories, cache paths and documentation links were updated to the nested path.

The Alembic configuration test was changed to invoke `python -m alembic`, keeping the command tied to the active interpreter after relocation. A comparison against the original tracked application found all 39 original files present in the nested layout; 31 were byte-identical. Business routes, models, database migration files, requirements and the Dockerfile were retained.

The local virtual environment was retained and its path-dependent launchers/activation configuration were repaired for the new location. This was a local workstation repair; another engineer should create a fresh virtual environment rather than reuse machine-specific launchers.

Additional naming changes:

| Item | Before | After |
| --- | --- | --- |
| API documentation title | `Meeps Users and Posts API` | `Users and Posts API` |
| Compose project | `meeps-users-posts` in the original tracked application | `users-posts-app` |
| Default local Compose image | `meeps-users-posts-api:compose` | `users-posts-app:compose` |
| CI image tag | `meeps-users-posts-api:ci-validation` | `users-posts-app:ci-validation` |
| Application/ECR repository name | Standardized during rebuild | `users-posts-app` |

`.env.example` was updated; no production credential file was created from it. Changing the Compose project name changes Docker's default local resource namespace. Existing volumes were not deleted or migrated by this naming change.

Local VS Code exclusions hide `**/.ruff_cache` and `.migration` in Explorer. Neither directory was deleted. `.migration/` was also added to Git exclusions because it holds operational state and private artifacts. Explorer hiding is a local convenience, not an access-control mechanism.

### 4.2 Rebuilt and published images

The existing multi-stage, non-root application Dockerfile was used to rebuild from local source without access to the old ECR account. The container hardening and application health/readiness implementation were retained, rather than introduced entirely by this migration.

| Build phase | Tag | Verified destination digest |
| --- | --- | --- |
| Initial fresh-account deployment | `migration-20261202` | `sha256:5d345a99038ffc61645d72a2483c5cb2e6a28ec69719364c0595570451b53e3b` |
| Final application-title/naming deployment | `naming-20261202` | `sha256:d7a47fab3e9f28c400ed5319dd0336be03b7045d58399ed8aa7ca7cdde229ae8` |

Final deployed image:

```text
753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app@sha256:d7a47fab3e9f28c400ed5319dd0336be03b7045d58399ed8aa7ca7cdde229ae8
```

Packaging verified destination account/repository ownership, immutable tags, Linux AMD64 architecture and agreement between the locally pushed digest and destination ECR. The final image was also checked for non-root UID/GID `10001` and the updated API title. Destination ECR has AES256 encryption, scan-on-push enabled and a lifecycle rule expiring only untagged images after seven days; tagged rollback images are retained by that rule. Enabling scanning is not evidence of a separately reviewed clean vulnerability report.

The final digest was synchronized across shared Helm image values, development/production-reference Kustomize image pins, the database-bootstrap manifest and private Helm overrides. Development values/overlays now use the actual Stockholm ECR URI. Shared/base/production-reference placeholders remain deliberate reference settings and require environment-specific review before production use.

## 5. Database, secrets and regional TLS

The destination RDS instance was created fresh. Its administrator password is RDS-managed. A separate application role (`meeps_app`) and application credential secret were initialized through the guarded bootstrap flow. Administrator credentials were not given to the application.

Terraform manages Secrets Manager metadata and IAM access; actual application secret values are maintained outside Terraform state. The application reads its connection information from a CSI-mounted secret file, using Pod Identity permissions restricted to the assigned application secret.

The application role is limited to `secretsmanager:GetSecretValue` and `secretsmanager:DescribeSecret` for that assigned secret. CSI delivery does not synchronize these credentials into a native Kubernetes Secret. Existing pod settings retain non-root execution, a read-only root filesystem, dropped capabilities, RuntimeDefault seccomp, probes and resource limits. The application secret permissions are separate from worker-node and controller IAM permissions.

| Item | Current value |
| --- | --- |
| Database | `users_posts` |
| Application database user | `meeps_app` |
| Secrets Manager path | `meeps/eks-helm/dev/database` |
| Mounted application secret | `/mnt/secrets-store/database.json` |
| RDS CA ConfigMap | `meeps-rds-ca` |
| Regional CA file | `/mnt/rds-ca/eu-north-1-bundle.pem` |
| PostgreSQL client mode | `sslmode=verify-full` |

A Stockholm CA bundle and ConfigMap were added, and bootstrap/manifests were updated to the matching Region, ConfigMap key and mount path. London CA artifacts remain explicitly labelled historical references. Both ConfigMap definitions use the same object name; only the appropriate regional definition should be applied.

`bootstrap-rds-credentials.py` now validates the selected account, distinct administrator/application secret ARNs, Region, exact cluster and endpoint before retrieving credentials or executing bootstrap commands. Existing initialized application credentials are preserved. Security checks use explicit runtime conditions, including the remote bootstrap code, so `python -O` cannot disable them.

The fresh bootstrap verified TLS and migration permissions before enabling the API. The later naming cutover did not recreate RDS or rotate the initialized application credential. It verified a PostgreSQL TLS session (`TLSv1.2` at that checkpoint), hostname verification and the Stockholm CA path.

## 6. Separate Kubernetes and Helm identities

The overloaded `meeps-api` identity was removed from active application resource naming. The chart moved from `helm/meeps-api/` to `helm/users-posts-chart/`, and template helpers now use explicit resource-name values rather than deriving every object from the release name.

| Component | Earlier identity | Current identity | Final state |
| --- | --- | --- | --- |
| Chart directory/name | `helm/meeps-api/` / `meeps-api` | `helm/users-posts-chart/` / `users-posts-chart` | Source chart |
| Application Helm release | `meeps-api` | `users-posts-dev` | Deployed |
| Deployment | `meeps-api` | `users-posts-api` | Two ready replicas |
| Service | `meeps-api` | `users-posts-svc` | Deployed, routing verified |
| ServiceAccount | `meeps-api` | `users-posts-sa` | Platform-managed |
| Application ConfigMap | `meeps-api-config` | `users-posts-config` | Deployed |
| SecretProviderClass | `meeps-api-database` | `users-posts-db-secrets` | Platform-managed |
| PodDisruptionBudget | `meeps-api` | `users-posts-pdb` | Deployed |
| Ingress | Release-derived shared name | `users-posts-ingress` | Optional, disabled |
| HPA | Release-derived shared name | `users-posts-hpa` | Reference only, disabled in live dev |
| NetworkPolicy | Release-derived shared name | `users-posts-netpol` | Reference only, disabled in live dev |
| Schema Helm release | Earlier script contract used `meeps-api-schema` | `users-posts-schema` | Transient; removed after success |
| Schema ConfigMap | Earlier schema-specific contract | `users-posts-schema-config` | Transient; removed after success |
| Migration Job | Earlier chart/script migration naming | `users-posts-migrate` | Transient; removed after success |

The namespace remains `meeps-dev`; production references use `meeps-prod`. Existing AWS names retain the `meeps-eks-helm-dev-*` prefix, including the EKS cluster, node group, RDS instance and application IAM role. The AWS secret path, CA ConfigMap and load balancer controller identity were also retained. This avoided unnecessary infrastructure replacement while making application identities distinct.

Helm and Kustomize labels/selectors were updated consistently: `app.kubernetes.io/name=users-posts-chart`, release instance `users-posts-dev` (or `users-posts-prod` in production references), and separate API/migration components. Ingress backends, HPA targets, PDB selectors, configuration references, ServiceAccounts and CSI references were checked together.

Kustomize remains an alternative rendering package. Its ConfigMap generator retains content-hashed names such as `users-posts-config-<hash>`. Production release-label changes use targeted patches so they do not accidentally change the NetworkPolicy DNS peer selector. Kustomize was not applied over the live Helm-owned resources.

### 6.1 Live rename and Pod Identity transition

The release rename used a parallel deployment instead of adopting old objects or mutating immutable Deployment selectors:

1. Added a temporary legacy-ServiceAccount set to the Terraform Pod Identity module/root, and changed associations to keyed `for_each` instances. A `moved` block preserved the original association's state address.
2. Reviewed and applied a transition plan adding the `users-posts-sa` association and allowing both exact ServiceAccounts in the existing role trust policy: **one add, one in-place change, zero destroys**. Cluster and namespace trust restrictions remained in place.
3. Created the new platform ServiceAccount and SecretProviderClass alongside the healthy old application.
4. Ran the isolated schema release, installed `users-posts-dev`, and verified the new API, Service, secret access, TLS, baseline records and restart persistence.
5. Saved the old Helm values/manifest and platform definitions under the private cutover backups. Verified that the old release owned only its expected Deployment, Service, ConfigMap and PDB, then uninstalled it.
6. Confirmed no remaining Pods used the old ServiceAccount and removed the obsolete platform ServiceAccount/SecretProviderClass.
7. Applied the reviewed final identity plan: remove only the retired association and narrow trust to `users-posts-sa`. The legacy identity set is now empty. A final full Terraform plan returned no changes.

At the 2 December checkpoint, the `moved` block was retained as state-migration history; its old literal was not an active workload identity. See section 13 for the subsequent source cleanup. Database data and credentials were preserved. There is no recorded public-ingress cutover or continuous external availability test, so the parallel transition should not be described as a measured zero-downtime production migration.

## 7. Operational scripts and workstation changes

### 7.1 Shared destination configuration

Added `scripts/eks-target.json` and the validated loader `scripts/eks_target.py`. The tracked configuration contains target metadata, not credentials:

```json
{
  "account_id": "753833838884",
  "region": "eu-north-1",
  "profile": "meeps-753833838884",
  "cluster_name": "meeps-eks-helm-dev-eks",
  "context": "users-posts-app-stockholm",
  "terraform_root": ".migration/753833838884-eu-north-1/infrastructure/terraform/environments/dev",
  "kubeconfig": ".migration/753833838884-eu-north-1/kubeconfig",
  "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem"
}
```

The loader validates account/Region/profile fields and constrains resolved private paths to the repository, including symlink-escape checks. Operational tools use this shared selection instead of inherited London defaults. An earlier incorrectly bound destination profile was rejected; `meeps-753833838884` is the verified active profile.

### 7.2 Script change inventory

| File or entrypoint | Material change |
| --- | --- |
| `scripts/prepare-account-migration.py` | Added offline isolated destination preparation, strict inputs, private file creation, overwrite protection and source-independent Region replacement |
| `scripts/eks_target.py` / `eks-target.json` | Added common validated target model and shell export support |
| `scripts/eks-env.sh` | Loads the selected destination in Bash/zsh; clears stale credential/TF overrides; checks local context/cluster ARN; sources guarded wrappers |
| `scripts/load-eks-context.sh` | Adds read-only STS, Terraform-output, live-cluster, endpoint and controller metadata agreement checks before exporting operational values |
| `scripts/eks-shell.sh` | Selects the target for project terminals while preserving unrelated AWS environments outside the project |
| `scripts/eks-access.py` | Retargeted account/state/context discovery and strengthened the restricted endpoint-refresh checks; rejects partial/conflicting target selections |
| `scripts/install-eks-access.py` | Backs up and repoints only project-owned kubeconfig links; preserves unrelated files/links and shell configuration; repeat installation is idempotent |
| `scripts/bootstrap-rds-credentials.py` | Adds common-target/account/secret/cluster/endpoint guards, regional CA input and optimization-safe runtime checks; retains initialized credentials |
| `scripts/validate-node-security.py` | Verifies destination identity/state/kubeconfig before node checks; retains private-node, volume, zone, tag and IMDS validation |
| `scripts/eks-app.py` | Added guarded ECR build/publish, digest-based Helm deployment, schema-release isolation, readiness wait and explicit-revision rollback |
| `scripts/validate-packaging.sh` | Updated chart/names/digest/repository assertions; checks cross-references and schema isolation; explicitly disables automatic AWS endpoint refresh for offline validation |
| `scripts/validate-kustomize.py` | Updated expected resources, environments, registry mappings, generated ConfigMaps, selectors, identity and security assertions |
| `application/users-posts-app/scripts/{package,deploy,rollback}.sh` | Replaced the normal EC2/ZIP flow with thin wrappers around the maintained EKS command |
| `application/users-posts-app/scripts/legacy-ec2/` | Preserves earlier EC2/systemd scripts behind `MEEPS_ALLOW_LEGACY_EC2=1`; missing original service artifact/layout is documented |

The workstation installer was actually run with backups and then repeated to confirm idempotency. The project kubeconfig alias and default kubeconfig link were repointed to the selected destination. The private `destination-env.sh` now delegates to the maintained environment loader. These local links/hooks are not automatically reproduced by cloning the repository.

The one-off private rebuild script is guarded against replay after successful deployment. It is retained as recovery/history material, not the normal upgrade mechanism.

### 7.3 Release behavior and compatibility fixes

Packaging requires an explicit image tag, verifies the destination repository and architecture, authenticates to ECR without printing the registry password, pushes and verifies the immutable digest.

Deployment checks the account, ECR image, Terraform state, live EKS identity and kubeconfig endpoint. It runs migrations in `users-posts-schema`, whose validated manifest may contain only the dedicated ConfigMap and Job. A migration failure blocks the application upgrade. The application release remains enabled while schema migrations run, and the chart rejects enabling application deployment and migration together. It also rejects sharing the application/schema ConfigMap names.

Rollback requires an explicit successful revision of `users-posts-dev`, a destination image and the expected component-name contract. It waits for readiness and does not run automatic database downgrades. The old release's revision history is separate; it is not an application rollback revision in the new release.

Live deployment exposed a Helm 4 incompatibility: `helm list --all` is no longer supported. The deployment stopped before application writes, the script was corrected to use explicit status filters (including pending states), and the retry succeeded. Automated release-listing compatibility tests were added; the remaining Helm command options were manually verified against the installed CLI help.

The access helper retains a narrowly scoped mutation capability: automatic refresh can update the expected cluster's endpoint `/32` allowlist when the operator's public IP changes. It reviews a locked saved Terraform plan and rejects unrelated changes, imports, replacements and unexpected state. Use `MEEPS_EKS_AUTO_REFRESH=0` for commands that must not trigger that repair.

## 8. CI, tests and documentation

The existing GitHub Actions validation workflow was updated for the nested application path, dependency/cache paths, Docker build context and `users-posts-app:ci-validation` image name. A new operational-script job runs the offline Python unit suite and shell-entrypoint syntax checks without AWS credentials.

Existing dependency auditing, container build/architecture checks, Terraform validation, Helm/Kustomize validation and repository secret scanning remain configured. This work does not claim a new remote GitHub Actions run passed; recorded results are the local checks and live deployment checks described below. Automated production deployment was not added.

Added or expanded script tests cover wrong-account/Region selection, state/context/endpoint mismatch, path validation, environment isolation, installer backup/idempotency, database bootstrap checks, image/release guards, migration separation, rollback selection and Helm compatibility. Final recorded totals were 161 script tests and 29 application tests. Earlier evidence retains smaller test counts from its own checkpoints.

Documentation work updated the root/application/script READMEs, Terraform guides, Helm/Kustomize/platform guides, architecture, naming/ownership/version standards, migration runbook, and cost/cleanup notes. Broken links and malformed Markdown/code fences found during review were repaired. Earlier process notes were archived under `docs/history/`; diary/evidence indices clearly identify dated material.

The final documentation audit checked **42 existing documentation files**: 28 current Markdown guides/indices, 13 historical Markdown files and one extensionless Alembic README. Local links, code fences and whitespace checks passed. All **92 original raw evidence files** remained byte-identical. Those audit counts preceded creation of this handover; this new file is checked separately.

Historical names, Regions and account IDs were deliberately retained in original captures. Remaining old identifiers in state-migration blocks and negative tests are also intentional; they do not select the active deployment.

## 9. Validation record and limits

| Validation | Recorded outcome / boundary |
| --- | --- |
| Destination state bootstrap | 5 added, 0 changed, 0 destroyed |
| Initial destination infrastructure | 57 added, 0 changed, 0 destroyed |
| Terraform formatting and validation | Passed |
| Final full destination Terraform plan | No changes, exit `0`, legacy identity set empty |
| Initial API/controller readiness | Both 2/2 during rebuild |
| Renamed API readiness | 2/2, including post-cleanup Service readiness |
| Image verification | Exact ECR digest, Linux AMD64, non-root UID/GID `10001`, updated title |
| Helm/Kustomize | Lint/render/inventory/security/reference/selector and schema-isolation checks passed |
| Application | Health, readiness, Service DNS routing, user/post create/read passed |
| PostgreSQL | TLS, hostname verification, regional CA and initial migration permissions passed |
| Persistence | Baseline records and verification records available after API restart |
| Node security | Private addressing, zones/count/type, encryption, tags, IMDSv2/hop limit checks passed |
| Local tests | 161 script tests + 29 application tests passed |
| Lint/syntax | Focused Ruff, Bash/zsh and whitespace checks passed |
| Public ingress / production HA / restore drill | Not established by these checks |

Primary evidence:

- [Fresh-account rebuild validation](../evidence/migration-2026-12-02/rebuild-validation.txt).
- [Operational script update validation](../evidence/migration-2026-12-02/scripts-update-validation.txt).
- [Final naming-cutover JSON](../evidence/migration-2026-12-02/naming-cutover-validation.json).
- [Evidence context and phase boundaries](../evidence/migration-2026-12-02/README.md).

These files contain sanitized results, not passwords, session tokens or database connection strings. This report likewise excludes secret values and private state contents.

## 10. Current operating entrypoints

Run from the repository root with the required AWS CLI, Terraform, Helm, kubectl, Docker and Python tools installed. An authorized engineer must authenticate independently and obtain the required private environment configuration securely; a clone alone does not contain the deployed `.migration` tree.

Restore and verify the selected environment:

```bash
aws login --profile meeps-753833838884 --region eu-north-1
source scripts/eks-env.sh
source scripts/load-eks-context.sh
aws sts get-caller-identity
kubectl config current-context
```

Inspect the application without automatic endpoint repair, then access it locally:

```bash
MEEPS_EKS_AUTO_REFRESH=0 kubectl -n meeps-dev get deployment users-posts-api
MEEPS_EKS_AUTO_REFRESH=0 kubectl -n meeps-dev get service users-posts-svc
kubectl -n meeps-dev port-forward service/users-posts-svc 8000:80
```

While forwarding runs, the API documentation is available at `http://localhost:8000/docs`. If API access is blocked after an operator IP change, inspect the guarded access helper rather than broadening the endpoint CIDR manually.

For a future intended release, choose a new immutable tag and use the verified digest emitted by packaging:

```bash
bash application/users-posts-app/scripts/package.sh --tag NEW_UNIQUE_TAG
bash application/users-posts-app/scripts/deploy.sh --image-digest "$IMAGE_DIGEST"
```

For an explicitly selected successful application revision:

```bash
helm history users-posts-dev -n meeps-dev
bash application/users-posts-app/scripts/rollback.sh --revision "$HELM_REVISION"
```

`IMAGE_DIGEST` and `HELM_REVISION` are operator-selected values, not predefined environment defaults. Do not rerun initial bootstrap, regenerate over `.migration/`, or use the archived EC2 workflow for routine EKS upgrades. Review database compatibility before upgrade or rollback.

## 11. Remaining work and technical-lead review points

| Area | Handover position / next decision |
| --- | --- |
| Source account | Recovery, live inventory, residual resources and billing remain unresolved; no source cleanup is evidenced |
| Data recovery | Original source records were not recovered; any later recovery requires a separate verified restore/reconciliation plan |
| Destination costs | EKS, nodes, NAT, RDS, storage, IPv4 and logs remain provisioned and consume usage; confirm current credits, expiry, budgets and notification delivery |
| Account-plan snapshot | Initial destination preflight recorded FREE/ACTIVE and `$100` credit; this is historical and is not the current remaining balance or a new eligibility determination |
| Availability | One NAT and Single-AZ RDS are development choices; production HA and failure testing remain separate work |
| RDS recovery safeguards | Current development configuration has one-day automated retention, deletion protection disabled, `skip_final_snapshot=true` and `delete_automated_backups=true`; establish and verify required backups before teardown or production use |
| State portability | Preserve the destination S3 state and private local bootstrap state; arrange a secure reproducible operator handover and account access |
| Copied Terraform root | Review/synchronize source changes into the active private working copy; avoid divergence or initializing the old source backend accidentally |
| Public access | Ingress, ALB routing, DNS and application TLS/certificate setup are not deployed |
| Production references | HPA needs metrics; NetworkPolicy enforcement, production identity/secrets, infrastructure, capacity and approved ingress settings require their own verification |
| Secret lifecycle | Automatic application-secret rotation and live connection reload are not configured |
| Delivery/repository review | Changes are present in the local working tree; no dedicated reviewed commit/PR or remote CI success is claimed by this handover. Review the diff, preserve moves, and run the repository workflow before merging |
| Release/database compatibility | Keep future migrations compatible with running/rollback revisions; application rollback does not restore prior database state |

The successful development rebuild and naming cutover do not constitute production-readiness or disaster-recovery sign-off.

## 12. Repository review map

Paths below are relative to the repository root. Together they identify the implementation areas to review alongside the evidence.

| Area | Principal files/directories |
| --- | --- |
| Application move/runtime naming | `application/users-posts-app/`, especially `app/main.py`, `compose.yaml`, `.env.example` and `scripts/` |
| Application Helm chart | `helm/users-posts-chart/Chart.yaml`, `values*.yaml`, `templates/`, `README.md`; replaces `helm/meeps-api/` |
| Controller Region | `helm/platform/aws-load-balancer-controller/values-dev.yaml` |
| Terraform account/Region/backend examples | `infrastructure/terraform/environments/dev/{variables.tf,providers.tf,network-variables.tf,terraform.tfvars.example,backend.hcl.example}` |
| ECR creation/outputs | `infrastructure/terraform/environments/dev/{ecr.tf,network-outputs.tf}` |
| Identity transition | `infrastructure/terraform/environments/dev/application-identity.tf`; `infrastructure/terraform/modules/application-pod-identity/{association.tf,iam.tf,outputs.tf,variables.tf}` |
| State bootstrap | `infrastructure/terraform/bootstrap-state/` |
| Development platform | `kubernetes/platform/application-identity/`, `secrets/`, `database-tls/`, `tests/` |
| Alternative manifests | `kustomize/base/`, `kustomize/overlays/{dev,prod,dev-migration}/` |
| Operational tooling | `scripts/` and `scripts/tests/`; see the detailed script inventory in section 7 |
| CI | `.github/workflows/validate.yml` |
| Private-artifact exclusion | `.gitignore`; local ignored `.vscode/settings.json` |
| Current guidance/history | `README.md`, `docs/README.md`, `docs/architecture/`, `docs/standards/`, `docs/runbooks/`, `docs/cost-security-notes/`, `docs/history/` and evidence/diary indices |

Current reference guides:

- [Naming and resource identities](../standards/eks-helm-naming-and-tags.md).
- [Ownership boundaries](../architecture/ownership-boundaries.md).
- [Active rebuild/deployment runbook](../runbooks/aws-account-migration.md).
- [Operational script guide](../../scripts/README.md).
- [Version pins](../standards/eks-version-and-addons.md).
- [Cost, backup and cleanup considerations](../cost-security-notes/eks-helm-cost-and-cleanup.md).

## 13. Addendum: completed-transition source cleanup, 3 December 2026

After the verified 2 December release cutover and retirement of the old identity,
the temporary root/module legacy-ServiceAccount variables, identity union and
completed state-migration `moved` block were removed from the current Terraform
source. Current configuration manages only `users-posts-sa`; IAM trust remains
restricted to the exact cluster, namespace and ServiceAccount.

The association retains `for_each = toset([var.service_account_name])`, preserving
the deployed keyed address
`aws_eks_pod_identity_association.application["users-posts-sa"]`. This avoids an
address change while removing transition-only configuration. The tracked and
active private Terraform configuration were synchronized, and formatting and
validation passed. The full refreshed destination plan reported **no changes,
exit `0`**, and refreshed only the existing application association keyed by
`users-posts-sa`. No apply, manual state modification, workload rollout or
database operation was performed.

See [the sanitized 3 December cleanup verification](../evidence/migration-2026-12-02/legacy-identity-cleanup-2026-12-03.json).
Separate supplemental JSON-plan and state-list inspections timed out after the
full plan had passed; the association-address check therefore uses the completed
plan refresh log. The original 2 December cutover evidence and observations
above remain unchanged.

