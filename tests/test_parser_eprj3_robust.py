"""Malformed projects are generated locally; no editor or vendor fixtures."""

import json
from pathlib import Path

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.parser.common import ProjectError


def record(kind, body, ident="item"):
    return json.dumps({"type": kind, "id": ident}) + "||" + json.dumps(body) + "|"


def container(*rows):
    return "\n".join([record("DOCHEAD", {"docType": "PCB", "uuid": "board"}), *rows]) + "\n"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "pcb").mkdir(parents=True)
    (root / "main.eprj3").write_text('{"format":"folder"}', encoding="utf-8")
    return root


def write_container(root, text):
    source = root / "pcb" / "main.epcb2"
    source.write_text(text, encoding="utf-8")
    return source


def assert_chinese_error(path, match=None):
    with pytest.raises(ProjectError, match=match) as caught:
        parse_all(path)
    assert any("\u4e00" <= char <= "\u9fff" for char in str(caught.value))


def test_missing_pcb_directory(project):
    (project / "pcb").rmdir()
    assert_chinese_error(project, "没有可识别的 PCB")


@pytest.mark.parametrize("entry", ["directory", "index", "container"])
@pytest.mark.parametrize("text", ["", " \n\t\r\n"])
def test_empty_container(project, entry, text):
    source = write_container(project, text)
    path = {"directory": project, "index": project / "main.eprj3", "container": source}[entry]
    assert_chinese_error(path, "为空|没有 V3 文档")


@pytest.mark.parametrize(
    "tail",
    [
        '{"type":"LINE"',
        '{"type":"LINE"}||{"startX":',
        '{"type":"LINE"}||[]|',
        '[]||{}|',
        '{"type":[]}||{}|',
    ],
)
def test_truncated_or_malformed_json_line(project, tail):
    write_container(project, container(tail))
    assert_chinese_error(project, "第 2 行")


def test_unknown_primitive_is_skipped_with_chinese_warning(project):
    write_container(
        project,
        container(
            record("FUTURE_SHAPE", {"unfamiliar": [1, 2, 3]}),
            record("LINE", {"layerId": 1, "startX": 0, "endX": 10, "width": 2}),
        ),
    )
    with pytest.warns(UserWarning, match="未支持的图元.*FUTURE_SHAPE"):
        boards = parse_all(project)
    assert len(boards[0].tracks) == 1
    assert boards[0].parser_info["unknown_primitives"] == {"FUTURE_SHAPE": 1}


@pytest.mark.parametrize("entry", ["directory", "container"])
@pytest.mark.parametrize(
    ("kind", "body", "ident"),
    [
        ("LINE", {"layerId": []}, "line"),
        ("LINE", {"layerId": {}}, "line"),
        ("LINE", {"layerId": "copper"}, "line"),
        ("LINE", {"layerId": 1, "startX": {}}, "line"),
        ("LINE", {"layerId": 1, "width": True}, "line"),
        ("PAD", {"hole": "round"}, "pad"),
        ("PAD", {"defaultPad": [1]}, "pad"),
        ("POLY", {"layerId": 11, "path": 42}, "poly"),
        ("LAYER", {}, "invalid-layer-id"),
        ("PAD_NET", {}, '{"not":"an array"}'),
        ("POURED", {"pourFill": 42}, "cache"),
    ],
)
def test_invalid_field_types(project, entry, kind, body, ident):
    source = write_container(project, container(record(kind, body, ident)))
    assert_chinese_error(project if entry == "directory" else source)


@pytest.mark.parametrize("value", [1e30, -1e30, 10**400, float("inf"), float("nan"), "1e9999"])
def test_huge_or_nonfinite_coordinates(project, value):
    write_container(project, container(record("LINE", {"layerId": 1, "startX": value})))
    assert_chinese_error(project, "安全范围|有效数字")


