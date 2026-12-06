"""Atomic height/short-move repair, transformed envelopes and native round trips."""

import json
import math
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.incremental import resized
from dfm_agent.fix.planner import new_violations
from dfm_agent.fix.silk_move import (
    HEIGHT_MOVE_ACTION,
    evaluate_height_move,
    move_candidates,
    resize_text,
    text_move_reason,
)
from dfm_agent.models import Board, Pad, Text
from dfm_agent.parser import parse_all
from dfm_agent.parser.eprj2 import _text_bbox_mm
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer import write_applied_actions
from dfm_agent.writer.verification import _RejectedItems, validate_written
from tests.test_fix_silk import snapshot
from tests.test_writer_epro2 import record

OPTIONS = (None, 2, '1oz', '2layer', 'cnc', 'standard')


def board_fixture():
    text = Text(3, (2.54, 11.557), 'H2', .15, .8)
    text.bbox_mm = _text_bbox_mm(*text.xy, text.text, text.height, text.width)
    return Board(texts=[text], board_outline=[[(0, 0), (12.7, 0), (12.7, 12.7), (0, 12.7), (0, 0)]])


def compound(board):
    return next(a for a in plan(board)['actions'] if a['action'] == HEIGHT_MOVE_ACTION)


@pytest.mark.parametrize('angle', [0, 30, 45, 90, 135, 270])
@pytest.mark.parametrize('origin', ['LEFT_BOTTOM', 'CENTER_MIDDLE', 'RIGHT_TOP'])
@pytest.mark.parametrize('mirror', [False, True])
def test_bbox_resize_matches_parser_after_height_and_stroke(angle, origin, mirror):
    obj = Text(3, (3.2, -4.1), 'H2\nR', .08, .8)
    obj.bbox_mm = _text_bbox_mm(*obj.xy, obj.text, obj.height, obj.width, origin, angle, mirror)
    resize_text(obj, width=.15)
    resize_text(obj, height=1.)
    assert obj.bbox_mm == pytest.approx(_text_bbox_mm(*obj.xy, obj.text, 1., .15, origin, angle, mirror))


def test_joint_candidate_is_nearest_and_single_atomic_action():
    board = board_fixture()
    original = deepcopy(board.to_dict())
    action = compound(board)
    assert action['after']['height'] == 1.
    baseline = check(board)['violations']
    for delta in move_candidates():
        if list(delta) == action['after']['delta']:
            break
        assert evaluate_height_move(board, dict(action, after=dict(height=1., delta=delta)),
                                    load_rules()[1], OPTIONS, baseline)[2]
    fixed, result = apply_plan(board, {'actions': [action]}, max_auto_actions=1)
    assert result['actions'][0]['status'] == 'applied'
    assert fixed.texts[0].height == 1.
    assert fixed.texts[0].xy != board.texts[0].xy
    assert not new_violations(baseline, check(fixed)['violations'])
    assert not text_move_reason(fixed, 'text:0', .2, .15)
    assert board.to_dict() == original


@pytest.mark.parametrize('delta', [[.01, 0], [2.01, 0], [.0254, .0508], [float('nan'), 0], [0, 0]])
def test_forged_vector_rolls_back_both_fields(delta):
    board = board_fixture()
    action = dict(compound(board), after=dict(height=1., delta=delta))
    fixed, result = apply_plan(board, {'actions': [action]})
    assert fixed.to_dict() == board.to_dict()
    assert result['actions'][0]['status'] == 'manual_review'


@pytest.mark.parametrize('obstacle', ['pad', 'mask', 'text', 'image', 'missing_bbox', 'stale'])
def test_all_gates_reject_without_partial_height_or_position(obstacle):
    board = board_fixture()
    action = compound(board)
    trial, _, _ = evaluate_height_move(board, action, load_rules()[1], OPTIONS, check(board)['violations'])
    xy = trial.texts[0].xy
    if obstacle in ('pad', 'mask'):
        board.pads.append(Pad('N', 1, xy, 'RECT', .1, .1, mask_expansion_mm=.5 if obstacle == 'mask' else 0))
    elif obstacle == 'text':
        board.texts.append(deepcopy(trial.texts[0]))
    elif obstacle == 'image':
        board.silkscreen_images = 1
    elif obstacle == 'missing_bbox':
        board.texts[0].bbox_mm = None
    else:
        board.texts[0].xy = (2.6, 11.557)
    fixed, result = apply_plan(board, {'actions': [action]})
    assert fixed.to_dict() == board.to_dict()
    assert result['actions'][0]['status'] == 'manual_review'


