import hashlib
import json
import shutil
import subprocess
import sys

from dfm_agent.fix import apply_plan, plan
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions
from tests.test_parser_eprj3 import make_eprj3_dfm_fixture


def _hash_files(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def _validator():
    candidate = shutil.which("lceda-pro") or "/workspace/work/eda/client/lceda-pro/lceda-pro"
    return candidate if shutil.which(candidate) else None


def _validation_errors(cli, epcb2):
    result = subprocess.run(
        [cli, "format", "validate", "--file", str(epcb2)], capture_output=True, text=True, check=False
    )
    envelope = json.loads(result.stdout)
    assert envelope["ok"] is True
    return envelope["value"]["summary"]["error"]


def test_eprj3_writeback_copies_folder_and_changes_only_target_scalars(tmp_path):
    source = make_eprj3_dfm_fixture(tmp_path / "input")
    output = tmp_path / "repaired.eprj3"
    original_hashes = _hash_files(source)
    original_epcb = (source / "pcb" / "fixture.epcb2").read_text(encoding="utf-8")
    boards = parse_all(source)
    board = boards[0]
    fix_plan = plan(board)
    _, verification = apply_plan(board, fix_plan)
    applied = [action for action in verification["actions"] if action["status"] == "applied"]
    assert {action["action"] for action in applied} >= {"widen_track", "increase_via_diameter"}

    cli = _validator()
    errors_before = _validation_errors(cli, source / "pcb" / "fixture.epcb2") if cli else None
    assert write_applied_actions(source, output, [(board, {"verification": verification})]) == output

    after_board = parse_all(output)[0]
    before_findings = {(v["rule_id"], v["object"]) for v in check(board)["violations"]}
    after_findings = {(v["rule_id"], v["object"]) for v in check(after_board)["violations"]}
    assert ("min_track_width", "track:0") in before_findings
    assert ("min_track_width", "track:0") not in after_findings
    assert ("min_via_annular_ring", "via:0") in before_findings
    assert ("min_via_annular_ring", "via:0") not in after_findings
    assert any(rule == "min_clearance" for rule, _ in after_findings)

    after_epcb = (output / "pcb" / "fixture.epcb2").read_text(encoding="utf-8")
    before_lines, after_lines = original_epcb.splitlines(), after_epcb.splitlines()
    assert len(before_lines) == len(after_lines)
    changed = [
        index for index, (left, right) in enumerate(zip(before_lines, after_lines, strict=True)) if left != right
    ]
    assert len(changed) == 2
    for index in changed:
        before_head, before_body = before_lines[index].split("||", 1)
        after_head, after_body = after_lines[index].split("||", 1)
        assert before_head == after_head
        before_record = json.loads(before_body.rstrip("|"))
        after_record = json.loads(after_body.rstrip("|"))
        changed_fields = {key for key in before_record if before_record[key] != after_record[key]}
        assert changed_fields == ({"width"} if before_record.get("width") is not None else {"viaDiameter"})

    output_hashes = _hash_files(output)
    assert original_hashes.keys() == output_hashes.keys()
    target_file = "pcb/fixture.epcb2"
    assert original_hashes[target_file] != output_hashes[target_file]
    assert all(original_hashes[name] == output_hashes[name] for name in original_hashes if name != target_file)
    assert _hash_files(source) == original_hashes

    if cli:
        errors_after = _validation_errors(cli, output / "pcb" / "fixture.epcb2")
        assert errors_after <= errors_before


def test_eprj3_writeback_rejects_source_and_preserves_existing_output(tmp_path):
    source = make_eprj3_dfm_fixture(tmp_path / "input")
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board))

    import pytest

    with pytest.raises(ValueError, match="不能与输入工程相同"):
        write_applied_actions(source, source, [(board, {"verification": verification})], force=True)

    existing = tmp_path / "existing"
    existing.mkdir()
    marker = existing / "keep.bin"
    marker.write_bytes(b"unchanged")
    with pytest.raises(ValueError, match="已存在"):
        write_applied_actions(source, existing, [(board, {"verification": verification})])
    assert marker.read_bytes() == b"unchanged"


def test_fix_cli_dispatches_folder_project_writeback(tmp_path):
    source = make_eprj3_dfm_fixture(tmp_path / "input")
    output = tmp_path / "cli-repaired.eprj3"
    original = _hash_files(source)
    result = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["writeback"]["output"] == str(output)
    assert len(parse_all(output)[0].tracks) == 4
    assert _hash_files(source) == original
