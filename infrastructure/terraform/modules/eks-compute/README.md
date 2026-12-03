# EKS Compute and Managed Add-ons Module

Current project target: AWS `753833838884` / Stockholm (`eu-north-1`).
This module is shared source; actual IDs and status come from the selected
private destination root. See [the naming standard](../../../../docs/standards/eks-helm-naming-and-tags.md).

Creates the EKS compute and core add-on layer.

## Workload identity

- Creates the cluster IAM OIDC provider
- Creates a dedicated VPC CNI IRSA role
- Restricts the role to:
  - Namespace: `kube-system`
  - ServiceAccount: `aws-node`
  - Audience: `sts.amazonaws.com`
- Keeps `AmazonEKS_CNI_Policy` off the EC2 node role

## Managed nodes

- Private subnets only
- Two On-Demand nodes initially
- EKS-optimized Amazon Linux 2023 AMD64 AMI
- Custom launch template
- Encrypted GP3 root volumes
- IMDSv2 required
- Metadata response hop limit of one; workloads use dedicated IRSA or Pod Identity roles
- No SSH key
- No direct application IAM permissions
- Maximum one unavailable node during updates

## Managed add-ons

- Amazon VPC CNI
- CoreDNS
- kube-proxy
- EKS Pod Identity Agent

All versions are pinned to values previously verified against the selected Kubernetes version.

## Dependency order

1. EKS cluster
2. OIDC provider
3. VPC CNI role
4. VPC CNI add-on
5. Managed node group
6. Remaining managed add-ons
