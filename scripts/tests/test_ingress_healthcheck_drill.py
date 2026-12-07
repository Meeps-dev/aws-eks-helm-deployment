"""Offline safety and evidence checks for the Ingress health-check failure drill."""

import copy
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import patch


TESTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "ingress_drill_test_fixtures", TESTS / "test_service_selector_drill.py")
FIXTURES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURES)
SPEC = importlib.util.spec_from_file_location(
    "ingress_healthcheck_drill_under_test", TESTS.parent / "ingress-healthcheck-drill.py")
DRILL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DRILL)
IMAGE = "753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app@sha256:" + "a" * 64


class HealthCheckCluster(FIXTURES.ClusterDouble):
    def __init__(self):
        super().__init__()
        for pod in self.pods:
            pod["spec"]["containers"] = [{"name": "api", "image": IMAGE}]
        self.ingress = {
            "metadata": {
                "uid": "original-ingress", "annotations": {
                    DRILL.ANNOTATION: DRILL.ORIGINAL_PATH,
                    "alb.ingress.kubernetes.io/inbound-cidrs": "102.89.82.195/32",
                },
            },
            "status": {"loadBalancer": {"ingress": [{"hostname": FIXTURES.DNS}]}},
        }
        self.applied_paths = []
        self.matcher = "200"
        self.target_group_path = None
        self.reason = "Target.ResponseCodeMismatch"
        self.description = "Health checks failed with these codes: [404]"
        self.invalid_status = "404"
        self.drop_target_during_failure = False

    def __call__(self, command, **kwargs):
        command = list(map(str, command))

        def result(value, code=0):
            self.calls.append(command)
            self.refresh_settings.append(kwargs.get("env", {}).get("MEEPS_EKS_AUTO_REFRESH"))
            return subprocess.CompletedProcess(
                command, code, value if isinstance(value, str) else json.dumps(value),
                "simulated command error" if code else "",
            )

        if command[0] == "kubectl":
            if "patch" in command and command[command.index("patch") + 1] == "ingress":
                operations = json.loads(command[command.index("-p") + 1])
                changed = copy.deepcopy(self.ingress)
                for operation in operations:
                    actual = (changed["metadata"]["uid"] if operation["path"] == "/metadata/uid"
                              else changed["metadata"]["annotations"].get(DRILL.ANNOTATION))
                    if operation["op"] == "test" and actual != operation["value"]:
                        return result("", 1)
                    if operation["op"] == "replace":
                        changed["metadata"]["annotations"][DRILL.ANNOTATION] = operation["value"]
                recovering = changed["metadata"]["annotations"][DRILL.ANNOTATION] == DRILL.ORIGINAL_PATH
                if recovering and self.fail_restore:
                    return result("", 1)
                self.ingress = changed
                self.applied_paths.append(changed["metadata"]["annotations"][DRILL.ANNOTATION])
                if not recovering and self.fail_break_after_commit:
                    self.fail_break_after_commit = False
                    return result("", 1)
                return result(self.ingress)
            if "get" in command and command[command.index("get") + 1] == "ingress":
                return result(self.ingress)
            if "get" in command and command[command.index("get") + 1] == "events":
                return result({"items": []})
            if "logs" in command:
                return result("reconciled ingress\n")
            if "exec" in command:
                return result(self.invalid_status + "\n")
        if command[0] == "aws":
            if "describe-target-groups" in command:
                return result({"TargetGroups": [{
                    "TargetGroupArn": FIXTURES.TARGET_ARN,
                    "HealthCheckPath": self.target_group_path or self.ingress["metadata"]["annotations"][DRILL.ANNOTATION],
                    "Matcher": {"HttpCode": self.matcher}, "TargetType": "ip",
                }]})
            if "describe-target-health" in command:
                broken = self.ingress["metadata"]["annotations"][DRILL.ANNOTATION] == DRILL.BROKEN_PATH
                health = ({"State": "unhealthy", "Reason": self.reason, "Description": self.description}
                          if broken else {"State": "healthy"})
                targets = [{"Target": {"Id": pod["status"]["podIP"], "Port": 8000},
                            "TargetHealth": copy.deepcopy(health)} for pod in self.pods]
                if broken and self.drop_target_during_failure:
                    targets = targets[:1]
                return result({"TargetHealthDescriptions": targets})
        if command[0] == "curl" and command[-1] == "https://checkip.amazonaws.com":
            return result("102.89.82.195\n")
        return super().__call__(command, **kwargs)


