"""Synthetic legacy archives only; no real boards are included."""

import hashlib
import json
import zipfile
from collections import Counter
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.quantization import written_mm
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check
from dfm_agent.writer import epro, write_applied_actions
from tests.test_writer_epro2 import cli, raw_entries


def make_project(path, compression=zipfile.ZIP_DEFLATED, *, unsafe=False):
    rows = [
        ['DOCTYPE', 'FOOTPRINT', '1.8'],
        ['HEAD', {'uuid': 'library'}],
        ['STRING', 'same', 0, 3, 0, 0, 'LIB', 0, 10, 1],
        ['DOCTYPE', 'PCB', '1.8'],
        ['HEAD', {'title': '中文'}],
        ['VIA', 'v', 0, 'A', 1, 0, 0, .3/.0254, .4/.0254],
        ['STRING', 'same', 0, 3, 1000, 1000, 'R1', 0, 10, 1],
        ['ATTR', 'a', 0, 'component', 4, 2000, 2000, 'Designator', 'U1', False, True, 0, 10, 1],
        ['ATTR', 'hidden', 0, 'component', 3, 3000, 3000, 'X', 'hidden', False, False, 0, 10, 1],
        ['STRING', 'non-silk', 0, 13, 0, 0, 'doc', 0, 10, 1],
    ]
    if unsafe:
        rows.append(['LINE', 't', 0, 'X', 1, -100, .355/.0254, 100, .355/.0254, .1/.0254])
    payload = b'\xef\xbb\xbf' + ('\r\n'.join(json.dumps(r, ensure_ascii=False) for r in rows)+'\r\n\r\n').encode()
    with zipfile.ZipFile(path, 'w') as z:
        z.comment = b'keep archive comment'
        for name, data in [
            ('project.json', json.dumps({'pcbs': {'one': 'Board 1', 'two': 'Board 2'}}).encode()),
            ('PCB/one.epcb', payload),
            ('PCB/two.epcb', payload),
            ('FOOTPRINT/library.efoo', b'["DOCTYPE","FOOTPRINT","1.8"]\n'),
            ('../opaque.bin', bytes(range(256))),
        ]:
            info = zipfile.ZipInfo(name, (2025, 6, 1, 12, 34, 56))
            info.compress_type = compression
            info.comment = b'member comment'
            info.extra = b'\xfe\xca\x02\x00hi'
            info.external_attr = 0o100640 << 16
            z.writestr(info, data)
    return path


def prepared(source):
    board = parse_all(source)[0]
    _, verification = apply_plan(board, plan(board))
    return board, {'verification': verification}


@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_scalar_edits_preserve_other_tokens_and_raw_members(tmp_path, compression):
    source = make_project(tmp_path/'input.epro', compression)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    board, result = prepared(source)
    output = tmp_path/'copy.epro'
    assert write_applied_actions(source, output, [(board, result)]) == output
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    assert Counter(a['action'] for a in result['verification']['actions'] if a['status'] == 'applied') == {
        'increase_via_diameter': 1, 'increase_silk_width': 2, 'increase_silk_height': 2,
    }
    original, changed = raw_entries(source), raw_entries(output)
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(output) as b:
        assert a.comment == b.comment
        assert a.namelist() == b.namelist()
        for ai, bi in zip(a.infolist(), b.infolist(), strict=True):
            assert (ai.date_time, ai.compress_type, ai.comment, ai.extra, ai.external_attr) == (
                bi.date_time, bi.compress_type, bi.comment, bi.extra, bi.external_attr)
            if ai.filename != 'PCB/one.epcb':
                assert original[ai.filename] == changed[ai.filename]
        old = a.read('PCB/one.epcb').decode('utf-8-sig').splitlines(keepends=True)
        new = b.read('PCB/one.epcb').decode('utf-8-sig').splitlines(keepends=True)
        assert b.read('PCB/one.epcb').startswith(b'\xef\xbb\xbf')
        assert [i for i, pair in enumerate(zip(old, new, strict=True)) if pair[0] != pair[1]] == [5, 6, 7]
        for i, fields in [(5, [8]), (6, [8, 9]), (7, [12, 13])]:
            x, y = json.loads(old[i]), json.loads(new[i])
            for field in fields:
                assert y[field] > x[field]
                x[field] = y[field]
            assert x == y
    after, untouched = parse_all(output)
    assert len(check(board)['violations']) == 5
    assert len(check(after)['violations']) == result['verification']['violations_after'] == 0
    assert len(check(untouched)['violations']) == 5
    assert after.vias[0].diameter == written_mm(.5)


