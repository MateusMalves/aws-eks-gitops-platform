variable "name" {
  description = "Name prefix for all resources"
  type        = string
}

variable "cidr_block" {
  description = "VPC CIDR block"
  type        = string
  default     = "10.0.0.0/16"
}

variable "availability_zones" {
  description = "AZs to spread subnets across (at least two for EKS/RDS)"
  type        = list(string)

  validation {
    condition     = length(var.availability_zones) >= 2
    error_message = "EKS and RDS need subnets in at least two availability zones."
  }
}

variable "cluster_name" {
  description = "EKS cluster name, used for subnet discovery tags"
  type        = string
}
