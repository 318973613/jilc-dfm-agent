import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from dfm_agent.desktop import count_drc_violations, run_workflow
from tests.test_parser_eprj3 import make_eprj3_dfm_fixture


def _project(path, line_width=2):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (docType INTEGER, dataStr TEXT)")
        record = ["LINE", "line-1", 0, "N", 1, 0, 0, 100, 0, line_width]
        db.execute("INSERT INTO documents VALUES (3, ?)", (json.dumps(record) + "\n",))


def _fake_cli(path):
    path.write_text(
        """#!/usr/bin/env python3
import json, os, pathlib, sys
a = sys.argv[1:]
if a == ['--help']:
    print('JLCEDA Pro CLI 4.1.126.e878aa07')
    raise SystemExit(0)
if a and a[0] == 'open':
    log = os.environ.get('DFM_TEST_OPEN_LOG')
    if log:
        with open(log, 'a', encoding='utf-8') as f: f.write(a[a.index('--path') + 1] + '\\n')
    print(json.dumps({'ok': True, 'value': {'sessionId': 'mock-session'}}))
    raise SystemExit(0)
if a[:2] == ['session', 'close']:
    print(json.dumps({'ok': True, 'value': True}))
    raise SystemExit(0)
if a and a[0] == 'invoke':
    code = pathlib.Path(a[a.index('--code-file') + 1])
    name = code.name
    text = code.read_text(encoding='utf-8')
    log = os.environ.get('DFM_TEST_INVOKE_LOG')
    if log:
        with open(log, 'a', encoding='utf-8') as f: f.write(name + '\\n' + text + '\\n---\\n')
    if name == 'open-and-activate.js':
        value = {'ready': True, 'uuid': 'pcb-1', 'tab': 'tab-1', 'activated': True, 'documentReady': True}
    elif name == 'drc-before.js':
        value = {'total': 2} if os.environ.get('DFM_TEST_UNKNOWN_DRC') else [{'rule': 'mock-a'}, {'rule': 'mock-b'}]
    elif name == 'drc-after.js':
        value = [{'rule': 'mock-a'}]
    elif 'getGerberFile' in text:
        root = pathlib.Path(os.environ['DFM_TEST_OUTPUT_ROOT'])
        folders = sorted(root.glob('desktop-verify-*/gerber'))
        folder = folders[-1]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'mock-gerber.zip').write_bytes(b'mock-gerber')
        value = {'fileReturned': True, 'suggestedName': 'dfm-agent-gerber'}
    else:
        value = {'callCompleted': True}
    print(json.dumps({'ok': True, 'value': value}))
    raise SystemExit(0)
print(json.dumps({'ok': False, 'error': 'unexpected command: ' + repr(a)}))
raise SystemExit(2)
""",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def test_count_drc_violations_only_counts_observed_lists():
    assert count_drc_violations([{}, {}]) == 2
    assert count_drc_violations({"violations": [{}]}) == 1
    assert count_drc_violations({"total": 8, "checks": []}) is None


def test_mock_workflow_copies_and_backs_up_before_reporting_observed_results(tmp_path, monkeypatch):
    project_dir = tmp_path / "工程 文件"
    project_dir.mkdir()
    source = project_dir / "主板.eprj2"
    _project(source)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    tools_dir = tmp_path / "工具 路径"
    tools_dir.mkdir()
    cli = _fake_cli(tools_dir / "lceda-pro")
    output = tmp_path / "验证 输出"
    log = tmp_path / "调用 日志.log"
    monkeypatch.setenv("DFM_TEST_OUTPUT_ROOT", str(output))
    monkeypatch.setenv("DFM_TEST_INVOKE_LOG", str(log))

    def save_copy(_prompt):
        copies = list(output.rglob("*.dfm-agent-copy.eprj2"))
        assert len(copies) == 1
        with sqlite3.connect(copies[0]) as db:
            row = db.execute("SELECT dataStr FROM documents WHERE docType=3").fetchone()[0]
            record = json.loads(row)
            record[-1] = 5
            db.execute("UPDATE documents SET dataStr=? WHERE docType=3", (json.dumps(record) + "\n",))
        return ""

    report = run_workflow(source, str(cli), str(output), input_fn=save_copy, progress_fn=lambda _: None, mode="cli")

    assert report["status"] == "success"
    assert report["client"]["version"].startswith("4.1.126")
    assert report["drc_before_violation_count"] == 2
    assert report["drc_after_violation_count"] == 1
    assert report["steps"]["backup_project"]["status"] == "success"
    assert report["steps"]["save_project"]["status"] == "success"
    assert report["gerber_files"] == [
        {
            "path": str(next(output.rglob("mock-gerber.zip")).resolve()),
            "size_bytes": len(b"mock-gerber"),
        }
    ]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    assert Path(report["project"]["backup_path"]).is_file()
    assert hashlib.sha256(Path(report["project"]["backup_path"]).read_bytes()).hexdigest() == source_hash
    invoke_log = log.read_text(encoding="utf-8")
    assert 'pcb_PrimitiveLine.modify("line-1"' in invoke_log
    assert "lineWidth: 5.0" in invoke_log
    saved = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
    assert saved["status"] == "success"
    assert saved["steps"]["drc_before"]["violation_count"] == 2


def test_dry_run_never_resolves_cli_or_copies_project(tmp_path):
    source = tmp_path / "board.eprj2"
    _project(source)
    report = run_workflow(
        source, cli_path="missing-cli", output_dir=tmp_path / "out", dry_run=True, progress_fn=lambda _: None
    )
    assert report["status"] == "dry_run"
    assert "working_copy_path" not in report["project"]
    assert "client_version" not in report["steps"]
    assert Path(report["report_path"]).is_file()


def test_unknown_drc_shape_blocks_modification_and_preserves_observation(tmp_path, monkeypatch):
    source = tmp_path / "board.eprj2"
    _project(source)
    cli = _fake_cli(tmp_path / "lceda-pro")
    output = tmp_path / "output"
    log = tmp_path / "invoke.log"
    monkeypatch.setenv("DFM_TEST_OUTPUT_ROOT", str(output))
    monkeypatch.setenv("DFM_TEST_INVOKE_LOG", str(log))
    monkeypatch.setenv("DFM_TEST_UNKNOWN_DRC", "1")

    report = run_workflow(source, str(cli), str(output), input_fn=lambda _: "", progress_fn=lambda _: None, mode="cli")

    assert report["status"] == "failed"
    assert report["drc_before_violation_count"] is None
    assert report["steps"]["drc_before"]["result"] == {"total": 2}
    assert "apply-fix" not in log.read_text(encoding="utf-8")


def test_offline_default_writes_fixed_then_native_drc_and_gerber(tmp_path, monkeypatch):
    source = tmp_path / "中文 工程.eprj2"
    _project(source)
    original = source.read_bytes()
    cli = _fake_cli(tmp_path / "桌面 CLI")
    output = tmp_path / "复验 输出"
    log = tmp_path / "invoke.log"
    opens = tmp_path / "open.log"
    monkeypatch.setenv("DFM_TEST_OUTPUT_ROOT", str(output))
    monkeypatch.setenv("DFM_TEST_INVOKE_LOG", str(log))
    monkeypatch.setenv("DFM_TEST_OPEN_LOG", str(opens))

    def no_save(_):
        raise AssertionError("离线写回不应要求 Ctrl+S")

    report = run_workflow(source, str(cli), output, input_fn=no_save, progress_fn=lambda _: None)
    assert report["status"] == "success"
    assert report["mode"] == "offline"
    assert source.read_bytes() == original
    paths = report["project"]
    assert Path(paths["fixed_path"]).name == "fixed.eprj2"
    assert Path(paths["working_copy_path"]).read_bytes() == original
    assert paths["source_sha256"] == paths["source_sha256_before"] == paths["working_copy_sha256"]
    assert paths["fixed_sha256"] == hashlib.sha256(Path(paths["fixed_path"]).read_bytes()).hexdigest()
    assert paths["fixed_sha256"] != paths["source_sha256"]
    assert report["steps"]["offline_check_before"]["result"]["violations"]
    assert report["steps"]["offline_fix"]["status"] == "success"
    assert (report["drc_before_violation_count"], report["drc_after_violation_count"]) == (2, 1)
    assert report["gerber_files"]
    assert opens.read_text(encoding="utf-8").splitlines() == [paths["working_copy_path"], paths["fixed_path"]]
    assert "apply-fix" not in log.read_text(encoding="utf-8")
    assert "pcb_Drc.checkDetailed" in log.read_text(encoding="utf-8")
    assert report["steps"]["close_mock-session"]["status"] == "success"
    saved = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
    assert saved == report


def test_offline_unknown_native_drc_is_failure_with_hashes(tmp_path, monkeypatch):
    source = tmp_path / "board.eprj2"
    _project(source)
    cli = _fake_cli(tmp_path / "cli")
    monkeypatch.setenv("DFM_TEST_UNKNOWN_DRC", "1")
    report = run_workflow(source, str(cli), tmp_path / "out", progress_fn=lambda _: None)
    assert report["status"] == "failed"
    assert report["steps"]["drc_before"]["result"] == {"total": 2}
    assert report["drc_before_violation_count"] is None
    assert report["project"]["fixed_sha256"]
    assert report["steps"]["close_mock-session"]["status"] == "success"


def test_offline_fix_failure_never_opens_desktop(tmp_path, monkeypatch):
    import dfm_agent.desktop as desktop

    source = tmp_path / "board.eprj2"
    _project(source)
    calls = []

    def command(arguments, result_path):
        calls.append(arguments)
        if arguments[0] == "fix":
            raise RuntimeError("writeback blocked")
        return {"violations": []}

    monkeypatch.setattr(desktop, "_dfm_command", command)
    monkeypatch.setattr(desktop, "find_cli", lambda _: (_ for _ in ()).throw(AssertionError("desktop opened")))
    report = run_workflow(source, output_dir=tmp_path / "out", progress_fn=lambda _: None)
    assert [c[0] for c in calls] == ["check", "fix"]
    assert "--apply" in calls[1]
    assert report["status"] == "failed"
    assert report["steps"]["offline_fix"]["reason"] == "writeback blocked"


def test_windows_launcher_mode_and_encoding():
    launcher = Path(__file__).parents[1] / "scripts/desktop/run_windows.ps1"
    assert launcher.read_bytes().startswith(b"\xef\xbb\xbf")
    text = launcher.read_text(encoding="utf-8-sig")
    assert text.isascii()
    assert "[ValidateSet('offline', 'cli')]" in text
    assert "[string]$Mode = 'offline'" in text
    assert "'--mode', $Mode" in text
    assert "& $pythonCommand.Source @arguments" in text


def test_offline_missing_fixed_file_stops_before_desktop(tmp_path, monkeypatch):
    import dfm_agent.desktop as desktop

    source = tmp_path / "board.eprj2"
    _project(source)
    monkeypatch.setattr(desktop, "_dfm_command", lambda *args: {})
    monkeypatch.setattr(desktop, "find_cli", lambda _: (_ for _ in ()).throw(AssertionError("desktop opened")))
    report = run_workflow(source, output_dir=tmp_path / "out", progress_fn=lambda _: None)
    assert report["status"] == "failed"
    assert "没有生成 fixed.eprj2" in report["steps"]["offline_fix"]["reason"]


def test_desktop_command_forwards_mode(monkeypatch):
    import sys

    import dfm_agent.desktop as desktop

    calls = []

    def workflow(*args, **kwargs):
        calls.append((args, kwargs))
        return {"status": "success"}

    monkeypatch.setattr(desktop, "run_workflow", workflow)
    for mode in ("offline", "cli"):
        monkeypatch.setattr(sys, "argv", ["desktop", "run", "--project", "中文 路径.eprj2", "--mode", mode])
        assert desktop.main() == 0
        assert calls[-1][1]["mode"] == mode
        assert calls[-1][0][0] == "中文 路径.eprj2"


@pytest.mark.parametrize("mode", ["offline", "cli"])
@pytest.mark.parametrize("use_index", [False, True])
def test_eprj3_copies_backs_up_and_writes_offline_without_claiming_native_drc(
    tmp_path, monkeypatch, mode, use_index
):
    import dfm_agent.desktop as desktop

    source = make_eprj3_dfm_fixture(tmp_path / "中文 工程")
    (source / "empty-directory").mkdir()

    def snapshot(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    original = snapshot(source)
    commands = []
    real_command = desktop._dfm_command

    def command(arguments, result_path):
        commands.append(arguments)
        return real_command(arguments, result_path)

    def no_desktop(*args):
        raise AssertionError("EPRJ3 native desktop verification must remain pending")

    monkeypatch.setattr(desktop, "_dfm_command", command)
    monkeypatch.setattr(desktop, "find_cli", no_desktop)
    report = run_workflow(
        source / "fixture.eprj3" if use_index else source,
        output_dir=tmp_path / "验证 输出",
        mode=mode,
        input_fn=no_desktop,
        progress_fn=lambda _: None,
    )
    assert report["status"] == "partial"
    assert report["writeback_mode"] == "offline"
    paths = report["project"]
    assert paths["format"] == "eprj3"
    working, backup, fixed = (Path(paths[key + "_path"]) for key in ("working_copy", "backup", "fixed"))
    assert snapshot(source) == snapshot(working) == snapshot(backup) == original
    assert (working / "empty-directory").is_dir()
    assert (backup / "empty-directory").is_dir()
    assert (fixed / "empty-directory").is_dir()
    assert fixed.name == "fixed.eprj3"
    changed = snapshot(fixed)
    assert changed.keys() == original.keys()
    assert [name for name in original if changed[name] != original[name]] == ["pcb/fixture.epcb2"]
    assert paths["source_sha256"] == paths["working_copy_sha256"] == paths["backup_sha256"]
    assert paths["fixed_sha256"] != paths["source_sha256"]
    assert [args[0] for args in commands] == ["check", "fix"]
    assert all(Path(args[1]) == working for args in commands)
    assert report["steps"]["offline_fix"]["status"] == "success"
    for step in ("drc_before", "drc_after", "export_gerber"):
        assert report["steps"][step]["status"] == "pending_desktop_verification"
    assert report["drc_before_violation_count"] is report["drc_after_violation_count"] is None
    assert report["gerber_files"] == []
    assert report["client"] == {}
    saved = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
    assert saved == report


def test_eprj3_missing_fixed_directory_preserves_backup(tmp_path, monkeypatch):
    import dfm_agent.desktop as desktop

    source = make_eprj3_dfm_fixture(tmp_path / "source")
    monkeypatch.setattr(desktop, "_dfm_command", lambda *args: {})
    report = run_workflow(source, output_dir=tmp_path / "out", progress_fn=lambda _: None)
    assert report["status"] == "failed"
    assert "没有生成 fixed.eprj3" in report["steps"]["offline_fix"]["reason"]
    assert Path(report["project"]["backup_path"]).is_dir()
    assert report["drc_after_violation_count"] is None


def test_eprj3_dry_run_and_reject_nested_output(tmp_path):
    source = make_eprj3_dfm_fixture(tmp_path / "source")
    report = run_workflow(source, output_dir=tmp_path / "out", dry_run=True, progress_fn=lambda _: None)
    assert report["status"] == "dry_run"
    assert report["project"]["format"] == "eprj3"
    assert "working_copy_path" not in report["project"]
    with pytest.raises(ValueError, match="输出目录不能"):
        run_workflow(source, output_dir=source / "out", progress_fn=lambda _: None)
    assert not (source / "out").exists()
