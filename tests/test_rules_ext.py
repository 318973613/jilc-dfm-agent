import random
import time

from dfm_agent.models import Board, Track, Via, Pad, Text
from dfm_agent.rules.engine import check


def ids(board): return {v['rule_id'] for v in check(board)['violations']}


def test_via_spacing_positive_and_negative():
    assert 'via_hole_spacing' in ids(Board(vias=[Via(.2,.4,'',(0,0)),Via(.2,.4,'',(.35,0))]))
    assert 'via_hole_spacing' not in ids(Board(vias=[Via(.2,.4,'',(0,0)),Via(.2,.4,'',(1,0))]))

def test_pad_track_clearance_positive_and_negative():
    assert 'pad_track_clearance' in ids(Board(pads=[Pad('A',1,(0,0))],tracks=[Track(.2,1,'B',[(0,.3),(2,.3)])]))
    assert 'pad_track_clearance' not in ids(Board(pads=[Pad('A',1,(0,0))],tracks=[Track(.2,1,'B',[(0,2),(2,2)])]))

def test_silkscreen_pad_overlap_positive_and_negative():
    assert 'silk_pad_overlap' in ids(Board(pads=[Pad('',1,(0,0))],texts=[Text(1,(0,0),'R1',1,1)]))
    assert 'silk_pad_overlap' not in ids(Board(pads=[Pad('',1,(0,0))],texts=[Text(1,(3,3),'R1',1,1)]))

def test_via_edge_positive_and_negative():
    outline=[[(0,0),(10,0),(10,10),(0,10),(0,0)]]
    assert 'via_board_edge' in ids(Board(vias=[Via(.2,.4,'',(0.3,5))],board_outline=outline))
    assert 'via_board_edge' not in ids(Board(vias=[Via(.2,.4,'',(2,5))],board_outline=outline))

def test_acute_angle_positive_and_negative():
    assert 'acute_trace_angle' in ids(Board(tracks=[Track(.2,1,'N',[(0,0),(1,0),(1.5,.5)])]))
    assert 'acute_trace_angle' not in ids(Board(tracks=[Track(.2,1,'N',[(0,0),(1,0),(1,1)])]))

def test_isolated_trace_positive_and_negative():
    assert 'isolated_short_trace' in ids(Board(tracks=[Track(.2,1,'N',[(0,0),(.5,0)])]))
    assert 'isolated_short_trace' not in ids(Board(tracks=[Track(.2,1,'N',[(0,0),(2,0)])]))

def test_grid_2000_track_performance():
    rng=random.Random(17)
    tracks=[Track(.15,1,str(i%2),[(i*3.,rng.random()*100),(i*3.+1,rng.random()*100)]) for i in range(2000)]
    start=time.perf_counter(); check(Board(tracks=tracks)); elapsed=time.perf_counter()-start
    assert elapsed < 3
