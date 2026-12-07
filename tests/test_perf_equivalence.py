"""Compare indexed topology against the original complete pair predicate."""

import math
import random
from itertools import combinations

import pytest

from dfm_agent.fix.accept_moves import linked, nodes, topology
from dfm_agent.models import Board, Pad, Track, Via


def brute_topology(board):
    return {(a, b) for (a, p), (b, q) in combinations(nodes(board).items(), 2) if linked(p, q)}


@pytest.mark.parametrize('seed', range(5))
def test_topology_preserves_ordered_pairs_and_wildcard_layers(seed):
    rng = random.Random(seed)
    board = Board()
    for _i in range(100):
        xy = tuple(rng.choice([-2e-6, -1e-6, 0, 1e-6, 2e-6, 1.]) + rng.choice([0, 1e-12]) for _ in range(2))
        net = rng.choice(['', 'A', 'B', 'a'])
        layer = rng.choice([1, 2, 12])
        board.tracks.append(Track(.2, layer, net, [xy, (xy[0] + .5, xy[1])]))
        board.pads.append(Pad(net, layer, xy, hole=rng.choice([None, .2])))
        board.vias.append(Via(.2, .5, net, xy, layer))
    assert topology(board) == brute_topology(board)


@pytest.mark.parametrize('x', [math.nan, math.inf, -math.inf, 1e300, 1e9 + 1])
def test_topology_retains_legacy_extreme_coordinate_behavior(x):
    board = Board(tracks=[Track(.2, 1, 'A', [(x, 0), (0, 0)]),
                          Track(.2, 1, 'A', [(x, 0), (1e-6, 0)])])
    assert topology(board) == brute_topology(board)


@pytest.mark.parametrize('seed', range(10))
def test_nearest_segment_matches_exhaustive_first_minimum(seed):
    from dfm_agent.rules.engine import _nearest_segment, _segment_box, _segment_distance

    rng = random.Random(seed)
    edges = [(tuple(rng.uniform(-20, 20) for _ in range(2)),
              tuple(rng.uniform(-20, 20) for _ in range(2))) for _ in range(60)]
    # Degenerate segments, repeated ties and the intersection tolerance boundary.
    edges += [((0., 0.), (0., 0.)), ((0., 0.), (1., 0.))] * 2
    boxes = [_segment_box(*edge) for edge in edges]
    for a, b in edges + [((0., 1e-13), (1., 1e-13)), ((100., 100.), (100., 100.))]:
        distances = [_segment_distance(a, b, c, d) for c, d in edges]
        expected = min(range(len(edges)), key=distances.__getitem__)
        assert _nearest_segment(a, b, edges, boxes) == (expected, distances[expected])


@pytest.mark.parametrize('seed', range(10))
def test_boundary_distance_matches_complete_cartesian_minimum(seed):
    from dfm_agent.rules.engine import _boundary_distance, _segment_box, _segment_distance

    rng = random.Random(seed)
    for count in (0, 1, 30):
        segments = [(tuple(rng.uniform(-20, 20) for _ in range(2)),
                     tuple(rng.uniform(-20, 20) for _ in range(2))) for _ in range(count)]
        for edges in ([], segments, [((0., -50.), (0., 50.))],
                      [((100., 100.), (100., 100.)), ((99., 99.), (99., 99.))]):
            expected = min((_segment_distance(a, b, c, d) for a, b in segments for c, d in edges),
                           default=math.inf)
            assert _boundary_distance(segments, edges, [_segment_box(*e) for e in edges]) == expected
