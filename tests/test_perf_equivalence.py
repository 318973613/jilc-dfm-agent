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
