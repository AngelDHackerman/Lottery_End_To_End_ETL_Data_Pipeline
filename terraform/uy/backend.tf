# Remote state for the URUGUAY stack (terraform/uy/), UY-041.1.
#
# Same state bucket + lock table as the main stack, a DIFFERENT key, so neither stack can
# see (or destroy) the other's resources:
#   - main stack (Santa Lucía): main/terraform.tfstate
#   - this stack (Uruguay):     uy/terraform.tfstate
#
# ⚠️ Never init this stack with ../backend.hcl: that file sets key = "main/terraform.tfstate",
# and a -backend-config file overrides the key below. This stack would then plan to destroy
# every Santa Lucía resource. Use `make uy-tf-init`, which reads terraform/uy/backend.hcl (no
# key) and passes the key on the command line, last, so it always wins.
# PR-061.1: the lock moves into the state bucket (`use_lockfile`, a `<key>.tflock` object next to
# the state); `dynamodb_table` is deprecated since Terraform 1.11. While both are set, every
# plan and apply takes BOTH locks, so a teammate or shell still on the old config cannot slip
# past. PR-061.2 drops `dynamodb_table` once both stacks have run this way, and PR-061.3
# retires the table from bootstrap.
terraform {
  backend "s3" {
    key            = "uy/terraform.tfstate"
    dynamodb_table = "loteria-tf-locks"
    use_lockfile   = true
    encrypt        = true
  }
}
