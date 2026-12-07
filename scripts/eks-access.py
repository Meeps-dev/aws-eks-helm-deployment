#!/usr/bin/env python3
"""Refresh only this project's EKS endpoint /32 before Kubernetes API commands."""

import argparse
import copy
import fcntl
import importlib.util
import ipaddress
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_target_spec = importlib.util.spec_from_file_location("eks_access_target_config", Path(__file__).with_name("eks_target.py"))
_target_module = importlib.util.module_from_spec(_target_spec)
_target_spec.loader.exec_module(_target_module)
_initial_target = _target_module.load_target(ROOT)
TF_ROOT = _initial_target["terraform_root"]
VARIABLES = TF_ROOT / "local.auto.tfvars.json"
CANONICAL_KUBECONFIG = _initial_target["kubeconfig"]
ACCESS_DIR = TF_ROOT / ".terraform/eks-access"
CLUSTER = _initial_target["cluster_name"]
REGION = _initial_target["region"]
ACCOUNT = _initial_target["account_id"]
RETIRED_ACCOUNT = "256748318717"
ADDRESS = "module.eks_control_plane.aws_eks_cluster.this"
PROVIDER = "registry.terraform.io/hashicorp/aws"
CIDR_KEY = "cluster_endpoint_public_access_cidrs"
IP_SERVICES = (
    "https://checkip.amazonaws.com",
    "https://api.ipify.org",
    "https://ipv4.icanhazip.com",
)


class AccessError(Exception):
    pass


class PublicIPError(AccessError):
    pass


def require(condition, message):
    if not condition:
        raise AccessError(message)


def configure_from_environment(environment=None):
    """Select an explicitly isolated account configuration at CLI startup only."""
    global TF_ROOT, VARIABLES, CANONICAL_KUBECONFIG, ACCESS_DIR, REGION, ACCOUNT

    environment = os.environ if environment is None else environment
    keys = (
        "MEEPS_EKS_TF_ROOT", "MEEPS_EKS_EXPECTED_ACCOUNT",
        "MEEPS_EKS_REGION", "MEEPS_EKS_KUBECONFIG",
    )
    if not any(key in environment for key in keys):
        return
    require(all(isinstance(environment.get(key), str) and environment[key] for key in keys),
            "Set all four MEEPS_EKS_TF_ROOT, MEEPS_EKS_EXPECTED_ACCOUNT, MEEPS_EKS_REGION, and MEEPS_EKS_KUBECONFIG together")

    account = environment["MEEPS_EKS_EXPECTED_ACCOUNT"]
    region = environment["MEEPS_EKS_REGION"]
    require(re.fullmatch(r"[0-9]{12}", account) is not None,
            "MEEPS_EKS_EXPECTED_ACCOUNT must contain exactly 12 digits")
    require(re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[0-9]+", region) is not None,
            "MEEPS_EKS_REGION must be an AWS Region code")

    terraform_root = Path(environment["MEEPS_EKS_TF_ROOT"])
    kubeconfig = Path(environment["MEEPS_EKS_KUBECONFIG"])
    require(terraform_root.is_absolute() and kubeconfig.is_absolute(),
            "EKS configuration paths must be absolute")
    try:
        terraform_root = terraform_root.resolve(strict=True)
        kubeconfig = kubeconfig.resolve(strict=True)
    except OSError as exc:
        raise AccessError("EKS configuration paths must already exist") from exc
    repository = ROOT.resolve()
    require(terraform_root.is_relative_to(repository) and kubeconfig.is_relative_to(repository),
            "EKS configuration paths must stay inside this repository")
    require(terraform_root.is_dir() and kubeconfig.is_file(),
            "Expected an existing Terraform directory and kubeconfig file")
    source_root = (repository / "infrastructure/terraform/environments/dev").resolve()
    require(account == RETIRED_ACCOUNT or terraform_root != source_root,
            "A different AWS account requires a separate destination Terraform root")

    variables_path = terraform_root / "local.auto.tfvars.json"
    try:
        variables_path = variables_path.resolve(strict=True)
        require(variables_path.is_relative_to(terraform_root),
                "Destination variables must stay inside the selected Terraform root")
        variables = json.loads(variables_path.read_text())
    except (OSError, ValueError) as exc:
        raise AccessError("The selected local.auto.tfvars.json must exist and contain valid JSON") from exc
    require(isinstance(variables, dict)
            and variables.get("expected_aws_account_id") == account
            and variables.get("aws_region") == region,
            "Destination Terraform account and Region must match the explicit EKS configuration")

    # Commit the selection only after every path and identity check succeeds.
    TF_ROOT = terraform_root
    VARIABLES = variables_path
    CANONICAL_KUBECONFIG = kubeconfig
    ACCESS_DIR = terraform_root / ".terraform/eks-access"
    REGION = region
    ACCOUNT = account


