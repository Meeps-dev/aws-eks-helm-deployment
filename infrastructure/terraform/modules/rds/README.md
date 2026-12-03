# Private PostgreSQL module

Provides the private `users_posts` database for the active account
`753833838884` in Stockholm (`eu-north-1`). It creates the database subnet group,
security group and encrypted RDS instance; ingress is restricted to the selected
EKS workload security group. Public access is disabled.

The development root selects PostgreSQL 15.20 and `db.t4g.micro`. RDS manages
administrator credentials in Secrets Manager. The application uses a separate
`meeps_app` role and secret outside Terraform state, read through
`users-posts-sa` / `users-posts-db-secrets`. Use verified TLS with the Stockholm
CA bundle, never the administrator credential in the API Pod.

The current module is a fresh-database configuration; it has no snapshot-restore
input. Alembic schema migrations do not recover abandoned account records.
Development deletion defaults skip the final snapshot and remove automated
backups. Verify independent backup/restore evidence before reviewing deletion.

See [the active runbook](../../../../docs/runbooks/aws-account-migration.md) and
[cost/cleanup guide](../../../../docs/cost-security-notes/eks-helm-cost-and-cleanup.md).
