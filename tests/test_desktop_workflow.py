import hashlib
import json
import os
from pathlib import Path
import sqlite3

from dfm_agent.desktop import count_drc_violations, run_workflow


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
    print(json.dumps({'ok': True, 'value': {'sessionId': 'mock-session'}}))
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

    report = run_workflow(source, str(cli), str(output), input_fn=save_copy, progress_fn=lambda _: None)

    assert report["status"] == "success"
    assert report["client"]["version"].startswith("4.1.126")
    assert report["drc_before_violation_count"] == 2
    assert report["drc_after_violation_count"] == 1
    assert report["steps"]["backup_project"]["status"] == "success"
    assert report["steps"]["save_project"]["status"] == "success"
    assert report["gerber_files"] == [{
        "path": str(next(output.rglob("mock-gerber.zip")).resolve()),
        "size_bytes": len(b"mock-gerber"),
    }]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    assert Path(report["project"]["backup_path"]).is_file()
    assert hashlib.sha256(Path(report["project"]["backup_path"]).read_bytes()).hexdigest() == source_hash
    invoke_log = log.read_text(encoding="utf-8")
    assert "pcb_PrimitiveLine.modify(\"line-1\"" in invoke_log
    assert "lineWidth: 5.0" in invoke_log
    saved = json.loads(Path(report["report_path"]).read_text(encoding="utf-8"))
    assert saved["status"] == "success"
    assert saved["steps"]["drc_before"]["violation_count"] == 2


def test_dry_run_never_resolves_cli_or_copies_project(tmp_path):
    source = tmp_path / "board.eprj2"
    _project(source)
    report = run_workflow(source, cli_path="missing-cli", output_dir=tmp_path / "out",
                          dry_run=True, progress_fn=lambda _: None)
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

    report = run_workflow(source, str(cli), str(output), input_fn=lambda _: "",
                          progress_fn=lambda _: None)

    assert report["status"] == "failed"
    assert report["drc_before_violation_count"] is None
    assert report["steps"]["drc_before"]["result"] == {"total": 2}
    assert "apply-fix" not in log.read_text(encoding="utf-8")
