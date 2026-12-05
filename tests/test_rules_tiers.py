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


PROFILES = ['2layer', '4layer', '6layer']
CAPABILITY_SOURCE = 'https://www.jlc.com/portal/vtechnology.html'


@pytest.mark.parametrize('profile', PROFILES)
@pytest.mark.parametrize('edge', ['cnc', 'vcut'])
@pytest.mark.parametrize('copper', ['1oz', '2oz'])
def test_rigid_complete_capability_matrix(profile, edge, copper):
    multi = profile != '2layer'
    thick = copper == '2oz'
    line = (.15 if multi else .16) if thick else (.09 if multi else .1)
    expected = {
        'min_track_width': line, 'min_clearance': line,
        'min_via_hole': .15, 'min_via_annular_ring': .05,
        'min_pth_annular_ring': None if thick else (.15 if multi else .18),
        'pad_track_clearance': None if thick else .1,
        'via_hole_spacing': .2, 'pth_hole_spacing': .45,
        'min_silk_width': .1, 'min_silk_height': 1., 'silk_pad_overlap': .15,
        'copper_to_board_edge': .4 if edge == 'vcut' else .2,
        'via_board_edge': .4 if edge == 'vcut' else .2,
        'solder_mask_bridge': .2 if thick else .1,
        'drill_to_board_edge': None, 'silk_on_board_edge': None, 'silk_outside_board': None,
        'keepout_violation': None, 'acute_trace_angle': None, 'isolated_short_trace': None,
    }
    _, rules = load_rules(profile=profile, edge=edge, copper=copper)
    assert {r['id']: r['limit_mm'] for r in rules} == expected
    assert all(r['limit_source_url'] == (CAPABILITY_SOURCE if expected[r['id']] is not None else None)
               for r in rules)


@pytest.mark.parametrize('profile', PROFILES)
@pytest.mark.parametrize('edge', ['cnc', 'vcut'])
@pytest.mark.parametrize('copper,width,limit', [
    ('1oz', .1016, None), ('0.5oz', .0889, None),
    ('1/3oz', .0762, .0508), ('0.33oz', .0762, .0508),
])
def test_fpc_complete_threshold_and_capability_matrix(profile, edge, copper, width, limit):
    _, selected = load_rules(profile=profile, edge=edge, copper=copper, process='fpc')
    rules = {r['id']: r for r in selected}
    expected = {
        'min_track_width': limit, 'min_clearance': limit,
        'min_via_hole': .1 if profile == '2layer' else .15,
        'min_via_annular_ring': .1, 'min_pth_annular_ring': .18,
        'pad_track_clearance': .15, 'via_track_clearance': .1,
        'copper_to_board_edge': .3, 'via_board_edge': .3,
        'min_silk_width': .1, 'min_silk_height': 1., 'silk_pad_overlap': .15,
        'solder_mask_bridge': None, 'via_hole_spacing': None, 'pth_hole_spacing': None,
        'drill_to_board_edge': None, 'silk_on_board_edge': None, 'silk_outside_board': None,
        'keepout_violation': None, 'acute_trace_angle': None, 'isolated_short_trace': None,
    }
    assert {key: r['limit_mm'] for key, r in rules.items()} == expected
    for key in ('min_track_width', 'min_clearance'):
        assert rules[key]['threshold_mm'] == width
    for key, threshold in {
        'min_via_hole': .3, 'min_via_annular_ring': .125, 'min_pth_annular_ring': .25,
        'pad_track_clearance': .15, 'via_track_clearance': .1,
        'copper_to_board_edge': .3, 'via_board_edge': .3,
    }.items():
        assert rules[key]['threshold_mm'] == threshold
    assert rules['min_via_annular_ring']['min_diameter_mm'] == .55
    assert rules['min_via_annular_ring']['limit_min_diameter_mm'] == (.3 if profile == '2layer' else .35)
    assert all(r['limit_source_url'] == (CAPABILITY_SOURCE if expected[key] is not None else None)
               for key, r in rules.items())


