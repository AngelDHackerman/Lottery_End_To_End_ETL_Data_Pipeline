# PR-062 — The data bucket leaves the secret

The secret `lottery_secret_prod_2` is one JSON with three keys: the scrape.do token, the data
bucket's ARN and the ARN of the simple bucket retired in PR-041. Only the token is a secret.
Terraform already passes the bucket name to every component as `PARTITIONED_BUCKET`, but two
of them read it from Secrets Manager anyway:

- **The extractor** ignored its `PARTITIONED_BUCKET` env var and took the bucket from the secret.
- **The transformer** used the secret as a fallback for its `--PARTITIONED_BUCKET` argument. That
  fallback is the only reason its Glue role had `secretsmanager:GetSecretValue`, and since the
  secret is one JSON, the role could read the token it never needed.

This PR makes `PARTITIONED_BUCKET` the only source of the bucket, takes the grant away from the
transformer's role, and leaves the token as the one thing the secret holds. Found in the design
review (Parada 9).

## 1. What changes

| Where | Change |
|---|---|
| `src/loteria/common/aws_secrets.py` | `get_secrets()` (a dict with the bucket and the token) becomes `get_scrape_do_token()`. The ARN-stripping shim `_bucket_name` goes with it. Any other key in the payload is ignored |
| `src/loteria/extractor/scraping.py` | The bucket comes from `PARTITIONED_BUCKET`. Unset or empty fails the import, so the Lambda errors at init instead of writing to a bucket named `""` |
| `src/loteria/transformer/transformer.py` | No Secrets Manager import and no module-level bucket. `--PARTITIONED_BUCKET` is the only source; empty is a `ValueError` |
| `scripts/glue_zip_main.py` | Stops bridging `LOTERIA_SECRET_NAME` into the environment; `CORRELATION_ID` stays |
| `scripts/seed_secrets.sh` | A fresh account gets a secret with only `scrape_do_token` |
| `terraform/modules/etl-glue` | The job loses `--LOTERIA_SECRET_NAME`; the module loses its `secret_name` input |
| `terraform/modules/iam` | `glue_job_policy` loses `AllowSecretsManager`. The extractor Lambda keeps its grant: it still reads the token |

**What stays:** the extractor's `LOTERIA_SECRET_NAME` env var and grant, the DQ job (its own
role never had the secret), and the secret's name.

## 2. Before deploying (read-only)

The code only works if the values it now depends on are already there:

```bash
# Both must print the bucket NAME (not an ARN).
aws lambda get-function-configuration --function-name lottery-extractor-prod \
  --query 'Environment.Variables.PARTITIONED_BUCKET' --output text
aws glue get-job --job-name lottery-transform-prod \
  --query 'Job.DefaultArguments."--PARTITIONED_BUCKET"' --output text
```

Seen on 2026-12-18: `lottery-partitioned-storage-prod` twice.

## 3. Deploy

After the merge, from the main tree on `master`. Not on a Thursday between 17:30 and 19:00 UTC:
between `terraform apply` (which takes the grant away) and `upload-glue` (which ships the
transformer that no longer needs it) the old transformer code would fail if it ran.

```bash
make deploy
```

**Expected plan: `0 to add, 5 to change, 0 to destroy`:**

| Resource | Change |
|---|---|
| `module.etl_glue.aws_glue_job.lottery_transform` | `default_arguments` loses `--LOTERIA_SECRET_NAME` |
| `module.iam.aws_iam_policy.glue_job_policy` | loses the `AllowSecretsManager` statement |
| `module.etl_lambda.aws_lambda_function.extractor_lambda` | new code (`source_code_hash`); the environment does not change |
| `module.etl_lambda.aws_s3_object.lambda_package` | the new zip |
| `module.orchestration.aws_lambda_function.gold_purge` | the known phantom: a change in `module.iam` defers the read of its zip to the apply, which reads the same hash. Expect the apply to say **0/4/0** |

Measured on the branch on 2026-12-18: exactly those 5. Anything else (a layer replacement, for
example) is build churn: answer `no` and read it first.

`make deploy` then runs `upload-glue`, which ships the new `lottery_transformer.zip`.

## 4. Verify

```bash
# The job no longer carries the secret name (expect None).
aws glue get-job --job-name lottery-transform-prod \
  --query 'Job.DefaultArguments."--LOTERIA_SECRET_NAME"' --output text

# The transformer's role can no longer read the secret (expect implicitDeny).
ROLE=$(aws iam get-role --role-name glue-lottery-transform-role-prod --query Role.Arn --output text)
SECRET=$(aws secretsmanager describe-secret --secret-id lottery_secret_prod_2 --query ARN --output text)
aws iam simulate-principal-policy --policy-source-arn "$ROLE" \
  --action-names secretsmanager:GetSecretValue --resource-arns "$SECRET" \
  --query 'EvaluationResults[0].EvalDecision' --output text

# The extractor Lambda is Active.
aws lambda get-function-configuration --function-name lottery-extractor-prod \
  --query '[State, LastUpdateStatus]' --output text

# Expect "No changes".
make tf-plan
```

