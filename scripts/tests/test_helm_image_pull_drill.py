"""Offline approval, isolation and recovery tests for the Helm image-pull drill."""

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


SCRIPT = Path(__file__).resolve().parents[1] / "helm-image-pull-drill.py"
SPEC = importlib.util.spec_from_file_location("helm_image_pull_drill_under_test", SCRIPT)
DRILL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DRILL)
NOW = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)
EXPIRY = "2026-12-06T11:00:00Z"
GOOD_DIGEST = "sha256:" + "a" * 64
REPOSITORY = "753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app"
GOOD_IMAGE = REPOSITORY + "@" + GOOD_DIGEST
LABELS = {"app.kubernetes.io/component": "api",
          "app.kubernetes.io/instance": "users-posts-dev"}
CVES = ["CVE-2026-11111", "CVE-2026-22222"]


def document(kind, name, **fields):
    return {"apiVersion": "apps/v1" if kind == "Deployment" else "v1", "kind": kind,
            "metadata": {"name": name, "namespace": DRILL.NAMESPACE}, **fields}


def resource_map():
    resources = [
        document("PodDisruptionBudget", "users-posts-pdb", spec={"minAvailable": 1}),
        document("ConfigMap", "users-posts-config", data={"APP_ENV": "development"}),
        document("Service", "users-posts-svc", spec={"type": "ClusterIP", "selector": LABELS.copy()}),
        document("Deployment", "users-posts-api", spec={
            "replicas": 2, "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}},
            "template": {"metadata": {"labels": LABELS.copy()}, "spec": {
                "terminationGracePeriodSeconds": 90,
                "containers": [{"name": "api", "image": GOOD_IMAGE,
                                "lifecycle": {"preStop": {"exec": {"command": [
                                    "python", "-c", "import time; time.sleep(40)"]}}}}],
            }},
        }),
        document("Ingress", "users-posts-ingress"),
    ]
    resources[-1]["metadata"]["annotations"] = {
        DRILL.CIDR_KEY: "102.89.82.195/32", "alb.ingress.kubernetes.io/healthcheck-path": "/ready"}
    return {(item["apiVersion"], item["kind"], item["metadata"]["namespace"], item["metadata"]["name"]): item
            for item in resources}


def resource(resources, kind):
    return next(value for key, value in resources.items() if key[1] == kind)


def rendered(resources):
    return "\n---\n".join(json.dumps(value) for value in resources.values()) + "\n"


def manifest_versions():
    before = resource_map()
    protected = copy.deepcopy(before)
    resource(protected, "Ingress")["metadata"]["annotations"][DRILL.CIDR_KEY] = "102.88.110.123/32"
    bad = copy.deepcopy(protected)
    resource(bad, "Deployment")["spec"]["template"]["spec"]["containers"][0]["image"] = REPOSITORY + "@" + DRILL.BAD_DIGEST
    return before, protected, bad


