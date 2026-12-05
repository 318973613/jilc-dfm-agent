"""Optional confirmed moves stay separate from default field repair results."""

import hashlib
import sys
from datetime import date
from pathlib import Path

import pytest

from dfm_agent.quickstart import generate_demo
from scripts import field_fix_report as report


def _result():
    return dict(
        path=Path('/samples/01-board.epro'), before_total=2, after_total=1,
        before_counts={'copper_to_board_edge': {'below_limit': 2, 'below_recommended': 0}},
        after_counts={'copper_to_board_edge': {'below_limit': 1, 'below_recommended': 0}},
        auto_fixed={}, manual=[dict(rule_id='copper_to_board_edge', target='track:0', reason='需人工复核')],
        source_unchanged=True, elapsed_seconds=1.25, writeback_status='副本已复检',
        source_sha256_before='abc', source_sha256_after='abc', errors=[], status='完成',
    )


def test_default_report_is_byte_for_byte_unchanged():
    markdown = report.render_markdown(
        [_result()], Path('/samples'), date(2026, 12, 5), jobs=4, elapsed_seconds=2.5,
    )
    # Captured from the original renderer before adding the optional mode.
    assert hashlib.sha256(markdown.encode()).hexdigest() == (
        '09beb35f5c8aa3fba326ffbe289d9ff4ca7928ac2c060007b6150f7b513325fa'
    )


def test_real_cli_default_and_confirmed_copies(tmp_path):
    source = generate_demo(tmp_path / 'demo.eprj2')
    original = source.read_bytes()
    default = report.run_project(source, tmp_path / 'default')
    result = report.run_project(source, tmp_path / 'comparison', accept_moves=True)
    moves = result['moves']
    assert 'moves' not in default
    assert default['before_total'] == result['before_total'] == 4
    assert default['after_total'] == result['after_total'] == 2
    assert moves['after_total'] == 0
    assert moves['rejected_reasons'] == {}
    assert result['status'] == moves['status'] == '完成'
    assert result['source_unchanged'] and moves['source_unchanged']
    assert source.read_bytes() == original
    assert len(list((tmp_path / 'comparison').rglob('*.eprj2'))) == 2
    markdown = report.render_markdown([result], tmp_path)
    assert '需人工确认，非默认' in markdown
    assert '确认位移后违规总数：0；被闸门拒绝的位移数：0' in markdown
    assert '| `demo.eprj2` | 2 | 0 | 0 | 无 | 完成；副本已复检 |' in markdown
    assert '--accept-moves --output' in markdown


def _suggestion(rule='copper_to_board_edge', target='track:0', status='computed'):
    return dict(rule_id=rule, object=target, status=status)


def _action(rule='copper_to_board_edge', target='track:0', status='manual_review', reason='连通性闸门'):
    return dict(rule_id=rule, target=target, status=status, action='manual_review', reason=reason)


def test_rejections_follow_cli_eligibility_and_writer_per_pcb():
    payload = {'pcbs': [
        {'check': {
            'manual_suggestions': [
                _suggestion(), _suggestion('drill_to_board_edge', 'via:0'),
                _suggestion(target='track:1', status='unavailable'),
                _suggestion('outside_board', 'track:2'), _suggestion('min_clearance', 'track:0/track:1'),
            ],
            'verification': {'actions': [
                _action(), _action('drill_to_board_edge', 'via:0', reason='板框闸门'),
                _action(target='track:1'), _action('outside_board', 'track:2'),
                _action('min_clearance', 'track:0/track:1'), _action('min_track_width'),
            ]},
        }},
        {'check': {
            'plan': {'manual_suggestions': [_suggestion()]},
            'verification': {'actions': [dict(_action(status='applied'), action='move')]},
        }},
        {'check': {
            'manual_suggestions': [_suggestion()],
            'verification': {'actions': [dict(_action(status='applied'), action='move')]},
            'writeback': {'manual_actions': [dict(action='move', target='track:0', reason='写回|被拒\n需复核')]},
        }},
    ]}
    assert report._move_rejections(payload) == {'连通性闸门': 1, '板框闸门': 1, '写回|被拒\n需复核': 1}
    result = _result()
    result['moves'] = dict(_result(), rejected_reasons=report._move_rejections(payload))
    markdown = report.render_markdown([result], Path('/samples'))
    assert '被闸门拒绝的位移数：3' in markdown
    assert '写回\\|被拒 需复核 ×1' in markdown
    assert '| 连通性闸门 | 1 |' in markdown


@pytest.mark.parametrize('failure', ['fix', 'recheck', 'missing', 'no-actions'])
def test_optional_failures_and_no_copy_never_invent_counts(tmp_path, monkeypatch, failure):
    source = tmp_path / 'board.epro2'
    source.write_bytes(b'original')
    calls = []
    finding = dict(rule_id='copper_to_board_edge', object='track:0', tier='below_limit')

    def fake_cli(*args):
        calls.append(args)
        if args[0] == 'check':
            if args[1] != str(source) and failure == 'recheck':
                return None, '复检失败'
            return {'violations': [finding]}, None
        if '--accept-moves' not in args:
            return {'writeback': {'output': None}}, None
        if failure == 'fix':
            return None, '位移 CLI 失败'
        if failure == 'recheck':
            Path(args[args.index('-o') + 1]).write_bytes(b'copy')
        payload = {
            'manual_suggestions': [_suggestion()],
            'verification': {'actions': [_action(reason='连通性闸门：固定焊盘')]},
        }
        if failure == 'no-actions':
            payload['writeback'] = {'output': None}
        return payload, None

    monkeypatch.setattr(report, '_run_cli', fake_cli)
    result = report.run_project(source, tmp_path / 'copies', accept_moves=True)
    moves = result['moves']
    assert result['after_total'] == 1
    assert moves['after_total'] == (1 if failure == 'no-actions' else None)
    assert result['status'] == ('完成' if failure == 'no-actions' else '失败')
    assert moves['rejected_reasons'] == (None if failure == 'fix' else {'连通性闸门：固定焊盘': 1})
    assert source.read_bytes() == b'original'
    fix_calls = [args for args in calls if args[0] == 'fix']
    assert len(fix_calls) == 2
    assert '--accept-moves' not in fix_calls[0] and '--accept-moves' in fix_calls[1]
    assert all(args[1] == str(source) for args in fix_calls)
    assert fix_calls[0][fix_calls[0].index('-o') + 1] != fix_calls[1][fix_calls[1].index('-o') + 1]
    markdown = report.render_markdown([result], tmp_path)
    if failure != 'no-actions':
        assert '确认位移后违规总数：未完整取得' in markdown
        assert '确认位移模式错误：' in markdown
    if failure == 'fix':
        assert '被闸门拒绝的位移数：未完整取得' in markdown


def test_main_passes_flag_parallelism_and_cleans_copies(tmp_path, monkeypatch):
    for i in range(2):
        generate_demo(tmp_path / f'{i:02d}-demo.eprj2')
    output = tmp_path / 'moves.md'
    original_run = report.run_project
    directories = []

    def capture(path, directory, **options):
        assert options == {'accept_moves': True}
        directories.append(directory)
        return original_run(path, directory, **options)

    monkeypatch.setattr(report, 'run_project', capture)
    monkeypatch.setattr(sys, 'argv', [
        'field_fix_report', str(tmp_path), '--jobs', '2', '--accept-moves', '-o', str(output),
    ])
    assert report.main() == 0
    assert len(directories) == 2 and directories[0] != directories[1]
    assert all(not directory.exists() for directory in directories)
    assert '确认位移后违规总数：0；被闸门拒绝的位移数：0' in output.read_text()
