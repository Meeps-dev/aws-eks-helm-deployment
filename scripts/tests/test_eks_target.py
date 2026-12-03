"""Offline target selection, path containment and shell export checks."""

import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "eks_target.py"
SPEC = importlib.util.spec_from_file_location("eks_target_under_test", SCRIPT)
TARGET = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TARGET)


class TargetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "project with spaces and 'quote'"
        (self.root / "scripts").mkdir(parents=True)
        self.config = self.root / "scripts/eks-target.json"
        self.settings = {
            "account_id": "753833838884",
            "region": "eu-north-1",
            "profile": "meeps-753833838884",
            "cluster_name": "meeps-eks-helm-dev-eks",
            "context": "users-posts-app-stockholm",
            "terraform_root": ".migration/destination/infrastructure/terraform/environments/dev",
            "kubeconfig": ".migration/destination/kubeconfig",
            "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }
        self.write()

    def write(self, **changes):
        self.config.write_text(json.dumps({**self.settings, **changes}))

    def test_offline_load_resolves_destination_without_requiring_private_files(self):
        target = TARGET.load_target(self.root)
        self.assertEqual(set(target), TARGET.FIELDS)
        self.assertEqual(target["account_id"], "753833838884")
        self.assertEqual(target["profile"], "meeps-753833838884")
        self.assertEqual(target["terraform_root"], self.root.resolve() / self.settings["terraform_root"])
        self.assertEqual(target["kubeconfig"], self.root.resolve() / self.settings["kubeconfig"])
        self.assertEqual(target["ca_file"], "/mnt/rds-ca/eu-north-1-bundle.pem")

    def test_required_files_check_needs_destination_directory_and_nonempty_kubeconfig(self):
        with self.assertRaises(TARGET.TargetConfigurationError):
            TARGET.load_target(self.root, require_files=True)
        (self.root / self.settings["terraform_root"]).mkdir(parents=True)
        kubeconfig = self.root / self.settings["kubeconfig"]
        kubeconfig.touch()
        with self.assertRaises(TARGET.TargetConfigurationError):
            TARGET.load_target(self.root, require_files=True)
        kubeconfig.write_text("private-config-not-for-output")
        self.assertEqual(TARGET.load_target(self.root, require_files=True)["kubeconfig"], kubeconfig.resolve())

    def test_missing_invalid_or_incomplete_config_does_not_fall_back(self):
        for content in ("null", "[]", "{}", "not-json"):
            with self.subTest(content=content):
                self.config.write_text(content)
                with self.assertRaises(TARGET.TargetConfigurationError):
                    TARGET.load_target(self.root)
        self.config.unlink()
        with self.assertRaises(TARGET.TargetConfigurationError):
            TARGET.load_target(self.root)

    def test_invalid_identity_and_pod_ca_settings_are_rejected(self):
        for field, value in [
            ("account_id", "123"), ("account_id", 753833838884),
            ("region", "Stockholm"), ("profile", "default"),
            ("profile", "name --profile other"), ("cluster_name", "name with spaces"),
            ("context", "unexpected\ncontext"), ("ca_file", "/private/tmp/ca.pem"),
            ("ca_file", "/mnt/rds-ca/../private.pem"),
        ]:
            with self.subTest(field=field, value=value):
                self.write(**{field: value})
                with self.assertRaises(TARGET.TargetConfigurationError):
                    TARGET.load_target(self.root)

    def test_absolute_parent_and_symlink_escape_host_paths_are_rejected(self):
        for field in ("terraform_root", "kubeconfig"):
            for value in ("/private/tmp/external", "../external", "."):
                with self.subTest(field=field, value=value):
                    self.write(**{field: value})
                    with self.assertRaises(TARGET.TargetConfigurationError):
                        TARGET.load_target(self.root)
        with tempfile.TemporaryDirectory() as outside:
            (self.root / "escape").symlink_to(outside)
            self.write(kubeconfig="escape/config")
            with self.assertRaises(TARGET.TargetConfigurationError):
                TARGET.load_target(self.root)

    def test_shell_exports_preserve_quoted_paths_and_select_named_destination(self):
        target = TARGET.load_target(self.root)
        exports = TARGET.shell_exports(target)
        assignments = {}
        for line in exports.splitlines():
            keyword, assignment = shlex.split(line)
            self.assertEqual(keyword, "export")
            name, value = assignment.split("=", 1)
            assignments[name] = value
        self.assertEqual(assignments["KUBECONFIG"], str(target["kubeconfig"]))
        self.assertEqual(assignments["AWS_PROFILE"], self.settings["profile"])
        self.assertEqual(assignments["AWS_REGION"], "eu-north-1")
        self.assertEqual(assignments["MEEPS_EKS_EXPECTED_ACCOUNT"], "753833838884")
        self.assertEqual(assignments["MEEPS_RDS_CA_FILE"], self.settings["ca_file"])
        result = subprocess.run(
            ["bash", "-c", exports + '\n[ "$KUBECONFIG" = "$EXPECTED_CONFIG" ]'],
            env={**os.environ, "EXPECTED_CONFIG": str(target["kubeconfig"])},
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
