variable "name" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "allowed_security_group_ids" {
  description = "Security groups allowed to reach Redis (the EKS cluster SG)"
  type        = list(string)
}

variable "node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "auth_token" {
  description = "Redis AUTH token, supplied out of band, never committed"
  type        = string
  sensitive   = true
}
