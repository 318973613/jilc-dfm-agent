"""Optional acute-angle screening must not change manufacturing findings."""

import json
import subprocess
import sys

import pytest

from dfm_agent.models import Board, Track
from dfm_agent.rules.engine import check


@pytest.fixture
def acute_board(tmp_path):
    board = Board(
        tracks=[
            Track(0.2, 1, "N", [(0, 0), (3, 0)]),
            Track(0.2, 1, "N", [(0, 0), (3, 3)]),
            # This used to trigger the default, three-point bend check.
            Track(0.2, 1, "M", [(10, 0), (13, 0), (16, 3)]),
        ]
    )
    path = tmp_path / "acute.json"
    board.to_json(path)
    return board, path


def invoke(path, *args):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent", "check", str(path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )


def test_cli_heuristics_opt_in_and_exit_status(acute_board):
    _, path = acute_board
    default = invoke(path)
    enabled = invoke(path, "--heuristics")
    assert default.returncode == enabled.returncode == 0, default.stderr + enabled.stderr
    baseline, screened = json.loads(default.stdout), json.loads(enabled.stdout)
    assert "acute" not in default.stdout
    assert "heuristics" not in baseline
    assert screened["violations"] == baseline["violations"] == []
    assert len(screened["heuristics"]) == 1
    finding = screened["heuristics"][0]
    assert finding["rule_id"] == "acute_trace_angle"
    assert finding["severity"] == "warning"
    assert finding["measured_degrees"] == 45
    assert finding["threshold_degrees"] == 90


def test_cli_text_displays_degrees_and_keeps_violation_count(acute_board):
    _, path = acute_board
    default = invoke(path, "--format", "text")
    enabled = invoke(path, "--format", "text", "--heuristics")
    assert default.returncode == enabled.returncode == 0, default.stderr + enabled.stderr
    assert "acute" not in default.stdout
    assert "发现违规：0 条" in enabled.stdout
    assert "启发式警告：1 条（不计入违规数）" in enabled.stdout
    assert "acute_trace_angle（warning）" in enabled.stdout
    assert "角度 45.0000°；阈值 90.0000°" in enabled.stdout


def test_engine_defaults_off_and_forces_warning(acute_board, tmp_path):
    board, _ = acute_board
    rules = tmp_path / "rules.json"
    rules.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "id": "acute_angle",
                        "kind": "acute_angle",
                        "threshold_mm": 60,
                        "severity": "error",
                        "layers": [2],
                        "copper": "any",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    baseline = check(board, rules)
    screened = check(board, rules, heuristics=True)
    assert baseline["violations"] == screened["violations"] == []
    assert "heuristics" not in baseline
    assert screened["heuristics"][0]["severity"] == "warning"
    assert screened["heuristics"][0]["threshold_degrees"] == 60
