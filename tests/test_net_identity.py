"""NET evidence is local to a PCB and normalization is opt-in and read-only."""

import json
import subprocess
import sys
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.models import Board, CopperPolygon, Pad, Track, Via
from dfm_agent.net_identity import NetIdentity, canonicalization, net_policy
from dfm_agent.parser import parse_all
from dfm_agent.parser.epru import decode_text
from dfm_agent.report_html import _violations_html
from dfm_agent.rules.engine import check
from tests.fixtures.parser_projects import line, make_project


def board(names=("UART_GPS_RXD",), status="known"):
    return Board(
        tracks=[Track(.2, 1, "UART_GPS_RXD", [(0, 0), (3, 0)])],
        pads=[Pad("UART_GPS_RxD", 1, (1, 0), "RECT", .8, .8)],
        net_table_names=list(names), net_table_status=status,
    )


def test_default_annotations_do_not_change_counts_or_model():
    b = board()
    original = deepcopy(b)
    unknown = deepcopy(b)
    unknown.net_table_status = "unknown"
    result = check(b)
    assert len(result["violations"]) == len(check(unknown)["violations"])
    violation = next(v for v in result["violations"] if v["rule_id"] == "pad_track_clearance")
    assert violation["net_identity"] == "suspected_same_net"
    evidence = violation["net_identity_evidence"]
    assert evidence["original_names"] == ["UART_GPS_RxD", "UART_GPS_RXD"]
    assert evidence["canonical_name"] == "UART_GPS_RXD"
    assert evidence["evidence"]["source"] == "PCB.NET"
    assert result["net_name_conflicts"][0]["status"] == "suspected_same_net"
    normalized = check(b, net_canonicalize=True)
    assert not normalized["violations"]
    assert b == original
    assert "疑似同网" in _violations_html(result)
    assert "UART_GPS_RxD" in _violations_html(result)


@pytest.mark.parametrize("names,status", [([], "unknown"), (["OTHER"], "known"),
                                          (["UART_GPS_RXD", "UART_GPS_RxD"], "known"),
                                          (["UART_GPS_RXD"], "unknown")])
def test_missing_or_ambiguous_never_infers(names, status):
    b = board(names, status)
    before = check(b)
    after = check(b, net_canonicalize=True)
    assert before["violations"] == after["violations"]
    assert all("net_identity" not in v for v in before["violations"])
    assert all(c["canonical_name"] is None for c in before["net_name_conflicts"])


def test_duplicate_identical_declaration_is_not_casefold_conflict():
    assert not check(board(["UART_GPS_RXD"] * 2), net_canonicalize=True)["violations"]


def test_unicode_casefold_and_physical_pairs_not_annotated():
    b = board(["STRASSE"])
    b.pads[0].net = "Straße"
    b.tracks[0].net = "STRASSE"
    assert not check(b, net_canonicalize=True)["violations"]
    identity = NetIdentity(b)
    item = {"rule_id": "pth_hole_spacing", "object": "pad:0/track:0"}
    identity.annotate(item)
    assert "net_identity" not in item


def test_only_matching_fold_is_normalized_and_all_copper_records_preserve_original():
    b = board(["UART_GPS_RXD", "AMB", "amb"])
    b.vias = [Via(.3, .6, "uart_gps_rxd", (2, 0))]
    b.copper_polygons = [CopperPolygon("uart_gps_rxd", 1, [], "fill", "source-key")]
    b.pours = [{"net": "uart_gps_rxd", "layer": 1}, {"net": "amb"}]
    b.arcs = [{"net": "uart_gps_rxd"}]
    original = deepcopy(b)
    identity = NetIdentity(b)
    clone = identity.checking_board(b)
    assert clone.vias[0].net == clone.copper_polygons[0].net == "UART_GPS_RXD"
    assert clone.pours[0]["net"] == clone.arcs[0]["net"] == "UART_GPS_RXD"
    assert clone.pours[1]["net"] == "amb"
    assert b == original
    assert "fill:source-key" in identity.names


def test_board_json_roundtrip_and_old_json_unknown():
    b = board()
    assert Board.from_json(b.to_json()) == b
    data = b.to_dict()
    del data["net_table_names"], data["net_table_status"]
    assert Board.from_dict(data).net_table_status == "unknown"


def test_context_policy_nests_and_explicit_engine_option_wins():
    assert not canonicalization.get()
    with net_policy(True):
        assert not check(board())["violations"]
        assert check(board(), net_canonicalize=False)["violations"]
        with net_policy(False):
            assert check(board())["violations"]
        assert not check(board())["violations"]
    assert not canonicalization.get()


