# ALB Rolling Deployment Troubleshooting

## HTTP 502 During Rolling Replacement

- Symptom: Kubernetes rollout succeeded, but external requests intermittently returned HTTP 502.
- Evidence: Two ALB-generated 502 errors and two target connection errors.
- Likely cause: Application termination preceding ALB target deregistration.
- Remediation: ALB readiness gates, 40-second PreStop delay and 90-second termination grace period.
- Result: Protected rolling replacement completed with zero failed requests out of 116.

## External Connectivity Timeouts

- Symptom: HTTP status 000 and client-side request timeouts before deployment.
- Investigation: Verified the operator allowlist, DNS resolution, individual ALB addresses and CloudWatch metrics.
- Findings: No corresponding recorded backend 5XX or target connection errors. Maximum recorded target response time was 11.28 ms.
- Assessment: Intermittent client-to-ALB connectivity was suspected but not conclusively established.
- Action: Preserve diagnostics and establish stable connectivity before attempting another release.

## Empty Helm Rollback Revision

- Symptom: strconv.Atoi parsing an empty revision.
- Cause: Rollback revision variable was not initialized.
- Resolution: Retrieve the protected revision from the saved baseline and verify Helm history before execution.

## Rollback Safety

- Verify both image digests and security assessments.
- Select a revision retaining graceful termination and the correct Ingress configuration.
- Monitor external availability throughout the rollback.
- Verify application version, healthy target registration and original database records.
- Never assume a Helm rollback reverses database migrations.