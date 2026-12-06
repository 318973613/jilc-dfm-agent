"""Exercise real guide extraction and frame layout only; never encode a movie."""

import copy
import hashlib
import shutil
import sys
from collections import Counter
from pathlib import Path

import pytest

from dfm_agent import manual_guide
from dfm_agent.parser import parse_all
from dfm_agent.quickstart import generate_demo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/demo"))
from guide_scene import (  # noqa: E402
    DETAIL_START,
    DURATION,
    FPS,
    ROWS_PER_PAGE,
    SIZE,
    SUMMARY_START,
    collect,
    extract_data,
    frame_layout,
)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 不可用，跳过演示场景测试")


@pytest.fixture(scope="module")
def demo_document():
    return collect()


@pytest.fixture
def document(demo_document):
    return copy.deepcopy(demo_document)


def test_demo_uses_actual_manual_guide(document, tmp_path):
    source = generate_demo(tmp_path / "expected_demo.eprj2")
    expected = manual_guide.build_guide(parse_all(source)[0])
    data = extract_data(document)
    assert data["total"] == expected["total"]
    assert data["before"] == expected["violations_before"]
    assert {r["rule_id"]: r["count"] for r in data["rows"]} == expected["summary"]["categories"]
    item = next(
        i
        for i in expected["items"]
        if i["object"] == data["example"]["object"] and i["rule_id"] == data["example"]["rule_id"]
    )
    for field in ("position", "cannot_auto_fix", "manual_steps"):
        assert data["example"][field] == item[field]


def test_extraction_does_not_mutate_evidence_or_project(tmp_path):
    source = generate_demo(tmp_path / "demo.eprj2")
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    document = collect(source)
    saved = copy.deepcopy(document)
    extract_data(document)
    assert document == saved
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_external_json_is_computed_not_replaced_by_demo(tmp_path):
    source = tmp_path / "external board.json"
    source.write_text('{"tracks": [], "vias": [], "pads": []}', encoding="utf-8")
    original = source.read_bytes()
    data = extract_data(collect(source))
    assert data["source"] == str(source)
    assert data["command_source"] == "'external board.json'"
    assert data["total"] == 0
    assert data["rows"] == () and data["example"] is None
    assert source.read_bytes() == original


def test_native_project_and_pcb_selection_use_parser_and_manual_guide(monkeypatch, tmp_path):
    from dfm_agent import parser

    source = generate_demo(tmp_path / "native.eprj2")
    before = source.read_bytes()
    called = []
    original = parser.parse_all

    def read(path, pcb):
        called.append((path, pcb))
        return original(path, pcb)

    monkeypatch.setattr(parser, "parse_all", read)
    document = collect(source, "1")
    expected = manual_guide.build_guide(original(source, "1")[0])
    assert document["pcbs"] == [expected]
    assert called == [(source.resolve(), "1")]
    assert source.read_bytes() == before


def test_multiple_pcbs_aggregate_actual_remaining_items(document):
    document["pcbs"].append(copy.deepcopy(document["pcbs"][0]))
    document["pcbs"][1]["pcb"] = "second"
    document["total"] *= 2
    data = extract_data(document)
    expected = Counter(item["rule_id"] for guide in document["pcbs"] for item in guide["items"])
    assert {r["rule_id"]: r["count"] for r in data["rows"]} == dict(expected)
    assert data["total"] == sum(expected.values())
    assert len(data["pcbs"]) == 2


@pytest.mark.parametrize("field", ["total", "categories", "workload_order", "before", "pcb_total"])
def test_inconsistent_counts_fail_closed(document, field):
    if field == "total":
        document["total"] += 1
    elif field == "categories":
        document["pcbs"][0]["summary"][field] = {}
    elif field == "before":
        document["pcbs"][0]["violations_before"] = -1
    elif field == "pcb_total":
        document["pcbs"][0]["total"] += 1
    else:
        document["pcbs"][0]["summary"][field][0]["count"] += 1
    with pytest.raises(ValueError):
        extract_data(document)


