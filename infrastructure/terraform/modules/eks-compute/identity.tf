data "aws_partition" "current" {}

locals {
  oidc_provider_hostpath = replace(
    var.oidc_issuer_url,
    "https://",
    "",
  )
}

resource "aws_iam_openid_connect_provider" "cluster" {
  url = var.oidc_issuer_url

  client_id_list = [
    "sts.amazonaws.com",
  ]

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-oidc-provider"
      purpose = "eks-irsa"
    },
  )
}

data "aws_iam_policy_document" "vpc_cni_assume_role" {
  statement {
    sid    = "AllowVPCCNIServiceAccount"
    effect = "Allow"

    actions = [
      "sts:AssumeRoleWithWebIdentity",
    ]

    principals {
      type = "Federated"

      identifiers = [
        aws_iam_openid_connect_provider.cluster.arn,
      ]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.oidc_provider_hostpath}:aud"

      values = [
        "sts.amazonaws.com",
      ]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.oidc_provider_hostpath}:sub"

      values = [
        "system:serviceaccount:kube-system:aws-node",
      ]
    }
  }
}

resource "aws_iam_role" "vpc_cni" {
  name = "${var.name_prefix}-vpc-cni-role"

  description = "IRSA role used exclusively by the Amazon VPC CNI aws-node service account."

  assume_role_policy = (
    data.aws_iam_policy_document.vpc_cni_assume_role.json
  )

  tags = merge(
    var.resource_tags,
    {
      Name    = "${var.name_prefix}-vpc-cni-role"
      purpose = "eks-vpc-cni"
    },
  )
}

resource "aws_iam_role_policy_attachment" "vpc_cni" {
  role = aws_iam_role.vpc_cni.name

  policy_arn = (
    "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKS_CNI_Policy"
  )
}
