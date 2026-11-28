# Kubernetes and Kustomize

This directory contains the Kubernetes representation of the application:

- Reusable base resources
- Development overlay
- Production-reference overlay

Helm will own the live EKS application release.

Kustomize will be rendered and validated as an alternative configuration method, but it will not manage the same live resources at the same time.
