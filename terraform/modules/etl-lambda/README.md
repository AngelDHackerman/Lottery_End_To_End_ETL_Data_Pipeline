# Module: `etl-lambda`

The extractor Lambda function (scrapes loteria.org.gt), its S3 deployment artifact, and
its dependency layer.

**Status:** migrated in **PR-010** from `terraform-lottery/Prod/lambdas.tf` via cross-state
`terraform state rm` (legacy) + `terraform import` (main) — the function was not recreated.
See `docs/runbooks/PR-010-lambda-migration.md` for the exact commands.

## Deliberate change vs. the legacy config

The function's environment variables now carry bucket **names** (not ARNs) plus
`LOTERIA_SECRET_NAME`. This shows up as one in-place update on first apply. It is safe:
the extractor code currently reads all its config from Secrets Manager
(`src/loteria/common/aws_secrets.py`); PR-017 switches the code to consume these env vars.
Since PR-062 the extractor reads its bucket from `PARTITIONED_BUCKET` and only the scrape.do
token from the secret. Since PR-070 that token is an SSM SecureString, and
`SCRAPE_DO_PARAMETER_NAME` replaces `LOTERIA_SECRET_NAME`.

**PR-016:** the deployment zip now carries the `loteria` package at its root, so
`handler` is `loteria.extractor.lambda_handler.lambda_handler` (was
`extractor.lambda_handler.lambda_handler`).

## The two artifacts (PR-019)

The single fat zip was split along the deps/code seam:

| Artifact | Built by | Contents | Size |
|---|---|---|---|
| `lambda_package.zip` | `scripts/build_lambda_function.sh` | `loteria/` only | ~16 KB |
| `lambda_layer.zip` | `scripts/build_lambda_layer.sh` | requests + beautifulsoup4 + transitive deps | ~888 KB |

Both are gitignored and rebuilt with `make build`, which must run **before**
`terraform apply` — the paths are hashed by `filemd5` / `filebase64sha256`, so a missing
file fails the plan. They are no longer hand-synced from S3.

The layer's internal layout is `python/lib/python3.12/site-packages/`. That nesting is
load-bearing: Lambda mounts layers at `/opt`, and only `/opt/python` and
`/opt/python/lib/python3.12/site-packages` are on the runtime's `sys.path`. A wrong
layout mounts cleanly and then fails every import at runtime.

Layer versions are immutable — changing `requirements/extractor.txt` publishes version
N+1 rather than mutating N. `create_before_destroy` keeps the live function pointed at a
valid version throughout the swap.

**Build the layer on Linux x86_64** (WSL2 qualifies; native Windows and macOS do not).
`pip` resolves wheels for the machine running it, and `charset_normalizer` is the one
dependency here that is not pure Python. Building elsewhere does not break the layer —
`charset_normalizer` falls back to its pure-python path — it just runs slower and carries
a dead `.so`. The failure is silent, which is why `compatible_architectures` is pinned.
See the runbook for the full story.

`boto3` is deliberately absent from both artifacts: the Python 3.12 runtime already
ships it.

## Inputs / outputs

- Inputs: `lambda_code_bucket`, `lambda_zip_key`, `lambda_zip_path`,
  `lambda_layer_zip_key`, `lambda_layer_zip_path`, `lambda_exec_role_arn`,
  `partitioned_bucket_name`, `scrape_do_parameter_name`, `region`,
  `environment`.
- Outputs: `extractor_lambda_arn`, `extractor_lambda_name`, `deps_layer_arn`.

## Log retention (PR-023)

The function's log group `/aws/lambda/lottery-extractor-<env>` is an explicit resource here
so it carries `retention_in_days` instead of AWS's "never expire" default. It is declared
**before** the function (and the function `depends_on` it): the reverse order lets a fresh
deploy's first invocation auto-create an unretained group under the same name, which then
collides with Terraform's. The group already exists in prod and is `terraform import`ed —
see `docs/runbooks/PR-023-log-retention.md`.

Extra input: `log_retention_days` (default 30). Extra output: `log_group_name`.

## PR-041.2: `SIMPLE_BUCKET` and the write flag are gone

The function's environment no longer carries `SIMPLE_BUCKET` or
`ENABLE_SIMPLE_BUCKET_WRITES`, and the module no longer takes `simple_bucket_name` or
`enable_simple_bucket_writes`. The extractor writes the raw `.txt` once, to
`raw/year=<YYYY>/sorteo=<N>/` in the partitioned bucket.

The flag existed to make PR-041.1 revertible by editing one Terraform value while the
bytes were still in play. The code that read it is gone, so keeping it would be a value
nothing consumes — the kind of contradiction PR-041 exists to remove. Restoring the second
write is now a `git revert` of this PR plus `make deploy`, which is a real rollback path;
it is just no longer a one-liner.
