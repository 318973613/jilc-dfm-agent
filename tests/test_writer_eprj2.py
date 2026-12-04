import json
import sqlite3
import subprocess
import sys

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer.eprj2 import _target_updates, write_applied_actions


def make_project(path, data):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES ('pcb-1', 3, ?)", (data,))
        db.execute("INSERT INTO documents VALUES ('other', 1, ?)", ('["SCH","untouched"]\n',))
    return path


def read_documents(path):
    with sqlite3.connect(path) as db:
        return db.execute("SELECT uuid, dataStr FROM documents ORDER BY uuid").fetchall()


def make_mixed_project(path, *, native_violations=True):
    rows = [["DOCTYPE", "PCB"]]
    if native_violations:
        rows += [
            ["LINE", "line-1", 0, "n1", 1, 0, 0, 500, 0, 1, 0],
            ["VIA", "via-1", 0, "n2", 1, 2000, 0, 10, 11],
        ]
    rows += [
        ["COMPONENT", "cmp-1", "", 1, 4000, 1000, 0],
        ["ATTR", "attr-1", 0, "cmp-1", 0, 0, 0, "Footprint", "fp-1", 0, 0],
        ["PROP", "untouched", {"keep": [1, 2]}],
    ]
    pcb_data = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
    footprint = (
        json.dumps(
            ["PAD", "fp-pad-1", 0, "", 1, "1", 0, 0, 0, ["ELLIPSE", 10, 10], ["ROUND", 11, 11], []],
            separators=(",", ":"),
        )
        + "\n"
    )
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES ('pcb-1', 3, ?)", (pcb_data,))
        db.execute("INSERT INTO documents VALUES ('other', 1, ?)", ('["SCH","untouched"]\n',))
        db.execute("CREATE TABLE components (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO components VALUES ('fp-1', 4, ?)", (footprint,))
        db.execute("CREATE TABLE attributes (device_uuid TEXT, key TEXT, value TEXT)")
    return path


def test_apply_cli_writes_only_width_token_to_verified_copy(tmp_path):
    source = tmp_path / "原工程.eprj2"
    output = tmp_path / "修复后.eprj2"
    untouched = '["DOCTYPE", "PCB"]\n'
    line = ' [ "LINE" , "line-1" , 0 , "N" , 1 , 0 , 0 , 100 , 0 , 1 , 0 ] \r\n'
    tail = '["PROP","opaque",{"keep": [1, 2]}]\n'
    original_data = untouched + line + tail
    make_project(source, original_data)

    run = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output)],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    payload = json.loads(run.stdout)
    assert payload["writeback"]["output"] == str(output)
    assert payload["verification"]["actions"][0]["status"] == "applied"
    assert payload["verification"]["violations_after"] == 0

    source_rows = dict(read_documents(source))
    output_rows = dict(read_documents(output))
    assert source_rows["pcb-1"] == original_data
    assert source_rows["other"] == output_rows["other"] == '["SCH","untouched"]\n'
    after_lines = output_rows["pcb-1"].splitlines(keepends=True)
    before_lines = original_data.splitlines(keepends=True)
    assert [i for i, (a, b) in enumerate(zip(before_lines, after_lines, strict=False)) if a != b] == [1]
    assert after_lines[0] == before_lines[0]
    assert after_lines[2] == before_lines[2]
    assert '"line-1"' in after_lines[1] and '"N"' in after_lines[1]
    assert json.loads(after_lines[1])[9] == 5

    before_board, after_board = parse_all(source)[0], parse_all(output)[0]
    assert (
        len(before_board.tracks),
        len(before_board.vias),
        len(before_board.pads),
        len(before_board.texts),
        len(before_board.board_outline),
    ) == (
        len(after_board.tracks),
        len(after_board.vias),
        len(after_board.pads),
        len(after_board.texts),
        len(after_board.board_outline),
    )

    before = output.read_bytes()
    blocked = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output)],
        capture_output=True,
        text=True,
    )
    assert blocked.returncode == 2 and "已存在" in blocked.stderr
    assert output.read_bytes() == before
    forced = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output), "--force"],
        capture_output=True,
        text=True,
    )
    assert forced.returncode == 0, forced.stderr
    assert dict(read_documents(source))["pcb-1"] == original_data
    assert json.loads(dict(read_documents(output))["pcb-1"].splitlines()[1])[9] == 5


def test_target_updates_preserve_every_non_target_row_and_format():
    data = (
        '["DOCTYPE", "PCB"]\n'
        ' [ "LINE" , "l" , 0 , "N" , 1 , 0 , 0 , 50 , 0 , 1 , 0 ]\n'
        '["VIA","v",0,"V",1,10,20,18,8]\r\n'
        '["PAD","p",0,"P",1,"1",30,40,0,["ROUND",10,10],["RECT",20,10],[]]\n'
        '["PROP", "same", {"nested":true}]'
    )
    actions = [
        {"action": "widen_track", "target": "track:0", "after": 0.127},
        {"action": "increase_via_diameter", "target": "via:0", "after": 0.5},
        {"action": "increase_pad_size", "target": "pad:0", "after": (0.762, 0.508)},
    ]
    patched, changed = _target_updates(data, actions)
    original_lines = data.splitlines(keepends=True)
    updated_lines = patched.splitlines(keepends=True)
    assert changed == {1, 2, 3}
    assert [i for i, (a, b) in enumerate(zip(original_lines, updated_lines, strict=False)) if a != b] == [1, 2, 3]
    assert updated_lines[0] == original_lines[0] and updated_lines[4] == original_lines[4]
    assert json.loads(updated_lines[1])[9] == pytest.approx(5)
    assert json.loads(updated_lines[2])[7] == 18
    assert json.loads(updated_lines[2])[8] == pytest.approx(0.5 / 0.0254)
    assert json.loads(updated_lines[3])[10][1:] == pytest.approx([30, 20])
    assert updated_lines[1].endswith("\n") and updated_lines[2].endswith("\r\n")


