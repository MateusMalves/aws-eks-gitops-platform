# Production-shaped composition of the platform modules.
# This configuration is validated statically (fmt/validate in CI) and is
# NOT applied: applying it would create billable AWS resources.

module "vpc" {
  source             = "../../modules/vpc"
  name               = var.name
  cluster_name       = var.name
  availability_zones = var.availability_zones
}

module "eks" {
  source             = "../../modules/eks"
  cluster_name       = var.name
  vpc_id             = module.vpc.vpc_id
  private_subnet_ids = module.vpc.private_subnet_ids
  oidc_thumbprint    = var.oidc_thumbprint
}

module "rds" {
  source                     = "../../modules/rds"
  name                       = var.name
  vpc_id                     = module.vpc.vpc_id
  private_subnet_ids         = module.vpc.private_subnet_ids
  allowed_security_group_ids = [module.eks.cluster_security_group_id]
  master_password            = var.db_master_password
}

module "elasticache" {
  source                     = "../../modules/elasticache"
  name                       = var.name
  vpc_id                     = module.vpc.vpc_id
  private_subnet_ids         = module.vpc.private_subnet_ids
  allowed_security_group_ids = [module.eks.cluster_security_group_id]
  auth_token                 = var.redis_auth_token
}

module "ecr" {
  source = "../../modules/ecr"
  name   = "eks-gitops-platform/api"
}
