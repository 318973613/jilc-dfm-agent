"""Constructed connectivity regressions, independent of downloaded samples."""

import json

import pytest

from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.parser.epru import decode_text
from dfm_agent.rules.engine import check


@pytest.mark.parametrize('neighbor', ['track', 'pad', 'via'])
def test_short_trace_copper_contact_includes_its_own_half_width(neighbor):
    board = Board(tracks=[Track(.2, 1, 'N', [(0, 0), (.3, 0)])])
    if neighbor == 'track':
        board.tracks.append(Track(.2, 1, 'N', [(-.15, -1), (-.15, 1)]))
    elif neighbor == 'pad':
        board.pads.append(Pad('N', 1, (-.6, 0), 'RECT', 1, 1))
    else:
        board.vias.append(Via(.3, 1, 'N', (-.6, 0)))
    assert not [v for v in check(board)['violations'] if v['rule_id'] == 'isolated_short_trace']
    board.tracks[0].points = [(1, 0), (1.3, 0)]
    assert [v for v in check(board)['violations'] if v['rule_id'] == 'isolated_short_trace']


def test_v3_arc_connects_short_line_and_preserves_straight_track_index():
    def line(kind, data, ident='x'):
        return json.dumps(dict(type=kind, id=ident)) + '||' + json.dumps(data) + '|'

    source = '\n'.join([
        line('DOCHEAD', dict(docType='PCB', uuid='p')),
        line('ARC', dict(netName='N', layerId=1, startX=10, startY=0, endX=20, endY=10, angle=90, width=6)),
        line('LINE', dict(netName='N', layerId=1, startX=0, startY=0, endX=10, endY=0, width=6), 'straight'),
    ])
    board, = decode_text(source, 'constructed')
    assert board.tracks[0].source_id == 'straight'
    assert len(board.arcs) == 1
    assert len(board.tracks[1].points) == 91
    assert board.tracks[1].points[0] == board.tracks[0].points[-1]
    assert not [v for v in check(board)['violations'] if v['rule_id'] == 'isolated_short_trace']


@pytest.mark.parametrize("net,layer,expected", [("B", 1, True), ("A", 1, False), ("B", 15, False)])
def test_clearance_same_net_and_other_copper_layers(net, layer, expected):
    board = Board(tracks=[
        Track(.2, 1, "A", [(0, 0), (2, 0)]),
        Track(.2, layer, net, [(0, .3), (2, .3)]),
    ])
    assert bool([v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]) == expected


def test_nominal_clearance_survives_native_coordinate_round_trip():
    # Synthetic 45-degree pair: 8 mil widths, 5 mil nominal edge gap.
    # Rounded native coordinates displace the centerline by 1.37 nm.
    scale = .0254
    offset = round(13 * 2 ** .5, 4) * scale
    board = Board(tracks=[
        Track(8 * scale, 2, "P", [(0, 0), (2, -2)]),
        Track(8 * scale, 2, "N", [(0, -offset), (2, -2-offset)]),
    ])
    assert not [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]
    board.tracks[1].points = [(0, -offset + .0001), (2, -2-offset + .0001)]
    assert [v for v in check(board)["violations"] if v["rule_id"] == "min_clearance"]


@pytest.mark.parametrize("layers,profile", [(4, "4layer"), (6, "6layer")])
def test_auto_multilayer_keeps_real_small_via_outer_diameter(layers, profile):
    board = Board(vias=[Via(.3, .4, "N", (0, 0))])
    board.parser_info = {"copper_layer_count": layers}
    report = check(board)
    assert report["profile"] == profile
    finding, = [v for v in report["violations"] if v["rule_id"] == "min_via_annular_ring"]
    assert finding["measured_mm"] == pytest.approx(.05)
    assert finding["threshold_mm"] == pytest.approx(.075)
