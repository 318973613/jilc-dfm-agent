import argparse
import json
import os
import sys

from dfm_agent import __version__
from dfm_agent.fix import apply_plan, plan
from dfm_agent.models import Board
from dfm_agent.parser import parse as _parse_project
from dfm_agent.parser import parse_all as _parse_project_all
from dfm_agent.report_coverage import aggregate_coverage
from dfm_agent.report_coverage import check_with_coverage as check
from dfm_agent.rules.engine import load_rules, recommendation_policy, recommendation_source, resolve_profile
from dfm_agent.rules.profile_hint import fpc_hint

_RULE_NAMES = {
    "solder_mask_bridge": "阻焊桥宽度",
    "silk_outside_board": "丝印超出板框",
    "silk_on_board_edge": "丝印到板边间距",
    "keepout_violation": "禁止区域侵入",
    "min_track_width": "最小线宽",
    "min_clearance": "最小线距",
    "min_via_hole": "最小过孔孔径",
    "min_via_annular_ring": "最小过孔焊环（名义值）",
    "min_silk_width": "最小丝印笔画宽度",
    "min_silk_height": "最小丝印字高",
    "copper_to_board_edge": "铜到板边间距",
    "via_hole_spacing": "过孔孔壁间距",
    "pth_hole_spacing": "插件孔孔壁间距",
    "pad_track_clearance": "焊盘到走线间距",
    "silk_pad_overlap": "丝印到焊盘间距",
    "drill_to_board_edge": "钻孔孔壁到板边间距",
    "via_board_edge": "过孔铜盘到板边间距",
    "acute_trace_angle": "走线锐角筛查",
    "isolated_short_trace": "孤立短线筛查",
    "min_pth_annular_ring": "最小插件孔焊环",
}


def _rule_catalog(profile, edge):
    from dfm_agent.fix.planner import AUTO_RULES

    _, selected = load_rules(profile=profile, edge=edge)
    rows = []
    for rule in selected:
        source = rule["source_url"]
        if source.startswith("approximation:"):
            status = "近似待核实"
        elif source.startswith("https://"):
            status = "已核实官方链接"
        else:
            status = "unverified 启发式"
        row = {
            "id": rule["id"],
            "name": _RULE_NAMES[rule["id"]],
            "threshold": rule["threshold_mm"],
            "threshold_mm": rule["threshold_mm"],
            "limit": rule.get("limit_mm"),
            "limit_mm": rule.get("limit_mm"),
            "limit_source_url": rule.get("limit_source_url"),
            "unit": "°" if rule["kind"] == "acute_angle" else "mm",
            "severity": rule["severity"],
            "severity_by_tier": {"below_limit": "error", "below_recommended": "warning"},
            "source_status": status,
            "source_url": source,
            "default_enabled": rule["kind"] != "acute_angle",
            "auto_fix": rule["id"] in AUTO_RULES,
            "note": rule.get("note", ""),
        }
        if "reference_url" in rule:
            row["reference_url"] = rule["reference_url"]
        if "min_diameter_mm" in rule:
            row["min_diameter_mm"] = rule["min_diameter_mm"]
        if "limit_min_diameter_mm" in rule:
            row["limit_min_diameter_mm"] = rule["limit_min_diameter_mm"]
        rows.append(row)
    return {"profile": profile, "edge": edge, "copper": "1oz", "rules": rows}


