variable "name" {
  description = "Repository name, e.g. eks-gitops-platform/api"
  type        = string
}

variable "keep_last_images" {
  type    = number
  default = 20
}
