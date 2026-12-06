"""Half-hole recognition must prove geometry before replacing ordinary checks."""

import json
import subprocess
import sys
from copy import deepcopy
from types import SimpleNamespace

import pytest

from dfm_agent.models import Board, Pad
from dfm_agent.rules.castellated import candidates, castellated_policy, process_violations
from dfm_agent.rules.engine import check, load_rules

OUTLINE = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]


def pad(xy=(0, 5), hole=0.75, plated=True, shape="ROUND"):
    p = Pad("N", 12, xy, "ROUND", hole + .3, hole + .3, hole)
    p.plated = plated
    p.hole_shape = shape
    return p


def run(board, enabled=False, process="standard"):
    _, definitions = load_rules()
    rules = {r["kind"]: r for r in definitions}
    with castellated_policy(False):
        original = check(board)["violations"]
    with castellated_policy(enabled):
        return process_violations(board, original, rules, process)


def test_defaults_only_add_hint_and_never_mutate_geometry():
    board = Board(pads=[pad()], board_outline=OUTLINE)
    original = deepcopy(vars(board.pads[0]))
    findings = run(board)
    ordinary = [v for v in findings if v["rule_id"] in ("min_pth_annular_ring", "drill_to_board_edge")]
    assert len(ordinary) == 2
    assert all("--process-option castellated" in v["hint"] for v in ordinary)
    assert vars(board.pads[0]) == original


@pytest.mark.parametrize("xy,plated,shape", [((.1, 5), True, "ROUND"), ((0, 5), False, "ROUND"),
                                            ((0, 5), None, "ROUND"), ((0, 5), True, "UNKNOWN"),
                                            ((-1, 5), True, "ROUND"), ((0, 0), True, "ROUND")])
def test_uncertain_geometry_is_never_exempted(xy, plated, shape):
    board = Board(pads=[pad(xy, plated=plated, shape=shape)], board_outline=OUTLINE)
    assert not candidates(board)
    assert not any(v["rule_id"] == "castellated_hole_review" for v in run(board, True))


def test_open_outline_and_cutout_are_not_outer_half_holes():
    board = Board(pads=[pad()], board_outline=[[(0, 0), (0, 10)]])
    assert not candidates(board)
    board.board_outline = OUTLINE + [[(3, 3), (6, 3), (6, 6), (3, 6), (3, 3)]]
    board.pads = [pad((3, 4.5))]
    assert not candidates(board)


def test_slot_spine_crosses_edge_but_wall_only_intersection_does_not():
    p = pad((.1, 5), shape="SLOT")
    p.hole_width_mm, p.hole_height_mm, p.hole_rotation_degrees = 1.2, .75, 0
    board = Board(pads=[p], board_outline=OUTLINE)
    assert candidates(board)
    p.xy = (.3, 5)  # spine ends at .075; hole wall crosses, spine does not
    assert not candidates(board)


def test_offset_drill_uses_hole_center():
    p = pad((1, 5))
    p.hole_xy = (0, 5)
    assert candidates(Board(pads=[p], board_outline=OUTLINE))


@pytest.mark.parametrize("diameter,replaced", [(.5, True), (.5 - .5e-6, True), (.5 - 2e-6, False), (.3, False)])
def test_minimum_diameter_and_tolerance(diameter, replaced):
    board = Board(pads=[pad(hole=diameter)], board_outline=OUTLINE)
    findings = run(board, True)
    review = next(v for v in findings if v["rule_id"] == "castellated_hole_review")
    assert review["ordinary_checks_replaced"] is replaced
    assert any(v["rule_id"] == "drill_to_board_edge" for v in findings) is not replaced
    assert review["checks"][0]["status"] == ("pass" if replaced else "fail")


def test_spacing_is_wall_gap_and_retained_ring_has_own_source():
    board = Board(pads=[pad((0, 4)), pad((0, 5))], board_outline=OUTLINE)
    findings = [v for v in run(board, True) if v["rule_id"] == "castellated_hole_review"]
    assert len(findings) == 2
    for review in findings:
        checks = {c["parameter"]: c for c in review["checks"]}
        assert checks["hole_edge_spacing"]["measured_mm"] == pytest.approx(.25)
        assert checks["hole_edge_spacing"]["status"] == "fail"
        assert checks["retained_annular_ring"]["status"] == "fail"
        assert checks["retained_annular_ring"]["source"].endswith('server_guide_4068.html')
        assert review["tier"] == "process_review"