def configure_active_target(environment=None):
    """CLI calls default to the tracked destination, never the retired account."""
    global CLUSTER
    environment = os.environ if environment is None else environment
    keys = ("MEEPS_EKS_TF_ROOT", "MEEPS_EKS_EXPECTED_ACCOUNT",
            "MEEPS_EKS_REGION", "MEEPS_EKS_KUBECONFIG")
    if any(key in environment for key in keys):
        configure_from_environment(environment)
        return
    try:
        target = _target_module.load_target(ROOT, require_files=True)
    except ValueError as exc:
        raise AccessError(str(exc)) from exc
    selection = {
        "MEEPS_EKS_TF_ROOT": str(target["terraform_root"]),
        "MEEPS_EKS_EXPECTED_ACCOUNT": target["account_id"],
        "MEEPS_EKS_REGION": target["region"],
        "MEEPS_EKS_KUBECONFIG": str(target["kubeconfig"]),
    }
    configure_from_environment(selection)
    CLUSTER = target["cluster_name"]
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                "AWS_SECURITY_TOKEN", "TF_DATA_DIR", "TF_WORKSPACE"):
        environment.pop(key, None)
    for key in list(environment):
        if key.startswith("TF_CLI_ARGS"):
            environment.pop(key)
    environment.update(selection)
    environment.update(AWS_PROFILE=target["profile"], AWS_REGION=target["region"],
                       AWS_DEFAULT_REGION=target["region"], AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off")


def log(message):
    print(f"[EKS access] {message}", file=sys.stderr, flush=True)


def validate_cidrs(values):
    require(isinstance(values, list) and values, "Expected a nonempty IPv4 /32 allowlist")
    for value in values:
        require(isinstance(value, str) and value.endswith("/32"),
                "Endpoint addresses must use explicit IPv4 /32 notation")
        try:
            network = ipaddress.ip_network(value, strict=True)
        except (ValueError, TypeError) as exc:
            raise AccessError("Invalid endpoint CIDR") from exc
        require(network.version == 4 and network.prefixlen == 32,
                "Automatic access permits only individual IPv4 /32 addresses")
    require(len(set(values)) == len(values), "Duplicate endpoint CIDRs require review")
    return list(values)


def build_target_cidrs(configured, previous_managed_cidr, current_cidr):
    validate_cidrs(configured)
    validate_cidrs([current_cidr])
    result = [cidr for cidr in configured if cidr != previous_managed_cidr]
    if current_cidr not in result:
        result.append(current_cidr)
    return validate_cidrs(result)


def previous_managed_cidr(configured, marker, expected_arn):
    """Recover a failed update without accumulating old hotspot addresses."""
    if marker.get("cluster_arn") == expected_arn:
        for key in ("pending_cidr", "cidr"):
            if marker.get(key) in configured:
                return marker[key]
    return configured[0] if len(configured) == 1 else None


def contains_unknown(value):
    if isinstance(value, dict):
        return any(contains_unknown(item) for item in value.values())
    if isinstance(value, list):
        return any(contains_unknown(item) for item in value)
    return value is True


def validate_endpoint_plan(plan, expected_arn, desired_cidrs):
    """Fail closed on anything except an exact in-place endpoint CIDR update."""
    validate_cidrs(desired_cidrs)
    require(str(plan.get("format_version", "")).split(".")[0] == "1",
            "Unsupported Terraform plan format")
    # Terraform marks targeted plans incomplete even without deferred changes.
    # Permit this one repair only after checking every planned resource action.
    require(not plan.get("errored"), "Terraform produced an errored plan")
    require(not plan.get("action_invocations"), "Terraform actions require manual review")
    require(not plan.get("deferred_changes"), "Deferred changes require manual review")
    for item in plan.get("resource_changes", []):
        change = item.get("change", {})
        require(not item.get("deposed") and not item.get("previous_address")
                and not change.get("importing") and not change.get("replace_paths"),
                "Imports, moves, or replacements require manual review")
        require(item.get("mode") in ("managed", "data"), "Unexpected resource mode")
        if item["mode"] == "data":
            require(change.get("actions") in (["read"], ["no-op"]),
                    "Unexpected data-source action")
    mutations = [
        item for item in plan.get("resource_changes", [])
        if item.get("mode", "managed") == "managed"
        and item.get("change", {}).get("actions") != ["no-op"]
    ]
    if not mutations:
        return False
    require(len(mutations) == 1, "Plan contains unrelated managed-resource changes")
    item = mutations[0]
    change = item["change"]
    require(item.get("address") == ADDRESS, "Plan changes a resource other than the EKS endpoint")
    require(item.get("type") == "aws_eks_cluster", "Unexpected resource type")
    require(item.get("provider_name") == PROVIDER, "Unexpected Terraform provider")
    require(change.get("actions") == ["update"], "Resource creation, replacement, or deletion is prohibited")
    require(not item.get("deposed") and not item.get("previous_address"), "Moved/deposed resources require review")
    require(not change.get("importing") and not change.get("replace_paths"), "Import/replacement requires review")
    require(not contains_unknown(change.get("after_unknown", {})), "Unknown planned values require review")
    before, after = change.get("before"), change.get("after")
    require(isinstance(before, dict) and isinstance(after, dict), "Missing before/after cluster values")
    expected_name = expected_arn.split(":cluster/", 1)[-1]
    expected_region = expected_arn.split(":")[3]
    for value in (before, after):
        require(value.get("arn") == expected_arn and value.get("name") == expected_name,
                "Plan targets a different cluster/account")
        require(value.get("region", expected_region) == expected_region, "Plan targets a different Region")
        vpc = value.get("vpc_config")
        require(isinstance(vpc, list) and len(vpc) == 1, "Unexpected endpoint configuration")
        require(vpc[0].get("endpoint_public_access") is True
                and vpc[0].get("endpoint_private_access") is True,
                "Both existing endpoint access modes must remain enabled")
        validate_cidrs(vpc[0].get("public_access_cidrs"))
    require(set(after["vpc_config"][0]["public_access_cidrs"]) == set(desired_cidrs),
            "Planned allowlist differs from the approved /32 addresses")
    left, right = copy.deepcopy(before), copy.deepcopy(after)
    left["vpc_config"][0].pop("public_access_cidrs")
    right["vpc_config"][0].pop("public_access_cidrs")
    require(left == right, "Plan changes cluster settings beyond public_access_cidrs")
    return True


def run_json(args, timeout=180, env=None):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env, check=False)
    require(result.returncode == 0, f"{args[0]} read failed; check AWS credentials/network or the selected kubeconfig")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise AccessError(f"{args[0]} returned invalid JSON") from exc


