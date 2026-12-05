"""Focused checks for the narration-led demo, without invoking the full local CI."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("PIL", reason="演示视频依赖 Pillow，CI 未安装时跳过")

sys.path.insert(0, str(Path(__file__).parent))
import visuals  # noqa: E402


def timeline(tmp_path, rows):
    path = tmp_path / "voice.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def test_recording_manifest_uses_durations_and_keeps_overlap(tmp_path):
    rows = [[0.3, 10, "片头"], [10.3, 16, "报告"], [26.2, 4.3, "工程"]]
    assert visuals.load_timeline(timeline(tmp_path, rows)) == rows
    assert visuals.subtitle_index(rows, 26.15) == 1
    assert visuals.subtitle_index(rows, 26.2) == 2
    assert visuals.subtitle_index(rows, 30.6) is None


@pytest.mark.parametrize(
    "rows",
    [
        [],
        {},
        [None],
        [[0, 0, "x"]],
        [[True, 1, "x"]],
        [[0, float("nan"), "x"]],
        [[0, 1, ""]],
        [[0, 1, "x"], [0, 2, "y"]],
        [[111, 2, "x"]],
    ],
)
def test_bad_timeline_rejected(tmp_path, rows):
    with pytest.raises(ValueError):
        visuals.load_timeline(timeline(tmp_path, rows))


def test_easing_is_clamped_symmetric_and_smooth():
    assert visuals.ease(-1) == 0
    assert visuals.ease(2) == 1
    assert visuals.ease(0.5) == 0.5
    assert visuals.ease(0.001) < 0.00001
    assert visuals.ease(0.25) == pytest.approx(1 - visuals.ease(0.75))


def test_subtitle_safe_area_and_glyphs():
    try:
        layers = visuals.caption_layers([[0, 10, "这是嘉立创EDA的DFM检查与自动修复智能体。" * 3]])
    except SystemExit:
        pytest.skip("System CJK font unavailable")
    assert layers[0].size == (1920, 144)
    assert layers[0].mode == "RGBA"
    assert layers[0].getpixel((0, 0))[3] == 0
    assert layers[0].getbbox()[3] <= 144


def test_evidence_is_real_repeatable_and_source_untouched(tmp_path, monkeypatch):
    source = tmp_path / "input.eprj2"
    visuals.core.make_synthetic_eprj2(source)
    original = hashlib.sha256(source.read_bytes()).digest()
    monkeypatch.setattr(visuals.core, "OUT", tmp_path / "generated")
    for _ in range(2):
        evidence, out = visuals.collect(source)
        summary = json.loads((out / "summary.json").read_text())
        assert (summary["violations_before"], summary["violations_after"]) == (4, 2)
        assert summary["original_unchanged"]
        assert "发现违规：0 条" in evidence["synth_after"][1]
        assert evidence["try"][0] == "dfm-agent try --format eprj3 -o out/"
        assert hashlib.sha256(source.read_bytes()).digest() == original
        assert (out / "board.svg").is_file()
        assert (out / "report.html").is_file()


def test_board_sequence_visits_four_locations_then_same_position_after():
    for index in range(4):
        assert visuals.board_phase(index * 1.375 + 0.2, 5.5) == pytest.approx((index, 0.2 / 1.375, False))
        actual, _, after = visuals.board_phase(index * 1.375 + 1.1, 5.5)
        assert (actual, after) == (index, True)
    assert visuals.board_phase(5.5, 5.5) == (3, 1, True)


def test_board_dimensions_come_from_verified_actions(tmp_path):
    violations = [
        dict(object="track:9", measured_mm=0.045, threshold_mm=0.14),
        dict(object="via:2", measured_mm=0.02, threshold_mm=0.11),
    ]
    actions = [
        dict(target="via:2", before=0.32, after=0.52, status="applied"),
        dict(target="track:9", before=0.045, after=0.14, status="applied"),
    ]
    (tmp_path / "check_before.json").write_text(json.dumps(dict(violations=violations)))
    (tmp_path / "fix_apply.json").write_text(json.dumps(dict(verification=dict(actions=actions))))
    evidence = visuals.board_evidence(tmp_path)
    assert evidence[0]["repair"]["after"] == 0.14
    assert evidence[1]["measured_mm"] == 0.02
    assert evidence[1]["repair"]["after"] == 0.52


def test_all_scene_titles_use_shared_300ms_entry():
    try:
        image = visuals.shell("标题", "副标题")
    except SystemExit:
        pytest.skip("System CJK font unavailable")
    scene = dict(start=0, end=2, image=image, mode="", heading=image.crop((80, 88, 1840, 248)))
    assert visuals.TITLE_SECONDS == 0.3
    assert visuals.CROSSFADE_FRAMES == 12
    first = visuals.render_frame(scene, 0)
    settled = visuals.render_frame(scene, 0.3)
    assert first.crop((80, 88, 1840, 248)).tobytes() == visuals.background().crop((80, 88, 1840, 248)).tobytes()
    assert settled.tobytes() == image.tobytes()
    assert first.crop((0, 264, 1920, 1080)).tobytes() == image.crop((0, 264, 1920, 1080)).tobytes()
    assert visuals.ease_out(0.5) == 0.875
    assert visuals.ease_out(-1) == 0
    assert visuals.ease_out(2) == 1
