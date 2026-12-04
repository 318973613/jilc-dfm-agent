import json
from pathlib import Path

import pytest

from dfm_agent.parser.eprj2 import parse

EXAMPLES = {
    "3d-shell": ("示例工程_3D外壳设计.eprj2", None),
    "fpc-reinforcement": ("示例工程_FPC补强设计.eprj2", {"tracks": 16, "vias": 0, "pads": 36, "texts": 0}),
    "color-silkscreen": ("示例工程_彩色丝印设计.eprj2", {"tracks": 22, "vias": 4, "pads": 22, "texts": 0}),
    "quickstart": ("示例工程_快速入门.eprj2", {"tracks": 98, "vias": 0, "pads": 83, "texts": 52}),
    "panel-print": ("示例工程_面板打印设计.eprj2", None),
}


@pytest.mark.parametrize("name", EXAMPLES)
def test_example_stats(name, example_projects_dir):
    filename, expected = EXAMPLES[name]
    source = example_projects_dir / filename
    if not source.is_file():
        pytest.skip(f"Official example is unavailable: {source} (set DFM_EXAMPLE_PROJECTS)")
    if expected is None:
        with pytest.raises(ValueError, match="no PCB document"):
            parse(source)
        return
    board = parse(source)
    actual = {k: len(getattr(board, k)) for k in expected}
    assert actual == expected
    artifact = json.loads((Path(__file__).parents[1] / "samples" / name / "stats.json").read_text())
    assert all(artifact[k] == v for k, v in expected.items())


def example(name, directory):
    source = directory / EXAMPLES[name][0]
    if not source.is_file():
        pytest.skip(f"Official example is unavailable: {source} (set DFM_EXAMPLE_PROJECTS)")
    return parse(source)


def test_quickstart_real_geometry_and_silk(example_projects_dir):
    b = example("quickstart", example_projects_dir)
    assert len(b.board_outline[0]) == 5
    for actual, expected in zip(b.board_outline[0], [(0, 0), (80, 0), (80, -60), (0, -60), (0, 0)], strict=False):
        assert actual == pytest.approx(expected, abs=1e-5)
    assert all(0 < p.xy[0] < 80 and -60 < p.xy[1] < 0 for p in b.pads)
    assert sum(p.component is not None for p in b.pads) == 82
    assert all(t.layer in (3, 4) and t.height > 0 for t in b.texts)
    assert sum(t.text == "DC1" for t in b.texts) == 1
    assert any(t.xy[0] > 80 for t in b.texts)  # Actual tutorial annotations, never moved.
    assert b.pads[0].width == pytest.approx(1.524)
    assert b.pads[0].hole == pytest.approx(0.9144)


def test_color_real_bottom_pads_connect_short_traces(example_projects_dir):
    from dfm_agent.rules.engine import check

    b = example("color-silkscreen", example_projects_dir)
    assert not [
        v
        for v in check(b)["violations"]
        if v["rule_id"] in ("isolated_short_trace", "copper_to_board_edge", "pad_track_clearance")
    ]
    assert all(p.layer == 2 for p in b.pads)
