# Service selector failure — diagnosis and recovery

## Context and symptom

Release `users-posts-dev`, Service `users-posts-svc`, Deployment `users-posts-api`, namespace `meeps-dev`. Deliberately change only the component selector from `api` to `intentional-selector-failure` during an authorized isolated lab. The original selector must be saved before mutation. Healthy application containers can remain running while Service endpoints disappear. With IP targets, ALB reconciliation may deregister targets, show draining targets or leave no registered targets. A 503 is possible, not an invariant.

**Evidence status:** the live Day 105 report is not present in the inspected GitHub snapshot. See [local evidence inventory](../evidence/day105/README.md). The following is the diagnostic procedure and expected behavior, not a claim of observed failure or recovery.

## Debugging commands

Use these against the verified destination before teardown; do not introduce another failure after the security approval expires.

```bash
kubectl get pods -n meeps-dev -l app.kubernetes.io/instance=users-posts-dev --show-labels
kubectl get service users-posts-svc -n meeps-dev -o yaml
kubectl describe service users-posts-svc -n meeps-dev
kubectl get endpointslices -n meeps-dev -l kubernetes.io/service-name=users-posts-svc -o yaml
kubectl get targetgroupbinding -n meeps-dev
```

Inspect AWS target health for the ARN of the binding associated with the Service. Do not assume registered targets will merely become unhealthy; use the actual state and reason.

## Root cause

The expected selector is:

```yaml
app.kubernetes.io/name: users-posts-chart
app.kubernetes.io/instance: users-posts-dev
app.kubernetes.io/component: api
```

A selector that matches no Pods causes the EndpointSlice controller to remove the associated endpoints. The AWS Load Balancer Controller then reconciles the target registrations. This is a routing configuration fault, not necessarily a crashed API.

## Recovery

Restore the exact original selector from the private Day 105 baseline (`.git/day105/service-selector/original-selector.json`). Verify it against the Deployment's actual labels; do not overwrite unrelated selector keys or manually register Pod IPs in AWS. The Day 105 recovery command uses a JSON patch to replace `/spec/selector` with that original map. Permanent configuration remains owned by Helm.

Acceptance: two ready endpoints matching current Pod IPs, two healthy registered targets, external `/ready` returning 200 and the original selector restored. Preserve the original failure output, observed target states, and recovery report. The temporary mutation does not require an image rebuild.

## Prevention

Validate Service/Deployment selector consistency in CI, review EndpointSlices during troubleshooting, and maintain one application resource owner. Never mask the failure by weakening the health check or opening the ALB security group.
