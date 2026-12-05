#!/usr/bin/env bash
# Offline review demo. Usage: bash scripts/judge_demo.sh [OUTPUT_DIR]
set -euo pipefail
if (( $# > 1 )); then
    echo "Usage: $0 [OUTPUT_DIR]" >&2
    exit 2
fi
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python_bin="${PYTHON:-python}"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
export PYTHONPATH="$repo_root${PYTHONPATH:+:$PYTHONPATH}"
# Resolve symlinks before creating anything; never write inside the checkout.
output="$("$python_bin" - "$repo_root" "${1:-}" <<'PY'
import sys
import tempfile
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
requested = sys.argv[2]
if requested:
    output = Path(requested).expanduser().resolve()
    if output == repo or repo in output.parents:
        sys.exit("Output directory must be outside the repository")
    output.mkdir(parents=True, exist_ok=False)
else:
    base = Path(tempfile.gettempdir()).resolve()
    if base == repo or repo in base.parents:
        sys.exit("TMPDIR must be outside the repository")
    output = Path(tempfile.mkdtemp(prefix="dfm-judge-", dir=base))
print(output)
PY
)"
cd "$output"
cli() { "$python_bin" -m dfm_agent "$@"; }
echo '[1/8] doctor (optional diagnostics)'
if ! cli doctor > doctor.txt 2>&1; then
    echo "Warning: doctor failed; continuing. See $output/doctor.txt" >&2
fi
cat doctor.txt
echo '[2/8] try --format eprj3'
cli try --format eprj3 -o "$output/try" > try.txt
source_project="$output/try/demo.eprj3"
fixed_project="$output/demo_fixed.eprj3"
echo '[3/8] check: text + json + sarif'
cli check "$source_project" --format text > check_before.txt
cli check "$source_project" --format json > check_before.json
cli check "$source_project" --format sarif > check_before.sarif
echo '[4/8] fix --dry-run'
cli fix "$source_project" --dry-run --format json > fix_dry_run.json
echo '[5/8] fix --apply (copy)'
cli fix "$source_project" --apply -o "$fixed_project" --format json > fix_apply.json
echo '[6/8] check: re-read the saved copy'
cli check "$fixed_project" --format text > check_after.txt
cli check "$fixed_project" --format json > check_after.json
cli check "$fixed_project" --format sarif > check_after.sarif
echo '[7/8] report: HTML comparison'
cli report "$source_project" --fixed "$fixed_project" -o "$output/report.html" > report.txt
echo '[8/8] Summary'
"$python_bin" - "$output" <<'PY'
import json
import sys
from pathlib import Path

output = Path(sys.argv[1])
before = len(json.loads((output / "check_before.json").read_text(encoding="utf-8"))["violations"])
after = len(json.loads((output / "check_after.json").read_text(encoding="utf-8"))["violations"])
summary = {"violations_before": before, "violations_after": after}
(output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print("| Item | Result |\n| --- | --- |")
print(f"| Before violations | {before} |\n| After violations | {after} |")
for name in ("doctor.txt", "try.txt", "try/demo.eprj3", "demo_fixed.eprj3",
             "check_before.txt", "check_before.json", "check_before.sarif",
             "fix_dry_run.json", "fix_apply.json", "check_after.txt", "check_after.json",
             "check_after.sarif", "report.txt", "report.html", "summary.json"):
    print(f"| {name} | {output / name} |")
if after >= before:
    sys.exit("Demo repair did not reduce violations")
PY
