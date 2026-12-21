# Terraform state backend — bootstrap stack

This small, **standalone** stack creates the remote-state infrastructure that
every other Terraform stack in this repo depends on:

- **S3 bucket** `loteria-tf-state-<AWS_ACCOUNT_ID>` — versioned, SSE-S3 encrypted,
  all public access blocked, `prevent_destroy = true`.
- **Lifecycle rules** on that bucket that expire the old versions and delete
  markers each `<key>.tflock` leaves behind. Since PR-061 every stack locks its
  state with that object (`use_lockfile`); the DynamoDB lock table
  `loteria-tf-locks` was deleted in PR-061.3.

## Where its own state lives (PR-064)

In the bucket it creates, under the key `bootstrap/terraform.tfstate`, next to
`main/` and `uy/`. Until PR-064 it was a local, gitignored `terraform.tfstate` on
one laptop with no copy. `backend.tf` declares the key, encryption and the S3 lock
(`use_lockfile`); `bucket` and `region` come from the gitignored `backend.hcl`.

## Running it (an account where the bucket exists)

```bash
cp terraform/bootstrap/backend.hcl.example terraform/bootstrap/backend.hcl
# edit backend.hcl: bucket = loteria-tf-state-<your account id>
make bootstrap        # init against the remote state, then plan + apply (asks for yes)
```

Look up your account id with: `aws sts get-caller-identity --query Account --output text`.

## First run in a fresh account

There is no bucket to keep the state in yet, so the very first apply is local and
the state moves into the new bucket right after:

```bash
cd terraform/bootstrap
mv backend.tf backend.tf.off                  # init without a backend: local state
terraform init -lockfile=readonly
terraform apply -var="aws_account_id=$(aws sts get-caller-identity --query Account --output text)"
mv backend.tf.off backend.tf                  # now the bucket exists
cp backend.hcl.example backend.hcl            # and set the bucket in it
terraform init -backend-config=backend.hcl -backend-config=key=bootstrap/terraform.tfstate \
  -migrate-state -lockfile=readonly           # copies the local state into the bucket
rm terraform.tfstate terraform.tfstate.backup # the bucket holds it now
```

Then copy the outputs into the main stack's backend config:

```bash
terraform output          # prints state_bucket_name
cp ../backend.hcl.example ../backend.hcl
# edit ../backend.hcl: set bucket = state_bucket_name
```

## Scope

- Do **not** put other stacks' state here by hand: each stack declares its own key.
- The bucket holding this stack's own state is safe to manage from it: it has
  `prevent_destroy` and versioning, and in the worst case its 5 resources can be
  re-imported.
