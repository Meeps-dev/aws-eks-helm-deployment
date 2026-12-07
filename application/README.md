# Users and Posts application

FastAPI API with SQLAlchemy, PostgreSQL, Alembic migrations and an immutable
Linux AMD64 container image. This source directory is
`application/users-posts-app/`; the local image and destination ECR repository
are named `users-posts-app`.

## Layout

- `app/`: API routes, schemas, models, configuration and database access.
- `alembic/`: schema migration history.
- `tests/`: isolated application tests.
- `Dockerfile`: non-root runtime image and dependency build.
- `compose.yaml`: local API/PostgreSQL preflight.
- [scripts/](scripts/README.md): guarded EKS image/deploy/rollback wrappers.

For local development, create/activate `.venv`, install the pinned requirements
and development requirements, then run `python -m pytest` from this directory.
Copy `.env.example` to a private `.env` and configure local-only values for
Compose. Its project name is `users-posts-app`; the default local image is
`users-posts-app:compose`, with an explicit `APP_IMAGE` override supported. Keep
environment files and credentials out of Git.

## EKS packaging

The repository-root [chart](../../helm/users-posts-chart/) is named
`users-posts-chart`. Application release `users-posts-dev` manages Deployment
`users-posts-api` and Service `users-posts-svc`. Shared namespace `meeps-dev`,
ServiceAccount `users-posts-sa`, SecretProviderClass `users-posts-db-secrets` and
the Stockholm RDS CA are platform prerequisites. The API reads its database
connection from the CSI-mounted file and uses verified PostgreSQL TLS.

Use [the root script guide](../../scripts/README.md) for destination selection.
Use [application commands](scripts/README.md) for image delivery and release
operations. A source folder rename does not rename an image or live resource;
those identities are explicitly defined in [the naming standard](../../docs/standards/eks-helm-naming-and-tags.md).

The account rebuild used fresh data. Alembic reconstructs schema, not records
from the abandoned source account. Existing diary/evidence captures are dated
history and may refer to earlier source paths or names.

The current live resource names passed the 2 December 2026 naming-cutover checks.
See [the verification record](../../docs/evidence/migration-2026-12-02/naming-cutover-validation.json)
for the deployed image, ready replicas and database-preservation results.
