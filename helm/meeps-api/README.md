# Meeps API Helm Chart

Reusable Kubernetes application packaging for Amazon EKS.

## Application

- FastAPI Users and Posts API
- PostgreSQL through Amazon RDS
- Alembic database migrations
- Immutable Amazon ECR image digest

## Environment configuration

- values.yaml: shared defaults and immutable image metadata
- values-dev.yaml: development configuration
- values-prod.yaml: production-reference configuration

The actual ECR repository URI is supplied during rendering
and deployment. The default example.invalid URI is not
a deployable registry address.

## Ownership

Development reuses the existing namespace, ServiceAccount
and SecretProviderClass supplied by the
[platform manifests](../../kubernetes/platform/).

Helm owns the application Deployment, ConfigMap, Service,
Ingress, migration Job, PDB and optional scaling policies.

The [Kustomize package](../../kustomize/README.md) is an alternative
configuration method and must not manage the same live resources
simultaneously.

## Security

- Non-root runtime
- Read-only root filesystem
- Dropped Linux capabilities
- RuntimeDefault seccomp
- EKS Pod Identity
- Read-only CSI-mounted Secrets Manager file
- No database credentials in Helm values

## Deployment order

1. Provision private RDS and valid database credentials.
2. Verify the existing workload identity and CSI integration.
3. Run the initial migration-only Helm phase.
4. Confirm Alembic migration completion.
5. Enable the application Deployment and ClusterIP Service.
6. Verify readiness and database operations.
7. Enable AWS ingress.

Future database migrations must be backward-compatible
and separately controlled before application upgrades.

## Production prerequisites

The production values are a reference configuration.

Before deployment, provision the correct namespace,
Pod Identity association, secret, database, compute capacity,
ACM certificate, DNS and supported network-policy enforcement.

Prefer platform-managed namespaces for real environments.

HPA requires a working resource-metrics API.

Automatic secret rotation and database connection reload
are not configured by this chart.
