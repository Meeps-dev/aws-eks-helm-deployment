# Ownership boundaries

The current source names are listed in [the naming standard](../standards/eks-helm-naming-and-tags.md).
The destination is `753833838884` / `eu-north-1`.

## Terraform

Terraform owns the VPC, subnets, route tables, NAT, security groups, EKS cluster,
managed nodes and add-ons, ECR repository, private RDS, Secrets Manager metadata,
IAM, IRSA prerequisites, Pod Identity association and control-plane logs.
The application Pod Identity association selects `users-posts-sa` in `meeps-dev`.
Secret values remain outside Terraform state.

## Helm

The chart is [users-posts-chart](../../helm/users-posts-chart/). The application
release is `users-posts-dev`; it owns `users-posts-api`, `users-posts-svc`,
`users-posts-config`, `users-posts-pdb` and enabled ingress/autoscaling/network
policy resources. Production-reference values can also create the namespace,
`users-posts-sa` and `users-posts-db-secrets` when explicitly enabled.

The transient `users-posts-schema` release owns `users-posts-schema-config` and
`users-posts-migrate`. It must not remove the running API Deployment. A failed
migration blocks application upgrade; rollback does not downgrade the database.

## Platform manifests

Platform manifests provide the development namespace and `users-posts-sa`, the
`users-posts-db-secrets` SecretProviderClass, the regional RDS CA ConfigMap and
validation/bootstrap Pods. Development chart values reuse these objects.

## Kustomize

[Kustomize](../../kustomize/README.md) supplies an alternative base, development
overlay, production reference and migration overlay. Render it for comparison
and validation. Do not apply overlapping resources over the live Helm release.

## AWS Load Balancer Controller

The controller owns application ALBs, listeners, target groups, registrations,
TargetGroupBindings and controller-created support resources. Terraform and
application Helm templates must not create duplicate AWS load-balancer objects.
Keep the controller running until its application load balancers are removed.

## CI and application

GitHub Actions owns tests, dependency/container validation, Terraform validation,
Helm lint/rendering, Kustomize checks and repository secret scanning. It is not
an application deployment owner.

The API owns routes, `/health`, `/ready`, SQLAlchemy access, Alembic migrations
and its container build. The normal image/deploy/rollback commands live in
`application/users-posts-app/scripts/` and use the guarded target from
`scripts/eks-target.json`.
