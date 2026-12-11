# PR-057 — Santa Lucía's DQ gate stops installing from PyPI

## 1. What changes and why

`loteria-silver-dq-prod` ran with `--additional-python-modules great-expectations==1.20.0`:
Glue pip-installed GX and its whole transitive tree from PyPI at every start. Two costs:

- **A PyPI outage, or a slow one, on a Thursday fails the gate.** The state machine's `Catch`
  turns it into `NotifyDQFailure`: a false "silver failed quality" alert, and no gold that week.
- **Start-up.** 21m47s and 20m08s before the script's first line in the worst runs
  (2026-09-16), which is why `dq_timeout_minutes` is 60.

Uruguay's gate, the same kind of job, has installed a zip of wheels with `--no-index --no-deps`
since UY-043.4 (script's first line 46–67 s after start). This PR does the same here:

- `scripts/build_dq_package.sh` (`make build`) also builds `dist/loteria_dq.gluewheels.zip`
  from `requirements/uy-dq.lock`: **the same closure Uruguay installs**, minus the `sorteos`
  wheel. One GX resolution for both countries; `test_gx_is_the_version_the_repo_tests_with`
  already ties that lock to the GX the whole repo tests with. 48 MB, byte-identical on every
  build.
- The pip download both builds share moved to `scripts/_glue_wheels.sh`. Uruguay's zip came
  out byte-identical after the move (`af661ed0…`), so the UY stack has nothing to apply.
- Terraform uploads the zip (`aws_s3_object.dq_wheels`, `source_hash`) and the job installs it:
  `--additional-python-modules s3://…/loteria_dq.gluewheels.zip`,
  `--python-modules-installer-option --no-index --no-deps`. The `great_expectations_version`
  variable is gone.
- CI: the `uy dq` job (a required check; it keeps its name) also builds Santa Lucía's zip
  twice, installs it on Python 3.11 over Glue's base with `--no-index`, runs `pip check`, and
  runs `test_dq_runner.py` and `test_dq_suites.py` there.

`dq_timeout_minutes` stays at 60 until this job's own start-ups are measured.

## 2. Deploy

Read-only plan on 2026-12-07: **1 to add, 1 to change, 0 to destroy**:

| Resource | Change |
|---|---|
| `module.etl_glue.aws_s3_object.dq_wheels[0]` | create: `s3://lambda-code-zip-prod/loteria_dq.gluewheels.zip` |
| `module.etl_glue.aws_glue_job.silver_dq[0]` | update: `--additional-python-modules` from `great-expectations==1.20.0` to the zip, `+ --python-modules-installer-option = --no-index --no-deps` |

The zip must exist before the plan (it is hashed): `make deploy` builds first. Not on a Thursday
between 17:30 and 19:00 UTC. After PR-055.3 and PR-056, so that each plan reads alone; if they
go together, read each line against its runbook.

```bash
make deploy
```

## 3. Verify: one run of the DQ job alone (prediction written first)

The gate only reads silver, so it can run by itself, outside the state machine, without
touching gold. About two minutes of two G.1X workers.

```bash
RUN=$(aws glue start-job-run --job-name loteria-silver-dq-prod --query JobRunId --output text)
aws glue get-job-run --job-name loteria-silver-dq-prod --run-id "$RUN" \
  --query 'JobRun.[JobRunState,StartedOn,CompletedOn,ExecutionTime,ErrorMessage]' --output text
aws logs tail /aws-glue/jobs/loteria-silver-dq-prod --since 15m | tail -20
```

**Predicted:**

1. `SUCCEEDED`, and the gate's verdict in its log group is **PASS**, with the same counts as
   the last scheduled run (sorteos and premios expectations, rows and files of silver).
2. The script's first log line is about **one minute** after `StartedOn` (Uruguay: 46–67 s),
   not tens of minutes.
3. Nothing in the run's output mentions PyPI or `pypi.org`, and there is no
   `No matching distribution found` (the `--no-deps` lesson of UY-043.4.1).

Then the next Thursday run, through the state machine, is the second proof.

## 4. If something fails

- **The job fails before the script runs** (an install error in its output): the zip and the
  runtime disagree. Revert this PR and `make deploy`: the job goes back to PyPI, which worked.
  CI's Glue-environment step is what should have caught it; compare its Python and base lock
  with the job's.
- **`ModuleNotFoundError` inside the script**: a dependency of GX that Glue does not ship and
  the lock does not carry. `make uy-dq-lock` resolves for Glue's target; read the missing name
  against `requirements/uy-dq-glue-base.lock`.
