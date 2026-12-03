# EKS Control-Plane Module

Current project target: AWS `753833838884` / Stockholm (`eu-north-1`).
This module is shared source; actual IDs and status come from the selected
private destination root. See [the naming standard](../../../../docs/standards/eks-helm-naming-and-tags.md).

Creates:

- Amazon EKS control plane
- CloudWatch control-plane log group
- API-only authentication configuration
- Dedicated administrator access entry
- Cluster-wide administrator access-policy association

## Endpoint access

Private endpoint: enabled
Public endpoint: enabled
Public CIDRs: restricted IPv4 /32 networks only

### Authentication
Authentication mode: API
Bootstrap cluster-creator administration: disabled

The module does not manage aws-auth.
### Logging
Enabled control-plane log types:
- API server
- Audit
- Authenticator
- Controller manager
- Scheduler

## Add-on ownership
Default unmanaged add-ons are disabled.

Pinned EKS-managed add-ons must be declared before the complete infrastructure plan is applied.
## Deletion
Deletion protection remains disabled because this is a temporary cost-controlled development environment.
