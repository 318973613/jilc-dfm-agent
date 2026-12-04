"""Exercise both installed CLI entry points without a desktop or model service."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "tests/fixtures/bad_board.json"
BOM = ROOT / "tests/fixtures/bom_bad.json"
SNAPSHOT = ROOT / "data/jlc_parts_snapshot.csv"


@pytest.fixture(params=["module", "console"])
def cli(request, tmp_path):
    if request.param == "module":
        prefix = [sys.executable, "-m", "dfm_agent"]
    else:
        executable = shutil.which("dfm-agent")
        assert executable, "Install first: python -m pip install -e '.[dev]'"
        prefix = [executable]
    env = os.environ.copy()
    env["OPENAI_API_KEY"] = ""  # Explicitly force offline mode, even on a developer's machine.
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)

    def invoke(*args):
        result = subprocess.run(
            [*prefix, *map(str, args)], cwd=tmp_path, env=env,
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    return invoke


def test_cli_stats(cli):
    result = json.loads(cli("stats", BOARD))
    assert result["units"] == "mm"
    assert result["counts"] == {
        "tracks": 3, "vias": 1, "pads": 0, "texts": 1, "board_outline": 1,
    }
    assert result["min_track_width_mm"] == pytest.approx(0.08)
    assert result["min_via_hole_mm"] == pytest.approx(0.3)


def test_cli_check(cli):
    result = json.loads(cli("check", BOARD))
    assert result["units"] == "mm"
    assert result["layers"] == 2 and result["copper"] == "1oz"
    findings = {v["rule_id"]: v for v in result["violations"]}
    assert {"min_track_width", "min_clearance", "min_via_annular_ring"} <= findings.keys()
    assert findings["min_track_width"]["object"] == "track:0"
    assert findings["min_track_width"]["measured_mm"] == pytest.approx(0.08)
    assert findings["min_track_width"]["source"]


def test_cli_fix_dry_run(cli):
    original = BOARD.read_bytes()
    result = json.loads(cli("fix", BOARD, "--dry-run"))
    assert result["plan"]["actions"]
    verification = result["verification"]
    assert verification["network_unchanged"] is True
    assert verification["violations_after"] < verification["violations_before"]
    assert {"applied", "manual_review"} <= {a["status"] for a in verification["actions"]}
    assert len(verification["remaining_violations"]) == verification["violations_after"]
    assert BOARD.read_bytes() == original


def test_cli_bom(cli, tmp_path):
    extracted = tmp_path / "bom.json"
    result = json.loads(cli("bom", BOM, "--snapshot", SNAPSHOT, "--output", extracted))
    assert result["is_sample"] is True
    assert result["units"] == "件"
    assert result["snapshot"] == str(SNAPSHOT)
    assert {(v["rule_id"], v["object"]) for v in result["violations"]} >= {
        ("bom_missing_part_number", "R1"), ("bom_zero_stock", "C1"),
        ("bom_package_mismatch", "U1"),
    }
    assert json.loads(extracted.read_text(encoding="utf-8")) == json.loads(BOM.read_text(encoding="utf-8"))


def test_cli_agent_offline(cli, tmp_path):
    request = "总结违规并提出修复顺序"
    stdout = cli("agent", BOARD, request)
    assert "报告已写入" in stdout
    report = tmp_path / "reports/bad_board_agent_report.md"
    assert str(Path("reports") / report.name) in stdout
    text = report.read_text(encoding="utf-8")
    assert "# DFM 检查报告" in text
    assert request in text and str(BOARD) in text
    assert "条违规" in text and "修复计划摘要" in text and "dry-run" in text
    assert "模型调用失败" not in text
