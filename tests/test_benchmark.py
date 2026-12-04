"""Small, deterministic checks; never require official examples to be installed."""

import math
from copy import deepcopy

import pytest

from benchmarks.mutate import EXAMPLE_ROOT, EXAMPLES, RULES, distance, inside, mutate, outline, synthetic_board
from benchmarks.run import evaluate, markdown, score
from dfm_agent.parser.eprj2 import parse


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
