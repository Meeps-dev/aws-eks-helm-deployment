locals {
  kubernetes_version   = "1.36"
  cluster_support_type = "STANDARD"

  eks_addon_versions = {
    vpc_cni                = "v1.22.4-eksbuild.14"
    coredns                = "v1.14.7-eksbuild.35"
    kube_proxy             = "v1.36.0-eksbuild.65"
    eks_pod_identity_agent = "v1.4.1-eksbuild.3"
  }
}
