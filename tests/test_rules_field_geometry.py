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
