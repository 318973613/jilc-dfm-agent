"""Width-only necking must retain clearance, recommendations and copper contact."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.quantization import SCALE_MM, written_mm
from dfm_agent.fix.track_neck import ACTION, RISK, evaluate_neck, neck_reason, necked
from dfm_agent.models import Board, CopperPolygon, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer import write_applied_actions
from tests.test_fix_silk import make_source, snapshot
from tests.test_writer_epro2 import record


def board(kind='track'):
    b = Board(tracks=[Track(.4, 1, 'A', [(0, 0), (2, 0)])],
              pads=[Pad('A', 1, (x, 0), 'ROUND', .2, .2) for x in (0, 2)])
    if kind == 'track':
        b.tracks.append(Track(.2, 1, 'B', [(0, .42), (2, .42)]))
    else:
        b.pads.append(Pad('B', 1, (1, .42), 'RECT', .2, .2))
    return b


def neck_actions(proposal):
    return [a for a in proposal['actions'] if a['action'] == ACTION]


@pytest.mark.parametrize('kind', ['track', 'pad', 'polygon_pad'])
def test_safe_width_only(kind):
    b = board('pad' if kind == 'polygon_pad' else kind)
    if kind == 'polygon_pad':
        b.pads[-1].polygon = [(.9, .32), (1.1, .32), (1.1, .52), (.9, .52)]
    original = deepcopy(b)
    proposal = plan(b)
    action = neck_actions(proposal)[0]
    assert action['target'] == 'track:0'
    assert action['before'] == .4
    assert action['after'] == pytest.approx(.384)
    assert action['after'] == written_mm(action['after'])
    assert RISK in action['reason']
    fixed, result = apply_plan(b, proposal)
    assert any(a['status'] == 'applied' and a['action'] == ACTION for a in result['actions'])
    assert fixed.tracks[0].width == action['after']
    fixed.tracks[0].width = .4
    assert fixed == b == original
    assert result['network_unchanged']
    assert not any(v['rule_id'] in ('min_clearance', 'pad_track_clearance')
                   for v in result['remaining_violations'])


@pytest.mark.parametrize('obstacle,detail', [
    ('thin', 'min_track_width'), ('pour', '缓存'), ('unknown', '网络'),
    ('arc', 'LINE'), ('unanchored', '端点'), ('side_pad', '端点'),
    ('side_track', '断开'), ('via', 'min_track_width'), ('shape', '形状'),
    ('same_fill', '同网铺铜'), ('crossing', '正数'),
])
def test_unsafe_manual_specific_reason(obstacle, detail):
    b = board()
    if obstacle == 'thin':
        b.tracks[0].width = .14
        b.tracks[1].points = [(0, .24), (2, .24)]
    elif obstacle == 'pour':
        b.pours = [dict(net='X', layer=1)]
    elif obstacle == 'unknown':
        b.tracks[0].net = ''
    elif obstacle == 'arc':
        b.tracks[0].points.insert(1, (1, 0))
    elif obstacle == 'unanchored':
        b.pads = []
    elif obstacle == 'side_pad':
        b.pads[0].xy = (-.295, 0)
    elif obstacle == 'side_track':
        b.tracks.append(Track(.1, 1, 'A', [(1, -.245), (1, -1)]))
    elif obstacle == 'via':
        b.vias = [Via(.1, .2, 'X', (1, -.28))]
    elif obstacle == 'shape':
        b.pads.append(Pad('X', 1, (3, 3), 'CUSTOM'))
    elif obstacle == 'same_fill':
        b.copper_polygons = [CopperPolygon('A', 1, [[(5, 5), (6, 5), (6, 6), (5, 5)]])]
    else:
        b.tracks[1].points = [(1, -1), (1, 1)]
    proposal = plan(b)
    action = next(a for a in proposal['actions'] if a['rule_id'] == 'min_clearance')
    assert action['action'] == 'manual_review'
    assert detail in action['reason']


def test_overlapping_copper_has_reroute_reason():
    b = board()
    b.tracks[1].points = [(1, -.05), (1, .05)]
    action = next(a for a in plan(b)['actions'] if a['rule_id'] == 'min_clearance')
    assert action['action'] == 'manual_review'
    assert '间距为负' in action['reason']
    assert '需重新布线' in action['reason']


@pytest.mark.parametrize('width', [float('nan'), float('inf'), -.1, 0, .1, .4, .5])
def test_untrusted_action_revalidated(width):
    b = board()
    fixed, result = apply_plan(b, {'actions': [dict(action=ACTION, target='track:0', after=width)]})
    assert result['actions'][0]['status'] != 'applied'
    assert fixed == b


def test_stale_plan_and_limit_and_budget():
    b = board()
    proposal = plan(b)
    assert not neck_actions(plan(b, tier='limit'))
    assert not neck_actions(plan(b, max_auto_actions=0))
    b.pours = [dict(net='X', layer=1)]
    fixed, result = apply_plan(b, proposal)
    assert fixed == b
    assert result['actions'][0]['status'] == 'manual_review'
    assert '缓存' in result['actions'][0]['reason']


def test_contact_with_via_and_rotated_pad():
    b = board()
    b.pads = [Pad('A', 1, (0, 0), 'RECT', .2, .3, rotation_degrees=45)]
    b.vias = [Via(.1, .2, 'A', (2, 0))]
    assert neck_actions(plan(b))


def test_other_layer_copper_does_not_block():
    b = board()
    b.vias = [Via(.1, 1, 'X', (1, 0), layer=2)]
    assert neck_actions(plan(b))


def native_source(tmp_path, fmt):
    source = (tmp_path/'source.epro' if fmt == 'epro'
              else make_source(tmp_path, fmt, 'STRING', 'height'))
    # Vias anchor the candidate without needing format-specific pad records.
    lines = [dict(netName='A', layerId=1, startX=0, startY=0, endX=2/SCALE_MM, endY=0,
                  width=.4/SCALE_MM),
             dict(netName='B', layerId=1, startX=0, startY=.42/SCALE_MM, endX=2/SCALE_MM,
                  endY=.42/SCALE_MM, width=.2/SCALE_MM)]
    vias = [dict(netName='A', centerX=x/SCALE_MM, centerY=0,
                 holeDiameter=.1/SCALE_MM, viaDiameter=.2/SCALE_MM) for x in (0, 2)]
    if fmt in ('eprj2', 'epro'):
        rows = [['LINE', str(i), 0, v['netName'], 1, v['startX'], v['startY'], v['endX'], v['endY'], v['width']]
                for i, v in enumerate(lines)]
        rows += [['VIA', str(i), 0, 'A', 1, v['centerX'], 0, v['holeDiameter'], v['viaDiameter']]
                 for i, v in enumerate(vias)]
        if fmt == 'epro':
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('project.json', '{"pcbs": {"pcb": "test"}}')
                archive.writestr('PCB/pcb.epcb', '\n'.join(map(json.dumps,
                                 [['DOCTYPE', 'PCB', '1.8'], ['HEAD', {'title': 'test'}], *rows]))+'\n')
        else:
            with sqlite3.connect(source) as db:
                db.execute('UPDATE documents SET dataStr=?', ('\n'.join(map(json.dumps, rows))+'\n',))
    else:
        payload = record('DOCHEAD', dict(docType='PCB', uuid='pcb'))
        payload += ''.join(record('LINE', v, str(i)) for i, v in enumerate(lines))
        payload += ''.join(record('VIA', v, str(i)) for i, v in enumerate(vias))
        if fmt == 'epro2':
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('project2.json', '{"version":3}')
                archive.writestr('pcb.epru', payload)
                archive.writestr('opaque.bin', b'keep')
        else:
            (source/'pcb'/'pcb.epcb2').write_text(payload)
    return source


@pytest.mark.parametrize('fmt', ['eprj2', 'epro2', 'eprj3', 'epro'])
def test_writeback_width_only_and_reparse(tmp_path, fmt):
    source = native_source(tmp_path, fmt)
    original = snapshot(source)
    b = parse_all(source)[0]
    proposal = {'actions': neck_actions(plan(b))}
    assert proposal['actions']
    _, result = apply_plan(b, proposal)
    output = tmp_path / ('fixed.'+fmt)
    write_applied_actions(source, output, [(b, {'verification': result})])
    assert snapshot(source) == original
    after = parse_all(output)[0]
    _, selected = load_rules()
    assert neck_reason(b, after, 0, selected) is None
    assert after.tracks[0].width == pytest.approx(.384)
    after.tracks[0].width = b.tracks[0].width
    assert after.to_dict() == b.to_dict()
    if fmt == 'epro2':
        with zipfile.ZipFile(source) as a, zipfile.ZipFile(output) as z:
            assert a.read('opaque.bin') == z.read('opaque.bin')
            old, new = a.read('pcb.epru').splitlines(), z.read('pcb.epru').splitlines()
            assert [i for i, (x, y) in enumerate(zip(old, new, strict=True)) if x != y] == [1]


def test_writer_rejects_forged_applied_width(tmp_path):
    source = native_source(tmp_path, 'epro2')
    b = parse_all(source)[0]
    output = tmp_path/'rejected.epro2'
    trial = dict(action=ACTION, target='track:0', after=.1, status='applied')
    with pytest.raises(ValueError, match='min_track_width'):
        write_applied_actions(source, output, [(b, {'verification': {'actions': [trial]}})])
    assert not output.exists()


def test_independent_full_check_and_missing_rules():
    b = board()
    _, selected = load_rules()
    action = dict(action=ACTION, target='track:0', after=.384)
    candidate, after, reason = evaluate_neck(b, action, selected, (None, 2, '1oz', '2layer', 'cnc', 'standard'),
                                             check(b)['violations'])
    assert reason is None
    assert after == check(candidate)['violations']
    assert '缺少' in neck_reason(b, necked(b, 0, .384), 0, [])


@pytest.mark.parametrize('offset,accepted', [(0, False), (.00001, True)])
def test_recommendation_quantization_boundary(offset, accepted):
    b = board()
    # The native token must itself stay at or above the recommendation.
    b.tracks[1].points = [(0, (.127 + offset)/2 + .1 + .128),
                          (2, (.127 + offset)/2 + .1 + .128)]
    assert bool(neck_actions(plan(b))) is accepted


def test_limit_mode_allows_below_limit_neck():
    b = board()
    b.tracks[0].width = .5
    proposal = plan(b, tier='limit')
    assert neck_actions(proposal)
    _, result = apply_plan(b, {'actions': neck_actions(proposal)}, tier='limit')
    assert result['actions'][0]['status'] == 'applied'


def test_second_track_can_be_chosen():
    b = board()
    b.tracks.reverse()
    assert neck_actions(plan(b))[0]['target'] == 'track:1'


def test_full_board_gate_rejects_new_rule(monkeypatch):
    b = board()
    real_check = check

    def added_rule(candidate, *args):
        report = real_check(candidate, *args)
        report['violations'].append(dict(rule_id='synthetic_remote', object='pad:0', measured_mm=0))
        return report

    monkeypatch.setattr('dfm_agent.fix.track_neck.check', added_rule)
    proposal = plan(b)
    assert not neck_actions(proposal)
    assert 'synthetic_remote' in proposal['actions'][0]['reason']


def test_writer_rejects_remaining_gap_even_without_new_findings(tmp_path):
    source = native_source(tmp_path, 'epro2')
    b = parse_all(source)[0]
    output = tmp_path/'rejected-gap.epro2'
    trial = dict(action=ACTION, target='track:0', after=.395, status='applied')
    with pytest.raises(ValueError, match='min_clearance：写回复检未消除目标违规：track:0 / min_clearance'):
        write_applied_actions(source, output, [(b, {'verification': {'actions': [trial]}})])
    assert not output.exists()
