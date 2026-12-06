"""The HTML guide is a complete, escaped, offline document."""

import re
import subprocess
import sys
from copy import deepcopy
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import pytest

from dfm_agent.manual_guide import build_guide, render_html
from dfm_agent.models import Board

FIXTURE = Path(__file__).parent / "fixtures" / "bad_board.json"


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.parents = []
        self.stack = []
        self.text = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self.parents.append(self.stack[-1][1] if self.stack else {})
        if tag not in {'meta', 'link', 'br', 'hr', 'img', 'input'}:
            self.stack.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.text.append(data)

    def elements(self, name, css_class=None):
        return [attrs for tag, attrs in self.tags if tag == name and
                (css_class is None or css_class in attrs.get("class", "").split())]


@pytest.fixture
def guide():
    return build_guide(Board.from_json(FIXTURE))


def test_structure_counts_categories_and_complete_evidence(guide):
    original = deepcopy(guide)
    text = render_html([guide])
    doc = Document(text)
    assert text.startswith('<!doctype html>')
    assert len(doc.elements('head')) == len(doc.elements('body')) == len(doc.elements('main')) == 1
    assert doc.elements('meta')[1]['content'] == 'width=device-width, initial-scale=1'
    assert len(doc.elements('div', 'metric')) == 3
    metric_children = [attrs for (_, attrs), parent in zip(doc.tags, doc.parents, strict=True)
                       if parent.get('class') == 'metrics']
    assert len(metric_children) == 3
    assert all(attrs.get('class') == 'metric' for attrs in metric_children)
    assert '剩余条数' in text and '类别数' in text and '低于加工极限' in text
    assert len(doc.elements('section', 'category')) == len(guide['summary']['categories'])
    assert len(doc.elements('details', 'finding')) == len(doc.elements('button')) == guide['total']
    assert len(doc.elements('summary')) == guide['total']
    ids = [attrs['id'] for _, attrs in doc.tags if 'id' in attrs]
    assert len(ids) == len(set(ids))
    assert all(a['href'][1:] in ids for a in doc.elements('a'))
    assert text.index('<table>') < text.index('<details')
    for item in guide['items']:
        for value in [item['object'], *item['manual_steps'], item['consequence'], item['rule_note']]:
            if value:
                assert escape(str(value), quote=True) in text
    assert guide == original


def test_all_untrusted_text_escaped_including_attributes(guide):
    payload = '\"><img src="https://evil.invalid/x" onerror="alert(1)"><script>&\' &quot;'
    guide['pcb'] = payload
    guide['accept_moves'] = payload
    guide['diagnostics'] = {'unknown_primitives': {payload: 1}}
    for key in ['profile', 'copper', 'edge', 'process']:
        guide[key] = payload
    for row in guide['summary']['workload_order']:
        for key in ['rule_name', 'effort', 'operation']:
            row[key] = payload
        row['severity'] = [payload]
    for item in guide['items']:
        for key in ['object', 'severity', 'consequence', 'source', 'limit_source_url', 'rule_note', 'approximation']:
            item[key] = payload
        item['cannot_auto_fix'] = [payload]
        item['manual_steps'] = [payload]
        for obj in item['objects']:
            for key in ['type', 'reference', 'source_id', 'net', 'layer', 'component']:
                obj[key] = payload
    text = render_html([guide])
    doc = Document(text)
    assert payload not in text
    assert escape(payload, quote=True) in text
    assert '&amp;quot;' in text  # Literal entity must survive exactly once.
    assert not doc.elements('img')
    assert len(doc.elements('script')) == 1
    assert all(not key.startswith('on') for _, attrs in doc.tags for key in attrs)
    assert payload in ''.join(doc.text)


def test_offline_without_external_resources_or_links(guide):
    text = render_html([guide])
    doc = Document(text)
    assert not doc.elements('link') and not doc.elements('iframe')
    for _, attrs in doc.tags:
        assert not {'src', 'srcset', 'poster', 'action'} & attrs.keys()
        if 'href' in attrs:
            assert attrs['href'].startswith('#')
    assert not re.search(r'@import|url\s*\(|fetch\s*\(|XMLHttpRequest|https?://',
                         '\n'.join(re.findall(r'<(?:style|script)[^>]*>(.*?)</(?:style|script)>', text, re.S)))
    assert len(doc.elements('style')) == len(doc.elements('script')) == 1
    assert 'navigator.clipboard.writeText' in text
    assert "document.execCommand('copy')" in text
    assert '@media(max-width:700px)' in text


def test_coordinates_missing_location_long_points_and_multiple_pcbs(guide):
    first = guide['items'][0]
    first['position'] = {'mm': [99, -98.5], 'mil': [100, -200]}
    first['objects'][0]['positions'] = [{'mm': [n, n], 'mil': [n, n]} for n in range(7)]
    guide['items'][1]['position'] = None
    text = render_html([guide, guide])
    doc = Document(text)
    buttons = doc.elements('button')
    assert sum(b.get('data-copy') == '(99, -98.5) mm / (100, -200) mil' for b in buttons) == 2
    disabled = [b for b in buttons if 'disabled' in b]
    assert len(disabled) == 2 and all('data-copy' not in b for b in disabled)
    assert '共 7 个折点（仅列前 3 个）' in text
    assert '无定位坐标，请按对象定位' in text
    assert len(doc.elements('article')) == 2
    ids = [attrs['id'] for _, attrs in doc.tags if 'id' in attrs]
    assert len(ids) == len(set(ids))
    assert all(a['href'][1:] in ids for a in doc.elements('a'))


def test_empty_guide_and_category_grouping(guide):
    empty = render_html([build_guide(Board())])
    assert '无剩余违规' in empty and not Document(empty).elements('details')
    # A category can contain both priority tiers; it must still appear once.
    same_rule = [i for i in guide['items'] if i['rule_id'] == 'outside_board']
    same_rule[0]['tier'] = 'below_limit'
    same_rule[1]['tier'] = 'below_recommended'
    text = render_html([guide])
    assert len(Document(text).elements('section', 'category')) == len(guide['summary']['categories'])
    assert '低于加工极限（优先）' in text and '推荐值/人工复核' in text


@pytest.mark.parametrize('options,filename,is_html', [
    (['--format', 'html'], None, True),
    (['--format', 'html'], 'guide.txt', True),
    ([], 'guide.html', True),
    ([], 'guide.htm', True),
    (['--format', 'md'], 'guide.html', False),
])
def test_cli_explicit_html_stdout_suffix_and_format_precedence(tmp_path, options, filename, is_html):
    command = [sys.executable, '-m', 'dfm_agent', 'guide', str(FIXTURE), *options]
    output = tmp_path / filename if filename else None
    if output:
        command.extend(['-o', str(output)])
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    text = output.read_text() if output else result.stdout
    assert text.startswith('<!doctype html>') == is_html
    if is_html:
        assert len(Document(text).elements('main')) == 1
    else:
        assert text.startswith('# 人工修复清单')
