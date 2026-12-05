"""Portable end-to-end coverage for the packaged, offline demo command."""

import hashlib
import json
import sqlite3
import subprocess
import sys

from dfm_agent.parser import parse
from dfm_agent.quickstart import generate_demo
from dfm_agent.rules.engine import check


def test_try_command(tmp_path):
    output = tmp_path / "演示结果"
    result = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", "-o", str(output)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    for name in (
        "demo.eprj2",
        "demo_fixed.eprj2",
        "stats.json",
        "check_before.json",
        "fix_dry_run.json",
        "fix_apply.json",
        "check_after.json",
        "demo_fixed.svg",
        "report.html",
        "summary.json",
    ):
        assert (output / name).stat().st_size > 0
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    source = output / "demo.eprj2"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == summary["original_sha256"]
    assert summary["original_unchanged"]
    before = check(parse(source), profile="auto")
    after = check(parse(output / "demo_fixed.eprj2"), profile="auto")
    assert (
        len(after["violations"])
        == summary["violations_after"]
        < summary["violations_before"]
        == len(before["violations"])
    )
    assert before["profile"] == summary["profile"] == "2layer"
    assert {
        "min_track_width",
        "min_via_annular_ring",
        "copper_to_board_edge",
    } <= {v["rule_id"] for v in before["violations"]}
    assert (summary["violations_before"], summary["violations_after"]) == (4, 2)
    # Compare native records against a fresh synthesis, independently of summary.
    reference = generate_demo(tmp_path / "reference.eprj2")
    with sqlite3.connect(source) as db, sqlite3.connect(reference) as expected:
        assert (
            db.execute("SELECT * FROM documents").fetchall() == expected.execute("SELECT * FROM documents").fetchall()
        )
    assert "[7/7]" in result.stdout
    assert "请打开" in result.stdout and "report.html" in result.stdout
    assert "<svg" in (output / "demo_fixed.svg").read_text(encoding="utf-8")
    assert "<html" in (output / "report.html").read_text(encoding="utf-8")
    # A repeated invocation must preserve the original and all prior results.
    original_bytes = source.read_bytes()
    repeated = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", "-o", str(output)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert repeated.returncode != 0
    assert source.read_bytes() == original_bytes
