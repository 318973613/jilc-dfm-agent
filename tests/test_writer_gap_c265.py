"""Regression coverage for source-scoped pad size writeback."""

import json
import zipfile

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.writer import write_applied_actions
from tests.test_writer_epro2 import raw_entries, record
from tests.test_writer_v3_pad_size import log_bytes, project, replace_zip_log, result


@pytest.mark.parametrize("bottom", [False, True])
def test_v3_identical_pads_in_different_footprints_are_scoped(tmp_path, bottom):
    source, output = project(tmp_path, "zip", bottom=bottom)
    lines = log_bytes(source).decode("utf-8-sig").splitlines(keepends=True)
    duplicate = [record("DOCHEAD", dict(docType="FOOTPRINT", uuid="unreferenced")), lines[1]]
    duplicate.append('{"type":"PAD_NET","id":"key-only"}||||\n')
    lines[2:2] = duplicate
    replace_zip_log(source, "".join(lines).encode())
    old = log_bytes(source).splitlines(keepends=True)
    board = parse_all(source)[0]
    fix = result()
    assert write_applied_actions(source, output, [(board, fix)]) == output
    after = parse_all(output)[0]
    assert (after.pads[0].width, after.pads[0].height) == pytest.approx((1, 1.2))
    new = log_bytes(output).splitlines(keepends=True)
    assert [i for i, (a, b) in enumerate(zip(old, new, strict=True)) if a != b] == [1]
    assert not fix["writeback"]["manual_actions"]


def legacy_project(tmp_path, *, shared=False, shape="OVAL", bottom=False, standalone=False):
    source, output = tmp_path / "source.epro", tmp_path / "out.epro"
    pad = ["PAD", "p", 0, "N", 12, "1", 0, 0, 0,
           ["SLOT", 18, 10], [shape, 20, 30], [], 2, 3, 90, 1, 0, None, None]
    rows = [["DOCTYPE", "PCB", "1.8"], ["HEAD", {}],
            ["POLY", "outline", 0, "", 11, 1, ["R", 0, 2000, 3000, 2000, 0, 0]]]
    if standalone:
        pad[6:8] = [500, 500]
        rows.append(pad)
    else:
        for i in range(2 if shared else 1):
            cid = f"c{i}"
            rows += [["COMPONENT", cid, 0, 2 if bottom else 1, 500+i*1000, 500, 90],
                     ["ATTR", f"a{i}", 0, cid, 3, None, None, "Footprint", "fp", 0, 0, "default", 45, 6]]
    def encoded(rs):
        return ("\r\n".join(json.dumps(r) for r in rs) + "\r\n").encode()
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"pcb": "Board"}}))
        archive.writestr("PCB/pcb.epcb", encoded(rows))
        archive.writestr("FOOTPRINT/fp.efoo", encoded([["DOCTYPE", "FOOTPRINT", "1.8"], [], pad]))
        archive.writestr("opaque", b"unchanged\x00")
    return source, output


@pytest.mark.parametrize("bottom,standalone", [(False, False), (True, False), (False, True)])
def test_legacy_pad_native_axes_hole_and_raw_members_preserved(tmp_path, bottom, standalone):
    source, output = legacy_project(tmp_path, bottom=bottom, standalone=standalone)
    original = source.read_bytes()
    before = parse_all(source)[0]
    fix = result()
    assert write_applied_actions(source, output, [(before, fix)]) == output
    after = parse_all(output)[0]
    assert (after.pads[0].width, after.pads[0].height) == pytest.approx((1, 1.2))
    for attr in ("hole", "hole_shape", "hole_width_mm", "hole_height_mm", "hole_xy",
                 "hole_rotation_degrees", "xy", "net", "layer", "component"):
        assert getattr(before.pads[0], attr) == getattr(after.pads[0], attr)
    changed_member = "PCB/pcb.epcb" if standalone else "FOOTPRINT/fp.efoo"
    a, b = raw_entries(source), raw_entries(output)
    assert all(a[n] == b[n] for n in a if n != changed_member)
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(output) as b:
        old, new = a.read(changed_member).splitlines(), b.read(changed_member).splitlines()
    differences = [(json.loads(a), json.loads(b)) for a, b in zip(old, new, strict=True) if a != b]
    assert len(differences) == 1
    a, b = differences[0]
    a[10][1:] = b[10][1:]
    assert a == b
    assert source.read_bytes() == original


@pytest.mark.parametrize("all_instances", [False, True])
def test_legacy_shared_pad_requires_every_instance(tmp_path, all_instances):
    source, output = legacy_project(tmp_path, shared=True)
    fix = result()
    if all_instances:
        fix["verification"]["actions"] += result(target="pad:1")["verification"]["actions"]
    written = write_applied_actions(source, output, [(parse_all(source)[0], fix)])
    if all_instances:
        assert written == output
        assert all(p.width == pytest.approx(1) for p in parse_all(output)[0].pads)
    else:
        assert written is None and not output.exists()
        assert "共享封装" in fix["writeback"]["manual_actions"][0]["reason"]
        assert fix["verification"]["actions"][0]["status"] == "manual_review"


@pytest.mark.parametrize("size", [(float("nan"), 1), (True, 1), (.1, .1)])
def test_legacy_invalid_sizes_fail_closed(tmp_path, size):
    source, output = legacy_project(tmp_path)
    fix = result(size)
    assert write_applied_actions(source, output, [(parse_all(source)[0], fix)]) is None
    assert not output.exists()
