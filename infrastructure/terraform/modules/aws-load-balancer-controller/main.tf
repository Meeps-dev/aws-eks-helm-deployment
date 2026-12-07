locals {
  oidc_hostpath = trimprefix(
    var.oidc_issuer_url,
    "https://",
  )

  service_account_subject = (
    "system:serviceaccount:${var.namespace}:${var.service_account_name}"
  )
}

data "aws_iam_policy_document" "assume_role" {
  statement {
    sid    = "AllowLoadBalancerControllerIRSA"
    effect = "Allow"

    actions = [
      "sts:AssumeRoleWithWebIdentity",
    ]

    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.oidc_hostpath}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.oidc_hostpath}:sub"
      values   = [local.service_account_subject]
    }
  }
}

resource "aws_iam_policy" "this" {
  name        = "${var.name_prefix}-lbc-policy"
  description = "AWS permissions for the EKS Load Balancer Controller."

  policy = file("${path.module}/iam-policy.json")

  tags = {
    Name    = "${var.name_prefix}-lbc-policy"
    purpose = "aws-load-balancer-controller"
  }
}

resource "aws_iam_role" "this" {
  name        = "${var.name_prefix}-lbc-role"
  description = "Dedicated IRSA role for the AWS Load Balancer Controller."

  assume_role_policy   = data.aws_iam_policy_document.assume_role.json
  max_session_duration = 3600

  tags = {
    Name    = "${var.name_prefix}-lbc-role"
    purpose = "aws-load-balancer-controller"
  }
}

resource "aws_iam_role_policy_attachment" "this" {
  role       = aws_iam_role.this.name
  policy_arn = aws_iam_policy.this.arn
}