class TerminalDrill(DRILL.IngressDrill):
    """Run the complete baseline and recovery flow without a real terminal."""

    def open_tty(self):
        self.tty = io.StringIO("RECOVER\n")

    def pause(self):
        pass


class IngressHealthCheckDrillTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "scripts").mkdir()
        self.kubeconfig = self.root / "kubeconfig"
        self.kubeconfig.write_text("{}")
        environment = patch.dict(os.environ, {
            "AWS_REGION": "eu-north-1", "KUBECONFIG": str(self.kubeconfig),
            "MEEPS_EKS_AUTO_REFRESH": "1",
        })
        environment.start()
        self.addCleanup(environment.stop)
        (self.root / "scripts/eks-target.json").write_text(json.dumps({
            "account_id": "753833838884", "region": "eu-north-1",
            "profile": "meeps-753833838884", "context": "users-posts-app-stockholm",
            "cluster_name": "meeps-eks-helm-dev-eks", "kubeconfig": "kubeconfig",
            "terraform_root": "terraform", "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }))
        self.selector_directory = self.root / "selector-baseline"
        self.selector_directory.mkdir()
        self.attempt_directory = self.root / "healthcheck-attempt"
        self.cluster = HealthCheckCluster()
        for filename, value in {
            "original-selector.json": FIXTURES.SELECTOR,
            "service-before.json": self.cluster.service,
            "pods-before.json": {"items": self.cluster.pods},
        }.items():
            (self.selector_directory / filename).write_text(json.dumps(value))
        (self.selector_directory / "target-group-arn.txt").write_text(FIXTURES.TARGET_ARN + "\n")
        (self.selector_directory / "alb-dns.txt").write_text(FIXTURES.DNS + "\n")
        self.stdout = io.StringIO()

    def make_drill(self, cls=TerminalDrill, **kwargs):
        kwargs.setdefault("security_approved", True)
        return cls(self.root, directory=self.attempt_directory,
                   selector_directory=self.selector_directory, runner=self.cluster,
                   now=lambda: FIXTURES.NOW, **kwargs)

    def execute(self, drill):
        with redirect_stdout(self.stdout), patch.object(DRILL.time, "sleep", return_value=None):
            return drill.run()

    def assert_original_path(self):
        self.assertEqual(self.cluster.ingress["metadata"]["annotations"][DRILL.ANNOTATION],
                         DRILL.ORIGINAL_PATH)

    def test_retained_unhealthy_404_targets_and_http200_record_fail_open(self):
        self.assertEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [DRILL.BROKEN_PATH, DRILL.ORIGINAL_PATH])
        broken = json.loads((self.attempt_directory / "broken-target-health.json").read_text())
        self.assertEqual(len(broken), 2)
        self.assertTrue(all(t["TargetHealth"]["State"] == "unhealthy" for t in broken))
        self.assertTrue(all(t["TargetHealth"]["Reason"] == "Target.ResponseCodeMismatch" for t in broken))
        self.assertIn("FAIL_OPEN_ROUTING_OBSERVED", self.stdout.getvalue())
        self.assertIn("INGRESS_HEALTHCHECK_FAILURE_DRILL_PASSED", self.stdout.getvalue())
        self.assert_original_path()

    def test_missing_current_image_acknowledgement_stops_before_tty_or_api(self):
        drill = self.make_drill(security_approved=False)
        with patch.object(drill, "open_tty") as terminal:
            self.assertNotEqual(self.execute(drill), 0)
        terminal.assert_not_called()
        self.assertEqual(self.cluster.calls, [])
        self.assertFalse(self.attempt_directory.exists())

    def test_missing_controlling_terminal_stops_before_mutation(self):
        def unavailable():
            raise OSError("No controlling terminal")

        self.assertNotEqual(self.execute(self.make_drill(
            DRILL.IngressDrill, tty_opener=unavailable)), 0)
        self.assertEqual(self.cluster.applied_paths, [])

    def test_service_path_override_blocks_mutation(self):
        self.cluster.service["metadata"]["annotations"] = {DRILL.ANNOTATION: DRILL.ORIGINAL_PATH}
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [])

    def test_matcher_accepting_404_blocks_mutation(self):
        self.cluster.matcher = "200-499"
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [])

    def test_incorrect_baseline_ingress_path_blocks_mutation(self):
        self.cluster.ingress["metadata"]["annotations"][DRILL.ANNOTATION] = "/different"
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [])

    def test_image_drift_from_preserved_approved_baseline_blocks_mutation(self):
        self.cluster.pods[0]["spec"]["containers"][0]["image"] = "unreviewed@sha256:" + "b" * 64
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [])

    def test_invalid_endpoint_must_return404_before_mutation(self):
        self.cluster.invalid_status = "200"
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [])

    def test_break_commits_but_command_fails_still_restores(self):
        self.cluster.fail_break_after_commit = True
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.applied_paths, [DRILL.BROKEN_PATH, DRILL.ORIGINAL_PATH])
        self.assert_original_path()

    def test_diagnostic_failure_restores_original_path(self):
        drill = self.make_drill()
        with patch.object(drill, "observe", side_effect=RuntimeError("diagnostic failure")):
            self.assertNotEqual(self.execute(drill), 0)
        self.assert_original_path()

    def test_sigterm_during_optional_diagnostics_is_not_swallowed(self):
        drill = self.make_drill()
        original_handler = signal.getsignal(signal.SIGTERM)
        runner = self.cluster

        def interrupt_diagnostics(command, **kwargs):
            if "get" in command and "events" in command and len(self.cluster.applied_paths) == 1:
                signal.raise_signal(signal.SIGTERM)
            return runner(command, **kwargs)

        drill.runner = interrupt_diagnostics
        self.assertEqual(self.execute(drill), 143)
        self.assert_original_path()
        self.assertEqual(signal.getsignal(signal.SIGTERM), original_handler)

    def test_observation_pause_sees_broken_path_before_restore(self):
        drill = self.make_drill()
        paths_at_pause = []
        with patch.object(drill, "pause", side_effect=lambda: paths_at_pause.append(
                self.cluster.ingress["metadata"]["annotations"][DRILL.ANNOTATION])):
            self.assertEqual(self.execute(drill), 0)
        self.assertEqual(paths_at_pause, [DRILL.BROKEN_PATH])
        self.assert_original_path()

    def test_recovery_refuses_replacement_ingress_uid(self):
        drill = self.make_drill()
        drill.ingress_uid = "original-ingress"
        self.cluster.ingress["metadata"]["uid"] = "replacement-ingress"
        self.cluster.ingress["metadata"]["annotations"][DRILL.ANNOTATION] = DRILL.BROKEN_PATH
        with self.assertRaisesRegex(DRILL.RecoveryRefused, "UID changed"):
            drill.restore_once()
        self.assertEqual(self.cluster.applied_paths, [])

    def test_recovery_preserves_concurrent_healthcheck_path(self):
        drill = self.make_drill()
        drill.ingress_uid = "original-ingress"
        self.cluster.ingress["metadata"]["annotations"][DRILL.ANNOTATION] = "/concurrent-editor"
        with self.assertRaisesRegex(DRILL.RecoveryRefused, "unrelated health-check"):
            drill.restore_once()
        self.assertEqual(self.cluster.applied_paths, [])
        self.assertEqual(self.cluster.ingress["metadata"]["annotations"][DRILL.ANNOTATION],
                         "/concurrent-editor")

    def test_restarted_container_prevents_full_pass_after_path_restoration(self):
        drill = self.make_drill()

        def restart_container():
            self.cluster.pods[0]["status"]["containerStatuses"][0]["restartCount"] += 1

        with patch.object(drill, "pause", side_effect=restart_container):
            self.assertNotEqual(self.execute(drill), 0)
        self.assert_original_path()
        self.assertNotIn("INGRESS_HEALTHCHECK_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_replaced_pod_prevents_full_pass_after_path_restoration(self):
        drill = self.make_drill()

        def replace_pod():
            self.cluster.pods[0]["metadata"]["uid"] = "replacement-pod"

        with patch.object(drill, "pause", side_effect=replace_pod):
            self.assertNotEqual(self.execute(drill), 0)
        self.assert_original_path()
        self.assertNotIn("INGRESS_HEALTHCHECK_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_unexpected_unhealthy_reason_restores_without_full_pass(self):
        self.cluster.reason = "Target.Timeout"
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assert_original_path()
        self.assertNotIn("HEALTHCHECK_RESPONSE_CODE_MISMATCH_CONFIRMED", self.stdout.getvalue())

    def test_changed_target_registration_restores_without_full_pass(self):
        self.cluster.drop_target_during_failure = True
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assert_original_path()
        self.assertNotIn("INGRESS_HEALTHCHECK_FAILURE_DRILL_PASSED", self.stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
