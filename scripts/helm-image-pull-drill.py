#!/usr/bin/env python3
"""Prepare a reviewable image-pull drill, then run it with fresh image approval.

Use the existing project validation Python environment (PyYAML is required).
Preparation reads workloads; only run changes the operator CIDR and Helm release.
"""

import argparse
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time

_spec = importlib.util.spec_from_file_location("_image_drill_base", Path(__file__).with_name("service-selector-drill.py"))
BASE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(BASE)
DrillError, RecoveryRefused, require = BASE.DrillError, BASE.RecoveryRefused, BASE.require
RELEASE, NAMESPACE, INGRESS = "users-posts-dev", "meeps-dev", "users-posts-ingress"
CIDR_KEY = "alb.ingress.kubernetes.io/inbound-cidrs"
BAD_DIGEST = "sha256:" + "0" * 64


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def manifests(text):
    import yaml
    result = {}
    for item in yaml.safe_load_all(text):
        if item is None:
            continue
        key = (item["apiVersion"], item["kind"], item["metadata"].get("namespace", ""), item["metadata"]["name"])
        require(key not in result, "Duplicate manifest resource identity")
        require(item["kind"] != "Job" and "helm.sh/hook" not in item["metadata"].get("annotations", {}),
                "Jobs and hooks are not permitted in this application drill")
        result[key] = item
    return result


