terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Remote state is intentionally NOT configured: this repository never
  # applies anything. Before a real apply, add an S3 backend with DynamoDB
  # locking, e.g.:
  #
  # backend "s3" {
  #   bucket         = "<state-bucket>"
  #   key            = "eks-gitops-platform/prod/terraform.tfstate"
  #   region         = "sa-east-1"
  #   dynamodb_table = "<lock-table>"
  #   encrypt        = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "aws-eks-gitops-platform"
      Environment = "prod"
      ManagedBy   = "terraform"
    }
  }
}
