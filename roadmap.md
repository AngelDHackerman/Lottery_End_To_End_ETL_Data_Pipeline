# Roadmap — Loteria Santa Lucia, "Hiring Manager Ready"
**Owner:** Angel Hernandez
**Companion doc:** [`DoD.md`](./DoD.md) (vision + locked decisions)
**Last updated:** 2026-09-16

> This is the **execution plan**. Each PR below is atomic, independently reviewable, and prompt-ready for Claude Code / Codex. Work them top-to-bottom unless a dependency is noted.
>
> **Ground rules**
> - One PR = one logical change. Many small PRs over a few big ones.
> - Stay on the `master` branch — feature branches named `feat/PR-NNN-short-slug` → PR into `master`.
> - Never delete data in S3. Never `terraform destroy` against the prod buckets until they have `prevent_destroy = true` + S3 Versioning enabled.
> - Every PR must update the **PR Tracker** table at the bottom of this file (set status, link the PR).
> - Tests must pass locally before opening the PR. CI will gate once Phase 5 is in.
> - The owner's focus is **Data Quality + MLOps**, not generic DevOps — when in doubt, optimize for showcasing data correctness, lineage, observability, and reproducibility.

---

## How to use this file with an AI coding agent

Copy-paste the **"Prompt"** block of the target PR into Claude Code / Codex. Each prompt is self-contained:
- Goal
- Files to touch / create
- Acceptance criteria
- Verification steps
- Out-of-scope (so the agent doesn't sprawl)

After the agent finishes:
1. `git diff` and review.
2. Update the PR Tracker (status + PR link).
3. Move on to the next PR.

---

# Phase 0 — Safety net
Do these first. Goal: make the existing prod data unkillable before any refactor.

## PR-001 — Repo hygiene baseline
**Goal:** Strip committed scratch files, add tooling pins, set up `pyproject.toml`, `pre-commit`, `Makefile` skeleton. No behavior change yet.

**Prompt:**
```
You are working in the Loteria_Project repo. Read DoD.md and roadmap.md first.

Task PR-001:
1. Delete committed scratch / artifact files:
   - modules/ETL/Prod/temp_files/ (entire folder, contains .parquet)
   - terraform-lottery/Prod/temp_tf_files/
   - miscellaneous/output.txt
2. Update .gitignore to keep *.parquet, *.zip, build/, .terraform/, .vscode/ ignored (some already there — dedupe).
3. Create pyproject.toml at the repo root using `uv`-compatible PEP 621 metadata:
   - python = "^3.12"
   - project name "loteria-santa-lucia"
   - dev deps: pytest, pytest-cov, ruff, black, mypy, moto, great-expectations, nbstripout, pre-commit
   - runtime deps: requests, beautifulsoup4, pandas, pyarrow, python-dateutil, boto3
4. Add .pre-commit-config.yaml with: ruff, ruff-format, terraform_fmt, nbstripout, end-of-file-fixer, trailing-whitespace.
5. Create Makefile skeleton with empty targets that just `echo`: bootstrap, secrets, build, deploy, test, destroy, lint, fmt, tf-plan, sagemaker. We'll fill them in later PRs.
6. Add a `.python-version` file pinning 3.12.

Do NOT change any application or Terraform code. Do NOT delete the notebooks or images.

Verify:
- `git status` shows only the listed changes.
- `python -c "import tomllib; tomllib.load(open('pyproject.toml','rb'))"` succeeds.
- `pre-commit run --all-files` runs (failures OK, we just want the config to parse).
```

**Acceptance:** Repo has clean baseline tooling. No functional regressions. Commit message: `chore: PR-001 repo hygiene baseline`.

---

## PR-002 — Inventory and protect prod buckets (no Terraform yet)
**Goal:** Prove what's in prod and turn on Versioning + add object protection — *via AWS CLI*, before touching TF. This is the safety belt for everything that follows.

**Prompt:**
```
Read DoD.md §"Phase 0" and roadmap.md PR-002.

Task: produce a bash script `scripts/00_inventory_and_protect.sh` that, given AWS_PROFILE and AWS_REGION env vars:

1. For each of these buckets:
   - lottery-partitioned-storage-prod
   - lottery-data-simple-prod
   Do:
   a. `aws s3 ls --summarize --recursive s3://<bucket>` and pipe the totals (object count, total bytes) into docs/inventory/<bucket>_<UTC_DATE>.txt
   b. Enable versioning: `aws s3api put-bucket-versioning --bucket <bucket> --versioning-configuration Status=Enabled`
   c. Attach a bucket policy that DENIES s3:DeleteBucket and s3:DeleteObject* to everyone except the bucket owner root principal. Save the policy JSON under scripts/policies/<bucket>_protect.json and apply with `aws s3api put-bucket-policy`.
   d. Print a green "✅ <bucket> protected" line.

2. The script must be idempotent (re-running is safe). Use `set -euo pipefail`.

3. Add a one-paragraph README to docs/inventory/README.md explaining what the snapshots are for.

4. Do NOT enable Object Lock (it can only be enabled at bucket creation; we'll address that in a later, deliberate PR).

5. Do NOT touch Terraform.

Verify locally by DRY-RUNNING the script (echo the AWS commands instead of executing) and pasting the dry-run output into the PR description. Owner will run for real.
```

**Acceptance:** Owner runs the script, both buckets show `Versioning: Enabled`, deny-delete policy is in place, inventory file is committed.

---

## PR-003 — Bootstrap remote state backend (S3 + DynamoDB)
**Goal:** A small, separate Terraform stack that creates the state bucket + lock table. Run once, then the main stack uses it.

**Prompt:**
```
Create `terraform/bootstrap/` containing:
- main.tf: aws_s3_bucket "tf_state" (name "loteria-tf-state-<aws_account_id>"), versioning enabled, SSE-S3, public access block, prevent_destroy = true.
- dynamodb.tf: aws_dynamodb_table "tf_locks" (name "loteria-tf-locks", hash_key "LockID", PAY_PER_REQUEST).
- variables.tf: aws_region (default us-east-1), aws_account_id (required).
- outputs.tf: state_bucket_name, lock_table_name.
- provider.tf: aws ~> 5.0, terraform >= 1.6.
- README.md explaining "run once: `terraform init && terraform apply`, then copy the outputs into ../backend.hcl".

Also create `terraform/backend.hcl.example` documenting the bucket / key / region / dynamodb_table values to be filled in.

Do NOT migrate the existing terraform-lottery/Prod state yet — that's PR-004.
```

**Acceptance:** Owner can `cd terraform/bootstrap && terraform apply` in their account and get a clean state backend.

---

## PR-004 — Move existing TF state to remote backend (no resource changes)
**Goal:** Same resources, remote state. Verify the `plan` is empty after migration.

> **⚠️ Plan change during execution (2026-07-02):** the legacy `terraform-lottery/Prod`
> state was found to be **lost** — gitignored (`*.tfstate`), never committed, no local
> copy. The 67 resources still exist in AWS. So PR-004 became a **state reconstruction
> via `terraform import`** instead of a state move. Deliverables: `backend.tf` (fresh
> S3 backend, no `-migrate-state`), `scripts/reconstruct_legacy_state.sh` (idempotent
> bulk import), and `docs/runbooks/PR-004-state-migration.md`. Three resources can't be
> imported (2 `null_resource`, 1 `aws_iam_policy_attachment`) — commented out, handled
> in PR-009/PR-012. Acceptance is unchanged: `terraform plan` == no-op after import.

**Prompt:**
```
Read PR-003's outputs (the state bucket + lock table).

Task:
1. Add backend.tf to terraform-lottery/Prod/ pointing to s3 backend with key "legacy/terraform.tfstate", dynamodb_table = "loteria-tf-locks".
2. Document the migration steps in docs/runbooks/PR-004-state-migration.md:
   - `terraform init -migrate-state -backend-config=../backend.hcl`
   - `terraform plan` MUST show "No changes". If it doesn't, STOP and open an issue.
3. Do not touch any .tf resource — only the backend block + the runbook.

Owner will perform the migration. Agent only writes the files + runbook.
```

**Acceptance:** Plan is empty after migration. State file appears in the new S3 bucket.

---

## PR-005 — Import existing buckets into Terraform with `prevent_destroy`
**Goal:** Uncomment the bucket resources in `s3.tf`, `terraform import` them, add `prevent_destroy = true`, `versioning`, `server_side_encryption`, `public_access_block`. Plan must be empty.

**Prompt:**
```
In terraform-lottery/Prod/s3.tf:

1. Uncomment aws_s3_bucket "lottery_raw_data" (rename to "lottery_partitioned") and aws_s3_bucket "lottery_data_simple" (rename to "lottery_simple").
2. For BOTH:
   - bucket name interpolation must match the existing real names: lottery-partitioned-storage-prod and lottery-data-simple-prod respectively.
   - lifecycle { prevent_destroy = true }
   - Add aws_s3_bucket_versioning resources (Enabled, since we already enabled it in PR-002).
   - Add aws_s3_bucket_server_side_encryption_configuration (AES256).
   - Add aws_s3_bucket_public_access_block (all four to true).

3. Write docs/runbooks/PR-005-bucket-import.md with the exact `terraform import` commands:
   - terraform import aws_s3_bucket.lottery_partitioned lottery-partitioned-storage-prod
   - terraform import aws_s3_bucket.lottery_simple lottery-data-simple-prod
   - and any sub-resource imports needed (versioning, encryption, PAB).

4. After import, `terraform plan` MUST show zero changes (or only no-op metadata).

Hard constraint: do NOT add `force_destroy = true`. Do NOT remove the existing protection bucket policy from PR-002.
```

**Acceptance:** Both buckets are managed by Terraform; plan is empty; `prevent_destroy` is set.

---

# Phase 1 — Reproducible Terraform (modules)
Single env, single root caller. No `envs/dev` `envs/prod` (per DoD §4 decision).

## PR-006 — Module skeleton + `terraform/` root caller
**Goal:** Create the new home (`terraform/`) without moving any resources yet. Make the structure visible so subsequent PRs can move one module at a time.

**Prompt:**
```
Create the following empty Terraform modules (each with main.tf, variables.tf, outputs.tf, README.md — files can be near-empty placeholders with the module's intent):
- terraform/modules/network/
- terraform/modules/storage/
- terraform/modules/iam/
- terraform/modules/etl-lambda/
- terraform/modules/etl-glue/
- terraform/modules/orchestration/   # Step Functions + EventBridge
- terraform/modules/observability/   # CloudWatch dashboards/alarms, SNS
- terraform/modules/catalog/         # Glue DB + crawlers
- terraform/modules/lake-formation/

Create terraform/main.tf (root caller) that references each module with TODO comments — no actual wiring yet.
Create terraform/variables.tf, terraform/outputs.tf, terraform/provider.tf, terraform/backend.tf (pointing at the bootstrap backend, key "main/terraform.tfstate").

Do NOT delete terraform-lottery/Prod/ yet. Both folders will coexist for a few PRs.
`terraform init && terraform plan` in terraform/ should succeed and show nothing to create (because modules are empty).
```

**Acceptance:** New folder structure compiles. Old folder untouched.

---

## PR-007 — Migrate `storage` module (the imported buckets)
**Prompt:**
```
Move the bucket resources created in PR-005 from terraform-lottery/Prod/s3.tf into terraform/modules/storage/.

- Module exposes outputs: partitioned_bucket_name, partitioned_bucket_arn, simple_bucket_name, simple_bucket_arn, athena_results_bucket_name, lambda_code_bucket_name.
- Also move the athena_results bucket and lambda_code_zip bucket here.
- Root terraform/main.tf wires up the module.

Migration uses `terraform state mv` (document in docs/runbooks/PR-007-storage-migration.md). Final `terraform plan` from terraform/ must be empty.

Delete the moved resources from terraform-lottery/Prod/s3.tf (leave the file with only a comment pointer).
```

**Acceptance:** Buckets now managed under the new module path; no resource churn.

---

## PR-008 — Migrate `network` module (VPC, subnets, NAT, IGW, endpoints, SGs)
**Prompt:**
```
Move terraform-lottery/Prod/network.tf into terraform/modules/network/.
Expose outputs: vpc_id, private_subnet_ids, public_subnet_id, sagemaker_sg_id.
Use `terraform state mv` for every resource. Final plan must be empty.
Keep `var.enable_internet` as a module variable, default false.
```

**Acceptance:** Network resources owned by module; no churn.

---

## PR-009 — Migrate `iam` module (clean up wildcards, parameterize users)
**Prompt:**
```
Move terraform-lottery/Prod/iam.tf into terraform/modules/iam/. While moving:

1. Tighten wildcards:
   - secretsmanager:GetSecretValue → resource = the specific lottery secret ARN (passed in as a module input).
   - logs:* → keep wildcard for now but add a TODO comment.
   - glue:* in Step Function policy → narrow to the specific job + crawler ARNs from outputs.

2. Gate the two personal IAM-user attachments (<dev-user>, <admin-user>) behind a variable:
   `variable "personal_iam_users" { type = list(string); default = [] }`
   If empty, the `aws_iam_user_policy_attachment` resources are not created (`for_each = toset(var.personal_iam_users)`). The owner's own tfvars can set the list; a fresh cloner gets nothing.

3. Use `terraform state mv` for all existing resources. Plan must be empty (excluding the personal-user attachments, which may be expected removes — document in the runbook).

Module outputs: lambda_exec_role_arn, glue_job_role_arn, glue_crawler_role_arn, sfn_execution_role_arn, eventbridge_to_sfn_role_arn, sagemaker_execution_role_arn.
```

**Acceptance:** IAM module owns roles; personal-user references are opt-in; plan is clean.

---

## PR-010 — Migrate `etl-lambda` module
**Prompt:**
```
Move terraform-lottery/Prod/lambdas.tf into terraform/modules/etl-lambda/.

Module inputs: lambda_code_bucket, lambda_zip_key, lambda_exec_role_arn, partitioned_bucket_name, simple_bucket_name, secret_name, region.
Module outputs: extractor_lambda_arn, extractor_lambda_name.

Replace the env vars in the function so they pass *bucket names* (not ARNs) and the secret name. Adjust accordingly in PR-013 (code cleanup).

`terraform state mv` to preserve the function. Plan must be empty.
```

**Acceptance:** Extractor Lambda lives under the new module.

---

## PR-011 — Migrate `etl-glue` module (and drop hard-coded script_location)
**Prompt:**
```
Move terraform-lottery/Prod/glue_job.tf into terraform/modules/etl-glue/.

Required changes:
- Remove the hard-coded `s3://lambda-code-zip-prod/lottery_transformer.zip`. Replace with `s3://${var.code_bucket}/${var.script_key}`.
- Expose inputs: code_bucket, script_key, partitioned_bucket_name, simple_bucket_name, glue_job_role_arn, glue_version (default "3.0"), python_version (default "3.9").
- Add a TODO comment for the Glue 4.0 / Py3.10 upgrade spike.
- Output: glue_job_name, glue_job_arn.

Use `terraform state mv`. Plan must be empty.
```

**Acceptance:** Glue job is portable; no hard-coded ARNs.

---

## PR-012 — Migrate `catalog` + `orchestration` modules, kill duplicate EventBridge rule
**Prompt:**
```
1. catalog module: move glue_crawlers.tf AND glue_crawlers_silver.tf into terraform/modules/catalog/.
   - DELETE the legacy `processed/` crawlers (premios_crawler, sorteos_crawler) — they point at a prefix the new transformer no longer writes. Add a one-line note in the module README that the underlying S3 prefix `processed/` is preserved (not deleted).
   - DELETE both `null_resource "run_glue_crawlers"` blocks — the Step Function starts the crawlers; we don't need apply-time triggers.
   - Outputs: db_name, premios_silver_crawler_name, sorteos_silver_crawler_name.

2. orchestration module: move state_machine.tf, eventbridge.tf, cloudwatch_event_rule.tf, cloudwatch_event_target.tf, iam_stepFunctions_eventBridge.tf.
   - DELETE the duplicate: keep `weekly_etl_trigger` (eventbridge.tf, cron(0 18 ? * MON *)) and DELETE `weekly_trigger` (cloudwatch_event_rule.tf, cron(0 14 ? * 6 *)). Document the decision in the module README.
   - Update Step Function to reference the new silver crawlers from the catalog module outputs (not var strings).

Use `terraform state mv` where resources are preserved; `terraform state rm` (NOT destroy) for resources being deleted from code but kept in AWS. For the duplicate EventBridge rule, allow Terraform to destroy it (it's the unwanted one).
```

**Acceptance:** One weekly cron. One set of crawlers. State machine references real resources.

---

## PR-013 — Codify Lake Formation permissions
**Prompt:**
```
Move terraform-lottery/Prod/lake_formation.tf into terraform/modules/lake-formation/.

Codify the manual permissions documented in challanges_faced.md §5:
- aws_lakeformation_resource for the `silver/` prefix of the partitioned bucket, registered with the AWSServiceRoleForLakeFormationDataAccess.
- aws_lakeformation_permissions: grant DESCRIBE+SELECT on the database `lottery_santalucia_db` to the glue_crawler_role.
- aws_lakeformation_permissions: grant CREATE_TABLE, ALTER, DROP, DESCRIBE on the database to the glue_crawler_role.
- aws_lakeformation_permissions: grant DATA_LOCATION_ACCESS on the silver path to the glue_crawler_role.
- IAMAllowedPrincipals compatibility grant: gated behind variable `enable_iam_allowed_principals_compat` (default true), with a comment explaining when to disable.

Test in the owner's account by running `terraform apply` and triggering the silver crawlers manually — they must succeed without manual console clicks.
```

**Acceptance:** A fresh deploy in a new account does not require any Lake Formation console clicks.

---

## PR-014 — Migrate `observability` module (placeholder for Phase 4)
**Prompt:**
```
Create terraform/modules/observability/ with placeholder main.tf containing only:
  resource "aws_sns_topic" "alerts" { name = "loteria-alerts-${var.environment}" }
Module input: alert_email (optional). If set, create aws_sns_topic_subscription "email_alerts".
Module output: alerts_topic_arn.

Phase 4 PRs (PR-024..PR-028) will fill in dashboards + alarms.
```

**Acceptance:** SNS topic exists; email subscription works.

---

## PR-015 — Migrate `sagemaker` to optional module + delete `terraform-lottery/Prod/`
**Prompt:**
```
1. Move terraform-lottery/Prod/sagemaker.tf into terraform/modules/sagemaker/.
2. In terraform/main.tf, wrap the sagemaker module with `count = var.enable_sagemaker ? 1 : 0`. Default false.
3. Update Makefile target `sagemaker`: `terraform apply -var=enable_sagemaker=true -target=module.sagemaker`.
4. After confirming every resource has moved (`grep -r aws_ terraform-lottery/Prod/` returns nothing actionable), DELETE the entire terraform-lottery/ folder. Document in commit message that all state was migrated via `terraform state mv` in PRs 007–014.
5. Update README to point at terraform/ instead of terraform-lottery/Prod/.
```

**Acceptance:** Single root: `terraform/`. Old folder gone. SageMaker is opt-in.

---

# Phase 2 — Code cleanup

## PR-016 — Single source of truth: `src/` layout
**Prompt:**
```
Consolidate the two parallel code trees:

1. Create src/loteria/{extractor,transformer,parser,common}/.
2. Move the *current, working* code into src/loteria/:
   - Extractor: from lambda/extractor/ (it's the Lambda)
   - Transformer + parser: from glue_job_transformer/ (it's the Glue job's source of truth)
   - common: aws_secrets.py, s3_utils.py (deduplicate the two near-identical copies; keep the more complete one and add tests later)
3. DELETE lambda/ and glue_job_transformer/ folders entirely.
4. DELETE modules/ETL/Prod/ scratch scripts (extract.py, hacker_rank.py, transformer_dry_test.py, etc.) — they're stale duplicates.
5. Update all import statements (`from extractor.x` → `from loteria.extractor.x`).
6. Update Glue job script_key path in tfvars docs to reflect the new layout.

Do NOT change runtime logic. The diff should be moves + import path edits + deletions.
```

**Acceptance:** One Python package, `loteria`. No duplicate modules.

---

## PR-017 — Parameterize hard-coded config
**Prompt:**
```
In src/loteria/common/aws_secrets.py:
- Read secret_name from env var LOTERIA_SECRET_NAME (default "lottery_secret_prod_2").
- Read region from env var AWS_REGION (default "us-east-1").
- Replace the brittle `.split(":::")[-1]` ARN parser with a proper extractor (the secret payload should store bucket *names*, not ARNs — flag this as a follow-up).

Update terraform/modules/etl-lambda and etl-glue to pass LOTERIA_SECRET_NAME as an env var / job argument.
```

**Acceptance:** Cloning into a new account only requires changing the secret name in one place.

---

## PR-018 — Structured JSON logging
**Prompt:**
```
1. Add src/loteria/common/logging_setup.py:
   - Function `configure_logging(service_name: str) -> logging.Logger` that installs a JSON formatter (use `python-json-logger`, add to runtime deps).
   - Include fields: timestamp, level, message, service, correlation_id (read from env var CORRELATION_ID, default to a generated UUID).
2. Replace all `print(...)` calls in src/loteria/ with `logger.info/warning/error`.
3. Each entry point (lambda_handler.py, transformer/__main__.py) calls configure_logging() on startup.
4. Update the Step Function definition to pass `CORRELATION_ID.$` = "$$.Execution.Name" to the Lambda and Glue Job.
```

**Acceptance:** CloudWatch logs are valid JSON with a correlation id matching the Step Function execution name.

---

## PR-019 — Lambda Layer for heavy deps
**Prompt:**
```
1. Create scripts/build_lambda_layer.sh that produces layer.zip containing requests + beautifulsoup4 (+ their transitive deps), structured as python/lib/python3.12/site-packages/...
2. Replace build_lambda_package.sh with scripts/build_lambda_function.sh that produces a *thin* code.zip containing only src/loteria/ (no deps).
3. In terraform/modules/etl-lambda/, add aws_lambda_layer_version "loteria_deps" and attach `layers = [aws_lambda_layer_version.loteria_deps.arn]` to the extractor function.
4. Wire `make build` to call both scripts.
5. Verify the function still cold-starts under 3s (manual smoke test by the owner — document in the PR).
```

**Acceptance:** Function zip < 5 MB. Layer zip handles deps.

---

## PR-020 — Glue Job upgrade spike (Glue 4.0 / Python 3.10)
**Prompt:**
```
1. Change terraform/modules/etl-glue defaults: glue_version = "4.0", python_version = "3.10".
2. Run one Glue job execution manually in the owner's account. Capture the CloudWatch log link in the PR description.
3. If it fails, REVERT the defaults and open a follow-up issue with the failure log attached. Do not merge a broken upgrade.

Acceptance: Glue 4.0 / Py 3.10 is on, or we have a documented reason to stay on 3.0/3.9.
```

> **OUTCOME (2026-07-21): documented stay on Python Shell 3.9.** The target is invalid for
> this job type. The transform is a **Python Shell** job, which supports only Python 3.6/3.9
> (3.6 EOL 2026-03-01) — there is no 3.10 — and `glue_version` is **ignored** for Python
> Shell (AWS stores it, the live job reads back `"3.0"`, but "Glue 4.0/5.0" are Spark-only).
> A newer runtime would require migrating the job **type** to Spark (`glueetl`) or Ray — a
> transformer rewrite, filed as a deferred item (see L6 below), not a version bump. Docs-only
> change; `terraform plan` stays a no-op. Runbook: `docs/runbooks/PR-020-glue-runtime-spike.md`.

---

# Phase 3 — Gold layer (Athena CTAS)

## PR-021 — Gold table SQL definitions
**Prompt:**
```
Create sql/gold/ containing one CTAS SQL file per table from DoD.md §"Phase 3":
- 01_gold_draw_summary.sql
- 02_gold_winning_number_frequency.sql
- 03_gold_terminations.sql
- 04_gold_letters_distribution.sql
- 05_gold_geo_winnings.sql
- 06_gold_vendor_leaderboard.sql
- 07_gold_time_series.sql

Each file follows the pattern:
  CREATE TABLE lottery_santalucia_db.gold_<name>
  WITH (
    format = 'PARQUET',
    external_location = 's3://<partitioned_bucket>/gold/<name>/',
    partitioned_by = ARRAY[...]   -- if applicable
  ) AS
  SELECT ...
  FROM lottery_santalucia_db.silver_premios_premios p
  JOIN lottery_santalucia_db.silver_sorteos_sorteos s ON p.numero_sorteo = s.numero_sorteo
  ...;

Constraints:
- Use only the *silver* tables (the ones with `silver_` prefix from PR-012).
- Partition `gold_geo_winnings`, `gold_vendor_leaderboard`, `gold_time_series` by year for cheap scans.
- Add a corresponding DROP TABLE IF EXISTS at the top of each file so re-runs are idempotent.

Do NOT execute the SQL yet. Just commit the files. The owner will run each manually in the Athena console once to validate before PR-022 automates them.
```

**Acceptance:** 7 SQL files. Owner runs at least 2–3 of them by hand and pastes a row count into the PR.

---

## PR-022 — Wire Gold into Step Function
**Prompt:**
```
1. Add an S3 prefix `sql/gold/` under the partitioned bucket. Upload all SQL files from PR-021 there via a Terraform aws_s3_object for_each over fileset("sql/gold", "*.sql").
2. Extend the Step Function (terraform/modules/orchestration/state_machine.tf):
   - After RunSorteosCrawler, add a Map state "BuildGold" with one iteration per SQL file.
   - Each iteration calls arn:aws:states:::athena:startQueryExecution.sync with the file contents (loaded via States.Format from S3 — simplest is to inline a SELECT against the result_configuration of the workgroup).
   Alternative if loading SQL from S3 in SFN is painful: hard-code the 7 query strings as a States.Choice. Pick whichever is more readable.
3. Update SFN IAM (iam_stepFunctions_eventBridge.tf) to allow:
   - athena:StartQueryExecution, athena:GetQueryExecution
   - s3:GetObject on the partitioned bucket sql/gold/ prefix
   - s3:PutObject on the athena_results bucket
   - glue:CreateTable, glue:GetTable, glue:UpdateTable on the lottery_santalucia_db
4. After Gold queries succeed, add a final state "RunGoldCrawler" — a new crawler defined in catalog module that crawls s3://<partitioned>/gold/ and registers tables under prefix `gold_`.
```

**Acceptance:** A full Step Function run from cold produces Bronze → Silver → Gold and the new gold_* tables are queryable in Athena.

---

# Phase 4 — Observability (fleshes out PR-014's placeholder)

PRs in this phase can land in any order, but PR-023 first.

## PR-023 — Log retention everywhere
**Prompt:**
```
In terraform/modules/etl-lambda, etl-glue, orchestration, catalog: create aws_cloudwatch_log_group resources EXPLICITLY (instead of letting AWS auto-create them) with retention_in_days = 30.

For each existing service that auto-creates a log group, either:
(a) `terraform import` the existing group and set retention, or
(b) Pre-create the group with the canonical name (e.g. /aws/lambda/<function-name>) — AWS will reuse it.

Add a variable `log_retention_days` (default 30) so the owner can crank it up for prod.
```

> **Scope notes discovered while executing (2026-07-26):**
> - **Glue has no per-job/per-crawler log groups.** A Python Shell job writes to the
>   account-wide `/aws-glue/python-jobs/{output,error}`, crawlers to `/aws-glue/crawlers`
>   (`--continuous-log-logGroup` is Spark-only — same job-family split as PR-020). Setting
>   retention therefore means owning three account-shared groups, gated behind
>   `manage_shared_glue_log_groups` (default true).
> - **The orchestration module gained Step Functions execution logging**, which was OFF —
>   the pipeline had no CloudWatch record of a run at all. New group
>   `/aws/vendedlogs/states/…` (prefix is mandatory), `sfn_log_level` default `ALL`.
> - Resolves PR-009's two `TODO PR-023` IAM wildcards: the Glue one narrows to
>   `/aws-glue/*`; the SFN one splits, and its delivery half **must** stay `"*"` because AWS
>   documents those actions as not supporting resource-level permissions.
> - 5 of the 6 groups already exist and must be **imported**. Runbook:
>   `docs/runbooks/PR-023-log-retention.md`.

## PR-024 — CloudWatch dashboard
**Prompt:**
```
Add aws_cloudwatch_dashboard "loteria_pipeline" in terraform/modules/observability/ with widgets:
- Step Function: ExecutionsSucceeded, ExecutionsFailed, ExecutionTime (p50/p95/p99)
- Lambda extractor: Errors, Throttles, Duration
- Glue Job: glue.driver.aggregate.numCompletedTasks, glue.ALL.s3.filesystem.read_bytes
- S3 object counts under raw/, silver/, gold/ (via a tiny custom metric pushed by a 1-min Lambda — defer the Lambda part to PR-027 if heavy)
- Athena: QueryQueueTime, EngineExecutionTime, ProcessedBytes for workgroup "lottery-wg"
```

> **⚠️ The two Glue widgets above are IMPOSSIBLE for this job (verified live 2026-07-26).**
> `glue.driver.aggregate.numCompletedTasks` and `glue.ALL.s3.filesystem.read_bytes` are
> **Spark** metrics; the transform is a Python Shell job and publishes no job telemetry.
> The whole `AWS/Glue` namespace holds one metric — `ResourceUsage`, an account-level
> service-quota gauge with **no `JobName` dimension** — and there are **no crawler metrics
> at all**. Same pythonshell-vs-`glueetl` split as PR-020.
>
> **Substitute:** Step Functions *service-integration* metrics (`AWS/States`,
> `ServiceIntegrationResourceArn`) give per-stage success/failure/duration for the Glue job,
> the crawlers and the Athena CTAS. Gotcha: that dimension's value is **account-qualified**
> (`arn:aws:states:us-east-1:<acct>:glue:startJobRun.sync`, not the bare
> `arn:aws:states:::glue:...` used in the state machine) and identifies the integration
> **type**, not the resource. Glue-specific detail comes from Logs Insights widgets over the
> PR-023 log groups. S3 object counts deferred to PR-027 as the prompt allows.

## PR-025 — Alarms
**Prompt:**
```
Add aws_cloudwatch_metric_alarm resources, each notifying SNS topic from PR-014:
1. SFN_ExecutionFailed: AWS/States ExecutionsFailed > 0 over 5 min
2. SFN_NoSuccessIn8Days: AWS/States ExecutionsSucceeded < 1 over 8 days (composite or expression alarm; choose simplest)
3. Lambda_Errors: AWS/Lambda Errors > 0 over 5 min for the extractor
4. Glue_JobFailed: AWS/Glue Job.failure > 0
5. Crawler_Failed: AWS/Glue glue.driver.aggregate.numFailedTasks > 0 on each silver/gold crawler
6. ScrapeDo_Failed: alarm on the "ScraperHttpStatus" custom metric from PR-026 when any non-200 StatusCode is emitted (esp. 401/402/429 — auth/quota/rate-limit). scrape.do is a third-party proxy on the FREE TIER; if the free plan ends or the quota is hit, the weekly run breaks. Today this only surfaces indirectly (fetch_via_proxy raises on non-200 → Lambda_Errors + SFN_ExecutionFailed fire), so this dedicated alarm names the real cause instead of a generic Lambda error. Depends on PR-026's metric — if ordering, land PR-026 first.
```

> **⚠️ Alarms 4 and 5 hit the same dead end as PR-024's Glue widgets.** `AWS/Glue`
> `Job.failure` and `glue.driver.aggregate.numFailedTasks` do **not exist** for a Python
> Shell job or for crawlers — confirmed live 2026-07-26, the namespace has only
> `ResourceUsage`. Alarm them on `AWS/States` `ServiceIntegrationsFailed` with
> `ServiceIntegrationResourceArn` = the account-qualified `glue:startJobRun.sync` /
> `aws-sdk:glue:startCrawler` values instead (see the PR-024 note), or on a CloudWatch Logs
> metric filter over `/aws-glue/python-jobs/error`. Alarm 2 (`NoSuccessIn8Days`) also needs
> care: `ExecutionsSucceeded` reports **no datapoints** rather than zero when nothing runs,
> so the alarm must treat missing data as breaching.

> **Notes from executing it (2026-08-02):**
> - **8 days is not possible — the alarm is 7.** CloudWatch caps an alarm's total evaluation
>   window: "`Period` multiplied by `EvaluationPeriods` can't be more than 604,800 seconds."
>   8 × 86,400 = 691,200 and the API rejects it; the cap is on the window itself, so no
>   composite/expression form gets around it. 7 × 86,400 is the exact ceiling **and** the
>   right number for a weekly trigger — a healthy week always contains one success, and a
>   missed Thursday alarms at the next 00:00 UTC.
> - **The missing-data note above is half right.** Live data shows `ExecutionsSucceeded`
>   publishes a real `0` on a day when a run *failed*, and **no datapoint** on a day when
>   nothing ran. `breaching` is still correct — it is the second case (a silently dead
>   pipeline) that would otherwise be unalarmable.
> - **Alarm 5 needed two resources, not one.** The Glue job uses `startJobRun.**sync**`, so a
>   failed integration really does mean a failed job run. The crawlers use
>   `aws-sdk:glue:startCrawler`, which has **no `.sync` variant** — the integration succeeds
>   the instant the crawler starts, so a crawl that starts and then fails is invisible while
>   the run proceeds to build gold from a stale catalog. Covered by an EventBridge rule on
>   `Glue Crawler State Change` / `state: Failed`. A Logs metric filter over
>   `/aws-glue/crawlers` was rejected: the group is account-wide, **another project writes to
>   it**, filters cannot be scoped to a stream, and the crawler name is absent from
>   individual error lines.
> - **⚠️ The alerts topic has ZERO subscribers** (`alert_email` defaults to `""`), so these
>   alarms currently notify nobody. **PR-028 should be pulled forward** or `alert_email` set
>   in tfvars at apply time.
> - Adding the EventBridge → SNS target **replaces the topic's default policy**; the module
>   reproduces the default account-owner statement alongside the new grant.
> - Also noticed, out of scope: because `startCrawler` does not wait, the gold CTAS can begin
>   *before* the crawlers finish, not just when they fail. Measured on the 2026-07-30 run,
>   **2 of the 7 CTAS started 53 s before the catalog was written**. PR-025's alarms do NOT
>   cover this — every crawl *succeeds*; the pipeline is green and the data is wrong. Filed
>   as **PR-026.1** with the full timeline.
> - Runbook: `docs/runbooks/PR-025-alarms.md`.

## PR-026 — Scraper response-code custom metric
**Prompt:**
```
In src/loteria/extractor/scraping.py, after each fetch_via_proxy call, emit a CloudWatch custom metric "ScraperHttpStatus" with dimension StatusCode=<code>. Use boto3 cloudwatch.put_metric_data with a 1-count value.
Emit the status BEFORE raising on non-200, so a failed proxy call (401/402/429 etc.) still produces a metric data point to alarm on.
Update the dashboard from PR-024 to include this metric.
Update IAM in etl-lambda module to allow cloudwatch:PutMetricData.

NOTE: this metric is what PR-025's ScrapeDo_Failed alarm watches. Rationale: scrape.do is a third-party proxy used on the FREE TIER — there is no guarantee how long it stays free. When the free plan lapses or the quota is exceeded, the proxy returns auth/quota/rate-limit codes (401/402/429) and the weekly scrape silently degrades to "Lambda error." A scrape.do-specific alarm gives an early, unambiguous heads-up (e.g. "start paying / swap proxy") instead of a generic failure.
```

> **Notes from executing it:**
> - **Two metrics, not one.** A CloudWatch alarm watches exactly one metric with one
>   dimension set, so `ScraperHttpStatus{StatusCode}` alone cannot express "alarm on any
>   non-200" without enumerating codes in advance. A dimensionless companion metric
>   **`ScraperHttpErrors`** (emitted only on non-200) is what PR-025 should alarm on, with a
>   plain `>= 1` threshold. The dashboard widget uses `SEARCH()` so new codes appear with no
>   Terraform change.
> - **`cloudwatch:PutMetricData` supports no resource-level permissions.** Scope it with the
>   `cloudwatch:namespace` condition key instead of leaving `Resource = "*"` bare.
> - **The namespace is declared twice** (Terraform `metrics_namespace` + Python
>   `loteria.common.metrics.NAMESPACE`) and a mismatch fails *silently* — every publish is
>   denied and swallowed. Keep them equal.
> - **This does NOT catch the Cloudflare waiting room**, which returns HTTP **200** with a
>   queue page — the actual cause of the 2026-07-19/20 failures. It catches scrape.do's own
>   401/402/429/5xx. Waiting-room detection needs content inspection: PR-031.
> - Runbook: `docs/runbooks/PR-026-scraper-metric.md`.

## PR-026.1 — Fix the race between `startCrawler` and the gold CTAS

**Why this is not "PR-041":** it is a **correctness defect**, not deferred scope. Found while
writing PR-025's crawler alarm; numbered `.1` so it sits next to the PR that found it and
gets picked up before more gold tables are added.

### What is happening

The state machine starts the two silver crawlers with
`arn:aws:states:::aws-sdk:glue:startCrawler`. **There is no `.sync` variant of that
integration**, so Step Functions fires the call and moves to the next state immediately — it
does not wait for the crawl to finish. The very next states are `PrepGold` → `BuildGold`,
which run the 7 gold CTAS.

So the CTAS queries race the crawlers. **Whoever wins decides whether gold sees this week's
data.**

This matters because the silver tables are partitioned by **`(year, sorteo)`** — verified
live, 109 partitions each. Every weekly run therefore creates a **brand-new partition**, and
a new partition is invisible to Athena until a crawler registers it in the Glue catalog.
This is not the usual "new files inside an existing partition" case, which Athena would pick
up on its own.

### Measured on the 2026-07-30 run (the last successful one)

| Time (UTC-3) | Event |
|---|---|
| 15:01:48.9 | `RunSorteosCrawler` — the *call* returns, SFN moves on |
| **15:02:02.2** | **first 2 `RunCTAS` start** (13 s later) |
| 15:02:09 | the sorteos crawl actually begins scanning |
| 15:02:43 | "Classification complete, writing results to database" |
| **15:02:55** | **"Finished writing to Catalog"** — the catalog is now current |
| 15:02:57 → 15:04:03 | the remaining 5 CTAS start |
| 15:06:34 | crawler reaches READY (3m39s of teardown *after* the catalog write) |

**Two of the seven CTAS ran 53 seconds before the catalog was updated.** The other five were
fine. Which two lose the race depends on `Map` scheduling (`MaxConcurrency = 3`), so **the
affected gold table is not deterministic** — a different table can be stale each week.

### Why nothing looks broken today

Checked live: `gold_draw_summary` has 109 rows, `silver_sorteos_sorteos` has 109 distinct
sorteos, and `MAX(numero_sorteo)` is **3130 in both**. No drift right now.

That is luck, not health. The 2026-07-30 run introduced **no new sorteo** (3130 was already
in the catalog from the 2026-07-26 run), so the two CTAS that read a stale catalog read a
*correct* stale catalog. The damage only materializes on a run that actually ingests a new
sorteo — i.e. a normal week — and then it is silent: no failure, no alarm, just a gold table
missing the newest draw until the following week's rebuild papers over it.

**PR-025 does not fix this.** Its crawler alarms fire when a crawl *fails*; here every crawl
succeeds. The pipeline is green and the data is wrong.

**Prompt:**
```
Fix the ordering in terraform/modules/orchestration/main.tf so the gold CTAS cannot start
before both silver crawlers have finished writing to the Glue catalog.

Preferred approach — poll for completion (there is no .sync integration to switch to):
1. After RunSorteosCrawler, add a Wait state (~30 s) then a Task using
   arn:aws:states:::aws-sdk:glue:getCrawler for each crawler.
2. A Choice state loops back to the Wait while Crawler.State != "READY", and proceeds to
   PrepGold only when both are READY.
3. Add a total-wait guard so a hung crawler fails the execution instead of looping forever
   (a counter incremented in a Pass state, or a Wait/Choice budget of ~15 min — the observed
   worst case is 4m26s wall clock, of which only the first ~46 s is catalog work).
4. The SFN IAM policy needs glue:GetCrawler on both silver crawlers. Narrow it the way
   PR-009 narrowed StartCrawler — do not reintroduce a wildcard.

Consider instead (and document the choice): run the two crawlers in a Parallel state, since
today premios and sorteos are started back-to-back and both must finish anyway.

Verification:
- terraform plan shows ONLY the state machine + the SFN IAM policy changing.
- Trigger one execution and confirm from the execution history that every RunCTAS
  timestamp is AFTER the "Finished writing to Catalog" line for BOTH crawlers in
  /aws-glue/crawlers.
- Confirm gold row counts match silver on a run that ingests a new sorteo:
  SELECT MAX(numero_sorteo) FROM gold_draw_summary  -- must equal silver's MAX

Out of scope: retries/Catch on the other states, the crawler-failure alarms (PR-025 owns
those), and any change to the CTAS SQL itself.
```

**Acceptance:** No CTAS can observe a catalog older than the run that triggered it. On a run
that ingests a new sorteo, `MAX(numero_sorteo)` in gold equals silver's in the same run.

> **Notes from executing it (2026-08-09):**
> - **Took the `Parallel` option.** Both crawlers must finish before gold can build, and
>   `READY` lags the catalog write by ~3.5 min of crawler teardown, so serial polling would
>   have paid that twice for nothing.
> - **Polling for `State == READY` alone would have been a NEW bug.** `READY` is also what a
>   crawler reports in the gap between `StartCrawler` returning and the control plane
>   flipping it to `RUNNING` — the first poll could read that stale value and declare a crawl
>   finished before it began. Each branch now captures `LastCrawl.MessagePrefix` (the crawl's
>   own UUID) *before* starting, and completion requires that prefix to have **changed**.
>   A crawler that has never run has no `LastCrawl` block at all, so that case gets its own
>   Choice rule and every comparison is `IsPresent`-guarded.
> - **Step 4 of the prompt was already done.** PR-009 granted `glue:GetCrawler` alongside
>   `glue:StartCrawler`, already narrowed to the two silver crawler ARNs — verified against
>   the live `sfn-lottery-policy-prod` v7, not the code. This PR needs **no IAM change**;
>   the plan is exactly `1 to change`.
> - **Added beyond the prompt, deliberately:** a `Verify` Choice fails the execution when
>   `LastCrawl.Status != SUCCEEDED`. A failed crawl leaves the catalog exactly as stale as no
>   crawl, so the acceptance criterion is not met without it. This *changes* behaviour — a
>   failed crawl used to let the pipeline finish green — and it gives the run an owner
>   (PR-025's `SFN_ExecutionFailed`).
> - **`aws stepfunctions validate-state-machine-definition` is the cheap gate here.** The
>   definition is generated by a `for` expression over a map, so a `Choice`/intrinsic typo
>   would otherwise surface five minutes into a weekly run. Result `OK`, 0 diagnostics.
> - **✅ VERIFIED IN PROD 2026-08-09** — execution `pr0261-verify-1786291620`, `SUCCEEDED` in
>   4m59s. Last catalog write **16:08:42.100 UTC**, first `RunCTAS` **16:09:04.466 UTC** →
>   **+22.4 s margin**, against **−53 s** on the pre-fix 2026-07-30 run. A ~75 s swing; all 7
>   CTAS started after both crawlers had written. Each branch polled **twice** (a `1` would
>   have meant the first poll read a stale `READY`), and both reached `CrawlSucceeded`.
>   Data check: `gold_draw_summary` and `silver_sorteos_sorteos` both `MAX(numero_sorteo)`
>   **3132**, 111 rows vs 111 sorteos. This check is *conclusive* now, unlike before the fix —
>   the counts moved 109/3130 → 111/3132, so new sorteos really were catalogued.
> - **Latency was cheaper than estimated:** predicted +4–5 min, measured **+40 s** (4m59s vs a
>   ~4m20s baseline). `Parallel` overlaps the two waits and both crawlers hit `READY` within
>   two poll intervals.
> - **Renumbered `.5` → `.1` on 2026-08-09** at the owner's request (purely cosmetic — the
>   only code touched was HCL comments, and `terraform plan` stayed `No changes`).
> - Runbook: `docs/runbooks/PR-026.1-crawler-race.md`.

---

## PR-027 — (Optional) S3 object-count emitter
**Prompt:**
```
Tiny scheduled Lambda (EventBridge cron every 1 hour) that runs:
  for prefix in ["raw/", "silver/", "gold/"]:
    count = sum(1 for _ in s3.list_objects_v2_paginated)
    cloudwatch.put_metric_data(MetricName="ObjectCount", Dimensions=[{"Layer": prefix}], Value=count)
Add to terraform/modules/observability/ as a sub-module or new aws_lambda_function. Skip if the dashboard from PR-024 already feels rich enough.
```

> **Notes from executing it (2026-08-09): built, not skipped.** The reason is worth keeping:
> every other widget on the PR-024 dashboard measures an **execution**; none measures the
> **asset**. A run can go green end to end and add nothing — the extractor re-scrapes a page
> it already has, the transformer rewrites the same partition, `AWS/States` reports success
> and PR-025's alarms stay quiet. A flat `raw/` line beside green executions is the only
> place that shows. Same category as PR-026.1: green pipeline, wrong data.
> - **S3's free metrics can't do this.** `AWS/S3` `NumberOfObjects` / `BucketSizeBytes` are
>   per-**bucket** only. All three medallion layers share one bucket, so a custom emitter is
>   the only way to get the per-prefix breakdown.
> - **Emits `BytesStored` too** (beyond the prompt). It comes back in the same
>   `ListObjectsV2` response as the count — no extra API call — and an object *existing* is
>   not an object *having data*: a truncated scrape still increments `ObjectCount`. Cost of
>   the extra series is 3 metrics × $0.30/mo.
> - **The dimension format in the prompt is wrong.** boto3 wants
>   `[{"Name": "Layer", "Value": ...}]`, not `[{"Layer": ...}]`.
> - **`aws_lambda_permission` is the silent-failure trap.** EventBridge invokes Lambda by
>   *resource policy*, not by execution role. Without it the rule fires forever, nothing runs,
>   and the only evidence is the rule's `FailedInvocations` metric.
> - **No `s3:GetObject` in the role.** Counting and sizing come entirely from the list
>   response, so the emitter can see that objects exist and how big they are and can never
>   read them. `s3:ListBucket` goes on the *bucket* ARN — the `bucket/*` form grants nothing.
> - Gated by `enable_object_count_emitter` (default true) so "optional" is real without
>   deleting code. `processed/` excluded — frozen legacy prefix from PR-012.
> - **Plan surprise worth remembering: the gold-purge Lambda shows up as a change in this
>   PR, and it is not a mistake.** PR-023 gave `module.orchestration` a
>   `depends_on = [module.iam]`; a module whose `depends_on` target has pending changes
>   **cannot have its data sources read at plan time**. PR-027 adds 4 resources to
>   `module.iam`, so `data.archive_file.gold_purge` is deferred → `source_code_hash` unknown
>   → a planned in-place update that re-uploads byte-identical code (local zip hash and the
>   deployed `CodeSha256` both `rWrVT00c…`). One-time, and it will recur for **any** future
>   PR that adds a resource to `module.iam`.
> - Runbook: `docs/runbooks/PR-027-object-count.md`.

## PR-028 — Wire SNS email subscription via tfvars
**Prompt:**
```
Add `alert_email = "you@example.com"` to terraform.tfvars.example as a PLACEHOLDER.
Never commit a real address: terraform.tfvars.example is public, terraform.tfvars is gitignored — the owner's real address goes only in the latter.
Document that the owner must confirm the SNS email subscription in their inbox after first apply.
```

> **Notes from executing it (2026-08-09):**
> - **This is the PR that makes PR-025 real.** Those six alarms had been sitting on a topic
>   with **zero subscribers** — correct alarms, silent inbox. Verified live before the change:
>   `list-subscriptions-by-topic` returned an empty list.
> - **`terraform apply` cannot finish this.** AWS emails a confirmation link and a human must
>   click it; there is no API to confirm on the subscriber's behalf, by design. Terraform
>   reports the subscription **created either way**, so a green apply is *not* proof that
>   alerts will arrive. Unconfirmed subscriptions carry the literal ARN
>   `PendingConfirmation`. The link expires after 3 days (`apply -replace` resends), the
>   subject line is generic, and it often lands in spam.
> - **`confirmation_timeout_in_minutes = 1` is not the click deadline** — it is only how long
>   Terraform waits before giving up on observing confirmation.
> - **Confirming the subscription only tests the last hop.** It proves SNS reaches the inbox,
>   not that an *alarm* reaches SNS (which also needs the topic policy and `alarm_actions`).
>   `aws cloudwatch set-alarm-state --state-value ALARM` drives a real transition through the
>   whole chain and is safe — CloudWatch overwrites the forced state at the next evaluation.
>   Expect **one** email, not two: `ok_actions` is deliberately unset.
> - **Added beyond the prompt:** a plan-time regex validation on `alert_email`. SNS accepts
>   almost any string as an email endpoint and simply never delivers, so a typo would
>   silently recreate the very "alarms notify nobody" state this PR removes.
> - The `.example` suffix is what keeps the template out of `.gitignore`'s `*.tfvars` glob —
>   verified both directions with `git check-ignore`, plus a `git grep` for the real address
>   across tracked files.
> - Runbook: `docs/runbooks/PR-028-alert-email.md`.

---

# Phase 5 — QA / Testing (the showcase)

## PR-029 — pytest skeleton + first parser unit tests
**Prompt:**
```
1. Create tests/ with tests/unit/, tests/integration/, tests/fixtures/.
2. Capture 3 real .txt files from raw/ and store under tests/fixtures/sorteos/, anonymizing
   ONLY the vendor-name segment: `VENDIDO POR <name>, DE <ciudad>[, <depto>]` becomes
   `VENDIDO POR VENDOR_001, DE <ciudad>[, <depto>]`.
   ⚠️ Do NOT replace the whole `vendido_por` field. It is comma-delimited and
   `split_vendido_por_column` splits on commas, so collapsing it to a bare `VENDOR_001`
   destroys ciudad/departamento and makes test 3's "yields vendedor/ciudad/departamento;
   handles ciudad-only rows" impossible to write. Ciudad and departamento are public
   geography, not personal data — keep them verbatim. Keep `NO VENDIDO` lines untouched.
   Use a stable name→id map so the same person is the same VENDOR_NNN in every fixture.
3. Write tests/unit/test_parser.py covering:
   - split_header_body: HEADER/BODY found correctly; ValueError on malformed input
   - process_header: every field extracted; correct types; raises on missing fields
   - process_body: count of premios matches expected; "NO VENDIDO" sets vendido_por correctly
   - split_vendido_por_column: yields vendedor/ciudad/departamento; handles ciudad-only rows
4. Configure pytest in pyproject.toml: --cov=src/loteria --cov-fail-under=70 (will ratchet up).
5. Wire `make test` to `pytest -v`.
```

> **Notes from executing it (2026-08-09):**
> - **`--cov-fail-under=70` is NOT reachable here, and shipping it would break the gate on
>   the PR that introduces it.** `src/loteria` is 502 statements; PR-029 covers `parser.py`
>   (59) = **11.8%**, PR-030 adds `transformer.py` (111) = **33.9%**, and PR-031's scraper
>   test is skipped by default so it adds 0. A gate that fails from birth just teaches
>   everyone to run `pytest --no-cov`. Set to **11** and raised in the same PR that adds the
>   tests (PR-030 → 33, PR-035 → 85, which already says "add tests as needed"). Coverage is
>   measured over **all** of `src/loteria`, not scoped to the tested modules — a flattering
>   number that hides the untested majority is the wrong default for a data-quality repo.
> - **The anonymizer is committed** (`scripts/anonymize_fixture.py`) rather than run ad hoc,
>   with a `--check` mode that exits non-zero if a fixture still holds a real name. Run all
>   files in ONE invocation: the shared name→id map is what keeps a person mapped to the same
>   `VENDOR_NNN` across fixtures.
> - **The vendor field holds more than names.** Real example in the capture:
>   `PERSONA CON DISCAPACIDAD VISUAL <nombre>` — disability status. Replacing the whole
>   pre-comma segment removes it; matching "name-shaped" substrings would not have. Worth
>   knowing that `raw/` and `silver_premios_premios.vendedor` are more sensitive than the
>   column name suggests.
> - **Fixture choice matters more than "3 files".** The extraordinario is in the set because
>   extraordinarios use a **separate numbering sequence** (411/412/413, not 3xxx) and contain
>   **zero** `NO VENDIDO` lines — two assumptions that are otherwise easy to bake in.
> - 45 tests, `parser.py` at **100%** coverage.

## PR-030 — Transformer unit tests with moto
**Prompt:**
```
Write tests/unit/test_transformer.py:
- Use moto to stand up fake partitioned + simple buckets.
  ⚠️ Use `from moto import mock_aws`, NOT `mock_s3`. `mock_s3` is the moto v4 API and was
  REMOVED in moto 5 (one `mock_aws` now covers every service). `moto` is unpinned in
  pyproject, so pip installs 5.x and `from moto import mock_s3` raises ImportError.
- Upload a fixture .txt under raw/year=2024/sorteo=3046/.
- Run transformer.transform(...) against the fake buckets.
- Assert: silver parquet files appear at the expected key, schema matches the canonical one, dtypes correct, year partition derived correctly.
- Add an edge-case test for the "Invalid fecha_sorteo" path (it should raise ValueError).
```

> **Notes from executing it (2026-08-09):** 23 tests, `transformer.py` at **86%**, suite
> total **42.23%** (the 33.9% estimate was low — moto exercises `s3_utils` to 73% and
> `aws_secrets` to 45% as a side effect of running the transform for real).
> - **Two import-time landmines had to be defused before the module could even load**, and
>   both are properties of how it runs in Glue: `from awsglue.utils import getResolvedOptions`
>   at module scope (awsglue is not on PyPI — stubbed in `tests/conftest.py`), and
>   `buckets = get_secrets()` at module scope, a Secrets Manager call that fires on **import**
>   (the same fact that forced `scripts/glue_zip_main.py` to bridge `--LOTERIA_SECRET_NAME`
>   into the env before importing the transformer).
> - **`transform()` reads from its `bucket_name` argument but WRITES to module globals**
>   (`partitioned_bucket` / `simple_bucket`). They agree in production because `main()` sets
>   both, but a caller passing only `bucket_name` would read one bucket and write to another.
>   Latent smell, not fixed here — out of scope for a test PR.
> - **Schema is asserted at the PARQUET level, not the pandas level.** Parquet is the real
>   contract (the crawler infers the Athena table from it, and the gold CTAS read that table),
>   and it is the only version-stable choice: local pandas 3.x gives an un-cast string column
>   the new `str` dtype while Glue's Python Shell 3.9 pandas gives `object`. Both write a
>   Parquet string. Numeric/timestamp types are still pinned exactly, since the code casts
>   them explicitly and int32-vs-int64 is visible to Athena.
> - **Found while writing the schema test: `tipo_sorteo` is the one string column in
>   `sorteos_df` that never passes through `_to_string()`** — its type is left to pandas
>   inference. Harmless today, but it means a pandas upgrade inside Glue could silently change
>   the Silver Parquet schema. Worth an explicit cast in a future PR.
> - **The strongest test is `test_year_comes_from_fecha_sorteo_not_from_the_raw_path`.** The
>   Silver year partition is derived from the parsed `fecha_sorteo`, not from the `year=` in
>   the raw key. In every real file those agree, so a naive test would pass on a coincidence;
>   filing the fixture under `year=1999` and asserting it lands in `year=2024` proves the
>   derivation.

## PR-031 — Scraper contract test (canary)
**Prompt:**
```
Write tests/integration/test_scraper_contract.py:
- Marks: pytest.mark.integration; skip by default unless env var RUN_LIVE_SCRAPER=1.
- Hits the real loteria.org.gt via scrape.do (token from env), parses the awards page, asserts:
  * at least one `<a href="...id=...">` exists
  * the heading h2 matches the SORTEO regex
  * div.heading_s1.text-center exists
  * div.card-body div.row has at least 3 children
- This test is the canary that catches the site changing layout *before* the weekly run does.

Document a GitHub Actions cron workflow that runs ONLY this test every Sunday at 18:00 UTC (one day before the Monday cron). If it fails, the owner gets a notification before prod fails.
```

> **Notes from executing it (2026-08-09):** 7 tests, **all passing against the live site**.
> - **The cron is WEDNESDAY 18:00 UTC, not Sunday.** The prompt's "one day before the Monday
>   cron" is stale: PR-022 moved the pipeline to **Thursday**. A Sunday run would land in the
>   exact post-Saturday Cloudflare waiting-room window that the Thursday move exists to dodge,
>   and would mostly report skips. Wednesday keeps the 24h lead time the prompt actually
>   wanted.
> - **The workflow is CREATED here, not just documented** (`.github/workflows/scraper-canary.yml`).
>   A documented-but-absent canary protects nothing. **PR-034 must not recreate it** — its
>   prompt also lists `scraper-canary.yml`; that half is already done.
> - **The canary does NOT import `loteria.extractor.scraping`.** That module calls
>   `get_secrets()` at import time, so importing it would drag Secrets Manager (and AWS
>   credentials) into a workflow that otherwise needs none. The token comes from
>   `SCRAPE_DO_TOKEN` instead. The cost is that the selectors are written twice, so an
>   **offline** test asserts every locator literal still appears in `scraping.py` — otherwise
>   a scraper edit could leave the canary watching a selector nothing uses.
> - **⚠️ pytest gotcha, cost an hour: `item.keywords` contains the test's PATH components.**
>   PR-029's conftest skipped on `"integration" in item.keywords`, which matches *every* test
>   under `tests/integration/` regardless of marker — so the offline guard above was silently
>   skipped. Invisible until this PR put the first file in that directory. Fixed to
>   `item.get_closest_marker("integration")`.
> - **Three failure modes are distinguished**, because they need different responses: a
>   Cloudflare waiting room (HTTP **200** with a queue page — invisible to PR-026's status
>   metric) **skips**; a scrape.do 401/402/429 **fails** naming the proxy quota; a real
>   selector mismatch **fails** naming the selector.
> - **Added beyond the prompt:** the prompt's `len(rows) >= 3` only proves three rows exist,
>   not that the third still holds the prizes — the extractor indexes `result_divs[2]`
>   positionally, so inserting one row above it would silently write the wrong text to `raw/`.
>   A companion test asserts row 3 contains ≥10 prize-shaped lines.
> - The workflow reuses one open issue instead of filing a duplicate every week, and fails
>   loudly if `SCRAPE_DO_TOKEN` is unset (a canary that silently skips everything is worse
>   than none). **The owner must add that repository secret.**
>
> **⚠️ FOLLOW-UP FIX 2026-08-15 (branch `fix/canary-token-leak`, non-roadmap) — this PR could
> have published the scrape.do token.** scrape.do authenticates by **query parameter**, so
> the token sits in every request URL, and every `requests` exception embeds that URL. Chain:
> a ConnectionError prints the token in the traceback → `tee canary.log` writes it to disk
> **raw** (GitHub masks its log *stream*, not a file the job writes) → the failure handler
> builds the issue body from that file → **the repo is public**. Observed for real: a local
> run on 2026-08-15 failed with the live token in full in the traceback. Fixed in two layers
> — `fetch()` now catches `requests.RequestException` and re-raises scrubbed (`from None` is
> load-bearing: without it Python still prints the original under "During handling of the
> above exception"), and the workflow scrubs `canary.log` before anything reads it. Seven
> unmarked (offline, always-run) tests guard it, including one that renders the full
> traceback the way pytest would and asserts the token is absent. **Also fixed here:** the
> issue step's `steps.canary.outcome == 'failure'` condition never fired when the *token
> guard* failed (different step, no id), which is why three weeks of red canary runs filed
> no issue at all. Now plain `failure()`.
>
> **The ordering was botched, and that is the part worth remembering.** This PR's own
> description said *"merge this before adding the `SCRAPE_DO_TOKEN` repository secret"* — and
> on 2026-08-27 the secret was added first, during the PR-031.1 restore, while this fix sat
> open and conflicting. That left a real exposure window: the repo is public, the canary was
> now armed, and any connection failure would have posted the token into an issue. Nothing
> fired (the next scheduled run was 2026-09-02 and no manual dispatch happened), so it closed
> clean — but only by luck of the calendar. **A security fix that gates another action has to
> be merged when that action happens, not filed next to it**; an open PR is not a guardrail.
> The rebase over PR-031.1 also had to keep `timeout=60`, not the 45 s this branch was written
> against — lowering it would have quietly reverted the change PR-031.1 exists for.
>
> **⚠️ FOLLOW-UP FIX 2026-09-09 (branch `fix/canary-coverage-addopts`, non-roadmap) — the
> canary had never once run its tests.** The first issue it ever filed (GH #43, the run on
> `d791c83`) did not report a site change: it reported `pytest: error: unrecognized
> arguments: --cov=src/loteria --cov-report=term-missing --cov-fail-under=56 --no-cov`. The
> job installs `pytest requests beautifulsoup4` and no pytest-cov, so **every one of those
> flags, `--no-cov` included, is unknown to it** — `--no-cov` is a pytest-cov option, and
> disabling a plugin you never installed is not a thing pytest can parse. It exited at
> argument parsing, before collection, in 9 seconds. That has been true since PR-031 first
> shipped the workflow (the `--cov` addopts predate it, from PR-029); it stayed invisible
> because the *previous* bug swallowed the alert — three weeks of red runs filed no issue,
> and the token-leak fix above is what finally let the real error speak.
>
> Fixed by replacing `--no-cov` with `-o addopts="-ra --strict-markers"`, which **overwrites**
> the pyproject line instead of trying to opt out of one of its flags. Chosen over adding
> pytest-cov to the install step because it also insulates the canary from whatever the repo
> bolts onto `addopts` next. Verified by running the exact command with the plugin blocked
> (`-p no:cov`): 8 passed, 6 skipped, exit 0.
>
> **The lesson is about layered alerting, not about pytest.** Two independent defects sat on
> the same path — a broken alert condition in front of a broken command — and the outer one
> made the inner one unobservable for a month. A monitor is not verified until you have seen
> it produce a *green* run, not merely a red one; "no issue filed" was indistinguishable from
> "nothing wrong". Neither bug could reach the pipeline (the canary is read-only, and the
> Thursday runs kept working), but the lead time it exists to buy was zero the whole time.

## PR-031.1 — Restore the scraper (unplanned; outage 2026-08-20 → 2026-08-27)

Not a roadmap item — an incident fix, filed like PR-026.1 was. Runbook:
`docs/runbooks/PR-031.1-scraper-restore.md`.

### ✅ RESOLVED 2026-08-27 — applied, merged, and the missing sorteos recovered

[PR #42](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/42)
is applied to AWS and merged. The outage ran 2026-08-20 → 2026-08-27 (two failed weekly
runs). Verified live after the apply:

| Check | Result |
|---|---|
| `extractor_lambda` `CodeSha256` | `dTb0IUUM9hoRGFr66sfOGwKp8onAb/w0IXuor+KadnA=`, matches the built zip |
| Lambda env | `SCRAPE_GEO_CODE=GT`, `SCRAPE_RENDER=true`, `SCRAPE_SUPER=true`, `SCRAPE_TIMEOUT=60` — none existed before |
| Layer | `loteria-deps-prod:3` |
| `RunExtractorLambda` | the 7-error `Retry` block is live in the deployed ASL |
| `raw/sorteo_3133.txt` | 1061 lines, **896 prize lines** (historical 3132: 1060 / 895) |
| `raw/sorteo_414.txt` | 1769 lines, **1608 prize lines** (Extraordinario, larger by nature) |

Both raw files were checked for the silent failure this PR fixes — they carry real prizes,
not the legal boilerplate the old positional selector would have written.

**The data was stale, never corrupt.** Both failed runs died at step 1, so Glue, the
crawlers and the gold CTAS never executed and no partial writes existed to clean up.

#### The apply did not match the prediction — and the prediction was the wrong shape

The runbook promised `0 add, 2 change, 0 destroy`. The real plan, taken against the live
account after `make build`, was **`1 add, 5 change, 1 destroy`**; the apply reported
`1 added, 4 changed, 1 destroyed` (one planned update resolved to a no-op at apply time).
PR-031.1's own share *is* exactly 2 — `extractor_lambda` and `pipeline_state_machine`. The
rest is the artifact churn this repo produces on every build:

| Extra change | Why |
|---|---|
| `aws_lambda_layer_version` (add + destroy) | pip rebuilds the layer, the hash moves, `create_before_destroy` makes a new version and retires the old one |
| `aws_s3_object.lambda_layer` / `.lambda_package` | the rebuilt zips |
| `aws_lambda_function.gold_purge` | the `data.archive_file` phantom from the deferred module data-source read |

**Lesson, and it is the same one as PR-019: predict plans against the live account, not
against the PR in isolation.** A prediction that counts only the PR's own resources will be
wrong every time `make build` runs, and an owner who trusts it has no way to tell expected
churn from a real surprise.

#### `SCRAPE_DO_TOKEN` lives in two unrelated places — do not conflate them

This cost time during the apply. There are two tokens with the same purpose and no
relationship:

- **AWS Secrets Manager `lottery_secret_prod_2`** already held `scrape_do_token` and always
  had; the extractor reads it at import time. **Nothing was ever owed here.**
- **The GitHub Actions repository secret `SCRAPE_DO_TOKEN`** is what PR-031 left open and
  what the `scraper-canary` workflow reads. It was set on 2026-08-27.

The name has to match `secrets.SCRAPE_DO_TOKEN` in `.github/workflows/scraper-canary.yml`
**exactly** — GitHub resolves an undefined secret to the empty string, so a near-miss name
reproduces the original bug (a canary that fails at the token guard) with no hint that the
secret exists at all. `gh secret list` / `gh secret set` return `403` with the owner's PAT;
this is a web-UI operation.

### Owner actions — done 2026-08-27, except the standing one

1. ~~**Apply PR #42.**~~ Done. `make build` first (mandatory — `filemd5`/`filebase64sha256`
   read the zips at plan time, so a stale artifact fails the *plan*), then
   `terraform plan -out=tfplan && terraform apply tfplan`. See the plan-shape note above.
   ⚠️ The warning that made this step worth writing still stands for every future PR:
   **merging is not applying, and the zip re-upload is the step that gets skipped** — the
   PR-019 trap, where the extractor ran three PRs behind for weeks.
2. ~~**Recover the two missing sorteos.**~~ Done — both landed and were checked for prize
   content. **`lottery_number` in the invoke payload is the site's internal `id`, not the
   sorteo number**, because `extract_lottery_data` matches on `href*="id={lottery_number}"`.
   Passing `3133` finds nothing and raises "No se pudo encontrar el enlace al sorteo". The
   ids are only discoverable from the listing page:

   | Sorteo | site `id` |
   |---|---|
   | Ordinario 3133 (22/08/2026) | `291` |
   | Extraordinario 414 (15/08/2026) | `288` |
   | Ordinario 3132 | `290` |

   ```bash
   aws lambda invoke --function-name lottery-extractor-prod \
     --cli-binary-format raw-in-base64-out --payload '{"lottery_number": 291}' /dev/stdout
   ```
   Worth fixing properly one day: the payload field is named `lottery_number` but holds a
   site id, which is exactly the kind of naming that makes a recovery take three attempts
   under pressure.
3. ~~**Set the `SCRAPE_DO_TOKEN` repository secret.**~~ Done — open since PR-031, during
   which the canary failed every week from 2026-08-09 (runs 12/19/26-ago, each ~13 s, dying
   at the token guard without ever reaching the site). It held the test that would have
   caught the redesign a day early. See the two-tokens warning above.
4. **Watch the credit burn** for a month — *still open.* See the cost note below; the budget
   is no longer negligible. Recovering this outage alone cost ~150 credits (2 invocations at
   50 + one listing fetch during diagnosis).

### One run does not equal one sorteo

The transformer scans **all** of `raw/` and skips whatever is already in Silver
(`transformer.py:92-117`), so a single Step Functions execution picks up every recovered
sorteo at once — 3133 and 414 were processed in the same run. The extractor step ahead of it
is a safe no-op when the latest sorteo already exists: `check_if_sorteo_exists` makes
`extract_lottery_data` return `None`, the handler still returns `{"status": "ok"}`, and the
state machine moves on. It does still spend 50 credits re-fetching to find that out.

### The proxy profile — all six subsets fail, keep all three parameters

| Attempt | Result |
|---|---|
| `geoCode` plain: AR, BR, CL, CR, US, MX | `ROTATION_FAILED` |
| `super=true` + GT / MX / CO / SV | `ROTATION_FAILED` |
| `render=true` alone | `ROTATION_FAILED` |
| `render` + `geoCode=MX` | `ROTATION_FAILED` |
| `render` + `geoCode=GT`, no `super` | `ROTATION_FAILED` |
| `render` + `super`, no `geoCode` | `ROTATION_FAILED` |
| **`render` + `super` + `geoCode=GT`** | **HTTP 200 in ~5-6 s** |

scrape.do's country pools: datacenter covers a limited set (the published list omits `MX`, which nonetheless works — the list is incomplete); residential (`super=true`) covers 22 LATAM countries including `GT`. Guatemala is **residential-only**, which is why `super` and `geoCode` cannot be separated here. Verified by fetching `ipinfo.io/json` through the proxy: `geoCode=GT&super=true` really does exit via `AS52362`, a Guatemalan ISP.

> **Two independent failures, and the roadmap should record both because each one has a
> lesson.**
>
> - **The proxy profile died.** loteria.org.gt tightened Cloudflare; every request came back
>   `502 ROTATION_FAILED / "cannot connect target url"` after ~57 s. That error reads like an
>   unreachable host but is scrape.do's plain HTTP client failing a browser check — the tell
>   is that a direct `curl` gets a **fast 403 block page** while the proxy gets **no response
>   at all**. The fix is `render=true` + `super=true` + `geoCode=GT` **together**; all six
>   proper subsets were tested live and every one still failed. So geo-targeting does matter
>   (GT is residential-only), just never on its own.
> - **The site moved the prize list, and the old locator failed SILENTLY.** The extractor read
>   `div.card-body div.row` at index `[2]`; the redesigned page still has exactly three rows
>   and index 2 now holds legal boilerplate. `len(rows) >= 3` passed, the run would have gone
>   green, and `raw/` would have gained a prize-less file. **PR-031's canary predicted this
>   exact failure and added the companion test for it** (see the note above) — the canary was
>   right, but it had been red since 2026-08-09 on the unset `SCRAPE_DO_TOKEN` secret, so
>   nobody read it. *A canary nobody can hear is not a canary.*
>
> **The alarm stayed green through all of it.** `record_scraper_status()` needs a response
> object, so a `ReadTimeout` emitted no datapoint and `ScrapeDo_Failed` sat in OK for two
> weeks. `ScraperHttpStatus` had never recorded any dimension value but `200`. New
> `record_scraper_no_response()` emits `StatusCode=NoResponse` onto the series the alarm
> already watches — no alarm or dashboard change needed.
>
> **The 25 s timeout was hiding the evidence:** it sat *below* scrape.do's own ~57 s give-up,
> so prod only ever saw a local `ReadTimeout` and never the real 502. Raised to 60 s.
> Generalizable: **a client timeout shorter than the upstream's own timeout converts a
> diagnosable error into an anonymous one.**
>
> **Cost changed by 25x** — 25 credits per successful request instead of 1, on a 1000/month
> plan, ~215/month at the current cadence (~26% of quota). Retries are therefore explicitly
> scoped to transient errors rather than `States.ALL`. Failed requests are not charged, which
> means **a full quota counter is not evidence the pipeline ran** — during the outage it read
> a pristine 1000/1000.
>
> **Deferred (filed, not built):** the detail page ships a 52 KB inline
> `premiosBusqueda = {"00068":{"monto":800,"vendidoPor":""}, …}` object — number → amount +
> vendor, already structured. Parsing that instead of the DOM would make the extractor immune
> to this whole class of redesign. Worth a PR of its own.

## PR-031.2 — Drop `render=true` (unplanned; outage 2026-09-24)

Not a roadmap item — an incident fix, like PR-031.1 and PR-026.1 before it. Runbook:
`docs/runbooks/PR-031.2-drop-headless-render.md`.

**The August fix became the September outage.** PR-031.1 concluded that
`render=true&super=true&geoCode=GT` was the only combination that passed Cloudflare, and
tested every proper subset to prove it. Five weeks later the 2026-09-24 run failed with a
byte-identical `502 / ErrorCode 90 / ROTATION_FAILED` — and this time `render` was the
cause. Eight consecutive failures on the PR-031.1 profile (2 in production, 6 by hand, all
at 57.5 s), then `geoCode=GT&super=true` with render dropped: **HTTP 200 in 9.7 s, first
attempt**. Verified against the live Extraordinario 415 page — 1608 prize lines, header and
all six locators intact.

The lesson is not "render is wrong". It is that **the proxy profile is a live negotiation,
not a constant**, and a runbook that says "every subset was tested and failed" is a
statement about one afternoon. What held across both incidents is `geoCode=GT` +
`super=true`; treat those as the floor and `render` as the dial.

| | PR-031.1 profile | PR-031.2 profile |
|---|---|---|
| Credits per request | 25 | **10** |
| Per pipeline run (2 calls) | 50 | **20** |
| Per month (runs + weekly canary) | ~430 / 1000 | **~175 / 1000** |

### What this found on the way

- **The canary duplicated the proxy profile by hand**, guarded only by a comment asking the
  next reader to keep two files in sync. It cannot import `scraping.py` (module-scope
  `get_secrets()`, and the canary runs in Actions without AWS), so the duplication is
  structural — the missing piece was a check. `test_proxy_profile_matches_the_extractor`
  now reads the defaults out of the source and fails on drift, mirroring what
  `test_selectors_match_the_extractor` already did for the six locators. Without it this PR
  would have left the canary testing a request production no longer makes.
- **`RunExtractorLambda`'s `Retry` never engaged.** PR-031.1 added one, but its
  `ErrorEquals` covers only transport faults (`ReadTimeout`, `ConnectionError`, four
  `Lambda.*`). A proxy 502 arrives as the `ValueError` from `fetch_via_proxy`, so the run
  got a single attempt. Not fixed here — it would not have saved an eight-failure outage —
  but filed.
- **The `loteria-sfn-execution-failed-prod` alarm description still says "the machine has no
  Retry/Catch"**, stale since PR-031.1 and the first thing the alert email shows.
- **Failed scrape.do requests are not charged**, so variant-probing a broken profile is
  free until it works. That is the diagnosis technique to reach for next time, ahead of any
  reasoning from the documentation.

## PR-031.3 — The gold swap sent Glue a field Glue does not accept (unplanned; 2026-09-24)

> **This section was lost once and restored.** #65 and #66 both inserted a tracker row and a
> section at the same anchor, so they conflicted in `roadmap.md` — additively, the resolution
> being "keep both". Resolving it with *accept incoming changes* took one side whole and
> dropped the other: the code, tests and runbook of #66 merged fine, and only its roadmap
> entries vanished. Restored in #67. **A conflict where both sides are new content has no
> "incoming" answer** — accept-one-side is for when the two sides say the same thing
> differently.


Not a roadmap item — found inside PR-031.2's recovery run, and unrelated to it. Runbook:
`docs/runbooks/PR-031.3-glue-tableinput-allowlist.md`.

The recovery run passed extraction, transform, both crawlers, the Silver DQ gate and the
gold CTAS, then failed on the last state:

```
ParamValidationError: Unknown parameter in TableInput: "IsMaterializedView"
```

`_table_input` built its payload by **subtraction** — take the GetTable response, remove the
keys known to be read-only, send the rest — and its own comment argued for it: *"a field
added to a future Glue API version keeps flowing through instead of being dropped."* That is
the bug stated as the feature. Between 2026-09-17 and 2026-09-24 Glue's response grew
`IsMaterializedView`, nothing knew to remove it, and `update_table` rejected the call. With a
denylist, **every field AWS adds is an outage scheduled on AWS's release calendar.**
`_partition_input` had the same shape on the path that runs immediately after.

Both are allowlists now, held to botocore's own `TableInput` / `PartitionInput` shapes by a
test that reads the bundled service model — no credentials, no network. A *subset* check, not
an equality: a field AWS adds that we never send cannot break anything and should not turn CI
red.

**Nothing was corrupt.** `promote` is the last state and it failed on its first call, before
`_move_partitions`: all 7 published `gold_*` tables stayed on the 2026-09-17 generation,
consistent and one generation stale, with 3 disposable `__stg_` entries left behind for
inspection — which is exactly what the swap's ordering was written to guarantee.

### The evening's pattern, twice

PR-031.2 and PR-031.3 are the same mistake in different systems: a **response** from someone
else — Cloudflare's tolerance for headless rendering, Glue's table schema — treated as fixed
because it had been tested once. Where this repo reads someone else's payload, name what it
wants rather than subtract what it knows about today.

## PR-032 — Great Expectations suite for Silver
**Prompt:**
```
1. Initialize GX under qa/great_expectations/.
2. Datasource: pyarrow/parquet pointing at s3://<partitioned>/silver/sorteos/ and silver/premios/.
3. Expectation suite "silver_sorteos":
   - expect_column_values_to_not_be_null: numero_sorteo, fecha_sorteo, primer_premio
   - expect_column_values_to_be_between: monto >= 0 (n/a on sorteos — use on premios instead)
   - expect_column_values_to_be_unique: numero_sorteo
   - expect_column_values_to_match_strftime_format: fecha_sorteo as date
4. Expectation suite "silver_premios":
   - expect_column_values_to_not_be_null: numero_sorteo, numero_premiado, monto
   - expect_column_values_to_be_in_set: departamento in ['GUATEMALA', 'SACATEPÉQUEZ', ... full 22 deptos + None]
   - expect_column_values_to_be_between: monto >= 0
5. Add scripts/run_dq.py that runs both suites and exits non-zero on failure. Wire as `make dq`.
```

> **Notes from executing it (2026-08-15):** 20 expectations across two suites, 58 new tests,
> and a green run against the **real** Silver layer (111 sorteos / 116,757 premios).
>
> - **🚨 BLOCKER FOR PR-033, FOUND HERE: `great-expectations` 1.x requires Python ≥ 3.10, and
>   Glue Python Shell supports only 3.6 and 3.9** (PR-020's spike). PR-033's prompt — "a
>   Python Shell job that pip-installs great-expectations" — **cannot work as written**. On
>   3.9 pip silently resolves back to the GX 0.18 line, whose API is unrelated to 1.x, so it
>   would install cleanly and then fail at import. PR-033 has to pick a 3.10+ runtime
>   (Glue ETL 4.0 is 3.10, Glue 5.0 is 3.11) or move the job off Glue. Recorded in
>   `pyproject.toml` and `requirements/dq.txt` so it cannot be rediscovered the hard way.
> - **The expectations were derived from prod, then written — not the other way round.** The
>   whole Silver layer was profiled first, and every expectation was run against all 116,757
>   rows before being committed. A suite that fails on day one becomes a gate people route
>   around, which is the canary-that-always-skips failure from PR-031 wearing a new hat.
> - **The 22 departamentos carry the source's typo: the site writes `ALTA VERAPÁZ` and
>   `BAJA VERAPÁZ`**, with an accent that does not belong on "Verapaz". The value set has to
>   describe what loteria.org.gt emits, not correct Spanish — a well-meaning fix would break
>   the expectation against every real batch. There is a test whose only job is to fail if
>   someone "corrects" it. Profiling also confirmed exactly 22 distinct values and no garbage
>   from bad `vendido_por` splits.
> - **The prompt's `expect_column_values_to_match_strftime_format` is not used.** The
>   transformer already parses with `pd.to_datetime(format="%d/%m/%Y")`, so Silver holds a
>   real `datetime64` — there is no string left to match, and the expectation would compare
>   against `"2024-06-01 00:00:00"` and fail. A range expectation plus not-null covers the
>   intent, because `errors="coerce"` turns an unparseable date into `NaT`.
> - **The prompt's `None` in the departamento value set is unnecessary.** ~91% of premios rows
>   have null geography (no `VENDIDO POR` line), and GX column-map expectations skip nulls by
>   default. A test pins that behaviour, since the suite would be wrong in opposite directions
>   depending on which is true.
> - **A GX S3 datasource was rejected, despite the prompt asking for one.** Silver is one
>   Parquet file per draw, so each GX *batch* would be a single file — and `silver/sorteos`
>   files hold exactly **one row each**. `expect_column_values_to_be_unique` on
>   `numero_sorteo` — the expectation that guards the transformer's idempotency check, and the
>   most valuable one in the project — would then be trivially true in every batch and prove
>   nothing forever. Uniqueness is a property of the dataset, so the dataset is what gets
>   validated: boto3 + BytesIO into one DataFrame (also avoids `s3fs`, which drags in
>   `aiobotocore` and pins `botocore` hard).
> - **⚠️ `ExpectationSuite.add_expectation()` requires an ambient GX data context** — it
>   reaches for the global project manager to check whether the suite was already persisted,
>   and raises `DataContextRequiredError` in a fresh process. The first draft used it and
>   worked only because a context happened to exist. The suites now pass expectations to the
>   `ExpectationSuite(...)` constructor, which is context-free, so the builders are pure and
>   unit-testable. A test asserts this stays true.
> - **The committed suite JSON is normalised, because GX mints a fresh UUID for the suite and
>   for every expectation on every write.** Left alone, `--sync-suites` after a one-line
>   change rewrites all ~110 lines, which destroys the only reason to commit the file. The ids
>   are stripped after writing (GX re-mints them on read and does not rewrite the file), and a
>   test asserts the sync is idempotent. A second test asserts the committed JSON still matches
>   the Python builders, so it cannot go stale.
> - **GX is loud by default and had to be quieted for PR-033**: the tqdm "Calculating Metrics"
>   bar redraws with carriage returns, and CloudWatch retains every redraw, so one validation
>   lands as a single enormous unreadable line. It is a data-context setting
>   (`ProgressBarsConfig(globally=False)`), not an env var. Separately,
>   `logging.getLogger("great_expectations").setLevel(WARNING)` is **not enough** — GX sets
>   explicit levels on submodule loggers and an explicit child level beats an inherited one,
>   so every registered `great_expectations*` logger has to be set directly, after import.
> - **The strongest test is `TestAgainstRealTransformerOutput`.** It runs the actual
>   transformer over the anonymized fixtures under moto and validates whatever it writes. The
>   hand-built frames elsewhere encode what we *believe* Silver looks like; only this one uses
>   what it *is*, so it is what fails when the suites and the pipeline drift apart.
> - **`requirements/dq.txt` was verified, not just written**: a clean venv with the pinned set
>   (GX 1.20.0 / pandas 2.2.3 / pyarrow 20.0.0 — the pandas Glue actually runs) validates the
>   real prod data green. Worth doing because local dev is on pandas 3.0.5, where
>   `tipo_sorteo` infers as `str` while 2.2.3 gives `object` — the dtype-inference gap PR-030
>   flagged. Both pass, since the expectations used are dtype-agnostic.
> - Coverage ratchet 42 → **56** (`src/loteria/dq` at 100%).
> - **Follow-up, deliberately not done here:** referential integrity — every
>   `premios.numero_sorteo` existing in `sorteos` — is the one high-value check missing. It
>   needs a value set computed at run time, which cannot live in a committed static suite, so
>   it belongs with PR-033's runtime wiring or PR-035.

## PR-033 — DQ gate in Step Function
**Prompt:**
```
After the silver crawlers succeed and before the Gold CTAS map state, add:
  RunSilverDQ state that triggers an aws_glue_job (new) "loteria-silver-dq" — a Python Shell job that pip-installs great-expectations and runs the suites from PR-032.
If DQ fails, transition to a Fail state that publishes to the SNS alerts topic with the failure details. Gold is NOT built when DQ fails.
```

> **Notes from executing it (2026-09-14):** the gate is wired, 28 new tests, coverage
> ratchet 56 → **67**. Runbook: `docs/runbooks/PR-033-dq-gate.md`.
>
> - **🚨 The prompt's job type is wrong and PR-032 had already proved it.** "A Python Shell
>   job that pip-installs great-expectations" cannot work: GX 1.x needs Python >= 3.10 and
>   Python Shell offers only 3.6/3.9 (PR-020). The job is `glueetl` on **Glue 5.0**
>   (Python 3.11). It never creates a `SparkContext` — we are buying an interpreter version
>   and paying for a Spark cluster to get it, which at `2 × G.1X` once a week is a few cents
>   and still beats the alternatives (rewrite 20 expectations against GX 0.18, or run the
>   gate on Lambda/Fargate and maintain a second runtime).
> - **PR-032 left a half-finished entry point in `dist/`, and it would not have run.**
>   `dist/loteria_silver_dq.py` (2026-08-15, gitignored, referenced by nothing) imported
>   `format_report` and `summarize_failures` from `loteria.dq.runner`. `format_report` lives
>   in `scripts/run_dq.py`; `summarize_failures` did not exist at all. It would have raised
>   `ImportError` on the first job run. Recovered as `src/loteria/dq/glue_entrypoint.py`, and
>   both functions now live in the library — which is the right home anyway, because the CLI
>   and the job must render the same verdict or the SNS alert stops matching the log it tells
>   you to open. Side effect worth noting: moving them out of `scripts/` (not measured) into
>   `src/` (measured) is most of the coverage jump, taking `dq/runner.py` 58% → 100%.
> - **`awsglue.utils.getResolvedOptions` was dropped, not merely avoided.** It raises for any
>   name in its list that was not supplied, so the optional arguments needed hand-rolled
>   parsing regardless — and two parsers that disagree is worse than one. Parsing everything
>   ourselves also keeps the module importable without `awsglue`, which only exists inside
>   Glue, and is the only reason `tests/unit/test_glue_entrypoint.py` can exist at all.
> - **A separate READ-ONLY IAM role, not `glue_job_role`.** Reusing the transform role was one
>   line, but that role carries `s3:PutObject`/`s3:DeleteObject` on both data buckets. A
>   validator that can modify what it validates is not a gate: the whole value of this PR is
>   an independent assertion that Silver is fine, so the asserting thing must not be able to
>   change Silver.
> - **⚠️ MODULE CYCLE, and the workaround has a maintenance cost.** The Fail path publishes to
>   the SNS alerts topic, which `module.observability` owns — but observability already
>   consumes `module.orchestration` (the dashboard and alarms name the state machine, the
>   gold-purge Lambda and the weekly rule). Passing the output back is a cycle Terraform
>   rejects. The ARN is therefore **constructed from the name** in `terraform/main.tf`, which
>   is already this stack's pattern (`modules/iam` builds the state-machine, gold-purge and
>   log-group ARNs the same way). **A plan will NOT catch a rename**: both sides stay valid
>   strings and the failure is an `AccessDenied` at the first DQ failure — i.e. exactly when
>   nobody wants to debug it. Lifting the topic into its own module is the real fix and is a
>   state move for one string; deferred.
> - **No `Retry` on `RunSilverDQ`, and that is a decision.** Every other Task in the machine
>   retries, so the absence needs stating: a failed expectation is deterministic — the same
>   immutable Silver validated twice gives the same verdict — so a retry would burn a second
>   Glue run to reach the identical conclusion and delay the alert by a full job duration.
> - **The alert names the suite, the expectation and the column**, because PR-025's
>   `sfn_execution_failed` alarm already covers "an execution failed". This state exists to
>   make the failure *actionable*, not visible, and there is a test whose only job is to fail
>   if that message ever degrades to "DQ failed".
> - **Why the gate sits AFTER the crawlers** even though the DQ job reads Parquet directly
>   from S3 with boto3 and does not need the catalog: running it after means a green verdict
>   describes the exact state Gold is about to read, and it inherits PR-026.1's guarantee
>   that the crawl finished — so "DQ passed but Gold missed the newest sorteo" cannot happen.
> - **The gate protects the OLD data, not just the new.** `purge_and_load` drops each gold
>   table and empties its S3 prefix before the CTAS runs, so admitting bad Silver would not
>   merely write wrong Gold — it would destroy the last known-good Gold on the way. This is
>   audit fault B (PR-042) seen from the other side, and it is why the gate is worth more
>   here than the usual "don't publish bad numbers" argument.
> - **Not done, deliberately:** referential integrity (every `premios.numero_sorteo` exists in
>   `sorteos`), which PR-032 flagged for this PR. It needs a value set computed at run time
>   from a second dataset — a change to the runner's validation model, not to this PR's
>   plumbing. Carried to PR-035.
> - **A kill switch, `enable_silver_dq` (default true), ported from the abandoned first
>   attempt.** With it false, `module.etl_glue` creates neither the job nor its log group and
>   the state machine renders **byte-identically** to its pre-PR-033 form — so the stack is
>   applyable before the artifacts are built, and the rollback is a variable flip rather than
>   a revert. ⚠️ The three states are gated as a **JSON string** that is then `jsondecode`d,
>   not as `cond ? {...} : {}`: Terraform needs both branches of a conditional to unify to one
>   type, and an ASL state map is heterogeneous by construction (a `Task` has
>   `Resource`/`Parameters`/`Catch`, a `Fail` has `Error`/`Cause`, sharing no attributes), so
>   the direct form fails with *"the 'true' value includes object attribute
>   \"SilverDQFailed\", which is absent in the 'false' value"*. A real type mismatch, not a
>   Terraform quirk. One root variable feeds both modules on purpose — the gate and the job it
>   starts have to appear together.
> - **⚠️ HISTORY: this PR was attempted once before, and it was NOT rejected.** PR #38
>   (2026-08-15) implemented essentially this same design and was **closed unmerged** on
>   2026-08-19 with no comment, no review and no failing check. The forensics: #38's base was
>   still `feat/PR-032-gx-silver-suite`, and its state was `CONFLICTING`/`DIRTY`. The PR body
>   had assumed *"GitHub retargets to master automatically when #37 merges"* — **it did not**,
>   so when #37 merged and its branch was deleted, #38 was left pointing at a base that no
>   longer existed and became unmergeable. The 84-second sequence at 02:05–02:07 tells the
>   rest: #38 closed, #39 (PR-034) merged **into the PR-033 branch** to consolidate the work,
>   and #40 auto-closed one second later when its own base was deleted by that merge. The
>   scraper outage began the next day (2026-08-20) and buried it. **Lesson: do not stack PRs
>   in this repo.** Each roadmap PR branches from `master` and merges to `master`.
> - **Work still stranded on `origin/feat/PR-033-dq-gate`** (kept, not deleted): PR-034's
>   complete `.github/workflows/ci.yml` (241 lines) plus `terraform/.checkov.baseline`, and on
>   `origin/feat/PR-035-coverage-85` a coverage arc reaching **98.45%** (149 → 257 tests, the
>   four 0% modules brought to ~98%). Both to be rescued as independent PRs off `master`. Note
>   this PR's ratchet of 67 is superseded the moment PR-035 lands.
> - **Verified without running the pipeline** (no scrape.do credits spent): 178 tests green,
>   `terraform validate` clean, the state graph checked statically (every `Next` target names
>   a real state), and the built artifacts executed standalone with only
>   `loteria_dq_lib.zip` on `sys.path` — reaching the real S3 call before failing on
>   deliberately fake credentials, which proves the `--extra-py-files` layout resolves.
>   The ASL itself still needs `aws stepfunctions validate-state-machine-definition` against
>   a real plan (step 2 of the runbook) — that needs AWS and is the owner's step.

## PR-033.1 — What the first real runs exposed (unplanned)

**Filed 2026-09-20, after PR-033 was applied and verified in prod.** Same class as PR-026.1
and PR-031.1: defects found by running the thing, not deferred scope. Neither was visible
from the code, a plan, or a green test suite — both needed a real Glue run to surface.

> **First, the good news, because it is what makes the rest worth fixing.** The gate was
> exercised in **both** directions. `jr_6873896084f7a785…` validated the real Silver layer —
> 20 expectations over 115 sorteos and 121,050 premios — and returned `DQ RESULT: PASS`.
> `jr_910c242d010ea13c…`, pointed at a prefix that does not exist, returned `FAILED` with
> *"No Silver data to validate … this is a wiring problem, not a data-quality one"*. A gate
> that has only ever passed is indistinguishable from no gate; this one has been seen to
> close, and to say why in the string the SNS alert carries.

### Defect A — a 22-minute startup against a 30-minute timeout

**Measured.** `StartedOn` 01:41:10 UTC, the script's first log line at 02:02:30,
both suites validated by 02:02:45, `CompletedOn` 02:02:57. So **21m20s of provisioning plus
`pip install great-expectations==1.20.0`, then 15 seconds of actual work.** `ExecutionTime`
reports 86s, because it is billed time and excludes the startup — which is also why the
console shows `Duration 0s` for most of the wait, and why that is not a hang.

> **Corrected 2026-09-20 (PR-033.2).** This section first said the 22 minutes happen on
> *every* run. Four runs say otherwise, and only the first two were slow:
>
> | Run | Wall clock | `ExecutionTime` |
> |---|---|---|
> | `jr_6873…` 09-16 01:41 UTC | **21m47s** | 86s |
> | `jr_910c…` 09-16 02:12 UTC | **20m08s** | 82s |
> | `jr_3c3d…` 09-17 18:04 UTC | 1m56s | 95s |
> | `jr_68c2…` 09-20 20:10 UTC | 1m44s | 96s (console: start-up **8 seconds**) |
> | `jr_2101…` 09-20 20:55 UTC | 2m09s | 115s |
>
> The billed work is constant at ~90s; only the startup collapsed. The obvious explanation
> is that Glue caches the resolved `--additional-python-modules` environment per job after
> the first run, but **that is a hypothesis, not a measurement** — AWS does not document it
> here, and four runs on three days cannot separate it from a slow PyPI afternoon on the
> 16th. Treat the 22 minutes as the **worst case this job has actually shown**, which is
> what a runaway guard must be sized against, and not as the expected duration.

**Why it is a defect and not just slow.** At `timeout = 30` a 22-minute startup left ~8
minutes of margin. A slow PyPI day trips the timeout, the state machine's `Catch` turns that
into `NotifyDQFailure`, and the result is a **false** "Silver failed quality" email *and*
Gold not built. An infrastructure hiccup wearing a data-quality alert's clothes is how a
gate loses its credibility — the PR-031 canary lesson, third appearance. That the fast path
is now the common one narrows the window; it does not close it, and a cache that AWS never
promised is not something to size a timeout against.

It is also a weekly runtime dependency on PyPI resolving the same way it did last week,
which is the failure #45 already had to fix once as version drift.

**Done in this PR:** `dq_timeout_minutes` 30 → 60, with a validation rejecting anything
below 30. Costs nothing — billed time excludes startup — and it is a stopgap, not a fix.

**The fix, deliberately not done here:**
```
Stop installing at runtime. Two options, in order:

1. Vendor GX into the --extra-py-files zip that scripts/build_dq_package.sh already builds.
   Glue 5.0 already ships pandas and pyarrow (the heavy, compiled ones), and requirements/dq.txt
   already pins the exact set that was verified against prod. This is incremental: it extends
   a script that exists, and it removes the PyPI dependency from the weekly path entirely.
   Watch for: GX's own transitive deps that are NOT pure Python, and the zip size limit.

2. Move the gate off Glue onto a Lambda container image. PR-033's own note says it plainly —
   "we are paying for a Spark cluster to get an interpreter version". That reasoning counted
   dollars (2 cents a run) and was right; it never counted WALL CLOCK against the timeout,
   which is the cost that actually showed up. A container image with GX baked in starts in
   seconds, runs Python 3.12, and this workload is 121k rows of pandas that never touches
   Spark. Bigger change: new runtime, new IAM, new build path.
```

### Defect B — the per-job log group was empty

**Measured.** Zero streams in `/aws-glue/jobs/loteria-silver-dq-prod` after a successful
run. Every line — the JSON logs and the `DQ RESULT` verdict — landed in the account-wide
`/aws-glue/jobs/output`, with `/aws-glue/jobs/error` alongside.

**Why.** `--continuous-log-logGroup` ships **Spark's log4j output**, and
`loteria.dq.glue_entrypoint` deliberately never creates a `SparkContext`. No Spark, no
log4j, nothing to carry. `JobRun.LogGroupName` reporting the base `/aws-glue/jobs` rather
than the configured group is the tell. PR-033's comment asserting that continuous logging
"carries the application logs, which is where `format_report`'s verdict lands" was simply
wrong, and nothing could have caught it short of a real run.

**What it cost.** The runbook sent a woken-up reader to an empty group. And the log group
resource, its 30-day retention, and the `CKV_AWS_158` checkov exception **accepted
deliberately for it** were all paying for something that received nothing.

**Done in this PR:** the job writes to the group itself —
`loteria.common.cloudwatch_logging`, wired through a new `--DQ_LOG_GROUP` job argument so
Terraform stays the single source of the group's name. Two properties are held by tests
rather than by good intentions:

- **It never raises.** A CloudWatch throttle or outage must not fail a data-quality run; the
  handler disables itself, says so once on stderr, and stdout logging continues.
- **It never creates the log group.** Terraform owns the group *and its retention*; a group
  created by application code defaults to "never expire" and becomes a silent permanent
  bill — precisely the drift PR-023 exists to prevent.

The continuous-logging arguments are kept: they cost nothing and would start working the day
this job ever touches Spark. They are just not what makes the group non-empty.

The verdict goes to the group through a non-propagating logger carrying only the CloudWatch
handler, so it is not also emitted on stdout a second time, JSON-escaped. stdout keeps the
JSON envelope for machines; the group gets plain readable text for humans, because "the
whole output of this job is a verdict someone reads after an alert" is what the group is for.

---

## PR-033.2 — The fix for defect B did not work in prod (unplanned)

**Filed 2026-09-20, from the first run of PR-033.1's own fix.** `jr_68c2…` succeeded, the
gate passed, and the per-job log group came up with **one stream and zero events** — the
same symptom PR-033.1 existed to fix, arrived at by a different route. `storedBytes: 0` was
not reporting lag; `get-log-events` returned nothing.

**The job said why, eight times, in `/aws-glue/jobs/output`:**

```
[cloudwatch-logging] disabled for /aws-glue/jobs/loteria-silver-dq-prod/38025ca0-…:
Parameter validation failed: Invalid length for parameter logEvents, value: 0,
valid min length: 1. Logs continue on stdout.
```

**Cause — a logging handler that calls AWS feeds itself.** The handler sits on the **root**
logger, and the boto3 calls it makes to ship a record emit records of their own:
`botocore.credentials` alone produced ~180 of them in a 96-second run. Each came back into
`emit()` *while a send was in flight*, and `flush()` checked for an empty buffer **before**
calling `_ensure_stream()` rather than after:

```python
if self._disabled or not self._buffer:   # one event buffered → carry on
    return
self._ensure_stream()                    # create_log_stream → botocore logs → emit() →
                                         # nested flush() drains the buffer
batch = self._buffer[:MAX_BATCH_EVENTS]  # → []
client.put_log_events(logEvents=batch)   # ParamValidationError → the handler disables itself
```

The handler kept every promise it made — it did not raise, it did not create the group, the
job stayed green and `DQ RESULT: PASS` reached stdout intact. It just never wrote to the
group it exists for. **A fallback that works is indistinguishable from a fix that doesn't**,
which is the whole reason this had to be checked by reading the group rather than by reading
the plan.

**Why the PR-033.1 suite was green against it.** Every test injected a fake client, and a
fake client does not log. The recursion needs a client that talks while it works, which is
the one thing a stub never does. The new tests use one; all four fail against the PR-033.1
handler.

**Done in this PR:**

- A re-entrancy guard (`_sending`): a nested flush is a no-op, so a send always owns the
  batch it sliced. Records arriving mid-send stay at the back of the buffer and ride out
  with the next one, rather than being dropped.
- The empty-batch check moved to immediately before `put_log_events`, kept as belt and
  braces for a future caller that flushes by hand.
- `_disable()` made idempotent — it promised "once" in its own docstring and printed eight
  times.
- `quiet_sdk_loggers()`: the AWS SDK loggers are raised to `WARNING` when the handler is
  attached. The guard alone leaves the feedback loop *bounded* rather than broken, and a
  group whose job is to hold one readable verdict must not be 88% credential chatter.

**Deploy note:** code-only. No Terraform change, so no `apply` — rebuild
`scripts/build_dq_package.sh` and re-upload both artifacts.

### Verified in prod (2026-09-20)

`jr_21010e715de41c13…`, the first run after the re-upload. The per-job log group finally
holds what it was created for:

```
20:57:21 INFO silver-dq         Silver DQ starting
20:57:28 INFO loteria.dq.runner Loaded Silver dataset      (sorteos)
20:57:28 INFO loteria.dq.runner Suite validated            (silver_sorteos)
20:57:34 INFO loteria.dq.runner Loaded Silver dataset      (premios)
20:57:34 INFO loteria.dq.runner Suite validated            (silver_premios)
20:57:34 INFO silver-dq.verdict [PASS] silver_sorteos: 11 expectations, 116 rows from 116 files
                                [PASS] silver_premios: 9 expectations, 121945 rows from 116 files
                                DQ RESULT: PASS
```

Six events, and **exactly** the six the job means to emit. The run before this one put 204
lines on stdout, ~180 of them `botocore.credentials` — so `quiet_sdk_loggers` is doing the
other half of the work, and the verdict is not buried in chatter. It arrives as ONE
multi-line event, which is the whole reason the group gets a plain formatter rather than the
JSON one. No `[cloudwatch-logging] disabled` anywhere.

**A trap for whoever checks this next:** `describe-log-streams` reported `storedBytes: 0`
*and* `firstEventTimestamp == lastEventTimestamp` while `get-log-events` returned all six
events. Those fields lag by minutes. **Read the events, not the metadata** — reading the
metadata is how a working group looks broken, and it is the same field that made the broken
group look merely slow on 2026-09-16.

---

## PR-034 — GitHub Actions CI
**Prompt:**
```
Create .github/workflows/ci.yml on push + PR:
- jobs.lint: ruff check, ruff format --check, terraform fmt -check
- jobs.test: pytest -v --cov, fail under 70% (matches pyproject)
- jobs.tf-validate: terraform init -backend=false, terraform validate
- jobs.tf-security: tfsec, checkov against terraform/
- jobs.python-security: bandit -r src/
- jobs.build-artifacts (on push to master only): builds layer.zip + code.zip + glue_transformer.zip and uploads as workflow artifacts.

Also create .github/workflows/scraper-canary.yml: weekly cron Sundays 18:00 UTC running tests/integration/test_scraper_contract.py with RUN_LIVE_SCRAPER=1 and SCRAPE_DO_TOKEN from secrets. On failure, opens a GitHub issue with the failure log.
```

> **Notes from executing it (originally 2026-08-15; rescued onto `master` 2026-09-14).**
>
> - **⚠️ This work existed for a month without being on `master`.** It was written as GH #39,
>   stacked on PR-033's #38, and #39 was **merged into the PR-033 branch rather than into
>   `master`** — so it shows as "merged" on GitHub while `master` never received a single
>   line of it. When #38 was closed (see PR-033's notes: a broken base, not a rejection), the
>   whole CI went with it. Recovered by cherry-picking `89b4d3e` onto a branch off `master`.
>   **This is the strongest argument in the repo against stacking PRs**: a "merged" badge on
>   #39 is what made it invisible for a month.
> - **`scraper-canary.yml` is deliberately NOT created here**, despite the prompt listing it.
>   PR-031 already shipped it, on a **Wednesday** cron rather than the prompt's Sunday (Sunday
>   lands inside the post-draw Cloudflare waiting-room window that the Thursday pipeline move
>   exists to dodge). Recreating it would clobber that decision.
> - **Every gate was RUN before being wired in; three of six would have been red on arrival**,
>   and each got a different answer rather than `continue-on-error`:
>   - **ruff**: 39 errors + 8 files to reformat, **all** in `notebooks/` and `miscellaneous/`,
>     none in `src/`, `tests/` or `scripts/`. Not a regression — pre-commit only ever passes
>     ruff the *changed* files, so the repo had never been linted in full. Both directories
>     are `extend-exclude`d rather than reformatted: neither ships, and nbstripout already
>     owns notebook hygiene. `ruff check .` now means "the code that runs in AWS".
>   - **checkov**: 71 failures against existing infrastructure, mostly deliberate (SSE-S3 over
>     a KMS CMK, no access logging on a personal project). Baselined in
>     `terraform/.checkov.baseline`, so CI fails only on **new** findings — a ratchet, exactly
>     like `--cov-fail-under`.
>   - **bandit**: 5 findings, all false positives for these runtimes, all resolved **inline**
>     rather than baselined, so the job blocks with no exemption file.
> - **Trivy, not tfsec**, which the prompt names: Aqua has folded tfsec into Trivy (same
>   engine, still maintained). Wiring a new CI to a tool its authors stopped developing is not
>   a defensible starting point. Non-blocking with a SARIF upload, because its finding volume
>   here has never been measured — shipping a blocking gate whose output nobody has read is
>   the mistake the checkov baseline exists to avoid.
> - **The coverage threshold is NOT restated in CI.** `pyproject` carries a ratchet, not the
>   prompt's 70; `pytest` reads `--cov-fail-under` from `addopts`. Duplicating it would
>   guarantee the two drift.
> - **No AWS credentials anywhere in the workflow.** `terraform init -backend=false` means
>   nothing in CI can reach the account. `terraform/bootstrap` is a separate root module and
>   gets its own validate.
> - **Changes made during the rescue** (the branch was written against a repo state that no
>   longer exists):
>   - `build-artifacts` no longer uploads `dist/loteria_silver_dq.py` / `loteria_dq_lib.zip`.
>     Those come from PR-033, which is not on `master` yet, and `if-no-files-found: error`
>     would have failed the job. A comment says to add them back when PR-033 lands.
>   - The `# nosec B108` on `extract_lottery_data` was reapplied by hand: PR-031.1 rewrote
>     that module in August, so the original hunk no longer applied.
>   - **Two entries were stripped from the checkov baseline** — `aws_glue_job.silver_dq` and
>     its log group. The baseline was generated on a branch that already contained PR-033, so
>     it was pre-accepting findings for resources that do not exist yet. A baseline's whole
>     contract is "the findings accepted **today**"; pre-suppressing tomorrow's is how a
>     ratchet quietly stops ratcheting.
> - **Gotcha worth remembering: bandit scans comment TEXT for its suppression token**, so an
>   explanatory comment that quotes `nosec` becomes a suppression and silently disables the
>   check. The comments in `transformer.py` name the check id instead.
> - **A second bandit gotcha, found during the rescue.** The job logs two
>   `WARNING nosec encountered (B108), but no failed test` lines for `transformer.py:245-246`.
>   They are **not** dead suppressions: bandit 1.9.4 attributes an f-string's B108 to a
>   different column than the one it reconciles `nosec` against, so it both skips the finding
>   and warns that it found nothing to skip. Verified by deleting the two markers — B108 fires
>   at `245:31` and `246:31` and the job goes red. Documented in `ci.yml` so nobody "cleans up"
>   the warning into a broken build.
> - **⚠️ The first real CI run (#45) went red, and BOTH failures were genuine** — which is
>   the best possible argument for this PR. Neither was reproducible locally.
>   - **`test`: great-expectations version drift.** `pyproject`'s `dq` and `dev` extras
>     floated at `>=1.0,<2.0` while `requirements/dq.txt` — what the Glue job installs — was
>     pinned to `1.20.0`. A clean runner resolved **1.23.0**, and since the committed suite
>     JSON records the GX version that produced it, `test_dq_suites` failed with no code
>     change. It would have kept failing at random on every future GX release, and worse,
>     CI was validating a different GX than production runs. Both extras are now pinned to
>     `1.20.0`. Bumping GX becomes a deliberate act: change all three pins and run
>     `make dq-sync`. **A repo about data-quality reproducibility was testing against
>     "whatever PyPI shipped this morning".**
>   - **`tf-security`: the Trivy action tag does not exist.** Pinned to `0.28.0`; the action
>     publishes **`v`-prefixed** tags and is now on `v0.36.0`. The original author recorded
>     that Trivy "could not be installed in the environment where this PR was written" — so
>     the version was never verified, and this is exactly the failure that implies.
>     **The real damage was structural**, though: GitHub resolves every action in a job
>     *before* running any step, so the bad reference killed the job in 2 seconds and
>     **checkov never ran at all**. A deliberately non-blocking scanner silently disabled a
>     blocking one. Trivy now lives in its own job, so it can only ever fail itself — which
>     is what this file's own header already claimed about job independence, just never
>     applied here.
> - **Verified locally before pushing, all six jobs**: `ruff check .` + `ruff format --check .`
>   on the pinned 0.6.9 (clean, 32 files), `terraform fmt -check -recursive` (clean),
>   `pytest` (150 passed / 6 skipped), `terraform validate` on both root modules, `checkov`
>   against the baseline (exit 0), `bandit -r src/ -q` (exit 0), and `make build` (exit 0,
>   producing exactly the three uploaded paths).

## PR-035 — Bump coverage gate
**Prompt:**
```
Ratchet pyproject.toml's --cov-fail-under from 70 to 85. Add tests as needed to clear the bar (focus on parser + transformer edge cases).
```

### Outcome — 70 → 98, and most of the work was already written

**The prompt's focus was stale.** `parser.py` has been at 100% since PR-029 and
`transformer.py` at 86% since PR-030. The missing points were four modules that had never
been executed by a test at all: `extractor/scraping.py`'s orchestration, `lambda_handler.py`,
`gold/purge_and_load.py` and `observability/object_count.py`.

**Most of it was rescued, not written.** `origin/feat/PR-035-coverage-85` had taken coverage
to 98.45% in August 2026 and was lost when the stacked-PR chain collapsed — the work was
never reviewed and never judged, only stranded (see the note at the top of this file). Three
of the modules it covered have not changed since, so `test_gold_purge.py`,
`test_object_count.py`, `test_common.py` and the transformer additions applied verbatim and
passed on the first run.

What did **not** apply was the extractor: PR-031.1 rewrote `scraping.py` between then and
now. The stranded page fixture used `div.card-body div.row[2]` — the exact container the
August redesign filled with legal boilerplate, and the reason PR-031.1 exists. So
`extract_lottery_data`'s tests were rebuilt against `div.lista-premios-columnas`, and split
into their own file: `scraping.py` reads secrets at *import* time, so two fixtures importing
it with different fakes in one file is a trap for whoever adds the next test.

**The gate is 98, not 85.** `pyproject.toml`'s convention since PR-029 is that the number
sits at what the suite achieves; an 85 gate on a 98.52 suite leaves 13 points of silent
regression room, which is the opposite of a ratchet. 85 was a floor and it is met. The 12
statements still uncovered are dead ends, each one listed and justified in `pyproject.toml`.

**Three findings, none of them fixed here** — a coverage PR must not change what the weekly
production run does. All three are filed as PR-035.1 below.

---

## PR-035.1 — Three things writing the tests found (unplanned)

**Filed 2026-09-20.** None of these is a coverage problem; they are what coverage *reveals*.
Same class as PR-026.1, PR-031.1 and PR-033.1: defects found by exercising code, not
deferred scope.

### A — the extractor's idempotency guard is dead

`check_if_sorteo_exists` asks for `processed/year=<Y>/sorteo=<N>/sorteos.parquet`, with the
prefix **hardcoded** and no override (`s3_utils.py:18`). Nothing has written `processed/`
since **2025-11-24**: Silver moved to `silver/`, and the transformer passes its own prefix
explicitly (`transformer.py:92`) — which is why *its* idempotency still works and the
extractor's does not.

The branch cannot fire in production. A retry or a manual re-run re-scrapes a draw already
captured: two scrape.do requests at 25 credits each, and a rewrite of `raw/` that adds a new
version on a versioned bucket. Not corruption — a guard the code claims to have and does not.

> ⚠️ **Corrected 2026-09-23, at the fix:** the credit cost above is wrong. The guard runs
> *after* both proxied fetches — the draw number and date only exist on the detail page — so
> a skip saves **no** scrape.do credits, fixed or not. What the fix saves is the `raw/`
> rewrite (a new object version) and the simple-bucket copy. Moving the guard ahead of the
> second fetch would save 25 credits per re-run, but needs the number from the award page's
> link text, which no fixture of the real page pins today; not done here.

**Fix:** give `check_if_sorteo_exists` the same explicit-prefix treatment the transformer
already has, defaulting to `silver/sorteos/`. Small, but it changes what a production run
does, which is why it is not in PR-035. `test_extract_lottery_data.py::TestTheIdempotencyGuardIsDead`
pins today's behaviour and fails the day it is fixed — deliberately.

### B — the draw-date regex truncates instead of failing

`FECHA DEL SORTEO:\s*([\d/]+)` is an unanchored character class, so `01/06/20XX` matches the
prefix `01/06/20` and the draw is filed under `raw/year=20/`. The
`except (ValueError, IndexError)` fallback to `"unknown"` never fires, because nothing
raised — those two statements are unreachable today.

`year=unknown` is greppable; `year=20` looks like real data and the crawler registers it
without complaint. **Fix:** anchor to `\d{2}/\d{2}/\d{4}`. Every real capture so far is
well-formed, which is why this is a latent defect rather than an outage.

### Outcome of A and B (2026-09-23)

- **A:** `check_if_sorteo_exists(..., prefix="silver/sorteos/")`. The guard looks for the
  draw where the transformer writes it; `raw/` alone does not skip, so a draw whose
  transform failed is scraped again. A transformer test asserts the extractor's guard finds
  what the transformer wrote, so the two spellings of the Silver path cannot drift apart
  again unnoticed. The Step Function's retry comment claimed this guard made retries safe;
  it never did (and still would not — the transformer has not run yet at retry time). What
  makes them safe is the deterministic `raw/` key; the comment now says so.
- **B:** anchored to `\d{2}/\d{2}/(\d{4})\b`. Four malformed shapes (`20XX`, unpadded,
  two-digit, five-digit year) now land in `year=unknown`. The canary's copy of the regex
  moved with it, so the live contract test now also fails on a malformed date. The two
  statements B had made unreachable are gone: coverage 98.52 → **98.91**.
- **Deploy:** `make deploy` — `0 add, 3 change, 0 destroy` (extractor function + its zip;
  `gold_purge` is the known deferred-read phantom). Both Glue zips carry `src/loteria` and
  change too; `make deploy` uploads them.

### C — one malformed header kills the whole transform

`process_header` raises `ValueError("The HEADER does not contain the expected format.")` on a
header missing `REINTEGROS`, and nothing catches it: the exception aborts the run for every
*other* raw file in the batch, before anything is written. A draw type that omits the line —
or a redesign that renames the label — is a full weekly outage rather than one skipped
record.

This is **fault E's territory (PR-044, `quarantine/`)** and should be fixed there rather than
twice. Noted here because the test that pins it
(`test_transformer.py::test_a_header_with_no_reintegros_line_at_all_is_rejected_by_the_parser`)
is the one that has to change when the quarantine lands, and because it is the reason
`transformer.py:204-206` is unreachable dead code.

---

# Close-out — what is still on the path, decided 2026-09-23

**The owner's call: the repo closes after Phase 8.** Phases 1–5 are done, the pipeline runs,
CI is green and the coverage gate sits at 98. What remains is the difference between "it
works" and "somebody else can read it", plus the five structural faults the 2026-09-14 audit
found. Everything outside those two buckets is cut here rather than left rotting as a `todo`
nobody intends to do — a tracker full of aspirational rows is a tracker nobody trusts.

**Cut, with the reason:**

| | decision |
|---|---|
| **PR-037** diagrams in draw.io | **dropped.** `layouts/diagram.html` already does this and is maintained — six commits in the week of 2026-09-16. It is interactive, it is versioned as source (HTML + CSS + JS, not opaque XML), and it describes what is *deployed* rather than what was designed. A second set of static PNGs would be a worse artifact that also has to be kept in step. Its only residue moves into PR-036. |
| **PR-038** ADRs | **dropped, folded into PR-036.** The decisions are already written, and better than a MADR template would render them: each PR's "Outcome" section here, `DoD.md`'s locked decisions, and `challanges_faced.md`. What is missing is not the content, it is an **index** — so PR-036 gains a "Decisions" section that links into them. Six new files would duplicate what exists and then drift from it. |
| **PR-040's** "fresh-account deploy verified" badge | **dropped.** Earning it means standing up a clean AWS account and deploying into it. That is not closing the repo, it is opening a second one. The `.envrc.example` half of PR-040 stays — it is ten lines and the quick start needs it. |
| **PR-043.2 / .3** the incremental Gold rewrite | **moved to Open later (L8).** Fault C is a *cost* defect, and this file already says why it is not urgent: "at ~117k rows it is a rounding error". **PR-043.1 stays** — the measurement is what carries the value, because it answers the reviewer's question ("why do you recompute 2024 every week?") with numbers, and "keep the full rebuild" is an outcome the spike is explicitly allowed to reach. |
| **PR-046.1** stop installing GX at runtime | **moved to Open later (L7).** Same root cause as L6: it is solved by leaving Python Shell, not by pinning a list. Keeping it as a numbered PR implies it is on the path, and it is not. |

**PR-039 is NOT cut, and the reason is worth writing down.** It looks like polish and it is
not: it is a **prerequisite of PR-036**. Seven Makefile targets print `TODO(PR-039)` today,
including `deploy`, `lint` and `fmt`. A README promising "5 commands max to deploy" either
references those targets — and lies — or routes around the Makefile, which raises the
question of why the Makefile exists. `make lint` echoing a TODO while CI runs ruff for real
is the repo contradicting itself, the same class of defect PR-041.2 exists to remove.
It also has a hole of its own: `make secrets` calls `scripts/seed_secrets.sh`, **which was
never written.** Either write it or delete the target; do not leave it pointing at nothing.

**The order to finish in:**

1. **PR-039 + `.envrc.example`** — small, no AWS, makes the README able to tell the truth.
2. **PR-035.1 A and B** — the dead idempotency guard and the unanchored draw-date regex.
   Correctness, which is this project's stated thesis; both are small.
3. **Phase 8: 041.2 → 042.2 → 045 (8C) → 044 (8D) → 043.1.** Sub-phase order, as ever.
3b. **Phase 9 (added 2026-10-03): 050 now; 047 → 048 → 049 after the 2026-10-08 run.** 050 merged
   2026-10-04; the 10-08 run SUCCEEDED and verified 044/045, so **047 is next**. The
   defects phases 5–8 wrote down and left. Anything that redeploys the transformer or the
   state machine waits for 10-08, so that run verifies 044/045 alone.
4. **PR-036.1 → PR-036.** First publish `layouts/diagram.html` on GitHub Pages (added
   2026-10-04), then the README, last, so it describes a finished thing rather than a moving
   one and links the live diagram.
5. **PR-041.3** — on or after **2026-10-20**, owner-run, irreversible. The only item with a
   hard date; it does not block anything above it. **✅ Done 2026-10-22 — Phase 8 is closed
   and Phase 9 with it (049 verified the same day). What is left on the path is PR-036.**

---

# Phase 6 — Documentation & diagrams

## PR-036 — README rewrite
**Prompt:**
```
Rewrite README.md so it answers, in this order:
1. What this project is (1 paragraph + the architecture diagram)
2. Why it exists (the historical-data gap)
3. Quick start — clone, prereqs, 5 commands max to deploy
4. Architecture overview (medallion + diagram link)
5. Data quality story (how GE + the scraper canary work together)
6. Observability story (dashboard + alarms screenshot)
7. How to run tests
8. Cost (approximate monthly with one weekly run)
9. Roadmap / future work
10. ADRs (link to docs/adr/)

Move the existing "Challenges Faced" content into docs/challenges.md (renamed from challanges_faced.md, fixing the typo).
DELETE aws_etl_setup.md (it describes a defunct design).
```

### Amended 2026-09-23 — this PR absorbs 037 and 038

**Item 1 and 4 point at `layouts/diagram.html`,** not at a PNG. It is the diagram now.

**Item 10 changes from "link to docs/adr/" to a "Decisions" section**, because 038 is
dropped. It indexes what already exists rather than restating it: `DoD.md` for the locked
decisions, this file's per-PR **Outcome** sections for the ones made under fire, and
`docs/challenges.md` for the ones that were learned the hard way. Six entries is enough —
VPC separation, Glue vs Lambda for the transform, the scrape.do proxy, Athena CTAS for Gold,
the DQ gate as a blocker, and single-account. Each is a link and one sentence on why, not a
new document.

**Two things in the README are false today and this PR is where they stop being false:**
- Lines 12–16 say the two NAT images are "kept as history until PR-037 redraws them".
  PR-037 is dropped, so that promise has no expiry. **Delete both images and the caveat**;
  the network they describe is not on the pipeline's path at all (no `vpc_config` on the
  extractor, no connection on the Glue jobs, `enable_sagemaker = false`).
- `README.md:111-112,141` still sells the dual-bucket strategy as a feature. PR-041.2 is
  what makes that false in the code; this is where it stops being false in the prose.

**Do this LAST.** It describes a finished thing, and it is the only remaining item whose
content depends on every other one landing first.

## PR-036.1 — Publish the architecture diagram on GitHub Pages
**Added 2026-10-04, at the owner's request. Do it right BEFORE PR-036,** so the README can
link a live URL instead of a file path.

**Why.** `layouts/diagram.html` is the project's best portfolio piece: an interactive
map of what is deployed, with each piece's real names and status, the weekly run as an
animation, and the defects table. On GitHub today it can only be read as source; a reviewer
has to clone the repo to see it. A Pages URL turns it into one click from the README and
from a CV.

**Prompt:**
```
Add .github/workflows/pages.yml that publishes layouts/ to GitHub Pages:
- on: push to master with paths: layouts/**, plus workflow_dispatch.
- permissions: contents: read, pages: write, id-token: write. concurrency group "pages",
  cancel-in-progress: false (never cancel a deploy halfway).
- one build job: checkout → copy layouts/ to _site/ → serve diagram.html as index.html
  (copy it, so the existing path keeps working) → actions/configure-pages →
  actions/upload-pages-artifact (path: _site) → actions/deploy-pages, in the
  github-pages environment.
- pin each action to a major version, like ci.yml does.
Nothing is built: the page is static HTML + one CSS + two JS files with relative paths, so
the artifact is the folder as-is.
```

**Before publishing, check:**
1. **Content.** The page names account `<account-id>`, bucket, role and function names. All
   of that is already public in this repo (roadmap, runbooks, Terraform), so Pages exposes
   nothing new. It holds **no secrets or tokens**: confirm with a grep before the first
   deploy, and keep it that way. A future edit that pastes a token into a `kv` is now a
   public web page, not just a public file.
2. **No external requests.** It loads nothing from a CDN today. Keep it self-contained, so
   it cannot break when a third party changes.
3. **Phone width.** A reviewer will open it from a phone. Check that the SVG scales and the
   side panel stacks below it, with no horizontal page scroll.
4. **Sharing metadata.** Add `<meta name="description">` and Open Graph tags (`og:title`,
   `og:description`) so the link previews well in LinkedIn or Slack.
5. **The date stays honest.** The header says *"comprobado contra la cuenta"* with a date.
   Once it is public, a stale date reads as abandoned, and a fresh date with stale numbers
   reads as false. Every PR that changes the architecture updates `diagram.data.js` and the
   header date in the same commit, as the 045.2 docs PR did.

**Owner action, one time:** Settings → Pages → *Build and deployment* → Source:
**GitHub Actions**. Like the `SCRAPE_DO_TOKEN` secret, this is a web-UI step, since the
owner's PAT has returned 403 on repo-settings APIs. Until it is set, the deploy job fails
with a clear error.

**Acceptance:** the workflow is green on `master`; the Pages URL serves the diagram as
`index.html` and its CSS/JS load (the click panel works and *Reproducir* animates); it
works at phone width; and PR-036's README links to the URL in items 1 and 4.

> **PR-036.1 outcome (2026-10-09).** `.github/workflows/pages.yml` as prompted. Actions are
> pinned to the **current** majors (`configure-pages@v6`, `upload-pages-artifact@v5`,
> `deploy-pages@v5`, read from their latest releases that day); `checkout@v4` matches
> `ci.yml`. It also triggers on its own path, so editing the workflow redeploys. One addition
> enforces check 2: the assemble step **fails the deploy if any `<script>`/`<link>` points
> at a remote URL**, so "self-contained" is a gate, not a promise.
>
> **The five checks:**
> 1. **Content:** grep over `layouts/` finds no token, key, secret or email, only prose
>    mentions of `get_secrets()` and "el secreto". A comment in `<head>` now says the page is
>    public.
> 2. **No external requests:** none, and now enforced (above).
> 3. **Phone width: it was broken.** Measured through headless Chrome's DevTools protocol at
>    360/390/768/1440 px: with the page as committed it was fine *closed*, but **opening
>    either defects `<details>` grew the page to ~460 px** on a phone. Three-column tables,
>    plus tokens like `glue:BatchUpdatePartition` that have nowhere to break. Fixed in CSS:
>    under 640 px each row stacks (PR + defect on one line, the explanation full width
>    below), and `td code` may break anywhere. Now `scrollWidth == innerWidth` at every width,
>    open or closed. The SVG keeps its 1080 px minimum and scrolls inside its own box
>    (scaled to 360 px its labels are unreadable), with a phone-only hint "Deslizá el mapa
>    hacia los lados →".
> 4. **Sharing metadata:** `description`, `og:type/title/description`, `twitter:card`.
> 5. **The date stays honest: it was stale.** The header still said *"al día hasta el
>    Ordinario 3137 · 4 oct"* after the 10-08 docs PR had moved every count to 3138. Now
>    *"3138 · 9 oct 2026 · 01:30 UTC"*, the time of the last account read (PR-048's zip
>    check). The rule for later PRs stands: data and header date in the same commit.
>
> **Assembled `_site/` tested locally:** `index.html` applies the CSS, renders 20 nodes,
> a click fills the panel, *Reproducir* advances to step 1/12; no JS errors, no failed
> loads. **Owner action still owed:** Settings → Pages → Source: **GitHub Actions**. Then
> the URL is `https://angeldhackerman.github.io/Lottery_End_To_End_ETL_Data_Pipeline/`.

## PR-037 — Diagrams in draw.io (XML committed) — **DROPPED 2026-09-23**

> **Superseded by `layouts/diagram.html`,** which shipped between this PR being written and
> being reached. See the close-out table above for the reasoning. The prompt is kept below
> as the record of what was planned; do not execute it.

**Prompt:**
```
Create docs/diagrams/ with .drawio source files (also export to PNG into docs/diagrams/png/):
1. 01_network.drawio (NAT ON/OFF) — refresh from existing
2. 02_end_to_end.drawio — Step Functions, EventBridge, Lambda, Glue, Crawlers, Athena, SNS, QuickSight
3. 03_medallion.drawio — Bronze (raw/) → Silver (silver/) → Gold (gold/) with the 7 gold tables
4. 04_observability.drawio — CloudWatch dashboards, alarms, SNS → email
5. 05_cicd.drawio — GitHub Actions → tfsec/bandit/pytest → master → manual deploy

Replace images in README with references to docs/diagrams/png/*.
```

## PR-038 — ADRs — **DROPPED 2026-09-23, folded into PR-036**

> The six ADRs below became the six entries of PR-036's "Decisions" section. The content
> they would have carried already exists in `DoD.md`, in this file's Outcome sections and in
> `challanges_faced.md`; what was missing was an index, and an index is what PR-036 now
> builds. The prompt is kept as the record of which six decisions were judged worth naming.

**Prompt:**
```
Create docs/adr/ with one file per ADR (use the MADR-lite format):
- ADR-001-vpc-separation.md (move existing vpc-separation.md here, rewrite into ADR shape)
- ADR-002-glue-vs-lambda-for-transform.md (lift from challanges_faced.md §7)
- ADR-003-scrape-do-mx-proxy.md (lift from §6)
- ADR-004-athena-ctas-for-gold.md (new — explain the decision from DoD §4 D1)
- ADR-005-dq-gate-in-step-function.md (new — explain DQ-as-blocker design from PR-033)
- ADR-006-single-env-single-account.md (new — explain why no dev/prod folders)

Each ADR has: Status, Context, Decision, Consequences.
```

---

# Phase 7 — Developer experience

## PR-039 — Fill in the Makefile
**Prompt:**
```
Fill in the Makefile targets stubbed in PR-001:
- bootstrap: cd terraform/bootstrap && terraform init && terraform apply
- secrets: bash scripts/seed_secrets.sh (creates the secret in Secrets Manager from prompts)
- build: build layer.zip, code.zip, glue_transformer.zip
- deploy: cd terraform && terraform init && terraform apply
- test: pytest -v --cov
- dq: python scripts/run_dq.py
- destroy: refuse unless `CONFIRM=YES` env var is set (the prod buckets have prevent_destroy anyway, but be paranoid)
- lint: ruff check && terraform fmt -check
- fmt: ruff format && terraform fmt -recursive
- tf-plan: cd terraform && terraform plan -out=tfplan
- sagemaker: cd terraform && terraform apply -var=enable_sagemaker=true
```

### Amended 2026-09-23 — do this FIRST, and mind the hole in it

**Not polish: a prerequisite of PR-036.** Seven targets print `TODO(PR-039)` today —
`bootstrap`, `secrets`, `deploy`, `destroy`, `lint`, `fmt`, `tf-plan`. Five already work
(`build`, `test`, `dq`, `dq-sync`, `sagemaker`) plus PR-046's `lock` / `lock-upgrade`, so
the file is half-true, which is worse than either half alone.

**`make secrets` points at a script that does not exist.** `scripts/seed_secrets.sh` was
never written. Write it or delete the target — a target that names a missing file is a
promise the repo cannot keep, and it is the kind of thing a reader checks first.

**Three of the prompt's lines are already stale:**
- `build` — the prompt lists three artifacts; there are **five** since PR-033 (layer, code
  zip, transformer zipapp, DQ script, DQ lib). The target is already correct; the prompt is
  not.
- `test` — `pytest -v` alone is right. Coverage flags live in `pyproject.toml`'s `addopts`
  as a ratchet (PR-029); repeating `--cov` here would guarantee the two drift.
- `deploy` — must state that `make build` has to run first, because `filemd5` reads the zips
  at plan time (PR-019). A `deploy` that skips the build applies whatever zip was last left
  on disk.

**Fold in PR-040's `.envrc.example`** rather than making it a second PR — it is ten lines
and it exists to serve the same quick start.

## PR-040 — `.envrc.example` + final README polish
**Prompt:**
```
Create .envrc.example documenting required env vars: AWS_PROFILE, AWS_REGION, SCRAPE_DO_TOKEN, LOTERIA_SECRET_NAME, ALERT_EMAIL.
Update README "Quick Start" to reference `cp .envrc.example .envrc && direnv allow`.
Add a "Tested deploy" badge / note: "Fresh-account deploy verified on YYYY-MM-DD" — once the owner does a clean test deploy.
```

### Amended 2026-09-23 — split: the file stays, the badge goes

**`.envrc.example` moves into PR-039** (same quick start, ten lines, no reason to be its own
PR). The five variables listed are still the right five.

**The "Fresh-account deploy verified" badge is DROPPED.** Earning it honestly means creating
a clean AWS account and deploying into it end to end — new account, new secrets, a real
scrape.do token, and a first run to prove it. That is a project, not a polish step, and the
badge is worth nothing if claimed without doing it. **The README should say what is actually
true instead:** this stack was built by importing a running pipeline (PR-004 onward), it has
never been deployed from zero, and a fresh-account deploy is untested. That sentence is more
useful to a reader than a badge, and it costs nothing.

---

# Phase 8 — Structural repairs (from the 2026-09-14 pipeline audit)

A read-only audit of the whole pipeline on 2026-09-14 (no pipeline run, no scraper credits
spent) found five design defects that are **not** blocking anything today and will each get
harder to fix the longer the lake grows. They are written down here so they stop being
folklore. None of them is urgent; all of them are cheaper now than later.

The audit's headline finding — the Great Expectations suites from PR-032 exist, are tested,
and are **called by nothing in the pipeline** — is PR-033 and is not repeated here.

## How to work this phase — 8A → 8E, not 041 → 045

> ⚠️ **Numeric order is not execution order.** The numbers come from the audit's fault
> letters and from `layouts/diagram.html`, which is published and already links to them.
> The dependency order is different, and it is the sub-phase letters that say what to work
> next. Do **not** read this phase top-to-bottom the way the rest of this file is read.

Each defect is split into sub-PRs. The splits are not ceremony: in 8A the split is what
separates a reversible change from an irreversible one, and in 8B and 8E it is what keeps a
mechanism change reviewable apart from the data change it enables.

| Order | PR | Sub-PRs | Why it sits here |
|---|---|---|---|
| **8A** | 041 | `.1` stop the writes · `.2` strip the config · `.3` tear the bucket down | **First — it deletes a write path, so every PR after it touches one less place.** Do it before 045 adds columns, or 045 has to decide whether the flat copies carry lineage too. |
| **8B** | 042 | `.1` build beside and swap · `.2` retire old generations | **Before anything changes how Gold is built.** 8E makes the build cleverer; doing that while a failed build still destroys the last good copy multiplies the blast radius. The section below already says C is easier after B — this is that, made binding. |
| **8C** | 045 | `.1` write the columns · `.2` make lineage queryable | `run_id` is the join key both 8D and 8E want. Additive, cheap, and it is the only sub-phase that gets *more* expensive every week (222 files today, and each Thursday adds two). |
| **8D** | 044 | `.1` make the loss visible · `.2` persist the rejects | Quarantine records reference 8C's `run_id`; without it a quarantined row cannot be tied to the run that rejected it. |
| **8E** | 043 | `.1` measure · `.2` the four incremental tables · `.3` decide the three aggregates | **Last.** The largest change in the phase, and it is only safe once publication is atomic (8B) and rows are traceable (8C). |

**Phase 8 is done when** `layouts/diagram.html`'s five-defect `<details>` table is rewritten
as history, each row naming the PR that closed it — or, for fault C, the PR that measured it
and the decision that followed.

> **Amended 2026-09-23.** The original condition was "no red boxes left". With 043.2/.3
> moved to Open later (L8), fault C's box does not go away; it changes colour and meaning.
> **It must not simply be deleted.** It should say what 043.1 measured, that the full
> rebuild was kept deliberately, and at what point that stops being the right call — a
> defect that is understood and priced is a different thing from one nobody looked at, and
> the diagram is where a reader learns which one this is.

> **Status 2026-10-08.** Four of the five rows are closed or decided: 042 (verified 09-25),
> 043 (measured, full rebuild kept), 044 and 045 (both verified by the 10-08 run). **The only
> row left is 041**, waiting for `.3` on or after 2026-10-20.

> **✅ Phase 8 done, 2026-10-22.** 041.3 deleted the bucket; the diagram's five-defect table
> now names the PR that closed each row (041, 042, 044, 045) and, for 043, the measurement
> and the decision to keep the full rebuild.

---

## PR-041 — Retire the `simple` bucket and the legacy `processed/` prefix
**Fault A · owner decision on 2026-09-14: delete it.**

**The defect.** `transform_lottery_data()` writes every draw's Parquet **twice**: once to
`silver/{dataset}/year=/sorteo=/` in the partitioned bucket, and once to a flat
`{simple_prefix}{dataset}_{N}.parquet` key in `lottery-data-simple-prod`
(`src/loteria/transformer/transformer.py:244-258`). On top of that, the Glue job still
receives `--PROCESSED_PREFIX = "processed/"` (`terraform/modules/etl-glue/main.tf:82`),
a prefix the transformer's own comments already call legacy — the idempotency check was
moved off it in PR-016 ("✅ Idempotency check must be against SILVER (not legacy/processed)").

**Why it existed.** The flat bucket was the only way to eyeball the data before Hive-style
partitioning was in place — download one file, open it, done. That need is gone: Athena now
reads all three layers, and the Glue catalog registers Silver and Gold.

**Why it is a defect now.** Two copies of the same data with only one declared owner. It
costs storage forever, it invites drift (nothing verifies the two copies agree), and it
leaves a newcomer asking which one is the source of truth. Every write also pays a second
`put_object` for a file no reader consumes.

**Prompt:**
```
Fault A from the 2026-09-14 audit. Retire the duplicate write path.

1. src/loteria/transformer/transformer.py:
   - Drop the `simple_prefix` parameter and both simple-bucket uploads (sorteos + premios).
   - Silver becomes the only write target.
2. terraform/modules/etl-glue/main.tf: remove the `--PROCESSED_PREFIX` job argument and the
   SIMPLE_BUCKET wiring that only fed it. Check the IAM policy in modules/iam for a write
   grant on lottery-data-simple-prod and remove that too.
3. tests/unit/test_transformer.py: drop the simple-bucket assertions; add one asserting the
   transformer writes to exactly one bucket.
4. Do NOT delete any S3 data in this PR. Code and Terraform only.

Out of scope: emptying or deleting the bucket (see the runbook below — it is a separate,
deliberate, owner-run step).
```

**⚠️ Deleting the bucket is NOT a one-liner, and this is exactly where PR-002's safety net
bites us on purpose.** Write `docs/runbooks/PR-041-retire-simple-bucket.md` covering, in
order:
1. Inventory it one last time (`scripts/00_inventory_and_protect.sh` already produces the
   snapshot format) and commit the snapshot, so "what was in there" is answerable forever.
2. **The Deny policy from PR-002 blocks `s3:DeleteObject*` for every principal except the
   account root** — see the gold-purge experience. The policy has to come off (or be
   narrowed) before anything can be removed, and it should go back on if the bucket is kept.
3. **Versioning is on, so deleting objects only writes delete markers.** A real purge needs
   `list-object-versions` + `delete-objects` over *versions and* delete markers, or a
   lifecycle rule that expires noncurrent versions. `aws s3 rm --recursive` alone leaves the
   bytes (and the bill).
4. `prevent_destroy = true` is set on the bucket in `modules/storage` — Terraform will
   refuse to destroy it until that lifecycle block is deliberately removed.
5. Cheapest safe option to consider first: keep the empty bucket, drop the lifecycle to
   expire everything, and leave a `README` object explaining why it is empty. Storage cost
   goes to ~zero without ever running a destructive command against prod.

**Acceptance:** transformer writes once; `terraform plan` is clean; no `PROCESSED_PREFIX`
anywhere; the runbook exists and the owner has run (or deliberately deferred) the purge.

---

### Sub-PRs

**PR-041.1 — Stop the writes, keep every byte.** Gate both uploads behind a root variable
`enable_simple_bucket_writes`, threaded to the transformer *and* to `scraping.py:258-259`
— the extractor writes the raw `.txt` to the simple bucket too, which the prompt above does
not cover. Ship the flag defaulting to `true`, flip it to `false` in a second commit in the
same PR, so the rollback is one revert of one line.
*Before the flag, commit the no-reader evidence* under `docs/inventory/`: CloudTrail data
events for `GetObject` if they are enabled (if they are **not**, say so — absent logging is
not evidence of absent readers), `BytesDownloaded` over the longest window available, and a
repo-wide grep outside `scripts/policies/` and `docs/`.
**Acceptance:** a full run completes and the simple bucket's object count is *unchanged*
from the snapshot. **Out of scope:** any deletion.

> ⚠️ **Found at 041.1's apply, and not in the prompt below: the bucket has a granted
> READER.** `lottery-sagemaker-execution-role-prod` carries
> `lottery-sagemaker-s3-read-policy-prod`, whose entire content is `s3:GetObject` +
> `s3:ListBucket` on `lottery-data-simple-prod` and **nothing else**. So the one consumer this
> architecture ever contemplated was SageMaker, pointed at exactly the bucket being retired —
> which is also the honest answer to "why did the flat copies exist": they were the notebook
> layer. Nothing is running (two domains `InService`, zero apps, zero notebook instances) and
> the owner confirms they do not use it, but the *grant* is real and 041.2 must deal with it:
> stripping only the write grants would leave a SageMaker role whose sole data permission
> points at a bucket that is about to stop existing. Repoint it at `silver/` and `gold/` in
> the partitioned bucket, which is where the data a notebook would want actually lives.
>
> ✅ **Also verified at 041.1: nothing in the bucket is unique.** All 115 raw `.txt` and 116
> Parquet draws have a counterpart under the partitioned bucket's `raw/` and `silver/`
> (`set(simple) - set(partitioned)` is empty for both). Deleting it therefore cannot lose
> data — only a convenience copy. That is the fact 041.3's grace period was sized without,
> and it is why shortening the window is defensible.

**PR-041.2 — Strip the configuration surface.** Everything from the prompt above that is
now dead: `--PROCESSED_PREFIX`, the `SIMPLE_BUCKET` wiring, the write grants in
`modules/iam`, **the SageMaker read grant above**, and the `"simple"` key in `get_secrets()`
(`src/loteria/common/aws_secrets.py:46`). Leave the key in the Secrets Manager payload —
that is an owner edit, not Terraform's; record it in the runbook as a manual follow-up.
`README.md:111-112,141` still sells the dual-bucket strategy as a feature; that is the
README-vs-code contradiction the audit flagged, and it becomes true again here.
**Acceptance:** the plan shows IAM/Glue-job updates only. **If it shows a destroy on any
`aws_s3_bucket`, stop.**

> **PR-041.2 built 2026-09-23.** Everything the prompt lists, plus two things it does not.
>
> **The prompt's list, done:** `--PROCESSED_PREFIX`, `--SIMPLE_BUCKET` and the
> `SIMPLE_BUCKET` Lambda env var; the `simple_bucket_arn` write grants in `modules/iam`
> (Glue transform role + extractor Lambda role); the `"simple"` key in `get_secrets()`; the
> `simple_bucket_name` / `simple_bucket_arn` inputs on three modules and the root wiring
> that fed them; `README.md`'s dual-bucket claim, in all seven places it appears rather
> than the three the prompt cites.
>
> **`--PROCESSED_PREFIX` was worse than dead — it was mislabelled.** Terraform set it to
> `"processed/"`, the legacy prefix PR-016 moved the idempotency check off, but the code
> read it as the *simple bucket's* key prefix (`simple_prefix = args["PROCESSED_PREFIX"]`).
> Anyone auditing the job's arguments for "is `processed/` still being written?" would have
> been looking at the wrong bucket.
>
> **The SageMaker grant is repointed, not deleted.** `lottery-sagemaker-s3-read-policy-prod`
> now grants `GetObject` on `silver/*` and `gold/*` of the partitioned bucket, plus
> `ListBucket` narrowed by an `s3:prefix` condition to those two. Deleting it outright would
> have been simpler and wrong: the role would keep existing with no data permission at all,
> and the next person to open a notebook would debug an `AccessDenied` instead of reading
> Silver. A list with no prefix is denied on purpose — `raw/` is the transformer's input,
> not an analysis surface.
>
> **Two deviations from the prompt, both deliberate.**
> 1. **The write code went too, not just the configuration.** The prompt scopes 041.2 to
>    "the configuration surface", but removing the `"simple"` key from `get_secrets()` while
>    `transformer.py` and `scraping.py` still open with `simple_bucket = buckets["simple"]`
>    is a `KeyError` at import — in the extractor's case, the weekly run dying before it
>    starts. The two halves cannot be separated, so 041.1's one-line rollback becomes a
>    `git revert` of this PR plus `make deploy`. That is still a rollback; it is recorded in
>    the runbook so nobody goes looking for a flag that is gone.
> 2. **`loteria/common/config.py` and its test module are deleted.** The module was born in
>    041.1 to make `"false"` mean the same thing as a Glue argument and as a Lambda env var.
>    `parse_flag` / `env_flag` are generic enough to keep, but its entire docstring argues
>    for a flag that no longer exists — keeping it would mean rewriting the justification
>    for code with no caller, which is the same defect in a new place. Git has it if PR-044
>    or 045 wants a flag.
>
> **A test-organisation bug fixed on the way through.** 041.1 inserted
> `class TestSimpleBucketWritesFlag` into the middle of `TestExtractLotteryData`, which
> silently adopted the eleven tests that followed it. They still ran, under the wrong class
> name. Removing the flag class puts them back where they belong.
>
> **Acceptance, local:** 354 passed, coverage 98.86% (gate 98), `ruff check` + `ruff format
> --check` clean, `terraform validate` Success. **Not yet applied** — the plan is the
> owner's, and its shape is the acceptance criterion above: IAM + Glue-job + Lambda updates,
> and **zero** `aws_s3_bucket` destroys.

> **PR-041.1 outcome (2026-09-20).** Evidence in
> `docs/inventory/2026-09-20-simple-bucket-readers.md`: 347 current objects (232
> `processed/` + 115 `raw/`), 540 versions + 2 delete markers, newest written 2026-09-17 by
> the weekly run. Nothing reads it — 23 code references, all writers or plumbing; every Glue
> catalog table resolves to the partitioned bucket; 44 Athena queries over 45 days mention it
> zero times. Two signals are blind and are recorded as such: **CloudTrail data events are
> not enabled for this bucket** and S3 request metrics are not configured.
>
> The flag turned out to cover **three** writes, not the two the prompt above lists — the
> extractor's raw `.txt` is the third, exactly as the sub-PR note warned. Both delivery
> routes (a Glue job argument, a Lambda environment variable) go through
> `loteria.common.config`, which keeps `"false"` meaning the same thing on both sides and
> keeps an unrecognised value ON, because a count that fails to stop moving is visible and a
> silent stop is not.
>
> **Applied 2026-09-20 22:31 UTC** (PR #53). Plan was `0 to add, 4 to change, 0 to destroy`:
> the job argument, the Lambda's environment variable *and* its code (`scraping.py` changed,
> and Terraform manages that zip), plus the known `gold_purge` phantom. The transformer's zip
> is NOT Terraform-managed and was uploaded by hand the same minute —
> `c20025f978cb2524736df6900dc84ea6`, verified byte-identical to `dist/`. Without that upload
> the flip would have been half-applied: the extractor stops, the transformer keeps writing,
> because code that has never heard of the argument ignores it.
>
> Verified live after the apply: job argument `false`, Lambda env var `false`, bucket at
> **347 objects**.
>
> ### The clock for PR-041.3
>
> **Starts 2026-09-20. Earliest teardown: 2026-10-20.** Four weekly runs fall inside it —
> 09-24, 10-01, 10-08, 10-15 — which is the point: the window is not a formality, it is four
> chances for a reader nobody knew about to notice its data has gone stale and say so. The
> evidence in `docs/inventory/` is blind to exactly that reader (CloudTrail data events are
> off for this bucket, request metrics are not configured), so the grace period buys with
> time what the evidence cannot prove. The cost is one bucket holding 9 MB it already held.
>
> **Abort condition, checked on 2026-10-20 before anything is deleted:**
> `aws s3 ls s3://lottery-data-simple-prod/ --recursive | wc -l` must still be **347**. If it
> moved, a writer nobody knew about is still running — find it before deleting a byte.
>
> **Checkpoint 2026-10-03: 347.** Two of the four runs (09-24, 10-01) have passed without
> a write.
>
> **Final check 2026-10-22: 347** — all four runs of the window and the 10-22 run after it
> passed without a write. Deleted the same day; see below.

**PR-041.3 — Tear it down (irreversible, owner-run).** Execute the runbook above, after a
stated grace period of **at least 30 days** from 041.1's apply, with the date written down.
Abort condition: if the final object count differs from 041.1's snapshot, something still
writes to it — find it before deleting anything. The version purge should lift
`purge_and_load._empty_prefix`'s pattern rather than reinvent it; it already handles
versions *and* delete markers correctly.

> **PR-041.3 outcome (2026-10-22). Deleted.** The owner chose deletion over keeping the
> bucket empty. 347 current objects (232 `processed/`, 115 `raw/`), 540 versions and 2
> delete markers were listed into one 542-entry `delete-objects` call — small enough that
> the CLI did what `_empty_prefix` does without needing it — after backing up and removing
> PR-002's Deny; then `delete-bucket`, and `head-bucket` returns 404. The final key/version
> list is committed in `docs/inventory/`. In Terraform the four resources became
> `removed { lifecycle { destroy = false } }` blocks (root `required_version` → `>= 1.7`)
> and the two unused outputs were dropped; targeted plan `0/0/0`, four objects forgotten.
> `destroy = false` is what made the order irrelevant. Out of scope: the partitioned
> bucket's `processed/` prefix, preserved by PR-012's decision. The secret's
> `s3_bucket_simple_data_storage_prod_arn` key was removed the same night (owner). Runbook §7.


## PR-042 — Make the Gold publication atomic
**Fault B.**

**The defect.** `src/loteria/gold/purge_and_load.py` runs `DROP TABLE IF EXISTS` **and**
empties the table's S3 prefix, then returns the `CREATE TABLE ... AS SELECT` for the
Step Function's `RunCTAS` state to execute. Between the purge and a successful CTAS, the
table **does not exist** — not "holds stale data", *does not exist*.

**Why it matters.**
- **There is no rollback.** Athena CTAS is not transactional and the DROP already happened.
  If the CTAS fails — an Athena timeout, a workgroup limit, a bad Silver row that breaks a
  cast — that gold table is gone *and so is last week's copy of it*, until the next Thursday
  run. That is a **7-day** outage for one failed query.
- **It fails partially.** `BuildGold` is a `Map` with `MaxConcurrency = 3` over 7 tables, so
  a failure leaves some tables rebuilt, some purged-and-empty, and some untouched. Gold is
  then internally inconsistent with no single state to reason about.
- **The window is not instantaneous.** A reader querying during the rebuild gets
  `TABLE_NOT_FOUND`, not stale data. There is no consumer today (deliberately — the grifo is
  deferred), which is exactly why this is cheap to fix *now*, before one exists.
- The S3 bytes are recoverable (versioning is on, so the purge writes delete markers) but
  only by hand, which is not a recovery procedure.

**Possible solutions, in the order they should be considered:**
1. **Blue/green location swap (recommended).** CTAS into
   `gold/<name>/run=<execution-id>/`, and only once it succeeds, point the catalog table at
   the new location (drop + re-register, or `ALTER TABLE SET LOCATION`). The old location
   keeps serving until the instant of the swap, and a failed CTAS changes nothing. A
   lifecycle rule expires old `run=` prefixes. This keeps the current one-file-per-table SQL
   and is the smallest change that actually removes the window.
2. **`INSERT INTO` an already-created table.** Create each gold table once (DDL, committed),
   then append instead of recreating. No DROP, so no window — but it needs idempotency: a
   re-run must not double-count, so it requires either delete-by-partition first or a
   dedupe key. Natural companion to PR-043 and the better end state if that PR lands.
3. **Iceberg tables (deferred, see L5).** Real atomic commits and time travel, at the cost of
   moving Gold onto a table format the rest of the stack does not use yet.
4. **Minimum viable mitigation** if neither lands soon: have the purge Lambda copy the
   current prefix to `gold/_previous/<name>/` before emptying it, and add a Step Function
   `Catch` on `RunCTAS` that restores it. Ugly, but it turns a 7-day outage into a minute.

**Do not** "fix" this by removing the purge — the purge exists because Athena CTAS refuses a
non-empty `external_location` (`HIVE_PATH_ALREADY_EXISTS`). The location has to be empty *or*
new; option 1 makes it new.

---

### Sub-PRs

**PR-042.1 — Build beside, then swap.** Option 1 above (blue/green), split out so the swap
mechanism is reviewed without the cleanup riding along. Two things to get right that the
options list does not spell out:
- `external_location` is a hardcoded literal in all seven SQL files and `purge_and_load`
  parses it back out with `_EXTERNAL_LOCATION_RE`. Whatever replaces it must keep the SQL
  file as the single source of truth for table name and location — that property is *why*
  the Lambda parses the file instead of duplicating config in Terraform.
- The three partitioned tables register partitions at CTAS time. **Verify the partitions
  resolve against the new location after the swap** — a location change on a partitioned
  table does not necessarily move its partition locations, and a table that reads empty
  after a "successful" swap is the failure mode to look for.
**Acceptance — this is the whole PR:** force a CTAS failure on one table and show the
published table still returning its previous row count.

> **PR-042.1 outcome.** Built as designed, with one deviation and one hazard worth naming.
>
> **The shape.** The Lambda grew two actions and the Map grew a state:
> `PrepareGold → RunCTAS → PromoteGold`. `prepare` rewrites the file's CREATE to build
> `<table>__stg_<run>` at `gold/<name>/run=<run>/` and touches nothing published; `promote`
> runs only after Athena succeeded and swaps the catalog with **one `glue:UpdateTable`**.
> The SQL file stays the single source of truth — both staging names are *derived* from it,
> not configured anywhere. The rendered ASL was checked with
> `aws stepfunctions validate-state-machine-definition`: `OK`.
>
> **Partitions are updated, not dropped and recreated.** `BatchUpdatePartition` for values
> the new generation shares, create for new ones, delete for ones it no longer has — in that
> order. A delete-then-create passes through a state where the table has no partitions at
> all, which is the "successful swap, empty table" failure this section warns about.
> Glue's batch APIs report per-item failures in the *response*, not as an exception, so
> those are checked and raised: ignoring them is how a swap reports success while leaving
> the table pointing half at one generation and half at another.
>
> **The deviation.** The roadmap suggested `run=<execution-id>` under the table's prefix,
> which is what was built — but it is worth writing down that this makes the staging
> location a CHILD of the location the published table currently points at. Athena reads a
> location recursively, so between the first CTAS finishing and its promote, a query on the
> old table would see the old files *and* the new ones and double-count. The window is
> seconds, it closes at promote, **it happens once ever** (afterwards the table points at a
> specific generation, not the parent), and Gold has no consumer today — which this section
> already names as why fixing B now is cheap. Staging outside the table's prefix would avoid
> it at the cost of a layout where a table's data does not live under the table's prefix.
>
> **The acceptance criterion, runnable in prod in under a minute** without breaking anything:
> invoke the Lambda alone with `{"action":"prepare", ...}` for one table and then simply do
> not run the CTAS — which is precisely the state a failed run leaves. Then query the
> published table: it still returns its previous rows. Against the pre-042.1 Lambda the same
> two steps leave the table dropped and its Parquet deleted.
>
> ### What the plan really said, measured at apply time (2026-09-20)
>
> The verification line in the commit claims `0 add, 3 change, 0 destroy`. **The real plan
> is 12 changes**, and the gap is not drift — it is two things that line was measured
> without:
>
> - **The seven `aws_s3_object.gold_sql` objects.** The same commit added a 14-line header
>   note to every `.sql` file, and those objects carry `etag = filemd5(...)`, so they were
>   always going to appear. `14 insertions, 0 deletions` each — header only, no CTAS body
>   touched, verified before applying.
> - **`extractor_lambda` + its `aws_s3_object.lambda_package`.** `lambda_package.zip` ships
>   **the whole `loteria/` package** — all 24 entries, `loteria/gold/purge_and_load.py`
>   among them. Rewriting the gold module therefore changes the extractor's
>   `source_code_hash` even though the extractor never imports it. Structural and harmless,
>   but it means *every* PR that touches *any* module under `src/loteria/` redeploys the
>   extractor. Worth knowing before reading it as a surprise.
>
> **Lesson, the same one PR-019 already paid for in the other direction:** a plan quoted in
> a commit message is a measurement of the tree at the moment it was taken, not a promise
> about the tree that gets merged. Re-measure at apply time and reconcile every line — the
> point is not the count, it is that nothing unexplained is in there.
>
> **Also stripped out of this apply, deliberately:** `make build` marked
> `aws_lambda_layer_version.loteria_deps` for replacement (`1 add, 1 destroy`) plus its S3
> object. Cause: one floating transitive, `idna 3.19 -> 3.20` — every other package in the
> layer was byte-identical. The deployed zip was restored over the rebuilt one
> (`md5 d786e490aa9dba1ea6d5223b5c5bee6a`, 942 417 bytes, matching the live `etag` and
> `source_code_size` exactly) so the apply carried 042.1 and nothing else. It is deferred,
> not avoided — it returns on the next `make build`. See **PR-046**.
>
> ### Applied 2026-09-21 01:02 UTC — and verified, which is the part that counts
>
> Plan applied exactly as reconciled: **12 changed, 0 destroyed**. Live afterwards: the
> Lambda at `2026-09-21T01:02:19Z`, the Map reading `PrepareGold → RunCTAS → PromoteGold →
> END`, and the policy carrying `SwapGoldTable` beside `ReadGoldSqlAndData` and
> `EmptyGoldPrefix`.
>
> **The acceptance criterion was run, and `StatusCode: 200` is not it.** A Lambda that
> raises also returns 200, with `FunctionError` beside it — the invocation succeeding says
> nothing about whether anything published survived. What was actually checked, on
> `gold_draw_summary`, after `prepare` and *without* running the CTAS:
>
> | Evidence | Result |
> |---|---|
> | `prepare` response | staging `gold_draw_summary__stg_manual_test_042` at `run=manual_test_042/` · `publishedLocation` unchanged · **`objectsDeleted: 0`** |
> | `glue get-table gold_draw_summary` | exists · `Location` still `gold/draw_summary/` · `UpdateTime` still 2026-09-17, the last weekly run |
> | `glue get-table <staging>` | `EntityNotFoundException` — `prepare` registers nothing |
> | `s3 ls gold/draw_summary/ --recursive` | 1 object, 4 731 bytes, written 2026-09-17 — untouched |
> | `SELECT count(*)` | **116**, matching Silver's 116 sorteos |
>
> Against the pre-042.1 Lambda those same two steps left the table dropped and that Parquet
> deleted. Note the run id is sanitised on the way in (`manual-test-042` →
> `manual_test_042`) — hyphens are not legal in a table name, and the staging prefix follows
> the table so the two can never disagree. Nothing needed cleaning up afterwards: `prepare`
> created no S3 objects, only a name.
>
> **Still unexercised in prod: `promote`.** Everything above proves the *failure* path —
> that a run dying before the CTAS changes nothing. The swap itself, and specifically the
> partition handling on the three partitioned tables, has so far only been exercised by
> tests. The first real proof is the Thursday run (2026-09-24), and that is the one to
> watch: a table that reads empty after a "successful" swap is the failure mode this
> sub-PR names, and it is invisible until someone counts rows.

**PR-042.2 — Retire old generations.** Keep the live generation plus one, so the rollback
is "re-point the catalog at the previous generation" — write that command in the runbook.
The deletion is its **own** Step Functions state, running **after** the swap, allowed to
fail without failing the run: a leaked generation costs cents, while a delete that runs
before the swap is precisely the defect 8B exists to remove. Alarm on repeated failure
instead of blocking.

> **Amended 2026-09-27 — this sub-PR starts with arrears, and one of them is a design
> input, not a chore.** Cleaning up after 042.1's four attempts of 2026-09-24 established
> three things the scope above did not anticipate:
>
> **1. The failed runs leaked on both sides, and only one side could be swept by hand.**
> Nine orphaned `<table>__stg_<run>` entries were left in `lottery_santalucia_db` by the
> three failures — none of them pointing at the live prefix. They were deleted on
> 2026-09-27 with `aws glue delete-table`. Their **S3 prefixes could not be**: three dead
> generations (`recovery_415_norender_1790294279`, `post_apply_1790298383`,
> `verify_alter_1790300025`, 16 objects) are still on disk. Which brings us to:
>
> **2. Only two principals on earth can delete them, and the Lambda has no action that
> will.** PR-002's `Phase0DenyDeleteExceptRoot` exempts exactly account root and
> `lottery-gold-purge-role-prod`; an `AdministratorAccess` user is denied, because an
> explicit bucket-policy `Deny` is not something an IAM allow can outvote. And
> `purge_and_load.py` exposes only `prepare` and `promote` — `_empty_prefix` survives as a
> helper that nothing calls. **So the leaked bytes are not cleanable until 042.2 exists.**
> That is not an argument for a manual workaround; it is the confirmation that the retention
> mechanism is the fix, and 042.2's first job is to collect the mess 042.1 made. Do not
> widen the Deny's exemption list to sweep it by hand — the guardrail is working exactly as
> designed, and the exempted role is the one the new state will run as.
>
> **3. "Keep live plus one" has no second generation to keep, and a fourth thing on disk
> the rule cannot see.** Under each table there is also the **pre-042 flat layout** — a
> bare Parquet at the table root for the four unpartitioned tables, `year=*/` prefixes for
> the three partitioned ones, all dated 2026-09-17. That is the last generation that was
> *published and good* before blue/green existed, and it is the only real rollback target
> today, since every other non-live generation came from a run that failed. It does not
> match `run=*`, so a retention rule written against that pattern will neither keep it
> deliberately nor collect it — it will simply never mention it. **Decide explicitly and
> write the decision down:** either adopt it as generation zero, or retire it once the
> first two `run=` generations exist to rollback between. Silently ignoring it is how a
> prefix lives forever.

> **PR-042.2 outcome (2026-09-27).** Built as scoped, plus one deviation, one thing the scope
> never specified that turned out to be the whole safety argument, and a set of arrears.
>
> **The shape.** A third action, `retire`, and two states after the swap:
> `PromoteGold → RetireGold → (Catch) GoldRetentionSkipped`. It deletes the generations
> behind the live one, keeping `gold_keep_previous_generations` (default 1) more. **No IAM
> change was needed** — the gold-purge role's `s3:DeleteObject*` on `gold/*` and its
> `glue:DeleteTable` already cover it, because this action's blast radius is a strict subset
> of what `prepare` has had since 042.1. Runbook
> `docs/runbooks/PR-042.2-retire-generations.md`; rendered ASL validated `OK`.
>
> **What "oldest" means, which the scope never said.** Ranking is by the newest object mtime
> under each `run=` prefix — **not** by the run slug. A scheduled execution is named by two
> UUIDs, so slugs carry no chronological order at all; sorting them would retire generations
> in effectively random order and could keep two dead ones while deleting the only good
> rollback target. Ties break on the name, purely so the choice is reproducible.
>
> **The live generation is re-read from the catalog, never taken from the payload.**
> `promote` returns that location one state earlier and the obvious implementation reuses it
> — then one reordering of states, or one retry replaying a stale payload, aims the delete at
> whatever the payload says. `glue:GetTable` is the only source that cannot go stale. The
> test that carries this is the one where the live generation is the **oldest** thing on
> disk, which is exactly what a table looks like after someone rolls back: a rank-only guard
> would delete the generation the operator had just chosen.
>
> **Deviation: the alarm fires on the FIRST failure.** The scope above says "alarm on
> repeated failure". With one run a week, "repeated" means a second Thursday with no signal,
> and CloudWatch caps an alarm's evaluation window at seven days regardless — the same cap
> that took alarm 2 from eight days to seven. "Instead of blocking" is kept exactly: the run
> is not failed, an email is sent.
>
> **It could not be a service metric, and that is the interesting part.** Because
> `RetireGold` swallows its own failures by design, the execution reports SUCCEEDED and
> `ExecutionsFailed` stays at zero — the failure is invisible to every metric the
> observability module had. The alarm greps a literal token in the Lambda's log instead,
> which makes that log line an interface: reword it and the alarm silently stops firing
> forever. A test asserts the constant and the `.tf` pattern match, because PR-033.2 already
> cost this project one monitor that quietly disabled itself.
>
> **The arrears, and the flat layout: both decided as the note above asked.** The nine
> orphaned `__stg_` entries were swept on 2026-09-27 (20 tables → 11); the three dead
> generations they belonged to were *not cleanable by hand at all*, for the reasons that
> note sets out, and they are collected by this PR's first run instead. On the pre-042 flat
> layout the decision is **keep it, for now**: it is the only rollback target that did not
> come from a failed run, `retire` cannot see it by construction, and it is surfaced in the
> action's return value as `flatLayoutPresent` so it stays mentioned. Retire it by hand
> once two healthy `run=` generations exist — i.e. after the second successful run following
> the apply, when the rollback target is one the new mechanism built.

> **Verified in prod, 2026-09-27.** Execution `verify-042-2-1790534766`, SUCCEEDED in
> 8m31s — and unlike 042.1, this one got its run *before* the row was flipped.
>
> **The prediction was written down first, which is the only reason the result means
> anything.** Before launching: 19 `run=` prefixes across the 7 tables, 12 to be retired,
> 14 to remain, 2 per table, flat layout untouched. After: **14, two per table, and the
> flat-layout counts (1,1,1,1,3,3,3) byte-identical to the baseline.** The three dead
> generations of 09-24 — the ones no principal could delete by hand — are gone.
>
> **The kept generation is `verify_partitions_1790301220` on all seven tables**, which is
> the last *known-good* one rather than one of the failures. That is the mtime ranking doing
> the job the slug ordering could not have: the three dead generations sort by name in an
> order that has nothing to do with time, and a name-ranked retention could have kept a
> failed run's output as the sole rollback target.
>
> **`gold_geo_winnings`' three partitions stayed aligned with its table** on the new
> generation — the exact failure mode PR-042.4 produced on 09-24 (table repointed,
> partitions behind) did not recur. All seven tables non-empty: 1 object each for the
> unpartitioned, 3 for the partitioned.
>
> **`GOLD_RETENTION_FAILED` absent from the log, alarm `OK`.** This is the check that is easy
> to skip and is the whole point: `RetireGold` is designed never to fail the run, so a green
> execution says nothing about whether it worked.
>
> `gold/` went from 42 objects / 1.61 MB to **39 / 1.01 MB**, and the shape is now
> explainable in one line: 13 live + 13 rollback + 13 pre-042 flat layout.
>
> **8B is closed.** Fault B — both halves, each verified by a real production run rather
> than by a green plan.


## PR-042.3 — The swap could not alter the table it was built to alter (unplanned; 2026-09-24)

Not a roadmap item — PR-042.1's missing grant, found on the first run that ever reached its
swap. Numbered `.3` because `.2` is a planned item (retire generations), not because it comes
after it. Runbook: `docs/runbooks/PR-042.3-gold-purge-alter-grant.md`.

```
AccessDeniedException: Insufficient Lake Formation permission(s):
Required Alter on gold_winning_number_frequency
```

**PR-042.1 changed the Lambda's job and left its grant describing the old one.** Before it,
the gold-purge Lambda dropped each published table so a CTAS could rebuild it in place, and
`DESCRIBE` + `DROP` was exactly right. PR-042.1 replaced that with a blue-green swap that
repoints the published table with `glue.update_table` — which Lake Formation governs with
**`ALTER`, on the table**. The PR touched `modules/iam` and `modules/orchestration` and
stopped there.

**The permission that looked like it was already there.** The role does hold `ALTER`, at the
*database* level — which authorises altering the database, not the tables inside it. Two
grants, same word, different resource. That database grant is also **not in Terraform
state**: it was made out of band, so no plan would ever have shown the gap.

### Why five weeks of green runs hid it

The 2026-09-17 run was the last under the old design — the `gold_*` tables carry
`CreateTime == UpdateTime` and `CreatedBy = sfn-lottery-execution-role`, i.e. created, never
altered. PR-042.1 applied on 09-21; the 09-24 scheduled run died at the extractor in the
scrape.do outage and never reached gold. **The swap has never completed a production run**,
and both of its defects — PR-031.3's `ParamValidationError` and this one — sat in that same
unexercised path. They surfaced an hour apart only because the scraper outage forced two
manual runs in one evening.

**`.1`'s tracker row said "applied + verified".** It was applied. Nothing had verified it.
Corrected above, because that word is what made the gap invisible.

### The pattern, three times in one evening

PR-031.2 (Cloudflare's tolerance for headless rendering), PR-031.3 (Glue's table schema) and
this one are the same shape: a contract with something outside this repo, treated as settled.
The repo's own code was correct in all three. The actionable version: **a change to what code
DOES is a change to what it must be PERMITTED to do** — grants belong in a change's blast
radius alongside the modules it edits.

## PR-042.4 — `BatchUpdatePartition` is authorised against `UpdatePartition` (unplanned; 2026-09-24)

PR-042.1's third defect, one run after PR-042.3. Runbook:
`docs/runbooks/PR-042.4-partition-iam-actions.md`.

```
not authorized to perform: glue:UpdatePartition on resource: ...:catalog
because no identity-based policy allows the glue:UpdatePartition action
```

The policy already listed `glue:BatchUpdatePartition`, and the code calls
`batch_update_partition`. **Glue authorises the Batch APIs per item, against the SINGULAR
action.** The SFN role has carried `glue:CreatePartition` + `glue:UpdatePartition` since
PR-009 — a working example fifteen lines away in the same file, which is part of why the gap
survived review.

**Two permission systems, two separate failures, one operation.** PR-042.3's note said its
Lake Formation `ALTER` "also covers the partition moves" — true of Lake Formation, and only
of Lake Formation. IAM is an independent gate on the same call and was never checked. When an
`AccessDenied` names an action, read *which system* said it: `Insufficient Lake Formation
permission(s)` and `no identity-based policy allows` come from different services, and fixing
one tells you nothing about the other.

### The first failure that mutated state

The two before it died before touching anything; this one died *between* the halves of the
swap. Three unpartitioned tables (`draw_summary`, `terminations`,
`winning_number_frequency`) swapped cleanly because `_move_partitions` is a no-op for them.
**`gold_geo_winnings` is half-swapped** — table repointed at the new `run=` prefix, its three
`year=` partitions still on the old one. Not corrupt and not unreadable: Athena resolves a
partitioned table through its partitions, so it serves the 2026-09-17 generation, stale but
internally consistent, with the data intact on disk. The real defect is across tables —
`gold_draw_summary` has sorteo 415 and `gold_geo_winnings` does not. **The next successful
run repairs it**; no hand-editing of the catalog.

> **Confirmed 2026-09-27.** It did, and nobody touched the catalog to make it happen. The
> run after the IAM fix (`verify-partitions-1790301220`, SUCCEEDED 2026-09-24 22:53 -03)
> put all seven tables on one generation and left `gold_geo_winnings`' three `year=`
> partitions on the same `run=` prefix as its table. Re-read three days later: still
> aligned, all seven non-empty. **This is the run PR-042.1 was always missing** — the
> prediction that a half-swap self-heals is now a measurement, and the "applied, not
> verified" row it was marked with for three days is finally true in the other direction.

### What PR-042.1 actually needed

| | Gate | Fix |
|---|---|---|
| PR-031.3 | botocore request validation | allowlist `TableInput`'s fields |
| PR-042.3 | Lake Formation | `ALTER` on the tables |
| PR-042.4 | IAM | the singular partition actions |

The swap's *code* has been right since 2026-09-20. Everything that broke sat in what the code
was **permitted** to do, and none of it was visible without executing the path. **A feature
that changes which AWS APIs get called is not reviewable from its own diff.** It needs one
real run — and `.1` was marked "applied + verified" without ever getting one.

## PR-043 — Incremental Gold instead of a full weekly rebuild
**Fault C.**

**The defect.** Every Thursday all 7 gold tables are rebuilt from the entire history to
incorporate **one** new sorteo. `01_gold_draw_summary.sql` scans all of
`silver_sorteos_sorteos ⋈ silver_premios_premios` to produce a table whose grain is
`numero_sorteo` — 111 of whose ~112 rows are byte-identical to last week's.

**Why it matters even though it is cheap today.**
- The work scales with **history**, not with **arrivals**. Cost and runtime grow every week
  while the input never does. At ~117k rows it is a rounding error, and that is the trap:
  nothing will signal the moment it stops being one.
- **It compounds fault B.** The longer the rebuild, the longer each table sits empty.
- Athena bills scanned bytes; a full re-scan of Silver ×7 every week is the single largest
  recurring query cost in the project, and it buys one sorteo's worth of new information.
- It is the thing a reviewer will ask about. "Why do you recompute 2024 every week?" has no
  good answer, and the honest one ("it was cheap") reads as not having thought about it.

**Recommendations — the 7 tables are not one problem, they are three:**

| Group | Tables | What to do |
|-------|--------|------------|
| **Already partitioned by `year`** | `gold_geo_winnings`, `gold_vendor_leaderboard`, `gold_time_series` | The cheapest real win. Rebuild **only the current year's partition**: `INSERT INTO` after deleting that one partition, with the `SELECT` filtered by `WHERE year = <current>`. Prior years are immutable — a sorteo never changes after it is drawn — so re-deriving them is pure waste. |
| **Append-only grain** | `gold_draw_summary` (one row per `numero_sorteo`) | The grain matches the arrival unit exactly. `INSERT INTO ... WHERE numero_sorteo NOT IN (SELECT numero_sorteo FROM gold_draw_summary)` appends just the new draws and is naturally idempotent. |
| **Global aggregates** | `gold_winning_number_frequency`, `gold_terminations`, `gold_letters_distribution` | Every row genuinely depends on the whole history (they are frequency counts). Full rebuild is *correct* here. Keep it — but write the decision down in the SQL file's header so it reads as a choice, not an oversight. These three are also small enough that PR-042's swap makes them safe. |

**Sequencing note:** this PR is much easier **after** PR-042. Option 2 there (`INSERT INTO`
a persistent table) is the same mechanism this PR needs, so doing B first means C is mostly
SQL. Doing C first means writing the incremental logic twice.

**Prompt sketch (do not run until PR-042 lands):**
```
For the four incremental tables, change sql/gold/*.sql from `DROP + CTAS` to:
  - a one-time committed CREATE TABLE (DDL only, no SELECT) under sql/gold/ddl/
  - a per-run INSERT INTO with the year/sorteo filter
Then teach src/loteria/gold/purge_and_load.py the two modes (full vs incremental) and mark
which mode each file uses in a header comment the Lambda parses — same pattern it already
uses to parse external_location and the table name, so the SQL file stays the one source
of truth.
```

---

### Sub-PRs

**PR-043.1 — Measure first, in the style of PR-020.** No behaviour change. Pull bytes
scanned, runtime and cost per CTAS from the `lottery-wg` query history, and project them at
2× and 10× the current Silver. Verify the three-group classification above against each
file's `GROUP BY` rather than against its name. Deliverable:
`docs/runbooks/PR-043-gold-incremental-spike.md`. **"Keep the full rebuild" is a valid
verdict per table** — if the machinery costs more complexity than it saves, say so with the
numbers and do not build it.

> **Scope cut 2026-09-23: 043.1 stays on the path; 043.2 and 043.3 move to Open later (L8).**
> Fault C is a cost defect, and this section already says it is "a rounding error" today.
> The spike is what carries the value — it turns "it was cheap" into a number, and it is
> explicitly allowed to conclude that the full rebuild should stay. The two sub-PRs below
> are kept in place, unedited, because L8 points at them: when the numbers say it is time,
> the plan is already written. **043.2's collision with 042's generations is the part not to
> lose** — whoever picks this up later must resolve it in writing before touching SQL.

> **PR-043.1 outcome (2026-09-27). Verdict: keep the full rebuild, all seven tables.** The
> spike is the one PR in Phase 8 that needed no pipeline run — Athena had already recorded
> everything, in the `lottery-wg` query history.
>
> **The decisive fact is not "it is cheap", it is the 10 MiB floor.** The seven CTAS scan
> **4.84 MiB** per run (1.86× the whole Silver layer, because Parquet column projection
> already does most of what an incremental rewrite is for). Athena bills a **10 MiB minimum
> per query**, so all seven bill the minimum: **$0.00037 per run, $0.019 a year — and
> $0.019 a year at 10× Silver too.** Bytes saved are not dollars saved at any volume this
> project reaches by waiting. Worse, **the rewrite would likely cost more**: every statement
> carries its own floor, and 043.2's plan needs an `INSERT INTO` *plus* the idempotency read
> against the target it mandates — two minimum-billed queries where there was one.
>
> **The growth is real, and quantified: +36.6 KB scanned per draw**, monotone across four
> consecutive weekly runs (2026-08-27 → 09-17), deltas agreeing to within 1% against a
> constant one-draw input. Fault C's core observation is correct; it is a design observation,
> not a cost defect.
>
> **The performance argument inverts.** `BuildGold` took **179 s** in the 2026-09-27 run, of
> which Athena executing is **16.3 s — 9.1%**. The rest is 7 Map iterations × (3 Lambda
> invocations + queue/planning) at `MaxConcurrency 3`. An incremental rebuild optimises the
> 9% and leaves the 91%; per-query times showed no trend at all while bytes grew 2.3%.
>
> **Two of fault C's four arguments are retired.** "It compounds fault B" died with PR-042 —
> nothing is empty during a build-beside-and-swap. "The single largest recurring query cost
> in the project" was never checked and is false: at $0.019/year the largest recurring
> compute cost is the DQ gate's start-up (L7). What survives is "a reviewer will ask about
> it" — and the runbook is now the answer.
>
> **Classification verified against `GROUP BY`, not names** — all seven land in the group the
> roadmap assigned. **One correction:** "already partitioned by `year`" describes the
> *output*; those three still scan all of Silver every week (+6,102 / +5,298 / +4,410 bytes
> per draw), because `partitioned_by` prunes nothing on the read side. Also found:
> `gold_terminations` and `gold_winning_number_frequency` scan **byte-identical** amounts in
> every run (same single column of `silver_premios_premios`) — recorded so nobody "optimises"
> 0.8 MiB of a 10 MiB minimum.
>
> **Tripwires instead of a feeling** (runbook §8): `gold_draw_summary` scanning > 10 MiB
> (~9.5× Silver, ~23 years organically), `BuildGold` wall clock > 10 min or any single CTAS
> > 60 s, or a deliberate scope change. **That last one is the only plausible trigger** — 10×
> Silver by waiting is ~24 years; 10× by backfilling history or adding a second lottery is a
> normal decision. **Limitation worth keeping:** Athena's query history is not archived, so
> any re-measurement must be taken within ~45 days of the runs it describes.
>
> Docs-only: no SQL, Terraform or Python touched, so no apply and no test-count change.
> Deliberately **no** measurement script — it would be code with one caller. Runbook:
> `docs/runbooks/PR-043-gold-incremental-spike.md`.

**PR-043.2 — The four incremental tables.** Only what 043.1 recommends. Two requirements
the prompt sketch above leaves implicit:
- **Idempotency comes from querying the target**, not from assuming the run is the first:
  `MAX(numero_sorteo)`, or the set of years present. Mirror the transformer's own
  `list_processed_sorteos_in_partitioned_bucket` check.
- **This collides with 042's generations, and the collision must be resolved in writing.**
  `INSERT INTO` a published generation writes into live data. Either the generation becomes
  copy-then-append, or these four tables opt out of the generation mechanism with a stated
  reason. Hand-waving it reintroduces the exact defect 8B just fixed.
Keep a `make` target that forces a full rebuild of any table — incremental pipelines drift,
and it is also the recovery path when 042.2 deletes a generation you turn out to need.

**PR-043.3 — Decide the three global aggregates.** Mostly writing: put the decision and its
numbers in each SQL file's header so the full rebuild reads as a choice. If the spike
instead recommends sourcing them from `gold_draw_summary` rather than from
`silver_premios`, that is the implementation. If anyone proposes a running-count merge, a
monthly from-scratch reconciliation **and** a test comparing incremental against full are
mandatory, not optional.


## PR-044 — `quarantine/` for rows the parser rejects
**Fault E.**

**The defect.** When the parser meets something it does not understand, it logs a warning and
moves on — `logger.warning("Skipping file with unexpected structure", ...)` in the
transformer, and the equivalent per-row skips in `src/loteria/parser/parser.py`. The row is
gone. Nothing records what it was, why it was dropped, or which sorteo it came from, and
nothing counts how many were dropped in a run.

**Why it matters.**
- **Silent data loss is the worst failure mode a pipeline has**, because every downstream
  number still looks plausible. A gold `total_premios` that is short by four rows is not
  distinguishable from a draw that had four fewer prizes.
- **PR-033 makes this sharper, not softer.** Once the DQ gate is wired, the suites will say
  *that* Silver is wrong. Without a quarantine there is nowhere to look to find out *what*
  was wrong — the offending input was discarded before it reached the layer being validated.
- The scraper outage of 2026-08 (PR-031.1) was exactly this class of problem one stage
  earlier: the site changed, a selector silently matched nothing, and the failure surfaced as
  absence rather than as an error. The lesson generalizes — absence must be recorded.

**What to build:**
```
1. A quarantine writer in src/loteria/common/ (or loteria/parser/): given the raw line/block,
   a machine-readable reason code, the sorteo number and the correlation_id, write to
   s3://<partitioned>/quarantine/dataset=<sorteos|premios>/year=<YYYY>/sorteo=<NNNN>/
   as Parquet (not .txt — it has to be queryable).
2. Replace the silent skips in parser.py and transformer.py with calls to it. The row is
   still skipped; it is now also kept.
3. Emit a CloudWatch metric `QuarantinedRows` (the PR-026 custom-metric pattern) and add a
   PR-025-style alarm: > 0 quarantined rows in a run is worth an email, because today the
   expected value is exactly zero.
4. Register the prefix as a table (crawler or CTAS) so `SELECT reason, count(*)` works in
   Athena. A quarantine nobody can query is a folder.
5. Add the reason-code vocabulary to the runbook — free-text reasons make step 4 useless.
```

**Design note:** quarantine is **not** a dead-letter queue to be replayed automatically. The
whole point is that a human reads it and decides whether the parser or the source changed.
Resist adding a reprocessing path in this PR.

---

### Sub-PRs

**PR-044.1 — Make the loss visible (no new storage).** Ship this before the quarantine
store; it is small and it produces the number the alarm needs.
`process_body` (`src/loteria/parser/parser.py:121-123`) drops unmatched lines into an
`else` that logs at **DEBUG** — Glue does not run at DEBUG, so the line vanishes, and
`premios_count` is then reported with no denominator. Return `(rows, rejects)` instead of a
bare list, log each drop at **INFO** with the truncated line and a reason code, and emit
`lines_total` / `lines_parsed` / `lines_rejected` per run.
**Alarm on the rate, not the count.** The section above assumes the expected value is
exactly zero; run the parser over the whole archived `raw/` corpus first and find out. A
draw with a couple of odd footer lines is normal, and an alarm that fires every Thursday is
the canary-that-always-skips failure from PR-031 wearing a third hat. **Acceptance:** the
measured baseline across all archived draws is in the PR description, and the threshold is
derived from it — not guessed.

> **PR-044.1 outcome (2026-09-27). The measurement overturned the premise, which is exactly
> what it was for.**
>
> The section above says "the expected value is exactly zero" and asks for an alarm on
> `> 0` rejected rows. Run over the **whole archived corpus — 118 draws, 145,680 body
> lines** — the parser rejects **9,465 lines, 6.50%**:
>
> | category | lines | share |
> |---|---|---|
> | premios | 124,447 | 85.42% |
> | vendedor / `NO VENDIDO` | 11,768 | 8.08% |
> | **`section_header`** (a millar heading: `CENTENARES`, `DOS MIL`, …) | **9,464** | **6.4964%** |
> | `orphan_vendor_line` | 0 | 0% |
> | **`unrecognised`** | **1** | **0.00069%** |
>
> **An alarm on total rejects would have fired every single Thursday** and been muted inside
> a month — the canary-that-always-skips failure from PR-031 wearing a third hat, which the
> prompt warned about without knowing it was already true. 6.5% of every body is *structure*,
> not loss: the headings that introduce each block of prizes.
>
> **So the vocabulary does the work the threshold was supposed to.** Three codes, and the
> split between them is the deliverable: `section_header` is expected and counted,
> `orphan_vendor_line` has never fired and is kept precisely for that reason (it is the shape
> the body takes if the site reorders its blocks), and **`unrecognised` is the signal** — one
> occurrence in the entire archive, `00CERO` in sorteo 396, a typo of a heading at the
> source. PR-044.2's alarm belongs on `unrecognised`, where "> 0 in a run" means roughly once
> every 118 draws rather than once a week.
>
> **One judgement call, recorded because it moves the number.** `_SECTION_HEADER_RE` accepts
> `\d*MIL`, which absorbs the archive's single typo'd `000MIL` as a heading. Structurally it
> is one. A stricter `00MIL` would make it a second `unrecognised` and double the baseline
> from 1 to 2 — that is how small this number is, and why the choice is written down rather
> than left implicit in a regex.
>
> **Mechanics:** `process_body` returns `(rows, rejects)`; each reject is
> `{line, reason, position}`, line truncated to 120 chars. Rejects are logged at **INFO** —
> DEBUG is what made this invisible in Glue in the first place, and WARNING would cry wolf
> 9,464 times per archive. The per-run log now carries `lines_total` / `lines_parsed` /
> `lines_rejected` plus a count per reason: the denominator `premios_count` never had. A
> rejected line still never fails the run.
>
> **Still open, deliberately:** the transformer's file-level
> `logger.warning("Skipping file with unexpected structure")` is untouched — that is
> PR-035.1's defect C and belongs with the quarantine store in `.2`. No storage, no metric,
> no alarm in this sub-PR. 429 tests, coverage 98.99%.

> **⚠️ Deployed 2026-09-27, and NOT verified — recorded here rather than assumed, because
> assuming it is what cost PR-042.1 three days.** This applies to **both** PR-044.1 and
> PR-045.1: they ship in the same Glue artifact and neither has executed its new code path.
>
> **What happened.** The deploy landed at 20:20:57Z (confirmed by unzipping the published
> artifact, not by its timestamp: `lineage.py` present, the reject codes in `parser.py`, the
> transformer stamping). A verification run at 20:22Z then SUCCEEDED in 9m17s — and
> transformed nothing:
>
> ```
> "Scanned raw + Silver layers"   raw_files: 118, processed_sorteos: 118
> ```
>
> Every raw file already had its Silver counterpart, so **the transform loop never
> executed**. No Parquet was written, so no lineage column exists on disk; no file was
> parsed, so no reject counter ran (`lines_rejected` returns nothing from the log group).
> Silver stayed at 118/118.
>
> **Why, and it is worth knowing:** the 15:46 run that verified PR-042.2 had already scraped
> and ingested sorteo 3137 — *before* this deploy. That run consumed the one new draw that
> would have carried lineage. A pipeline that is correctly idempotent cannot be made to
> re-prove itself on demand.
>
> **It could not be forced, and the reason is a guardrail working.** Deleting one sorteo's
> Silver so the transformer rewrites it is blocked by PR-002's bucket `Deny` — the same
> `Deny` that made PR-042.2 necessary. Which is just as well: rewriting Silver by hand to
> exercise a feature is a bad idea that happened to be impossible.
>
> **What IS proven:** the deployed artifact contains both changes; `run_id` resolves from
> the environment (`"run_id": "verify-045-1-044-1-1790540548"`, matching the execution
> name), so PR-018's correlation bridge reaches the new code; and the pipeline is green
> end-to-end with both merged — no regression. PR-042.2 also retired cleanly for the
> **third consecutive run** (2 generations per table, zero `GOLD_RETENTION_FAILED`).
>
> **What verifies them: the scheduled run of Thursday 2026-10-01**, which brings sorteo 3138
> — the first draw transformed by this code. Check, in that order: the new Silver Parquet
> carries the four columns with a real `run_id`; the transform log carries `lines_total` /
> `lines_parsed` / `lines_rejected`; and **`rejected_unrecognised` is 0** — a non-zero there
> is a genuine finding, since the archive baseline is one occurrence in 118 draws.
>
> **⚠️ Correction 2026-10-03: the 2026-10-01 run verified nothing — moved to Thursday
> 2026-10-08.** Draws are on **Saturdays**; 3138 is drawn on 10-03, so it could not reach a
> Thursday-10-01 run. That run SUCCEEDED and was a correct no-op: the extractor fetched the
> listing (HTTP 200), found the newest draw was 3137 — already ingested by the 09-27 manual
> run above — and returned `file: null`; the transformer found 118/118 and wrote nothing.
> Read from the account, not assumed: 3137's Silver Parquet carries the old schema (no
> lineage columns), `quarantine/` is empty, and the gate re-validated the same 118 sorteos.
> **The rule the mistake leaves behind:** a Thursday run carries new data only if no run
> since the previous Saturday has already consumed the draw. A manual run on a Sunday
> pre-empts the next scheduled one, and schedules written against "the next Thursday" have
> to count Saturdays first.
>
> **✅ Verified 2026-10-08 — both PR-044.1 and PR-045.1, by the scheduled run** (execution
> `2417c307-…_3477d275-…a1283f3f2a4d`, 18:00:37 → 18:10:41 UTC, SUCCEEDED). The checks above,
> in order: **(1)** 3138's Silver Parquets (1 sorteo, 890 premios) carry the four columns —
> `run_id` is that execution's name, `source_key` the raw object written at 18:00:54,
> `parser_version 1`; **(2)** the log carries `lines_total 1047 / lines_parsed 967 /
> lines_rejected 80`, and all 80 are `section_header` (7.6% against the archive's 6.50%, the
> expected kind); **(3)** `rejected_unrecognised` is **0**. The gate passed with the lineage
> expectations selecting real rows for the first time. Outputs in both runbooks.


**PR-044.2 — Persist the rejects.** The quarantine writer, the reason-code vocabulary, the
catalog registration, and the `> baseline` alarm. One constraint worth stating out loud:
**a rejected line must never fail the run by itself** — the rate alarm is what escalates.
A hard failure here turns one odd footer line into a missed week of ingestion. The DQ gate
reading the quarantine count is a follow-up, deliberately not wired here.

> **PR-044.2 outcome (2026-09-27).** Built as scoped. The biggest thing in it is not the
> store.
>
> **PR-035.1's defect C is fixed here, and it was a weekly outage.** `process_header` raises
> `ValueError` on a header missing `REINTEGROS` and **nothing caught it** — the exception
> aborted the transform for every *other* raw file in the batch, before anything was
> written. One draw with an odd header took the whole week's ingestion with it. Now the file
> is quarantined and the loop continues. The two tests that pinned the old behaviour were
> rewritten to assert the opposite, which is what PR-035.1 predicted would have to happen.
>
> **The `except` is `ValueError` only, and the narrowness is the design.** A broad
> `except Exception` would also swallow an S3 failure, an OOM or a bug in the transformer —
> infrastructure problems that *should* fail loudly — and silently reclassify them as bad
> data. Quarantining a genuine bug is how a pipeline learns to lie about its own health. A
> test asserts a `RuntimeError` still propagates.
>
> **`section_header` is counted and never stored**, which PR-044.1's measurement forced:
> 6.50% of every body is millar headings, so storing them would write ~9,500 rows of
> structure per draw and bury the one row that matters.
>
> **The table is DEFINED in Terraform, not crawled** — the first in this database. PR-045.1
> established that the crawlers cannot evolve a schema (`UpdateBehavior = "LOG"`,
> `CRAWL_NEW_FOLDERS_ONLY`, partitions `InheritFromTable`), and we *define* this schema
> rather than discover it, so a crawler would add moving parts in exchange for a known
> inability to follow the very changes the table exists to record. **This is the precedent
> PR-045.2 should follow.** The Terraform column list and `QUARANTINE_COLUMNS` are two
> halves of one contract, held together by a test that reads the `.tf`.
>
> **Partition keys are `dataset`/`year`/`sorteo`, all `string`, and none of them is a
> column** — Glue rejects a table whose columns and partition keys overlap. `string` because
> a file that fails before its header parses has no year and no sorteo, and the writer emits
> the literal `unknown` rather than inventing one: the partition that says "we could not even
> tell which draw this was" is precisely the one worth keeping.
>
> **Two alarms, both log-metric filters** (PR-042.2's pattern, same reason — the failure is
> swallowed by design, so no service metric records it): `unrecognised > 0` in a run, and
> the writer failing to persist. The second matters because when it fires, Silver is still
> correct and only the *record* of the loss is gone, which puts fault E back exactly as it
> was.
>
> **No IAM change:** the Glue job role already carries `s3:PutObject` on both data buckets
> because the transformer writes Silver, so `quarantine/` sits inside a permission it had.
> **Lake Formation is the post-apply risk, not a pre-apply one** — a newly created table does
> not inherit grants, and writing to S3 needs no grant while *querying* the table does.
>
> 444 tests, coverage 98.95%. Runbook: `docs/runbooks/PR-044.2-quarantine-store.md`.

> **Applied 2026-09-27, ~20:30 UTC. The infrastructure half is verified cold; the code half
> is not.** That split is the point of applying early rather than on Thursday morning: this
> repo gets **one pipeline run a week**, and it should be spent proving the code, not
> discovering a deploy problem.
>
> **Checked read-only, against the account:**
>
> | | |
> |---|---|
> | `quarantine_rejects` | 7 columns + 3 partition keys, **identical to `QUARANTINE_COLUMNS`** |
> | alarms | 9 total, the 2 new ones in `OK` |
> | metric filters | both present, patterns matching the literal tokens |
> | Glue artifact | `quarantine.py` present, `except ValueError` in the loop |
>
> **Lake Formation turned out to need nothing, and the reason is worth keeping.** The runbook
> flagged it as the post-apply risk. `list-resources` shows the registered locations are
> `silver/`, `processed/*` and the Athena results bucket — **`quarantine/` is not registered,
> and neither is `gold/`.** So S3 access for both resolves through IAM rather than Lake
> Formation, exactly as the seven gold tables that are queried without trouble today. The
> table also carries `ALL` + `SELECT` for the creating principal. Both halves covered, and
> the reassuring part is not that a grant was added but that **quarantine ended up with the
> same shape as a layer already known to work**.
>
> **Verification is the Thursday 2026-10-01 run**, which now settles three PRs at once —
> 045.1's columns, 044.1's counters and 044.2's quarantine. The hard one is 044.2: its
> normal state is **empty**, so "no rows" is both the success case and the case where the
> writer never ran. That is why the check reads the counters in the log rather than the S3
> prefix.
>
> **Moved to Thursday 2026-10-08** (sorteo 3138) — the 10-01 run had nothing new to parse;
> see the correction under PR-044.1.
>
> **✅ Verified 2026-10-08.** The counters reached the log including the zero case —
> `rejected_total 80, rejected_unrecognised 0, quarantined 0` — which is the line that tells
> "nothing to quarantine" apart from "the writer never ran". `quarantine/` holds 0 objects,
> both quarantine alarms are `OK`, and the alerts topic's email subscription is confirmed, so
> no email meant no fault. The write path itself stays proven by the unit suite only: a clean
> draw cannot exercise it, and planting a broken one in `raw/` is ruled out (see the runbook).


## PR-045 — Lineage columns in Silver
**Fault F.**

**The defect.** Silver Parquet carries only business columns. There is no `ingested_at`, no
`run_id`, no source-file reference. PR-018 already threads a `correlation_id` through the
**logs** of every stage (extractor → transformer → gold), and `glue_zip_main.py` bridges it
into the Glue job's environment — but it never reaches the **data**.

**Why it matters.**
- When a gold table looks wrong, the first question is "which run produced these rows?" Today
  that is answered by correlating S3 object timestamps against CloudWatch by hand.
- **Reprocessing is unsafe without it.** If a sorteo ever has to be re-scraped and rewritten
  (the 2026-08 outage nearly forced this), there is no way to tell the old rows from the new
  ones after the fact.
- It is the cheapest possible moment to add this. Backfilling a column across 222 existing
  Parquet files later means rewriting all of them; adding it now means new files have it and
  a single optional backfill job handles the rest.
- It makes the PR-033 gate stronger for free: `expect_column_values_to_not_be_null` on
  `run_id` catches "something wrote Silver outside the pipeline", which nothing currently can.

**What to add:**
```
Columns on both silver datasets (sorteos + premios):
  - ingested_at   timestamp, UTC, the moment the transformer wrote the file
  - run_id        string, the PR-018 correlation_id (= the Step Function execution name)
  - source_key    string, the raw/ S3 key the row was derived from

1. Set them in src/loteria/transformer/transformer.py right before the Parquet write.
2. Add the three columns to the PR-032 suites (not-null on all three) and re-sync the
   committed JSON with `make dq-sync`.
3. The silver crawlers pick the new columns up on the next run — but confirm, because a
   schema change on an existing table is exactly the case where a crawler can create a
   second table instead of evolving the first.
4. Optional follow-up, separate PR: a one-shot backfill for the 222 existing files, writing
   a sentinel run_id like "backfill-PR-045" so pre-lineage rows are identifiable as such.
```

**Watch out:** the gold CTAS files `SELECT` explicit columns, so new Silver columns will not
leak into Gold by accident — verify that when writing this, and decide deliberately whether
`gold_draw_summary` should carry the `run_id` that built it (recommended: yes, it is the only
way to trace a gold row back to a pipeline run).

---

### Sub-PRs

**PR-045.1 — Write the columns.** The three columns above, plus `parser_version` (a
constant bumped by hand when the parse changes shape — it is what makes a reprocessing
decision answerable later). Two corrections to the prompt above, both found while auditing
it:
- **Do not make the suite expectations unconditional not-null.** The suites validate the
  whole dataset, which includes the 222 pre-lineage files, so `not_null` on `run_id` goes
  **red on day one against real data** — the fails-on-day-one trap PR-032 spent a paragraph
  avoiding. Scope the expectation to rows where the column is present, or gate it on a
  `parser_version` floor.
- **Do not backfill as part of this PR.** A backfilled `ingested_at` is a lie and a
  fabricated `run_id` is worse than a null one; NULL correctly means "written before
  lineage existed". Keep the sentinel-backfill idea as the separate PR the section already
  proposes, and decide it on its own merits.
The "watch out" above is already true and worth pinning: **no file in `sql/gold/` uses
`SELECT *`**, so new Silver columns cannot leak into Gold. Add the test that asserts it —
that is what keeps the *next* Silver column safe.

> **PR-045.1 outcome (2026-09-27).** Built as scoped. One finding changes what `.2` has to
> be, and one is a hazard that outlives this PR.
>
> **The finding, checked against the live account before any code was written: the crawler
> cannot give these columns to Athena.** Three settings compound, and each alone is
> sufficient to hide them — `SchemaChangePolicy.UpdateBehavior: LOG` (detects a schema
> change, writes a log line, alters nothing), `RecrawlPolicy: CRAWL_NEW_FOLDERS_ONLY` (never
> re-examines existing partitions) and `Partitions.AddOrUpdateBehavior: InheritFromTable` (a
> new partition is given the *table's* schema, not its files'). So the four columns land in
> every new Parquet file and `silver_sorteos_sorteos` keeps the ten columns it has today.
>
> **That is the seam, not a defect.** `.1` writes them, `.2` makes them queryable — and what
> makes `.1` useful on its own is that **the data-quality gate does not go through Athena**:
> `dq.runner` reads Parquet directly with boto3 + pandas, so the lineage expectations are
> live from the first run after the deploy, catalog or no catalog. `.2` now has a concrete,
> verified requirement instead of a vague one, and a real decision inside it: whether the
> Silver table schemas should be managed in Terraform rather than inferred by a crawler at
> all, for tables seven CTAS queries depend on.
>
> **The expectations are conditional, gated on `parser_version >= 1`.** Unconditional
> not-null would go red on day one against the 222 pre-lineage files — the fails-on-arrival
> trap PR-032 spent a paragraph avoiding. The floor is *not* "where `run_id` is not null",
> which would be circular: it would exclude exactly the rows the check exists to catch. And
> `run_id` is left **NULL** rather than filled with `"manual"` or a hostname, because a
> substituted value silently answers the question the gate is asking. Consequence, accepted
> deliberately: a hand-run transform without `CORRELATION_ID` turns the gate red. It should.
>
> **The hazard: ruff's `py312` target versus the Glue Python Shell 3.9 ceiling.**
> `common/lineage.py` ships in *both* artifacts — the 3.12 extractor Lambda and the **3.9**
> transform job. ruff wanted `dt.UTC` for the timestamp helper; that alias is 3.11+, so
> taking its advice would have passed CI, imported fine on Lambda, and raised
> `AttributeError` in the weekly Glue run. Fixed locally with a `# noqa: UP017` that carries
> its reason, plus a test asserting the alias never returns. **Not fixed systemically:**
> `pyproject.toml` has no `per-file-ignores`, so nothing stops the same suggestion being
> accepted in another Glue-imported module. The real fix is a per-file ignore for that tree
> or leaving Python Shell (**Open later L6**); rewriting the repo's lint config does not
> belong in a PR about lineage columns.
>
> **Also landed:** `TestGoldCannotInheritSilverColumnsByAccident` — the "watch out" above,
> pinned as a parametrised test over all seven `sql/gold/*.sql`, with a guard test so an
> empty glob cannot make it vacuously green. Migrated the row conditions to GX `Condition`
> objects: the string form is deprecated in GX 1.9 and **removed in 2.0**, and this repo
> pins 1.20.0 — writing a new feature against an API with an announced removal date is how a
> pinned dependency becomes unupgradable.
>
> 405 tests, coverage 98.97%. Runbook: `docs/runbooks/PR-045.1-lineage-columns.md`.

**PR-045.2 — Make lineage queryable.** A view (cheaper than an eighth gold table for what
is metadata, not analytics): one row per `(run_id, dataset)` with rows written, min/max
`ingested_at`, and the source keys. Then answer, in the runbook with real output pasted in,
the question this sub-phase exists for: *"sorteo 3134 looks wrong — which run wrote it,
from which raw file, and what else did that run write?"* as a single Athena query.

> **PR-045.2 outcome (2026-09-28).** Built as scoped, plus the decision `.1` left open and
> two defects that only exist once a schema is declared.
>
> **The Silver table schemas are now DECLARED in Terraform, imported not created.** That was
> `.1`'s open question and PR-044.2 nominated the answer. The tempting alternative —
> loosening the crawlers to `UPDATE_IN_DATABASE` + `CRAWL_EVERYTHING` — is the wrong end to
> pull: it hands the schema of the two tables seven gold CTAS read to a process that
> re-infers it weekly from whatever landed in S3. **The three settings that hid the columns
> are exactly what makes a declared schema safe**: a crawler that will not alter a table
> cannot fight the declaration, and `InheritFromTable` now stamps every new partition with
> it. The crawlers keep the job they are still good at — registering the week's partition.
> The account had already said as much: both tables' `UpdateTime` is **2025-12-14**, the day
> they were created, after nine months of weekly crawls.
>
> **The views are deliberately NOT in Terraform, and the reason is evidence, not taste.** An
> Athena view lives in Glue as a base64 blob of Athena's internal JSON, carrying the SQL
> *and* a column list that must agree with it. The views already in this account carry
> `isProtected` and `isMultiDialect` keys that the widely copied Terraform examples do not —
> that is the format drifting under anyone who hand-writes it. A table's schema is ours to
> declare; a view's encoding is Athena's. So `sql/lineage/` owns the SQL, `make
> lineage-views` runs it, and recreating a dropped view is one command.
>
> **Two views, not one, and the second reads the first.** `silver_lineage` is per
> `(dataset, run_id, year, sorteo, source_key)`; `silver_lineage_runs` is the roadmap's
> grain, built **on top of the detail view** rather than on the tables — two views over the
> same tables would be two definitions of lineage, free to drift while both look right.
>
> **Two type defects, found by declaring the schema — both invisible until now.**
> (1) `frame["run_id"] = None` leaves an all-`None` object column, and pyarrow writes that to
> Parquet as the **Null** type, not as a string. Under a declared `run_id string` that file
> is a type mismatch, so the hand-run transform `.1` explicitly accepts would not merely turn
> the gate red — it would leave a partition the gold CTAS cannot read. `quarantine` had it
> worse: **every** file written outside a run, which is exactly when someone wants to read
> one, and nothing would notice because quarantine's normal state is empty. (2) `int` was
> declared over int64 data (`parser_version`, and quarantine's `position`); Athena widens INT
> to BIGINT and supports nothing in the other direction. Both fixed, both pinned by tests
> verified to fail without the fix.
>
> **What could not be checked before the apply**, and is therefore the first post-apply step:
> the 118 existing partitions carry the old 10-column schema. Athena documents that Parquet
> uses name-based verification and that this "eliminates `HIVE_PARTITION_SCHEMA_MISMATCH`
> errors for tables with partitions in Parquet" — documented is not observed, so the runbook
> makes a five-second `SELECT run_id … WHERE sorteo = '3046'` the gate before anything else,
> with a one-revert rollback.
>
> **The question is answered with real output** (runbook §6), run against the live tables
> with the not-yet-catalogued columns substituted as typed NULLs. Today it says: one run,
> `run_id NULL`, 118 sorteos, 124,447 premios rows — *everything in Silver predates lineage*,
> which is the truthful answer and a good demonstration that the view is not inventing one.
> Both queries scan **0 bytes**. 463 tests (444 → 463), coverage 98.96%. Runbook:
> `docs/runbooks/PR-045.2-lineage-queryable.md`.
>
> **Applied 2026-10-04 (owner), after #79 merged.** In the runbook's order:
>
> 1. Both `terraform import`s, then the plan: **`0 to add, 3 to change, 0 to destroy`** —
>    the two Silver tables (+4 columns each, the frozen crawler statistics dropped) and
>    `quarantine_rejects` (`position` / `parser_version` `int → bigint`, §5). No layer churn,
>    because no `make build` ran first.
> 2. Three diffs the runbook did not predict, each checked against `modules/catalog` and
>    harmless: `classification` and `partition_filtering.enabled` leave
>    **`storage_descriptor.parameters`** — they are the crawler's duplicate copy; both stay
>    declared on the *table's* `parameters`, which is where Athena reads partition filtering;
>    `ser_de_info` gains `name = "parquet"` (a label — `serialization_library` and its
>    parameters are unchanged, so the runbook's STOP rule does not apply); and
>    `number_of_buckets` goes `-1 → null`, not `0` — all three mean "not bucketed".
> 3. `make deploy` — the Glue zip at `2026-10-04T01:15Z` carries the `string` casts.
> 4. Gate: `SELECT numero_sorteo, run_id … WHERE sorteo = '3046'` → **one row, `run_id`
>    NULL, 0.09 KB scanned**, no `HIVE_PARTITION_SCHEMA_MISMATCH`. The old 10-column
>    partitions read cleanly under the 14-column table.
> 5. `make lineage-views` → both views exist. `silver_lineage_runs` returns **one run,
>    `run_id` NULL: premios 124,447 rows / 118 sorteos, sorteos 118 / 118** — identical to
>    the pre-apply `WITH` output above, which is the proof the import lost nothing.
>
> Catalog after: 14 and 11 columns, 118 partitions on each Silver table, 12 tables + 2 views.
>
> **✅ Verified 2026-10-08** (sorteo 3138 — the 10-01 run was a no-op, see PR-044.1's
> correction). `silver_lineage_runs` returned exactly the prediction, **two runs per
> dataset**: the NULL one above, unchanged (premios 124,447 / 118, sorteos 118 / 118), and the
> scheduled execution `2417c307-…_3477d275-…a1283f3f2a4d` with 1 sorteo and 890 premios.
> `silver_lineage WHERE sorteo = '3138'` names that run and its raw file. 119 partitions on
> each Silver table — the crawler added 3138's under the Terraform-declared schema — and Gold
> rebuilt through 3138. Output pasted in the runbook, §7.


## PR-046 — Pin the transitive dependencies so `make build` is reproducible
**Found at PR-042.1's apply, 2026-09-20. Not an audit fault — a build defect.**

**The defect.** `requirements/extractor.txt` pins its two direct dependencies
(`beautifulsoup4==4.13.4`, `requests==2.32.4`) and **nothing else**. The seven transitive
packages that actually land in the layer — `certifi`, `charset_normalizer`, `idna`,
`soupsieve`, `typing_extensions`, `urllib3` — float. `requirements/glue.txt` and
`requirements/dq.txt` have the same shape.

**Why it matters, concretely.** `make build` must run before any `plan`, because
`filemd5`/`filebase64sha256` read the zips at plan time (PR-019). So every plan in this repo
is taken against a layer that was resolved *that day*. On 2026-09-20 that meant PyPI's
`idna 3.20` silently replaced `3.19`, `aws_lambda_layer_version` was marked **for
replacement**, and PR-042.1's plan arrived as `1 add, 13 change, 1 destroy` instead of
`0 add, 12 change, 0 destroy`. The unrelated change was larger and scarier-looking than the
reviewed one.

Three costs, in order of how much they hurt:
1. **It buries the PR's real diff.** A reviewer reconciling a plan has to separate the
   change under review from build noise, every single time. That is exactly the failure
   mode PR-023 already recorded when `make build` churn masked its own plan, now with a
   second and more persistent cause.
2. **It ships untested code.** A patch bump nobody chose, nobody read and no test covered
   rides into prod attached to an unrelated apply. `idna` is low-risk; the mechanism is not.
3. **A build is not reproducible.** Rebuilding last month's commit does not reproduce last
   month's artifact, so "is the deployed zip current?" stops being answerable by hash —
   which is the check PR-019 established and PR-041.1 depended on.

**The fix.** Compile a fully-pinned lock per runtime (`pip-compile` / `uv pip compile`,
hashes included) and have the build scripts install from the lock, keeping the hand-written
`.txt` as the input. Then a layer hash changes only when someone deliberately recompiles.

**Sequencing.** Do it **after** PR-042.1 is applied and verified, not before — landing it
first would put a new layer into the very apply this PR exists to keep clean. The first
recompile legitimately bumps the layer; that is its own plan, reviewed on its own.

**Acceptance:** `make build` run twice on different days produces byte-identical zips, and
a `plan` immediately after a `build` shows **no** layer diff.

> **Owed from 2026-09-20:** the rebuilt layer carrying `idna 3.20` was set aside rather than
> applied, and the deployed `idna 3.19` zip was restored in its place. That bump is still
> owed — it should land as the first recompile under this PR, not as a stray.

### Outcome — one lock, and the other two files deliberately left alone

**Scope, decided 2026-09-22.** The fix above says "a lock per runtime", but only **one**
build script pip-installs anything: `build_lambda_layer.sh`. The other two files are not
the same defect wearing a different hat, and locking them would have been cargo cult:

| file | who installs it | what PR-046 did |
|---|---|---|
| `extractor.txt` | `build_lambda_layer.sh`, at build time | **locked** — `extractor.lock`, fully pinned with hashes |
| `glue.txt` | nobody — the Glue Python Shell runtime already ships pandas/pyarrow/boto3, and the transformer zip vendors nothing | left as a record of what the code was written against; a lock no build reads is a file that goes stale unwatched |
| `dq.txt` | the **Glue job itself, at runtime**, via `--additional-python-modules` | left alone and filed as **PR-046.1** — see below |

**The recompile moved exactly one package.** `idna 3.19 → 3.20`, which is precisely the bump
owed above; `certifi`, `charset-normalizer`, `soupsieve`, `typing-extensions` and `urllib3`
all resolved to what was already deployed. The layer also gained five `dist-info/REQUESTED`
marker files, because every package is now an explicit requirement rather than a resolved
dependency — pip metadata, zero runtime effect, and worth knowing before reading the diff
as "six things changed".

**Reproducible now means machine-independent, not just day-independent.** The build already
had a deterministic zipper (`scripts/_zipdir.py` fixes timestamps and sort order, PR-019),
so the only remaining variable was what pip resolved — but *two* variables hid in there.
Besides the floating versions, `charset_normalizer` is the one dependency that ships a
compiled wheel (`cp312-...-manylinux_2_17_x86_64`), so the layer silently depended on the
architecture of whoever ran `make build`. The install now pins `--platform`,
`--python-version` and `--implementation` to the Lambda runtime and passes
`--only-binary=:all:`, so a machine that cannot produce the right wheel **fails** instead of
quietly shipping the wrong one.

**Verified 2026-09-22:** two consecutive builds produced sha256
`0d17886be4760f7f47883b3ea3c8c18e20fb93d9ad2ddfd6bf8e8ecbaaef5adb` both times. The
previously deployed layer was `3cb7e0c135c3b4e60db3b0c073caadda303f6dd24129cf00f99d17c3706771c0`;
the difference between them is the `idna` bump and the marker files above, nothing else.

**Two CI guards, because neither claim survives on good intentions** (job
`build-reproducible`, which unlike `build-artifacts` runs on pull requests too):
1. *lock in sync with its input* — recompiles **without** `--upgrade` and fails if the
   committed lock moves. Editing `extractor.txt` without running `make lock` is caught; a
   new upstream release is **not** a failure, because taking it is `make lock-upgrade` and
   that has to stay a deliberate act.
2. *byte-identical across runs* — builds the layer twice and compares sha256.

`pip-tools` is pinned in CI (`PIP_TOOLS_VERSION`) for the same reason ruff is, only more
sharply: guard 1 compares generated output byte for byte, so a pip-tools release that
changed the header would fail PRs that touched nothing.

**Still owed: the apply.** Plan taken 2026-09-22 (read-only, `-lock=false`) is
`1 to add, 3 to change, 1 to destroy`, and every line of it is this PR:

| resource | why |
|---|---|
| `module.etl_lambda.aws_lambda_layer_version.loteria_deps` | replaced — the `idna` bump. The add and the destroy are this one resource |
| `module.etl_lambda.aws_lambda_function.extractor_lambda` | in-place — points at the new layer ARN |
| `module.etl_lambda.aws_s3_object.lambda_layer` | in-place — new etag |
| `module.orchestration.aws_lambda_function.gold_purge` | the known phantom: `module.iam`'s `depends_on` defers a data-source read, so this shows `(known after apply)` on every plan. Not this PR's |

This is the *last* plan that should carry a layer diff for a reason nobody chose. That was
the point: from here, a layer line in somebody else's plan means somebody ran `make
lock-upgrade`, and that shows up in their diff.

> **Applied + verified 2026-09-23 00:51 UTC** (PR #59). `lottery-extractor-prod` now runs
> layer version **5**, and `terraform plan` afterwards reports **`No changes`** — including
> the `gold_purge` phantom, which only appears when something else in that module is
> already moving.
>
> **The apply also closed a drift this PR did not cause.** Both Glue artifacts were stale:
> `lottery_transformer.zip` sat at PR-041.1's upload (2026-09-20 22:30) and
> `loteria_dq_lib.zip` at 20:54, while PR-042.1 had since changed
> `src/loteria/gold/purge_and_load.py`. Both zips ship the **whole** `src/loteria` package,
> so a change anywhere in it moves all three artifacts — but only the Lambda's is
> Terraform-managed, so the other two silently fall behind on every `src/` change. It was
> inert (the transformer never imports `loteria.gold`, and `loteria/dq` imports only
> `loteria.dq.suites`; both `__init__.py` files are docstrings), but it is exactly the
> question this PR exists to make answerable. Both were re-uploaded and now match master.
>
> **This will bite again in 8C**, which changes the transformer. Until `make build` and the
> two `aws s3 cp` commands are one step — PR-039's job — every `src/` change owes a manual
> upload, and nothing in the repo reminds anyone.

---

## PR-046.1 — Stop installing great-expectations at runtime

**Filed 2026-09-22, from PR-046's scoping.** Same defect as PR-046, one layer down and
harder: the DQ Glue job resolves great-expectations' *entire* transitive tree on every
weekly run, from
`--additional-python-modules = "great-expectations==${var.great_expectations_version}"`
(`terraform/modules/etl-glue/main.tf:207`). The version is pinned; nothing under it is.

It is worse than the layer case in one way and better in another. Worse: there is no build
artifact to hash, so nobody can even tell after the fact which versions the gate ran
against — the weekly DQ verdict is produced by a dependency set that is not recorded
anywhere. Better: it cannot contaminate anyone's `terraform plan`, which is why it did not
have to be fixed alongside PR-046.

**Why not just pin the list.** Passing ~40 pins to that argument is a production change to
the gate, needs an apply to land, and adds to a start-up that already burns roughly 21
minutes of a 60-minute timeout in its worst observed case (PR-033.1/033.2). The roadmap's
own answer is the right one: **stop installing at runtime.** Ship great-expectations inside
the artifact — a Docker image for the job, or vendored into `--extra-py-files` — which
removes the resolution *and* the 21 minutes at the same time.

**Sequencing:** not urgent and not on Phase 8's path. It belongs wherever the DQ job's
start-up cost gets revisited, and it should be one PR with that work rather than a pin now
and a rewrite later.

---

# Phase 9 — Defects the earlier phases wrote down and left (added 2026-10-03)

Every PR below was **filed in an earlier PR's notes, verified still open against the code
and the account on 2026-10-03**, and never given a number. Writing a defect down in an
outcome note is not the same as tracking it: these five had been sitting in prose for one
to four weeks, and one of them is the reason the 2026-09-24 run got a single attempt.

**Ordering rule: nothing that redeploys the transformer or the state machine ships before
the run of Thursday 2026-10-08.** That run is the first to push a draw (3138) through
044.1, 044.2, 045.1 and 045.2. If it also carried a new Retry or a rewired transformer, a
failure would have two suspects and a success would prove two things at once — neither of
them cleanly. PR-050 changes lint config and a test only, deploys nothing, and goes first.

> **Rule satisfied 2026-10-08.** The scheduled run carried 3138 through 044.1, 044.2, 045.1
> and 045.2 with nothing else new in the artifact, and all four verified (notes under each).
> 047 → 048 → 049 may now redeploy the state machine and the transformer.

## PR-046.2 — The shell's umask leaked into every zip

**Found 2026-10-22, at the deploy after PR-041.3.** PR-046 made `make build` reproducible
across *days*; it was not reproducible across *shells*. `scripts/_zipdir.py` already fixed
timestamps and entry order, but stored each file's mode exactly as it sat on disk — and
that mode is whatever the umask of the shell running `make build` allowed.

**What happened.** The instructions for the §6 secret edit (PR-041 runbook) began with
`umask 077`, so the temporary file holding the scrape.do token would be private. That umask
stayed in the owner's terminal. The next command in the same block was `make deploy`, whose
build copied every source file as `-rw-------`. Same files, same bytes, new hashes: a plan
read-only half an hour earlier was `0/0/0`; this one was **`1/4/1`** — the Lambda layer
replaced, `lambda_layer`/`lambda_package` objects and the extractor updated, plus the
`gold_purge` phantom that appears whenever anything else changes. The owner answered `no`.
`unzip -Z` on the deployed zip against the local one showed identical file lists and
contents and a single difference, the mode column (`-rw-r--r--` vs `-rw-------`). Re-run
with `umask 022`: `0/0/0`, applied.

**Why it was more than churn.** Lambda reads the function code and the layer as a user
that does not own the files. A 0600 file in either can fail at import with *Permission
denied*, and nothing between `apply` and Thursday's run would have tried to import it.
`upload-glue` would have shipped the same modes to both Glue jobs.

**The fix.** `_zipdir.normalised_mode()`: every entry is stored as a regular file with
`0644`, or `0755` when the owner can execute it (the layer's five `bin/` console scripts).
That reproduces the deployed zips byte for byte. Measured on this branch:

| build | layer · package · transformer · DQ lib |
|---|---|
| deployed (S3 / Lambda) | `0d42de5e` · `7bf2d18b` · `ad0a1669` · `7bf2d18b` |
| `umask 022`, with the fix | identical |
| `umask 077`, with the fix | identical |
| `umask 077`, **without** the fix | `aaf0add2` · `b1972ab1` · `d6ca5935` · `b1972ab1` — the owner's 10-22 hashes |

`tests/unit/test_zipdir.py` builds one tree under both umasks and asserts the two zips are
byte-identical, plus the mode table. No AWS change: the next `make deploy` plans `0/0/0`
from any shell.

**And the process half.** A `umask` change must never share an instruction block with a
deploy. The runbook's secret edit now scopes it to a subshell, `( umask 077; … )`, so it
dies with the subshell instead of with the terminal.

## PR-047 — The extractor's Retry does not catch the failure that actually happens
**Filed in PR-031.2 (2026-09-24). Includes the stale alarm description, filed the same day.**

**The defect.** PR-031.1 gave `RunExtractorLambda` a `Retry`, but its `ErrorEquals` lists
only transport faults — `ReadTimeout`, `ConnectTimeout`, `ConnectionError` and four
`Lambda.*` (re-read from the live definition 2026-10-03). A proxy 502 surfaces as the
**`ValueError`** raised by `fetch_via_proxy`, so it matches nothing and the run has one
attempt. That is what the 2026-09-24 run got.

**The fix.**
1. `fetch_via_proxy` raises a named exception (e.g. `ProxyHTTPError`) for non-2xx proxy
   answers, carrying the status code. A `ValueError` is what a parsing bug also raises, and
   retrying a parsing bug just triples its cost.
2. Add that error name to `ErrorEquals`, with backoff long enough to matter against a proxy
   rotation (minutes, not seconds) and `MaxAttempts` sized to the Lambda timeout.
3. **Retrying is free when it fails** — scrape.do does not charge failed requests — and costs
   10 credits only when it finally succeeds. Say so in the PR; the budget is real.
4. **Bundled: `loteria-sfn-execution-failed-prod`'s description** still says *"Because the
   machine has no Retry/Catch, this fires for a failure in ANY stage"*
   (`terraform/modules/observability/alarms.tf:50`, and the module README's table). False
   since PR-031.1 / PR-033, and it is the first sentence of the alert email — the text meant
   to orient a responder describes a machine that no longer exists. Rewrite it to say what
   the alarm means *now*: the retries were exhausted or a non-retryable stage failed.

**Scope note.** This would not have saved the eight-failure outage of 09-24, and it does
nothing for Cloudflare's Waiting Room (which answers **200**). It covers the single
transient 502, which is the cheap case to stop losing a week to.

**Acceptance:** a unit test proves a 502 raises the named error and a parse failure does
not; the rendered ASL lists it in `ErrorEquals`; `alarms.tf` no longer claims there is no
Retry. **Apply after 2026-10-08.** Verifying the retry path live needs a real 502, which
cannot be scheduled — the test plus the rendered ASL is the bar.

> **PR-047 outcome (2026-10-08).** Built as scoped, with one design point the prompt left
> open. **Two classes, not one:** `ProxyHTTPError` for any non-200 and its subclass
> `ProxyRetryableError` for 429/5xx, and only the subclass is listed. Step Functions matches
> a Lambda failure on `type(exc).__name__` and never on a base class, so "retry some proxy
> errors" has to be expressed as a separate name. 401 (bad token / spent quota) and 404
> stay unretried. Neither class is a `ValueError`, so a parsing `except` cannot swallow an
> outage.
>
> **Retrier:** `300 s / 3 attempts / 2.0` → attempts at t+0, +5, +15, +35 min, ~41 min worst
> case including three 120 s Lambda timeouts. It is a *second* retrier: Step Functions keeps
> one counter per retrier, so at most 1 + 2 + 3 attempts. **Cost:** a failed scrape.do
> request is free, so a 502 on the listing costs 0. A listing that succeeds before a detail
> page that 502s costs 10 per attempt; the worst case is 50 credits for the run, against
> ~175/month on a 1000 plan.
>
> **Alarm text:** `sfn-execution-failed` now says "failed … AFTER its retries", and names
> the DQ gate's deliberate failure. `extractor-errors` and `scrapedo-failed` each gained a
> sentence, because a retry changes what they mean: both now fire on an attempt the next one
> recovers, and an email from either without an `sfn-execution-failed` after it means the run
> went on.
>
> **Acceptance met:** tests prove 429/5xx raise exactly `ProxyRetryableError`, 400–404
> exactly `ProxyHTTPError`, a parse failure neither, and that `main.tf`'s extractor
> `Retry` lists the class's name and does not list `ProxyHTTPError`, `ValueError` or
> `States.ALL`. Both mutations were tried (renaming the ASL entry, disabling the
> classification) and the suite went red each time. The **rendered** ASL was read from a
> read-only targeted plan against the account: `0 to add, 4 to change, 0 to destroy`, i.e.
> the state machine and three alarm descriptions, plus the extractor Lambda in the full
> deploy. 506 tests. Runbook: `docs/runbooks/PR-047-extractor-proxy-retry.md`.
>
> **Applied 2026-10-09** (owner: #86 merged, `make deploy`). The diagram's red marker was
> rewritten as history in the docs PR that followed. Post-deploy checks in the runbook, §7.

## PR-048 — `transform()` reads one bucket and writes another
**Filed in PR-030 (2026-08), as a "latent smell, out of scope for a test PR".**

**The defect.** `transform(bucket_name, …)` lists and downloads from its `bucket_name`
argument, but uploads to the module global `partitioned_bucket`
(`transformer.py:383-384`). Production agrees only because `main()` passes the same bucket
to both. Any other caller — a test, a backfill, a second environment — reads from one bucket
and writes Silver into another, with no error.

**The fix.** Write to `bucket_name`, drop the global from the write path, and add a test
with two moto buckets asserting the output lands in the one passed in. **Apply after
2026-10-08** — it redeploys the transformer.

> **PR-048 outcome (2026-10-09).** Built as scoped, plus the half the prompt implied.
> `transform()` uploads to `bucket_name`, and **`main()` no longer mutates the global**: it
> resolves `bucket = args.get("PARTITIONED_BUCKET") or partitioned_bucket` into a local
> and passes it. The `global` overwrite had been the only thing keeping read and write in
> the same bucket. With the write fixed it would have been harmless, but it was also the
> reason two tests asserted that the global *changes*. The global stays as `main()`'s
> fallback only. Removing it means removing the transformer's import-time
> `get_secrets()` and its Secrets Manager grant, which is an IAM change for its own PR.
>
> **Production is unchanged.** The live job's `--PARTITIONED_BUCKET` is
> `lottery-partitioned-storage-prod`, the bucket 3138's Silver was written to on 10-08.
>
> **Tests:** `TestOneBucketBothWays` points the global at the second moto bucket on purpose.
> Three tests: Silver lands in `bucket_name`; a raw file in bucket B yields Silver in B with
> the production-named bucket untouched; a second run over B leaves the Parquet's ETag and
> LastModified alone (the idempotency check reads where the write goes). Mutation-checked:
> putting the uploads back on the global fails all three. 510 tests.
>
> **Plan, read-only after `make build`: `0 to add, 3 to change, 0 to destroy`**, all of it
> known churn (`lambda_package` + the extractor, since the zip ships all of `loteria/`; the
> `gold_purge` phantom). The real change is the Glue zip, which only `make upload-glue`
> ships. **Verified by the 2026-10-15 run (sorteo 3139):** both Parquets landed in
> `lottery-partitioned-storage-prod` at 15:01:28, inside the transformer's window. Runbook:
> `docs/runbooks/PR-048-transform-one-bucket.md`.

## PR-049 — The DQ gate does not check referential integrity
**Filed in PR-032's outcome as "the one high-value check missing".**

**The defect.** Nothing asserts that every `premios.numero_sorteo` exists in `sorteos`. A
premio whose sorteo row was rejected — or never written — passes the gate and reaches the
seven gold tables, where it either vanishes from joins or shows up as a draw with no date.

**The fix.** The value set is computed at run time (the sorteos present in this Silver), so
it cannot live in a committed static suite. Compute it in the runner and apply
`expect_column_values_to_be_in_set` (or an anti-join count asserted to be 0) on premios.
Exercise it **both ways**, as PR-033 did: once green on real Silver, once red against a
fixture with an orphan premio. **Apply after 2026-10-08** — it changes the gate that run
uses.

> **PR-049 outcome (2026-10-09). Built, deploy held to Thursday 2026-10-15 after that day's
> run** (owner's call), so 10-15 verifies 047/048 alone and 10-22 is the first run on this
> gate. `be_in_set` was chosen over an anti-join count because GX then names the orphan
> sorteo numbers in `partial_unexpected_list`, which reaches the verdict line and the SNS
> summary.
>
> The rule lives in `dq/suites.py` as `referential_expectations(sorteo_numbers)` but **outside
> `SUITE_BUILDERS`**, so the committed JSON stays static (`--sync-suites` leaves `qa/`
> unchanged). The runner appends it to the premios suite per run, via a new
> `extra_expectations` parameter. `REFERENCES = {"premios": ("sorteos", "numero_sorteo")}`
> makes `run_dq` load a parent even when only the child was selected. A premios-only run
> cannot skip the check, and with no sorteos it raises `SilverDatasetEmpty` instead of
> passing.
>
> **Run the gate before shipping it, again:** against prod Silver from a checkout
> (read-only) it is `[PASS] silver_premios: 14 expectations, 125337 rows from 119 files`.
> 13 → 14, still green, so it is not red on arrival. **Red direction:** an orphan premios
> file fails the gate with `unexpected_count 2`, `[3048, 3048]`, and it is the *only*
> failure on that file. Three older tests had been seeding a premio without its sorteo
> and now seed the sorteo too, so each still fails for exactly one reason. Mutation-checked
> (the check disabled → 6 red). 520 tests.
>
> **Not done:** the reverse direction (a sorteo with no premios), which is out of scope
> and needs its own threshold. Plan read-only: `0/3/0`, pure churn; the change ships in
> `loteria_dq_lib.zip` via `make upload-glue`. The diagram's "28 expectativas" becomes 29
> after the deploy. Runbook: `docs/runbooks/PR-049-dq-referential-integrity.md`.

## PR-050 — Nothing stopped ruff from "modernising" code that runs on Python 3.9
**Filed in PR-045.1's outcome (2026-09-27): "Not fixed systemically".**

**The defect.** ruff targets py312 (the Lambdas). The transform job is Python Shell **3.9**
and the DQ gate is Glue 5.0 **3.11**, and both import from `src/loteria/`. ruff's UP rules
suggest `dt.UTC` (3.11+), `X | Y` outside annotations (3.10+), `StrEnum` (3.11+) — CI
passes, the Lambda imports fine, the Glue run dies on Thursday. PR-045.1 caught one case
and fixed it with a single `# noqa`, which protects one line.

> **PR-050 outcome (2026-10-03).** Built as scoped, no AWS change.
>
> - `pyproject.toml` gains `[tool.ruff.lint.per-file-ignores]`: six rules (UP007, UP017,
>   UP038, UP040, UP041, UP042) off for `common/`, `parser/`, `transformer/`, the package
>   `__init__` and `scripts/glue_zip_main.py`; UP040 alone for `dq/` and `scripts/run_dq.py`
>   (3.11). The comment carries the rule → minimum-Python table.
> - **Why not `per-file-target-version`:** it does not exist in ruff 0.6.9, which CI pins;
>   bumping ruff is its own PR. When it happens, swap the 3.9 block for
>   `per-file-target-version = "py39"` on the same globs — that also catches 3.10+ syntax.
> - `tests/unit/test_glue_py39_compat.py` computes the transform job's **import closure**
>   from the source (entry point → transformer → everything it imports, packages included)
>   and fails if any module in it is not under a glob carrying all six rules. A new import
>   cannot slip out from under the guard. Each module is also parsed with
>   `feature_version=(3, 9)`, which rejects `match` and PEP 695 aliases — grammar no ignore
>   list can stop.
> - `lineage.py`'s one-off `# noqa: UP017` is gone; pyproject now covers it.
> - **Verified by breaking it:** deleting the `common/**` glob fails 6 tests (the six
>   `common` modules in the closure); a probe file shows ruff still flags UP017 in
>   `extractor/` (Lambda, 3.12) and no longer in `common/`. 488 tests, ruff clean.

## PR-051 — The scrape.do token rode out in every `ConnectionError`, and over plain HTTP
**Found in the 2026-10-24 security audit (prompted by that week's news, none of which hit this stack).**

**The defect.** scrape.do authenticates by query parameter, so the token sits in the proxy
URL — and a `requests.ConnectionError` puts that URL in its message (`Max retries exceeded
with url: /?url=...&token=...`). `fetch_via_proxy` re-raised it unchanged, so a transport
fault wrote the token into the Lambda's CloudWatch log and into the Step Functions execution
history, both readable by anything with plain read access. Non-200 answers were already
safe (PR-047's errors carry only `target_url`); the canary already scrubbed (PR-031.1), but
production never got the same treatment.

**And the wire itself.** `BASE_PROXY_URL` was `http://api.scrape.do/` from the first commit,
so every request — not just the failing ones — sent the token in cleartext. Found while
writing the fix above.

> **PR-051 outcome (2026-10-25).** Built, no AWS change until the next `make deploy`.
>
> - `_scrubbed()` replaces the token (raw and URL-encoded) with `***` and rebuilds the
>   **same class**: `RunExtractorLambda`'s Retry matches `ReadTimeout` / `ConnectTimeout` /
>   `ConnectionError` by errorType, so the canary's RuntimeError wrapper would have turned
>   the network retries off without failing anything. Re-raised `from None`, so the
>   original is not printed under "During handling of the above exception".
> - A subclass whose constructor rejects a lone message falls back to `RequestException`
>   — otherwise the TypeError, raised inside the `except`, would chain the unscrubbed
>   original.
> - Tests go through the real `requests` stack (loopback port 9) so a change in its message
>   format breaks them. **Verified by breaking it:** with the bare `raise` back, 4 of the 7
>   new tests fail.
> - `BASE_PROXY_URL` → `https://` in the extractor and the canary, guarded by
>   `test_the_token_travels_encrypted` (it reads the canary's copy from source, since that
>   file cannot import the extractor). The PR-031.2 runbook had already probed the profile
>   over HTTPS by hand; a token-less request answers 400 with a valid certificate (failed
>   requests are free). **Owed:** the first real run over HTTPS — the canary
>   (`workflow_dispatch`, ~20 credits) or the next Thursday run after `make deploy`.
> - **Exposure check (owner, 2026-10-25):** `filter-log-events` on
>   `/aws/lambda/lottery-extractor-prod` for `"token="` → no events, so the token was not
>   rotated. That covers the log group's retention window only.

## PR-049.1 — #103 committed the whole Uruguay bronze to master
**Found 2026-10-25, while starting UY-011: `data/uy/manifest.sqlite` was gone from disk.**

**The defect.** PR-049's docs commit (`34e7b1a1`, merged as #103) staged `data/uy/` along with
the docs: 21,173 bronze pages and PDFs plus the 15.9 MB manifest. Master's `.gitignore` never
listed the path — only the beta branch's does — so `git add -A` on a master-based branch picks
it up, the exact trap the Uruguay notes warn about. Two consequences: the bronze (with ~9,000
real coupon numbers C7 keeps out of the repo, and no cédulas — `DET_INVALIDAS` is never
fetched) is public, and a switch from master to the beta branch **deletes** the files from
disk, because one side tracks them and the other ignores them. The reverse switch silently
overwrites the ignored local copy with master's, so anything a backfill wrote after the commit
would be lost.

> **PR-049.1 outcome (2026-10-25).** Built, no AWS change.
>
> - `git rm -r --cached data/uy` and `/data/uy/` in master's `.gitignore`. The block is the
>   beta branch's, copied verbatim (its two extra lines are harmless here), so the master →
>   beta sync that PR-051 is waiting for adds the same hunk on both sides and merges clean —
>   `git merge-tree` agrees.
> - The local data was restored first from `git archive master data/uy` (integrity ok, last
>   fetch 2026-10-21T01:15Z = the last backfill, every `bronze_key` on disk) and backed up to
>   `~/backups/loteria-uy-2026-10-25/`.
> - **Not done:** purging the files from history. That needs a force-push the
>   "Protect-master" ruleset forbids and rewrites every SHA; the owner chose not to.
> - **Owner, after merging:** the `git pull` that brings this commit deletes `data/uy/` from
>   disk (a tracked file removed upstream is removed locally). Restore with
>   `cp -a ~/backups/loteria-uy-2026-10-25/. data/uy/`.

## PR-052 — SageMaker, removed
**Found in the 2026-10-24 security audit (finding D); the owner confirmed on 2026-10-25 that it is unused.**

**The defect.** `module.iam` created `lottery-sagemaker-execution-role-prod` on every deploy, even
with `enable_sagemaker = false`, carrying `AmazonSageMakerFullAccess` and
`CloudWatchLogsFullAccess` — the second one can delete every log group in the account,
including the pipeline's. Only SageMaker could assume it, but nothing in the pipeline needs it:
the domain existed to read the simple bucket, which PR-041.3 deleted. Last used 2025-07-12.

> **PR-052 outcome (2026-10-25).** Built; the apply and the AWS clean-up are the owner's.
>
> - Removed: the role, `sagemaker_s3_read_policy`, `sagemaker_studio_admin_policy`, their 4
>   attachments, `module.network`'s `sm-studio-sg-prod` (no ENIs attached), `modules/sagemaker/`,
>   `var.enable_sagemaker`, the `make sagemaker` target, both module outputs and the three
>   checkov baseline entries. READMEs, the diagram, `vpc-separation.md` and DoD D10 updated;
>   `challanges_faced.md` and `scripts/reconstruct_legacy_state.sh` stay as history.
> - **Read-only plan `0/3/8`:** the 8 destroys above, PR-051's extractor update (not deployed
>   yet) and the `gold_purge` phantom (the same one PR-049's apply showed: any change in `module.iam` defers its data source).
> - **Inventory (read-only, 2026-10-25).** Outside Terraform there are TWO domains:
>   `lottery-sagemaker-prod` (profile `lottery-analyst`, space `Lottery-EDA`, a 12 KB EFS, two
>   NFS security groups) and a console `QuickSetupDomain-20250610T182623` in the default VPC
>   (profile, a `service-role/AmazonSageMaker-ExecutionRole-20250610T182623` last used
>   2025-06-16; its EFS is already gone). No apps, notebook instances, endpoints, models or
>   pipelines.
> - **Found on the way, not fixed here:** the layer build is not reproducible across shells.
>   `bin/idna` and `bin/normalizer` carry the shebang of whichever `pip` runs the build, so a
>   shell with `.venv` first on `PATH` produces a different zip (and a layer replacement in the
>   plan). Built with `/usr/bin/pip` it is byte-identical to the deployed `loteria-deps-prod:6`.

## PR-046.3 — The layer depended on which `pip` built it
**Found 2026-10-25, in PR-052's plan.**

**The defect.** PR-046 locked the dependencies and PR-046.2 normalised the zip's modes, but one
input was still the build machine: pip writes each console script's shebang from the interpreter
that runs it. The layer carries two (`bin/idna`, `bin/normalizer`), so `/usr/bin/pip` gave
`#!/usr/bin/python3` — byte-identical to the deployed `loteria-deps-prod:6` — while a shell with
`.venv` first on `PATH` gave `#!/home/<user>/.../.venv/bin/python3` and a layer replacement in an
unrelated plan. CI could not see it: its two builds share one pip.

> **PR-046.3 outcome (2026-10-25).** Built, no AWS change until the next deploy.
>
> - `build_lambda_layer.sh` deletes `site-packages/bin/` and the `../../bin/` lines of every
>   RECORD (a path that was wrong under `--target` anyway). Nothing in Lambda could run those
>   scripts: `/opt/python/.../bin` is not on `PATH` and the shebang names the build machine.
> - **Verified both ways:** without the fix, `/usr/bin/pip` and a fresh venv build different
>   zips; with it, the same one (203 entries). The layer still imports `requests`, `bs4`,
>   `idna`, `charset_normalizer`, `urllib3`, `certifi`, `soupsieve` and `typing_extensions`,
>   and `importlib.metadata` still reads their versions.
> - CI's `build-reproducible` job gains a third build from a fresh venv, compared byte for byte.
> - **⚠️ One deliberate layer replacement** at the next `make deploy`: the new zip has 2 entries
>   fewer than `loteria-deps-prod:6`. After that, `plan` shows the layer only when the lock
>   changes, whoever builds it.

## PR-053 — CI supply chain: Actions by SHA, and Dependabot
**Findings B and E of the 2026-10-24 security audit.**

**The defect.** Every `uses:` named a tag (`@v4`, `@v0.36.0`). A tag is a pointer whoever
controls the action's repository can move, and the scraper canary hands `SCRAPE_DO_TOKEN` to
`actions/checkout`, `actions/setup-python` and `actions/github-script` in the same job; the Trivy
job holds `security-events: write`. And nothing told us about a vulnerable dependency: the
urllib3 CVE of that week was found by reading the news.

> **PR-053 outcome (2026-10-25).** Built, no AWS change.
>
> - All 26 `uses:` in the three workflows pinned to `@<sha> # <version>`. Each SHA was resolved
>   from the tag in use and checked to be an ancestor of the repository's default branch, or of
>   `releases/v4` for `actions/checkout` v4.4.0; `codeql-action` v3.39.1 is the official release
>   published by its automation on 2026-10-21. Same versions as before, so CI behaves the same.
> - `.github/dependabot.yml`: weekly, capped at 5 PRs, for `github-actions` (grouped) and for
>   pip in `/` and `/requirements`. Its header says which PRs are red by design (a GX bump
>   without `make dq-sync`, an `extractor.txt` bump without `make lock`).
> - Not done here: Dependabot *alerts* are a repository setting (Settings → Code security), not
>   part of this file.

> **PR-053.1 outcome (2026-10-26).** Built, no AWS change. Dependabot scoped to what is installed.
>
> - The first run opened 11 PRs (#115–#125) the moment the file reached `master`. Only #125
>   (Actions) was right as proposed: its 6 SHAs were checked against their tags and the steps CI
>   never runs (`github-script` on a canary failure, `upload-artifact`) against the release
>   notes, and it was merged.
> - The `/` entry already scans `requirements/*.txt`, so the `/requirements` entry only
>   duplicated every pip bump. Removed.
> - `requirements/glue.txt` and `requirements/dq.txt` are excluded: nothing installs either.
>   glue.txt records what Glue Python Shell 3.9 ships (pandas 3.1 would describe a runtime we do
>   not have); dq.txt mirrors the Terraform variable the DQ job installs GX from.
> - `great-expectations` is ignored: its upgrade is the three pins, `make dq-sync`,
>   `great_expectations_version` and an apply, and a bot can do only the first. #117 (GX 1.24)
>   was closed unmerged for that reason.
> - #115 (pandas 3.1.0 in dq.txt and glue.txt) and #116 (python-dateutil 3.0.0 in glue.txt)
>   were merged before this landed. Both files are restored here to pandas 2.2.3 and
>   python-dateutil 2.9.0.post0. No AWS effect either way, since nothing installs them; the
>   exclusion above keeps them from being bumped again.
> - What remains (requests and beautifulsoup4 in `extractor.txt`) arrives as one grouped PR a
>   week, red until `make lock` is run on its branch.

## PR-054 — The code bucket keeps its previous versions
**Finding C of the 2026-10-24 security audit, the last one open.**

**The defect.** `lambda-code-zip-prod` holds what actually runs: the extractor's zip and its
layer, the three Glue artifacts, and Uruguay's DQ script and wheels under `uy/`. Versioning was
off, so every upload overwrote the only copy: a bad build, or a tampered one, left nothing to
compare against and nothing to go back to. And Terraform declared the bucket with no
public-access block, so the code said nothing about it being private.

> **PR-054 outcome (2026-11-15).** Built, **not applied**.
>
> - Three resources on the bucket: versioning `Enabled`, the four public-access-block flags,
>   and a lifecycle rule that expires **noncurrent** versions after 90 days
>   (`code_noncurrent_version_days`, minimum 7) and aborts unfinished multipart uploads after
>   7. The live object of each key never expires, so nothing a Lambda or a Glue job reads can
>   go missing. The lifecycle is here because versioning without it grows forever, and one
>   artifact is 50 MB per deploy.
> - Read from the account first: the four flags are already on (set outside this stack), so
>   that resource changes nothing in AWS and only makes Terraform say so. Versioning is off, no
>   lifecycle, no bucket policy; default encryption is SSE-S3. Seven objects, 51.5 MB.
> - Read-only plan from a clean build: **3 to add, 0 to change, 0 to destroy**, and nothing else.
> - `terraform/.checkov.baseline` loses the three findings this closes (`CKV2_AWS_6`,
>   `CKV_AWS_21`, `CKV2_AWS_61`). Verified by removing the fix: checkov then fails on exactly
>   those three. Still baselined on this bucket, on purpose: KMS (`CKV_AWS_145`), access
>   logging, cross-region replication, event notifications.
> - What versioning does not change: readers. A `GetObject` without a version id returns the
>   live object exactly as before; the objects already there keep the version id `null`.
> - **Apply after Uruguay's gate G4 (the 2026-11-22 run):** the Uruguay nightly reads its DQ
>   script and wheels from this bucket, and G4 counts two weeks with no deploys. The change
>   cannot break a read, but the gate's rule is "no intervention", not "no risky intervention".
> - **To verify after the apply:** `get-bucket-versioning` says `Enabled`; a second
>   `terraform plan` says `No changes`; `terraform/uy` also plans `No changes`; the next
>   `make deploy` that changes an artifact leaves one noncurrent version behind.
> - The tracker row for this PR, and 053.1's stale `built`, go in a follow-up after the Uruguay
>   branch merges: that branch appends its own row at the end of the tracker, and a second
>   append on `master` would conflict with it.

> **PR-054 applied (2026-11-23),** after G4 closed and #175 merged. A fresh `make tf-plan` from
> `master` gave the same **3 to add, 0 to change, 0 to destroy**, and exactly that saved plan was
> applied: **3 added**.
>
> - `get-bucket-versioning`: `Enabled`. Public-access block: the four flags `true`. Lifecycle:
>   `expire-old-artifact-versions`, `Enabled`, noncurrent versions after 90 days.
> - A second plan of the main stack: `No changes`. `make uy-tf-plan`: `No changes`, and the
>   rendered ASL still validates.
> - Still to see: the first `make deploy` that changes an artifact leaving one noncurrent
>   version behind. The first Uruguay nightly reading `uy/dq/*` from the versioned bucket is the
>   2026-11-23 run.

## PR-055 — Santa Lucía's gold, all or nothing
**Filed at Parada 6 of the design review (2026-12-01); order set at Parada 7.**

**The defect.** `BuildGold` is a Map with one iteration per table (concurrency 3), and each
iteration publishes its own table: prepare, CTAS, promote, retire. Nothing counts rows before a
promote. If the fifth CTAS fails, four tables are already on this week and three on last week,
and a SQL bug that returns no rows publishes an empty table. It is the only defect left that
can serve wrong data without anyone noticing. Uruguay already avoids it:
`sorteos.core.gold.Builder` builds every table, counts them, and only then swaps them all.

**The fix: Santa Lucía moves onto the Builder** (owner, 2026-12-06: 1a, 2a, 3a, 4a), in three PRs:

- **`.1` The Builder reads what PR-042 published.** No AWS change and nothing Uruguay runs
  changes. It recognises `run=<execution slug>` folders as generations (it never makes one),
  so the first run keeps last week's slug as the rollback target and retires the older one,
  and the second run retires the slug. When the published table is partitioned and the new
  one is not, it drops the old partition entries after the swap; a failure there does not stop
  the other swaps, and is raised once every table is on the new generation.
- **`.2` Santa Lucía runs on it.** A handler for `sql/gold/`, the seven files reduced to their
  `SELECT`, `BuildGold`'s Map replaced by one Lambda state, and the role that runs it given
  what the Step Functions role has today (Athena, Lake Formation `CREATE_TABLE`, writes under
  `gold/`, `GetDataAccess`), plus `glue:GetPartitions`, `glue:BatchDeletePartition` and the
  singular `glue:DeletePartition`. Verified by a real run.
- **`.3` Clean-up.** `purge_and_load.py`, its tests, the retention log alarm (a failed retire
  now fails the run, as in Uruguay: the swap already happened), and the pre-PR-042 flat layout
  (root only, because of the bucket's `Deny`).

**Decided along the way.** `gold_geo_winnings`, `gold_vendor_leaderboard` and
`gold_time_series` lose their `year` partition: three partitions each, a few KB, and nothing
reads them by year. Athena bills 10 MiB per query anyway.

**Answered before `.2`: Glue lets a partitioned table become unpartitioned.** The
documentation does not say, and a refusal would have stopped the swap at
`05_gold_geo_winnings` with four tables moved, so it was probed on 2026-12-06 in a scratch
database (`tmp_pr055_probe`, deleted afterwards, nothing written to S3). `UpdateTable` with
`PartitionKeys` going from `[year]` to `[]` and a new location: accepted. The partition entries
**survive** it, still listed by `GetPartitions`, and `BatchDeletePartition` removes them from
the now-unpartitioned table. So the Builder's order is the right one: read the partitions before
the swap, drop them after. Not covered: the production role's IAM and Lake Formation
permissions for those calls, which only `.2`'s real run shows.

> **PR-055.1 outcome (2026-12-06).** Built; nothing to apply.
>
> - `src/sorteos/core/gold.py`: `is_generation()` accepts the PR-042 slug
>   (`[a-z0-9_]{1,128}`) besides the timestamp; a run still only makes timestamps. The swap
>   reads the published table's partitions before `UpdateTable` and drops them after it, in
>   batches of 25. Only a table with `PartitionKeys` triggers those calls, so Uruguay's six
>   tables make exactly the Glue calls they made before (a test asserts it).
> - `tests/unit/sorteos/test_core_gold.py`: 34 → 44 tests, with fakes for partitions. Verified
>   by mutation: reverting slug recognition fails 8, skipping the partition drop fails 3,
>   reading partitions for every table fails 1, letting a partition failure stop the swap
>   fails 1.
> - Full suite: 1,558 passed, 6 skipped, coverage 99.77 %. `ruff check` and `ruff format`
>   clean.

> **PR-055.1.1 (2026-12-06): `.1` looked in the wrong folder.** The Builder named a table's
> folder after the table: `<prefix>gold_draw_summary/`. Santa Lucía's folders drop the
> `gold_` (`gold/draw_summary/`), and that is where PR-042's slugs live. The swap would still
> have worked, but retire would have listed `gold/gold_draw_summary/` and never seen
> `run=694f…` or `run=e8dc…`: the part of `.1` that retires them would have done nothing, and
> their bytes would have stayed. `.1`'s tests missed it because Uruguay's folder and table
> share a name (`uy/gold/gold_a/`).
>
> - `Target.folder_drops` (default `""`, so Uruguay is unchanged): Santa Lucía's target sets
>   it to `"gold_"`. It must look like `gold_…`, and a table that does not start with it, or
>   would leave an empty folder (the whole `gold/`), is an error.
> - The PR-042 tests now run with both layouts (53 tests). Verified by mutation: naming the
>   folder after the table again fails the two tests that pin Santa Lucía's layout.
> - Full suite: 1,567 passed, 6 skipped, coverage 99.77 %. No AWS change.
>
> **Decided for `.2`** (owner, 2026-12-06): the Builder runs in the existing
> `lottery-gold-purge-prod` with its role, the only one besides root and Uruguay's gold role
> that the bucket's `Deny` lets delete; verified by one manual execution after the deploy,
> with its prediction written first; whatever `.2` leaves unused (the SQL copies in S3, the
> Step Functions role's gold grants, the `GOLD_RETENTION_FAILED` alarm) goes in `.3`.

> **PR-055.2 (2026-12-06): Santa Lucía's gold runs on the Builder.** Built and planned; not
> applied. Runbook: [`docs/runbooks/PR-055.2-sl-gold-on-builder.md`](docs/runbooks/PR-055.2-sl-gold-on-builder.md).
>
> - `src/sorteos/core/lambda_gold.py`: a handler that knows no country, configured by seven
>   `GOLD_*` variables. In `sorteos` and not `loteria` because the extractor and Glue builds
>   copy all of `src/loteria`: a file there would have redeployed them. Uruguay keeps its own.
> - The seven `sql/gold/` files are their `SELECT` only; `year` is an ordinary last column.
> - `BuildGold` is one Lambda task (`PrepGold` and the Map are gone), retried only on Lambda's
>   service errors. Same function and role (`lottery-gold-purge-prod`), timeout 120 → 180 s.
> - The role gets what the Step Functions role used for the CTAS (Athena, query results,
>   `PutObject` under `gold/`, `GetDataAccess`); Lake Formation adds `CREATE_TABLE` on the
>   database and `SELECT` on the tables. Read from the account first: the role held no
>   database grant, contrary to a PR-042 comment.
> - Read-only plan: **2 to add, 10 to change, 1 to destroy**, no extractor, layer or Glue
>   change. The rendered ASL validates. The zip, laid out by hand, imports in an isolated
>   Python and finds the seven files.
> - Tests: 1,597 passed, 6 skipped, coverage 99.78 %; `lambda_gold.py` at 100 %.
> - checkov: the function now has environment variables, so `CKV_AWS_173` fired. It asks for
>   a customer-managed KMS key (`kms_key_arn`); without one Lambda still encrypts them at rest
>   with the AWS-managed key, so nothing is in clear. A key of our own would only add a
>   `kms:Decrypt` gate on reading values that are already public in this repo (resource names
>   and two settings), for ~$1 a month. Skipped inline with its reason, as Uruguay's three
>   Lambdas do; the baseline stays as it was. A secret never goes here: it goes in Secrets
>   Manager, like the scrape.do token.
> - Cost: eight Athena queries per run instead of seven (the count), each at the 10 MiB
>   minimum: about $0.002 a year more.
> - **Prediction for the verification run** is in the runbook, §3: same rows in all seven
>   tables, one generation, the 2026-12-03 slug as rollback, the 2026-11-26 slug's 13 objects
>   gone, no partitions left.

> **PR-055.2 verified (2026-12-07).** Deployed by the owner (`make deploy`, plan `2/10/1` as
> predicted), then one manual execution, `verify-055-2-…`: **SUCCEEDED** in 5.5 minutes,
> `BuildGold` one task. Five of the runbook's six predictions held: all seven tables on
> `run=20261207T214843Z` with the 2026-12-03 slug as rollback, the three partitioned tables
> unpartitioned with `"partitions_dropped": 3` each, the 2026-11-26 slug's 13 objects gone with
> every version (`gold/` 39 → 33), no `stg_gold_*` left. No alarm; `terraform plan` afterwards:
> no changes. Lake Formation and IAM let every call through on the first run.
>
> **The miss: the run was not a re-run.** The prediction assumed the extractor's guard would
> find nothing new. Ordinario 3145 (2026-12-05) had been published since the 2026-12-03 run,
> so the run ingested it: `gold_draw_summary` 127 → 128, `gold_time_series` 30 → 31 (December's
> first month row: 1 sorteo, 895 premios), `gold_winning_number_frequency` 67,431 → 67,593; the
> other four unchanged. Every difference traces to 3145. Next time a prediction says "same
> silver", check the site for a newer draw first. The 2026-12-10 Thursday run is the true
> same-silver run, and the one that retires the 2026-12-03 slug.

> **PR-055.3 (2026-12-07): clean-up.** Built and planned; not applied. Runbook:
> [`docs/runbooks/PR-055.3-gold-cleanup.md`](docs/runbooks/PR-055.3-gold-cleanup.md).
>
> - Deleted: `src/loteria/gold/purge_and_load.py` and `tests/unit/test_gold_purge.py`; the
>   `GOLD_RETENTION_FAILED` alarm and its metric filter (a failed retire fails the run since
>   `.2`); the Step Functions role's gold statements (Athena, catalog writes,
>   `GetDataAccess`, S3) and its two Lake Formation grants. It keeps `lambda:InvokeFunction`.
> - The seven `sql/gold/` objects leave Terraform through a `removed` block that keeps them:
>   Terraform's role cannot delete under the bucket's `Deny`, so root deletes them, with the
>   13 objects of the pre-PR-042 flat layout (runbook §4b: versions, not keys).
> - **Found while scoping:** the Step Functions role also holds Lake Formation's implicit
>   creator grants (`ALL` with grant option, and `SELECT`) on each of the seven `gold_*`
>   tables. Its CTAS created them on 2026-09-17 and every swap since updated them in place.
>   Terraform never managed them, so the owner revokes them by hand (runbook §4a).
> - The DQ docstrings (`glue_entrypoint.py`, `run_dq.py`) and the diagram's gold, gate,
>   orchestrator and CloudWatch nodes now describe the Builder. `sorteos/core/gold.py`'s
>   docstring still names `purge_and_load` as history: editing it would redeploy the gold
>   Lambda for a comment.
> - Read-only plan: **0 to add, 4 to change, 4 to destroy**, plus 7 "no longer managed".
>   The extractor redeploys because its zip ships all of `src/loteria/`.
> - Apply after the 2026-12-10 run succeeds: until then, reverting `.2` alone still works.
> - Tests: 1,524 passed, 6 skipped, coverage 99.79 %.

> **PR-055.3 applied (2026-12-10).** First the scheduled run of that day, the first Thursday on
> the Builder and the true same-silver run: **SUCCEEDED** in 6 minutes, extractor `file: null`
> (3145 already in the lake), `BuildGold` one task of 15 s. All seven tables on
> `run=20261210T180625Z` with `20261207T214843Z` as rollback, the same seven row counts as on
> 2026-12-07 (128 / 67,593 / 100 / 32 / 170 / 1,078 / 31), `694f…` retired from all seven,
> `gold/` at 27 objects, no alarm. Every prediction held this time.
>
> - Then #203 merged and the reviewed plan applied: **0 added, 3 changed, 4 destroyed**, not
>   the planned 4 changed. The fourth, the gold Lambda, was the known phantom: a change to
>   `module.iam` defers `data.archive_file.gold_purge` to apply time, and once read its hash
>   matched the deployed zip. `terraform plan` afterwards: **No changes**.
> - §4a: the 14 creator grants (7 `Table`, 7 `TableWithColumns`) were exactly the ones read on
>   2026-12-07; all revoked, **0** Lake Formation grants left for the Step Functions role.
> - §4b (owner, root): `sql/gold/` held **14** versions, not 21. The bucket's lifecycle keeps one
>   noncurrent version per key (`NewerNoncurrentVersions: 1`, 30 days): when `.2` rewrote the
>   seven files on 2026-12-07, each one's oldest version (noncurrent since 2026-09-21) became
>   the second noncurrent and expired. 14 + 13 deleted; 0 left in both prefixes.
> - State as §5 predicted: `gold/` holds 14 objects, two generations of seven; the catalog
>   points at the live one; the role keeps `lambda:InvokeFunction` and no Athena, Glue table,
>   `GetDataAccess` or gold S3 statement; eight Santa Lucía alarms, all `OK`. What is left to
>   see is the 2026-12-17 run, the first on the reduced role.

## PR-056 — The deployed locks are audited
**Filed at Parada 12 of the design review (2026-12-06).**

**The defect.** Dependabot reads `requirements/*.txt`; GitHub's dependency graph does not read
a `.lock`. The transitive packages that are actually deployed (in the extractor's layer, the UY
fetch zip, the UY silver image, the UY gate's wheels) were watched by nobody.

> **PR-056 (2026-12-07).** Built; deploy pending. Runbook:
> [`docs/runbooks/PR-056-deps-audit.md`](docs/runbooks/PR-056-deps-audit.md).
>
> - The first `pip-audit` over the locks found **certifi 2026.7.22** (a root CA whose
>   intermediates' keys were compromised) and **soupsieve 2.9.2** (four CVEs) in
>   `extractor.lock`, `uy-fetch.lock` and `uy-silver.lock`: three deployed artifacts. Bumped to
>   certifi 2026.11.20 and soupsieve 4.1.4; nothing else moved. soupsieve 4 is a major
>   version: the full suite passed on it.
> - `.github/workflows/deps-audit.yml`: `pip-audit --disable-pip --require-hashes` on every
>   PR, every push to master and every Monday. Blocking on every lock except
>   `uy-dq-glue-base.lock`, which records what AWS preinstalls in Glue 5.0 (urllib3 1.25.10 and
>   others) and is reported without failing.
> - Read-only plan (Santa Lucía): **1 to add, 3 to change, 1 to destroy**: the layer replaced
>   (its `.dist-info` differ from the deployed zip only in certifi and soupsieve), its S3
>   object, the extractor, and the known `gold_purge` phantom. Uruguay: the fetch zip and the
>   silver image.
> - Not done: making the check required (owner's call, runbook §3).

> **PR-056 applied (2026-12-10).** #204 rebased onto master, merged and deployed in both
> stacks; `deps audit` green on master after the merge.
>
> - Santa Lucía: the deployed layer zip compared with the new one first: only certifi and
>   soupsieve differ. Applied **1 added, 2 changed, 1 destroyed**, not the planned `1/3/1`: the
>   fourth was the `gold_purge` phantom again (a change in the extractor's module defers the
>   data source), and once read its hash matched. The extractor is on the new layer version;
>   `terraform plan` afterwards: **No changes**.
> - Uruguay: the plan was **0/5/0**, not the 2 updates the runbook predicted. The three
>   extra: the gold Lambda, a real change, since it receives the `Builder` of PR-055.1 and
>   PR-055.1.1, never deployed in this stack (designed so that UY's unpartitioned tables make
>   the same calls as before); the gate's wheels zip, where only our `sorteos` wheel changed
>   (`gold.py`, `lambda_gold.py`, which the gate does not import) and every third-party wheel
>   is identical; and the pipeline's IAM policy, a phantom that quotes the changing Lambdas'
>   ARNs. Applied **0/4/0**; plan afterwards **No changes**; the three Lambdas `Active`.
> - **Lesson:** a plan can carry changes of older PRs that never reached that stack. Before
>   applying, list the commits that touched each resource's files since its last deploy.
> - **UY run of 2026-12-10** (the first on the new certifi, soupsieve 4 and the `Builder`):
>   **SUCCEEDED** in 4 minutes. Fetch 9 requests, silver 2026 at 612 draws (two Quinielas
>   more), 0 quarantine, 0 open gaps, GX `SUCCEEDED`; gold swapped all six tables together onto a
>   new generation with the same row counts as the night before
>   (1,260 / 44 / 44 / 276 / 6,276 / 44) and retired the 2026-12-09 generation. No alarm.
> - Still to see: the Santa Lucía run of 2026-12-17, the first on the new layer. Still the
>   owner's call: making `deps audit` a required check.

## PR-057 — Santa Lucía's DQ gate stops installing from PyPI
**Filed at Parada 11 of the design review (2026-12-06). Closes Open later L7.**

**The defect.** The gate pip-installed great-expectations from PyPI at every start
(`--additional-python-modules great-expectations==1.20.0`). A PyPI outage on a Thursday is a
false "silver failed quality" alert and no gold that week; the install took ~21 minutes in the
worst runs. Uruguay's identical job has installed a zip of wheels with `--no-index --no-deps`
since UY-043.4.

> **PR-057 (2026-12-07).** Built; not applied. Runbook:
> [`docs/runbooks/PR-057-sl-dq-wheels.md`](docs/runbooks/PR-057-sl-dq-wheels.md).
>
> - `make build` also builds `dist/loteria_dq.gluewheels.zip` from `requirements/uy-dq.lock`:
>   the same closure Uruguay installs, minus the `sorteos` wheel. One GX resolution for both
>   countries. Byte-identical across builds.
> - The pip download both builds share is `scripts/_glue_wheels.sh`; Uruguay's zip is
>   byte-identical after the move, so the UY stack has nothing to apply.
> - Terraform uploads the zip (`source_hash`) and the job installs it with
>   `--no-index --no-deps`; `great_expectations_version` is gone. `requirements/dq.txt` is a
>   record now.
> - CI: the `uy dq` job (required; name kept) also installs Santa Lucía's zip on Python 3.11
>   over Glue's base with `--no-index` and runs the gate's tests there.
> - Read-only plan: **1 to add, 1 to change, 0 to destroy**. Verification: one run of the DQ
>   job alone (it only reads silver), prediction in the runbook §3.
> - Tests: 1,600 passed, 6 skipped; the new tests fail on `etag` instead of `source_hash`
>   and on `--no-index` without `--no-deps`.

> **PR-057 applied (2026-12-11).** #205 rebased onto master (only `roadmap.md` conflicted) and
> merged. Tests on the rebased branch: **1,527** passed, 6 skipped: master's 1,524 plus the 3
> new ones (the 1,600 above still counted `test_gold_purge.py`, which PR-055.3 deleted).
>
> - Plan **1/1/0** as predicted, no phantom; applied from the saved plan **1/1/0**;
>   `make upload-glue` re-uploaded three artifacts already identical in S3 (md5 = ETag);
>   plan afterwards **No changes**. The job's arguments read
>   `--additional-python-modules s3://…/loteria_dq.gluewheels.zip` and
>   `--python-modules-installer-option --no-index --no-deps`.
> - One run of the DQ job alone (runbook §3): **SUCCEEDED**, `DQ RESULT: PASS`, silver_sorteos
>   15 expectations / 128 rows, silver_premios 14 / 134,810 rows from 128 files: the counts of
>   the 2026-12-10 scheduled run. The installer logs `Downloading zip of wheels`; nothing
>   mentions PyPI.
> - **Start-up, prediction missed:** the script's first line came **87 s** after `StartedOn`,
>   not about one minute, and the 2026-12-10 run on PyPI had taken 79 s. The install itself
>   went from 26 s (PyPI) to 7 s (zip, download included); the rest of the start-up was slower
>   this time (Glue's bootstrap 33 s after start against 25 s, every other step a few seconds
>   longer). The ~21 minutes were September's worst runs; lately PyPI answered fast. What the
>   PR removes is the dependency: a slow or down PyPI no longer reaches the gate.
> - `dq_timeout_minutes` stays at 60: one run is noise. The 2026-12-17 run, through the state
>   machine, is the second sample.

## PR-059 — Terraform installs only the providers the lock names
**Filed 2026-12-13, prompted by the HashiCorp incident of December 2026.**

**The trigger.** On 2026-12-05 two HashiCorp GitHub bot accounts pushed branches to 12 repos
(Vault, Packer, the AWS/Azure/GCP providers) that read CI secrets; release-signing credentials
are reported stolen. No published release is known to be tampered with, but a stolen signing
key can sign a malicious one, and HashiCorp asked users to pause automated upgrades. (HCP
Terraform was breached separately on 2026-12-09; this repo does not use it: state lives in S3.)

**The gap.** All three `.terraform.lock.hcl` were already committed, and every lock predates
the incident (main 2026-07-22, bootstrap 2026-07-01, uy 2026-11-11; aws 5.100.0, archive
2.8.0 / 2.8.1). But no `init` said `-lockfile=readonly`, so a changed constraint or an
`init -upgrade` would fetch a newer provider and rewrite the lock without anyone deciding to.

> **PR-059 (2026-12-13).** No AWS change, nothing to apply.
>
> - `-lockfile=readonly` on every init: CI's `tf-validate` (all three roots), `make bootstrap`,
>   `make tf-init`, `make uy-tf-init`, and the bootstrap README.
> - Checked locally on Terraform 1.15.7: the three roots init with the flag and their locks stay
>   byte-identical; a provider added to the config but missing from the lock fails with
>   "Provider dependency changes detected"; `-upgrade` together with the flag is refused.
> - Upgrading a provider is now a deliberate act: `terraform init -upgrade` by hand, review the
>   lock diff, its own PR. Not before HashiCorp says the signing credentials are rotated.

## PR-060 — The unused `network` module is retired
**Filed 2026-12-17, from the design review (Parada 9).**

**The gap.** `module.network` (a VPC, three subnets, two route tables, three associations and an
S3 gateway endpoint) existed for SageMaker Studio, its only consumer. PR-052 removed SageMaker
on 2026-10-25 and nothing has used the network since: the pipeline runs outside any VPC by
design (D26). It cost $0, since the NAT path behind `enable_internet` was never on, but it was
infrastructure nobody used that still had to be explained.

> **PR-060 (2026-12-17).** Built and planned; not applied. Runbook:
> [`docs/runbooks/PR-060-retire-network.md`](docs/runbooks/PR-060-retire-network.md).
>
> - The `module "network"` block, its three root variables (`aws_availability_zone_a/b`,
>   `enable_internet`), `terraform/modules/network/` and its 3 accepted checkov findings go.
> - Read from the account first: the VPC holds no ENI, only the default security group, no
>   IGW or NAT, and the account has no leftover SageMaker EFS. So nothing outside the state
>   can block the delete.
> - Plan on the branch: **0 to add, 0 to change, 10 to destroy**, all `module.network.*`, with
>   no build churn.
> - README, the diagram, `vpc-separation.md` and `docs/uruguay/DESIGN.md` stop describing a
>   deployed VPC.

> **PR-060 applied (2026-12-18, ~00:00 UTC).** #215 merged with CI green. The VPC was re-checked
> first (0 ENIs, only the default security group). `make deploy` asks for `yes` interactively, so
> it ran as its two halves: a saved plan from `master` (`make tf-plan`: **0/0/10**, all
> `module.network.*`), then `terraform apply tfplan`: **0 added, 0 changed, 10 destroyed** in
> about 10 seconds, then `make upload-glue` (three artifacts identical to the previous versions).
> Afterwards: no `lottery-vpc-prod`, no `module.network` in the state, `make tf-plan` **No
> changes**. Still to see: the next scheduled run of each country.

## PR-061 — The state lock moves from DynamoDB into the state bucket
**Filed 2026-12-17, from the design review (Parada 10a).**

**The gap.** Both stacks lock their state with the DynamoDB table `loteria-tf-locks`. Since
Terraform 1.11 the S3 backend locks with a `<key>.tflock` object next to the state
(`use_lockfile`), and `dynamodb_table` is deprecated: every plan prints a warning. Three PRs, one
apply each, so no two shells ever hold different locks on the same state: **.1** sets both
locks, **.2** drops `dynamodb_table`, **.3** retires the table from bootstrap and adds a
lifecycle rule for the `.tflock` versions.

> **PR-061.1 (2026-12-17).** No AWS change. Runbook:
> [`docs/runbooks/PR-061.1-use-lockfile.md`](docs/runbooks/PR-061.1-use-lockfile.md).
>
> - `use_lockfile = true` next to `dynamodb_table` in both `backend.tf`; `required_version
>   >= 1.11` in both stacks. Bootstrap untouched.
> - Measured on the branch: `init -reconfigure` and a plan of each stack, both `No changes`;
>   each plan left one version and one delete marker on its `.tflock`, the lock taken and
>   released.
> - After the merge: one `terraform init -reconfigure` in `terraform/` (`make tf-init` does
>   not pass it; `make uy-tf-init` already does).

> **PR-061.1 merged (2026-12-18, 00:25 UTC).** #217 with CI green. The main tree ran its one
> `init -reconfigure`; the plan afterwards took both locks and read **No changes**, and
> `main/terraform.tfstate.tflock` got a version and a delete marker from it. The
> `dynamodb_table` warning stays until .2. Next: .2 after a week of plans with both locks
> (around 2026-12-24).

> **PR-061.2 (2026-12-21).** No AWS change. Runbook:
> [`docs/runbooks/PR-061.2-s3-lock-only.md`](docs/runbooks/PR-061.2-s3-lock-only.md).
>
> - `dynamodb_table` leaves both `backend.tf` and `backend.hcl.example`; `make tf-init` and
>   `make uy-tf-init` refuse a `backend.hcl` that still sets it (a `-backend-config` line would
>   bring the DynamoDB lock back without a word, and fail every plan once .3 deletes the table).
> - Three days early, at the owner's request: the main stack had already applied with both
>   locks, Uruguay had planned with both, and no old `backend` block was left anywhere (no
>   open PR, no worktree, CI never initialises a backend).
> - Measured on the branch: `make tf-plan` and `make uy-tf-plan` both `No changes`, no
>   `Deprecated Parameter` warning, each `.tflock` with a new version and delete marker.
> - After the merge: edit the local `backend.hcl`, then one `init -reconfigure` in
>   `terraform/`.

> **PR-061.2 merged and done (2026-12-21).** #231 with CI green. The main tree's `backend.hcl`
> lost its `dynamodb_table` line; one `init -reconfigure`, then `make tf-plan` and
> `make uy-tf-plan` both `No changes` with no `Deprecated Parameter` warning, each `.tflock`
> with a new version and delete marker. The table got no lock item.

> **PR-061.3 (2026-12-21).** Runbook:
> [`docs/runbooks/PR-061.3-retire-lock-table.md`](docs/runbooks/PR-061.3-retire-lock-table.md).
>
> - `aws_dynamodb_table.tf_locks` and its output leave bootstrap, which deletes the table
>   (3 `-md5` digest items, no locks, nothing to back up).
> - `aws_s3_bucket_lifecycle_configuration.tf_state`: one rule per state key on the full
>   `<key>/terraform.tfstate.tflock` prefix; noncurrent versions expire after 1 day, empty
>   delete markers go. The state's own versions stay forever.
> - checkov: 0 new failures; the table's baseline entry goes, and CKV2_AWS_61 on the state
>   bucket now passes.
> - Measured on the branch: bootstrap plan **1 to add, 0 to change, 1 to destroy**.

> **PR-061.3 merged and applied (2026-12-21).** #233 with CI green. From the main tree, a saved
> bootstrap plan (`1/0/1`) applied: **1 added, 0 changed, 1 destroyed**. `loteria-tf-locks`
> answers `ResourceNotFoundException`; the three lifecycle rules are `Enabled`; `bootstrap`,
> `main` and `uy` all plan `No changes`. **PR-061 done:** every stack locks with its `.tflock`
> object only, and no DynamoDB table backs Terraform any more.

## PR-062 — The data bucket leaves the secret
**Filed 2026-12-18, from the design review (Parada 9).**

**The gap.** The secret held the scrape.do token plus two bucket ARNs. A bucket name is not a
secret, and Terraform already passed it to every component as `PARTITIONED_BUCKET`, but the
extractor ignored that env var and read the bucket from the secret, and the transformer used
the secret as a fallback. That fallback was the only reason the transformer's Glue role could
read the secret, and with it the token.

> **PR-062 (2026-12-18).** Built and planned; not applied. Runbook:
> [`docs/runbooks/PR-062-bucket-out-of-secret.md`](docs/runbooks/PR-062-bucket-out-of-secret.md).
>
> - `get_secrets()` becomes `get_scrape_do_token()`. The extractor reads `PARTITIONED_BUCKET`
>   and fails at import if it is unset or empty; the transformer has no fallback, and an empty
>   `--PARTITIONED_BUCKET` is an error.
> - The transformer job loses `--LOTERIA_SECRET_NAME` and its role loses
>   `secretsmanager:GetSecretValue`. The extractor keeps both: it still reads the token.
> - Plan on the branch: **0/5/0** (the job, the policy, the extractor and its zip, plus the
>   known `gold_purge` phantom). `make test`: 1,522 passed, coverage 99.79 %.
> - After a green Thursday, the owner removes the two bucket keys from the secret by hand
>   (runbook §5), which also closes PR-041's follow-up for the simple bucket's key.

> **PR-062 applied and verified (2026-12-18).** #218 merged with CI green. Saved plan from
> `master` **0/5/0**, applied **0/4/0** (the `gold_purge` phantom read back the same hash), then
> `make upload-glue`. Afterwards the job has no `--LOTERIA_SECRET_NAME`, IAM's simulator says
> `implicitDeny` for the transformer's role on the secret and `allowed` for the extractor's,
> and `make tf-plan` reads `No changes`.
>
> - **A manual run instead of waiting for Thursday** (`verify-062-1797555381`, 00:56–01:01
>   UTC): SUCCEEDED. The extractor, on a fresh container, read the token (two proxy calls,
>   HTTP 200) and the bucket from `PARTITIONED_BUCKET` (found Ordinario 3146 already in
>   Silver, so `file: null`); no log line mentions the token. The transformer logged the
>   bucket from its argument and scanned 129 raw files against 129 sorteos. DQ and gold green,
>   gold rows unchanged.
> - **Then the secret was trimmed** (runbook §5, run by Claude at the owner's request): it
>   held 2 keys, not 3, because the simple bucket's key was already gone. The bucket key went;
>   `scrape_do_token` is the only key, the token unchanged, the description updated, the
>   previous version kept as `AWSPREVIOUS`. `get_scrape_do_token()` reads the new payload.
> - Still to see: the first raw write on the new path, on the next Thursday with a new draw.

## PR-063 — The Athena results bucket leaves Lake Formation
**Filed 2026-12-18, from the design review (Parada 3, "rarezas").**

**The gap.** Lake Formation registers the whole Athena results bucket, with
`glue-crawler-role` as its data-access role. The legacy stack created it (2025-07-11) and it
outlived that stack's deletion in PR-015, outside Terraform. It cannot work, because
`glue-crawler-role` trusts only `glue.amazonaws.com`, not Lake Formation. It also has no grants,
no database or table stored under it, and Athena writes results with the caller's IAM
credentials, so nothing uses it.

> **PR-063 (2026-12-18).** Runbook only, nothing in Terraform. Runbook:
> [`docs/runbooks/PR-063-athena-results-lf.md`](docs/runbooks/PR-063-athena-results-lf.md).
>
> - One manual call by the admin user: `deregister-resource` (no grants to revoke).
> - Checked first, read-only: registered with `glue-crawler-role` and hybrid off, 0 grants,
>   the role trusts only Glue, and no database or table points into the bucket.
> - Verified by one query per workgroup: each reads Silver through the registrations that stay
>   and writes its result to the bucket that no longer is registered.

> **PR-063 done (2026-12-18, 01:25 UTC).** #220 merged with CI green; the registration was
> removed (1 registration and 0 grants before). Lake Formation now registers only `silver` and
> `uy/silver`. One query per workgroup afterwards: `lottery-wg` SUCCEEDED (129 sorteos) and
> `lottery-uy-wg` SUCCEEDED (13,084 draws), each result file written to the bucket.

## PR-064 — The bootstrap stack keeps its state in the bucket it created
**Filed 2026-12-18, from the design review (Parada 10b).**

**The gap.** `terraform/bootstrap/` (the state bucket and the DynamoDB lock table) kept its
own state in a local, gitignored file on one laptop with no copy: the same kind of single
point of loss as the legacy state lost before PR-004.

> **PR-064 (2026-12-18).** Built; migration pending. Runbook:
> [`docs/runbooks/PR-064-bootstrap-remote-state.md`](docs/runbooks/PR-064-bootstrap-remote-state.md).
>
> - `backend.tf` with key `bootstrap/terraform.tfstate` and the S3 lock only (this stack owns
>   the DynamoDB table PR-061.3 will delete); `backend.hcl.example`; `required_version >= 1.11`;
>   `make bootstrap` passes the key last, as `uy-tf-init` does; the README documents the first
>   run in a fresh account (local apply, then `-migrate-state`).
> - Done before PR-061.2/.3, by the owner's choice: the backend does not use the table, so the
>   order does not matter, and the state stops living only on the laptop now.
> - Before: local state 5 resources, plan **No changes**, local file backed up.

> **PR-064 migrated (2026-12-18, ~02:01 UTC).** #222 merged with CI green. `backend.hcl` created
> (gitignored), then `init -migrate-state -force-copy`: the state is at
> `bootstrap/terraform.tfstate` (8,513 bytes, the original's size), `state list` shows the same
> 5 resources, and their IDs match the backup. `make bootstrap` afterwards: **No changes**, and
> `bootstrap/terraform.tfstate.tflock` got its versions and delete markers. Terraform left the
> local file empty plus a `.backup`; both went to the backup folder, so no state file remains in
> the working tree. The state bucket now holds `bootstrap/`, `main/` and `uy/` (and the old
> `legacy/`, a pending decision).

## PR-065 — The legacy state leaves the state bucket
**Filed 2026-12-18, from the review of PR-061.1 (finding: `legacy/terraform.tfstate`, 67 versions).**

**The gap.** The state bucket holds the three live states (`main/`, `uy/`, `bootstrap/`) and a
fourth one, `legacy/terraform.tfstate`: the state PR-004 rebuilt by import for the old
`terraform-lottery/Prod` stack. PR-005 to PR-015 moved its resources out and PR-015 deleted the
stack; PR-015's runbook left removing the object as optional. Nothing has written it since
2026-07-13 and no backend points at it.

> **PR-065 (2026-12-18).** Runbook only:
> [`docs/runbooks/PR-065-legacy-state.md`](docs/runbooks/PR-065-legacy-state.md), plus two
> comments in `terraform/backend.tf` and `backend.hcl.example` that still named the key.
>
> - All 67 versions read: serials 1 to 67, the latest with **0 managed resources** (5 data
>   sources only), a peak of 65; no secrets in any version.
> - Backup first, outside the repo: 67 files, size and MD5 checked against S3, with a manifest.
> - The step deletes by version ID from the backup's own listing (an `aws s3 rm` would only add
>   a delete marker), so exactly what was backed up goes, and nothing else.

> **PR-065 done (2026-12-18, 18:48 UTC).** #224 merged with CI green. Right before the step the
> live listing matched the backup's (67 version IDs and ETags, no delete markers). One
> `delete-objects`: **67 deleted, no errors**. After: `legacy/` has 0 versions and 0 markers;
> `bootstrap/` 4, `main/` 122 and `uy/` 25, as before; the main stack's state still reads (104
> resources). The state bucket now holds only the three live states.

## PR-066 — The legacy RDS snapshots and the old CloudTrail trail go
**Filed 2026-12-18, from the Cost Explorer comparison (Parada 13).**

**The gap.** The December bill showed `RDS:ChargedBackupUsage` in an account with no RDS: two
manual MySQL snapshots, `lottery-db-dev-snapshot` and `lottery-db-prod-snapshot`, taken on
2025-06-09 when the first version of the project dropped its database. Looking for other
sources of S3 requests turned up a second leftover: the trail `lottery-cloudtrail-dev`, still
logging, delivering to an S3 bucket, a log group and a role that were all deleted in June 2025.

> **PR-066 (2026-12-18).** Runbook only:
> [`docs/runbooks/PR-066-rds-snapshots-and-trail.md`](docs/runbooks/PR-066-rds-snapshots-and-trail.md).
>
> - **The snapshots were exported to S3 as Parquet before deciding**, because draws the site no
>   longer shows cannot be fetched again. Both exports completed with **no user tables and
>   0 GB**: the December 2024 tables lived on an earlier instance. The temporary bucket, role
>   and KMS key used for the export are gone (the key pending deletion until 2026-12-25).
> - The trail's logging was stopped at 20:01 UTC as a first step; the runbook deletes it and
>   both snapshots.

> **PR-066 done (2026-12-19, 03:18 UTC).** #227 merged with CI green. Right before the step:
> both snapshots `available`, no RDS instance, no export task running, the trail stopped. Both
> `delete-db-snapshot` calls answered `deleted` and `delete-trail` succeeded. After: no manual
> snapshot and no trail in the account.

# Open later (deferred decisions)

These are deliberately *not* on the path to "hiring-manager-ready". Capture once, revisit later.

| ID | Topic | Notes |
|----|-------|-------|
| L1 | Two AWS accounts (dev + prod) for cost separation | Owner prefers separate accounts over Terraform envs. Implement only after the single-account stack is solid. Use AWS Organizations + SCP or run as two independent accounts and rely on per-account billing. |
| L2 | dbt-core on Athena | If Gold logic outgrows raw CTAS, migrate to dbt for lineage + tests + docs. |
| L3 | ML / forecasting feature | Predict winning-number distribution, vendor performance. Showcases MLOps later. |
| L4 | QuickSight asset-as-code | The TF provider for QS is rough. Snapshot dashboard JSON until it improves. |
| L5 | Iceberg / Apache Hudi for Silver | If we ever need MERGE/UPSERT semantics. |
| L6 | Migrate transform off Python Shell (→ Spark `glueetl` or Ray) | The only path to Python 3.10+ / a "Glue 4.0/5.0" runtime — Python Shell caps at 3.9 (see PR-020 outcome). Requires rewriting `loteria.transformer` to PySpark, a new DPU/billing model, and reworked IAM/logging. AWS now publishes a "Migrate from Python shell jobs" guide, so this is the sanctioned long-term direction. Do only when a concrete need (scale, a 3.10-only lib) appears. |
| L7 | Stop installing great-expectations at runtime in the DQ job (was PR-046.1) | **Closed by PR-057 (2026-12-07)**: a zip of wheels from Uruguay's lock, installed with `--no-index --no-deps`; the fix needed neither L6 nor a job image. Filed 2026-09-22 at PR-046's scoping, moved here 2026-09-23. `--additional-python-modules = "great-expectations==${var.great_expectations_version}"` pins the version and nothing beneath it, so the gate's dependency set is resolved fresh every Thursday and recorded nowhere — there is no artifact to hash. Pinning ~40 packages into that argument is the wrong fix: it is a production change that adds to a start-up already burning ~21 min of a 60-min timeout in its worst observed case (PR-033.1/.2). The right fix is to ship GX inside the artifact (a job image, or vendored into `--extra-py-files`), which removes the resolution *and* the start-up together. **Pairs with L6** — same root cause, same move. |
| L8 | Incremental Gold: the four tables + the three aggregates (was PR-043.2 / .3) | Moved here 2026-09-23. Fault C from the 2026-09-14 audit. **PR-043.1 stays on the path** and is the gate for this: it measures bytes scanned and projects to 2× and 10× Silver, and "keep the full rebuild" is a verdict it is allowed to reach. Do this when 043.1's numbers say the rebuild has stopped being a rounding error. **043.1 has now run (2026-09-27) and the verdict is KEEP** — Athena's 10 MiB-per-query minimum holds the whole year at $0.019 even at 10× Silver, so the three tripwires in `docs/runbooks/PR-043-gold-incremental-spike.md` §8 are what should reopen this, not the calendar. The plan is already written at PR-043.2/.3 — including the one thing not to lose, that `INSERT INTO` collides with PR-042's generations and the collision must be resolved in writing before any SQL changes. |

---

# PR Tracker

Update as work lands. Statuses: `todo`, `in-progress`, `merged`, `blocked`, `dropped`,
`split`, `deferred`.

> **`dropped` vs `deferred`, since 2026-09-23 uses both.** `dropped` means the work will not
> happen and nothing replaces it, or something already did it better — the row stays so
> nobody re-proposes it. `deferred` means it is still worth doing but is off the path to
> closing this repo; every deferred row names its **Open later** ID, and that is where the
> reasoning lives. Neither is a synonym for "todo we gave up on": see the **Close-out**
> section for why each one moved.

| PR | Title | Status | Link |
|----|-------|--------|------|
| 001 | Repo hygiene baseline | merged | [PR #2](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/2) |
| 002 | Inventory + protect prod buckets | merged | [PR #3](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/3) |
| 003 | Bootstrap remote state backend | merged | [PR #4](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/4) |
| 004 | Move state to remote backend | merged | [PR #5](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/5) |
| 005 | Import buckets + prevent_destroy | merged | [PR #6](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/6) |
| 006 | Module skeleton + root caller | merged | [PR #7](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/7) |
| 007 | Migrate `storage` module | merged | [PR #8](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/8) |
| 008 | Migrate `network` module | merged | [PR #9](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/9) |
| 009 | Migrate `iam` module | merged | [PR #10](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/10) |
| 010 | Migrate `etl-lambda` module | merged | [PR #11](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/11) |
| 011 | Migrate `etl-glue` module | merged | [PR #12](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/12) |
| 012 | Migrate `catalog` + `orchestration`, kill dup EventBridge | merged | [PR #13](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/13) |
| 013 | Codify Lake Formation | merged | [PR #14](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/14) |
| 014 | Observability placeholder + SNS | merged | [PR #15](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/15) |
| 015 | SageMaker optional, delete old TF folder | merged | [PR #16](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/16) |
| 016 | `src/` consolidation | merged | [PR #18](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/18) |
| 017 | Parameterize hard-coded config | merged | [PR #19](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/19) |
| 018 | Structured JSON logging | merged | [PR #20](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/20) |
| 019 | Lambda Layer for deps | merged | [PR #21](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/21) |
| 020 | Glue runtime spike (stay on Python Shell 3.9) | merged | [PR #23](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/23) |
| 021 | Gold SQL files | merged | [PR #24](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/24) |
| 022 | Wire Gold into Step Function | merged | [PR #25](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/25) |
| 023 | Log retention | merged | [PR #26](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/26) |
| 024 | CloudWatch dashboard | merged | [PR #27](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/27) |
| 025 | Alarms | merged | [PR #29](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/29) |
| 026 | Scraper HTTP status metric | merged | [PR #28](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/28) |
| 026.1 | **Fix `startCrawler` ↔ gold CTAS race** (correctness defect — gold can silently miss the newest sorteo) | merged | [PR #30](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/30) |
| 027 | S3 object-count emitter (optional) | merged | [PR #31](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/31) |
| 028 | SNS email subscription | merged | [PR #32](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/32) |
| 029 | pytest skeleton + parser tests | merged | [PR #34](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/34) |
| 030 | Transformer tests with moto | merged | [PR #35](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/35) |
| 031 | Scraper contract canary | merged | [PR #36](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/36) |
| 031.1 | **Restore the scraper** (outage 2026-08-20 → 2026-08-27: Cloudflare profile + site redesign moved the prize list + no retries) | applied + merged | [PR #42](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/42) |
| 031.2 | **Drop `render=true`** (outage 2026-09-24: the parameter PR-031.1 added became the one Cloudflare rejects — 8 × `502 ROTATION_FAILED` at 57.5 s, while `GT`+`super` alone answered 200 in 9.7 s). Also halves the credit cost and puts a drift guard on the canary's proxy profile | **applied + verified** — merged 2026-09-24 (env set by hand that evening), terraform caught up by the 041.2 deploy; live Lambda reads `SCRAPE_RENDER=false`, `GT`, `super=true` (verified 2026-09-27) | [PR #65](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/65) |
| 031.3 | **Gold swap sent Glue a field Glue rejects** (found 2026-09-24 recovering 031.2's stranded sorteo): `_table_input` was a denylist, Glue's GetTable grew `IsMaterializedView`, `PromoteGold` died with `ParamValidationError`. Both inputs are allowlists now, guarded against botocore's own shapes | **applied + verified** (2026-09-27) — the allowlist is what let `PromoteGold` succeed on the `verify-partitions` run | [PR #66](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/66) |
| 032 | GE Silver suite | merged | [PR #37](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/37) |
| 033 | DQ gate in Step Function | **applied + verified** (2026-09-16 apply; both directions exercised 2026-09-16/20) | [PR #46](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/46) |
| 033.1 | **Fix what the first real runs exposed** — 22-min startup vs a 30-min timeout, and a per-job log group that stayed empty | applied + merged (2026-09-20) | [PR #49](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/49) |
| 033.2 | **The fix for 033.1's defect B did not work in prod** — the CloudWatch handler fed its own boto3 chatter back into itself and disabled itself; group had a stream and zero events | **applied + verified** (2026-09-20) | [PR #50](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/50) |
| 034 | GitHub Actions CI | merged | [PR #45](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/45) |
| 035 | **Coverage ratchet** — 70 → 98 (roadmap asked 85; the convention is the number the suite achieves). Rescued from the stranded branch + the extractor rebuilt for the post-redesign markup | merged | [PR #52](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/52) |
| 035.1 | **Three defects the coverage work found** — `A` dead idempotency guard · `B` unanchored draw-date regex · `C` malformed header kills the batch. **A and B stay on the path**; C is PR-044's | `A`+`B` **merged + deployed** (2026-09-23) · `C` → PR-044 | [PR #62](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/62) |
| 036 | README rewrite — absorbs 037's residue (kill the NAT images) and 038's six decisions as an index. **Do last** | **built** (2026-11-23), no AWS change: rewritten in the order above, `challanges_faced.md` → `docs/challenges.md`, `aws_etl_setup.md` and the three old images deleted | [PR #181](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/181) |
| 036.1 | **Publish `layouts/diagram.html` on GitHub Pages**: a `pages.yml` workflow deploys `layouts/` on push to master. Portfolio-facing. Do right before 036, so the README links the live URL. Owner: switch Pages source to GitHub Actions (web UI) | **merged + LIVE** (2026-10-11) — the first `pages` run failed (merged before the Pages source was set: `configure-pages` → 404); owner set Source = GitHub Actions and re-ran it → green; all 5 files serve 200 at [the live URL](https://angeldhackerman.github.io/Lottery_End_To_End_ETL_Data_Pipeline/) | [PR #90](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/90) |
| 036.2 | **The live diagram still flagged fixed defects** — «Resaltar defectos» lit the extractor + CloudWatch (both closed by PR-047), and the bucket's five prefix chips never dimmed (drawn loose on the canvas, outside the node group). Chips now live inside the bucket's group; `BAD` = the simple bucket only; stale texts re-read against the account 2026-10-11 | **merged + LIVE** (2026-10-12) | [PR #91](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/91) |
| 036.3 | **Diagram legend + the defect tables** — the «sin conexión» cross was red (= «defecto anotado» in the legend) for a deliberate decision, and it plus the canvas notes never dimmed under the spotlights: now grey, with a tooltip, its legend the ✕ note, dimmed with the rest. Audit table: 042.2 folded into 042 (the «cinco» table had six rows), intro cut to the closing rule. Phase 9 gets its own table (047/048 amber = deployed, verified by the 10-15 run; 049 red = still open in prod; 050 green) instead of a loose paragraph | **merged + LIVE** (2026-10-12) — no AWS change | [PR #92](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/92) |
| 036.4 | **The diagram after the 3139 run and PR-049's deploy** — Phase 9's table had 047/048 amber ("awaiting the 10-15 run") and 049 red ("deploys 10-15"); every count, the live Gold generation, the last run, the lineage runs and the gate's scope were dated 10-08/10-11. Now 047/048 green, 049 amber until the 10-22 run; the gate shows 29 expectations and the referential rule; the lake is current through 3139; «Resaltar lo nuevo» moves from the lineage (045) to Phase 9 (extractor, transformer, gate, CloudWatch). Every figure re-read from the account on 2026-10-15 | **built** (2026-10-15) — no AWS change; ships on merge via `pages.yml` | [PR #99](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/99) |
| 037 | ~~Diagrams in draw.io~~ — superseded by `layouts/diagram.html` | **dropped** (2026-09-23) | — |
| 038 | ~~ADRs~~ — the content already exists; the index folds into 036 | **dropped** (2026-09-23) | — |
| 039 | **Fill in the Makefile** + `.envrc.example` (from 040) — no target prints TODO; `make secrets` got its script (create-only, refuses if the secret exists); `deploy` = build → apply → upload the 3 Glue artifacts, closing the silent Glue drift; `lint` runs CI's three commands. `make tf-plan` = `No changes` | merged | [PR #61](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/61) |
| 040 | `.envrc.example` → folded into 039 · "fresh-account deploy verified" badge → **dropped**, say it is untested instead | **split** (2026-09-23) | — |
| *Phase 8 — work in the order below (**8A → 8E**), not by number.* | | | |
| 041 | **8A** · Retire the `simple` bucket (fault A) — `.1` stop writes · `.2` strip config (+ the SageMaker grant repointed, + the runbook PR-041 never got) · `.3` tear down *(irreversible)* | `.1` **applied** (2026-09-20) · `.2` **applied** — verified 2026-09-27: the Glue job's args are down to `RAW_PREFIX`/`PARTITIONED_BUCKET`/`LOTERIA_SECRET_NAME`, the three simple-bucket args gone · `.3` **done 2026-10-22** — abort condition held (347); the owner emptied (540 versions + 2 delete markers) and deleted the bucket, `head-bucket` → 404; Terraform forgets it via `removed` blocks, plan `0/0/0` | [#53](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/53) · [#64](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/64) · [#104](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/104) |
| 042 | **8B** · Atomic Gold publication (fault B) — `.1` build beside + swap · `.2` retire generations | `.1` **applied + VERIFIED in prod** — the fourth attempt of 2026-09-24 (`verify-partitions-1790301220`) SUCCEEDED; all 7 tables on one generation, `geo_winnings`' 3 partitions aligned with its table, every table non-empty (re-read 2026-09-27) · `.2` **applied + VERIFIED in prod** ([#71](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/71)) — run `verify-042-2-1790534766` (2026-09-27, SUCCEEDED in 8m31s) retired 12 dead generations, kept `verify_partitions` as the rollback on all 7 tables, and left the flat layout untouched · `.3` **applied + merged** (2026-09-24) · `.4` **merged (#69) + applied** — the singular partition actions are live in `lottery-gold-purge-policy-prod` | [PR #55](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/55) · [#68](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/68) · [#69](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/69) |
| 045 | **8C** · Lineage columns in Silver (fault F) — `.1` write them · `.2` make them queryable | `.1` **merged + deployed + VERIFIED in prod 2026-10-08** ([#73](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/73)) — sorteo 3138's two Parquets carry `run_id` = the scheduled execution's name, `source_key`, `ingested_at`, `parser_version 1`; gate PASS with the lineage expectations on real rows · `.2` **applied 2026-10-04 + VERIFIED 2026-10-08** ([#79](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/79)) — 119 partitions, `silver_lineage_runs` answers *two runs*: the NULL one (118 sorteos, 124,447 premios) and 2026-10-08's (1 sorteo, 890 premios); Gold rebuilt to 3138 on the declared schema | [#73](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/73) · [#79](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/79) |
| 044 | **8D** · `quarantine/` for rejected rows (fault E) — `.1` make the loss visible · `.2` persist the rejects | `.1` **merged + deployed + VERIFIED in prod 2026-10-08** ([#74](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/74)) — baseline measured (6.50% rejects, of which **1 line in 145,680** is unexplained); on 3138 the counters logged `lines_total 1047 / parsed 967 / rejected 80`, all 80 `section_header`, `unrecognised 0` · `.2` **applied 2026-09-27 + VERIFIED 2026-10-08** ([#76](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/76)) — quarantine store + **PR-035.1's defect C**, table defined in Terraform not crawled; the writer ran and logged `quarantined: 0`, `quarantine/` empty, both alarms `OK` | [#74](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/74) · [#76](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/76) |
| 043 | **8E** · Incremental Gold (fault C) — `.1` **measure** (on the path) · `.2` `.3` → **Open later L8** | `.1` **merged — verdict: KEEP the full rebuild** (2026-09-27, docs-only, nothing to apply): 4.84 MiB scanned per run, +36.6 KB per draw, but Athena's 10 MiB-per-query floor puts the whole year at **$0.019** and keeps it there at 10× Silver, while `BuildGold` spends 9% of its 179 s scanning — the rewrite would add minimum-billed statements to save nothing. Three tripwires recorded · `.2`/`.3` deferred (2026-09-23) | [#78](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/78) |
| 046 | Pin transitive deps so `make build` is reproducible (found at 042.1's apply) — extractor locked with hashes; the owed `idna` bump rode along | **applied + verified** (2026-09-23) | [PR #59](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/59) |
| 046.1 | ~~Stop installing great-expectations at runtime~~ — same root cause as L6, moved to **Open later L7** | **deferred** (2026-09-23) | — |
| 046.2 | **The shell's umask leaked into every zip** — a leftover `umask 077` made identical code plan `1/4/1` (layer replace + extractor) at the 2026-10-22 deploy, and 0600 files can fail Lambda's import. `_zipdir.py` normalises modes to 0644/0755 | **merged** (2026-10-22) — builds under umask 022 and 077 are byte-identical to the deployed zips; no AWS change | [PR #105](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/105) |
| 046.3 | **The layer depended on which `pip` built it** — `bin/idna` and `bin/normalizer` carried the shebang of the interpreter that ran pip, so a shell with `.venv` first on `PATH` built a different zip and PR-052's plan wanted to replace the layer. Found 2026-10-25 | **applied + verified** (2026-10-25) — the second `make deploy` published `loteria-deps-prod:7` and the plan afterwards is `No changes`; CI's fresh-venv build gave the same hash as this machine (`1c923b87…`). Built: `site-packages/bin/` and its RECORD lines are dropped; builds with `/usr/bin/pip` and a fresh venv are byte-identical, and CI now builds a third time from a fresh venv. ⚠️ The next deploy replaces the layer ONCE (2 files fewer than `loteria-deps-prod:6`) | [PR #110](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/110) |
| *Phase 9 — added 2026-10-03. **050 first; 047 → 048 → 049 after the 2026-10-08 run** — which happened and verified 044/045, so 047 is next.* | | | |
| 047 | **Extractor Retry misses the proxy 502** (a `ValueError`, not in `ErrorEquals`) + the alarm description that still says "no Retry/Catch". Filed in PR-031.2 | **applied 2026-10-09 + deploy verified** — `ProxyRetryableError` (429/5xx) + a 300 s × 3 retrier. Deployed ASL carries both retriers, the live Lambda zip has both classes, all three alarm texts rewritten. The retry path itself waits for a real 502; **10-15 run (sorteo 3139): no regression** — extractor succeeded on its first attempt (6 s), no retrier fired | [PR #86](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/86) |
| 048 | **`transform()` reads `bucket_name`, writes the global `partitioned_bucket`**. Filed in PR-030 | **applied 2026-10-09** — writes to `bucket_name`, `main()` stops mutating the global; the deployed Glue zip (01:29:40Z) carries both. **verified end to end 2026-10-15** — sorteo 3139's Silver landed in the prod bucket during the run; DQ PASS on 120 files | [PR #88](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/88) |
| 049 | **DQ gate: referential integrity** — every `premios.numero_sorteo` in `sorteos`. Filed in PR-032 | **applied 2026-10-15 + deploy verified** — green on prod Silver (premios 13 → 14 expectations), red on an orphan. Apply `0/2/0` (the plan's 3rd change was the `gold_purge` phantom); the deployed `loteria_dq_lib.zip` carries `referential_checks`, and the gate from a checkout gives 14 expectations, PASS on 120 files. **verified 2026-10-22** — the first gated run (Extraordinario 416) passed with premios at 14 expectations, 127,837 rows from 121 files; lineage sums match | [PR #89](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/89) |
| 049.1 | **#103 committed the whole Uruguay bronze to master** — 21,174 files under `data/uy/` (1.1 GB, incl. `manifest.sqlite`), now on the public `origin/master`. Since the beta branch ignores the path, every switch master → `loteria-uruguaya-test` deleted the local bronze | **merged** (2026-10-25, then synced into the beta branch by #108; switching branches no longer deletes the bronze). Built: untracked + `/data/uy/` ignored on master with the beta branch's exact `.gitignore` block (so the later sync merges clean); files stay in history. ⚠️ the `pull` that brings the merge deletes the local copy — restore from the backup | [PR #107](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/107) |
| 050 | **ruff could rewrite Glue code into 3.10+** — per-file-ignores for the 3.9/3.11 trees + a test that derives the transform job's import closure. Filed in PR-045.1 | **merged** (2026-10-04), no AWS change | [PR #81](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/81) |
| 051 | **The scrape.do token rode out in every `ConnectionError`, and over plain HTTP** — `requests` embeds the failed URL, token included, and `fetch_via_proxy` re-raised it into the Lambda log and the Step Functions history; `BASE_PROXY_URL` was `http://`. Found in the 2026-10-24 security audit | **applied + verified** (2026-10-25) — the owner's `make deploy`; the deployed `loteria/extractor/scraping.py` has `BASE_PROXY_URL = "https://api.scrape.do/"` and `_scrubbed`. The first real HTTPS fetch is the Thursday 2026-10-29 run. Built: re-raised with the token scrubbed and the class kept (the Retry matches it); HTTPS in the extractor and the canary; CloudWatch search for `"token="` came back empty, so no rotation. No AWS change until the next `make deploy` ships the extractor zip | [PR #106](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/106) |
| 052 | **SageMaker removed** — the always-created `lottery-sagemaker-execution-role-prod` (AmazonSageMakerFullAccess + CloudWatchLogsFullAccess), its 2 policies, 4 attachments, the `sm-studio-sg-prod` SG, `module.sagemaker`, `enable_sagemaker` and `make sagemaker`. Found in the 2026-10-24 security audit; the owner never used it after the simple bucket went | **applied + verified** (2026-10-25) — the owner's `make deploy` (`0/3/8`); the role is `NoSuchEntity` afterwards. Both domains, the 12 QuickSetup roles, 2 empty buckets, a log group and the projects portfolio were deleted by hand with the owner's approval; only the account's service-linked role and another project's role remain. Built: read-only plan `0/3/8`: the 8 SageMaker destroys + PR-051's extractor update + the known `gold_purge` phantom. The two domains outside Terraform are deleted by the owner, by hand | [PR #109](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/109) |
| 053 | **CI supply chain** — every GitHub Action pinned to a commit SHA (26 references, each verified to sit on its repository's default or release branch) and a `.github/dependabot.yml` for Actions and pip. Findings B and E of the 2026-10-24 security audit | **merged** (2026-10-25), no AWS change | [PR #113](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/113) |
| 053.1 | **Dependabot scoped to what is installed** — its first run opened 11 PRs, mostly duplicates and bumps of files nothing installs. One pip entry, `glue.txt` and `dq.txt` excluded, great-expectations ignored, pip grouped | **merged** (2026-10-26), no AWS change | [PR #126](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/126) |
| UY | **Uruguay extension (DNLQ)** — a second pipeline in the same repository for Uruguay's official draws (5 de Oro, Quiniela, Tómbola): its own code (`src/sorteos/`), data prefix (`uy/`), catalog database and Terraform stack (`terraform/uy/`). It has its own plan and tracker, [`roadmap-uruguay.md`](./roadmap-uruguay.md) (UY-000 … UY-050); this row only points to it. Nothing of Santa Lucía changes: no file under `src/loteria/` or the main `terraform/` stack is touched, the four Santa Lucía artifacts build byte-identical from `master` and from the merged tree, and its suite alone stays at 534 tests / 98.99 % | **merged** (2026-11-23): built on `loteria-uruguaya-test` and deployed since 2026-11-09; gate G4 met — the 14 unattended nightly runs from 2026-11-09 to 2026-11-22 all `SUCCEEDED`, with the five Uruguay alarms in `OK` throughout | — |
| 054 | **The code bucket keeps its previous versions** — `lambda-code-zip-prod` (the extractor zip and layer, the Glue artifacts, Uruguay's DQ script and wheels) gets versioning, a Terraform-declared public-access block, and a lifecycle that expires noncurrent versions after 90 days. Finding C of the 2026-10-24 security audit, the last one open | **applied + verified** (2026-11-23, after G4) — the reviewed plan `3/0/0` applied as is; versioning `Enabled`, the four public-access flags on, the lifecycle rule enabled; the main stack and `terraform/uy` both plan `No changes` afterwards. Three checkov findings leave the baseline | [PR #177](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/177) |
| 055 | **Santa Lucía's gold, all or nothing** — `BuildGold` publishes table by table with no row count, so a failure midway mixes two weeks and a bug can publish an empty table. Santa Lucía moves onto Uruguay's `sorteos.core.gold.Builder`: `.1` the Builder reads PR-042's slugs and drops old partition entries · `.2` Santa Lucía runs on it · `.3` clean-up. Filed at Parada 6 of the design review | `.1` **merged** (2026-12-06), no AWS change · `.1.1` **merged** (2026-12-06): the Builder finds Santa Lucía's folders (`gold/draw_summary/`, not `gold/gold_draw_summary/`) · `.2` **merged + verified** (2026-12-07): one manual run, all seven tables swapped together, three partitions dropped per partitioned table, `e8dc`'s generation retired · `.3` **merged + applied** (2026-12-10) after the scheduled run of that day came out green on the same silver; applied `0/3/4`, plan afterwards `No changes`; the Step Functions role holds no Lake Formation grant and `gold/` only `run=` generations | [PR #199](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/199) · [PR #200](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/200) · [PR #201](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/201) · [PR #203](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/203) |
| 056 | **The deployed locks are audited** — Dependabot and the dependency graph do not read `.lock` files, so deployed transitives went unwatched. `pip-audit` on every lock in CI and weekly; certifi and soupsieve bumped in three deployed locks. Filed at Parada 12 of the design review | **merged + applied** (2026-12-10): Santa Lucía `1/2/1` (the `gold_purge` phantom read back to the same hash), Uruguay `0/4/0` (it also shipped PR-055.1's `Builder` to the UY gold Lambda); both plans `No changes` afterwards; the UY run of that night green on all four steps. Santa Lucía's run of 2026-12-17 green too, the first on layer `:9` | [PR #204](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/204) |
| 057 | **Santa Lucía's DQ gate stops installing from PyPI** — a PyPI outage was a false DQ failure and no gold; GX now comes from a zip of wheels built from Uruguay's lock, `--no-index --no-deps`. Closes L7. Filed at Parada 11 of the design review | **merged + applied + verified** (2026-12-11): applied `1/1/0`, plan afterwards `No changes`; one run of the job alone PASS with the same counts, the install 26 s → 7 s and no PyPI; the total start-up did not move (87 s against 79 s), so `dq_timeout_minutes` stays until more runs are measured. Scheduled runs of 2026-12-17 and 2026-12-24: 86 s both. The timeout goes down in PR-069 | [PR #205](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/205) |
| 058 | **The legacy `processed/` prefix is retired** — the pre-PR-012 Parquet copy (267 versions, every draw also in `silver/`) and what hung off it, all outside Terraform: 2 crawlers, 2 Glue tables with their Lake Formation grants, 3 Lake Formation locations with 5 grants. Runbook only, every step by hand | **merged + done** (2026-12-17): §3 checks clean (267 versions / 0 markers, nothing only in `processed/`, no view reads the tables); §4a–c by the admin user, each ending at 0; §4d by root, 0 versions and 0 markers left; Athena still reads Silver, `terraform plan` `No changes`. Same day, the 2 orphan Lake Formation locations of the retired crypto project and their 5 grants removed | [PR #207](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/207) |
| 059 | **Terraform installs only the providers the lock names** — every `init` (CI and Makefile) runs with `-lockfile=readonly`, so a provider missing from or not matching the committed lock fails instead of rewriting it. Prompted by the December 2026 HashiCorp CI breach (release-signing credentials stolen) | **merged** (2026-12-13): no AWS change; no Terraform CLI or provider upgrade until HashiCorp says the signing keys are rotated | [PR #211](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/211) |
| 060 | **The unused `network` module is retired** — the VPC, subnets, route tables and S3 endpoint that only SageMaker Studio used (removed in PR-052). $0 today, but infrastructure with no consumer. Plan `0/0/10` | **merged + applied + verified** (2026-12-24): applied `0/0/10` from a saved plan on 2026-12-18, the VPC is gone, plan afterwards `No changes`; the next runs of both countries were green | [PR #215](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/215) |
| 061 | **The state lock moves from DynamoDB into the state bucket** — `dynamodb_table` is deprecated since Terraform 1.11; `use_lockfile` locks with a `.tflock` object next to the state. Three PRs: .1 both locks, .2 S3 only, .3 the table leaves bootstrap | **merged + applied** (2026-12-21): .1/.2/.3 done; every stack takes only the S3 lock, the table is deleted (bootstrap `1/0/1`), `.tflock` lifecycle rules on, all three stacks `No changes` | [PR #217](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/217) · [PR #231](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/231) · [PR #233](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/233) |
| 062 | **The data bucket leaves the secret** — the extractor and the transformer read the bucket from `PARTITIONED_BUCKET` only; the transformer's role loses `secretsmanager:GetSecretValue`, so only the extractor can read the token. The owner trims the secret by hand after a green Thursday | **merged + applied + verified** (2026-12-18): applied `0/4/0`; manual run green with the bucket from the environment; the secret now holds only the token. First new draw written to `raw/` on this path: 3147, 2026-12-24 | [PR #218](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/218) |
| 063 | **The Athena results bucket leaves Lake Formation** — a leftover registration from the legacy stack, outside Terraform, with a role Lake Formation cannot assume, no grants and no tables. One `deregister-resource` | **merged + done** (2026-12-18): deregistered; both workgroups still read Silver and write their results | [PR #220](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/220) |
| 064 | **The bootstrap stack keeps its state in the bucket it created** — key `bootstrap/terraform.tfstate`, S3 lock only; until now a local file on one laptop. Nothing changes in AWS but one new object | **merged + done** (2026-12-18): migrated; same 5 resources and IDs, `make bootstrap` `No changes` with the S3 lock | [PR #222](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/222) |
| 065 | **The legacy state leaves the state bucket** — `legacy/terraform.tfstate`, the state PR-004 rebuilt for `terraform-lottery/Prod`, emptied by PR-005 to PR-015 (latest version: 0 managed resources, no secrets in any of its 67 versions) and unwritten since 2026-07-13. Backed up locally, then every version deleted. Runbook only | **merged + done** (2026-12-18): 67 versions backed up and deleted; `legacy/` empty, the other three prefixes unchanged | [PR #224](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/224) |
| 066 | **The legacy RDS snapshots and the old CloudTrail trail go** — two manual MySQL snapshots from 2025-06-09 (the only RDS charge left, ~$0.12/month) and the trail `lottery-cloudtrail-dev`, whose bucket, log group and role were all deleted in June 2025. Both outside Terraform. Exported first: neither snapshot has a user table | **merged + done** (2026-12-19): both snapshots and the trail deleted; no manual snapshot and no trail left | [PR #227](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/227) |
| 067 | **`deps audit` accepts one pillow CVE** — CVE-2026-137940 (ImageMath, published 2026-12-22) turned a required check red with no fixed release to bump to. Ignored by ID, with the reason next to the flag: pillow ships only in Uruguay's silver image and nothing there uses ImageMath. Goes away with the first fixed pillow | **merged** (2026-12-23): `deps audit` green again on `master`. Still to do: remove the flag when a fixed pillow is released | [PR #239](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/239) |
| 068 | **Dependabot's pip job works again** — every run since 2026-11-23 failed: that day the Uruguay files reached `master`, and Dependabot does not download a `-c` constraint that ends in `.lock`. The four files it cannot read or must not bump join `exclude-paths`. Uruguay's version bumps stay manual; `deps audit` still covers its locks | **merged + verified** (2026-12-24): the pip run right after the merge was green, the first since 2026-11-16 | [PR #241](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/241) |
| 069 | **Santa Lucía's DQ job stops at 15 minutes, not 60** — the 60 covered 20-22 minute start-ups seen only on 2026-09-16, while GX came from PyPI (gone since PR-057). The 25 runs since then took 174 s at most. The validation moves from `>= 30` to `>= 5`. Plan `0/1/0` | **merged + applied** (2026-12-24): applied `0/1/0`, the live job has `Timeout` 15, plan afterwards `No changes`. First run under it (manual, the same day): green in 120 s | [PR #243](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/243) |
| 070 | **The scrape.do token moves to SSM Parameter Store** — Secrets Manager cost $4.80 a year for rotation, replication and resource policies nobody used. A SecureString under `aws/ssm`, created by hand; Terraform only builds its ARN. The extractor's role gets `ssm:GetParameter` on that parameter and loses its Secrets Manager grant. The secret is deleted later, with a 30-day window | **merged + applied** (2026-12-24): applied `0/4/0` (plan `0/5/0`, one phantom), plan afterwards `No changes`; the role reads the parameter and no longer the secret; a manual run was green end to end, with the token from SSM on a cold start. Still to do: delete the secret after a green scheduled Thursday, 2026-12-31 at the earliest | [PR #244](https://github.com/AngelDHackerman/Lottery_End_To_End_ETL_Data_Pipeline/pull/244) |
