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
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SUFFIXES = {".eprj2", ".epro2", ".epro"}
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
    for index, (_, board_result) in enumerate(_board_check_results(payload)):
        result.extend(dict(item, _pcb=index) for item in board_result.get("violations", []) if isinstance(item, dict))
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
    for index, (_, board_result) in enumerate(_board_fix_results(payload)):
        verification = board_result.get("verification", {})
        rejected = {
            (item.get("action"), item.get("target")): item.get("reason", "写回被拒，需人工复核")
            for item in board_result.get("writeback", {}).get("manual_actions", [])
        }
        for action in verification.get("actions", []):
            if not isinstance(action, dict):
                continue
            action = dict(action, _pcb=index)
            reason = rejected.get((action.get("action"), action.get("target")))
            if reason:
                action.update(status="manual_review", reason=reason)
            result.append(action)
    return result


def _rule_for_action(action: dict[str, Any], findings: list[dict[str, Any]], used: Counter[tuple[str, str]]) -> str:
    action_name = action.get("action")
    if action.get("rule_id"):
        return str(action["rule_id"])
    mapped = ACTION_RULES.get(str(action_name))
    target = str(action.get("target", ""))
    tier = str(action.get("tier", ""))
    if mapped:
        key = (mapped, target)
        used[key] += 1
        return mapped
    for finding in findings:
        if finding.get("_pcb") != action.get("_pcb") or str(finding.get("object", "")) != target:
            continue
        rule_id = str(finding.get("rule_id", "unknown"))
        key = (rule_id, target)
        if key not in used and str(finding.get("tier", "")) == tier:
            used[key] += 1
            return rule_id
    return "unknown"


def _summarize_actions(
    actions: list[dict[str, Any]],
    before_findings: list[dict[str, Any]],
    after_findings: list[dict[str, Any]] | None,
) -> tuple[dict[str, int], list[dict[str, str]]]:
    applied: Counter[str] = Counter()
    manual: list[dict[str, str]] = []
    used: Counter[tuple[str, str]] = Counter()
    unresolved = Counter(
        (item.get("_pcb"), str(item.get("rule_id", "unknown")), str(item.get("object", "")))
        for item in after_findings or []
    )
    for action in actions:
        rule_id = _rule_for_action(action, before_findings, used)
        target = str(action.get("target", ""))
        status = action.get("status")
        reason = str(action.get("reason") or "需人工复核")
        if status == "applied":
            key = (action.get("_pcb"), rule_id, target)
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


def _select_boards(paths: list[Path], selectors: list[str] | None) -> list[Path]:
    """Select filename number prefixes, accepting 01 02, 01,02 and 01-08."""
    if selectors is None:
        return paths
    requested: set[str] = set()
    for token in selectors:
        for part in token.split(","):
            bounds = part.split("-")
            if len(bounds) not in (1, 2) or not all(value.isdigit() for value in bounds):
                raise ValueError(f"无效板号：{part}")
            start, end = int(bounds[0]), int(bounds[-1])
            if not 1 <= start <= end <= 99:
                raise ValueError(f"无效板号范围：{part}")
            requested.update(f"{value:02d}" for value in range(start, end + 1))
    selected = [path for path in paths if path.name.split("-", 1)[0] in requested]
    missing = requested - {path.name.split("-", 1)[0] for path in selected}
    if missing:
        raise ValueError("未找到板号：" + ", ".join(sorted(missing)))
    return selected


def run_projects(
    paths: list[Path], temp_dir: Path, jobs: int = 1, *, accept_moves: bool = False,
) -> list[dict[str, Any]]:
    """Run independent projects concurrently, preserving input order and isolated copies."""
    if jobs < 1:
        raise ValueError("--jobs 必须至少为 1")

    def run(item: tuple[int, Path]) -> dict[str, Any]:
        index, path = item
        print(f"开始：{path.name}", file=sys.stderr, flush=True)
        options = {"accept_moves": True} if accept_moves else {}
        result = run_project(path, temp_dir / str(index), **options)
        print(f"结束：{path.name}；{result['status']}；{result['elapsed_seconds']:.2f}s", file=sys.stderr, flush=True)
        return result

    with ThreadPoolExecutor(max_workers=jobs) as executor:
        return list(executor.map(run, enumerate(paths)))


