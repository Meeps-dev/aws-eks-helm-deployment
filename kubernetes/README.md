# Kubernetes Platform Manifests

This directory contains shared platform manifests. Application packaging is
in the top-level [Helm](../helm/meeps-api/) and
[Kustomize](../kustomize/README.md) directories.

## Layout

```text
kubernetes/
└── platform/
    ├── application-identity/  # Development namespace and ServiceAccount
    ├── secrets/               # Development SecretProviderClass
    └── tests/                 # Platform integration validation Pods
```

## Ownership

The development Helm release reuses the namespace, ServiceAccount and
SecretProviderClass supplied by `platform/`. Their creation is disabled in
`helm/meeps-api/values-dev.yaml`.

The [Kustomize package](../kustomize/README.md) provides an alternative application
configuration for rendering and validation. Do not apply its overlays over
the Helm-managed application release.

The top-level `helm/` directory contains application and platform Helm
configuration. The top-level `kustomize/` directory contains the alternative
application base and overlays. `kubernetes/platform/` holds shared platform
prerequisites reused by the development Helm release.

## Validation

Use a Python environment with the dependencies in
`scripts/kustomize-validation-requirements.txt` installed. From the repository
root, run:

```bash
bash scripts/validate-packaging.sh
```

Set `PYTHON` to that environment's Python executable if it is different from
the default `python3`.

This checks Helm and Kustomize packaging without deploying resources.
