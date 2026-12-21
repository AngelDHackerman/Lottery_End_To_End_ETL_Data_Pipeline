# Remote Terraform state bucket. Created ONCE by this bootstrap stack; the main
# stack (terraform/, PR-006) then points its S3 backend at this bucket. See README.md.
# It also holds the locks: a `<key>.tflock` object per stack (`use_lockfile`, PR-061).

locals {
  common_tags = {
    Project   = "loteria-santa-lucia"
    ManagedBy = "terraform"
    Component = "tf-backend"
  }
}

resource "aws_s3_bucket" "tf_state" {
  bucket = "loteria-tf-state-${var.aws_account_id}"

  # This bucket holds the source of truth for all infrastructure state.
  # Losing it is catastrophic, so guard against accidental `terraform destroy`.
  lifecycle {
    prevent_destroy = true
  }

  tags = merge(local.common_tags, { Purpose = "terraform-remote-state" })
}

resource "aws_s3_bucket_versioning" "tf_state" {
  bucket = aws_s3_bucket.tf_state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tf_state" {
  bucket = aws_s3_bucket.tf_state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "tf_state" {
  bucket = aws_s3_bucket.tf_state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# PR-061.3: every plan and apply locks its state with a `<key>.tflock` object next to it
# (`use_lockfile`), and deletes it when done. The bucket is versioned, so each lock leaves one
# noncurrent version and one delete marker behind, forever. This expires them. A lifecycle
# filter matches a prefix, not a suffix, so there is one rule per state key; the full
# `.tflock` key as prefix never matches the state itself, whose versions stay forever.
# The multipart abort is there for checkov (CKV_AWS_300): a .tflock is never multipart.
locals {
  tflock_keys = ["bootstrap", "main", "uy"]
}

resource "aws_s3_bucket_lifecycle_configuration" "tf_state" {
  bucket = aws_s3_bucket.tf_state.id

  dynamic "rule" {
    for_each = local.tflock_keys
    content {
      id     = "expire-${rule.value}-tflock-history"
      status = "Enabled"

      filter {
        prefix = "${rule.value}/terraform.tfstate.tflock"
      }

      noncurrent_version_expiration {
        noncurrent_days = 1
      }

      expiration {
        expired_object_delete_marker = true
      }

      abort_incomplete_multipart_upload {
        days_after_initiation = 1
      }
    }
  }

  # Versioning must be on before a rule that acts on noncurrent versions.
  depends_on = [aws_s3_bucket_versioning.tf_state]
}
