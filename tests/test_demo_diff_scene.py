"""Test actual diff extraction and pure scene layout; never render or encode."""

import copy
import subprocess
import sys
from pathlib import Path

import pytest

from dfm_agent import diff
from dfm_agent.models import Board, Track

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/demo"))
from diff_scene import (  # noqa: E402
    CARD_STARTS,
    COMMAND,
    DURATION,
    FPS,
    GROUPS,
    ROWS_PER_PAGE,
    SIZE,
    TABLE_START,
    collect,
    extract_data,
    frame_layout,
)


@pytest.fixture
def external_pair(tmp_path):
    old, new = tmp_path / "原 工程.json", tmp_path / "修复副本.json"
    Board(tracks=[Track(0.05, 1, "GND", [(5, 5), (10, 5)])]).to_json(old)
    Board(tracks=[Track(0.5, 1, "GND", [(5, 5), (10, 5)])]).to_json(new)
    return old, new


@pytest.fixture
def document(external_pair):
    return collect(*external_pair)


def test_external_projects_use_actual_diff_and_remain_unchanged(external_pair):
    old, new = external_pair
    before = [p.read_bytes() for p in external_pair]
    document = collect(old, new)
    assert document == diff.compare(old.resolve(), new.resolve())
    data = extract_data(document)
    assert data["counts"]["resolved"] > 0
    assert data["counts"]["added"] == 0
    assert data["old_name"] == old.name and data["new_name"] == new.name
    assert data["old_project"] == str(old.resolve())
    assert [p.read_bytes() for p in external_pair] == before
    saved = copy.deepcopy(document)
    extract_data(document)
    assert document == saved


def test_default_runs_try_then_recomputes_diff(monkeypatch):
    from dfm_agent import quickstart

    calls = []
    original = diff.compare

    def compare(old, new, pcb=None):
        result = original(old, new, pcb)
        calls.append((Path(old).name, Path(new).name, result))
        return result

    def data_only_try(output):
        # Exercise the same demo and actual repair while excluding SVG/HTML rendering.
        output.mkdir()
        source = quickstart.generate_demo(output / "demo.eprj2")
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "dfm_agent",
                "fix",
                str(source),
                "--apply",
                "-o",
                str(output / "demo_fixed.eprj2"),
            ],
            cwd=quickstart.Path(__file__).resolve().parents[1],
            capture_output=True,
            check=True,
        )

    monkeypatch.setattr(quickstart, "run_quickstart", data_only_try)
    monkeypatch.setattr(diff, "compare", compare)
    document = collect()
    assert calls[-1][:2] == ("demo.eprj2", "demo_fixed.eprj2")
    assert document == calls[-1][2]
    assert extract_data(document)["counts"]["resolved"] > 0
    assert len(calls) == 1


def test_pcb_selection_is_forwarded(monkeypatch, external_pair):
    calls = []
    original = diff.compare

    def compare(old, new, pcb=None):
        calls.append(pcb)
        return original(old, new, pcb)

    monkeypatch.setattr(diff, "compare", compare)
    collect(*external_pair, pcb="1")
    assert calls == ["1"]


@pytest.mark.parametrize("missing", ["old", "new"])
def test_partial_pair_is_rejected(missing, external_pair):
    old, new = external_pair
    with pytest.raises(ValueError, match="同时"):
        collect(None if missing == "old" else old, None if missing == "new" else new)


@pytest.mark.parametrize("corruption", ["count", "bool", "negative", "rule", "finding", "missing_rule"])
def test_inconsistent_counts_are_rejected(document, corruption):
    if corruption == "count":
        document["counts"]["resolved"] += 1
    elif corruption == "bool":
        document["counts"]["added"] = False
    elif corruption == "negative":
        document["counts"]["added"] = -1
    elif corruption == "rule":
        document["by_rule"][next(iter(document["by_rule"]))]["added"] += 1
    elif corruption == "finding":
        document["resolved"][0]["rule_id"] = "different_rule"
    else:
        document["by_rule"] = {}
    with pytest.raises(ValueError, match="不一致"):
        extract_data(document)


def test_empty_comparison_is_not_replaced_by_demo(tmp_path):
    source = tmp_path / "empty.json"
    Board().to_json(source)
    data = extract_data(collect(source, source))
    assert data["counts"] == dict(added=0, resolved=0, persisting=0)
    assert data["rows"] == ()
    state = frame_layout(data, 9)
    assert state["rows"] == () and state["pages"] == 1


def test_cards_appear_in_order_and_zero_added_is_green(document):
    data = extract_data(document)
    assert (DURATION, FPS, SIZE) == (10, 30, (1920, 1080))
    assert frame_layout(data, 0)["command_chars"] == 0
    assert frame_layout(data, 1.7)["command_chars"] == len(COMMAND)
    assert not frame_layout(data, TABLE_START - 0.01)["table_visible"]
    for i, start in enumerate(CARD_STARTS):
        state = frame_layout(data, start + 0.1)
        assert [c["key"] for c in state["cards"] if c["reveal"]] == [k for k, _ in GROUPS[: i + 1]]
    assert frame_layout(data, 9)["cards"][1]["tone"] == "green"
    data["counts"]["added"] = 3
    assert frame_layout(data, 9)["cards"][1]["tone"] == "orange"


@pytest.mark.parametrize("count", [0, 1, ROWS_PER_PAGE, ROWS_PER_PAGE + 1, 25])
def test_all_rule_rows_are_shown_and_stay_below_cards(document, count):
    data = extract_data(document)
    data["rows"] = tuple(dict(rule_id=f"rule_{i}", added=i, resolved=i, persisting=i) for i in range(count))
    seen = set()
    for n in range(DURATION * FPS):
        state = frame_layout(data, n / FPS)
        left, right = state["left"], state["right"]
        assert left[2] < right[0]
        boxes = [card["box"] for card in state["cards"]]
        for a, b in zip(boxes, boxes[1:], strict=False):
            assert a[2] < b[0]
        assert len(state["rows"]) <= ROWS_PER_PAGE
        for entry in (*state["cards"], *state["rows"]):
            x1, y1, x2, y2 = entry["box"]
            assert right[0] < x1 < x2 < right[2] < SIZE[0]
            assert right[1] < y1 < y2 < right[3] < SIZE[1]
        for entry in state["rows"]:
            assert entry["box"][1] > max(box[3] for box in boxes)
            seen.add(entry["row"]["rule_id"])
    assert seen == {row["rule_id"] for row in data["rows"]}


@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_times_are_rejected(document, seconds):
    with pytest.raises(ValueError, match="有限"):
        frame_layout(extract_data(document), seconds)


def test_layout_is_pure_and_clamps_time_without_rendering(document, monkeypatch):
    import builtins

    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.split(".")[0] in {"PIL", "visuals"}:
            pytest.fail(f"布局不应导入 {name}")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    data = extract_data(document)
    before = copy.deepcopy(data)
    for seconds in (0, 1.5, 2.2, 3, 4, 5, 9.9):
        assert frame_layout(data, seconds) == frame_layout(data, seconds)
    assert frame_layout(data, -1) == frame_layout(data, 0)
    assert frame_layout(data, 100) == frame_layout(data, DURATION)
    assert data == before
