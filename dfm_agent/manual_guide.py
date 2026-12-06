"""Offline, read-only manual repair guides based on the final fix audit."""

from __future__ import annotations

import hashlib
import html
import json
import math
from collections import Counter
from pathlib import Path

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.planner import manual_reason, plan_actions
from dfm_agent.fix.suggestions import MIL_MM, manual_suggestions, suggestion_text
from dfm_agent.models import Board
from dfm_agent.rules.castellated import candidates
from dfm_agent.rules.engine import check, load_rules, resolve_profile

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
    "drill_to_board_edge": (4, "孔位与机械约束复核"),
    "pth_hole_spacing": (4, "封装或布局调整"),
    "solder_mask_bridge": (4, "封装或开窗调整"),
    "keepout_violation": (4, "布局及用途复核"),
}
_TYPES = {"track": "走线", "via": "过孔", "pad": "焊盘", "text": "丝印文字",
          "fill": "填充铜", "teardrop": "泪滴", "region": "禁止区域", "component": "元件", "copper": "覆铜",
          "board_outline": "板框"}
_OUTLINE_WARNING = "板框未闭合：请优先修复板框；闭合前板内外判断与部分规则结果不可靠。"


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
                       "layer": ("Board Outline" if kind == "board_outline" else
                                 getattr(obj, "layer", None) if obj is not None else native.get("layer")),
                       "positions": _points(points), "component": getattr(obj, "component", None)})
    return result


def _steps(violation, objects, suggestion):
    rule = violation["rule_id"]
    threshold = violation.get("threshold_mm")
    target = _distance(threshold)
    select = "在嘉立创EDA中按下列对象 ID、网络、层和坐标定位并选中对象。"
    if rule == "unclosed_board_outline":
        steps = ["在嘉立创EDA板框层（Board Outline）选中相邻板框线段→补画/延长线段连接两端点→"
                 "确认板框闭合后重新运行 DFM 检查；闭合前板内外判断与部分规则结果不可靠。"]
        for index, gap in enumerate(violation.get("outline_gaps", []), 1):
            endpoints = []
            for point in gap["endpoints"]:
                endpoints.append(f"({', '.join(_number(x) for x in point['mm'])}) mm / "
                                 f"({', '.join(_number(x) for x in point['mil'])}) mil")
            steps.append(f"缺口 {index}：自由端点 A {endpoints[0]}；自由端点 B {endpoints[1]}；"
                         f"缺口长度（两端点直线距离）：{_distance(gap['length_mm'])}。")
    elif rule in {"castellated_hole_review", "castellated_requires_cnc"}:
        steps = ["在嘉立创EDA中选中有孔焊盘→属性面板核对孔形、孔径、金属化状态及铜盘尺寸；"
                 "切换板框层（Board Outline），用测量工具确认孔中心/槽中脊与目标半孔边的位置。",
                 "用测量工具逐项复核本条 checks 中的孔径、候选孔壁间距与保留侧焊环；"
                 "槽孔、偏孔及方盘须人工测量保留侧铜，不能把半孔直接当普通插件孔放大或移入板内。",
                 *violation.get("manual_review", []),
                 "核对拼板图和成形说明，半孔边必须锣空（CNC）成形；非半孔边才可V割。"
                 "若命令使用 --edge vcut，请先确认实际加工方案，再以 --edge cnc 重新检查。",
                 "嘉立创下单时选择半孔工艺，并向厂家确认板厚、单板尺寸、表面处理及拼板方案；"
                 "仅在EDA中画出半孔不等于已选择下单工艺。"]
        if violation.get("source_quote"):
            steps.append("官方原文：" + violation["source_quote"] + " 依据：" + violation["source"])
        for check in violation.get("checks", []):
            steps.append(f"专用子检查 {check['parameter']}：{check['status']}；"
                         f"实测 {_distance(check.get('measured_mm'))}；"
                         f"阈值 {_distance(check.get('threshold_mm'))}。")
    elif rule == "min_track_width":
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
    elif rule == "silk_on_board_edge":
        steps = [f"在嘉立创EDA丝印层选中该文字/线条→向板内移动或缩短线条，"
                 f"使实际字形/线条边界到板框层（Board Outline）的间距≥{target}→重新运行 DFM 检查。",
                 "检查实际字形边界及可读性；本条如为包围盒近似，应在编辑器中核对真实轮廓。"]
    elif rule in {"silk_pad_overlap", "silk_outside_board"}:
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


_HOLE_RULES = {"min_pth_annular_ring", "drill_to_board_edge", "pth_hole_spacing"}


def _hole_evidence(board, ref, found):
    kind, ident = ref.split(":")
    pad = (board.pads if kind == "pad" else board.vias)[int(ident)]
    via = kind == "via"
    row = {"reference": ref, "component": getattr(pad, "component", None), "source_id": getattr(pad, "source_id", None),
           "pad_xy_mm": pad.xy, "hole_xy_mm": getattr(pad, "hole_xy", pad.xy),
           "hole_shape": getattr(pad, "hole_shape", "ROUND" if via else None), "hole_mm": pad.hole,
           "hole_width_mm": getattr(pad, "hole_width_mm", pad.hole),
           "hole_height_mm": getattr(pad, "hole_height_mm", pad.hole),
           "hole_rotation_degrees": getattr(pad, "hole_rotation_degrees", None),
           "plated": getattr(pad, "plated", True if via else None),
           "copper_shape": getattr(pad, "shape", "ROUND" if via else None),
           "copper_width_mm": getattr(pad, "width", getattr(pad, "diameter", None)),
           "copper_height_mm": getattr(pad, "height", getattr(pad, "diameter", None))}
    if ref in found:
        row.update(hole_spine_mm=found[ref]["spine"], edge_segment_mm=found[ref]["edge"])
    return row


def _round_hole(row):
    return (row["hole_shape"] in {"ROUND", "CIRCLE", "ELLIPSE"}
            and row["hole_mm"] is not None and row["hole_mm"] > 0
            and row["hole_width_mm"] == row["hole_height_mm"])


