"""Legacy silk actions and cached retries preserve the rule being repaired."""

import json
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.silk_move import evaluate_text_move, propose_text_move
from dfm_agent.rules.engine import check, load_rules
from tests.test_fix_silk_move import OPTIONS, fixture_board
from tests.test_silk_edge_move import edge_board
from tests.test_text_height_move import board_fixture


@pytest.mark.parametrize('factory,rule', [
    (fixture_board, 'silk_pad_overlap'),
    (edge_board, 'silk_on_board_edge'),
    (board_fixture, 'min_silk_height'),
])
@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('cached', [False, True])
def test_apply_legacy_and_cached_retry(factory, rule, legacy, cached):
    board = factory()
    original = deepcopy(board)
    fix_plan = plan(board)
    action = next(a for a in fix_plan['actions'] if a['rule_id'] == rule)
    fix_plan['actions'] = [action]
    if legacy:
        action.pop('rule_id')
    if cached:
        # The cached report remains valid while the action requires replanning.
        # This exercises the retry entrance that used to omit finding.rule_id.
        action['origin'] = [-999, -999]
    else:
        fix_plan = json.loads(json.dumps(fix_plan))
    fixed, result = apply_plan(board, fix_plan)
    applied = result['actions'][0]
    assert applied['status'] == 'applied', applied
    if cached:
        expected = 'silk_pad_overlap' if legacy and rule != 'min_silk_height' else rule
        assert applied['rule_id'] == expected
    assert not check(fixed)['violations']
    assert result['remaining_violations'] == check(fixed)['violations']
    assert board == original


def test_proposer_accepts_old_finding_without_rule_id():
    board = fixture_board()
    action = propose_text_move(board, {'object': 'text:0/pad:0'}, load_rules()[1],
                               OPTIONS, check(board)['violations'])
    assert action['action'] == 'move_silk_text'
    assert action['rule_id'] == 'silk_pad_overlap'
    fixed, result = apply_plan(board, {'actions': [action]})
    assert result['actions'][0]['status'] == 'applied'
    assert not check(fixed)['violations']


def test_edge_target_rule_is_checked_even_when_geometry_gate_passes(monkeypatch):
    board = edge_board()
    baseline = check(board)['violations']
    action = next(a for a in plan(board)['actions'] if a['rule_id'] == 'silk_on_board_edge')
    # Isolate the target-rule check from geometry gates and new-violation checks:
    # an unchanged baseline finding must still reject the proposed edge repair.
    monkeypatch.setattr('dfm_agent.rules.engine.check', lambda *args: {'violations': baseline})
    _, _, reason = evaluate_text_move(board, action, load_rules()[1], OPTIONS, baseline)
    assert reason == '目标 silk_on_board_edge 未消除'


def test_stroke_resize_invalidates_cached_edge_move_and_replans_target_rule():
    board = edge_board()
    board.texts[0].width = .08
    fix_plan = plan(board)
    action = next(a for a in fix_plan['actions'] if a['action'] == 'move_silk_text')
    original_delta = action['after'].copy()
    fixed, result = apply_plan(board, fix_plan)
    moved = next(a for a in result['actions'] if a['action'] == 'move_silk_text')
    assert all(a['status'] == 'applied' for a in result['actions']), result
    assert moved['after'] != original_delta  # New stroke needs a larger inset.
    assert moved['rule_id'] == 'silk_on_board_edge'
    assert fixed.texts[0].width == .15
    assert result['remaining_violations'] == check(fixed)['violations'] == []
    assert board.texts[0].width == .08
