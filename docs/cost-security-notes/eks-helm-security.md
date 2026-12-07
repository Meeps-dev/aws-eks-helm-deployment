# EKS security decisions and residual risk

## Verified controls and scope

The [3 December Stockholm security report](../evidence/day103/stockholm-security-validation.txt) records private encrypted RDS, isolated subnets, PostgreSQL ingress from the configured EKS security group, IAM simulation for the exact application secret, current credential checks of two Pod logs and local Git objects, and passing redacted Git history/staged Gitleaks scans. It scanned 956 Git objects and 314 publishable files at that time. These are dated checks, not proof that no secret has ever existed or that future changes are clean.

The [4 December final security review](../evidence/day104/final-security-review.txt) verified both Pods' runtime contexts, restricted PSA, Pod Identity and read-only CSI delivery, database `verify-full` TLS and actual operator-only ALB access.

| Boundary | Implemented control |
| --- | --- |
| AWS access | Guarded account/region/context selection; EKS restricted public /32 plus private API |
| Nodes | Private worker subnets, encrypted gp3, IMDSv2, no public IP/SSH |
| Database | Private isolated subnets, encrypted storage, scoped PostgreSQL ingress, separate admin/app users |
| Identity | Controller IRSA and application Pod Identity; app reads its own Secrets Manager ARN only |
| Credentials | Secret file mounted read-only, not in tracked values or Terraform secret payload; regional RDS CA |
| Runtime | Non-root UID/GID 10001, capabilities dropped, no privilege escalation, read-only root, RuntimeDefault seccomp |
| Admission | Restricted Pod Security Admission; ALB readiness-gate injection |
| Delivery | Immutable digests, scan-on-push, Python dependency audit, redacted Gitleaks, validation-only CI |
| Client ingress | Operator IPv4 /32 only; HTTP, synthetic data only |

The RDS security group is a shared workload boundary, not a per-Pod security group. The development NetworkPolicy was disabled; the API has no authentication. Public client HTTPS and DNS were deferred. These limitations prevent a production-readiness claim.

## Image-specific vulnerability review

The 4 December recorded scans both returned 4 HIGH and 2 MEDIUM findings (no CRITICAL or UNDEFINED counts reported). The OpenSSL issue from the earlier scan was absent in these reviewed scans. These results are historical and must be reassessed against any image that will be used again.

| Image | Published digest | Scanned Linux AMD64 child |
| --- | --- | --- |
| v1.0.1 baseline | `sha256:8d9da86358a701b26efaacd2394e8b351001cc97cdcc2bc84cdcba78acc70529` | `sha256:7bb1606324cfb682392f97875b1996bbcb097ea7ddfa137474060f26eea6f718` |
| v1.0.2 candidate | `sha256:3210da41c16936cb84b568ac0f578f28602172e76aee9a63c4f63f78d5bd7702` | `sha256:e4e00f1e9adc2e940a530536566f44d1a51753f88bd50b69416952d11e205c35` |

| CVE | Package and version in recorded scans | Severity |
| --- | --- | --- |
| CVE-2026-78409 | util-linux 2.41.5-0+deb13u1 | HIGH |
| CVE-2026-78408 | util-linux 2.41.5-0+deb13u1 | HIGH |
| CVE-2026-76642 | util-linux 2.41.5-0+deb13u1 | HIGH |
| CVE-2026-78410 | util-linux 2.41.5-0+deb13u1 | HIGH |
| CVE-2026-3184 | util-linux 2.41.5-0+deb13u1 | MEDIUM |
| CVE-2026-91094 | dpkg 1.22.22 | MEDIUM |

These identifiers, versions and severities are the recorded ECR findings, not independently updated advisory research. Runtime hardening reduces exposure but does not remediate the affected packages.

**Approval history:** the Day 104 rollback record contains an unfilled CVE placeholder and left security acceptance pending. Later scoped Day 105 drill and limited-verification approvals are recorded in the [image-security review](../evidence/day105/helm-image-security-review.txt); all recorded exceptions have expired. No exception was automatically renewed or transferred to another digest.

**Closeout:** Stockholm workloads and infrastructure were removed on 7 December, with independent [final AWS verification](../evidence/day105/final-aws-verification.txt). The retained snapshot is encrypted/private with its key enabled; the state backend is encrypted, versioned and private. The recorded image findings and deferred production controls remain part of the project evidence. No production security approval is asserted.

## Repository and evidence safeguards

- Use the active private `.migration/` target for AWS operations; never commit state, plans, kubeconfig, real env files, database credentials, registry tokens or unredacted sensitive logs.
- Preserve historic evidence in its original form; redact separate publishable copies. Manually inspect screenshots for tokens, credentials, sensitive data and unintended identifiers.
- Repeat the existing exact-secret and redacted Gitleaks checks against the final publishable source/index before teardown where safe. Do not fetch secret values unnecessarily after deletion; never print values or place them on command lines.
- Check final CI against the actual pushed commit, not a historical successful run. A scan pass is scoped to the tested revision and rules.

## Proposed production improvements

Require application authentication/authorization, trusted HTTPS and reviewed WAF/rate limits; patched and rescanned images with time-bounded exception policy; per-workload network restrictions; resilient egress, multi-AZ database and verified backups; observability and release-promotion controls. Use a digest-based approval and rollback policy. These are proposed improvements, not features deployed in the lab.
