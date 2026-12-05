"""Capability limits classify findings while retaining recommendation counts."""

import pytest

from dfm_agent.cli import _text_summary
from dfm_agent.models import Board, Track, Via
from dfm_agent.report_html import _violations_html
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.sarif import to_sarif


def width_board():
    return Board(tracks=[
        Track(.09, 1, 'N', [(0, 0), (2, 0)]),
        Track(.11, 1, 'N', [(0, 5), (2, 5)]),
        Track(.1, 1, 'N', [(0, 10), (2, 10)]),
    ])


def test_two_tiers_and_exact_limit():
    findings = check(width_board())['violations']
    assert len(findings) == 3
    assert [v['tier'] for v in findings] == ['below_limit', 'below_recommended', 'below_recommended']
    assert [v['severity'] for v in findings] == ['error', 'warning', 'warning']
    assert all(v['limit'] == .1 and v['threshold_mm'] == .127 for v in findings)
    assert all(v['limit_source_url'].endswith('/vtechnology.html') for v in findings)


@pytest.mark.parametrize('profile', ['2layer', '4layer', '6layer'])
def test_via_limit_accounts_for_drill_and_outer_diameter(profile):
    board = Board(vias=[Via(.2, .4, 'N', (0, 0)), Via(.2, .28, 'N', (5, 0))])
    rings = [v for v in check(board, profile=profile)['violations'] if v['rule_id'] == 'min_via_annular_ring']
    assert [v['tier'] for v in rings] == ['below_recommended', 'below_limit']
    assert rings[0]['limit'] == .05
    # A 0.15/0.25 via meets the capability boundary exactly.
    ring = next(v for v in check(Board(vias=[Via(.15, .25, 'N', (0, 0))]), profile=profile)['violations']
                if v['rule_id'] == 'min_via_annular_ring')
    assert ring['tier'] == 'below_recommended'


def test_no_limit_rule_and_fpc_do_not_inherit_rigid_limits():
    board = Board(tracks=[Track(.2, 1, 'N', [(0, 0), (.5, 0)])])
    finding, = check(board)['violations']
    assert finding['rule_id'] == 'isolated_short_trace'
    assert finding['tier'] == 'below_recommended' and finding['severity'] == 'warning'
    assert finding['limit'] is None and finding['limit_source_url'] is None
    fpc = check(width_board(), process='fpc')['violations']
    assert all(v['limit'] is None and v['tier'] == 'below_recommended' for v in fpc)


@pytest.mark.parametrize('profile,limit', [('2layer', .16), ('4layer', .15), ('6layer', .15)])
def test_two_ounce_limits_follow_layers(profile, limit):
    _, rules = load_rules(profile=profile, copper='2oz')
    assert all(r['limit_mm'] == limit and r['threshold_mm'] == .2
               for r in rules if r['kind'] in ('track_width', 'clearance'))


def test_sarif_maps_tier_to_level_and_keeps_evidence():
    report = check(width_board())
    results = to_sarif(report, 'board.json')['runs'][0]['results']
    assert [r['level'] for r in results] == ['error', 'warning', 'warning']
    assert [r['properties']['tier'] for r in results] == [v['tier'] for v in report['violations']]
    assert all(r['properties']['limit'] == .1 and r['properties']['consequence'] for r in results)


def test_text_summary_counts_each_tier():
    text = _text_summary('check', check(width_board()))
    assert '发现违规：3 条' in text
    assert '低于极限 1 条 / 低于推荐 2 条' in text
    assert 'below_limit / error' in text and 'below_recommended / warning' in text


def test_html_shows_tier_limit_and_consequence():
    html = _violations_html(check(width_board()))
    assert '低于极限 1 条 / 低于推荐 2 条' in html
    assert 'below_limit' in html and 'below_recommended' in html
    assert '加工极限' in html and '嘉立创无法常规生产' in html


def test_bridge_tier_uses_unrounded_gap_at_tolerance_boundary():
    from dfm_agent.models import Pad

    board = Board(pads=[Pad('A', 1, (0, 0), 'RECT', 1, 1),
                        Pad('B', 1, (1.1 - 1.1e-6, 0), 'RECT', 1, 1)])
    finding = next(v for v in check(board)['violations'] if v['rule_id'] == 'solder_mask_bridge')
    assert finding['measured_mm'] == .099999
    assert finding['tier'] == 'below_limit' and finding['severity'] == 'error'