def test_legacy_sqlite_declarations_are_per_pcb(tmp_path):
    path = make_project(tmp_path / "x.eprj2", [
        ("a", [["NET", "N"], ["NET", ""], line("n")]),
        ("b", [["NET", "n"], line("N")]),
        ("c", [line("N")]),
    ])
    a, b, c = parse_all(path)
    assert a.net_table_names == ["N", ""]
    assert b.net_table_names == ["n"]
    assert c.net_table_status == "unknown"
    assert NetIdentity(a).canonical("n") == "N"
    assert NetIdentity(b).canonical("N") == "n"


def v3_text(raw_id='["NET","N"]'):
    records = [({"type": "DOCHEAD"}, {"docType": "PCB", "uuid": "a"}),
               ({"type": "NET", "id": raw_id}, {"netName": "IGNORE_PAYLOAD"}),
               ({"type": "LINE", "id": "l"}, {"netName": "n", "layerId": 1,
                "startX": 0, "startY": 0, "endX": 100, "endY": 0, "width": 10})]
    return "\n".join(json.dumps(h) + "||" + json.dumps(v) + "|" for h, v in records)


@pytest.mark.parametrize("container_format", ["epru", "epcb2", "folder", "v3zip", "legacyzip"])
def test_supported_container_net_tables(tmp_path, container_format):
    text = v3_text()
    if container_format == "folder":
        path = tmp_path / "folder"
        (path / "pcb").mkdir(parents=True)
        (path / "pcb" / "a.epcb2").write_text(text)
    elif container_format in ("v3zip", "legacyzip"):
        path = tmp_path / "x.epro2"
        with zipfile.ZipFile(path, "w") as z:
            if container_format == "v3zip":
                z.writestr("project2.json", "{}")
                z.writestr("x.epru", text)
            else:
                z.writestr("project.json", json.dumps({"pcbs": {"a": "PCB"}}))
                z.writestr("PCB/a.epcb", '\n'.join(json.dumps(r) for r in
                           [["DOCTYPE", "PCB", "1.8"], ["NET", "N"], line("n")]))
    else:
        path = tmp_path / f"x.{container_format}"
        path.write_text(text)
    b = parse_all(path)[0]
    assert b.net_table_status == "known"
    assert b.net_table_names == ["N"]


@pytest.mark.parametrize("key", ["broken", '["NET"]', '["OTHER","N"]', '["NET",123]'])
def test_unreadable_v3_net_key_fails_closed(key):
    b = decode_text(v3_text(key))[0]
    assert b.net_table_status == "unknown"
    assert not b.net_table_names


def invoke(*args):
    result = subprocess.run([sys.executable, "-B", "-m", "dfm_agent", *map(str, args)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("command", ["check", "fix", "guide", "diff"])
def test_cli_option_reaches_checks(tmp_path, command):
    path = tmp_path / "board.json"
    board().to_json(path)
    args = [command, path, *([path] if command == "diff" else []), "--format", "json"]
    before = json.loads(invoke(*args))
    after = json.loads(invoke(*args, "--net-canonicalize"))
    if command == "check":
        assert len(before["violations"]) == 1
        assert not after["violations"]
        assert after["net_name_conflicts"]
        assert "疑似同网违规 1 条" in invoke("check", path, "--format", "text")
    elif command == "fix":
        assert before["verification"]["violations_before"] == 1
        assert after["verification"]["violations_before"] == 0
        assert after["verification"]["network_unchanged"]
    elif command == "guide":
        assert before["total"] == 1 and after["total"] == 0
    else:
        assert before["counts"]["persisting"] == 1
        assert after["counts"]["persisting"] == 0
    assert Board.from_json(path) == board()


def test_multi_pcb_aggregate_conflicts_and_no_cross_pcb_match(tmp_path):
    path = make_project(tmp_path / "multi.eprj2", [
        ("a", [["NET", "N"], line("n")]), ("b", [line("n")]),
    ])
    result = json.loads(invoke("check", path))
    assert result["net_name_conflicts"][0]["pcb"] == "a"
    a, b = [p["check"] for p in result["pcbs"]]
    assert a["net_name_conflicts"][0]["canonical_name"] == "N"
    assert b["net_name_conflicts"] == []
    assert b["net_table_status"] == "unknown"
