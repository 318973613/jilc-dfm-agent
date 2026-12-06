"""Copper tasks preserve findings and connect only shared objects on one PCB."""

import json
from collections import Counter
from copy import deepcopy
from html import escape

from dfm_agent.manual_guide import (
    _COPPER_RULES,
    _copper_cards,
    _copper_detail,
    build_guide,
    render_html,
    render_markdown,
)
from dfm_agent.models import Board, Pad, Track, Via
from dfm_agent.report_html import _manual_guide_html
from dfm_agent.rules.engine import check


def fixture():
    return Board(tracks=[Track(.08, 1, 'A<script>', [(0, 0), (2, 0)]),
                         Track(.12, 1, 'B', [(0, .15), (2, .15)]),
                         Track(.12, 1, 'C', [(0, .34), (2, .34)]),
                         Track(.08, 1, 'D', [(10, 0), (12, 0)])],
                 pads=[Pad('P', 1, (1, .55), 'ROUND', .3, .3)],
                 vias=[Via(.3, .6, 'V', (1, .8))])


def test_transitive_coverage_originals_tiers_and_renderers():
    board = fixture()
    before = deepcopy(vars(board))
    report = check(board)
    guide = build_guide(board, as_is=True)
    wanted = [v for v in report['violations'] if v['rule_id'] in _COPPER_RULES]
    cards = guide['copper_cards']
    assert guide['copper_card_count'] == 2
    assert guide['copper_coverage_count'] == len(wanted)
    assert Counter(json.dumps(v, sort_keys=True) for v in wanted) == Counter(
        json.dumps(i['original_violation'], sort_keys=True) for c in cards for i in c['items'])
    assert {'below_limit', 'below_recommended'} <= {i.get('tier') for c in cards for i in c['items']}
    chain = next(c for c in cards if 'track:0' in c['object'])
    assert {'track:0', 'track:1', 'track:2', 'pad:0'} <= set(chain['object'].split('/'))
    assert all('track:3' not in c['object'] for c in cards if c is chain)
    text = ' '.join(chain['manual_steps'])
    assert '先绕线/调整扇出通道，再加宽' in text
    assert '换层' in text and 'DRC' in text
    original = deepcopy(guide['items'])
    assert _copper_cards(board, guide['items']) == cards
    assert guide['items'] == original and vars(board) == before
    html = render_html([guide])
    md = render_markdown(guide)
    report_before = deepcopy(report)
    report_html = _manual_guide_html(board, report['violations'], [], report)
    for c in cards:
        assert escape(_copper_detail(c), quote=True) in html
        assert escape(_copper_detail(c), quote=True) in report_html
        assert _copper_detail(c) in md
        assert all(escape(s, quote=True) in report_html for s in c['manual_steps'])
    assert 'A<script>' not in html and 'A<script>' not in report_html
    assert report == report_before
    assert all(escape(s, quote=True) in report_html for i in guide['items'] for s in i['manual_steps'])


def test_net_case_candidates_kept_with_declaration_evidence():
    for names, status in [(['GND'], 'suspected_same_net'), (['GND', 'gnd'], 'unknown_or_ambiguous'),
                          ([], 'unknown_or_ambiguous')]:
        board = Board(tracks=[Track(.127, 1, n, [(0, y), (2, y)]) for n, y in [('GND', 0), ('gnd', .15)]])
        board.net_table_status, board.net_table_names = 'known', names
        guide = build_guide(board, as_is=True)
        card = guide['copper_cards'][0]
        assert card['coverage_count'] == 1
        assert card['net_identity_candidates'][0]['status'] == status
        assert 'net identity' in ' '.join(card['manual_steps'])
        assert guide['total'] == len(check(board)['violations'])


def test_union_bridge_and_duplicates_do_not_drop_rows():
    board = Board()
    items = [{'rule_id': 'min_clearance', 'object': pair, 'objects': [], 'cannot_auto_fix': [],
              'original_violation': {'object': pair}} for pair in
             ['track:0/track:1', 'pad:0/via:0', 'track:1/pad:0', 'track:0/track:1']]
    before = deepcopy(items)
    cards = _copper_cards(board, items)
    assert len(cards) == 1 and cards[0]['coverage_count'] == 4
    assert items == before
    assert not _copper_cards(board, [])


def test_missing_pour_arc_reason_and_pcb_isolation():
    board = fixture()
    guide = build_guide(board, as_is=True)
    items = deepcopy(guide['items'])
    for i in items:
        i['cannot_auto_fix'] = ['ARC/圆弧；铺铜缓存缺失']
    cards = _copper_cards(board, items)
    assert '验证缺口不等于原告警为假' in ' '.join(cards[0]['manual_steps'])
    board.pcb_index = 2
    second = _copper_cards(board, items)
    assert {c['id'] for c in cards}.isdisjoint(c['id'] for c in second)
