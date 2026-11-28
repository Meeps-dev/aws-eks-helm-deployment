data "aws_partition" "current" {}

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "cluster_assume_role" {
  statement {
    sid    = "AllowEKSService"
    effect = "Allow"

    actions = [
      "sts:AssumeRole",
      "sts:TagSession",
    ]

    principals {
      type = "Service"

      identifiers = [
        "eks.amazonaws.com",
      ]
    }
  }
}

resource "aws_iam_role" "cluster" {
  name = "${var.name_prefix}-cluster-role"

  description        = "IAM role assumed by the Amazon EKS control plane."
  assume_role_policy = data.aws_iam_policy_document.cluster_assume_role.json

  tags = {
    Name    = "${var.name_prefix}-cluster-role"
    purpose = "eks-control-plane"
  }
}

resource "aws_iam_role_policy_attachment" "cluster_policy" {
  role = aws_iam_role.cluster.name

  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKSClusterPolicy"
}

data "aws_iam_policy_document" "node_assume_role" {
  statement {
    sid    = "AllowEC2Service"
    effect = "Allow"

    actions = [
      "sts:AssumeRole",
    ]

    principals {
      type = "Service"

      identifiers = [
        "ec2.amazonaws.com",
      ]
    }
  }
}

resource "aws_iam_role" "node" {
  name = "${var.name_prefix}-node-role"

  description        = "IAM role used by private EKS managed-node instances."
  assume_role_policy = data.aws_iam_policy_document.node_assume_role.json

  tags = {
    Name    = "${var.name_prefix}-node-role"
    purpose = "eks-managed-nodes"
  }
}

resource "aws_iam_role_policy_attachment" "node_worker" {
  role = aws_iam_role.node.name

  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKSWorkerNodePolicy"
}

resource "aws_iam_role_policy_attachment" "node_ecr_pull" {
  role = aws_iam_role.node.name

  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEC2ContainerRegistryPullOnly"
}

data "aws_iam_policy_document" "administrator_assume_role" {
  statement {
    sid    = "AllowApprovedAdministrator"
    effect = "Allow"

    actions = [
      "sts:AssumeRole",
    ]

    principals {
      type = "AWS"

      identifiers = [
        "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root",
      ]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:PrincipalArn"

      values = [
        var.administrator_trusted_principal_arn,
      ]
    }
  }
}

resource "aws_iam_role" "administrator" {
  name = "${var.name_prefix}-admin-role"

  description          = "Dedicated IAM role for Kubernetes cluster administration."
  assume_role_policy   = data.aws_iam_policy_document.administrator_assume_role.json
  max_session_duration = 3600

  tags = {
    Name    = "${var.name_prefix}-admin-role"
    purpose = "eks-cluster-administration"
  }
}

data "aws_iam_policy_document" "administrator_aws_access" {
  statement {
    sid    = "ViewTargetCluster"
    effect = "Allow"

    actions = [
      "eks:AccessKubernetesApi",
      "eks:DescribeCluster",
      "eks:ListAddons",
      "eks:ListFargateProfiles",
      "eks:ListIdentityProviderConfigs",
      "eks:ListNodegroups",
      "eks:ListUpdates",
    ]

    resources = [
      "arn:${data.aws_partition.current.partition}:eks:${var.aws_region}:${data.aws_caller_identity.current.account_id}:cluster/${var.cluster_name}",
    ]
  }

  statement {
    sid    = "ViewTargetNodeGroups"
    effect = "Allow"

    actions = [
      "eks:DescribeNodegroup",
    ]

    resources = [
      "arn:${data.aws_partition.current.partition}:eks:${var.aws_region}:${data.aws_caller_identity.current.account_id}:nodegroup/${var.cluster_name}/*/*",
    ]
  }

  statement {
    sid    = "DiscoverRegionalClusters"
    effect = "Allow"

    actions = [
      "eks:DescribeAddonVersions",
      "eks:ListClusters",
    ]

    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [var.aws_region]
    }
  }
}

resource "aws_iam_policy" "administrator_aws_access" {
  name = "${var.name_prefix}-admin-describe-cluster"

  description = "Allows the administrator role to retrieve connection details for the target EKS cluster."
  policy      = data.aws_iam_policy_document.administrator_aws_access.json

  tags = {
    Name    = "${var.name_prefix}-admin-describe-cluster"
    purpose = "eks-cluster-administration"
  }
}

resource "aws_iam_role_policy_attachment" "administrator_aws_access" {
  role       = aws_iam_role.administrator.name
  policy_arn = aws_iam_policy.administrator_aws_access.arn
}
