"""Frozen per-PCB expectations from five official projects, never binary fixtures."""
import json
import os
from pathlib import Path
import sqlite3
import warnings

import pytest

from dfm_agent.parser import parse_all
from dfm_agent.parser.common import ProjectError

GOLDEN = json.loads((Path(__file__).parent / 'fixtures/parser_official_golden.json').read_text(encoding='utf-8'))
ROOT = Path(os.environ.get('DFM_EXAMPLE_PROJECTS', str(Path.home() / 'LCEDA-Pro/example-projects')))


def test_five_official_goldens_are_recorded():
    assert len(GOLDEN['projects']) == 5
    assert sorted(p['pcb_count'] for p in GOLDEN['projects']) == [0, 0, 1, 1, 2]


@pytest.mark.parametrize('expected', GOLDEN['projects'], ids=lambda p: p['file'])
def test_official_per_pcb_golden(expected):
    source = ROOT / expected['file']
    if not source.exists():
        pytest.skip(f'官方工程未安装；设置 DFM_EXAMPLE_PROJECTS：{source}')
    # Independent schema-level count, not the parser's own interpretation.
    with sqlite3.connect(source.as_uri() + '?mode=ro&immutable=1', uri=True) as db:
        assert db.execute('SELECT count(*) FROM documents WHERE docType=3').fetchone()[0] == expected['pcb_count']
    if not expected['pcb_count']:
        with pytest.raises(ProjectError, match='no PCB document'):
            parse_all(source)
        return
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        boards = parse_all(source)
    assert len(boards) == expected['pcb_count']
    for board, golden in zip(boards, expected['pcbs']):
        assert (board.pcb_index, board.pcb_name) == (golden['index'], golden['name'])
        actual = {}
        for key in golden['counts']:
            if key == 'fills':
                actual[key] = sum(p.kind == 'fill' for p in board.copper_polygons)
            elif key == 'teardrops':
                actual[key] = sum(p.kind == 'teardrop' for p in board.copper_polygons)
            else:
                actual[key] = len(getattr(board, key))
        assert actual == golden['counts']
        points = [p for ring in board.board_outline for p in ring]
        size = [max(p[i] for p in points) - min(p[i] for p in points) for i in (0, 1)] if points else None
        assert size == pytest.approx(golden['outline_size_mm'], abs=1e-5)
        assert board.parser_info['unknown_primitives'] == golden['unknown_primitives']
        # Selection must return precisely the same per-PCB geometry, never both boards.
        for selector in (str(golden['index']), golden['name']):
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                selected = parse_all(source, pcb=selector)
            assert len(selected) == 1
            assert selected[0].to_dict() == board.to_dict()
