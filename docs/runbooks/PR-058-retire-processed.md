# PR-058 — Retire the legacy `processed/` prefix

`processed/` in `lottery-partitioned-storage-prod` is where the transformer wrote Parquet
before PR-012 moved it to `silver/`. PR-012 kept it as a precaution, and PR-041 retired the
simple bucket but left this prefix alone on purpose (PR-041 runbook, "Not in scope"). Nothing
has written it in a year, nothing reads it, and everything in it is also in `silver/`. This
runbook removes it and the four kinds of resource that still hang off it.

**Nothing here is in Terraform.** The two crawlers were `state rm`'d in PR-012 and left
unmanaged; the two tables, the three Lake Formation locations and their grants were never
declared. So there is no plan and no apply: every step is a manual call by the owner. This PR
only adds this runbook, the final inventory and the comment updates that stop calling the
prefix "preserved".

## 1. What goes and what stays

Read from the account on 2026-12-09:

| Kind | What | Detail |
|---|---|---|
| S3 | `processed/` | 267 objects, 267 versions, 0 delete markers, 1,829,204 bytes. 78 draws (2024–2025), the same 78 in `sorteos/` and `premios/`. Newest draw: Ordinario 3106, written 2025-12-08. Full list: [`docs/inventory/lottery-partitioned-storage-prod_processed_2026-12-09.txt`](../inventory/lottery-partitioned-storage-prod_processed_2026-12-09.txt) |
| Glue crawler | `lottery-premios-crawler`, `lottery-sorteos-crawler` | No schedule; last run 2025-12-14 |
| Glue table | `lottery_santalucia_db.premios_premios`, `.sorteos_sorteos` | 78 partitions each, location `processed/<dataset>/`. No view reads them (`silver_lineage` and `silver_lineage_runs` read the `silver_*` tables) |
| Lake Formation table grants | `glue-crawler-role` on both tables | `ALL, ALTER, DELETE, DESCRIBE, DROP, INSERT` on the table and `SELECT` on all columns, all with grant option: the implicit grants to the table's creator |
| Lake Formation locations | `processed`, `processed/premios`, `processed/sorteos` | Registered with the Lake Formation service-linked role, hybrid access on |
| Lake Formation location grants | `DATA_LOCATION_ACCESS` | The admin user on all three; `glue-crawler-role` on `processed/premios` and `processed/sorteos` |

**What stays, and why:**

- `glue-crawler-role`: the two Silver crawlers use it, and Terraform manages it.
- Its S3 policy `glue-crawler-s3-access`: it grants the whole bucket and does not name
  `processed/`, so nothing in it changes.
- The `silver` and `uy/silver` Lake Formation locations, and every `silver_*` and `gold_*`
  table.

## 2. When

After #203, #204 and #205 are deployed, so this is the only change in flight. Not on a
Thursday between 17:30 and 19:00 UTC: nothing in the weekly run touches these resources, but
the runs are where a surprise would show, and one change at a time keeps the cause readable.

## 3. Before deleting anything (read-only)

Run as the admin user. If any number differs, stop and find out why first.

```bash
B=lottery-partitioned-storage-prod

# 1. Nothing has written the prefix since the inventory: 267 versions, 0 delete markers.
aws s3api list-object-versions --bucket "$B" --prefix processed/ \
  --query '{versions: length(Versions||`[]`), markers: length(DeleteMarkers||`[]`)}'

# 2. Everything in it is also in silver/. Expect an empty "only in processed" line for both.
for ds in sorteos premios; do
  comm -23 \
    <(aws s3 ls "s3://$B/processed/$ds/" --recursive | grep -oE 'sorteo=[0-9]+' | sort -u) \
    <(aws s3 ls "s3://$B/silver/$ds/"    --recursive | grep -oE 'sorteo=[0-9]+' | sort -u) \
    | tr '\n' ' ' | sed "s/^/$ds only in processed: /"; echo
done

# 3. No view reads the two tables. Expect no output.
for v in $(aws glue get-tables --database-name lottery_santalucia_db \
             --query "TableList[?TableType=='VIRTUAL_VIEW'].Name" --output text); do
  aws glue get-table --database-name lottery_santalucia_db --name "$v" \
    --query Table.ViewExpandedText --output text \
    | grep -qE '\b(sorteos_sorteos|premios_premios)\b' && echo "VIEW $v READS THEM"
done
```

There are no CloudTrail data events on this bucket, so a reader outside AWS that the repo does
not know about cannot be ruled out from the account. A year of no writes is the evidence
instead: anything reading `processed/` has been reading data that stopped at December 2025.

## 4. The steps

### 4a. The crawlers (admin user)

```bash
aws glue delete-crawler --name lottery-premios-crawler
aws glue delete-crawler --name lottery-sorteos-crawler

# expect only the two silver crawlers
aws glue get-crawlers --query 'Crawlers[].Name'
```

### 4b. The tables and their grants (admin user)

Revoke first, then delete, so the end state does not depend on whether Lake Formation cleans
up grants on a deleted table.

