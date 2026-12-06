"""Manual guides must faithfully describe the final fix state and its evidence."""

import json
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.manual_guide import build_guide, render_markdown
from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.quickstart import _project_hash, generate_demo, generate_demo_eprj3
from dfm_agent.rules.engine import check

FIXTURE = Path(__file__).parent / "fixtures" / "bad_board.json"


def cli(*args, check=True):
    return subprocess.run([sys.executable, "-m", "dfm_agent", "guide", *map(str, args)],
                          capture_output=True, text=True, check=check)


def test_bad_board_covers_only_remaining_with_exact_evidence():
    board = Board.from_json(FIXTURE)
    original = deepcopy(vars(board))
    fixed, audit = apply_plan(board, plan(board))
    guide = build_guide(board)
    expected = {(v["rule_id"], v["object"]): v for v in check(fixed)["violations"]}
    assert guide["total"] == audit["violations_after"] == 5
    assert guide["summary"]["categories"] == {"min_clearance": 1, "min_track_width": 1, "outside_board": 3}
    assert Counter((i["rule_id"], i["object"]) for i in guide["items"]) == Counter(dict.fromkeys(expected, 1))
    assert "min_via_annular_ring" not in guide["summary"]["categories"]
    for item in guide["items"]:
        evidence = expected[item["rule_id"], item["object"]]
        for key in ("measured_mm", "threshold_mm", "consequence", "source", "limit_mm"):
            assert item[key] == evidence[key]
        assert item["position"]["mil"] == pytest.approx([v / .0254 for v in evidence["location"]])
        assert item["manual_steps"] and item["cannot_auto_fix"]
    assert vars(board) == original


def test_reasons_match_rule_and_object_despite_severity_sort():
    board = Board.from_json(FIXTURE)
    _, audit = apply_plan(board, plan(board))
    actions = {(a["rule_id"], a["target"]): a for a in audit["actions"]}
    guide = build_guide(board)
    for item in guide["items"]:
        assert all(part in item["cannot_auto_fix"]
                   for part in actions[item["rule_id"], item["object"]]["reason"].split("；"))
    width = next(i for i in guide["items"] if i["rule_id"] == "min_track_width")
    assert width["suggestion"]["status"] == "unavailable"
    assert "加宽试算" in "；".join(width["cannot_auto_fix"])
    text = render_markdown(guide)
    assert "属性面板把线宽改为≥0.127 mm" in text
    assert "封装/焊盘尺寸" in text
    assert "未提供" in text and "不估算工时" in text
    tiers = [i["tier"] for i in guide["items"]]
    assert tiers == sorted(tiers, key=lambda x: x != "below_limit")


@pytest.mark.parametrize("generator", [generate_demo, generate_demo_eprj3])
def test_demo_four_to_two_and_unchanged_project(tmp_path, generator):
    suffix = ".eprj3" if generator is generate_demo_eprj3 else ".eprj2"
    source = generator(tmp_path / ("demo" + suffix))
    before = _project_hash(source)
    board = parse_all(source)[0]
    guide = build_guide(board)
    assert guide["violations_before"] == 4 and guide["total"] == 2
    assert guide["summary"]["categories"] == {"copper_to_board_edge": 1, "drill_to_board_edge": 1}
    assert [i["tier"] for i in guide["items"]] == ["below_limit", "below_recommended"]
    output = tmp_path / "guide.md"
    cli(source, "--pcb", "1", "-o", output)
    text = output.read_text()
    assert "dx=" in text and "mil" in text and "近似借用" in text
    assert "4 条" in text and "2 条" in text
    assert _project_hash(source) == before


def test_advice_recomputed_after_width_change():
    board = Board(tracks=[Track(.08, 1, "A", [(1, .1), (2, .1)])],
                  board_outline=[[(0, 0), (3, 0), (3, 3), (0, 3), (0, 0)]],
                  vias=[Via(.3, .5, "B", (2.9, 2))])
    guide = build_guide(board)
    assert not any(i["rule_id"] == "min_track_width" for i in guide["items"])
    edge = next(i for i in guide["items"] if i["rule_id"] == "copper_to_board_edge")
    assert edge["suggestion"]["move"]["delta_mm"][1] == pytest.approx(.2635)
    assert board.tracks[0].width == .08


