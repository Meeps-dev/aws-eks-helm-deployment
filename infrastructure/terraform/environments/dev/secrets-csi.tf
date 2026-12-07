resource "aws_eks_addon" "secrets_store_csi" {
  cluster_name  = module.eks_control_plane.cluster_name
  addon_name    = "aws-secrets-store-csi-driver-provider"
  addon_version = "v3.2.0-eksbuild.1"

  resolve_conflicts_on_create = "NONE"
  resolve_conflicts_on_update = "PRESERVE"

  preserve = false

  depends_on = [
    module.eks_compute,
  ]

  tags = {
    Name    = "${local.name_prefix}-secrets-csi"
    purpose = "application-secret-delivery"
  }
}

output "secrets_csi_addon" {
  description = "Managed Secrets Store CSI provider configuration."

  value = {
    name    = aws_eks_addon.secrets_store_csi.addon_name
    version = aws_eks_addon.secrets_store_csi.addon_version
  }
}
