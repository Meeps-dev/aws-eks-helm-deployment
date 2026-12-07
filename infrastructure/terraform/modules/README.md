# Terraform modules

- These modules are shared infrastructure source. The selected destination is
tracked in `scripts/eks-target.json`: account `753833838884`, Stockholm
(`eu-north-1`). The private destination working root and S3 backend are separate
from the retained original environment configuration.

| Module | Responsibility |
| --- | --- |
| `network` | VPC, public/private/isolated subnets, routes, NAT and subnet discovery tags |
| `eks-iam` | Control-plane, worker and administrator IAM roles |
| `eks-control-plane` | EKS endpoint, access entries and control-plane logging |
| `eks-compute` | Private managed nodes, OIDC, CNI identity and core add-ons |
| `application-pod-identity` | Application secret metadata and Pod Identity for `users-posts-sa` |
| `aws-load-balancer-controller` | Controller IRSA role and policy |
| `rds` | Private PostgreSQL, subnet group and restricted security group |

- Terraform owns AWS infrastructure and managed add-ons. The
`helm/users-posts-chart/` application chart owns release `users-posts-dev` and its
Kubernetes resources. The controller owns application ALBs. Do not create the
same resource in multiple ownership systems.

- See [ownership boundaries](../../../docs/architecture/ownership-boundaries.md)
and [current names](../../../docs/standards/eks-helm-naming-and-tags.md).
