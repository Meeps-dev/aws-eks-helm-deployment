# EKS IAM Module

Current project target: AWS `753833838884` / Stockholm (`eu-north-1`).
This module is shared source; actual IDs and status come from the selected
private destination root. See [the naming standard](../../../../docs/standards/eks-helm-naming-and-tags.md).

Creates IAM roles required by the EKS environment.

## Cluster role

Trusted service:

eks.amazonaws.com

Attached AWS-managed policy:
AmazonEKSClusterPolicy

Managed-node role
Trusted service:
ec2.amazonaws.com

### Attached AWS-managed policies:

AmazonEKSWorkerNodePolicy
AmazonEC2ContainerRegistryPullOnly

The node role deliberately excludes:
- AdministratorAccess
- Application permissions
- Secrets Manager permissions
- AmazonEKS_CNI_Policy
- AWS Load Balancer Controller permissions

Those permissions must use dedicated workload identities.

### Administrator role
A dedicated role is trusted only by the configured IAM user or IAM role.

### AWS permissions:

- `eks:DescribeCluster` and `eks:AccessKubernetesApi` on the target cluster.
- Lists of the target cluster's node groups, Fargate profiles, add-ons, identity provider configurations, and updates.
- `eks:DescribeNodegroup` for node groups belonging to the target cluster.
- `eks:ListClusters` and `eks:DescribeAddonVersions` in the configured AWS Region. These discovery actions require `Resource = "*"`; the policy restricts their requested Region.

Kubernetes administrative permissions are granted separately through an EKS access entry and the AmazonEKSClusterAdminPolicy access policy.

### Connect with kubectl

Configure kubectl to assume the administrator role when it requests an EKS token:

```bash
aws eks update-kubeconfig \
  --region <aws_region> \
  --name <cluster_name> \
  --role-arn <administrator_role_arn>

kubectl get nodes
```

Use the `administrator_role_arn` module output for the role ARN. The source IAM identity needs permission to assume this role. Without `--role-arn`, kubectl uses the AWS CLI credential-chain identity, which may not have an EKS access entry. See [AWS's kubeconfig instructions](https://docs.aws.amazon.com/eks/latest/userguide/create-kubeconfig.html).

### View Kubernetes resources in the AWS console

In the AWS console, choose **Switch role** and enter the cluster account ID and the `administrator_role_name` module output. Then open the cluster in the configured Region and refresh **Compute** or **Resources**.

The console uses its current IAM identity independently of your terminal's kubeconfig. Signing in as the trusted IAM user does not automatically assume the administrator role. Viewing Kubernetes objects requires both the role's IAM console permissions and its EKS access entry; a **Nodes (0)** display accompanied by **Unauthorized** means the list failed to load. Verify the nodes using an authorized `kubectl get nodes` request. See [AWS's console requirements](https://docs.aws.amazon.com/eks/latest/userguide/view-kubernetes-resources.html).
