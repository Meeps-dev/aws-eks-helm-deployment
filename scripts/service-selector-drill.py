#!/usr/bin/env python3
"""Observe a development Service selector failure, then restore its saved selector."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time


ACCOUNT = "753833838884"
REGION = "eu-north-1"
CONTEXT = "users-posts-app-stockholm"
NAMESPACE = "meeps-dev"
SERVICE = "users-posts-svc"
COMPONENT = "app.kubernetes.io/component"
POD_SELECTOR = "app.kubernetes.io/instance=users-posts-dev,app.kubernetes.io/component=api"
EXPIRY = datetime(2026, 12, 5, 23, 59, tzinfo=timezone.utc)


class DrillError(RuntimeError):
    pass


class DrillInterrupted(DrillError):
    def __init__(self, signum):
        super().__init__(f"Interrupted by signal {signum}; restoring the selector")
        self.exit_code = 128 + signum


class RecoveryRefused(DrillError):
    pass


def require(condition, message):
    if not condition:
        raise DrillError(message)


class Drill:
    ENDPOINT_SECONDS = 60
    TARGET_SECONDS = 120
    PAUSE_SECONDS = 300
    POLL_SECONDS = 3

    def __init__(self, root, directory=None, runner=None, tty_opener=None, now=None):
        self.root = Path(root).resolve()
        self.runner = runner or subprocess.run
        self.tty_opener = tty_opener or (lambda: open("/dev/tty", "r", encoding="utf-8"))
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.environment = os.environ.copy()
        self.environment.setdefault("MEEPS_EKS_AUTO_REFRESH", "1")
        self.environment.update(AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off")
        self.target = json.loads((self.root / "scripts/eks-target.json").read_text())
        self.kubeconfig = (self.root / self.target["kubeconfig"]).resolve()
        self.directory = Path(directory) if directory is not None else Path(
            self.command(["git", "rev-parse", "--absolute-git-dir"]).stdout.strip()
        ) / "day105/service-selector"
        self.original = self.read("original-selector.json")
        require(isinstance(self.original, dict) and self.original.get(COMPONENT) == "api",
                "Saved original selector must select the API component")
        saved_service = self.read("service-before.json")
        require(saved_service["spec"]["selector"] == self.original, "Saved Service and selector disagree")
        self.service_uid = saved_service["metadata"]["uid"]
        self.saved_pods = self.read("pods-before.json")["items"]
        self.arn = (self.directory / "target-group-arn.txt").read_text().strip()
        self.dns = (self.directory / "alb-dns.txt").read_text().strip()
        require(self.arn.startswith(f"arn:aws:elasticloadbalancing:{REGION}:{ACCOUNT}:targetgroup/")
                and self.dns.endswith(f".{REGION}.elb.amazonaws.com"), "Invalid saved AWS destination")
        self.broken = {**self.original, COMPONENT: "intentional-selector-failure"}
        self.mutation_possible = False
        self.log_file = None
        self.tty = None
        self.evidence_error = False

    def read(self, name):
        return json.loads((self.directory / name).read_text())

    def save(self, name, value):
        path = self.directory / name
        with path.open("w", encoding="utf-8") as stream:
            os.chmod(path, 0o600)
            json.dump(value, stream, indent=2)
            stream.write("\n")

    def log(self, message):
        if self.log_file is not None:
            try:
                self.log_file.write(str(message) + "\n")
                self.log_file.flush()
            except (OSError, ValueError):
                self.evidence_error = True
        try:
            print(message, flush=True)
        except (BrokenPipeError, OSError):
            pass  # A closed terminal output must never prevent restoration.

    def command(self, command, timeout=35, check=True):
        # The access shim can finish a Terraform endpoint refresh before kubectl.
        # Give that repair time to finish instead of killing its parent midway.
        if command[0] == "kubectl" and self.environment.get("MEEPS_EKS_AUTO_REFRESH") == "1":
            timeout = max(timeout, 900)
        result = self.runner(command, cwd=self.root, env=self.environment,
                             capture_output=True, text=True, timeout=timeout)
        if check and result.returncode:
            detail = result.stderr.strip()[:1500]
            raise DrillError(f"{command[0]} command failed (exit {result.returncode}): {detail}")
        return result

    def json_command(self, command, timeout=35):
        return json.loads(self.command(command, timeout=timeout).stdout)

    def kube(self, *arguments):
        return ["kubectl", "--kubeconfig", str(self.kubeconfig), "--context", CONTEXT,
                "--request-timeout=60s", *arguments]

    def aws(self, *arguments):
        return ["aws", *arguments, "--profile", self.target["profile"], "--region", REGION,
                "--output", "json", "--no-cli-pager", "--cli-connect-timeout", "5",
                "--cli-read-timeout", "10"]

    def service(self):
        return self.json_command(self.kube("get", "service", SERVICE, "-n", NAMESPACE, "-o", "json"))

    def pods(self):
        return self.json_command(self.kube("get", "pods", "-n", NAMESPACE,
                                          "-l", POD_SELECTOR, "-o", "json"))["items"]

    def slices(self, timeout=35):
        return self.json_command(self.kube("get", "endpointslices", "-n", NAMESPACE,
            "-l", f"kubernetes.io/service-name={SERVICE}", "-o", "json"), timeout=timeout)["items"]

    def targets(self, timeout=35):
        return self.json_command(self.aws("elbv2", "describe-target-health",
            "--target-group-arn", self.arn), timeout=timeout)["TargetHealthDescriptions"]

    def request(self, name):
        result = self.command(["curl", "--disable", "-4sS", "--noproxy", "*", "--connect-timeout", "5",
            "--max-time", "10", "-w", "\n%{http_code}", f"http://{self.dns}/ready"],
            timeout=15, check=False)
        body, _, status = result.stdout.rpartition("\n")
        observation = {"http_status": status.strip() or "000", "curl_exit": result.returncode,
                       "body": body, "stderr": result.stderr}
        self.save(name, observation)
        return observation

    def open_tty(self):
        self.tty = self.tty_opener()
        require(os.isatty(self.tty.fileno()), "A controlling terminal is required before mutation")

    def verify_baseline(self):
        require(self.now() < EXPIRY, "Recorded lab exception period has expired; no failure introduced")
        require(self.target["account_id"] == ACCOUNT and self.target["region"] == REGION
                and self.target["context"] == CONTEXT, "Tracked destination is not this development lab")
        require(os.environ.get("AWS_REGION") == REGION
                and Path(os.environ.get("KUBECONFIG", "")).resolve() == self.kubeconfig,
                "Source scripts/load-eks-context.sh in this terminal first")
        identity = self.json_command(self.aws("sts", "get-caller-identity"))
        require(identity.get("Account") == ACCOUNT, "AWS caller account differs from the saved lab")
        current = self.command(self.kube("config", "current-context")).stdout.strip()
        config = self.json_command(self.kube("config", "view", "--minify", "-o", "json"))
        cluster_arn = f"arn:aws:eks:{REGION}:{ACCOUNT}:cluster/{self.target['cluster_name']}"
        require(current == CONTEXT and len(config.get("clusters", [])) == 1
                and config["clusters"][0]["name"] == cluster_arn
                and config["contexts"][0]["context"]["cluster"] == cluster_arn,
                "Configured kubeconfig does not identify the expected context and cluster")
        service = self.service()
        require(service["metadata"]["uid"] == self.service_uid
                and service["spec"]["selector"] == self.original, "Live Service differs from saved baseline")
        pods, slices, targets = self.pods(), self.slices(), self.targets()
        baseline = {p["metadata"]["uid"]: p["status"]["podIP"] for p in self.saved_pods}
        current = {p["metadata"]["uid"]: p["status"].get("podIP") for p in pods}
        require(len(pods) == len(baseline) == 2 and current == baseline
                and len(set(current.values())) == 2 and None not in current.values(),
                "Expected the same two API Pods and IPs as the saved baseline")
        for pod in pods:
            require(not pod["metadata"].get("deletionTimestamp") and pod["status"]["phase"] == "Running"
                and any(c["type"] == "Ready" and c["status"] == "True"
                        for c in pod["status"].get("conditions", []))
                and all(pod["metadata"]["labels"].get(k) == v for k, v in self.original.items()),
                "Both API Pods must be Ready and match the saved selector")
        endpoints = {a for s in slices for e in s.get("endpoints", [])
                     if e.get("conditions", {}).get("ready") is True for a in e["addresses"]}
        healthy = {(t["Target"]["Id"], t["Target"]["Port"]) for t in targets
                   if t["TargetHealth"]["State"] == "healthy"}
        require(endpoints == set(current.values()) and len(targets) == 2
                and healthy == {(ip, 8000) for ip in current.values()},
                "Ready endpoints and two healthy IP:8000 targets must match the baseline Pods")
        bindings = self.json_command(self.kube("get", "targetgroupbinding", "-n", NAMESPACE,
                                              "-o", "json"))["items"]
        bindings = [b["spec"] for b in bindings if b["spec"]["serviceRef"]["name"] == SERVICE]
        require(len(bindings) == 1 and bindings[0]["targetType"] == "ip"
                and bindings[0]["targetGroupARN"] == self.arn, "TargetGroupBinding changed")
        ingress = self.json_command(self.kube("get", "ingress", "users-posts-ingress", "-n", NAMESPACE,
                                             "-o", "json"))
        require(ingress["status"]["loadBalancer"]["ingress"][0]["hostname"] == self.dns, "ALB DNS changed")
        ready = self.request("ready-immediately-before-failure.json")
        require(ready["curl_exit"] == 0 and ready["http_status"] == "200"
                and json.loads(ready["body"]) == {"status": "ready"}, "External application baseline failed")
        self.save("pre-failure-snapshot.json", {"service": service, "pods": pods,
                  "endpointslices": slices, "targets": targets, "bindings": bindings, "ingress": ingress})
        self.log("FRESH_HEALTHY_BASELINE_VERIFIED")

    def patch(self, expected, value, component_only=False):
        patch = [{"op": "test", "path": "/metadata/uid", "value": self.service_uid},
                 {"op": "test", "path": "/spec/selector", "value": expected},
                 {"op": "replace", "path": "/spec/selector/app.kubernetes.io~1component"
                  if component_only else "/spec/selector",
                  "value": value[COMPONENT] if component_only else value}]
        self.command(self.kube("patch", "service", SERVICE, "-n", NAMESPACE,
                               "--type=json", "-p", json.dumps(patch)), timeout=25)

    def break_service(self):
        require(self.now() < EXPIRY - timedelta(minutes=15),
                "Less than 15 minutes remain before lab expiry; no failure introduced")
        self.log("=== INTRODUCING INTENTIONAL SELECTOR FAILURE ===")
        self.mutation_possible = True  # A failed/timed-out request may still commit remotely.
        self.patch(self.original, self.broken, component_only=True)

    def pod_observation(self):
        pods = self.pods()
        self.save("pods-during-failure.json", pods)
        for p in pods:
            self.log(json.dumps({"pod": p["metadata"]["name"], "phase": p["status"]["phase"],
                "conditions": {c["type"]: c["status"] for c in p["status"].get("conditions", [])},
                "readiness_gates": p["spec"].get("readinessGates", []),
                "containers": [{"name": c["name"], "running": "running" in c.get("state", {}),
                    "ready": c.get("ready"), "restarts": c.get("restartCount")}
                    for c in p["status"].get("containerStatuses", [])]}))

    def observe(self):
        service = self.service()
        self.save("service-during-failure.json", service)
        require(service["metadata"]["uid"] == self.service_uid
                and service["spec"]["selector"] == self.broken, "Broken selector was not observed")
        self.log("BROKEN_SERVICE_SELECTOR: " + json.dumps(service["spec"]["selector"]))
        deadline = time.monotonic() + self.ENDPOINT_SECONDS
        while True:
            slices = self.slices(timeout=max(0.1, min(35, deadline - time.monotonic())))
            if not any(s.get("endpoints", []) for s in slices):
                break
            require(time.monotonic() < deadline, "Endpoint removal was not observed within 60 seconds")
            time.sleep(min(self.POLL_SECONDS, max(0, deadline - time.monotonic())))
        self.save("empty-endpointslices.json", slices)
        self.log("SERVICE_ENDPOINTS: 0\nSELECTOR_MISMATCH_CONFIRMED")
        deadline = time.monotonic() + self.TARGET_SECONDS
        while True:
            targets = self.targets(timeout=max(0.1, min(35, deadline - time.monotonic())))
            self.save("targets-during-failure.json", targets)
            self.log("ALB_TARGETS: " + json.dumps(targets))
            if not targets:
                self.log("ALB_REGISTERED_TARGETS: 0")
                break
            if time.monotonic() >= deadline:
                self.log("ALB_DEREGISTRATION_NOT_COMPLETED_WITHIN_WINDOW")
                break
            time.sleep(min(self.POLL_SECONDS, max(0, deadline - time.monotonic())))
        self.pod_observation()
        response = self.request("external-during-failure.json")
        self.log("EXTERNAL_RESPONSE: " + json.dumps(response))
        self.log(f"HTTP {response['http_status']} (curl exit {response['curl_exit']})")

    def pause(self):
        self.log("Inspect the failure in Terminal 2. Type RECOVER here to restore; automatic restore in 300 seconds.")
        deadline = min(time.monotonic() + self.PAUSE_SECONDS,
                       time.monotonic() + max(0, (EXPIRY - self.now()).total_seconds()))
        while time.monotonic() < deadline:
            readable, _, _ = select.select([self.tty], [], [], max(0, deadline - time.monotonic()))
            if not readable:
                break
            line = self.tty.readline()
            if not line or line.strip() == "RECOVER":
                return
            self.log("Type RECOVER to restore, or wait for automatic restoration.")
        self.log("OBSERVATION_TIMEOUT: restoring now")

    def restore(self):
        for attempt in range(2):
            try:
                self.restore_once()
                return
            except RecoveryRefused:
                raise
            except (DrillError, subprocess.SubprocessError, OSError, ValueError):
                if attempt:
                    raise
                self.log("RETRYING_SELECTOR_RESTORATION")
                time.sleep(1)

    def restore_once(self):
        service = self.service()
        if service["metadata"]["uid"] != self.service_uid:
            raise RecoveryRefused("Recovery refused: Service UID changed")
        selector = service["spec"]["selector"]
        if selector not in (self.original, self.broken):
            raise RecoveryRefused("Recovery refused: unrelated selector change")
        if selector != self.original:
            self.patch(self.broken, self.original)
        service = self.service()
        require(service["metadata"]["uid"] == self.service_uid
                and service["spec"]["selector"] == self.original, "Original selector restoration not verified")
        self.mutation_possible = False
        self.log("SERVICE_SELECTOR_RESTORED")
        try:
            self.save("service-after-restore.json", service)
        except OSError:
            self.evidence_error = True
            self.log("EVIDENCE_WRITE_FAILED: selector is restored; recovery snapshot could not be saved")

    def run(self):
        status, previous = 0, {}
        try:
            require(not (self.directory / "failure-validation.txt").exists(), "Failure evidence already exists; refusing to overwrite")
            self.open_tty()
            self.verify_baseline()
            self.log_file = (self.directory / "failure-validation.txt").open("x", encoding="utf-8")
            os.chmod(self.directory / "failure-validation.txt", 0o600)
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous[sig] = signal.getsignal(sig)
                signal.signal(sig, lambda number, frame: (_ for _ in ()).throw(DrillInterrupted(number)))
            self.break_service()
            self.observe()
            self.pause()
        except (Exception, KeyboardInterrupt) as exc:
            status = getattr(exc, "exit_code", 130 if isinstance(exc, KeyboardInterrupt) else 1)
            self.log(f"STOP: {exc}")
        finally:
            if self.mutation_possible:
                for sig in (signal.SIGINT, signal.SIGTERM):
                    signal.signal(sig, signal.SIG_IGN)
                try:
                    self.restore()
                except Exception as exc:
                    status = 1
                    try:
                        self.save("recovery-error.json", {"error": str(exc), "selector_file": str(self.directory / "original-selector.json")})
                    except OSError:
                        self.evidence_error = True
                    self.log(f"RECOVERY_FAILED: {exc}; use the saved original-selector.json for emergency recovery")
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            if self.tty is not None:
                self.tty.close()
            if self.log_file is not None:
                try:
                    self.log_file.close()
                except OSError:
                    self.evidence_error = True
        return status or int(self.evidence_error)


def main():
    os.umask(0o077)
    try:
        return Drill(Path(__file__).resolve().parents[1]).run()
    except (Exception, KeyboardInterrupt) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
