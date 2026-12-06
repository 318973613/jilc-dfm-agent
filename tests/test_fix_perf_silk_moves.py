"""Silk translations retain full-check decisions without scanning copper pairs."""

import json
from collections import Counter
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.incremental import IncrementalCheck, resized
from dfm_agent.models import Board, Pad, Text, Track
from dfm_agent.rules.engine import check


def records(findings):
    return Counter(json.dumps(v, sort_keys=True) for v in findings)


@pytest.mark.parametrize('kind', ['track', 'text'])
def test_silk_translation_matches_full_engine_and_retains_global_ids(kind, monkeypatch):
    import dfm_agent.fix.incremental as incremental

    board = Board(
        tracks=[Track(.08, 1, 'A', [(2, 2), (4, 2)]),
                Track(.1, 3, 'S', [(-1, 5), (-.5, 5)]),
                Track(.1, 3, 'S', [(.5, 5), (1, 5)]),
                Track(.1, 3, 'X', [(.5, 5.1), (1, 5.1)])],
        pads=[Pad('A', 1, (4, 4), 'RECT', .5, .5)],
        texts=[Text(3, (-1, 7), 'R', .15, 1)],
        board_outline=[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]],
    )
    original = deepcopy(board)
    target = 'track:1' if kind == 'track' else 'text:0'
    candidate = resized(board, dict(action='translate_silk', target=target, after=[1.5, 0]))
    baseline = check(board)['violations']
    verifier = IncrementalCheck(board)
    sizes = []
    engine = incremental.check

    def measured(local, *args):
        sizes.append([t.layer for t in local.tracks])
        return engine(local, *args)

    monkeypatch.setattr(incremental, 'check', measured)
    assert records(verifier.recheck_silk_move(candidate, baseline, target)) == records(check(candidate)['violations'])
    assert sizes and all(1 not in layers for layers in sizes)
    fast_plan = plan(board)
    fast_board, fast_result = apply_plan(board, fast_plan)
    monkeypatch.setattr(IncrementalCheck, 'recheck_silk_move',
                        lambda self, candidate, current, target: check(candidate, *self.args)['violations'])
    slow_plan = plan(board)
    slow_board, slow_result = apply_plan(board, slow_plan)
    assert fast_plan == slow_plan
    assert fast_result == slow_result
    assert fast_board == slow_board
    assert board == original


def test_jog_trials_do_not_copy_unrelated_source_data():
    from dfm_agent.fix.accept_moves import moved_board
    from dfm_agent.fix.suggestions import _moved_track_view

    board = Board(tracks=[Track(.2, 1, 'A', [(0, 0), (2, 0)]),
                          Track(.2, 1, 'B', [(0, 4), (2, 4)])])
    updates = {'track:0': [(0, 0), (1, 1), (2, 0)]}
    assert _moved_track_view(board, updates) == moved_board(board, updates)

    class SourceData:
        def __deepcopy__(self, memo):
            raise AssertionError('trial must not copy unrelated parsed source data')

    board.source_data = SourceData()
    trial = _moved_track_view(board, updates)
    trial.tracks[0].points.append((3, 0))
    assert board.tracks[0].points == [(0, 0), (2, 0)]
    assert trial.tracks[1] is board.tracks[1]