def test_policy_resets_and_fpc_keeps_ordinary_checks():
    assert not any(v["rule_id"] == "castellated_hole_review" for v in run(Board(pads=[pad()])))
    board = Board(pads=[pad()], board_outline=OUTLINE)
    review = next(v for v in run(board, True, "fpc") if v["rule_id"] == "castellated_hole_review")
    assert not review["ordinary_checks_replaced"]
    assert review["checks"] == []
    assert any(v["rule_id"] == "drill_to_board_edge" for v in run(board))


def test_cli_process_option_registered():
    p = subprocess.run([sys.executable, '-m', 'dfm_agent', 'check', '--help'],
                       capture_output=True, text=True, check=True)
    assert '--process-option' in p.stdout and 'castellated' in p.stdout
    _, rules = load_rules()
    rule = next(r for r in rules if r['kind'] == 'drill_edge')['castellated']
    assert json.dumps(rule) and rule['parameters']['min_hole_diameter_mm'] == .5


def test_cli_check_default_hints_and_enabled_replacement():
    from dfm_agent.cli import _check_board

    board = Board(pads=[pad(hole=0.5)], board_outline=OUTLINE)

    def args(option):
        return SimpleNamespace(
            rules=None, layers=2, copper="1oz", profile="auto", edge="cnc", process="standard",
            heuristics=False, tier="all", process_option=option, project="test.eprj2",
        )
    ordinary = _check_board(board, args(None))["violations"]
    assert len(ordinary) == 2
    assert all("hint" in item for item in ordinary)
    enabled = _check_board(board, args("castellated"))["violations"]
    assert len(enabled) == 1 and enabled[0]["rule_id"] == "castellated_hole_review"


def test_outside_center_keeps_ordinary_checks_despite_crossing_spine():
    p = pad((-.1, 5), shape="SLOT")
    p.hole_width_mm, p.hole_height_mm, p.hole_rotation_degrees = 1.2, .75, 0
    board = Board(pads=[p], board_outline=OUTLINE)
    assert candidates(board)
    findings = run(board, True)
    assert {v["rule_id"] for v in findings} >= {
        "drill_to_board_edge", "min_pth_annular_ring", "castellated_hole_review",
    }
    review = next(v for v in findings if v["rule_id"] == "castellated_hole_review")
    assert not review["ordinary_checks_replaced"]
    assert any(c["parameter"] == "outside_center_special_design" for c in review["checks"])


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("process", ["standard", "fpc"])
def test_vcut_conflict_is_error_even_without_opt_in_and_keeps_ordinary(enabled, process):
    from dfm_agent.rules.castellated import CNC_QUOTE, CNC_SOURCE

    board = Board(pads=[pad()], board_outline=OUTLINE)
    _, definitions = load_rules(edge="vcut", process=process)
    with castellated_policy(enabled):
        # The adapter serves engine consumers, not just the CLI's final JSON.
        from dfm_agent.rules import engine

        findings = engine.check(board, edge="vcut", process=process)["violations"]
    conflict, = [v for v in findings if v["rule_id"] == "castellated_requires_cnc"]
    assert conflict["severity"] == "error"
    assert conflict["source"] == CNC_SOURCE
    assert conflict["source_quote"] == CNC_QUOTE
    assert conflict["measured_mm"] is None and conflict["threshold_mm"] is None
    assert {v["rule_id"] for v in findings} >= {"drill_to_board_edge", "min_pth_annular_ring"}
    assert all(not v["ordinary_checks_replaced"] for v in findings if v["rule_id"] == "castellated_hole_review")
    with castellated_policy(enabled):
        direct = process_violations(board, check(board)["violations"],
                                    {r["kind"]: r for r in definitions}, process, "vcut")
    assert sum(v["rule_id"] == "castellated_requires_cnc" for v in direct) == 1


def test_no_vcut_conflict_for_unproven_half_hole():
    from dfm_agent.rules import engine

    with castellated_policy(True):
        for p in (pad((.1, 5)), pad(plated=False), pad(plated=None)):
            findings = engine.check(Board(pads=[p], board_outline=OUTLINE), edge="vcut")["violations"]
            assert not any(v["rule_id"].startswith("castellated_") for v in findings)


