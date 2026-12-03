provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.expected_aws_account_id]

  default_tags {
    tags = {
      project    = "meeps-eks-helm"
      repository = "aws-eks-helm-deployment"
      managed-by = "terraform"
      purpose    = "terraform-state"
    }
  }
}
