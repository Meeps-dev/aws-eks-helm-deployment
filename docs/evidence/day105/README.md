# Day 105 — Failure drills and teardown evidence

Documentation review on 6 December 2026 was based on the committed repository at `babe20e5f8dc86b5c23c3b39c1f3da351eee6f45`. No Day 105 report was present in that inspected tree. The operator marked the preceding Helm image-pull checklist complete; its command output and updated security assessment were not independently inspected. Advancing between checkpoints does not itself establish that each live drill passed.

## Final Stockholm verification

The [Terraform teardown report](terraform-teardown.txt) records the approved saved plan, 57 resource deletions, empty application state and independent deletion checks. The [final AWS verification](final-aws-verification.txt) records zero remaining project compute/network/IAM resources, retained backup/state controls and the dated billing observation. The encrypted private snapshot and secured S3 backend remain retained.

Backup restoration passed certificate-verified TLS, required schema/migration checks, exact saved user/post comparisons and matching complete application-table hashes. The ingress health-check drill remains not executed, application HTTPS remains deferred, London cleanup remains unverified and final settled charges await billing refresh.

## Checkpoint 5 review

The [Step 5.6 consolidated evidence](final-security-cost-review.txt) collects the verified scan, pre-teardown inventory, dated cost capture and remaining security/retention decisions. It is an assessment, not a declaration that every security issue is resolved.

The [6 December pre-teardown security and cost review](final-security-and-cost-review.txt) captures dated billing, live inventory and the requirement for a verified backup before RDS deletion. The pinned Git history, staged, untracked and unstaged secret scans passed with zero findings on 7 December. No teardown was performed; the review records its remaining open items explicitly.

## Expected local captures

| Expected file | Scope | Required review |
| --- | --- | --- |
| `service-selector-failure.txt` | Selector mismatch, EndpointSlice/ALB behavior, recovery | Inspect actual output, including external recovery |
| `ingress-health-check-failure.txt` | Incorrect path, target reason, observed routing and restored health | Inspect actual target state and recovered path |
| `image-pull-failure.txt` | Failed image pull, Helm history, valid digest restored | Inspect actual failure, rollback, recovery and security authorization |
| Final security / secret scan report | Final publishable files and Git history | Verify exact revision/index scope; inspect screenshots |
| [Final teardown report](terraform-teardown.txt) | Reviewed destroy plan, apply and post-destroy resource inventory | 57 deletions; empty application state; independently verified |
| [Final AWS and billing review](final-aws-verification.txt) | Remaining project resources, retained controls, credits, estimates and budget status | Resource/control checks passed; settled billing pending refresh |

The original raw files, screenshots and failed attempts remain evidence even if a drill or acceptance criterion did not pass. Keep private snapshots and unsanitized output under ignored locations, and do not commit credentials or raw state/plan files.

## Existing verified availability evidence

[Day 104](../day104/README.md) records a failed initial image upgrade availability test, a successful protected restart, and a successful Helm version recovery with two pre-rollback timeouts in the full experiment. This is not proof of the separate Day 105 intentional failed-image drill. Do not insert fabricated success markers or relabel prior experiments.

See [Day 105 diary](../../diary/day105.md), [troubleshooting guides](../../README.md#final-project-documentation) and [teardown](../../teardown.md). Update this index only from reviewed actual reports.
