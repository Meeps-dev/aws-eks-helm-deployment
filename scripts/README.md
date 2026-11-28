# Project Scripts

## Restore the EKS working environment

After opening a terminal, run:

```bash
cd ~/aws-eks-helm-deployment
source scripts/eks-env.sh

aws eks describe-cluster \
  --name "$CLUSTER_NAME" \
  --query 'cluster.{Name:name,Status:status,Version:version}' \
  --output table
kubectl config current-context
kubectl cluster-info
```

Use `source` so the variables remain available in your current Bash or zsh
terminal. The script restores the project variables, enables `pipefail`, and
creates a private temporary `CHECK_DIR` for the validation checkpoint.

The working kubeconfig is `$TF_ROOT/kubeconfig-eks-helm`, under
`infrastructure/terraform/environments/dev`. The local installer below links
both the project-root `kubeconfig-eks-helm` path and `~/.kube/config` to this
working file. This fixes older checkpoint snippets that select the root path.
Without a usable kubeconfig or current context, `kubectl` can attempt to connect
to `localhost:8080` instead of EKS; that error is a local configuration problem.

Expected results: cluster status `ACTIVE`, Kubernetes version `1.36`, and context
`meeps-eks-helm-dev`. Restoring these variables does not create or modify AWS
resources.

## Automatic access after a hotspot reconnect

Install once on this Mac:

```bash
cd ~/aws-eks-helm-deployment
python3 scripts/install-eks-access.py
source scripts/eks-env.sh
kubectl get nodes
```

The installer preserves existing shell settings, adds a labelled source block
to `~/.zshrc`, and creates the two kubeconfig links if those paths are unused.
It refuses to overwrite conflicting kubeconfigs. It creates no AWS resources.
New zsh terminals load the hook automatically; source `scripts/eks-env.sh` once
in an already-open terminal. Bash users can source that same helper.

The hook puts small `kubectl` and `helm` launchers on `PATH`, so Python
`subprocess` calls inherit the same behavior. Before a command that contacts
this project's cluster, the launcher compares the current public IPv4 address
with the live EKS endpoint allowlist. After an IP change it:

1. Replaces the previously managed `/32` in the ignored
   `local.auto.tfvars.json`, preserving any other approved `/32` entries.
2. Saves a locked Terraform plan targeted to the existing EKS cluster.
3. Checks the plan JSON and permits only an in-place `public_access_cidrs`
   update for this account and cluster. Other resource changes, replacements,
   imports, and deferred changes stop the refresh.
4. Applies the saved plan, confirms the live allowlist, and runs your command.

Your phone still receives changing IP addresses. This removes the manual
allowlist edits; it does not assign the phone a static IP. The first API command
after reconnecting may take several minutes while AWS updates the endpoint.
Ordinary checks do not apply Terraform when the current IP is already allowed.
Local/offline commands and commands selecting another cluster pass through.
The existing AWS CLI token authentication and private endpoint remain in use.

IP discovery uses system `curl` with IPv4 and HTTPS certificate verification,
trying AWS Check IP, ipify, and icanhazip within a 15-second lookup budget. This
avoids depending on a Python virtual environment's TLS setup. If every lookup
fails, automatic preflight reports the DNS, TLS, or timeout failure and lets
`kubectl`/`helm` try EKS directly. It does not change Terraform or reuse a cached
IP. Commands can therefore still work when only the IP lookup service is
unavailable. If your IP has changed too, restore connectivity and run
`eks-connect` to refresh access; explicit `refresh` and `status` report lookup
failure with a nonzero exit code.

To inspect or refresh explicitly:

```bash
python3 scripts/eks-access.py status
eks-connect
```

AWS credentials need access to read the cluster and Terraform backend and to
update this cluster's endpoint configuration. If AWS STS itself cannot be
reached, restore hotspot connectivity before retrying. Automatic refresh cannot
repair an interrupted internet connection or expired credentials.

Plans, logs, state backups, and local setup backups stay private under
`$TF_ROOT/.terraform/eks-access/`. State locking remains enabled. If an apply
fails or is cancelled, the helper preserves recovery files and reports their
location; it never force-unlocks or pushes state automatically. Review the
normal full Terraform plan before a deployment, since a targeted access repair
does not check every infrastructure resource.

For a command that must skip automatic access changes:

```bash
MEEPS_EKS_AUTO_REFRESH=0 kubectl get nodes
```

The `/32` restriction follows [AWS endpoint access guidance](https://docs.aws.amazon.com/eks/latest/userguide/config-cluster-endpoint.html).
Plan validation uses [HashiCorp's JSON plan format](https://developer.hashicorp.com/terraform/internals/json-format).

## Validate node security (Step 6.3)

From the repository root, run:

```bash
source scripts/eks-env.sh
python3 scripts/validate-node-security.py 2>&1 | tee "$CHECK_DIR/node-security.txt"
```

The validator first runs the same access preflight before its bounded API reads.
Its resource checks read the applied Terraform state for instance types, node count,
private subnets, Availability Zones, root-volume size, and common tags. It checks
the live Kubernetes nodes and their EC2 instances and volumes, including the
checkpoint requirement for IMDSv2 and metadata response hop limit `1`.

Success ends with `NODE_SECURITY_VALIDATION_PASSED`. Failures identify the
resource and the expected and actual values. `2>&1` captures errors in the log,
and the sourced environment enables `pipefail` so `tee` cannot hide a failure.

The previous checkpoint snippet hardcoded `t3.medium`; the deployed development
nodes use `t3.small`. Editing a launch-template setting also does not update
existing instances: the managed node group must roll to the new template
version before the live metadata check can pass. Node and storage checks are
read-only; the access preflight may refresh the endpoint `/32` as described above.

## Planned automation

Project automation will be added here for:

- Preflight validation
- Container build and push
- EKS cluster verification
- Application verification
- Teardown verification

Scripts must fail safely and must never print credentials or secret values.
