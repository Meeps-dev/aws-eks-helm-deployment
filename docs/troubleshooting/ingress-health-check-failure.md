# Ingress health-check failure — diagnosis and recovery

## Context and symptom

The ALB normally checks `/ready` on traffic port 8000 with success code 200. An intentionally invalid path such as `/invalid-health-check` returns 404; AWS can mark registered targets unhealthy with `Target.ResponseCodeMismatch`. The Service may still select the same Pods. With all targets unhealthy, ALB fail-open routing can still serve client requests, so external HTTP 200 does not invalidate the health-check diagnosis.

**Evidence status:** the Day 105 report was not present in the inspected remote branch. See [local evidence inventory](../evidence/day105/README.md). Do not treat these expected symptoms as measured results.

## Debugging commands

```bash
kubectl describe ingress users-posts-ingress -n meeps-dev
kubectl get ingress users-posts-ingress -n meeps-dev -o yaml
kubectl get service users-posts-svc -n meeps-dev -o yaml
kubectl get targetgroupbinding -n meeps-dev
kubectl logs -n kube-system deployment/aws-load-balancer-controller --all-pods=true --since=20m
```

Read the associated AWS target group's `HealthCheckPath`, `Matcher.HttpCode` and target-health reason codes using `aws elbv2 describe-target-groups` and `aws elbv2 describe-target-health` with the verified binding ARN. Service annotations can override corresponding Ingress annotations. Check both before attributing a failure to the controller.

## Recovery

Restore the Ingress annotation to the known-good path; the Helm template already contains this desired value. If emergency restoration is needed in the existing authorized destination:

```bash
kubectl annotate ingress users-posts-ingress -n meeps-dev \
  alb.ingress.kubernetes.io/healthcheck-path=/ready --overwrite
```

Wait for the controller to reconcile the AWS target group and confirm the actual path is `/ready`, matcher is 200, both current Pod IPs are healthy and an external `/ready` request returns 200. Do not modify the AWS target group manually or accept 404 as a healthy response. An application restart is not required for this path-only change.

## Prevention

Use an application-owned readiness endpoint that exercises required dependencies; validate Ingress annotations, preserve target-health diagnostics and avoid conflating successful controller reconciliation with a healthy application.
