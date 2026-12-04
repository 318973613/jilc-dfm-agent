from pathlib import Path
from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.fix import plan, apply_plan
from dfm_agent.rules.engine import check


def test_track_widen_passes_gate():
    b=Board(tracks=[Track(.08,1,"A",[(0,0),(1,0)])])
    p=plan(b); fixed,r=apply_plan(b,p)
    assert fixed.tracks[0].width == .127
    assert r["actions"][0]["status"] == "applied"


def test_too_close_track_is_manual_review():
    b=Board(tracks=[Track(.08,1,"A",[(0,0),(1,0)]),Track(.2,1,"B",[(0,.22),(1,.22)])])
    p=plan(b)
    assert p["actions"][0]["action"] == "manual_review"


def test_via_ring_fixed_net_preserved():
    b=Board(vias=[Via(.3,.46,"VCC",(2,2))])
    fixed,r=apply_plan(b,plan(b))
    assert fixed.vias[0].diameter == .5
    assert fixed.vias[0].net == "VCC" and r["network_unchanged"]
    assert not check(fixed)["violations"]


def test_bad_fixture_has_auto_and_manual_findings():
    b=Board.from_json(Path(__file__).parent/"fixtures/bad_board.json")
    assert check(b)["violations"]
    _,r=apply_plan(b,plan(b))
    assert r["violations_after"] < r["violations_before"]
    assert any(a["status"] == "manual_review" for a in r["actions"])


def test_pth_ring_proposes_pad_resize_when_clearance_gate_passes():
    b = Board(pads=[Pad("PTH", 12, (0, 0), "RECT", .9, .9, .5)])
    action = plan(b)["actions"][0]
    assert action["action"] == "increase_pad_size"
    assert action["after"] == (.1 + .9, .1 + .9)
    fixed, result = apply_plan(b, {"actions": [action]})
    assert fixed.pads[0].width == 1.0
    assert result["actions"][0]["status"] == "applied"
    assert not check(fixed)["violations"]


def test_pth_ring_same_net_track_does_not_block_resize():
    b = Board(pads=[Pad("GND", 12, (0, 0), "ROUND", .7, .7, .6)],
              tracks=[Track(.2, 1, "GND", [(-1, 0), (1, 0)])])
    action = plan(b)["actions"][0]
    assert action["action"] == "increase_pad_size"
    fixed, result = apply_plan(b, {"actions": [action]})
    assert result["actions"][0]["status"] == "applied"
    assert fixed.pads[0].net == "GND"
    assert not [v for v in check(fixed)["violations"] if v["rule_id"] == "min_pth_annular_ring"]


def test_pth_ring_nearby_copper_fails_gate_and_keeps_manual_suggestion():
    b = Board(pads=[Pad("PTH", 1, (0, 0), "RECT", .9, .9, .5)],
              tracks=[Track(.2, 1, "OTHER", [(.8, -1), (.8, 1)])])
    action = plan(b)["actions"][0]
    assert action["action"] == "manual_review"
    assert action["suggested_action"] == "increase_pad_size"
    assert "间距闸门未通过" in action["reason"]


def test_pth_ring_with_unverified_nearby_pour_stays_manual():
    b = Board(pads=[Pad("PTH", 12, (0, 0), "RECT", .9, .9, .5)],
              pours=[{"layer": 1, "net": "OTHER", "points": [[-2, -2], [2, -2], [2, 2], [-2, 2]]}])
    assert plan(b)["actions"][0]["action"] == "manual_review"


def test_sequential_fix_gate_uses_last_accepted_geometry():
    # Each widening is safe alone; the second conflicts with the first widening.
    board = Board(tracks=[Track(.08, 1, net, [(0, y), (1, y)])
                          for net, y in [('A', 0), ('B', .24), ('C', 2)]])
    original = board.to_dict()
    fixed, result = apply_plan(board, plan(board))
    assert [a['status'] for a in result['actions']] == ['applied', 'rolled_back', 'applied']
    assert [t.width for t in fixed.tracks] == [.127, .08, .127]
    assert result['remaining_violations'] == check(fixed)['violations']
    assert result['violations_before'] == 3 and result['violations_after'] == 1
    assert board.to_dict() == original


def test_trial_limit_preserves_findings_and_defers_excess_without_changes():
    board = Board(tracks=[Track(.08, 1, str(i), [(0, i * 2), (1, i * 2)])
                          for i in range(7)])
    original = board.to_dict()
    proposed = plan(board, max_auto_actions=4)
    assert proposed['auto_trial_limit'] == 4
    assert proposed['deferred_actions'] == 3
    assert len(proposed['actions']) == len(check(board)['violations']) == 7
    assert [a['action'] for a in proposed['actions']] == ['widen_track'] * 4 + ['manual_review'] * 3
    fixed, result = apply_plan(board, proposed)
    assert [a['status'] for a in result['actions']] == ['applied'] * 4 + ['manual_review'] * 3
    assert [t.width for t in fixed.tracks] == [.127] * 4 + [.08] * 3
    assert result['remaining_violations'] == check(fixed)['violations']
    assert board.to_dict() == original


def test_application_also_limits_externally_supplied_actions():
    board = Board(tracks=[Track(.08, 1, str(i), [(0, i * 2), (1, i * 2)])
                          for i in range(7)])
    actions = [{'action': 'widen_track', 'target': f'track:{i}',
                'before': .08, 'after': .127, 'reason': 'external plan'} for i in range(7)]
    fixed, result = apply_plan(board, {'actions': actions}, max_auto_actions=4)
    assert [a['status'] for a in result['actions']] == ['applied'] * 4 + ['manual_review'] * 3
    assert [t.width for t in fixed.tracks[4:]] == [.08] * 3


def test_small_plans_match_unbounded_trials(monkeypatch):
    import dfm_agent.fix.planner as planner
    boards = [Board.from_json(Path(__file__).parent / 'fixtures/bad_board.json'),
              Board(tracks=[Track(.08, 1, net, [(0, y), (1, y)])
                            for net, y in [('A', 0), ('B', .24), ('C', 2)]]),
              Board(vias=[Via(.3, .46, 'N', (2, 2))]),
              Board(pads=[Pad('PTH', 12, (0, 0), 'RECT', .9, .9, .5)])]
    bounded = [plan(board) for board in boards]
    monkeypatch.setattr(planner, 'MAX_AUTO_ACTIONS', 10000)
    assert bounded == [plan(board) for board in boards]
