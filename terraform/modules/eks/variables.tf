variable "cluster_name" {
  type = string
}

variable "kubernetes_version" {
  description = "EKS Kubernetes minor version. Default 1.36: in standard support until 2027-08 (1.30 left extended support in 2026-07). See docs/upgrade-policy.md."
  type        = string
  default     = "1.36"

  validation {
    condition     = can(regex("^1\\.(3[4-9]|[4-9][0-9])$", var.kubernetes_version))
    error_message = "kubernetes_version must be 1.34 or newer (older minors are out of EKS standard support)."
  }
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

variable "public_access_cidrs" {
  description = "CIDRs allowed to reach the EKS public API endpoint. Demo default is open; production must restrict this to office/VPN ranges or disable the public endpoint."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "external_secrets_namespace" {
  description = "Namespace of the External Secrets Operator service account"
  type        = string
  default     = "external-secrets"
}

variable "external_secrets_service_account" {
  description = "External Secrets Operator service account bound to its IRSA role"
  type        = string
  default     = "external-secrets"
}
