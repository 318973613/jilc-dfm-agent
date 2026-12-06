"""Images are conservative avoidance evidence, never synthetic rule objects."""

import json
import zipfile

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.silk_move import text_move_reason
from dfm_agent.parser import parse_all
from dfm_agent.parser.eprj2 import SCALE_MM, _retain_image
from dfm_agent.rules.engine import check
from dfm_agent.writer import write_applied_actions
from tests.test_fix_silk_move import fixture_board
from tests.test_parser_v3_image import doc, image, record


def test_rotated_mirrored_footprint_enlarged_box():
    board = fixture_board()
    board.parser_info = {}
    row = ['IMAGE', 'im', 0, 3, 100, 200, 50, 25, 90, 1, []]
    _retain_image(board, row, ['COMPONENT', 'c', 0, 2, 1000, 2000, 90])
    obstacle = board.parser_info['image_envelopes'][0]
    assert obstacle['known'] and obstacle['layer'] == 4
    assert obstacle['bbox_mm'] == pytest.approx([1150*SCALE_MM, 2075*SCALE_MM,
                                               1250*SCALE_MM, 2125*SCALE_MM])
    assert not board.tracks  # No extra rule counts from avoidance boxes.


@pytest.mark.parametrize('bad', [[], [0], [-1, 25], [50, float('inf')], [True, 25]])
def test_bad_image_remains_global_veto(bad):
    board = fixture_board()
    board.pads = []
    board.parser_info = {}
    row = ['IMAGE', 'bad', 0, 4, 100, 200, *bad, 0, 0, []]
    _retain_image(board, row)
    assert '图片' in text_move_reason(board, 'text:0', .2, .15)


def test_layer_and_complete_text_envelope_gate():
    board = fixture_board()
    board.pads = []
    board.parser_info = {}
    _retain_image(board, ['IMAGE', 'im', 0, 4, 200, 200, 50, 50, 0, 0, []])
    assert text_move_reason(board, 'text:0', .2, .15) is None
    board.parser_info['image_envelopes'][0]['layer'] = 3
    assert '图片 im' in text_move_reason(board, 'text:0', .2, .15)
    board.parser_info['image_envelopes'][0]['known'] = False
    board.parser_info['image_envelopes'][0]['layer'] = 4
    assert '未知' in text_move_reason(board, 'text:0', .2, .15)


@pytest.mark.parametrize('unknown', [False, True])
def test_v3_retains_warning_and_unknown_fields_veto(tmp_path, unknown):
    body = dict(image(4), specialColor=None)
    if unknown:
        body['futureTransform'] = 1
    source = tmp_path / 'pcb.epcb2'
    source.write_text(doc('PCB', 'pcb') + '\n' + record('IMAGE', body))
    with pytest.warns(UserWarning, match='V3_UNSUPPORTED_IMAGE'):
        board = parse_all(source)[0]
    assert board.parser_info['unknown_primitives'] == {'V3_UNSUPPORTED_IMAGE': 1}
    assert board.parser_info['image_envelopes'][0]['known'] is not unknown


def test_legacy_image_move_actual_writeback(tmp_path):
    edges = [((0, 0), (500, 0)), ((500, 0), (500, 500)),
             ((500, 500), (0, 500)), ((0, 500), (0, 0))]
    rows = [['LINE', f'e{i}', 0, '', 11, *a, *b, 0] for i, (a, b) in enumerate(edges)]
    rows += [['PAD', 'p', 0, 'N', 1, '1', 200, 200, 0, None, ['RECT', 24, 24]],
             ['STRING', 's', 0, 3, 200, 200, 'R', '', 40, 6],
             ['IMAGE', 'im', 0, 3, 400, 400, 20, 20, 45, 1, [], 0]]
    source = tmp_path / 'source.epro'
    with zipfile.ZipFile(source, 'w') as z:
        z.writestr('project.json', '{"pcbs":{"pcb":"PCB"}}')
        z.writestr('PCB/pcb.epcb', '["DOCTYPE","PCB","1.8"]\n' + '\n'.join(map(json.dumps, rows)))
    original = source.read_bytes()
    board = parse_all(source)[0]
    action = next(a for a in plan(board)['actions'] if a['rule_id'] == 'silk_pad_overlap')
    assert action['action'] == 'move_silk_text'
    _, verification = apply_plan(board, {'actions': [action]})
    output = tmp_path / 'fixed.epro'
    write_applied_actions(source, output, [(board, {'verification': verification})])
    reparsed = parse_all(output)[0]
    assert not check(reparsed)['violations']
    assert source.read_bytes() == original
    assert reparsed.parser_info['image_envelopes'] == board.parser_info['image_envelopes']


@pytest.mark.parametrize('field,value', [(3, '3'), (6, 0), (8, None), (8, float('nan')), (9, 2), (9, '0')])
def test_unknown_transform_fields_never_release_movement(field, value):
    board = fixture_board()
    board.parser_info = {}
    row = ['IMAGE', 'bad', 0, 3, 100, 200, 50, 25, 0, 0, []]
    row[field] = value
    _retain_image(board, row)
    assert not board.parser_info['image_envelopes'][0]['known']


@pytest.mark.parametrize('body', [image(3), {}])
def test_v3_footprint_images_retain_transformed_or_unknown_evidence(tmp_path, body):
    source = tmp_path / 'pcb.epcb2'
    source.write_text('\n'.join([
        doc('FOOTPRINT', 'fp'), record('IMAGE', body, 'im'), doc('PCB', 'pcb'),
        record('COMPONENT', {'layerId': 2, 'x': 1000, 'y': 2000, 'angle': 90}, 'c'),
        record('ATTR', {'parentId': 'c', 'key': 'Footprint', 'value': 'fp'}),
    ]))
    with pytest.warns(UserWarning, match='footprint:V3_UNSUPPORTED_IMAGE'):
        board = parse_all(source)[0]
    obstacle = board.parser_info['image_envelopes'][0]
    assert obstacle['known'] == bool(body)
    if body:
        assert obstacle['layer'] == 4
        assert obstacle['bbox_mm'] == pytest.approx([1150*SCALE_MM, 2075*SCALE_MM,
                                                   1250*SCALE_MM, 2125*SCALE_MM])


def test_truncated_legacy_image_keeps_coverage_incomplete(tmp_path):
    from dfm_agent.report_coverage import check_with_coverage

    source = tmp_path / 'source.epro'
    with zipfile.ZipFile(source, 'w') as z:
        z.writestr('project.json', '{"pcbs":{"pcb":"PCB"}}')
        z.writestr('PCB/pcb.epcb', '["DOCTYPE","PCB","1.8"]\n["IMAGE"]\n')
    board = parse_all(source)[0]
    assert not board.parser_info['image_envelopes'][0]['known']
    assert not check_with_coverage(board)['coverage']['complete']
    assert board.silkscreen_images == 1
