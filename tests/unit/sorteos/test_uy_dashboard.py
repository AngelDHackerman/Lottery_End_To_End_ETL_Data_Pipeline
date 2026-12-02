"""terraform/uy/dashboard.tf against the code and the stack it shows (UY-046).

A widget on a metric nobody publishes renders empty and never complains, and a widget placed
over another one hides it: CloudWatch accepts both. So the EMF names here are compared with what
the Lambdas print (as test_uy_alarms does for the alarms), every alarm of the stack must be on
the alarm widget, and the grid must not overlap.
"""

from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path

from sorteos.core import metrics
from sorteos.uy import lambda_fetch, lambda_silver

UY_STACK = Path(__file__).parents[3] / "terraform" / "uy"
DASHBOARD = (UY_STACK / "dashboard.tf").read_text("utf-8")


def published() -> set[str]:
    silver = lambda_silver.gap_counts({"open": 0, "quarantine": 0})
    fetch = lambda_fetch.fetch_counts({"requests": 0, "by_state": {}})
    return set(silver) | set(fetch)


def test_every_emf_metric_on_the_dashboard_is_one_a_lambda_publishes():
    graphed = set(re.findall(r'\[local\.metrics_namespace, "(\w+)"', DASHBOARD))
    assert graphed == published()  # all four, and nothing else
    assert f'"{metrics.DIMENSION}", var.environment' in DASHBOARD


def test_the_logs_table_reads_the_same_four_counts():
    widget = DASHBOARD.split('"The four counts, per night"')[1]
    query = re.search(r'query\s+= "(.+)"', widget).group(1)
    assert set(re.findall(r"max\((\w+)\)", query)) == published()


def test_every_alarm_of_the_stack_is_on_the_alarm_widget():
    declared = set()
    for name in ("alarms.tf", "pipeline.tf"):
        text = (UY_STACK / name).read_text("utf-8")
        declared |= set(re.findall(r'resource "aws_cloudwatch_metric_alarm" "(\w+)"', text))
    shown = set(re.findall(r"aws_cloudwatch_metric_alarm\.(\w+)", DASHBOARD))
    assert declared == shown == {"pipeline_failed", "pipeline_no_success", "nightly_count"}


def test_the_widgets_fit_the_grid_and_do_not_overlap():
    boxes = [
        tuple(int(n) for n in m)
        for m in re.findall(r"x = (\d+), y = (\d+), width = (\d+), height = (\d+)", DASHBOARD)
    ]
    assert len(boxes) == DASHBOARD.count('type = "')
    for x, _, width, _ in boxes:
        assert x + width <= 24  # CloudWatch's grid is 24 columns wide
    for (x1, y1, w1, h1), (x2, y2, w2, h2) in combinations(boxes, 2):
        apart = x1 + w1 <= x2 or x2 + w2 <= x1 or y1 + h1 <= y2 or y2 + h2 <= y1
        assert apart, ((x1, y1), (x2, y2))


def test_no_step_duration_comes_from_the_account_wide_integration_metrics():
    # ServiceIntegration* is per integration TYPE, account-wide: it would mix in Santa Lucía.
    assert "ServiceIntegration" not in DASHBOARD.split("dashboard_body")[1]
