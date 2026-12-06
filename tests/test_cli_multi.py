"""Real CLI regressions using a synthetic two-PCB project archive."""

import json
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    source = tmp_path / "两块板.epro2"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"a": "电源", "b": "控制"}}))
        for uid, net, width in [("a", "POWER", 3), ("b", "CONTROL", 10)]:
            # Identical coordinates on different boards must never create clearance findings.
            rows = [["DOCTYPE", "PCB", "1.8"], ["LINE", "track", 0, net, 1, 0, 0, 100, 0, width, 0]]
            archive.writestr(f"PCB/{uid}.epcb", "\n".join(json.dumps(r) for r in rows))
    return source


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-m", "dfm_agent", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )


def output(*args):
    result = invoke(*args)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("command", ["stats", "check", "fix"])
def test_multi_pcb_groups_independent_results(project, command):
    original = project.read_bytes()
    grouped = json.loads(output(command, project))
    assert set(grouped) == ({"pcbs", "coverage"} if command == "check" else {"pcbs"})
    assert [p["name"] for p in grouped["pcbs"]] == ["电源", "控制"]
    a, b = [p["check"] for p in grouped["pcbs"]]
    if command == "stats":
        assert a["counts"]["tracks"] == b["counts"]["tracks"] == 1
        assert a["min_track_width_mm"] == 0.0762
        assert b["min_track_width_mm"] == 0.254
    elif command == "check":
        assert [v["rule_id"] for v in a["violations"]] == ["min_track_width"]
        assert not b["violations"]
    else:
        assert a["verification"]["violations_before"] == 1
        assert a["verification"]["violations_after"] == 0
        assert b["verification"]["violations_before"] == 0
        assert a["verification"]["network_unchanged"] and b["verification"]["network_unchanged"]
    assert project.read_bytes() == original


@pytest.mark.parametrize("command", ["stats", "check", "fix"])
@pytest.mark.parametrize("selector", ["控制", "2"])
def test_multi_pcb_selection_preserves_single_board_schema(project, command, selector):
    selected = json.loads(output(command, project, "--pcb", selector))
    assert "pcbs" not in selected
    grouped = json.loads(output(command, project))
    assert selected == grouped["pcbs"][1]["check"]


@pytest.mark.parametrize("command", ["check", "fix"])
def test_multi_pcb_text_sections(project, command):
    text = output(command, project, "--format", "text")
    assert text.count("PCB：") == 2
    assert "PCB：电源" in text and "PCB：控制" in text


@pytest.mark.parametrize("selector", ["不存在", "0", "3"])
def test_multi_pcb_invalid_selection_is_actionable(project, selector):
    result = invoke("check", project, "--pcb", selector)
    assert result.returncode == 2
    assert "错误：" in result.stderr and "Traceback" not in result.stderr


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.refs, self.labels, self.sections = [], [], [], 0
        self.svg_count = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if attrs.get("href", "").startswith("#"):
            self.refs.append(attrs["href"][1:])
        self.labels.extend(attrs.get("aria-labelledby", "").split())
        self.sections += attrs.get("class") == "pcb-report"
        self.svg_count += tag == "svg"


def test_multi_report_keeps_overviews_and_local_links(project, tmp_path):
    destination = tmp_path / "report.html"
    output("report", project, "-o", destination)
    text = destination.read_text(encoding="utf-8")
    doc = Document()
    doc.feed(text)
    assert doc.sections == doc.svg_count == 2
    assert "PCB：电源" in text and "PCB：控制" in text
    assert text.count("板框尺寸") == 2
    assert len(doc.ids) == len(set(doc.ids))
    assert doc.refs and set(doc.refs + doc.labels) <= set(doc.ids)
    assert "pcb-1-violation-1" in doc.refs
    output("report", project, "--pcb", "控制", "-o", destination)
    selected = Document()
    selected.feed(destination.read_text(encoding="utf-8"))
    assert selected.svg_count == 1 and selected.sections == 0


def test_multi_render_creates_separate_previews(project, tmp_path):
    report = tmp_path / "check.json"
    report.write_text(output("check", project), encoding="utf-8")
    output("render", project, "--check", report, "-o", tmp_path / "board.svg")
    a = (tmp_path / "board-电源.svg").read_text(encoding="utf-8")
    b = (tmp_path / "board-控制.svg").read_text(encoding="utf-8")
    assert 'class="violation"' in a and 'class="violation"' not in b


def test_fix_and_check_share_selected_process_and_profile(project):
    checked = json.loads(
        output("check", project, "--pcb", "1", "--process", "fpc", "--profile", "4layer", "--edge", "vcut")
    )
    assert checked["process"] == "fpc" and checked["profile"] == "4layer"
    assert checked["edge"] == "vcut"
    threshold = checked["violations"][0]["threshold_mm"]
    fixed = json.loads(
        output("fix", project, "--pcb", "1", "--dry-run", "--process", "fpc", "--profile", "4layer", "--edge", "vcut")
    )
    assert threshold == 0.1016
    assert fixed["plan"]["actions"][0]["after"] == threshold
    assert fixed["verification"]["violations_after"] == 0
