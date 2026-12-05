"""Via drill repairs must pass cumulative and reparsed geometry gates."""

import json
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.quantization import written_mm
from dfm_agent.fix.via_hole import ACTION
from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions
from tests.test_fix_silk import make_source, snapshot
from tests.test_writer_epro2 import record


def board(hole=.2, diameter=.45):
    return Board(vias=[Via(hole, diameter, 'A', (0, 0))],
                 board_outline=[[(-5, -5), (5, -5), (5, 5), (-5, 5), (-5, -5)]])


def action(proposed):
    return next(a for a in proposed['actions'] if a['rule_id'] == 'min_via_hole' and a['target'] == 'via:0')


@pytest.mark.parametrize('hole', [.1, .2])
def test_safe_hole_and_ring(hole):
    source = board(hole)
    original = deepcopy(source.to_dict())
    proposal = plan(source)
    trial = action(proposal)
    assert trial['action'] == ACTION
    assert trial['after'] == pytest.approx({'hole': .3, 'diameter': .5})
    fixed, result = apply_plan(source, proposal)
    assert next(a for a in result['actions'] if a['action'] == ACTION)['status'] == 'applied'
    assert fixed.vias[0].hole == pytest.approx(.3)
    assert fixed.vias[0].diameter >= .5 - 1e-12
    assert not any(v['rule_id'] == 'min_via_hole' for v in check(fixed)['violations'])
    assert source.to_dict() == original


@pytest.mark.parametrize('obstacle,reason', [
    ('via', 'via_hole_spacing'), ('pad', 'pth_hole_spacing'), ('track', 'net X'),
    ('edge', '板边'), ('drill', 'drill_to_board_edge'), ('outline', '板框'), ('pour', '缓存'),
])
def test_unsafe_is_manual(obstacle, reason):
    source = board()
    if obstacle == 'via':
        source.vias.append(Via(.2, .4, 'A', (.48, 0)))
    elif obstacle == 'pad':
        source.pads.append(Pad('A', 12, (.65, 0), 'ROUND', .5, .5, .2))
    elif obstacle == 'track':
        source.tracks.append(Track(.1, 15, 'X', [(-1, .41), (1, .41)]))
    elif obstacle in ('edge', 'drill'):
        distance = .54 if obstacle == 'edge' else .42
        source.board_outline = [[(-5, -distance), (5, -distance), (5, 5), (-5, 5), (-5, -distance)]]
    elif obstacle == 'outline':
        source.board_outline = []
    else:
        source.pours = [{'net': 'X', 'layer': 1}]
    trial = action(plan(source))
    assert trial['action'] == 'manual_review'
    assert reason in trial['reason']


def test_large_outer_diameter_stays_and_limit_filter():
    source = board(diameter=.8)
    assert action(plan(source))['after']['diameter'] == .8
    assert action(plan(source, tier='limit'))['action'] == 'manual_review'


def test_cumulative_holes_reject_second():
    source = board(diameter=.6)
    source.vias.append(Via(.2, .6, 'A', (.53, 0)))
    proposal = plan(source)
    assert all(a['action'] == ACTION for a in proposal['actions'])
    fixed, result = apply_plan(source, proposal)
    assert [a['status'] for a in result['actions']] == ['applied', 'manual_review']
    assert 'via_hole_spacing' in result['actions'][1]['reason']
    assert [v.hole for v in fixed.vias] == pytest.approx([.3, .2])


def test_external_unsafe_action_and_invalid_sizes():
    source = board()
    source.vias.append(Via(.2, .4, 'A', (.48, 0)))
    proposal = {'actions': [dict(action=ACTION, target='via:0', after={'hole': .3, 'diameter': .5})]}
    fixed, result = apply_plan(source, proposal)
    assert fixed.vias[0].hole == .2
    assert result['actions'][0]['status'] == 'manual_review'
    proposal['actions'][0]['after']['hole'] = float('nan')
    fixed, result = apply_plan(source, proposal)
    assert result['actions'][0]['status'] != 'applied'


