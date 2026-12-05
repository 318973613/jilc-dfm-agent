#!/usr/bin/env python3
"""Run an offline check/fix/recheck comparison for EasyEDA field projects."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WRITABLE_SUFFIXES = {".eprj2", ".epro2"}
PROJECT_SUFFIXES = WRITABLE_SUFFIXES | {".epro"}
ACTION_RULES = {
    "widen_track": "min_track_width",
    "increase_via_diameter": "min_via_annular_ring",
    "increase_pad_size": "min_pth_annular_ring",
    "increase_silk_width": "min_silk_width",
    "increase_silk_height": "min_silk_height",
    "translate_silk": "silk_outside_board",
}
TIERS = ("below_limit", "below_recommended")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_cli(*arguments: str) -> tuple[dict[str, Any] | None, str | None]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-m", "dfm_agent", *arguments],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode:
        return None, completed.stderr.strip() or f"CLI 退出码 {completed.returncode}"
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        return None, f"CLI JSON 解析失败：{exc}"
    if not isinstance(payload, dict):
        return None, "CLI 输出不是 JSON 对象"
    return payload, None


def _board_check_results(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(payload.get("pcbs"), list):
        return [
            (str(item.get("name", f"PCB {index}")), item["check"])
            for index, item in enumerate(payload["pcbs"], 1)
            if isinstance(item, dict) and isinstance(item.get("check"), dict)
        ]
    return [("PCB", payload)]


def _board_fix_results(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return _board_check_results(payload)


def _violations(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    if payload is None:
        return []
    result = []
    for _, board_result in _board_check_results(payload):
        result.extend(item for item in board_result.get("violations", []) if isinstance(item, dict))
    return result


def _tier_counts(violations: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for finding in violations:
        tier = finding.get("tier")
        if tier in TIERS:
            counts[str(finding.get("rule_id", "unknown"))][tier] += 1
    return {rule_id: {tier: counts[rule_id][tier] for tier in TIERS} for rule_id in sorted(counts)}


def _actions(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    if payload is None:
        return []
    result = []
    for _, board_result in _board_fix_results(payload):
        verification = board_result.get("verification", {})
        for action in verification.get("actions", []):
            if not isinstance(action, dict):
                continue
            result.append(dict(action))
    return result


def _rule_for_action(action: dict[str, Any], findings: list[dict[str, Any]], used: Counter[tuple[str, str]]) -> str:
    action_name = action.get("action")
    mapped = ACTION_RULES.get(str(action_name))
    target = str(action.get("target", ""))
    tier = str(action.get("tier", ""))
    if mapped:
        key = (mapped, target)
        used[key] += 1
        return mapped
    for finding in findings:
        rule_id = str(finding.get("rule_id", "unknown"))
        key = (rule_id, target)
        if key not in used and str(finding.get("tier", "")) == tier:
            used[key] += 1
            return rule_id
    for finding in findings:
        rule_id = str(finding.get("rule_id", "unknown"))
        key = (rule_id, target)
        if key not in used:
            used[key] += 1
            return rule_id
    return "unknown"


def _summarize_actions(
    actions: list[dict[str, Any]],
    before_findings: list[dict[str, Any]],
    after_findings: list[dict[str, Any]] | None,
    *,
    writeback_supported: bool,
) -> tuple[dict[str, int], list[dict[str, str]]]:
    applied: Counter[str] = Counter()
    manual: list[dict[str, str]] = []
    used: Counter[tuple[str, str]] = Counter()
    unresolved = Counter(
        (str(item.get("rule_id", "unknown")), str(item.get("object", ""))) for item in after_findings or []
    )
    for action in actions:
        rule_id = _rule_for_action(action, before_findings, used)
        target = str(action.get("target", ""))
        status = action.get("status")
        reason = str(action.get("reason") or "需人工复核")
        if not writeback_supported:
            manual.append({"rule_id": rule_id, "target": target, "reason": "旧版 .epro 不支持写回；候选未落盘"})
        elif status == "applied":
            key = (rule_id, target)
            if after_findings is None:
                manual.append({"rule_id": rule_id, "target": target, "reason": "副本未完成复检，未确认已修复"})
            elif unresolved[key]:
                unresolved[key] -= 1
                manual.append({"rule_id": rule_id, "target": target, "reason": "副本复检后目标违规仍存在"})
            else:
                applied[rule_id] += 1
        else:
            manual.append({"rule_id": rule_id, "target": target, "reason": reason})
    return dict(sorted(applied.items())), manual


def _find_project_files(inputs: list[Path]) -> list[Path]:
    found: set[Path] = set()
    for item in inputs:
        path = item.expanduser().resolve()
        if path.is_dir():
            found.update(p.resolve() for p in path.iterdir() if p.is_file() and p.suffix.lower() in PROJECT_SUFFIXES)
        elif path.is_file() and path.suffix.lower() in PROJECT_SUFFIXES:
            found.add(path)
        else:
            raise ValueError(f"不是支持的工程文件或目录：{item}")
    return sorted(found, key=lambda path: (path.name.casefold(), str(path)))


def run_project(path: Path, temp_dir: Path) -> dict[str, Any]:
    """Check, apply to an external copy when supported, and compare recheck results."""
    path = path.expanduser().resolve()
    temp_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    digest_before = sha256(path)
    check_before_payload, check_error = _run_cli("check", str(path), "--format", "json")
    before_findings = _violations(check_before_payload)
    output = temp_dir / f"{path.stem}.field-fixed{path.suffix.lower()}"
    supported = path.suffix.lower() in WRITABLE_SUFFIXES
    fix_payload = None
    fix_error = None
    check_after_payload = None
    after_error = None
    if check_error is None:
        if supported:
            fix_payload, fix_error = _run_cli("fix", str(path), "--apply", "-o", str(output), "--format", "json")
            if fix_error is None:
                check_after_payload, after_error = _run_cli("check", str(output), "--format", "json")
        else:
            fix_payload, fix_error = _run_cli("fix", str(path), "--format", "json")
    after_findings = _violations(check_after_payload) if check_after_payload is not None else None
    applied, manual = _summarize_actions(
        _actions(fix_payload), before_findings, after_findings, writeback_supported=supported
    )
    digest_after = sha256(path)
    status = (
        "完成"
        if check_error is None
        and fix_error is None
        and (not supported or (output.is_file() and after_error is None))
        else "失败"
    )
    if not supported:
        writeback_status = "不支持（旧版 .epro）"
    elif output.is_file() and after_error is None:
        writeback_status = "副本已复检"
    else:
        writeback_status = "副本未生成或复检失败"
    return {
        "path": path,
        "status": status,
        "writeback_status": writeback_status,
        "before_counts": _tier_counts(before_findings),
        "after_counts": _tier_counts(after_findings) if after_findings is not None else None,
        "before_total": len(before_findings),
        "after_total": len(after_findings) if after_findings is not None else None,
        "auto_fixed": applied,
        "manual": manual,
        "source_sha256_before": digest_before,
        "source_sha256_after": digest_after,
        "source_unchanged": digest_before == digest_after,
        "elapsed_seconds": time.perf_counter() - started,
        "errors": [error for error in (check_error, fix_error, after_error) if error],
        "copy_created": output.is_file(),
    }


def _tier_total(counts: dict[str, dict[str, int]] | None, tier: str) -> int | None:
    if counts is None:
        return None
    return sum(rule_counts.get(tier, 0) for rule_counts in counts.values())


def _md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(results: list[dict[str, Any]], sample_root: Path, run_date: date | None = None) -> str:
    run_date = run_date or date.today()
    lines = [
        "# 真实工程离线修复报告",
        "",
        f"运行日期：{run_date.isoformat()}。样本目录：`{sample_root}`。",
        "",
        (
            "样本来源与许可证记录见 [docs/field-test.md](field-test.md)。样本工程仅原地读取，未再分发；"
            "生成的副本存放在仓库外临时目录，运行后已清理。"
        ),
        "",
        "本报告记录离线解析器与规则引擎结果。离线结果不等同于桌面编辑器 DRC，也不构成制造验收。",
        "",
        "## 工程汇总",
        "",
        (
            "| 工程 | 写回 / 复检 | 修前 below_limit / below_recommended | "
            "修后 below_limit / below_recommended | 自动修复规则及数量 | 转人工 | 原工程 SHA-256 一致 | 耗时 |"
        ),
        "| --- | --- | ---: | ---: | --- | ---: | --- | ---: |",
    ]
    for result in results:
        before = (
            f"{_tier_total(result['before_counts'], 'below_limit')} / "
            f"{_tier_total(result['before_counts'], 'below_recommended')}"
        )
        after = (
            f"{_tier_total(result['after_counts'], 'below_limit')} / "
            f"{_tier_total(result['after_counts'], 'below_recommended')}"
            if result["after_counts"] is not None
            else "— (未写回)"
        )
        fixed = ", ".join(f"`{rule}` {count}" for rule, count in result["auto_fixed"].items()) or "0"
        intact = "是" if result["source_unchanged"] else "否"
        lines.append(
            f"| `{_md(result['path'].name)}` | {_md(result['writeback_status'])} | {before} | {after} | "
            f"{fixed} | {len(result['manual'])} | {intact} | {result['elapsed_seconds']:.2f}s |"
        )
    lines.extend(
        [
            "",
            "## 分规则档位计数",
            "",
            (
                "| 工程 | 规则 ID | 修前 below_limit | 修前 below_recommended | "
                "修后 below_limit | 修后 below_recommended | 自动修复 |"
            ),
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for result in results:
        rule_ids = set(result["before_counts"])
        if result["after_counts"] is not None:
            rule_ids.update(result["after_counts"])
        rule_ids.update(result["auto_fixed"])
        for rule_id in sorted(rule_ids):
            before = result["before_counts"].get(rule_id, {})
            after = (result["after_counts"] or {}).get(rule_id, {})
            after_limit = after.get("below_limit", "—") if result["after_counts"] is not None else "—"
            after_recommended = after.get("below_recommended", "—") if result["after_counts"] is not None else "—"
            lines.append(
                f"| `{_md(result['path'].name)}` | `{_md(rule_id)}` | "
                f"{before.get('below_limit', 0)} | {before.get('below_recommended', 0)} | "
                f"{after_limit} | {after_recommended} | {result['auto_fixed'].get(rule_id, 0)} |"
            )
    reason_counts = Counter(item["reason"] for result in results for item in result["manual"])
    lines.extend(["", "## 转人工原因 Top 5", ""])
    if reason_counts:
        lines.extend(["| 原因 | 数量 |", "| --- | ---: |"])
        lines.extend(f"| {_md(reason)} | {count} |" for reason, count in reason_counts.most_common(5))
    else:
        lines.append("没有转人工动作。")
    lines.extend(["", "## 原工程完整性与运行错误", ""])
    for result in results:
        unchanged = "一致" if result["source_unchanged"] else "不一致"
        lines.append(
            f"- `{_md(result['path'].name)}`：运行前 SHA-256 `{result['source_sha256_before']}`，"
            f"运行后 `{result['source_sha256_after']}`；前后一致：{unchanged}。"
        )
        for error in result["errors"]:
            lines.append(f"  - 错误：{_md(error)}")
    lines.extend(
        [
            "",
            "旧版 `.epro` 当前不支持写回，报告不列修后计数，并将所有试算候选记为转人工；不会把内存中的候选计作已修复。",
            "",
            "复现本批实地运行：",
            "",
            "```bash",
            "python scripts/field_fix_report.py /workspace/work/fieldtest --output docs/field-fix.md",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path, help="工程文件或包含工程文件的目录")
    parser.add_argument("-o", "--output", type=Path, default=Path("docs/field-fix.md"), help="Markdown 报告路径")
    args = parser.parse_args()
    try:
        paths = _find_project_files(args.projects)
        if not paths:
            raise ValueError("输入目录中没有 .eprj2、.epro2 或 .epro 工程")
        output_path = args.output.expanduser()
        if not output_path.is_absolute():
            output_path = REPO_ROOT / output_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="dfm-field-fix-", dir="/tmp") as temporary:
            temp_dir = Path(temporary)
            results = [run_project(path, temp_dir) for path in paths]
        report = render_markdown(results, args.projects[0].expanduser().resolve())
        output_path.write_text(report, encoding="utf-8")
        print(f"Wrote {output_path}")
        return 1 if any(result["status"] != "完成" for result in results) else 0
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
