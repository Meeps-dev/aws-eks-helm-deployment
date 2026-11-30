# Kustomize Application Packaging

## Purpose

Demonstrates declarative Kubernetes application configuration
using reusable bases and environment overlays.

This top-level package contains `base/` and `overlays/`. Shared platform
prerequisites are in [kubernetes/platform](../kubernetes/platform/), and the
live application release uses the [Helm chart](../helm/meeps-api/).

## Base

Contains shared application configuration, Deployment,
ClusterIP Service, ALB Ingress and PodDisruptionBudget.

A ConfigMap generator creates content-hashed configuration.

## Overlays

- dev: two replicas, development namespace and internal ALB.
- prod: production-reference namespace, larger resources,
  HTTPS, HPA, NetworkPolicy and separate secret configuration.
- dev-migration: standalone Alembic migration Job.

## Image delivery

All overlays reference the same immutable Linux AMD64 digest.

The registry URI uses an example.invalid placeholder.
A real deployment would require the verified ECR repository URI.

## Ownership

Helm owns the intended live application release.

Kustomize is an alternative packaging method and is currently
used only for manifest rendering and validation.

Never apply the Kustomize overlays over a Helm-managed release.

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
