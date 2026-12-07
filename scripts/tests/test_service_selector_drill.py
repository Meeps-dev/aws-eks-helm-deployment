"""Offline failure-mode checks for the intentionally disruptive selector drill."""

import copy
from contextlib import redirect_stdout
from datetime import datetime, timezone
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


SCRIPT = Path(__file__).resolve().parents[1] / "service-selector-drill.py"
SPEC = importlib.util.spec_from_file_location("service_selector_drill_under_test", SCRIPT)
DRILL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DRILL)

SELECTOR = {
    "app.kubernetes.io/component": "api",
    "app.kubernetes.io/instance": "users-posts-dev",
    "app.kubernetes.io/name": "users-posts-chart",
}
TARGET_ARN = (
    "arn:aws:elasticloadbalancing:eu-north-1:753833838884:"
    "targetgroup/users-posts-test/1234567890abcdef"
)
DNS = "test-alb.eu-north-1.elb.amazonaws.com"
NOW = datetime(2026, 12, 5, 19, 30, tzinfo=timezone.utc)


def pod(number):
    return {
        "metadata": {"uid": f"pod-{number}", "name": f"api-{number}", "labels": SELECTOR.copy()},
        "spec": {"readinessGates": [{"conditionType": "target-health.elbv2.k8s.aws/test"}]},
        "status": {
            "phase": "Running", "podIP": f"10.60.1.{number}",
            "conditions": [
                {"type": "Ready", "status": "True"},
                {"type": "ContainersReady", "status": "True"},
                {"type": "target-health.elbv2.k8s.aws/test", "status": "True"},
            ],
            "containerStatuses": [{
                "name": "api", "ready": True, "restartCount": 0,
                "state": {"running": {"startedAt": "2026-12-05T18:00:00Z"}},
            }],
        },
    }


class ClusterDouble:
    """Keep all subprocesses in memory, including an ambiguous patch response."""

    def __init__(self):
        self.service = {"metadata": {"uid": "original-service"},
                        "spec": {"type": "ClusterIP", "selector": SELECTOR.copy()}}
        self.pods = [pod(1), pod(2)]
        self.calls = []
        self.refresh_settings = []
        self.applied_selectors = []
        self.fail_break_after_commit = False
        self.fail_restore = False
        self.target_count = 2

    def __call__(self, command, **kwargs):
        command = list(map(str, command))
        self.calls.append(command)
        self.refresh_settings.append(kwargs.get("env", {}).get("MEEPS_EKS_AUTO_REFRESH"))
        result = lambda value, code=0: subprocess.CompletedProcess(
            command, code, value if isinstance(value, str) else json.dumps(value),
            "simulated command error" if code else "",
        )
        if command[0].endswith("kubectl"):
            if "config" in command and "current-context" in command:
                return result("users-posts-app-stockholm\n")
            if "config" in command and "view" in command:
                arn = "arn:aws:eks:eu-north-1:753833838884:cluster/meeps-eks-helm-dev-eks"
                return result({"clusters": [{"name": arn}],
                               "contexts": [{"context": {"cluster": arn}}]})
            if "patch" in command:
                patch_index = next(i for i, argument in enumerate(command)
                                   if argument in {"-p", "--patch"})
                operations = json.loads(command[patch_index + 1])
                changed = copy.deepcopy(self.service)
                for operation in operations:
                    path = operation["path"]
                    actual = (changed["metadata"]["uid"] if path == "/metadata/uid"
                              else changed["spec"]["selector"] if path == "/spec/selector"
                              else changed["spec"]["selector"]["app.kubernetes.io/component"])
                    if operation["op"] == "test":
                        if actual != operation["value"]:
                            return result("", 1)
                    elif operation["op"] == "replace":
                        if path == "/spec/selector":
                            changed["spec"]["selector"] = operation["value"]
                        else:
                            changed["spec"]["selector"]["app.kubernetes.io/component"] = operation["value"]
                recovering = changed["spec"]["selector"] == SELECTOR
                if recovering and self.fail_restore:
                    return result("", 1)
                self.service = changed
                self.applied_selectors.append(copy.deepcopy(changed["spec"]["selector"]))
                if not recovering and self.fail_break_after_commit:
                    self.fail_break_after_commit = False
                    return result("", 1)
                return result(self.service)
            if "get" in command:
                resource = command[command.index("get") + 1]
                if resource in {"service", "services", "svc"}:
                    return result(self.service)
                if resource == "pods":
                    pods = copy.deepcopy(self.pods)
                    if self.service["spec"]["selector"] != SELECTOR:
                        for item in pods:
                            for condition in item["status"]["conditions"]:
                                if condition["type"] != "ContainersReady":
                                    condition["status"] = "False"
                    return result({"items": pods})
                if resource == "endpointslices":
                    endpoints = ([] if self.service["spec"]["selector"] != SELECTOR else [
                        {"addresses": [item["status"]["podIP"]], "conditions": {"ready": True}}
                        for item in self.pods
                    ])
                    return result({"items": [{"endpoints": endpoints}]})
                if resource == "targetgroupbinding":
                    return result({"items": [{"spec": {
                        "serviceRef": {"name": "users-posts-svc", "port": 80},
                        "targetType": "ip", "targetGroupARN": TARGET_ARN,
                    }}]})
                if resource == "ingress":
                    return result({"status": {"loadBalancer": {"ingress": [{"hostname": DNS}]}}})
        if command[0].endswith("aws"):
            if "get-caller-identity" in command:
                return result({"Account": "753833838884"})
            if "describe-target-health" in command:
                targets = ([] if self.service["spec"]["selector"] != SELECTOR else [
                    {"Target": {"Id": item["status"]["podIP"], "Port": 8000},
                     "TargetHealth": {"State": "healthy"}}
                    for item in self.pods
                ])
                return result({"TargetHealthDescriptions": targets[:self.target_count]})
        if command[0].endswith("curl"):
            healthy = self.service["spec"]["selector"] == SELECTOR
            body = json.dumps({"status": "ready"}) if healthy else "Service Unavailable"
            for option in ("--output", "-o"):
                if option in command:
                    Path(command[command.index(option) + 1]).write_text(body)
            status = "200" if healthy else "503"
            return result(body + "\n" + status if "-w" in command else status)
        raise AssertionError(f"Unexpected offline command: {command}")


