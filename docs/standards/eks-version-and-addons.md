# EKS Version and Add-on Standard

## Kubernetes version

| Setting | Selected value |
|---|---|
| Kubernetes version | `1.36` |
| Support policy | `STANDARD` |
| AWS Region | `eu-west-2` |
| Compute type | EKS managed node group |
| Node architecture | AMD64 |

## Managed add-ons

| Add-on | Pinned version |
|---|---|
| Amazon VPC CNI | `v1.22.4-eksbuild.14` |
| CoreDNS | `v1.14.7-eksbuild.35` |
| kube-proxy | `v1.36.0-eksbuild.65` |
| EKS Pod Identity Agent | `v1.4.1-eksbuild.3` |

## Decisions

- Add-on versions are pinned rather than silently selecting the latest version during every deployment.
- Compatibility was verified against Kubernetes `1.36`.
- Managed add-ons are preferred for the core EKS networking and DNS components.
- AWS Load Balancer Controller will be installed separately through Helm.
- Metrics Server will be installed and pinned only when HPA is enabled.
- Extended-support billing is not permitted for this development cluster.
- Cluster and add-on upgrades must be reviewed separately.
