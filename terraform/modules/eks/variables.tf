variable "cluster_name" {
  type = string
}

variable "kubernetes_version" {
  type    = string
  default = "1.30"
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_ids" {
  description = "Subnets for the control plane ENIs and worker nodes"
  type        = list(string)
}

variable "node_instance_types" {
  type    = list(string)
  default = ["t3.medium"]
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 4
}

variable "oidc_thumbprint" {
  description = "TLS thumbprint of the cluster OIDC issuer, required for IRSA"
  type        = string
}

variable "app_namespace" {
  description = "Kubernetes namespace of the application service account"
  type        = string
  default     = "app"
}

variable "app_service_account" {
  description = "Kubernetes service account name bound to the IRSA role"
  type        = string
  default     = "api"
}
