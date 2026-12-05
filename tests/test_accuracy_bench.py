import math
from collections import Counter
from copy import deepcopy

import pytest

from benchmarks.mutate import RULES, distance
from dfm_agent.rules.engine import check
from scripts import accuracy_bench as bench


def test_randomized_cases_cover_counts_ranges_boundaries_and_orientations():
    cases, rules = bench.build_cases(seed=78, n=3)
    assert len(cases) == 9 * len(RULES)
    assert Counter((c["rule_id"], c["group"], c["defective"]) for c in cases) == Counter({
        (rule, group, defective): 3
        for rule in RULES for group, defective in (("base", True), ("base", False), ("interference", True))
    })
    for case in cases:
        p = case["parameters"]
        measured, threshold = p["measured_mm"], p["threshold_mm"]
        if threshold:
            low, high = (0.5, 0.99) if case["defective"] else (1, 1.5)
            assert low <= p["ratio"] <= high
            assert measured == threshold * p["ratio"]
            if p["boundary_control"]:
                assert measured == threshold
        else:
            assert (measured < 0) == case["defective"]
        if case["rule_id"] == "min_via_annular_ring":
            via = case["board"].vias[0]
            assert threshold == (rules[case["rule_id"]]["min_diameter_mm"] - via.hole) / 2
        if case["group"] == "interference":
            assert 3 <= len(p["interference"]) <= 6
    tracks = [c for c in cases if c["rule_id"] == "min_clearance" and c["group"] == "base"]
    assert {c["parameters"]["layer"] for c in tracks} == {1, 2}
    assert any(c["parameters"]["angle_deg"] % 90 == 45 for c in tracks)
    assert any(c["parameters"]["angle_deg"] % 45 != 0 for c in tracks)
    assert len({c["board"].tracks[0].width for c in tracks}) > 1


def test_labels_agree_with_independent_constructed_geometry():
    cases, _ = bench.build_cases(seed=123, n=3)
    for case in cases:
        b, p, rule = case["board"], case["parameters"], case["rule_id"]
        expected = p["measured_mm"]
        if rule == "min_track_width":
            measured = b.tracks[0].width
        elif rule == "min_clearance":
            first, second = b.tracks[:2]
            measured = distance(first.points[0], *second.points) - (first.width + second.width)/2
        elif rule == "min_via_annular_ring":
            measured = (b.vias[0].diameter - b.vias[0].hole)/2
        elif rule == "min_pth_annular_ring":
            measured = (b.pads[0].width - b.pads[0].hole)/2
        elif rule == "via_hole_spacing":
            first, second = b.vias[:2]
            measured = math.dist(first.xy, second.xy) - (first.hole + second.hole)/2
        elif rule == "solder_mask_bridge":
            first, second = b.pads[:2]
            measured = math.dist(first.xy, second.xy) - (first.width + second.width)/2
        elif rule == "min_silk_width":
            measured = b.texts[0].width
        elif rule == "min_silk_height":
            measured = b.texts[0].height
        elif rule == "copper_to_board_edge":
            measured = distance(b.tracks[0].points[0], *b.board_outline[0][:2]) - b.tracks[0].width/2
        elif rule == "drill_to_board_edge":
            measured = distance(b.vias[0].xy, *b.board_outline[0][:2]) - b.vias[0].hole/2
        elif rule == "keepout_violation":
            # Signed local normal distance to the known top edge of the region.
            region = b.parser_info["regions"][0]["rings"][0]
            a = math.radians(p["angle_deg"])
            origin = p["origin_mm"]
            measured = -sum((region[2][i]-origin[i])*v for i, v in
                            enumerate((-math.sin(a), math.cos(a)))) - b.tracks[0].width/2
        else:
            t = b.texts[0]
            right = b.board_outline[0][1][0]
            advance = sum(1 if ord(c) > 127 else 0.6 for c in t.text)
            measured = right - (t.xy[0] + advance*t.height + t.width/2)
        assert measured == pytest.approx(expected, abs=1e-12)