def healthy_state():
    objects = resource_map()
    deployment = copy.deepcopy(resource(objects, "Deployment"))
    deployment["metadata"]["uid"] = "deployment-original"
    deployment["status"] = {"readyReplicas": 2, "availableReplicas": 2}
    pods = []
    for number in (1, 2):
        pods.append({
            "metadata": {"name": f"api-{number}", "uid": f"pod-{number}", "labels": LABELS.copy()},
            "spec": copy.deepcopy(deployment["spec"]["template"]["spec"]),
            "status": {"phase": "Running", "podIP": f"10.60.1.{number}",
                       "conditions": [{"type": "Ready", "status": "True"}],
                       "containerStatuses": [{"name": "api", "restartCount": 0, "state": {"running": {}}}]},
        })
    service, ingress = copy.deepcopy(resource(objects, "Service")), copy.deepcopy(resource(objects, "Ingress"))
    service["metadata"]["uid"] = "service-original"
    ingress["metadata"]["uid"] = "ingress-original"
    ingress["status"] = {"loadBalancer": {"ingress": [{"hostname": "test.eu-north-1.elb.amazonaws.com"}]}}
    arn = "arn:aws:elasticloadbalancing:eu-north-1:753833838884:targetgroup/test/1234567890abcdef"
    return {
        "release": {"version": 7, "info": {"status": "deployed"}},
        "values": {"deployment": {"enabled": True}, "migration": {"enabled": False},
                   "ingress": {"enabled": True, "inboundCidrs": ["102.89.82.195/32"]},
                   "autoscaling": {"enabled": False},
                   "image": {"repository": REPOSITORY, "digest": GOOD_DIGEST}},
        "deployment": deployment, "pods": pods,
        "service": service, "ingress": ingress,
        "bindings": [{"spec": {"serviceRef": {"name": "users-posts-svc", "port": 80},
                                "targetType": "ip", "targetGroupARN": arn}}],
        "slices": [{"endpoints": [{"addresses": [pod["status"]["podIP"]], "conditions": {"ready": True}}
                                  for pod in pods]}],
        "group": {"TargetGroupArn": arn, "TargetType": "ip", "HealthCheckPath": "/ready", "Matcher": {"HttpCode": "200"}},
        "targets": [{"Target": {"Id": pod["status"]["podIP"], "Port": 8000},
                     "TargetHealth": {"State": "healthy"}} for pod in pods],
        "manifest": rendered(objects), "history": [{"revision": 7, "status": "deployed"}],
        "current_ip": "102.88.110.123",
    }


