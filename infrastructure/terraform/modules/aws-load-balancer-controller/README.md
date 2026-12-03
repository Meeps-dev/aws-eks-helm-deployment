# AWS Load Balancer Controller IAM

Current project target: AWS `753833838884` / Stockholm (`eu-north-1`).
This module is shared source; actual IDs and status come from the selected
private destination root. See [the naming standard](../../../../docs/standards/eks-helm-naming-and-tags.md).

Creates a dedicated IAM policy and IRSA role for the
AWS Load Balancer Controller.

## Identity

- Existing EKS OIDC provider reused.
- Namespace: kube-system.
- ServiceAccount: aws-load-balancer-controller.
- Token audience: sts.amazonaws.com.
- Trust relationship uses exact StringEquals conditions.

## Permissions

The official controller v3.6.3 IAM policy is vendored locally.

No controller permissions are attached to the worker-node role.

The upstream policy contains some wildcard resources.
Further VPC and resource-tag restrictions require functional
testing before production adoption.

## Ownership

Terraform manages the IAM policy, role and attachment.

Kubernetes manages the separately declared ServiceAccount.

Helm manages the controller deployment.