def test_seed_reproduces_geometry_and_changes_with_another_seed():
    def snapshot(seed):
        cases, rules = bench.build_cases(seed=seed, n=2)
        return [(c["board"].to_dict(), getattr(c["board"], "parser_info", {}), c["parameters"])
                for c in cases], rules

    assert snapshot(9) == snapshot(9)
    assert snapshot(9) != snapshot(10)


@pytest.mark.parametrize("seed", [bench.SEED, 123])
def test_interference_objects_are_compliant_and_leave_target_geometry_intact(seed):
    cases, _ = bench.build_cases(seed=seed, n=3)
    originals = {c["id"]: c for c in cases if c["group"] == "base"}
    for case in cases:
        if case["group"] != "interference":
            continue
        base = originals[case["id"].removesuffix("/interference")]
        noise = deepcopy(case["board"])
        for kind in ("tracks", "vias", "pads", "texts"):
            target = getattr(base["board"], kind)
            assert getattr(noise, kind)[:len(target)] == target
            setattr(noise, kind, getattr(noise, kind)[len(target):])
        # Retain the outline and prohibition region: unrelated objects must
        # really be compliant, not merely ignored by the scoring code.
        assert check(noise, **bench.PROFILE)["violations"] == []


def test_scoring_counts_unannotated_alerts_as_fp_even_for_other_rules(monkeypatch):
    real_check = bench.check

    def with_extra(board, **kwargs):
        result = real_check(board, **kwargs)
        result["violations"].append(dict(rule_id="unexpected_rule", object="track:999", measured_mm=0))
        return result

    baseline = bench.evaluate(n=1)
    monkeypatch.setattr(bench, "check", with_extra)
    result = bench.evaluate(n=1)
    assert result["total"]["tp"] == baseline["total"]["tp"]
    assert result["total"]["fp"] == baseline["total"]["fp"] + 3*len(RULES)
    assert result["metrics"]["unexpected_rule"]["fp"] == 3*len(RULES)
    errors = [e for e in result["errors"] if e["rule_id"] == "unexpected_rule"]
    assert len(errors) == 3*len(RULES)
    assert all(e["geometry"]["board_outline"] and e["parameters"] for e in errors)
    assert '"rule_id": "unexpected_rule"' in bench.markdown(result)


def test_scoring_records_missing_predictions_without_hiding_failures(monkeypatch):
    monkeypatch.setattr(bench, "check", lambda *args, **kwargs: {"violations": []})
    result = bench.evaluate(n=2)
    assert result["total"] == dict(tp=0, fp=0, fn=4*len(RULES), tn=2*len(RULES), precision=None, recall=0)
    assert len(result["errors"]) == 4*len(RULES)
    assert all(e["outcome"] == "fn" for e in result["errors"])


def test_cli_small_n_writes_reproducible_metrics_and_total(tmp_path):
    output = tmp_path / "accuracy.md"
    assert bench.main(["--n", "2", "--seed", "42", "--output", str(output)]) == 0
    doc = output.read_text(encoding="utf-8")
    assert doc == bench.markdown(bench.evaluate(seed=42, n=2))
    assert "| 规则 | TP | FP | FN | TN | 精确率 | 召回率 |" in doc
    assert "| 总计 |" in doc
    assert "| interference |" in doc
    assert "误判样本（完整参数）" in doc
    assert "N=2" in doc


@pytest.mark.parametrize("n", [0, -1])
def test_reject_nonpositive_n(n, tmp_path):
    with pytest.raises(ValueError, match="n must be positive"):
        bench.build_cases(n=n)
    with pytest.raises(SystemExit):
        bench.main(["--n", str(n), "--output", str(tmp_path / "unused.md")])
    assert not (tmp_path / "unused.md").exists()
