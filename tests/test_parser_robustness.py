"""Adversarial input and public CLI regression tests, using generated projects."""

import json
import sqlite3
import subprocess
import sys
import zipfile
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


# Exercise the public API and the real CLI with the same generated input.
# Keep helpers here independent of other test modules: archive tests import invoke.
FORMATS = ("sqlite", "json-folder", "v3-folder", "v3-index", "epro", "epro2", "epru")


def v3_record(kind, value, ident="item"):
    return json.dumps({"type": kind, "id": ident}) + "||" + json.dumps(value) + "|"


def v3_document(*rows):
    return "\n".join([v3_record("DOCHEAD", {"docType": "PCB", "uuid": "board"}), *rows])


def generated_project(tmp_path, format_name, legacy, modern):
    """Use the existing tiny SQLite fixture and equivalent redistributable records."""
    if format_name == "sqlite":
        source = make_project(tmp_path / "工程.eprj2", [("PCB", legacy if isinstance(legacy, str) else "")])
        if isinstance(legacy, bytes):
            with sqlite3.connect(source) as db:
                db.execute("UPDATE documents SET dataStr=CAST(? AS TEXT)", (legacy,))
        return source
    if format_name in ("json-folder", "v3-folder", "v3-index"):
        root = tmp_path / "工程.eprj3"
        root.mkdir()
        if format_name == "json-folder":
            source, payload = root / "PCB.json", legacy
        else:
            index = root / "工程.eprj3"
            index.write_text('{"format":"folder"}', encoding="utf-8")
            source, payload = root / "PCB.epcb2", modern
        source.write_bytes(payload if isinstance(payload, bytes) else payload.encode("utf-8"))
        return index if format_name == "v3-index" else root
    source = tmp_path / ("工程." + format_name)
    if format_name == "epru":
        source.write_bytes(modern if isinstance(modern, bytes) else modern.encode("utf-8"))
    else:
        members = (
            {"project.json": '{"pcbs":{"board":"PCB"}}', "PCB/board.epcb": legacy}
            if format_name == "epro"
            else {"project2.json": "{}", "board.epru": modern}
        )
        with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, payload in members.items():
                archive.writestr(name, payload)
    return source


def assert_safe_failure(source, message=None):
    for reader in (parse, parse_all):
        with pytest.raises(ProjectError, match=message) as caught:
            reader(source)
        assert any("\u4e00" <= char <= "\u9fff" for char in str(caught.value)), str(caught.value)
    result = invoke("check", source)
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert "错误：" in result.stderr
    assert any("\u4e00" <= char <= "\u9fff" for char in result.stderr)
    assert "Traceback" not in result.stdout + result.stderr
    assert not result.stdout  # A failed parse must not emit a passing DFM report.


@pytest.mark.parametrize("suffix", [".eprj2", ".eprj3", ".epro", ".epro2", ".epru"])
@pytest.mark.parametrize("payload", [b"", b"\xff\xfe\x80", b'{"truncated":'])
def test_empty_truncated_and_binary_files_in_all_formats(tmp_path, suffix, payload):
    source = tmp_path / ("损坏" + suffix)
    source.write_bytes(payload)
    assert_safe_failure(source)


@pytest.mark.parametrize("format_name", FORMATS)
@pytest.mark.parametrize("damage", ["truncated", "missing-fields", "non-utf8", "deep-json"])
def test_malformed_documents_across_formats(tmp_path, format_name, damage):
    legacy, modern = {
        "truncated": ('["DOCTYPE","PCB"]\n["LINE",', v3_document('{"type":"LINE"}||{"startX":')),
        "missing-fields": ('["LINE"]', v3_record("DOCHEAD", {"docType": "PCB"})),
        "non-utf8": (b"\xff\xfe\x80", b"\xff\xfe\x80"),
        "deep-json": ("[" * 1200 + "]" * 1200, v3_document('{"type":"LINE"}||' + "[" * 1200 + "]" * 1200)),
    }[damage]
    assert_safe_failure(generated_project(tmp_path, format_name, legacy, modern))


@pytest.mark.parametrize("format_name", FORMATS)
@pytest.mark.parametrize("value", [10**500, 1e100, float("inf"), float("nan"), "NaN", True])
def test_invalid_numeric_geometry_across_formats(tmp_path, format_name, value):
    row = line()
    row[5] = value
    legacy = '["DOCTYPE","PCB"]\n' + json.dumps(row)
    modern = v3_document(v3_record("LINE", {"layerId": 1, "startX": value, "endX": 100, "width": 10}))
    assert_safe_failure(generated_project(tmp_path, format_name, legacy, modern), "坐标/尺寸")


@pytest.mark.parametrize("format_name", ["epru", "epro2", "v3-folder", "v3-index"])
@pytest.mark.parametrize(
    "kind,value,ident",
    [
        pytest.param("PAD", {"hole": "round"}, "p", id="hole-object"),
        pytest.param("PAD", {"defaultPad": [1]}, "p", id="pad-object"),
        pytest.param("PAD", {"hole": {"width": 10**400, "height": 0.03937}}, "p", id="hole-overflow"),
        pytest.param("LINE", {"layerId": float("inf")}, "l", id="layer-overflow"),
        pytest.param("LINE", {"layerId": "copper"}, "l", id="layer-value"),
        pytest.param("PAD_NET", {}, "null", id="net-null-id"),
        pytest.param("PAD_NET", {}, '{"a":1,"b":2,"c":3}', id="net-object-id"),
        pytest.param("POURED", {"pourFill": 42}, "p", id="cache-not-array"),
        pytest.param("POURED", {}, "42", id="cache-scalar-id"),
        pytest.param("POURED", {"pourFill": [{"path": [10**400]}]}, "p", id="cache-overflow"),
        pytest.param("PAD_NET", {}, "[" * 1200 + "]" * 1200, id="nested-id"),
        pytest.param("LINE", {"layerId": []}, "l", id="falsey-layer"),
        pytest.param("PAD", {"defaultPad": []}, "p", id="falsey-pad"),
    ],
)
def test_v3_field_failures_are_project_errors(tmp_path, format_name, kind, value, ident):
    modern = v3_document(v3_record(kind, value, ident))
    source = generated_project(tmp_path, format_name, "", modern)
    assert_safe_failure(source)
    # The shared text entry also needs to normalize errors before file/ZIP wrappers.
    from dfm_agent.parser.epru import decode_text

    with pytest.raises(ProjectError):
        decode_text(modern)


