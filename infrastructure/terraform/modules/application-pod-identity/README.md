# Application Pod Identity

Provides dedicated AWS workload permissions for the
FastAPI application running on Amazon EKS.

## Identity

- Namespace: meeps-dev
- ServiceAccount: `users-posts-sa`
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

The `users-posts-dev` Helm release from `helm/users-posts-chart/` reuses the
platform identity and `users-posts-db-secrets` SecretProviderClass in development.
The Pod Identity association must select the same ServiceAccount as the Pods.

The selected destination is account `753833838884` in `eu-north-1`. Association
changes must be checked in a reviewed plan for that destination.

## Single workload identity

The module grants access to the single configured `service_account_name`,
currently `users-posts-sa`. The IAM trust conditions retain the exact cluster,
namespace and ServiceAccount restrictions. There is no legacy-ServiceAccount
input or temporary identity union in the current configuration.

The single-entry `for_each` preserves the deployed Terraform address
`aws_eks_pod_identity_association.application["users-posts-sa"]`. Keep that key
stable when simplifying configuration; switching to an unkeyed resource would
change its state address. On 3 December 2026, the completed transition's
temporary inputs and obsolete `moved` block were removed from source. Review
a full destination plan after synchronizing the private working copy.

The synchronized configuration passed formatting and validation on 3 December
2026. The full destination plan refreshed the existing keyed association and
reported no changes, exit `0`; no apply or manual state edit was performed.
See [the cleanup verification](../../../../docs/evidence/migration-2026-12-02/legacy-identity-cleanup-2026-12-03.json).

The 2 December 2026 cutover completed with the legacy set empty and the previous
association retired; the new association and shared database secret remained.
See [the verified record](../../../../docs/evidence/migration-2026-12-02/naming-cutover-validation.json).
