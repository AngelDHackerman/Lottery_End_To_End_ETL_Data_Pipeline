# PR-064 — The bootstrap stack keeps its state in the bucket it created

`terraform/bootstrap/` creates the state bucket and the DynamoDB lock table every other stack
uses. Its own state was a local, gitignored `terraform.tfstate` on one laptop, with no copy:
the same kind of single point of loss as the legacy state that was lost before PR-004. Losing
it would cost little (5 resources with `prevent_destroy` on the bucket, re-importable), but
nothing in this project should live in one place only. Found in the design review (Parada 10b).

## 1. What changes

| Where | Change |
|---|---|
| `terraform/bootstrap/backend.tf` (new) | `backend "s3"` with key `bootstrap/terraform.tfstate`, `use_lockfile = true`, `encrypt = true` |
| `terraform/bootstrap/backend.hcl.example` (new) | `bucket` and `region`; the real `backend.hcl` is gitignored like the other two stacks' |
| `terraform/bootstrap/provider.tf` | `required_version >= 1.11` (for `use_lockfile`); the "local state" note rewritten |
| `Makefile` (`bootstrap`) | Inits against `backend.hcl` and passes the key on the command line, last, as `uy-tf-init` does |
| `terraform/bootstrap/README.md` | Where the state lives, and the first run in a fresh account (local apply, then migrate) |

**Why only the S3 lock, not the DynamoDB table too:** this stack owns that table, and PR-061.3
will delete it from here. Its backend should not depend on a resource it manages.

**Order against PR-061.** The Parada 10 notes put this after PR-061 (the lock move). The owner
chose to do it first, on 2026-12-18: the backend above does not use the table, so nothing
depends on the order, and the state stops living only on the laptop now. PR-061.3 will then run
against this remote state.

**Nothing changes in AWS** besides one new object in the state bucket. No resource is created,
changed or destroyed, and CI still validates bootstrap with `init -backend=false`.

## 2. Before (read-only)

```bash
cd terraform/bootstrap

# The local state: 5 resources.
terraform state list

# Clean against AWS. Expect "No changes".
terraform plan -lock=false -var="aws_account_id=$(aws sts get-caller-identity --query Account --output text)"
```

Seen on 2026-12-18: the 5 resources (`aws_dynamodb_table.tf_locks`, `aws_s3_bucket.tf_state` and
its versioning, encryption and public access block) and **No changes**.

**Back up the local file first.** Done on 2026-12-18:
`~/backups/loteria-bootstrap-state-2026-12-18/terraform.tfstate` (mode 600, identical to the
original).

## 3. The migration (after the merge, from the main tree on `master`)

```bash
# backend.hcl: same bucket and region as terraform/uy/backend.hcl, no key.
cp terraform/bootstrap/backend.hcl.example terraform/bootstrap/backend.hcl
# edit: bucket = loteria-tf-state-<account id>

cd terraform/bootstrap
terraform init -backend-config=backend.hcl -backend-config=key=bootstrap/terraform.tfstate \
  -migrate-state -force-copy -input=false -lockfile=readonly
```

`-migrate-state` copies the local state into the bucket. `-force-copy` answers its "copy the
existing state?" prompt with yes, which is the only answer wanted here.

## 4. Verify

```bash
B=$(grep '^bucket' backend.hcl | cut -d'"' -f2)

# The state is in the bucket.
aws s3api head-object --bucket "$B" --key bootstrap/terraform.tfstate --query ContentLength

# The same 5 resources, now read from S3.
terraform state list

# Expect "Acquiring state lock" and "No changes". With nothing to change, `terraform apply`
# says so and exits without asking for yes.
cd ../.. && make bootstrap

# The lock worked: bootstrap/terraform.tfstate.tflock has a version and a delete marker.
aws s3api list-object-versions --bucket "$B" --prefix bootstrap/terraform.tfstate.tflock \
  --query '{versions: length(Versions||`[]`), markers: length(DeleteMarkers||`[]`)}'
```

Then move the local leftovers out of the working tree, next to the backup, so nobody mistakes
them for the live state:

```bash
mv terraform/bootstrap/terraform.tfstate* ~/backups/loteria-bootstrap-state-2026-12-18/ 2>/dev/null
```

## 5. If something fails

- **`init` fails before copying:** nothing moved; the local file is untouched. Read the error
  (usually the bucket name in `backend.hcl`).
- **The plan after the migration shows changes:** answer `no`. The copy is byte-for-byte, so a
  difference means AWS drifted, not the migration: compare with the plan of §2.
- **Rollback to local state:** `terraform state pull > /tmp/bootstrap.tfstate`, set
  `backend.tf` aside, `terraform init -migrate-state` (back to local), and revert this PR. The
  backup of §2 is the last resort.

## 6. Outcome (2026-12-18, ~02:01 UTC)

Run by Claude at the owner's request, from the main tree on `master` after #222 merged.

| Predicted | Seen |
|---|---|
| §3: `init -migrate-state -force-copy` copies the local state | `Successfully configured the backend "s3"`. One error printed before it came from a `terraform state list` run before the init: with `backend.tf` present, Terraform will not read the local state until it is initialised. Nothing changed |
| §4: the state is in the bucket | `bootstrap/terraform.tfstate`, 8,513 bytes, the original's size |
| §4: the same 5 resources | yes, and their IDs match the backup one for one |
| §4: `make bootstrap` reads `No changes` with the lock | **No changes**, `Apply complete! 0 added, 0 changed, 0 destroyed`, no prompt; `bootstrap/terraform.tfstate.tflock` has 2 versions and 2 delete markers (the migration and the apply) |
| §4: no local leftovers | Terraform left `terraform.tfstate` empty (0 bytes) and `terraform.tfstate.backup` (identical to the backup); both moved to `~/backups/loteria-bootstrap-state-2026-12-18/` |

`backend.hcl` was created from `terraform/uy/backend.hcl` (same bucket and region, no key) and
is gitignored.
