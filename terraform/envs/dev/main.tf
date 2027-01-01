module "network" {

  source = "../../modules/network"

  project_name = var.project_name
  environment  = var.environment
}

module "s3" {

  source = "../../modules/s3"

  project_name = var.project_name
  environment  = var.environment
}

module "iam" {

  source = "../../modules/iam"

  project_name = var.project_name
  environment  = var.environment
}

module "aurora" {
  count = var.enable_aurora ? 1 : 0

  source = "../../modules/aurora"

  project_name = var.project_name
  environment  = var.environment

  # Aurora is restored from this snapshot when enable_aurora is switched on.
  # Change it only while Aurora is off: on a live cluster it forces a rebuild.
  snapshot_identifier = "netflix-dev-aurora-20270101"

  db_cluster_parameter_group_name = "netflix-dev-aurora-pg14-cdc"

  db_subnet_group_name = module.network.db_subnet_group_name

  security_group_id = module.network.aurora_security_group_id
}


module "dms" {
  count = var.enable_dms ? 1 : 0


  source = "../../modules/dms"

  environment = var.environment

  dms_security_group_id = module.network.dms_security_group_id

  private_subnet_ids = module.network.private_subnet_ids

  aurora_endpoint = one(module.aurora[*].cluster_endpoint)

  database_name = "netflix"

  db_username = var.db_username
  db_password = var.db_password

  bucket_name = module.s3.bucket_name

  dms_s3_role_arn = module.iam.dms_role_arn
}

module "kafka" {
  source = "../../modules/kafka"
  count  = var.enable_kafka ? 1 : 0

  project_name = var.project_name
  environment  = var.environment
  aws_region   = var.aws_region

  vpc_id           = module.network.vpc_id
  public_subnet_id = module.network.public_subnet_id

  bucket_name = module.s3.bucket_name
  bucket_arn  = module.s3.bucket_arn
}
