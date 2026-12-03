# EKS cost and cleanup plan

The current source target is account `753833838884` in Stockholm (`eu-north-1`).
Load it with `source scripts/eks-env.sh`; verify account and state ownership
before any destructive plan. A naming update is not a teardown instruction.

## Cost model

The project's recorded standard-support EKS planning rate is $0.10 per
cluster-hour, or $2.40 per 24 hours. See [EKS pricing](https://aws.amazon.com/eks/pricing/)
and check current regional prices before extending the lab. Worker instances,
NAT, RDS, storage, IPv4, ALB and transfer are additional usage. Credits and Free
plan duration do not make this entire stack continuously free.

| Resource | Development configuration | Cleanup consideration |
| --- | --- | --- |
| EKS control plane | Kubernetes 1.36, standard support | Remove after required evidence is preserved |
| Managed nodes | Two private `t3.small` On-Demand nodes | Removed with node group |
| EBS | Encrypted 30 GiB GP3 roots | Verify deletion with instances |
| NAT and Elastic IP | One zonal NAT for the lab | Delete/release when no longer required |
| Optional ALB | Controller-created from Ingress | Remove while controller and EKS still run |
| RDS PostgreSQL | Private Single-AZ development database | Verify an independent backup before deletion |
| Logs | Short control-plane retention | Review retained log groups |
| ECR | Immutable images; untagged lifecycle cleanup | Retain required rollout/rollback digests |
| Transfer and IPv4 | Usage dependent | Check remaining addresses and traffic charges |

One NAT gateway and a Single-AZ database are development cost decisions. A
permanent environment needs an availability design matched to its requirements.
The previous [budget verification](aws-budget-verification.md) is historical;
confirm destination spend/notification settings independently.

## Before provisioning or extending the lab

Verify the destination identity, backend ownership and locking, reviewed plan,
current budget controls, endpoint `/32` restriction, Kubernetes support status,
backup needs and available time for cleanup. Do not upgrade an account plan or
change billing limits as an incidental fix for a failed deployment operation.

## Reviewed teardown order

1. Preserve evidence, required application data and a verified database backup.
2. Identify the actual installed application release and any enabled Ingress.
   The approved names are release `users-posts-dev` and Ingress
   `users-posts-ingress`; historical captures can show older names.
3. Remove application ingress through its Kubernetes/Helm owner. Keep the
   `aws-load-balancer-controller` release and cluster running until the ALB,
   listeners, target groups and controller-generated security groups are gone.
4. Remove the application release and any completed `users-posts-schema` release
   after confirming which resources each release owns.
5. Remove controller/platform resources and workload identity bindings in their
   documented ownership order. Review the destination-only Terraform destroy
   plan, including the private database's snapshot and backup settings.
6. Apply destruction only after reviewing that exact plan. Verify EKS, nodes,
   instances, NAT, addresses, RDS, temporary roles, log groups and orphaned ENIs.
7. Review remaining volumes, snapshots, registries, addresses and billing usage.
   Preserve independent bootstrap state and the versioned state bucket unless
   there is a separately reviewed state-retention decision.

The RDS module's development defaults skip a final snapshot and delete automated
backups. A destroy operation is not a backup procedure. The protected state
bucket is managed by a separate bootstrap root and must not be force-emptied as
part of normal application cleanup.