def native_source(tmp_path, fmt, outline=False):
    corners = [(-200, -200), (200, -200), (200, 200), (-200, 200), (-200, -200)]
    source = make_source(tmp_path, fmt, 'ATTR', 'height')
    if fmt == 'eprj2':
        import sqlite3
        with sqlite3.connect(source) as db:
            rows = [['VIA', 'v', 0, 'A', 1, 0, 0, .2/.0254, .45/.0254]]
            if outline:
                rows.extend(['LINE', f'e{i}', 0, '', 11, *a, *b, 0]
                            for i, (a, b) in enumerate(zip(corners, corners[1:], strict=False)))
            db.execute('UPDATE documents SET dataStr=?', ('\n'.join(map(json.dumps, rows))+'\n',))
    else:
        payload = record('DOCHEAD', dict(docType='PCB', uuid='pcb')) + record(
            'VIA', dict(netName='A', centerX=0, centerY=0, holeDiameter=.2/.0254, viaDiameter=.45/.0254), 'v')
        if outline:
            payload += ''.join(record('LINE', dict(layerId=11, startX=a[0], startY=a[1],
                                                  endX=b[0], endY=b[1], width=0), f'e{i}')
                               for i, (a, b) in enumerate(zip(corners, corners[1:], strict=False)))
        if fmt == 'epro2':
            with zipfile.ZipFile(source, 'w') as z:
                z.writestr('project2.json', '{"version":3}')
                z.writestr('pcb.epru', payload)
        else:
            (source/'pcb'/'pcb.epcb2').write_text(payload)
    return source


@pytest.mark.parametrize('fmt', ['eprj2', 'eprj3', 'epro2'])
def test_writeback_reparse_and_source_unchanged(tmp_path, fmt):
    source = native_source(tmp_path, fmt)
    original = snapshot(source)
    parsed = parse_all(source)[0]
    # Explicit external action: native fixture has no outline, so writeback must
    # reject the missing proof rather than trusting a forged applied status.
    trial = dict(action=ACTION, target='via:0', after={'hole': written_mm(.3), 'diameter': written_mm(.5)},
                 status='applied')
    result = {'verification': {'actions': [trial]}}
    output = tmp_path / ('fixed.'+fmt)
    with pytest.raises(ValueError, match='板框'):
        write_applied_actions(source, output, [(parsed, result)])
    assert not output.exists()
    assert snapshot(source) == original
    assert trial['status'] == 'manual_review'


def test_quantization_native():
    source = board()
    source.pcb_index = 1
    trial = action(plan(source))
    assert trial['after'] == {k: written_mm(v) for k, v in trial['after'].items()}


@pytest.mark.parametrize('fmt', ['eprj2', 'eprj3', 'epro2'])
def test_safe_writeback_dimensions(tmp_path, fmt):
    source = native_source(tmp_path, fmt, outline=True)
    original = snapshot(source)
    parsed = parse_all(source)[0]
    trial = dict(action=ACTION, target='via:0', after={'hole': .3, 'diameter': .5}, status='applied')
    result = {'verification': {'actions': [trial]}}
    output = tmp_path / ('fixed.'+fmt)
    write_applied_actions(source, output, [(parsed, result)])
    via = parse_all(output)[0].vias[0]
    assert (via.hole, via.diameter) == pytest.approx((written_mm(.3), written_mm(.5)))
    assert result['verification']['violations_after'] == 0
    assert snapshot(source) == original


def test_missing_ring_rule_is_manual(tmp_path):
    rules = tmp_path / 'rules.json'
    rules.write_text(json.dumps({'rules': [dict(id='min_via_hole', kind='via_hole', threshold_mm=.3,
                                               severity='warning', layers=[2, 4, 6], copper='any',
                                               source_url='test')]}))
    trial = action(plan(board(), rules_path=rules))
    assert trial['action'] == 'manual_review'
    assert '缺少' in trial['reason']


def test_ring_target_uses_actual_hole_and_profile():
    source = board(.1, .3)
    trial = action(plan(source, profile='4layer'))
    assert trial['after'] == pytest.approx({'hole': .2, 'diameter': .45})


@pytest.mark.parametrize('fmt', ['eprj2', 'eprj3', 'epro2'])
def test_writer_rejects_insufficient_ring(tmp_path, fmt):
    source = native_source(tmp_path, fmt, outline=True)
    parsed = parse_all(source)[0]
    trial = dict(action=ACTION, target='via:0', after={'hole': .3, 'diameter': .45}, status='applied')
    result = {'verification': {'actions': [trial]}}
    output = tmp_path / ('fixed.'+fmt)
    with pytest.raises(ValueError, match='min_via_annular_ring'):
        write_applied_actions(source, output, [(parsed, result)])
    assert not output.exists()
    assert trial['status'] == 'manual_review'
