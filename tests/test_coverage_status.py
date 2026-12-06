"""End-to-end coverage remains visible even with no findings or tier filtering."""

import json
import subprocess
import sys
import zipfile

import pytest

from dfm_agent.mcp_server import Server
from dfm_agent.models import Board
from dfm_agent.parser import parse_all
from dfm_agent.report_coverage import aggregate_coverage, check_with_coverage
from dfm_agent.report_html import create_multi_report


def project(tmp_path):
    path = tmp_path / "coverage.epro2"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"a": "Incomplete", "b": "Complete"}}))
        for uid in ("a", "b"):
            rows = [["DOCTYPE", "PCB", "1.8"], ["HEAD", "metadata"]]
            if uid == "a":
                rows += [["V3_UNSUPPORTED_IMAGE", str(i)] for i in range(71)]
            archive.writestr(f"PCB/{uid}.epcb", "\n".join(json.dumps(row) for row in rows))
    return path


def invoke(path, *args):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent", "check", str(path), *args],
        capture_output=True, text=True, timeout=30,
    )


@pytest.mark.parametrize("fmt", ["json", "text", "sarif"])
def test_strict_and_default_exit_with_empty_findings(tmp_path, fmt):
    path = project(tmp_path)
    default = invoke(path, "--format", fmt)
    strict = invoke(path, "--format", fmt, "--strict-coverage", "--tier", "limit")
    assert default.returncode == 0, default.stderr
    assert strict.returncode == 1, strict.stderr
    if fmt == "text":
        assert "覆盖不完整" in strict.stdout
        return
    result = json.loads(strict.stdout)
    coverage = result["coverage"] if fmt == "json" else result["properties"]["coverage"]
    assert coverage["complete"] is False
    assert coverage["unsupported"] == {"V3_UNSUPPORTED_IMAGE": 71}
    assert "silk_pad_overlap" in coverage["affected_rules"]
    assert "acute_trace_angle" not in coverage["affected_rules"]
    if fmt == "json":
        assert result["pcbs"][0]["check"]["violations"] == []
        assert result["pcbs"][0]["check"]["coverage"] == coverage
        assert result["pcbs"][1]["check"]["coverage"]["complete"] is True
    else:
        run = result["runs"][0]
        assert run["results"] == []
        notification = run["invocations"][0]["toolExecutionNotifications"][0]
        assert notification["level"] == "warning"
        assert notification["properties"]["coverage"] == coverage
        assert result["runs"][1]["invocations"][0]["toolExecutionNotifications"] == []
    selected = invoke(path, "--pcb", "2", "--strict-coverage")
    assert selected.returncode == 0
    assert json.loads(selected.stdout)["coverage"]["complete"] is True


def test_complete_metadata_and_legacy_image():
    board = Board()
    board.parser_info = {"ignored_metadata": {"HEAD": 3}, "unknown_primitives": {"X": 0}}
    assert check_with_coverage(board)["coverage"] == {
        "complete": True, "unsupported": {}, "affected_rules": [],
    }
    board.silkscreen_images = 2
    coverage = check_with_coverage(board, heuristics=True)["coverage"]
    assert coverage["complete"] is False
    assert coverage["unsupported"] == {"IMAGE": 2}
    assert "acute_trace_angle" in coverage["affected_rules"]


def test_aggregate_counts_and_custom_rules(tmp_path):
    board = Board()
    board.parser_info = {"unknown_primitives": {"X": 2}}
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"rules": []}))
    assert check_with_coverage(board, rules)["coverage"]["affected_rules"] == []
    status = check_with_coverage(board)["coverage"]
    assert aggregate_coverage([status, status])["unsupported"] == {"X": 4}


def test_mcp_and_html_preserve_multi_board_coverage(tmp_path):
    path = project(tmp_path)
    server = Server(tmp_path, tmp_path / "output")
    response = server.call("dfm_check", {"project": path.name, "tier": "limit"})
    data = response["structuredContent"]
    assert json.loads(response["content"][0]["text"]) == data
    assert data["coverage"]["complete"] is False
    assert data["pcbs"][0]["check"]["coverage"] == data["coverage"]
    assert data["pcbs"][1]["check"]["coverage"]["complete"] is True
    boards = parse_all(path)
    html = create_multi_report(boards, path, tmp_path / "report.html").read_text()
    assert html.count("覆盖不完整") == 2  # Summary and affected PCB.
    assert "V3_UNSUPPORTED_IMAGE" in html
    assert "silk_pad_overlap" in html


def test_single_board_mcp_and_image_json_round_trip(tmp_path):
    path = tmp_path / "images.json"
    Board(silkscreen_images=3).to_json(path)
    server = Server(tmp_path, tmp_path / "output")
    checked = server.call("dfm_check", {"project": path.name})["structuredContent"]
    assert checked["coverage"]["complete"] is False
    assert checked["coverage"]["unsupported"] == {"IMAGE": 3}
    assert "pcbs" not in checked
    default = invoke(path)
    strict = invoke(path, "--strict-coverage")
    assert default.returncode == 0
    assert strict.returncode == 1
    assert json.loads(strict.stdout)["coverage"] == checked["coverage"]
