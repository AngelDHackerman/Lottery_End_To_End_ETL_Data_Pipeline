# Remote state backend for the MAIN Terraform stack (terraform/).
#
# The state bucket comes from the bootstrap stack (PR-003). Each
# stack has its own key, so their states never collide:
#   - main stack (this one): main/terraform.tfstate
#   - Uruguay stack:         uy/terraform.tfstate
#   - bootstrap stack:       bootstrap/terraform.tfstate (PR-064)
# (The old legacy/terraform.tfstate was backed up and deleted in PR-065.)
#
# `key`, `use_lockfile`, and `encrypt` are baked in here so they can't be set
# wrong. `bucket` and `region` are environment-specific and are supplied at init
# time from backend.hcl (copy backend.hcl.example -> backend.hcl):
#
#   cd terraform
#   terraform init -backend-config=backend.hcl
#
# backend.hcl is gitignored; backend.hcl.example is the committed template.
# The lock lives in the state bucket (`use_lockfile`, a `<key>.tflock` object next to the state).
# PR-061.1 took it alongside the deprecated DynamoDB lock; PR-061.2 dropped `dynamodb_table`, so
# only the S3 lock is taken. Never add `dynamodb_table` back here or in a backend.hcl: PR-061.3
# deletes the table, and a lock on a missing table fails every plan.
terraform {
  backend "s3" {
    key          = "main/terraform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}