def test_timing_and_summary_rows_stay_inside_frame(document):
    data = extract_data(document)
    assert (DURATION, FPS, SIZE) == (12, 30, (1920, 1080))
    assert frame_layout(data, 0)["command_chars"] == 0
    assert frame_layout(data, 1.4)["command_chars"] == len("$ dfm-agent guide")
    assert not frame_layout(data, SUMMARY_START - 0.01)["rows"]
    assert frame_layout(data, SUMMARY_START)["rows"]
    assert frame_layout(data, DETAIL_START)["detail"] == 0
    assert frame_layout(data, DETAIL_START + 0.31)["detail"] == 1
    for n in range(DURATION * FPS):
        state = frame_layout(data, n / FPS)
        left, right = state["left"], state["right"]
        assert left[2] < right[0]
        for entry in state["rows"]:
            x1, y1, x2, y2 = entry["box"]
            assert right[0] < x1 < x2 < right[2]
            assert right[1] < y1 < y2 < right[3]


@pytest.mark.parametrize("count", [1, ROWS_PER_PAGE, ROWS_PER_PAGE + 1, ROWS_PER_PAGE * 3 + 1])
def test_large_category_tables_page_without_losing_rows(document, count):
    data = extract_data(document)
    data["rows"] = tuple(dict(rule_id=str(i), rule_name=f"规则 {i}", count=i + 1, effort="复核") for i in range(count))
    seen = set()
    for n in range(int(DETAIL_START * FPS)):
        state = frame_layout(data, n / FPS)
        assert len(state["rows"]) <= ROWS_PER_PAGE
        seen.update(entry["row"]["rule_id"] for entry in state["rows"])
    assert seen == {row["rule_id"] for row in data["rows"]}


def test_missing_diagnostics_and_positions_are_not_fabricated(document):
    guide = document["pcbs"][0]
    guide["diagnostics"] = {"unknown_primitives": {"UNKNOWN": 8}}
    for item in guide["items"]:
        item["position"] = None
    data = extract_data(document)
    assert data["notes"]
    assert data["example"]["position"] is None


@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), -float("inf")])
def test_layout_rejects_nonfinite_times(document, seconds):
    with pytest.raises(ValueError, match="有限"):
        frame_layout(extract_data(document), seconds)


def test_layout_is_pure_and_clamps_times_without_rendering(document, monkeypatch):
    import builtins

    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name in {"PIL", "visuals", "subprocess"}:
            pytest.fail(f"纯布局计算不应导入 {name}")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    data = extract_data(document)
    saved = copy.deepcopy(data)
    for seconds in (0, 0.15, 1.5, 3, 6.5, 7.35, 9, 11.9):
        assert frame_layout(data, seconds) == frame_layout(data, seconds)
    assert data == saved
    assert frame_layout(data, -10) == frame_layout(data, 0)
    assert frame_layout(data, 100) == frame_layout(data, DURATION)


def test_empty_board_layout_and_no_pcbs(document):
    data = extract_data(document)
    data.update(rows=(), total=0, example=None)
    state = frame_layout(data, 10)
    assert state["rows"] == () and state["pages"] == 1 and state["detail"] == 1
    document["pcbs"] = []
    with pytest.raises(ValueError, match="没有 PCB"):
        extract_data(document)


def test_example_prefers_coordinates_even_in_another_category(document):
    guide = document["pcbs"][0]
    leading = guide["summary"]["workload_order"][0]["rule_id"]
    for item in guide["items"]:
        if item["rule_id"] == leading:
            item["position"] = None
    assert extract_data(document)["example"]["position"] is not None


def test_display_argument_omits_sandbox_paths_but_keeps_provenance(document):
    document["source"] = "/workspace/work/fieldtest/04-外部 工程.epro2"
    data = extract_data(document)
    assert data["source"] == document["source"]
    assert data["command_source"] == "'04-外部 工程.epro2'"
    assert "/workspace/" not in data["command_source"]