def run_project(path: Path, temp_dir: Path, *, accept_moves: bool = False) -> dict[str, Any]:
    """Keep default results and optionally compare a separately confirmed-move copy."""
    if not accept_moves:
        return _run_project(path, temp_dir)
    started = time.perf_counter()
    result = _run_project(path, temp_dir / "default")
    moves = _run_project(path, temp_dir / "accepted-moves", accept_moves=True)
    result["moves"] = moves
    result["elapsed_seconds"] = time.perf_counter() - started
    result["source_sha256_after"] = moves["source_sha256_after"]
    result["source_unchanged"] = (
        result["source_unchanged"] and moves["source_unchanged"]
        and result["source_sha256_before"] == result["source_sha256_after"]
    )
    if moves["status"] != "完成" or not result["source_unchanged"]:
        result["status"] = "失败"
    return result


def _move_rejections(payload: dict[str, Any]) -> dict[str, int]:
    # Failed moves retain action="manual_review". Match the suggestions actually
    # attempted by apply_plan, scoped to PCB, rather than counting all manual work.
    eligible = {
        (index, item.get("rule_id"), item.get("object"))
        for index, (_, board) in enumerate(_board_fix_results(payload))
        for item in board.get("manual_suggestions", board.get("plan", {}).get("manual_suggestions", []))
        if item.get("status") == "computed"
        and item.get("rule_id") in {"copper_to_board_edge", "drill_to_board_edge"}
    }
    return dict(Counter(
        str(action.get("reason") or "位移被拒，需人工复核")
        for action in _actions(payload)
        if (action["_pcb"], action.get("rule_id"), action.get("target")) in eligible
        and action.get("status") != "applied"
    ))


