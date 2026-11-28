# Application Pod Identity

Provides dedicated AWS workload permissions for the
FastAPI application running on Amazon EKS.

## Identity

- Namespace: meeps-dev
- ServiceAccount: meeps-api
- Trusted service: pods.eks.amazonaws.com
- Session tags: enabled
- Trust restricted to cluster, namespace and ServiceAccount

## Permissions

The application can read and describe only its assigned
Secrets Manager database secret.

No application permissions are attached to the EC2 node role.

## Secret management

Terraform manages secret metadata and IAM permissions only.

Actual database credentials are managed outside Terraform
state and must never be committed to Git.

## Ownership

Terraform manages AWS resources and the Pod Identity association.

Kubernetes manifests manage the namespace and ServiceAccount.

Helm will reuse these resources during application deployment.