class HelmImagePullDrill(BASE.Drill):
    PAUSE_SECONDS = 300
    PROCESS_SECONDS = 1200
    CANCEL_SECONDS = 180
    POLL_SECONDS = 2

    def __init__(self, root, directory=None, runner=None, tty_opener=None, now=None,
                 process_factory=None, records_path=None):
        self.root = Path(root).resolve()
        self.runner = runner or subprocess.run
        self.process_factory = process_factory or (subprocess.Popen if runner is None else None)
        self.tty_opener = tty_opener or (lambda: open("/dev/tty", "r", encoding="utf-8"))
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.environment = os.environ.copy()
        self.environment.setdefault("MEEPS_EKS_AUTO_REFRESH", "1")
        self.environment.update(AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off")
        self.target = json.loads((self.root / "scripts/eks-target.json").read_text())
        self.kubeconfig = (self.root / self.target["kubeconfig"]).resolve()
        self.directory = Path(directory) if directory is not None else None
        self.git_dir = (self.root / ".git") if directory is not None else Path(
            self.command(["git", "rev-parse", "--absolute-git-dir"]).stdout.strip())
        self.records_path = Path(records_path) if records_path else self.git_dir / "day104-ingress/external/records.json"
        self.override = self.kubeconfig.parent / "manifests/helm-values.json"
        self.log_file = self.tty = self.child = None
        self.evidence_error = self.recovery_armed = False
        self.alignment_armed = False
        self.prepared, self.original_pods = None, None
        self.protected_revision = None
        self.expiry = None
        self.samples = []
        self.continuity_error = False
        self.phase = "preparation"

    def helm(self, *arguments):
        return ["helm", *arguments, "--namespace", NAMESPACE,
                "--kubeconfig", str(self.kubeconfig), "--kube-context", BASE.CONTEXT]

    def command(self, command, timeout=90, check=True):
        if command[0] == "helm" and self.environment.get("MEEPS_EKS_AUTO_REFRESH") == "1":
            timeout = max(timeout, 900)
        return super().command(command, timeout=timeout, check=check)

    def identity(self):
        require(self.target["account_id"] == BASE.ACCOUNT and self.target["region"] == BASE.REGION
                and self.target["context"] == BASE.CONTEXT, "Unexpected tracked destination")
        require(os.environ.get("AWS_REGION") == BASE.REGION
                and Path(os.environ.get("KUBECONFIG", "")).resolve() == self.kubeconfig,
                "Source scripts/load-eks-context.sh in this terminal first")
        require(self.json_command(self.aws("sts", "get-caller-identity"))["Account"] == BASE.ACCOUNT,
                "Unexpected AWS caller account")
        require(self.command(self.kube("config", "current-context")).stdout.strip() == BASE.CONTEXT,
                "Unexpected Kubernetes context")
        config = self.json_command(self.kube("config", "view", "--minify", "-o", "json"))
        cluster = self.json_command(self.aws("eks", "describe-cluster", "--name", self.target["cluster_name"]))["cluster"]
        expected = f"arn:aws:eks:{BASE.REGION}:{BASE.ACCOUNT}:cluster/{self.target['cluster_name']}"
        require(cluster["arn"] == expected and cluster["status"] == "ACTIVE"
                and config["clusters"][0]["name"] == expected
                and config["clusters"][0]["cluster"]["server"] == cluster["endpoint"], "Cluster endpoint mismatch")
        require(self.command(["helm", "version", "--short"]).stdout.strip().startswith("v4.2.3+"),
                "This recovery policy was checked against Helm v4.2.3")

    def status(self):
        return self.json_command(self.helm("status", RELEASE, "-o", "json"))

    def public_ip(self):
        value = self.command(["curl", "--disable", "-4fsS", "--noproxy", "*", "--connect-timeout", "5",
            "--max-time", "15", "https://checkip.amazonaws.com"], timeout=20).stdout.strip()
        require(ipaddress.IPv4Address(value).is_global, "Expected a public operator IPv4 address")
        return value

    def capture_state(self):
        state = {"release": self.status(),
            "values": self.json_command(self.helm("get", "values", RELEASE, "--all", "-o", "json")),
            "manifest": self.command(self.helm("get", "manifest", RELEASE)).stdout,
            "history": self.json_command(self.helm("history", RELEASE, "--max", "256", "-o", "json")),
            "pods": self.pods(), "slices": self.slices(), "service": self.service()}
        for kind, name in [("deployment", "users-posts-api"), ("ingress", INGRESS)]:
            state[kind] = self.json_command(self.kube("get", kind, name, "-n", NAMESPACE, "-o", "json"))
        state["bindings"] = self.json_command(self.kube("get", "targetgroupbinding", "-n", NAMESPACE, "-o", "json"))["items"]
        bindings = [b["spec"] for b in state["bindings"] if b["spec"]["serviceRef"]["name"] == BASE.SERVICE]
        require(len(bindings) == 1 and bindings[0]["targetType"] == "ip", "Expected one IP TargetGroupBinding")
        self.arn = bindings[0]["targetGroupARN"]
        self.dns = state["ingress"]["status"]["loadBalancer"]["ingress"][0]["hostname"]
        state["group"] = self.json_command(self.aws("elbv2", "describe-target-groups", "--target-group-arns", self.arn))["TargetGroups"][0]
        state["targets"], state["current_ip"] = self.targets(), self.public_ip()
        return state

    @staticmethod
    def fingerprint(pods):
        return {p["metadata"]["uid"]: {"ip": p["status"].get("podIP"),
            "images": sorted((c["name"], c["image"]) for c in p["spec"]["containers"]),
            "restarts": sorted((c["name"], c["restartCount"]) for c in p["status"].get("containerStatuses", []))}
            for p in pods}

    @staticmethod
    def ready(pod):
        return not pod["metadata"].get("deletionTimestamp") and any(
            c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", []))

    def verify_state(self, state):
        values, deployment, pods = state["values"], state["deployment"], state["pods"]
        require(state["release"]["info"]["status"] == "deployed", "Helm baseline is not deployed")
        require(values["migration"]["enabled"] is False and values["deployment"]["enabled"] is True
                and values["ingress"]["enabled"] is True and values["autoscaling"]["enabled"] is False,
                "Expected the application-only two-replica release")
        strategy = deployment["spec"]["strategy"]
        require(strategy["type"] == "RollingUpdate" and strategy["rollingUpdate"] == {"maxSurge": 1, "maxUnavailable": 0},
                "Rolling update must preserve two available replicas")
        template = deployment["spec"]["template"]["spec"]
        image = values["image"]["repository"] + "@" + values["image"]["digest"]
        require(template["containers"][0]["image"] == image and template["terminationGracePeriodSeconds"] == 90
                and template["containers"][0]["lifecycle"]["preStop"]["exec"]["command"] ==
                ["python", "-c", "import time; time.sleep(40)"], "Protected image or shutdown configuration differs")
        require(deployment["spec"]["replicas"] == 2 and deployment["status"].get("readyReplicas") == 2
                and deployment["status"].get("availableReplicas") == 2 and len(pods) == 2
                and all(self.ready(p) and p["spec"]["containers"][0]["image"] == image for p in pods),
                "Expected exactly two healthy protected API Pods")
        selector = state["service"]["spec"]["selector"]
        require(selector.get(BASE.COMPONENT) == "api" and state["service"]["spec"]["type"] == "ClusterIP"
                and all(all(p["metadata"]["labels"].get(k) == v for k, v in selector.items()) for p in pods),
                "Service selector is not the recovered API selector")
        addresses = {a for s in state["slices"] for e in s.get("endpoints", [])
                     if e.get("conditions", {}).get("ready") is True for a in e["addresses"]}
        ips = {p["status"].get("podIP") for p in pods}
        targets = state["targets"]
        require(len(ips) == 2 and None not in ips and addresses == ips and len(targets) == 2
                and {(t["Target"]["Id"], t["Target"]["Port"]) for t in targets} == {(ip, 8000) for ip in ips}
                and all(t["TargetHealth"]["State"] == "healthy" for t in targets), "Endpoint or target baseline is unhealthy")
        annotation = "alb.ingress.kubernetes.io/healthcheck-path"
        require(state["ingress"]["metadata"]["annotations"].get(annotation) == "/ready"
                and annotation not in state["service"]["metadata"].get("annotations", {})
                and state["group"]["HealthCheckPath"] == "/ready" and state["group"]["Matcher"]["HttpCode"] == "200"
                and state["group"]["TargetType"] == "ip",
                "Health-check configuration is not recovered")
        return image

    @staticmethod
    def check_manifest_diffs(before, protected, bad):
        require(before.keys() == protected.keys() == bad.keys(), "Manifest inventory changed")
        require({key[1] for key in before} == {"PodDisruptionBudget", "ConfigMap", "Service", "Deployment", "Ingress"},
                "Unexpected application resource inventory")
        ingress = next(k for k in before if k[1:] == ("Ingress", NAMESPACE, INGRESS))
        deployment = next(k for k in before if k[1:] == ("Deployment", NAMESPACE, "users-posts-api"))
        adjusted = copy.deepcopy(protected)
        adjusted[ingress]["metadata"]["annotations"][CIDR_KEY] = before[ingress]["metadata"]["annotations"][CIDR_KEY]
        require(adjusted == before, "Protected baseline changes more than the operator CIDR")
        require(before[deployment]["spec"]["template"] == protected[deployment]["spec"]["template"], "Protected Pod template changed")
        adjusted = copy.deepcopy(bad)
        old = protected[deployment]["spec"]["template"]["spec"]["containers"][0]["image"]
        new = adjusted[deployment]["spec"]["template"]["spec"]["containers"][0]
        require(new["image"] == old.split("@")[0] + "@" + BAD_DIGEST, "Incorrect intentional image fault")
        new["image"] = old
        require(adjusted == protected, "Intentional upgrade changes more than the image")

    def verify_approval(self, approved_image, review, accepted_cves, expires_utc, security_approved=False):
        require(security_approved and approved_image == self.prepared["good_image"] and review.strip(),
                "Explicit digest-specific approval and a completed review are required")
        require("[insert" not in review.lower() and review.strip().lower() != "pending", "Security review contains a placeholder")
        security = self.read("security.json")
        accepted = set(accepted_cves.split(",")) if isinstance(accepted_cves, str) else set(accepted_cves)
        accepted = {c.strip() for c in accepted if c.strip() and c.strip().lower() != "none"}
        require(accepted == {f["name"] for f in security["findings"]}, "Accepted CVEs must exactly cover current findings")
        expiry = datetime.fromisoformat(expires_utc.replace("Z", "+00:00")) if isinstance(expires_utc, str) else expires_utc
        require(expiry.tzinfo is not None and expiry.utcoffset() == timedelta(0)
                and self.now() + timedelta(minutes=30) < expiry, "Provide a new UTC expiry at least 30 minutes ahead")
        self.expiry = expiry
        return {"image": approved_image, "review": review, "accepted_cves": sorted(accepted),
                "expires_utc": expiry.isoformat(), "approved_at_utc": self.now().isoformat()}

    def verify_owned_release(self, current):
        require(self.protected_revision is not None, "Protected rollback revision was not established")
        require(int(current["version"]) == self.protected_revision + 1
                and current["info"]["status"] in {"failed", "deployed", "pending-upgrade"},
                "Refusing recovery of an unrelated or concurrent Helm revision")
        values = current.get("config", {})
        require(values.get("image", {}).get("digest") == BAD_DIGEST and values == self.read("bad-values.json"),
                "Latest release does not contain this drill's exact intended configuration")

    def verify_security(self, image=None, prefix="ecr"):
        image = image or self.prepared["good_image"]
        repository, good_digest = image.split("@")
        require(repository == f"{BASE.ACCOUNT}.dkr.ecr.{BASE.REGION}.amazonaws.com/users-posts-app",
                "Image repository is outside this development destination")
        detail = self.json_command(self.aws("ecr", "describe-images", "--repository-name", "users-posts-app",
                                           "--image-ids", f"imageDigest={good_digest}"))
        require(len(detail["imageDetails"]) == 1 and detail["imageDetails"][0]["imageDigest"] == good_digest,
                "Protected ECR image does not exist")
        missing = self.command(self.aws("ecr", "describe-images", "--repository-name", "users-posts-app",
            "--image-ids", f"imageDigest={BAD_DIGEST}"), check=False)
        require(missing.returncode != 0 and "ImageNotFoundException" in missing.stderr,
                "Only ECR ImageNotFoundException establishes that the intentional digest is absent")

        def image_manifest(value):
            response = self.json_command(self.aws("ecr", "batch-get-image", "--repository-name", "users-posts-app",
                                                  "--image-ids", f"imageDigest={value}"))
            require(not response.get("failures") and len(response.get("images", [])) == 1,
                    "Unable to retrieve the exact ECR image manifest")
            raw = response["images"][0]["imageManifest"]
            require("sha256:" + digest(raw.encode()) == value, "ECR manifest byte hash differs from its digest")
            return raw, json.loads(raw)

        index_raw, index = image_manifest(good_digest)
        children = [m for m in index.get("manifests", []) if m.get("platform", {}).get("os") == "linux"
                    and m.get("platform", {}).get("architecture") == "amd64"]
        require(len(children) == 1, "Expected one Linux AMD64 image in the approved OCI index")
        child = children[0]["digest"]
        child_raw, _ = image_manifest(child)
        scan = self.json_command(self.aws("ecr", "describe-image-scan-findings", "--repository-name", "users-posts-app",
                                         "--image-id", f"imageDigest={child}"))
        require(scan["imageScanStatus"]["status"] == "COMPLETE" and scan["imageScanFindings"].get("imageScanCompletedAt"),
                "An existing completed AMD64 vulnerability scan is required; no scan was started")
        findings = sorted(scan["imageScanFindings"].get("findings", []), key=lambda f: canonical(f))
        require(all(f.get("name", "").startswith("CVE-") for f in findings), "Review unrecognized finding identifiers explicitly")
        security = {"image": image, "amd64_digest": child, "index_sha256": digest(index_raw.encode()),
            "amd64_sha256": digest(child_raw.encode()), "scan_completed_at": scan["imageScanFindings"]["imageScanCompletedAt"],
            "findings": findings}
        self.save(prefix + "-responses.json", {"image": detail, "scan": scan,
                  "index_manifest": index_raw, "amd64_manifest": child_raw, "invalid_digest_error": missing.stderr})
        return security

    def source_hash(self):
        chart = self.root / "helm/users-posts-chart"
        files = sorted(p for p in chart.rglob("*") if p.is_file())
        require(files and not any(p.is_symlink() for p in files), "Expected a local chart without symlinked files")
        return digest(b"".join(str(p.relative_to(chart)).encode() + b"\0" + p.read_bytes() + b"\0" for p in files))

    def render_validate(self, state):
        self.command(["helm", "package", str(self.root / "helm/users-posts-chart"), "--destination", str(self.directory)])
        packages = list(self.directory.glob("*.tgz"))
        require(len(packages) == 1, "Expected exactly one frozen chart package")
        self.chart = packages[0]
        values = state["values"]
        protected = copy.deepcopy(values)
        protected["ingress"]["inboundCidrs"] = [state["current_ip"] + "/32"]
        bad = copy.deepcopy(protected)
        bad["image"]["digest"] = BAD_DIGEST
        outputs = []
        for name, value in [("baseline-values", values), ("protected-values", protected), ("bad-values", bad)]:
            self.save(name + ".json", value)
            rendered = self.command(self.helm("template", RELEASE, str(self.chart), "--kube-version", "1.36.0",
                "--is-upgrade", "-f", str(self.directory / (name + ".json")))).stdout
            self.write_private(name + "-rendered.yaml", rendered.encode())
            outputs.append(manifests(rendered))
        require(manifests(state["manifest"]) == outputs[0], "Frozen chart does not reproduce the stored release manifest")
        self.check_manifest_diffs(*outputs)
        return protected

    def write_private(self, name, data):
        with (self.directory / name).open("wb") as stream:
            os.chmod(self.directory / name, 0o600)
            stream.write(data)

    @staticmethod
    def state_key(state):
        return {"revision": int(state["release"]["version"]), "values": state["values"],
            "manifest": digest(canonical({str(k): v for k, v in manifests(state["manifest"]).items()})),
            "pod_fingerprints": HelmImagePullDrill.fingerprint(state["pods"]),
            "deployment_uid": state["deployment"]["metadata"]["uid"],
            "pod_template": state["deployment"]["spec"]["template"],
            "service_uid": state["service"]["metadata"]["uid"], "service_selector": state["service"]["spec"]["selector"],
            "ingress_uid": state["ingress"]["metadata"]["uid"], "ingress_annotations": state["ingress"]["metadata"]["annotations"],
            "bindings": [b["spec"] for b in state["bindings"]], "public_ip": state["current_ip"]}

    def fetch(self, path, label=None):
        result = self.command(["curl", "--disable", "-4sS", "--noproxy", "*", "--connect-timeout", "5",
            "--max-time", "10", "-w", "\n%{http_code}", f"http://{self.dns}{path}"], timeout=15, check=False)
        body, _, code = result.stdout.rpartition("\n")
        response = {"utc": self.now().isoformat(), "path": path, "http_status": code.strip() or "000",
                    "curl_exit": result.returncode, "body": body, "stderr": result.stderr}
        if label:
            self.save(label + ".json", response)
        return response

    @staticmethod
    def response_json(response):
        require(response["curl_exit"] == 0 and response["http_status"] == "200", "External API request failed")
        return json.loads(response["body"])

    def capture_records_local(self, pods):
        expected = json.loads(self.records_path.read_text())
        require(expected["user"]["id"] == 4 and expected["post"]["id"] == 3, "Unexpected Day 104 record identifiers")
        script = ("import json,urllib.request\n"
            "o=urllib.request.build_opener(urllib.request.ProxyHandler({}))\n"
            "def get(p):\n return json.load(o.open('http://127.0.0.1:8000'+p,timeout=5))\n"
            "print(json.dumps({'version':get('/openapi.json')['info']['version'],"
            "'user':next(x for x in get('/users/') if x['id']==4),"
            "'post':next(x for x in get('/posts/users/4') if x['id']==3)}))\n")
        records = [json.loads(self.command(self.kube("exec", p["metadata"]["name"], "-n", NAMESPACE,
            "-c", "api", "--", "python", "-c", script)).stdout) for p in pods]
        require(len(records) == 2 and records[0] == records[1]
                and records[0]["user"] == expected["user"] and records[0]["post"] == expected["post"],
                "Both Pods must return the exact saved Day 104 user and post")
        return records[0]

    def prepare(self):
        try:
            if self.directory is None:
                root = self.git_dir / "day105/image-pull"
                root.mkdir(parents=True, mode=0o700, exist_ok=True)
                self.directory = Path(tempfile.mkdtemp(prefix="attempt.", dir=root))
            else:
                self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            require(not (self.directory / "prepared.json").exists(), "Prepared evidence already exists")
            self.log_file = (self.directory / "prepare.log").open("x", encoding="utf-8")
            os.chmod(self.directory / "prepare.log", 0o600)
            self.log(f"PREPARATION_DIRECTORY: {self.directory}")
            self.identity()
            state = self.capture_state()
            self.good_image = self.verify_state(state)
            self.save("baseline-state.json", state)
            security = self.verify_security(self.good_image)
            self.save("security.json", security)
            self.render_validate(state)
            self.save("records-before.json", self.capture_records_local(state["pods"]))
            self.write_private("override-before.bytes", self.override.read_bytes())
            response = self.fetch("/ready", "external-before-access-repair")
            self.log(f"EXTERNAL_BASELINE_OBSERVATION: HTTP {response['http_status']} curl_exit={response['curl_exit']}")
            self.log("EXTERNAL_BASELINE: " + ("HTTP_200" if response["http_status"] == "200" and response["curl_exit"] == 0
                                             else "PENDING; access or network cause must be verified"))
            files = ["baseline-state.json", "security.json", "protected-values.json", "bad-values.json",
                     "protected-values-rendered.yaml", "records-before.json", "override-before.bytes", self.chart.name]
            self.prepared = {"prepared_utc": self.now().isoformat(), "revision": int(state["release"]["version"]),
                "good_image": self.good_image, "bad_digest": BAD_DIGEST, "public_ip": state["current_ip"],
                "arn": self.arn, "dns": self.dns, "chart_file": self.chart.name,
                "source_hash": self.source_hash(), "state_key": self.state_key(state),
                "needs_access_repair": state["ingress"]["metadata"]["annotations"].get(CIDR_KEY) != state["current_ip"] + "/32",
                "needs_alignment": state["values"]["ingress"]["inboundCidrs"] != [state["current_ip"] + "/32"],
                "file_hashes": {name: digest((self.directory / name).read_bytes()) for name in files}}
            self.save("prepared.json", self.prepared)
            self.log("PROTECTED_BASELINE_RENDER_VALIDATED\nINTENTIONAL_IMAGE_ONLY_FAILURE_VALIDATED")
            self.log("PREPARATION_COMPLETE; no workload mutations or new scans were performed")
            self.log("CURRENT_FINDINGS: " + ",".join(sorted({f["name"] for f in security["findings"]})))
            return int(self.evidence_error)
        except Exception as exc:
            self.log(f"PREPARATION_FAILED: {exc}")
            return 1
        finally:
            if self.log_file:
                self.log_file.close()
                self.log_file = None

    def validate_prepared(self):
        self.identity()
        require(Path(self.prepared["chart_file"]).name == self.prepared["chart_file"]
                and self.prepared["chart_file"] in self.prepared["file_hashes"], "Frozen chart identity is invalid")
        require(self.source_hash() == self.prepared["source_hash"], "Chart source changed after preparation")
        for name, expected in self.prepared["file_hashes"].items():
            require(Path(name).name == name and digest((self.directory / name).read_bytes()) == expected,
                    f"Prepared file changed: {name}")
        require(self.override.read_bytes() == (self.directory / "override-before.bytes").read_bytes(),
                "Private operator override changed after preparation")
        fresh = self.capture_state()
        self.verify_state(fresh)
        require(canonical(self.state_key(fresh)) == canonical(self.prepared["state_key"]),
                "Release, workload, operator IP or Ingress changed after preparation")
        security = self.verify_security(prefix="ecr-recheck")
        require(canonical(security) == canonical(self.read("security.json")), "Current scan findings or image mapping changed")
        require(self.capture_records_local(fresh["pods"]) == self.read("records-before.json"),
                "Application version or saved database records changed")
        self.original_pods = fresh["pods"]
        return fresh

    def ensure_time(self, minutes=20):
        require(self.expiry is not None and self.now() + timedelta(minutes=minutes) < self.expiry,
                "Insufficient time remains in the new approved testing window")

    def repair_access(self, state):
        self.ensure_time()
        current = self.json_command(self.kube("get", "ingress", INGRESS, "-n", NAMESPACE, "-o", "json"))
        expected = state["ingress"]
        require(current["metadata"]["uid"] == expected["metadata"]["uid"]
                and current["metadata"]["annotations"].get(CIDR_KEY) == expected["metadata"]["annotations"].get(CIDR_KEY),
                "Ingress access configuration changed concurrently")
        cidr = self.prepared["public_ip"] + "/32"
        if current["metadata"]["annotations"].get(CIDR_KEY) != cidr:
            path = "/metadata/annotations/alb.ingress.kubernetes.io~1inbound-cidrs"
            patch = [{"op": "test", "path": "/metadata/uid", "value": current["metadata"]["uid"]},
                     {"op": "test", "path": path, "value": current["metadata"]["annotations"].get(CIDR_KEY)},
                     {"op": "replace", "path": path, "value": cidr}]
            self.command(self.kube("patch", "ingress", INGRESS, "-n", NAMESPACE, "--type=json", "-p", json.dumps(patch)))
        raw = (self.directory / "override-before.bytes").read_bytes()
        require(self.override.read_bytes() == raw, "Private override changed concurrently")
        values = json.loads(raw)
        values["ingress"]["inboundCidrs"] = [cidr]
        fd, temporary = tempfile.mkstemp(prefix=".operator-cidr-", dir=self.override.parent)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(values, stream, indent=2)
                stream.write("\n")
            require(self.override.read_bytes() == raw, "Private override changed before atomic replacement")
            os.replace(temporary, self.override)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        deadline = time.monotonic() + 180
        while True:
            try:
                self.verify_frontend()
                require(self.response_json(self.fetch("/ready")) == {"status": "ready"}, "Readiness body differs")
                break
            except (DrillError, ValueError):
                require(time.monotonic() < deadline, "Operator access did not recover")
                time.sleep(5)
        self.log("CURRENT_OPERATOR_ONLY_ACCESS_VERIFIED")
        self.check_original_pods()
        targets = self.targets()
        require(len(targets) == 2 and all(t["TargetHealth"]["State"] == "healthy" for t in targets)
                and {(t["Target"]["Id"], t["Target"]["Port"]) for t in targets} ==
                {(p["status"]["podIP"], 8000) for p in self.original_pods},
                "Original healthy targets changed during access repair")
        self.verify_records_external()

    def verify_frontend(self):
        lb = self.json_command(self.aws("elbv2", "describe-load-balancers",
             "--load-balancer-arns", *self.read("baseline-state.json")["group"]["LoadBalancerArns"]))["LoadBalancers"]
        require(len(lb) == 1 and lb[0]["DNSName"] == self.dns and lb[0]["State"]["Code"] == "active"
                and lb[0]["Scheme"] == "internet-facing", "Unexpected ALB destination")
        groups = self.json_command(self.aws("ec2", "describe-security-groups", "--group-ids", *lb[0]["SecurityGroups"]))["SecurityGroups"]
        allowed, other = set(), False
        for group in groups:
            for rule in group.get("IpPermissions", []):
                if rule["IpProtocol"] == "-1" or (rule["IpProtocol"] == "tcp" and rule.get("FromPort", 0) <= 80 <= rule.get("ToPort", 0)):
                    allowed.update(r["CidrIp"] for r in rule.get("IpRanges", []))
                    other |= bool(rule.get("Ipv6Ranges") or rule.get("UserIdGroupPairs") or rule.get("PrefixListIds"))
        require(allowed == {self.prepared["public_ip"] + "/32"} and not other, "ALB HTTP access is not the current operator /32 only")
        self.save("operator-access-verified.json", {"load_balancer": lb, "security_groups": groups})

    def verify_records_external(self):
        expected = self.read("records-before.json")
        version = self.response_json(self.fetch("/openapi.json"))["info"]["version"]
        users = self.response_json(self.fetch("/users/"))
        posts = self.response_json(self.fetch("/posts/users/4"))
        actual = {"version": version, "user": next((u for u in users if u.get("id") == 4), None),
                  "post": next((p for p in posts if p.get("id") == 3), None)}
        require(actual == expected, "Application version or exact Day 104 user/post differs")
        self.save("external-records-" + self.phase + ".json", actual)
        self.log("BASELINE_VERSION_AND_DAY104_RECORDS_VERIFIED")

    def check_original_pods(self):
        pods = self.pods()
        old = [p for p in pods if p["metadata"]["uid"] in self.fingerprint(self.original_pods)]
        require(len(old) == 2 and self.fingerprint(old) == self.fingerprint(self.original_pods)
                and all(self.ready(p) for p in old), "The two original healthy Pods were not preserved")
        return pods

    def sample_availability(self):
        response = self.fetch("/ready")
        sample = {k: response[k] for k in ("utc", "http_status", "curl_exit", "stderr")}
        sample["phase"] = self.phase
        try:
            sample["ready"] = self.response_json(response) == {"status": "ready"}
        except (DrillError, ValueError):
            sample["ready"] = False
        self.samples.append(sample)
        with (self.directory / "availability.jsonl").open("a", encoding="utf-8") as stream:
            os.chmod(self.directory / "availability.jsonl", 0o600)
            stream.write(json.dumps(sample) + "\n")
        return sample

    def cancel_child(self):
        if self.child is not None and self.child.poll() is None:
            self.child.send_signal(signal.SIGINT)
            try:
                self.child.wait(timeout=self.CANCEL_SECONDS)
            except subprocess.TimeoutExpired as exc:
                raise RecoveryRefused("Owned Helm process has not exited; concurrent rollback refused") from exc
        self.child = None

    def owned_process(self, command, name, monitor=False):
        if self.process_factory is None:
            result = self.command(command, timeout=self.PROCESS_SECONDS, check=False)
            self.write_private(name, (result.stdout + result.stderr).encode())
            if monitor:
                self.sample_availability()
            return result.returncode
        with (self.directory / name).open("wb") as stream:
            os.chmod(self.directory / name, 0o600)
            self.child = self.process_factory(command, cwd=self.root, env=self.environment, stdin=subprocess.DEVNULL,
                stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            deadline = time.monotonic() + self.PROCESS_SECONDS
            next_pods = time.monotonic() + 20
            try:
                while self.child.poll() is None:
                    require(time.monotonic() < deadline, "Owned Helm operation exceeded its parent deadline")
                    if monitor:
                        self.sample_availability()
                        if time.monotonic() >= next_pods:
                            try:
                                self.check_original_pods()
                            except DrillError:
                                self.continuity_error = True
                                if self.phase not in {"explicit-rollback", "alignment-rescue"}:
                                    raise
                                self.log("ORIGINAL_POD_CONTINUITY_LOST: allowing rollback to finish")
                            next_pods = time.monotonic() + 20
                    time.sleep(self.POLL_SECONDS)
                code = self.child.returncode
                self.child = None
                return code
            except BaseException:
                self.cancel_child()
                raise

    def align_baseline(self):
        self.phase = "baseline-alignment"
        self.ensure_time()
        latest = self.status()
        require(int(latest["version"]) == self.prepared["revision"] and latest["info"]["status"] == "deployed",
                "Helm revision changed before baseline alignment")
        if self.prepared["needs_alignment"]:
            self.alignment_armed = True  # The healthy alignment can commit before its caller receives a response.
            code = self.owned_process(self.helm("upgrade", RELEASE, str(self.chart), "--reset-values",
                "-f", str(self.directory / "protected-values.json"), "--no-hooks", "--wait=watcher",
                "--timeout", "5m", "--history-max", "20"), "baseline-alignment.log")
            require(code == 0, "Access-only Helm baseline alignment failed; intentional fault was not started")
        current = self.capture_state()
        self.verify_state(current)
        expected_revision = self.prepared["revision"] + int(self.prepared["needs_alignment"])
        require(int(current["release"]["version"]) == expected_revision
                and current["values"] == self.read("protected-values.json")
                and manifests(current["manifest"]) == manifests((self.directory / "protected-values-rendered.yaml").read_text())
                and current["deployment"]["spec"]["template"] == self.read("baseline-state.json")["deployment"]["spec"]["template"],
                "Healthy protected Helm baseline differs from its reviewed configuration")
        self.check_original_pods()
        self.protected_revision = expected_revision
        self.save("protected-baseline-state.json", current)
        self.save("protected-rollback.json", {"revision": expected_revision})
        self.log(f"PROTECTED_ROLLBACK_REVISION: {expected_revision}")
        self.alignment_armed = False

    def check_alignment_workload(self):
        original = self.read("baseline-state.json")["deployment"]
        current = self.json_command(self.kube("get", "deployment", "users-posts-api", "-n", NAMESPACE, "-o", "json"))
        require(current["metadata"]["uid"] == original["metadata"]["uid"]
                and current["spec"]["template"] == original["spec"]["template"],
                "Alignment rescue refused: original Deployment UID or Pod template changed")
        self.check_original_pods()

    def rescue_alignment(self):
        """Rescue only this good-image alignment, never the older stale-CIDR revision."""
        self.cancel_child()
        current = self.status()
        original = self.read("baseline-state.json")
        revision = int(current["version"])
        if revision == self.prepared["revision"] and current["info"]["status"] == "deployed":
            require(current.get("config") == original["release"].get("config")
                    and manifests(current["manifest"]) == manifests(original["manifest"]),
                    "Alignment rescue refused: unchanged revision has unexpected configuration")
            self.check_alignment_workload()
            self.alignment_armed = False
            self.log("ALIGNMENT_NO_NEW_REVISION_CREATED\nINTENTIONAL_IMAGE_FAULT_NOT_STARTED")
            return
        protected = self.read("protected-values.json")
        manifest = manifests((self.directory / "protected-values-rendered.yaml").read_text())
        require(revision == self.prepared["revision"] + 1
                and current["info"]["status"] in {"failed", "deployed", "pending-upgrade"}
                and current.get("config") == protected and manifests(current["manifest"]) == manifest,
                "Alignment rescue refused: latest release is not this exact protected good-image alignment")
        self.check_alignment_workload()
        self.phase = "alignment-rescue"
        self.log(f"ALIGNMENT_RESCUE_ROLLBACK_TARGET: {revision}")
        self.save("alignment-rescue-before.json", current)
        # Helm v4.2.3 prepareRollback permits the current failed/pending revision as
        # its target. Its verified good image and current operator CIDR are retained.
        code = self.owned_process(self.helm("rollback", RELEASE, str(revision), "--no-hooks",
            "--wait=watcher", "--timeout", "5m", "--history-max", "20"), "alignment-rescue.log", monitor=True)
        restored = self.status()
        require(code == 0 and int(restored["version"]) == revision + 1 and restored["info"]["status"] == "deployed"
                and restored.get("config") == protected and manifests(restored["manifest"]) == manifest,
                "Protected good-image alignment rescue was not verified")
        self.check_alignment_workload()
        self.alignment_armed = False
        self.save("alignment-rescue-after.json", restored)
        self.log(f"ALIGNMENT_RESCUE_DEPLOYED_REVISION: {restored['version']}")
        self.log("ALIGNMENT_RESCUE_CONFIGURATION_RESTORED\nINTENTIONAL_IMAGE_FAULT_NOT_STARTED")

    def introduce_failure(self):
        self.phase = "intentional-upgrade"
        self.ensure_time()
        require(self.public_ip() == self.prepared["public_ip"], "Operator IP changed before the intentional fault")
        self.check_original_pods()
        self.sample_availability()
        self.recovery_armed = True  # The API can commit before the caller receives a response.
        self.log("=== INTRODUCING INVALID IMAGE ===")
        code = self.owned_process(self.helm("upgrade", RELEASE, str(self.chart), "--reset-values",
            "-f", str(self.directory / "protected-values.json"), "--set-string", f"image.digest={BAD_DIGEST}",
            "--no-hooks", "--wait=watcher", "--timeout", "3m", "--history-max", "20"), "upgrade.log", monitor=True)
        require(code != 0, "The intentionally invalid upgrade unexpectedly succeeded")

    def observe_failure(self):
        self.phase = "failed-release-observation"
        current = self.status()
        self.verify_owned_release(current)
        require(current["info"]["status"] == "failed", "Expected a failed Helm revision after the upgrade timeout")
        pods = self.check_original_pods()
        broken = [p for p in pods if p["spec"]["containers"][0]["image"].endswith("@" + BAD_DIGEST)]
        require(len(broken) == 1 and len(pods) <= 3 and any(
            c.get("state", {}).get("waiting", {}).get("reason") in {"ErrImagePull", "ImagePullBackOff"}
            for p in broken for c in p["status"].get("containerStatuses", [])), "Expected one surge Pod with an image-pull failure")
        self.save("failed-release.json", current)
        self.save("pods-during-failure.json", pods)
        for pod in broken:
            result = self.command(self.kube("describe", "pod", pod["metadata"]["name"], "-n", NAMESPACE), check=False)
            self.write_private("failed-pod-description.txt", (result.stdout + result.stderr).encode())
        self.save("failure-events.json", self.json_command(self.kube("get", "events", "-n", NAMESPACE, "-o", "json")))
        self.save("failed-history.json", self.json_command(self.helm("history", RELEASE, "-o", "json")))
        self.sample_availability()
        self.log("TWO_EXISTING_READY_REPLICAS_RETAINED\nINTENTIONAL_IMAGE_PULL_FAILURE_CONFIRMED")

    def pause(self):
        self.log("Inspect the failed Pod and Helm revision in your terminal. Type RECOVER; automatic rollback in 300 seconds.")
        deadline = min(time.monotonic() + self.PAUSE_SECONDS,
                       time.monotonic() + max(0, (self.expiry - self.now()).total_seconds()))
        while time.monotonic() < deadline:
            readable, _, _ = select.select([self.tty], [], [], min(self.POLL_SECONDS, max(0, deadline - time.monotonic())))
            if readable:
                line = self.tty.readline()
                if not line or line.strip() == "RECOVER":
                    return
                self.log("Type RECOVER to start the explicit rollback.")
            self.sample_availability()
            self.check_original_pods()
        self.log("OBSERVATION_TIMEOUT: starting explicit rollback")

    def recover(self):
        self.cancel_child()
        current = self.status()
        if int(current["version"]) == self.protected_revision and current["info"]["status"] == "deployed":
            values = self.json_command(self.helm("get", "values", RELEASE, "--all", "-o", "json"))
            require(values == self.read("protected-values.json"), "Existing release is not the protected baseline")
            self.recovery_armed = False
            self.log("NO_NEW_HELM_REVISION_CREATED")
            return
        self.verify_owned_release(current)
        self.phase = "explicit-rollback"
        code = self.owned_process(self.helm("rollback", RELEASE, str(self.protected_revision), "--no-hooks",
            "--wait=watcher", "--timeout", "5m", "--history-max", "20"), "rollback.log", monitor=True)
        restored = self.status()
        require(code == 0 and int(restored["version"]) == self.protected_revision + 2
                and restored["info"]["status"] == "deployed", "Explicit rollback did not produce the expected deployed revision")
        values = self.json_command(self.helm("get", "values", RELEASE, "--all", "-o", "json"))
        manifest = self.command(self.helm("get", "manifest", RELEASE)).stdout
        require(values == self.read("protected-values.json") and manifests(manifest) ==
                manifests((self.directory / "protected-values-rendered.yaml").read_text()), "Rollback configuration differs from the protected baseline")
        self.recovery_armed = False
        self.log("ORIGINAL_RELEASE_CONFIGURATION_RESTORED\nHELM_ROLLBACK_RECOVERY_PASSED")

    def verify_recovery(self):
        self.phase = "post-rollback"
        deadline = time.monotonic() + 300
        while True:
            state = self.capture_state()
            try:
                self.verify_state(state)
                break
            except DrillError:
                require(time.monotonic() < deadline, "Recovered runtime did not become healthy")
                time.sleep(5)
        self.check_original_pods()
        require(self.arn == self.prepared["arn"] and self.dns == self.prepared["dns"], "Load balancer binding changed")
        for pod in state["pods"]:
            conditions = {c["type"]: c["status"] for c in pod["status"].get("conditions", [])}
            gates = [g["conditionType"] for g in pod["spec"].get("readinessGates", []) if g["conditionType"].startswith("target-health.elbv2.k8s.aws/")]
            require(gates and all(conditions.get(g) == "True" for g in gates)
                    and pod["spec"]["terminationGracePeriodSeconds"] == 90
                    and pod["spec"]["containers"][0]["lifecycle"]["preStop"]["exec"]["command"] ==
                    ["python", "-c", "import time; time.sleep(40)"], "Recovered readiness gates or shutdown protection differ")
        self.verify_frontend()
        for attempt in range(3):
            require(self.response_json(self.fetch("/ready", f"recovery-ready-{attempt + 1}")) == {"status": "ready"}, "Readiness failed after rollback")
            self.sample_availability()
            if attempt < 2:
                time.sleep(2)
        self.verify_records_external()
        require(self.capture_records_local(state["pods"]) == self.read("records-before.json"), "Per-Pod persistence differs after rollback")
        require(not self.continuity_error, "Original Pod availability changed during the experiment")
        self.save("recovery-state.json", state)
        self.log("VALID_IMAGE_RESTORED\nGRACEFUL_SHUTDOWN_PROTECTION_RETAINED\nHEALTHY_ALB_TARGETS: 2/2")
        self.log("EXTERNAL_HTTP_200_PROBES: 3/3\nIMAGE_FAILURE_RUNTIME_RECOVERY_PASSED")

    @staticmethod
    def interrupt(signum, frame):
        error = DrillError(f"Interrupted by signal {signum}; recovering the owned release")
        error.exit_code = 128 + signum
        raise error

    def run(self, approved_image, review, accepted_cves, expires_utc, security_approved=False):
        status, handlers = 0, {}
        try:
            require(self.directory is not None, "Supply the prepared attempt directory")
            self.prepared = self.read("prepared.json")
            self.arn, self.dns = self.prepared["arn"], self.prepared["dns"]
            self.chart = self.directory / self.prepared["chart_file"]
            approval = self.verify_approval(approved_image, review, accepted_cves, expires_utc, security_approved)
            self.open_tty()
            self.log_file = (self.directory / "drill-validation.txt").open("x", encoding="utf-8")
            os.chmod(self.directory / "drill-validation.txt", 0o600)
            state = self.validate_prepared()
            self.save("security-approval.json", approval)
            for sig in (signal.SIGINT, signal.SIGTERM):
                handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, self.interrupt)
            self.repair_access(state)
            self.align_baseline()
            self.introduce_failure()
            self.observe_failure()
            self.pause()
        except (Exception, KeyboardInterrupt) as exc:
            status = getattr(exc, "exit_code", 130 if isinstance(exc, KeyboardInterrupt) else 1)
            self.log(f"STOP: {exc}")
        finally:
            if self.recovery_armed or self.alignment_armed:
                for sig in (signal.SIGINT, signal.SIGTERM):
                    signal.signal(sig, signal.SIG_IGN)
                try:
                    if self.recovery_armed:
                        self.recover()
                    else:
                        status = status or 1
                        self.rescue_alignment()
                except Exception as exc:
                    status = 1
                    self.log(f"RECOVERY_FAILED: {exc}; inspect the saved protected rollback revision")
                finally:
                    for sig in handlers:
                        signal.signal(sig, self.interrupt)
        try:
            if status == 0:
                self.verify_recovery()
            if self.log_file is not None:
                self.save("availability-summary.json", {"total": len(self.samples),
                    "failures": sum(not s["ready"] for s in self.samples), "samples": self.samples})
                self.log(f"OBSERVED_AVAILABILITY: {sum(s['ready'] for s in self.samples)}/{len(self.samples)}")
                self.log("This experiment does not establish the outstanding Day 104 version-rollback availability result.")
            if status == 0 and not self.evidence_error:
                self.log("HELM_IMAGE_FAILURE_DRILL_PASSED")
        except (Exception, KeyboardInterrupt) as exc:
            status = getattr(exc, "exit_code", 130 if isinstance(exc, KeyboardInterrupt) else 1)
            self.log(f"RECOVERY_VERIFICATION_FAILED: {exc}")
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
            if self.tty is not None:
                self.tty.close()
            if self.log_file is not None:
                self.log_file.close()
        return status or int(self.evidence_error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    prepare = sub.add_parser("prepare", help="Read current workloads, freeze chart and produce reviewable private evidence")
    prepare.add_argument("--directory", type=Path)
    run = sub.add_parser("run", help="Run only after fresh approval of this exact prepared image and plan")
    run.add_argument("--directory", required=True, type=Path)
    run.add_argument("--approved-image", required=True)
    run.add_argument("--review", required=True)
    run.add_argument("--accepted-cves", required=True, help="Comma-separated exact finding IDs; use 'none' only with no findings")
    run.add_argument("--expires-utc", required=True, help="New authorized UTC timestamp, for example YYYY-MM-DDTHH:MM:SSZ")
    run.add_argument("--security-approved", action="store_true")
    arguments = parser.parse_args()
    os.umask(0o077)
    try:
        drill = HelmImagePullDrill(Path(__file__).resolve().parents[1], directory=arguments.directory)
        if arguments.operation == "prepare":
            return drill.prepare()
        return drill.run(arguments.approved_image, arguments.review, arguments.accepted_cves,
                         arguments.expires_utc, arguments.security_approved)
    except (Exception, KeyboardInterrupt) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

