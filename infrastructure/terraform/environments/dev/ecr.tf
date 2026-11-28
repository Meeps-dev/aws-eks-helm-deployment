data "aws_ecr_repository" "application" {
  name = var.ecr_repository_name
}
