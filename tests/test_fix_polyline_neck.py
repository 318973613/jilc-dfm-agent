"""A route is several native LINE records; neck only its offending record."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.quantization import SCALE_MM
from dfm_agent.fix.track_neck import ACTION, neck_reason, necked
from dfm_agent.models import Board, Pad, Track
from dfm_agent.parser import parse_all
from dfm_agent.parser.eprj2 import arc_points
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer import write_applied_actions
from tests.test_fix_silk import make_source, snapshot
from tests.test_writer_epro2 import record


def route(segment=1):
    points = [(0, -2), (0, 0), (2, 0), (2, -2)]
    obstacles = [[(-.42, -1.5), (-.42, -.5)], [(.5, .42), (1.5, .42)],
                 [(2.42, -1.5), (2.42, -.5)]]
    return Board(tracks=[*[Track(.4, 1, 'A', [a, b]) for a, b in zip(points, points[1:], strict=False)],
                         Track(.2, 1, 'B', obstacles[segment])],
                 pads=[Pad('A', 1, xy, 'ROUND', .2, .2) for xy in (points[0], points[-1])])


def actions(b):
    return [a for a in plan(b)['actions'] if a['action'] == ACTION]


@pytest.mark.parametrize('segment', [0, 1, 2])
@pytest.mark.parametrize('kind', ['track', 'pad'])
def test_only_offending_native_segment_changes(segment, kind):
    b = route(segment)
    if kind == 'pad':
        a, c = b.tracks.pop().points
        b.pads.append(Pad('B', 1, tuple((x+y)/2 for x, y in zip(a, c, strict=True)), 'ROUND', .2, .2))
    original = deepcopy(b)
    proposed = actions(b)
    assert len(proposed) == 1
    assert proposed[0]['target'] == f'track:{segment}'
    fixed, result = apply_plan(b, {'actions': proposed})
    assert result['actions'][0]['status'] == 'applied'
    assert fixed.tracks[segment].width == pytest.approx(.384)
    assert check(fixed)['violations'] == []
    fixed.tracks[segment].width = .4
    assert fixed == b == original


@pytest.mark.parametrize('angle', [45, 0, 360])
def test_arc_samples_and_two_point_degenerate_arcs_stay_manual(angle):
    b = route()
    arc = dict(net='A', layer=1, start=(0, 0), end=(2, 0), angle=angle, width=.4)
    b.arcs = [arc]
    b.tracks[1].points = arc_points(arc['start'], arc['end'], angle)
    _, selected = load_rules()
    assert 'ARC' in neck_reason(b, necked(b, 1, .384), 1, selected)
    assert not any(a['target'] == 'track:1' for a in actions(b))


@pytest.mark.parametrize('obstacle', ['thin', 'pour', 'contact', 'stale'])
def test_route_keeps_existing_safety_gates(obstacle):
    b = route()
    proposed = actions(b)
    assert proposed
    if obstacle == 'thin':
        proposed[0]['after'] = .1
    elif obstacle == 'pour':
        b.pours = [dict(net='B', layer=1)]
    elif obstacle == 'contact':
        b.tracks.append(Track(.1, 1, 'A', [(1, -.245), (1, -1)]))
    else:
        b.tracks[3].points = [(.5, .3), (1.5, .3)]
    fixed, result = apply_plan(b, {'actions': proposed})
    assert result['actions'][0]['status'] == 'manual_review'
    assert fixed == b


def test_full_board_gate_still_rejects_remote_new_violation(monkeypatch):
    b = route()
    real_check = check

    def added(candidate, *args):
        report = real_check(candidate, *args)
        report['violations'].append(dict(rule_id='remote_new_rule', object='pad:0', measured_mm=0))
        return report

    monkeypatch.setattr('dfm_agent.fix.track_neck.check', added)
    proposed = plan(b)
    assert not any(a['action'] == ACTION for a in proposed['actions'])
    assert any('remote_new_rule' in a['reason'] for a in proposed['actions'])


def native_route(tmp_path, fmt):
    b = route()
    # Vias allow the same native geometry in every supported source format.
    lines = [dict(netName=t.net, layerId=t.layer, startX=t.points[0][0]/SCALE_MM,
                  startY=t.points[0][1]/SCALE_MM, endX=t.points[1][0]/SCALE_MM,
                  endY=t.points[1][1]/SCALE_MM, width=t.width/SCALE_MM) for t in b.tracks]
    vias = [dict(netName='A', centerX=x/SCALE_MM, centerY=y/SCALE_MM,
                 holeDiameter=.3/SCALE_MM, viaDiameter=.6/SCALE_MM) for x, y in [(0, -2), (2, -2)]]
    source = tmp_path/'source.epro' if fmt == 'epro' else make_source(tmp_path, fmt, 'STRING', 'height')
    rows = [['LINE', str(i), 0, v['netName'], 1, v['startX'], v['startY'], v['endX'], v['endY'], v['width']]
            for i, v in enumerate(lines)]
    rows += [['VIA', str(i), 0, 'A', 1, v['centerX'], v['centerY'], v['holeDiameter'], v['viaDiameter']]
             for i, v in enumerate(vias)]
    if fmt == 'eprj2':
        with sqlite3.connect(source) as db:
            db.execute('UPDATE documents SET dataStr=?', ('\n'.join(map(json.dumps, rows))+'\n',))
    elif fmt == 'epro':
        with zipfile.ZipFile(source, 'w') as z:
            z.writestr('project.json', '{"pcbs": {"pcb": "test"}}')
            z.writestr('PCB/pcb.epcb', '\n'.join(map(json.dumps, [['DOCTYPE', 'PCB', '1.8'], *rows]))+'\n')
    else:
        payload = record('DOCHEAD', dict(docType='PCB', uuid='pcb'))
        payload += ''.join(record('LINE', v, str(i)) for i, v in enumerate(lines))
        payload += ''.join(record('VIA', v, str(i)) for i, v in enumerate(vias))
        if fmt == 'epro2':
            with zipfile.ZipFile(source, 'w') as z:
                z.writestr('project2.json', '{"version":3}')
                z.writestr('pcb.epru', payload)
                z.writestr('opaque.bin', b'keep')
        else:
            (source/'pcb'/'pcb.epcb2').write_text(payload)
    return source


@pytest.mark.parametrize('fmt', ['eprj2', 'epro', 'epro2', 'eprj3'])
def test_writeback_preserves_other_native_segments(tmp_path, fmt):
    source = native_route(tmp_path, fmt)
    original = snapshot(source)
    b = parse_all(source)[0]
    proposed = actions(b)
    assert [a['target'] for a in proposed] == ['track:1']
    _, verification = apply_plan(b, {'actions': proposed})
    output = tmp_path/('fixed.'+fmt)
    write_applied_actions(source, output, [(b, {'verification': verification})])
    assert snapshot(source) == original
    after = parse_all(output)[0]
    assert after.tracks[1].width == pytest.approx(.384)
    assert check(after)['violations'] == []
    after.tracks[1].width = b.tracks[1].width
    assert after.to_dict() == b.to_dict()
    if fmt in ('epro', 'epro2'):
        with zipfile.ZipFile(source) as old, zipfile.ZipFile(output) as new:
            member = 'PCB/pcb.epcb' if fmt == 'epro' else 'pcb.epru'
            before_lines, after_lines = old.read(member).splitlines(), new.read(member).splitlines()
            assert [i for i, (a, c) in enumerate(zip(before_lines, after_lines, strict=True)) if a != c] == [2]
