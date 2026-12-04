"""Synthetic archive regressions for formats observed in public field projects."""

import json
import zipfile

import pytest

from dfm_agent.parser import parse, parse_all
from dfm_agent.parser.common import ProjectError
from tests.fixtures.parser_projects import line, make_project
from tests.test_parser_robustness import invoke


def encoded(rows):
    return "\n".join(json.dumps(r) for r in rows)


def package(tmp_path, members, suffix=".epro"):
    path = tmp_path / ("中文 工程" + suffix)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


def legacy_members(inline=False):
    pad = ["PAD", "pad", 0, "", 1, "1", 0, 0, 0, None, ["RECT", 20, 10]]
    footprint = [["DOCTYPE", "FOOTPRINT", "1.8"], ["HEAD", {"uuid": "fp"}], pad]
    board = [
        ["DOCTYPE", "PCB", "1.8"],
        ["HEAD", {"editorVersion": "2.2"}],
        ["COMPONENT", "c", 0, 1, 100, 200, 0],
        ["ATTR", "a", 0, "c", 3, None, None, "Footprint", "fp", 0, 0],
        ["PAD_NET", "c", "1", "VCC"],
        line(),
        ["POLY", "outline", 0, "", 11, 0, ["R", 0, 0, 1000, 500]],
    ]
    members = {
        "project.json": json.dumps({"pcbs": {"pcb1": "电源", "pcb2": "控制"}}),
        "PCB/pcb1.epcb": encoded((footprint if inline else []) + board),
        "PCB/pcb2.epcb": encoded([["DOCTYPE", "PCB"], line("B")]),
    }
    if not inline:
        members["FOOTPRINT/fp.efoo"] = encoded(footprint)
    return members


@pytest.mark.parametrize("inline", [False, True])
@pytest.mark.parametrize("suffix", [".epro", ".epro2", ".eprj", ".eprj2"])
def test_legacy_zip_geometry_and_footprint_isolation(tmp_path, inline, suffix):
    path = package(tmp_path, legacy_members(inline), suffix)
    boards = parse_all(path)
    assert len(boards) == 2
    a, b = boards
    assert len(a.pads) == 1 and not b.pads
    assert a.pads[0].net == "VCC"
    assert a.pads[0].xy == pytest.approx((2.54, 5.08))
    assert len(a.tracks) == len(b.tracks) == 1  # Footprints never become PCB tracks.
    assert a.parser_info["unknown_primitives"] == {}
    assert max(x for ring in a.board_outline for x, y in ring) == pytest.approx(25.4)
    assert parse_all(path, "控制")[0].tracks[0].net == "B"


def test_sqlite_magic_takes_precedence_over_export_suffix(tmp_path):
    path = make_project(tmp_path / "database.epro2", [("PCB", [line()])])
    assert len(parse(path).tracks) == 1


def test_legacy_archive_device_fallback_and_poured_cache(tmp_path):
    members = legacy_members()
    meta = json.loads(members["project.json"])
    meta["devices"] = {"dev": {"attributes": {"Footprint": "fp"}}}
    members["project.json"] = json.dumps(meta)
    members["PCB/pcb1.epcb"] = (
        members["PCB/pcb1.epcb"].replace('"Footprint", "fp"', '"Device", "dev"')
        + "\n"
        + encoded(
            [
                ["POUR", "pour", 0, "VCC", 1, 0, "", 0, ["R", 0, 0, 100, 100]],
                ["POURED", "cache", "pour", 0, True, [[0, 0, "L", 10, 0, 10, 10, 0, 0]]],
            ]
        )
    )
    board = parse_all(package(tmp_path, members), "电源")[0]
    assert len(board.pads) == 1
    assert board.pours[0]["fill_points"][0][0][1] == pytest.approx((2.54, 0))
    assert "POURED" not in board.parser_info["unknown_primitives"]


def test_v3_log_is_actionable_in_both_clis(tmp_path):
    log = "\n".join(
        [
            '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"pcb-1"}|',
            '{"type":"POLY","id":"outline"}||{"layerId":11,"path":["R",0,0,1000,500]}|',
        ]
    )
    path = package(tmp_path, {"project2.json": "{}", "工程.epru": log}, ".epro2")
    assert len(parse(path).board_outline) == 1
    for parser_cli in (False, True):
        for cmd in ("stats", "check"):
            result = invoke(cmd, path, parser_cli=parser_cli)
            assert result.returncode == 0 and "Traceback" not in result.stderr


@pytest.mark.parametrize("suffix", [".eprj2", ".epro2"])
def test_raw_v3_log_is_recognized_even_when_renamed(tmp_path, suffix):
    path = tmp_path / ("工程" + suffix)
    path.write_text('{"type": "DOCHEAD", "ticket": 1}||{"docType":"PCB"}|', encoding="utf-8")
    with pytest.raises(ProjectError, match=r"暂不支持 V3.*\.epru"):
        parse(path)
    for parser_cli in (False, True):
        for command in ("stats", "check"):
            result = invoke(command, path, parser_cli=parser_cli)
            assert result.returncode == 2 and not result.stdout
            assert "Traceback" not in result.stderr
            assert "勿仅修改扩展名" in result.stderr


def test_empty_placeholders_in_legacy_footprints(tmp_path):
    members = legacy_members()
    members["FOOTPRINT/fp.efoo"] += "\n[]\n"
    board = parse_all(package(tmp_path, members), "电源")[0]
    assert len(board.pads) == 1
    assert board.pads[0].xy == pytest.approx((2.54, 5.08))


@pytest.mark.parametrize(
    "members,message",
    [
        ({}, "缺少 project.json"),
        ({"project.json": "[]"}, "pcbs 映射"),
        ({"project.json": "{"}, "ZIP 损坏"),
        ({"project.json": '{"pcbs":{}}'}, "没有 PCB"),
        ({"project.json": '{"pcbs":{"missing":"PCB"}}'}, "缺少 PCB 文档"),
        ({"project.json": '{"pcbs":{},"devices":[]}'}, "devices 结构错误"),
        ({"project.json": '{"pcbs":{},"devices":{"a":[]}}'}, "属性结构错误"),
    ],
)
def test_bad_archive_metadata_is_chinese_error(tmp_path, members, message):
    with pytest.raises(ProjectError, match=message):
        parse(package(tmp_path, members))


def test_truncated_zip_and_invalid_utf8(tmp_path):
    path = tmp_path / "broken.epro"
    path.write_bytes(b"PK\x03\x04broken")
    with pytest.raises(ProjectError, match="ZIP 损坏"):
        parse(path)
    with pytest.raises(ProjectError, match="编码"):
        parse(package(tmp_path, {"project.json": b"\xff"}))


def test_oversized_member_is_rejected_before_decompression(tmp_path, monkeypatch):
    from dfm_agent.parser import archive

    path = package(tmp_path, legacy_members())
    monkeypatch.setattr(archive, "MAX_MEMBER", 8)
    with pytest.raises(ProjectError, match="解压大小超限"):
        parse(path)


def test_invalid_inline_head_is_not_an_attribute_crash(tmp_path):
    members = legacy_members(True)
    members["PCB/pcb1.epcb"] = encoded([["DOCTYPE", "FOOTPRINT"], ["HEAD", []]])
    with pytest.raises(ProjectError, match="内嵌封装缺少 HEAD.uuid"):
        parse(package(tmp_path, members))


def test_missing_footprint_fails_instead_of_zero_pads(tmp_path):
    members = legacy_members()
    del members["FOOTPRINT/fp.efoo"]
    with pytest.raises(ProjectError, match="缺少可读取的封装"):
        parse(package(tmp_path, members))
