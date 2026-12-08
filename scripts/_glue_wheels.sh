# Sourced, not run. Shared by build_uy_dq_package.sh (UY-026.2) and build_dq_package.sh
# (PR-057): both gates install the same zip shape on the same runtime, so the download that
# fills it lives in one place and the two cannot drift apart.
#
#   glue_wheels_download <lock> <dest>
#
# Downloads exactly the files the lock hashes, as wheels for AWS Glue 5.0: Python 3.11 on the
# manylinux tags Glue accepts (scripts/uy_dq_lock.py resolves for the same target).
glue_wheels_download() {
  local lock="$1" dest="$2"
  python3 -m pip download \
    --requirement "$lock" \
    --require-hashes \
    --no-deps \
    --only-binary=:all: \
    --platform manylinux2014_x86_64 \
    --platform manylinux_2_28_x86_64 \
    --platform manylinux_2_34_x86_64 \
    --python-version 3.11 \
    --implementation cp \
    --dest "$dest" \
    --disable-pip-version-check \
    --quiet
}

# The lock's pins without their hashes: the requirements.txt pip installs from inside the zip.
glue_wheels_pins() {
  grep -E '^[a-z0-9][a-z0-9._-]*==' "$1" | sed 's/ \\$//'
}