```bash
ROLE=$(aws iam get-role --role-name glue-crawler-role --query Role.Arn --output text)
DB=lottery_santalucia_db
for t in premios_premios sorteos_sorteos; do
  aws lakeformation revoke-permissions --principal DataLakePrincipalIdentifier="$ROLE" \
    --resource "{\"Table\":{\"DatabaseName\":\"$DB\",\"Name\":\"$t\"}}" \
    --permissions ALL ALTER DELETE DESCRIBE DROP INSERT \
    --permissions-with-grant-option ALL ALTER DELETE DESCRIBE DROP INSERT
  aws lakeformation revoke-permissions --principal DataLakePrincipalIdentifier="$ROLE" \
    --resource "{\"TableWithColumns\":{\"DatabaseName\":\"$DB\",\"Name\":\"$t\",\"ColumnWildcard\":{}}}" \
    --permissions SELECT --permissions-with-grant-option SELECT
  aws glue delete-table --database-name "$DB" --name "$t"     # its 78 partitions go with it
done

# expect both errors: EntityNotFoundException
aws glue get-table --database-name "$DB" --name premios_premios --query Table.Name
aws glue get-table --database-name "$DB" --name sorteos_sorteos --query Table.Name
```

### 4c. The Lake Formation locations (admin user)

Revoke the location grants, then deregister. The two crawler-role grants exist only on the two
sub-locations.

```bash
ADMIN=$(aws sts get-caller-identity --query Arn --output text)    # the admin user that holds the grants
ROLE=$(aws iam get-role --role-name glue-crawler-role --query Role.Arn --output text)
P=arn:aws:s3:::lottery-partitioned-storage-prod/processed

for loc in "$P" "$P/premios" "$P/sorteos"; do
  aws lakeformation revoke-permissions --principal DataLakePrincipalIdentifier="$ADMIN" \
    --resource "{\"DataLocation\":{\"ResourceArn\":\"$loc\"}}" --permissions DATA_LOCATION_ACCESS
done
for loc in "$P/premios" "$P/sorteos"; do
  aws lakeformation revoke-permissions --principal DataLakePrincipalIdentifier="$ROLE" \
    --resource "{\"DataLocation\":{\"ResourceArn\":\"$loc\"}}" --permissions DATA_LOCATION_ACCESS
done
for loc in "$P/premios" "$P/sorteos" "$P"; do
  aws lakeformation deregister-resource --resource-arn "$loc"
done

# expect 0 and 0
aws lakeformation list-resources --query 'length(ResourceInfoList[?contains(ResourceArn, `/processed`)])'
aws lakeformation list-permissions --resource-type DATA_LOCATION \
  --query 'length(PrincipalResourcePermissions[?contains(Resource.DataLocation.ResourceArn, `/processed`)])'
```

If a `revoke-permissions` says the grant does not exist, read the list again: the step's goal
is the two zeros at the end, not each call.

### 4d. The objects (root, in CloudShell)

The bucket's `Deny` lets only root, the gold Lambda's role and Uruguay's gold Lambda delete,
and neither Lambda role reaches `processed/`. So: **root, in CloudShell** (sign in as root,
open CloudShell in `us-east-1`). The bucket is versioned, so this deletes **versions**, not
keys: deleting a key would only add a delete marker and keep the bytes. 267 entries fit in one
`delete-objects` call (the limit is 1,000).

```bash
B=lottery-partitioned-storage-prod
aws sts get-caller-identity --query Arn --output text        # must end in :root

aws s3api list-object-versions --bucket "$B" --prefix processed/ \
  --query 'Versions[].{Key:Key,VersionId:VersionId}' --output json > processed.json

jq length processed.json                        # expect 267
jq -r '.[].Key' processed.json | cut -d/ -f1-2 | sort | uniq -c
#   expect: 1 "processed/" marker, then processed/premios and processed/sorteos, nothing else

aws s3api delete-objects --bucket "$B" --delete "$(jq -c '{Objects: ., Quiet: true}' processed.json)"

aws s3api list-object-versions --bucket "$B" --prefix processed/ \
  --query '{versions: length(Versions||`[]`), markers: length(DeleteMarkers||`[]`)}'   # 0 and 0
rm processed.json
```

`Quiet: true` prints only the entries that failed. Any output from `delete-objects` means
something stayed behind: read it before going on.

## 5. Predicted state after all of it

- `aws s3 ls s3://lottery-partitioned-storage-prod/` lists `gold/`, `raw/`, `silver/` and `uy/`,
  without `processed/` (PR-055.3 §4b emptied `sql/` on 2026-12-10).
- Four crawlers become two: `lottery-premios-silver-crawler` and
  `lottery-sorteos-silver-crawler`.
- `lottery_santalucia_db` has no `premios_premios` or `sorteos_sorteos`.
- Lake Formation registers `silver`, `uy/silver` and the Athena results bucket from this
  project, and nothing under `processed`.
- `make tf-plan`: **No changes**. None of this was in the state.
- The next Thursday run: `SUCCEEDED`, the same as before. Nothing in it touched these
  resources.
- The object-count Lambda already excluded `processed/`, so its graphs do not move.

Then fill in the `Deleted (UTC)` line of the inventory file with the date.

## 6. If something fails

- **A step stopped halfway.** Every step is safe to rerun from its start: a revoke of a grant
  that is gone, or a delete of something already deleted, fails without changing anything.
  Read the end-of-step check and continue from the first thing still there.
- **Something turns out to read `processed/` after all.** The data is not lost: every draw is
  in `silver/`, which is newer and carries lineage. Point the reader at the `silver_*` tables.
  If it truly needs the old files, until 4d runs they are still in S3, and after 4d the
  inventory file says exactly what was there.
- There is no rollback of 4d. That is why it goes last and only after §3 came out clean.
