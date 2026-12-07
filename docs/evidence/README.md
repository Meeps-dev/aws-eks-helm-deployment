# Captured verification evidence

Evidence is a snapshot of a particular run. Keep original stdout, generated
manifests, image metadata, test records and screenshots unchanged. Old account
IDs, regions, paths and resource names remain truthful capture data; they are
not current configuration instructions.

| Directory | Historical context |
| --- | --- |
| [day99](day99/README.md) | Original local application/Compose and infrastructure preflight |
| [day100](day100/README.md) | Original source-account EKS infrastructure checkpoint |
| [day101](day101/README.md) | Original source-account controller and identity checkpoint |
| [day102](day102/README.md) | Original source-account Helm/Kustomize and image-delivery checkpoint |
| [day103](day103/README.md) | Original source-account RDS/application captures, plus separately dated [Stockholm security verification](day103/stockholm-security-validation.txt) |
| [day104](day104/README.md) | Stockholm ingress and graceful replacement; controlled rollback availability acceptance remains pending |
| [day105](day105/README.md) | Failure drills and cleanup evidence inventory; actual reports must be verified |
| [migration-2026-12-02](migration-2026-12-02/README.md) | Stockholm rebuild, pre-cutover script checks and the separately verified naming cutover |

When source-account details appear in the original checkpoints, they refer to
account `256748318717` in London (`eu-west-2`). The active destination is
`753833838884` in Stockholm (`eu-north-1`). Earlier names such as `meeps-api`,
`meeps-users-posts-api` and the former source layout must not be substituted into
current commands. See [the naming contract](../standards/eks-helm-naming-and-tags.md).

The naming cutover has its own [verified record](migration-2026-12-02/naming-cutover-validation.json).
Earlier snapshots remain separate; editing or renaming captured output is not a
substitute for new verification evidence.
