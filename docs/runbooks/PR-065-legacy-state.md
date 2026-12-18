# PR-065 — Delete the legacy state from the state bucket

The state bucket holds four prefixes: `bootstrap/`, `main/`, `uy/` and `legacy/`. The first three
are the live states of the three stacks. `legacy/terraform.tfstate` is the state PR-004 rebuilt
for the old `terraform-lottery/Prod` stack by import. PR-005 to PR-015 moved its resources out
one by one, and PR-015 deleted the stack. Nothing has written it since 2026-07-13. This runbook
backs it up locally and deletes it, every version. Found in the review of PR-061.1 (2026-12-18).

**Nothing here is in Terraform**, so there is no plan and no apply. This PR adds the runbook
and updates two comments in `terraform/backend.tf` and `terraform/backend.hcl.example` that
still name the `legacy/` key.

## 1. What it is and why it goes

Read from the bucket on 2026-12-18, all 67 versions downloaded and parsed:

| Fact | Detail |
|---|---|
| Versions | 67, serials 1 to 67, written 2026-07-03 to 2026-07-13 (PR-004 to PR-015). No delete markers |
| Latest version | **0 managed resources.** Only 5 data sources (3 `aws_iam_policy_document`, 2 `aws_iam_user`), which Terraform reads and does not own |
| Peak | 65 managed resources (the old VPC and NAT, Glue, Lambda, Step Functions, buckets, IAM) at the start of the migration |
| Secrets | None in any version: no `secret_string`, `secret_binary`, `password`, `access_key` or `token` |
| Who reads it | No backend points at it: the three stacks use `main/`, `uy/` and `bootstrap/`, and `terraform-lottery/` no longer exists |
| What it does hold | ARNs, IDs and policy documents of infrastructure that no longer exists |

So deleting it changes nothing in AWS and no stack can notice. It goes because it is a fourth
state in a bucket that should hold only live ones. The migration's history is already in
`roadmap.md` (PR-004 to PR-015) and in the local backup.

PR-015's runbook left this as optional (`aws s3 rm ... # optional`). An `aws s3 rm` on a
versioned bucket only adds a delete marker and keeps all 67 versions, so this runbook deletes
the versions themselves.

**What stays:** the bucket and its versioning, `prevent_destroy`, the other three prefixes and
the lock table (PR-061.3 handles that).

## 2. Backup (before the step)

Every version goes to a local folder outside the repo, verified against S3, with a manifest.

```bash
B=loteria-tf-state-$(aws sts get-caller-identity --query Account --output text)
DST=~/backups/loteria-legacy-state-$(date +%F)
mkdir -p "$DST/versions" && chmod 700 "$DST"

aws s3api list-object-versions --bucket "$B" --prefix legacy/ --output json \
  > "$DST/list-object-versions.json"

for v in $(jq -r '.Versions[].VersionId' "$DST/list-object-versions.json"); do
  aws s3api get-object --bucket "$B" --key legacy/terraform.tfstate --version-id "$v" \
    "$DST/versions/$v.tfstate" > /dev/null
done
```

Check: one file per version, and each file's size and MD5 match the listing's `Size` and
`ETag` (the objects are not multipart, so the ETag is the MD5). Done on 2026-12-18 in
`~/backups/loteria-legacy-state-2026-12-18/`: 67 files named by date and serial, a
`MANIFEST.tsv` with version ID, serial, managed-resource count and SHA-256 for each one, and
the raw listing. All 67 matched.

## 3. Before (read-only)

```bash
B=loteria-tf-state-$(aws sts get-caller-identity --query Account --output text)

# 1. Versions per prefix. Write the numbers down for §5.
aws s3api list-object-versions --bucket "$B" --output json | jq -r '
  [.Versions[].Key | split("/")[0]] | group_by(.) | map("\(.[0]) \(length)") | .[]'

# 2. The latest legacy version has no managed resources. Expect 0.
aws s3 cp "s3://$B/legacy/terraform.tfstate" - |
  jq '[.resources[] | select(.mode == "managed")] | length'

# 3. No backend in the repo uses the key. Expect only comments, no `key =` line.
grep -rn 'legacy/terraform.tfstate' terraform/ Makefile .github/
```

Seen on 2026-12-18: (1) `bootstrap 4`, `legacy 67`, `main 122`, `uy 25`; (2) 0; (3) only the
two comments this PR rewrites, which say the key was deleted.

## 4. The step

Not on a Thursday between 17:30 and 19:00 UTC, and not while a plan or apply is running.

One `delete-objects` call, built from the **backup's own listing**, so it deletes exactly the
versions that were backed up and nothing else:

```bash
B=loteria-tf-state-$(aws sts get-caller-identity --query Account --output text)
DST=~/backups/loteria-legacy-state-2026-12-18

jq '{Objects: [.Versions[] | {Key, VersionId}], Quiet: false}' \
  "$DST/list-object-versions.json" > /tmp/legacy-delete.json
jq '.Objects | length, ([.[].Key] | unique)' /tmp/legacy-delete.json   # expect 67, ["legacy/terraform.tfstate"]

aws s3api delete-objects --bucket "$B" --delete file:///tmp/legacy-delete.json \
  --query '{deleted: length(Deleted || `[]`), errors: Errors}'
rm /tmp/legacy-delete.json
```

Expect `deleted: 67` and `errors: null`. Deleting by version ID removes the versions for good
and adds no delete marker. This step is the one that cannot be undone in S3.

## 5. Verify

```bash
# 1. Nothing left under legacy/, neither versions nor markers. Expect 0 and 0.
aws s3api list-object-versions --bucket "$B" --prefix legacy/ \
  --query '[length(Versions || `[]`), length(DeleteMarkers || `[]`)]'

# 2. The other prefixes keep the counts from §3.1.
aws s3api list-object-versions --bucket "$B" --output json | jq -r '
  [.Versions[].Key | split("/")[0]] | group_by(.) | map("\(.[0]) \(length)") | .[]'
```

No `terraform plan` is needed: no stack's backend points at `legacy/`. The next plan of each
stack reads its own key as before.

## 6. If something fails

- **`delete-objects` reports errors.** Read them; the call is per object, so some versions may
  be gone and others not. Run §5.1, rebuild the request from the versions still listed, and
  repeat. The backup has all 67 either way.
- **The state is needed after all** (to read an old ID or policy, for example): read it from
  the backup. To put the latest one back in S3 as a single version:
  `aws s3 cp ~/backups/loteria-legacy-state-2026-12-18/versions/<last file> s3://$B/legacy/terraform.tfstate`.
  No stack would use it.

## 7. Outcome (2026-12-18, 18:48 UTC)

| Predicted | Seen |
|---|---|
| §2: 67 versions backed up, size and MD5 matching S3 | yes, in `~/backups/loteria-legacy-state-2026-12-18/` with `MANIFEST.tsv` |
| §3: `bootstrap 4`, `legacy 67`, `main 122`, `uy 25`; latest legacy version with 0 managed resources | yes; and right before the step, the live listing matched the backup's (version IDs and ETags), with no delete markers |
| §4: 67 deleted, no errors | `deleted: 67`, `errors: null` |
| §5: nothing under `legacy/`; the other prefixes unchanged | 0 versions and 0 markers; `bootstrap 4`, `main 122`, `uy 25`. `terraform state list` on the main stack still reads its 104 resources |

Run by Claude at the owner's request.
