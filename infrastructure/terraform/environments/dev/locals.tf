locals {
  name_prefix = "${var.project}-${var.environment}"

  common_tags = merge(
    {
      project      = var.project
      workstream   = var.workstream
      platform     = var.platform
      workload     = var.workload
      owner        = var.owner
      environment  = var.environment
      "managed-by" = "terraform"
      repository   = var.repository
    },
    var.additional_tags,
  )
}
