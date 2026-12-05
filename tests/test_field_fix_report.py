"""End-to-end reporting against small projects built directly in tests."""

import json
import sqlite3
import zipfile

import pytest

from scripts.field_fix_report import render_markdown, run_project


def _legacy_track(width_mil=1):
    return ["LINE", "track-1", 0, "N", 1, 0, 0, 500, 0, width_mil, 0]


def make_eprj2(path, width_mil=1):
    rows = [["DOCTYPE", "PCB"], _legacy_track(width_mil)]
    data = "\n".join(json.dumps(row) for row in rows)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES ('pcb-1', 3, ?)", (data,))
    return path


def _v3_record(kind, data, ident=None):
    head = {"type": kind, "ticket": 1}
    if ident:
        head["id"] = json.dumps([kind, ident], separators=(",", ":"))
    return json.dumps(head) + "||" + json.dumps(data) + "|\n"


def make_epro2(path):
    log = "".join(
        [
            _v3_record("DOCHEAD", {"docType": "PCB", "uuid": "pcb-1"}),
            _v3_record(
                "LINE",
                {"netName": "N", "layerId": 1, "startX": 0, "startY": 0, "endX": 500, "endY": 0, "width": 1},
                "track-1",
            ),
        ]
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project2.json", '{"version":3}')
        archive.writestr("board.epru", log)
    return path


def make_old_epro(path, *, track_only=False):
    primitive = _legacy_track() if track_only else ["VIA", "via-1", 0, "N", 1, 0, 0, .3/.0254, .4/.0254]
    board = [["DOCTYPE", "PCB", "1.8"], primitive]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"pcb-1": "Constructed"}}))
        archive.writestr("PCB/pcb-1.epcb", "\n".join(json.dumps(row) for row in board))
    return path


def test_eprj2_pipeline_writes_and_rechecks_external_copy(tmp_path):
    source = make_eprj2(tmp_path / "constructed.eprj2")
    before = source.read_bytes()
    result = run_project(source, tmp_path / "external")

    assert result["status"] == "完成"
    assert result["writeback_status"] == "副本已复检"
    assert result["before_counts"]["min_track_width"]["below_limit"] == 1
    assert result["after_counts"].get("min_track_width", {}).get("below_limit", 0) == 0
    assert result["auto_fixed"] == {"min_track_width": 1}
    assert result["source_unchanged"] and source.read_bytes() == before
    assert result["copy_created"]


def test_epro2_pipeline_writes_and_rechecks_external_copy(tmp_path):
    source = make_epro2(tmp_path / "constructed.epro2")
    original_hash = source.read_bytes()
    result = run_project(source, tmp_path / "external")

    assert result["status"] == "完成"
    assert result["writeback_status"] == "副本已复检"
    assert result["before_counts"]["min_track_width"]["below_limit"] == 1
    assert result["after_counts"].get("min_track_width", {}).get("below_limit", 0) == 0
    assert result["auto_fixed"] == {"min_track_width": 1}
    assert result["source_unchanged"] and source.read_bytes() == original_hash


def test_old_epro_pipeline_writes_and_rechecks_external_copy(tmp_path):
    source = make_old_epro(tmp_path / "constructed.epro")
    before = source.read_bytes()
    result = run_project(source, tmp_path / "external")
    markdown = render_markdown([result], tmp_path)

    assert result["status"] == "完成"
    assert result["writeback_status"] == "副本已复检"
    assert result["before_total"] == 1
    assert result["after_total"] == 0
    assert result["auto_fixed"] == {"min_via_annular_ring": 1}
    assert result["copy_created"]
    assert result["source_unchanged"] and source.read_bytes() == before
    assert "副本已复检" in markdown
    assert "不支持写回" not in markdown


def test_old_epro_rejected_track_reports_real_manual_reason_without_copy(tmp_path):
    source = make_old_epro(tmp_path / "constructed.epro", track_only=True)
    original = source.read_bytes()
    result = run_project(source, tmp_path / "copies")
    assert result["status"] == "完成"
    assert result["writeback_status"] == "无安全可写动作，未生成副本"
    assert not result["copy_created"]
    assert result["before_total"] == result["after_total"] == 1
    assert result["auto_fixed"] == {}
    assert len(result["manual"]) == 1
    assert "widen_track 需在编辑器人工修改" in result["manual"][0]["reason"]
    assert result["source_unchanged"] and source.read_bytes() == original


