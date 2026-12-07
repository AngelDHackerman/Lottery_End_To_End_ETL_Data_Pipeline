# `sql/gold/` — Santa Lucía's Gold tables (PR-021, PR-055.2)

Seven `SELECT`s over the **Silver** tables, one file per Gold table. The table's name is the
file's name: `NN_gold_<name>.sql` publishes `lottery_santalucia_db.gold_<name>`.

| File | Table | Grain |
|------|-------|-------|
| `01_gold_draw_summary.sql` | `gold_draw_summary` | per `numero_sorteo` |
| `02_gold_winning_number_frequency.sql` | `gold_winning_number_frequency` | per `numero_premiado` |
| `03_gold_terminations.sql` | `gold_terminations` | per 2-digit termination |
| `04_gold_letters_distribution.sql` | `gold_letters_distribution` | per `letras` |
| `05_gold_geo_winnings.sql` | `gold_geo_winnings` | per `(departamento, ciudad, year)` |
| `06_gold_vendor_leaderboard.sql` | `gold_vendor_leaderboard` | per `(vendedor, year)` |
| `07_gold_time_series.sql` | `gold_time_series` | per `(year, month)` |

No table is partitioned. The last three were partitioned by `year` until PR-055.2; `year` is
now their last column. Three years of a few KB each saved nothing, and Athena bills 10 MiB per
query anyway.

**Source of truth:** only the Silver tables `silver_premios_premios` and
`silver_sorteos_sorteos`. Gold never reads `raw/` or the legacy `processed/` prefix.

## How a run publishes them (PR-055.2)

The files travel in the gold Lambda's zip (`lottery-gold-purge-<env>`, step `BuildGold` of the
state machine), which runs `sorteos.core.gold.Builder`, the same one Uruguay's gold uses:

1. **Build.** Each `SELECT` runs as an Athena CTAS into a staging table at
   `s3://<bucket>/gold/<folder>/run=<UTC timestamp>/` (the folder is the table's name without
   `gold_`, e.g. `gold/draw_summary/`). Nothing published is touched.
2. **Count.** One query counts the rows of the seven. An empty table stops the run.
3. **Swap**, only if all seven passed: each published table is pointed at its new generation
   with one `UpdateTable`.
4. **Retire.** The live generation and one before it stay (the rollback target); the rest go.

A failed build or count publishes nothing: Gold stays last week's, whole. Until PR-055 each
table was built and published by its own Map iteration, so a failure midway left Gold on two
weeks, and a SQL bug could publish an empty table.

## Changing or trying a query

Run the file in the Athena console: it is a plain `SELECT`, so it publishes nothing. The
change reaches Gold with the next deploy (Terraform rebuilds the zip) and the next run. A new
table is a new `NN_gold_<name>.sql` file; it is created on its first run.

## PR-043.1 — why all seven are still a full rebuild

Every Thursday these seven queries recompute the whole history to incorporate one new
sorteo. That is a deliberate decision, not an oversight, and it was measured against the
live account on 2026-09-27 — see `docs/runbooks/PR-043-gold-incremental-spike.md`:

- the seven CTAS together scan **4.84 MiB** per run and grow by **~36.6 KB per draw**;
- Athena bills a **10 MiB minimum per query**, so all seven bill the minimum and the run
  costs **~$0.019 a year** — unchanged at 10× the current Silver;
- an incremental rewrite needs *more* minimum-billed statements than it replaces (an
  `INSERT INTO` plus the idempotency read against the target), so it would not save money;
- `BuildGold` spent **9%** of its 179 s actually scanning; the rest was orchestration (the
  per-table Map that PR-055.2 replaced).

The incremental plan is kept, unbuilt, as **Open later L8** with three tripwires in the
runbook (§8) — the first being `gold_draw_summary` scanning more than 10 MiB.
