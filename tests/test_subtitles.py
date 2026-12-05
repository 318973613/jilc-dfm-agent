"""Pure SRT formatting tests; no media tools or recordings are needed."""

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "subtitles", Path(__file__).resolve().parents[1] / "scripts/demo/subtitles.py"
)
subtitles = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subtitles)


@pytest.mark.parametrize(
    "seconds,expected",
    [
        (0, "00:00:00,000"),
        (0.3, "00:00:00,300"),
        (1.2345, "00:00:01,235"),
        (59.9996, "00:01:00,000"),
        (3599.9996, "01:00:00,000"),
        (3661.007, "01:01:01,007"),
    ],
)
def test_timestamp(seconds, expected):
    assert subtitles.timestamp(seconds) == expected


@pytest.mark.parametrize("seconds", [-1, float("inf"), float("nan")])
def test_invalid_timestamp(seconds):
    with pytest.raises(ValueError):
        subtitles.timestamp(seconds)


@pytest.mark.parametrize(
    "text",
    [
        "这是嘉立创EDA的DFM检查与自动修复智能体。评委只要一条命令，就能体验 EPRJ3 离线检查、修复和报告。",
        "甲" * 18 + "，" + "乙" * 40 + "。",
        "没有标点的连续中文" * 10,
        "项目已在GitHub开源，欢迎试用。",
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 2,
        "  中文\n字幕\t检查  ",
    ],
)
def test_wrap_preserves_text_and_limits_lines(text):
    lines = subtitles.wrap_text(text)
    assert all(0 < len(line) <= 18 for line in lines)
    assert all(line[0] not in "，。！？；：、" for line in lines)
    assert "".join("".join(lines).split()) == "".join(text.split())


def test_srt_cue_timing_and_two_line_limit():
    text = "甲" * 72
    result = subtitles.generate_srt([(0.3, 8, text), (10.3, 2.533813, "接下来看真实的示例工程。")])
    assert result == (
        "1\n00:00:00,300 --> 00:00:04,300\n" + "甲" * 18 + "\n" + "甲" * 18 + "\n\n"
        "2\n00:00:04,300 --> 00:00:08,300\n" + "甲" * 18 + "\n" + "甲" * 18 + "\n\n"
        "3\n00:00:10,300 --> 00:00:12,834\n接下来看真实的示例工程。\n\n"
    )


def test_punctuation_does_not_create_a_fleeting_orphan_cue():
    text = "它也是一个MCP服务，可以被Codex这样的大模型直接调用。"
    result = subtitles.generate_srt([(81.1, 4.884813, text)])
    blocks = result.strip().split("\n\n")
    assert len(blocks) == 1
    assert len(blocks[0].splitlines()) == 4
    assert "00:01:21,100 --> 00:01:25,985" in result


@pytest.mark.parametrize(
    "segments",
    [
        [(0, 0, "字幕")],
        [(0, 1, "")],
        [(0, 2, "前"), (1, 1, "后")],
        [(0, 0.0001, "字幕")],
    ],
)
def test_invalid_cues(segments):
    with pytest.raises(ValueError):
        subtitles.generate_srt(segments)