def _hole_steps(rows, findings, half):
    steps = ["在嘉立创EDA按元件、引脚/原生 ID、网络和坐标选中卡内有孔焊盘；打开属性面板，"
             "核对金属化、孔形、孔径/槽长短轴、角度、孔中心偏移与铜盘外径。"]
    for row in rows:
        steps.append(f"{row['reference']}：孔中心 {row['hole_xy_mm']} mm；孔形 {row['hole_shape'] or '未提供'}；"
                     f"孔长短轴 {_distance(row['hole_width_mm'])} × {_distance(row['hole_height_mm'])}；"
                     f"铜盘 {_distance(row['copper_width_mm'])} × {_distance(row['copper_height_mm'])}；"
                     f"金属化 {row['plated']}（None 表示未知）。")
    if half:
        steps += ["半孔候选：先显示板框层（Board Outline），测量孔中心/槽中脊与切边位置，核对模块接口和机械图。"
                  "候选识别不等于已确认半孔意图或制造通过。",
                  "嘉立创下单选择半孔工艺，确认 CNC 成形、板厚、槽形可加工性和拼板；"
                  "对同一工程执行 check <工程> --process-option castellated --edge cnc 复核专用检查。",
                  "槽孔、偏孔及方盘在EDA测量保留侧铜与孔壁间距；工艺未确认前保持孔位，先完成半孔用途复核。"]
    else:
        by_ref = {r["reference"]: r for r in rows}
        for item in findings:
            rule, target = item["rule_id"], item.get("threshold_mm")
            if rule == "min_pth_annular_ring":
                row = by_ref[item["object"]]
                if (_round_hole(row) and row["copper_shape"] in {"ROUND", "CIRCLE", "ELLIPSE"}
                        and row["copper_width_mm"] == row["copper_height_mm"]
                        and row["pad_xy_mm"] == row["hole_xy_mm"] and target is not None):
                    steps.append(f"{item['object']} 同心圆孔：焊盘属性修改外径 D≥d+2r="
                                 f"{_distance(row['hole_mm'] + 2 * target)}（推荐焊环 r={_distance(target)}）；"
                                 f"独立极限焊环 {_distance(item.get('limit_mm'))}，不得当作推荐目标。"
                                 "若考虑修改孔径，先按器件引脚公差核对装配余量，不能为消警随意缩孔。")
                else:
                    steps.append("槽孔/偏孔/非圆盘或形状证据不足：在焊盘属性分别核对铜盘外形、孔长短轴及偏移；"
                                 "测量各侧最小焊环，再调整外径/孔径，不能套同心圆孔公式保证完整焊环。")
            elif rule == "drill_to_board_edge":
                steps.append(f"孔壁到板边实测 {_distance(item.get('measured_mm'))}，筛查阈值 {_distance(target)}；"
                             "该孔边阈值是经验筛查，不能称为厂家钻孔极限。先核对外伸连接器、安装孔与机壳尺寸；"
                             "确认安装孔可移动后，在EDA选中安装孔修改位置/坐标，向板内移动并复核孔壁到板框距离。"
                             "受固定接口约束时先复核机械方案，不直接移动孔或改板框。")
            elif rule == "pth_hole_spacing":
                a, b = [by_ref[ref] for ref in item["object"].split("/")]
                if _round_hole(a) and _round_hole(b) and target is not None:
                    goal = (a["hole_mm"] + b["hole_mm"]) / 2 + target
                    actual = math.dist(a["hole_xy_mm"], b["hole_xy_mm"])
                    steps.append(f"两圆孔中心距现为 {_distance(actual)}，目标≥{_distance(goal)}；"
                                 f"几何缺口 {_distance(max(0, goal - actual))}，不是已验证的可执行位移。")
                steps.append(f"孔壁间距实测 {_distance(item.get('measured_mm'))}，目标≥{_distance(target)}。"
                             "在EDA同时选中两孔，核对器件安装图及封装孔阵列；同组件内部孔距不能靠整组件平移修复。"
                             "确认机械约束后调整孔阵列或换器件，跨组件时才考虑调整组件/安装孔位置并重布连接。")
        steps.append("焊盘受封装约束时先核对封装定义及全部受影响实例；共享封装多实例不支持单实例改库捷径。"
                     "增大铜盘后同步测量邻铜、孔壁间距及板边，机械/装配约束确认后才更新到PCB。")
    return [*steps, "在工程副本落实后重新铺铜，运行嘉立创EDA DRC、DFM 与机械约束复核，确认网络连接且未新增违规。"]


def _hole_cards(board, items):
    found = candidates(board)  # The checker owns recognition; never infer intent from names/hints.
    groups = []
    for item in items:
        if item["rule_id"] not in _HOLE_RULES:
            continue
        refs = set(item["object"].split("/"))
        hits = [g for g in groups if g[0] & refs]
        merged = (set(refs), [item])
        for group in hits:
            merged[0].update(group[0])
            merged[1].extend(group[1])
            groups.remove(group)
        groups.append(merged)
    cards = []
    for refs, findings in groups:
        ident = "hole-card-" + str(len(cards) + 1)
        rows = [_hole_evidence(board, ref, found) for ref in sorted(refs)]
        half = any(ref in found for ref in refs)
        steps = _hole_steps(rows, findings, half)
        for item in findings:
            item.update(hole_card_id=ident, manual_steps=steps)
            if half:
                item["cannot_auto_fix"] = ["半孔候选：先确认下单半孔工艺、CNC 成形及保留侧铜"]
            # A generic computed suggestion must not reintroduce a move for a half-hole.
            if half:
                item["suggestion"] = {"status": "manual_review", "reason": "先确认半孔工艺与保留侧铜"}
        cards.append({"id": ident, "object": "/".join(sorted(refs)), "castellated_candidate": half,
                      "holes": rows, "coverage_count": len(findings), "items": findings, "manual_steps": steps})
    return cards


