import pytest

from dfm_agent.parser.eprj2 import parse

from .conftest import example_project


def test_quickstart_has_geometry(example_projects_dir):
    project = example_project(example_projects_dir, "示例工程_快速入门.eprj2")
    board = parse(project)
    assert len(board.tracks) > 0
    assert len(board.pads) > 0
    assert len(board.texts) > 0


def test_quickstart_width_is_mm_scale(example_projects_dir):
    project = example_project(example_projects_dir, "示例工程_快速入门.eprj2")
    widths = [track.width for track in parse(project).tracks]
    assert min(widths) >= 0.05
    assert min(widths) <= 2.0


def test_quickstart_outline_is_about_80_by_60_mm(example_projects_dir):
    project = example_project(example_projects_dir, "示例工程_快速入门.eprj2")
    board = parse(project)
    points = [p for outline in board.board_outline for p in outline]
    assert points
    width = max(p[0] for p in points) - min(p[0] for p in points)
    height = max(p[1] for p in points) - min(p[1] for p in points)
    assert sorted((width, height)) == pytest.approx([60, 80], abs=0.1)