def test_fixed_endpoint_pad_clearance_has_actionable_fallback():
    board = Board(pads=[Pad("A", 1, (0, 0), "RECT", 1, 1),
                        Pad("B", 1, (1.05, 0), "RECT", 1, 1)],
                  tracks=[Track(.2, 1, "A", [(0, 0), (2, 0)])])
    guide = build_guide(board)
    items = [i for i in guide["items"] if i["rule_id"] == "pad_track_clearance"]
    assert items
    assert any("pad:1" in "；".join(i["manual_steps"]) for i in items)
    assert all("封装/焊盘尺寸" in "；".join(i["manual_steps"]) for i in items)
    for item in items:
        for obj in item["objects"]:
            assert obj["net"] in {"A", "B"} and obj["layer"] == 1


def test_json_stdout_file_and_html_escaping(tmp_path):
    result = json.loads(cli(FIXTURE, "--format", "json").stdout)
    output = tmp_path / "guide.json"
    cli(FIXTURE, "--format", "json", "-o", output)
    assert json.loads(output.read_text()) == result
    malicious = Board.from_json(FIXTURE)
    malicious.tracks[0].net = "<script>alert(1)</script>"
    source = tmp_path / "input.json"
    malicious.to_json(source)
    output = tmp_path / "guide.html"
    cli(source, "-o", output)
    text = output.read_text()
    assert '<html lang="zh-CN">' in text and 'charset="utf-8"' in text
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert "加工后果" in text and "汇总" in text
    assert "<table>" in text and "<th>人工操作要点</th>" in text
    assert text.index("<table>") < text.index("<h3>")


def test_multiple_pcbs_and_selection(tmp_path):
    import sqlite3

    source = generate_demo(tmp_path / "multi.eprj2")
    with sqlite3.connect(source) as db:
        db.execute("INSERT INTO documents SELECT 'second', docType, '第二块', dataStr FROM documents")
    result = json.loads(cli(source, "--format", "json").stdout)
    assert result["total"] == 4 and len(result["pcbs"]) == 2
    result = json.loads(cli(source, "--pcb", "2", "--format", "json").stdout)
    assert result["total"] == 2 and result["pcbs"][0]["pcb"] == "第二块"
    invalid = cli(source, "--pcb", "99", check=False)
    assert invalid.returncode == 2 and "找不到 PCB" in invalid.stderr


def test_never_overwrites_input(tmp_path):
    source = tmp_path / "input.json"
    source.write_bytes(FIXTURE.read_bytes())
    original = source.read_bytes()
    result = cli(source, "-o", source, check=False)
    assert result.returncode == 2 and "不能覆盖" in result.stderr
    assert source.read_bytes() == original


def test_empty_board_and_workload_counts():
    guide = build_guide(Board())
    assert guide["total"] == 0 and "无剩余违规" in render_markdown(guide)
    guide = build_guide(Board.from_json(FIXTURE))
    order = guide["summary"]["workload_order"]
    assert [r["rule_id"] for r in order] == ["outside_board", "min_clearance", "min_track_width"]
    assert sum(r["count"] for r in order) == guide["total"]


def test_keepout_copper_and_region_use_existing_layer_net_and_native_ids():
    square = [(0, 0), (3, 0), (3, 3), (0, 3), (0, 0)]
    board = Board(pours=[dict(id="pour-native", net="GND", layer=1, filled=True, points=[square])])
    board.parser_info = {"regions": [dict(id="region-native", layer=1, rings=[square],
                                          prohibit_types=["COPPER"], region_type="PROHIBIT")],
                         "unknown_primitives": {"ELE_PLACEHOLDER": 31}}
    guide = build_guide(board)
    item = next(i for i in guide["items"] if i["rule_id"] == "keepout_violation")
    copper, region = item["objects"]
    assert copper["net"] == "GND" and copper["layer"] == 1 and copper["source_id"] == "pour-native"
    assert region["layer"] == 1 and region["source_id"] == "region-native"
    text = render_markdown(guide)
    assert "ELE_PLACEHOLDER" in text and "31" in text
    assert "无独立加工极限依据" in text


def test_pad_via_clearance_does_not_instruct_selecting_nonexistent_track():
    board = Board(pads=[Pad("A", 1, (0, 0), "POLYGON", polygon=[(-1, -1), (1, -1), (1, 1), (-1, 1)])],
                  vias=[Via(.3, .5, "B", (1.3, 0), 1)])
    guide = build_guide(board)
    item = next(i for i in guide["items"] if i["rule_id"] == "min_clearance")
    assert item["object"] == "pad:0/via:0"
    assert "选中冲突走线" not in "；".join(item["manual_steps"])
    assert "移动器件或过孔" in "；".join(item["manual_steps"])