def _display_items(guide):
    """Render each connected hole task once; JSON items retain every finding."""
    cards = {c["id"]: c for c in guide.get("hole_cards", [])}
    shown = set()
    for item in guide["items"]:
        ident = item.get("hole_card_id")
        if not ident:
            yield item
        elif ident not in shown:
            shown.add(ident)
            card = cards[ident]
            objects = {o["reference"]: o for i in card["items"] for o in i["objects"]}
            yield {**item, "rule_name": "孔/焊环联合处置卡", "object": card["object"],
                   "objects": list(objects.values()), "hole_card": card,
                   "cannot_auto_fix": _reasons(*(r for i in card["items"] for r in i["cannot_auto_fix"]))}


def _card_detail(item):
    card = item.get("hole_card")
    if not card:
        return ""
    # Full original rule dictionaries preserve source, tier, approximation and unknown fields.
    return json.dumps({"coverage_count": card["coverage_count"],
                       "castellated_candidate": card["castellated_candidate"],
                       "findings": [{"violation": i["original_violation"],
                                     "cannot_auto_fix": i["cannot_auto_fix"],
                                     "repair_status": i.get("repair_status", "待人工复核"),
                                     "writeback_rejections": i.get("writeback_rejections", [])}
                                    for i in card["items"]]}, ensure_ascii=False, indent=2)


_COPPER_RULES = {"min_clearance", "pad_track_clearance", "min_track_width"}


def _copper_steps(findings, identities):
    steps = ["在嘉立创EDA打开对应PCB，显示板框和相关铜层；按卡内原生 ID、元件、网络和坐标高亮对象。"
             "索引不是编辑器 ID；修改后应重新解析建卡。"]
    if identities:
        steps.append("网络大小写候选（net identity 诊断）：先核对 PCB.NET 声明、原理图连接与EDA飞线/DRC；"
                     "无声明或声明歧义不能推断同网，不可随意改名合网消警；本卡保留所有原始告警。")
    steps.append("先处理极限级 below_limit，再评估推荐级 below_recommended；推荐级不是已证实的加工极限。"
                 "核对本卡每条实测、推荐阈值、独立极限及来源，未确认工艺前不放宽阈值。")
    widths = [i for i in findings if i["rule_id"] == "min_track_width"]
    if widths:
        steps.append("先确认走线通道允许加宽：在属性面板调整线宽到各条阈值，再测两侧铜间距与端点连接。"
                     "若加宽会碰邻铜，先绕线/调整扇出通道，再加宽，最后调整间距；不要反复收窄抵消线宽修复。")
    if any(i["rule_id"] != "min_track_width" for i in findings):
        steps.append("同时定位完整冲突链和固定焊盘/过孔；用测量工具测铜边间距，拖动线段、增加折点绕线并保持端点网络。"
                     "收窄后无正宽或低于最小线宽时，单段属性修改无法解决，应重新规划扇出/布局；"
                     "端点不落同网焊盘时先核对原生连接和飞线，不能随意移动固定端点。")
        steps.append("本层通道不足时，在EDA交互布线中换层并放置合适过孔，检查过孔孔径、焊环、板边及邻铜；"
                     "焊盘/过孔本身间距不足时先核对封装和机械约束，再调整位置或布局。")
    reasons = "；".join(r for i in findings for r in i["cannot_auto_fix"])
    if any(word in reasons for word in ("铺铜", "缓存", "ARC", "圆弧")):
        steps.append("铺铜缓存缺失或ARC/圆弧证据限制：在对应铜层重新填充原生铺铜，运行DRC并测真实铜边/开窗；"
                     "圆弧在编辑器人工调整路径并复核，验证缺口不等于原告警为假，不提供自动圆弧收窄。")
    steps += ["若涉及CSI/DSI/USB等网络，名称仅是线索；在EDA差分规则中确认配对，再复核等长、阻抗和回流路径。",
              "在工程副本落实后重新铺铜 → 运行嘉立创EDA DRC → 重新DFM检查，核对网络连通及新增违规。"
              "共享对象集合不是互不影响的施工区域，也不代表违规已修复。"]
    return steps


def _copper_cards(board, items):
    """Union by model reference within this PCB; never mutate the original items."""
    from dfm_agent.net_identity import NetIdentity

    identity = NetIdentity(board)
    parent = {}

    def root(ref):
        parent.setdefault(ref, ref)
        while parent[ref] != ref:
            parent[ref] = parent[parent[ref]]
            ref = parent[ref]
        return ref

    findings = sorted((i for i in items if i["rule_id"] in _COPPER_RULES),
                      key=lambda i: (0 if i.get("tier") == "below_limit" else 1,
                                     0 if i.get("severity") == "error" else 1, i["rule_id"], i["object"]))
    for item in findings:
        refs = item["object"].split("/")
        for ref in refs:
            parent[root(ref)] = root(refs[0])
    groups = {}
    for item in findings:
        groups.setdefault(root(item["object"].split("/")[0]), []).append(item)
    cards = []
    for rows in groups.values():
        objects = {o["reference"]: o for i in rows for o in i["objects"]}
        objects = [objects[r] for r in sorted(objects)]
        refs = sorted({r for i in rows for r in i["object"].split("/")})
        identities = []
        for item in rows:
            nets = [o["net"] for o in item["objects"]]
            if len(nets) == 2 and all(nets) and nets[0] != nets[1] and nets[0].casefold() == nets[1].casefold():
                evidence = dict(item.get("original_violation", item))
                identity.annotate(evidence)
                identities.append({"object": item["object"], "original_names": nets,
                                   "status": evidence.get("net_identity", "unknown_or_ambiguous"),
                                   "evidence": evidence.get("net_identity_evidence"),
                                   "net_table_status": identity.status,
                                   "declared_names": sorted(identity.declared.get(nets[0].casefold(), ()))})
        key = [getattr(board, "pcb_id", None), getattr(board, "pcb_index", 1), refs,
               [(o["source_id"], o["positions"]) for o in objects]]
        ident = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]
        cards.append({"id": "copper-card-" + ident, "object": "/".join(refs), "objects": objects,
                      "coverage_count": len(rows), "items": rows,
                      "tiers": dict(Counter(i.get("tier") for i in rows)),
                      "net_identity_candidates": identities, "manual_steps": _copper_steps(rows, identities)})
    return cards


