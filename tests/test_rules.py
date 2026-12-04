import pytest
from dfm_agent.rules.engine import check
from tests.fixtures.boards import width_board, ring_board, clearance_board


def test_track_width_flags_below_threshold_but_accepts_exact():
    violations=check(width_board())["violations"]
    assert [v["rule_id"] for v in violations]==["min_track_width"]


def test_via_annular_ring_insufficient():
    assert any(v["rule_id"]=="min_via_annular_ring" for v in check(ring_board())["violations"])


def test_clearance_different_nets_only():
    violations=[v for v in check(clearance_board())["violations"] if v["rule_id"]=="min_clearance"]
    assert len(violations)==1
    assert violations[0]["measured_mm"]==pytest.approx(.05)
