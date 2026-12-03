#!/usr/bin/env python3
"""Read the tracked EKS destination without contacting AWS or Kubernetes."""

import argparse
import json
import re
import shlex
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    "account_id", "region", "profile", "cluster_name", "context",
    "terraform_root", "kubeconfig", "ca_file",
}


class TargetConfigurationError(ValueError):
    pass


def project_path(root, value, field):
    if not isinstance(value, str) or not value or "\0" in value:
        raise TargetConfigurationError(f"EKS target {field} must be a repository-relative path")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise TargetConfigurationError(f"EKS target {field} must be a repository-relative path")
    try:
        resolved = (root / relative).resolve()
    except (OSError, RuntimeError) as exc:
        raise TargetConfigurationError(f"EKS target {field} could not be resolved") from exc
    if not resolved.is_relative_to(root) or resolved == root:
        raise TargetConfigurationError(f"EKS target {field} must stay inside this repository")
    return resolved


def load_target(project_root=ROOT, require_files=False):
    """Return validated settings; host paths are absolute pathlib.Path values.

    ca_file is a path inside a workload's CA mount, not a host filesystem path.
    Missing local migration artifacts are allowed for offline CI unless
    require_files=True is requested by a local access command.
    """
    root = Path(project_root).resolve()
    path = root / "scripts/eks-target.json"
    try:
        if not path.resolve().is_relative_to(root):
            raise TargetConfigurationError("The EKS target configuration must stay inside this repository")
        target = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        if isinstance(exc, TargetConfigurationError):
            raise
        raise TargetConfigurationError("Read a valid scripts/eks-target.json before using EKS access scripts") from exc
    if not isinstance(target, dict) or set(target) != FIELDS:
        raise TargetConfigurationError("scripts/eks-target.json must contain the eight documented target fields")
    patterns = {
        "account_id": r"[0-9]{12}",
        "region": r"[a-z]{2}(?:-[a-z]+)+-[0-9]+",
        "profile": r"[A-Za-z0-9_.-]+",
        "cluster_name": r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}",
        "context": r"[A-Za-z0-9_.:/@-]+",
    }
    for field, pattern in patterns.items():
        if not isinstance(target[field], str) or not re.fullmatch(pattern, target[field]):
            raise TargetConfigurationError(f"Invalid EKS target {field}")
    if target["profile"] == "default":
        raise TargetConfigurationError("The EKS target requires a dedicated named AWS profile")
    ca_file = target["ca_file"]
    if (not isinstance(ca_file, str)
            or not re.fullmatch(r"/mnt/rds-ca/[A-Za-z0-9][A-Za-z0-9_.-]*\.pem", ca_file)
            or PurePosixPath(ca_file).parent != PurePosixPath("/mnt/rds-ca")):
        raise TargetConfigurationError("EKS target ca_file must name a PEM file directly inside /mnt/rds-ca")
    result = dict(target)
    for field in ("terraform_root", "kubeconfig"):
        result[field] = project_path(root, target[field], field)
    if require_files:
        if not result["terraform_root"].is_dir():
            raise TargetConfigurationError("The configured destination Terraform directory does not exist")
        kubeconfig = result["kubeconfig"]
        if not kubeconfig.is_file() or kubeconfig.stat().st_size == 0:
            raise TargetConfigurationError("The configured destination kubeconfig is missing or empty")
    return result


def shell_exports(target):
    """Emit only quoted assignments derived from the validated tracked target."""
    values = {
        "AWS_PROFILE": target["profile"],
        "AWS_REGION": target["region"],
        "AWS_DEFAULT_REGION": target["region"],
        "AWS_PAGER": "",
        "TF_ROOT": target["terraform_root"],
        "KUBECONFIG": target["kubeconfig"],
        "CLUSTER_NAME": target["cluster_name"],
        "KUBE_CONTEXT": target["context"],
        "MEEPS_EKS_TF_ROOT": target["terraform_root"],
        "MEEPS_EKS_EXPECTED_ACCOUNT": target["account_id"],
        "MEEPS_EKS_REGION": target["region"],
        "MEEPS_EKS_KUBECONFIG": target["kubeconfig"],
        "MEEPS_RDS_CA_FILE": target["ca_file"],
        "NAME_PREFIX": target["cluster_name"].removesuffix("-eks"),
        "PROJECT": "meeps-eks-helm",
    }
    return "\n".join(f"export {name}={shlex.quote(str(value))}" for name, value in values.items()) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--shell", action="store_true")
    parser.add_argument("--require-files", action="store_true")
    args = parser.parse_args()
    try:
        target = load_target(args.project_root, require_files=args.require_files)
    except TargetConfigurationError as exc:
        print(f"EKS target configuration failed: {exc}", file=sys.stderr)
        return 1
    if args.shell:
        print(shell_exports(target), end="")
    else:
        print(json.dumps(target, default=str, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
