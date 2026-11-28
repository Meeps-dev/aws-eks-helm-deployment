# EKS and Helm Cost and Cleanup Plan

## Fixed cluster cost

Amazon EKS standard-support control plane pricing:

```text
$0.10 per cluster-hour
$2.40 per 24 hours

Extended-support clusters must not be used for this development project.
Variable cost centres
Resource	Planned development configuration	Cleanup trigger
EKS control plane	Kubernetes 1.36, standard support	Delete after final evidence
Managed node group	Two t3.small On-Demand nodes (2 GiB RAM each)	Delete with cluster
EBS root volumes	One per worker node	Delete with nodes
NAT Gateway	One temporary gateway	Delete immediately after lab
Elastic IP	Attached to NAT Gateway	Release after NAT deletion
ALB	Controller-created	Delete before cluster
Target groups/listeners	Controller-created	Delete with Ingress
RDS PostgreSQL	Private, cost-controlled development instance	Delete after persistence proof
CloudWatch Logs	Short retention	Delete or expire
ECR	Immutable image tags with lifecycle policy	Retain only required images
Public IPv4	ALB/NAT-related usage	Removed with resources
Data transfer	Usage dependent	Minimise test traffic


Cost-aware development exceptions
This development architecture uses one NAT Gateway to reduce short-lived lab cost.

This is not zone-independent. A permanent production environment should use one NAT Gateway per Availability Zone or an approved VPC endpoint and egress strategy.

The RDS subnet group spans two Availability Zones, but the development database may remain Single-AZ. Permanent production should use Multi-AZ where the reliability requirement justifies the cost.
Creation gate
Before terraform apply:
- Remote state must be working.
- Terraform plan must be reviewed.
- AWS Budget notifications must be active.
- Public EKS endpoint CIDR must be restricted.
- Kubernetes version must be in standard support.
- Teardown commands must be documented.
- Sufficient time must remain to complete and destroy the lab.
Teardown order
1. Save required evidence.
2. Uninstall the Helm application release.
3. Delete Kubernetes Ingress resources.
4. Wait for the AWS Load Balancer Controller to delete the ALB.
5. Verify listeners, target groups and controller Security Groups are gone.
6. Remove controller and secret-provider Kubernetes resources.
7. Delete Pod Identity associations and workload IAM bindings.
8. Run terraform plan -destroy.
9. Review the destruction plan.
10. Run terraform destroy.
11. Confirm removal of:
    - EKS cluster
    - Managed node group
    - EC2 instances
    - ALB and target groups
    - NAT Gateway and Elastic IP
    - RDS
    - temporary IAM roles
    - CloudWatch log groups
    - orphaned ENIs
12. Review Billing and Cost Explorer.
Absolute rule
Never delete the EKS cluster before Kubernetes-created ALB resources have been removed and verified.
