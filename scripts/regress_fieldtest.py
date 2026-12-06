#!/usr/bin/env python3
"""Sequential end-to-end regression of field projects (no source writeback).

Usage: python scripts/regress_fieldtest.py [directory] [--update-baseline]
Only immediate project children are selected; unrelated files are ignored.
Counts mean original findings for check, remaining findings for fix/guide.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = REPO_ROOT / "benchmarks/fieldtest_baseline.json"
SUFFIXES = {".eprj2", ".epro2", ".epro", ".epru", ".eprj3", ".epcb2"}
STEPS = ("check", "fix", "guide")


def discover(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise ValueError(f"工程目录不存在：{directory}")
    paths = sorted(
        (
            p
            for p in directory.iterdir()
            if p.suffix.lower() in SUFFIXES and (p.is_file() or p.is_dir() and p.suffix.lower() == ".eprj3")
        ),
        key=lambda p: p.name,
    )
    if not paths:
        raise ValueError(f"目录中没有支持的工程：{directory}")
    return paths


def _count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("违规数必须是非负整数")
    return value


def violation_count(step: str, payload: Any) -> int:
    """Handle both single-board and grouped CLI output; reject unknown shapes."""
    if not isinstance(payload, dict):
        raise ValueError("CLI JSON 必须是对象")
    if step == "guide":
        return _count(payload["total"])
    if "pcbs" in payload:
        boards = payload["pcbs"]
        if not isinstance(boards, list) or not boards:
            raise ValueError("pcbs 必须是非空列表")
        return sum(violation_count(step, board["check"]) for board in boards)
    if step == "fix":
        return _count(payload["verification"]["violations_after"])
    findings = payload["violations"]
    if not isinstance(findings, list):
        raise ValueError("violations 必须是列表")
    return len(findings)


def run_step(path: Path, step: str, timeout: float) -> dict[str, Any]:
    args = [sys.executable, "-m", "dfm_agent", step, str(path), "--format", "json"]
    if step == "fix":
        args.append("--dry-run")
    result: dict[str, Any] = {"seconds": 0.0, "violations": None, "returncode": None, "error": None}
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            args,
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
        result["returncode"] = completed.returncode
        if completed.returncode:
            raise ValueError(f"CLI 退出码 {completed.returncode}: {completed.stderr.strip()}")
        result["violations"] = violation_count(step, json.loads(completed.stdout))
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        result["seconds"] = time.perf_counter() - started
    return result


def run_projects(paths: list[Path], timeout: float) -> dict[str, Any]:
    projects = {}
    for path in paths:
        steps = {}
        for step in STEPS:
            print(f"运行 {path.name}: {step}", file=sys.stderr, flush=True)
            steps[step] = run_step(path, step, timeout)
        projects[path.name] = steps
    return projects


def load_baseline(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("不支持的基线结构")
    projects = payload.get("projects")
    if not isinstance(projects, dict) or not projects:
        raise ValueError("基线工程列表为空或无效")
    for steps in projects.values():
        for step in STEPS:
            item = steps[step]
            _count(item["violations"])
            seconds = item["seconds"]
            if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("基线耗时必须是有限正数")
            if item.get("error") or item.get("returncode") != 0:
                raise ValueError("基线包含失败步骤")
    return projects


def compare(projects: dict[str, Any], baseline: dict[str, Any] | None) -> dict[tuple[str, str], list[str]]:
    issues: dict[tuple[str, str], list[str]] = {}
    names = sorted(set(projects) | set(baseline or {}))
    for name in names:
        for step in STEPS:
            reasons = []
            current = projects.get(name, {}).get(step)
            previous = (baseline or {}).get(name, {}).get(step)
            if current is None:
                reasons.append("基线工程缺失")
            else:
                if current["error"]:
                    reasons.append(current["error"])
                if baseline is not None:
                    if previous is None:
                        reasons.append("缺少基线；请显式更新基线")
                    else:
                        if current["violations"] != previous["violations"]:
                            reasons.append(f"违规数变化（基线 {previous['violations']}）")
                        if current["seconds"] > previous["seconds"] * 2:
                            reasons.append(f"耗时超过 2 倍（基线 {previous['seconds']:.3f}s）")
            issues[name, step] = reasons
    return issues


def _md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ").replace("<", "&lt;")


def markdown(projects: dict[str, Any], issues: dict[tuple[str, str], list[str]]) -> str:
    lines = [
        "| 工程 | 步骤 | 耗时（秒） | 违规数 | 状态 / 异常 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for (name, step), reasons in issues.items():
        result = projects.get(name, {}).get(step)
        seconds = f"{result['seconds']:.3f}" if result else "—"
        count = result["violations"] if result and result["violations"] is not None else "—"
        status = "🔴 " + "；".join(reasons) if reasons else "✅"
        lines.append(f"| {_md(name)} | {step} | {seconds} | {count} | {_md(status)} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path("/workspace/work/fieldtest"))
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--update-baseline", action="store_true", help="用本次成功实测结果生成基线")
    parser.add_argument("--timeout", type=float, default=600, help="每步超时秒数（默认 600）")
    args = parser.parse_args(argv)
    try:
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("--timeout 必须是有限正数")
        paths = discover(args.directory.expanduser().resolve())
        baseline_path = args.baseline.expanduser().resolve()
        if baseline_path in paths or any(p.is_dir() and p in baseline_path.parents for p in paths):
            raise ValueError("基线路径不能覆盖输入工程或位于工程内部")
        baseline = None if args.update_baseline else load_baseline(baseline_path)
        projects = run_projects(paths, args.timeout)
        issues = compare(projects, baseline)
        print(markdown(projects, issues))
        if any(issues.values()):
            return 1
        if args.update_baseline:
            payload = {
                "schema_version": 1,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "directory": str(args.directory.expanduser().resolve()),
                "projects": projects,
            }
            baseline_path.parent.mkdir(parents=True, exist_ok=True)
            baseline_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"基线已由实际运行生成：{baseline_path}", file=sys.stderr)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"🔴 无法运行回归：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
