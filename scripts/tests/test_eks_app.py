"""Offline tests for the destination image and Helm operational commands."""

import argparse
import copy
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("eks_app_under_test", ROOT / "scripts/eks-app.py")
APP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(APP)
DIGEST = "sha256:" + "a" * 64


class ApplicationCommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        context = self.root / "application/users-posts-app"
        context.mkdir(parents=True)
        (context / "Dockerfile").write_text("FROM python:3.12\n")
        chart = self.root / "helm/users-posts-chart"
        chart.mkdir(parents=True)
        (chart / "values-dev.yaml").write_text("{}")
        self.destination = self.root / ".migration/destination"
        manifests = self.destination / "manifests"
        manifests.mkdir(parents=True)
        (manifests / "helm-values.json").write_text(json.dumps({"secrets": {"region": "eu-north-1"}}))
        self.target = {
            "account_id": "753833838884", "region": "eu-north-1",
            "profile": "meeps-753833838884", "cluster_name": "meeps-eks-helm-dev-eks",
            "context": "users-posts-app-stockholm", "terraform_root": self.destination / "terraform",
            "kubeconfig": self.destination / "kubeconfig", "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }
        self.application = APP.EKSApplication(self.target, root=self.root)

    def schema_objects(self):
        return [
            {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {
                "name": "users-posts-schema-config", "namespace": "meeps-dev",
                "labels": {"app.kubernetes.io/instance": APP.SCHEMA_RELEASE},
            }, "data": {"DATABASE_SECRET_FILE": "/mnt/secrets-store/database.json"}},
            {"apiVersion": "batch/v1", "kind": "Job", "metadata": {
                "name": "users-posts-migrate", "namespace": "meeps-dev",
                "labels": {"app.kubernetes.io/instance": APP.SCHEMA_RELEASE},
            }, "spec": {"template": {"spec": {
                "serviceAccountName": "users-posts-sa", "containers": [
                    {"name": "alembic", "image": f"{self.application.repository_uri}@{DIGEST}",
                     "envFrom": [{"configMapRef": {"name": APP.SCHEMA_CONFIG_MAP}}]},
                ],
                "volumes": [{"name": "application-secrets", "csi": {"volumeAttributes": {
                    "secretProviderClass": APP.SECRET_PROVIDER_CLASS,
                }}}],
            }}}},
        ]

    def target_reads(self):
        cluster = {"arn": self.application.cluster_arn, "status": "ACTIVE", "endpoint": "https://destination.example"}
        state = {"outputs": {
            "eks_cluster": {"value": {"arn": cluster["arn"]}},
            "eks_cluster_endpoint": {"value": cluster["endpoint"]},
        }}
        kubeconfig = {
            "clusters": [{"name": cluster["arn"], "cluster": {"server": cluster["endpoint"]}}],
            "contexts": [{"name": self.target["context"], "context": {"cluster": cluster["arn"]}}],
        }
        return cluster, state, kubeconfig

    def test_wrong_account_fails_before_cluster_state_or_mutation(self):
        with patch.object(self.application, "aws", return_value={"Account": "256748318717"}) as aws, \
                patch.object(self.application, "execute") as execute, self.assertRaises(APP.ApplicationError):
            self.application.verify_target()
        self.assertEqual(aws.call_count, 1)
        execute.assert_not_called()

    def test_matching_cluster_state_and_kubeconfig_are_required(self):
        cluster, state, kubeconfig = self.target_reads()
        for mismatch in [None, "state", "kubeconfig", "cluster"]:
            with self.subTest(mismatch=mismatch):
                current_cluster, current_state, current_kubeconfig = copy.deepcopy((cluster, state, kubeconfig))
                if mismatch == "state":
                    current_state["outputs"]["eks_cluster"]["value"]["arn"] = "old-cluster"
                elif mismatch == "kubeconfig":
                    current_kubeconfig["clusters"][0]["cluster"]["server"] = "https://old.example"
                elif mismatch == "cluster":
                    current_cluster["arn"] = current_cluster["arn"].replace("eu-north-1", "eu-west-2")
                with patch.object(self.application, "aws", side_effect=[
                    {"Account": self.target["account_id"]}, {"cluster": current_cluster},
                ]), patch.object(self.application, "execute", side_effect=[
                    json.dumps(current_state), json.dumps(current_kubeconfig),
                ]):
                    if mismatch:
                        with self.assertRaises(APP.ApplicationError):
                            self.application.verify_target()
                    else:
                        self.application.verify_target()

    def test_repository_must_match_account_region_and_immutable_tags(self):
        repository = {
            "registryId": self.target["account_id"], "repositoryUri": self.application.repository_uri,
            "imageTagMutability": "IMMUTABLE",
        }
        for key, value in [("registryId", "256748318717"), ("repositoryUri", "old/repo"), ("imageTagMutability", "MUTABLE")]:
            with self.subTest(key=key), patch.object(self.application, "aws", return_value={
                "repositories": [{**repository, key: value}],
            }), self.assertRaises(APP.ApplicationError):
                self.application.verify_repository()

    def test_missing_digest_blocks_deployment_before_helm_mutation(self):
        with patch.object(self.application, "verify_target"), \
                patch.object(self.application, "verify_image", side_effect=APP.ApplicationError("missing image")), \
                patch.object(self.application, "execute") as execute, self.assertRaises(APP.ApplicationError):
            self.application.deploy(DIGEST)
        execute.assert_not_called()

    def test_schema_manifest_accepts_only_its_configmap_and_job(self):
        with patch.object(self.application, "manifest_objects", return_value=self.schema_objects()):
            self.application.validate_schema_manifest("rendered", DIGEST)
        for objects in [
            [*self.schema_objects(), {"kind": "Deployment"}],
            [{"kind": "Secret"}, self.schema_objects()[1]],
        ]:
            with self.subTest(objects=objects), patch.object(self.application, "manifest_objects", return_value=objects), \
                    self.assertRaises(APP.ApplicationError):
                self.application.validate_schema_manifest("rendered", DIGEST)

    def test_schema_cannot_own_application_names_or_another_image(self):
        for mutation in ["name", "namespace", "image", "release", "configMap", "secretProviderClass"]:
            objects = self.schema_objects()
            if mutation == "name":
                objects[0]["metadata"]["name"] = "users-posts-config"
            elif mutation == "namespace":
                objects[1]["metadata"]["namespace"] = "kube-system"
            elif mutation == "image":
                objects[1]["spec"]["template"]["spec"]["containers"][0]["image"] = "old-account/app:tag"
            elif mutation == "release":
                objects[0]["metadata"]["labels"]["app.kubernetes.io/instance"] = APP.RELEASE
            elif mutation == "configMap":
                objects[1]["spec"]["template"]["spec"]["containers"][0]["envFrom"][0]["configMapRef"]["name"] = APP.RESOURCE_NAMES["configMap"]
            else:
                objects[1]["spec"]["template"]["spec"]["volumes"][0]["csi"]["volumeAttributes"]["secretProviderClass"] = "old-db-secrets"
            with self.subTest(mutation=mutation), patch.object(self.application, "manifest_objects", return_value=objects), \
                    self.assertRaises(APP.ApplicationError):
                self.application.validate_schema_manifest("rendered", DIGEST)

    def test_manifest_decoder_handles_kubectl_list_and_json_stream(self):
        objects = self.schema_objects()
        for output in [json.dumps({"kind": "List", "items": objects}), "\n".join(map(json.dumps, objects))]:
            with self.subTest(output=output), patch.object(self.application, "execute", return_value=output) as execute:
                self.assertEqual(self.application.manifest_objects("rendered"), objects)
                command = execute.call_args.args[0]
                self.assertIn("--dry-run=client", command)

    def test_unsafe_existing_schema_release_is_never_uninstalled(self):
        with patch.object(self.application, "execute", return_value="old manifest") as execute, \
                patch.object(self.application, "manifest_objects", return_value=[{"kind": "Deployment"}]), \
                self.assertRaises(APP.ApplicationError):
            self.application.remove_schema_release()
        self.assertEqual(execute.call_count, 1)
        self.assertNotIn("uninstall", execute.call_args.args[0])

    def test_pending_schema_operation_is_not_interrupted(self):
        releases = [{"name": APP.SCHEMA_RELEASE, "status": "pending-install"}]
        with patch.object(self.application, "execute", return_value=json.dumps(releases)), self.assertRaises(APP.ApplicationError):
            self.application.schema_release_exists()

    def test_schema_listing_uses_compatible_explicit_status_flags(self):
        with patch.object(self.application, "execute", return_value="[]") as execute:
            self.assertFalse(self.application.schema_release_exists())
        command = execute.call_args.args[0]
        self.assertEqual(command[:2], ["helm", "list"])
        self.assertNotIn("--all", command)
        for flag in ["--deployed", "--failed", "--pending", "--superseded", "--uninstalled", "--uninstalling"]:
            self.assertIn(flag, command)

    def run_deployment(self, fail_schema=False):
        commands = []

        def execute(command, _label, **_kwargs):
            commands.append(command)
            if "upgrade" in command and APP.SCHEMA_RELEASE in command and fail_schema:
                raise APP.ApplicationError("migration failed")
            return "rendered"

        with ExitStack() as stack:
            stack.enter_context(patch.object(self.application, "verify_target"))
            stack.enter_context(patch.object(self.application, "verify_image"))
            stack.enter_context(patch.object(self.application, "execute", side_effect=execute))
            stack.enter_context(patch.object(self.application, "validate_schema_manifest"))
            stack.enter_context(patch.object(self.application, "schema_release_exists", return_value=False))
            cleanup = stack.enter_context(patch.object(self.application, "remove_schema_release"))
            with redirect_stdout(io.StringIO()):
                if fail_schema:
                    with self.assertRaises(APP.ApplicationError):
                        self.application.deploy(DIGEST)
                else:
                    self.application.deploy(DIGEST)
        return commands, cleanup

    def test_failed_migration_blocks_application_upgrade(self):
        commands, cleanup = self.run_deployment(fail_schema=True)
        upgrades = [command for command in commands if "upgrade" in command]
        self.assertEqual(len(upgrades), 1)
        self.assertIn(APP.SCHEMA_RELEASE, upgrades[0])
        cleanup.assert_not_called()

    def test_successful_migration_keeps_application_enabled_and_cleans_schema_only(self):
        commands, cleanup = self.run_deployment()
        upgrades = [command for command in commands if "upgrade" in command]
        self.assertEqual(len(upgrades), 2)
        self.assertIn(APP.SCHEMA_RELEASE, upgrades[0])
        self.assertIn("deployment.enabled=false", upgrades[0])
        self.assertIn(APP.RELEASE, upgrades[1])
        self.assertIn("deployment.enabled=true", upgrades[1])
        self.assertNotIn("deployment.enabled=false", upgrades[1])
        self.assertIn("migration.enabled=false", upgrades[1])
        self.assertTrue(any("rollout" in command for command in commands))
        self.assertTrue(any(f"deployment/{APP.DEPLOYMENT}" in command for command in commands))
        self.assertNotEqual(APP.RELEASE, APP.DEPLOYMENT)
        cleanup.assert_called_once()

    def test_values_pin_the_chart_identity_and_distinct_application_schema_names(self):
        arguments = self.application.values_arguments(DIGEST)
        self.assertIn(self.root / "helm/users-posts-chart/values-dev.yaml", arguments)
        self.assertIn("names.deployment=users-posts-api", arguments)
        self.assertIn("names.configMap=users-posts-config", arguments)
        self.assertIn("names.schemaConfigMap=users-posts-schema-config", arguments)
        self.assertIn("names.migrationJob=users-posts-migrate", arguments)
        self.assertIn("serviceAccount.name=users-posts-sa", arguments)
        self.assertIn("secrets.providerClassName=users-posts-db-secrets", arguments)

    def test_rollback_requires_successful_existing_revision(self):
        for history in [[], [{"revision": 2, "status": "failed"}], [{"revision": 3, "status": "superseded"}]]:
            with self.subTest(history=history), patch.object(self.application, "verify_target"), \
                    patch.object(self.application, "execute", return_value=json.dumps(history)) as execute:
                with self.assertRaises(APP.ApplicationError):
                    self.application.rollback(2)
                self.assertEqual(execute.call_count, 1)

    def test_rollback_uses_verified_revision_without_database_downgrade(self):
        commands = []
        values = {
            "image": {"repository": self.application.repository_uri, "digest": DIGEST},
            "deployment": {"enabled": True}, "migration": {"enabled": False},
            "names": APP.RESOURCE_NAMES.copy(),
            "serviceAccount": {"name": APP.SERVICE_ACCOUNT},
            "secrets": {"providerClassName": APP.SECRET_PROVIDER_CLASS},
        }

        def execute(command, _label, **_kwargs):
            commands.append(command)
            if "history" in command:
                return json.dumps([{"revision": 2, "status": "superseded"}])
            if "values" in command:
                return json.dumps(values)
            return ""

        with patch.object(self.application, "verify_target"), \
                patch.object(self.application, "verify_image") as image, \
                patch.object(self.application, "execute", side_effect=execute), redirect_stdout(io.StringIO()):
            self.application.rollback(2)
        image.assert_called_once_with(DIGEST)
        rollback = next(command for command in commands if "rollback" in command)
        self.assertEqual(rollback[:4], ["helm", "rollback", APP.RELEASE, "2"])
        self.assertIn("--no-hooks", rollback)
        self.assertFalse(any("alembic" in str(command) or "downgrade" in str(command) for command in commands))

    def test_rollback_rejects_retired_component_names_before_mutation(self):
        values = {
            "image": {"repository": self.application.repository_uri, "digest": DIGEST},
            "deployment": {"enabled": True}, "migration": {"enabled": False},
            "names": {**APP.RESOURCE_NAMES, "deployment": "meeps-api"},
            "serviceAccount": {"name": APP.SERVICE_ACCOUNT},
            "secrets": {"providerClassName": APP.SECRET_PROVIDER_CLASS},
        }
        with patch.object(self.application, "verify_target"), \
                patch.object(self.application, "verify_image") as image, \
                patch.object(self.application, "execute", side_effect=[
                    json.dumps([{"revision": 2, "status": "superseded"}]), json.dumps(values),
                ]) as execute, self.assertRaises(APP.ApplicationError):
            self.application.rollback(2)
        image.assert_not_called()
        self.assertEqual(execute.call_count, 2)

    def test_package_wrong_account_never_builds_or_publishes(self):
        with patch.object(self.application, "aws", return_value={"Account": "256748318717"}), \
                patch.object(self.application, "execute") as execute, self.assertRaises(APP.ApplicationError):
            self.application.package("reviewed-tag")
        execute.assert_not_called()

    def test_package_builds_only_nested_amd64_context_and_verifies_published_digest(self):
        commands = []

        def execute(command, _label, **kwargs):
            commands.append((command, kwargs))
            if "{{.Os}}/{{.Architecture}}" in command:
                return "linux/amd64\n"
            if "get-login-password" in command:
                return "private-test-token\n"
            if "{{json .RepoDigests}}" in command:
                return json.dumps([f"{self.application.repository_uri}@{DIGEST}"])
            return ""

        with patch.object(self.application, "verify_account") as account, \
                patch.object(self.application, "verify_repository"), \
                patch.object(self.application, "verify_image") as image, \
                patch.object(self.application, "aws", return_value={"imageDetails": [{"imageDigest": DIGEST}]}), \
                patch.object(self.application, "execute", side_effect=execute), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.application.package("release-123"), DIGEST)
        build = next(command for command, _ in commands if "build" in command)
        self.assertEqual(build[-1], str(self.root / "application/users-posts-app"))
        self.assertEqual(build[build.index("--platform") + 1], "linux/amd64")
        login, login_options = next(item for item in commands if "login" in item[0])
        self.assertIn("--password-stdin", login)
        self.assertNotIn("private-test-token", " ".join(login))
        self.assertEqual(login_options["payload"], "private-test-token\n")
        self.assertEqual(account.call_count, 2)
        image.assert_called_once_with(DIGEST)
        self.assertIn(f"VERIFIED_IMAGE={self.application.repository_uri}@{DIGEST}", output.getvalue())

    def test_wrong_architecture_stops_before_registry_login_or_push(self):
        with patch.object(self.application, "verify_account"), \
                patch.object(self.application, "verify_repository"), \
                patch.object(self.application, "execute", side_effect=["", "linux/arm64"]) as execute, \
                redirect_stdout(io.StringIO()), self.assertRaises(APP.ApplicationError):
            self.application.package("reviewed-tag")
        self.assertEqual(execute.call_count, 2)
        self.assertFalse(any("login" in call.args[0] or "push" in call.args[0] for call in execute.call_args_list))

    def test_private_subprocess_output_is_not_exposed_on_failure(self):
        failure = subprocess.CompletedProcess([], 1, "SECRET_VALUE", "PRIVATE_STATE")
        with patch.object(APP.subprocess, "run", return_value=failure), self.assertRaises(APP.ApplicationError) as error:
            self.application.execute(["terraform", "state", "pull"], "Reading destination state")
        self.assertNotIn("SECRET_VALUE", str(error.exception))
        self.assertNotIn("PRIVATE_STATE", str(error.exception))

    def test_environment_clears_stale_credentials_and_selects_destination(self):
        with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "old", "TF_DATA_DIR": "old"}):
            environment = APP.command_environment(self.target)
        self.assertNotIn("AWS_ACCESS_KEY_ID", environment)
        self.assertNotIn("TF_DATA_DIR", environment)
        self.assertEqual(environment["AWS_PROFILE"], self.target["profile"])
        self.assertEqual(environment["MEEPS_EKS_EXPECTED_ACCOUNT"], self.target["account_id"])


