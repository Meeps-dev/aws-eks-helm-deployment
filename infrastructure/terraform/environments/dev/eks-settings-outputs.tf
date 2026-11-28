output "eks_settings" {
  description = "Pinned Kubernetes and managed add-on settings."

  value = {
    kubernetes_version   = local.kubernetes_version
    cluster_support_type = local.cluster_support_type
    addon_versions       = local.eks_addon_versions
  }
}