def test_keepout_model_index_is_not_mistaken_for_native_id():
    board = Board(tracks=[Track(.2, 1, "SIGNAL", [(1, 1), (2, 1)])])
    board.parser_info = {"regions": [dict(id="R", layer=1, region_type="PROHIBIT", prohibit_types=["TRACK"],
                                          rings=[[(0, 0), (3, 0), (3, 3), (0, 3), (0, 0)]])]}
    guide = build_guide(board)
    item = next(i for i in guide["items"] if i["rule_id"] == "keepout_violation")
    track = item["objects"][0]
    assert track["net"] == "SIGNAL" and track["layer"] == 1
    assert track["source_id"] is None


def test_markdown_coverage_is_plain_chinese_and_html_keeps_literal_entities(tmp_path):
    board = Board.from_json(FIXTURE)
    board.tracks[0].net = '"A&B" <tag> &quot;'
    source = tmp_path / "input.json"
    board.to_json(source)
    text = cli(source).stdout
    assert '"A&B" <tag> &quot;' in text
    assert "&lt;tag&gt;" not in text and "&amp;" not in text
    output = tmp_path / "guide.html"
    cli(source, "-o", output)
    html = output.read_text()
    assert '&quot;A&amp;B&quot; &lt;tag&gt; &amp;quot;' in html
    board.parser_info = {"unknown_primitives": {"ELE_PLACEHOLDER": 31},
                         "missing_footprints": ["U1", "U2"], "silkscreen_images": 3}
    text = render_markdown(build_guide(board))
    assert "31 个 ELE_PLACEHOLDER 图元未做几何检查" in text
    assert "2 个封装缺失" in text and "3 个丝印图像未做几何检查" in text
    assert '"unknown_primitives"' not in text


def test_reasons_deduplicate_shared_prefix_and_preserve_additional_detail():
    from dfm_agent.manual_guide import _reasons

    assert _reasons("规则：需要人工确认", "规则：需要人工确认；暂无最小移动模型") == [
        "规则：需要人工确认", "暂无最小移动模型"]
    board = Board()
    square = [(0, 0), (3, 0), (3, 3), (0, 3), (0, 0)]
    board.pours = [dict(id="C", net="GND", layer=1, filled=True, points=[square])]
    board.parser_info = {"regions": [dict(id="R", layer=1, rings=[square],
                                          prohibit_types=["COPPER"], region_type="PROHIBIT")]}
    guide = build_guide(board)
    for line in render_markdown(guide).splitlines():
        if line.startswith("- 不能自动修复的原因"):
            assert line.count("需人工确认禁布用途") == 1
            assert "该规则暂无可证明的最小移动模型" in line


@pytest.mark.parametrize("count", [6, 7, 65])
def test_long_object_points_abbreviated_without_losing_location_or_json(count):
    guide = build_guide(Board.from_json(FIXTURE))
    item = guide["items"][0]
    points = [{"mm": [i, i + .5], "mil": [i / .0254, (i + .5) / .0254]} for i in range(count)]
    item["objects"][0]["positions"] = points
    item["position"] = {"mm": [99, 98], "mil": [99 / .0254, 98 / .0254]}
    text = render_markdown(guide)
    line = next(line for line in text.splitlines() if line.startswith("- 对象坐标/折点"))
    assert line.count(" mm /") == (3 if count > 6 else count)
    assert (f"共 {count} 个折点" in line) == (count > 6)
    assert "- 违规定位：(99, 98) mm" in text
    assert len(json.loads(json.dumps(guide))["items"][0]["objects"][0]["positions"]) == count


