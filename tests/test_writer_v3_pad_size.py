"""Documented V3 pad sizes, native axes, isolation and reparse safety."""

import json
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix.planner import new_violations
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import epro2, write_applied_actions
from tests.test_writer_epro2 import raw_entries, record


def project(tmp_path, container, shape="OVAL", angle=0, bottom=False, shared=False, **extra):
    pad = dict(layerId=12, netName="N", centerX=0, centerY=0, num="1", padAngle=angle,
               hole=dict(holeType="ROUND", width=18, height=18),
               defaultPad=dict(padType=shape, width=20, height=30), specialPad=[],
               padOffsetX=0, padOffsetY=0, relativeAngle=0, plated=True, opaque={"width": 999})
    pad.update(extra)
    lines = [record("DOCHEAD", dict(docType="FOOTPRINT", uuid="fp")), record("PAD", pad, "pad-id"),
             record("DOCHEAD", dict(docType="PCB", uuid="pcb")),
             record("POLY", dict(layerId=11, width=1, path=["R", 0, 2000, 2000, 2000, 0, 0]), "outline")]
    for index in range(2 if shared else 1):
        cid = f"c{index}"
        lines += [record("COMPONENT", dict(layerId=2 if bottom else 1, x=500+index*800, y=500, angle=270), cid),
                  record("ATTR", dict(parentId=cid, key="Footprint", value="fp", layerId=3), f"a{index}")]
    payload = b"\xef\xbb\xbf" + "".join(lines).encode()
    if container == "zip":
        source = tmp_path / "input.epro2"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("project2.json", '{"version":3}')
            archive.writestr("board.epru", payload)
            archive.writestr("opaque", b"unchanged\x00")
        output = tmp_path / "output.epro2"
    else:
        source = tmp_path / "input"
        (source / "pcb").mkdir(parents=True)
        (source / "index.eprj3").write_text('{"format":"folder"}')
        (source / "pcb" / "board.epcb2").write_bytes(payload)
        (source / "opaque").write_bytes(b"unchanged\x00")
        output = tmp_path / "output"
    return source, output


def result(size=(1.0, 1.2), target="pad:0"):
    action = dict(action="increase_pad_size", target=target, after=size, status="applied")
    return {"verification": {"actions": [action]}}


def log_bytes(path):
    if path.is_dir():
        return (path / "pcb" / "board.epcb2").read_bytes()
    with zipfile.ZipFile(path) as archive:
        return archive.read("board.epru")


@pytest.mark.parametrize("container", ["zip", "folder"])
@pytest.mark.parametrize("shape", ["ELLIPSE", "RECT", "OVAL"])
@pytest.mark.parametrize("angle,bottom", [(0, False), (90, False), (37, True)])
def test_native_sizes_roundtrip_and_only_two_tokens_change(tmp_path, container, shape, angle, bottom):
    source, output = project(tmp_path, container, shape, angle, bottom)
    old_log = log_bytes(source)
    board = parse_all(source)[0]
    fix = result()
    assert write_applied_actions(source, output, [(board, fix)]) == output
    after = parse_all(output)[0]
    assert (after.pads[0].width, after.pads[0].height) == pytest.approx((1, 1.2), abs=1e-9)
    assert not new_violations(check(board)["violations"], check(after)["violations"])
    assert not any(v["rule_id"] == "min_pth_annular_ring" for v in check(after)["violations"])
    assert log_bytes(source) == old_log
    old_lines, new_lines = old_log.splitlines(keepends=True), log_bytes(output).splitlines(keepends=True)
    assert [i for i, (a, b) in enumerate(zip(old_lines, new_lines, strict=True)) if a != b] == [1]
    old, new = (json.loads(lines[1].split(b"||")[1].rstrip(b"|\r\n")) for lines in (old_lines, new_lines))
    for field in ("width", "height"):
        del old["defaultPad"][field], new["defaultPad"][field]
    assert old == new
    for field in ("xy", "hole", "hole_xy", "hole_width_mm", "hole_height_mm", "hole_rotation_degrees",
                  "rotation_degrees", "net", "component", "layer"):
        assert getattr(board.pads[0], field) == getattr(after.pads[0], field)
    if container == "zip":
        a, b = raw_entries(source), raw_entries(output)
        assert all(a[n] == b[n] for n in a if n != "board.epru")
    else:
        assert (output / "opaque").read_bytes() == (source / "opaque").read_bytes()


@pytest.mark.parametrize("extra,reason", [
    ({"defaultPad": dict(padType="NGON", width=20, height=30)}, "形状语义"),
    ({"specialPad": [dict(startLayer=1, endLayer=1, pad={})]}, "specialPad"),
    ({"defaultPad": dict(padType="RECT", width=20, height=30, radius=2)}, "圆角"),
    ({"defaultPad": dict(padType="OVAL", width=20, height=30, custom=1)}, "未知几何"),
])
def test_unsupported_pad_is_manual_and_source_untouched(tmp_path, extra, reason):
    source, output = project(tmp_path, "zip", **extra)
    original = source.read_bytes()
    board = parse_all(source)[0]
    fix = result()
    assert write_applied_actions(source, output, [(board, fix)]) is None
    assert reason in fix["writeback"]["manual_actions"][0]["reason"]
    assert not output.exists() and source.read_bytes() == original