class LifecycleDrill(DRILL.Drill):
    """Exercise the real mutation/cleanup path without waiting for a human."""

    def open_tty(self):
        self.tty = io.StringIO("RECOVER\n")
        return self.tty

    def verify_baseline(self):
        pass

    def observe(self):
        pass

    def pause(self):
        pass


class VerifyingDrill(LifecycleDrill):
    verify_baseline = DRILL.Drill.verify_baseline


class ServiceSelectorDrillTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "scripts").mkdir()
        self.kubeconfig = self.root / "kubeconfig"
        self.kubeconfig.write_text("{}")
        environment = patch.dict(os.environ, {
            "AWS_REGION": "eu-north-1", "KUBECONFIG": str(self.kubeconfig),
        })
        environment.start()
        self.addCleanup(environment.stop)
        (self.root / "scripts/eks-target.json").write_text(json.dumps({
            "account_id": "753833838884", "region": "eu-north-1",
            "profile": "meeps-753833838884", "context": "users-posts-app-stockholm",
            "cluster_name": "meeps-eks-helm-dev-eks", "kubeconfig": "kubeconfig",
            "terraform_root": "terraform", "ca_file": "/mnt/rds-ca/eu-north-1-bundle.pem",
        }))
        self.directory = self.root / "evidence"
        self.directory.mkdir()
        self.cluster = ClusterDouble()
        for filename, value in {
            "original-selector.json": SELECTOR,
            "service-before.json": self.cluster.service,
            "pods-before.json": {"items": self.cluster.pods},
        }.items():
            (self.directory / filename).write_text(json.dumps(value))
        (self.directory / "target-group-arn.txt").write_text(TARGET_ARN + "\n")
        (self.directory / "alb-dns.txt").write_text(DNS + "\n")
        self.stdout = io.StringIO()

    def make_drill(self, cls=LifecycleDrill, **kwargs):
        kwargs.setdefault("now", lambda: NOW)
        return cls(self.root, directory=self.directory, runner=self.cluster,
                   **kwargs)

    def execute(self, drill):
        with redirect_stdout(self.stdout), patch.object(DRILL.time, "sleep", return_value=None):
            return drill.run()

    def test_inherited_auto_refresh_enabled_reaches_child_commands(self):
        with patch.dict(os.environ, {"MEEPS_EKS_AUTO_REFRESH": "1"}):
            self.make_drill().service()
        self.assertEqual(self.cluster.refresh_settings, ["1"])

    def test_absent_auto_refresh_defaults_to_enabled_for_child_commands(self):
        with patch.dict(os.environ):
            os.environ.pop("MEEPS_EKS_AUTO_REFRESH", None)
            self.make_drill().service()
        self.assertEqual(self.cluster.refresh_settings, ["1"])

    def test_explicit_auto_refresh_disabled_is_preserved_for_child_commands(self):
        with patch.dict(os.environ, {"MEEPS_EKS_AUTO_REFRESH": "0"}):
            self.make_drill().service()
        self.assertEqual(self.cluster.refresh_settings, ["0"])

    def test_normal_exit_restores_exact_selector(self):
        self.assertEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)
        self.assertEqual(len(self.cluster.applied_selectors), 2)
        self.assertIn("SERVICE_SELECTOR_RESTORED", self.stdout.getvalue())

    def test_patch_committed_but_command_failed_still_restores(self):
        self.cluster.fail_break_after_commit = True
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)
        self.assertEqual(len(self.cluster.applied_selectors), 2)

    def test_diagnostic_failure_restores(self):
        drill = self.make_drill()
        with patch.object(drill, "observe", side_effect=RuntimeError("diagnostic failed")):
            self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)

    def test_interrupt_during_observation_restores(self):
        drill = self.make_drill()
        with patch.object(drill, "observe", side_effect=KeyboardInterrupt()):
            self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)

    def test_sigterm_during_pause_restores_and_restores_signal_handler(self):
        drill = self.make_drill()
        original_handler = signal.getsignal(signal.SIGTERM)
        with patch.object(drill, "pause", side_effect=lambda: signal.raise_signal(signal.SIGTERM)):
            self.assertEqual(self.execute(drill), 143)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)
        self.assertEqual(signal.getsignal(signal.SIGTERM), original_handler)

    def test_failed_restore_cannot_print_success(self):
        self.cluster.fail_restore = True
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertNotEqual(self.cluster.service["spec"]["selector"], SELECTOR)
        self.assertNotIn("SERVICE_SELECTOR_RESTORED", self.stdout.getvalue())

    def test_restore_refuses_replacement_service_uid(self):
        drill = self.make_drill()
        self.cluster.service["metadata"]["uid"] = "someone-elses-service"
        self.cluster.service["spec"]["selector"] = copy.deepcopy(drill.broken)
        with redirect_stdout(self.stdout), self.assertRaisesRegex(DRILL.DrillError, "UID changed"):
            drill.restore()
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_restore_preserves_unrelated_selector_edit(self):
        drill = self.make_drill()
        self.cluster.service["spec"]["selector"] = {"owner": "concurrent-editor"}
        with redirect_stdout(self.stdout), self.assertRaisesRegex(DRILL.DrillError, "unrelated selector"):
            drill.restore()
        self.assertEqual(self.cluster.service["spec"]["selector"], {"owner": "concurrent-editor"})
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_fresh_baseline_recheck_passes_before_normal_drill(self):
        self.assertEqual(self.execute(self.make_drill(VerifyingDrill)), 0)
        self.assertIn("FRESH_HEALTHY_BASELINE_VERIFIED", self.stdout.getvalue())
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)

    def test_changed_service_uid_stops_before_mutation(self):
        drill = self.make_drill(VerifyingDrill)
        self.cluster.service["metadata"]["uid"] = "replacement-service"
        self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_changed_selector_stops_before_mutation(self):
        drill = self.make_drill(VerifyingDrill)
        self.cluster.service["spec"]["selector"] = {"different": "owner"}
        self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_existing_failure_evidence_is_preserved_without_mutation(self):
        evidence = self.directory / "failure-validation.txt"
        evidence.write_text("previous experiment evidence\n")
        self.assertNotEqual(self.execute(self.make_drill()), 0)
        self.assertEqual(evidence.read_text(), "previous experiment evidence\n")
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_missing_healthy_target_stops_before_mutation(self):
        self.cluster.target_count = 1
        self.assertNotEqual(self.execute(self.make_drill(VerifyingDrill)), 0)
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_missing_controlling_terminal_stops_before_mutation(self):
        def unavailable_tty():
            raise OSError("No controlling terminal")

        self.assertNotEqual(self.execute(self.make_drill(
            DRILL.Drill, tty_opener=unavailable_tty)), 0)
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_expired_lab_period_stops_before_mutation(self):
        expired = datetime(2026, 12, 6, tzinfo=timezone.utc)
        self.assertNotEqual(self.execute(self.make_drill(
            VerifyingDrill, now=lambda: expired)), 0)
        self.assertEqual(self.cluster.applied_selectors, [])

    def test_observation_timeout_restores(self):
        drill = self.make_drill()
        with patch.object(drill, "pause", side_effect=lambda: DRILL.Drill.pause(drill)), \
                patch.object(DRILL.select, "select", return_value=([], [], [])):
            self.assertEqual(self.execute(drill), 0)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)
        self.assertIn("OBSERVATION_TIMEOUT", self.stdout.getvalue())

    def test_observation_terminal_eof_restores(self):
        drill = self.make_drill()

        def empty_tty():
            drill.tty = io.StringIO("")

        with patch.object(drill, "open_tty", side_effect=empty_tty), \
                patch.object(drill, "pause", side_effect=lambda: DRILL.Drill.pause(drill)), \
                patch.object(DRILL.select, "select", side_effect=lambda streams, *_: (streams, [], [])):
            self.assertEqual(self.execute(drill), 0)
        self.assertEqual(self.cluster.service["spec"]["selector"], SELECTOR)

    def test_false_pod_readiness_gate_records_running_containers(self):
        drill = self.make_drill()
        with patch.object(drill, "observe", side_effect=lambda: DRILL.Drill.observe(drill)):
            self.assertEqual(self.execute(drill), 0)
        observed = json.loads((self.directory / "pods-during-failure.json").read_text())
        self.assertEqual(len(observed), 2)
        self.assertTrue(all(item["status"]["phase"] == "Running" for item in observed))
        self.assertIn('"Ready": "False"', self.stdout.getvalue())
        self.assertIn('"ContainersReady": "True"', self.stdout.getvalue())
        self.assertIn('"running": true', self.stdout.getvalue())
        self.assertIn("HTTP 503", self.stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