def test_other_resized_text_bbox_is_refreshed_and_source_is_untouched():
    board = board_fixture()
    fixed = resized(board, dict(action='increase_silk_height', target='text:0', after=1.))
    assert fixed.texts[0].bbox_mm == pytest.approx(_text_bbox_mm(2.54, 11.557, 'H2', 1., .15))
    assert board.texts[0].height == .8
    assert board.texts[0].bbox_mm != fixed.texts[0].bbox_mm


def native_source(tmp_path, fmt, primitive, width=.15):
    edges = [((0, 0), (500, 0)), ((500, 0), (500, 500)),
             ((500, 500), (0, 500)), ((0, 500), (0, 0))]
    source = tmp_path / ('source.' + fmt)
    if fmt in ('eprj2', 'epro'):
        rows = [['LINE', f'e{i}', 0, '', 11, *a, *b, 0] for i, (a, b) in enumerate(edges)]
        meta = {'__text_geometry__': dict(origin='LEFT_BOTTOM', angle=0)}
        rows += [(['STRING', 's', 0, 3, 100, 455, 'H2', '', .8/.0254, width/.0254, meta]
                  if primitive == 'STRING' else
                  ['ATTR', 's', 0, '', 3, 100, 455, 'Ref', 'H2', False, True, '', .8/.0254, width/.0254, meta])]
        payload = '\n'.join(map(json.dumps, rows)) + '\n'
        if fmt == 'eprj2':
            with sqlite3.connect(source) as db:
                db.execute('CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)')
                db.execute("INSERT INTO documents VALUES ('pcb', 3, ?)", (payload,))
        else:
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('project.json', '{"pcbs":{"pcb":"PCB"}}')
                archive.writestr('PCB/pcb.epcb', '["DOCTYPE","PCB","1.8"]\n' + payload)
    else:
        payload = record('DOCHEAD', dict(docType='PCB', uuid='pcb'))
        payload += ''.join(record('LINE', dict(layerId=11, startX=a[0], startY=a[1],
                                              endX=b[0], endY=b[1], width=0), f'e{i}')
                           for i, (a, b) in enumerate(edges))
        payload += record(primitive, dict(layerId=3, x=100, y=455, text='H2', key='Ref', value='H2',
                                         valueVisible=True, fontSize=.8/.0254, strokeWidth=width/.0254,
                                         origin='LEFT_BOTTOM'), 's')
        if fmt == 'epro2':
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('project2.json', '{"version":3}')
                archive.writestr('pcb.epru', payload)
        else:
            (source / 'pcb').mkdir(parents=True)
            (source / 'project.eprj3').write_text('{}')
            (source / 'pcb' / 'pcb.epcb2').write_text(payload)
    return source


@pytest.mark.parametrize('fmt', ['eprj2', 'epro', 'epro2', 'eprj3'])
@pytest.mark.parametrize('primitive', ['STRING', 'ATTR'])
@pytest.mark.parametrize('width', [.05, .15])
def test_native_roundtrip_is_atomic_and_matches_memory(tmp_path, fmt, primitive, width):
    source = native_source(tmp_path, fmt, primitive, width)
    original = snapshot(source)
    board = parse_all(source)[0]
    action = compound(board)
    fixed, verification = apply_plan(board, plan(board))
    assert all(a['status'] == 'applied' for a in verification['actions'])
    output = tmp_path / ('fixed.' + fmt)
    write_applied_actions(source, output, [(board, {'verification': verification})])
    actual = parse_all(output)[0]
    assert snapshot(source) == original
    assert actual.texts[0].xy == pytest.approx(fixed.texts[0].xy, abs=1e-12)
    assert actual.texts[0].height == fixed.texts[0].height
    assert actual.texts[0].bbox_mm == pytest.approx(fixed.texts[0].bbox_mm, abs=1e-12)
    assert check(actual)['violations'] == check(fixed)['violations'] == []
    assert math.hypot(*action['after']['delta']) <= 2
    actual.texts[0].bbox_mm[0] += .01
    with pytest.raises(_RejectedItems, match='内存模型'):
        validate_written((1, 'pcb'), board, actual, verification['actions'], check,
                         {HEIGHT_MOVE_ACTION: 'min_silk_height', 'increase_silk_width': 'min_silk_width'}, OPTIONS)
