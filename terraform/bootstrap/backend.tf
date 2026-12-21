# PR-064: this stack's own state lives in the bucket it creates, under its own key:
#   - bootstrap (this one): bootstrap/terraform.tfstate
#   - main stack:           main/terraform.tfstate
#   - Uruguay stack:        uy/terraform.tfstate
#
# Until PR-064 the state was local (gitignored, on one laptop, no copy): the same risk as
# the legacy state that was lost before PR-004. Losing it would have cost little (5
# resources, re-importable), but nothing should live in one place only.
#
# `bucket` and `region` come from backend.hcl (gitignored; copy backend.hcl.example), and
# `make bootstrap` passes the key on the command line, last, so it always wins. The lock is
# the S3 object only (`use_lockfile`), like every stack since PR-061.2; the DynamoDB lock
# table this stack used to own was deleted in PR-061.3.
#
# ⚠️ A FRESH ACCOUNT cannot init against a bucket that does not exist yet. See README.md,
# "First run in a fresh account": apply once with this file set aside, then migrate.
terraform {
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}
