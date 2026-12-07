module "aws_load_balancer_controller" {
  source = "../../modules/aws-load-balancer-controller"

  name_prefix = local.name_prefix

  oidc_provider_arn = (
    module.eks_compute.oidc_provider_arn
  )

  oidc_issuer_url = (
    module.eks_control_plane.oidc_issuer_url
  )

  namespace            = "kube-system"
  service_account_name = "aws-load-balancer-controller"
}

output "load_balancer_controller" {
  description = "AWS Load Balancer Controller IAM identifiers."

  value = {
    role_arn   = module.aws_load_balancer_controller.role_arn
    role_name  = module.aws_load_balancer_controller.role_name
    policy_arn = module.aws_load_balancer_controller.policy_arn
  }
}
