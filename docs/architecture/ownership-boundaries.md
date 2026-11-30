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
- ConfigMap
- Deployment
- ClusterIP Service
- Ingress
- Migration Job
- PodDisruptionBudget
- Optional autoscaling resources

The chart is in `helm/meeps-api/`. Development values reuse the existing
platform namespace, ServiceAccount and SecretProviderClass. The chart can
create those resources when explicitly enabled, as in the production
reference values.

## Platform manifests provide

- Development namespace and application ServiceAccount in
  `kubernetes/platform/application-identity/`
- Development SecretProviderClass in `kubernetes/platform/secrets/`
- Platform integration validation Pods in `kubernetes/platform/tests/`

These shared prerequisites remain separate from application packaging.

## Kustomize owns

- Reference Kubernetes base resources
- Development overlay
- Production-reference overlay
- Manifest rendering and validation

The alternative application package is in the top-level `kustomize/`, with
reusable resources under `base/` and environment configuration under
`overlays/`.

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
