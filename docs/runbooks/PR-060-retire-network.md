# PR-060 — Retire the unused `network` module

`module.network` holds a VPC (`10.0.0.0/16`), three subnets, two route tables with their three
associations and an S3 gateway endpoint. It existed for SageMaker Studio, the only thing that
ever ran inside it. PR-052 removed SageMaker on 2026-10-25, and since then nothing has used the
network. The pipeline runs outside any VPC by design (Uruguay's D26 and the
`checkov:skip=CKV_AWS_117` on every Lambda). The module costs $0, because the NAT path behind
`enable_internet` was never on in prod, but it is infrastructure nobody uses that still has to
be explained. This PR removes it.

## 1. What changes

| Where | Change |
|---|---|
| `terraform/main.tf` | The `module "network"` block goes |
| `terraform/variables.tf` | `aws_availability_zone_a`, `aws_availability_zone_b` and `enable_internet` go. The gitignored `terraform.tfvars` sets none of them, so nothing warns |
| `terraform/modules/network/` | Deleted |
| `terraform/.checkov.baseline` | The 3 accepted findings on the VPC and the public subnet go with them (11 entries → 10) |
| `terraform/terraform.tfvars.example` | The `enable_internet` line goes |
| Docs | README, the diagram, `vpc-separation.md`, `docs/uruguay/DESIGN.md` and the roadmap stop describing a deployed VPC |

**What stays:** the account's default VPC, which belongs to the account and not to this
project, and the `checkov:skip=CKV_AWS_117` on the Lambdas, which still describe the design.

## 2. Before applying (read-only)

Read from the account on 2026-12-17. If any of this differs, stop and find out why: something
that is not in the state would make the VPC delete fail halfway.

```bash
VPC=$(aws ec2 describe-vpcs --filters Name=tag:Name,Values=lottery-vpc-prod --query 'Vpcs[0].VpcId' --output text)

# Expect nothing: no ENI means no Lambda, Glue connection, endpoint or leftover SageMaker in it.
aws ec2 describe-network-interfaces --filters Name=vpc-id,Values=$VPC --query 'NetworkInterfaces[].Description'

# Expect only "default": the SageMaker Studio group went in PR-052.
aws ec2 describe-security-groups --filters Name=vpc-id,Values=$VPC --query 'SecurityGroups[].GroupName'

# Expect 0 and 0: the NAT path was never on.
aws ec2 describe-internet-gateways --filters Name=attachment.vpc-id,Values=$VPC --query 'length(InternetGateways)'
aws ec2 describe-nat-gateways --filter Name=vpc-id,Values=$VPC --query 'length(NatGateways[?State!=`deleted`])'

# Expect no output: SageMaker Studio leaves an EFS behind when a domain is deleted.
aws efs describe-file-systems --query 'FileSystems[].Name'
```

Seen on 2026-12-17: no ENI, only the `default` security group, 0 and 0, no EFS. The VPC holds
exactly the 10 resources in the state plus the defaults AWS creates with every VPC (main route
table, default security group, default network ACL), which go with the VPC.

## 3. Deploy

After the merge, from the main tree on `master`. Not on a Thursday between 17:30 and 19:00 UTC.

```bash
make deploy
```

**Expected plan: `0 to add, 0 to change, 10 to destroy`,** all of them `module.network.*`:

- `aws_vpc.lottery`
- `aws_subnet.private_a`, `aws_subnet.private_b`, `aws_subnet.public`
- `aws_route_table.private_rt`, `aws_route_table.public_rt`
- `aws_route_table_association.private_a_assoc`, `.private_b_assoc`, `.public_assoc`
- `aws_vpc_endpoint.s3`

Measured on the branch on 2026-12-17: exactly that, with no build churn. If the plan shows
anything outside `module.network`, answer `no` and read it first: a Lambda layer replacement
means floating build churn, not this PR.

`make deploy` then runs `upload-glue`, which re-uploads three artifacts that are already
identical in S3.

## 4. Verify

```bash
# Expect "None": the VPC is gone.
aws ec2 describe-vpcs --filters Name=tag:Name,Values=lottery-vpc-prod --query 'Vpcs[0].VpcId' --output text

# Expect nothing.
cd terraform && terraform state list | grep '^module.network'

# Expect "No changes".
make tf-plan
```

The next scheduled runs of both countries (Uruguay that night, Santa Lucía on Thursday) should
be green and look like the ones before: nothing in them ran inside the VPC.

## 5. If something fails

- **The apply stops halfway** (for example a `DependencyViolation` on the VPC). Something
  outside the state is inside it. Find it with the commands in §2, remove it by hand if it is
  ours, and run `make deploy` again: the resources already destroyed are gone from the state,
  and the plan shows only what is left.
- **A VPC is needed again** (for example SageMaker in the ML phase). Do not revert this PR:
  design the network for what needs it, in its own PR. `roadmap-ml.md` does not use one today.

## 6. Outcome (2026-12-18, ~00:00 UTC)

| Predicted | Seen |
|---|---|
| §2: no ENI, only the `default` security group, no IGW, NAT or EFS | yes, re-checked right before the apply: 0 ENIs, `default` only |
| plan `0 to add, 0 to change, 10 to destroy`, all `module.network.*` | yes, from `master` after the merge, with no build churn |
| the apply destroys the 10 | **0 added, 0 changed, 10 destroyed** in about 10 seconds: associations first, then subnets, route tables and the endpoint, the VPC last |
| `upload-glue` re-uploads identical artifacts | yes: each new version has the same ETag as the one before and as the local md5 |
| §4: no VPC, nothing in the state, `No changes` | yes, all three |

`make deploy` asks for `yes` interactively, so it ran as its two halves: `make tf-plan` (which
saves `terraform/tfplan`), reading the plan, then `terraform apply tfplan` and `make upload-glue`.
A saved plan applies only what was read, so this is the same deploy with the confirmation done
by reading.

The next scheduled runs of both countries were green: Uruguay's nightly runs since 2026-12-18
and Santa Lucía's of 2026-12-24.
