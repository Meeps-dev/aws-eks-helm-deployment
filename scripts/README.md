# Project scripts

## Active destination

[`eks-target.json`](eks-target.json) is the shared configuration for the current
AWS account, Region, named profile, EKS cluster/context, Terraform root, kubeconfig
and database CA. It selects account `753833838884`, Stockholm `eu-north-1`, and
profile `meeps-753833838884`. It contains no credentials.

The deployed Terraform working directory and kubeconfig remain under the ignored
`.migration/753833838884-eu-north-1/` directory. Hiding that directory in VS Code
does not affect these scripts. Preserve it and its state/recovery files.

## Restore and verify the terminal

From the repository root, in Bash or zsh:

```bash
source scripts/eks-env.sh
aws sts get-caller-identity
kubectl get nodes
```

The loader selects the tracked destination, clears retired credential and
Terraform overrides, verifies the local kubeconfig's account/cluster and context,
creates a private `CHECK_DIR`, and loads the guarded client wrappers. Loading the
environment makes no AWS changes.

For the additional read-only account, state, live endpoint and controller checks:

```bash
source scripts/load-eks-context.sh
```

This exports `VPC_ID`, `LBC_ROLE_ARN`, controller versions and endpoint metadata
only after AWS identity, Terraform outputs and kubeconfig agree.

## Install local access once

```bash
python3 scripts/install-eks-access.py
```

The installer points the project `kubeconfig-eks-helm` alias and `~/.kube/config`
at the configured destination kubeconfig. Existing links owned by this project
can be migrated from London after their original targets are backed up. Unrelated
links and regular kubeconfig files are preserved and require an explicit merge.
The labelled zsh hook preserves the rest of `.zshrc`; repeated runs are safe.
Installation makes no AWS calls. Backups stay under the selected Terraform root's
`.terraform/eks-access/install-backup/`.

New project terminals select the tracked destination. In other directories the
hook preserves unrelated AWS environment settings. Source `eks-env.sh` to select
this project explicitly from any directory.

## Hotspot endpoint access

```bash
python3 scripts/eks-access.py status
eks-connect
```

Direct access-helper commands now default to `eks-target.json`; a migration can
still opt into a fully explicit account/Region/root/kubeconfig selection. Partial
or conflicting selections fail before an update.

Before a matching cluster API command, the `kubectl` and `helm` wrappers compare
your public IPv4 address with the endpoint allowlist. If it changed, the helper
updates the ignored Terraform variables and prepares a locked plan. It permits
only an in-place `public_access_cidrs` update for the expected cluster/account,
using explicit `/32` entries. Other changes, imports, replacements, unknown
planned values and inconsistent state stop the operation.

The refresh keeps private endpoint access enabled, saves restricted recovery
files, and never force-unlocks or pushes state. IP lookup verifies HTTPS and
uses a bounded set of fallback services. An IP lookup failure alone allows the
client to try EKS without changing AWS; explicit `status`/`refresh` returns an
error. First access after a hotspot change can take several minutes.

For a command that must skip automatic endpoint changes:

```bash
MEEPS_EKS_AUTO_REFRESH=0 kubectl get nodes
```

Offline client commands and explicit other-cluster contexts pass through.
See [AWS endpoint guidance](https://docs.aws.amazon.com/eks/latest/userguide/config-cluster-endpoint.html)
and [Terraform plan JSON](https://developer.hashicorp.com/terraform/internals/json-format).

## Package, deploy and roll back the application

The source and build context are `application/users-posts-app/`. The application
entrypoints delegate to `scripts/eks-app.py` and select the central destination
without relying on inherited source-account credentials.

The chart is `helm/users-posts-chart`. Application Helm release `users-posts-dev`
owns Deployment `users-posts-api`, Service `users-posts-svc`, and ConfigMap
`users-posts-config`. The separate `users-posts-schema` release owns only Job
`users-posts-migrate` and ConfigMap `users-posts-schema-config`. Both use the
platform ServiceAccount `users-posts-sa` and SecretProviderClass
`users-posts-db-secrets`.

```bash
application/users-posts-app/scripts/package.sh --tag my-next-build
application/users-posts-app/scripts/deploy.sh --image-digest sha256:PASTE_VERIFIED_DIGEST
helm history users-posts-dev -n meeps-dev
application/users-posts-app/scripts/rollback.sh --revision 2
```

Use a new immutable image tag for every build and copy the full verified digest
reported by packaging. Packaging builds Linux AMD64, publishes to the destination
`users-posts-app` ECR repository and compares local/ECR digests. Deploy validates
account, repository, image, state and kubeconfig before running a separate
`users-posts-schema` Helm release. A failed migration prevents the API upgrade; the
existing application Deployment stays enabled while migrations run. Rollback
requires a successful application revision and checks its destination image;
it does not downgrade the database schema. Check history before selecting a
revision from `users-posts-dev`; schema release history is separate and is not an
API rollback target.

The old EC2/systemd commands are archived under the application's
`scripts/legacy-ec2/` directory and require explicit opt-in. They are not used by
the EKS entrypoints. See the [application script guide](../application/users-posts-app/scripts/README.md).

## Database credentials and node checks

`bootstrap-rds-credentials.py` selects the configured Stockholm CA/profile and
checks the secret ARNs, STS identity, exact EKS cluster and endpoint before reading
credentials or executing database commands. It keeps existing initialized
credentials rather than rotating them. Runtime checks stay enabled under
`python -O`. Use it only with the destination metadata and temporary bootstrap
Pod described in the [migration runbook](../docs/runbooks/aws-account-migration.md).

```bash
python3 scripts/validate-node-security.py
```

The node validator loads the same target and checks AWS identity, state and
kubeconfig agreement before accessing nodes. It verifies the applied instance
types/count, private subnets, zones, encrypted root volumes, tags and IMDSv2/hop
limit settings. Success ends with `NODE_SECURITY_VALIDATION_PASSED`.

## Preparing another migration

`prepare-account-migration.py` is an offline preparation tool for a separate,
empty destination working directory. It excludes source state, credentials,
local variables and backend metadata and refuses to overwrite an existing
migration directory. It does not redeploy the current environment.

```bash
python3 scripts/prepare-account-migration.py --help
```

Follow the migration runbook for isolated state, credentials, data strategy and
account-plan/cost checks. The currently deployed destination is already prepared;
keep its files in place.