class LifecycleCluster:
    """Simulate owned Helm revisions and Kubernetes objects without subprocesses."""

    def __init__(self, directory, records):
        self.directory = directory
        self.state = healthy_state()
        self.records = copy.deepcopy(records)
        self.release = {"version": 7, "info": {"status": "deployed"}, "config": self.state["values"],
                        "manifest": self.state["manifest"]}
        self.revisions = {7: {"config": copy.deepcopy(self.state["values"]), "manifest": self.state["manifest"]}}
        self.calls = []
        self.fail_after_upgrade_commit = False
        self.interrupt_alignment_after_commit = False
        self.fail_alignment_after_commit = False
        self.foreign_alignment_config = False
        self.fail_rollback = False
        self.change_database = False

    def __call__(self, command, **kwargs):
        command = list(map(str, command))
        self.calls.append(command)
        result = lambda value, code=0: subprocess.CompletedProcess(
            command, code, value if isinstance(value, str) else json.dumps(value), "")
        if command[0] == "helm":
            if "status" in command:
                return result(self.release)
            if "history" in command:
                return result([{"revision": self.release["version"], "status": self.release["info"]["status"]}])
            if "get" in command:
                if "--revision" in command:
                    revision = int(command[command.index("--revision") + 1])
                    return result(self.revisions[revision]["config"] if "values" in command
                                  else self.revisions[revision]["manifest"])
                return result(self.state["values"] if "values" in command else self.state["manifest"])
            if "upgrade" in command:
                failing = "--set-string" in command
                values = json.loads((self.directory / ("bad-values.json" if failing else "protected-values.json")).read_text())
                manifest = (self.directory / "protected-values-rendered.yaml").read_text()
                if failing:
                    manifest = manifest.replace(GOOD_IMAGE, REPOSITORY + "@" + DRILL.BAD_DIGEST)
                self.release = {"version": self.release["version"] + 1, "info": {"status": "failed" if failing else "deployed"},
                                "config": values, "manifest": manifest}
                if not failing:
                    self.state["values"] = values
                    self.state["manifest"] = (self.directory / "protected-values-rendered.yaml").read_text()
                    if self.foreign_alignment_config:
                        values["image"]["repository"] = "foreign-repository"
                    self.revisions[self.release["version"]] = {
                        "config": copy.deepcopy(values), "manifest": self.state["manifest"]}
                    if self.interrupt_alignment_after_commit:
                        self.release["info"]["status"] = "pending-upgrade"
                        signal.raise_signal(signal.SIGTERM)
                    if self.fail_alignment_after_commit or self.foreign_alignment_config:
                        self.release["info"]["status"] = "failed"
                        return result("simulated alignment response failure after commit", 1)
                else:
                    self.revisions[self.release["version"]] = {
                        "config": copy.deepcopy(values),
                        "manifest": (self.directory / "protected-values-rendered.yaml").read_text().replace(
                            GOOD_IMAGE, REPOSITORY + "@" + DRILL.BAD_DIGEST)}
                    bad = copy.deepcopy(self.state["pods"][0])
                    bad["metadata"].update(name="api-bad", uid="bad-pod")
                    bad["spec"]["containers"][0]["image"] = REPOSITORY + "@" + DRILL.BAD_DIGEST
                    bad["status"]["conditions"] = [{"type": "Ready", "status": "False"}]
                    bad["status"]["containerStatuses"][0]["state"] = {"waiting": {"reason": "ImagePullBackOff"}}
                    self.state["pods"].append(bad)
                    if self.fail_after_upgrade_commit:
                        self.release["info"]["status"] = "pending-upgrade"
                        raise subprocess.TimeoutExpired(command, 1)
                return result("simulated Helm result", 1 if failing else 0)
            if "rollback" in command:
                if self.fail_rollback:
                    return result("simulated rollback failure", 1)
                target = int(command[command.index("rollback") + 2])
                values = copy.deepcopy(self.revisions[target]["config"])
                self.release = {"version": self.release["version"] + 1, "info": {"status": "deployed"},
                                "config": values, "manifest": self.revisions[target]["manifest"]}
                self.state["values"] = values
                self.state["pods"] = [p for p in self.state["pods"] if p["metadata"]["uid"] != "bad-pod"]
                self.state["manifest"] = self.revisions[target]["manifest"]
                self.revisions[self.release["version"]] = {
                    "config": copy.deepcopy(values), "manifest": self.state["manifest"]}
                if self.change_database:
                    self.records["post"]["content"] = "Changed database content"
                return result("simulated rollback success")
        if command[0] == "kubectl":
            if "get" in command and "ingress" in command:
                return result(self.state["ingress"])
            if "get" in command and "deployment" in command:
                return result(self.state["deployment"])
            if "patch" in command and "ingress" in command:
                operations = json.loads(command[command.index("-p") + 1])
                for operation in operations:
                    if operation["op"] == "replace":
                        self.state["ingress"]["metadata"]["annotations"][DRILL.CIDR_KEY] = operation["value"]
                return result(self.state["ingress"])
            if "get" in command and "events" in command:
                return result({"items": []})
            if "describe" in command:
                return result("ImagePullBackOff: nonexistent digest")
            if "exec" in command:
                return result(self.records)
        if command[0] == "aws" and "describe-target-health" in command:
            return result({"TargetHealthDescriptions": copy.deepcopy(self.state["targets"])})
        raise AssertionError(f"Unexpected external command in offline lifecycle: {command}")


class LifecycleDrill(DRILL.HelmImagePullDrill):
    """Use real mutation/recovery orchestration with an in-memory cluster."""

    def open_tty(self):
        self.tty = io.StringIO("RECOVER\n")

    def validate_prepared(self):
        state = self.capture_state()
        self.original_pods = copy.deepcopy(state["pods"])
        return state

    def capture_state(self):
        state = copy.deepcopy(self.cluster.state)
        state["release"] = copy.deepcopy(self.cluster.release)
        return state

    def public_ip(self):
        return self.cluster.state["current_ip"]

    def pods(self):
        return copy.deepcopy(self.cluster.state["pods"])

    def verify_frontend(self):
        pass

    def fetch(self, path, label=None):
        values = {"/ready": {"status": "ready"},
                  "/openapi.json": {"info": {"version": self.cluster.records["version"]}},
                  "/users/": [self.cluster.records["user"]],
                  "/posts/users/4": [self.cluster.records["post"]]}
        return {"utc": self.now().isoformat(), "http_status": "200", "curl_exit": 0,
                "body": json.dumps(values[path]), "stderr": "", "path": path}

    def pause(self):
        pass


class HelmImagePullDrillTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "scripts").mkdir()
        self.kubeconfig = self.root / "kubeconfig"
        self.kubeconfig.write_text("{}")
        (self.root / "scripts/eks-target.json").write_text(json.dumps({
            "account_id": "753833838884", "region": "eu-north-1", "profile": "meeps-753833838884",
            "context": "users-posts-app-stockholm", "cluster_name": "meeps-eks-helm-dev-eks",
            "kubeconfig": "kubeconfig", "terraform_root": "terraform", "ca_file": "/mnt/rds-ca/ca.pem",
        }))
        self.directory = self.root / "attempt"
        self.directory.mkdir()
        self.bad_values = healthy_state()["values"]
        self.bad_values["image"]["digest"] = DRILL.BAD_DIGEST
        (self.directory / "bad-values.json").write_text(json.dumps(self.bad_values))
        (self.directory / "security.json").write_text(json.dumps({"findings": [{"name": name} for name in CVES]}))
        self.stdout = io.StringIO()
        self.records = {"version": "1.0.1", "user": {"id": 4, "name": "Lab user", "email": "lab@example.test"},
                        "post": {"id": 3, "user_id": 4, "title": "Lab post", "content": "Preserved synthetic content"}}
        records_path = self.root / ".git/day104-ingress/external/records.json"
        records_path.parent.mkdir(parents=True)
        records_path.write_text(json.dumps(self.records))
        environment = patch.dict(os.environ, {
            "AWS_REGION": "eu-north-1", "KUBECONFIG": str(self.kubeconfig), "MEEPS_EKS_AUTO_REFRESH": "1"})
        environment.start()
        self.addCleanup(environment.stop)

    def make_drill(self, cls=None, runner=None):
        def forbidden(command, **kwargs):
            raise AssertionError(f"Unexpected external command in offline test: {command}")

        drill = (cls or DRILL.HelmImagePullDrill)(self.root, directory=self.directory,
                                              runner=runner or forbidden, now=lambda: NOW)
        drill.prepared = {"good_image": GOOD_IMAGE}
        return drill

    def approval(self, drill, **changes):
        arguments = dict(approved_image=GOOD_IMAGE, review="Fresh exact-image restricted lab assessment",
                         accepted_cves=CVES, expires_utc=EXPIRY, security_approved=True)
        arguments.update(changes)
        return drill.verify_approval(**arguments)

    def make_lifecycle(self):
        state = healthy_state()
        for pod in state["pods"]:
            gate = "target-health.elbv2.k8s.aws/test"
            pod["spec"]["readinessGates"] = [{"conditionType": gate}]
            pod["status"]["conditions"].append({"type": gate, "status": "True"})
        before, protected, _ = manifest_versions()
        values = copy.deepcopy(state["values"])
        values["ingress"]["inboundCidrs"] = [state["current_ip"] + "/32"]
        bad_values = copy.deepcopy(values)
        bad_values["image"]["digest"] = DRILL.BAD_DIGEST
        for filename, value in {"protected-values.json": values, "bad-values.json": bad_values,
                                "baseline-state.json": state, "records-before.json": self.records}.items():
            (self.directory / filename).write_text(json.dumps(value))
        (self.directory / "protected-values-rendered.yaml").write_text(rendered(protected))
        override = self.root / "manifests/helm-values.json"
        override.parent.mkdir(exist_ok=True)
        override.write_text(json.dumps(state["values"]))
        (self.directory / "override-before.bytes").write_bytes(override.read_bytes())
        prepared = {"good_image": GOOD_IMAGE, "revision": 7, "public_ip": state["current_ip"],
                    "arn": state["group"]["TargetGroupArn"], "dns": "test.eu-north-1.elb.amazonaws.com",
                    "chart_file": "frozen.tgz", "needs_alignment": True}
        (self.directory / "prepared.json").write_text(json.dumps(prepared))
        cluster = LifecycleCluster(self.directory, self.records)
        cluster.state = state
        drill = self.make_drill(cls=LifecycleDrill, runner=cluster)
        drill.cluster = cluster
        return drill, cluster

    def execute(self, drill, **changes):
        arguments = dict(approved_image=GOOD_IMAGE, review="Fresh exact-image restricted lab assessment",
                         accepted_cves=CVES, expires_utc=EXPIRY, security_approved=True)
        arguments.update(changes)
        with redirect_stdout(self.stdout), patch.object(DRILL.time, "sleep", return_value=None):
            return drill.run(**arguments)

    def test_fresh_digest_specific_approval_records_exact_cves_and_expiry(self):
        drill = self.make_drill()
        result = self.approval(drill)
        self.assertEqual(result["image"], GOOD_IMAGE)
        self.assertEqual(result["accepted_cves"], CVES)
        self.assertEqual(drill.expiry, datetime(2026, 12, 6, 11, tzinfo=timezone.utc))

    def test_missing_or_wrong_digest_approval_and_placeholders_are_rejected(self):
        for changes in ({"security_approved": False}, {"approved_image": "another-image"},
                        {"review": ""}, {"review": "pending"}, {"review": "Accepted [insert CVEs]"}):
            with self.subTest(changes=changes), self.assertRaises(DRILL.DrillError):
                self.approval(self.make_drill(), **changes)

    def test_missing_or_extra_cve_acceptance_is_rejected(self):
        for accepted in ([], CVES[:1], CVES + ["CVE-2026-99999"]):
            with self.subTest(accepted=accepted), self.assertRaises(DRILL.DrillError):
                self.approval(self.make_drill(), accepted_cves=accepted)

    def test_expired_short_or_non_utc_expiry_is_rejected(self):
        for expiry in ("2026-12-05T23:59:00Z", "2026-12-06T10:20:00Z", "2026-12-06T11:00:00+01:00"):
            with self.subTest(expiry=expiry), self.assertRaises(DRILL.DrillError):
                self.approval(self.make_drill(), expires_utc=expiry)

    def test_manifest_changes_allow_only_operator_cidr_then_api_image(self):
        before, protected, bad = manifest_versions()
        DRILL.HelmImagePullDrill.check_manifest_diffs(before, protected, bad)
        self.assertNotEqual(resource(before, "Ingress")["metadata"]["annotations"][DRILL.CIDR_KEY],
                            resource(protected, "Ingress")["metadata"]["annotations"][DRILL.CIDR_KEY])

    def test_protected_baseline_cannot_change_pod_template(self):
        before, protected, bad = manifest_versions()
        resource(protected, "Deployment")["spec"]["template"]["metadata"]["annotations"] = {"checksum/config": "changed"}
        with self.assertRaisesRegex(DRILL.DrillError, "more than|template"):
            DRILL.HelmImagePullDrill.check_manifest_diffs(before, protected, bad)

    def test_invalid_upgrade_cannot_change_configuration_besides_image(self):
        before, protected, bad = manifest_versions()
        resource(bad, "ConfigMap")["data"]["APP_ENV"] = "other"
        with self.assertRaisesRegex(DRILL.DrillError, "more than the image"):
            DRILL.HelmImagePullDrill.check_manifest_diffs(before, protected, bad)

    def test_manifest_parser_rejects_duplicate_resources_jobs_and_hooks(self):
        service = document("Service", "users-posts-svc")
        hook = copy.deepcopy(service)
        hook["metadata"]["annotations"] = {"helm.sh/hook": "pre-upgrade"}
        for manifest in (json.dumps(service) + "\n---\n" + json.dumps(service),
                         json.dumps(document("Job", "migration")), json.dumps(hook)):
            with self.subTest(manifest=manifest), self.assertRaises(DRILL.DrillError):
                DRILL.manifests(manifest)

    def test_healthy_runtime_and_safe_rolling_strategy_are_accepted(self):
        self.assertEqual(self.make_drill().verify_state(healthy_state()), GOOD_IMAGE)

    def test_pending_release_or_unsafe_replica_strategy_blocks_baseline(self):
        changes = [
            lambda state: state["release"]["info"].update(status="pending-upgrade"),
            lambda state: state["deployment"]["spec"]["strategy"]["rollingUpdate"].update(maxUnavailable=1),
            lambda state: state["values"]["migration"].update(enabled=True),
            lambda state: state["group"]["Matcher"].update(HttpCode="200-499"),
        ]
        for change in changes:
            state = healthy_state()
            change(state)
            with self.subTest(state=state), self.assertRaises(DRILL.DrillError):
                self.make_drill().verify_state(state)

    def test_failed_and_owned_pending_upgrade_are_recoverable(self):
        drill = self.make_drill()
        drill.protected_revision = 8
        for status in ("failed", "pending-upgrade", "deployed"):
            with self.subTest(status=status):
                drill.verify_owned_release({"version": 9, "info": {"status": status},
                                            "config": copy.deepcopy(self.bad_values)})

    def test_concurrent_revision_or_foreign_digest_is_not_owned(self):
        drill = self.make_drill()
        drill.protected_revision = 8
        cases = [(10, "failed", DRILL.BAD_DIGEST), (9, "pending-rollback", DRILL.BAD_DIGEST),
                 (9, "failed", GOOD_DIGEST)]
        for revision, status, image_digest in cases:
            values = copy.deepcopy(self.bad_values)
            values["image"]["digest"] = image_digest
            with self.subTest(revision=revision, status=status), self.assertRaises(DRILL.DrillError):
                drill.verify_owned_release({"version": revision, "info": {"status": status},
                                            "config": values})
        for change in (lambda values: values["image"].update(repository="another-repository"),
                       lambda values: values["migration"].update(enabled=True)):
            values = copy.deepcopy(self.bad_values)
            change(values)
            with self.subTest(values=values), self.assertRaises(DRILL.DrillError):
                drill.verify_owned_release({"version": 9, "info": {"status": "failed"}, "config": values})

    def test_exact_day104_records_are_required_from_both_original_pods(self):
        responses = [copy.deepcopy(self.records), copy.deepcopy(self.records)]

        def records_runner(command, **kwargs):
            if command[0] != "kubectl" or "exec" not in command:
                raise AssertionError(f"Unexpected command: {command}")
            number = int(command[command.index("exec") + 1].rsplit("-", 1)[-1])
            return subprocess.CompletedProcess(command, 0, json.dumps(responses[number - 1]), "")

        drill = self.make_drill(runner=records_runner)
        self.assertEqual(drill.capture_records_local(healthy_state()["pods"]), self.records)
        for changed_pod in (0, 1):
            responses = [copy.deepcopy(self.records), copy.deepcopy(self.records)]
            responses[changed_pod]["post"]["content"] = "Unexpected modification"
            with self.subTest(changed_pod=changed_pod), self.assertRaisesRegex(DRILL.DrillError, "exact saved"):
                drill.capture_records_local(healthy_state()["pods"])

    def test_complete_drill_aligns_cidr_then_pauses_before_explicit_rollback(self):
        drill, cluster = self.make_lifecycle()
        observed = []

        def actual_pause():
            observed.append((cluster.release["version"], cluster.release["info"]["status"]))
            DRILL.HelmImagePullDrill.pause(drill)

        with patch.object(drill, "pause", side_effect=actual_pause), \
                patch.object(DRILL.select, "select", side_effect=lambda streams, *_: (streams, [], [])):
            self.assertEqual(self.execute(drill), 0)
        self.assertEqual(observed, [(9, "failed")])
        self.assertEqual(cluster.release["version"], 10)
        self.assertEqual(cluster.release["config"]["image"]["digest"], GOOD_DIGEST)
        self.assertEqual(cluster.release["config"]["ingress"]["inboundCidrs"], ["102.88.110.123/32"])
        self.assertEqual({p["metadata"]["uid"] for p in cluster.state["pods"]}, {"pod-1", "pod-2"})
        self.assertIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_ambiguous_upgrade_commits_owned_pending_revision_then_recovers(self):
        drill, cluster = self.make_lifecycle()
        cluster.fail_after_upgrade_commit = True
        self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(cluster.release["version"], 10)
        self.assertEqual(cluster.release["config"]["image"]["digest"], GOOD_DIGEST)
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_actual_sigterm_during_observation_restores_release_and_handler(self):
        drill, cluster = self.make_lifecycle()
        previous = signal.getsignal(signal.SIGTERM)
        with patch.object(drill, "pause", side_effect=lambda: signal.raise_signal(signal.SIGTERM)):
            self.assertEqual(self.execute(drill), 143)
        self.assertEqual(cluster.release["config"]["image"]["digest"], GOOD_DIGEST)
        self.assertEqual(signal.getsignal(signal.SIGTERM), previous)
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_failed_explicit_rollback_cannot_report_drill_passed(self):
        drill, cluster = self.make_lifecycle()
        cluster.fail_rollback = True
        self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(cluster.release["version"], 9)
        self.assertNotIn("HELM_ROLLBACK_RECOVERY_PASSED", self.stdout.getvalue())
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_database_change_after_successful_rollback_blocks_complete_pass(self):
        drill, cluster = self.make_lifecycle()
        cluster.change_database = True
        self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(cluster.release["config"]["image"]["digest"], GOOD_DIGEST)
        self.assertIn("HELM_ROLLBACK_RECOVERY_PASSED", self.stdout.getvalue())
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_run_without_approval_stops_before_tty_and_mutation(self):
        drill, cluster = self.make_lifecycle()
        with patch.object(drill, "open_tty") as terminal:
            self.assertNotEqual(self.execute(drill, security_approved=False), 0)
        terminal.assert_not_called()
        self.assertEqual(cluster.calls, [])

    def test_missing_tty_stops_before_access_repair_or_helm_upgrade(self):
        drill, cluster = self.make_lifecycle()
        with patch.object(drill, "open_tty", side_effect=OSError("No controlling terminal")):
            self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(cluster.calls, [])

    def test_sigterm_after_alignment_commit_recovers_to_that_current_cidr_revision(self):
        drill, cluster = self.make_lifecycle()
        cluster.interrupt_alignment_after_commit = True
        previous = signal.getsignal(signal.SIGTERM)
        self.assertEqual(self.execute(drill), 143)
        self.assertEqual(signal.getsignal(signal.SIGTERM), previous)
        rollbacks = [command for command in cluster.calls if command[:2] == ["helm", "rollback"]]
        self.assertEqual([command[3] for command in rollbacks], ["8"])
        self.assertEqual(cluster.release["version"], 9)
        self.assertEqual(cluster.release["info"]["status"], "deployed")
        self.assertEqual(cluster.release["config"]["ingress"]["inboundCidrs"], ["102.88.110.123/32"])
        self.assertFalse(any("--set-string" in command for command in cluster.calls))
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_failed_alignment_commit_recovers_without_starting_invalid_image(self):
        drill, cluster = self.make_lifecycle()
        cluster.fail_alignment_after_commit = True
        self.assertNotEqual(self.execute(drill), 0)
        rollbacks = [command for command in cluster.calls if command[:2] == ["helm", "rollback"]]
        self.assertEqual([command[3] for command in rollbacks], ["8"])
        self.assertEqual(cluster.release["version"], 9)
        self.assertEqual(cluster.release["info"]["status"], "deployed")
        self.assertEqual(cluster.release["config"]["image"]["digest"], GOOD_DIGEST)
        self.assertEqual(cluster.release["config"]["ingress"]["inboundCidrs"], ["102.88.110.123/32"])
        self.assertFalse(any("--set-string" in command for command in cluster.calls))
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())

    def test_foreign_alignment_configuration_is_preserved_without_rollback(self):
        drill, cluster = self.make_lifecycle()
        cluster.foreign_alignment_config = True
        self.assertNotEqual(self.execute(drill), 0)
        self.assertEqual(cluster.release["version"], 8)
        self.assertEqual(cluster.release["config"]["image"]["repository"], "foreign-repository")
        self.assertFalse(any(command[:2] == ["helm", "rollback"] for command in cluster.calls))
        self.assertFalse(any("--set-string" in command for command in cluster.calls))
        self.assertNotIn("HELM_IMAGE_FAILURE_DRILL_PASSED", self.stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