@pytest.mark.parametrize("suffix", [".epro", ".epro2", ".eprj2"])
def test_no_safe_writable_actions_is_complete_without_copy_or_fake_recheck(tmp_path, monkeypatch, suffix):
    from scripts import field_fix_report as report

    source = tmp_path / f"constructed{suffix}"
    source.write_bytes(b"unchanged source")
    calls = []
    finding = {"rule_id": "min_track_width", "object": "track:0", "tier": "below_limit"}

    def fake_cli(*args):
        calls.append(args)
        if args[0] == "check":
            assert args[1] == str(source)
            return {"violations": [finding]}, None
        assert "--apply" in args and "-o" in args
        return {"verification": {"actions": [{
            "action": "widen_track", "target": "track:0", "status": "applied",
        }]}, "writeback": {"output": None, "manual_actions": [{
            "action": "widen_track", "target": "track:0", "reason": "原生图元映射被拒",
        }]}}, None

    monkeypatch.setattr(report, "_run_cli", fake_cli)
    result = run_project(source, tmp_path / "copies")
    assert [args[0] for args in calls] == ["check", "fix"]
    assert result["status"] == "完成"
    assert result["writeback_status"] == "无安全可写动作，未生成副本"
    assert not result["copy_created"] and not result["errors"]
    assert result["auto_fixed"] == {}
    assert result["before_total"] == result["after_total"] == 1
    assert result["before_counts"] == result["after_counts"]
    assert result["manual"] == [{
        "rule_id": "min_track_width", "target": "track:0", "reason": "原生图元映射被拒",
    }]
    assert result["source_unchanged"] and source.read_bytes() == b"unchanged source"
    markdown = render_markdown([result], tmp_path)
    assert "无安全可写动作，未生成副本" in markdown
    assert "修后计数沿用原工程检查结果，不代表副本复检" in markdown


def test_missing_copy_without_writer_confirmation_is_failure(tmp_path, monkeypatch):
    from scripts import field_fix_report as report

    source = make_old_epro(tmp_path / "constructed.epro")
    monkeypatch.setattr(report, "_run_cli", lambda *args: ({"violations": []}, None))
    result = run_project(source, tmp_path / "copies")
    assert result["status"] == "失败"
    assert result["after_total"] is None
    assert result["auto_fixed"] == {}
    assert result["errors"] == ["写回未生成预期副本"]


def test_board_filters_cover_ranges_lists_and_missing_numbers(tmp_path):
    import pytest

    from scripts.field_fix_report import _find_project_files, _select_boards

    for name in ("01-one.epro2", "02-two.epro", "08-eight.epro", "1.epru", "notes.json"):
        (tmp_path / name).touch()
    paths = _find_project_files([tmp_path, tmp_path / "01-one.epro2"])
    assert [p.name for p in paths] == ["01-one.epro2", "02-two.epro", "08-eight.epro"]
    assert _select_boards(paths, None) == paths
    assert _select_boards(paths, ["1-2", "02,08"]) == paths
    assert _select_boards(paths, ["02"])[0].name == "02-two.epro"
    for selectors in (["03"], ["02-01"], ["0"], ["100"], ["01,,02"], ["all"]):
        with pytest.raises(ValueError):
            _select_boards(paths, selectors)


def test_parallel_projects_isolate_same_named_copies_and_preserve_order(tmp_path, monkeypatch):
    from pathlib import Path
    from threading import Barrier

    from scripts import field_fix_report as report

    barrier = Barrier(2)

    def fake_run(path, directory):
        directory.mkdir(parents=True)
        (directory / path.name).write_text(str(path))
        barrier.wait(timeout=5)  # Sequential execution would deadlock instead of testing concurrency.
        return {"path": path, "copy": directory / path.name, "status": "完成", "elapsed_seconds": 0.1}

    monkeypatch.setattr(report, "run_project", fake_run)
    paths = [Path("a/01-same.epro2"), Path("b/01-same.epro2")]
    results = report.run_projects(paths, tmp_path, jobs=2)
    assert [result["path"] for result in results] == paths
    assert results[0]["copy"] != results[1]["copy"]
    assert [result["copy"].read_text() for result in results] == [str(path) for path in paths]