def test_shared_workflow_and_incremental_rechecks_keep_review_authoritative():
    from dfm_agent.fix import apply_plan, plan
    from dfm_agent.fix.incremental import IncrementalCheck, resized
    from dfm_agent.models import Track
    from dfm_agent.rules import engine

    board = Board(pads=[pad()], tracks=[Track(.08, 1, "T", [(3, 5), (5, 5)])], board_outline=OUTLINE)
    original = deepcopy(vars(board))
    with castellated_policy(True):
        initial = engine.check(board)["violations"]
        verifier = IncrementalCheck(board)
        enlarged = resized(board, dict(action="increase_pad_size", target="pad:0", after=[1.25, 1.25]))
        rechecked = verifier.recheck(board, enlarged, initial, "pad:0")
        review, = [v for v in rechecked if v["rule_id"] == "castellated_hole_review"]
        ring = next(c for c in review["checks"] if c["parameter"] == "retained_annular_ring")
        assert ring["measured_mm"] == pytest.approx(.25)
        assert not any(v["rule_id"] == "min_pth_annular_ring" for v in rechecked)
        fixed, audit = apply_plan(board, plan(board))
        assert audit["violations_before"] == 2 and audit["violations_after"] == 1
        assert audit["remaining_violations"] == engine.check(fixed)["violations"]
        assert fixed.pads[0].width == board.pads[0].width
        assert {a["rule_id"] for a in audit["actions"] if a["status"] == "applied"} == {"min_track_width"}
    assert vars(board) == original


def test_policy_preserves_aliases_and_restores_context_and_environment_on_exception(monkeypatch):
    import os

    from dfm_agent.fix import planner
    from dfm_agent.fix.incremental import IncrementalCheck
    from dfm_agent.rules import engine
    from dfm_agent.rules.castellated import INHERITED_OPTION, process_option

    before = engine.check, planner.check, IncrementalCheck.recheck
    monkeypatch.setenv(INHERITED_OPTION, "previous")
    with pytest.raises(RuntimeError), castellated_policy(True, inherit=True):
        assert process_option.get() and os.environ[INHERITED_OPTION] == "castellated"
        assert engine.check is planner.check is before[0]
        assert IncrementalCheck.recheck is before[2]
        with castellated_policy(False):
            assert not process_option.get()
        assert process_option.get()
        raise RuntimeError("exercise cleanup")
    assert before == (engine.check, planner.check, IncrementalCheck.recheck)
    assert not process_option.get() and os.environ[INHERITED_OPTION] == "previous"


@pytest.fixture
def half_hole_project(tmp_path):
    """Native project: Board JSON deliberately does not retain plating metadata."""
    import sqlite3

    from dfm_agent.parser.epru import _array_record
    from dfm_agent.quickstart import _demo_records

    records = [["DOCTYPE", "PCB"]]
    rows = _demo_records()
    for kind, ident, value in rows:
        if kind not in {"LAYER", "POLY"}:
            continue
        records.append(_array_record({"type": kind, "id": ident}, value))
    value = deepcopy(next(value for kind, _, value in rows if kind == "PAD"))
    value.update(netName="HALF", layerId=12, centerX=0, centerY=30 / .0254, plated=True,
                 hole={"holeType": "ROUND", "width": .75 / .0254, "height": .75 / .0254},
                 defaultPad={"padType": "ELLIPSE", "width": 1.05 / .0254, "height": 1.05 / .0254})
    records.append(_array_record({"type": "PAD", "id": "half-hole"}, value))
    path = tmp_path / "half.eprj2"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT PRIMARY KEY, docType INTEGER, display_title TEXT, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES (?,3,?,?)",
                   ("half-pcb", "半孔测试", "\n".join(json.dumps(row, ensure_ascii=False) for row in records)))
    return path


def _cli(*args):
    return subprocess.run([sys.executable, "-B", "-m", "dfm_agent", *map(str, args)],
                          capture_output=True, text=True, check=True)


@pytest.mark.parametrize("command", ["check", "fix", "guide", "diff", "report", "try"])
def test_all_workflow_commands_accept_option(command):
    assert "--process-option" in _cli(command, "--help").stdout


