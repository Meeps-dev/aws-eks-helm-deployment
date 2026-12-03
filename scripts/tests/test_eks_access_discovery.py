"""Offline tests for IP discovery and safe interactive preflight fallback."""

from contextlib import ExitStack, redirect_stderr
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "eks-access.py"
SPEC = importlib.util.spec_from_file_location("eks_access_discovery_under_test", SCRIPT)
ACCESS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = ACCESS
SPEC.loader.exec_module(ACCESS)

ARN = "arn:aws:eks:eu-north-1:753833838884:cluster/meeps-eks-helm-dev-eks"
OLD_IP = "102.88.111.163"
NEW_IP = "102.88.101.77"


def curl_result(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(["/usr/bin/curl"], returncode, stdout, stderr)


def live_cluster():
    return {
        "arn": ARN,
        "status": "ACTIVE",
        "resourcesVpcConfig": {
            "publicAccessCidrs": [f"{OLD_IP}/32"],
            "endpointPublicAccess": True,
            "endpointPrivateAccess": True,
        },
    }


class PublicIPDiscoveryTests(unittest.TestCase):
    def test_accepts_a_single_global_ipv4_with_trailing_newline(self):
        with patch.object(ACCESS.subprocess, "run", return_value=curl_result(f"{NEW_IP}\n")) as run:
            self.assertEqual(ACCESS.public_ip(), NEW_IP)
            self.assertEqual(run.call_count, 1)

    def test_failed_primary_service_uses_a_different_https_fallback(self):
        responses = [curl_result(returncode=60, stderr="certificate verification failed"),
                     curl_result(f"{NEW_IP}\n")]
        with patch.object(ACCESS.subprocess, "run", side_effect=responses) as run:
            self.assertEqual(ACCESS.public_ip(), NEW_IP)
        self.assertEqual(run.call_count, 2)
        first_command, second_command = [call.args[0] for call in run.call_args_list]
        self.assertNotEqual(first_command[-1], second_command[-1])
        self.assertTrue(first_command[-1].startswith("https://"))
        self.assertTrue(second_command[-1].startswith("https://"))

    def test_bad_responses_use_fallback_instead_of_becoming_cidrs(self):
        bad_bodies = [
            "", "<html>upstream error</html>", "127.0.0.1", "10.0.0.1",
            "::1", "2606:4700:4700::1111", "0.0.0.0/0", f"{NEW_IP}/32",
            f"{NEW_IP}\n1.1.1.1", "999.1.1.1", "x" * 129,
        ]
        for body in bad_bodies:
            with self.subTest(body=body):
                with patch.object(ACCESS.subprocess, "run", side_effect=[
                    curl_result(body), curl_result(NEW_IP),
                ]) as run:
                    self.assertEqual(ACCESS.public_ip(), NEW_IP)
                    self.assertEqual(run.call_count, 2)

    def test_all_services_failing_raises_specific_discovery_error(self):
        with patch.object(ACCESS.subprocess, "run", return_value=curl_result(
            returncode=28, stderr="Operation timed out",
        )) as run:
            with self.assertRaises(ACCESS.PublicIPError):
                ACCESS.public_ip()
        self.assertGreaterEqual(run.call_count, 2)
        self.assertLessEqual(run.call_count, len(ACCESS.IP_SERVICES) * 2)

    def test_subprocess_timeout_uses_next_service(self):
        with patch.object(ACCESS.subprocess, "run", side_effect=[
            subprocess.TimeoutExpired(["/usr/bin/curl"], 4), curl_result(NEW_IP),
        ]) as run:
            self.assertEqual(ACCESS.public_ip(), NEW_IP)
            self.assertEqual(run.call_count, 2)

    def test_curl_keeps_tls_verification_and_bounds_each_attempt(self):
        with patch.object(ACCESS.subprocess, "run", return_value=curl_result(NEW_IP)) as run:
            ACCESS.public_ip()
        command = run.call_args.args[0]
        options = run.call_args.kwargs
        self.assertEqual(command[:2], ["/usr/bin/curl", "--disable"])
        for flag in ["--ipv4", "--fail", "--silent", "--show-error"]:
            self.assertIn(flag, command)
        self.assertNotIn("--insecure", command)
        self.assertNotIn("-k", command)
        self.assertEqual(command[command.index("--proto") + 1], "=https")
        self.assertLessEqual(float(command[command.index("--connect-timeout") + 1]), 3)
        self.assertLessEqual(float(command[command.index("--max-time") + 1]), 4)
        self.assertEqual(int(command[command.index("--max-filesize") + 1]), 128)
        self.assertGreater(options["timeout"], 0)
        self.assertLessEqual(options["timeout"], 5)
        self.assertTrue(options.get("capture_output"))

    def test_exhausted_global_budget_prevents_further_network_attempts(self):
        with patch.object(ACCESS.time, "monotonic", side_effect=[0, 16, 17, 18, 19, 20, 21, 22]):
            with patch.object(ACCESS.subprocess, "run") as run:
                with self.assertRaises(ACCESS.PublicIPError):
                    ACCESS.public_ip()
                run.assert_not_called()


class DiscoveryFailurePolicyTests(unittest.TestCase):
    def setUp(self):
        # These tests isolate IP failure policy from destination selection.
        target = patch.object(ACCESS, "configure_active_target")
        target.start()
        self.addCleanup(target.stop)

    def test_interactive_preflight_warns_and_continues_for_discovery_error(self):
        for client in ("kubectl", "helm"):
            with self.subTest(client=client):
                output = io.StringIO()
                with patch.object(sys, "argv", [str(SCRIPT), "preflight", "--client", client, "--", "list"]):
                    with patch.dict(ACCESS.os.environ, {"MEEPS_EKS_AUTO_REFRESH": "1"}):
                        with patch.object(ACCESS, "preflight_target", return_value=True):
                            with patch.object(ACCESS, "refresh", side_effect=ACCESS.PublicIPError("lookup unavailable")):
                                with redirect_stderr(output):
                                    self.assertIn(ACCESS.main(), (None, 0))
                self.assertIn("Continuing without changing AWS", output.getvalue())

    def test_preflight_does_not_swallow_unrelated_safety_error(self):
        with patch.object(sys, "argv", [str(SCRIPT), "preflight", "--client", "kubectl", "--", "get", "nodes"]):
            with patch.dict(ACCESS.os.environ, {"MEEPS_EKS_AUTO_REFRESH": "1"}):
                with patch.object(ACCESS, "preflight_target", return_value=True):
                    with patch.object(ACCESS, "refresh", side_effect=ACCESS.AccessError("unsafe plan")):
                        with self.assertRaisesRegex(ACCESS.AccessError, "unsafe plan"):
                            ACCESS.main()

    def test_explicit_refresh_propagates_discovery_failure(self):
        with patch.object(sys, "argv", [str(SCRIPT), "refresh"]):
            with patch.object(ACCESS, "refresh", side_effect=ACCESS.PublicIPError("lookup unavailable")):
                with self.assertRaises(ACCESS.PublicIPError):
                    ACCESS.main()

    def test_explicit_status_propagates_discovery_failure(self):
        with patch.object(sys, "argv", [str(SCRIPT), "status"]):
            with patch.object(ACCESS, "aws_cluster", return_value=live_cluster()):
                with patch.object(ACCESS, "public_ip", side_effect=ACCESS.PublicIPError("lookup unavailable")):
                    with self.assertRaises(ACCESS.PublicIPError):
                        ACCESS.main()

    def test_second_lookup_failure_rolls_back_variables_and_never_applies(self):
        with tempfile.TemporaryDirectory(prefix="eks-discovery-test-") as directory:
            root = Path(directory)
            variables_path = root / "local.auto.tfvars.json"
            kubeconfig_path = root / "kubeconfig-eks-helm"
            access_dir = root / ".terraform" / "eks-access"
            original = (json.dumps({
                ACCESS.CIDR_KEY: [f"{OLD_IP}/32"],
                "node_instance_types": ["t3.small"],
                "untouched": "retain this exact value",
            }, indent=2) + "\n").encode()
            variables_path.write_bytes(original)
            kubeconfig_path.write_text("test-only kubeconfig\n")
            state = {"lineage": "test-lineage", "serial": 3,
                     "outputs": {"eks_cluster": {"value": {"arn": ARN}}}}
            with ExitStack() as stack:
                for name, value in [("TF_ROOT", root), ("VARIABLES", variables_path),
                                    ("CANONICAL_KUBECONFIG", kubeconfig_path), ("ACCESS_DIR", access_dir)]:
                    stack.enter_context(patch.object(ACCESS, name, value))
                stack.enter_context(patch.dict(ACCESS.os.environ, {"MEEPS_EKS_ACCESS_REFRESH_ACTIVE": ""}))
                stack.enter_context(patch.object(ACCESS, "read_config", return_value={"clusters": [{"name": ARN}]}))
                stack.enter_context(patch.object(ACCESS, "aws_cluster", return_value=live_cluster()))
                stack.enter_context(patch.object(ACCESS, "public_ip", side_effect=[
                    NEW_IP, ACCESS.PublicIPError("second lookup unavailable"),
                ]))
                stack.enter_context(patch.object(ACCESS, "run_json", side_effect=[state, {}]))
                stack.enter_context(patch.object(ACCESS, "validate_endpoint_plan", return_value=True))
                terraform = stack.enter_context(patch.object(ACCESS, "terraform_logged", return_value=0))
                stack.enter_context(redirect_stderr(io.StringIO()))
                with self.assertRaises(ACCESS.PublicIPError):
                    ACCESS.refresh()
            self.assertEqual(variables_path.read_bytes(), original)
            self.assertEqual(terraform.call_count, 1)
            self.assertEqual(terraform.call_args.args[0][0], "plan")
            self.assertFalse((access_dir / "managed-cidr.json").exists())


if __name__ == "__main__":
    unittest.main()
