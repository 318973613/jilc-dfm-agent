import json
import shutil
import sqlite3
import subprocess
import sys
import zipfile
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

    # A fabricated manufacturing-limit defect in the repaired copy must be a
    # new error relative to the original project.
    damaged = output / "demo_fixed_damaged.eprj2"
    shutil.copy2(output / "demo_fixed.eprj2", damaged)
    with sqlite3.connect(damaged) as db:
        data = db.execute("SELECT dataStr FROM documents").fetchone()[0]
        rows = [json.loads(line) for line in data.splitlines()]
        target = next(row for row in rows if len(row) > 1 and row[1] == "fanout-0-0")
        target[-1] = 3.0  # 3 mil = 0.0762 mm, below the 0.1 mm limit.
        db.execute("UPDATE documents SET dataStr=?", ("\n".join(map(json.dumps, rows)) + "\n",))

    result = _cli("diff", output / "demo.eprj2", damaged, "--format", "json")
    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["counts"]["added"] == 1
    assert report["added"][0]["rule_id"] == "min_track_width"
    assert report["added"][0]["severity"] == "error"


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


def _write_board(path, width, x=1.001):
    board = {"tracks": [{"width": width, "layer": 1, "net": "N1", "points": [[x, 1], [5, 1]]}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(board), encoding="utf-8")
    return path


def test_diff_warning_only_addition_keeps_exit_code_zero(tmp_path):
    old = _write_board(tmp_path / "old.json", 0.2)
    new = _write_board(tmp_path / "new.json", 0.12)

    result = _cli("diff", old, new, "--format", "json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["counts"]["added"] == 1
    assert report["added"][0]["severity"] == "warning"


def test_diff_geometry_fingerprint_matches_small_coordinate_jitter(tmp_path):
    old = _write_board(tmp_path / "old.json", 0.12, x=1.001)
    new = _write_board(tmp_path / "new.json", 0.11, x=1.004)

    result = _cli("diff", old, new, "--format", "json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["counts"] == {"added": 0, "resolved": 0, "persisting": 1}
    item = report["persisting"][0]
    assert item["before_measured_mm"] == 0.12
    assert item["after_measured_mm"] == 0.11
    assert item["measured_change_mm"] == -0.01


def test_diff_html_escapes_input_paths_and_has_no_external_resources(tmp_path):
    old = _write_board(tmp_path / "<script>alert(1)</script>.json", 0.2)
    new = _write_board(tmp_path / "new.json", 0.12)

    result = _cli("diff", old, new, "--format", "html")
    assert result.returncode == 0, result.stderr
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in result.stdout
    assert "<script>" not in result.stdout
    assert "href=" not in result.stdout and "src=" not in result.stdout
    assert "https://" not in result.stdout and "http://" not in result.stdout


def test_diff_markdown_contains_three_result_groups(tmp_path):
    old = _write_board(tmp_path / "old.json", 0.2)
    new = _write_board(tmp_path / "new.json", 0.12)

    result = _cli("diff", old, new, "--format", "md")
    assert result.returncode == 0, result.stderr
    assert "## 新增（1）" in result.stdout
    assert "## 已解决（0）" in result.stdout
    assert "## 仍存在（0）" in result.stdout


def test_diff_selects_requested_pcb(tmp_path):
    project = tmp_path / "two-boards.epro2"
    with zipfile.ZipFile(project, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"a": "电源", "b": "控制"}}))
        for uid, net, width in (("a", "POWER", 3), ("b", "CONTROL", 10)):
            rows = [["DOCTYPE", "PCB", "1.8"], ["LINE", "track", 0, net, 1, 0, 0, 100, 0, width, 0]]
            archive.writestr(f"PCB/{uid}.epcb", "\n".join(json.dumps(row) for row in rows))

    result = _cli("diff", project, project, "--pcb", "电源", "--format", "json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["counts"] == {"added": 0, "resolved": 0, "persisting": 1}
    assert report["persisting"][0]["pcb"] == "电源"


def test_diff_parse_failure_returns_exit_code_two(tmp_path):
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not valid json", encoding="utf-8")
    valid = _write_board(tmp_path / "valid.json", 0.2)

    result = _cli("diff", invalid, valid, "--format", "json")
    assert result.returncode == 2
    assert "错误：" in result.stderr
    assert "Traceback" not in result.stderr