def _copper_detail(card):
    return json.dumps({"objects": card["objects"], "tiers": card["tiers"],
                       "net_identity_candidates": card["net_identity_candidates"],
                       "findings": [{"violation": i.get("original_violation", {}),
                                     "cannot_auto_fix": i["cannot_auto_fix"],
                                     "suggestion": i.get("suggestion", {})} for i in card["items"]]},
                      ensure_ascii=False, indent=2)


def _copper_finding_text(item):
    tier = {"below_limit": "极限级", "below_recommended": "推荐级"}.get(item.get("tier"), "人工复核")
    return (f"{item['rule_id']} {item['object']}：{tier} / {item.get('severity', '未提供')}；"
            f"实测 {_distance(item.get('measured_mm'))}；推荐阈值 {_distance(item.get('threshold_mm'))}；"
            f"独立极限 {_distance(item.get('limit_mm'))}；"
            f"原因 {'；'.join(item['cannot_auto_fix'])}；来源 {item.get('source', '未提供')}。")


def _copper_cards_html(cards):
    """Shared display for guide and report; original per-finding sections follow."""
    if not cards:
        return ""
    def e(value):
        return html.escape(str(value), quote=True)

    blocks = [f'<h2>铜冲突处置任务卡：{len(cards)} 张，覆盖 '
              f'{sum(c["coverage_count"] for c in cards)} 条原始告警</h2>',
              '<p>按同一PCB共享对象关联；保留极限级/推荐级与全部原始明细。下方逐条清单保持原计数。</p>']
    for card in cards:
        blocks.append('<div class="copper-card" style="overflow-wrap:anywhere;border:1px solid var(--line);'
                      'border-radius:8px;padding:16px;margin:16px 0"><h3>' + e(card["id"]) + ' — ' +
                      e(card["object"]) + f'（{card["coverage_count"]} 条）</h3><ol>' +
                      ''.join('<li>' + e(step) + '</li>' for step in card["manual_steps"]) +
                      '</ol><ul>' + ''.join('<li>' + e(_copper_finding_text(i)) + '</li>'
                                            for i in card["items"]) +
                      '</ul><p>涉及对象、网络身份诊断及所有原始告警明细：</p>'
                      '<pre style="white-space:pre-wrap;overflow-wrap:anywhere">' +
                      e(_copper_detail(card)) + '</pre></div>')
    return ''.join(blocks)


