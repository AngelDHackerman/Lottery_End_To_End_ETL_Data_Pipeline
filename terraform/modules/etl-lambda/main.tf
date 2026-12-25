# Module: etl-lambda
# The extractor Lambda function (scrapes loteria.org.gt) and its deployment artifact.
# Migrated from terraform-lottery/Prod/lambdas.tf in PR-010 via cross-state
# `terraform state rm` (legacy) + `terraform import` (here) — the function is NOT
# recreated. See docs/runbooks/PR-010-lambda-migration.md.
#
# PR-010 also changes the function's environment on purpose (an in-place update, not a
# no-op): the PARTITIONED_BUCKET value switches from a bucket ARN to a bucket NAME, and
# LOTERIA_SECRET_NAME is added. (SIMPLE_BUCKET was carried the same way until PR-041.2
# removed it along with the write it fed.) As of PR-017 the extractor code consumes
# LOTERIA_SECRET_NAME (via loteria.common.aws_secrets) to locate the Secrets Manager
# secret; the region comes from AWS_REGION, which the Lambda runtime sets automatically.
# As of PR-062 the code reads its bucket from PARTITIONED_BUCKET and only the scrape.do
# token from the secret. PR-070 moved that token to SSM Parameter Store, and
# SCRAPE_DO_PARAMETER_NAME replaced LOTERIA_SECRET_NAME.

# PR-019 splits the single fat artifact in two: `loteria/` ships in the function zip and
# its third-party deps (requests, beautifulsoup4) ship in a layer. Build both with
# `make build` BEFORE applying — see docs/runbooks/PR-019-lambda-layer.md.
#
# PR-023 takes ownership of the function's CloudWatch log group so it has a retention
# policy instead of AWS's "never expire" default. The group already exists in prod (Lambda
# auto-created it on the first invocation), so it must be IMPORTED — see
# docs/runbooks/PR-023-log-retention.md.

locals {
  # Named once so the log group can be declared BEFORE the function it belongs to.
  # Referencing aws_lambda_function.*.function_name here would invert the dependency and
  # let a fresh deploy invoke the function before its group exists (AWS would then
  # auto-create an unretained group and the apply would fail on the collision).
  function_name  = "lottery-extractor-${var.environment}"
  log_group_name = "/aws/lambda/${local.function_name}"
}

# Explicit log group: created here rather than implicitly by the first invocation, purely
# so retention_in_days is set. AWS reuses a pre-existing group with the canonical name.
resource "aws_cloudwatch_log_group" "extractor" {
  name              = local.log_group_name
  retention_in_days = var.log_retention_days

  tags = {
    Name        = local.log_group_name
    Environment = var.environment
    Project     = "Lottery ETL"
    Owner       = "Angel Hackerman"
  }
}

# The function's code-only artifact, uploaded from the locally built zip.
resource "aws_s3_object" "lambda_package" {
  bucket = var.lambda_code_bucket
  key    = var.lambda_zip_key
  source = var.lambda_zip_path
  etag   = filemd5(var.lambda_zip_path)
}

# The dependency layer's artifact. Separate S3 object so a code change no longer
# re-uploads the deps, and vice versa.
resource "aws_s3_object" "lambda_layer" {
  bucket = var.lambda_code_bucket
  key    = var.lambda_layer_zip_key
  source = var.lambda_layer_zip_path
  etag   = filemd5(var.lambda_layer_zip_path)
}

# Layer versions are immutable: a new source_code_hash publishes version N+1 rather than
# mutating N. `create_before_destroy` makes Terraform publish the new version and repoint
# the function BEFORE deleting the old one — the default destroy-then-create order would
# briefly delete the version the live function is still using.
resource "aws_lambda_layer_version" "loteria_deps" {
  layer_name = "loteria-deps-${var.environment}"
  s3_bucket  = var.lambda_code_bucket
  s3_key     = aws_s3_object.lambda_layer.key
  # Publish from the object we just uploaded, not whatever S3 held before this apply.
  source_code_hash = filebase64sha256(var.lambda_layer_zip_path)

  compatible_runtimes = ["python3.12"]
  # charset_normalizer is the only non-pure-python dep, and pip resolves its wheel for
  # the *build host*. Its mypyc .so is therefore x86_64-linux-specific; declaring the
  # arch keeps this layer off arm64 functions, where that .so is dead weight and the
  # package silently falls back to its slower pure-python path.
  compatible_architectures = ["x86_64"]

  description = "requests + beautifulsoup4 for the extractor (pinned in requirements/extractor.txt)"

  lifecycle {
    create_before_destroy = true
  }
}

# Lambda: Extractor
resource "aws_lambda_function" "extractor_lambda" {
  function_name    = local.function_name
  s3_bucket        = var.lambda_code_bucket
  s3_key           = aws_s3_object.lambda_package.key
  source_code_hash = filebase64sha256(var.lambda_zip_path)

  # PR-016: the zip carries the `loteria` package at its root (was a bare `extractor/`),
  # so the handler path gains the package prefix. Rebuild the zip (`make build`) BEFORE
  # applying.
  handler     = "loteria.extractor.lambda_handler.lambda_handler"
  runtime     = "python3.12"
  timeout     = 120
  memory_size = 1024
  role        = var.lambda_exec_role_arn

  # PR-019: requests/beautifulsoup4 now arrive via the layer, mounted at /opt.
  layers = [aws_lambda_layer_version.loteria_deps.arn]

  environment {
    variables = {
      # PARTITIONED_BUCKET is a bucket NAME, and what the extractor writes to (PR-062).
      # SCRAPE_DO_PARAMETER_NAME says where the token is, never the token (PR-070). REGION is
      # retained for reference; aws_secrets reads the region from AWS_REGION, which the
      # Lambda runtime sets automatically.
      PARTITIONED_BUCKET       = var.partitioned_bucket_name
      REGION                   = var.region
      SCRAPE_DO_PARAMETER_NAME = var.scrape_do_parameter_name

      # PR-041.2 removed SIMPLE_BUCKET and ENABLE_SIMPLE_BUCKET_WRITES. The flag's job was
      # to make 041.1 revertible by one line while the bytes were still in play; the code
      # that read it is gone, so leaving either here would be a value nothing consumes.
      # Restoring the write is now `git revert` of that PR plus a redeploy.

      # PR-031.1: the scrape.do profile, surfaced as env vars so the next Cloudflare change
      # can be answered with a console edit instead of a rebuild-and-redeploy of the zip.
      # The code defaults to exactly these values, so they are documentation as much as
      # configuration. All three are required together — see scraping.py.
      SCRAPE_GEO_CODE = var.scrape_geo_code
      SCRAPE_RENDER   = tostring(var.scrape_render)
      SCRAPE_SUPER    = tostring(var.scrape_super)
      SCRAPE_TIMEOUT  = tostring(var.scrape_timeout)
    }
  }

  depends_on = [
    aws_s3_object.lambda_package,
    # PR-023: the group must exist first, or a fresh deploy's first invocation
    # auto-creates an unretained one under the same name.
    aws_cloudwatch_log_group.extractor
  ]

  tags = {
    Name        = local.function_name
    Environment = var.environment
    Project     = "Lottery ETL"
    Owner       = "Angel Hackerman"
  }
}
