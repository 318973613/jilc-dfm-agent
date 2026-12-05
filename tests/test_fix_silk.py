"""Silk size repairs must survive full-board checks and copy-only writeback."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.models import Board, Text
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
