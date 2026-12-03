# Users and Posts Helm Chart

`helm/users-posts-chart/` packages the FastAPI application, verified RDS TLS
connection, CSI-mounted database credentials, and Alembic migrations for EKS.
The chart name and template helper prefix are `users-posts-chart`.

The application source and Docker build context are in
[application/users-posts-app](../../application/users-posts-app/). The container
repository remains `users-posts-app`; image delivery uses its verified immutable
SHA-256 digest. Development values select the current destination repository,
`753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app`. Shared and
production reference defaults retain the `example.invalid` placeholder and
require an explicit destination repository before deployment.

## Environment configuration

- `values.yaml`: shared names, immutable image, security settings, and probes.
- `values-dev.yaml`: destination ECR repository and shared platform identities.
- `values-prod.yaml`: production reference configuration.

The default AWS Region is Stockholm, `eu-north-1`. Namespaces are selected by
Helm's `--namespace` argument; development uses `meeps-dev`.

## Component names

The application release is `users-posts-dev`, and the separate migration release
is `users-posts-schema`. Object names are explicit values, independent of the
release name:

| Value | Default object name |
| --- | --- |
| `names.deployment` | `users-posts-api` |
| `names.service` | `users-posts-svc` |
| `names.configMap` | `users-posts-config` |
| `names.pdb` | `users-posts-pdb` |
| `names.ingress` | `users-posts-ingress` |
| `names.hpa` | `users-posts-hpa` |
| `names.networkPolicy` | `users-posts-netpol` |
| `names.migrationJob` | `users-posts-migrate` |
| `names.schemaConfigMap` | `users-posts-schema-config` |
| `serviceAccount.name` | `users-posts-sa` |
| `secrets.providerClassName` | `users-posts-db-secrets` |

The ConfigMap helper selects `names.schemaConfigMap` only when
`migration.enabled=true`; application workloads select `names.configMap`.
These two names must differ so the migration release can be removed without
removing the application's configuration. Service selectors, ingress backends,
HPA targets, and workload references use the corresponding helpers.

Pod selectors use chart name `users-posts-chart`, the actual Helm release name,
and component `api` for the application. Migration Pods use component
`migration`. Deploying another application release in the same namespace
requires distinct explicit object names.

## Ownership

Development reuses the namespace, `users-posts-sa` ServiceAccount, and
`users-posts-db-secrets` SecretProviderClass supplied by the
[platform manifests](../../kubernetes/platform/). Their chart creation flags
remain disabled. The external RDS CA ConfigMap remains `meeps-rds-ca`.

The application release owns its Deployment, ConfigMap, Service, PDB, and enabled
ingress/scaling/network policies. The schema release owns only its migration
Job and separate ConfigMap. The [Kustomize package](../../kustomize/README.md) is
an alternative and must not manage the same live resources simultaneously.

## Security

- Non-root runtime with a read-only root filesystem and dropped capabilities.
- RuntimeDefault seccomp and bounded CPU/memory resources.
- EKS Pod Identity and a read-only CSI-mounted Secrets Manager file.
- Verified PostgreSQL TLS using the regional CA ConfigMap.
- No database credentials in Helm values.

## Deployment order

1. Provision private RDS, application credentials, and platform identities.
2. Verify Pod Identity, the Stockholm CA bundle, and CSI secret access.
3. Run `users-posts-schema` with `deployment.enabled=false` and
   `migration.enabled=true`; leave the existing application release running.
4. Confirm the `users-posts-migrate` Job completed successfully.
5. Upgrade `users-posts-dev` with deployment enabled and migration disabled.
6. Verify readiness, database operations, and persistence, then remove the
   transient schema release.
7. Enable ingress when required.

The chart rejects enabling deployment and migration together. Future database
migrations must remain compatible with the running application and any revision
selected for application rollback.

## Offline validation

From the repository root:

```bash
helm lint helm/users-posts-chart
helm template users-posts-dev helm/users-posts-chart \
  --namespace meeps-dev -f helm/users-posts-chart/values-dev.yaml
helm template users-posts-schema helm/users-posts-chart \
  --namespace meeps-dev -f helm/users-posts-chart/values-dev.yaml \
  --set deployment.enabled=false --set migration.enabled=true
```

These commands render locally without deploying resources.

## Production prerequisites

The production values are a reference. Provision the production namespace,
Pod Identity association, secret, database, compute capacity, ACM certificate,
DNS, and supported network-policy enforcement before deployment. HPA requires
a working resource-metrics API. Automatic secret rotation and database
connection reload are not configured by this chart.
