#!/usr/bin/env bash
# Creates the pipeline's one secret, the scrape.do token, in SSM Parameter Store
# (`make secrets`; PR-039, moved from Secrets Manager in PR-070).
#
# Run it BEFORE the first `make deploy`. Terraform builds the parameter's ARN from its name
# and never reads it, so a deploy without the parameter succeeds and the extractor Lambda is
# what fails, at import, with ParameterNotFound.
#
# The parameter is a SecureString under the AWS managed key (aws/ssm), and its value is the
# token itself: what src/loteria/common/aws_secrets.py:get_scrape_do_token() returns.
#
# ⚠️ CREATE-ONLY. put-parameter without --overwrite fails if the parameter exists, so
# `make secrets` can never overwrite the prod token. To rotate it:
# docs/runbooks/PR-070-token-to-ssm.md §5.
#
# Never exercised against a fresh account: this stack was built by importing a running
# pipeline (PR-004 onward) and has not been deployed from zero.
#
# Inputs, all optional (.envrc.example sets the first two):
#   SCRAPE_DO_PARAMETER_NAME   default /loteria/prod/scrape_do_token (must match
#                              TF_VAR_scrape_do_parameter_name)
#   SCRAPE_DO_TOKEN            read silently when unset, so it never lands in shell history
#   AWS_REGION                 default us-east-1
set -euo pipefail

PARAMETER_NAME="${SCRAPE_DO_PARAMETER_NAME:-/loteria/prod/scrape_do_token}"
REGION="${AWS_REGION:-us-east-1}"

# Only ParameterNotFound means "go ahead". Any other failure (expired credentials, wrong
# profile, no permission) must stop here, before asking for the token. No --with-decryption:
# this only checks that it exists.
if err="$(aws ssm get-parameter --name "$PARAMETER_NAME" --region "$REGION" \
  2>&1 >/dev/null)"; then
  echo "❌  Parameter '$PARAMETER_NAME' already exists in $REGION. Nothing was changed." >&2
  echo "    This script only creates. To rotate the token: docs/runbooks/PR-070-token-to-ssm.md" >&2
  exit 1
elif [[ "$err" != *ParameterNotFound* ]]; then
  echo "❌  Could not check for '$PARAMETER_NAME':" >&2
  echo "$err" >&2
  exit 1
fi

token="${SCRAPE_DO_TOKEN:-}"
if [[ -z "$token" ]]; then
  read -rsp "scrape.do token (hidden): " token
  echo
fi
if [[ -z "$token" ]]; then
  echo "❌  The scrape.do token is required — the extractor cannot fetch without it." >&2
  exit 1
fi

# --value reads from a file:// path rather than the command line, so the token is not visible
# in `ps` while the call runs. No trailing newline: it would become part of the token.
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
printf '%s' "$token" >"$tmp"

aws ssm put-parameter \
  --name "$PARAMETER_NAME" \
  --description "Loteria pipeline: scrape.do token (read by loteria.common.aws_secrets)" \
  --type SecureString \
  --value "file://$tmp" \
  --region "$REGION" \
  --query Version --output text

echo "✅  Created '$PARAMETER_NAME'. Next: make deploy"
