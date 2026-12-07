"""Offline checks for explicit, isolated EKS account configuration."""

from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "eks-access.py"
SPEC = importlib.util.spec_from_file_location("eks_access_environment_under_test", SCRIPT)
ACCESS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ACCESS)

ACCOUNT = "753833838884"
REGION = "eu-north-1"
GLOBALS = ("TF_ROOT", "VARIABLES", "CANONICAL_KUBECONFIG", "ACCESS_DIR", "REGION", "ACCOUNT")


class EnvironmentConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.original = {name: getattr(ACCESS, name) for name in GLOBALS}
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.source = self.root / "infrastructure/terraform/environments/dev"
        self.destination = self.root / ".migration/destination/infrastructure/terraform/environments/dev"
        self.source.mkdir(parents=True)
        self.destination.mkdir(parents=True)
        self.kubeconfig = self.root / ".migration/destination/kubeconfig"
        self.kubeconfig.write_text("{}")
        self.variables = self.destination / "local.auto.tfvars.json"
        self.write_variables()
        self.environment = {
            "MEEPS_EKS_TF_ROOT": str(self.destination),
            "MEEPS_EKS_EXPECTED_ACCOUNT": ACCOUNT,
            "MEEPS_EKS_REGION": REGION,
            "MEEPS_EKS_KUBECONFIG": str(self.kubeconfig),
        }
        self.root_patch = patch.object(ACCESS, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def tearDown(self):
        for name, value in self.original.items():
            setattr(ACCESS, name, value)

    def write_variables(self, account=ACCOUNT, region=REGION, path=None):
        (path or self.variables).write_text(json.dumps({
            "expected_aws_account_id": account, "aws_region": region,
        }))

    def expect_rejection(self, environment):
        before = {name: getattr(ACCESS, name) for name in GLOBALS}
        with self.assertRaises(ACCESS.AccessError):
            ACCESS.configure_from_environment(environment)
        self.assertEqual(before, {name: getattr(ACCESS, name) for name in GLOBALS})

    def test_no_explicit_override_preserves_tracked_import_defaults(self):
        ACCESS.configure_from_environment({})
        self.assertEqual(ACCESS.ACCOUNT, ACCOUNT)
        self.assertEqual(ACCESS.REGION, REGION)
        self.assertEqual(self.original, {name: getattr(ACCESS, name) for name in GLOBALS})

    def test_valid_destination_sets_all_related_paths_and_identity(self):
        ACCESS.configure_from_environment(self.environment)
        self.assertEqual(ACCESS.TF_ROOT, self.destination)
        self.assertEqual(ACCESS.VARIABLES, self.variables)
        self.assertEqual(ACCESS.CANONICAL_KUBECONFIG, self.kubeconfig)
        self.assertEqual(ACCESS.ACCESS_DIR, self.destination / ".terraform/eks-access")
        self.assertEqual(ACCESS.ACCOUNT, ACCOUNT)
        self.assertEqual(ACCESS.REGION, REGION)

    def write_tracked_target(self):
        path = self.root / "scripts/eks-target.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({
            "account_id": ACCOUNT, "region": REGION, "profile": "meeps-753833838884",
            "cluster_name": ACCESS.CLUSTER, "context": "users-posts-app-stockholm",
            "terraform_root": str(self.destination.relative_to(self.root)),
            "kubeconfig": str(self.kubeconfig.relative_to(self.root)),
            "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }))

    def test_cli_default_selects_tracked_destination_and_clears_retired_credentials(self):
        self.write_tracked_target()
        environment = {"AWS_PROFILE": "retired", "AWS_REGION": "eu-west-2",
                       "AWS_SECRET_ACCESS_KEY": "test-only", "TF_DATA_DIR": "retired"}
        ACCESS.configure_active_target(environment)
        self.assertEqual(ACCESS.ACCOUNT, ACCOUNT)
        self.assertEqual(ACCESS.TF_ROOT, self.destination)
        self.assertEqual(environment["AWS_PROFILE"], "meeps-753833838884")
        self.assertEqual(environment["AWS_REGION"], REGION)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", environment)
        self.assertNotIn("TF_DATA_DIR", environment)

    def test_missing_tracked_target_never_falls_back_to_retired_account(self):
        with self.assertRaises(ACCESS.AccessError):
            ACCESS.configure_active_target({})
        self.assertEqual(self.original, {name: getattr(ACCESS, name) for name in GLOBALS})

    def test_partial_or_empty_configuration_is_rejected_atomically(self):
        for key in self.environment:
            for value in (None, ""):
                with self.subTest(key=key, value=value):
                    environment = self.environment.copy()
                    if value is None:
                        environment.pop(key)
                    else:
                        environment[key] = value
                    self.expect_rejection(environment)

    def test_invalid_account_and_region_are_rejected(self):
        for key, value in [
            ("MEEPS_EKS_EXPECTED_ACCOUNT", "123"),
            ("MEEPS_EKS_EXPECTED_ACCOUNT", "75383383888x"),
            ("MEEPS_EKS_REGION", "Stockholm"),
            ("MEEPS_EKS_REGION", "eu-north-1 --profile source"),
        ]:
            with self.subTest(key=key, value=value):
                self.expect_rejection({**self.environment, key: value})

    def test_destination_variables_must_match_account_and_region(self):
        for account, region in [("256748318717", REGION), (ACCOUNT, "eu-west-2")]:
            with self.subTest(account=account, region=region):
                self.write_variables(account=account, region=region)
                self.expect_rejection(self.environment)

    def test_new_account_cannot_select_original_source_root(self):
        self.write_variables(path=self.source / "local.auto.tfvars.json")
        self.expect_rejection({**self.environment, "MEEPS_EKS_TF_ROOT": str(self.source)})

    def test_paths_must_be_absolute_existing_and_correct_types(self):
        for key, value in [
            ("MEEPS_EKS_TF_ROOT", ".migration/destination"),
            ("MEEPS_EKS_KUBECONFIG", "kubeconfig"),
            ("MEEPS_EKS_TF_ROOT", str(self.root / "missing")),
            ("MEEPS_EKS_KUBECONFIG", str(self.root / "missing")),
            ("MEEPS_EKS_TF_ROOT", str(self.kubeconfig)),
            ("MEEPS_EKS_KUBECONFIG", str(self.destination)),
        ]:
            with self.subTest(key=key, value=value):
                self.expect_rejection({**self.environment, key: value})

    def test_external_paths_and_symlink_escape_are_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside).resolve()
            external_kubeconfig = external / "kubeconfig"
            external_kubeconfig.write_text("{}")
            self.expect_rejection({**self.environment, "MEEPS_EKS_TF_ROOT": str(external)})
            self.expect_rejection({**self.environment, "MEEPS_EKS_KUBECONFIG": str(external_kubeconfig)})
            link = self.root / "escaped-kubeconfig"
            link.symlink_to(external_kubeconfig)
            self.expect_rejection({**self.environment, "MEEPS_EKS_KUBECONFIG": str(link)})

    def test_variables_cannot_symlink_to_source_config(self):
        source_variables = self.source / "local.auto.tfvars.json"
        self.write_variables(path=source_variables)
        self.variables.unlink()
        self.variables.symlink_to(source_variables)
        self.expect_rejection(self.environment)

    def test_unreadable_or_invalid_variables_are_rejected(self):
        for contents in ["not JSON", "[]", "null", "{}"]:
            with self.subTest(contents=contents):
                self.variables.write_text(contents)
                self.expect_rejection(self.environment)
        self.variables.unlink()
        self.expect_rejection(self.environment)

    def test_main_selects_environment_before_status_reads(self):
        arn = f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{ACCESS.CLUSTER}"
        live = {"arn": arn, "resourcesVpcConfig": {"publicAccessCidrs": ["203.0.113.10/32"]}}
        with patch.dict(os.environ, self.environment, clear=True), \
                patch.object(sys, "argv", [str(SCRIPT), "status"]), \
                patch.object(ACCESS, "aws_cluster", return_value=live), \
                patch.object(ACCESS, "public_ip", return_value="203.0.113.10"), \
                redirect_stdout(io.StringIO()) as output:
            ACCESS.main()
        self.assertEqual(ACCESS.ACCOUNT, ACCOUNT)
        self.assertEqual(json.loads(output.getvalue())["kubeconfig"], str(self.kubeconfig))

    def test_disabled_preflight_skips_invalid_or_incomplete_configuration(self):
        for environment in [
            {"MEEPS_EKS_TF_ROOT": "not-an-absolute-path"},
            {**self.environment, "MEEPS_EKS_KUBECONFIG": str(self.root / "not-created-yet")},
        ]:
            with self.subTest(environment=environment), \
                    patch.dict(os.environ, {**environment, "MEEPS_EKS_AUTO_REFRESH": "0"}, clear=True), \
                    patch.object(sys, "argv", [str(SCRIPT), "preflight", "--client", "helm", "--", "template"]), \
                    patch.object(ACCESS, "configure_from_environment") as configure, \
                    patch.object(ACCESS, "preflight_target") as target, \
                    patch.object(ACCESS, "refresh") as refresh:
                ACCESS.main()
                configure.assert_not_called()
                target.assert_not_called()
                refresh.assert_not_called()
                self.assertEqual(self.original, {name: getattr(ACCESS, name) for name in GLOBALS})

    def test_disabled_auto_refresh_does_not_bypass_explicit_modes_validation(self):
        for mode in ["refresh", "status"]:
            with self.subTest(mode=mode), \
                    patch.dict(os.environ, {"MEEPS_EKS_TF_ROOT": "incomplete", "MEEPS_EKS_AUTO_REFRESH": "0"}, clear=True), \
                    patch.object(sys, "argv", [str(SCRIPT), mode]), \
                    patch.object(ACCESS, "aws_cluster") as aws, \
                    patch.object(ACCESS, "refresh") as refresh:
                with self.assertRaises(ACCESS.AccessError):
                    ACCESS.main()
                aws.assert_not_called()
                refresh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
