"""Rule catalog CLI output and consistency with the inspection engine."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from dfm_agent.rules.engine import load_rules


def invoke(*args):
    return subprocess.run([sys.executable, "-m", "dfm_agent", *args], capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize(
    "profile,width,hole,ring", [("2layer", 0.127, 0.3, 0.1), ("4layer", 0.09, 0.2, 0.125), ("6layer", 0.09, 0.2, 0.125)]
)
@pytest.mark.parametrize("edge,distance", [("cnc", 0.3), ("vcut", 0.4)])
def test_rules_json(profile, width, hole, ring, edge, distance):
    result = invoke("rules", "--profile", profile, "--edge", edge, "--format", "json")
    assert result.returncode == 0, result.stderr
    catalog = json.loads(result.stdout)
    assert catalog["profile"] == profile
    assert catalog["edge"] == edge
    rows = {row["id"]: row for row in catalog["rules"]}
    config = Path(__file__).resolve().parents[1] / "dfm_agent/rules/jlc_default.json"
    assert set(rows) == {rule["id"] for rule in json.loads(config.read_text(encoding="utf-8"))["rules"]}
    _, selected = load_rules(profile=profile, edge=edge)
    for rule in selected:
        row = rows[rule["id"]]
        assert row["threshold"] == rule["threshold_mm"]
        assert row["severity"] == rule["severity"]
        assert row["source_url"] == rule["source_url"]
        assert any("\u4e00" <= char <= "\u9fff" for char in row["name"])
        assert row["unit"] == ("°" if rule["id"] == "acute_trace_angle" else "mm")
        assert row["default_enabled"] is (rule["id"] != "acute_trace_angle")
        assert row["auto_fix"] is (rule["id"] in {
            "min_track_width",
            "min_clearance",
            "pad_track_clearance",
            "min_via_annular_ring",
            "min_pth_annular_ring",
            "min_via_hole",
            "min_silk_width",
            "min_silk_height",
            "silk_outside_board",
            "silk_on_board_edge",
            "silk_pad_overlap",
        })
    assert rows["min_track_width"]["threshold"] == width
    assert rows["min_via_hole"]["threshold"] == hole
    assert rows["min_via_annular_ring"]["threshold"] == ring
    assert rows["min_via_annular_ring"]["min_diameter_mm"] == (0.5 if profile == "2layer" else 0.45)
    for rule_id in ("copper_to_board_edge", "via_board_edge", "drill_to_board_edge"):
        assert rows[rule_id]["threshold"] == distance
    assert rows["min_track_width"]["source_status"] == "已核实官方链接"
    assert rows["drill_to_board_edge"]["source_status"] == "近似待核实"
    assert rows["drill_to_board_edge"]["reference_url"].startswith("https://")
    for rule_id in ("acute_trace_angle", "isolated_short_trace", "silk_on_board_edge", "silk_outside_board"):
        assert rows[rule_id]["source_status"] == "unverified 启发式"
    assert rows["acute_trace_angle"]["threshold"] == 90


@pytest.mark.parametrize("profile,threshold", [("2layer", "0.127 mm"), ("4layer", "0.09 mm"), ("6layer", "0.09 mm")])
def test_rules_text(profile, threshold):
    result = invoke("rules", "--profile", profile, "--edge", "vcut", "--format", "text")
    assert result.returncode == 0, result.stderr
    text = result.stdout
    assert f"{profile} / vcut / 1oz" in text
    assert "| 规则 ID | 中文名 | 阈值与单位 | 严重级别 | 来源 | 默认启用 | 可自动修复 |" in text
    assert f"| min_track_width | 最小线宽 | {threshold} |" in text
    assert (
        "| acute_trace_angle | 走线锐角筛查 | 90 ° | 警告（warning） | unverified 启发式：unverified | 否 | 否 |"
    ) in text
    assert "近似待核实：approximation:copper_to_board_edge" in text
    assert "已核实官方链接：https://www.jlc.com/portal/1/serviceGuide" in text
    assert "| copper_to_board_edge | 铜到板边间距 | 0.4 mm |" in text


def test_rules_defaults_and_help():
    result = invoke("rules")
    assert result.returncode == 0, result.stderr
    assert "规则目录（2layer / cnc / 1oz）" in result.stdout
    result = invoke("--help")
    assert result.returncode == 0
    for command, description in {
        "rules": "列出规则阈值",
        "stats": "统计工程图元数量",
        "check": "按工艺规则离线检查",
        "fix": "安全试算修复",
        "agent": "用自然语言请求检查",
        "bom": "提取物料清单",
        "desktop": "启动桌面界面",
    }.items():
        assert any(command in line and description in line for line in result.stdout.splitlines())


@pytest.mark.parametrize(
    "option,value", [("--profile", "auto"), ("--profile", "8layer"), ("--edge", "laser"), ("--format", "yaml")]
)
def test_rules_invalid_options(option, value):
    result = invoke("rules", option, value)
    assert result.returncode == 2
    assert "invalid choice" in result.stderr


def test_catalog_exposes_recommended_and_capability_limits():
    result = invoke('rules', '--profile', '4layer', '--format', 'json')
    rows = {r['id']: r for r in json.loads(result.stdout)['rules']}
    via = rows['min_via_annular_ring']
    assert via['min_diameter_mm'] == .45 and via['limit_min_diameter_mm'] == .25
    assert via['limit_mm'] == .05
    assert via['limit_source_url'] == 'https://www.jlc.com/portal/vtechnology.html'
    assert rows['drill_to_board_edge']['limit'] is None


def test_check_cli_json_text_and_sarif_tiers(tmp_path):
    from dfm_agent.models import Board, Track

    project = tmp_path / 'tiers.json'
    Board(tracks=[Track(.09, 1, 'N', [(0, 0), (2, 0)]),
                  Track(.11, 1, 'N', [(0, 5), (2, 5)])]).to_json(project)
    checked = invoke('check', str(project))
    assert checked.returncode == 0, checked.stderr
    findings = json.loads(checked.stdout)['violations']
    assert [v['tier'] for v in findings] == ['below_limit', 'below_recommended']
    text = invoke('check', str(project), '--format', 'text')
    assert '低于极限 1 条 / 低于推荐 1 条' in text.stdout
    sarif = invoke('check', str(project), '--format', 'sarif')
    results = json.loads(sarif.stdout)['runs'][0]['results']
    assert [r['level'] for r in results] == ['error', 'warning']
    assert [r['properties']['tier'] for r in results] == ['below_limit', 'below_recommended']


@pytest.mark.parametrize("output_format", ["json", "text", "sarif"])
def test_check_tier_limit_filters_outputs(tmp_path, output_format):
    from dfm_agent.models import Board, Track

    project = tmp_path / "tiers.json"
    Board(tracks=[Track(.09, 1, 'N', [(0, 0), (2, 0)]), Track(.11, 1, 'N', [(0, 5), (2, 5)])]).to_json(project)
    result = invoke("check", str(project), "--format", output_format, "--tier", "limit")
    output = result.stdout
    assert "below_recommended" not in output
    if output_format == "json":
        assert all(v["tier"] == "below_limit" for v in json.loads(output)["violations"])


@pytest.mark.parametrize('profile,line,pth', [('2layer', .1, .18), ('4layer', .09, .15), ('6layer', .09, .15)])
@pytest.mark.parametrize('edge,edge_limit', [('cnc', .2), ('vcut', .4)])
def test_catalog_limits_match_authoritative_profile_and_edge(profile, line, pth, edge, edge_limit):
    result = invoke('rules', '--profile', profile, '--edge', edge, '--format', 'json')
    assert result.returncode == 0, result.stderr
    rows = {r['id']: r for r in json.loads(result.stdout)['rules']}
    for key, expected in {
        'min_track_width': line, 'min_clearance': line, 'min_pth_annular_ring': pth,
        'via_hole_spacing': .2, 'copper_to_board_edge': edge_limit, 'via_board_edge': edge_limit,
    }.items():
        assert rows[key]['limit_mm'] == rows[key]['limit'] == expected
        assert rows[key]['limit_source_url'] == 'https://www.jlc.com/portal/vtechnology.html'


@pytest.mark.parametrize('profile,hole_limit', [('2layer', .1), ('4layer', .15), ('6layer', .15)])
@pytest.mark.parametrize('copper,width_limit', [('1/3oz', .0508), ('0.5oz', None), ('1oz', None)])
def test_check_cli_fpc_capability_evidence(tmp_path, profile, hole_limit, copper, width_limit):
    from dfm_agent.models import Board, Track, Via

    project = tmp_path / 'fpc.json'
    Board(tracks=[Track(.04, 1, 'A', [(0, 0), (2, 0)])],
          vias=[Via(.08, .28, 'A', (5, 5))]).to_json(project)
    result = invoke('check', str(project), '--profile', profile, '--process', 'fpc', '--copper', copper)
    assert result.returncode == 0, result.stderr
    rows = {r['rule_id']: r for r in json.loads(result.stdout)['violations']}
    assert rows['min_track_width']['limit_mm'] == width_limit
    assert rows['min_track_width']['tier'] == ('below_recommended' if width_limit is None else 'below_limit')
    assert rows['min_via_hole']['limit_mm'] == hole_limit
    assert rows['min_via_hole']['tier'] == 'below_limit'
    assert rows['min_via_annular_ring']['limit_min_diameter_mm'] == (.3 if profile == '2layer' else .35)
