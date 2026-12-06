"""Offline, read-only manual repair guides based on the final fix audit."""

from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.planner import manual_reason, plan_actions
from dfm_agent.fix.suggestions import MIL_MM, manual_suggestions, suggestion_text
from dfm_agent.models import Board
from dfm_agent.rules.engine import load_rules, resolve_profile

# Relative effort is an editorial ordering, never a time or manufacturing estimate.
_EFFORT = {
    "min_track_width": (1, "属性调整"),
    "min_via_hole": (2, "规格调整并复核"),
    "min_via_annular_ring": (2, "规格调整并复核"),
    "min_silk_width": (1, "属性调整"),
    "min_silk_height": (1, "属性调整"),
    "silk_pad_overlap": (2, "标识移动并复核"),
    "silk_on_board_edge": (2, "标识移动并复核"),
    "silk_outside_board": (2, "标识移动并复核"),
    "min_pth_annular_ring": (4, "封装或布局调整"),
    "pth_hole_spacing": (4, "封装或布局调整"),
    "solder_mask_bridge": (4, "封装或开窗调整"),
    "keepout_violation": (4, "布局及用途复核"),
}
_TYPES = {"track": "走线", "via": "过孔", "pad": "焊盘", "text": "丝印文字",
          "fill": "填充铜", "teardrop": "泪滴", "region": "禁止区域", "component": "元件", "copper": "覆铜"}


def _number(value):
    if value is None:
        return "未提供"
    return f"{value:.6f}".rstrip("0").rstrip(".") if value else "0"


def _distance(value):
    return "未提供（需人工测量）" if value is None else f"{_number(value)} mm（{_number(value / MIL_MM)} mil）"


def _points(points):
    return [{"mm": list(p), "mil": [x / MIL_MM for x in p]} for p in points]


def _objects(board, violation):
    """Resolve model indices separately from native IDs (not interchangeable)."""
    refs = violation["object"].split("/")
    if violation.get("region_id") is not None:
        refs = [f"{violation['object_type'].lower()}:{violation['object_id']}",
                f"region:{violation['region_id']}"]
    result = []
    info = getattr(board, "parser_info", {}) or {}
    for ref in refs:
        kind, _, ident = ref.partition(":")
        obj = None
        if kind in {"track", "via", "pad", "text"}:
            items = getattr(board, {"track": "tracks", "via": "vias", "pad": "pads", "text": "texts"}[kind])
            if violation.get("region_id") is not None:
                obj = next((x for i, x in enumerate(items)
                            if getattr(x, "source_id", f"{kind}:{i}") == ident), None)
            elif ident.isdigit() and int(ident) < len(items):
                obj = items[int(ident)]
        elif kind in {"fill", "teardrop"}:
            obj = next((p for i, p in enumerate(board.copper_polygons)
                        if p.kind == kind and str(p.source_id if p.source_id is not None else i) == ident), None)
        native = next((x for x in info.get("keepout_objects", [])
                       if str(x.get("id")) == ident and x.get("kind", "").lower() == kind), {}) if obj is None else {}
        if obj is None and kind in {"copper", "region"}:
            records = board.pours if kind == "copper" else info.get("regions", [])
            native = next((x for x in records if str(x.get("id")) == ident), native)
        points = getattr(obj, "points", None) or ([obj.xy] if hasattr(obj, "xy") else [])
        if not points and getattr(obj, "rings", None):
            points = obj.rings[0]
        # REGION rings describe its boundary; POUR points describe the boundary,
        # not necessarily actual fill, so leave its exact hit in violation.location.
        points = points or (native.get("rings", [[]])[0] if kind == "region" else [])
        if not points and kind not in {"copper", "region"}:
            points = native.get("points", [])
        result.append({"reference": ref, "type": _TYPES.get(kind, kind), "id": ident,
                       "source_id": getattr(obj, "source_id", None) or native.get("id"),
                       "net": getattr(obj, "net", None) if obj is not None else native.get("net"),
                       "layer": getattr(obj, "layer", None) if obj is not None else native.get("layer"),
                       "positions": _points(points), "component": getattr(obj, "component", None)})
    return result


