import os
from pathlib import Path
import pytest
from dfm_agent.parser.eprj2 import parse

PROJECT = Path(os.environ.get("DFM_EPRJ2", "/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2"))
pytestmark = pytest.mark.skipif(not PROJECT.exists(), reason="example .eprj2 project not available")


def test_quickstart_has_geometry():
    board = parse(PROJECT)
    assert len(board.tracks) > 0
    assert len(board.pads) > 0
    assert len(board.texts) > 0


def test_quickstart_width_is_mm_scale():
    widths = [track.width for track in parse(PROJECT).tracks]
    assert min(widths) >= 0.05
    assert min(widths) <= 2.0
