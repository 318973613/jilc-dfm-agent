import random

from dfm_agent.models import Board, Pad, Via
from dfm_agent.rules import engine


def test_drill_spacing_grid_matches_brute_force(monkeypatch):
    rng = random.Random(20261205)
    board = Board()
    for i in range(260):
        hole = rng.uniform(0.12, 0.9)
        board.vias.append(
            Via(hole, hole + rng.uniform(0.15, 0.5), f"N{i % 4}", (rng.uniform(-1, 21), rng.uniform(-1, 21)))
        )
    for i in range(90):
        hole = rng.uniform(0.12, 0.9)
        board.pads.append(
            Pad(f"N{i % 4}", 12, (rng.uniform(-1, 21), rng.uniform(-1, 21)), hole=hole)
        )

    optimized = engine.check(board)
    assert any(v["rule_id"] in {"via_hole_spacing", "pth_hole_spacing"} for v in optimized["violations"])

    # Restore the legacy candidate set for the comparison run. The rest of
    # check() is identical, so this checks the complete ordered report.
    monkeypatch.setattr(
        engine,
        "_hole_candidate_indices",
        lambda grid, _gx, _gy: range(sum(map(len, grid.values()))),
    )
    brute_force = engine.check(board)
    assert optimized == brute_force
