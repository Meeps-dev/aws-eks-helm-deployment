# EKS and Helm Naming and Tagging Standard

## Fixed project values

| Setting | Value |
|---|---|
| Project | `meeps-eks-helm` |
| Repository | `aws-eks-helm-deployment` |
| Workstream | `eks-helm` |
| Platform | `eks` |
| Workload | `users-posts-api` |
| Environment | `dev` |
| AWS Region | `eu-west-2` |
| Name prefix | `meeps-eks-helm-dev` |

## Planned AWS and Kubernetes names

| Resource | Planned name |
|---|---|
| VPC | `meeps-eks-helm-dev-vpc` |
| EKS cluster | `meeps-eks-helm-dev-eks` |
| Managed node group | `meeps-eks-helm-dev-ng` |
| ECR repository | `meeps-users-posts-api` |
| RDS identifier | `meeps-eks-helm-dev-postgres` |
| Secrets Manager secret | `meeps/eks-helm/dev/database` |
| Kubernetes namespace | `meeps-dev` |
| Kubernetes application | `meeps-api` |
| Helm release | `meeps-api` |
| Compose project | `meeps-eks-helm-preflight` |
| Preflight image tag | `eks-helm-preflight` |
| Terraform state key | `aws-eks-helm-deployment/dev/terraform.tfstate` |

The AWS Load Balancer Controller will own the application ALB, listeners, target groups, target registrations, and controller-generated supporting resources.

Terraform must not create a competing application load balancer.

## Mandatory AWS tags

Every supported Terraform-managed resource must receive:

```text
project=meeps-eks-helm
workstream=eks-helm
platform=eks
workload=users-posts-api
owner=meeps
environment=dev
managed-by=terraform
repository=aws-eks-helm-deployment