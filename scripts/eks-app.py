#!/usr/bin/env python3
"""Build, deploy, or roll back users-posts-app in the tracked EKS destination."""

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "users-posts-app"
NAMESPACE = "meeps-dev"
CHART = Path("helm/users-posts-chart")
RELEASE = "users-posts-dev"
DEPLOYMENT = "users-posts-api"
SCHEMA_RELEASE = "users-posts-schema"
SCHEMA_JOB = "users-posts-migrate"
SCHEMA_CONFIG_MAP = "users-posts-schema-config"
SERVICE_ACCOUNT = "users-posts-sa"
SECRET_PROVIDER_CLASS = "users-posts-db-secrets"
RESOURCE_NAMES = {
    "deployment": DEPLOYMENT,
    "service": "users-posts-svc",
    "configMap": "users-posts-config",
    "pdb": "users-posts-pdb",
    "ingress": "users-posts-ingress",
    "hpa": "users-posts-hpa",
    "networkPolicy": "users-posts-netpol",
    "migrationJob": SCHEMA_JOB,
    "schemaConfigMap": SCHEMA_CONFIG_MAP,
}
DIGEST_PATTERN = r"sha256:[0-9a-f]{64}"

_spec = importlib.util.spec_from_file_location("eks_app_target", ROOT / "scripts/eks_target.py")
_target_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_target_module)
load_target = _target_module.load_target


class ApplicationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ApplicationError(message)


def image_digest(value):
    if not re.fullmatch(DIGEST_PATTERN, value):
        raise argparse.ArgumentTypeError("Supply a full lowercase sha256 image digest")
    return value


def image_tag(value):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", value):
        raise argparse.ArgumentTypeError("Supply an explicit valid container image tag")
    return value


def revision_number(value):
    if not re.fullmatch(r"[0-9]+", value) or int(value) < 1:
        raise argparse.ArgumentTypeError("Supply an explicit positive Helm revision")
    return int(value)


def command_environment(target):
    environment = os.environ.copy()
    for key in (
        "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
        "AWS_SECURITY_TOKEN", "TF_DATA_DIR", "TF_WORKSPACE", "TF_CLI_ARGS",
        "TF_CLI_ARGS_init", "TF_CLI_ARGS_plan", "TF_CLI_ARGS_apply",
    ):
        environment.pop(key, None)
    environment.update({
        "AWS_PROFILE": target["profile"],
        "AWS_REGION": target["region"],
        "AWS_DEFAULT_REGION": target["region"],
        "AWS_PAGER": "",
        "AWS_CLI_AUTO_PROMPT": "off",
        "KUBECONFIG": str(target["kubeconfig"]),
        "TF_ROOT": str(target["terraform_root"]),
        "MEEPS_EKS_TF_ROOT": str(target["terraform_root"]),
        "MEEPS_EKS_EXPECTED_ACCOUNT": target["account_id"],
        "MEEPS_EKS_REGION": target["region"],
        "MEEPS_EKS_KUBECONFIG": str(target["kubeconfig"]),
        "MEEPS_RDS_CA_FILE": target["ca_file"],
    })
    return environment