@pytest.mark.parametrize("suffix", [".eprj3", ".epcb2", ".json", ".epcb"])
def test_non_utf8_files(project, suffix):
    if suffix == ".eprj3":
        write_container(project, container(record("LINE", {"layerId": 1})))
        source = project / "main.eprj3"
    else:
        source = project / "pcb" / ("broken" + suffix)
    source.write_bytes(b"\xff\xfe\x80not utf8")
    assert_chinese_error(project, "UTF-8")


@pytest.mark.parametrize("index", ['{"profile":', "[]", '{"format": []}'])
def test_malformed_index(project, index):
    (project / "main.eprj3").write_text(index, encoding="utf-8")
    write_container(project, container(record("LINE", {"layerId": 1})))
    assert_chinese_error(project, "索引")


@pytest.mark.parametrize("suffix", [".epcb2", ".eprj3", ".json", ".epcb"])
@pytest.mark.parametrize("chained", [False, True])
def test_external_file_symlink_is_never_opened(project, tmp_path, monkeypatch, suffix, chained):
    outside = tmp_path / ("secret" + suffix)
    outside.write_text(container(record("LINE", {"layerId": 1})), encoding="utf-8")
    target = outside
    if chained:
        target = project / "intermediate"
        target.symlink_to(outside)
    source = project / ("linked" + suffix)
    source.symlink_to(target)
    if suffix == ".eprj3":
        (project / "main.eprj3").unlink()
        write_container(project, container(record("LINE", {"layerId": 1})))

    original_open = Path.open
    opened = []

    def guarded_open(path, *args, **kwargs):
        opened.append(path)
        assert path.resolve() != outside, "工程外文件绝不能打开"
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    assert_chinese_error(project, "工程外.*符号链接")
    assert outside not in opened


@pytest.mark.parametrize("entry", ["directory", "index", "container"])
def test_external_directory_symlink_is_never_traversed(project, tmp_path, monkeypatch, entry):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "main.epcb2"
    secret.write_text(container(record("LINE", {"layerId": 1})), encoding="utf-8")
    link = project / "linked"
    link.symlink_to(outside, target_is_directory=True)
    original_open = Path.open

    def guarded_open(path, *args, **kwargs):
        assert not path.resolve().is_relative_to(outside), "工程外目录绝不能读取"
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    path = {"directory": project, "index": project / "main.eprj3", "container": link / secret.name}[entry]
    assert_chinese_error(path, "符号链接")


@pytest.mark.parametrize("suffix", [".epcb2", ".eprj3", ".json", ".epcb"])
def test_direct_symlink_entry_is_rejected(project, tmp_path, suffix):
    outside = tmp_path / ("outside" + suffix)
    outside.write_text(container(record("LINE", {"layerId": 1})), encoding="utf-8")
    source = project / ("entry" + suffix)
    source.symlink_to(outside)
    if suffix in (".eprj3", ".epcb2"):
        assert_chinese_error(source, "符号链接")
    else:
        assert_chinese_error(project, "符号链接")


@pytest.mark.parametrize("cyclic", [False, True])
def test_dangling_or_cyclic_symlink(project, tmp_path, cyclic):
    source = project / "broken.epcb2"
    source.symlink_to(source if cyclic else tmp_path / "missing.epcb2")
    assert_chinese_error(project, "符号链接")


def test_internal_file_link_is_safe_and_readable(project):
    actual = project / "payload"
    actual.write_text(container(record("LINE", {"layerId": 1, "width": 10})), encoding="utf-8")
    (project / "pcb" / "linked.epcb2").symlink_to(actual)
    assert len(parse_all(project)[0].tracks) == 1


def test_internal_directory_cycle_is_skipped_with_warning(project):
    write_container(project, container(record("LINE", {"layerId": 1})))
    (project / "pcb" / "cycle").symlink_to(project, target_is_directory=True)
    with pytest.warns(UserWarning, match="跳过.*目录符号链接"):
        assert len(parse_all(project)[0].tracks) == 1


def test_legacy_malformed_record_is_reported_in_chinese(project):
    (project / "legacy.json").write_text('["DOCTYPE", "PCB"]\n[[], 1]\n', encoding="utf-8")
    assert_chinese_error(project)
