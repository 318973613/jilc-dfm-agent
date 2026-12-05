"""Safe desktop-client workflow helpers and Windows path-B runner.

The runner deliberately reports only results returned by the client or files
observed on disk. Unknown client result shapes stop the affected operation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from dfm_agent.fix.planner import plan
from dfm_agent.parser import parse

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts" / "desktop"
MIN_CLIENT_VERSION = (4, 1, 118)


def sequence(project):
    """Return the offline plan and the reviewed client invoke sequence."""
    board = parse(project)
    actions = plan(board)["actions"]
    steps = ["open-and-activate.js", "drc-before.js"]
    for item in actions:
        if item.get("action") == "widen_track":
            steps.append("apply-track.js")
        elif item.get("action") == "increase_via_diameter":
            steps.append("apply-via.js")
    steps += ["save.js", "drc-after.js", "gerber.js"]
    return {
        "project": str(project),
        "plan": actions,
        "invoke_sequence": steps,
        "status": "dry-run only; interactive desktop steps require client verification",
    }


def count_drc_violations(result):
    """Count an observed DRC list; return None for undocumented result shapes."""
    if isinstance(result, list):
        return len(result)
    if isinstance(result, dict):
        value = result.get("violations")
        if isinstance(value, list):
            return len(value)
    return None


def find_cli(explicit=None):
    """Resolve a JLCEDA Pro CLI from an explicit path, PATH, or common installs."""
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.is_file():
            return str(candidate.resolve())
        from_path = shutil.which(str(explicit))
        return str(Path(from_path).resolve()) if from_path else None

    for name in ("lceda-pro.exe", "lceda-pro", "easyeda-pro.exe", "easyeda-pro"):
        found = shutil.which(name)
        if found:
            return str(Path(found).resolve())

    if os.name != "nt":
        return None
    roots = [
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("LOCALAPPDATA"),
    ]
    relative = (
        "嘉立创EDA专业版/lceda-pro.exe",
        "JLCEDA Pro/lceda-pro.exe",
        "JLCEDA-Pro/lceda-pro.exe",
        "LcedaPro/lceda-pro.exe",
        "Programs/嘉立创EDA专业版/lceda-pro.exe",
        "Programs/JLCEDA Pro/lceda-pro.exe",
        "Programs/lceda-pro/lceda-pro.exe",
    )
    for root in filter(None, roots):
        for suffix in relative:
            candidate = Path(root) / suffix
            if candidate.is_file():
                return str(candidate.resolve())
    return None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256(path):
    path = Path(path)
    digest = hashlib.sha256()
    if path.is_dir():
        # Include relative names and empty directories; independent of the copy's root.
        for entry in sorted(path.rglob("*")):
            if entry.is_symlink():
                raise ValueError("EPRJ3 工程包含符号链接，拒绝处理")
            name = entry.relative_to(path).as_posix().encode("utf-8")
            digest.update((b"D" if entry.is_dir() else b"F") + name + b"\0")
            if entry.is_file():
                digest.update(bytes.fromhex(_sha256(entry)))
        return digest.hexdigest()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _new_run_dir(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    stem = "desktop-verify-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = root / stem
    suffix = 1
    while candidate.exists():
        candidate = root / f"{stem}-{suffix}"
        suffix += 1
    candidate.mkdir()
    return candidate


def _set_step(report, key, status, **details):
    previous = report["steps"].get(key, {})
    report["steps"][key] = {
        **{k: v for k, v in previous.items() if k not in ("status", "updated_at")},
        "status": status,
        "updated_at": _now(),
        **details,
    }


def _write_report(report):
    report["updated_at"] = _now()
    Path(report["report_path"]).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_json_output(output):
    text = output.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Some CLI builds print a one-line diagnostic before the JSON object.
        for line in reversed(text.splitlines()):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    raise ValueError("CLI output did not contain parseable JSON")


def _unwrap(value):
    if isinstance(value, dict) and "ok" in value:
        if value.get("ok") is not True:
            message = value.get("error") or value.get("message") or value
            raise RuntimeError(f"CLI reported failure: {message}")
        return value.get("value")
    return value


def _session_id(value):
    if isinstance(value, dict):
        for key in ("sessionId", "session_id"):
            if isinstance(value.get(key), str) and value[key]:
                return value[key]
        for item in value.values():
            found = _session_id(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _session_id(item)
            if found:
                return found
    return None


def _client_version(help_text):
    match = re.search(r"(?<!\d)(\d+)\.(\d+)\.(\d+)(?:[.-][A-Za-z0-9.]+)?", help_text)
    if not match:
        return None, None
    version = match.group(0)
    return version, tuple(int(match.group(i)) for i in (1, 2, 3))


def _primitive_ids(project):
    """Map planner indexes to IDs from the same recognized .eprj2 records."""
    tracks, vias = [], []
    with sqlite3.connect(str(project)) as db:
        rows = db.execute("SELECT dataStr FROM documents WHERE docType = 3").fetchall()
    for (data,) in rows:
        for line in data.splitlines():
            try:
                record = json.loads(line)
                if not isinstance(record, list) or not record:
                    continue
                kind = record[0]
                if kind == "LINE" and len(record) >= 10:
                    float(record[9])
                    int(record[4])
                    for i in (5, 6, 7, 8):
                        float(record[i])
                    if int(record[4]) != 11:
                        tracks.append({"kind": "LINE", "id": str(record[1]) if len(record) > 1 else ""})
                elif kind == "ARC" and len(record) >= 11:
                    int(record[4])
                    for i in (5, 6, 7, 8, 9, 10):
                        float(record[i])
                    # The offline parser models an ARC as a track too.
                    if int(record[4]) != 11:
                        tracks.append({"kind": "ARC", "id": str(record[1]) if len(record) > 1 else ""})
                elif kind == "VIA" and len(record) >= 9:
                    for i in (5, 6, 7, 8):
                        float(record[i])
                    vias.append({"kind": "VIA", "id": str(record[1]) if len(record) > 1 else ""})
            except (TypeError, ValueError, IndexError, json.JSONDecodeError):
                continue
    return {"track": tracks, "via": vias}


def _target_id(action, ids):
    target = action.get("target", "")
    match = re.fullmatch(r"(track|via):(\d+)", str(target))
    if not match:
        return None, "修复计划目标格式无法识别"
    kind, index = match.group(1), int(match.group(2))
    entries = ids.get(kind, [])
    if index >= len(entries):
        return None, "修复目标在工程记录中不存在"
    entry = entries[index]
    if kind == "track" and entry["kind"] != "LINE":
        return None, "目标对应 ARC；当前只核实了线段修改接口，不自动修改弧线"
    if not entry["id"]:
        return None, "工程记录没有可用图元 ID"
    return entry["id"], None


def _invoke(cli, session, script, timeout=180000):
    completed = subprocess.run(
        [cli, "invoke", "--session", session, "--code-file", str(script), "--timeout", str(timeout)],
        capture_output=True,
        text=True,
        timeout=(timeout / 1000) + 30,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(
            f"invoke exited with code {completed.returncode}: {(completed.stderr or completed.stdout).strip()}"
        )
    parsed = _parse_json_output(completed.stdout)
    return _unwrap(parsed), parsed


def _version_ok(version_tuple):
    return version_tuple is not None and version_tuple >= MIN_CLIENT_VERSION


def _dfm_command(arguments, result_path):
    """Use the public CLI with argv (including Unicode paths) and retain evidence."""
    completed = subprocess.run(
        [sys.executable, "-m", "dfm_agent", *map(str, arguments)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError((completed.stderr or completed.stdout).strip())
    result = _parse_json_output(completed.stdout)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def _offline_workflow(project, cli_path, run_dir, report, save, fail, progress):
    """Write offline first, then compare native DRC on the baseline and fixed copy."""
    sessions = []
    step = "copy_project"
    try:
        folder = project.is_dir()
        working_dir = run_dir / "working-copy"
        working_dir.mkdir()
        working = working_dir / (project.stem + ".dfm-agent-copy" + project.suffix)
        fixed = working_dir / ("fixed.eprj3" if folder else "fixed.eprj2")
        progress("步骤 1/5：复制工程到工作目录……")
        if folder:
            shutil.copytree(project, working)
        else:
            shutil.copy2(project, working)
        report["project"]["working_copy_path"] = str(working)
        report["project"]["working_copy_sha256_before"] = _sha256(working)
        _set_step(report, step, "success", path=str(working))
        save()

        if folder:
            step = "backup_project"
            backup = run_dir / "backup" / working.name
            backup.parent.mkdir()
            shutil.copytree(working, backup)
            report["project"].update(backup_path=str(backup), backup_sha256=_sha256(backup))
            _set_step(report, step, "success", path=str(backup))
            save()

        step = "offline_check_before"
        progress("步骤 2/5：运行 dfm-agent check 修复前检查……")
        checked = _dfm_command(["check", working, "--format", "json"], run_dir / "check-before.json")
        _set_step(report, step, "success", result=checked)
        save()
        step = "offline_fix"
        progress(f"步骤 3/5：离线写回 {fixed.name}……")
        written = _dfm_command(
            ["fix", working, "--apply", "-o", fixed, "--format", "json"], run_dir / "fix-result.json"
        )
        if not (fixed.is_dir() and list(fixed.glob("*.eprj3")) if folder else fixed.is_file()):
            raise RuntimeError(f"fix 没有生成 {fixed.name}；请检查写回结果")
        report["project"]["fixed_path"] = str(fixed)
        report["project"]["fixed_sha256_before_desktop"] = _sha256(fixed)
        _set_step(report, step, "success", result=written, path=str(fixed))
        save()

        if folder:
            reason = "EPRJ3 已完成离线写回；原生 DRC 和 Gerber 待桌面验证"
            for key in ("drc_before", "drc_after", "export_gerber"):
                _set_step(report, key, "pending_desktop_verification", reason=reason)
            report.update(status="partial", finished_at=_now(), next_step=reason)
            return report

        step = "client_version"
        cli = find_cli(cli_path)
        if not cli:
            raise RuntimeError("未找到桌面 CLI；用 -CliPath 指定 lceda-pro.exe")
        help_result = subprocess.run([cli, "--help"], capture_output=True, text=True, timeout=30, check=False)
        version, version_tuple = _client_version((help_result.stdout or "") + (help_result.stderr or ""))
        if help_result.returncode or not _version_ok(version_tuple):
            raise RuntimeError("无法确认客户端版本至少为 4.1.118")
        report["client"].update(cli_path=cli, version=version)
        _set_step(report, step, "success", version=version)
        save()

        progress("步骤 4/5：桌面分别打开修复前副本和 fixed.eprj2，运行原生 DRC……")
        for label, target in (("before", working), ("after", fixed)):
            step = "open_" + label
            opened = subprocess.run(
                [cli, "open", "--path", str(target)], capture_output=True, text=True, timeout=120, check=False
            )
            if opened.returncode:
                raise RuntimeError((opened.stderr or opened.stdout).strip())
            session = _session_id(_unwrap(_parse_json_output(opened.stdout)))
            if not session:
                raise RuntimeError("open 没有返回 sessionId")
            sessions.append(session)
            _set_step(report, step, "success", path=str(target), session_id=session)
            step = "activate_" + label
            value, _ = _invoke(cli, session, SCRIPT_DIR / "open-and-activate.js")
            if not (
                isinstance(value, dict)
                and value.get("ready") is True
                and value.get("activated") is True
                and value.get("documentReady") is True
                and value.get("uuid")
                and value.get("tab")
            ):
                raise RuntimeError(f"PCB 未确认就绪：{value!r}")
            _set_step(report, step, "success", result=value)
            step = "drc_" + label
            value, _ = _invoke(cli, session, SCRIPT_DIR / f"drc-{label}.js")
            count = count_drc_violations(value)
            report[f"drc_{label}_violation_count"] = count
            _set_step(report, step, "success" if count is not None else "partial", result=value, violation_count=count)
            save()
            if count is None:
                raise RuntimeError("原生 DRC 结果没有可据实计数的违规列表")

        step = "export_gerber"
        gerber_dir = run_dir / "gerber"
        gerber_dir.mkdir()
        progress(f"步骤 5/5：导出 Gerber；请在客户端保存对话框选择：{gerber_dir}")
        value, _ = _invoke(cli, sessions[-1], SCRIPT_DIR / "gerber.js")
        observed = [
            {"path": str(p.resolve()), "size_bytes": p.stat().st_size}
            for p in gerber_dir.rglob("*")
            if p.is_file() and p.stat().st_size > 0
        ]
        report["gerber_files"] = observed
        if not observed or not isinstance(value, dict) or value.get("fileReturned") is not True:
            raise RuntimeError("未确认 Gerber 导出并落盘")
        _set_step(report, step, "success", api_result=value, files=observed)
        report.update(status="success", finished_at=_now(), next_step=None)
    except Exception as exc:
        fail(step, str(exc), "查看报告中的失败步骤；检查客户端及输出路径后重试。")
    finally:
        for session in sessions:
            try:
                closed = subprocess.run(
                    [cli, "session", "close", "--session", session, "--destroy"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                if closed.returncode:
                    raise RuntimeError((closed.stderr or closed.stdout).strip())
                _unwrap(_parse_json_output(closed.stdout))
                _set_step(report, "close_" + session, "success")
            except Exception as exc:
                _set_step(report, "close_" + session, "failed", reason=str(exc))
                if report["status"] == "success":
                    report.update(status="partial", next_step="请手动关闭本次流程创建的客户端窗口。")
        save()
    progress(f"流程结束：{report['status']}。报告：{report['report_path']}")
    return report


def run_workflow(
    project,
    cli_path=None,
    output_dir=None,
    dry_run=False,
    input_fn: Callable[[str], str] = input,
    progress_fn: Callable[[str], None] = print,
    mode="offline",
):
    """Run a copy-isolated Windows workflow, or return a report for dry-run."""
    if mode not in ("offline", "cli"):
        raise ValueError("mode must be offline or cli")
    project = Path(project).expanduser().resolve()
    input_path = project
    if project.is_file() and project.suffix.lower() == ".eprj3":
        project = project.parent
    folder = project.is_dir()
    root = Path(output_dir).expanduser().resolve() if output_dir else project.parent / "dfm-agent-output"
    if folder and (root == project or project in root.parents):
        raise ValueError("输出目录不能位于 EPRJ3 输入工程目录内")
    run_dir = _new_run_dir(root)
    report_path = run_dir / "desktop_verify_report.json"
    report = {
        "schema_version": 1,
        "mode": mode,
        "started_at": _now(),
        "updated_at": _now(),
        "finished_at": None,
        "status": "running",
        "project": {
            "source_path": str(project),
            "input_path": str(input_path),
            "format": "eprj3" if folder else project.suffix.lower().lstrip("."),
        },
        "client": {},
        "plan": [],
        "steps": {},
        "drc_before_violation_count": None,
        "drc_after_violation_count": None,
        "gerber_files": [],
        "next_step": None,
        "report_path": str(report_path),
    }

    def save():
        for key in ("source", "working_copy", "fixed"):
            path = report["project"].get(key + "_path")
            validated = report["steps"].get("validate_project", {}).get("status") == "success"
            if validated and path and Path(path).exists():
                report["project"][key + "_sha256"] = _sha256(path)
        _write_report(report)

    def progress(message):
        progress_fn(message)

    def fail(step, reason, next_step):
        _set_step(report, step, "failed", reason=reason)
        report["status"] = "failed"
        report["next_step"] = next_step
        report["finished_at"] = _now()
        save()
        progress(f"失败：{reason}\n下一步：{next_step}")
        return report

    save()
    progress(f"报告位置：{report_path}")
    if not project.is_file() and not folder:
        return fail("validate_project", f"找不到工程文件：{project}", "检查工程路径后重新运行。")
    if folder and (not list(project.glob("*.eprj3")) or any(p.is_symlink() for p in project.rglob("*"))):
        return fail("validate_project", "EPRJ3 需要索引文件且不能包含符号链接", "检查工程目录后重新运行。")
    _set_step(report, "validate_project", "success", path=str(project), size_bytes=project.stat().st_size)
    report["project"]["source_sha256_before"] = _sha256(project)
    save()

    if (mode == "offline" or folder) and not dry_run:
        report["writeback_mode"] = "offline"
        return _offline_workflow(project, cli_path, run_dir, report, save, fail, progress)

    progress("步骤 1/8：读取工程并生成修复计划……")
    try:
        planned = sequence(project)
    except Exception as exc:
        return fail("create_plan", str(exc), "确认输入是可读取的 .eprj2 工程，再重新运行。")
    report["plan"] = planned["plan"]
    _set_step(report, "create_plan", "success", action_count=len(report["plan"]))
    save()

    if dry_run:
        report["status"] = "dry_run"
        report["next_step"] = "此报告未连接桌面客户端，也未复制或修改工程。"
        report["finished_at"] = _now()
        _set_step(report, "desktop_workflow", "skipped", reason="dry-run mode")
        save()
        progress("Dry-run 完成：未启动客户端、未修改工程。")
        return report

    cli = find_cli(cli_path)
    if not cli:
        return fail("locate_cli", "未找到 lceda-pro CLI。", "安装嘉立创EDA专业版，或用 -CliPath 指定 lceda-pro.exe。")
    report["client"]["cli_path"] = cli
    progress("步骤 2/8：检查桌面客户端版本……")
    try:
        help_result = subprocess.run([cli, "--help"], capture_output=True, text=True, timeout=30, check=False)
        help_text = (help_result.stdout or "") + "\n" + (help_result.stderr or "")
        version, version_tuple = _client_version(help_text)
    except Exception as exc:
        return fail("client_version", str(exc), "在命令提示符运行 lceda-pro --help，确认 CLI 可启动。")
    if help_result.returncode != 0 or not version:
        return fail(
            "client_version",
            "无法从 lceda-pro --help 输出中读取客户端版本。",
            "确认安装的是嘉立创EDA专业版 CLI，并检查 lceda-pro --help 输出。",
        )
    report["client"]["version"] = version
    _set_step(report, "client_version", "success", version=version)
    save()
    if not _version_ok(version_tuple):
        return fail(
            "client_version_gate",
            f"客户端版本 {version} 低于要求的 4.1.118。",
            "升级嘉立创EDA专业版至 4.1.118 或更高版本后重试。",
        )

    run_dir = Path(report_path).parent
    working_dir = run_dir / "working-copy"
    working_dir.mkdir()
    working = working_dir / (project.stem + ".dfm-agent-copy" + project.suffix)
    progress("步骤 3/8：创建工程副本；原工程保持不动……")
    try:
        shutil.copy2(project, working)
    except Exception as exc:
        return fail("copy_project", str(exc), "确认工程未被占用且输出目录可写。")
    report["project"]["working_copy_path"] = str(working)
    _set_step(report, "copy_project", "success", path=str(working), size_bytes=working.stat().st_size)
    save()
    try:
        planned = sequence(working)
        id_map = _primitive_ids(working)
    except Exception as exc:
        return fail("inspect_copy", str(exc), "确认副本仍是有效 .eprj2 后重试。")
    report["plan"] = planned["plan"]
    applicable = [a for a in report["plan"] if a.get("action") in ("widen_track", "increase_via_diameter")]
    backup = None
    if report["plan"]:
        backup = working.with_name(working.name + ".before-fix.bak")
        progress("步骤 4/8：在任何修改前备份工程副本……")
        try:
            shutil.copy2(working, backup)
        except Exception as exc:
            return fail("backup_project", str(exc), "确认输出目录可写；没有执行任何修改。")
        report["project"]["backup_path"] = str(backup)
        _set_step(report, "backup_project", "success", path=str(backup), size_bytes=backup.stat().st_size)
        save()
    else:
        _set_step(report, "backup_project", "not_required", reason="修复计划没有动作")
        save()

    progress("步骤 5/8：在客户端打开工程副本并激活 PCB……")
    try:
        opened = subprocess.run(
            [cli, "open", "--path", str(working)], capture_output=True, text=True, timeout=120, check=False
        )
        if opened.returncode:
            raise RuntimeError((opened.stderr or opened.stdout).strip() or f"exit {opened.returncode}")
        open_raw = _parse_json_output(opened.stdout)
        open_value = _unwrap(open_raw)
        session = _session_id(open_value)
        if not session:
            raise RuntimeError("open 命令成功但没有返回 sessionId")
    except Exception as exc:
        return fail("open_project_copy", str(exc), "手动启动客户端，在 CLI 帮助中确认 open --path 用法后重试。")
    report["client"]["session_id"] = session
    _set_step(report, "open_project_copy", "success", working_copy_path=str(working), session_id=session)
    save()
    try:
        value, raw = _invoke(cli, session, SCRIPT_DIR / "open-and-activate.js")
        if not (
            isinstance(value, dict)
            and value.get("ready") is True
            and value.get("activated") is True
            and value.get("documentReady") is True
            and value.get("uuid")
            and value.get("tab")
        ):
            raise RuntimeError(f"PCB 未确认就绪和激活：{value!r}")
    except Exception as exc:
        return fail("activate_pcb", str(exc), "在客户端手动打开并激活 PCB 文档，检查 CLI 会话后重试。")
    _set_step(report, "activate_pcb", "success", result=value)
    save()

    progress("步骤 6/8：运行修复前原生 DRC……")
    try:
        before, before_raw = _invoke(cli, session, SCRIPT_DIR / "drc-before.js")
    except Exception as exc:
        return fail("drc_before", str(exc), "确认 PCB 已激活；在客户端运行原生 DRC，并把错误输出发回。")
    before_count = count_drc_violations(before)
    report["drc_before_violation_count"] = before_count
    _set_step(
        report,
        "drc_before",
        "success" if before_count is not None else "partial",
        violation_count=before_count,
        result=before,
    )
    save()
    if before_count is None:
        return fail(
            "drc_before_count",
            "DRC 调用已返回，但结果形状没有可据实计数的列表。",
            "检查报告中的原始 DRC 结果；确认客户端返回的违规数组字段后再启用计数。",
        )

    progress("步骤 7/8：应用修复计划……")
    modifications = []
    for number, action in enumerate(applicable, 1):
        primitive_id, reason = _target_id(action, id_map)
        if reason:
            item = {"action": action.get("action"), "target": action.get("target"), "reason": reason}
            modifications.append({**item, "status": "manual_review"})
            _set_step(report, f"apply_fix_{number}", "skipped", **item)
            save()
            continue
        if action["action"] == "widen_track":
            template = (SCRIPT_DIR / "apply-track.js").read_text(encoding="utf-8")
            code = template.replace("__PRIMITIVE_ID_JSON__", json.dumps(primitive_id))
            code = code.replace("__VALUE_JSON__", json.dumps(action["after"] / 0.0254))
        else:
            template = (SCRIPT_DIR / "apply-via.js").read_text(encoding="utf-8")
            code = template.replace("__PRIMITIVE_ID_JSON__", json.dumps(primitive_id))
            code = code.replace("__VALUE_JSON__", json.dumps(action["after"] / 0.0254))
        invoke_file = run_dir / f"apply-fix-{number}.js"
        invoke_file.write_text(code, encoding="utf-8")
        try:
            value, raw = _invoke(cli, session, invoke_file)
            if not (isinstance(value, dict) and value.get("callCompleted") is True):
                raise RuntimeError(f"修改调用没有确认完成：{value!r}")
            item = {
                "action": action["action"],
                "target": action["target"],
                "primitive_id": primitive_id,
                "requested_value_mm": action["after"],
                "requested_value_native": action["after"] / 0.0254,
                "status": "success",
                "result": value,
            }
            modifications.append(item)
            _set_step(
                report,
                f"apply_fix_{number}",
                "success",
                **{key: value for key, value in item.items() if key != "status"},
            )
            save()
        except Exception as exc:
            _set_step(report, f"apply_fix_{number}", "failed", action=action, reason=str(exc))
            report["status"] = "failed"
            report["next_step"] = "检查客户端错误；工程副本备份在报告记录的位置，原工程未被操作。"
            report["finished_at"] = _now()
            save()
            progress(f"修复调用失败：{exc}\n下一步：{report['next_step']}")
            return report
    report["modifications"] = modifications
    save()

    if report["plan"]:
        manual = [a for a in report["plan"] if a.get("action") == "manual_review"]
        if manual:
            progress(f"以下 {len(manual)} 项需要人工复核，脚本不会自动改动：{manual}")
        prompt = (
            "请切换到嘉立创EDA专业版，确认当前打开的是报告所列工作副本；"
            "保存修改按 Ctrl+S，必要的人工复核也在副本上完成。保存完成后按回车继续："
        )
        try:
            input_fn(prompt)
        except Exception as exc:
            return fail("save_project", f"未能确认工程保存：{exc}", "在客户端保存工作副本后重新运行。")
        try:
            current_hash = _sha256(working)
            backup_hash = _sha256(backup) if backup else current_hash
            if current_hash == backup_hash and applicable:
                raise RuntimeError("确认后工程副本与修改前备份内容相同")
        except Exception as exc:
            return fail("save_project", str(exc), "确认客户端保存到工作副本路径，再运行修复后 DRC。")
        _set_step(report, "save_project", "success", path=str(working), size_bytes=working.stat().st_size)
        save()
    else:
        _set_step(report, "save_project", "not_required", reason="修复计划没有动作")
        save()

    progress("步骤 8/8：运行修复后 DRC 并导出 Gerber……")
    try:
        after, after_raw = _invoke(cli, session, SCRIPT_DIR / "drc-after.js")
    except Exception as exc:
        return fail("drc_after", str(exc), "在客户端重新运行原生 DRC，并保存该错误输出。")
    after_count = count_drc_violations(after)
    report["drc_after_violation_count"] = after_count
    _set_step(
        report,
        "drc_after",
        "success" if after_count is not None else "partial",
        violation_count=after_count,
        result=after,
    )
    save()

    gerber_dir = run_dir / "gerber"
    gerber_dir.mkdir()
    progress(f"Gerber 导出会打开客户端保存对话框，请选择此文件夹：{gerber_dir}")
    try:
        value, raw = _invoke(cli, session, SCRIPT_DIR / "gerber.js")
    except Exception as exc:
        return fail("export_gerber", str(exc), f"在保存对话框中保存至 {gerber_dir}，或按报告中的错误信息检查客户端。")
    observed = []
    for path in gerber_dir.rglob("*"):
        if path.is_file():
            observed.append({"path": str(path.resolve()), "size_bytes": path.stat().st_size})
    report["gerber_files"] = observed
    _set_step(report, "export_gerber", "success" if observed else "failed", api_result=value, files=observed)
    if not observed:
        report["status"] = "partial"
        report["next_step"] = f"Gerber 文件未在指定目录观察到；检查客户端保存对话框并将文件保存到 {gerber_dir}。"
    elif after_count is None:
        report["status"] = "partial"
        report["next_step"] = "Gerber 已落盘，但修复后 DRC 结果无法计数；检查报告内原始结果结构。"
    else:
        report["status"] = "success"
        report["next_step"] = None
    report["finished_at"] = _now()
    save()
    progress(f"流程结束：{report['status']}。报告：{report_path}")
    return report


def main(project=None):
    if project is not None:
        print(json.dumps(sequence(project), ensure_ascii=False, indent=2))
        return
    parser = argparse.ArgumentParser(description="嘉立创EDA专业版路径B桌面验证")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="在工程副本上执行桌面验证")
    run.add_argument("--project", required=True)
    run.add_argument("--cli", default=None)
    run.add_argument("--output", default=None)
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--mode", choices=("offline", "cli"), default="offline")
    args = parser.parse_args()
    report = run_workflow(args.project, args.cli, args.output, args.dry_run, mode=args.mode)
    return 0 if report["status"] in ("success", "dry_run", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