@pytest.mark.parametrize("size", [(float("nan"), 1), (1, float("inf")), (True, 1), (1,), (0, 1), (.1, .1)])
def test_invalid_or_shrinking_dimensions_never_partially_patch(tmp_path, size):
    source, output = project(tmp_path, "zip")
    fix = result(size)
    assert write_applied_actions(source, output, [(parse_all(source)[0], fix)]) is None
    assert not output.exists()


@pytest.mark.parametrize("all_instances", [False, True])
def test_shared_footprint_requires_same_plan_for_every_instance(tmp_path, all_instances):
    source, output = project(tmp_path, "zip", shared=True)
    board = parse_all(source)[0]
    fix = result()
    if all_instances:
        fix["verification"]["actions"].extend(result(target="pad:1")["verification"]["actions"])
    written = write_applied_actions(source, output, [(board, fix)])
    if all_instances:
        assert written == output
        assert all(p.width == pytest.approx(1) for p in parse_all(output)[0].pads)
    else:
        assert written is None
        assert "共享封装" in fix["writeback"]["manual_actions"][0]["reason"]


def test_reparse_size_mismatch_cancels_publish_even_when_target_rule_passes(tmp_path, monkeypatch):
    source, output = project(tmp_path, "zip")
    board = parse_all(source)[0]
    original_parse = epro2.parse_all

    def wrong_size(path):
        boards = original_parse(path)
        if path != source:
            boards = deepcopy(boards)
            boards[0].pads[0].width += .01  # Still above the annular-ring threshold.
        return boards

    monkeypatch.setattr(epro2, "parse_all", wrong_size)
    output.write_bytes(b"preserve existing output")
    with pytest.raises(ValueError, match="尺寸与计划不符"):
        write_applied_actions(source, output, [(board, result())], force=True)
    assert output.read_bytes() == b"preserve existing output"
    assert not list(tmp_path.glob(".output.epro2.*"))


def replace_zip_log(source, payload):
    with zipfile.ZipFile(source) as archive:
        entries = [(info, archive.read(info)) for info in archive.infolist()]
    with zipfile.ZipFile(source, "w") as archive:
        for info, data in entries:
            archive.writestr(info, payload if info.filename == "board.epru" else data)


def test_standalone_circle_uses_parser_order_and_leaves_other_pcb_and_library_untouched(tmp_path):
    source, output = project(tmp_path, "zip")
    lines = log_bytes(source).decode("utf-8-sig").splitlines(keepends=True)
    pad = json.loads(lines[1].split("||")[1].rstrip("|\r\n"))
    pad.update(centerX=1400, centerY=1400, defaultPad=dict(padType="ELLIPSE", width=20, height=20))
    lines += [record("PAD", pad, "standalone"),
              record("DOCHEAD", dict(docType="PCB", uuid="second")),
              record("PAD", {**pad, "centerX": 500}, "other-pad")]
    replace_zip_log(source, b"\xef\xbb\xbf" + "".join(lines).encode())
    before = parse_all(source)
    assert before[0].pads[0].component is None
    assert before[0].pads[1].component == "c0"
    fix = result((1, 1))
    write_applied_actions(source, output, [(before[0], fix)])
    after = parse_all(output)
    assert (after[0].pads[0].width, after[0].pads[0].height) == pytest.approx((1, 1))
    assert vars(before[0].pads[1]) == vars(after[0].pads[1])
    assert vars(before[1].pads[0]) == vars(after[1].pads[0])


def test_polygon_is_refused_without_guessing_bounding_box_sizes(tmp_path):
    source, output = project(tmp_path, "zip", defaultPad=dict(
        padType="POLYGON", path=[-20, -20, "L", 20, -20, 20, 20, -20, 20, -20, -20],
    ))
    fix = result()
    assert write_applied_actions(source, output, [(parse_all(source)[0], fix)]) is None
    assert "形状语义" in fix["writeback"]["manual_actions"][0]["reason"]


def test_ambiguous_identical_source_records_are_refused(tmp_path):
    source, output = project(tmp_path, "zip")
    lines = log_bytes(source).decode("utf-8-sig").splitlines(keepends=True)
    lines.insert(2, lines[1].replace('pad-id', 'duplicate-id'))
    replace_zip_log(source, "".join(lines).encode())
    fix = result()
    assert write_applied_actions(source, output, [(parse_all(source)[0], fix)]) is None
    assert "不唯一" in fix["writeback"]["manual_actions"][0]["reason"]


def test_pad_writeback_runs_new_violation_gate(tmp_path, monkeypatch):
    source, output = project(tmp_path, "zip")
    before = parse_all(source)[0]

    def added_clearance(board, *args, **kwargs):
        findings = [] if board.pads[0].width == before.pads[0].width else [dict(
            rule_id="min_clearance", object="pad:0/track:0", severity="error", measured_mm=.01,
        )]
        return {"violations": findings}

    monkeypatch.setattr(epro2, "check", added_clearance)
    with pytest.raises(ValueError, match="写回复检失败"):
        write_applied_actions(source, output, [(before, result())])
    assert not output.exists()
