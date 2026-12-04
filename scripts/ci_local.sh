#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

# Unique paths under a directory that this script never creates: both inputs
# are guaranteed absent, while no developer files are moved or modified.
missing_root="${TMPDIR:-/tmp}/dfm-agent-ci-missing-$$"
DFM_EXAMPLE_PROJECTS="$missing_root/examples" \
DFM_FIELDTEST="$missing_root/fieldtest" \
python -m pytest -q -rs "$@"
