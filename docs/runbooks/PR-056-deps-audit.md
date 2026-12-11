# PR-056 — The deployed locks are audited

## 1. What changed and why

Dependabot (PR-053) reads `requirements/*.txt` and `pyproject.toml`; GitHub's dependency graph
does not parse a pip-compile `.lock`. So the transitive packages that are actually deployed were
watched by nobody (Parada 12 of the design review). The first `pip-audit` over the locks,
2026-12-07:

| Lock | Deployed as | Finding | Now |
|---|---|---|---|
| `extractor.lock` | Santa Lucía extractor's layer | certifi 2026.7.22: ships the `emSign ECC Root CA - G3` root, whose eMudhra intermediates had their keys compromised (GHSA-6q48-6c7w-9gw2) | certifi 2026.11.20 |
| same, `uy-fetch.lock`, `uy-silver.lock` | UY fetch zip, UY silver image | soupsieve 2.9.2: four CVEs, CSS selector complexity and recursion (GHSA-4j63-6c4x-wfg4, -mmhr-3c5m-f64f, -7g44-g9rc-x53w, -6655-6qjp-jx7x) | soupsieve 4.1.4 |
| `uy-dq.lock` | UY DQ gate's wheels | none | — |
| `uy-dq-glue-base.lock` | **not deployed by us**: what Glue 5.0 preinstalls | urllib3 1.25.10, idna 2.10, requests 2.32.2, pyarrow 17.0.0, certifi 2024.7.4 | report only |

certifi is the one that matters: the extractor and the UY fetch speak HTTPS to scrape.do and to
the sites, and a trusted root whose intermediates leaked lets their holder intercept that.
soupsieve's are about hostile selectors or documents; our selectors are fixed in code, so the
risk was low, but the fix was free.

Bumped with `pip-compile --upgrade-package certifi --upgrade-package soupsieve` on
`extractor.lock`, then `make uy-fetch-lock` and `make uy-silver-lock` (each constrains the
next). Nothing else moved. soupsieve 4 is a major version: the full suite passed on it
(1,597 passed, 6 skipped), parsers and fixtures of both countries included.

`.github/workflows/deps-audit.yml` runs `pip-audit` on every PR, every push to master and
**every Monday** (a CVE is published without a commit here). Blocking on every lock but the
Glue 5.0 base, which is reported without failing.

## 2. Deploy (after PR-055.3's, not before the Thursday run)

Three artifacts change; nothing else.

**Santa Lucía.** Read-only plan on 2026-12-07: **1 to add, 3 to change, 1 to destroy**:

| Resource | Change |
|---|---|
| `module.etl_lambda.aws_lambda_layer_version.loteria_deps` | replace: the layer's `.dist-info` differ only in certifi and soupsieve (compared with the deployed zip) |
| `module.etl_lambda.aws_s3_object.lambda_layer` | update |
| `module.etl_lambda.aws_lambda_function.extractor_lambda` | update: the new layer version |
| `module.orchestration.aws_lambda_function.gold_purge` | the known phantom (a deferred data source), same bytes |

If PR-055.3 is merged and not yet applied, the plan holds both PRs: read each line against
both runbooks.

```bash
make deploy
```

**Uruguay.**

```bash
make uy-silver-push     # new image: its tag is a hash of the context, so the lock changes it
make uy-tf-plan         # expect: the fetch Lambda (new zip) and the silver Lambda (new tag), updated in place
make uy-deploy
```

## 3. Verify

- The next Santa Lucía run (Thursday) and the next UY runs succeed: the extractor and the fetch
  open HTTPS with the new certifi; the parsers run on soupsieve 4.
- The `deps audit` check is green on master, and the Monday run shows in the Actions tab.
- Optional: add `deps audit (pip-audit on the locks)` to master's required checks (Settings →
  Branches). Not done here: it would block every merge the day a CVE appears, which is the
  point, but it is the owner's call.

## 4. Outcome (2026-12-10)

**Santa Lucía.** Before the apply, the deployed layer zip compared with the new one: only
certifi and soupsieve differ. The plan read `1/3/1`; applied **1 added, 2 changed,
1 destroyed**. The missing update is the `gold_purge` phantom: a change in the extractor's
module defers `data.archive_file.gold_purge` to apply time, and once read its hash matched the
deployed zip. `terraform plan` afterwards: **No changes**.

**Uruguay.** The plan was **0/5/0**, not the two updates §2 predicted:

| Resource | Why |
|---|---|
| fetch Lambda | the new zip (certifi, soupsieve), as predicted |
| silver Lambda | the new image tag, as predicted |
| gold Lambda | real: the `Builder` of PR-055.1 and PR-055.1.1 had never been deployed in this stack; it is built so that UY's unpartitioned tables make the same calls as before |
| the gate's wheels zip | only our `sorteos` wheel changed (`gold.py`, `lambda_gold.py`, not imported by the gate); every third-party wheel identical |
| pipeline IAM policy | phantom: it quotes the ARNs of the Lambdas being updated |

Applied **0/4/0**; plan afterwards **No changes**; the three Lambdas `Active`.

**Lesson.** A plan can carry changes of older PRs that never reached that stack. Before
applying, list the commits that touched each resource's files since its last deploy.

**§3.**

- The UY run of 2026-12-10 (23:30 Montevideo), the first on the new locks and on the
  `Builder`: **SUCCEEDED** in 4 minutes. Fetch 9 requests; silver 2026 at 612 draws,
  0 quarantine, 0 open gaps; GX `SUCCEEDED`; gold swapped all six tables together onto a new
  generation, row counts unchanged (1,260 / 44 / 44 / 276 / 6,276 / 44), the 2026-12-09
  generation retired. No alarm.
- `deps audit` green on master after the merge.
- Still to see: the Santa Lucía run of 2026-12-17, the first on the new layer, and the first
  Monday run of the workflow. Required check: not done, the owner's call.
