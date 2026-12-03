# Users and Posts on Amazon EKS

FastAPI users/posts API packaged as `users-posts-app`, with Terraform-managed
AWS infrastructure, a Helm application chart and Kustomize reference manifests.
The active target is account `753833838884`, Stockholm (`eu-north-1`).

## Source layout

| Path | Purpose |
| --- | --- |
| [application/users-posts-app/](application/users-posts-app/) | API, Dockerfile, Compose, Alembic and application commands |
| [helm/users-posts-chart/](helm/users-posts-chart/) | Application chart and development/production reference values |
| [kustomize/](kustomize/) | Alternative manifests for offline rendering and comparison |
| [kubernetes/](kubernetes/) | Shared namespace, ServiceAccount, secret provider, CA and validation Pods |
| [infrastructure/terraform/](infrastructure/terraform/) | Infrastructure source, reusable modules and state bootstrap |
| [scripts/](scripts/README.md) | Destination selection, guarded access, image delivery and deployment |
| [docs/](docs/README.md) | Architecture, ownership, naming, operations and historical evidence |

## Use the active target

From the repository root:

```bash
aws login --profile meeps-753833838884 --region eu-north-1
source scripts/eks-env.sh
kubectl config current-context
kubectl -n meeps-dev get deployment users-posts-api
kubectl -n meeps-dev port-forward service/users-posts-svc 8000:80
```

While port-forwarding runs, open `http://localhost:8000/docs`. Target selection is
tracked in [scripts/eks-target.json](scripts/eks-target.json). The destination
state, kubeconfig and private recovery files remain under ignored `.migration/`.
VS Code hides that directory from Explorer; the operational scripts still use it.

## Build and release

```bash
bash application/users-posts-app/scripts/package.sh --tag UNIQUE_TAG
bash application/users-posts-app/scripts/deploy.sh --image-digest "$IMAGE_DIGEST"
bash application/users-posts-app/scripts/rollback.sh --revision "$HELM_REVISION"
```

Choose an unused tag and set `IMAGE_DIGEST` from the packager's verified ECR
output. Deployment runs schema migrations in the separate `users-posts-schema`
Helm release before upgrading the `users-posts-dev` application release. Rollback
requires a compatible successful Helm revision and does not downgrade the schema.
See [application commands](application/users-posts-app/scripts/README.md).

## Verified naming cutover

The naming cutover passed on 2 December 2026 in the selected Stockholm account.
Release `users-posts-dev` runs Deployment `users-posts-api` with two ready
replicas behind Service `users-posts-svc`, using `users-posts-sa` and
`users-posts-db-secrets`. Health, service routing, verified PostgreSQL TLS and
persistence after restart passed. Existing destination records and credentials
were preserved; the old release and identity were retired. The final full
Terraform plan reported no changes.

See [the sanitized live verification record](docs/evidence/migration-2026-12-02/naming-cutover-validation.json)
and [the naming standard](docs/standards/eks-helm-naming-and-tags.md).
Ingress, HPA and NetworkPolicy remain optional and were not deployed by this
cutover. The schema release and migration Job were cleaned up after success.
Older evidence remains dated history rather than current instructions.

The account rebuild used a fresh database; old-account records were not recovered.
Keep both Terraform state stores and private recovery artifacts. Provisioned EKS,
worker nodes, NAT, RDS and related services continue to consume account credits.