@pytest.mark.parametrize("accept_moves,expected", [(None, 2), ("", 0), ("track:1", 1)])
def test_accept_moves_matches_fix_remaining_and_cli(tmp_path, accept_moves, expected):
    board = Board(board_outline=[[(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]],
                  tracks=[Track(.25, 1, "A", [(2, .2), (5, .2)]),
                          Track(.25, 1, "B", [(10, .2), (15, .2)])])
    original = deepcopy(board)
    _, audit = apply_plan(board, plan(board), accept_moves=accept_moves)
    guide = build_guide(board, accept_moves=accept_moves)
    assert guide["total"] == audit["violations_after"] == expected
    assert [(i["rule_id"], i["object"]) for i in guide["items"]] == [
        (v["rule_id"], v["object"]) for v in audit["remaining_violations"]]
    assert board == original
    source = tmp_path / "board.json"
    board.to_json(source)
    options = [] if accept_moves is None else ["--accept-moves"] + ([accept_moves] if accept_moves else [])
    result = json.loads(cli(source, *options, "--format", "json").stdout)
    assert result["total"] == expected
    assert result["pcbs"][0]["accept_moves"] == accept_moves
    if accept_moves is not None:
        assert "确认位移后的剩余违规" in cli(source, *options).stdout
    assert cli(source, "--accept-moves", "pad:0", check=False).returncode == 2


def test_category_table_precedes_details_and_matches_items():
    guide = build_guide(Board.from_json(FIXTURE))
    text = render_markdown(guide)
    assert text.index("| 类别 | 条数 | 严重度 | 人工操作要点 |") < text.index("### 1.")
    assert sum(row["count"] for row in guide["summary"]["workload_order"]) == guide["total"]
    for row in guide["summary"]["workload_order"]:
        items = [i for i in guide["items"] if i["rule_id"] == row["rule_id"]]
        assert row["count"] == len(items)
        assert set(row["severity"]) == {i["severity"] for i in items}
        assert row["operation"].endswith("。") and row["operation"].count("。") == 1
        assert f"| {row['rule_name']} | {row['count']} |" in text
        assert all(obj["reference"] not in row["operation"] for item in items for obj in item["objects"])


@pytest.mark.parametrize("accept_moves", [None, False, "", "track:0"])
def test_initial_advice_only_computed_when_moves_are_accepted(monkeypatch, accept_moves):
    import dfm_agent.fix.planner as planner
    import dfm_agent.manual_guide as guide_module

    board = Board(tracks=[Track(.08, 1, "A", [(1, .1), (2, .1)])],
                  board_outline=[[(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]])
    initial_calls, final_calls = [], []
    initial_advice = planner.manual_suggestions
    final_advice = guide_module.manual_suggestions

    def initial(*args, **kwargs):
        initial_calls.append(args[0])
        return initial_advice(*args, **kwargs)

    def final(*args, **kwargs):
        final_calls.append(args[0])
        return final_advice(*args, **kwargs)

    monkeypatch.setattr(planner, "manual_suggestions", initial)
    monkeypatch.setattr(guide_module, "manual_suggestions", final)
    build_guide(board, accept_moves=accept_moves)
    assert len(initial_calls) == (0 if accept_moves is None or accept_moves is False else 1)
    assert len(final_calls) == 1
    assert board.tracks[0].width == .08


@pytest.mark.parametrize("copper,profile,edge,process", [
    ("1oz", "auto", "cnc", "standard"),
    ("2oz", "2layer", "cnc", "standard"),
])
def test_action_only_guide_matches_full_plan_bytes(monkeypatch, copper, profile, edge, process):
    import dfm_agent.manual_guide as guide_module

    options = dict(copper=copper, profile=profile, edge=edge, process=process)
    board = Board.from_json(FIXTURE)
    board.parser_info = {"unknown_primitives": {"TEST": 2}}
    original = deepcopy(vars(board))
    optimized = build_guide(board, **options)
    monkeypatch.setattr(guide_module, "plan_actions", plan)
    reference = build_guide(board, **options)

    def serialize(value):
        return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")

    assert serialize(optimized) == serialize(reference)
    assert vars(board) == original


@pytest.mark.parametrize("max_auto_actions", [None, 0, 1])
def test_action_only_plan_preserves_actions_and_initial_check(monkeypatch, max_auto_actions):
    import dfm_agent.fix.apply as apply
    from dfm_agent.fix.planner import plan_actions

    board = Board.from_json(FIXTURE)
    options = dict(max_auto_actions=max_auto_actions)
    full = plan(board, **options)
    actions = plan_actions(board, **options)
    assert dict(actions, manual_suggestions=full["manual_suggestions"]) == full
    assert actions["manual_suggestions"] == []
    expected_board, expected = apply_plan(board, full, **options)
    checks = []

    def measured(*args, **kwargs):
        checks.append(args[0])
        return check(*args, **kwargs)

    monkeypatch.setattr(apply, "check", measured)
    fixed, audit = apply_plan(board, actions, **options)
    assert audit == expected
    assert vars(fixed) == vars(expected_board)
    assert len(checks) == 1  # Independent final audit remains; initial check is reused.
