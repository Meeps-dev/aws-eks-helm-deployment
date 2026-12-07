# EKS lab cost assessment

## Dated billing observations

Source: [Day 104 final cost review](../evidence/day104/final-cost-review.txt), observed 4 December 2026 at 20:39 UTC, destination account `753833838884`. Cost Explorer period: 1 December inclusive to 5 December exclusive, with partial 4 December data. Figures were estimated and account-wide across regions.

| Measure | Observed value |
| --- | ---: |
| Usage charges before credits | $12.60 |
| Applied credits | -$12.60 |
| Net unblended cost (rounded) | $0.00 |
| Remaining account-plan credits | $107.40 |
| Account-plan expiry | 1 June 2027, 22:55:12 UTC |
| Destination budget count | 0 |

Individual promotional credit expirations were not returned. The account-plan expiry is not proof of every credit's validity. Zero net cost after credits is not an operating-cost forecast or a spending cap. The earlier London budget record is historical, not a destination control.

## Resources and cost drivers

| Resource | Observed configuration and cost driver |
| --- | --- |
| EKS | One Kubernetes 1.36 standard-support control plane; hourly cluster fee |
| Workers | Two t3.small On-Demand nodes; CPU, instance time and 30 GiB encrypted gp3 roots |
| NAT | Single public NAT gateway and its EIP; hourly and processed data |
| RDS | Private Single-AZ db.t4g.micro, 20 GiB encrypted gp3, one-day backups |
| ALB | One internet-facing ALB across two AZs; hours, LCUs and public IPv4 |
| ECR | Immutable tags, scan-on-push and stored image data |
| CloudWatch | Control-plane ingestion, queries and retained logs; 3-day retention observed |
| Secrets Manager | Two active secrets at the recorded observation |
| S3 | Versioned Terraform state bucket and request/storage costs |
| Network | Transfer, public IPv4 and any retained addresses or volumes |

One NAT and Single-AZ RDS were intentional temporary cost/availability tradeoffs. No custom domain was purchased; ACM and Route 53 were deferred. The extra SSM EC2 gateway was deferred; verify actual resource inventory instead of assuming a previous proposal was applied.

## Cost-control decisions

- Before further provisioning, configure and verify destination-specific budget alerts and notification recipients. Alerts are not a hard spending cap.
- Do not retain an external vulnerable workload merely for screenshots. Preserve evidence, then follow [teardown](../teardown.md).
- Decide ECR retention explicitly before planning destruction; retaining images can incur storage charges. The active destination owns the repository and its lifecycle policy. Keep necessary digest/tag evidence even if the repository is deleted.
- Preserve state and required database backups separately. Retained snapshots, logs and S3 objects can continue to cost money.

## Final cleanup accounting

The [7 December final AWS verification](../evidence/day105/final-aws-verification.txt) records zero remaining Stockholm project compute, network, ECR, logs and owned IAM resources following the approved 57-resource Terraform destruction. The verified encrypted private database snapshot and protected versioned S3 backend are intentionally retained and may continue to incur storage/request charges. Old London resources and billing remain unverified.

The post-teardown Cost Explorer observation covers **1 December inclusive to 7 December exclusive**, across the destination account and all regions. Estimated usage before credits was **$24.83**, applied credits approximately **-$24.83**, and net cost rounded to **$0.00**. The account-plan API reported **$113.11** remaining credits at that observation. These dated figures supersede the earlier balance observations; they exclude 7 December usage and do not establish a settled final bill.

The destination budget count remains **0**. Budget alerts remain an improvement before another deployment. Individual promotional-credit expiry remains unverified; the account-plan expiry remains distinct. Recheck Billing after reporting refreshes. No budget or account-plan settings were changed.

References: [existing cost and cleanup plan](eks-helm-cost-and-cleanup.md), [AWS EKS pricing](https://aws.amazon.com/eks/pricing/), [Cost Explorer timing](https://docs.aws.amazon.com/cost-management/latest/userguide/ce-what-is.html). Use current region-specific pricing for future deployments.
