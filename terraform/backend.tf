# Remote state backend for the MAIN Terraform stack (terraform/).
#
# The state bucket and lock table come from the bootstrap stack (PR-003). Each
# stack has its own key, so their states never collide:
#   - main stack (this one): main/terraform.tfstate
#   - Uruguay stack:         uy/terraform.tfstate
#   - bootstrap stack:       bootstrap/terraform.tfstate (PR-064)
# (The old legacy/terraform.tfstate was backed up and deleted in PR-065.)
#
# `key`, `dynamodb_table`, and `encrypt` are baked in here so they can't be set
# wrong. `bucket` and `region` are environment-specific and are supplied at init
# time from backend.hcl (copy backend.hcl.example -> backend.hcl):
#
#   cd terraform
#   terraform init -backend-config=backend.hcl
#
# backend.hcl is gitignored; backend.hcl.example is the committed template.
# PR-061.1: the lock moves into the state bucket (`use_lockfile`, a `<key>.tflock` object next to
# the state); `dynamodb_table` is deprecated since Terraform 1.11. While both are set, every
# plan and apply takes BOTH locks, so a teammate or shell still on the old config cannot slip
# past. PR-061.2 drops `dynamodb_table` once both stacks have run this way, and PR-061.3
# retires the table from bootstrap.
terraform {
  backend "s3" {
    key            = "main/terraform.tfstate"
    dynamodb_table = "loteria-tf-locks"
    use_lockfile   = true
    encrypt        = true
  }
}