class EKSApplication:
    def __init__(self, target, root=ROOT):
        self.target = target
        self.root = Path(root).resolve()
        self.environment = command_environment(target)
        self.registry = f"{target['account_id']}.dkr.ecr.{target['region']}.amazonaws.com"
        self.repository_uri = f"{self.registry}/{REPOSITORY}"
        self.cluster_arn = f"arn:aws:eks:{target['region']}:{target['account_id']}:cluster/{target['cluster_name']}"

    def execute(self, command, label, payload=None, timeout=600):
        try:
            result = subprocess.run(
                [str(item) for item in command], cwd=self.root,
                env=self.environment, input=payload, text=True,
                capture_output=True, check=False, timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ApplicationError(f"{label} could not complete; private command output was not displayed") from exc
        require(result.returncode == 0,
                f"{label} failed; private command output was not displayed")
        return result.stdout

    def aws(self, *arguments):
        output = self.execute([
            "aws", *arguments, "--profile", self.target["profile"],
            "--region", self.target["region"], "--output", "json",
            "--no-cli-pager", "--no-cli-auto-prompt",
            "--cli-connect-timeout", "10", "--cli-read-timeout", "30",
        ], f"AWS {arguments[0]} {arguments[1]}")
        return json.loads(output)

    def kubectl(self, *arguments):
        return ["kubectl", "--kubeconfig", self.target["kubeconfig"],
                "--context", self.target["context"], *arguments]

    def helm(self, *arguments):
        return ["helm", *arguments, "--namespace", NAMESPACE,
                "--kubeconfig", self.target["kubeconfig"],
                "--kube-context", self.target["context"]]

    def verify_account(self):
        caller = self.aws("sts", "get-caller-identity")
        require(caller.get("Account") == self.target["account_id"],
                "AWS credentials do not match the tracked destination account")

    def verify_repository(self):
        response = self.aws("ecr", "describe-repositories", "--repository-names", REPOSITORY)
        repositories = response.get("repositories", [])
        require(len(repositories) == 1, "Expected one destination ECR repository")
        repository = repositories[0]
        require(repository.get("registryId") == self.target["account_id"]
                and repository.get("repositoryUri") == self.repository_uri,
                "ECR repository does not match the tracked destination account and Region")
        require(repository.get("imageTagMutability") == "IMMUTABLE",
                "The destination ECR repository must retain immutable tags")

    def verify_image(self, digest):
        require(re.fullmatch(DIGEST_PATTERN, digest) is not None, "Invalid immutable image digest")
        self.verify_repository()
        response = self.aws("ecr", "describe-images", "--repository-name", REPOSITORY,
                            "--image-ids", f"imageDigest={digest}")
        details = response.get("imageDetails", [])
        require(len(details) == 1 and details[0].get("imageDigest") == digest
                and details[0].get("registryId") == self.target["account_id"]
                and details[0].get("repositoryName") == REPOSITORY,
                "The requested image digest is not verified in the destination repository")

    def verify_target(self):
        self.verify_account()
        cluster = self.aws("eks", "describe-cluster", "--name", self.target["cluster_name"]).get("cluster", {})
        require(cluster.get("arn") == self.cluster_arn and cluster.get("status") == "ACTIVE",
                "The tracked EKS cluster is not active in the destination account and Region")
        state = json.loads(self.execute([
            "terraform", f"-chdir={self.target['terraform_root']}", "state", "pull",
        ], "Reading destination Terraform state"))
        outputs = state.get("outputs", {})
        require(outputs.get("eks_cluster", {}).get("value", {}).get("arn") == self.cluster_arn
                and outputs.get("eks_cluster_endpoint", {}).get("value") == cluster.get("endpoint")
                and bool(cluster.get("endpoint")),
                "Terraform state does not match the destination EKS cluster and endpoint")
        kubeconfig = json.loads(self.execute(self.kubectl(
            "config", "view", "--minify", "--output", "json",
        ), "Reading the destination kubeconfig"))
        clusters = kubeconfig.get("clusters", [])
        contexts = kubeconfig.get("contexts", [])
        require(len(clusters) == 1 and len(contexts) == 1
                and clusters[0].get("name") == self.cluster_arn
                and clusters[0].get("cluster", {}).get("server") == cluster["endpoint"]
                and contexts[0].get("name") == self.target["context"]
                and contexts[0].get("context", {}).get("cluster") == self.cluster_arn,
                "The selected kubeconfig does not match the destination cluster and server")

    def package(self, tag):
        self.verify_account()
        self.verify_repository()
        context = self.root / "application/users-posts-app"
        require((context / "Dockerfile").is_file(), "The nested application Docker build context is missing")
        reference = f"{self.repository_uri}:{tag}"
        print(f"Building {REPOSITORY}:{tag} for linux/amd64...", flush=True)
        self.execute(["docker", "build", "--platform", "linux/amd64", "--pull",
                      "--tag", reference, str(context)], "Building the application image", timeout=1800)
        architecture = self.execute(["docker", "image", "inspect", reference,
                                     "--format", "{{.Os}}/{{.Architecture}}"], "Checking image architecture").strip()
        require(architecture == "linux/amd64", "Refusing to publish an image with another architecture")
        # Recheck immediately before authentication and the first remote write.
        self.verify_account()
        password = self.execute([
            "aws", "ecr", "get-login-password", "--profile", self.target["profile"],
            "--region", self.target["region"], "--no-cli-pager", "--no-cli-auto-prompt",
        ], "Authenticating to destination ECR")
        require(bool(password.strip()), "ECR returned no registry password")
        self.execute(["docker", "login", "--username", "AWS", "--password-stdin", self.registry],
                     "Logging in to destination ECR", payload=password)
        print("Publishing to the verified destination repository...", flush=True)
        self.execute(["docker", "push", reference], "Publishing the application image", timeout=1800)
        response = self.aws("ecr", "describe-images", "--repository-name", REPOSITORY,
                            "--image-ids", f"imageTag={tag}")
        details = response.get("imageDetails", [])
        require(len(details) == 1, "ECR did not return one published image")
        digest = details[0].get("imageDigest", "")
        self.verify_image(digest)
        local_digests = json.loads(self.execute([
            "docker", "image", "inspect", reference, "--format", "{{json .RepoDigests}}",
        ], "Comparing local and destination image digests"))
        require(f"{self.repository_uri}@{digest}" in (local_digests or []),
                "The local pushed image digest differs from destination ECR")
        print(f"VERIFIED_IMAGE={self.repository_uri}@{digest}", flush=True)
        return digest

    def values_arguments(self, digest):
        overrides = (self.target["kubeconfig"].parent / "manifests/helm-values.json").resolve()
        require(overrides.is_relative_to(self.root) and overrides.is_file(),
                "The private destination Helm overrides are missing or outside the repository")
        values = json.loads(overrides.read_text())
        require(isinstance(values, dict)
                and values.get("secrets", {}).get("region", self.target["region"]) == self.target["region"],
                "The private Helm overrides select a different secret Region")
        arguments = [
            "-f", self.root / CHART / "values-dev.yaml", "-f", overrides,
            "--set-string", f"image.repository={self.repository_uri}",
            "--set-string", f"image.digest={digest}",
            "--set-string", f"secrets.region={self.target['region']}",
            "--set", "namespace.create=false", "--set", "serviceAccount.create=false",
            "--set", "secrets.create=false",
            "--set-string", f"serviceAccount.name={SERVICE_ACCOUNT}",
            "--set-string", f"secrets.providerClassName={SECRET_PROVIDER_CLASS}",
        ]
        for key, value in RESOURCE_NAMES.items():
            arguments.extend(["--set-string", f"names.{key}={value}"])
        return arguments

    def manifest_objects(self, manifest):
        # Let kubectl decode Kubernetes YAML; no additional Python YAML runtime
        # dependency is required. This command performs no resource writes.
        output = self.execute(self.kubectl(
            "create", "--dry-run=client", "--validate=false", "--namespace", NAMESPACE,
            "-f", "-", "--output", "json",
        ), "Checking the migration manifest", payload=manifest)
        # kubectl can print either a List or adjacent JSON objects for multiple
        # input documents. Decode both forms without printing their contents.
        objects = []
        decoder = json.JSONDecoder()
        remaining = output.strip()
        while remaining:
            converted, end = decoder.raw_decode(remaining)
            objects.extend(converted.get("items", []) if converted.get("kind") == "List" else [converted])
            remaining = remaining[end:].strip()
        return objects

    def validate_schema_manifest(self, manifest, digest=None):
        objects = self.manifest_objects(manifest)
        require(sorted(item.get("kind", "") for item in objects) == ["ConfigMap", "Job"],
                "The schema release must contain only one ConfigMap and one Job")
        for item in objects:
            metadata = item.get("metadata", {})
            expected_name = SCHEMA_CONFIG_MAP if item["kind"] == "ConfigMap" else SCHEMA_JOB
            require(metadata.get("name") == expected_name
                    and metadata.get("namespace") == NAMESPACE
                    and metadata.get("labels", {}).get("app.kubernetes.io/instance") == SCHEMA_RELEASE,
                    "The schema release contains resources outside its dedicated names and namespace")
            if item["kind"] == "ConfigMap":
                require(item.get("data") == {"DATABASE_SECRET_FILE": "/mnt/secrets-store/database.json"},
                        "The schema ConfigMap has unexpected data")
            else:
                pod = item.get("spec", {}).get("template", {}).get("spec", {})
                containers = pod.get("containers", [])
                require(pod.get("serviceAccountName") == SERVICE_ACCOUNT and len(containers) == 1,
                        "The schema Job has an unexpected workload identity or container count")
                require(containers[0].get("envFrom") == [{"configMapRef": {"name": SCHEMA_CONFIG_MAP}}],
                        "The schema Job must use its separate configuration")
                secret_volumes = [volume for volume in pod.get("volumes", [])
                                  if volume.get("name") == "application-secrets"]
                require(len(secret_volumes) == 1
                        and secret_volumes[0].get("csi", {}).get("volumeAttributes", {}).get("secretProviderClass") == SECRET_PROVIDER_CLASS,
                        "The schema Job references an unexpected SecretProviderClass")
                image = containers[0].get("image", "")
                require(image.startswith(self.repository_uri + "@")
                        and re.fullmatch(DIGEST_PATTERN, image.rsplit("@", 1)[-1]) is not None
                        and (digest is None or image == f"{self.repository_uri}@{digest}"),
                        "The schema Job must use a verified destination image digest")

    def schema_release_exists(self):
        releases = json.loads(self.execute(self.helm(
            "list", "--deployed", "--failed", "--pending", "--superseded",
            "--uninstalled", "--uninstalling", "--filter", f"^{SCHEMA_RELEASE}$", "--output", "json",
        ), "Inspecting the transient schema release"))
        require(all(item.get("name") == SCHEMA_RELEASE for item in releases),
                "Unexpected Helm release in the schema release query")
        require(not any(item.get("status", "").startswith("pending-") for item in releases),
                "Another schema operation is pending; wait for it before deploying again")
        return bool(releases)

    def remove_schema_release(self):
        require(SCHEMA_RELEASE != RELEASE, "The schema release must be separate from the application release")
        manifest = self.execute(self.helm("get", "manifest", SCHEMA_RELEASE),
                                "Inspecting the previous schema release resources")
        self.validate_schema_manifest(manifest)
        self.execute(self.helm("uninstall", SCHEMA_RELEASE, "--no-hooks", "--wait", "--timeout", "5m"),
                     "Removing only the transient schema release", timeout=360)

    def deploy(self, digest):
        self.verify_target()
        self.verify_image(digest)
        chart = self.root / CHART
        values = self.values_arguments(digest)
        schema_values = [*values, "--set", "deployment.enabled=false", "--set", "migration.enabled=true",
                         "--set", "ingress.enabled=false", "--set", "autoscaling.enabled=false",
                         "--set", "networkPolicy.enabled=false", "--set", "pdb.enabled=false"]
        rendered = self.execute(self.helm("template", SCHEMA_RELEASE, chart,
                                         "--kube-version", "1.36.0", *schema_values),
                                "Rendering the isolated schema migration")
        self.validate_schema_manifest(rendered, digest)
        if self.schema_release_exists():
            self.remove_schema_release()
        print("Running schema migration in its separate Helm release...", flush=True)
        self.execute(self.helm("upgrade", "--install", SCHEMA_RELEASE, chart, *schema_values,
                               "--wait", "--wait-for-jobs", "--timeout", "5m", "--history-max", "2"),
                     "Running the schema migration; application upgrade was not started", timeout=360)
        print("Schema migration passed. Upgrading the application...", flush=True)
        self.execute(self.helm("upgrade", "--install", RELEASE, chart, *values,
                               "--set", "deployment.enabled=true", "--set", "migration.enabled=false",
                               "--wait", "--timeout", "5m"), "Upgrading the application", timeout=360)
        self.wait_ready()
        self.remove_schema_release()
        print("APPLICATION_DEPLOYMENT_VERIFIED", flush=True)

    def wait_ready(self):
        self.execute(self.kubectl("rollout", "status", f"deployment/{DEPLOYMENT}",
                                  "--namespace", NAMESPACE, "--timeout=300s"),
                     "Verifying application readiness", timeout=360)

    def rollback(self, revision):
        require(isinstance(revision, int) and revision > 0, "A positive Helm revision is required")
        self.verify_target()
        history = json.loads(self.execute(self.helm("history", RELEASE, "--max", "256", "--output", "json"),
                                          "Reading application release history"))
        matches = [item for item in history if str(item.get("revision")) == str(revision)]
        require(len(matches) == 1 and matches[0].get("status") in {"deployed", "superseded"},
                "Select an existing successful application Helm revision")
        values = json.loads(self.execute(self.helm("get", "values", RELEASE,
                                                   "--revision", str(revision), "--all", "--output", "json"),
                                         "Checking the requested rollback image"))
        image = values.get("image", {})
        require(image.get("repository") == self.repository_uri
                and values.get("deployment", {}).get("enabled") is True
                and values.get("migration", {}).get("enabled") is False
                and all(values.get("names", {}).get(key) == name for key, name in RESOURCE_NAMES.items())
                and values.get("serviceAccount", {}).get("name") == SERVICE_ACCOUNT
                and values.get("secrets", {}).get("providerClassName") == SECRET_PROVIDER_CLASS,
                "The requested revision is not a destination application deployment")
        self.verify_image(image.get("digest", ""))
        print(f"Rolling back the application to Helm revision {revision}...", flush=True)
        self.execute(self.helm("rollback", RELEASE, str(revision), "--no-hooks", "--wait", "--timeout", "5m"),
                     "Rolling back the application", timeout=360)
        self.wait_ready()
        print("APPLICATION_ROLLBACK_VERIFIED; database schema was not downgraded", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    package = commands.add_parser("package", help="Build and publish a verified linux/amd64 image to destination ECR")
    package.add_argument("--tag", required=True, type=image_tag)
    deploy = commands.add_parser("deploy", help="Run a separate schema migration, then upgrade the destination application")
    deploy.add_argument("--image-digest", required=True, type=image_digest)
    rollback = commands.add_parser("rollback", help="Restore a successful application Helm revision without database downgrade")
    rollback.add_argument("--revision", required=True, type=revision_number)
    args = parser.parse_args(argv)
    try:
        application = EKSApplication(load_target(ROOT, require_files=True))
        if args.command == "package":
            application.package(args.tag)
        elif args.command == "deploy":
            application.deploy(args.image_digest)
        else:
            application.rollback(args.revision)
    except (ApplicationError, ValueError, KeyError, OSError) as exc:
        print(f"EKS application command failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
