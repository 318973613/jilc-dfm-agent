"""Synthetic V3 log and raw ZIP preservation regressions."""

import json
import subprocess
import sys
import zipfile

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions


def record(kind, value, ident=None):
    head = {"type": kind, "ticket": 17}
    if ident is not None:
        head["id"] = json.dumps([kind, ident], separators=(",", ":"))
    return json.dumps(head) + "||" + json.dumps(value, ensure_ascii=False) + "|\r\n"


def make_project(path, compression=zipfile.ZIP_DEFLATED):
    lines = [
        record("DOCHEAD", dict(docType="FOOTPRINT", uuid="fp")),
        record("LINE", dict(layerId=1, width=1), "library-line"),
        record("DOCHEAD", dict(docType="PCB", uuid="pcb-one")),
        record("LINE", dict(layerId=11, startX=0, startY=1000, endX=1000, endY=1000, width=1), "outline"),
        record(
            "LINE",
            dict(
                netName="N",
                layerId=1,
                startX=0,
                startY=0,
                endX=500,
                endY=0,
                width=1,
                opaque={"width": 123, "text": "中文|width"},
            ),
            "track",
        ),
        record("VIA", dict(netName="V", centerX=2000, centerY=0, holeDiameter=10, viaDiameter=11), "via"),
        record("META", dict(title="V3 测试", opaque=[1, 2])),
        "\r\n",
        record("DOCHEAD", dict(docType="PCB", uuid="pcb-two")),
        record("LINE", dict(netName="N", layerId=1, startX=0, startY=0, endX=500, endY=0, width=1), "other-track"),
    ]
    payload = b"\xef\xbb\xbf" + "".join(lines).encode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.comment = b"archive comment retained"
        for name, data, method in [
            ("IMAGE/", b"", zipfile.ZIP_STORED),
            ("project2.json", b'{"version":3}', zipfile.ZIP_DEFLATED),
            ("board.epru", payload, compression),
            ("IMAGE/opaque.bin", bytes(range(256)), zipfile.ZIP_DEFLATED),
        ]:
            info = zipfile.ZipInfo(name, (2025, 6, 1, 12, 34, 56))
            info.compress_type = method
            info.comment = b"member comment"
            info.extra = b"\xfe\xca\x02\x00hi"
            info.external_attr = 0o100640 << 16
            archive.writestr(info, data)
    return path


def raw_entries(path):
    raw = path.read_bytes()
    with zipfile.ZipFile(path) as archive:
        infos = sorted(archive.infolist(), key=lambda i: i.header_offset)
        return {
            info.filename: raw[
                info.header_offset : (infos[index + 1].header_offset if index + 1 < len(infos) else archive.start_dir)
            ]
            for index, info in enumerate(infos)
        }


def cli(source, output, *extra):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent", "fix", str(source), "--apply", "-o", str(output), *extra],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_v3_apply_changes_only_target_tokens_and_preserves_zip(tmp_path, compression):
    source = make_project(tmp_path / "input.epro2", compression)
    output = tmp_path / "output.epro2"
    original = source.read_bytes()
    result = cli(source, output, "--pcb", "1")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert "待桌面验证" in payload["writeback"]["note"]
    assert {a["action"] for a in payload["verification"]["actions"] if a["status"] == "applied"} == {
        "widen_track",
        "increase_via_diameter",
        "increase_via_hole",
    }
    assert source.read_bytes() == original
    before_raw, after_raw = raw_entries(source), raw_entries(output)
    with zipfile.ZipFile(source) as before, zipfile.ZipFile(output) as after:
        assert before.namelist() == after.namelist()
        assert before.comment == after.comment
        for a, b in zip(before.infolist(), after.infolist(), strict=False):
            assert (a.compress_type, a.date_time, a.comment, a.extra, a.external_attr) == (
                b.compress_type,
                b.date_time,
                b.comment,
                b.extra,
                b.external_attr,
            )
            if a.filename != "board.epru":
                assert before.read(a) == after.read(b)
                assert before_raw[a.filename] == after_raw[a.filename]
        old = before.read("board.epru").splitlines(keepends=True)
        new = after.read("board.epru").splitlines(keepends=True)
        assert len(old) == len(new)
        assert [i for i, (a, b) in enumerate(zip(old, new, strict=False)) if a != b] == [4, 5]
        assert new[4] == old[4].replace(b'"width": 1,', b'"width": 5,', 1)
        old_via = json.loads(old[5].split(b"||")[1].rstrip(b"|\r\n"))
        new_via = json.loads(new[5].split(b"||")[1].rstrip(b"|\r\n"))
        assert new_via.pop("viaDiameter") > old_via.pop("viaDiameter")
        assert new_via.pop("holeDiameter") > old_via.pop("holeDiameter")
        assert old_via == new_via
    boards = parse_all(output)
    remaining = {(v["rule_id"], v["object"]) for v in check(boards[0])["violations"]}
    assert ("min_track_width", "track:0") not in remaining
    assert ("min_via_annular_ring", "via:0") not in remaining
    assert ("min_track_width", "track:0") in {(v["rule_id"], v["object"]) for v in check(boards[1])["violations"]}


def test_v3_all_boards_and_destination_guards(tmp_path):
    source = make_project(tmp_path / "input.epro2")
    original = source.read_bytes()
    blocked = cli(source, source, "--force")
    assert blocked.returncode == 2 and "不能与输入工程相同" in blocked.stderr
    alias = tmp_path / "alias.epro2"
    alias.symlink_to(source)
    assert cli(source, alias, "--force").returncode == 2
    output = tmp_path / "copy.epro2"
    output.write_bytes(b"keep")
    assert cli(source, output).returncode == 2
    assert output.read_bytes() == b"keep"
    result = cli(source, output, "--force")
    assert result.returncode == 0, result.stderr
    assert all(
        not any(v["rule_id"] in ("min_track_width", "min_via_annular_ring") for v in check(board)["violations"])
        for board in parse_all(output)
    )
    assert source.read_bytes() == original


def test_v3_recheck_failure_never_publishes(tmp_path, monkeypatch):
    from dfm_agent.fix import apply_plan, plan
    from dfm_agent.writer import epro2

    source = make_project(tmp_path / "input.epro2")
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board))
    output = tmp_path / "existing.epro2"
    output.write_bytes(b"keep")
    monkeypatch.setattr(
        epro2, "check", lambda *args, **kwargs: {"violations": [{"rule_id": "min_track_width", "object": "track:0"}]}
    )
    with pytest.raises(ValueError, match="未消除目标违规"):
        write_applied_actions(source, output, [(board, {"verification": verification})], force=True)
    assert output.read_bytes() == b"keep"
    assert not list(tmp_path.glob(".existing.epro2.*"))