def test_cli_all_boards_and_destination_guards(tmp_path):
    source = make_project(tmp_path/'input.epro')
    original = source.read_bytes()
    assert cli(source, source, '--force').returncode == 2
    alias = tmp_path/'alias.epro'
    alias.symlink_to(source)
    assert cli(source, alias, '--force').returncode == 2
    output = tmp_path/'fixed.epro'
    output.write_bytes(b'keep')
    assert cli(source, output).returncode == 2
    assert output.read_bytes() == b'keep'
    run = cli(source, output, '--force')
    assert run.returncode == 0, run.stderr
    assert all(not check(b)['violations'] for b in parse_all(output))
    assert source.read_bytes() == original


@pytest.mark.parametrize('failure', ['target', 'clearance'])
def test_rejected_via_is_retried_from_original_with_surviving_silk(tmp_path, monkeypatch, failure):
    source = make_project(tmp_path/'input.epro', unsafe=failure == 'clearance')
    board, result = prepared(source)
    original = source.read_bytes()
    silk = [a for a in result['verification']['actions'] if a['action'].startswith('increase_silk')]
    via = dict(action='increase_via_diameter', target='via:0', after=.5, status='applied')
    result['verification']['actions'] = silk + [via]
    real_parse = epro.parse_all
    attempts = []

    def parse_candidate(path):
        boards = real_parse(path)
        if path.suffix == '.tmp':
            attempts.append(1)
            if failure == 'target':
                boards[0].vias[0].diameter = board.vias[0].diameter
        return boards

    monkeypatch.setattr(epro, 'parse_all', parse_candidate)
    output = tmp_path/'fixed.epro'
    assert write_applied_actions(source, output, [(board, result)]) == output
    assert len(attempts) == 2
    assert source.read_bytes() == original
    after = real_parse(output)[0]
    assert after.vias[0].diameter == board.vias[0].diameter
    assert after.texts[0].height == written_mm(1)
    assert via['status'] == 'manual_review'
    reason = result['writeback']['manual_actions'][0]['reason']
    assert reason.startswith('min_via_annular_ring：')
    assert ('未消除目标违规' if failure == 'target' else '间距未通过') in reason
    assert result['verification']['violations_after'] == len(check(after)['violations'])


def test_all_rejected_preserves_existing_output(tmp_path, monkeypatch):
    source = make_project(tmp_path/'input.epro')
    board, result = prepared(source)
    result['verification']['actions'] = [a for a in result['verification']['actions'] if a['target'] == 'via:0']
    real_parse = epro.parse_all

    def lose_edit(path):
        boards = real_parse(path)
        if path.suffix == '.tmp':
            boards[0].vias[0].diameter = board.vias[0].diameter
        return boards

    monkeypatch.setattr(epro, 'parse_all', lose_edit)
    output = tmp_path/'keep.epro'
    output.write_bytes(b'keep')
    with pytest.raises(ValueError, match='未消除目标违规'):
        write_applied_actions(source, output, [(board, result)], force=True)
    assert output.read_bytes() == b'keep'
    assert not list(tmp_path.glob('.keep.epro.*'))
    assert result['writeback']['output'] is None


@pytest.mark.parametrize('action', [
    dict(action='increase_pad_size', target='pad:0', after=[1, 1]),
    dict(action='increase_silk_width', target='text:-1', after=.15),
    dict(action='increase_silk_height', target='text:99', after=1),
    dict(action='increase_via_diameter', target='text:0', after=.5),
])
def test_unmappable_actions_have_specific_manual_reasons(tmp_path, action):
    source = make_project(tmp_path/'input.epro')
    board = parse_all(source)[0]
    action = dict(action, status='applied')
    result = {'verification': {'actions': [action]}}
    output = tmp_path/'none.epro'
    assert write_applied_actions(source, output, [(board, result)]) is None
    assert not output.exists()
    assert result['writeback']['manual_actions'][0]['reason'].startswith('min_')
    assert action['status'] == 'manual_review'
    assert result['verification']['violations_after'] == len(check(board)['violations'])


@pytest.mark.parametrize('old', [True, '10', None])
def test_non_numeric_native_fields_are_refused(old):
    lines = [json.dumps(['VIA', 'v', 0, 'A', 1, 0, 0, 10, old])]
    original = lines.copy()
    with pytest.raises(ValueError, match='不是数值'):
        epro._patch_action(lines, {'via': [(0, 8, None)]},
                           dict(action='increase_via_diameter', target='via:0', after=.5))
    assert lines == original


