# Stockholm deployment and account-rebuild operations

The active target is account `753833838884`, Stockholm (`eu-north-1`), profile
`meeps-753833838884`, namespace `meeps-dev`. Target settings are tracked in
`scripts/eks-target.json`. Application source is `application/users-posts-app/`;
the image/ECR repository is `users-posts-app`.

The naming cutover passed on 2 December 2026. Release `users-posts-dev` has two
ready `users-posts-api` replicas behind `users-posts-svc`, using
`users-posts-sa` and `users-posts-db-secrets`. Health, service routing, regional
verified PostgreSQL TLS and persistence after restart passed. Baseline
destination records and credentials were preserved; the old release, obsolete
platform objects and legacy identity were retired. At that checkpoint, the
legacy identity set was empty and the final full Terraform plan reported no
changes.

See [the sanitized cutover verification](../evidence/migration-2026-12-02/naming-cutover-validation.json),
[the current naming standard](../standards/eks-helm-naming-and-tags.md), and
[the dated earlier rebuild records](../evidence/migration-2026-12-02/README.md).
Optional Ingress, HPA and NetworkPolicy were not deployed; the transient schema
release and migration resources were removed after success.

## 1. Load and verify the target

From the repository root:

```bash
aws login --profile meeps-753833838884 --region eu-north-1
source scripts/eks-env.sh
aws sts get-caller-identity
kubectl config current-context
```

STS must return `753833838884`; the configured context is
`users-posts-app-stockholm`. The scripts select the expected account, region,
profile, private Terraform working root and kubeconfig. They reject mismatched
state, cluster and endpoint metadata before deployment or endpoint repair.

The guarded access helper updates only an approved public IPv4 `/32` after a
hotspot address change. It checks the locked saved plan and existing cluster
identity before applying that one change. To inspect or explicitly refresh:

```bash
python3 scripts/eks-access.py status
eks-connect
```

Use `MEEPS_EKS_AUTO_REFRESH=0` for a command that must skip automatic endpoint
repair. It does not repair failed internet connectivity or expired credentials.

## 2. Keep the working state independent

The existing destination artifacts are under ignored
`.migration/753833838884-eu-north-1/`. They include the destination kubeconfig,
Terraform root, local variable/backend files, private logs and recovery files.
VS Code hides the directory from Explorer; its files remain required by the
operational scripts. Do not delete or regenerate over this deployed directory.

The application state is stored in the destination-owned bucket
`meeps-terraform-state-753833838884-eu-north-1`, key
`aws-eks-helm-deployment/dev/terraform.tfstate`. The separate state-bootstrap
root has its own local state. Both state stores and recovery artifacts must be
preserved. Check ownership, encryption, versioning, public-access blocking and
lock permissions before initializing a different working copy.

A fresh account setup can be prepared without cloud calls:

```bash
python3 scripts/prepare-account-migration.py \
  --account-id 753833838884 \
  --region eu-north-1 \
  --profile meeps-753833838884 \
  --repository-name users-posts-app
```

The helper refuses to overwrite an existing destination. For an actually new
backend, review the generated account, region, administrator ARN, `/32` and
availability zones; use `terraform init -reconfigure -backend-config=backend.hcl`
in that private root. Copying old resource state or using `-migrate-state` does
not move AWS resources between accounts. See the
[state-bootstrap guide](../../infrastructure/terraform/bootstrap-state/README.md).

## 3. Platform prerequisites and naming ownership

| Component | Approved identity |
| --- | --- |
| Chart | `helm/users-posts-chart/` / `users-posts-chart` |
| Application Helm release | `users-posts-dev` |
| API Deployment / Service | `users-posts-api` / `users-posts-svc` |
| Application ServiceAccount | `users-posts-sa` |
| Application ConfigMap | `users-posts-config` |
| SecretProviderClass | `users-posts-db-secrets` |
| Schema release / ConfigMap | `users-posts-schema` / `users-posts-schema-config` |
| Migration Job | `users-posts-migrate` |

Terraform's Pod Identity association and Kubernetes Pods must select the same
namespace and ServiceAccount. The provider class references the configured
Secrets Manager secret in Stockholm. The CA ConfigMap is `meeps-rds-ca`, with
`eu-north-1-bundle.pem` mounted at `/mnt/rds-ca/eu-north-1-bundle.pem`.
The application URL must retain `sslmode=verify-full` and that CA path.

