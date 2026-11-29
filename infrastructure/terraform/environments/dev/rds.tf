module "rds" {
  source = "../../modules/rds"

  name_prefix = local.name_prefix

  vpc_id = module.network.vpc_id

  private_subnet_ids = module.network.private_rds_subnet_ids

  workload_security_group_id = (
    module.eks_control_plane.cluster_security_group_id
  )

  engine_version = "15.20"

  instance_class  = "db.t4g.micro"
  database_name   = "users_posts"
  master_username = "meeps_admin"
}
