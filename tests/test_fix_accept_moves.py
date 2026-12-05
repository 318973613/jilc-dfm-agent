"""Confirmed moves must pass geometry, topology and copy writeback gates."""

import json
import subprocess
import sys
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.accept_moves import topology
from dfm_agent.fix.quantization import coordinate_mm
from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.quickstart import _project_hash, generate_demo, generate_demo_eprj3
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions


def board():
    return Board(board_outline=[[(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]],
                 tracks=[Track(.25, 1, 'A', [(2, .2), (5, .2)]),
                         Track(.25, 1, 'B', [(10, .2), (15, .2)])])


def test_default_does_not_execute():
    b = board()
    original = deepcopy(b)
    fixed, result = apply_plan(b, plan(b))
    assert fixed == original == b
    assert result['violations_before'] == result['violations_after'] == 2
    assert all(a['status'] == 'manual_review' for a in result['actions'])


def test_accept_all():
    b = board()
    original = deepcopy(b)
    fixed, result = apply_plan(b, plan(b), accept_moves=True)
    assert result['violations_after'] == 0
    assert all(a['action'] == 'move' and a['status'] == 'applied' for a in result['actions'])
    assert not check(fixed)['violations']
    assert b == original
    assert result['network_unchanged']
    assert all(coordinate_mm(v) == v for t in fixed.tracks for p in t.points for v in p)


def test_accept_selected():
    b = board()
    fixed, result = apply_plan(b, plan(b), accept_moves='track:1')
    assert result['violations_after'] == 1
    assert fixed.tracks[0] == b.tracks[0]
    assert fixed.tracks[1] != b.tracks[1]


def test_fixed_pad_connection_rejected():
    b = board()
    b.pads.append(Pad('A', 1, (2, .2), 'RECT', .5, .5))
    fixed, result = apply_plan(b, plan(b), accept_moves=True)
    assert fixed.tracks[0] == b.tracks[0]
    assert any('连通性' in a['reason'] and a['status'] == 'manual_review' for a in result['actions'])


def test_follow_connected_track_endpoints():
    b = board()
    b.tracks.append(Track(.25, 1, 'A', [(5, .2), (7, 3)]))
    fixed, result = apply_plan(b, plan(b), accept_moves='track:0')
    assert fixed.tracks[0].points[-1] == fixed.tracks[2].points[0]
    assert fixed.tracks[2].points[-1] == (7, 3)
    assert topology(b) == topology(fixed)
    assert any(a['action'] == 'move' and a['status'] == 'applied' for a in result['actions'])


def test_new_same_net_connection_rejected():
    b = board()
    b.tracks.append(Track(.25, 1, 'A', [(2, .425), (2, 3)]))
    fixed, result = apply_plan(b, plan(b), accept_moves='track:0')
    assert fixed.tracks[0] == b.tracks[0]
    assert any('拓扑' in a['reason'] for a in result['actions'])


def test_outside_board_rejected():
    b = board()
    p = plan(b)
    p['manual_suggestions'][0]['move']['delta_mm'] = [30, 0]
    fixed, result = apply_plan(b, p, accept_moves='track:0')
    assert fixed == b
    assert any('板框' in a['reason'] for a in result['actions'])


def test_new_violation_rejected():
    b = board()
    b.tracks.append(Track(.25, 1, 'C', [(2, .8), (5, .8)]))
    p = plan(b)
    p['manual_suggestions'][0]['move']['delta_mm'] = [0, .6]
    fixed, result = apply_plan(b, p, accept_moves='track:0')
    assert fixed.tracks[0] == b.tracks[0]
    assert any('新增违规' in a['reason'] for a in result['actions'])


def test_via_follows_endpoints_with_safe_confirmed_delta():
    b = board()
    b.tracks[0].points[-1] = (5, 3)
    b.vias = [Via(.3, .5, 'A', (2, .2))]
    p = plan(b)
    suggestion = next(s for s in p['manual_suggestions'] if s['rule_id'] == 'drill_to_board_edge')
    # A deliberately conservative confirmed move, sufficient for copper too.
    suggestion['move']['delta_mm'] = [0, .5]
    fixed, result = apply_plan(b, p, accept_moves='via:0')
    assert fixed.vias[0].xy == fixed.tracks[0].points[0]
    assert fixed.vias[0].xy != b.vias[0].xy
    assert topology(fixed) == topology(b)
    assert any(a['action'] == 'move' and a['target'] == 'via:0' for a in result['actions'])


@pytest.mark.parametrize('fmt', ['eprj2', 'eprj3'])
def test_original_sha256_and_reparsed_copy(tmp_path, fmt):
    source = tmp_path / ('demo.' + fmt)
    (generate_demo if fmt == 'eprj2' else generate_demo_eprj3)(source)
    digest = _project_hash(source)
    b = parse_all(source)[0]
    _, verification = apply_plan(b, plan(b), accept_moves=True)
    result = {'verification': verification}
    output = tmp_path / ('fixed.' + fmt)
    write_applied_actions(source, output, [(b, result)])
    assert _project_hash(source) == digest
    fixed = parse_all(output)[0]
    assert len(check(b)['violations']) == 4
    assert len(check(fixed)['violations']) == verification['violations_after'] == 1
    assert topology(b) == topology(fixed)
    assert '板框' in next(a['reason'] for a in verification['actions'] if a['target'] == 'via:1')
    with pytest.raises(ValueError, match='不能与输入'):
        write_applied_actions(source, source, [(b, result)], force=True)


def test_cli_selected_and_text(tmp_path):
    source = tmp_path / 'demo.eprj2'
    generate_demo(source)
    result = subprocess.run([sys.executable, '-m', 'dfm_agent', 'fix', str(source),
                             '--accept-moves', 'track:1', '--format', 'json'],
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)['verification']['violations_after'] == 1
    text = subprocess.run([sys.executable, '-m', 'dfm_agent', 'fix', str(source),
                           '--accept-moves', '--format', 'text'], capture_output=True, text=True, check=True)
    assert '4 → 1' in text.stdout
