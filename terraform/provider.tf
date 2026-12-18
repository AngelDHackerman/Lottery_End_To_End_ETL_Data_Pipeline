terraform {
  required_version = ">= 1.11" # PR-061.1: use_lockfile in the S3 backend

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    # PR-022: zips the single-file gold-purge Lambda (boto3-only, no build step).
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = var.aws_region
}
