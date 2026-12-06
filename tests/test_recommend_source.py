"""Recommendation policy is explicit, local, and independent of capability limits."""

import json
import subprocess
import sys

import pytest

from dfm_agent.models import Board, Pad, Track
from dfm_agent.rules.engine import check, load_rules, recommendation_policy

GUIDE = "https://www.jlc.com/portal/1/serviceGuide"
CAPABILITY = "https://www.jlc.com/portal/vtechnology.html"


def board_with_ring(ring):
    diameter = 0.6 + 2 * ring
    return Board(pads=[Pad("N", 12, (0, 0), "ROUND", diameter, diameter, 0.6)])


def findings(ring, source, profile="4layer"):
    with recommendation_policy(source):
        return check(board_with_ring(ring), profile=profile)["violations"]


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "dfm_agent", *map(str, args)],
        capture_output=True, text=True, timeout=60,
    )


@pytest.mark.parametrize("profile", ["2layer", "4layer", "6layer"])
@pytest.mark.parametrize("copper", ["1oz", "2oz"])
@pytest.mark.parametrize("edge", ["cnc", "vcut"])
@pytest.mark.parametrize("process", ["standard", "fpc"])
def test_only_explicit_multilayer_recommendation_changes(profile, copper, edge, process):
    options = dict(profile=profile, copper=copper, edge=edge, process=process)
    if process == "fpc" and copper == "2oz":
        for source in ("serviceguide", "capability"):
            with pytest.raises(ValueError, match="FPC 工艺不支持铜厚"):
                load_rules(**options, recommend_source=source)
        return
    baseline = load_rules(**options)
    assert load_rules(**options, recommend_source="serviceguide") == baseline
    _, selected = load_rules(**options, recommend_source="capability")
    changed = []
    for old, new in zip(baseline[1], selected, strict=True):
        if old == new:
            continue
        changed.append(new["id"])
        assert new == dict(old, threshold_mm=0.2, source_url=CAPABILITY)
        assert old["threshold_mm"] == 0.25
    assert changed == (["min_pth_annular_ring"] if process == "standard" and profile != "2layer" else [])


@pytest.mark.parametrize("profile", ["4layer", "6layer"])
@pytest.mark.parametrize("ring,violates", [
    (0.2, False), (0.2 - 0.9e-6, False), (0.2 + 1.1e-6, False),
    (0.2 - 1.1e-6, True), (0.1999869, True), (0.22, False),
])
def test_recommendation_compares_raw_precision(profile, ring, violates):
    rows = findings(ring, "capability", profile)
    assert bool(rows) is violates
    if rows:
        row, = rows
        assert row["rule_id"] == "min_pth_annular_ring"
        assert row["threshold_mm"] == 0.2 and row["source"] == CAPABILITY
        assert row["tier"] == "below_recommended" and row["severity"] == "warning"
    assert findings(ring, "serviceguide", profile)


@pytest.mark.parametrize("ring,error", [(0.15, False), (0.15 - 0.9e-6, False), (0.15 - 1.1e-6, True)])
def test_limit_uses_raw_precision_and_is_source_independent(ring, error):
    before, = findings(ring, "serviceguide")
    after, = findings(ring, "capability")
    for row in (before, after):
        assert row["limit_mm"] == 0.15 and row["limit_source_url"] == CAPABILITY
        assert (row["tier"] == "below_limit") is error
        assert (row["severity"] == "error") is error
    assert before["source"] == GUIDE and after["source"] == CAPABILITY
    assert after == dict(before, threshold_mm=0.2, source=CAPABILITY)


def test_context_nested_reset_and_explicit_loader_override():
    def ring(**options):
        return next(r for r in load_rules(profile="4layer", **options)[1] if r["kind"] == "pth_ring")

    assert ring()["threshold_mm"] == 0.25
    with recommendation_policy("capability"):
        assert ring()["threshold_mm"] == 0.2
        assert ring(recommend_source="serviceguide")["threshold_mm"] == 0.25
        with pytest.raises(RuntimeError), recommendation_policy("serviceguide"):
            assert ring()["threshold_mm"] == 0.25
            raise RuntimeError("reset on failure")
        assert ring()["threshold_mm"] == 0.2
    assert ring()["threshold_mm"] == 0.25
    with pytest.raises(ValueError, match="recommendation source"):
        load_rules(recommend_source="unknown")
    with pytest.raises(ValueError, match="recommendation source"), recommendation_policy("unknown"):
        pass


def test_custom_rule_without_explicit_profile_data_keeps_its_threshold_and_source(tmp_path):
    _, rules = load_rules(profile="4layer")
    rule = next(r for r in rules if r["kind"] == "pth_ring")
    rule.pop("recommendation_sources")
    rule.update(threshold_mm=0.31, source_url="https://example.org/custom")
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"rules": [rule]}))
    assert load_rules(path, profile="4layer", recommend_source="capability") == load_rules(path, profile="4layer")


