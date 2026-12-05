"""FPC advice reports evidence without silently selecting another process."""

import json
import subprocess
import sys
import zipfile

import pytest

from dfm_agent.models import Board, Track, Via
from dfm_agent.rules.engine import check
from dfm_agent.rules.profile_hint import fpc_hint

NOTICE = "疑似软板，建议 --process fpc 复查"


@pytest.mark.parametrize(
    "name,keyword",
    [
        ("Strap_FPC_A5B1", "fpc"),
        ("fpc-f04", "fpc"),
        ("八通道软板", "软板"),
        ("Flex board", "flex"),
    ],
)
def test_name_evidence_and_default_findings_unchanged(name, keyword):
    board = Board(
        tracks=[Track(0.11, 1, "N", [(0, 0), (1, 0)])],
        vias=[Via(0.12, 0.4, "N", (10, 10))],
    )
    baseline = check(board)
    board.pcb_name = name
    result = check(board)
    assert result["process"] == "standard"
    assert result["profile"] == baseline["profile"]
    assert result["violations"] == baseline["violations"]
    assert result["process_notice"] == NOTICE
    assert result["process_evidence"] == [{"source": "pcb_name", "value": name, "keyword": keyword}]
    explicit = check(board, profile="4layer")
    assert explicit["profile_source"] == "user"
    assert explicit["process_notice"] == NOTICE
    fpc = check(board, process="fpc")
    assert "process_notice" not in fpc
    assert fpc["violations"] != baseline["violations"]


@pytest.mark.parametrize("name", [None, "control", "reflex", "FPCONNECTOR"])
def test_no_name_evidence_no_hint(name):
    board = Board(layers=["FPC connector layer"])
    board.pcb_name = name
    assert fpc_hint(board) == {}
    assert "process_notice" not in check(board)


def test_only_project_basename_is_used(tmp_path):
    board = Board()
    assert fpc_hint(board, project_path=tmp_path / "FPC" / "control.json") == {}
    hint = fpc_hint(board, project_path=tmp_path / "八通道软板.json")
    assert hint["process_evidence"] == [{"source": "project_name", "value": "八通道软板.json", "keyword": "软板"}]


def invoke(command, path, *args):
    result = subprocess.run(
        [sys.executable, "-m", "dfm_agent", command, str(path), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("command", ["check", "fix"])
def test_cli_project_name_json_and_text(tmp_path, command):
    source = tmp_path / "Strap_FPC.json"
    Board().to_json(source)
    result = json.loads(invoke(command, source))
    assert result["process_notice"] == NOTICE
    assert result["process_evidence"][0]["source"] == "project_name"
    text = invoke(command, source, "--format", "text")
    assert NOTICE in text and "Strap_FPC.json" in text and "依据" in text
    fpc = json.loads(invoke(command, source, "--process", "fpc"))
    assert "process_notice" not in fpc
    assert NOTICE not in invoke(command, source, "--process", "fpc", "--format", "text")


@pytest.mark.parametrize("command", ["check", "fix"])
def test_multi_board_advice_is_per_board(tmp_path, command):
    source = tmp_path / "project.epro2"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"a": "Strap FPC", "b": "control"}}))
        for uid in ("a", "b"):
            archive.writestr(f"PCB/{uid}.epcb", '["DOCTYPE", "PCB", "1.8"]')
    result = json.loads(invoke(command, source))
    first, second = [entry["check"] for entry in result["pcbs"]]
    assert first["process_notice"] == NOTICE
    assert "process_notice" not in second
    text = invoke(command, source, "--format", "text")
    assert text.count(NOTICE) == 1
