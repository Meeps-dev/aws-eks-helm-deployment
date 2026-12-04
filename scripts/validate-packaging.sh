#!/usr/bin/env bash

set -euo pipefail

# Rendering and linting must never refresh an AWS endpoint through PATH shims.
export MEEPS_EKS_AUTO_REFRESH=0

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$ROOT"

PYTHON="${PYTHON:-python3}"

CHART="helm/users-posts-chart"
KUBE_VERSION="1.36.0"

REVIEW_DIR="$(mktemp -d)"

trap 'rm -rf "$REVIEW_DIR"' EXIT

DIGEST="$(
  "$PYTHON" -c '
import yaml
from pathlib import Path

values = yaml.safe_load(
    Path("helm/users-posts-chart/values.yaml").read_text()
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

helm template users-posts-dev "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml" \
  > "$REVIEW_DIR/helm-dev.yaml"

helm template users-posts-dev "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml" \
  --set ingress.enabled=true \
  > "$REVIEW_DIR/helm-dev-ingress.yaml"

helm template users-posts-prod "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-prod \
  -f "$CHART/values-prod.yaml" \
  --set ingress.enabled=true \
  > "$REVIEW_DIR/helm-prod.yaml"

helm template users-posts-schema "$CHART" \
  --kube-version "$KUBE_VERSION" \
  --namespace meeps-dev \
  -f "$CHART/values-dev.yaml" \
  --set deployment.enabled=false \
  --set migration.enabled=true \
  > "$REVIEW_DIR/helm-migration.yaml"

echo "HELM_RENDER_PASSED"

echo
echo "=== KUSTOMIZE RENDERING ==="

kubectl kustomize kustomize/base \
  > "$REVIEW_DIR/base.yaml"

for OVERLAY in dev prod dev-migration
do
  kubectl kustomize "kustomize/overlays/$OVERLAY" \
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

resource_names = {
    "Deployment": "users-posts-api", "Service": "users-posts-svc",
    "PodDisruptionBudget": "users-posts-pdb", "Ingress": "users-posts-ingress",
    "HorizontalPodAutoscaler": "users-posts-hpa", "NetworkPolicy": "users-posts-netpol",
    "ServiceAccount": "users-posts-sa", "SecretProviderClass": "users-posts-db-secrets",
    "Job": "users-posts-migrate",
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
    resources = {doc["kind"]: doc for doc in documents}
    namespace = "meeps-prod" if name == "helm-prod" else "meeps-dev"
    release = (
        "users-posts-schema" if name == "helm-migration"
        else "users-posts-prod" if name == "helm-prod"
        else "users-posts-dev"
    )
    config_name = "users-posts-schema-config" if name == "helm-migration" else "users-posts-config"
    image_repository = (
        "example.invalid/users-posts-app" if name == "helm-prod"
        else "753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app"
    )

    for doc in documents:
        kind = doc["kind"]

        assert kind != "Secret"
        if kind == "Namespace":
            assert doc["metadata"]["name"] == namespace
        else:
            assert doc["metadata"]["namespace"] == namespace
            assert doc["metadata"]["name"] == (config_name if kind == "ConfigMap" else resource_names[kind])
        assert doc["metadata"]["labels"]["app.kubernetes.io/name"] == "users-posts-chart"
        assert doc["metadata"]["labels"]["app.kubernetes.io/instance"] == release

        if kind == "ConfigMap":
            assert doc["data"] == {
                "DATABASE_SECRET_FILE":
                    "/mnt/secrets-store/database.json"
            }

        if kind == "SecretProviderClass":
            assert not doc["spec"].get("secretObjects")
            assert doc["spec"]["parameters"]["region"] == "eu-north-1"

        if kind not in {"Deployment", "Job"}:
            continue

        pod = doc["spec"]["template"]["spec"]
        container = pod["containers"][0]

        assert container["image"] == image_repository + "@" + digest
        assert pod["serviceAccountName"] == "users-posts-sa"
        assert pod["automountServiceAccountToken"] is False
        assert container["envFrom"] == [{"configMapRef": {"name": config_name}}]
        assert pod["volumes"][0]["csi"]["volumeAttributes"]["secretProviderClass"] == "users-posts-db-secrets"
        labels = doc["spec"]["template"]["metadata"]["labels"]
        assert labels["app.kubernetes.io/name"] == "users-posts-chart"
        assert labels["app.kubernetes.io/instance"] == release
        assert labels["app.kubernetes.io/component"] == ("migration" if kind == "Job" else "api")

        security = pod["securityContext"]

        assert security["runAsNonRoot"] is True
        assert security["runAsUser"] == 10001
        assert security["seccompProfile"]["type"] == "RuntimeDefault"

        security = container["securityContext"]

        assert security["allowPrivilegeEscalation"] is False
        assert security["readOnlyRootFilesystem"] is True
        assert security["capabilities"]["drop"] == ["ALL"]

        if kind == "Deployment":
            assert pod["terminationGracePeriodSeconds"] == 90
            assert container["lifecycle"]["preStop"]["exec"]["command"] == [
                "python", "-c", "import time; time.sleep(40)"
            ]
            assert container["readinessProbe"]["httpGet"]["path"] == "/ready"
            assert container["livenessProbe"]["httpGet"]["path"] == "/health"
            assert container["startupProbe"]["httpGet"]["path"] == "/health"
            assert resources["Service"]["spec"]["selector"] == doc["spec"]["selector"]["matchLabels"]
            assert resources["PodDisruptionBudget"]["spec"]["selector"]["matchLabels"] == resources["Service"]["spec"]["selector"]

    if "Ingress" in resources:
        assert resources["Ingress"]["spec"]["rules"][0]["http"]["paths"][0]["backend"]["service"]["name"] == resources["Service"]["metadata"]["name"]
    if "HorizontalPodAutoscaler" in resources:
        assert resources["HorizontalPodAutoscaler"]["spec"]["scaleTargetRef"]["name"] == resources["Deployment"]["metadata"]["name"]
    if "NetworkPolicy" in resources:
        pod_labels = resources["Deployment"]["spec"]["template"]["metadata"]["labels"]
        assert all(pod_labels.get(key) == value for key, value in resources["NetworkPolicy"]["spec"]["podSelector"]["matchLabels"].items())

    print(f"{name}: {len(documents)} resources — PASSED")

print("HELM_MANIFEST_SECURITY_VALIDATION_PASSED")
print("HELM_KUSTOMIZE_IMAGE_CONSISTENCY_PASSED")
PY

if helm template users-posts-dev "$CHART" \
  --namespace meeps-dev --set deployment.enabled=true --set migration.enabled=true \
  > "$REVIEW_DIR/invalid-combined.yaml" 2> "$REVIEW_DIR/invalid-combined.err"; then
  echo "ERROR: the chart allowed application deployment and schema migration together."
  exit 1
fi

if helm template users-posts-schema "$CHART" \
  --namespace meeps-dev --set deployment.enabled=false --set migration.enabled=true \
  --set names.schemaConfigMap=users-posts-config \
  > "$REVIEW_DIR/invalid-shared-config.yaml" 2> "$REVIEW_DIR/invalid-shared-config.err"; then
  echo "ERROR: the chart allowed schema and application releases to share a ConfigMap."
  exit 1
fi

echo "HELM_SCHEMA_RELEASE_ISOLATION_PASSED"

echo
echo "ALL_PACKAGING_VALIDATIONS_PASSED"