def build_guide(board, *, rules_path=None, profile="auto", edge="cnc", process="standard", copper="1oz",
                accept_moves=None, as_is=False, writer_audit=None):
    """Describe fix-simulation findings, or directly check the input with as_is.

    No input board, project, tracking setting, or fix policy is changed. Advice is
    recomputed on the final geometry, avoiding stale pre-fix moves or zip order.
    writer_audit supplies refusal reasons only; as_is always checks current geometry.
    """
    from dfm_agent.cli import _RULE_NAMES

    profile, profile_source, count = resolve_profile(board, profile, 2)
    options = dict(profile=profile, edge=edge, process=process)
    # Pre-fix suggestions are consumed only by explicitly accepted moves.
    # Always compute the displayed advice below on the authoritative final board.
    if writer_audit is not None and not as_is:
        raise ValueError("writer_audit 必须配合 as_is=True，避免用内存试算覆盖真实落盘状态")
    if as_is:
        if accept_moves is not None:
            raise ValueError("落盘检查不能同时试算 accept_moves")
        fixed = board
        report = check(board, rules_path, 2, copper, **options)
        verification = {"remaining_violations": report["violations"],
                        "violations_before": len(report["violations"]), "actions": []}
    else:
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
    rejected = (writer_audit or {}).get("writeback", {}).get("manual_actions", [])
    for action in rejected:
        rule = action.get("rule_id") or {"increase_pad_size": "min_pth_annular_ring"}.get(action.get("action"))
        if rule:
            actions[(rule, action["target"])] = action
    aligned = [dict(action="manual_review", reason=actions.get((v["rule_id"], v["object"]), {}).get(
        "reason") or manual_reason(v["rule_id"])) for v in remaining]
    suggestions = manual_suggestions(fixed, remaining, aligned, selected)
    items = []
    for violation, action, suggestion in zip(remaining, aligned, suggestions, strict=True):
        rule = violation["rule_id"]
        if rule == "unclosed_board_outline":
            # Preserve rule evidence; derive only display units and straight-line distances.
            violation = {**violation, "outline_gaps": [
                {"endpoints": _points(pair), "length_mm": math.dist(*pair),
                 "length_mil": math.dist(*pair) / MIL_MM}
                for pair in violation.get("open_chain_endpoints_mm", [])]}
        definition = definitions.get(rule, {})
        objects = _objects(fixed, violation)
        items.append({**violation, "original_violation": dict(violation), "rule_name": _RULE_NAMES.get(rule, {
            "outside_board": "铜图元超出板框", "via_track_clearance": "过孔到走线间距",
            "unclosed_board_outline": "板框未闭合", "castellated_hole_review": "半孔专用工艺复核",
            "castellated_requires_cnc": "半孔边需CNC成形"}.get(rule, rule)),
            "objects": objects, "position": _points([violation["location"]])[0] if violation.get("location") else None,
            "cannot_auto_fix": _reasons(action["reason"], suggestion["reason"]),
            "suggestion": suggestion, "manual_steps": _steps(violation, objects, suggestion),
            "rule_note": definition.get("note", ""), "effort": _EFFORT.get(rule, (3, "局部重布线并复核"))[1]})
    items.sort(key=lambda x: (0 if x.get("tier") == "below_limit" else 1,
                              0 if x.get("severity") == "error" else 1, x["rule_id"], x["object"]))
    hole_cards = _hole_cards(fixed, items)
    copper_cards = _copper_cards(fixed, items)
    for item in items:
        failures = [a for a in rejected if a.get("target") in item["object"].split("/")
                    and (a.get("rule_id") == item["rule_id"] or
                         (a.get("action") == "increase_pad_size" and
                          item["rule_id"] == "min_pth_annular_ring"))]
        if failures:
            item["writeback_rejections"] = failures
            item["cannot_auto_fix"] = _reasons(*(a["reason"] for a in failures))
            item["repair_status"] = "落盘仍未修：写回被拒"
    categories = Counter(i["rule_id"] for i in items)
    names = {i["rule_id"]: i["rule_name"] for i in items}
    workload = sorted(categories, key=lambda r: (-_EFFORT.get(r, (3, ""))[0], -categories[r], r))
    info = getattr(board, "parser_info", {}) or {}
    diagnostics = {k: info[k] for k in ("unknown_primitives", "missing_footprints", "silkscreen_images") if info.get(k)}
    return {"diagnostics": diagnostics, "state": "input_check" if as_is else "fix_simulation",
            "copper_cards": copper_cards, "copper_card_count": len(copper_cards),
            "copper_coverage_count": sum(c["coverage_count"] for c in copper_cards),
            "hole_cards": hole_cards, "hole_card_count": len(hole_cards),
            "hole_coverage_count": sum(c["coverage_count"] for c in hole_cards),
            "pcb": getattr(board, "pcb_name", "PCB"),
            "pcb_index": getattr(board, "pcb_index", 1),
            "profile": profile, "profile_source": profile_source, "copper_layer_count": count,
            "accept_moves": accept_moves,
            "edge": edge, "process": process, "copper": copper,
            "violations_before": verification["violations_before"], "total": len(items), "items": items,
            "summary": {"warnings": [_OUTLINE_WARNING] if "unclosed_board_outline" in categories else [],
                        "categories": dict(categories), "tiers": dict(Counter(i.get("tier") for i in items)),
                        "workload_order": [{"rule_id": r, "rule_name": names[r], "count": categories[r],
                                            "effort": _EFFORT.get(r, (3, "局部重布线并复核"))[1],
                                            "severity": list(dict.fromkeys(i.get("severity", "未提供")
                                                                          for i in items if i["rule_id"] == r)),
                                            "operation": next(("先确认半孔意图与机械约束，再按联合处置卡复核。"
                                                               if r in _HOLE_RULES
                                                               else _steps(i, [], {})[1].split("。")[0] + "。")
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

    as_is = guide.get("state") == "input_check"
    state_text = (f"输入落盘直接检查 {guide['total']} 条；未做修复试算。" if as_is else
                  f"修复试算前 {guide['violations_before']} 条，试算后剩余 {guide['total']} 条。")
    lines = [f"# 人工修复清单：{safe(guide['pcb'])}", "",
             state_text,
             f"配置：{guide['profile']} / {guide['copper']} / {guide['edge']} / {guide['process']}。",
             ("只读检查，不写回工程。" if as_is else "仅试算，不写回工程。") +
             "坐标沿用解析器原始轴向；对象索引从 0 开始，不等于编辑器原生 ID。",
             "请打开与输入一致的 PCB；坐标指违规定位点，对象另列坐标/折点"
             "（超过 6 个时仅列前 3 个及总数），不声称是最小间距点。",
             ("在输入工程副本中执行清单；修改后重新检查。" if as_is else
              "先在工程副本中落实已通过的自动修复，再执行此清单；修改后重新检查。"),
             "以下后果原样引用剩余违规的 consequence 字段；缺失值不推断。", ""]
    for warning in reversed(guide["summary"].get("warnings", [])):
        lines[2:2] = [f"> **⚠ {safe(warning)}**", ""]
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
    if guide.get("state") == "input_check":
        lines.extend(["状态：输入落盘直接检查；未做修复试算，全部原始告警保留。", ""])
    if guide.get("hole_cards"):
        lines.extend([f"孔/焊环联合处置卡：{guide['hole_card_count']} 张，"
                      f"覆盖 {guide['hole_coverage_count']} 条原始告警；以下卡内保留原始明细。", ""])
    if guide.get("copper_cards"):
        lines.extend([f"## 铜冲突处置任务卡：{guide['copper_card_count']} 张，"
                      f"覆盖 {guide['copper_coverage_count']} 条原始告警", "",
                      "按同一PCB共享对象关联；下方逐条清单保持原计数。", ""])
        for card in guide["copper_cards"]:
            lines.extend([f"### {card['id']} — {safe(card['object'])}（{card['coverage_count']} 条）", "",
                          *[f"{n}. {safe(step)}" for n, step in enumerate(card["manual_steps"], 1)], "",
                          *[f"- {safe(_copper_finding_text(i))}" for i in card["items"]], "",
                          "涉及对象、网络身份诊断及所有原始告警明细：", "", "```json",
                          _copper_detail(card), "```", ""])
    group = None
    for number, item in enumerate(_display_items(guide), 1):
        tier = "低于加工极限（优先）" if item.get("tier") == "below_limit" else "推荐值/人工复核"
        severity = item.get("severity", "未提供")
        key = (tier, severity, item["rule_id"])
        if key != group:
            lines.extend([f"## {tier} / {severity} / {safe(item['rule_name'])}", ""])
            group = key
        lines.extend([f"### {number}. {safe(item['rule_name'])} — {safe(item['object'])}", ""])
        if item.get("hole_card"):
            lines.extend(["原始明细（完整保留逐条规则证据）：", "", "```json", _card_detail(item), "```", ""])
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


# Keep the report palette in sync visually without coupling the two renderers.
_GUIDE_CSS = """
:root{color-scheme:light dark;--ink:#20252e;--muted:#626b79;--line:#e1e5eb;--accent:#176b57;
--soft:#f6f8fa;--surface:#fff;--canvas:#f0f3f6;--warn:#9a5700;--bad:#bd3343;--blue:#355ec5}
*{box-sizing:border-box}body{margin:0;background:var(--canvas);color:var(--ink);
font:14px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:1280px;margin:auto;padding:28px 36px;overflow-wrap:anywhere}
header,section{background:var(--surface);border:1px solid var(--line);border-radius:12px;
padding:28px;margin-bottom:20px;min-width:0}header{border-top:3px solid var(--accent)}
h1{font-size:30px;line-height:1.3;letter-spacing:-.8px;margin:0 0 12px}
h2{font-size:20px;margin:0 0 16px}h3{font-size:16px;margin:0}h4{font-size:14px;margin:20px 0 8px}
p{margin:8px 0}a{color:var(--blue);text-underline-offset:3px}.muted,small,dt{color:var(--muted)}
.eyebrow{color:var(--accent);letter-spacing:2px;font-size:12px;font-weight:700}
.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:24px 0}
.metric{border:1px solid var(--line);background:var(--soft);border-radius:8px;padding:18px}
.metric strong{display:block;font-size:48px;line-height:1.3;font-variant-numeric:tabular-nums}
.metric:nth-child(2) strong{color:var(--accent)}.metric:last-child strong,.below-limit{color:var(--bad)}
.notice{border-left:3px solid var(--accent);background:var(--soft);padding:12px 16px;margin-top:16px}
.config{display:flex;flex-wrap:wrap;gap:8px 24px;color:var(--muted)}
table{border-collapse:collapse;width:100%;font-size:13px;table-layout:fixed}
th,td{text-align:left;vertical-align:top;padding:12px 14px;border-bottom:1px solid var(--line)}
th{background:var(--soft);color:var(--muted);font-weight:500}th:nth-child(1){width:23%}
th:nth-child(2){width:9%}th:nth-child(3){width:16%}
.category{scroll-margin-top:16px}.category-heading{display:flex;flex-wrap:wrap;align-items:baseline;
justify-content:space-between;gap:8px}.category-heading h3{font-size:18px}
.finding{border:1px solid var(--line);border-radius:8px;margin-top:14px}
summary{cursor:pointer;padding:16px;background:var(--soft);border-radius:8px}
summary::marker{color:var(--accent)}.item-title{font-weight:600}.badge{display:inline-block;
font-size:12px;border-radius:5px;padding:2px 8px;margin:4px;background:var(--surface);color:var(--warn)}
.badge.below-limit{color:var(--bad)}.finding-body{padding:4px 20px 20px}
.location{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;margin:16px 0}
code{font:13px/1.7 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap}
pre{white-space:pre-wrap;overflow-wrap:anywhere}
button{font:inherit;color:var(--accent);border:1px solid var(--line);background:var(--surface);
border-radius:6px;min-height:44px;padding:8px 12px;cursor:pointer}button:disabled{color:var(--muted);cursor:default}
.copy-status{color:var(--muted);font-size:12px}.manual-copy{width:100%;font:inherit;color:var(--ink);
background:var(--soft);border:1px solid var(--line);padding:8px}
.object{background:var(--soft);border-radius:6px;padding:12px 16px;margin:10px 0}
.object p{white-space:pre-wrap}dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));
gap:12px;margin:16px 0}dd{margin:4px 0 0}li{padding:4px 0}ol,ul{padding-left:24px}
.evidence{border-top:1px solid var(--line);padding-top:12px}.evidence p{white-space:pre-wrap}
:focus-visible{outline:3px solid var(--blue);outline-offset:4px}footer{color:var(--muted);padding:8px 0 24px}
@media(prefers-color-scheme:dark){:root{--ink:#e2e7ef;--muted:#a3adba;--line:#343d49;--accent:#6ed6b6;
--soft:#222a35;--surface:#1b222c;--canvas:#141a22;--warn:#f2bd67;--bad:#ff9099;--blue:#9db8ff}}
@media(max-width:700px){main{padding:12px}header,section{padding:20px 16px}h1{font-size:24px}
.metrics{gap:8px}.metric{padding:12px 8px}.metric strong{font-size:34px}.metric span{font-size:12px}
dl{grid-template-columns:1fr}.finding-body{padding:4px 12px 16px}summary{padding:12px}
table,tbody,tr,td{display:block;width:100%}thead{display:none}tr{padding:10px 0;border-bottom:1px solid var(--line)}
td{display:grid;grid-template-columns:6em minmax(0,1fr);gap:8px;padding:5px 0;border:0}
td::before{content:attr(data-label);color:var(--muted)}}
@media print{body{background:#fff}main{max-width:none;padding:0}header,section{border-radius:0}
button,.copy-status{display:none}details:not([open])>*:not(summary){display:block}}
"""

_GUIDE_JS = """
document.querySelectorAll('[data-copy]').forEach(function(button) {
  button.addEventListener('click', async function() {
    var location = button.closest('.location');
    var status = location.querySelector('.copy-status');
    var text = button.dataset.copy;
    var copied = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (error) { /* Local files may deny clipboard permission; use the fallback. */ }
    if (!copied) {
      var field = document.createElement('textarea');
      field.value = text;
      field.setAttribute('aria-label', '定位坐标（可手动复制）');
      field.className = 'manual-copy';
      location.appendChild(field);
      field.focus();
      field.select();
      try { copied = document.execCommand('copy'); } catch (error) { copied = false; }
      if (copied) { field.remove(); button.focus(); }
      else {
        var previous = location.querySelectorAll('.manual-copy');
        previous.forEach(function(other) { if (other !== field) other.remove(); });
      }
    }
    status.textContent = copied ? '已复制定位坐标' : '请选中坐标并手动复制';
  });
});
"""


def render_html(guides):
    """Render one offline document with independent PCB sections and escaped data."""
    def e(value):
        return html.escape(str(value), quote=True)

    def pos(value):
        if not value:
            return "未提供（请按对象定位）"
        return (f"({', '.join(_number(x) for x in value['mm'])}) mm / "
                f"({', '.join(_number(x) for x in value['mil'])}) mil")

    blocks = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
              '<meta name="viewport" content="width=device-width, initial-scale=1">',
              '<title>人工修复清单 · dfm-agent</title><style>', _GUIDE_CSS, '</style></head><body><main>']
    for pcb_index, guide in enumerate(guides, 1):
        as_is = guide.get("state") == "input_check"
        state_text = (f"输入落盘直接检查 {guide['total']} 条；未做修复试算。" if as_is else
                      f"修复试算前 {guide['violations_before']} 条；以下为最终复检的剩余违规。")
        rows = guide["summary"]["workload_order"]
        if guide.get("state") == "input_check":
            blocks.append('<p class="notice">状态：输入落盘直接检查；未做修复试算，全部原始告警保留。</p>')
        prefix = f"pcb-{pcb_index}"
        blocks.extend([
            f'<article aria-labelledby="{prefix}"><header><p class="eyebrow">DFM AGENT / 人工修复清单</p>',
            f'<h1 id="{prefix}">{e(guide["pcb"])}</h1>',
            *[f'<p class="notice" role="alert"><strong>⚠ {e(warning)}</strong></p>'
              for warning in guide["summary"].get("warnings", [])],
            f'<p class="muted">{e(state_text)}</p>',
            '<div class="metrics">',
        ])
        for label, value in [("剩余条数", guide["total"]), ("类别数", len(rows)),
                             ("低于加工极限", guide["summary"]["tiers"].get("below_limit", 0))]:
            blocks.append(f'<div class="metric"><strong>{e(value)}</strong><span>{label}</span></div>')
        blocks.append('</div><div class="config">' + ''.join(
            f'<span>{label}：{e(guide[key])}</span>' for label, key in
            [("规则配置", "profile"), ("铜厚", "copper"), ("板边", "edge"), ("工艺", "process")]) + '</div>')
        blocks.append('<div class="notice">' +
                      ('只读检查，不写回工程。请在输入工程副本中执行清单；' if as_is else
                       '仅试算，不写回工程。请打开与输入一致的 PCB；'
                       '先在工程副本中落实已通过的自动修复，再执行此清单；') +
                      '修改后重新检查。坐标沿用解析器原始轴向；对象索引从 0 开始，不等于编辑器原生 ID。'
                      '违规定位点不声称是最小间距点；对象另列坐标/折点（超过 6 个时仅列前 3 个及总数）。'
                      '加工后果原样引用剩余违规的 consequence 字段，缺失值不推断。</div>')
        if guide.get("diagnostics"):
            blocks.append('<p class="notice">覆盖范围提示（请在编辑器 DRC 中复核）：' +
                          e(_coverage_notes(guide["diagnostics"])) + '</p>')
        if guide.get("hole_cards"):
            blocks.append('<p class="notice">孔/焊环联合处置卡：' +
                          e(guide['hole_card_count']) + ' 张，覆盖 ' +
                          e(guide['hole_coverage_count']) + ' 条原始告警；卡内保留原始明细。</p>')
        if guide.get("accept_moves") is not None:
            blocks.append('<p class="notice">位移试算：已人工确认 ' +
                          e(guide["accept_moves"] or "全部可接受建议") + '，下列仅列确认位移后的剩余违规。</p>')
        blocks.append('</header><section><h2>按类别汇总</h2><table><thead><tr>'
                      '<th>类别</th><th>条数</th><th>严重度</th><th>人工操作要点</th></tr></thead><tbody>')
        for index, row in enumerate(rows, 1):
            blocks.append(f'<tr><td data-label="类别"><a href="#{prefix}-category-{index}">' +
                          e(row["rule_name"]) + '</a></td>' + ''.join(
                              f'<td data-label="{label}">{e(value)}</td>' for label, value in
                              [("条数", row["count"]), ("严重度", '、'.join(row["severity"])),
                               ("人工操作要点", row["operation"])]) + '</tr>')
        blocks.append('</tbody></table></section>')
        if guide.get("copper_cards"):
            blocks.append('<section>' + _copper_cards_html(guide["copper_cards"]) + '</section>')
        for index, row in enumerate(rows, 1):
            blocks.append(f'<section class="category" id="{prefix}-category-{index}">'
                          '<div class="category-heading"><h3>' + e(row["rule_name"]) +
                          f'</h3><span class="muted">{e(row["count"])} 条 · {e(row["effort"])}</span></div>')
            for number, item in enumerate(_display_items(guide), 1):
                if item["rule_id"] != row["rule_id"]:
                    continue
                below = item.get("tier") == "below_limit"
                tier = "低于加工极限（优先）" if below else "推荐值/人工复核"
                badge = 'badge below-limit' if below else 'badge'
                blocks.append(f'<details class="finding" id="{prefix}-item-{number}"><summary>'
                              f'<span class="item-title">{number}. {e(item["object"])}</span> '
                              f'<span class="{badge}">{tier}</span>'
                              f'<span class="badge">{e(item.get("severity", "未提供"))}</span></summary>'
                              '<div class="finding-body"><div class="location"><div><b>违规定位</b><br><code>' +
                              e(pos(item["position"])) + '</code></div>')
                if item.get("hole_card"):
                    blocks.append('<h4>原始明细（完整保留逐条规则证据）</h4><pre>' +
                                  e(_card_detail(item)) + '</pre>')
                coordinate = pos(item["position"])
                copy_attr = f'data-copy="{e(coordinate)}"' if item["position"] else 'disabled'
                blocks.append(f'<button type="button" {copy_attr}>复制定位坐标</button>'
                              '<span class="copy-status" role="status" aria-live="polite">' +
                              ('' if item["position"] else '无定位坐标，请按对象定位') + '</span></div>')
                for obj in item["objects"]:
                    blocks.append('<div class="object"><p>' + e(
                        f"{obj['type']} · ID/索引 {obj['reference']}；原生 ID {obj['source_id'] or '未提供'}；"
                        f"网络 {obj['net'] or '未提供'}；层 {obj['layer'] if obj['layer'] is not None else '未提供'}；"
                        f"元件 {obj['component'] or '未提供'}") + '</p>')
                    points = obj["positions"]
                    if points:
                        shown = points[:3] if len(points) > 6 else points
                        suffix = f"；共 {len(points)} 个折点（仅列前 3 个）" if len(points) > 6 else ""
                        blocks.append('<p>对象坐标/折点：<code>' +
                                      e(' → '.join(pos(p) for p in shown) + suffix) + '</code></p>')
                    blocks.append('</div>')
                def measure(value, angle=item["rule_id"] == "acute_trace_angle"):
                    if angle:
                        return _number(value) + ' °'
                    return _distance(value)

                limit = measure(item["limit_mm"]) if item.get("limit_mm") is not None else "无独立加工极限依据"
                blocks.append('<dl>' + ''.join(f'<div><dt>{label}</dt><dd>{e(value)}</dd></div>' for label, value in
                                              [("实测值", measure(item.get("measured_mm"))),
                                               ("推荐阈值", measure(item.get("threshold_mm"))),
                                               ("加工极限", limit)]) + '</dl>')
                blocks.append('<h4>不能自动修复的原因</h4><p>' +
                              e('；'.join(_reasons(*item["cannot_auto_fix"]))) + '</p><h4>人工操作</h4><ol>' +
                              ''.join(f'<li>{e(step)}</li>' for step in item["manual_steps"]) + '</ol>')
                blocks.append('<div class="evidence">' + ''.join(
                    f'<p><b>{label}：</b>{e(value)}</p>' for label, value in [
                        ("加工后果", item.get("consequence") or "未提供；请核对规则来源"),
                        ("规则来源", item.get("source", "未提供")),
                        ("加工极限来源", item.get("limit_source_url") or "无独立依据"),
                        ("规则说明", item["rule_note"] or "未提供"),
                        ("近似/证据限制", item.get("approximation") or "无额外说明")]) +
                    '</div></div></details>')
            blocks.append('</section>')
        if not guide["items"]:
            blocks.append('<section><h2>无剩余违规</h2><p>当前检查范围内无待处理条目。</p></section>')
        blocks.append('<section><h2>汇总与预计人工工作量排序</h2><p class="muted">'
                      '按操作类型由高到低、同档按条数排序，仅为相对优先排期；不估算工时。'
                      '严重度以各条标记为准，低于加工极限优先处理。多条违规可能来自同一对象或一次修改，'
                      '条数不是独立编辑次数。</p><ol>' + ''.join(
                          '<li>' + e(f"{r['rule_name']}（{r['rule_id']}）：{r['count']} 条；{r['effort']}。") + '</li>'
                          for r in rows) + '</ol></section></article>')
    blocks.append('<footer>由 dfm-agent 本地生成 · 离线可用。检查结论受输入几何与规则覆盖范围限制，'
                  '不等同于原生 DRC 或制造验收。</footer></main><script type="text/javascript">' +
                  _GUIDE_JS + '</script></body></html>\n')
    return '\n'.join(blocks)


def register_command(subparsers):
    """Keep command implementation and options out of the shared CLI."""
    parser = subparsers.add_parser("guide", help="对修复试算后的剩余违规生成人工修复清单（不改工程）")
    parser.add_argument("project", help="工程路径或 Board JSON")
    parser.add_argument("--pcb", help="PCB 名称或从 1 开始的序号；默认各板独立生成")
    parser.add_argument("-o", "--output", help="输出 .md/.html；--format json 可写 .json；默认输出到标准输出")
    parser.add_argument("--format", choices=["md", "json", "html"], default=None)
    parser.add_argument("--accept-moves", nargs="?", const="", default=None, metavar="TARGETS",
                        help="人工确认建议位移；无值接受全部，或指定 track:1,via:1（从 0 开始）")
    parser.add_argument("--as-is", action="store_true", help="直接检查输入落盘状态，不做修复试算")
    parser.add_argument("--writer-audit", help="对应输入副本的 fix JSON 审计（须配合 --as-is）")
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
    audit = json.loads(Path(args.writer_audit).read_text(encoding="utf-8")) if args.writer_audit else None
    audits = []
    for board in boards:
        entry = audit
        if audit and "pcbs" in audit:
            matches = [p["check"] for index, p in enumerate(audit["pcbs"], 1)
                       if index == getattr(board, "pcb_index", 1)]
            if len(matches) != 1:
                raise ValueError("writer 审计缺少唯一对应 PCB")
            entry = matches[0]
        if entry:
            written = entry.get("writeback", {}).get("output")
            if not written or Path(written).resolve() != source.resolve():
                raise ValueError("writer 审计的输出路径与输入工程不一致")
        audits.append(entry)
    guides = [build_guide(b, accept_moves=args.accept_moves, as_is=args.as_is, writer_audit=a)
              for b, a in zip(boards, audits, strict=True)]
    fmt = args.format or ({".json": "json", ".html": "html", ".htm": "html"}.get(
        output.suffix.lower(), "md") if output else "md")
    if fmt == "json":
        content = json.dumps({"source": str(source), "pcbs": guides,
                              "total": sum(g["total"] for g in guides)}, ensure_ascii=False, indent=2) + "\n"
    elif fmt == "html":
        content = render_html(guides)
    else:
        content = "\n".join(render_markdown(g) for g in guides)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
        print(f"人工修复清单已写入 {output}；共 {sum(g['total'] for g in guides)} 条")
    else:
        print(content, end="")
