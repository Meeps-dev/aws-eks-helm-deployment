resource "aws_eks_addon" "vpc_cni" {
  cluster_name = var.cluster_name

  addon_name    = "vpc-cni"
  addon_version = var.addon_versions.vpc_cni

  service_account_role_arn = aws_iam_role.vpc_cni.arn

  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  preserve = false

  depends_on = [
    aws_iam_role_policy_attachment.vpc_cni,
  ]

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-vpc-cni"
      purpose = "eks-networking"
    },
  )
}

resource "aws_eks_addon" "kube_proxy" {
  cluster_name = var.cluster_name

  addon_name    = "kube-proxy"
  addon_version = var.addon_versions.kube_proxy

  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  preserve = false

  depends_on = [
    aws_eks_node_group.this,
  ]

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-kube-proxy"
      purpose = "eks-networking"
    },
  )
}

resource "aws_eks_addon" "coredns" {
  cluster_name = var.cluster_name

  addon_name    = "coredns"
  addon_version = var.addon_versions.coredns

  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  preserve = false

  depends_on = [
    aws_eks_node_group.this,
  ]

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-coredns"
      purpose = "eks-dns"
    },
  )
}

resource "aws_eks_addon" "pod_identity_agent" {
  cluster_name = var.cluster_name

  addon_name = "eks-pod-identity-agent"

  addon_version = (
    var.addon_versions.eks_pod_identity_agent
  )

  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  preserve = false

  depends_on = [
    aws_eks_node_group.this,
  ]

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-pod-identity-agent"
      purpose = "eks-workload-identity"
    },
  )
}
