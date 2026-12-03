# EKS and Helm Development Terraform Root

This is the reusable development Terraform source. The current target is
account `753833838884`, Stockholm (`eu-north-1`), selected by
`scripts/eks-target.json`. Operational commands use its private destination copy
under `.migration/`; the original backend/configuration is retained separately.
Do not point existing source-account state at new credentials or migrate it to
pretend that resources moved accounts.

Application source is `application/users-posts-app/`; its image/ECR repository is
`users-posts-app`. The application chart is `helm/users-posts-chart/`, release
`users-posts-dev`. Pod Identity must select `users-posts-sa` in `meeps-dev`.
Use the [current operations runbook](../../../../docs/runbooks/aws-account-migration.md)
and [naming contract](../../../../docs/standards/eks-helm-naming-and-tags.md).

## Remote backend workflow

1. Identify the existing Terraform state bucket.
2. Confirm encryption, versioning, public-access blocking, and state-lock permissions.
3. Copy `backend.hcl.example` to the ignored `backend.hcl`.
4. Replace the placeholder bucket name.
5. Initialise with:

```bash
terraform init -backend-config=backend.hcl
```

## Provider checksums for macOS and CI

GitHub Actions uses Linux AMD64, while local development uses macOS AMD64.
After changing provider versions, run the following from this directory and
commit the updated `.terraform.lock.hcl`:

```bash
terraform providers lock \
  -platform=linux_amd64 \
  -platform=darwin_amd64
```

This fetches signed provider packages from their origin registry and records
the checksums for both platforms without applying infrastructure changes.
For Apple Silicon development, also include `-platform=darwin_arm64`.
See HashiCorp's [provider locking documentation](https://developer.hashicorp.com/terraform/cli/commands/providers/lock).

Keep CI's `-lockfile=readonly` flag. A lock file containing only the macOS
`h1:` checksum can let Linux initialization verify the downloaded archive
using a `zh:` checksum, then fail validation when checking the extracted
provider. Recording both platform checksums fixes this without disabling
verification or deleting the lock file.

## Fresh destination account configuration

Set `expected_aws_account_id` explicitly in an isolated destination configuration
to reject credentials for another account. The default `null` preserves the
existing provider behavior. This provider guard does not protect the S3 backend;
verify the backend account and bucket separately.

The default `create_ecr_repository = false` continues to look up the existing
externally managed repository. Set it to `true` only in a separate destination
configuration with a fresh, empty backend. Do not toggle it in the source
account's existing state or copy source state into the destination. A new
repository uses immutable tags, AES256 encryption, scanning on push, and a
lifecycle policy that expires only untagged images older than seven days.
Tagged images remain available, and a populated repository cannot be forcibly
deleted by this configuration.

## Validation without the remote backend

From this directory, use a fresh data directory to avoid the existing local
backend configuration and provider installation:

```bash
export TF_DATA_DIR="$(mktemp -d)"
terraform init -backend=false -input=false -lockfile=readonly
terraform validate
unset TF_DATA_DIR
```

These commands validate the configuration without planning or applying
changes to AWS.

## Current workload identity

The application uses only `users-posts-sa`. The temporary legacy-ServiceAccount
variables and completed state-migration `moved` block were removed from source
on 3 December 2026. The module retains a single-entry `for_each`, preserving the
deployed association address ending in `application["users-posts-sa"]`.
There is no legacy identity setting to populate in current variables. Review
a full destination plan after synchronizing the private working tree.
See [the module identity guide](../../modules/application-pod-identity/README.md).

The synchronized private working tree passed formatting, validation and a full
destination plan with no changes, exit `0`, on 3 December 2026. The plan refreshed
the existing keyed association; no apply or manual state edit was performed.
See [the cleanup verification](../../../../docs/evidence/migration-2026-12-02/legacy-identity-cleanup-2026-12-03.json).

The completed 2 December 2026 naming cutover left the legacy identity set empty
and the final full plan unchanged. Its [verification record](../../../../docs/evidence/migration-2026-12-02/naming-cutover-validation.json)
is separate from the earlier rebuild evidence.
