terraform {
  required_version = ">= 1.11" # PR-064: use_lockfile in the S3 backend (backend.tf)

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # PR-064: the state is no longer local. It lives in the bucket this stack creates, under
  # bootstrap/terraform.tfstate (backend.tf). Only the first run in a fresh account is local,
  # because the bucket does not exist yet: see README.md.
}

provider "aws" {
  region = var.aws_region
}
