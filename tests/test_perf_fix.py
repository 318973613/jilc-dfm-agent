"""Synthetic regression budgets and a CLI JSON equivalence comparator.

Compare field runs without adding real projects to the repository:
    python tests/test_perf_fix.py BEFORE.json AFTER.json
"""

import json
import sys
from collections import Counter
from copy import deepcopy
from time import perf_counter

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.incremental import IncrementalCheck
from dfm_agent.fix.via_clearance import clearance_transaction, via_resize_reason
from dfm_agent.models import Board, CopperPolygon, Pad, Text, Track, Via
from dfm_agent.rules.engine import check, load_rules


def _records(items):
    return Counter(json.dumps(item, sort_keys=True, ensure_ascii=False) for item in items)


def compare_outputs(before, after):
    """Compare full action records and full findings, preserving multiplicity."""
    def boards(value):
        return [entry['check'] for entry in value['pcbs']] if 'pcbs' in value else [value]

    old, new = boards(before), boards(after)
    assert len(old) == len(new)
    for a, b in zip(old, new, strict=True):
        assert _records(a['plan']['actions']) == _records(b['plan']['actions'])
        for status in ('applied', 'manual_review', 'rolled_back'):
            assert _records(x for x in a['verification']['actions'] if x['status'] == status) == _records(
                x for x in b['verification']['actions'] if x['status'] == status
            ), status
        assert _records(a['verification']['remaining_violations']) == _records(
            b['verification']['remaining_violations']
        )
        assert a['verification']['network_unchanged'] == b['verification']['network_unchanged']
        assert _records(a['writeback']['manual_actions']) == _records(b['writeback']['manual_actions'])
    return [(len(b['verification']['actions']), len(b['verification']['remaining_violations'])) for b in new]


def test_large_text_board_uses_target_checks_and_matches_full_oracle(monkeypatch):
    import dfm_agent.fix.incremental as incremental

    board = Board(
        tracks=[Track(.2, 1, str(i), [(10, 10 + i * 3), (12, 10 + i * 3)]) for i in range(2000)],
        texts=[Text(3, (20, 20 + i * 3), 'T', .2, .5) for i in range(60)],
        pads=[Pad('P', 1, (20, 20), 'RECT', .5, .5)],
        board_outline=[[(0, 0), (100, 0), (100, 6100), (0, 6100), (0, 0)]],
    )
    sizes = []
    original = incremental.check

    def measured(local, *args):
        sizes.append((len(local.tracks), len(local.texts)))
        return original(local, *args)

    monkeypatch.setattr(incremental, 'check', measured)
    start = perf_counter()
    proposed = plan(board)
    fixed, result = apply_plan(board, proposed)
    assert perf_counter() - start < 20  # Broad wall budget; call shape is the primary regression guard.
    assert len(sizes) == 120
    assert set(sizes) == {(0, 1)}
    assert _records(result['remaining_violations']) == _records(check(fixed)['violations'])
    # Audit each individual text against the full engine on a smaller board,
    # including nearby pads, outside text and cumulative width/height changes.
    small = deepcopy(board)
    small.tracks = small.tracks[:2]
    small.texts = small.texts[:4] + [Text(3, (99, 20), 'AB', .05, .5)]
    fast_plan = plan(small)
    fast_board, fast_result = apply_plan(small, fast_plan)
    monkeypatch.setattr(IncrementalCheck, 'recheck',
                        lambda self, before, candidate, current, target: check(candidate, *self.args)['violations'])
    slow_plan = plan(small)
    slow_board, slow_result = apply_plan(small, slow_plan)
    assert fast_plan == slow_plan
    assert fast_result == slow_result
    assert fast_board.to_dict() == slow_board.to_dict()


def test_many_vias_and_fills_cache_geometry_and_skip_distant_segments(monkeypatch):
    import dfm_agent.rules.engine as engine

    board = Board(
        vias=[Via(.3, .5, 'A', (i * 2, 0)) for i in range(120)],
        copper_polygons=[CopperPolygon('B', 1, [[(i, 100), (i + .5, 100), (i + .5, 101), (i, 100)]])
                         for i in range(1000)],
    )
    selected = load_rules()[1]
    calls = []
    # Count cache misses that build geometry, not calls to the cached accessor.
    original = engine._copper_rings

    def measured(value):
        calls.append(value)
        return original(value)

    monkeypatch.setattr(engine, '_copper_rings', measured)

    @clearance_transaction
    def run():
        for i in range(len(board.vias)):
            assert via_resize_reason(board, i, .6, selected) is None

    start = perf_counter()
    run()
    assert perf_counter() - start < 5
    assert len(calls) == 1000
    assert Counter(map(id, calls)) == Counter(id(poly.rings) for poly in board.copper_polygons)
    # A later caller edit must be observed by a fresh transaction.
    board.copper_polygons[0].rings[:] = [[(-1, -.1), (1, -.1), (1, .1), (-1, -.1)]]
    assert clearance_transaction(lambda: via_resize_reason(board, 0, .6, selected))() is not None
    assert len(calls) == 1001
    assert calls[-1] is board.copper_polygons[0].rings


def test_spatial_context_matches_scan_after_cumulative_growth(monkeypatch):
    board = Board(
        tracks=[Track(.08, 1, str(i), [(i * 5, 0), (i * 5 + .5, 0)]) for i in range(100)],
        vias=[Via(.3, .4, str(i), (i * 5 + .8, 0)) for i in range(100)],
    )
    proposed = plan(board)
    fast_board, fast = apply_plan(board, proposed)

    def scanned(self, box, margin):
        from dfm_agent.fix.incremental import _near

        return {key for key, bounds in self.boxes.items() if _near(box, bounds, margin)}

    monkeypatch.setattr(IncrementalCheck, 'nearby', scanned)
    slow_plan = plan(board)
    slow_board, slow = apply_plan(board, slow_plan)
    assert proposed == slow_plan
    assert fast == slow
    assert fast_board.to_dict() == slow_board.to_dict()


if __name__ == '__main__':
    with open(sys.argv[1]) as first, open(sys.argv[2]) as second:
        print('identical (actions, remaining findings):', compare_outputs(json.load(first), json.load(second)))

