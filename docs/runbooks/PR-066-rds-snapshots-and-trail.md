# PR-066 — Delete the two legacy RDS snapshots and the old CloudTrail trail

Two leftovers from the project's first version (2024–2025), both outside Terraform. Found
while comparing the bill with Cost Explorer (2026-12-18):

- **Two manual RDS snapshots**, `lottery-db-dev-snapshot` and `lottery-db-prod-snapshot`. They
  are the only thing RDS still bills in this account (~$0.12 a month of backup storage).
- **The CloudTrail trail `lottery-cloudtrail-dev`.** Logging was still on, but every piece it
  delivered to was deleted in June 2025.

**Nothing here is in Terraform** (the RDS code left in `af028e77`, 2025-06-10; the trail
came from the old stack, `53d9a0d7`), so there is no plan and no apply. This PR adds only this
runbook.

## 1. What they are and why they go

Read from the account on 2026-12-18:

**The snapshots**

| Fact | `lottery-db-dev-snapshot` | `lottery-db-prod-snapshot` |
|---|---|---|
| Engine | MySQL 8.0.39 | MySQL 8.0.41 |
| Taken | 2025-06-09 03:21 UTC | 2025-06-09 03:24 UTC |
| Source instance created | 2025-01-26 | 2025-06-08, the day before |
| Allocated storage | 20 GB, gp2, not encrypted | 20 GB, gp2, not encrypted |
| Shared | no (the `restore` attribute is empty) | no |
| **User tables** | **none** | **none** |

The last row comes from exporting both snapshots to S3 as Parquet (§2): both exports completed
with no tables and 0 GB. A MySQL snapshot export leaves out only the system schemas (`mysql`,
`sys`, `information_schema`, `performance_schema`), so these databases had no tables of their
own. The tables the old loader created in December 2024 (`Header`, `Body`, `Premios`,
`calendar_sorteos`, `letter_combinations`) lived on an earlier instance, deleted before either
of these was created. No RDS instance exists today.

So there is nothing to compare with Silver and nothing to keep. The draws the site no longer
shows are not in these snapshots.

**The trail**

| Fact | Detail |
|---|---|
| Delivers to | S3 bucket `lottery-cloudtrail-logs-dev`, which **no longer exists**: last delivery 2025-06-08, `NoSuchBucket` since |
| Also delivers to | CloudWatch Logs group `/aws/cloudtrail/lottery-cloudtrail-dev` through the role `lottery-cloudtrail-logging-role-dev`. **Both are gone**: last delivery 2025-06-16, `InvalidRolePolicy` since |
| Selectors | Management events plus S3 data events on objects of the missing bucket; multi-region |
| Logging | Was on until **2026-12-18 20:01 UTC**, when it was stopped (`stop-logging`) as a first step |

A trail with nowhere to deliver records nothing; it only keeps a name pointing at a bucket
this account no longer owns. Management events stay available in CloudTrail's 90-day event
history with or without a trail.

**What stays:** everything else. The project uses no RDS. AWS Config's recorder (`default`,
stopped since 2025-06-17) and its bucket are another leftover, left for a separate decision.

## 2. Backup (done on 2026-12-18)

The snapshots were exported, not just described, so that their content was known before
deleting them. The export used temporary resources, created for it and removed afterwards:

| Temporary resource | Why | Removed |
|---|---|---|
| S3 bucket `loteria-rds-export-tmp-<account-id>`, public access blocked | The export's destination | yes, emptied and deleted |
| IAM role `loteria-rds-export-tmp`, trusted by `export.rds.amazonaws.com` for this account only, write access to that bucket only | RDS writes the export with it | yes |
| KMS key `alias/loteria-rds-export-tmp` (customer managed) | An export must be encrypted with a customer-managed key | alias deleted, key pending deletion until 2026-12-25 |

```bash
aws rds start-export-task --export-task-identifier loteria-db-<env>-export-20261218 \
  --source-arn "arn:aws:rds:us-east-1:${A}:snapshot:lottery-db-<env>-snapshot" \
  --s3-bucket-name "loteria-rds-export-tmp-${A}" --s3-prefix rds-export \
  --iam-role-arn "arn:aws:iam::${A}:role/loteria-rds-export-tmp" --kms-key-id "$KEY_ARN"
```

