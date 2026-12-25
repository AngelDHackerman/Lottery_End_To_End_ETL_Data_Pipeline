# PR-070: the scrape.do token moves to SSM Parameter Store

Since PR-062 the secret `lottery_secret_prod_2` holds one value, the scrape.do token. Secrets
Manager charges $0.40 a month for it, close to 20% of the AWS bill, for rotation, replication
and resource policies the project does not use. A standard SSM `SecureString` costs nothing.

## 1. What changes

| Piece | Change |
|---|---|
| SSM | New parameter `/loteria/prod/scrape_do_token`: `SecureString`, key `aws/ssm`, standard tier. Outside Terraform, like the secret was |
| `src/loteria/common/aws_secrets.py` | `get_scrape_do_token()` reads the parameter. The value is the token itself, not a JSON document |
| `terraform/modules/iam` | The extractor's role gets `ssm:GetParameter` on that parameter and loses `secretsmanager:GetSecretValue` and `DescribeSecret`. The lookup of the secret is gone, so the secret can be deleted later without breaking a plan |
| `terraform/modules/etl-lambda` | `SCRAPE_DO_PARAMETER_NAME` replaces `LOTERIA_SECRET_NAME` |
| `scripts/seed_secrets.sh` | `make secrets` creates the parameter |

**Terraform never reads the value.** `data "aws_ssm_parameter"` decrypts by default and would
leave the token in the state, so the ARN is built from the name.

**No `kms:Decrypt`.** The policy of the AWS managed key `aws/ssm` already lets the account's
principals decrypt through SSM. A customer managed key would need the grant.

## 2. Create the parameter

Done on 2026-12-24, before the PR: version 1, `SecureString`, standard tier. Its value was
compared with the secret's without printing either: identical. Nothing reads it until §3.

## 3. Deploy

```bash
make tf-plan                                   # builds, then plans into terraform/tfplan
cd terraform && terraform apply tfplan && cd ..
make upload-glue                               # the Glue zips carry src/loteria too
```

The plan must have **no destroy**, and these changes:

| Resource | Change |
|---|---|
| `module.iam.aws_iam_policy.lambda_custom` | the statement above |
| `module.etl_lambda.aws_lambda_function.extractor_lambda` | the environment variable and the code |
| `module.etl_lambda.aws_s3_object.lambda_package` | the new zip |
| `module.observability.aws_cloudwatch_metric_alarm.extractor_errors` | its description says SSM |

The plan against production on 2026-12-24 was `0/5/0`. The fifth change,
`module.orchestration.aws_lambda_function.gold_purge`, is a phantom: any edit to `module.iam`
makes Terraform re-read that function's zip during the apply, and its hash comes out the same.
The apply should report 4 changed.

## 4. Verify

Start one run by hand. `RunExtractorLambda` succeeding is the proof: the token is read at
import, so a missing grant or parameter fails before anything else.

```bash
SM=$(aws stepfunctions list-state-machines \
  --query "stateMachines[?name=='lottery-etl-pipeline-prod'].stateMachineArn" --output text)
aws stepfunctions start-execution --state-machine-arn "$SM" --name "verify-070-$(date +%s)"
```

It spends scrape.do credits and brings no new draw unless the site has one.

**To roll back:** `git revert` the PR and deploy again. The secret is still there until §6.

## 5. Rotating the token from now on

SSM keeps up to 100 versions, but the Lambda always reads the latest. There is no
`AWSPREVIOUS`: going back means writing the old value again as a new version.

```bash
# The new token is in a file outside the repo, with no trailing newline.
aws ssm put-parameter --name /loteria/prod/scrape_do_token --type SecureString \
  --overwrite --value "file://$TOKEN_FILE" --query Version --output text

# To go back to version N, without showing it:
OLD=$(mktemp)   # readable only by you
aws ssm get-parameter --name "/loteria/prod/scrape_do_token:N" --with-decryption \
  --query Parameter.Value --output text | tr -d '\n' > "$OLD"
aws ssm put-parameter --name /loteria/prod/scrape_do_token --type SecureString \
  --overwrite --value "file://$OLD" --query Version --output text
rm -f "$OLD"
```

- Update the `SCRAPE_DO_TOKEN` secret of the GitHub repository too: the canary uses that copy.
- A Lambda container that is still warm keeps the old token until it is recycled.

## 6. Delete the secret

After a scheduled Thursday run in green on the new path:

```bash
aws secretsmanager delete-secret --secret-id lottery_secret_prod_2 --recovery-window-in-days 30
```

For 30 days `aws secretsmanager restore-secret` brings it back, which covers this migration's
own rollback. A secret pending deletion is not billed. Deleting an SSM **parameter** has no
such window: it is immediate and takes every version with it.

After that, the README's cost table loses its Secrets Manager row.

## Executed 2026-12-24

Run by Claude at the owner's request, after #244 merged.

| Predicted | Seen |
|---|---|
| plan `0/5/0`, one of them a phantom | plan `0/5/0`, apply **0 added, 4 changed, 0 destroyed**; the plan afterwards says `No changes` |
| the Glue artifacts in S3 match the local build | yes, the three MD5s |
| the role reads the parameter and not the secret | IAM's policy simulator: `ssm:GetParameter` allowed, `secretsmanager:GetSecretValue` implicitDeny |
| the extractor reads the token at import | yes, on a cold start: scrape.do answered HTTP 200 twice, and it stopped at draw 3147, already in Silver |
| the run brings no new draw and Gold does not move | `verify-070` `SUCCEEDED` in 6 minutes: the gate passed on 130 draws and 136,597 prizes, and the 7 gold tables have the same row counts as that afternoon's run |

Still to do: §6, after a green scheduled Thursday (2026-12-31 at the earliest).
