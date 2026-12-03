# Destination verification — 2–3 December 2026

These records describe separate phases in account `753833838884`, Stockholm
(`eu-north-1`). Keep their original contents as observed.

## Transition cleanup — 3 December 2026

[The sanitized cleanup record](legacy-identity-cleanup-2026-12-03.json) confirms
removal of the temporary legacy identity inputs, union and completed state-move
block. Formatting and validation passed; the synchronized private destination
configuration produced a full no-change Terraform plan, exit `0`, preserving
the existing `users-posts-sa` association address. No apply, manual state
modification, workload rollout or database operation was performed. The record
also notes the later supplemental inspection timeouts and the completed plan's
refresh log used to verify the address.

## Verified naming cutover — 2 December 2026

[The sanitized naming-cutover record](naming-cutover-validation.json) confirms
release `users-posts-dev`, Deployment `users-posts-api` with two ready replicas,
Service `users-posts-svc`, ServiceAccount `users-posts-sa` and provider class
`users-posts-db-secrets`. It records the verified image digest, health, service
routing, regional PostgreSQL TLS and persistence after restart. Baseline
records and credentials were preserved; the old release and identity were
retired. The final full Terraform plan reported no changes and no legacy
application identities remain configured.

The schema release and migration Job were cleaned up. Optional Ingress, HPA and
NetworkPolicy were not deployed. The account rebuild originally used fresh
data; this naming cutover preserved the existing destination database and did
not recover records from the abandoned source account.

## Earlier pre-cutover snapshots

- [Rebuild validation](rebuild-validation.txt): the earlier fresh-account rebuild,
  TLS/migrations, application health and persistence checks.
- [Script validation](scripts-update-validation.txt): subsequent operational
  script checks before the naming cutover.

Those earlier captures can show the previous `meeps-api` identities. Their raw
contents remain unchanged; use the newer cutover record for the renamed live
resources. See [current names](../../standards/eks-helm-naming-and-tags.md) and
[the active runbook](../../runbooks/aws-account-migration.md).
