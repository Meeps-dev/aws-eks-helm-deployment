"""Offline account/state/kubeconfig isolation checks for the node validator."""

import copy
import importlib.util
import io
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "validate-node-security.py"
SPEC = importlib.util.spec_from_file_location("node_security_under_test", SCRIPT)
NODE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NODE)

ACCOUNT = "753833838884"
REGION = "eu-north-1"
CLUSTER = "meeps-eks-helm-dev-eks"
ARN = f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{CLUSTER}"
ENDPOINT = "https://destination.example.eks.amazonaws.com"
TARGET = {
    "account_id": ACCOUNT, "region": REGION, "profile": "test-destination",
    "cluster_name": CLUSTER, "context": "destination",
    "terraform_root": Path("/repo/.migration/destination/terraform"),
    "kubeconfig": Path("/repo/.migration/destination/kubeconfig"),
    "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
}


def metadata():
    return {
        "caller": {"Account": ACCOUNT},
        "state": {"outputs": {"eks_cluster": {"value": {"arn": ARN, "name": CLUSTER}}}},
        "kubeconfig": {
            "clusters": [{"name": ARN, "cluster": {"server": ENDPOINT}}],
            "contexts": [{"name": "destination", "context": {"cluster": ARN}}],
        },
        "cluster": {"arn": ARN, "name": CLUSTER, "endpoint": ENDPOINT},
    }


class TargetAgreementTests(unittest.TestCase):
    def test_accepts_exact_destination_agreement(self):
        NODE.validate_target(TARGET, **metadata())

    def test_rejects_wrong_account_before_optional_endpoint_update(self):
        with patch.object(NODE, "load_target", return_value=TARGET), \
                patch.object(NODE, "aws", return_value={"Account": "256748318717"}), \
                patch.object(NODE, "run_json") as read, \
                patch.object(NODE.subprocess, "run") as preflight, \
                self.assertRaises(NODE.ValidationError):
            NODE.main()
        read.assert_not_called()
        preflight.assert_not_called()

    def test_rejects_source_or_unrelated_state(self):
        for replacement in [
            ARN.replace(ACCOUNT, "256748318717"),
            ARN.replace(REGION, "eu-west-2"),
            ARN.replace(CLUSTER, "another-cluster"),
        ]:
            with self.subTest(arn=replacement):
                values = metadata()
                values["state"]["outputs"]["eks_cluster"]["value"]["arn"] = replacement
                with self.assertRaises(NODE.ValidationError):
                    NODE.validate_target(TARGET, **values)

    def test_rejects_state_mismatch_before_preflight_or_node_reads(self):
        values = metadata()
        values["state"]["outputs"]["eks_cluster"]["value"]["arn"] = ARN.replace(ACCOUNT, "256748318717")
        with patch.object(NODE, "load_target", return_value=TARGET), \
                patch.object(NODE, "aws", side_effect=[values["caller"], {"cluster": values["cluster"]}]), \
                patch.object(NODE, "run_json", side_effect=[values["kubeconfig"], values["state"]]) as read, \
                patch.object(NODE.subprocess, "run") as preflight, \
                redirect_stdout(io.StringIO()), self.assertRaises(NODE.ValidationError):
            NODE.main()
        self.assertEqual(read.call_count, 2)
        preflight.assert_not_called()

    def test_rejects_wrong_kubeconfig_account_region_cluster_or_endpoint(self):
        cases = [
            ("name", ARN.replace(ACCOUNT, "256748318717")),
            ("name", ARN.replace(REGION, "eu-west-2")),
            ("name", ARN.replace(CLUSTER, "another-cluster")),
            ("server", "https://unrelated.example.eks.amazonaws.com"),
            ("server", "http://destination.example.eks.amazonaws.com"),
        ]
        for field, replacement in cases:
            with self.subTest(field=field, value=replacement):
                values = metadata()
                selected = values["kubeconfig"]["clusters"][0]
                if field == "name":
                    selected["name"] = replacement
                    values["kubeconfig"]["contexts"][0]["context"]["cluster"] = replacement
                else:
                    selected["cluster"]["server"] = replacement
                with self.assertRaises(NODE.ValidationError):
                    NODE.validate_target(TARGET, **values)

    def test_rejects_context_reference_mismatch_or_ambiguous_config(self):
        values = metadata()
        values["kubeconfig"]["contexts"][0]["context"]["cluster"] = "another-reference"
        with self.assertRaises(NODE.ValidationError):
            NODE.validate_target(TARGET, **values)
        values = metadata()
        values["kubeconfig"]["clusters"].append(copy.deepcopy(values["kubeconfig"]["clusters"][0]))
        with self.assertRaises(NODE.ValidationError):
            NODE.validate_target(TARGET, **values)

    def test_rejects_aws_cluster_identity_mismatch(self):
        for field, value in [("arn", ARN.replace(ACCOUNT, "256748318717")), ("name", "other-cluster")]:
            with self.subTest(field=field):
                values = metadata()
                values["cluster"][field] = value
                with self.assertRaises(NODE.ValidationError):
                    NODE.validate_target(TARGET, **values)


class FreshShellTests(unittest.TestCase):
    def test_configured_target_replaces_stale_credentials_and_directory_overrides(self):
        stale = {
            "AWS_PROFILE": "source", "AWS_REGION": "eu-west-2", "TF_ROOT": "/source/root",
            "AWS_ACCESS_KEY_ID": "private", "AWS_SECRET_ACCESS_KEY": "private",
            "AWS_SESSION_TOKEN": "private", "AWS_SECURITY_TOKEN": "private",
            "KUBECONFIG": "/source/kubeconfig", "TF_DATA_DIR": "/source/.terraform",
            "TF_WORKSPACE": "source", "TF_CLI_ARGS": "private", "TF_CLI_ARGS_plan": "private",
        }
        with patch.dict(os.environ, stale, clear=True):
            environment = NODE.target_environment(TARGET)
            self.assertEqual(os.environ, stale, "Selection must not alter the caller's shell")
        self.assertEqual(environment["AWS_PROFILE"], TARGET["profile"])
        self.assertEqual(environment["AWS_REGION"], REGION)
        self.assertEqual(environment["TF_ROOT"], str(TARGET["terraform_root"]))
        self.assertEqual(environment["KUBECONFIG"], str(TARGET["kubeconfig"]))
        for key in ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                    "AWS_SECURITY_TOKEN", "TF_DATA_DIR", "TF_WORKSPACE", "TF_CLI_ARGS", "TF_CLI_ARGS_plan"]:
            self.assertNotIn(key, environment)

    def test_failed_read_suppresses_private_subprocess_output(self):
        response = subprocess.CompletedProcess([], 1, stdout="private-value", stderr="private-value")
        with patch.object(NODE.subprocess, "run", return_value=response), \
                self.assertRaises(NODE.ValidationError) as error:
            NODE.run_json("aws", "sts")
        self.assertNotIn("private-value", str(error.exception))


if __name__ == "__main__":
    unittest.main()
