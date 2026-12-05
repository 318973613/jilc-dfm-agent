"""End-to-end reporting against small projects built directly in tests."""

import json
import sqlite3
import zipfile

from scripts.field_fix_report import render_markdown, run_project


def _legacy_track(width_mil=1):
    return ["LINE", "track-1", 0, "N", 1, 0, 0, 500, 0, width_mil, 0]


def make_eprj2(path, width_mil=1):
    rows = [["DOCTYPE", "PCB"], _legacy_track(width_mil)]
    data = "\n".join(json.dumps(row) for row in rows)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES ('pcb-1', 3, ?)", (data,))
    return path


def _v3_record(kind, data, ident=None):
    head = {"type": kind, "ticket": 1}
    if ident:
        head["id"] = json.dumps([kind, ident], separators=(",", ":"))
    return json.dumps(head) + "||" + json.dumps(data) + "|\n"


def make_epro2(path):
    log = "".join(
        [
            _v3_record("DOCHEAD", {"docType": "PCB", "uuid": "pcb-1"}),
            _v3_record(
                "LINE",
                {"netName": "N", "layerId": 1, "startX": 0, "startY": 0, "endX": 500, "endY": 0, "width": 1},
                "track-1",
            ),
        ]
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project2.json", '{"version":3}')
        archive.writestr("board.epru", log)
    return path


def make_old_epro(path):
    board = [["DOCTYPE", "PCB", "1.8"], _legacy_track()]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"pcb-1": "Constructed"}}))
        archive.writestr("PCB/pcb-1.epcb", "\n".join(json.dumps(row) for row in board))
    return path


def test_eprj2_pipeline_writes_and_rechecks_external_copy(tmp_path):
    source = make_eprj2(tmp_path / "constructed.eprj2")
    before = source.read_bytes()
    result = run_project(source, tmp_path / "external")

    assert result["status"] == "完成"
    assert result["writeback_status"] == "副本已复检"
    assert result["before_counts"]["min_track_width"]["below_limit"] == 1
    assert result["after_counts"].get("min_track_width", {}).get("below_limit", 0) == 0
    assert result["auto_fixed"] == {"min_track_width": 1}
    assert result["source_unchanged"] and source.read_bytes() == before
    assert result["copy_created"]


def test_epro2_pipeline_writes_and_rechecks_external_copy(tmp_path):
    source = make_epro2(tmp_path / "constructed.epro2")
    original_hash = source.read_bytes()
    result = run_project(source, tmp_path / "external")

    assert result["status"] == "完成"
    assert result["writeback_status"] == "副本已复检"
    assert result["before_counts"]["min_track_width"]["below_limit"] == 1
    assert result["after_counts"].get("min_track_width", {}).get("below_limit", 0) == 0
    assert result["auto_fixed"] == {"min_track_width": 1}
    assert result["source_unchanged"] and source.read_bytes() == original_hash


def test_old_epro_is_reported_as_unwritable_without_claiming_a_fix(tmp_path):
    source = make_old_epro(tmp_path / "constructed.epro")
    before = source.read_bytes()
    result = run_project(source, tmp_path / "external")
    markdown = render_markdown([result], tmp_path)

    assert result["writeback_status"] == "不支持（旧版 .epro）"
    assert result["after_counts"] is None
    assert result["auto_fixed"] == {}
    assert result["manual"]
    assert all("不支持写回" in item["reason"] for item in result["manual"])
    assert result["source_unchanged"] and source.read_bytes() == before
    assert "未写回" in markdown
    assert "不支持写回" in markdown