def _steps(violation, objects, suggestion):
    rule = violation["rule_id"]
    threshold = violation.get("threshold_mm")
    target = _distance(threshold)
    select = "在嘉立创EDA中按下列对象 ID、网络、层和坐标定位并选中对象。"
    if rule == "min_track_width":
        steps = [f"选中该走线→属性面板把线宽改为≥{target}；若邻近铜不允许加宽，先移动相邻走线或局部重布线。"]
    elif rule in {"min_silk_width", "min_silk_height"}:
        field = "笔画宽度" if rule == "min_silk_width" else "字高"
        steps = [f"选中该丝印文字/线条→属性面板把{field}改为≥{target}→检查文字可读性和焊盘避让。"]
    elif rule in {"min_via_hole", "min_via_annular_ring", "min_pth_annular_ring"}:
        field = "孔径" if rule == "min_via_hole" else "焊环（外径减孔径后除以二）"
        steps = [f"选中过孔或有孔焊盘→属性面板调整{field}至≥{target}；复核孔径、外径、邻近铜及钻孔间距。"]
        if rule == "min_pth_annular_ring":
            steps.append("若焊盘受封装约束，进入封装编辑器调整焊盘尺寸并更新到 PCB；核对引脚和装配要求。")
    elif rule in {"min_clearance", "pad_track_clearance", "via_track_clearance"}:
        refs = "、".join(o["reference"] for o in objects if o["reference"].startswith(("pad:", "via:")))
        reference = refs or "、".join(o["reference"] for o in objects) or "相邻铜对象"
        if not objects or any(o["reference"].startswith("track:") for o in objects):
            operation = f"选中冲突走线→拖动局部线段或增加折点，向远离 {reference} 的方向避让"
        else:
            operation = "选中冲突的焊盘/过孔/填充铜→移动器件或过孔，或编辑铜区域边界及间距设置并重新填充"
        steps = [f"{operation}，测量铜边到铜边间距至≥{target}。",
                 "保持端点与原网络连接；若端点焊盘/过孔本身间距不足，需调整封装/焊盘尺寸或器件位置，单移中间线段无效。"]
    elif rule in {"via_hole_spacing", "pth_hole_spacing"}:
        steps = [f"选中对应过孔或插件器件→移动对象并重布相连走线，使孔壁到孔壁间距≥{target}。",
                 "插件孔涉及引脚间距时，在封装编辑器核对器件规格后调整孔位；不能只缩孔来满足间距。"]
    elif rule == "solder_mask_bridge":
        steps = [f"选中相邻焊盘→检查阻焊开窗扩展、焊盘尺寸和封装间距；按规则说明核对实际阻焊桥，目标≥{target}。",
                 "铜边间距不等于实际阻焊桥宽；先核对开窗与油墨条件，再决定调整封装/焊盘或向板厂确认开窗方案。"]
    elif rule in {"silk_pad_overlap", "silk_outside_board", "silk_on_board_edge"}:
        steps = [f"选中丝印→拖动文字/线条，避开焊盘并移入板框；以本规则的边界对象测量间距，目标≥{target}。",
                 "检查实际字形边界及可读性；本条如为包围盒近似，应在编辑器中核对真实轮廓。"]
    elif rule == "keepout_violation":
        steps = ["选中列出的禁止区域→核对禁止类型及层→将侵入对象移出区域，或局部重新布线/调整实际填充铜。",
                 "元件需按封装外形复核；确认禁布用途之前不要删除禁止区域。"]
    elif rule in {"copper_to_board_edge", "via_board_edge", "drill_to_board_edge", "outside_board"}:
        boundary = "孔壁" if rule == "drill_to_board_edge" else "铜边"
        steps = [f"选中对象→向板内移动并重连走线；用测量工具核对{boundary}到板框的距离，目标≥{target}。",
                 "若存在越界，先将整个对象移入板框；改板框之前先确认机械外形要求。"]
    elif rule == "acute_trace_angle":
        steps = ["选中拐角附近走线→重新布线或调整折点，使转角达到规则阈值；完成后核对端点网络。"]
    elif rule == "isolated_short_trace":
        steps = ["选中短线→核对网络和实际连接；确认是残留线后删除，若为设计所需则按设计意图接回网络并复检。"]
    else:
        steps = ["选中对象→查看本条规则来源与说明→用编辑器测量工具核对实测值，再调整对应几何并复检。"]
    if suggestion.get("status") == "computed":
        if suggestion["move"].get("mode") == "clearance_jog":
            steps.append("按以下已有建议逐点重布折线，保持两端固定；涉及链路时同步调整列出的各段：")
            for name, points in suggestion["move"].get("chain_target_mm", {}).items():
                steps.append(f"{name} 折点：" + " → ".join(f"({_distance(p[0])}, {_distance(p[1])})" for p in points))
        else:
            steps.append("可采用以下已有几何建议中的位移或目标坐标（两者择一）；该建议仍需人工确认：")
        steps.append(suggestion_text(suggestion))
    return [select, *steps, "完成后重新运行 DFM 检查，确认本条消除且未新增违规，并检查网络连接。"]


