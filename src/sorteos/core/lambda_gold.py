"""A gold Lambda that knows no country: Santa Lucía's runs it (PR-055.2).

    {"run_id": "<execution name>"}    build every table, count, swap them all, retire

Everything it does is ``sorteos.core.gold.Builder``. This module only reads the environment
and the SQL that travels in the zip, so the same file serves any country whose gold is a
folder of ``NN_gold_<name>.sql`` SELECTs:

    GOLD_DATABASE       the Glue database of silver and gold
    GOLD_WORKGROUP      the Athena workgroup the CTAS run in
    GOLD_BUCKET         the data bucket
    GOLD_PREFIX         where gold lives in it, ending in "/" ("gold/")
    GOLD_SQL_DIR        the SQL folder, relative to the zip's root ("sql/gold")
    GOLD_FOLDER_DROPS   what a table's folder leaves out of its name ("gold_"), optional
    GOLD_KEEP_PREVIOUS  generations kept behind the live one for a rollback, at least 1

Uruguay keeps ``sorteos.uy.lambda_gold``, which predates this one and refuses a dry run; moving
it here would redeploy a Lambda that works, for no change in what it does.

Lives in ``sorteos`` and not in ``loteria`` on purpose: the extractor and Glue builds copy all
of ``src/loteria``, so a file there would redeploy them too. The zip holds this file,
``core/gold.py``, the package ``__init__``s and the SQL (terraform/modules/orchestration).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from sorteos.core import gold

# <root>/sorteos/core/lambda_gold.py: the zip's root is two levels up.
_ROOT = Path(__file__).resolve().parents[2]


def sql_dir() -> Path:
    relative = os.environ["GOLD_SQL_DIR"]
    if Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise gold.GoldError(f"GOLD_SQL_DIR must be relative to the zip's root: {relative!r}")
    return _ROOT / relative


def keep_previous() -> int:
    raw = os.environ.get("GOLD_KEEP_PREVIOUS", "1")
    if not raw.isdigit() or int(raw) < 1:
        raise gold.GoldError(f"GOLD_KEEP_PREVIOUS must be a whole number >= 1, got {raw!r}")
    return int(raw)


def target() -> gold.Target:
    return gold.Target(
        database=os.environ["GOLD_DATABASE"],
        workgroup=os.environ["GOLD_WORKGROUP"],
        bucket=os.environ["GOLD_BUCKET"],
        prefix=os.environ["GOLD_PREFIX"],
        folder_drops=os.environ.get("GOLD_FOLDER_DROPS", ""),
    )


def handler(event: dict, context: object = None, *, clients: dict | None = None) -> dict:
    run_id = (event or {}).get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise gold.GoldError('the event needs {"run_id": "<execution name>"}')
    queries = gold.load_queries(sql_dir())
    if clients is None:
        import boto3

        clients = {name: boto3.client(name) for name in ("athena", "glue", "s3")}
    builder = gold.Builder(target=target(), **clients)
    report = builder.run(queries, run_id=run_id, keep_previous=keep_previous())
    # One line in the function's log group. No logging setup: touching the root logger here
    # would change it for whoever imports this module.
    print(json.dumps({"gold": report}, default=str))
    return report