@pytest.mark.parametrize("suffix", [".epro", ".json"])
def test_output_path_guards_and_unsupported_suffix(tmp_path, suffix):
    source = make_project(tmp_path / "input.eprj2", '["DOCTYPE","PCB"]\n')
    with pytest.raises(ValueError, match="不能与输入工程相同"):
        write_applied_actions(source, source, [], force=True)
    existing = tmp_path / "existing.eprj2"
    existing.write_bytes(b"keep")
    with pytest.raises(ValueError, match="已存在"):
        write_applied_actions(source, existing, [])
    assert existing.read_bytes() == b"keep"
    with pytest.raises(ValueError, match=rf"暂不支持写回 {suffix}"):
        write_applied_actions(tmp_path / f"board{suffix}", tmp_path / "out.eprj2", [])


def test_no_applied_actions_still_produce_verified_copy(tmp_path):
    source = make_project(tmp_path / "clean.eprj2", '["DOCTYPE","PCB"]\n')
    board = parse_all(source)[0]
    from dfm_agent.fix import apply_plan, plan

    _, verification = apply_plan(board, plan(board))
    output = tmp_path / "copy.eprj2"
    write_applied_actions(source, output, [(board, {"verification": verification})])
    assert dict(read_documents(output)) == dict(read_documents(source))


def test_writer_rejects_applied_arc_action():
    data = '["ARC","a",0,"N",1,0,0,100,0,90,1]\n'
    with pytest.raises(ValueError, match="僅支持|仅支持 LINE"):
        _target_updates(data, [{"action": "widen_track", "target": "track:0", "after": 0.127}])


def test_apply_mixed_project_skips_footprint_pad_and_writes_native_targets(tmp_path):
    source = make_mixed_project(tmp_path / "mixed.eprj2")
    output = tmp_path / "mixed-fixed.eprj2"
    source_rows = dict(read_documents(source))
    original_board = parse_all(source)[0]
    assert len(original_board.tracks) == len(original_board.vias) == len(original_board.pads) == 1
    assert original_board.pads[0].component == "cmp-1"

    run = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output)],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    payload = json.loads(run.stdout)
    assert payload["writeback"]["output"] == str(output)
    assert payload["writeback"]["manual_actions"] == [
        {
            "target": "pad:0",
            "action": "increase_pad_size",
            "reason": "需人工（封装内焊盘，需在封装编辑器修改）",
        }
    ]
    assert output.exists()
    output_rows = dict(read_documents(output))
    assert source_rows["pcb-1"].splitlines(keepends=True)[0] == output_rows["pcb-1"].splitlines(keepends=True)[0]
    before_lines = source_rows["pcb-1"].splitlines(keepends=True)
    after_lines = output_rows["pcb-1"].splitlines(keepends=True)
    assert [i for i, (before, after) in enumerate(zip(before_lines, after_lines, strict=False)) if before != after] == [
        1,
        2,
    ]
    assert source_rows["other"] == output_rows["other"] == '["SCH","untouched"]\n'
    assert source_rows["pcb-1"] == "".join(before_lines)

    patched_via = json.loads(after_lines[2])
    original_via = json.loads(before_lines[2])
    assert patched_via[7] == original_via[7]
    assert patched_via[8] > original_via[8]
    reparsed = parse_all(output)[0]
    remaining = {(item["rule_id"], item["object"]) for item in check(reparsed)["violations"]}
    assert ("min_track_width", "track:0") not in remaining
    assert ("min_via_annular_ring", "via:0") not in remaining
    assert ("min_pth_annular_ring", "pad:0") in remaining
    assert (
        len(original_board.tracks),
        len(original_board.vias),
        len(original_board.pads),
        len(original_board.texts),
        len(original_board.board_outline),
    ) == (
        len(reparsed.tracks),
        len(reparsed.vias),
        len(reparsed.pads),
        len(reparsed.texts),
        len(reparsed.board_outline),
    )


def test_all_unmappable_applied_actions_report_manual_and_create_no_copy(tmp_path):
    source = make_mixed_project(tmp_path / "footprint-only.eprj2", native_violations=False)
    output = tmp_path / "should-not-exist.eprj2"
    run = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output)],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    payload = json.loads(run.stdout)
    assert payload["writeback"]["output"] is None
    assert "未生成副本" in payload["writeback"]["note"]
    assert payload["writeback"]["manual_actions"][0]["reason"] == "需人工（封装内焊盘，需在封装编辑器修改）"
    assert not output.exists()

    text_run = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output), "--format", "text"],
        capture_output=True,
        text=True,
    )
    assert text_run.returncode == 0, text_run.stderr
    assert "需人工（封装内焊盘，需在封装编辑器修改）" in text_run.stdout
    assert "未生成副本" in text_run.stdout
    assert not output.exists()
