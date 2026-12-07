# EKS and Helm naming and tags

## Current project target

| Setting | Value |
| --- | --- |
| AWS account | `753833838884` |
| AWS Region | Stockholm, `eu-north-1` |
| AWS CLI profile | `meeps-753833838884` |
| Kubernetes context | `users-posts-app-stockholm` |
| Namespace | `meeps-dev` |
| Source directory | `application/users-posts-app/` |
| Image and ECR repository | `users-posts-app` |
| Project / AWS name prefix | `meeps-eks-helm` / `meeps-eks-helm-dev` |
| Repository | `aws-eks-helm-deployment` |
| Environment / workstream / platform | `dev` / `eks-helm` / `eks` |
| Workload tag | `users-posts-api` |

The tracked target is `scripts/eks-target.json`. Names below are the approved
contract. The core live identities were verified on 2 December 2026; see
[cutover evidence](../evidence/migration-2026-12-02/naming-cutover-validation.json).
Ingress, HPA and NetworkPolicy were not deployed. The schema release, schema
ConfigMap and migration Job are transient and were cleaned up after success.

## Application identities

| Component | Approved name |
| --- | --- |
| Chart directory | `helm/users-posts-chart/` |
| Chart name | `users-posts-chart` |
| Application Helm release | `users-posts-dev` |
| Deployment | `users-posts-api` |
| Service | `users-posts-svc` |
| ServiceAccount | `users-posts-sa` |
| Application ConfigMap | `users-posts-config` |
| SecretProviderClass | `users-posts-db-secrets` |
| PodDisruptionBudget | `users-posts-pdb` |
| Ingress | `users-posts-ingress` |
| HorizontalPodAutoscaler | `users-posts-hpa` |
| NetworkPolicy | `users-posts-netpol` |
| Migration Job | `users-posts-migrate` |
| Schema Helm release | `users-posts-schema` |
| Schema ConfigMap | `users-posts-schema-config` |

Each identity has one owner. Resource names and Helm release names are separate
settings; the chart must not infer every object name from one release string.
The schema release contains its ConfigMap and migration Job, keeping the API
Deployment enabled during application upgrades.

## Infrastructure and shared platform names

| Component | Name |
| --- | --- |
| VPC | `meeps-eks-helm-dev-vpc` |
| EKS cluster | `meeps-eks-helm-dev-eks` |
| Managed node group | `meeps-eks-helm-dev-ng` |
| RDS instance | `meeps-eks-helm-dev-postgres` |
| Application Secrets Manager secret | `meeps/eks-helm/dev/database` |
| RDS CA ConfigMap | `meeps-rds-ca` |
| Controller release and ServiceAccount | `aws-load-balancer-controller` |
| Destination state bucket | `meeps-terraform-state-753833838884-eu-north-1` |
| Application state key | `aws-eks-helm-deployment/dev/terraform.tfstate` |
| Compose project | `users-posts-app` |
| Default local Compose image | `users-posts-app:compose` |

The AWS Load Balancer Controller owns application ALBs, listeners, target groups,
target registrations and its supporting resources. Terraform owns controller IAM
prerequisites and must not create the same application load balancer.

## Mandatory AWS tags

```text
project=meeps-eks-helm
workstream=eks-helm
platform=eks
workload=users-posts-api
owner=meeps
environment=dev
managed-by=terraform
repository=aws-eks-helm-deployment
```

Historical diary and evidence files retain the source-account names used when
captured. Their identifiers do not override this current naming contract.
