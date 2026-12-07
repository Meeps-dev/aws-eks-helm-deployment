# Application commands

Run these commands from the repository root. They read the account, Region,
profile, Terraform directory, and kubeconfig from `scripts/eks-target.json`.
Sign in to that profile first. Each subcommand supports `--help` without cloud
access or local deployment files.

```bash
bash application/users-posts-app/scripts/package.sh --tag release-20261202-1
bash application/users-posts-app/scripts/deploy.sh --image-digest "$IMAGE_DIGEST"
bash application/users-posts-app/scripts/rollback.sh --revision "$HELM_REVISION"
```

Choose an unused image tag. Packaging builds the nested application for
`linux/amd64`, publishes it to destination ECR, and prints `VERIFIED_IMAGE`.
Set `IMAGE_DIGEST` to the full `sha256:...` value after `@` in that output.
Deployment requires that digest to exist in the verified destination repository.

Deployment first runs migrations in the separate `users-posts-schema` Helm release,
which contains only `users-posts-schema-config` and `users-posts-migrate`. It leaves the existing API
Deployment `users-posts-api` running. A migration failure stops the application upgrade; successful
deployment verifies readiness and removes the transient schema release.

Set `HELM_REVISION` to an explicit successful application revision from Helm
history. Rollback restores that revision's verified destination image and waits
for readiness. It does not downgrade the database schema, so select a revision
compatible with the current schema.

The earlier systemd/EC2 deploy, rollback, and ZIP scripts are retained under
[`legacy-ec2/`](legacy-ec2/README.md), disabled unless explicitly opted in. Their
systemd artifact and original bundle layout are unavailable here. The shared
`health-check.sh` remains a bounded HTTP health checker.

The application Helm release is `users-posts-dev`, chart
`helm/users-posts-chart/`. Its Service is `users-posts-svc`. The wrappers verify
account `753833838884` in `eu-north-1` through the tracked target rather than
accepting an unrelated current shell context. Source naming changes require
separate live rollout and persistence verification before being recorded as a
completed cutover.

The 2 December 2026 naming cutover passed live health, routing, verified TLS and
restart-persistence checks; the old release and identity were retired. See
[the sanitized verification record](../../../docs/evidence/migration-2026-12-02/naming-cutover-validation.json).
