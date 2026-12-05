"""Field regressions: native quantization, ATTR mapping and subset publication."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.planner import manual_reason
from dfm_agent.fix.quantization import native_number, written_mm
from dfm_agent.fix.via_clearance import verify_written_vias
from dfm_agent.models import Board, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions
from tests.test_fix_silk import make_source, snapshot
from tests.test_writer_epro2 import record


@pytest.mark.parametrize('gap,safe', [(0.126998, False), (0.1270004, False), (0.1275, False), (0.1281, True)])
def test_via_quantized_clearance_keeps_one_micrometre(gap, safe):
    board = Board(
        vias=[Via(0.3, 0.46, 'A', (0, 0))],
        tracks=[Track(0.1, 1, 'X', [(-1, 0.3 + gap), (1, 0.3 + gap)])],
    )
    board.pcb_index = 1
    proposed = plan(board)
    action = next(a for a in proposed['actions'] if a['target'] == 'via:0')
    assert (action['action'] == 'increase_via_diameter') == safe
    if safe:
        assert action['after'] == float(native_number(action['after'] / .0254)) * .0254
    else:
        assert '量化安全余量' in action['reason']
    external = {'actions': [dict(action='increase_via_diameter', target='via:0', after=.5)]}
    fixed, verified = apply_plan(board, external)
    assert (verified['actions'][0]['status'] == 'applied') == safe
    assert fixed.vias[0].diameter == (written_mm(.5) if safe else .46)


def test_written_via_uses_same_auto_detected_profile():
    before = Board(
        vias=[Via(.3, .4, 'A', (0, 0))],
        tracks=[Track(.1, 1, 'X', [(-1, .39), (1, .39)])],
    )
    before.parser_info = {'copper_layer_count': 4}
    proposed = plan(before)
    fixed, verified = apply_plan(before, proposed)
    assert verified['actions'][0]['status'] == 'applied'
    # Gap .115 is valid for 4layer (.09), invalid for the default 2layer (.127).
    verify_written_vias(fixed, before, verified['actions'], None, 2, '1oz', None, 'cnc', 'standard')
    assert fixed.vias[0].diameter == pytest.approx(.45)


def with_vias(source, fmt, *, unsafe):
    """Append native copper while retaining a component-owned, visible ATTR."""
    if fmt == 'eprj2':
        with sqlite3.connect(source) as db:
            text = db.execute('SELECT dataStr FROM documents').fetchone()[0]
            attr = json.loads(text)
            attr[3] = 'component'
            rows = [
                attr,
                ['VIA', 'v', 0, 'A', 1, 1000, 0, .3/.0254, .4/.0254],
            ]
            if unsafe:
                rows.append(['LINE', 't', 0, 'X', 1, 900, .355/.0254, 1100, .355/.0254, .1/.0254])
            db.execute('UPDATE documents SET dataStr=?', ('\n'.join(map(json.dumps, rows))+'\n',))
        return
    payload = (
        record('DOCHEAD', dict(docType='FOOTPRINT', uuid='library'))
        + record('ATTR', dict(layerId=3, parentId='', key='Designator', value='LIB?', valueVisible=True,
                              x=0, y=0, fontSize=10, strokeWidth=6), 'same-attr')
        + record('DOCHEAD', dict(docType='PCB', uuid='pcb'))
        + record('ATTR', dict(layerId=3, parentId='component', key='Designator', value='R1', valueVisible=True,
                              x=100, y=100, fontSize=.4/.0254, strokeWidth=.15/.0254), 'same-attr')
        + record('VIA', dict(netName='A', centerX=1000, centerY=0, holeDiameter=.3/.0254,
                             viaDiameter=.4/.0254), 'v')
    )
    if unsafe:
        payload += record('LINE', dict(netName='X', layerId=1, startX=900, startY=.355/.0254,
                                       endX=1100, endY=.355/.0254, width=.1/.0254), 't')
    if fmt == 'epro2':
        with zipfile.ZipFile(source, 'w') as z:
            z.writestr('project2.json', '{"version":3}')
            z.writestr('pcb.epru', payload)
    else:
        (source/'pcb'/'pcb.epcb2').write_text(payload)


@pytest.mark.parametrize('fmt', ['eprj2', 'epro2', 'eprj3'])
@pytest.mark.parametrize('failure', ['clearance', 'target'])
def test_failed_item_rewrites_surviving_component_attr(tmp_path, monkeypatch, fmt, failure):
    from dfm_agent.writer import eprj2, eprj3, epro2

    source = make_source(tmp_path, fmt, 'ATTR', 'height')
    with_vias(source, fmt, unsafe=failure == 'clearance')
    original = snapshot(source)
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board, profile='4layer'), profile='4layer')
    silk = next(a for a in verification['actions'] if a['action'] == 'increase_silk_height')
    assert silk['status'] == 'applied'
    # Simulate an externally supplied applied via, or loss of its scalar edit.
    verification['actions'] = [silk, dict(action='increase_via_diameter', target='via:0',
                                         after=.45, status='applied')]
    if failure == 'target':
        writer = {'eprj2': eprj2, 'epro2': epro2, 'eprj3': eprj3}[fmt]
        real_parse = writer.parse_all

        def lose_via_edit(path):
            boards = real_parse(path)
            boards[0].vias[0].diameter = board.vias[0].diameter
            return boards

        monkeypatch.setattr(writer, 'parse_all', lose_via_edit)
    result = {'verification': verification}
    output = tmp_path / ('fixed.'+fmt)
    assert write_applied_actions(source, output, [(board, result)], profile='4layer') == output
    assert snapshot(source) == original
    after = parse_all(output)[0]
    assert after.texts[0].height == pytest.approx(1)
    assert after.vias[0].diameter == board.vias[0].diameter
    assert len(after.texts) == len(board.texts) == 1
    if fmt != 'eprj2':
        if fmt == 'epro2':
            with zipfile.ZipFile(output) as archive:
                payload = archive.read('pcb.epru').decode()
        else:
            payload = (output/'pcb'/'pcb.epcb2').read_text()
        library_attr = payload.splitlines()[1].split('||', 1)[1]
        assert json.loads(library_attr.rstrip('|'))['fontSize'] == 10
    assert not any(v['rule_id'] == 'min_silk_height' for v in check(after)['violations'])
    assert verification['actions'][1]['status'] == 'manual_review'
    rejected = result['writeback']['manual_actions']
    assert len(rejected) == 1
    assert rejected[0]['reason'].startswith('min_via_annular_ring：')
    assert ('间距未通过' if failure == 'clearance' else '未消除目标违规') in rejected[0]['reason']
    assert verification['violations_after'] == len(check(after, profile='4layer')['violations'])


@pytest.mark.parametrize('rule,detail', [
    ('min_clearance', '重新布线'), ('pad_track_clearance', '焊盘'),
    ('min_via_hole', '孔径'), ('silk_pad_overlap', '可读性'), ('keepout_violation', '禁布'),
])
def test_manual_reason_names_rule_and_action_required(rule, detail):
    assert manual_reason(rule).startswith(rule+'：')
    assert detail in manual_reason(rule)
    assert '不在安全自动修复范围' not in manual_reason(rule)


def test_actual_manual_plan_names_clearance_rule():
    board = Board(tracks=[Track(.2, 1, 'A', [(0, 0), (2, 0)]),
                          Track(.2, 1, 'B', [(0, .25), (2, .25)])])
    action = next(a for a in plan(board)['actions'] if a['rule_id'] == 'min_clearance')
    assert action['reason'].startswith('min_clearance：')
    assert '低于推荐 min_track_width' in action['reason']


def test_retry_writeback_never_exceeds_three_retries(tmp_path):
    from dfm_agent.writer.verification import _RejectedItems, retry_writeback

    calls = []
    board = Board()
    board.pcb_index, board.pcb_id = 1, 'pcb'
    result = {'verification': {'actions': [dict(action='widen_track', target=f'track:{i}', status='applied')
                                            for i in range(5)]}}
    original = deepcopy(result)

    @retry_writeback
    def failing(source, output, pairs):
        calls.append(1)
        action = next(a for a in pairs[0][1]['verification']['actions'] if a['status'] == 'applied')
        raise _RejectedItems((1, 'pcb'), [(action, 'min_track_width：写回复检未消除目标违规')])

    output = tmp_path/'never.epro2'
    with pytest.raises(ValueError, match='最多重试 3 轮'):
        failing('unused', output, [(board, result)])
    assert len(calls) == 4
    assert not output.exists()
    assert len(result['writeback']['manual_actions']) == 4
    assert original['verification']['actions'][0]['status'] == 'applied'