For an empty database only, use the maintained credential helper with verified
destination metadata and the temporary database-bootstrap Pod described in
[the platform guide](../../kubernetes/README.md). An initial
`{"database_url":"NOT_CONFIGURED"}` secret version is appropriate only after
metadata confirms the newly created secret has no versions. Never replace an
initialized application credential with that marker. The helper validates the
configured account, exact cluster and endpoint before retrieving secrets, and
preserves an already initialized credential.

The current Pod Identity configuration manages only `users-posts-sa`, with
trust restricted to the configured cluster, namespace and ServiceAccount.
Temporary legacy identity inputs and the completed transition's `moved` block
were removed from source on 3 December 2026. The single-entry `for_each` retains
the deployed association key `application["users-posts-sa"]`; keep this address
stable when simplifying the configuration. Synchronize source changes into
the private working tree, then review a full destination plan before applying.
The synchronized cleanup configuration passed validation and a full no-change
destination plan, exit `0`, on 3 December 2026. The existing keyed association
was preserved; no apply, manual state change, workload rollout or database
operation was performed. See [the cleanup verification](../evidence/migration-2026-12-02/legacy-identity-cleanup-2026-12-03.json).
See [the module guide](../../infrastructure/terraform/modules/application-pod-identity/README.md).

Application upgrades use the separate schema release. Do not repeat an initial
fresh-bootstrap sequence that disables the running application Deployment.
See [ownership boundaries](../architecture/ownership-boundaries.md).

## 4. Build, publish and deploy

```bash
bash application/users-posts-app/scripts/package.sh --tag UNIQUE_TAG
bash application/users-posts-app/scripts/deploy.sh --image-digest "$IMAGE_DIGEST"
```

Choose an unused tag. Set `IMAGE_DIGEST` to the complete digest reported by the
packager's verified image output. The package command uses Linux AMD64 and the
nested application source directory. The deploy command verifies destination
identity and image ownership before running `users-posts-migrate` in the
transient schema release. A failed migration blocks the API upgrade. The live
API stays enabled while schema migrations run.

The maintained wrapper invokes `scripts/eks-app.py`; its `--help` works offline.
The archived EC2/systemd and ZIP flows are disabled and do not apply to this EKS
layout. See [application commands](../../application/users-posts-app/scripts/README.md).

## 5. Verify the live cutover

```bash
kubectl -n meeps-dev get deployment users-posts-api
kubectl -n meeps-dev get service users-posts-svc
kubectl -n meeps-dev rollout status deployment/users-posts-api --timeout=300s
python3 scripts/validate-node-security.py
kubectl -n meeps-dev port-forward service/users-posts-svc 8000:80
```

While port-forwarding runs, open `http://localhost:8000/docs`. Check `/health`,
`/ready`, user/post creation and retrieval, verified PostgreSQL TLS, and record
persistence after an API restart. Check the rendered/live Service selector,
Deployment labels, ServiceAccount, Pod Identity association and secret-provider
reference together. Record a full Terraform plan after any targeted access
repair and retain sanitized cutover evidence.

Ingress is optional and should be checked independently. If enabled, the
approved name is `users-posts-ingress`; verify its ALB, routing and certificate.
Do not apply Kustomize over resources already owned by the application Helm
release. Optional HPA and NetworkPolicy names are defined in the naming table.

## 6. Rollback and cost review

```bash
bash application/users-posts-app/scripts/rollback.sh --revision "$HELM_REVISION"
```

Select an explicit successful revision of `users-posts-dev` compatible with the
current database schema. Rollback waits for readiness and does not run automatic
database downgrades. Review current history and ownership before a cutover
between different Helm release names; a release rename is not a revision rename.

Provisioned resources continue to consume account credits. Verify plan expiry,
credit balance and destination notification settings through the selected
account. A displayed balance is not proof of Free Tier eligibility, and account
plan upgrades must not happen as incidental error recovery. Use the
[cost and cleanup guide](../cost-security-notes/eks-helm-cost-and-cleanup.md).

The earlier account rebuild used a fresh database; old-account records were not
recovered. Original recovery notes are retained as
[historical process documentation](../history/aws-account-rebuild-2026-12-02.md).
Keep required backups and original state; account abandonment does not authorize
deleting resources or changing their ownership records.
