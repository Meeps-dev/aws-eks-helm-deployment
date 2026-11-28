# EKS and Helm Ownership Boundaries

## Terraform owns

- VPC and subnets
- Route tables and internet connectivity
- NAT Gateway or selected VPC endpoints
- Security Groups
- Amazon EKS cluster
- Managed node group
- EKS managed add-ons
- Amazon ECR repository
- Private Amazon RDS
- AWS Secrets Manager resources
- IAM roles and policies
- Pod Identity and IRSA prerequisites
- EKS control-plane logging

## Helm owns

- The live `meeps-api` Kubernetes release
- ServiceAccount
- ConfigMap
- Deployment
- ClusterIP Service
- Ingress
- Migration Job
- SecretProviderClass
- PodDisruptionBudget
- Optional autoscaling resources

## Kustomize owns

- Reference Kubernetes base resources
- Development overlay
- Production-reference overlay
- Manifest rendering and validation

Kustomize will not apply resources that conflict with the live Helm release.

## AWS Load Balancer Controller owns

- Application Load Balancer
- Listeners
- Target groups
- Target registrations
- TargetGroupBinding resources
- Controller-generated supporting resources

Terraform must not create the same application load-balancing resources.

## GitHub Actions owns

- Tests
- Docker build validation
- Terraform formatting and validation
- Helm linting and rendering
- Kustomize rendering

GitHub Actions is not the Kubernetes release owner.

## Application owns

- FastAPI routes
- `/health`
- `/ready`
- SQLAlchemy database access
- Alembic migrations
- Container build definition
