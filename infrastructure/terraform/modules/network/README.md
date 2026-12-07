# Network Module

Current project target: AWS `753833838884` / Stockholm (`eu-north-1`).
This module is shared source; actual IDs and status come from the selected
private destination root. See [the naming standard](../../../../docs/standards/eks-helm-naming-and-tags.md).

Creates the network foundation for Amazon EKS and private RDS.

## Resources

- One VPC
- Two public ALB subnets
- Two private EKS node and Pod subnets
- Two isolated private RDS subnets
- Internet Gateway
- One temporary zonal NAT Gateway
- One Elastic IP
- Public route table
- Private EKS route table
- Isolated RDS route table
- Route-table associations

## Routing

- Public subnets route internet traffic through the Internet Gateway.
- Private EKS subnets route outbound traffic through the NAT Gateway.
- Private RDS subnets have no default internet route.

## Load-balancer subnet discovery

Public subnets use:

kubernetes.io/role/elb=1

Private EKS subnets use:

kubernetes.io/role/internal-elb=1

RDS subnets deliberately have no Kubernetes load-balancer tags.

### Cost decision

The development environment uses one zonal NAT Gateway.

This reduces short-lived lab cost but introduces cross-AZ egress and a single egress dependency. A permanent production environment should use an approved multi-AZ NAT or VPC endpoint strategy.
