"""Small, deterministic checks; never require official examples to be installed."""

import math
from copy import deepcopy

import pytest

from benchmarks.mutate import EXAMPLE_ROOT, EXAMPLES, RULES, distance, inside, mutate, outline, synthetic_board
from benchmarks.run import evaluate, markdown, score
from dfm_agent.models import Board
from dfm_agent.parser.eprj2 import parse
from dfm_agent.rules.engine import check


@pytest.mark.parametrize("name", EXAMPLES)
def test_official_mutation_benchmark(name):
    source = EXAMPLE_ROOT / EXAMPLES[name]
    if not source.exists():
        pytest.skip(f"missing official example: {source}")
    base = parse(source)
    original = deepcopy(base.to_dict())
    board, labels = mutate(base, seed=917, n=1)
    other, other_labels = mutate(base, seed=917, n=1)
    assert board.to_dict() == other.to_dict()
    assert labels == other_labels
    assert board.parser_info == other.parser_info
    assert base.to_dict() == original
    assert len(labels) == 2 * len(RULES)
    assert len({(v["object"], v["rule_id"]) for v in labels}) == len(labels)
    assert all(v["defective"] == (v["measured_mm"] < v["threshold_mm"]) for v in labels)
    rings = outline(board)
    edges = [(a, b) for ring in rings for a, b in zip(ring, ring[1:], strict=False)]
    for track in board.tracks[len(base.tracks) :]:
        a, b = track.points
        for i in range(21):
            p = tuple(a[j] + (b[j] - a[j]) * i / 20 for j in (0, 1))
            assert inside(p, rings)
            assert min(distance(p, c, d) for c, d in edges) > track.width / 2
    for via in board.vias[len(base.vias) :]:
        assert inside(via.xy, rings)
        assert min(distance(via.xy, a, b) for a, b in edges) > via.diameter / 2
    for pad in board.pads[len(base.pads) :]:
        assert inside(pad.xy, rings)
        assert min(distance(pad.xy, a, b) for a, b in edges) > math.hypot(pad.width, pad.height) / 2
    result = evaluate(board, labels, repeats=1)
    assert result["timing"]["median_seconds"] > 0
    assert len(result["ground_truth"]) == len(RULES)
    for m in result["metrics"].values():
        assert m["tp"] + m["fn"] == 1
        assert m["tn"] + m["fp"] == 1
        for field in ("precision", "recall", "f1"):
            assert m[field] is None or 0 <= m[field] <= 1
    for repair in result["repair"].values():
        assert repair["eligible"] == 1
        assert 0 <= repair["passed"] <= repair["applied"] <= repair["eligible"]
    assert isinstance(result["out_of_scope_violations"], list)
    assert result["network_unchanged"]


@pytest.mark.parametrize("cached", [False, True])
def test_new_mutations_geometry_controls_and_native_cache(cached):
    base = Board(board_outline=[[(0, 0), (80, 0), (80, 80), (0, 80), (0, 0)]])
    base.parser_info = dict(
        regions=[],
        keepout_objects=[
            dict(
                id="original",
                kind="TRACK",
                layer=1,
                points=[(1, 1), (2, 1)],
                radius=0.1,
            )
        ]
        if cached
        else [],
    )
    original_info = deepcopy(base.parser_info)
    board, labels = mutate(base, seed=20261204, n=2)
    assert base.parser_info == original_info
    if cached:
        assert board.parser_info["keepout_objects"][0] == original_info["keepout_objects"][0]
    predictions = check(board)["violations"]
    result = score(labels, predictions)
    for rule in ("keepout_violation", "solder_mask_bridge", "silk_outside_board"):
        assert result[rule] == dict(tp=2, fp=0, fn=0, tn=2, precision=1, recall=1, f1=1)
    keepouts = [v for v in labels if v["rule_id"] == "keepout_violation"]
    assert {v["object_id"].split(":")[0] for v in keepouts} == {"track", "via"}
    regions = {r["id"]: r for r in board.parser_info["regions"]}
    for v in keepouts:
        kind, index = v["object_id"].split(":")
        obj = getattr(board, "tracks" if kind == "track" else "vias")[int(index)]
        points = obj.points if kind == "track" else [obj.xy]
        ring = regions[v["region_id"]]["rings"]
        assert all(inside(p, ring) == v["defective"] for p in points)
        assert (v["measured_mm"] < 0) == v["defective"]
    for v in labels:
        if v["rule_id"] == "solder_mask_bridge":
            a, b = [board.pads[int(p.split(":")[1])] for p in v["object"].split("/")]
            assert a.net != b.net and a.layer == b.layer and not a.hole and not b.hole
            assert b.xy[0] - a.xy[0] - (a.width + b.width) / 2 == pytest.approx(v["measured_mm"])
        elif v["rule_id"] == "silk_outside_board":
            x0, y0, x1, y1 = v["bbox_mm"]
            assert all(inside(p, outline(base)) != v["defective"] for p in [(x0, y0), (x1, y1)])
            assert (x0 > 80) == v["defective"]


