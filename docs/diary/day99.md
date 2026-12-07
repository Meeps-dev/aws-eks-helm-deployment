# Day 99 — Local application and infrastructure preflight

> Historical checkpoint, reconstructed from the committed [application preflight summary](../evidence/day99/application-preflight-summary.md) and [Day 99 evidence index](../evidence/day99/README.md). It describes the original local application and source-account preparation, not the present Stockholm deployment.

## Objective

Establish a known-good FastAPI/PostgreSQL application and validate the local container, migration and delivery prerequisites before moving to EKS.

## Implementation and validation

- Validated Python 3.12 (locally 3.12.9); 16 tests passed, with one non-blocking Starlette TestClient deprecation warning.
- Built and ran the Linux AMD64 multi-stage container using Docker and Compose.
- Validated PostgreSQL 15 and Alembic head `8a9f3c2d1e70`; `users`, `posts` and `alembic_version` tables were created.
- Tested root, process health, database readiness, user/post creation and retrieval, duplicate email rejection (409) and unknown-user post creation (404).
- Recreated the API container and verified database records remained available.
- Validated environment configuration and prepared the infrastructure toolchain and remote-state prerequisites. Separate state evidence belongs to the original account.

## Intentional failure and fix

During the PostgreSQL outage, `/health` remained successful and `/ready` returned 503. Readiness recovered when PostgreSQL restarted. This established that process liveness and dependency readiness are independent checks.

## Security, cost and cleanup

The captured preflight reports that the local password was absent from logs and repository files, `.env` was excluded from Git and only placeholders remained in `.env.example`. Local containers, volume, network and temporary credentials were removed. No AWS infrastructure was created by the local application preflight; this does not contradict separate remote-state preparation evidence.

## Key lesson

Validate application behaviour, persistence and failure semantics before provisioning cloud infrastructure. A healthy container process alone is not sufficient to prove the database-backed API is ready.

Evidence: [original captures and screenshots](../evidence/day99/README.md). Preserve historical names and test counts exactly as captured.