def _reasons(*reasons):
    """Suggestions may repeat the action reason before adding their own evidence."""
    return list(dict.fromkeys(part.strip() for reason in reasons
                              for part in reason.split("；") if part.strip()))


def _coverage_notes(diagnostics):
    notes = [f"{count} 个 {kind} 图元未做几何检查"
             for kind, count in diagnostics.get("unknown_primitives", {}).items()]
    if diagnostics.get("missing_footprints"):
        notes.append(f"{len(diagnostics['missing_footprints'])} 个封装缺失，相关几何未完整检查")
    if diagnostics.get("silkscreen_images"):
        notes.append(f"{diagnostics['silkscreen_images']} 个丝印图像未做几何检查")
    return "；".join(notes) + "。"


def build_guide(board, *, rules_path=None, profile="auto", edge="cnc", process="standard", copper="1oz",
                accept_moves=None):
    """Simulate ordinary fix, then describe only authoritative remaining findings.

    No input board, project, tracking setting, or fix policy is changed. Advice is
    recomputed on the final geometry, avoiding stale pre-fix moves or zip order.
    """
    from dfm_agent.cli import _RULE_NAMES

    profile, profile_source, count = resolve_profile(board, profile, 2)
    options = dict(profile=profile, edge=edge, process=process)
    # Pre-fix suggestions are consumed only by explicitly accepted moves.
    # Always compute the displayed advice below on the authoritative final board.
    make_plan = plan_actions if accept_moves is None or accept_moves is False else plan
    fix_plan = make_plan(board, rules_path, 2, copper, **options)
    fixed, verification = apply_plan(board, fix_plan, rules_path, 2, copper, accept_moves=accept_moves, **options)
    _, selected = load_rules(rules_path, 2, copper, **options)
    definitions = {r["id"]: r for r in selected}
    remaining = verification["remaining_violations"]
    actions = {}
    for action in verification["actions"]:
        key = (action.get("rule_id"), action.get("source_object", action["target"]))
        if action["status"] != "applied":
            actions[key] = action
    aligned = [dict(action="manual_review", reason=actions.get((v["rule_id"], v["object"]), {}).get(
        "reason") or manual_reason(v["rule_id"])) for v in remaining]
    suggestions = manual_suggestions(fixed, remaining, aligned, selected)
    items = []
    for violation, action, suggestion in zip(remaining, aligned, suggestions, strict=True):
        rule = violation["rule_id"]
        definition = definitions.get(rule, {})
        objects = _objects(fixed, violation)
        items.append({**violation, "rule_name": _RULE_NAMES.get(rule, {
            "outside_board": "铜图元超出板框", "via_track_clearance": "过孔到走线间距"}.get(rule, rule)),
            "objects": objects, "position": _points([violation["location"]])[0] if violation.get("location") else None,
            "cannot_auto_fix": _reasons(action["reason"], suggestion["reason"]),
            "suggestion": suggestion, "manual_steps": _steps(violation, objects, suggestion),
            "rule_note": definition.get("note", ""), "effort": _EFFORT.get(rule, (3, "局部重布线并复核"))[1]})
    items.sort(key=lambda x: (0 if x.get("tier") == "below_limit" else 1,
                              0 if x.get("severity") == "error" else 1, x["rule_id"], x["object"]))
    categories = Counter(i["rule_id"] for i in items)
    names = {i["rule_id"]: i["rule_name"] for i in items}
    workload = sorted(categories, key=lambda r: (-_EFFORT.get(r, (3, ""))[0], -categories[r], r))
    info = getattr(board, "parser_info", {}) or {}
    diagnostics = {k: info[k] for k in ("unknown_primitives", "missing_footprints", "silkscreen_images") if info.get(k)}
    return {"diagnostics": diagnostics, "pcb": getattr(board, "pcb_name", "PCB"),
            "pcb_index": getattr(board, "pcb_index", 1),
            "profile": profile, "profile_source": profile_source, "copper_layer_count": count,
            "accept_moves": accept_moves,
            "edge": edge, "process": process, "copper": copper,
            "violations_before": verification["violations_before"], "total": len(items), "items": items,
            "summary": {"categories": dict(categories), "tiers": dict(Counter(i.get("tier") for i in items)),
                        "workload_order": [{"rule_id": r, "rule_name": names[r], "count": categories[r],
                                            "effort": _EFFORT.get(r, (3, "局部重布线并复核"))[1],
                                            "severity": list(dict.fromkeys(i.get("severity", "未提供")
                                                                          for i in items if i["rule_id"] == r)),
                                            "operation": next(_steps(i, [], {})[1].split("。")[0] + "。"
                                                              for i in items if i["rule_id"] == r)} for r in workload]}}


