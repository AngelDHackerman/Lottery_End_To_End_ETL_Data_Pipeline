#!/usr/bin/env bash
# Builds the Silver data-quality Glue job artifacts (PR-033).
#
# TWO artifacts, unlike the transformer's single zipapp, because this is a Spark
# (`glueetl`) job and Spark jobs are wired differently from Python Shell ones:
#
#   dist/loteria_silver_dq.py   -> the job's `script_location`. A Spark job's script must
#                                  be a plain .py file; Glue runs it with spark-submit, it
#                                  does NOT run a zip as a zipapp the way pythonshell does.
#                                  So there is no __main__.py trick here (cf.
#                                  scripts/glue_zip_main.py) — the script IS the entry point.
#   dist/loteria_dq_lib.zip     -> the `loteria` package, passed as `--extra-py-files`,
#                                  which puts it on sys.path for the script above.
#
#   dist/loteria_dq.gluewheels.zip -> PR-057: great-expectations and what Glue 5.0 lacks, as
#                                  wheels for Glue's Python 3.11, installed with
#                                  `--additional-python-modules` + `--no-index --no-deps`.
#                                  From requirements/uy-dq.lock: the same closure Uruguay's
#                                  gate installs (one GX resolution for both countries), minus
#                                  the sorteos wheel. pandas and pyarrow ship with Glue 5.0.
#                                  Until PR-057 GX came from PyPI at every start (~21 min in
#                                  the worst run, and a PyPI outage failed the gate).
#
# As with the transformer zip, Terraform does NOT manage these S3 objects — uploading is a
# separate step, and this script prints the commands.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

BUILD_DIR="build/dq"
OUT_ZIP="${REPO_ROOT}/dist/loteria_dq_lib.zip"
OUT_SCRIPT="${REPO_ROOT}/dist/loteria_silver_dq.py"
OUT_WHEELS="${REPO_ROOT}/dist/loteria_dq.gluewheels.zip"
WHEELS_DIR="build/dq-wheels"
LOCK="requirements/uy-dq.lock"

: "${CODE_BUCKET:=lambda-code-zip-prod}"

echo "🔄  Rebuilding Silver DQ package..."
rm -rf "$BUILD_DIR" "$OUT_ZIP" "$OUT_SCRIPT" "$WHEELS_DIR" "$OUT_WHEELS"
mkdir -p "$BUILD_DIR" "$(dirname "$OUT_ZIP")"

cp -r src/loteria "$BUILD_DIR/loteria"
find "$BUILD_DIR" -name '__pycache__' -type d -prune -exec rm -rf {} +

(cd "$BUILD_DIR" && python3 "$REPO_ROOT/scripts/_zipdir.py" "$OUT_ZIP")

# The entry point ships twice on purpose: once as the standalone script Glue executes, and
# once inside the library zip (it lives in src/loteria/dq/ so it is importable and unit
# tested). Copied rather than symlinked so the artifact is self-contained.
cp src/loteria/dq/glue_entrypoint.py "$OUT_SCRIPT"

# The zip of wheels. Byte-identical on every run, like Uruguay's: pip downloads the exact files
# the lock hashes, and _zipdir.py sorts entries and fixes timestamps and modes.
# shellcheck source=scripts/_glue_wheels.sh
source scripts/_glue_wheels.sh
mkdir -p "$WHEELS_DIR/wheels"
glue_wheels_download "$LOCK" "$WHEELS_DIR/wheels"
glue_wheels_pins "$LOCK" > "$WHEELS_DIR/wheels/requirements.txt"
(cd "$WHEELS_DIR" && python3 "$REPO_ROOT/scripts/_zipdir.py" "$OUT_WHEELS")

echo "✅  Silver DQ artifacts ready:"
echo "      $OUT_SCRIPT   (job script_location)"
echo "      $OUT_ZIP   (--extra-py-files)"
echo "      $OUT_WHEELS   (--additional-python-modules; Terraform uploads it)"
echo
echo "    Upload the first two (Terraform does not manage them) — 'make upload-glue' does all"
echo "    three Glue artifacts, 'make deploy' does it after the apply:"
echo "      aws s3 cp $OUT_SCRIPT s3://${CODE_BUCKET}/loteria_silver_dq.py"
echo "      aws s3 cp $OUT_ZIP s3://${CODE_BUCKET}/loteria_dq_lib.zip"
echo
echo "    Both must be uploaded together — the script imports loteria.dq from the zip, so a"
echo "    stale zip fails at import inside the job, not at deploy time."
