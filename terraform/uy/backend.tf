# Remote state for the URUGUAY stack (terraform/uy/), UY-041.1.
#
# Same state bucket as the main stack, a DIFFERENT key, so neither stack can
# see (or destroy) the other's resources:
#   - main stack (Santa Lucía): main/terraform.tfstate
#   - this stack (Uruguay):     uy/terraform.tfstate
#
# ⚠️ Never init this stack with ../backend.hcl: that file sets key = "main/terraform.tfstate",
# and a -backend-config file overrides the key below. This stack would then plan to destroy
# every Santa Lucía resource. Use `make uy-tf-init`, which reads terraform/uy/backend.hcl (no
# key) and passes the key on the command line, last, so it always wins.
# The lock lives in the state bucket (`use_lockfile`, a `<key>.tflock` object next to the state).
# PR-061.1 took it alongside the deprecated DynamoDB lock; PR-061.2 dropped `dynamodb_table`, so
# only the S3 lock is taken. Never add `dynamodb_table` back here or in a backend.hcl: PR-061.3
# deletes the table, and a lock on a missing table fails every plan.
terraform {
  backend "s3" {
    key          = "uy/terraform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}
