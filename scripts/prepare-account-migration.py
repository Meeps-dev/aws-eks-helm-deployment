#!/usr/bin/env python3
"""Prepare an isolated destination configuration without contacting AWS."""

import argparse
import ipaddress
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TF_PATH = Path("infrastructure/terraform")


def endpoint_cidr(value):
    try:
        network = ipaddress.ip_network(value, strict=True)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use a public IPv4 /32 address") from exc
    if network.version != 4 or network.prefixlen != 32 or not network.network_address.is_global:
        raise argparse.ArgumentTypeError("Use a public IPv4 /32 address")
    return str(network)


def validate_target(account, region, profile, admin_arn):
    if not re.fullmatch(r"[0-9]{12}", account):
        raise ValueError("Destination account ID must contain exactly 12 digits")
    if not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[0-9]+", region):
        raise ValueError("Invalid destination AWS Region")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", profile) or profile == "default":
        raise ValueError("Use a dedicated named AWS profile, not default")
    if admin_arn and not re.fullmatch(
        rf"arn:aws:iam::{account}:(?:user|role)/[A-Za-z0-9_+=,.@/-]+", admin_arn
    ):
        raise ValueError("Administrator must be an IAM user or role in the destination account")


def tracked_terraform_files(root):
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", str(TF_PATH)],
        capture_output=True, check=True,
    )
    files = []
    for name in result.stdout.decode().split("\0"):
        if not name:
            continue
        path = Path(name)
        # Only configuration and pinned provider checksums, never state, local
        # variables, backend metadata, saved plans, credentials, or kubeconfigs.
        if path.suffix == ".tf" or path.name in {".terraform.lock.hcl", "iam-policy.json"}:
            source = root / path
            if source.is_symlink() or not source.is_file():
                raise ValueError(f"Expected a regular configuration file: {path}")
            files.append(path)
    required = TF_PATH / "environments/dev/variables.tf"
    if required not in files:
        raise ValueError("Development Terraform configuration was not found")
    return files


def write_private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Refuse replacement even within a newly generated directory.
    with path.open("x") as stream:
        os.chmod(path, 0o600)
        stream.write(value)


def write_json(path, value):
    write_private(path, json.dumps(value, indent=2) + "\n")


def secret_provider_region(template, region):
    """Replace the one region field regardless of the source's current Region."""
    rendered, replacements = re.subn(
        r"(?m)^([ \t]*region:[ \t]*)[^\r\n]*$",
        lambda match: match.group(1) + region,
        template,
    )
    if replacements != 1:
        raise ValueError("Expected exactly one Region in the platform SecretProviderClass template")
    return rendered


