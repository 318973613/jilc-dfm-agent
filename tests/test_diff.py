import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def test_diff_demo_try_repair(tmp_path):
    output = tmp_path / "try-output"
    result = _cli("try", "-o", output)
    assert result.returncode == 0, result.stderr
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert (summary["violations_before"], summary["violations_after"]) == (4, 2)

    result = _cli("diff", output / "demo.eprj2", output / "demo_fixed.eprj2", "--format", "json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["counts"] == {"added": 0, "resolved": 2, "persisting": 2}
    assert all(
        item["before_measured_mm"] is not None
        and item["after_measured_mm"] is not None
        and "measured_change_mm" in item
        for item in report["persisting"]
    )


def test_diff_new_error_sets_exit_code_one(tmp_path):
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    still = tmp_path / "still.json"
    board = {"tracks": [{"width": 0.2, "layer": 1, "net": "N1", "points": [[1, 1], [5, 1]]}]}
    old.write_text(json.dumps(board), encoding="utf-8")
    board["tracks"][0]["width"] = 0.08
    new.write_text(json.dumps(board), encoding="utf-8")

    result = _cli("diff", old, new, "--format", "json")
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["counts"]["added"] == 1
    assert report["added"][0]["rule_id"] == "min_track_width"
    assert report["added"][0]["severity"] == "error"

    board["tracks"][0]["width"] = 0.1
    still.write_text(json.dumps(board), encoding="utf-8")
    result = _cli("diff", new, still, "--format", "json")
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["counts"] == {"added": 0, "resolved": 0, "persisting": 1}
    assert report["persisting"][0]["measured_change_mm"] == 0.02
