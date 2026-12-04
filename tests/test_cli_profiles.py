"""Automatic copper-layer tiers, explicit overrides, and real-board regressions."""
import json
from pathlib import Path
import subprocess
import sys
import warnings
import zipfile

import pytest

from dfm_agent.models import Board, CopperPolygon, Pad, Track, Via
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check


def invoke(source, *args, module='dfm_agent', command='check'):
    result = subprocess.run([sys.executable, '-m', module, command, str(source), *args],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout


def project(tmp_path, count, settings):
    source = tmp_path / 'layers.epro2'
    layers = [1, 2, *range(15, 15 + count - 2)]
    rows = [['DOCTYPE', 'PCB', '1.8']]
    if settings:
        rows += [['LAYER', layer, 'SIGNAL', f'Cu{layer}', 3] for layer in layers]
        # Disabled signal layers and enabled non-copper layers must not count.
        rows += [['LAYER', 46, 'SIGNAL', 'unused', 0],
                 ['LAYER', 3, 'TOP_SILK', 'silk', 3],
                 ['LAYER', 361, 'SUBSTRATE', 'dielectric', 3]]
        layers = [1]
    rows += [['LINE', f't{layer}', 0, 'N', layer, 0, layer * 100, 100, layer * 100, 4]
             for layer in layers]
    with zipfile.ZipFile(source, 'w') as archive:
        archive.writestr('project.json', json.dumps({'pcbs': {'a': '测试板'}}))
        archive.writestr('PCB/a.epcb', '\n'.join(json.dumps(row) for row in rows))
    return source


@pytest.mark.parametrize('module', ['dfm_agent', 'dfm_agent.parser'])
@pytest.mark.parametrize('settings', [False, True])
@pytest.mark.parametrize('count,tier', [(2, 2), (4, 4), (6, 6), (8, 6)])
def test_auto_profile_from_geometry_or_settings(tmp_path, module, settings, count, tier):
    source = project(tmp_path, count, settings)
    result = json.loads(invoke(source, module=module))
    if module.endswith('.parser'):
        result = result['pcbs'][0]['result']
    assert result['profile'] == f'{tier}layer'
    assert result['profile_source'] == f'auto(检测到{count}层)'
    assert result['detected_copper_layer_count'] == count
    assert ('min_track_width' in {v['rule_id'] for v in result['violations']}) == (tier == 2)
    if count > 6:
        assert '超过6层' in result['layer_notice']


@pytest.mark.parametrize('command', ['check', 'fix'])
def test_explicit_profile_wins_and_text_first_line_explains_selection(tmp_path, command):
    source = project(tmp_path, 4, True)
    auto = json.loads(invoke(source, '--profile', 'auto', command=command))
    user = json.loads(invoke(source, '--profile', '2layer', command=command))
    assert auto['profile'] == '4layer' and auto['profile_source'] == 'auto(检测到4层)'
    assert user['profile'] == '2layer' and user['profile_source'] == 'user'
    if command == 'fix':
        assert not auto['plan']['actions']
        assert user['plan']['actions'][0]['after'] == .127
    text = invoke(source, '--format', 'text', command=command).splitlines()[0]
    assert '检测到4层' in text and '4layer' in text


def test_pads_pours_polygons_and_arcs_count_but_multilayer_and_silk_do_not():
    board = Board(pads=[Pad('N', 1, (0, 0)), Pad('N', 12, (0, 0))],
                  vias=[Via(.3, .6, 'N', (5, 5), 12)],
                  pours=[{'layer': 2, 'net': 'N', 'points': []}],
                  copper_polygons=[CopperPolygon('N', 15, [])],
                  arcs=[{'layer': 16}],
                  tracks=[Track(.1, 3, 'N', [(0, 0), (2, 0)])])
    result = check(board)
    assert result['profile'] == '4layer'
    assert result['profile_source'] == 'auto(检测到4层)'


def test_quickstart_stays_two_layers_and_findings_unchanged():
    import os
    source = Path(os.environ.get('DFM_EPRJ2', '/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2'))
    if not source.exists():
        pytest.skip('quickstart 工程未安装')
    board = parse_all(source)[0]
    auto, explicit = check(board), check(board, profile='2layer')
    assert auto['profile'] == '2layer'
    assert auto['profile_source'] == 'auto(检测到2层)'
    assert auto['violations'] == explicit['violations']
    baseline = json.loads((Path(__file__).resolve().parents[1] / 'samples/quickstart/check.json').read_text())
    from dfm_agent.cli import _display_values
    # The saved report predates a wording-only clarification of approximation.
    def findings(items):
        return [{k: v for k, v in item.items() if k != 'approximation'} for item in items]
    assert _display_values(findings(auto['violations'])) == _display_values(findings(baseline['violations']))


@pytest.mark.parametrize('source', list(Path('/workspace/work/fieldtest').glob('01*.epro2')) or [None])
def test_optional_fieldtest_pcb_two_selects_four_layers(source):
    if source is None:
        pytest.skip('可选 fieldtest 工程不存在')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        board = parse_all(source, pcb='2')[0]
    result = check(board)
    assert result['profile'] == '4layer'
    assert result['profile_source'] == 'auto(检测到4层)'
    assert check(board, profile='2layer')['profile_source'] == 'user'
