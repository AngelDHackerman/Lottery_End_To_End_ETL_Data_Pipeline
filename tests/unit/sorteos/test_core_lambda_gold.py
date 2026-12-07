"""Santa Lucía's gold on the Builder (PR-055.2): sorteos.core.lambda_gold, its zip, its SQL.

The fakes are test_core_gold's: Athena, Glue and S3 that keep state, so a test can ask what
the published tables point at after a run, and what is left in S3.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest
from test_core_gold import OLD_LIVE, OLD_PREVIOUS, SL_TARGET, YEARS, World
from test_core_gold import publish_the_pr_042_way as publish_old

from sorteos.core import gold, lambda_gold

REPO = Path(__file__).parents[3]
SQL = REPO / "sql" / "gold"
ORCHESTRATION = REPO / "terraform" / "modules" / "orchestration" / "main.tf"
SL_TABLES = [
    "gold_draw_summary",
    "gold_winning_number_frequency",
    "gold_terminations",
    "gold_letters_distribution",
    "gold_geo_winnings",
    "gold_vendor_leaderboard",
    "gold_time_series",
]
WAS_PARTITIONED = {"gold_geo_winnings", "gold_vendor_leaderboard", "gold_time_series"}


@pytest.fixture
def env(monkeypatch):
    """What terraform/modules/orchestration gives the function, with the repo as the zip."""
    for name, value in {
        "GOLD_DATABASE": SL_TARGET.database,
        "GOLD_WORKGROUP": SL_TARGET.workgroup,
        "GOLD_BUCKET": SL_TARGET.bucket,
        "GOLD_PREFIX": "gold/",
        "GOLD_SQL_DIR": "sql/gold",
        "GOLD_FOLDER_DROPS": "gold_",
        "GOLD_KEEP_PREVIOUS": "1",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(lambda_gold, "_ROOT", REPO)


@pytest.fixture
def santa_lucia() -> World:
    """Gold as PR-042 left it on 2026-12-06: seven tables, three partitioned by year."""
    world = World(SL_TARGET)
    for table in SL_TABLES:
        publish_old(world, table, years=YEARS if table in WAS_PARTITIONED else [])
    return world


def clients(world: World) -> dict:
    return {"athena": world.athena, "glue": world.glue, "s3": world.s3}


# --- the handler -----------------------------------------------------------------------------


def test_the_first_run_moves_all_seven_tables_off_pr_042(santa_lucia, env):
    report = lambda_gold.handler({"run_id": "exec-1"}, clients=clients(santa_lucia))
    json.dumps(report)  # Step Functions keeps it as the state's output
    assert report["ok"] is True and report["swapped"] == SL_TABLES  # in file order
    generation = report["generation"]
    for table in SL_TABLES:
        folder = table.removeprefix("gold_")
        published = santa_lucia.glue.tables[table]
        assert published["StorageDescriptor"]["Location"] == (
            f"s3://data-bucket/gold/{folder}/run={generation}"
        )
        assert published["PartitionKeys"] == []
        assert published["Parameters"]["gold.previous_generations"] == OLD_LIVE
        assert santa_lucia.generations(table) == {OLD_LIVE, generation}
        assert report["retired"][table] == {OLD_PREVIOUS: 6 if table in WAS_PARTITIONED else 2}
        dropped = report["tables"][table].get("partitions_dropped")
        assert dropped == (3 if table in WAS_PARTITIONED else None)
        assert santa_lucia.glue.partitions.get(table, []) == []
    # Every CTAS ran in Santa Lucía's workgroup and database.
    assert {s["WorkGroup"] for s in santa_lucia.athena.started_with} == {"lottery-wg"}
    assert {s["Database"] for s in santa_lucia.athena.started_with} == {"lottery_santalucia_db"}


def test_one_failed_table_publishes_none_of_the_seven(santa_lucia, env):
    """The defect PR-055 exists for: the Map published the tables that had finished."""
    santa_lucia.athena.fail = {"gold_vendor_leaderboard": "SYNTAX_ERROR"}
    with pytest.raises(gold.GoldError, match="SYNTAX_ERROR"):
        lambda_gold.handler({"run_id": "exec-1"}, clients=clients(santa_lucia))
    for table in SL_TABLES:
        assert santa_lucia.live(table) == OLD_LIVE
    assert santa_lucia.glue.partitions["gold_time_series"] == YEARS
    assert set(santa_lucia.glue.tables) == set(SL_TABLES)  # staging dropped


def test_an_empty_table_publishes_none_of_the_seven(santa_lucia, env):
    santa_lucia.athena.rows = {"gold_terminations": 0}
    with pytest.raises(gold.GoldError, match=r"no rows.*gold_terminations"):
        lambda_gold.handler({"run_id": "exec-1"}, clients=clients(santa_lucia))
    for table in SL_TABLES:
        assert santa_lucia.live(table) == OLD_LIVE


@pytest.mark.parametrize("event", [None, {}, {"run_id": ""}, {"run_id": 7}])
def test_the_handler_needs_a_run_id(env, event):
    with pytest.raises(gold.GoldError, match="run_id"):
        lambda_gold.handler(event, clients={})


def test_the_handler_makes_its_own_clients(env, monkeypatch):
    import boto3

    made = []
    monkeypatch.setattr(boto3, "client", lambda name: made.append(name) or object())
    monkeypatch.setattr(gold.Builder, "run", lambda self, queries, **kw: {"n": len(queries), **kw})
    report = lambda_gold.handler({"run_id": "x"})
    assert report == {"n": 7, "run_id": "x", "keep_previous": 1}
    assert made == ["athena", "glue", "s3"]


# --- the environment -------------------------------------------------------------------------


def test_the_target_comes_from_the_environment(env, monkeypatch):
    assert lambda_gold.target() == gold.Target(
        "lottery_santalucia_db", "lottery-wg", "data-bucket", "gold/", folder_drops="gold_"
    )
    monkeypatch.delenv("GOLD_FOLDER_DROPS")
    assert lambda_gold.target().folder_drops == ""


def test_the_sql_is_read_from_inside_the_zip(env, monkeypatch):
    assert lambda_gold.sql_dir() == SQL
    for bad in ("/etc", "../sql/gold", "sql/../../etc"):
        monkeypatch.setenv("GOLD_SQL_DIR", bad)
        with pytest.raises(gold.GoldError, match="relative to the zip"):
            lambda_gold.sql_dir()


@pytest.mark.parametrize(("raw", "kept"), [(None, 1), ("1", 1), ("3", 3)])
def test_keep_previous(env, monkeypatch, raw, kept):
    if raw is None:
        monkeypatch.delenv("GOLD_KEEP_PREVIOUS")
    else:
        monkeypatch.setenv("GOLD_KEEP_PREVIOUS", raw)
    assert lambda_gold.keep_previous() == kept


@pytest.mark.parametrize("raw", ["0", "-1", "x", "1.5", ""])
def test_keep_previous_refuses_what_leaves_no_rollback(env, monkeypatch, raw):
    monkeypatch.setenv("GOLD_KEEP_PREVIOUS", raw)
    with pytest.raises(gold.GoldError, match="GOLD_KEEP_PREVIOUS"):
        lambda_gold.keep_previous()


# --- the SQL ---------------------------------------------------------------------------------


def _code(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))


def test_the_seven_files_are_the_seven_published_tables():
    assert list(gold.load_queries(SQL)) == SL_TABLES


@pytest.mark.parametrize("path", sorted(SQL.glob("*.sql")), ids=lambda p: p.name)
def test_each_file_is_one_select_over_silver(path):
    code = _code(path.read_text("utf-8")).strip()
    assert code.startswith("SELECT"), path.name
    for word in ("CREATE", "DROP", "INSERT", "external_location", "partitioned_by", ";"):
        assert word.lower() not in code.lower(), (path.name, word)
    read = set(re.findall(r"(?:FROM|JOIN)\s+([\w.]+)", code, re.IGNORECASE))
    assert read and all(t.startswith("lottery_santalucia_db.silver_") for t in read), read


def test_year_is_an_ordinary_last_column_where_it_was_a_partition():
    for table in WAS_PARTITIONED:
        select = gold.load_queries(SQL)[table]
        columns = select[: re.search(r"\bFROM\b", select).start()]
        assert columns.rstrip().endswith("AS year"), table


# --- the zip ---------------------------------------------------------------------------------


def _package() -> dict[str, str]:
    text = ORCHESTRATION.read_text("utf-8")
    block = text[text.index("gold_package = merge(") :]
    block = block[: block.index("\n  )\n")]
    return dict(re.findall(r'"([\w/.]+\.py)"\s*=\s*"\$\{local\.src_dir\}/([\w/.]+)"', block))


def test_the_zip_holds_everything_the_handler_imports_and_nothing_of_loteria():
    """The extractor and Glue builds copy src/loteria: nothing here may come from it."""
    listed = _package()
    assert listed == {
        "sorteos/__init__.py": "sorteos/__init__.py",
        "sorteos/core/__init__.py": "sorteos/core/__init__.py",
        "sorteos/core/gold.py": "sorteos/core/gold.py",
        "sorteos/core/lambda_gold.py": "sorteos/core/lambda_gold.py",
    }
    text = ORCHESTRATION.read_text("utf-8")
    assert 'for name in fileset(local.gold_sql_dir, "*.sql")' in text
    assert '"sql/gold/${name}"' in text
    assert 'GOLD_SQL_DIR       = "sql/gold"' in text
    assert 'handler          = "sorteos.core.lambda_gold.handler"' in text
    allowed = {"sorteos", "sorteos.core", "sorteos.core.gold", "boto3", "__future__"}
    for name in listed:
        tree = ast.parse((REPO / "src" / name).read_text("utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            for imported in names:
                top = imported.split(".")[0]
                assert imported in allowed or top in sys.stdlib_module_names, (name, imported)


def test_the_state_machine_has_one_gold_state_and_no_map():
    text = ORCHESTRATION.read_text("utf-8")
    for gone in ("PrepGold", "PromoteGold", "RetireGold", "GoldRetentionSkipped", '"Map"'):
        assert gone not in text, gone
    state = text[text.index("      BuildGold = {") :]
    state = state[: state.index("\n      }\n")]
    assert '"run_id.$" = "$$.Execution.Name"' in state
    assert "FunctionName = aws_lambda_function.gold_purge.arn" in state
    assert "Catch" not in state  # a failure, retire's included, fails the execution (3a)
    assert "Lambda.ServiceException" in state and "States.ALL" not in state


def test_the_lambda_waits_longer_than_the_builder_waits_for_athena():
    text = ORCHESTRATION.read_text("utf-8")
    function = text[text.index('resource "aws_lambda_function" "gold_purge"') :]
    timeout = int(re.search(r"\btimeout\s*=\s*(\d+)", function).group(1))
    assert timeout > gold.Builder.__init__.__kwdefaults__["timeout_seconds"] + 20
