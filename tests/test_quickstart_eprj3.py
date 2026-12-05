"""End-to-end coverage for the offline EPRJ3 quickstart."""

import hashlib
import json
import subprocess
import sys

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
    assert before["profile"] == summary["profile"] == "2layer"
    before_ids = {(item["rule_id"], item["object"]) for item in before["violations"]}
    after_ids = {(item["rule_id"], item["object"]) for item in after["violations"]}
    assert ("min_track_width", "track:0") in before_ids
    assert ("min_track_width", "track:0") not in after_ids
    assert ("min_via_annular_ring", "via:0") in before_ids
    assert ("min_via_annular_ring", "via:0") not in after_ids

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