Then the next Thursday run must be green, with the extractor writing to `raw/` and the
transformer to `silver/` as before. That run is the real test: it is the first time both read
their bucket from the new place.

## 5. After a green Thursday: the owner trims the secret by hand

Terraform does not own the secret's contents, so removing the two bucket keys is a manual
edit. The code ignores them, so there is no rush, but the run must have been green first: if
the deploy had to be reverted, the old extractor would need the bucket key back.

`put-secret-value` replaces the whole payload, so build the new JSON from the old one with
`jq` and compare before writing. The token never appears on screen or in shell history. Run
it with `bash` (zsh splits words differently):

```bash
bash <<'EOF'
set -euo pipefail
SECRET=lottery_secret_prod_2
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

aws secretsmanager get-secret-value --secret-id "$SECRET" \
  --query SecretString --output text > "$tmp/old.json"     # holds the token: never print it

jq -r 'keys[]' "$tmp/old.json"                 # expect the 3 keys
jq '{scrape_do_token}' "$tmp/old.json" > "$tmp/new.json"
jq -r 'keys[]' "$tmp/new.json"                 # expect only scrape_do_token
cmp <(jq -r .scrape_do_token "$tmp/old.json") <(jq -r .scrape_do_token "$tmp/new.json") \
  && echo "same token"

aws secretsmanager put-secret-value --secret-id "$SECRET" \
  --secret-string "file://$tmp/new.json" --query VersionId --output text
aws secretsmanager update-secret --secret-id "$SECRET" \
  --description "Loteria pipeline: scrape.do token (read by loteria.common.aws_secrets)" \
  --query Name --output text
EOF
```

The previous version stays as `AWSPREVIOUS`, so the old payload can be restored if needed.
Afterwards, the canary (`workflow_dispatch`, about 20 credits) or the next Thursday run shows
the extractor still gets its token.

This also closes the follow-up PR-041 filed for the simple bucket's key
(`docs/runbooks/PR-041-retire-simple-bucket.md`).

## 6. If something fails

- **The extractor fails at init with `PARTITIONED_BUCKET is not set`:** its env var is missing
  or empty. Check §2; `make deploy` restores it from Terraform.
- **The transformer fails with `--PARTITIONED_BUCKET is empty`:** the job's default argument is
  missing. Same check, same fix.
- **The transformer fails with `AccessDenied` on Secrets Manager:** the old zip is still in S3
  (`upload-glue` did not run). Run `make upload-glue`.
- **Rollback before §5:** revert this PR and `make deploy`. The secret still has the bucket key,
  so the old code works. After §5, restore `AWSPREVIOUS` first.

## 7. Outcome (2026-12-18)

**§2.** Both values read `lottery-partitioned-storage-prod`, on the branch and again right
before the apply.

**§3, deploy.** #218 merged with CI green. `make deploy` asks for `yes` interactively, so it ran
as its two halves: `make tf-plan` from `master` (**0/5/0**, the same five resources and the same
extractor code hash as on the branch), then `terraform apply tfplan` (**0/4/0**: the
`gold_purge` phantom read back the same hash) and `make upload-glue` (the S3 `lottery_transformer.zip`
matches the local md5).

**§4.**

| Predicted | Seen |
|---|---|
| no `--LOTERIA_SECRET_NAME` on the job | `None` |
| the transformer's role cannot read the secret | `implicitDeny` (and `allowed` for the extractor's role) |
| the extractor Lambda is Active | `Active`, `Successful` |
| `make tf-plan` | `No changes` |

**The real test, a day early.** Instead of waiting for Thursday, a manual execution of
`lottery-etl-pipeline-prod` with `{}` (`verify-062-1797555381`, 00:56–01:01 UTC): SUCCEEDED.

- The extractor started on a fresh container (`INIT_START`), so on the new code. It read the
  token (two proxy requests, HTTP 200, about 20 credits) and the bucket from
  `PARTITIONED_BUCKET`: it found Ordinario 3146 already under `silver/sorteos/` and returned
  `file: null`. No log line mentions the token.
- The transformer logged `"partitioned_bucket": "lottery-partitioned-storage-prod"` from its
  argument and scanned 129 raw files against 129 sorteos. The old zip would have failed at
  import with `AccessDenied` on the secret.
- DQ PASS; gold rebuilt as generation `20261218T010039Z` with the rows of 2026-12-17.

**§5, the secret.** Run on 2026-12-18 by Claude at the owner's request, after the manual run
instead of a Thursday. The payload held **2 keys, not 3**: the simple bucket's key was already
gone (most likely dropped during the token rotation of 2026-11-26). The new JSON was checked
before writing (only `scrape_do_token`, same 43-character token); after writing, the live
payload has only that key and the same token, the description reads "Loteria pipeline:
scrape.do token (read by loteria.common.aws_secrets)", the previous version is `AWSPREVIOUS`,
and `get_scrape_do_token()` reads it. The temporary files were deleted.

Still to see: the first raw write on the new path, the next Thursday with a new draw. It uses
the same `partitioned_bucket` the manual run already read from.
