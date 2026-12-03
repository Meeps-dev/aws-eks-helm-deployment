# Day 99 — Application Preflight Summary

> Historical capture: image names, source layout, tests and approval statements
> below describe the Day 99 preflight, not the current source or live cutover.
> See [current names](../../standards/eks-helm-naming-and-tags.md) and
> [the evidence index](../README.md).

## Runtime and tests

- Application runtime: Python 3.12
- Validated locally with Python 3.12.9
- Test result: 16 tests passed
- One non-blocking Starlette TestClient deprecation warning was recorded

## Container validation

- Image: `meeps-users-posts-api:eks-helm-preflight`
- Platform: Linux AMD64
- Multi-stage Docker build completed successfully
- Container started and responded successfully

## Application endpoints

- `GET /` confirms the API is running
- `GET /health` is the process liveness endpoint
- `GET /ready` verifies required database connectivity
- `/health` remained successful during a PostgreSQL outage
- `/ready` returned HTTP 503 while PostgreSQL was unavailable
- `/ready` recovered after PostgreSQL restarted

## PostgreSQL and migrations

- PostgreSQL 15 was validated through Docker Compose
- Alembic migration head: `8a9f3c2d1e70`
- Required tables were created:
  - `alembic_version`
  - `users`
  - `posts`

## CRUD and persistence

- User creation and retrieval succeeded
- Post creation and retrieval succeeded
- Duplicate email correctly returned HTTP 409
- Post creation for an unknown user correctly returned HTTP 404
- The API container was force-recreated
- Previously created records remained available from PostgreSQL

## Security

- The local `.env` file was excluded from Git
- The database password was absent from captured logs
- The database password was absent from repository files
- Only placeholder values remain in `.env.example`

## Cleanup

- Local API container removed
- Local PostgreSQL container removed
- Local PostgreSQL volume removed
- Local Compose network removed
- Temporary local credentials removed
- No AWS infrastructure was created during preflight

## Result

The application is approved as the EKS and Helm deployment baseline.
