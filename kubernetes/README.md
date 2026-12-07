# Kubernetes Platform Manifests

This directory contains shared platform manifests. Application packaging is
in the top-level [Helm](../helm/users-posts-chart/) and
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
`helm/users-posts-chart/values-dev.yaml`.

The development prerequisites are namespace `meeps-dev`, ServiceAccount
`users-posts-sa`, SecretProviderClass `users-posts-db-secrets`, and TLS ConfigMap
`meeps-rds-ca`. Workloads use application labels `name=users-posts-chart` and
`instance=users-posts-dev` under `app.kubernetes.io/`. The EKS Pod Identity
association must use the same namespace and ServiceAccount name. The AWS IAM
role and Secrets Manager secret path are separate identities and retain their
existing names.

The active SecretProviderClass and diagnostics select Stockholm (`eu-north-1`).
Use `platform/database-tls/configmap-stockholm.yaml` for its regional CA bundle;
the London bundle and its original ConfigMap are legacy references.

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

## Database credential bootstrap Pod

`platform/tests/database-bootstrap.yaml` prepares `meeps-db-bootstrap` for
`scripts/bootstrap-rds-credentials.py`. It defaults to the new Stockholm image
and CA bundle. When reusing it, update the image and `MEEPS_RDS_CA_FILE` together
with the destination's `meeps-rds-ca` ConfigMap. The namespace and `users-posts-sa`
ServiceAccount must already exist.

Apply the Pod to the verified destination context and wait for it to be ready.
Then run the credential helper with the destination metadata directory containing
`rds.json`, `identity.json`, and `master-secret-arn.txt`:

```bash
kubectl apply -f kubernetes/platform/tests/database-bootstrap.yaml
kubectl wait -n meeps-dev --for=condition=Ready pod/meeps-db-bootstrap --timeout=180s
python3 scripts/bootstrap-rds-credentials.py "$BOOTSTRAP_METADATA_DIR" \
  --ca-file /mnt/rds-ca/eu-north-1-bundle.pem
kubectl delete pod -n meeps-dev meeps-db-bootstrap
```

The newly created application secret needs one initial version containing
`{"database_url":"NOT_CONFIGURED"}` before the helper runs. Initialize it only
when Secrets Manager metadata confirms it has no versions; never overwrite an
initialized credential with this marker. The helper supplies credentials over
exec stdin and stores the resulting connection URL in Secrets Manager. The Pod
contains no credentials, mounts no database secret, and expires after 30 minutes.