def aws_cluster():
    return run_json([
        "aws", "eks", "describe-cluster", "--name", CLUSTER,
        "--region", REGION, "--output", "json", "--no-cli-pager",
        "--cli-connect-timeout", "10", "--cli-read-timeout", "20",
    ])["cluster"]


def public_ip():
    # macOS curl uses the system TLS setup rather than a virtualenv's CA bundle.
    curl = "/usr/bin/curl" if Path("/usr/bin/curl").is_file() else shutil.which("curl")
    if not curl:
        raise PublicIPError("Public IPv4 lookup needs curl; no endpoint settings were changed")
    deadline = time.monotonic() + 15
    failures = {}
    descriptions = {5: "proxy DNS failure", 6: "DNS failure", 7: "connection failure",
                    22: "HTTP error", 28: "timeout", 35: "TLS failure",
                    60: "certificate verification failure", 63: "response too large",
                    77: "CA certificate configuration error"}
    for _attempt in range(2):
        for url in IP_SERVICES:
            remaining = deadline - time.monotonic()
            if remaining < 0.1:
                break
            timeout = min(4.0, remaining)
            host = url.split("//", 1)[1]
            try:
                result = subprocess.run([
                    curl, "--disable", "--ipv4", "--fail", "--silent", "--show-error",
                    "--proto", "=https", "--max-filesize", "128",
                    "--connect-timeout", str(min(3.0, timeout)),
                    "--max-time", str(timeout), url,
                ], capture_output=True, text=True, timeout=timeout + 0.25, check=False)
                if result.returncode:
                    failures[host] = descriptions.get(result.returncode, f"curl error {result.returncode}")
                    continue
                value = result.stdout.strip()
                if len(value) > 128:
                    raise ValueError("oversized response")
                address = ipaddress.IPv4Address(value)
                if not address.is_global:
                    raise ValueError("non-public address")
                return str(address)
            except subprocess.TimeoutExpired:
                failures[host] = "timeout"
            except (ValueError, UnicodeError):
                failures[host] = "invalid public IPv4 response"
            except OSError:
                failures[host] = "curl could not run"
        if deadline - time.monotonic() < 0.1:
            break
    detail = "; ".join(f"{host}: {reason}" for host, reason in failures.items())
    raise PublicIPError(f"Public IPv4 lookup unavailable ({detail or 'lookup time limit reached'})")


