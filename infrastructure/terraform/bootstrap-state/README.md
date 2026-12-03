# Destination state bucket bootstrap

The earlier destination rebuild already created the Stockholm state bucket;
see its [dated verification record](../../../docs/evidence/migration-2026-12-02/rebuild-validation.txt).
Use the existing private bootstrap state for that bucket. The fresh-bootstrap
commands below apply only when the selected working directory does not exist.

This independent Terraform root creates the destination state bucket with
AES256 encryption, versioning, public-access blocking and enforced bucket
ownership. The bucket cannot be force-emptied, and its lifecycle prevents
destruction. Both destination account and Region are required; the AWS provider
rejects credentials for any other account.

Keep this source directory free of runtime state. Copy only its configuration
and lock file to a **new private working directory** under the ignored migration
directory. For the Stockholm destination, from the repository root:

```bash
umask 077
mkdir -p .migration/753833838884-eu-north-1
mkdir .migration/753833838884-eu-north-1/bootstrap-state
cp infrastructure/terraform/bootstrap-state/*.tf \
  infrastructure/terraform/bootstrap-state/.terraform.lock.hcl \
  .migration/753833838884-eu-north-1/bootstrap-state/
```

If the bootstrap directory already exists, inspect and reuse its own state
instead of overwriting or deleting it. Never copy source-account state,
`.terraform` metadata, saved plans or credentials into this directory.

Use a dedicated named profile, such as `meeps-753833838884`, with a current
destination login. Clear stale credential environment variables, verify the
account with `aws sts get-caller-identity --profile meeps-753833838884
--region eu-north-1`, then run in the copied directory:

```bash
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_SECURITY_TOKEN
unset TF_DATA_DIR TF_WORKSPACE TF_CLI_ARGS TF_CLI_ARGS_init TF_CLI_ARGS_plan TF_CLI_ARGS_apply
export AWS_PROFILE=meeps-753833838884
export AWS_REGION=eu-north-1
export AWS_DEFAULT_REGION=eu-north-1
export TF_VAR_expected_aws_account_id=753833838884
export TF_VAR_aws_region=eu-north-1

terraform init -input=false -lockfile=readonly
terraform validate
terraform plan -input=false -out=bootstrap.tfplan
```

Review the saved plan and authenticated identity before applying it. Once the
bucket exists, use outputs `bucket_name` and `bucket_region` in the separate
application root's `backend.hcl`; enable `encrypt = true` and
`use_lockfile = true` there. The destination profile needs object read/write,
listing, and lock-object deletion permissions. If a bucket already exists,
verify its ownership and controls before choosing whether to import it;
do not assume this configuration owns it.

This bootstrap deliberately uses the default **local backend**. Preserve its
private `terraform.tfstate` and backups separately from the application state.
Do not initialize it with the application's S3 backend or `-migrate-state`.
State and saved plans must stay out of Git. Do not remove `prevent_destroy` to
make a cleanup plan pass; first resolve the state-retention requirement.
