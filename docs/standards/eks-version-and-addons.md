# EKS version and add-ons

The source target is account `753833838884`, Stockholm (`eu-north-1`). Names and
ownership are defined in [the naming standard](eks-helm-naming-and-tags.md).

## Kubernetes and compute

| Setting | Selected value |
| --- | --- |
| Kubernetes version | `1.36` |
| Support policy | `STANDARD` |
| AWS Region | `eu-north-1` |
| Compute | EKS managed node group |
| Node architecture | Linux AMD64 |
| Initial worker count/type | Two `t3.small` On-Demand nodes |

## Version pins

| Add-on or controller | Pinned version |
| --- | --- |
| Amazon VPC CNI | `v1.22.4-eksbuild.14` |
| CoreDNS | `v1.14.7-eksbuild.35` |
| kube-proxy | `v1.36.0-eksbuild.65` |
| EKS Pod Identity Agent | `v1.4.1-eksbuild.3` |
| Managed Secrets Store CSI/ASCP provider | `v3.2.0-eksbuild.1` |
| AWS Load Balancer Controller chart/application | `3.6.3` / `v3.6.3` |

These pins were used in the earlier destination rebuild validation. The naming
cutover does not itself verify a version change. Recheck regional compatibility,
Kubernetes standard-support dates and all managed add-ons when changing a pin.

Managed add-ons supply core networking, DNS, Pod Identity and secret delivery.
The load-balancer controller is a separate Helm release. Metrics Server is
required before enabling the reference HPA configuration. Extended-support
billing is excluded from this development configuration; upgrades require their
own plan and readiness verification.
