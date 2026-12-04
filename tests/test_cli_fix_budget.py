import json
import subprocess
import sys

import pytest

from dfm_agent.models import Board, Track


def fixture_board(tmp_path):
    path = tmp_path / "many.json"
    Board(tracks=[Track(0.08, 1, str(i), [(0, i * 3), (1, i * 3)]) for i in range(12)]).to_json(path)
    return path


@pytest.mark.parametrize("extra,count", [([], 12), (["--max-auto-actions", "2"], 2), (["--max-auto-actions", "0"], 0)])
def test_fix_cli_optional_budget(tmp_path, extra, count):
    path = fixture_board(tmp_path)
    result = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(path), "--dry-run", *extra],
        capture_output=True,
        text=True,
        check=True,
    )
    actions = json.loads(result.stdout)["verification"]["actions"]
    assert len(actions) == 12
    assert sum(a["status"] == "applied" for a in actions) == count


@pytest.mark.parametrize("extra,count", [([], 12), (["--max-auto-fix", "2"], 2), (["--max-auto-fix", "0"], 0)])
def test_report_cli_optional_budget(tmp_path, extra, count):
    path = fixture_board(tmp_path)
    output = tmp_path / "report.html"
    subprocess.run(
        [sys.executable, "-m", "dfm_agent", "report", str(path), "-o", str(output), *extra],
        capture_output=True,
        text=True,
        check=True,
    )
    assert output.read_text().count("通过：内存副本复验完成") == count


def test_report_rejects_negative_budget(tmp_path):
    path = fixture_board(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dfm_agent",
            "report",
            str(path),
            "-o",
            str(tmp_path / "bad.html"),
            "--max-auto-fix",
            "-1",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert not (tmp_path / "bad.html").exists()