def prepare(root, account, region, profile, admin_arn=None, cidrs=None,
            repository_name="users-posts-app"):
    validate_target(account, region, profile, admin_arn)
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:[._/-][a-z0-9]+)*", repository_name) or not 2 <= len(repository_name) <= 256:
        raise ValueError("Use a lowercase ECR repository name between 2 and 256 characters")
    cidrs = list(dict.fromkeys(endpoint_cidr(value) for value in (cidrs or [])))
    files = tracked_terraform_files(root)
    spc = secret_provider_region(
        (root / "kubernetes/platform/secrets/secretproviderclass.yaml").read_text(), region,
    )
    parent = root / ".migration"
    if parent.is_symlink():
        raise ValueError("Migration directory must not be a symlink")
    parent.mkdir(exist_ok=True, mode=0o700)
    destination = parent / f"{account}-{region}"
    # Existing output may contain independent state or a recovery artifact.
    destination.mkdir(mode=0o700, exist_ok=False)
    for path in files:
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copyfile(root / path, target)
        target.chmod(0o600)

    tf_root = destination / TF_PATH / "environments/dev"
    variables = {
        "expected_aws_account_id": account,
        "aws_region": region,
        "availability_zones": [f"{region}a", f"{region}b"],
        "create_ecr_repository": True,
        "ecr_repository_name": repository_name,
    }
    if admin_arn:
        variables["cluster_admin_trusted_principal_arn"] = admin_arn
    if cidrs:
        variables["cluster_endpoint_public_access_cidrs"] = cidrs
    write_json(tf_root / "local.auto.tfvars.json", variables)
    write_private(tf_root / "backend.hcl", (
        f'bucket = "meeps-terraform-state-{account}-{region}"\n'
        'key = "aws-eks-helm-deployment/dev/terraform.tfstate"\n'
        f'region = "{region}"\n'
        f'profile = "{profile}"\n'
        f'allowed_account_ids = ["{account}"]\n'
        'encrypt = true\nuse_lockfile = true\n'
    ))
    write_json(destination / "manifests/helm-values.json", {
        "image": {
            "repository": f"{account}.dkr.ecr.{region}.amazonaws.com/{repository_name}",
            "tag": "migration-image-not-verified",
            "digest": "",
        },
        "secrets": {"region": region},
    })
    write_private(destination / "manifests/secretproviderclass.yaml", spc)
    ca_name = f"{region}-bundle.pem"
    ca_source = root / "kubernetes/platform/database-tls" / ca_name
    if ca_source.is_file():
        ca_pem = ca_source.read_text()
        write_private(destination / "manifests" / ca_name, ca_pem)
        write_json(destination / "manifests/rds-ca.yaml", {
            "apiVersion": "v1", "kind": "ConfigMap",
            "metadata": {"name": "meeps-rds-ca", "namespace": "meeps-dev"},
            "data": {ca_name: ca_pem},
        })
    write_json(destination / "manifests/controller-values.json", {
        "clusterName": "meeps-eks-helm-dev-eks", "region": region,
        "vpcId": "REPLACE_WITH_DESTINATION_TERRAFORM_OUTPUT",
    })
    missing = []
    if not admin_arn:
        missing.append("cluster_admin_trusted_principal_arn")
    if not cidrs:
        missing.append("cluster_endpoint_public_access_cidrs")
    write_json(destination / "migration.json", {
        "destination_account": account, "destination_region": region,
        "profile": profile, "configuration": "draft" if missing else "prepared",
        "ecr_repository_name": repository_name,
        "required_terraform_variables": missing,
        "availability_zones_require_live_verification": True,
        "aws_resources_created": False,
        "database_records_migrated": False,
        "image_verified": False,
    })
    environment = {
        "AWS_PROFILE": profile, "AWS_REGION": region, "AWS_DEFAULT_REGION": region,
        "AWS_PAGER": "", "AWS_CLI_AUTO_PROMPT": "off",
        "MEEPS_EKS_AUTO_REFRESH": "0",
        "KUBECONFIG": str(destination / "kubeconfig"),
        "MIGRATION_TF_ROOT": str(tf_root),
        "TF_ROOT": str(tf_root),
        "CLUSTER_NAME": "meeps-eks-helm-dev-eks",
        "MEEPS_RDS_CA_FILE": f"/mnt/rds-ca/{region}-bundle.pem",
        "MEEPS_EKS_TF_ROOT": str(tf_root),
        "MEEPS_EKS_EXPECTED_ACCOUNT": account,
        "MEEPS_EKS_REGION": region,
        "MEEPS_EKS_KUBECONFIG": str(destination / "kubeconfig"),
    }
    # Never inherit a source Terraform data directory or credential environment.
    lines = [
        "# Source in a dedicated destination terminal after AWS login.",
        "unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_SECURITY_TOKEN",
        "unset TF_VAR_cluster_admin_trusted_principal_arn TF_VAR_cluster_endpoint_public_access_cidrs",
        "unset TF_DATA_DIR TF_WORKSPACE TF_CLI_ARGS TF_CLI_ARGS_init TF_CLI_ARGS_plan TF_CLI_ARGS_apply",
    ]
    lines.extend(f"export {key}={shlex.quote(value)}" for key, value in environment.items())
    lines.append(". " + shlex.quote(str(root / "scripts/eks-shell.sh")))
    write_private(destination / "destination-env.sh", "\n".join(lines) + "\n")
    write_private(destination / "README.txt", (
        "This is an offline configuration snapshot, not a completed migration.\n"
        "It contains no source state, local variables, credentials, or kubeconfig.\n"
        "Keep this directory private; subsequent state and plans can contain secrets.\n"
        "Fill missing variables in infrastructure/terraform/environments/dev/local.auto.tfvars.json.\n"
        "Verify the new AWS profile/account, eligibility, region, AZs, versions, and costs first.\n"
        "Create and secure the independent destination state bucket before backend initialization.\n"
        "Use terraform init -reconfigure -backend-config=backend.hcl; never -migrate-state.\n"
        "Review a full saved plan before applying; no apply has been run.\n"
        "Verify the destination image digest before using manifests/helm-values.json.\n"
        "The RDS CA, credentials bootstrap, platform identities, and application data need migration.\n"
        "Use a dedicated destination kubeconfig; do not source scripts/eks-env.sh.\n"
        "Destination access helpers use the explicit account, Region, root, and kubeconfig selection.\n"
        "See docs/runbooks/aws-account-migration.md in the source repository.\n"
        "Regenerate only into a new empty destination after preserving any state/recovery files.\n"
    ))
    return destination, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--repository-name", default="users-posts-app")
    parser.add_argument("--admin-arn")
    parser.add_argument("--endpoint-cidr", type=endpoint_cidr, action="append", default=[])
    args = parser.parse_args()
    try:
        destination, missing = prepare(ROOT, args.account_id, args.region, args.profile,
                                       args.admin_arn, args.endpoint_cidr, args.repository_name)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Preparation stopped: {exc}", file=sys.stderr)
        return 1
    print(f"Prepared private destination configuration: {destination}")
    if missing:
        print("Draft: supply these variables before planning: " + ", ".join(missing))
    print("No AWS calls were made. No resources or database records were moved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