def _run_project(path: Path, temp_dir: Path, *, accept_moves: bool = False) -> dict[str, Any]:
    """Check, apply to an external copy, and compare recheck results."""
    path = path.expanduser().resolve()
    temp_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    digest_before = sha256(path)
    check_before_payload, check_error = _run_cli("check", str(path), "--format", "json")
    before_findings = _violations(check_before_payload)
    output = temp_dir / f"{path.stem}.field-fixed{path.suffix.lower()}"
    fix_payload = None
    fix_error = None
    check_after_payload = None
    after_error = None
    no_safe_actions = False
    if check_error is None:
        flags = ("--accept-moves",) if accept_moves else ()
        fix_payload, fix_error = _run_cli("fix", str(path), "--apply", "-o", str(output), "--format", "json", *flags)
        if fix_error is None:
            if output.is_file():
                check_after_payload, after_error = _run_cli("check", str(output), "--format", "json")
            else:
                board_results = _board_fix_results(fix_payload) if fix_payload is not None else []
                no_safe_actions = bool(board_results) and all(
                    "output" in result.get("writeback", {}) and result["writeback"]["output"] is None
                    for _, result in board_results
                ) and not any(action.get("status") == "applied" for action in _actions(fix_payload))
                if no_safe_actions:
                    # No artifact was written: carry forward the original findings, not a claimed recheck.
                    check_after_payload = check_before_payload
                else:
                    after_error = "写回未生成预期副本"
    after_findings = _violations(check_after_payload) if check_after_payload is not None else None
    applied, manual = _summarize_actions(
        _actions(fix_payload), before_findings, after_findings
    )
    digest_after = sha256(path)
    status = (
        "完成"
        if check_error is None
        and fix_error is None
        and digest_before == digest_after
        and (no_safe_actions or (output.is_file() and after_error is None))
        else "失败"
    )
    if no_safe_actions:
        writeback_status = "无安全可写动作，未生成副本"
    elif output.is_file() and after_error is None:
        writeback_status = "副本已复检"
    else:
        writeback_status = "副本未生成或复检失败"
    result = {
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
    if accept_moves:
        result["rejected_reasons"] = _move_rejections(fix_payload) if fix_payload is not None else None
    return result


def _tier_total(counts: dict[str, dict[str, int]] | None, tier: str) -> int | None:
    if counts is None:
        return None
    return sum(rule_counts.get(tier, 0) for rule_counts in counts.values())


def _md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _render_moves(results: list[dict[str, Any]]) -> list[str]:
    moves = [result["moves"] for result in results]
    total = (
        str(sum(item["after_total"] for item in moves))
        if all(item["after_total"] is not None for item in moves) else "未完整取得"
    )
    reasons: Counter[str] = Counter()
    for item in moves:
        reasons.update(item["rejected_reasons"] or {})
    rejected = (
        str(sum(reasons.values()))
        if all(item["rejected_reasons"] is not None for item in moves) else "未完整取得"
    )
    lines = [
        "", "## 确认建议位移（需人工确认，非默认）", "",
        f"确认位移后违规总数：{total}；被闸门拒绝的位移数：{rejected}。",
        "两种模式分别从原工程执行 fix --apply；本节额外启用 --accept-moves，仍执行连通性、板框、"
        "新增违规与写回闸门，并以副本复检计数。未生成副本且写回器确认无可写动作时沿用修前计数。",
        "拒绝数按 CLI 实际尝试的已计算板边位移建议逐动作统计（同一目标不同规则分别计数），"
        "包含验证回滚与写回拒绝；无法计算或 CLI 不支持执行的建议不计入拒绝数。", "",
        "| 工程 | 默认后违规 | 确认位移后违规 | 被拒位移数 | 拒绝原因分布（全部） | 状态 |",
        "| --- | ---: | ---: | ---: | --- | --- |",
    ]
    for result, item in zip(results, moves, strict=True):
        counts = item["rejected_reasons"]
        count = sum(counts.values()) if counts is not None else "未取得"
        distribution = "；".join(f"{_md(reason)} ×{n}" for reason, n in (counts or {}).items())
        if not distribution:
            distribution = "无" if counts is not None else "未取得"
        default = result["after_total"] if result["after_total"] is not None else "未取得"
        after = item["after_total"] if item["after_total"] is not None else "未取得"
        lines.append(
            f"| `{_md(result['path'].name)}` | {default} | {after} | {count} | {distribution} | "
            f"{item['status']}；{item['writeback_status']} |"
        )
    lines.extend(["", "### 位移拒绝原因总分布", "", "| 原因 | 数量 |", "| --- | ---: |"])
    lines.extend(f"| {_md(reason)} | {count} |" for reason, count in reasons.most_common())
    if not reasons:
        lines.append(f"| {'无' if rejected == '0' else '未完整取得'} | {rejected} |")
    for item in moves:
        for error in item["errors"]:
            lines.append(f"- `{_md(item['path'].name)}` 确认位移模式错误：{_md(error)}")
    return lines


def render_markdown(
    results: list[dict[str, Any]], sample_root: Path, run_date: date | None = None,
    *, jobs: int = 1, elapsed_seconds: float | None = None,
) -> str:
    run_date = run_date or date.today()
    before_total = sum(result["before_total"] for result in results)
    after_total = (
        str(sum(result["after_total"] for result in results))
        if all(result["after_total"] is not None for result in results) else "未完整取得"
    )
    fixed_total = sum(sum(result["auto_fixed"].values()) for result in results)
    unchanged_total = sum(result["source_unchanged"] for result in results)
    manual_rules = Counter(item["rule_id"] for result in results for item in result["manual"])
    main_manual = "、".join(f"`{rule}`（{count} 项）" for rule, count in manual_rules.most_common(3)) or "无"
    lines = [
        "# 真实工程离线修复报告",
        "",
        f"本次 {len(results)} 个工程违规总数：修前 {before_total} → 修后 {after_total}。  ",
        f"成功写回并经副本复检确认消除目标违规的动作共 {fixed_total} 项。  ",
        f"原文件 SHA-256 不变：{unchanged_total}/{len(results)}，"
        + ("原文件全部不变。  " if unchanged_total == len(results) else "存在原文件变化。  "),
        f"主要剩余人工类别：{main_manual}。",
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
        "修复前后以违规条数计，括号内为 below_limit / below_recommended；使用 CLI 默认 auto/standard/1oz/cnc，"
        "不限自动试算数量。一个工程内的全部 PCB 合并计数，成功项只计写入副本且复检消除目标违规的动作。",
        "人工项为修复动作中的人工复核、回滚或写回被拒项；原因按原始文本聚合，每工程列前三。",
        "",
        (
            "| 板子 | 格式 | 修复前 | 修复后 | 成功写回项 | 人工项 Top 原因 | 原文件 SHA-256 是否不变 | 耗时 |"
        ),
        "| --- | --- | ---: | --- | --- | --- | --- | ---: |",
    ]
    for result in results:
        before = (
            f"{result['before_total']}（{_tier_total(result['before_counts'], 'below_limit')} / "
            f"{_tier_total(result['before_counts'], 'below_recommended')}）"
        )
        after = (
            f"{result['after_total']}（{_tier_total(result['after_counts'], 'below_limit')} / "
            f"{_tier_total(result['after_counts'], 'below_recommended')}）；{result['writeback_status']}"
            if result["after_counts"] is not None
            else f"— (未写回)；{result['writeback_status']}"
        )
        fixed = ", ".join(f"`{rule}` {count}" for rule, count in result["auto_fixed"].items()) or "0"
        fixed = f"{sum(result['auto_fixed'].values())} 项：{fixed}" if result["auto_fixed"] else "0"
        reasons = Counter(item["reason"] for item in result["manual"])
        manual = f"共 {len(result['manual'])} 项；" + "；".join(
            f"{_md(reason)} ×{count}" for reason, count in reasons.most_common(3)
        )
        intact = "是" if result["source_unchanged"] else "否"
        lines.append(
            f"| `{_md(result['path'].name)}` | `{result['path'].suffix.lower()}` | {before} | {after} | "
            f"{fixed} | {manual} | {intact} | {result['elapsed_seconds']:.2f}s |"
        )
    if elapsed_seconds is not None:
        lines.extend(["", f"本批工程并行数：{jobs}；整批墙钟耗时：{elapsed_seconds:.2f}s（逐工程耗时包含并行竞争）。"])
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
            after_limit = after.get("below_limit", 0) if result["after_counts"] is not None else "—"
            after_recommended = after.get("below_recommended", 0) if result["after_counts"] is not None else "—"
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
    has_moves = any("moves" in result for result in results)
    if has_moves:
        lines.extend(_render_moves(results))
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
            "`.eprj2`、`.epro2` 与旧版 `.epro` 均执行真实副本写回与离线复检；"
            "无安全可写动作且写回器未生成副本时，修后计数沿用原工程检查结果，不代表副本复检。",
            "",
            "复现本批实地运行：",
            "",
            "```bash",
            f"python scripts/field_fix_report.py {sample_root} --jobs {jobs}"
            + (" --accept-moves --output /workspace/work/field-fix-moves.md" if has_moves
               else " --output docs/field-fix.md"),
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path, help="工程文件或包含工程文件的目录")
    parser.add_argument("-o", "--output", type=Path, default=Path("docs/field-fix.md"), help="Markdown 报告路径")
    parser.add_argument("--boards", nargs="+", help="按文件名前缀过滤工程，如 01 02、01,02 或 01-08")
    parser.add_argument("--jobs", type=int, default=1, help="同时处理的工程数，默认 1；工程内全部 PCB 一起处理")
    parser.add_argument(
        "--accept-moves", action="store_true", help="额外比较确认建议位移后的结果（需人工确认，非默认）",
    )
    args = parser.parse_args()
    try:
        if args.jobs < 1:
            raise ValueError("--jobs 必须至少为 1")
        paths = _select_boards(_find_project_files(args.projects), args.boards)
        if not paths:
            raise ValueError("输入目录中没有 .eprj2、.epro2 或 .epro 工程")
        output_path = args.output.expanduser()
        if not output_path.is_absolute():
            output_path = REPO_ROOT / output_path
        if output_path.resolve() in paths:
            raise ValueError("报告路径不能覆盖原工程")
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="dfm-field-fix-", dir="/tmp") as temporary:
            temp_dir = Path(temporary)
            results = run_projects(paths, temp_dir, args.jobs, accept_moves=args.accept_moves)
        report = render_markdown(
            results, args.projects[0].expanduser().resolve(),
            jobs=args.jobs, elapsed_seconds=time.perf_counter() - started,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(report, encoding="utf-8")
        print(f"Wrote {output_path}")
        return 1 if any(result["status"] != "完成" for result in results) else 0
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
