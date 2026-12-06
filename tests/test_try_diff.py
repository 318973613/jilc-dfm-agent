"""The try workflow records its rule-level before/after findings."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _try(output, *args):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", *args, "-o", str(output)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def _check_diff(output, expected, check_summary=True):
    report = json.loads((output / "diff.json").read_text(encoding="utf-8"))
    assert report["counts"] == expected
    assert (output / "diff.md").is_file()
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    if check_summary:
        assert summary["diff_resolved"] == expected["resolved"]
        assert summary["diff_added"] == expected["added"]
        assert summary["diff_persisting"] == expected["persisting"]
    html = (output / "report.html").read_text(encoding="utf-8")
    assert "版本对比" in html
    assert "<th>规则</th><th>已解决</th><th>新增</th><th>仍存在</th>" in html
    assert html.index('id="version-diff"') < html.index('<section class="manual-guide">')
    for label, count in (("已解决", expected["resolved"]), ("新增", expected["added"]),
                         ("仍存在", expected["persisting"])):
        assert f"<span>{label}</span><strong>{count}</strong>" in html


def test_try_writes_default_version_diff(tmp_path):
    output = tmp_path / "out"
    result = _try(output)
    assert result.returncode == 0, result.stderr
    _check_diff(output, {"added": 0, "resolved": 2, "persisting": 2})


def test_try_writes_confirmed_move_version_diff(tmp_path):
    output = tmp_path / "out_moves"
    result = _try(output, "--accept-moves")
    assert result.returncode == 0, result.stderr
    _check_diff(output, {"added": 0, "resolved": 4, "persisting": 0}, check_summary=False)