class OfflineEntrypointTests(unittest.TestCase):
    def test_installed_helm_supports_explicit_release_status_flags(self):
        shim = (ROOT / "scripts/bin").resolve()
        search_path = os.pathsep.join(
            entry for entry in os.environ.get("PATH", os.defpath).split(os.pathsep)
            if Path(entry or os.curdir).resolve() != shim
        )
        helm = shutil.which("helm", path=search_path)
        if helm is None:
            self.skipTest("Helm is not installed outside the project shims")
        flags = ["--deployed", "--failed", "--pending", "--superseded", "--uninstalled", "--uninstalling"]
        result = subprocess.run([helm, "list", *flags, "--help"], text=True,
                                capture_output=True, check=False, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in flags:
            self.assertIn(flag, result.stdout)

    def test_invalid_digest_tag_and_revision_are_rejected(self):
        for parser, values in [
            (APP.image_digest, ["latest", "sha256:abc", "sha256:" + "A" * 64]),
            (APP.image_tag, ["", "bad/tag", "--option"]),
            (APP.revision_number, ["0", "-1", "latest", "1.5"]),
        ]:
            for value in values:
                with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                    parser(value)

    def test_help_needs_no_target_files_or_cloud_access(self):
        for command in ["package", "deploy", "rollback"]:
            with self.subTest(command=command), patch.object(APP, "load_target") as target, \
                    redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as result:
                APP.main([command, "--help"])
            self.assertEqual(result.exception.code, 0)
            target.assert_not_called()

    def test_nested_shell_wrappers_resolve_project_and_show_help_offline(self):
        for name in ["package", "deploy", "rollback"]:
            path = ROOT / "application/users-posts-app/scripts" / f"{name}.sh"
            with self.subTest(name=name):
                result = subprocess.run(["bash", str(path), "--help"], text=True, capture_output=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"eks-app.py {name}", result.stdout)

    def test_legacy_entrypoints_refuse_without_opt_in_before_actions(self):
        environment = os.environ.copy()
        environment.pop("MEEPS_ALLOW_LEGACY_EC2", None)
        for name in ["package", "deploy", "rollback"]:
            path = ROOT / "application/users-posts-app/scripts/legacy-ec2" / f"{name}.sh"
            with self.subTest(name=name):
                result = subprocess.run(["bash", str(path)], env=environment, text=True, capture_output=True, check=False)
                self.assertEqual(result.returncode, 2)
                self.assertIn("disabled", result.stderr)


if __name__ == "__main__":
    unittest.main()
