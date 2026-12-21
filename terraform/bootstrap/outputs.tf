output "state_bucket_name" {
  description = "Name of the S3 bucket holding Terraform remote state. Copy into ../backend.hcl as `bucket`."
  value       = aws_s3_bucket.tf_state.id
}