def _rules_text(catalog):
    lines = [
        f"规则目录（{catalog['profile']} / {catalog['edge']} / 1oz）",
        "| 规则 ID | 中文名 | 阈值与单位 | 严重级别 | 来源 | 默认启用 | 可自动修复 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in catalog["rules"]:
        threshold = f"{row['threshold']:g} {row['unit']}"
        if "min_diameter_mm" in row:
            threshold += f"（最小外径 {row['min_diameter_mm']:g} mm）"
        source = f"{row['source_status']}：{row['source_url']}"
        lines.append(
            f"| {row['id']} | {row['name']} | {threshold} | "
            f"{'错误' if row['severity'] == 'error' else '警告'}（{row['severity']}） | "
            f"{source} | {'是' if row['default_enabled'] else '否'} | {'是' if row['auto_fix'] else '否'} |"
        )
    lines.append("自动修复表示支持安全试算，实际动作须通过间距及连接校验；来源分类沿用现有规则核实记录。")
    lines.append("阈值为推荐值；命中分为 below_limit（error）与 below_recommended（warning）。")
    for row in catalog["rules"]:
        lines.append(
            f"{row['id']}：推荐 {row['threshold']:g} {row['unit']}；"
            f"加工极限 {_mm_text(row['limit'])}；极限依据 {row['limit_source_url'] or '无'}"
        )
        if "limit_min_diameter_mm" in row:
            lines.append(f"  过孔外径极限 {row['limit_min_diameter_mm']:g} mm；焊环极限须按实际孔径换算。")
    lines.extend(f"{row['id']}：{row['note']}" for row in catalog["rules"] if row["note"])
    return "\n".join(lines)


def parse(path):
    board = _parse_project(path)
    if len(board.pcbs) > 1:
        raise ValueError(
            (
                "工程含多个 PCB；请使用 python -m dfm_agent.parser "
                'check "工程路径" 按板分组检查，或增加 --pcb "名称或序号" 选择单板'
            )
        )
    return board


def _boards(path, pcb=None):
    """Load independent PCB models; never run DFM against a merged project."""
    if str(path).lower().endswith(".json"):
        board = Board.from_json(path)
        if pcb not in (None, "1", getattr(board, "pcb_name", None)):
            raise ValueError(f"Board JSON 只有一块板，找不到 PCB“{pcb}”")
        return [board]
    return _parse_project_all(path, pcb)


def _pcb_label(board, boards):
    name = getattr(board, "pcb_name", None) or "PCB"
    if sum((getattr(item, "pcb_name", None) or "PCB") == name for item in boards) > 1:
        return f"{name} ({getattr(board, 'pcb_index', '?')})"
    return name


def _check_board(board, args):
    from dfm_agent.rules.castellated import post_processors
    from dfm_agent.rules.engine import process_findings

    processors = post_processors(getattr(args, "process_option", None) == "castellated")
    result = check(
        board,
        args.rules,
        args.layers,
        args.copper,
        profile=args.profile,
        edge=args.edge,
        process=args.process,
        heuristics=args.heuristics,
        post_processors=processors,
    )
    from dfm_agent.profile_hint import attach

    attach(board, result, project=args.project, profile=args.profile,
           compare=getattr(args, "profile_compare", None), rules_path=args.rules, layers=args.layers,
           edge=args.edge, heuristics=args.heuristics, post_processors=processors)
    if args.tier == "limit":
        result["violations"] = [v for v in result["violations"] if v.get("tier") == "below_limit"]
    if args.tier == "limit" and "violations" in result:
        _, definitions = load_rules(args.rules, args.layers, args.copper, result["profile"], args.edge, args.process)
        result["violations"] = process_findings(
            board, result["violations"], {rule["kind"]: rule for rule in definitions}, args.process, args.edge,
            post_processors=processors,
        )
    result.update(fpc_hint(board, args.process, args.project))
    return result


def _fix_board(board, args):
    profile, source, count = resolve_profile(board, args.profile, args.layers)
    fix_plan = plan(
        board,
        args.rules,
        args.layers,
        args.copper,
        profile=profile,
        edge=args.edge,
        process=args.process,
        max_auto_actions=args.max_auto_actions,
    )
    _, verification = apply_plan(
        board,
        fix_plan,
        args.rules,
        args.layers,
        args.copper,
        profile=profile,
        edge=args.edge,
        process=args.process,
        max_auto_actions=args.max_auto_actions,
        accept_moves=getattr(args, "accept_moves", None),
    )
    from dfm_agent.net_identity import NetIdentity, canonicalization

    identity = NetIdentity(board)
    result = {
        "net_table_status": identity.status,
        "net_name_conflicts": identity.conflicts,
        "net_canonicalize": canonicalization.get(),
        "plan": fix_plan,
        "manual_suggestions": fix_plan.get("manual_suggestions", []),
        "verification": verification,
        "profile": profile,
        "profile_source": source,
        "detected_copper_layer_count": count,
    }
    if source != "user" and count > 6:
        result["layer_notice"] = f"检测到{count}层，超过6层，按6layer阈值检查；请按实际叠层人工复核"
    result.update(fpc_hint(board, args.process, args.project))
    return result


def _grouped_results(boards, values):
    if len(boards) == 1:
        return values[0]
    return {
        **({"net_name_conflicts": [
            {"pcb": _pcb_label(board, boards), **conflict}
            for board, value in zip(boards, values, strict=False)
            for conflict in value.get("net_name_conflicts", [])
        ]} if any(v.get("net_table_status") == "known" or v.get("net_name_conflicts") for v in values) else {}),
        **({"coverage": aggregate_coverage(v["coverage"] for v in values)}
           if all("coverage" in v for v in values) else {}),
        "pcbs": [
            {"name": _pcb_label(board, boards), "check": value} for board, value in zip(boards, values, strict=False)
        ]
    }


def _display_values(value):
    """Copy CLI geometry output, rounding mm values without changing calculations."""
    if isinstance(value, float):
        return round(value, 4) or 0.0
    if isinstance(value, dict):
        return {key: item if key == "manual_suggestions" else _display_values(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_display_values(item) for item in value]
    return value


def _mm_text(value):
    if value is None:
        return "待人工确定"
    if isinstance(value, dict) and value and all(k.startswith(("track:", "via:")) for k in value):
        return json.dumps(value, ensure_ascii=False) + " mm"
    if isinstance(value, (list, tuple)):
        return " × ".join(f"{v:.4f}" for v in value) + " mm"
    return f"{value:.4f} mm"


def _layer_notice(board):
    info = getattr(board, "parser_info", {}) or {}
    count = info.get("copper_layer_count")
    if not isinstance(count, int) or count < 4:
        return None
    if count == 4:
        profile = "4layer"
    elif count == 6:
        profile = "6layer"
    else:
        return f"检测到{count}层；当前仅提供2/4/6层 profile，请按实际工艺明确选择最接近的配置"
    return f"检测到{count}层，建议 --profile {profile}"


def _text_summary(command, result):
    limit = 6
    source = "用户指定" if result["profile_source"] == "user" else result["profile_source"]
    if command == "check":
        findings = result["violations"]
        lines = [
            f"DFM 检查摘要（{source} → {result['profile']}）",
            f"规则配置：{result['profile']} / {result['edge']}；单位：mm",
            f"发现违规：{len(findings)} 条（离线规则结果）",
            f"低于极限 {sum(v.get('tier') == 'below_limit' for v in findings)} 条 / "
            f"低于推荐 {sum(v.get('tier') == 'below_recommended' for v in findings)} 条",
        ]
        coverage = result.get("coverage") or {}
        if coverage and not coverage.get("complete", True):
            lines.append(f"覆盖不完整：{coverage.get('unsupported')}；请用编辑器 DRC 复核")
        if result.get("layer_notice"):
            lines.append(result["layer_notice"])
        for item in findings[:limit]:
            lines += [
                f"- {item['object']}：{item['rule_id']} [{item['tier']} / {item['severity']}]",
                f"  测量 {_mm_text(item['measured_mm'])}；阈值 {_mm_text(item['threshold_mm'])}（推荐值）；"
                f"极限 {_mm_text(item['limit'])}",
                f"  {item['consequence']}",
            ]
    else:
        verification = result["verification"]
        findings = verification["actions"]
        statuses = {"applied": "试算通过", "manual_review": "人工复核", "rolled_back": "已回滚"}
        counts = {key: sum(a["status"] == key for a in findings) for key in statuses}
        writeback = result.get("writeback")
        if writeback:
            title = "修复副本摘要（已写回并复检）" if writeback.get("output") else "修复写回摘要（未生成副本）"
        else:
            title = "修复试算摘要（dry-run，未写回工程）"
        lines = [
            f"{title}（{source} → {result['profile']}）",
            f"违规：{verification['violations_before']} → {verification['violations_after']} 条",
            "；".join(f"{label}：{counts[key]}" for key, label in statuses.items()),
            f"网络连接保持不变：{'是' if verification['network_unchanged'] else '否'}",
        ]
        if result.get("layer_notice"):
            lines.append(result["layer_notice"])
        if writeback and writeback.get("output"):
            lines.append(f"副本：{writeback['output']}")
        if writeback and writeback.get("manual_actions"):
            lines.append(f"需人工写回：{len(writeback['manual_actions'])} 项")
        if writeback and writeback.get("note"):
            lines.append(writeback["note"])
        manual_by_target = {item["target"]: item["reason"] for item in (writeback or {}).get("manual_actions", [])}
        visible_findings = findings[:limit]
        visible_targets = {item["target"] for item in visible_findings}
        visible_findings += [
            item
            for item in findings[limit:]
            if item["target"] in manual_by_target and item["target"] not in visible_targets
        ]
        for item in visible_findings:
            if item["target"] in manual_by_target:
                lines += [
                    f"- {item['target']}：{manual_by_target[item['target']]}；"
                    f"{_mm_text(item['before'])} → {_mm_text(item['after'])}",
                    f"  原因：{item['reason']}",
                ]
            else:
                lines += [
                    f"- {item['target']}：{statuses.get(item['status'], item['status'])}；"
                    f"{_mm_text(item['before'])} → {_mm_text(item['after'])}",
                    f"  原因：{item['reason']}",
                ]
        from dfm_agent.fix.suggestions import suggestion_text

        if result.get("manual_suggestions"):
            lines.append("人工处理建议（已确认项的执行结果见上）：" if any(
                a["action"] == "move" for a in verification["actions"]
            ) else "人工处理建议（仅展示，不自动移动）：")
            lines.extend("- " + suggestion_text(item) for item in result["manual_suggestions"])
    hidden_count = len(findings) - len(visible_findings) if command == "fix" else len(findings) - limit
    if hidden_count > 0:
        lines.append(f"另有 {hidden_count} 条；完整明细请使用 --format json。")
    if command == "check" and "heuristics" in result:
        screening = result["heuristics"]
        lines.append(f"启发式警告：{len(screening)} 条（不计入违规数）")
        for item in screening[:limit]:
            lines += [
                f"- {item['object']}：{item['rule_id']}（warning）",
                f"  角度 {item['measured_degrees']:.4f}°；阈值 {item['threshold_degrees']:.4f}°",
            ]
        if len(screening) > limit:
            lines.append(f"另有 {len(screening) - limit} 条启发式警告；完整明细请使用 --format json。")
    from dfm_agent.net_identity import summary as net_summary

    net_report = (dict(result, violations=result["verification"].get("remaining_violations", []))
                  if command == "fix" else result)
    lines.append(net_summary(net_report))
    if result.get("process_notice"):
        lines[1:1] = [result["process_notice"]] + [
            f"  依据：{item['source']}={item['value']}（关键字 {item['keyword']}）"
            for item in result["process_evidence"]
        ]
    if result.get("profile_hint"):
        from dfm_agent.profile_hint import text

        lines[1:1] = [text(result["profile_hint"])]
    return "\n".join(lines)


def stats(board):
    result = {
        "counts": {
            "tracks": len(board.tracks),
            "vias": len(board.vias),
            "pads": len(board.pads),
            "texts": len(board.texts),
            "board_outline": len(board.board_outline),
        },
        "min_track_width_mm": min((x.width for x in board.tracks), default=None),
        "min_via_hole_mm": min((x.hole for x in board.vias), default=None),
        "min_via_diameter_mm": min((x.diameter for x in board.vias), default=None),
        "layers": sorted(set(board.layers)),
        "units": "mm",
    }
    info = getattr(board, "parser_info", {}) or {}
    result["copper_layer_count"] = info.get("copper_layer_count")
    notice = _layer_notice(board)
    if notice:
        result["layer_notice"] = notice
    return result


def _main():
    parser = argparse.ArgumentParser(prog="python -m dfm_agent")
    parser.add_argument("--version", action="version", version=f"dfm-agent {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    p_doctor = sub.add_parser("doctor", help="检查 Python、可选依赖、Codex、桌面客户端、密钥及示例目录")
    p_doctor.add_argument("--format", choices=["table", "json"], default="table", help="输出格式（默认 table）")
    p_try = sub.add_parser("try", help="离线生成演示工程并体验检查、修复、预览与报告全流程")
    p_try.add_argument("-o", "--output", default="out", help="演示输出目录（默认 out/）")
    p_try.add_argument("--format", choices=["eprj2", "eprj3"], default="eprj2", help="演示工程格式（默认 eprj2）")
    p_rules = sub.add_parser("rules", help="列出规则阈值、来源、默认启用状态与自动修复能力")
    p_rules.add_argument(
        "--profile", choices=["2layer", "4layer", "6layer"], default="2layer", help="工艺档位（默认 2layer）"
    )
    p_rules.add_argument("--edge", choices=["cnc", "vcut"], default="cnc", help="板边工艺（默认 cnc）")
    p_rules.add_argument("--format", choices=["text", "json"], default="text", help="输出格式（默认中文表格 text）")
    p_stats = sub.add_parser("stats", help="统计工程图元数量、层数与最小尺寸")
    p_stats.add_argument("project")
    p_stats.add_argument("--pcb", help="按板名或从 1 开始的序号选择 PCB")
    p_diff = sub.add_parser("diff", help="对比两个工程版本的新增、已解决和仍存在违规")
    p_diff.add_argument("old_project", help="旧版本工程路径")
    p_diff.add_argument("new_project", help="新版本工程路径")
    p_diff.add_argument("--pcb", help="按板名或从 1 开始的序号选择 PCB")
    p_diff.add_argument("--format", choices=["md", "json", "html"], default="md", help="输出格式（默认 md）")
    p_diff.add_argument("-o", "--output", help="报告输出路径；省略时打印到标准输出")
    p_check = sub.add_parser("check", help="按工艺规则离线检查工程并输出违规")
    p_check.add_argument("project")
    p_check.add_argument("--pcb", help="按板名或从 1 开始的序号选择 PCB")
    p_check.add_argument("--strict-coverage", action="store_true", help="覆盖不完整时返回退出码 1")
    p_check.add_argument("--rules")
    p_check.add_argument("--tier", choices=["all", "limit"], default="all", help="筛选档位；limit 仅显示低于加工极限项")
    p_check.add_argument("--layers", type=int, default=2)
    p_check.add_argument("--copper", default="1oz")
    p_check.add_argument("--heuristics", action="store_true", help="启用锐角等启发式警告，不计入违规数")
    p_check.add_argument(
        "--process", choices=["standard", "fpc"], default="standard", help="板厂工艺；FPC 采用嘉立创柔性板线宽/线距限值"
    )
    p_fix = sub.add_parser("fix", help="安全试算修复，可写入工程副本并复检")
    p_fix.add_argument("project")
    p_fix.add_argument("--pcb", help="按板名或从 1 开始的序号选择 PCB")
    p_fix.add_argument("--dry-run", action="store_true", help="仅试算，不写回（默认）")
    p_fix.add_argument("--apply", action="store_true", help="将通过安全闸门的动作写入工程副本")
    p_fix.add_argument("-o", "--output", help="副本输出路径；需与 --apply 一起使用")
    p_fix.add_argument("--force", action="store_true", help="覆盖已存在的输出副本，不能覆盖输入工程")
    for p in (p_fix, p_try):
        p.add_argument("--accept-moves", nargs="?", const="", default=None, metavar="TARGETS",
                       help="人工确认建议位移；无值接受全部，或指定 track:1,via:1（从 0 开始）")
    p_fix.add_argument("--rules")
    p_fix.add_argument("--layers", type=int, default=2)
    p_fix.add_argument("--copper", default="1oz")
    p_fix.add_argument(
        "--process", choices=["standard", "fpc"], default="standard", help="板厂工艺；FPC 采用嘉立创柔性板线宽/线距限值"
    )
    p_fix.description = (
        "离线试算；--apply 可写回 .eprj2、.epro2 或 .eprj3 工程副本（EPRJ3 仅修改 LINE 线宽和 VIA 外径）"
    )
    p_fix.add_argument("--max-auto-actions", type=int, default=None, help="每板候选试算上限，默认不限")
    for p in (p_check, p_fix):
        p.add_argument(
            "--format",
            choices=["json", "text", "sarif"] if p is p_check else ["json", "text"],
            default="json",
            help="输出格式；text 为中文摘要，json 保留完整明细（默认）；check 支持 SARIF 2.1.0",
        )
    p_agent = sub.add_parser("agent", help="用自然语言请求检查并生成智能解读报告")
    p_agent.add_argument("project")
    p_agent.add_argument("request")
    p_agent.add_argument("--backend", choices=["api", "codex-cli"], default="api", help="Agent 后端，默认 api")
    p_agent.add_argument("--api", choices=["chat", "responses"], default="chat")
    p_bom = sub.add_parser("bom", help="提取物料清单并检查本地元件快照")
    p_bom.add_argument("source")
    p_bom.add_argument("--snapshot", default="data/jlc_parts_snapshot.csv")
    p_bom.add_argument("--output")
    p_desktop = sub.add_parser("desktop", help="启动桌面界面查看工程与检查结果")
    p_desktop.add_argument("project")
    p_desktop.add_argument("--dry-run", action="store_true")
    p_render = sub.add_parser("render", help="生成 SVG 几何预览")
    p_render.add_argument("project")
    p_render.add_argument("--pcb", help="按板名或从 1 开始的序号选择 PCB")
    p_render.add_argument("--check")
    p_render.add_argument("-o", "--output", required=True)
    p_render.add_argument("--png", nargs="?", const="", metavar="PATH", help="额外输出 PNG，默认与 SVG 同名")
    p_report = sub.add_parser("report", help="生成单文件中文 HTML DFM 报告")
    p_report.add_argument("source", help="工程路径或 Board JSON")
    p_report.add_argument("--fixed", help="已写回修复副本路径；增加修复前后对比及独立复检")
    p_report.add_argument("--pcb", help="按板名或从 1 开始的序号选择 PCB")
    p_report.add_argument("--profile", choices=["auto", "2layer", "4layer", "6layer"], default="auto")
    p_report.add_argument("--edge", choices=["cnc", "vcut"], default="cnc")
    p_report.add_argument("--process", choices=["standard", "fpc"], default="standard")
    p_report.add_argument(
        "--max-auto-fix", type=int, default=None, metavar="N", help="每板自动修复候选上限，默认不限（可选时间保护）"
    )
    p_report.add_argument("--agent", action="store_true", help="加入 Agent 中文解读；无密钥时使用离线模板")
    p_report.add_argument("-o", "--output", required=True, help="HTML 输出路径")
    from dfm_agent.agent.client import VENDOR_CHOICES

    for p in (p_agent, p_report):
        p.add_argument(
            "--vendor", choices=VENDOR_CHOICES, default=None, help="模型厂商，优先于 DFM_VENDOR；无密钥时使用离线模板"
        )
    for p in (p_check, p_fix, p_agent):
        p.add_argument(
            "--profile",
            choices=["auto", "2layer", "4layer", "6layer"],
            default="auto",
            help="工艺档位；默认 auto 按检测到的铜层数选择，显式档位优先",
        )
        p.add_argument("--edge", choices=["cnc", "vcut"], default="cnc")
    from dfm_agent.manual_guide import register_command

    register_command(sub)
    for command in ("check", "report", "guide"):
        sub.choices[command].add_argument(
            "--profile-compare", choices=["fpc"], help="只读复检 FPC 1oz/0.5oz，输出完整逐项对照"
        )
    for command in ("check", "fix", "guide", "diff", "report"):
        sub.choices[command].add_argument(
            "--net-canonicalize", action="store_true",
            help="仅在检查模型内采用每板 NET 表唯一大小写匹配；无声明或歧义不推断，不写回网络名",
        )
    for command in ("rules", "check", "fix", "guide", "report", "agent"):
        sub.choices[command].add_argument(
            "--recommend-source", choices=["serviceguide", "capability"], default="serviceguide",
            help="推荐值来源；默认 serviceguide，capability 仅替换有明确多层数据的推荐值",
        )
    for command in ("check", "fix", "guide", "diff", "report", "try"):
        sub.choices[command].add_argument(
            "--process-option", choices=["castellated"], default=os.environ.get("DFM_PROCESS_OPTION"),
            help="显式启用金属化半孔专用复核；默认关闭，普通孔违规仅加半孔提示",
        )
    args = parser.parse_args()
    from dfm_agent.rules.castellated import castellated_policy

    with castellated_policy(getattr(args, "process_option", None) == "castellated"):
        return _dispatch(args, parser)


def _dispatch(args, parser):
    recommendation_source.set(getattr(args, "recommend_source", "serviceguide"))
    from dfm_agent.net_identity import canonicalization

    canonicalization.set(getattr(args, "net_canonicalize", False))
    if args.command == "diff":
        from dfm_agent.diff import run_diff

        raise SystemExit(run_diff(args.old_project, args.new_project, args.pcb, args.format, args.output))
    if args.command == "guide":
        from dfm_agent.profile_hint import run_guide

        run_guide(args)
        return
    if args.command == "doctor":
        from dfm_agent.doctor import diagnose, format_table

        report = diagnose()
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.format == "json" else format_table(report))
        raise SystemExit(1 if report["status"] == "fail" else 0)
    if args.command == "rules":
        catalog = _rule_catalog(args.profile, args.edge)
        print(json.dumps(catalog, ensure_ascii=False, indent=2) if args.format == "json" else _rules_text(catalog))
        return
    if args.command == "try":
        from dfm_agent.quickstart import run_quickstart
        from dfm_agent.rules.castellated import castellated_policy

        with castellated_policy(args.process_option == "castellated", inherit=True):
            if args.accept_moves is None:
                run_quickstart(args.output, args.format)
            else:
                from dfm_agent.fix.accepted_try import run

                run(args.output, args.format, args.accept_moves)
        return
    if args.command == "fix":
        if args.apply and args.dry_run:
            parser.error("fix 的 --apply 与 --dry-run 不能同时使用")
        if args.apply and not args.output:
            parser.error("fix --apply 需要指定 -o/--output 副本路径")
        if not args.apply and args.output:
            parser.error("fix -o/--output 需要与 --apply 一起使用")
        if args.force and not args.apply:
            parser.error("fix --force 需要与 --apply 一起使用")
    if args.command == "render":
        from pathlib import Path

        from dfm_agent.render import convert_png, render

        boards = _boards(args.project, args.pcb)
        report = json.loads(Path(args.check).read_text(encoding="utf-8")) if args.check else None
        for board in boards:
            selected_report = report
            if isinstance(report, dict) and report.get("pcbs"):
                label = _pcb_label(board, boards)
                selected_report = next((item["check"] for item in report["pcbs"] if item.get("name") == label), None)
            output_path = Path(args.output)
            png_path = args.png or None
            if len(boards) > 1:
                import re

                slug = re.sub(r"[^\w.-]+", "_", _pcb_label(board, boards)).strip("_.") or "pcb"
                output_path = output_path.with_name(f"{output_path.stem}-{slug}{output_path.suffix or '.svg'}")
                if args.png:
                    p = Path(args.png)
                    png_path = p.with_name(f"{p.stem}-{slug}{p.suffix or '.png'}")
            output = render(board, output_path, selected_report)
            print(f"{_pcb_label(board, boards)}：SVG 已写入 {output}")
            if args.png is not None:
                png = convert_png(output, png_path)
                if png is None:
                    print("PNG 未生成：请安装可选 cairosvg 或系统 rsvg-convert；SVG 已保留。", file=sys.stderr)
                else:
                    print(f"PNG 已写入 {png}")
        return
    if args.command == "desktop":
        from dfm_agent.desktop import main as desktop_main

        desktop_main(args.project)
        return
    if args.command == "report":
        from dfm_agent.report_html import create_multi_report, create_report

        boards = _boards(args.source, args.pcb)
        from dfm_agent.agent.client import vendor_context

        with vendor_context(args.vendor):
            if len(boards) == 1:
                output = create_report(
                    boards[0],
                    args.source,
                    args.output,
                    profile=args.profile,
                    edge=args.edge,
                    agent=args.agent,
                    process=args.process,
                    profile_compare=getattr(args, "profile_compare", None),
                    max_auto_fix=args.max_auto_fix,
                    fixed=args.fixed,
                )
            else:
                output = create_multi_report(
                    boards,
                    args.source,
                    args.output,
                    profile=args.profile,
                    edge=args.edge,
                    agent=args.agent,
                    process=args.process,
                    profile_compare=getattr(args, "profile_compare", None),
                    max_auto_fix=args.max_auto_fix,
                    fixed=args.fixed,
                )
        print(f"HTML 报告已写入 {output}")
        return
    if args.command == "agent":
        from dfm_agent.agent.runner import run

        board = Board.from_json(args.project) if str(args.project).lower().endswith(".json") else parse(args.project)
        if args.backend == "codex-cli":
            from dfm_agent.agent.codex_backend import run as run_codex

            profile, _, _ = resolve_profile(board, args.profile)
            path, _ = run_codex(board, args.request, args.project, profile=profile, edge=args.edge)
            print(f"报告已写入 {path}")
            return
        from dfm_agent.agent.client import OpenAIClient

        try:
            client = OpenAIClient(api=args.api, vendor=args.vendor)
        except ValueError as exc:
            parser.error(str(exc))
        profile, _, _ = resolve_profile(board, args.profile)
        path, _ = run(board, args.request, args.project, client, profile=profile, edge=args.edge)
        print(f"报告已写入 {path}")
        return
    if args.command == "bom":
        from pathlib import Path

        from dfm_agent.bom import check as bom_check
        from dfm_agent.bom import extract_project

        source = Path(args.source)
        result = (
            extract_project(source)
            if source.suffix.lower() not in (".json",)
            else json.loads(source.read_text(encoding="utf-8"))
        )
        if args.output:
            Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result = bom_check(result, args.snapshot)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    boards = _boards(args.project, args.pcb)
    if args.command == "stats":
        result = _grouped_results(boards, [stats(board) for board in boards])
    elif args.command == "check":
        values = [_check_board(board, args) for board in boards]
        result = _grouped_results(boards, values)
    else:
        values = [_fix_board(board, args) for board in boards]
        if args.apply:
            from pathlib import Path

            from dfm_agent.writer import write_applied_actions

            source_path = Path(args.project).expanduser()
            if source_path.is_dir() or source_path.suffix.lower() == ".eprj3":
                from dfm_agent.writer.eprj3 import write_applied_actions

            write_applied_actions(
                args.project,
                args.output,
                list(zip(boards, values, strict=False)),
                rules=args.rules,
                layers=args.layers,
                copper=args.copper,
                profile=args.profile,
                edge=args.edge,
                process=args.process,
                force=args.force,
            )
        result = _grouped_results(boards, values)
    incomplete = args.command == "check" and not result.get("coverage", {}).get("complete", True)
    result = _display_values(result)
    if args.command == "check" and args.format == "sarif":
        from dfm_agent.sarif import to_sarif

        result = to_sarif(result, args.project, args.rules)
    if getattr(args, "format", "json") == "text":
        if len(boards) > 1:
            print(
                "\n\n".join(
                    f"PCB：{entry['name']}\n" + _text_summary(args.command, entry["check"]) for entry in result["pcbs"]
                )
            )
        else:
            print(_text_summary(args.command, result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))

    if incomplete and args.strict_coverage:
        raise SystemExit(1)


def main():
    """Present actionable CLI errors; tracebacks require explicit --debug."""
    debug = "--debug" in sys.argv[1:]
    original = sys.argv[:]
    if debug:
        sys.argv[:] = [arg for arg in sys.argv if arg != "--debug"]
    try:
        from dfm_agent.net_identity import net_policy
        from dfm_agent.rules.castellated import castellated_policy

        with net_policy(), recommendation_policy(), castellated_policy():
            _main()
    except Exception as exc:
        if debug:
            import traceback

            traceback.print_exc()
        print(
            f"错误：{exc}。请检查路径、文件/目录权限或在编辑器中重新导出工程；使用 --debug 查看异常栈。",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
    finally:
        sys.argv[:] = original


if __name__ == "__main__":
    main()
