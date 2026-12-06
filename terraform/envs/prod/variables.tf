variable "region" {
  type    = string
  default = "sa-east-1"
}

variable "name" {
  type    = string
  default = "eks-gitops"
}

variable "availability_zones" {
  type    = list(string)
  default = ["sa-east-1a", "sa-east-1c"]
}

variable "oidc_thumbprint" {
  description = "TLS thumbprint of the EKS OIDC issuer (fetch after first apply)"
  type        = string
  default     = "9e99a48a9960b14926bb7f3b02e22da2b0ab7280"
}

variable "db_master_password" {
  description = "Via TF_VAR_db_master_password, never committed"
  type        = string
  sensitive   = true
}

variable "redis_auth_token" {
  description = "Via TF_VAR_redis_auth_token, never committed"
  type        = string
  sensitive   = true
}