def test_malformed_sqlite_footprint_is_not_key_error(tmp_path):
    source = make_project(
        tmp_path / "封装.eprj2",
        [("PCB", [["COMPONENT", "c", 0, 1, 0, 0, 0], ["ATTR", "a", 0, "c", 3, 0, 0, "Footprint", "fp", 0, 0]])],
    )
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE components (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute(
            "INSERT INTO components VALUES (?,4,?)",
            ("fp", json.dumps(["PAD", "p", 0, "", 1, "1", 0, 0, 0, None, {}])),
        )
    assert_safe_failure(source, "封装.*损坏.*更新封装")


@pytest.mark.parametrize("suffix", [".epro", ".epro2"])
@pytest.mark.parametrize("damage", ["truncated", "metadata", "missing-pcb", "non-utf8"])
def test_archive_structure_damage_is_actionable(tmp_path, suffix, damage):
    source = tmp_path / ("压缩包" + suffix)
    with zipfile.ZipFile(source, "w") as archive:
        name = "project2.json" if suffix == ".epro2" else "project.json"
        payload = {"truncated": "{}", "metadata": "[]", "missing-pcb": '{"pcbs":{"lost":"PCB"}}', "non-utf8": b"\xff"}[
            damage
        ]
        archive.writestr(name, payload)
    if damage == "truncated":
        source.write_bytes(source.read_bytes()[:-12])
    assert_safe_failure(source)


@pytest.mark.parametrize("format_name", FORMATS)
def test_unknown_primitive_warns_and_keeps_valid_geometry(tmp_path, format_name):
    legacy = "\n".join(map(json.dumps, [["DOCTYPE", "PCB"], line(), ["FUTURE_SHAPE", "future"]]))
    modern = v3_document(v3_record("LINE", {"layerId": 1, "endX": 100, "width": 10}), v3_record("FUTURE_SHAPE", {}))
    source = generated_project(tmp_path, format_name, legacy, modern)
    for reader in (parse, parse_all):
        with pytest.warns(UserWarning, match="未支持的图元.*FUTURE_SHAPE"):
            board = reader(source)
        board = board[0] if isinstance(board, list) else board
        assert len(board.tracks) == 1
        assert board.parser_info["unknown_primitives"] == {"FUTURE_SHAPE": 1}
    result = invoke("check", source)
    assert result.returncode == 0, result.stderr
    assert "未纳入几何检查" in result.stderr
    assert "Traceback" not in result.stdout + result.stderr
    assert json.loads(result.stdout)["violations"] == []


@pytest.mark.parametrize("format_name", ["sqlite", "epro", "epro2"])
def test_wrong_extension_still_uses_recognized_signature(tmp_path, format_name):
    legacy = "\n".join(map(json.dumps, [["DOCTYPE", "PCB"], line()]))
    modern = v3_document(v3_record("LINE", {"layerId": 1, "endX": 100, "width": 10}))
    source = generated_project(tmp_path, format_name, legacy, modern).rename(tmp_path / "重命名.bin")
    assert len(parse(source).tracks) == 1
    assert len(parse_all(source)[0].tracks) == 1
    result = invoke("check", source)
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_wrong_extension_for_raw_log_is_actionable(tmp_path):
    source = tmp_path / "错误.eprj2"
    source.write_text(v3_document(v3_record("LINE", {"layerId": 1})), encoding="utf-8")
    assert_safe_failure(source, "勿仅修改扩展名")


@pytest.mark.parametrize("format_name", FORMATS)
@pytest.mark.parametrize("angle", [5e-324, 1e-320, 1e-300])
def test_arc_underflow_cannot_crash_or_produce_nonfinite_geometry(tmp_path, format_name, angle):
    legacy = "\n".join(map(json.dumps, [["DOCTYPE", "PCB"], ["ARC", "a", 0, "N", 1, 0, 0, 10, 0, angle, 10]]))
    modern = v3_document(
        v3_record("ARC", {"layerId": 1, "startX": 0, "startY": 0, "endX": 10, "endY": 0, "angle": angle, "width": 10})
    )
    assert_safe_failure(generated_project(tmp_path, format_name, legacy, modern), "圆弧角度|坐标/尺寸")


@pytest.mark.parametrize("index", [b"", b"\xff", b'{"profile":', b"[]", b'{"format":[]}'])
@pytest.mark.parametrize("entry", ["v3-folder", "v3-index"])
def test_malformed_index_with_readable_pcb_is_rejected(tmp_path, entry, index):
    source = generated_project(tmp_path, entry, "", v3_document(v3_record("LINE", {"layerId": 1})))
    (tmp_path / "工程.eprj3" / "工程.eprj3").write_bytes(index)
    assert_safe_failure(source, "索引")


def test_truncated_sqlite_check_does_not_print_traceback(tmp_path):
    source = make_project(tmp_path / "截断.eprj2", [("PCB", [line()])])
    source.write_bytes(source.read_bytes()[:100])
    assert_safe_failure(source, "数据库损坏")
