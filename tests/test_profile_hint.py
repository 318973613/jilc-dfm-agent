"""Process advice must preserve defaults and expose reverse effects."""

import copy
import json
import subprocess
import sys
import zipfile

import pytest

from dfm_agent.models import Board, Track, Via
from dfm_agent.profile_hint import attach, evidence, html, text
from dfm_agent.rules.engine import check


def test_readonly_comparison_real_checks_and_reverse_effects():
    board = Board(tracks=[Track(.1, 1, "N", [(0, 0), (1, 0)])],
                  vias=[Via(.25, .5, "N", (10, 10))])
    board.pcb_name = "柔性板"
    before = copy.deepcopy(board.__dict__)
    baseline = check(board)
    result = attach(board, copy.deepcopy(baseline), full=True)
    assert board.__dict__ == before
    assert result["violations"] == baseline["violations"]
    hint = result["profile_hint"]
    assert hint["evidence"][0]["strength"] == "weak"
    for comparison in hint["comparisons"]:
        actual = check(board, process="fpc", copper=comparison["copper"])
        assert comparison["total"] == len(actual["violations"])
        assert comparison["retained"] + comparison["added"] == comparison["total"]
        assert comparison["retained"] + comparison["removed"] == len(baseline["violations"])
        assert comparison["added_by_rule"]["min_via_annular_ring"] == 1
        assert [r["after"] for r in comparison["rows"] if r["after"]] == actual["violations"]
    assert "min_via_annular_ring" in text(hint)


@pytest.mark.parametrize("profile,process,name", [("auto", "standard", "control"),
                                                ("4layer", "standard", "FPC"),
                                                ("auto", "fpc", "FPC")])
def test_automatic_gate(profile, process, name):
    board = Board(layers=["Top Stiffener Layer", "Bottom Stiffener Layer"])
    board.pcb_name = name
    result = attach(board, check(board, process=process, profile=profile), profile=profile)
    assert "profile_hint" not in result
    assert "profile_hint" in attach(board, result, profile=profile, compare="fpc")


def test_retained_evidence_excludes_ancestors_and_generic_presets():
    board = Board(layers=["Top Stiffener Layer"])
    assert not evidence(board, "/FPC/control.json")
    board.layers += ["补强-F", "柔性介质"]
    board.parser_info = {"unknown_primitives": {"FPC_FILL": 1}, "ignored_metadata": {"LAYER_PHYS": 2}}
    found = evidence(board)
    assert [e["strength"] for e in found] == ["weak", "weak", "structural"]
    assert not any("LAYER_PHYS" in e["source"] for e in found)


def invoke(*args):
    proc = subprocess.run([sys.executable, "-B", "-m", "dfm_agent", *map(str, args)],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


@pytest.mark.parametrize("command,fmt", [("check", "json"), ("check", "text"),
                                         ("guide", "json"), ("guide", "md"), ("guide", "html")])
def test_cli_output_and_explicit_comparison(tmp_path, command, fmt):
    source = tmp_path / "control.json"
    Board(vias=[Via(.25, .5, "N", (10, 10))]).to_json(source)
    assert "profile_hint" not in invoke(command, source, "--format", fmt)
    result = invoke(command, source, "--format", fmt, "--profile-compare", "fpc")
    assert "profile_hint" in result and "min_via_annular_ring" in result
    if fmt == "json":
        data = json.loads(result)
        hint = (data if command == "check" else data["pcbs"][0])["profile_hint"]
        assert all("rows" in c for c in hint["comparisons"])


def test_report_multiboard_and_escaping(tmp_path):
    source = tmp_path / "project.epro2"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"a": "FPC <script>", "b": "control"}}))
        for uid in ("a", "b"):
            archive.writestr(f"PCB/{uid}.epcb", '["DOCTYPE", "PCB", "1.8"]')
    output = tmp_path / "report.html"
    invoke("report", source, "-o", output, "--max-auto-fix", "0")
    content = output.read_text()
    assert content.count('class="profile-hint"') == 1
    assert "FPC &lt;script&gt;" in content
    result = json.loads(invoke("check", source))
    assert "profile_hint" in result["pcbs"][0]["check"]
    assert "profile_hint" not in result["pcbs"][1]["check"]
    hint = result["pcbs"][0]["check"]["profile_hint"]
    assert "<script>" not in html(hint)


def test_tier_filter_does_not_filter_comparison(tmp_path):
    source = tmp_path / "FPC.json"
    Board(vias=[Via(.25, .5, "N", (10, 10))]).to_json(source)
    all_result = json.loads(invoke("check", source))
    filtered = json.loads(invoke("check", source, "--tier", "limit"))
    assert filtered["profile_hint"] == all_result["profile_hint"]
    assert len(filtered["violations"]) < len(all_result["violations"])
