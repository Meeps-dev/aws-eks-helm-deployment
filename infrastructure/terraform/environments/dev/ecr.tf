variable "create_ecr_repository" {
  description = "Create ECR only in a fresh destination state; leave false for the existing externally managed repository."
  type        = bool
  default     = false
}

# Migration only: use true in a separate destination configuration and empty
# backend. Do not toggle this in the current account's existing Terraform state.
data "aws_ecr_repository" "application" {
  count = var.create_ecr_repository ? 0 : 1

  name = var.ecr_repository_name
}

resource "aws_ecr_repository" "application" {
  count = var.create_ecr_repository ? 1 : 0

  name                 = var.ecr_repository_name
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  encryption_configuration {
    encryption_type = "AES256"
  }

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "application" {
  count = var.create_ecr_repository ? 1 : 0

  repository = aws_ecr_repository.application[0].name

  # Tagged images remain available for rollback and migration verification.
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Expire only untagged images after seven days"
      selection = {
        tagStatus   = "untagged"
        countType   = "sinceImagePushed"
        countUnit   = "days"
        countNumber = 7
      }
      action = {
        type = "expire"
      }
    }]
  })
}

locals {
  application_ecr = {
    name = (
      var.create_ecr_repository
      ? aws_ecr_repository.application[0].name
      : data.aws_ecr_repository.application[0].name
    )
    repository_url = (
      var.create_ecr_repository
      ? aws_ecr_repository.application[0].repository_url
      : data.aws_ecr_repository.application[0].repository_url
    )
    image_tag_mutability = (
      var.create_ecr_repository
      ? aws_ecr_repository.application[0].image_tag_mutability
      : data.aws_ecr_repository.application[0].image_tag_mutability
    )
    encryption_type = (
      var.create_ecr_repository
      ? aws_ecr_repository.application[0].encryption_configuration[0].encryption_type
      : data.aws_ecr_repository.application[0].encryption_configuration[0].encryption_type
    )
    scan_on_push = (
      var.create_ecr_repository
      ? aws_ecr_repository.application[0].image_scanning_configuration[0].scan_on_push
      : data.aws_ecr_repository.application[0].image_scanning_configuration[0].scan_on_push
    )
  }
}
