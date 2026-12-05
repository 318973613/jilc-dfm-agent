"""Silk size repairs must survive full-board checks and copy-only writeback."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.models import Board, Pad, Text, Track
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions
from tests.test_writer_epro2 import record

CASES = [
    ("width", "min_silk_width", "increase_silk_width", 0.15),
    ("height", "min_silk_height", "increase_silk_height", 1.0),
]


def board_for(dimension, *, near_edge=False):
    text = Text(3, (0.07, 2) if dimension == "width" else (2, 3.3), "R", 0.15, 1.0)
    setattr(text, dimension, 0.05 if dimension == "width" else 0.4)
    if not near_edge:
        text.xy = (2, 2)
    return Board(texts=[text], board_outline=[[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]])


@pytest.mark.parametrize("dimension,rule,action,threshold", CASES)
def test_silk_size_success(dimension, rule, action, threshold):
    board = board_for(dimension)
    fixed, result = apply_plan(board, plan(board))
    assert result["actions"][0]["action"] == action
    assert result["actions"][0]["status"] == "applied"
    assert getattr(fixed.texts[0], dimension) == threshold
    assert result["remaining_violations"] == check(fixed)["violations"] == []


@pytest.mark.parametrize("dimension,rule,action,threshold", CASES)
def test_silk_new_edge_violation_reverts_to_manual(dimension, rule, action, threshold):
    board = board_for(dimension, near_edge=True)
    original = deepcopy(board)
    proposed = plan(board)
    item = next(a for a in proposed["actions"] if a["target"] == "text:0" and a["before"] < threshold)
    assert item["action"] == "manual_review"
    assert "新增违规" in item["reason"]
    # Also reject externally supplied or stale plans at application time. The
    # target goes away, so a count-only gate could have accepted its replacement.
    fixed, result = apply_plan(board, {"actions": [{"action": action, "target": "text:0", "after": threshold}]})
    assert result["actions"][0]["status"] == "manual_review"
    assert "silk_outside_board" in result["actions"][0]["reason"]
    assert fixed == original == board


def make_source(tmp_path, fmt, primitive, dimension):
    width, height = (0.05, 1.0) if dimension == "width" else (0.15, 0.4)
    if fmt == "eprj2":
        row = (
            ["STRING", "s", 0, 3, 100, 100, "R", "", height / 0.0254, width / 0.0254]
            if primitive == "STRING"
            else ["ATTR", "s", 0, "", 3, 100, 100, "Ref", "R", False, True, "default", height / 0.0254, width / 0.0254]
        )
        source = tmp_path / "source.eprj2"
        with sqlite3.connect(source) as db:
            db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
            db.execute("INSERT INTO documents VALUES ('pcb', 3, ?)", (json.dumps(row) + "\n",))
        return source
    payload = record("DOCHEAD", dict(docType="PCB", uuid="pcb")) + record(
        primitive,
        dict(
            layerId=3,
            x=100,
            y=100,
            text="R",
            key="Ref",
            value="R",
            valueVisible=True,
            strokeWidth=width / 0.0254,
            fontSize=height / 0.0254,
        ),
        "s",
    )
    if fmt == "epro2":
        source = tmp_path / "source.epro2"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("project2.json", '{"version":3}')
            archive.writestr("pcb.epru", payload)
            archive.writestr("opaque.bin", b"preserve me")
        return source
    source = tmp_path / "source"
    (source / "pcb").mkdir(parents=True)
    (source / "project.eprj3").write_text("{}")
    (source / "pcb" / "pcb.epcb2").write_text(payload)
    return source


def snapshot(source):
    return (
        {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
        if source.is_dir()
        else source.read_bytes()
    )


@pytest.mark.parametrize("dimension,rule,action,threshold", CASES)
@pytest.mark.parametrize("fmt", ["eprj2", "epro2", "eprj3"])
@pytest.mark.parametrize("primitive", ["STRING", "ATTR"])
def test_silk_writeback_original_file_unchanged(tmp_path, dimension, rule, action, threshold, fmt, primitive):
    source = make_source(tmp_path, fmt, primitive, dimension)
    original = snapshot(source)
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board))
    assert [a["status"] for a in verification["actions"]] == ["applied"]
    output = tmp_path / ("fixed." + fmt)
    assert write_applied_actions(source, output, [(board, {"verification": verification})]) == output
    assert snapshot(source) == original
    assert not check(parse_all(output)[0])["violations"]
    assert getattr(parse_all(output)[0].texts[0], dimension) == pytest.approx(threshold)
    with pytest.raises(ValueError):
        write_applied_actions(source, source, [(board, {"verification": verification})], force=True)
    assert snapshot(source) == original


@pytest.mark.parametrize("dimension,rule,action,threshold", CASES)
def test_independent_final_audit_rolls_back_missed_new_findings(monkeypatch, dimension, rule, action, threshold):
    from dfm_agent.fix.incremental import IncrementalCheck

    board = board_for(dimension, near_edge=True)
    before = deepcopy(board)
    # Simulate a faulty local verifier that only sees the repaired scalar rule.
    monkeypatch.setattr(IncrementalCheck, "recheck", lambda *args: [])
    fixed, result = apply_plan(board, {"actions": [{"action": action, "target": "text:0", "after": threshold}]})
    assert result["actions"][0]["status"] == "manual_review"
    assert "新增违规" in result["actions"][0]["reason"]
    assert fixed == before == board
    assert result["remaining_violations"] == check(board)["violations"]


def test_silk_outside_board_text_moves_by_shortest_safe_vector():
    board = Board(
        texts=[Text(3, (-0.2, 1.0), "R", 0.15, 1.0)],
        board_outline=[[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]],
    )
    before = deepcopy(board)
    proposed = plan(board)
    move = next(a for a in proposed["actions"] if a["action"] == "translate_silk")
    assert move["after"][1] == 0
    fixed, result = apply_plan(board, proposed)
    assert next(a for a in result["actions"] if a["action"] == "translate_silk")["status"] == "applied"
    assert fixed.texts[0].xy[0] > before.texts[0].xy[0]
    assert fixed.texts[0].xy[1] == before.texts[0].xy[1]
    assert check(fixed)["violations"] == []
    assert board == before


def test_silk_outside_board_line_segment_moves_inside_with_margin():
    board = Board(
        tracks=[Track(0.2, 3, "", [(-0.1, 2), (1.0, 2)])],
        board_outline=[[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]],
    )
    proposed = plan(board)
    move = next(a for a in proposed["actions"] if a["action"] == "translate_silk")
    assert move["target"] == "track:0"
    fixed, result = apply_plan(board, proposed)
    assert next(a for a in result["actions"] if a["action"] == "translate_silk")["status"] == "applied"
    assert fixed.tracks[0].points[0][0] >= 0.25


def test_silk_move_that_adds_pad_overlap_falls_back_to_manual():
    board = Board(
        texts=[Text(3, (-0.2, 1.0), "R", 0.15, 1.0)],
        pads=[Pad("GND", 1, (0.4, 1.15), "RECT", 0.2, 0.2)],
        board_outline=[[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]],
    )
    before = deepcopy(board)
    proposed = plan(board)
    item = next(a for a in proposed["actions"] if a["target"] == "text:0")
    assert item["action"] == "manual_review"
    assert "silk_pad_overlap" in item["reason"]
    fixed, result = apply_plan(board, {"actions": [{
        "action": "translate_silk", "target": "text:0", "after": [0.42, 0.0]
    }]})
    assert result["actions"][0]["status"] == "manual_review"
    assert "silk_pad_overlap" in result["actions"][0]["reason"]
    assert fixed == before == board


def make_move_source(tmp_path, fmt, object_kind):
    if fmt == "eprj2":
        rows = [
            ["LINE", f"edge-{i}", 0, "", 11, *a, *b, 0]
            for i, (a, b) in enumerate(
                [((0, 0), (4000, 0)), ((4000, 0), (4000, 4000)),
                 ((4000, 4000), (0, 4000)), ((0, 4000), (0, 0))]
            )
        ]
        if object_kind == "text":
            rows.append(["STRING", "s", 0, 3, -100, 1000, "R", "", 100, 8])
        else:
            rows.append(["LINE", "s", 0, "", 3, -100, 1000, 1000, 1000, 10])
        source = tmp_path / "source.eprj2"
        with sqlite3.connect(source) as db:
            db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
            db.execute("INSERT INTO documents VALUES ('pcb', 3, ?)", ("\n".join(map(json.dumps, rows)) + "\n",))
        return source

    records = [record("DOCHEAD", dict(docType="PCB", uuid="pcb"))]
    for i, (a, b) in enumerate(
        [((0, 0), (4000, 0)), ((4000, 0), (4000, 4000)),
         ((4000, 4000), (0, 4000)), ((0, 4000), (0, 0))]
    ):
        fields = dict(layerId=11, startX=a[0], startY=a[1], endX=b[0], endY=b[1], width=0)
        records.append(record("LINE", fields, f"e{i}"))
    if object_kind == "text":
        records.append(record("STRING", dict(layerId=3, x=-100, y=1000, text="R", fontSize=100, strokeWidth=8), "s"))
    else:
        records.append(record("LINE", dict(layerId=3, startX=-100, startY=1000, endX=1000, endY=1000, width=10), "s"))
    payload = "".join(records)
    if fmt == "epro2":
        source = tmp_path / "source.epro2"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("project2.json", '{"version":3}')
            archive.writestr("pcb.epru", payload)
        return source
    source = tmp_path / "source"
    (source / "pcb").mkdir(parents=True)
    (source / "project.eprj3").write_text("{}")
    (source / "pcb" / "pcb.epcb2").write_text(payload)
    return source


@pytest.mark.parametrize("fmt", ["eprj2", "epro2", "eprj3"])
@pytest.mark.parametrize("object_kind", ["text", "line"])
def test_silk_move_writeback_supported_formats_preserve_source(tmp_path, fmt, object_kind):
    source = make_move_source(tmp_path, fmt, object_kind)
    original = snapshot(source)
    board = parse_all(source)[0]
    fixed, verification = apply_plan(board, plan(board))
    assert next(a for a in verification["actions"] if a["action"] == "translate_silk")["status"] == "applied"
    output = tmp_path / ("fixed." + fmt)
    write_applied_actions(source, output, [(board, {"verification": verification})])
    assert snapshot(source) == original
    reparsed = parse_all(output)[0]
    if object_kind == "text":
        assert reparsed.texts[0].xy[0] > board.texts[0].xy[0]
        assert not check(reparsed)["violations"]
    else:
        assert reparsed.tracks[-1].points[0][0] > board.tracks[-1].points[0][0]
    assert fixed != board
