# Image-pull failure and controlled Helm recovery

## Context and expected failure

The image reference is `753833838884.dkr.ecr.eu-north-1.amazonaws.com/users-posts-app@sha256:...`. A syntactically valid digest absent from ECR can render successfully but fail at kubelet image retrieval. The deployment strategy (`maxSurge: 1`, `maxUnavailable: 0`) should retain existing ready replicas while a new Pod enters `ErrImagePull` or `ImagePullBackOff`. Helm can time out while waiting for the replacement. Neither old replica retention nor uninterrupted traffic should be assumed without measurement.

**Evidence status:** the operator marked the Day 105 image-pull drill checklist complete, but the actual report and fresh image approval were not inspected. Do not invent a failed revision, Pod event, duration or recovery marker. Separate recorded Day 104 recovery: revision 5 -> candidate 6 -> restored 7, with v1.0.1 and database records verified. See [the actual rollback evidence](../evidence/day104/helm-rollback-validation.txt).

## Diagnostic commands

```bash
kubectl get pods -n meeps-dev -o wide
kubectl get deployment users-posts-api -n meeps-dev -o yaml
kubectl get events -n meeps-dev --sort-by=.lastTimestamp
helm status users-posts-dev -n meeps-dev
helm history users-posts-dev -n meeps-dev
```

Describe the failed Pod by its observed name. Verify the exact repository and digest using `aws ecr describe-images`; distinguish a missing digest from credential, network or platform errors. Check the failed release status, current replica availability, and ALB target health.

## Recovery procedure

Select an existing successful protected Helm revision using the saved baseline and history. Confirm the selected revision retains the correct ALB CIDR, valid immutable image, preStop hook, 90-second termination grace, and isolated schema migration settings. Verify current security approval for that exact image before another deployment. The original temporary approval expired; this guide is not authorization to restart the live drill.

```bash
# Set ROLLBACK_REVISION explicitly from the verified baseline before running.
: "${ROLLBACK_REVISION:?Set the verified protected Helm revision}"
helm rollback users-posts-dev "$ROLLBACK_REVISION" -n meeps-dev \
  --no-hooks --wait --timeout 5m
kubectl rollout status deployment/users-posts-api -n meeps-dev --timeout=300s
```

An actual failed release is retained for diagnosis before manual rollback; do not run the rollback command when no new revision was created. The rollback generates another revision rather than changing the history counter back to the old value. Restore the exact valid digest, verify both ready replicas and their ALB gates, two healthy targets, original API version and persisted records. Helm rollback does not revert Alembic migrations or Git commits.

## Prevention

Verify artifact existence and platform digest before rollout; validate image security and render manifests, retain prior approved images, protect incoming and outgoing Pods, and monitor real requests throughout release changes. Distinguish successful rollback from an all-phases zero-failure acceptance gate.
