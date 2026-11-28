locals {
  control_plane_log_types = [
    "api",
    "audit",
    "authenticator",
    "controllerManager",
    "scheduler",
  ]
}

resource "aws_cloudwatch_log_group" "control_plane" {
  name = "/aws/eks/${var.cluster_name}/cluster"

  log_group_class             = "STANDARD"
  retention_in_days           = var.control_plane_log_retention_days
  deletion_protection_enabled = false

  tags = {
    Name    = "/aws/eks/${var.cluster_name}/cluster"
    purpose = "eks-control-plane-logs"
  }
}

resource "aws_eks_cluster" "this" {
  name     = var.cluster_name
  role_arn = var.cluster_role_arn
  version  = var.kubernetes_version

  bootstrap_self_managed_addons = false
  deletion_protection           = false

  enabled_cluster_log_types = local.control_plane_log_types

  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = false
  }

  kubernetes_network_config {
    ip_family         = "ipv4"
    service_ipv4_cidr = var.service_ipv4_cidr
  }

  upgrade_policy {
    support_type = var.cluster_support_type
  }

  vpc_config {
    subnet_ids = var.private_subnet_ids

    endpoint_private_access = true
    endpoint_public_access  = true
    public_access_cidrs     = var.public_access_cidrs
  }

  depends_on = [
    aws_cloudwatch_log_group.control_plane,
  ]

  tags = {
    Name    = var.cluster_name
    purpose = "kubernetes-control-plane"
  }

  timeouts {
    create = "45m"
    update = "60m"
    delete = "45m"
  }
}

resource "aws_eks_access_entry" "administrator" {
  cluster_name  = aws_eks_cluster.this.name
  principal_arn = var.administrator_role_arn
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "administrator" {
  cluster_name  = aws_eks_cluster.this.name
  principal_arn = var.administrator_role_arn

  policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }

  depends_on = [
    aws_eks_access_entry.administrator,
  ]
}