@pytest.mark.parametrize('profile', PROFILES)
@pytest.mark.parametrize('hole', [.08, .1, .15, .2, .4, .5])
@pytest.mark.parametrize('delta,tier', [(-4e-6, 'below_limit'), (0, 'below_recommended')])
def test_fpc_via_ring_enforces_both_outer_diameter_and_diameter_difference(profile, hole, delta, tier):
    outer = max(hole + .2, .3 if profile == '2layer' else .35)
    board = Board(vias=[Via(hole, outer + delta, 'A', (0, 0))])
    findings = [v for v in check(board, profile=profile, process='fpc')['violations']
                if v['rule_id'] == 'min_via_annular_ring']
    if hole >= .4 and delta == 0:
        assert not findings
        return
    finding, = findings
    assert finding['tier'] == tier
    assert finding['limit'] == pytest.approx((outer - hole) / 2)


@pytest.mark.parametrize('profile', PROFILES)
@pytest.mark.parametrize('copper', ['1oz', '2oz'])
def test_fpc_rejects_unsupported_two_ounce_without_affecting_rigid(profile, copper):
    if copper == '2oz':
        with pytest.raises(ValueError, match='FPC 工艺不支持铜厚'):
            load_rules(profile=profile, copper=copper, process='fpc')
    else:
        load_rules(profile=profile, copper=copper, process='fpc')
    load_rules(profile=profile, copper=copper)


@pytest.mark.parametrize('rule_id,limit', [
    ('min_track_width', .0508), ('min_clearance', .0508),
    ('min_via_hole', .1), ('min_pth_annular_ring', .18),
    ('pad_track_clearance', .15), ('via_track_clearance', .1),
    ('copper_to_board_edge', .3), ('via_board_edge', .3),
    ('min_silk_width', .1), ('min_silk_height', 1.), ('silk_pad_overlap', .15),
])
@pytest.mark.parametrize('delta', [-2e-5, 0, 2e-5])
def test_fpc_geometry_at_capability_boundaries(rule_id, limit, delta):
    from dfm_agent.models import Pad, Text

    gap = limit + delta
    board = Board()
    if rule_id == 'min_track_width':
        board.tracks = [Track(gap, 1, 'A', [(2, 2), (4, 2)])]
    elif rule_id == 'min_clearance':
        board.tracks = [Track(.2, 1, 'A', [(2, 2), (4, 2)]),
                        Track(.2, 1, 'B', [(2, 2.2 + gap), (4, 2.2 + gap)])]
    elif rule_id == 'min_via_hole':
        board.vias = [Via(gap, .55, 'A', (2, 2))]
    elif rule_id == 'min_pth_annular_ring':
        board.pads = [Pad('A', 12, (2, 2), 'ROUND', .3 + 2 * gap, .3 + 2 * gap, .3)]
    elif rule_id in ('pad_track_clearance', 'via_track_clearance'):
        board.tracks = [Track(.2, 1, 'B', [(1, 2.6 + gap), (3, 2.6 + gap)])]
        if rule_id == 'pad_track_clearance':
            board.pads = [Pad('A', 1, (2, 2), 'ROUND', 1, 1)]
        else:
            board.vias = [Via(.3, 1, 'A', (2, 2))]
    elif rule_id in ('copper_to_board_edge', 'via_board_edge'):
        board.board_outline = [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]
        if rule_id == 'copper_to_board_edge':
            board.tracks = [Track(.2, 1, 'A', [(gap + .1, 2), (gap + .1, 4)])]
        else:
            board.vias = [Via(.3, .55, 'A', (gap + .275, 2))]
    elif rule_id == 'min_silk_width':
        board.texts = [Text(3, (2, 2), 'A', gap, 1)]
    elif rule_id == 'min_silk_height':
        board.texts = [Text(3, (2, 2), 'A', .15, gap)]
    else:
        board.pads = [Pad('A', 1, (2, 2), 'ROUND', 1, 1)]
        board.texts = [Text(3, (2.575 + gap, 2), 'A', .15, 1)]
    findings = [v for v in check(board, process='fpc', copper='1/3oz')['violations'] if v['rule_id'] == rule_id]
    if delta < 0:
        assert len(findings) == 1
        assert findings[0]['tier'] == 'below_limit'
        assert findings[0]['limit'] == pytest.approx(limit)
    else:
        assert all(v['tier'] == 'below_recommended' for v in findings)
