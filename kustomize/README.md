# Kustomize Application Packaging

## Purpose

Demonstrates declarative Kubernetes application configuration
using reusable bases and environment overlays.

This top-level package contains `base/` and `overlays/`. Shared platform
prerequisites are in [kubernetes/platform](../kubernetes/platform/), and the
live application release uses the [Helm chart](../helm/users-posts-chart/).

## Base

Contains shared application configuration, Deployment,
ClusterIP Service, ALB Ingress and PodDisruptionBudget.

A ConfigMap generator creates content-hashed configuration.

## Resource names

| Kind | Name |
| --- | --- |
| Deployment | `users-posts-api` |
| Service | `users-posts-svc` |
| PodDisruptionBudget | `users-posts-pdb` |
| ConfigMap | `users-posts-config-<content-hash>` |
| Ingress | `users-posts-ingress` |
| ServiceAccount | `users-posts-sa` |
| SecretProviderClass | `users-posts-db-secrets` |
| Migration Job | `users-posts-migrate` |
| Production HPA | `users-posts-hpa` |
| Production NetworkPolicy | `users-posts-netpol` |

Development uses namespace `meeps-dev` and release label
`app.kubernetes.io/instance=users-posts-dev`. Production uses `meeps-prod` and
`users-posts-prod`. Both use `app.kubernetes.io/name=users-posts-chart`; API pods
have `component=api` and migration pods have `component=migration`. Resource
names and selector labels have separate purposes.

The base and development migration overlay share the generated ConfigMap;
Kustomize updates each workload's reference to its content-hashed name. The
development overlay reuses platform ServiceAccount and secret-provider
resources. Production includes its own definitions of those resources, and
requires a matching Pod Identity association and `meeps-rds-ca` ConfigMap in its
namespace. The CA ConfigMap name is unchanged.

## Overlays

- dev: two replicas, development namespace and internal ALB.
- prod: production-reference namespace, larger resources,
  HTTPS, HPA, NetworkPolicy and separate secret configuration.
- dev-migration: standalone Alembic migration Job.

## Image delivery

All overlays reference the same immutable Linux AMD64 digest.

The `dev` and `dev-migration` image transformers select the destination URI
`753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app`. The base and
production reference overlay retain `example.invalid/users-posts-app`; supply
a verified production repository before deploying that overlay.

The source and Docker build context are in
[application/users-posts-app](../application/users-posts-app/). The checked-in
digest records the validated application build. Verify any replacement digest
in its destination repository before deploying it.

## Ownership

Helm owns the intended live application release.

Kustomize is an alternative packaging method and is currently
used only for manifest rendering and validation.

Never apply the Kustomize overlays over a Helm-managed release.

The API Deployment, Service, PDB and Ingress are counterparts of the Helm
resources. The deployment patches modify the base Deployment; they do not
create additional Deployments. These manifests are rendered for validation and
are deployed only when explicitly selected as the release owner. The development
Kustomize overlay includes an Ingress; the development Helm values disable it
until ingress deployment is selected.

## Production prerequisites

- Dedicated production infrastructure and workload identity.
- Valid Secrets Manager credentials and private PostgreSQL.
- ACM certificate and DNS configuration.
- Approved ingress CIDRs.
- Resource metrics for HPA.
- Verified NetworkPolicy enforcement.
- Sufficient worker-node capacity.

## Validation

Render from the repository root using:

    kubectl kustomize kustomize/overlays/dev
    kubectl kustomize kustomize/overlays/prod
    kubectl kustomize kustomize/overlays/dev-migration

Rendering does not create Kubernetes or AWS resources.
