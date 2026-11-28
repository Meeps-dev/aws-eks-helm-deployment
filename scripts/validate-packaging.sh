#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$ROOT"

PYTHON="${PYTHON:-python3}"

CHART="helm/meeps-api"
KUBE_VERSION="1.36.0"

REVIEW_DIR="$(mktemp -d)"

trap 'rm -rf "$REVIEW_DIR"' EXIT

DIGEST="$(
  "$PYTHON" -c '
import yaml
from pathlib import Path

values = yaml.safe_load(
    Path("helm/meeps-api/values.yaml").read_text()
)

print(values["image"]["digest"])
'
)"

echo "=== HELM LINT ==="

helm lint "$CHART" \
  --kube-version "$KUBE_VERSION"

helm lint "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml"

helm lint "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-prod \
  -f "$CHART/values-prod.yaml" \
  --set ingress.enabled=true

echo "HELM_LINT_PASSED"

echo
echo "=== HELM RENDERING ==="

helm template meeps-api "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml" \
  > "$REVIEW_DIR/helm-dev.yaml"

helm template meeps-api "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml" \
  --set ingress.enabled=true \
  > "$REVIEW_DIR/helm-dev-ingress.yaml"

helm template meeps-api "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-prod \
  -f "$CHART/values-prod.yaml" \
  --set ingress.enabled=true \
  > "$REVIEW_DIR/helm-prod.yaml"

helm template meeps-api "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml" \
  --set deployment.enabled=false \
  --set migration.enabled=true \
  > "$REVIEW_DIR/helm-migration.yaml"

echo "HELM_RENDER_PASSED"

echo
echo "=== KUSTOMIZE RENDERING ==="

kubectl kustomize kubernetes/base \
  > "$REVIEW_DIR/base.yaml"

for OVERLAY in dev prod dev-migration
do
  kubectl kustomize "kubernetes/overlays/$OVERLAY" \
    > "$REVIEW_DIR/$OVERLAY.yaml"

  echo "RENDER_PASSED: $OVERLAY"
done

echo
echo "=== KUSTOMIZE MANIFEST VALIDATION ==="

"$PYTHON" scripts/validate-kustomize.py \
  "$REVIEW_DIR" \
  "$DIGEST"

echo
echo "=== HELM MANIFEST VALIDATION ==="

"$PYTHON" - "$REVIEW_DIR" "$DIGEST" <<'PY'
import collections
import re
import sys
from pathlib import Path

import yaml

directory = Path(sys.argv[1])
digest = sys.argv[2]

assert re.fullmatch(r"sha256:[a-f0-9]{64}", digest)

expected = {
    "helm-dev": [
        "ConfigMap", "Deployment",
        "Service", "PodDisruptionBudget",
    ],
    "helm-dev-ingress": [
        "ConfigMap", "Deployment", "Service",
        "Ingress", "PodDisruptionBudget",
    ],
    "helm-prod": [
        "Namespace", "ServiceAccount", "ConfigMap",
        "SecretProviderClass", "Deployment",
        "Service", "Ingress", "PodDisruptionBudget",
        "HorizontalPodAutoscaler", "NetworkPolicy",
    ],
    "helm-migration": [
        "ConfigMap", "Job",
    ],
}

for name, kinds in expected.items():
    documents = [
        doc for doc in yaml.safe_load_all(
            (directory / f"{name}.yaml").read_text()
        )
        if doc
    ]

    assert collections.Counter(
        doc["kind"] for doc in documents
    ) == collections.Counter(kinds), name

    for doc in documents:
        kind = doc["kind"]

        assert kind != "Secret"

        if kind == "ConfigMap":
            assert doc["data"] == {
                "DATABASE_SECRET_FILE":
                    "/mnt/secrets-store/database.json"
            }

        if kind == "SecretProviderClass":
            assert not doc["spec"].get("secretObjects")

        if kind not in {"Deployment", "Job"}:
            continue

        pod = doc["spec"]["template"]["spec"]
        container = pod["containers"][0]

        assert container["image"].endswith("@" + digest)
        assert pod["serviceAccountName"] == "meeps-api"
        assert pod["automountServiceAccountToken"] is False

        security = pod["securityContext"]

        assert security["runAsNonRoot"] is True
        assert security["runAsUser"] == 10001
        assert security["seccompProfile"]["type"] == "RuntimeDefault"

        security = container["securityContext"]

        assert security["allowPrivilegeEscalation"] is False
        assert security["readOnlyRootFilesystem"] is True
        assert security["capabilities"]["drop"] == ["ALL"]

        if kind == "Deployment":
            assert container["readinessProbe"]["httpGet"]["path"] == "/ready"
            assert container["livenessProbe"]["httpGet"]["path"] == "/health"
            assert container["startupProbe"]["httpGet"]["path"] == "/health"

    print(f"{name}: {len(documents)} resources — PASSED")

print("HELM_MANIFEST_SECURITY_VALIDATION_PASSED")
print("HELM_KUSTOMIZE_IMAGE_CONSISTENCY_PASSED")
PY

echo
echo "ALL_PACKAGING_VALIDATIONS_PASSED"
