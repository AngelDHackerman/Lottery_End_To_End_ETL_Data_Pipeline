"""PR-057: Santa Lucía's DQ job installs great-expectations from a zip of wheels, never PyPI.

The job ran ``--additional-python-modules great-expectations==<version>`` until PR-057: GX's
transitive tree resolved from PyPI at every start (~21 minutes in the worst runs), and a PyPI
outage on a Thursday failed the gate with no gold that week. These tests pin the three pieces
that replace it, so a later edit cannot bring PyPI back without a red test.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ETL_GLUE = REPO / "terraform/modules/etl-glue/main.tf"
BUILD = REPO / "scripts/build_dq_package.sh"


def _silver_dq_job() -> str:
    text = ETL_GLUE.read_text(encoding="utf-8")
    start = text.index('resource "aws_glue_job" "silver_dq"')
    return text[start : text.index("\n}\n", start)]


def test_the_job_installs_the_zip_without_an_index():
    job = _silver_dq_job()
    assert "great-expectations==" not in job
    assert (
        '"--additional-python-modules"       = '
        '"s3://${aws_s3_object.dq_wheels[0].bucket}/${aws_s3_object.dq_wheels[0].key}"'
    ) in job
    # --no-deps is required with Glue's installer (UY-043.4.1), not only --no-index.
    assert '"--python-modules-installer-option" = "--no-index --no-deps"' in job


def test_the_zip_is_uploaded_by_terraform_with_its_content_hash():
    text = ETL_GLUE.read_text(encoding="utf-8")
    block = text[text.index('resource "aws_s3_object" "dq_wheels"') :]
    block = block[: block.index("\n}\n")]
    # A multipart upload's ETag is not the MD5: `etag` would plan a change on every run.
    assert "source_hash = filemd5(var.dq_wheels_path)" in block
    assert "etag" not in block
    # A variable from the root, never a literal: `terraform validate` would evaluate
    # filemd5() on a literal and fail in CI, where nothing is built (the first push did).
    root = (REPO / "terraform/variables.tf").read_text(encoding="utf-8")
    assert 'default     = "../dist/loteria_dq.gluewheels.zip"' in root
    assert "dq_wheels_path   = var.dq_wheels_path" in (REPO / "terraform/main.tf").read_text(
        encoding="utf-8"
    )


def test_the_zip_is_built_from_the_lock_uruguay_installs():
    script = BUILD.read_text(encoding="utf-8")
    assert 'LOCK="requirements/uy-dq.lock"' in script
    assert re.search(r"^source scripts/_glue_wheels\.sh$", script, re.M)
    assert 'glue_wheels_download "$LOCK"' in script
    # One download for both gates: Uruguay's build uses the same helper.
    uy = (REPO / "scripts/build_uy_dq_package.sh").read_text(encoding="utf-8")
    assert 'glue_wheels_download "$LOCK" "$WHEELS"' in uy
    assert "-m pip download" not in uy
