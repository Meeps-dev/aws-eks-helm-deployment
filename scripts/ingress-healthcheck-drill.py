#!/usr/bin/env python3
"""Observe an invalid Ingress health check and restore the approved lab baseline."""

import argparse
from datetime import timedelta
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time


_spec = importlib.util.spec_from_file_location(
    "_ingress_drill_base", Path(__file__).with_name("service-selector-drill.py"))
BASE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(BASE)
DrillError, RecoveryRefused = BASE.DrillError, BASE.RecoveryRefused
require = BASE.require
ANNOTATION = "alb.ingress.kubernetes.io/healthcheck-path"
ORIGINAL_PATH = "/ready"
BROKEN_PATH = "/invalid-health-check"
INGRESS = "users-posts-ingress"


class IngressDrill(BASE.Drill):
    TARGET_SECONDS = 180
    RECOVERY_SECONDS = 180
    EXTERNAL_SECONDS = 90
    POLL_SECONDS = 5

    def __init__(self, root, directory=None, selector_directory=None, runner=None,
                 tty_opener=None, now=None, security_approved=False):
        super().__init__(root, directory=selector_directory, runner=runner,
                         tty_opener=tty_opener, now=now)
        self.selector_directory = self.directory
        self.attempt_directory = Path(directory) if directory is not None else None
        self.security_approved = security_approved
        self.ingress_uid = None
        self.baseline_pods = None
        self.expected_targets = None

    def ingress(self):
        return self.json_command(self.kube("get", "ingress", INGRESS,
                                           "-n", BASE.NAMESPACE, "-o", "json"))

    def target_group(self, timeout=35):
        groups = self.json_command(self.aws("elbv2", "describe-target-groups",
            "--target-group-arns", self.arn), timeout=timeout)["TargetGroups"]
        require(len(groups) == 1 and groups[0]["TargetGroupArn"] == self.arn,
                "Expected exactly the saved target group")
        return groups[0]

    @staticmethod
    def identities(targets):
        return {(t["Target"]["Id"], t["Target"]["Port"]) for t in targets}

    @staticmethod
    def fingerprint(pods):
        return {p["metadata"]["uid"]: {
            "ip": p["status"]["podIP"],
            "images": sorted((c["name"], c["image"]) for c in p["spec"]["containers"]),
            "restarts": sorted((c["name"], c["restartCount"])
                               for c in p["status"]["containerStatuses"]),
        } for p in pods}

    def preserved(self, pods):
        require(len(pods) == 2 and self.fingerprint(pods) == self.fingerprint(self.baseline_pods),
                "API Pod identities, addresses, images or restart counts changed")
        require(all(not p["metadata"].get("deletionTimestamp") and p["status"]["phase"] == "Running"
                and all("running" in c.get("state", {}) for c in p["status"]["containerStatuses"])
                for p in pods), "Both original API containers must remain running")

    @staticmethod
    def ready(pod):
        return any(c["type"] == "Ready" and c["status"] == "True"
                   for c in pod["status"].get("conditions", []))

    @staticmethod
    def successful(response):
        try:
            return (response["curl_exit"] == 0 and response["http_status"] == "200"
                    and json.loads(response["body"]) == {"status": "ready"})
        except (ValueError, TypeError):
            return False

    def verify_baseline(self):
        require(self.security_approved, "Explicit current-image security acknowledgement is required")
        require(self.now() + timedelta(minutes=20) < BASE.EXPIRY,
                "Fewer than 20 minutes remain before the recorded lab exception expires")
        super().verify_baseline()
        initial, service = self.ingress(), self.service()
        annotations = initial["metadata"]["annotations"]
        require(annotations.get(ANNOTATION) == ORIGINAL_PATH, "Original Ingress health check must be /ready")
        require(ANNOTATION not in service["metadata"].get("annotations", {}),
                "Service overrides the Ingress health-check path")
        group = self.target_group()
        require(group["HealthCheckPath"] == ORIGINAL_PATH and group["Matcher"]["HttpCode"] == "200"
                and group["TargetType"] == "ip", "Target group must use /ready, matcher 200 and IP targets")
        public_ip = self.command(["curl", "--disable", "-4fsS", "--noproxy", "*",
            "--connect-timeout", "5", "--max-time", "15", "https://checkip.amazonaws.com"], timeout=20).stdout.strip()
        require(ipaddress.IPv4Address(public_ip).is_global
                and annotations.get("alb.ingress.kubernetes.io/inbound-cidrs") == public_ip + "/32",
                "ALB operator CIDR differs from the current public IPv4 address")
        self.ingress_uid = initial["metadata"]["uid"]
        self.baseline_pods = self.pods()
        require(self.fingerprint(self.baseline_pods) == self.fingerprint(self.saved_pods),
                "Pod image or identity differs from the preserved Checkpoint 1 baseline")
        self.preserved(self.baseline_pods)
        self.expected_targets = {(p["status"]["podIP"], 8000) for p in self.baseline_pods}
        self.save("ingress-before.json", initial)
        self.save("pods-before.json", self.baseline_pods)
        self.save("target-group-before.json", group)
        self.save("security-acknowledgement.json", {
            "caller_supplied_flag": "--security-approved", "recorded_utc": self.now().isoformat(),
            "pod_images": sorted({c["image"] for p in self.baseline_pods for c in p["spec"]["containers"]}),
            "scope": "Caller acknowledgement only; not an independent CVE assessment or exception extension",
        })
        script = ("import urllib.request,urllib.error\n"
                  "opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))\n"
                  f"try:\n print(opener.open('http://127.0.0.1:8000{BROKEN_PATH}',timeout=5).status)\n"
                  "except urllib.error.HTTPError as e:\n print(e.code)\n")
        for pod in self.baseline_pods:
            status = self.command(self.kube("exec", pod["metadata"]["name"], "-n", BASE.NAMESPACE,
                "-c", "api", "--", "python", "-c", script)).stdout.strip()
            require(status == "404", "Invalid health-check path must return 404 on both API Pods")
        self.log("INVALID_HEALTHCHECK_ENDPOINT_RETURNS_404")
        self.log("CALLER_SECURITY_ACKNOWLEDGEMENT_RECORDED; independent security assessment remains caller-owned")
        self.log("HEALTHY_BASELINE_VERIFIED")

    def patch_path(self, expected, value):
        path = "/metadata/annotations/alb.ingress.kubernetes.io~1healthcheck-path"
        operations = [{"op": "test", "path": "/metadata/uid", "value": self.ingress_uid},
                      {"op": "test", "path": path, "value": expected},
                      {"op": "replace", "path": path, "value": value}]
        self.command(self.kube("patch", "ingress", INGRESS, "-n", BASE.NAMESPACE,
                               "--type=json", "-p", json.dumps(operations)), timeout=25)

    def break_ingress(self):
        require(self.security_approved and self.now() + timedelta(minutes=20) < BASE.EXPIRY,
                "Current-image acknowledgement and 20 minutes of approved lab time are required")
        self.log("=== INTRODUCING INVALID HEALTH-CHECK PATH ===")
        self.mutation_possible = True
        self.patch_path(ORIGINAL_PATH, BROKEN_PATH)

    def observe_targets(self, label, path, state):
        deadline = time.monotonic() + self.TARGET_SECONDS
        while True:
            remaining = max(0.1, min(35, deadline - time.monotonic()))
            group, targets = self.target_group(timeout=remaining), self.targets(timeout=remaining)
            self.save(f"{label}-target-group.json", group)
            self.save(f"{label}-target-health.json", targets)
            self.log(f"{label.upper()}_PATH: {group['HealthCheckPath']} TARGETS: " + json.dumps(targets))
            require(group["Matcher"]["HttpCode"] == "200", "Health-check success matcher changed")
            require(len(targets) == 2 and self.identities(targets) == self.expected_targets,
                    "Target registration changed; expected the same two IP:8000 targets")
            if group["HealthCheckPath"] == path and all(t["TargetHealth"]["State"] == state for t in targets):
                return targets
            require(time.monotonic() < deadline, f"Expected {label} target state was not observed")
            time.sleep(min(self.POLL_SECONDS, max(0, deadline - time.monotonic())))

    def observe(self):
        targets = self.observe_targets("broken", BROKEN_PATH, "unhealthy")
        require(all(t["TargetHealth"].get("Reason") == "Target.ResponseCodeMismatch"
                and re.search(r"\b404\b", t["TargetHealth"].get("Description", "")) for t in targets),
                "Expected response-code mismatch with 404 descriptions on both targets")
        self.log("HEALTHCHECK_RESPONSE_CODE_MISMATCH_CONFIRMED")
        current = self.ingress()
        self.save("ingress-broken.json", current)
        require(current["metadata"]["uid"] == self.ingress_uid
                and current["metadata"]["annotations"].get(ANNOTATION) == BROKEN_PATH,
                "Invalid Ingress annotation was not observed")
        self.save("endpoints-broken.json", self.slices())
        self.pod_observation()
        self.preserved(self.pods())  # Readiness gates may change while containers remain running.
        response = self.request("external-during-failure.json")
        self.log("EXTERNAL_READY_OBSERVATION: " + json.dumps(response))
        self.log("FAIL_OPEN_ROUTING_OBSERVED" if self.successful(response)
                 else "EXTERNAL_REQUEST_UNSUCCESSFUL_DURING_FAILURE")
        self.diagnostics("failure")

    def restore_once(self):
        current = self.ingress()
        if current["metadata"]["uid"] != self.ingress_uid:
            raise RecoveryRefused("Recovery refused: Ingress UID changed")
        path = current["metadata"]["annotations"].get(ANNOTATION)
        if path not in (ORIGINAL_PATH, BROKEN_PATH):
            raise RecoveryRefused("Recovery refused: unrelated health-check path change")
        if path != ORIGINAL_PATH:
            self.patch_path(BROKEN_PATH, ORIGINAL_PATH)
        current = self.ingress()
        require(current["metadata"]["uid"] == self.ingress_uid
                and current["metadata"]["annotations"].get(ANNOTATION) == ORIGINAL_PATH,
                "Original Ingress annotation restoration was not verified")
        # Configuration is restored even if subsequent AWS health verification fails.
        self.mutation_possible = False
        self.log("ORIGINAL_HEALTHCHECK_PATH_RESTORED")
        try:
            self.save("ingress-restored.json", current)
        except OSError:
            self.evidence_error = True
            self.log("EVIDENCE_WRITE_FAILED: restored Ingress snapshot could not be saved")
        self.observe_targets("restored", ORIGINAL_PATH, "healthy")
        self.log("HEALTHY_ALB_TARGETS: 2/2")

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
                self.log("RETRYING_HEALTHCHECK_RESTORATION")
                time.sleep(1)

    def verify_recovery(self):
        deadline = time.monotonic() + self.RECOVERY_SECONDS
        while True:
            pods, slices = self.pods(), self.slices()
            self.preserved(pods)
            addresses = {a for s in slices for e in s.get("endpoints", [])
                         if e.get("conditions", {}).get("ready") is True for a in e["addresses"]}
            if all(self.ready(p) for p in pods) and addresses == {ip for ip, _ in self.expected_targets}:
                break
            require(time.monotonic() < deadline, "Ready API Pods and Service endpoints did not recover")
            time.sleep(self.POLL_SECONDS)
        service = self.service()
        require(service["metadata"]["uid"] == self.service_uid and service["spec"]["selector"] == self.original,
                "Service changed during the Ingress drill")
        require(ANNOTATION not in service["metadata"].get("annotations", {}),
                "A Service health-check override appeared during the drill")
        current, group, targets = self.ingress(), self.target_group(), self.targets()
        require(current["metadata"]["uid"] == self.ingress_uid
                and current["metadata"]["annotations"].get(ANNOTATION) == ORIGINAL_PATH
                and group["HealthCheckPath"] == ORIGINAL_PATH and group["Matcher"]["HttpCode"] == "200"
                and len(targets) == 2 and self.identities(targets) == self.expected_targets
                and all(t["TargetHealth"]["State"] == "healthy" for t in targets),
                "Final Ingress configuration or target health changed during recovery")
        self.save("pods-restored.json", pods)
        self.save("endpoints-restored.json", slices)
        self.log("APPLICATION_PODS_PRESERVED\nPOD_IMAGES_AND_RESTART_COUNTS_UNCHANGED\nSERVICE_READY_ENDPOINTS: 2")
        consecutive, attempt = 0, 0
        deadline = time.monotonic() + self.EXTERNAL_SECONDS
        while consecutive < 3:
            attempt += 1
            response = self.request(f"external-recovery-{attempt}.json")
            consecutive = consecutive + 1 if self.successful(response) else 0
            self.log(f"EXTERNAL_RECOVERY_PROBE: HTTP {response['http_status']} consecutive_successes={consecutive}")
            require(consecutive == 3 or time.monotonic() < deadline, "Three external readiness probes did not pass")
            if consecutive < 3:
                time.sleep(self.POLL_SECONDS)
        self.log("EXTERNAL_HTTP_200_PROBES: 3/3\nEXTERNAL_APPLICATION_RECOVERY_PASSED")

    def diagnostics(self, label):
        commands = {
            "events": self.kube("get", "events", "-n", BASE.NAMESPACE, "--field-selector",
                f"involvedObject.kind=Ingress,involvedObject.name={INGRESS}", "-o", "json"),
            "controller-logs": self.kube("logs", "deployment/aws-load-balancer-controller", "-n", "kube-system",
                "--all-pods=true", "--since=20m", "--timestamps=true", "--tail=80"),
        }
        for name, command in commands.items():
            try:
                result = self.command(command, check=False)
                self.save(f"{label}-{name}.json", {"exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
                self.log(f"DIAGNOSTICS_{label.upper()}_{name.upper()}: exit {result.returncode}")
            except BASE.DrillInterrupted:
                raise
            except Exception as exc:
                self.log(f"OPTIONAL_DIAGNOSTICS_UNAVAILABLE: {label}/{name}: {exc}")

    @staticmethod
    def interrupt(number, frame):
        raise BASE.DrillInterrupted(number)

    def run(self):
        status, previous = 0, {}
        try:
            require(self.security_approved, "Pass --security-approved only after explicit current-image approval")
            self.open_tty()
            require(self.now() + timedelta(minutes=20) < BASE.EXPIRY, "Insufficient lab time before expiry")
            if self.attempt_directory is None:
                root = self.selector_directory.parent / "ingress-healthcheck"
                root.mkdir(mode=0o700, parents=True, exist_ok=True)
                self.directory = Path(tempfile.mkdtemp(prefix="attempt.", dir=root))
            else:
                self.directory = self.attempt_directory
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.log_file = (self.directory / "validation.txt").open("x", encoding="utf-8")
            os.chmod(self.directory / "validation.txt", 0o600)
            self.log(f"Evidence directory: {self.directory}")
            self.log("STARTED_UTC: " + self.now().isoformat())
            self.log("MEEPS_EKS_AUTO_REFRESH=" + self.environment["MEEPS_EKS_AUTO_REFRESH"])
            self.verify_baseline()
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous[sig] = signal.getsignal(sig)
                signal.signal(sig, self.interrupt)
            self.break_ingress()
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
                    self.log(f"RECOVERY_FAILED: {exc}; restore the saved Ingress healthcheck-path to /ready")
                finally:
                    for sig in previous:
                        signal.signal(sig, self.interrupt)
        try:
            if status == 0:
                self.verify_recovery()
            if self.log_file is not None:
                self.diagnostics("after")
            if status == 0 and not self.evidence_error:
                self.log("RECOVERY_COMPLETED_UTC: " + self.now().isoformat())
                self.log("INGRESS_HEALTHCHECK_FAILURE_DRILL_PASSED")
        except (Exception, KeyboardInterrupt) as exc:
            status = getattr(exc, "exit_code", 130 if isinstance(exc, KeyboardInterrupt) else 1)
            self.log(f"RECOVERY_VERIFICATION_FAILED: {exc}")
        finally:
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security-approved", action="store_true",
                        help="Acknowledge explicit approval for the currently deployed image; does not perform a CVE assessment")
    arguments = parser.parse_args()
    os.umask(0o077)
    try:
        return IngressDrill(Path(__file__).resolve().parents[1], security_approved=arguments.security_approved).run()
    except (Exception, KeyboardInterrupt) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
