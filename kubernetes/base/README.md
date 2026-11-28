# Kustomize Application Packaging

## Purpose

Demonstrates declarative Kubernetes application configuration
using reusable bases and environment overlays.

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

Render using:

    kubectl kustomize kubernetes/overlays/dev
    kubectl kustomize kubernetes/overlays/prod
    kubectl kustomize kubernetes/overlays/dev-migration

Rendering does not create Kubernetes or AWS resources.