def test_structural_failure_preserves_output(tmp_path, monkeypatch):
    source = make_project(tmp_path/'input.epro')
    board, result = prepared(source)
    real_parse = epro.parse_all

    def lose_object(path):
        boards = real_parse(path)
        if path.suffix == '.tmp':
            boards[0].texts.pop()
        return boards

    monkeypatch.setattr(epro, 'parse_all', lose_object)
    output = tmp_path/'keep.epro'
    output.write_bytes(b'keep')
    with pytest.raises(ValueError, match='对象数发生变化'):
        write_applied_actions(source, output, [(board, result)], force=True)
    assert output.read_bytes() == b'keep'


def test_external_via_plan_goes_through_same_gate(tmp_path):
    source = make_project(tmp_path/'input.epro', unsafe=True)
    board = parse_all(source)[0]
    fixed, verification = apply_plan(board, {'actions': [dict(
        action='increase_via_diameter', target='via:0', after=.5)]})
    assert fixed.vias == board.vias
    assert verification['actions'][0]['status'] != 'applied'
    assert '间距' in verification['actions'][0]['reason']


def test_duplicate_board_and_stale_baseline_refused(tmp_path):
    source = make_project(tmp_path/'input.epro')
    board, result = prepared(source)
    with pytest.raises(ValueError, match='唯一识别'):
        write_applied_actions(source, tmp_path/'none.epro', [(board, result), (board, deepcopy(result))])
    board.vias[0].diameter = 1
    with pytest.raises(ValueError, match='原工程不一致'):
        write_applied_actions(source, tmp_path/'none.epro', [(board, result)])


def test_mapping_failure_survives_verification_retry(tmp_path, monkeypatch):
    source = make_project(tmp_path/'input.epro')
    board, result = prepared(source)
    unsupported = dict(action='increase_pad_size', target='pad:0', after=[1, 1], status='applied')
    result['verification']['actions'].append(unsupported)
    real_parse = epro.parse_all

    def lose_via(path):
        boards = real_parse(path)
        if path.suffix == '.tmp':
            boards[0].vias[0].diameter = board.vias[0].diameter
        return boards

    monkeypatch.setattr(epro, 'parse_all', lose_via)
    write_applied_actions(source, tmp_path/'fixed.epro', [(board, result)])
    manual = result['writeback']['manual_actions']
    assert {a['target'] for a in manual} == {'pad:0', 'via:0'}
    assert unsupported['status'] == 'manual_review'
    assert '编辑器人工修改' in unsupported['reason']


def test_no_applied_actions_publishes_exact_copy_with_actual_counts(tmp_path):
    source = make_project(tmp_path/'input.epro')
    board = parse_all(source)[0]
    result = {'verification': {'actions': []}}
    output = tmp_path/'copy.epro'
    write_applied_actions(source, output, [(board, result)])
    assert source.read_bytes() == output.read_bytes()
    assert result['verification']['violations_after'] == len(check(board)['violations'])


def test_silk_growth_rejected_by_board_gate(tmp_path):
    source = make_project(tmp_path/'input.epro')
    # Closed outline around the text: enlargement would cross the right edge.
    with zipfile.ZipFile(source) as z:
        entries = [(i, z.read(i)) for i in z.infolist()]
    outline = ['POLY', 'outline', 0, '', 11, 0, [0, 0, 'L', 1030, 0, 1030, 1100, 0, 1100, 0, 0]]
    with zipfile.ZipFile(source, 'w') as z:
        for info, payload in entries:
            if info.filename == 'PCB/one.epcb':
                payload += (json.dumps(outline)+'\r\n').encode()
            z.writestr(info, payload)
    board = parse_all(source)[0]
    _, verification = apply_plan(board, {'actions': [dict(
        action='increase_silk_height', target='text:0', after=1)]})
    assert verification['actions'][0]['status'] == 'manual_review'
    assert 'silk_' in verification['actions'][0]['reason']
    # A caller that supplies an unsafe applied action is also stopped on reparse;
    # its safe via edit survives the item-level retry.
    actions = [dict(action='increase_silk_height', target='text:0', after=1, status='applied'),
               dict(action='increase_via_diameter', target='via:0', after=.5, status='applied')]
    result = {'verification': {'actions': actions}}
    output = tmp_path/'fixed.epro'
    write_applied_actions(source, output, [(board, result)])
    after = parse_all(output)[0]
    assert after.texts[0].height == board.texts[0].height
    assert after.vias[0].diameter == written_mm(.5)
    assert actions[0]['status'] == 'manual_review'
    assert 'silk_outside_board' in actions[0]['reason']