def render_markdown(guide):
    """Render readable Markdown; HTML escaping belongs to the HTML renderer."""
    def safe(value):
        return str(value).replace("\n", " ").replace("\r", " ").replace("|", r"\|")

    def pos(value):
        if not value:
            return "未提供（请按对象定位）"
        return f"({', '.join(_number(x) for x in value['mm'])}) mm / " + (
            f"({', '.join(_number(x) for x in value['mil'])}) mil")

    lines = [f"# 人工修复清单：{safe(guide['pcb'])}", "",
             f"修复试算前 {guide['violations_before']} 条，试算后剩余 {guide['total']} 条。",
             f"配置：{guide['profile']} / {guide['copper']} / {guide['edge']} / {guide['process']}。",
             "仅试算，不写回工程。坐标沿用解析器原始轴向；对象索引从 0 开始，不等于编辑器原生 ID。",
             "请打开与输入一致的 PCB；坐标指违规定位点，对象另列坐标/折点"
             "（超过 6 个时仅列前 3 个及总数），不声称是最小间距点。",
             "先在工程副本中落实已通过的自动修复，再执行此清单；修改后重新检查。",
             "以下后果原样引用剩余违规的 consequence 字段；缺失值不推断。", ""]
    if guide.get("diagnostics"):
        lines.extend(["覆盖范围提示（沿用解析数据，请在编辑器 DRC 中复核）：" +
                      safe(_coverage_notes(guide["diagnostics"])), ""])
    if guide.get("accept_moves") is not None:
        selection = guide["accept_moves"] or "全部可接受建议"
        lines.extend([f"位移试算：已人工确认 {safe(selection)}，下列仅列确认位移后的剩余违规。", ""])
    lines.extend(["## 按类别汇总", "", "| 类别 | 条数 | 严重度 | 人工操作要点 |",
                  "| --- | ---: | --- | --- |"])
    for row in guide["summary"]["workload_order"]:
        lines.append(f"| {safe(row['rule_name'])} | {row['count']} | "
                     f"{safe('、'.join(row['severity']))} | {safe(row['operation'])} |")
    lines.append("")
    group = None
    for number, item in enumerate(guide["items"], 1):
        tier = "低于加工极限（优先）" if item.get("tier") == "below_limit" else "推荐值/人工复核"
        severity = item.get("severity", "未提供")
        key = (tier, severity, item["rule_id"])
        if key != group:
            lines.extend([f"## {tier} / {severity} / {safe(item['rule_name'])}", ""])
            group = key
        lines.extend([f"### {number}. {safe(item['rule_name'])} — {safe(item['object'])}", ""])
        for obj in item["objects"]:
            lines.append(f"- 对象：{safe(obj['type'])}；ID/索引 {safe(obj['reference'])}；"
                         f"原生 ID {safe(obj['source_id'] or '未提供')}；网络 {safe(obj['net'] or '未提供')}；"
                         f"层 {safe(obj['layer'] if obj['layer'] is not None else '未提供')}；"
                         f"元件 {safe(obj['component'] or '未提供')}。")
            if obj["positions"]:
                points = obj["positions"]
                shown = points[:3] if len(points) > 6 else points
                suffix = f"；共 {len(points)} 个折点（仅列前 3 个）" if len(points) > 6 else ""
                lines.append("- 对象坐标/折点：" + safe(" → ".join(pos(p) for p in shown) + suffix))
        unit_angle = item["rule_id"] == "acute_trace_angle"
        measure = (lambda x: _number(x) + " °") if unit_angle else _distance
        limit_text = measure(item["limit_mm"]) if item.get("limit_mm") is not None else "无独立加工极限依据"
        lines.extend([f"- 违规定位：{safe(pos(item['position']))}",
                      f"- 实测值：{safe(measure(item.get('measured_mm')))}；"
                      f"推荐阈值：{safe(measure(item.get('threshold_mm')))}；"
                      f"加工极限：{safe(limit_text)}。",
                      "- 不能自动修复的原因：" + safe("；".join(_reasons(*item["cannot_auto_fix"]))),
                      "- 人工操作：", *[f"  {n}) {safe(s)}" for n, s in enumerate(item["manual_steps"], 1)],
                      "- 加工后果：" + safe(item.get("consequence") or "未提供；请核对规则来源"),
                      "- 规则来源：" + safe(item.get("source", "未提供")),
                      "- 加工极限来源：" + safe(item.get("limit_source_url") or "无独立依据"),
                      "- 规则说明：" + safe(item["rule_note"] or "未提供"),
                      "- 近似/证据限制：" + safe(item.get("approximation") or "无额外说明"), ""])
    lines.extend(["## 汇总与预计人工工作量排序", "",
                  "工作量按操作类型由高到低、同档按条数排序，仅为相对优先排期；不估算工时。严重度优先级见正文。",
                  "多条违规可能来自同一对象或一次修改，条数不是独立编辑次数。", ""])
    for rank, row in enumerate(guide["summary"]["workload_order"], 1):
        lines.append(f"{rank}. {safe(row['rule_name'])}（{row['rule_id']}）：{row['count']} 条；{row['effort']}。")
    if not guide["items"]:
        lines.append("无剩余违规。")
    categories = "、".join(f"{safe(row['rule_name'])} {row['count']} 条"
                           for row in guide["summary"]["workload_order"]) or "无"
    lines.append(f"\n合计：{guide['total']} 条；分类：{categories}")
    return "\n".join(lines) + "\n"