def test_success_accounting_separates_pcbs_and_writer_rejections():
    from scripts.field_fix_report import _actions, _summarize_actions, _violations

    def action(rule="min_silk_height", kind="increase_silk_height"):
        return {"rule_id": rule, "action": kind, "target": "text:0", "status": "applied"}

    payload = {"pcbs": [
        {"name": "same", "check": {"verification": {"actions": [action()]}}},
        {"name": "same", "check": {
            "verification": {"actions": [action(), action("min_silk_width", "increase_silk_width")]},
            "writeback": {"manual_actions": [{
                "action": "increase_silk_width", "target": "text:0", "reason": "无法映射原生图元",
            }]},
        }},
    ]}
    remaining = _violations({"pcbs": [
        {"check": {"violations": []}},
        {"check": {"violations": [{"rule_id": "min_silk_height", "object": "text:0"}]}},
    ]})
    fixed, manual = _summarize_actions(_actions(payload), [], remaining)
    assert fixed == {"min_silk_height": 1}
    assert len(manual) == 2
    assert {item["rule_id"] for item in manual} == {"min_silk_height", "min_silk_width"}
    assert "无法映射原生图元" in {item["reason"] for item in manual}


def test_recheck_failure_never_claims_success(tmp_path, monkeypatch):
    from scripts import field_fix_report as report

    source = make_epro2(tmp_path / "01-constructed.epro2")
    original = source.read_bytes()
    calls = []

    def fake_cli(*args):
        calls.append(args)
        if args[0] == "fix":
            from pathlib import Path

            Path(args[args.index("-o") + 1]).write_bytes(original)
            return {"verification": {"actions": [{
                "action": "widen_track", "rule_id": "min_track_width", "target": "track:0", "status": "applied",
            }]}}, None
        if len(calls) == 1:
            return {"violations": [{"rule_id": "min_track_width", "object": "track:0", "tier": "below_limit"}]}, None
        return None, "复检失败"

    monkeypatch.setattr(report, "_run_cli", fake_cli)
    result = report.run_project(source, tmp_path / "copies")
    assert result["status"] == "失败"
    assert result["auto_fixed"] == {}
    assert result["after_total"] is None
    assert result["manual"][0]["reason"] == "副本未完成复检，未确认已修复"
    assert source.read_bytes() == original
    assert result["source_unchanged"]


def test_report_has_requested_columns_and_zero_for_resolved_rules(tmp_path):
    from datetime import date

    source = make_eprj2(tmp_path / "01-constructed.eprj2")
    result = run_project(source, tmp_path / "copies")
    markdown = render_markdown([result], tmp_path, date(2026, 12, 5), jobs=2, elapsed_seconds=1.23)
    assert "| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 Top 原因 |" in markdown
    assert "| `min_track_width` | 1 | 0 | 0 | 0 | 1 |" in markdown
    assert "`min_track_width` 1" in markdown
    assert "2026-12-05" in markdown
    assert "并行数：2；整批墙钟耗时：1.23s" in markdown
    assert result["source_sha256_before"] in markdown
    assert "0 项" in markdown
    assert "修前 1 → 修后 0" in markdown
    assert "动作共 1 项" in markdown
    assert "1/1，原文件全部不变" in markdown
    assert "样本来源与许可证记录" in markdown
    assert "离线结果不等同于桌面编辑器 DRC" in markdown


def test_main_filters_inputs_and_cleans_external_copies(tmp_path, monkeypatch):
    import sys

    from scripts import field_fix_report as report

    source = make_epro2(tmp_path / "01-constructed.epro2")
    make_old_epro(tmp_path / "02-legacy.epro")
    output = tmp_path / "report.md"
    original_run = report.run_project
    copies = []

    def capture(path, directory):
        copies.append(directory)
        return original_run(path, directory)

    monkeypatch.setattr(report, "run_project", capture)
    monkeypatch.setattr(
        sys, "argv", ["field_fix_report", str(tmp_path), "--boards", "01", "--jobs", "2", "-o", str(output)]
    )
    assert report.main() == 0
    assert source.name in output.read_text()
    assert "02-legacy.epro" not in output.read_text()
    assert copies and all(not path.exists() for path in copies)


def test_invalid_jobs_does_not_touch_output(tmp_path, monkeypatch):
    import sys

    import pytest

    from scripts import field_fix_report as report

    output = tmp_path / "report.md"
    output.write_text("existing report")
    monkeypatch.setattr(sys, "argv", ["field_fix_report", str(tmp_path), "--jobs", "0", "-o", str(output)])
    with pytest.raises(SystemExit, match="2"):
        report.main()
    assert output.read_text() == "existing report"