def atomic_write(path, data):
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def encoded_json(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def read_config(flags):
    return run_json(["kubectl", *flags, "config", "view", "--minify", "-o", "json"])


def cluster_reference(config):
    clusters = config.get("clusters", [])
    if len(clusters) != 1:
        return None
    arn = clusters[0].get("name", "")
    parts = arn.split(":", 5)
    if len(parts) != 6 or parts[:3] != ["arn", "aws", "eks"] or parts[3] != REGION \
            or parts[4] != ACCOUNT or parts[5] != f"cluster/{CLUSTER}":
        return None
    return arn


def preflight_target(client, args):
    """Respect explicit contexts/config files; never modify another cluster."""
    args = args[:args.index("--")] if "--" in args else args
    if "--help" in args or "-h" in args or not args:
        return False
    if any(arg in ("--server", "-s", "--kube-apiserver")
           or arg.startswith(("--server=", "-s=", "--kube-apiserver=")) for arg in args):
        return False
    valued = {
        "--context", "--kube-context", "--kubeconfig", "--cluster", "--user",
        "--namespace", "-n", "--request-timeout", "--cache-dir", "--as", "--as-group",
        "--certificate-authority", "--client-certificate", "--client-key", "--tls-server-name",
        "--token", "--username", "--password", "--kube-token", "--kube-ca-file",
    }
    config_flags, operation = [], None
    index = 0
    while index < len(args):
        arg = args[index]
        flag, separator, inline = arg.partition("=")
        if flag in valued:
            if separator:
                value = inline
            else:
                index += 1
                if index >= len(args):
                    return False  # Let the real client report its argument error.
                value = args[index]
            translated = "--context" if flag == "--kube-context" else flag
            if translated in ("--context", "--kubeconfig", "--cluster", "--user"):
                config_flags.extend([translated, value])
        elif operation is None and not arg.startswith("-"):
            operation = arg
        index += 1
    if client == "kubectl":
        if operation in ("config", "completion", "options", "help"):
            return False
        if operation == "version" and any(arg in ("--client", "--client=true") for arg in args):
            return False
    else:
        offline = {"completion", "env", "help", "lint", "plugin", "repo", "search", "version",
                   "show", "create", "package", "dependency", "verify", "pull", "push"}
        if operation in offline:
            return False
        validates = any(arg in ("--validate", "--validate=true") for arg in args)
        server_dry_run = "--dry-run=server" in args or any(
            args[i:i + 2] == ["--dry-run", "server"] for i in range(len(args))
        )
        if operation == "template" and not validates and not server_dry_run:
            return False
    return cluster_reference(read_config(config_flags)) is not None


def terraform_logged(args, log_path):
    child_env = os.environ.copy()
    for name in ("TF_CLI_ARGS", "TF_CLI_ARGS_plan", "TF_CLI_ARGS_apply"):
        child_env.pop(name, None)
    child_env["TF_IN_AUTOMATION"] = "1"
    child_env["MEEPS_EKS_ACCESS_REFRESH_ACTIVE"] = "1"
    with log_path.open("wb") as stream:
        os.chmod(log_path, 0o600)
        process = subprocess.Popen(
            ["terraform", f"-chdir={TF_ROOT}", *args],
            stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
            env=child_env, start_new_session=True, umask=0o077,
        )
        try:
            return process.wait()
        except KeyboardInterrupt:
            log("Cancelling Terraform; waiting for state/lock cleanup...")
            process.send_signal(signal.SIGINT)
            while process.poll() is None:
                try:
                    process.wait(timeout=1)
                except (subprocess.TimeoutExpired, KeyboardInterrupt):
                    continue
            raise AccessError(f"Refresh cancelled; inspect {log_path}")


def check_recovery_state(remote):
    recovery = TF_ROOT / "errored.tfstate"
    if recovery.exists():
        try:
            candidate = json.loads(recovery.read_text())
        except (OSError, ValueError) as exc:
            raise AccessError("Review the unreadable errored.tfstate before automatic refresh") from exc
        require(candidate.get("lineage") == remote.get("lineage")
                and (candidate.get("serial", 0) < remote.get("serial", 0) or candidate == remote),
                "Unrecovered errored.tfstate detected; recover state before automatic refresh")


def refresh():
    require(not os.environ.get("MEEPS_EKS_ACCESS_REFRESH_ACTIVE"),
            "Recursive access refresh detected; review provider configuration")
    require(CANONICAL_KUBECONFIG.is_file(), "Working kubeconfig is missing; restore the project configuration")
    expected_arn = cluster_reference(read_config(["--kubeconfig", str(CANONICAL_KUBECONFIG)]))
    require(expected_arn, "The project kubeconfig does not identify the expected EKS cluster")
    ACCESS_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(ACCESS_DIR, 0o700)
    with (ACCESS_DIR / "refresh.lock").open("a+") as lock:
        os.chmod(ACCESS_DIR / "refresh.lock", 0o600)
        deadline = time.monotonic() + 180
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                require(time.monotonic() < deadline, "Another endpoint refresh is still running")
                time.sleep(1)
        ip = public_ip()
        current_cidr = ip + "/32"
        live = aws_cluster()
        require(live.get("arn") == expected_arn, "AWS credentials target a different account/cluster")
        allowed = validate_cidrs(live["resourcesVpcConfig"]["publicAccessCidrs"])
        if current_cidr in allowed:
            return
        require(live.get("status") == "ACTIVE", "Cluster update is in progress; retry when it is ACTIVE")
        vpc = live["resourcesVpcConfig"]
        require(vpc["endpointPublicAccess"] and vpc["endpointPrivateAccess"],
                "Endpoint access mode changed; automatic refresh will not change it")
        require(VARIABLES.is_file(), "The ignored local Terraform variables file is missing")
        original = VARIABLES.read_bytes()
        variables = json.loads(original)
        configured = validate_cidrs(variables.get(CIDR_KEY))
        marker_path = ACCESS_DIR / "managed-cidr.json"
        marker = json.loads(marker_path.read_text()) if marker_path.exists() else {}
        previous = previous_managed_cidr(configured, marker, expected_arn)
        desired = build_target_cidrs(configured, previous, current_cidr)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        run_dir = ACCESS_DIR / f"refresh-{stamp}-{os.getpid()}"
        run_dir.mkdir(mode=0o700)
        atomic_write(run_dir / "local.auto.tfvars.json.before", original)
        remote = run_json(["terraform", f"-chdir={TF_ROOT}", "state", "pull"])
        require(remote.get("outputs", {}).get("eks_cluster", {}).get("value", {}).get("arn") == expected_arn,
                "Terraform state targets a different cluster")
        check_recovery_state(remote)
        atomic_write(run_dir / "remote-before.tfstate", encoded_json(remote))
        variables[CIDR_KEY] = desired
        updated = encoded_json(variables)
        require(VARIABLES.read_bytes() == original,
                "Local variables changed while reading state; retry after reviewing the edits")
        atomic_write(VARIABLES, updated)
        applied = False
        completed = False
        try:
            log(f"Hotspot IP changed to {ip}; preparing the restricted /32 update...")
            plan_path = run_dir / "endpoint.tfplan"
            code = terraform_logged([
                "plan", "-input=false", "-no-color", "-lock=true", "-lock-timeout=60s",
                f"-target={ADDRESS}", f"-out={plan_path}",
            ], run_dir / "terraform-plan.log")
            require(code == 0, f"Endpoint planning failed; inspect {run_dir / 'terraform-plan.log'}")
            plan = run_json(["terraform", f"-chdir={TF_ROOT}", "show", "-json", str(plan_path)])
            changes = validate_endpoint_plan(plan, expected_arn, desired)
            require(VARIABLES.read_bytes() == updated, "Local variables changed during planning; review before retrying")
            require(public_ip() == ip, "Hotspot IP changed during planning; reconnect and retry")
            if changes:
                log("Verified: only the endpoint allowlist changes; applying it now...")
                atomic_write(marker_path, encoded_json({
                    "cluster_arn": expected_arn, "cidr": previous,
                    "pending_cidr": current_cidr,
                }))
                applied = True
                code = terraform_logged([
                    "apply", "-input=false", "-no-color", "-lock=true", "-lock-timeout=60s", str(plan_path),
                ], run_dir / "terraform-apply.log")
                require(code == 0, f"Endpoint apply failed; preserve state and inspect {run_dir / 'terraform-apply.log'}")
            live = aws_cluster()
            require(live.get("arn") == expected_arn
                    and current_cidr in live["resourcesVpcConfig"]["publicAccessCidrs"],
                    "Endpoint update has not been confirmed; retry after checking AWS status")
            atomic_write(marker_path, encoded_json({"cluster_arn": expected_arn, "cidr": current_cidr}))
            completed = True
            log("Access refreshed. Continuing your command.")
        finally:
            if not completed and not applied:
                if VARIABLES.read_bytes() == updated:
                    atomic_write(VARIABLES, original)
                else:
                    log("Concurrent local edits preserved; review local Terraform variables.")
            elif not completed:
                log("Local values and recovery files preserved because an apply was started.")
                log(f"Review {run_dir} before another deployment; no unlock or state push was attempted.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("refresh", help="Ensure the current public IPv4 /32 can access this EKS cluster")
    sub.add_parser("status", help="Show current IP and live endpoint allowlist without changing AWS")
    preflight = sub.add_parser("preflight", help="Internal interactive-client preflight")
    preflight.add_argument("--client", choices=("kubectl", "helm"), required=True)
    preflight.add_argument("client_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.mode == "preflight" and os.environ.get("MEEPS_EKS_AUTO_REFRESH") == "0":
        return
    configure_active_target()
    if args.mode == "preflight":
        client_args = args.client_args[1:] if args.client_args[:1] == ["--"] else args.client_args
        if not preflight_target(args.client, client_args):
            return
    if args.mode == "status":
        live = aws_cluster()
        require(live.get("arn") == f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{CLUSTER}",
                "AWS credentials target a different account/cluster")
        print(json.dumps({"cluster": live["arn"], "current_public_ip": public_ip(),
                          "allowed_cidrs": live["resourcesVpcConfig"]["publicAccessCidrs"],
                          "kubeconfig": str(CANONICAL_KUBECONFIG)}, indent=2))
        return
    try:
        refresh()
    except PublicIPError as exc:
        if args.mode != "preflight":
            raise
        # Discovery is an optional access repair, not a dependency of kubectl.
        # Never substitute a cached IP or relax an endpoint rule on lookup failure.
        log(f"{exc}. Continuing without changing AWS; trying {args.client} directly.")


if __name__ == "__main__":
    def terminate(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    try:
        main()
    except (AccessError, OSError, ValueError, subprocess.SubprocessError) as exc:
        log(str(exc))
        sys.exit(1)
    except KeyboardInterrupt:
        log("Cancelled.")
        sys.exit(130)
