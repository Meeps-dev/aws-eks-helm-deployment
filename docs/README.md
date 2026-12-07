# Project documentation

The active destination is AWS account `753833838884` in Stockholm (`eu-north-1`).
Application source is `application/users-posts-app/`; the ECR repository remains
`users-posts-app`. The approved resource identities are listed in the naming
standard. The live naming cutover was verified on 2 December 2026: two API
replicas ready, health/routing/TLS/persistence checks passed, old release and
identity retired, and the final full Terraform plan reported no changes. See
[the sanitized verification record](evidence/migration-2026-12-02/naming-cutover-validation.json).

## Current guides

- [Migration and project-change handover for the technical lead](handover/migration-and-project-changes-2026-12-02.md)
- [Naming and tags](standards/eks-helm-naming-and-tags.md)
- [Kubernetes and add-on versions](standards/eks-version-and-addons.md)
- [Architecture](architecture/eks-helm-architecture.md)
- [Ownership boundaries](architecture/ownership-boundaries.md)
- [Account rebuild and operations](runbooks/aws-account-migration.md)
- [Cost and cleanup](cost-security-notes/eks-helm-cost-and-cleanup.md)
- [Current script commands](../scripts/README.md)
- [Application command wrappers](../application/users-posts-app/scripts/README.md)

## Final project documentation

- [Day 105 failure drills and closure](diary/day105.md)
- [Day 105 evidence status](evidence/day105/README.md)
- [Service selector troubleshooting](troubleshooting/service-selector-failure.md)
- [Ingress health-check troubleshooting](troubleshooting/ingress-health-check-failure.md)
- [Image pull and Helm rollback troubleshooting](troubleshooting/image-pull-failure.md)
- [ALB rollout troubleshooting](runbooks/alb-rollout-troubleshooting.md)
- [Cost observations](cost-security-notes/eks-helm-cost.md)
- [Security and residual risk](cost-security-notes/eks-helm-security.md)
- [Teardown runbook](teardown.md)

The 4 December captures establish actual Helm recovery but not a successful
zero-failure acceptance result across the full upgrade/rollback experiment.
The [final AWS verification](evidence/day105/final-aws-verification.txt) and
[Terraform teardown report](evidence/day105/terraform-teardown.txt) record verified
Stockholm cleanup, backup/state retention and the estimated billing observation.
HTTPS remains deferred, the ingress health-check drill was not executed,
production security approval is not established and settled billing remains pending.

## Historical records

[Diary entries](diary/README.md) and [captured evidence](evidence/README.md) describe
specific checkpoints. Their original account IDs, regions, image names, paths and
Kubernetes names remain part of those records. Do not copy old operational
commands into the current environment without applying the current target and
naming standard. The earlier budget verification is also a historical source
account check, not proof of destination notification settings.
