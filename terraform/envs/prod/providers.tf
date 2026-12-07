terraform {
  required_version = ">= 1.9, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Remote state is intentionally NOT configured: this repository never
  # applies anything. The prepared S3 + DynamoDB-lock backend lives in
  # backend.tf.example; see docs/terraform-state-and-credentials.md.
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
