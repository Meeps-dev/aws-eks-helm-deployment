import collections
import re
import sys
from pathlib import Path

import yaml


review_dir = Path(sys.argv[1])
digest = sys.argv[2]

assert re.fullmatch(r"sha256:[a-f0-9]{64}", digest)

expected_image = (
    "example.invalid/meeps-users-posts-api@" + digest
)

expected = {
    "dev": [
        "ConfigMap",
        "Deployment",
        "Service",
        "Ingress",
        "PodDisruptionBudget",
    ],
    "prod": [
        "Namespace",
        "ServiceAccount",
        "ConfigMap",
        "Deployment",
        "Service",
        "Ingress",
        "PodDisruptionBudget",
        "HorizontalPodAutoscaler",
        "NetworkPolicy",
        "SecretProviderClass",
    ],
    "dev-migration": [
        "ConfigMap",
        "Job",
    ],
}

for overlay, kinds in expected.items():
    path = review_dir / f"{overlay}.yaml"

    documents = [
        doc for doc in yaml.safe_load_all(path.read_text())
        if doc
    ]

    assert collections.Counter(
        doc["kind"] for doc in documents
    ) == collections.Counter(kinds), overlay

    resources = {doc["kind"]: doc for doc in documents}

    namespace = (
        "meeps-prod" if overlay == "prod" else "meeps-dev"
    )

    for doc in documents:
        if doc["kind"] != "Namespace":
            assert doc["metadata"]["namespace"] == namespace

    config = resources["ConfigMap"]

    assert config["data"] == {
        "DATABASE_SECRET_FILE":
            "/mnt/secrets-store/database.json"
    }

    config_name = config["metadata"]["name"]

    assert config_name.startswith("meeps-api-config-")

    workload_kind = (
        "Job" if overlay == "dev-migration" else "Deployment"
    )

    workload = resources[workload_kind]
    pod = workload["spec"]["template"]["spec"]
    container = pod["containers"][0]

    assert container["image"] == expected_image
    assert pod["serviceAccountName"] == "meeps-api"
    assert pod["automountServiceAccountToken"] is False

    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["runAsUser"] == 10001
    assert pod["securityContext"]["runAsGroup"] == 10001

    assert pod["securityContext"]["seccompProfile"]["type"] == (
        "RuntimeDefault"
    )

    security = container["securityContext"]

    assert security["allowPrivilegeEscalation"] is False
    assert security["readOnlyRootFilesystem"] is True
    assert security["capabilities"]["drop"] == ["ALL"]

    assert container["envFrom"][0]["configMapRef"]["name"] == (
        config_name
    )

    volume = next(
        v for v in pod["volumes"]
        if v["name"] == "application-secrets"
    )

    assert volume["csi"]["readOnly"] is True
    assert volume["csi"]["driver"] == "secrets-store.csi.k8s.io"

    assert volume["csi"]["volumeAttributes"][
        "secretProviderClass"
    ] == "meeps-api-database"

    mount = next(
        m for m in container["volumeMounts"]
        if m["name"] == "application-secrets"
    )

    assert mount["readOnly"] is True
    assert mount["mountPath"] == "/mnt/secrets-store"

    if workload_kind == "Deployment":
        assert container["startupProbe"]["httpGet"]["path"] == "/health"
        assert container["livenessProbe"]["httpGet"]["path"] == "/health"
        assert container["readinessProbe"]["httpGet"]["path"] == "/ready"

        assert len(pod["topologySpreadConstraints"]) == 2

        labels = workload["spec"]["template"]["metadata"]["labels"]

        selectors = resources["Service"]["spec"]["selector"]

        assert all(labels.get(k) == v for k, v in selectors.items())

        assert resources["Service"]["spec"]["type"] == "ClusterIP"

        assert resources["PodDisruptionBudget"]["spec"][
            "maxUnavailable"
        ] == 1

    if overlay == "dev":
        assert workload["spec"]["replicas"] == 2

        assert container["resources"]["requests"] == {
            "cpu": "100m",
            "memory": "128Mi",
        }

        ingress = resources["Ingress"]

        assert ingress["spec"]["rules"][0]["host"] == (
            "api.dev.example.com"
        )

        assert ingress["metadata"]["annotations"][
            "alb.ingress.kubernetes.io/scheme"
        ] == "internal"

    if overlay == "prod":
        assert "replicas" not in workload["spec"]

        assert container["resources"]["requests"] == {
            "cpu": "250m",
            "memory": "256Mi",
        }

        hpa = resources["HorizontalPodAutoscaler"]["spec"]

        assert hpa["minReplicas"] == 3
        assert hpa["maxReplicas"] == 10

        assert hpa["scaleTargetRef"]["name"] == "meeps-api"

        ingress = resources["Ingress"]

        assert ingress["spec"]["rules"][0]["host"] == (
            "api.example.com"
        )

        annotations = ingress["metadata"]["annotations"]

        assert annotations["alb.ingress.kubernetes.io/scheme"] == (
            "internet-facing"
        )

        assert annotations["alb.ingress.kubernetes.io/ssl-redirect"] == "443"

        spc = resources["SecretProviderClass"]["spec"]

        assert spc["parameters"]["usePodIdentity"] == "true"

        assert "meeps/eks-helm/prod/database" in (
            spc["parameters"]["objects"]
        )

        assert not spc.get("secretObjects")

        assert resources["Namespace"]["metadata"]["labels"][
            "pod-security.kubernetes.io/enforce"
        ] == "restricted"

    if overlay == "dev-migration":
        assert container["command"] == ["python", "-m", "alembic"]
        assert container["args"] == ["upgrade", "head"]

    assert "Secret" not in resources

    print(f"{overlay}: {len(documents)} resources — PASSED")

print("KUSTOMIZE_RESOURCE_INVENTORY_PASSED")
print("KUSTOMIZE_IMMUTABLE_IMAGES_PASSED")
print("KUSTOMIZE_CONFIGMAP_REFERENCES_PASSED")
print("KUSTOMIZE_SECURITY_CONFIGURATION_PASSED")
print("KUSTOMIZE_ENVIRONMENT_SEPARATION_PASSED")
print("ALL_KUSTOMIZE_VALIDATIONS_PASSED")
