import pytest

from dfm_agent.models import Board, Track
from dfm_agent.rules.engine import check, load_rules

FPC_SOURCE = "https://jlcpcb.com/pcb-fabrication/flexible-pcb"


@pytest.mark.parametrize(
    "copper,minimum",
    [
        ("1oz", 4 * 0.0254),
        ("0.5oz", 3.5 * 0.0254),
        ("1/3oz", 3 * 0.0254),
        ("0.33oz", 3 * 0.0254),
    ],
)
def test_fpc_trace_width_and_clearance_limits_follow_copper(copper, minimum):
    _, rules = load_rules(process="fpc", copper=copper)
    assert {rule["kind"]: rule["threshold_mm"] for rule in rules if rule["kind"] in ("track_width", "clearance")} == {
        "track_width": pytest.approx(minimum),
        "clearance": pytest.approx(minimum),
    }
    assert all(rule["source_url"] == FPC_SOURCE for rule in rules if rule["kind"] in ("track_width", "clearance"))


def test_fpc_process_avoids_standard_board_false_positive_without_hiding_tight_clearance():
    # A 0.15 mm Top Layer pair with distinct nets has a 0.100 mm copper gap.
    board = Board(
        tracks=[
            Track(0.15, 1, "E1P", [(0, 0), (2, 0)]),
            Track(0.15, 1, "E2P", [(0, 0.25), (2, 0.25)]),
        ]
    )

    standard = check(board)
    flexible_05oz = check(board, process="fpc", copper="0.5oz")
    flexible_1oz = check(board, process="fpc", copper="1oz")
    assert any(v["rule_id"] == "min_clearance" for v in standard["violations"])
    assert not flexible_05oz["violations"]
    assert any(v["rule_id"] == "min_clearance" for v in flexible_1oz["violations"])
    finding = next(v for v in flexible_1oz["violations"] if v["rule_id"] == "min_clearance")
    assert finding["threshold_mm"] == pytest.approx(4 * 0.0254)
    assert finding["source"] == FPC_SOURCE


def test_fpc_rejects_unsupported_copper_thickness():
    with pytest.raises(ValueError, match="FPC 工艺不支持铜厚"):
        load_rules(process="fpc", copper="2oz")