def register_command(subparsers):
    """Keep command implementation and options out of the shared CLI."""
    parser = subparsers.add_parser("guide", help="对修复试算后的剩余违规生成人工修复清单（不改工程）")
    parser.add_argument("project", help="工程路径或 Board JSON")
    parser.add_argument("--pcb", help="PCB 名称或从 1 开始的序号；默认各板独立生成")
    parser.add_argument("-o", "--output", help="输出 .md/.html；--format json 可写 .json；默认输出到标准输出")
    parser.add_argument("--format", choices=["md", "json"], default=None)
    parser.add_argument("--accept-moves", nargs="?", const="", default=None, metavar="TARGETS",
                        help="人工确认建议位移；无值接受全部，或指定 track:1,via:1（从 0 开始）")
    parser.set_defaults(guide_handler=run_cli)


def run_cli(args):
    from dfm_agent.parser import parse_all
    from dfm_agent.parser.common import select_boards

    source = Path(args.project).expanduser()
    output = Path(args.output).expanduser() if args.output else None
    if output and (output.resolve() == source.resolve()
                   or source.is_dir() and source.resolve() in output.resolve().parents):
        raise ValueError("清单不能覆盖输入工程或写入输入工程目录")
    if source.suffix.lower() == ".json":
        board = Board.from_json(source)
        board.pcb_name, board.pcb_index = source.stem, 1
        boards = select_boards([board], args.pcb)
    else:
        boards = parse_all(source, args.pcb)
    guides = [build_guide(b, accept_moves=args.accept_moves) for b in boards]
    fmt = args.format or ("json" if output and output.suffix.lower() == ".json" else "md")
    if fmt == "json":
        content = json.dumps({"source": str(source), "pcbs": guides,
                              "total": sum(g["total"] for g in guides)}, ensure_ascii=False, indent=2) + "\n"
    else:
        content = "\n".join(render_markdown(g) for g in guides)
        if output and output.suffix.lower() in {".html", ".htm"}:
            blocks = []
            in_table = False
            for line in content.splitlines():
                if line.startswith("| ---"):
                    continue
                if line.startswith("| "):
                    tag = "td" if in_table else "th"
                    if not in_table:
                        blocks.append("<table>")
                        in_table = True
                    cells = line[2:-2].split(" | ")
                    blocks.append("<tr>" + "".join(
                        f"<{tag}>" + html.escape(cell.replace(r"\|", "|")) + f"</{tag}>"
                        for cell in cells) + "</tr>")
                    continue
                if in_table:
                    blocks.append("</table>")
                    in_table = False
                if not line:
                    continue
                if line.startswith("#"):
                    level = len(line) - len(line.lstrip("#"))
                    tag = f"h{min(level, 6)}"
                    line = line[level:].strip()
                else:
                    tag = "p"
                blocks.append(f"<{tag}>" + html.escape(line) + f"</{tag}>")
            content = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                       '<title>人工修复清单</title><style>body{max-width:72em;margin:2em auto;padding:1em;'
                       'font:16px/1.7 sans-serif;overflow-wrap:anywhere}h2{border-bottom:2px solid #ccc}'
                       'h3{margin-top:2em}p{white-space:pre-wrap}table{border-collapse:collapse}'
                       'th,td{border:1px solid #ccc;padding:.4em;text-align:left}</style><body>'
                       + "\n".join(blocks) + '</body></html>\n')
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
        print(f"人工修复清单已写入 {output}；共 {sum(g['total'] for g in guides)} 条")
    else:
        print(content, end="")
