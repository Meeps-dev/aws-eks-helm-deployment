"""Verify migration preparation cannot reuse source state or overwrite recovery files."""

import argparse
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "prepare-account-migration.py"
SPEC = importlib.util.spec_from_file_location("prepare_account_migration", SCRIPT)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)
ACCOUNT = "753833838884"
REGION = "eu-north-1"


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.tf = self.root / MIGRATION.TF_PATH / "environments/dev"
        self.tf.mkdir(parents=True)
        self.files = []
        for name in ("variables.tf", "backend.tf", ".terraform.lock.hcl"):
            path = self.tf / name
            path.write_text("# tracked configuration\n")
            self.files.append(path.relative_to(self.root))
        for name in ("backend.hcl", "local.auto.tfvars.json", "terraform.tfstate", "kubeconfig-eks-helm"):
            (self.tf / name).write_text("SOURCE PRIVATE FILE: " + name)
        spc = self.root / "kubernetes/platform/secrets/secretproviderclass.yaml"
        spc.parent.mkdir(parents=True)
        spc.write_text("metadata:\n  name: users-posts-db-secrets\nspec:\n  parameters:\n    region: eu-north-1\n")
        self.sources = {p: p.read_bytes() for p in self.tf.iterdir()}
        self.patcher = patch.object(MIGRATION, "tracked_terraform_files", return_value=self.files)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def prepare(self, **kwargs):
        return MIGRATION.prepare(self.root, ACCOUNT, REGION, "migration-destination", **kwargs)

    def test_destination_is_independent_and_source_files_are_untouched(self):
        destination, missing = self.prepare()
        target = destination / MIGRATION.TF_PATH / "environments/dev"
        variables = json.loads((target / "local.auto.tfvars.json").read_text())
        self.assertEqual(variables["expected_aws_account_id"], ACCOUNT)
        self.assertEqual(variables["availability_zones"], ["eu-north-1a", "eu-north-1b"])
        self.assertTrue(variables["create_ecr_repository"])
        self.assertEqual(variables["ecr_repository_name"], "users-posts-app")
        image = json.loads((destination / "manifests/helm-values.json").read_text())["image"]
        self.assertEqual(image["repository"], f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/users-posts-app")
        self.assertNotIn("cluster_admin_trusted_principal_arn", variables)
        self.assertEqual(len(missing), 2)
        self.assertFalse((target / "terraform.tfstate").exists())
        self.assertFalse((target / "kubeconfig-eks-helm").exists())
        self.assertIn(f'allowed_account_ids = ["{ACCOUNT}"]', (target / "backend.hcl").read_text())
        self.assertNotIn("SOURCE PRIVATE FILE", (target / "backend.hcl").read_text())
        for path, content in self.sources.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual(destination.stat().st_mode & 0o777, 0o700)
        self.assertEqual((target / "local.auto.tfvars.json").stat().st_mode & 0o777, 0o600)
        self.assertIn("MEEPS_EKS_AUTO_REFRESH=0", (destination / "destination-env.sh").read_text())
        self.assertIn("eu-north-1", (destination / "manifests/secretproviderclass.yaml").read_text())

    def test_refuses_to_overwrite_existing_state(self):
        destination, _ = self.prepare()
        state = destination / MIGRATION.TF_PATH / "environments/dev/terraform.tfstate"
        state.write_text("DO NOT TOUCH")
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(state.read_text(), "DO NOT TOUCH")

    def test_explicit_principal_and_restricted_endpoint(self):
        arn = f"arn:aws:iam::{ACCOUNT}:role/project-administrator"
        destination, missing = self.prepare(admin_arn=arn, cidrs=["1.1.1.1/32"])
        self.assertEqual(missing, [])
        variables = json.loads((destination / MIGRATION.TF_PATH / "environments/dev/local.auto.tfvars.json").read_text())
        self.assertEqual(variables["cluster_admin_trusted_principal_arn"], arn)
        self.assertEqual(variables["cluster_endpoint_public_access_cidrs"], ["1.1.1.1/32"])

    def test_rejects_wrong_account_principal_and_default_profile(self):
        with self.assertRaises(ValueError):
            self.prepare(admin_arn="arn:aws:iam::123456789012:role/wrong-account")
        with self.assertRaises(ValueError):
            MIGRATION.validate_target(ACCOUNT, REGION, "default", None)
        with self.assertRaises(argparse.ArgumentTypeError):
            self.prepare(cidrs=["0.0.0.0/0"])
        self.assertFalse((self.root / ".migration").exists())

    def test_refuses_migration_directory_symlink(self):
        (self.root / ".migration").symlink_to(self.tf, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_rejects_invalid_repository_before_writing(self):
        with self.assertRaises(ValueError):
            self.prepare(repository_name="Users Posts App")
        self.assertFalse((self.root / ".migration").exists())

    def test_secret_provider_region_is_independent_of_source_region(self):
        for source in ["eu-north-1", "eu-west-2", '"ap-south-1"']:
            with self.subTest(source=source):
                template = f"metadata:\n  name: users-posts-db-secrets\nspec:\n  parameters:\n    region: {source}\n"
                rendered = MIGRATION.secret_provider_region(template, "us-east-1")
                self.assertIn("    region: us-east-1\n", rendered)
                self.assertIn("name: users-posts-db-secrets", rendered)

    def test_other_region_draft_updates_stockholm_template_without_mutating_it(self):
        path = self.root / "kubernetes/platform/secrets/secretproviderclass.yaml"
        original = path.read_bytes()
        destination, _ = MIGRATION.prepare(self.root, ACCOUNT, "us-east-1", "another-destination")
        rendered = (destination / "manifests/secretproviderclass.yaml").read_text()
        self.assertIn("region: us-east-1", rendered)
        self.assertNotIn("region: eu-north-1", rendered)
        self.assertEqual(path.read_bytes(), original)

    def test_ambiguous_or_missing_secret_region_fails_before_writing(self):
        path = self.root / "kubernetes/platform/secrets/secretproviderclass.yaml"
        for template in ["spec: {}\n", "region: eu-north-1\nregion: eu-west-2\n"]:
            with self.subTest(template=template):
                path.write_text(template)
                with self.assertRaises(ValueError):
                    self.prepare()
                self.assertFalse((self.root / ".migration").exists())


if __name__ == "__main__":
    unittest.main()