(In zsh, write `${A}` and not `$A:snapshot`: zsh reads `:s` as a modifier and the ARN comes out
broken. The first attempt failed that way, with no export started.)

Both tasks reached `COMPLETE` in about two minutes, and each wrote only its
`export_info_*.json`, with `perTableStatus` empty and `totalExportedDataInGB` 0. Those two files,
the `describe-db-snapshots` output and the trail's full configuration (`describe-trails`,
`get-event-selectors`, `get-trail-status`) are in `~/backups/loteria-rds-snapshots-2026-12-18/`.

## 3. Before (read-only)

```bash
# 1. The two manual snapshots, available, not shared. Expect both, and [] twice.
aws rds describe-db-snapshots --snapshot-type manual \
  --query 'DBSnapshots[].[DBSnapshotIdentifier,Status,SnapshotCreateTime]' --output text
for s in lottery-db-dev-snapshot lottery-db-prod-snapshot; do
  aws rds describe-db-snapshot-attributes --db-snapshot-identifier $s \
    --query 'DBSnapshotAttributesResult.DBSnapshotAttributes[?AttributeName==`restore`].AttributeValues' --output text
done

# 2. No RDS instance or cluster. Expect no output.
aws rds describe-db-instances --query 'DBInstances[].DBInstanceIdentifier' --output text
aws rds describe-db-clusters --query 'DBClusters[].DBClusterIdentifier' --output text

# 3. The trail is stopped and its destinations are gone.
#    Expect: false; NoSuchBucket; InvalidRolePolicy; a 404; no log group; NoSuchEntity.
aws cloudtrail get-trail-status --name lottery-cloudtrail-dev \
  --query '[IsLogging,LatestDeliveryError,LatestCloudWatchLogsDeliveryError]' --output text
aws s3api head-bucket --bucket lottery-cloudtrail-logs-dev
aws logs describe-log-groups --log-group-name-prefix /aws/cloudtrail/lottery-cloudtrail-dev \
  --query 'logGroups[].logGroupName' --output text
aws iam get-role --role-name lottery-cloudtrail-logging-role-dev
```

Seen on 2026-12-18: (1) both `available`, `restore` empty; (2) nothing; (3) `False`,
`NoSuchBucket`, `InvalidRolePolicy`, 404, no log group, `NoSuchEntity`.

## 4. The step

Not on a Thursday between 17:30 and 19:00 UTC.

```bash
aws rds delete-db-snapshot --db-snapshot-identifier lottery-db-dev-snapshot \
  --query 'DBSnapshot.[DBSnapshotIdentifier,Status]' --output text
aws rds delete-db-snapshot --db-snapshot-identifier lottery-db-prod-snapshot \
  --query 'DBSnapshot.[DBSnapshotIdentifier,Status]' --output text

aws cloudtrail delete-trail --name lottery-cloudtrail-dev
```

Expect each snapshot to answer `deleted`, and the trail call to print nothing. Deleting a
manual snapshot cannot be undone.

## 5. Verify

```bash
# 1. No manual snapshots left. Expect no output (it can take a minute to clear).
aws rds describe-db-snapshots --snapshot-type manual --query 'DBSnapshots[].DBSnapshotIdentifier' --output text

# 2. No trails left. Expect no output.
aws cloudtrail list-trails --query 'Trails[].Name' --output text
```

In Cost Explorer, `RDS:ChargedBackupUsage` stops from the next day: about $0.004 a day today.

## 6. If something fails

- **A snapshot will not delete** (for example, an export or copy still using it). Read the
  error, wait for that task to finish, and repeat.
- **A trail turns out to be wanted** (an audit trail for the account, say). Create a new one,
  in Terraform, with its own bucket in this account. Do not bring this one back: everything it
  delivered to is gone.

## 7. Outcome (2026-12-19, 03:18 UTC)

| Predicted | Seen |
|---|---|
| §3: both snapshots `available` and not shared; no instance or cluster; the trail stopped, its destinations gone | yes, checked again right before the step, plus no export task still running |
| §4: each snapshot answers `deleted`; the trail call prints nothing | `lottery-db-dev-snapshot deleted`, `lottery-db-prod-snapshot deleted`, `delete-trail` succeeded |
| §5: no manual snapshot and no trail left | both lists empty |

Run by Claude at the owner's request. Still to see: `RDS:ChargedBackupUsage` gone from Cost
Explorer from 2026-12-20, and the December bill once the month closes.
