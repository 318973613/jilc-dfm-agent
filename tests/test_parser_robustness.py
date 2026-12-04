"""Adversarial input and public CLI regression tests, using generated projects."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from dfm_agent.parser import parse, parse_all
from dfm_agent.parser.common import ProjectError
from dfm_agent.parser.eprj2 import parse as parse_sqlite
from tests.fixtures.parser_projects import line, make_project


def invoke(*args, parser_cli=False):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent.parser" if parser_cli else "dfm_agent", *map(str, args)],
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize("payload", [b"", b"not sqlite", b'{"tracks": []}'])
def test_non_sqlite_is_actionable(tmp_path, payload):
    source = tmp_path / "fake.eprj2"
    source.write_bytes(payload)
    with pytest.raises(ProjectError, match="不是 SQLite.*请"):
        parse(source)
    result = invoke("stats", source)
    assert result.returncode == 2
    assert "不是 SQLite" in result.stderr and "重新导出" in result.stderr
    assert "Traceback" not in result.stderr


def test_empty_database_and_empty_documents(tmp_path):
    for name, documents in [("no-schema", False), ("no-rows", True)]:
        source = make_project(tmp_path / f"{name}.eprj2", documents=documents)
        with pytest.raises(ProjectError, match="工程为空"):
            parse(source)


def test_schematic_only_is_not_pcb_pass(tmp_path):
    source = make_project(tmp_path / "sch.eprj2", [("原理图", [["DOCTYPE", "SCH"]], 1)])
    with pytest.raises(ProjectError, match="没有 PCB.*添加 PCB"):
        parse(source)
    result = invoke("check", source)
    assert result.returncode == 2 and "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "data, message",
    [
        ('["LINE",', "第 1 行 JSON 损坏"),
        ('["DOCTYPE","PCB"]\n\n{bad', "第 3 行 JSON 损坏"),
        ("{}", "记录结构错误"),
        ("null", "记录结构错误"),
        ("[123]", "记录结构错误"),
        ('["LINE"]', "字段不足"),
        ("", "文档为空"),
        (None, "记录不是文本"),
    ],
)
def test_bad_records_fail_instead_of_silent_partial_board(tmp_path, data, message):
    source = make_project(tmp_path / "broken.eprj2", [("损坏板", data)])
    with pytest.raises(ProjectError, match=message):
        parse(source)
    result = invoke("stats", source)
    assert result.returncode == 2 and "损坏板" in result.stderr
    assert "Traceback" not in result.stderr


def test_unknown_primitives_are_counted_and_reported(tmp_path):
    source = make_project(
        tmp_path / "future.eprj2", [("未来板", [line(), ["FUTURE", "a"], ["FUTURE", "b"], ["ANOTHER", "c"]])]
    )
    with pytest.warns(UserWarning, match="'FUTURE': 2"):
        board = parse(source)
    assert len(board.tracks) == 1
    assert board.parser_info["unknown_primitives"] == {"FUTURE": 2, "ANOTHER": 1}
    result = invoke("stats", source, parser_cli=True)
    assert result.returncode == 0
    assert json.loads(result.stdout)["pcbs"][0]["parser"]["unknown_primitives"] == {"FUTURE": 2, "ANOTHER": 1}
    assert "未纳入几何检查" in result.stderr


@pytest.mark.parametrize("value", [1e100, -1e100, float("nan"), float("inf"), "1e100", 10**500, True])
def test_huge_and_nonfinite_coordinates_are_rejected(tmp_path, value):
    record = line()
    record[5] = value
    source = make_project(tmp_path / "huge.eprj2", [("大坐标", [record])])
    with pytest.raises(ProjectError, match="坐标/尺寸"):
        parse(source)
    result = invoke("check", source)
    assert result.returncode == 2 and "Traceback" not in result.stderr


def test_huge_outline_and_component_coordinates(tmp_path):
    for record in [["POLY", "p", 0, "", 11, 1, ["R", 1e200, 0, 10, 10]], ["COMPONENT", "c", 0, 1, 1e200, 0, 0]]:
        source = make_project(tmp_path / "huge.eprj2", [("PCB", [record])])
        with pytest.raises(ProjectError, match="坐标/尺寸|封装"):
            parse(source)


def test_chinese_spaces_and_uri_punctuation(tmp_path):
    source = make_project(tmp_path / "中文 空格 # ? %" / "测试 板.eprj2", [("中文 板", [line()])])
    assert len(parse(source).tracks) == 1
    result = invoke("stats", source)
    assert result.returncode == 0
    assert json.loads(result.stdout)["counts"]["tracks"] == 1


def test_readonly_input_creates_no_sidecars(tmp_path):
    directory = tmp_path / "只读 目录"
    source = make_project(directory / "只读.eprj2", [("PCB", [line()])])
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    directory.chmod(0o555)
    source.chmod(0o444)
    try:
        assert len(parse_sqlite(source).tracks) == 1
        result = invoke("stats", source)
        assert result.returncode == 0, result.stderr
        assert {p.name: p.read_bytes() for p in directory.iterdir()} == before
    finally:
        directory.chmod(0o755)
        source.chmod(0o644)


def test_wal_data_is_not_lost(tmp_path):
    source = make_project(tmp_path / "live.eprj2", [("PCB", [line()])])
    with sqlite3.connect(source) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("UPDATE documents SET dataStr=?", (json.dumps(line("new")),))
        writer.commit()
        assert parse(source).tracks[0].net == "new"


def test_read_permission_error_is_translated(monkeypatch, tmp_path):
    source = make_project(tmp_path / "no-read.eprj2", [("PCB", [line()])])

    def denied(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(ProjectError, match="读取权限"):
        parse(source)


def test_missing_project_is_actionable(tmp_path):
    with pytest.raises(ProjectError, match="路径不存在"):
        parse(tmp_path / "missing.eprj2")


def test_bad_schema_is_actionable(tmp_path):
    source = tmp_path / "bad-schema.eprj2"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE documents (uuid TEXT)")
    with pytest.raises(ProjectError, match="缺少 docType/dataStr"):
        parse(source)


def test_explicit_debug_is_required_for_tracebacks(tmp_path):
    source = tmp_path / "bad.eprj2"
    source.write_bytes(b"bad")
    for parser_cli in (False, True):
        normal = invoke("stats", source, parser_cli=parser_cli)
        debug = invoke("stats", source, "--debug", parser_cli=parser_cli)
        assert normal.returncode == debug.returncode == 2
        assert "Traceback" not in normal.stderr
        assert "Traceback" in debug.stderr
        assert "不是 SQLite" in debug.stderr


@pytest.fixture
def multi(tmp_path):
    # Identical geometry on separate PCBs must not trigger inter-board clearance.
    return make_project(tmp_path / "多 板.eprj2", [("电源", [line("A")]), ("控制", [line("B")])])


def test_multi_pcb_names_ordinals_and_isolation(multi):
    boards = parse_all(multi)
    assert [(b.pcb_index, b.pcb_name, len(b.tracks)) for b in boards] == [(1, "电源", 1), (2, "控制", 1)]
    assert parse_all(multi, "电源")[0].tracks[0].net == "A"
    assert parse_all(multi, "2")[0].tracks[0].net == "B"
    assert parse(multi, pcb=2).pcb_name == "控制"
    boards[0].tracks.clear()
    assert len(boards[1].tracks) == 1


@pytest.mark.parametrize("selector", ["0", "-1", "3", "不存在"])
def test_multi_invalid_selection(multi, selector):
    with pytest.raises(ProjectError, match="可选：1: 电源、2: 控制"):
        parse_all(multi, selector)


def test_duplicate_name_requires_ordinal(tmp_path):
    source = make_project(tmp_path / "dupe.eprj2", [("重复", [line()]), ("重复", [line()])])
    with pytest.raises(ProjectError, match="名称.*重复"):
        parse_all(source, "重复")
    assert parse_all(source, "2")[0].pcb_index == 2


def test_selected_pcb_does_not_decode_other_corrupt_board(tmp_path):
    source = make_project(tmp_path / "partly-bad.eprj2", [("好板", [line()]), ("坏板", "{bad")])
    assert len(parse_all(source, 1)[0].tracks) == 1
    with pytest.raises(ProjectError, match="坏板"):
        parse_all(source)


def test_multi_pcb_cli_groups_and_selects(multi):
    result = invoke("check", multi, parser_cli=True)
    assert result.returncode == 0, result.stderr
    groups = json.loads(result.stdout)
    assert groups["pcb_count"] == 2
    assert [g["pcb"]["name"] for g in groups["pcbs"]] == ["电源", "控制"]
    assert all(not g["result"]["violations"] for g in groups["pcbs"])
    for selector in ("控制", "2"):
        one = invoke("stats", multi, "--pcb", selector, parser_cli=True)
        assert one.returncode == 0, one.stderr
        assert json.loads(one.stdout)["pcbs"][0]["pcb"]["name"] == "控制"
    grouped = invoke("check", multi)
    assert grouped.returncode == 0, grouped.stderr
    grouped_report = json.loads(grouped.stdout)
    assert len(grouped_report["pcbs"]) == 2
    assert [g["name"] for g in grouped_report["pcbs"]] == ["电源", "控制"]
    assert all(not g["check"]["violations"] for g in grouped_report["pcbs"])


def test_legacy_empty_record_placeholder_is_valid(tmp_path):
    source = make_project(tmp_path / "placeholder.eprj2", [("PCB", [[], line(), []])])
    assert len(parse(source).tracks) == 1


def test_folder_reader_uses_same_validation_and_groups(tmp_path):
    root = tmp_path / "文件夹 空格.eprj3"
    root.mkdir()
    for name in ("一", "二"):
        (root / f"{name}.json").write_text("\n".join(map(json.dumps, [["DOCTYPE", "PCB"], line()])), encoding="utf-8")
    assert len(parse_all(root)) == 2
    assert len(parse_all(root, "二")[0].tracks) == 1
    (root / "一.json").write_text('["DOCTYPE","PCB"]\n{bad', encoding="utf-8")
    with pytest.raises(ProjectError, match="第 2 行 JSON 损坏"):
        parse_all(root)


def test_empty_and_unsupported_folder_are_actionable(tmp_path):
    root = tmp_path / "empty.eprj3"
    root.mkdir()
    with pytest.raises(ProjectError, match="工程为空"):
        parse_all(root)
    (root / "pcb.epcb").write_text('{"type":"DOCHEAD"}||{"docType":"PCB"}|\n', encoding="utf-8")
    with pytest.raises(ProjectError, match="暂不支持.*导出 .eprj2"):
        parse_all(root)


def test_missing_footprint_cannot_silently_lose_pads(tmp_path):
    component = ["COMPONENT", "part", 0, 1, 0, 0, 0]
    source = make_project(tmp_path / "missing-fp.eprj2", [("PCB", [component])])
    with pytest.raises(ProjectError, match="缺少可读取的封装.*更新封装"):
        parse(source)


def test_truncated_database_is_actionable(tmp_path):
    source = tmp_path / "truncated.eprj2"
    source.write_bytes(b"SQLite format 3\x00" + b"\x00" * 90)
    with pytest.raises(ProjectError, match="数据库损坏"):
        parse(source)
    result = invoke("stats", source)
    assert result.returncode == 2 and "Traceback" not in result.stderr


def test_headerless_legacy_folder_remains_compatible(tmp_path):
    root = tmp_path / "legacy.eprj3"
    root.mkdir()
    (root / "pcb.json").write_text(json.dumps(line()), encoding="utf-8")
    assert len(parse_all(root)[0].tracks) == 1
