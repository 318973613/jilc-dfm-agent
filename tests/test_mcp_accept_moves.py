"""User-confirmed moves over real MCP stdio, with shared CLI gates and read-only sources."""

import hashlib
from pathlib import Path

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.parser import parse_all
from dfm_agent.quickstart import generate_demo, generate_demo_eprj3
from dfm_agent.rules.engine import check
from tests.test_mcp_server import Client, value


def digest(project):
    files = [project] if project.is_file() else sorted(p for p in project.rglob('*') if p.is_file())
    return {str(p.relative_to(project.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


@pytest.fixture
def demo_session(tmp_path, request):
    root = tmp_path / 'inputs'
    root.mkdir()
    suffix = getattr(request, 'param', 'eprj2')
    source = root / ('demo.' + suffix)
    (generate_demo if suffix == 'eprj2' else generate_demo_eprj3)(source)
    client = Client(root, tmp_path / 'outputs')
    client.initialize()
    try:
        yield client, source
    finally:
        client.close()


@pytest.mark.parametrize('demo_session', ['eprj2', 'eprj3'], indirect=True)
def test_stdio_suggestions_confirmed_all_selected_and_default(demo_session):
    client, source = demo_session
    original = digest(source)
    tools = {t['name']: t for t in client.request('tools/list')['result']['tools']}
    assert len(tools) == 8
    tool = tools['dfm_fix_apply_copy']
    assert '需用户明确确认后才可传入 accept_moves' in tool['description']
    spec = tool['inputSchema']['properties']['accept_moves']
    assert spec['default'] is False
    assert spec['anyOf'][0] == {'type': 'boolean'}
    assert spec['anyOf'][1]['type'] == 'array'
    assert 'accept_moves' not in tool['inputSchema']['required']
    checked = value(client.call('dfm_check', project=source.name))
    assert len(checked['violations']) == 4
    preview = value(client.call('dfm_fix_plan', project=source.name))
    suggestions = preview['manual_suggestions']
    assert suggestions == preview['plan']['manual_suggestions']
    assert preview['verification']['violations_after'] == 2
    for suggestion in suggestions:
        assert {'object', 'rule_id', 'status', 'reason'} <= suggestion.keys()
        if suggestion['status'] == 'computed':
            assert len(suggestion['move']['delta_mm']) == 2
    assert not (source.parent.parent / 'outputs').exists()
    board = parse_all(source)[0]
    cases = [({}, 2), ({'accept_moves': False}, 2), ({'accept_moves': []}, 2),
             ({'accept_moves': True}, 0), ({'accept_moves': ['track:1']}, 1),
             ({'accept_moves': ['via:1']}, 1), ({'accept_moves': ['track:999']}, 2)]
    for index, (options, expected) in enumerate(cases):
        result = value(client.call('dfm_fix_apply_copy', project=source.name,
                                   output=f'copy-{index}{source.suffix}', **options))
        assert result['violations_before'] == 4
        assert result['violations_after'] == expected
        assert result['desktop_verified'] is False
        assert result['manual_suggestions'] == [{**s, 'pcb_index': 1} for s in suggestions]
        copied = Path(result['output'])
        assert sum(len(check(b)['violations']) for b in parse_all(copied)) == expected
        _, shared = apply_plan(board, plan(board), **options)
        assert shared['violations_after'] == expected
        moves = [a['target'] for a in result['applied_actions'] if a['action'] == 'move']
        if isinstance(options.get('accept_moves'), list):
            assert set(moves) <= set(options['accept_moves'])
        elif not options.get('accept_moves'):
            assert moves == []
        assert digest(source) == original


@pytest.mark.parametrize('invalid', [None, 0, 1, 'true', 'track:1', {}, [True], [1], [None],
                                    [''], ['track:-1'], ['track:1,via:1'], ['pad:0'], ['via:1:2'], ['via:1\x00']])
def test_invalid_accept_moves_is_rpc_error_without_writes(demo_session, invalid):
    client, source = demo_session
    original = digest(source)
    reply = client.call('dfm_fix_apply_copy', project=source.name, output='invalid.eprj2', accept_moves=invalid)
    assert reply['error']['code'] == -32602
    assert not (source.parent.parent / 'outputs').exists()
    assert digest(source) == original
    assert len(value(client.call('dfm_check', project=source.name))['violations']) == 4


def test_accept_moves_is_only_a_copy_tool_argument(demo_session):
    client, source = demo_session
    reply = client.call('dfm_fix_plan', project=source.name, accept_moves=True)
    assert reply['error']['code'] == -32602
