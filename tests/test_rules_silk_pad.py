import pytest

from dfm_agent.models import Board, Pad, Text
from dfm_agent.rules.engine import check


def silk_pad_findings(board):
    return [v for v in check(board)["violations"] if v["rule_id"] == "silk_pad_overlap"]


def test_silk_text_near_pad_reports_warning_with_structured_evidence():
    board = Board(
        pads=[Pad("", 1, (0, 0), "RECT", 1, 1)],
        texts=[Text(3, (0.7, 0), "R1", 0.2, 1)],
    )

    findings = silk_pad_findings(board)

    assert len(findings) == 1
    finding = findings[0]
    assert finding["severity"] == "warning"
    assert finding["object"] == "text:0/pad:0"
    assert finding["measured_mm"] == pytest.approx(0.1)
    assert finding["threshold_mm"] == pytest.approx(0.15)
    assert finding["location"] == (0.7, 0)
    assert finding["source"] == "https://www.jlc.com/portal/1/serviceGuide"
    assert "approximation" in finding


def test_silk_pad_threshold_boundary_and_below_boundary():
    pad = Pad("", 1, (0, 0), "RECT", 1, 1)

    at_limit = Board(pads=[pad], texts=[Text(3, (0.75, 0), "R1", 0.2, 1)])
    below_limit = Board(pads=[pad], texts=[Text(3, (0.749, 0), "R1", 0.2, 1)])

    assert silk_pad_findings(at_limit) == []
    finding = silk_pad_findings(below_limit)[0]
    assert finding["measured_mm"] == pytest.approx(0.149)


@pytest.mark.parametrize(
    "silk_layer,pad_layer",
    [(3, 1), (4, 2)],
)
def test_top_and_bottom_silk_match_the_corresponding_outer_pad(silk_layer, pad_layer):
    board = Board(
        pads=[Pad("", pad_layer, (0, 0), "RECT", 1, 1)],
        texts=[Text(silk_layer, (0, 0), "R1", 0.2, 1)],
    )

    findings = silk_pad_findings(board)

    assert [finding["object"] for finding in findings] == ["text:0/pad:0"]


def test_opposite_side_and_non_silkscreen_text_do_not_match_pads():
    board = Board(
        pads=[Pad("", 1, (0, 0), "RECT", 1, 1)],
        texts=[Text(4, (0, 0), "bottom", 0.2, 1), Text(1, (0, 0), "copper", 0.2, 1)],
    )

    assert silk_pad_findings(board) == []


def test_multilayer_pad_matches_both_silkscreen_sides():
    board = Board(
        pads=[Pad("", 12, (0, 0), "RECT", 1, 1)],
        texts=[Text(3, (0, 0), "top", 0.2, 1), Text(4, (0, 0), "bottom", 0.2, 1)],
    )

    assert [finding["object"] for finding in silk_pad_findings(board)] == ["text:0/pad:0", "text:1/pad:0"]


def test_text_without_known_dimensions_is_skipped():
    board = Board(pads=[Pad("", 1, (0, 0), "RECT", 1, 1)], texts=[Text(3, (0, 0), "R1")])

    assert silk_pad_findings(board) == []