@pytest.mark.parametrize("output", ["json", "text", "sarif"])
def test_cli_check_sources_and_rounding_are_display_only(tmp_path, output):
    path = tmp_path / "ring.json"
    board_with_ring(0.1999869).to_json(path)
    result = invoke("check", path, "--profile", "4layer", "--recommend-source", "capability", "--format", output)
    assert result.returncode == 0, result.stderr
    if output != "text":
        assert CAPABILITY in result.stdout
    if output == "json":
        row, = json.loads(result.stdout)["violations"]
        # Display rounding must never make this raw 0.1999869 ring pass.
        assert row["measured_mm"] == row["threshold_mm"] == 0.2
        assert row["source"] == CAPABILITY and row["tier"] == "below_recommended"
    elif output == "text":
        assert "发现违规：1 条" in result.stdout
    else:
        row, = json.loads(result.stdout)["runs"][0]["results"]
        assert row["level"] == "warning"


def test_cli_default_identical_and_fallback_sources(tmp_path):
    path = tmp_path / "ring.json"
    board_with_ring(0.22).to_json(path)
    base = invoke("check", path, "--profile", "4layer")
    explicit = invoke("check", path, "--profile", "4layer", "--recommend-source", "serviceguide")
    assert base.returncode == explicit.returncode == 0
    assert base.stdout == explicit.stdout
    assert json.loads(base.stdout)["violations"][0]["source"] == GUIDE
    capability = invoke("check", path, "--profile", "4layer", "--recommend-source", "capability")
    assert capability.returncode == 0, capability.stderr
    assert not json.loads(capability.stdout)["violations"]
    two_layer = invoke("check", path, "--profile", "2layer", "--recommend-source", "capability")
    row, = json.loads(two_layer.stdout)["violations"]
    assert row["threshold_mm"] == 0.25 and row["source"] == GUIDE


def test_unrelated_violations_keep_their_own_source():
    board = board_with_ring(0.19)
    board.tracks = [Track(0.08, 1, "N", [(5, 0), (8, 0)])]
    with recommendation_policy("capability"):
        rows = {v["rule_id"]: v for v in check(board, profile="4layer")["violations"]}
    assert rows["min_track_width"]["source"] == GUIDE
    assert rows["min_pth_annular_ring"]["source"] == CAPABILITY


@pytest.mark.parametrize("output", ["json", "text"])
def test_cli_rules_displays_both_sources(output):
    result = invoke("rules", "--profile", "4layer", "--recommend-source", "capability", "--format", output)
    assert result.returncode == 0, result.stderr
    assert GUIDE in result.stdout and CAPABILITY in result.stdout
    if output == "json":
        row = next(r for r in json.loads(result.stdout)["rules"] if r["id"] == "min_pth_annular_ring")
        assert row["threshold_mm"] == 0.2 and row["source_url"] == CAPABILITY
        assert "serviceguide" in row["note"] and "capability" in row["note"]
    else:
        assert "多层推荐0.20" in result.stdout and "通用推荐0.25" in result.stdout


def test_cli_fix_uses_same_recommendation_for_plan_and_verification(tmp_path):
    path = tmp_path / "ring.json"
    board_with_ring(0.22).to_json(path)
    args = ("fix", path, "--profile", "4layer", "--dry-run")
    default = invoke(*args)
    selected = invoke(*args, "--recommend-source", "capability")
    assert default.returncode == selected.returncode == 0, selected.stderr
    assert json.loads(default.stdout)["verification"]["violations_before"] == 1
    verification = json.loads(selected.stdout)["verification"]
    assert verification["violations_before"] == verification["violations_after"] == 0


def test_cli_report_uses_scoped_source_without_report_code_changes(tmp_path):
    path = tmp_path / "ring.json"
    output = tmp_path / "report.html"
    board_with_ring(0.19).to_json(path)
    result = invoke("report", path, "--profile", "4layer", "--recommend-source", "capability", "-o", output)
    assert result.returncode == 0, result.stderr
    html = output.read_text(encoding="utf-8")
    assert CAPABILITY in html and GUIDE in html
    assert "0.2000" in html or "0.2" in html


@pytest.mark.parametrize("command", ["rules", "check", "fix", "guide", "report", "agent"])
def test_cli_option_is_explicit_and_validated(command):
    result = invoke(command, "--help")
    assert result.returncode == 0
    assert "--recommend-source {serviceguide,capability}" in result.stdout
    args = [command]
    if command != "rules":
        args.append("tests/fixtures/bad_board.json")
    if command == "agent":
        args.append("check")
    if command == "report":
        args.extend(["-o", "/unused.html"])
    result = invoke(*args, "--recommend-source", "unknown")
    assert result.returncode == 2 and "invalid choice" in result.stderr
