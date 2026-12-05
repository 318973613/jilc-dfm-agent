"""End-to-end coverage for the offline EPRJ3 quickstart."""

import hashlib
import json
import subprocess
import sys

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check


def _hash_files(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def _tree_hash(root):
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def test_try_eprj3_repairs_a_copy_and_preserves_the_original(tmp_path):
    output = tmp_path / "eprj3-demo"
    result = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", "--format", "eprj3", "-o", str(output)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    source = output / "demo.eprj3"
    fixed = output / "demo_fixed.eprj3"
    assert (source / "demo.eprj3").is_file()
    assert (source / "pcb" / "demo.epcb2").is_file()
    assert (fixed / "demo.eprj3").is_file()
    for name in (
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
    before = check(parse_all(source)[0], profile="auto")
    after = check(parse_all(fixed)[0], profile="auto")
    assert len(after["violations"]) == summary["violations_after"] < summary["violations_before"]
    assert len(before["violations"]) == summary["violations_before"]
    board = parse_all(source)[0]
    outline = board.board_outline[0]
    assert min(x for x, _ in outline) == pytest.approx(0)
    assert min(y for _, y in outline) == pytest.approx(0)
    assert max(x for x, _ in outline) == pytest.approx(80)
    assert max(y for _, y in outline) == pytest.approx(60)
    assert len(outline) > 100  # Four genuine rounded corners, not chamfers.
    assert sum(t.layer in (1, 2) for t in board.tracks) == 28
    assert {t.layer for t in board.tracks} == {1, 2, 3}
    assert any(
        abs(b[0] - a[0]) == pytest.approx(abs(b[1] - a[1])) and b != a
        for t in board.tracks
        for a, b in zip(t.points, t.points[1:], strict=False)
    )
    assert len(board.pads) == 81  # MCU48 + RC16 + USB9 + header4 + mounting4.
    assert sum(p.hole > 0 for p in board.pads) == 4
    assert len(board.vias) == 8
    assert len(board.texts) == 15
    assert all(0 < x < 80 and 0 < y < 60 for t in board.tracks for x, y in t.points)
    assert all(0 < p.xy[0] < 80 and 0 < p.xy[1] < 60 for p in board.pads)
    assert "heuristics" not in before
    assert (summary["violations_before"], summary["violations_after"]) == (4, 2)
    assert {(v["rule_id"], v["object"]) for v in before["violations"]} == {
        ("min_track_width", "track:0"),
        ("min_via_annular_ring", "via:0"),
        ("copper_to_board_edge", "track:1"),
        ("drill_to_board_edge", "via:1"),
    }
    assert all(0 < v.xy[0] < 80 and 0 < v.xy[1] < 60 for i, v in enumerate(board.vias) if i != 1)
    assert board.vias[1].xy == pytest.approx((80.8, 30))
    assert before["profile"] == summary["profile"] == "2layer"
    before_ids = {(item["rule_id"], item["object"]) for item in before["violations"]}
    after_ids = {(item["rule_id"], item["object"]) for item in after["violations"]}
    assert ("min_track_width", "track:0") in before_ids
    assert ("min_track_width", "track:0") not in after_ids
    assert ("min_via_annular_ring", "via:0") in before_ids
    assert ("min_via_annular_ring", "via:0") not in after_ids

    # Writer changes only the two intended scalar dimensions.
    original_lines = (source / "pcb/demo.epcb2").read_text().splitlines()
    fixed_lines = (fixed / "pcb/demo.epcb2").read_text().splitlines()
    assert sum(a != b for a, b in zip(original_lines, fixed_lines, strict=True)) == 2

    original_hashes = _hash_files(source)
    assert original_hashes
    assert summary["original_unchanged"]
    assert _tree_hash(source) == summary["original_sha256"]
    assert "[7/7]" in result.stdout
    assert "违规" in result.stdout and "→" in result.stdout
    assert "请打开" in result.stdout and "report.html" in result.stdout
    assert "<svg" in (output / "demo_fixed.svg").read_text(encoding="utf-8")
    assert "<html" in (output / "report.html").read_text(encoding="utf-8")

    repeated = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "try", "--format", "eprj3", "-o", str(output)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert repeated.returncode != 0
    assert _hash_files(source) == original_hashes


def test_generated_and_written_demo_pass_strict_format_validation(tmp_path):
    """Use the installed editor's schema when available, including after writeback."""
    import shutil

    from dfm_agent.fix import apply_plan, plan
    from dfm_agent.quickstart import generate_demo_eprj3
    from dfm_agent.writer import write_applied_actions
    from tests.test_writer_eprj3 import _validator

    cli = _validator()
    if cli is None:
        pytest.skip("EasyEDA format validator is not installed")
    source = generate_demo_eprj3(tmp_path / "native.eprj3")
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board))
    fixed = tmp_path / "fixed.eprj3"
    write_applied_actions(source, fixed, [(board, {"verification": verification})])
    for root in (source, fixed):
        args = [cli, "format", "validate", "--file", str(root / "pcb/demo.epcb2")]
        if shutil.which("xvfb-run"):
            args = ["xvfb-run", "-a", *args]
        result = subprocess.run(args, capture_output=True, text=True, timeout=30, check=True)
        validation = json.loads(result.stdout)
        assert validation["ok"] is True
        assert validation["value"]["summary"]["error"] == 0, validation
