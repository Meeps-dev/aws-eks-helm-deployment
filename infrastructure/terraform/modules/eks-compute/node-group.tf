resource "aws_eks_node_group" "this" {
  cluster_name = var.cluster_name

  node_group_name = "${var.name_prefix}-ng"
  node_role_arn   = var.node_role_arn
  subnet_ids      = var.private_subnet_ids

  version       = var.kubernetes_version
  ami_type      = var.node_ami_type
  capacity_type = var.node_capacity_type

  instance_types = var.node_instance_types

  scaling_config {
    desired_size = var.node_desired_size
    min_size     = var.node_min_size
    max_size     = var.node_max_size
  }

  update_config {
    max_unavailable = 1
    update_strategy = "DEFAULT"
  }

  launch_template {
    id      = aws_launch_template.nodes.id
    version = aws_launch_template.nodes.latest_version
  }

  labels = var.node_labels

  depends_on = [
    aws_eks_addon.vpc_cni,
  ]

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-ng"
      purpose = "eks-managed-compute"
    },
  )

  timeouts {
    create = "45m"
    update = "60m"
    delete = "45m"
  }
}
