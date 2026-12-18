# PR-063 — Deregister the Athena results bucket from Lake Formation

Lake Formation registers three locations from this project: `silver/`, `uy/silver/` and the
whole Athena results bucket, `lottery-athena-results-prod`. The first two are in Terraform and
do a job: they put Silver's reads behind Lake Formation grants. The third is a leftover that
does nothing, and this runbook removes it. Found in the design review (Parada 3, "rarezas").

**Nothing here is in Terraform** (`module.lake-formation` declares only `silver`, and the UY
stack only `uy/silver`), so there is no plan and no apply: one manual call by the admin user.
This PR adds only this runbook.

## 1. What it is and why it goes

Read from the account on 2026-12-18:

| Fact | Detail |
|---|---|
| Registered by | The legacy stack, `terraform-lottery/Prod/lake_formation.tf` (commit `07cf4504`, 2025-07-11: `aws_lakeformation_resource.athena_results_location`). PR-015 deleted that stack and the registration stayed in AWS, unmanaged. Last modified 2026-06-08 |
| Data-access role | `glue-crawler-role`, not the Lake Formation service-linked role the other two use. Hybrid access off |
| **It cannot work** | A location registered with a custom role needs that role to trust `lakeformation.amazonaws.com`. `glue-crawler-role` trusts only `glue.amazonaws.com`, so Lake Formation could never assume it to hand out credentials for this bucket |
| Grants | None: `list-permissions` on the location returns 0 |
| Tables | No database (`LocationUri` is empty on all three) and no table in any database points into the bucket |
| Who writes there | Athena, as each workgroup's result location (`lottery-wg` → `s3://lottery-athena-results-prod/`, `lottery-uy-wg` → `.../uy/`). Athena writes query results with the caller's IAM credentials; a Lake Formation registration only governs reads of catalog tables stored under it |

So removing it changes no access path: nothing reads a table there, and nothing can use the
role it names. What it costs today is explanation, and a role named in a place that suggests
it has a job it never had.

**What stays:** `glue-crawler-role` and both of its policies (the Silver crawlers use them,
Terraform manages them), the bucket, both workgroups, and the `silver` and `uy/silver`
registrations.

## 2. Before (read-only)

Run as the admin user. If any result differs, stop and find out why first.

```bash
B=arn:aws:s3:::lottery-athena-results-prod

# 1. Registered, with glue-crawler-role and hybrid off.
aws lakeformation list-resources \
  --query "ResourceInfoList[?ResourceArn=='$B'].[RoleArn,HybridAccessEnabled]" --output text

# 2. No grants on the location. Expect 0.
aws lakeformation list-permissions --resource "{\"DataLocation\":{\"ResourceArn\":\"$B\"}}" \
  --query 'length(PrincipalResourcePermissions)'

# 3. The role cannot be assumed by Lake Formation. Expect only glue.amazonaws.com.
aws iam get-role --role-name glue-crawler-role \
  --query 'Role.AssumeRolePolicyDocument.Statement[].Principal'

# 4. No database or table stored in the bucket. Expect no output.
aws glue get-databases --query "DatabaseList[?contains(LocationUri||'','athena-results')].Name" --output text
for db in $(aws glue get-databases --query 'DatabaseList[].Name' --output text); do
  aws glue get-tables --database-name "$db" \
    --query "TableList[?contains(StorageDescriptor.Location||'','athena-results')].Name" --output text
done
```

Seen on 2026-12-18: (1) `glue-crawler-role`, `False`; (2) 0; (3) `glue.amazonaws.com` only;
(4) nothing.

## 3. The step

Not on a Thursday between 17:30 and 19:00 UTC, so a surprise cannot land on the weekly run.

```bash
aws lakeformation deregister-resource --resource-arn arn:aws:s3:::lottery-athena-results-prod
```

There are no grants to revoke first (§2.2).

## 4. Verify

```bash
# Expect only the two Silver locations.
aws lakeformation list-resources --query 'ResourceInfoList[].ResourceArn'

# Both workgroups still write their results to the bucket. Expect SUCCEEDED and a count.
for wg in lottery-wg lottery-uy-wg; do
  case $wg in
    lottery-wg)    q="SELECT count(*) FROM lottery_santalucia_db.silver_sorteos_sorteos" ;;
    lottery-uy-wg) q="SELECT count(*) FROM lottery_uy_db.silver_draws" ;;
  esac
  id=$(aws athena start-query-execution --work-group $wg --query-string "$q" \
         --query QueryExecutionId --output text)
  until st=$(aws athena get-query-execution --query-execution-id $id \
               --query QueryExecution.Status.State --output text); [ "$st" != QUEUED ] && [ "$st" != RUNNING ]; do sleep 2; done
  echo "$wg: $st, $(aws athena get-query-results --query-execution-id $id \
                      --query 'ResultSet.Rows[1].Data[0].VarCharValue' --output text) rows"
done
```

Both queries read Silver through Lake Formation (the registrations that stay) and write their
results to the bucket that is no longer registered, so together they check both halves.

`terraform plan` needs no run: none of this was in either state. The next runs of both
pipelines (Uruguay's nightly gold CTAS, Santa Lucía's on Thursday) use the same workgroups.

## 5. If something fails

- **A query fails with a Lake Formation error after the step.** Unexpected, since nothing used
  the registration; read the error first. To put it back exactly as it was:
  `aws lakeformation register-resource --resource-arn arn:aws:s3:::lottery-athena-results-prod --role-arn <glue-crawler-role ARN>`.
  It would still not work, for the trust reason in §1.
- **Something turns out to need Lake Formation over the results bucket.** Register it with the
  service-linked role (`--use-service-linked-role`), as `silver` is, and in Terraform, not by
  hand.

## 6. Outcome (2026-12-18, 01:25 UTC)

| Predicted | Seen |
|---|---|
| §2: registered with `glue-crawler-role`, hybrid off; 0 grants; the role trusts only Glue; no database or table in the bucket | yes, all four, read again from this runbook's own commands before the merge |
| §3: one `deregister-resource`, nothing to revoke first | 1 registration and 0 grants right before; the call succeeded |
| §4: only the two Silver locations left | `lottery-partitioned-storage-prod/silver` and `.../uy/silver` |
| §4: both workgroups still work | `lottery-wg`: SUCCEEDED, 129 sorteos, result written under `s3://lottery-athena-results-prod/`. `lottery-uy-wg`: SUCCEEDED, 13,084 draws, result under `.../uy/` |

Run by Claude at the owner's request. Next natural checks: Uruguay's nightly gold CTAS that
same night and Santa Lucía's Thursday run, both through these workgroups.