def test_score_uses_object_and_rule_and_valid_controls():
    labels = [
        dict(object="track:1/track:2", rule_id="min_clearance", defective=True),
        dict(object="track:3/track:4", rule_id="min_clearance", defective=False),
        dict(object="track:5", rule_id="min_track_width", defective=True),
    ]
    predictions = [
        dict(object="track:2/track:1", rule_id="min_clearance"),
        dict(object="track:3/track:4", rule_id="min_clearance"),
        dict(object="track:5", rule_id="copper_to_board_edge"),
        dict(object="track:999", rule_id="min_clearance"),
    ]
    result = score(labels, predictions)
    assert result["min_clearance"] == dict(tp=1, fp=1, fn=0, tn=0, precision=0.5, recall=1.0, f1=2 / 3)
    assert result["min_track_width"]["fn"] == 1
    assert result["min_track_width"]["precision"] is None


def test_drill_mutations_independent_geometry_and_scoring():
    base = Board(board_outline=[[(0, 0), (80, 0), (80, 80), (0, 80), (0, 0)]])
    board, labels = mutate(base, n=3)
    other, other_labels = mutate(base, n=3)
    assert board.to_dict() == other.to_dict() and labels == other_labels
    edges = [(a, b) for ring in outline(base) for a, b in zip(ring, ring[1:], strict=False)]
    drill_labels = [v for v in labels if v["rule_id"] in ("via_hole_spacing", "drill_to_board_edge")]
    assert len(drill_labels) == 12
    for v in drill_labels:
        holes = [board.vias[int(part.split(":")[1])] for part in v["object"].split("/")]
        assert all(h.hole == 0.3 and h.diameter == 0.5 for h in holes)
        if v["rule_id"] == "via_hole_spacing":
            a, b = holes
            assert a.net == b.net
            measured = math.dist(a.xy, b.xy) - (a.hole + b.hole) / 2
            assert v["threshold_mm"] == 0.254
        else:
            (a,) = holes
            measured = min(distance(a.xy, c, d) for c, d in edges) - a.hole / 2
            assert v["threshold_mm"] == 0.3
        assert measured == pytest.approx(v["measured_mm"])
        assert v["defective"] == (measured < v["threshold_mm"])
    predictions = check(board)["violations"]
    result = score(drill_labels, predictions)
    for rule in ("via_hole_spacing", "drill_to_board_edge"):
        assert result[rule] == dict(tp=3, fp=0, fn=0, tn=3, precision=1, recall=1, f1=1)
    # Dropped detections and false alarms must remain visible in the metrics.
    predictions = [dict(v, object="/".join(reversed(v["object"].split("/")))) for v in drill_labels]
    result = score(drill_labels, predictions)
    assert result["via_hole_spacing"]["fp"] == 3
    assert result["drill_to_board_edge"]["fp"] == 3
    assert score(drill_labels, [])["via_hole_spacing"]["fn"] == 3


def test_sparse_synthetic_performance_fixture():
    board = synthetic_board(23)
    assert len(board.tracks) == 23
    assert len({t.net for t in board.tracks}) == 23
    assert all(t.width == 0.2 and math.dist(*t.points) == pytest.approx(1.2) for t in board.tracks)
    assert not board.pads and not board.vias


def test_complete_small_result_and_document():
    from benchmarks.run import run

    for filename in EXAMPLES.values():
        if not (EXAMPLE_ROOT / filename).exists():
            pytest.skip("official examples missing")
    result = run(seed=917, n=1, repeats=1, sizes=(20,))
    assert result["schema_version"] == 1
    assert set(result["boards"]) == set(EXAMPLES)
    assert set(result["synthetic"]) == {"20"}
    assert all(len(s["sha256"]) == 64 for s in result["sources"].values())
    for m in result["aggregate"].values():
        assert m["tp"] + m["fn"] == 3
        assert m["fp"] + m["tn"] == 3
        if "repair" in m:
            assert m["repair"]["eligible"] == 3
    doc = markdown(result)
    assert "变异基准≠真实工程缺陷分布" in doc
    assert all(rule in doc for rule in RULES)