def test_cli_fix_guide_diff_report_and_writeback_use_half_hole_policy(half_hole_project, tmp_path):
    source = half_hole_project
    original = source.read_bytes()
    flags = ["--process-option", "castellated"]
    check_result = json.loads(_cli("check", source, *flags).stdout)
    assert [v["rule_id"] for v in check_result["violations"]] == ["castellated_hole_review"]
    assert "castellated_hole_review" in _cli("check", source, "--format", "text", *flags).stdout
    assert json.loads(_cli("check", source, "--format", "sarif", *flags).stdout)["runs"]
    fixed = tmp_path / "fixed.eprj2"
    fix = json.loads(_cli("fix", source, "--apply", "-o", fixed, *flags).stdout)
    assert fix["verification"]["violations_before"] == fix["verification"]["violations_after"] == 1
    assert fix["verification"]["remaining_violations"] == check_result["violations"]
    assert all(a["status"] == "manual_review" for a in fix["verification"]["actions"])
    assert json.loads(_cli("check", fixed, *flags).stdout)["violations"] == check_result["violations"]
    guide = json.loads(_cli("guide", source, "--format", "json", *flags).stdout)
    assert guide["total"] == 1
    item, = guide["pcbs"][0]["items"]
    assert item["rule_id"] == "castellated_hole_review"
    assert "嘉立创EDA" in " ".join(item["manual_steps"])
    assert "下单时选择半孔工艺" in " ".join(item["manual_steps"])
    assert "属性面板" in " ".join(item["manual_steps"]) and "CNC" in " ".join(item["manual_steps"])
    for fmt in ("md", "html"):
        assert "半孔专用工艺复核" in _cli("guide", source, "--format", fmt, *flags).stdout
    diff = json.loads(_cli("diff", source, fixed, "--format", "json", *flags).stdout)
    assert diff["counts"] == {"added": 0, "resolved": 0, "persisting": 1}
    assert diff["persisting"][0]["rule_id"] == "castellated_hole_review"
    html = tmp_path / "report.html"
    _cli("report", source, "--fixed", fixed, "-o", html, *flags)
    assert "castellated_hole_review" in html.read_text()
    assert source.read_bytes() == original


@pytest.mark.parametrize("enabled", [False, True])
def test_cli_vcut_error_and_guide_evidence(half_hole_project, tmp_path, enabled):
    from dfm_agent.manual_guide import build_guide, render_html, render_markdown
    from dfm_agent.rules.castellated import CNC_QUOTE, CNC_SOURCE

    flags = ["--process-option", "castellated"] if enabled else []
    report = json.loads(_cli("check", half_hole_project, "--edge", "vcut", *flags).stdout)
    conflict, = [v for v in report["violations"] if v["rule_id"] == "castellated_requires_cnc"]
    assert conflict["severity"] == "error" and conflict["source_quote"] == CNC_QUOTE
    fix = json.loads(_cli("fix", half_hole_project, "--edge", "vcut", *flags).stdout)
    assert any(v["rule_id"] == "castellated_requires_cnc" for v in fix["verification"]["remaining_violations"])
    output = tmp_path / "vcut.html"
    _cli("report", half_hole_project, "--edge", "vcut", "-o", output, *flags)
    assert "castellated_requires_cnc" in output.read_text()
    with castellated_policy(enabled):
        guide = build_guide(Board(pads=[pad()], board_outline=OUTLINE), edge="vcut")
    for rendered in (render_markdown(guide), render_html([guide])):
        assert CNC_QUOTE in rendered and CNC_SOURCE in rendered


@pytest.mark.parametrize("accepted", [False, True])
def test_try_inherits_option_in_its_child_processes(half_hole_project, tmp_path, monkeypatch, accepted):
    import os
    import sqlite3

    from dfm_agent import cli, quickstart
    from dfm_agent.parser.epru import _array_record
    from dfm_agent.rules.castellated import INHERITED_OPTION

    # A real half-hole is necessary: an ordinary demo would still be 4→2 if
    # --process-option were silently dropped in every child process.
    with sqlite3.connect(half_hole_project) as db:
        data, = db.execute("SELECT dataStr FROM documents").fetchone()
        kind, ident, value = next(row for row in quickstart._demo_records() if row[1] == "thin-track-0")
        data += "\n" + json.dumps(_array_record({"type": kind, "id": ident}, value))
        db.execute("UPDATE documents SET dataStr=?", (data,))
    content = half_hole_project.read_bytes()

    def generate(path):
        path.write_bytes(content)
        return path

    monkeypatch.setattr(quickstart, "generate_demo", generate)
    output = tmp_path / "try"
    args = ["dfm_agent", "try", "-o", str(output), "--process-option", "castellated"]
    if accepted:
        args.append("--accept-moves")
    monkeypatch.setattr(sys, "argv", args)
    previous = os.environ.get(INHERITED_OPTION)
    cli.main()
    assert os.environ.get(INHERITED_OPTION) == previous
    summary = json.loads((output / "summary.json").read_text())
    assert summary["violations_before"] == 2 and summary["violations_after"] == 1
    assert summary["original_unchanged"] and summary["diff_added"] == 0
    for name in ("check_before", "check_after"):
        findings = json.loads((output / (name + ".json")).read_text())["violations"]
        assert sum(v["rule_id"] == "castellated_hole_review" for v in findings) == 1
        assert not any(v["rule_id"] in {"min_pth_annular_ring", "drill_to_board_edge"} for v in findings)
    assert "castellated_hole_review" in (output / "report.html").read_text()
