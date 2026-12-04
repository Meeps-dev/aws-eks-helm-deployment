# Day 104 — Ingress, rolling deployment and rollback

Status: **INCOMPLETE**. Recorded on 4 December 2026 for AWS account
`753833838884`, Stockholm (`eu-north-1`), release `users-posts-dev` in
`meeps-dev`. These files preserve individual observations; a healthy final
runtime does not establish that the controlled rollback passed its availability
criterion.

| Checkpoint | Recorded outcome | Evidence |
| --- | --- | --- |
| Ingress preparation | Passed: public subnet discovery and rendered restricted HTTP ingress | [Preparation](ingress-preparation.txt) |
| ALB provisioning | Passed: controller ownership, routing, restricted access and two healthy pod targets | [ALB validation](alb-provisioning-validation.txt) |
| External application | Passed: health, documentation, user/post operations and persistence shared by both replicas | [Application validation](external-application-validation.txt) |
| Application HTTPS and DNS | Deferred: no domain under operator control | [Deferral](https-deferred.txt) |
| Initial image upgrade | Deployment succeeded; availability failed: 85/87 successful requests, two HTTP 502s | [Initial attempt](rolling-deployment-initial-attempt.txt), [CSV](rolling-deployment-initial-availability.csv) |
| Protected rolling replacement | Passed: 116/116 successful sampled requests during a rolling restart; persistence and target health verified | [Remediation and diagnosis](rolling-deployment-validation.txt), [CSV](rolling-deployment-remediated-availability.csv) |
| Controlled upgrade and rollback | Availability acceptance failed: 317/319 successful requests, two timeouts; exit criterion remains pending | [Rollback validation](helm-rollback-validation.txt), [CSV](helm-rollback-availability.csv) |
| Current runtime | Passed fresh checks: revision 7, v1.0.1, two healthy targets and database TLS verified in both pods | [Final runtime validation](final-runtime-validation.txt) |
| Final security approval | Pending completion of the exact-image CVE review | [Final security review](final-security-review.txt) |
| Current tracked packaging | Passed rendering, security and tracked image consistency checks; live image reconciliation remains gated | [Packaging validation](final-packaging-validation.txt) |
| Destination costs and account limits | Estimated usage $12.60 offset by credits; $107.40 remaining; no budgets configured; individual credit expiry unverified | [Final cost review](final-cost-review.txt) |
| Desired configuration reconciliation | Pending successful controlled rollback | Gate described below |

## Troubleshooting and recovery

The initial image upgrade had no preStop lifecycle hook and a 45-second
termination grace period. Its diagnostics record two ALB 502s and two target
connection errors while target deregistration was configured for 30 seconds.
The subsequent configuration added a 40-second preStop delay and extended
termination grace to 90 seconds, retaining the 30-second Uvicorn graceful
shutdown timeout. The protected rolling restart then recorded zero failures
across 116 requests. This restart result is distinct from an image-upgrade
availability result.

The later controlled experiment upgraded protected baseline revision 5
(v1.0.1) to candidate revision 6 (v1.0.2), then restored revision 5 as new Helm
revision 7. Both timeout probes occurred before rollback: one during upgrade
and one during the candidate steady phase. Rollback and post-rollback phases
recorded 187 successful requests with zero failures. The two timeouts have no
HTTP response and their cause is not established by the CSV. The complete
experiment still failed its zero-failure criterion.

Original captures remain unchanged, including the initial attempt's
investigation status and the failed rollback experiment. No successful rollback
marker has been manufactured, and the experiment has not been repeated as part
of final verification.

## Desired configuration gate

Source currently declares application version `1.0.2`; the chart declares
`appVersion: "1.0.0"`; tracked Helm and dev, prod and migration Kustomize image
digests still reference
`sha256:d7a47fab3e9f28c400ed5319dd0336be03b7045d58399ed8aa7ca7cdde229ae8`.
These differ from restored runtime v1.0.1 at
`sha256:8d9da86358a701b26efaacd2394e8b351001cc97cdcc2bc84cdcba78acc70529`.
The differences are recorded and reconciliation remains gated by the requested
successful controlled rollback.

Proceed only after a valid controlled experiment records the exact line
`CONTROLLED_HELM_ROLLBACK_PASSED` and fresh final runtime validation reports the
exact line `ROLLBACK_STATUS: PASSED`, confirming the protected image and
v1.0.1. Failed experiment captures must remain unchanged. Then synchronize application source and chart appVersion to `1.0.1`,
all four tracked image digests to the restored digest, the Helm tag to its
restored value, and private overrides to the live values. Retain preStop
40 seconds and termination grace 90 seconds, and run packaging validation.
Repository synchronization does not require another Helm revision. Preserve
the v1.0.2 image and its commit as historical release artifacts.

The five private override fields selected in Step 6.6 already match the live
baseline values. This checkpoint verified them without rewriting the file.
The current tracked packaging passes local validation using the existing
project Python environment; that result does not establish parity with the
deployed digest.

## Security, costs and cleanup

The existing approval record retains an unfilled `[insert verified CVEs]`
placeholder. It is not evidence of a completed final exact-image security
approval. Preserve the original ECR findings and review the report for the
actual deployed digest. The restricted-lab exception expires on
**5 December 2026 at 23:59 UTC**, or upon lab completion, whichever comes first.
Continued operation after that point requires remediation and a renewed
assessment.

Client transport remains HTTP and the API has no application authentication.
The operator IPv4 `/32` restriction limits access; these limitations and residual
vulnerabilities prevent a production-readiness claim. HTTPS/DNS remain deferred;
no Route 53 or ACM resources are to be provisioned for this checkpoint.

Use the [cost review](final-cost-review.txt) for current billing findings and
unverified items; historical credits and budget checks do not establish the
destination account's current balance or alerts. The Free plan expires on
1 June 2027 at 22:55:12 UTC (23:55:12 WAT); the API did not establish individual
promotional-credit expiry. Destination budget alerts are absent and remain an
outstanding control. Cost Explorer figures are estimated, with 4 December
partial at observation. No teardown was executed.
When separately authorized, follow the [cleanup plan](../../cost-security-notes/eks-helm-cost-and-cleanup.md):
preserve evidence and required data, remove Ingress and verify load balancer
cleanup while the controller and cluster still run, then remove workloads and
Terraform infrastructure and check residual resources and billing.

See the [Day 104 diary](../../diary/day104.md) for the checkpoint narrative.
