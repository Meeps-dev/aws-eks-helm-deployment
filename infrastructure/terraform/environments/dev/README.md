# EKS and Helm Development Terraform Root

This root module will manage the AWS development infrastructure for the EKS and Helm deployment project.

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
