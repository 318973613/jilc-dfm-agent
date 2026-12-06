"""Single-file, dependency-free Chinese DFM report generation."""

from __future__ import annotations

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from dfm_agent.fix import apply_plan, plan
from dfm_agent.models import Board
from dfm_agent.render import RULE_NAMES, render_svg
from dfm_agent.report_coverage import aggregate_coverage, coverage_status
from dfm_agent.report_coverage import check_with_coverage as check


def _e(value):
    return escape(str(value), quote=True)


def _coverage_html(coverage):
    if coverage["complete"]:
        return ""
    return (
        '<aside role="alert" style="border:3px solid #a12222;padding:18px;background:#fff3d6;color:#711">'
        '<strong>覆盖不完整</strong>：存在未纳入几何检查的图元；零违规不代表完整通过。'
        f'<p>未覆盖类型及数量：{_e(json.dumps(coverage["unsupported"], ensure_ascii=False))}</p>'
        f'<p>可能受影响规则：{_e(", ".join(coverage["affected_rules"]))}</p>'
        '<p>请使用编辑器 DRC 复核。</p></aside>'
    )


def _mm(value):
    return "—" if value is None else f"{value:g} mm"


def _board_dimensions(board):
    points = [point for ring in board.board_outline for point in ring]
    if not points:
        return "板框数据不可用"
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return f"{max(xs) - min(xs):.3f} × {max(ys) - min(ys):.3f} mm（模型板框包围盒）"


def _position(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return f"({value[0]:.3f}, {value[1]:.3f}) mm"
    return "未定位"


def _bom_result(source):
    source = Path(source)
    if source.suffix.lower() in (".eprj2", ".eprj3") or source.is_dir():
        try:
            from dfm_agent.bom import check as check_bom
            from dfm_agent.bom import extract_project

            snapshot = Path("data/jlc_parts_snapshot.csv")
            if snapshot.is_file():
                return check_bom(extract_project(source), snapshot)
        except Exception:
            return None
    candidates = (source.with_name("bom.json"), source.with_suffix(".bom.json"))
    bom_path = next((p for p in candidates if p.is_file()), None)
    snapshot = Path("data/jlc_parts_snapshot.csv")
    if bom_path and snapshot.is_file():
        try:
            from dfm_agent.bom import check as check_bom

            return check_bom(bom_path, snapshot)
        except Exception:
            return None
    return None


def _agent_text(board, source, profile, edge):
    from dfm_agent.agent.client import OpenAIClient

    client = OpenAIClient()
    if not client.key:
        report = check(board, profile=profile, edge=edge)
        return (
            "离线模板（未调用模型；当前未配置 API 密钥）\n\n"
            f"规则引擎发现 {len(report['violations'])} 条违规。请优先处理错误级项目，再逐项核对警告；"
            "修复计划只作为内存试算建议，任何焊盘尺寸调整都应复核制造要求与邻近铜间距。"
        )
    try:
        from dfm_agent.agent.runner import run

        with TemporaryDirectory(prefix="dfm-agent-html-report-") as temp:
            _, content = run(
                board,
                "用中文总结检查结果和修复优先级。确定性规则结果为准。",
                source,
                client=client,
                output_dir=temp,
                profile=profile,
                edge=edge,
            )
        mode = "模型解读" if "status=live" in content else "离线模板（模型调用未成功）"
        return f"{mode}\n\n{content}"
    except Exception as exc:
        report = check(board, profile=profile, edge=edge)
        return (
            f"离线模板（模型调用失败：{type(exc).__name__}）\n\n"
            f"规则引擎发现 {len(report['violations'])} 条违规。请优先处理错误级项目，再逐项核对警告；"
            "修复计划只作为内存试算建议。"
        )


def _source_link(source, label):
    source = str(source or "")
    if source.startswith(("https://", "http://")):
        return f'<a href="{_e(source)}" rel="noreferrer">{_e(label)} ↗</a>'
    return _e(source or "未收录来源")


def _net_identity_html(report):
    from dfm_agent.net_identity import summary

    rows = "".join(
        f"<li>{_e(' / '.join(c['original_names']))} → "
        f"{_e(c['canonical_name'] or c['status'])}</li>"
        for c in report.get("net_name_conflicts", [])
    )
    return f'<aside class="net-identity"><p>{_e(summary(report))}</p><ul>{rows}</ul></aside>'


def _violations_html(report):
    from dfm_agent.rules.engine import load_rules

    _, rules = load_rules(profile=report["profile"], edge=report["edge"], process=report["process"])
    definitions = {rule["id"]: rule for rule in rules}
    violations = report["violations"]
    options = "".join(
        f'<option value="{_e(rule)}">{_e(RULE_NAMES.get(rule, rule))}</option>'
        for rule in sorted({v["rule_id"] for v in violations})
    )
    controls = (
        '<div class="filter-bar"><label>按规则筛选 <select data-rule-filter>'
        '<option value="">全部规则</option>' + options + '</select></label>'
        '<div class="tier-filters" role="group" aria-label="按阈值等级筛选">'
        '<button type="button" data-tier-filter="" aria-pressed="true">全部</button>'
        '<button type="button" data-tier-filter="below_limit" aria-pressed="false">仅极限</button>'
        '<button type="button" data-tier-filter="below_recommended" aria-pressed="false">仅推荐</button></div>'
        f'<span class="filter-count" role="status" aria-live="polite">共 {len(violations)} 项</span></div>'
        '<noscript><p class="note">未启用 JavaScript，以下展示全部违规。</p></noscript>'
    )
    groups = []
    order = {"error": 0, "warning": 1, "info": 2}
    keys = {(v.get("severity", "warning"), v["rule_id"]) for v in violations}
    for severity, rule in sorted(keys, key=lambda k: (order.get(k[0], 3), k[1])):
        rows = []
        for number, item in enumerate(violations, 1):
            if (item.get("severity", "warning"), item["rule_id"]) != (severity, rule):
                continue
            approximation = item.get("approximation")
            detail = f"<small>{_e(approximation)}</small>" if approximation else ""
            tier = item.get("tier", "below_recommended")
            label = "低于加工极限" if tier == "below_limit" else "低于推荐"
            consequence = item.get("consequence", "未收录后果说明")
            quote = definitions.get(rule, {}).get("limit_note", "")
            # The engine omits capability consequences that do not apply (e.g. recommended silk width).
            quote_html = (
                f'<small>官方原话：<q>{_e(quote)}</q></small>'
                if quote and quote in consequence
                else '<small>官方后果原话：未收录适用于本条的原话，请核对来源。</small>'
            )
            evidence = (
                f'<div>{_e(consequence)}</div>{quote_html}'
                f'<div>{_source_link(item.get("source"), "推荐值来源")}</div>'
                + (
                    f'<div>{_source_link(item["limit_source_url"], "加工极限来源")}</div>'
                    if item.get("limit_source_url") else '<small>无独立加工极限来源</small>'
                )
            )
            if item.get("net_identity") == "suspected_same_net":
                identity = item["net_identity_evidence"]
                evidence += (
                    '<p class="net-identity">疑似同网：'
                    + _e(" / ".join(identity["original_names"]))
                    + "；NET 唯一规范名：" + _e(identity["canonical_name"])
                    + "；默认保留违规，请用编辑器 DRC 确认。</p>"
                )
            rows.append(
                f'<tr id="finding-{number}" data-tier="{_e(tier)}">'
                f'<td data-label="编号"><a href="#violation-{number}">#{number}</a></td>'
                f'<td data-label="规则">{_e(RULE_NAMES.get(rule, rule))}{detail}</td>'
                f'<td data-label="等级"><span class="badge tier {_e(tier)}">{label}</span></td>'
                f'<td data-label="对象">{_e(item.get("object", "—"))}</td>'
                f'<td data-label="测量值">{_e(_mm(item.get("measured_mm")))}</td>'
                f'<td data-label="推荐值">{_e(_mm(item.get("threshold_mm")))}</td>'
                f'<td data-label="加工极限">{_e(_mm(item.get("limit")))}</td>'
                f'<td data-label="后果与来源" class="finding-evidence">{evidence}</td>'
                f'<td data-label="位置">{_e(_position(item.get("location")))}</td></tr>'
            )
        label, icon = {"error": ("错误", "×"), "warning": ("警告", "!"), "info": ("提示", "i")}.get(
            severity, (severity, "i")
        )
        groups.append(
            f'<article class="rule-card" data-finding-rule="{_e(rule)}"><div class="rule-heading">'
            f'<span class="badge {_e(severity)}"><span aria-hidden="true">{icon}</span> {_e(label)}</span>'
            f'<h3>{_e(RULE_NAMES.get(rule, rule))}</h3><span class="rule-total">{len(rows)} 项</span></div>'
            '<div class="table-wrap"><table><thead><tr><th>编号</th><th>规则</th><th>等级</th><th>对象</th>'
            '<th>测量值</th><th>推荐值</th><th>加工极限</th><th>后果与来源</th><th>位置</th></tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div></article>'
        )
    counts = Counter(v.get("tier", "below_recommended") for v in violations)
    summary = f"<p>低于极限 {counts['below_limit']} 条 / 低于推荐 {counts['below_recommended']} 条</p>"
    return _net_identity_html(report) + summary + controls + ("".join(groups) if groups else '<p class="ok">✓ 未发现违规。</p>')


def _sources_html(report):
    from dfm_agent.rules.engine import load_rules

    _, rules = load_rules(profile=report["profile"], edge=report["edge"], process=report["process"])
    rows = []
    for rule in rules:
        source = str(rule.get("source_url", ""))
        link = (
            f'<a href="{_e(source)}" rel="noreferrer">官方规则来源 ↗</a>'
            if source.startswith(("https://", "http://")) else _e(source or "模型几何规则")
        )
        threshold = _mm(rule.get("threshold_mm"))
        limit_source = rule.get("limit_source_url")
        if limit_source:
            link += f'<br><a href="{_e(limit_source)}" rel="noreferrer">加工极限依据 ↗</a>'
        if "threshold_degrees" in rule:
            threshold = f"{rule['threshold_degrees']:g}°（启发式）"
        rows.append(
            f'<tr><td>{_e(RULE_NAMES.get(rule["id"], rule["id"]))}<small>{_e(rule["id"])}</small></td>'
            f'<td>推荐 {_e(threshold)} / 极限 {_e(_mm(rule.get("limit_mm")))}</td><td>{link}</td></tr>'
        )
    return (
        '<section class="sources"><details><summary>规则来源与阈值'
        f'<span class="muted">{len(rules)} 条配置规则 · 点击展开</span></summary>'
        '<p class="note">阈值按本次层数、板边工艺和工艺档加载；无命中不代表所有几何均有可用数据。</p>'
        '<div class="table-wrap"><table><thead><tr><th>规则</th><th>阈值</th><th>依据</th></tr></thead><tbody>'
        + "".join(rows) + '</tbody></table></div></details></section>'
    )


def _heuristics_html(report):
    findings = report.get("heuristics", [])
    if not findings:
        return ""
    rows = []
    for number, item in enumerate(findings, 1):
        angle = item.get("angle_degrees", item.get("measured_degrees"))
        threshold = item.get("threshold_degrees")
        angle_text = "—" if angle is None else f"{angle:g}°"
        threshold_text = "—" if threshold is None else f"{threshold:g}°"
        rows.append(
            f'<tr><td>H{number}</td><td>{_e(item.get("object", "—"))}</td>'
            f"<td>{_e(angle_text)} / {_e(threshold_text)}</td>"
            f"<td>{_e(_position(item.get('vertex', item.get('location'))))}</td></tr>"
        )
    return (
        '<section><h2>启发式提示（非制造违规）</h2>'
        '<p class="note">以下锐角提示仅用于几何筛查，不属于制造违规，也不计入违规数。</p>'
        '<div class="table-wrap"><table><thead><tr><th>编号</th><th>走线</th><th>角度 / 筛查阈值</th>'
        f"<th>顶点</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"
    )


def _fix_html(fix_plan, verification):
    from dfm_agent.fix.suggestions import suggestion_text

    manual = fix_plan.get("manual_suggestions", [])
    manual_html = (
        '<div class="manual-suggestions"><h3>人工处理建议（不自动移动）</h3><ul>'
        + "".join("<li>" + _e(suggestion_text(item)) + "</li>" for item in manual) + "</ul></div>"
        if manual else ""
    )
    results = verification["actions"]
    if not results:
        return '<p class="ok">没有需要规划的修复项。</p>' + manual_html
    rows = []
    deferred = fix_plan.get("deferred_actions", 0)
    limit_note = (
        f'<p class="note">每板最多自动试算 {fix_plan["auto_trial_limit"]} 项候选；'
        f"超出的 {deferred} 项需人工复核，未执行候选变更。全部违规仍列于报告。</p>"
        if deferred
        else ""
    )
    for action, result in zip(fix_plan["actions"], results, strict=False):
        state = result.get("status", "manual_review")
        label = "自动试算" if state == "applied" else "需人工复核" if state == "manual_review" else "候选变更回退"
        reason = action.get("reason", "")
        gate = (
            "通过：内存副本复验完成"
            if state == "applied"
            else "未通过：候选变更未应用"
            if state == "rolled_back"
            else "未通过：邻近铜间距安全检查"
            if "闸门未通过" in reason
            else "未自动尝试：需要人工判断"
        )
        suggested = action.get("suggested_action")
        suggestion = "；建议：增大焊盘外径" if suggested == "increase_pad_size" else ""
        before, after = action.get("before"), action.get("after")
        rows.append(
            f"<tr><td>{_e(action.get('target', '—'))}</td><td>{_e(label)}</td><td>{_e(gate)}</td>"
            f"<td>{_e(reason)}{_e(suggestion)}</td>"
            f"<td>{_e(before if before is not None else '—')} → {_e(after if after is not None else '—')}</td></tr>"
        )
    return (
        limit_note + '<div class="table-wrap"><table><thead><tr><th>对象</th><th>建议类型</th><th>安全闸门结果</th>'
        "<th>理由与建议</th><th>尺寸变化</th></tr></thead><tbody>"
        + "".join(rows)
        + '</tbody></table></div><p class="note">修复计划仅在内存副本中试算，不会写回工程。</p>'
        + manual_html
    )


def _manual_guide_html(board, remaining, actions, report):
    """Describe the authoritative remaining findings without running another fix trial."""
    from dfm_agent import manual_guide as guide

    if remaining is None:
        return ""
    heading = '<section class="manual-guide"><h2>人工修复清单</h2>'
    if not remaining:
        return heading + '<p class="ok">无需人工修复</p></section>'

    def position(point):
        return " / ".join(
            f"({', '.join(guide._number(x) for x in point[unit])}) {unit}" for unit in ("mm", "mil")
        )

    reasons = {
        (a.get("rule_id"), a.get("source_object", a.get("target"))): a.get("reason")
        for a in actions if a.get("status") != "applied"
    }
    aligned = [dict(action="manual_review", reason=reasons.get((v["rule_id"], v["object"]))
                    or guide.manual_reason(v["rule_id"])) for v in remaining]
    # Recorded results may lack final geometry. Keep their evidence, but do not
    # resolve object coordinates or compute moves against the original board.
    suggestions = [{} for _ in remaining]
    if board is not None:
        _, selected = guide.load_rules(profile=report["profile"], edge=report["edge"], process=report["process"],
                                      copper=report["copper"])
        suggestions = guide.manual_suggestions(board, remaining, aligned, selected)
    items = []
    for violation, action, suggestion in zip(remaining, aligned, suggestions, strict=True):
        objects = guide._objects(board, violation) if board is not None else []
        items.append({**violation, "original_violation": dict(violation), "objects": objects,
                      "manual_steps": guide._steps(violation, objects, suggestion),
                      "cannot_auto_fix": guide._reasons(action["reason"], suggestion.get("reason", "")),
                      "suggestion": suggestion})
    if board is not None:
        # Apply the same joint hole advice as build_guide on the final geometry.
        # Work on copies so the authoritative findings remain unchanged.
        guide._hole_cards(board, items)
    copper_cards = guide._copper_cards(board, items) if board is not None else []
    categories = Counter(v["rule_id"] for v in remaining)
    rows = []
    for rule, count in sorted(categories.items()):
        example = next(v for v in remaining if v["rule_id"] == rule)
        rows.append(
            f'<tr><td>{_e(RULE_NAMES.get(rule, rule))}</td><td>{count}</td>'
            f'<td>{_e("先确认半孔意图与机械约束，再按联合处置卡复核。" if rule in guide._HOLE_RULES else guide._steps(example, [], {})[1])}</td></tr>'
        )
    cards = []
    for number, item in enumerate(items, 1):
        objects = item["objects"]
        locations = []
        for obj in objects:
            locations.append(
                '<li>' + _e(f'{obj["type"]}；ID/索引 {obj["reference"]}；'
                           f'原生 ID {obj["source_id"] or "未提供"}；网络 {obj["net"] or "未提供"}；'
                           f'层 {obj["layer"] if obj["layer"] is not None else "未提供"}；'
                           f'元件 {obj["component"] or "未提供"}')
            )
            points = obj["positions"]
            if points:
                shown = points[:3] if len(points) > 6 else points
                suffix = f'；共 {len(points)} 个折点（仅列前 3 个）' if len(points) > 6 else ""
                locations.append('<small>对象坐标/折点：' + _e(" → ".join(position(p) for p in shown) + suffix)
                                 + '</small>')
            locations.append('</li>')
        location = (position(guide._points([item["location"]])[0]) if item.get("location") is not None
                    else "未提供（请按对象定位）")
        steps = item["manual_steps"]
        reason = "；".join(item["cannot_auto_fix"])
        cards.append(
            f'<details class="rule-card" data-guide-item="{number}"><summary class="rule-heading">'
            f'{number}. {_e(RULE_NAMES.get(item["rule_id"], item["rule_id"]))} — {_e(item["object"])}'
            '<span class="muted">点击展开</span></summary><div class="guide-content">'
            '<h3>定位</h3><ul>' + "".join(locations) + '</ul>'
            f'<p>违规定位：{_e(location)}</p><h3>不能自动修复的原因</h3><p>{_e(reason)}</p>'
            '<h3>嘉立创EDA操作步骤</h3><ol>' + "".join(f'<li>{_e(step)}</li>' for step in steps) + '</ol>'
            '<h3>加工后果</h3><p>' + _e(item.get("consequence") or "未提供；请核对规则来源") + '</p>'
            + (f'<p class="note">近似/证据限制：{_e(item["approximation"])}</p>'
               if item.get("approximation") else "")
            + '</div></details>'
        )
    return (
        heading + f'<p>修后剩余 {len(remaining)} 条，逐项展开查看人工修复方法。</p>'
        '<p class="note">先在工程副本中落实已通过的自动修复，再执行此清单。坐标沿用解析器原始轴向；'
        '对象索引从 0 开始，不等于编辑器原生 ID。定位点不保证是最小间距点；修改后须重新检查。</p>'
        '<h3>按类别汇总</h3><div class="table-wrap"><table><thead><tr><th>类别</th><th>条数</th>'
        '<th>人工操作要点</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        + guide._copper_cards_html(copper_cards) + "".join(cards) + '</section>'
    )


def _load_fixed(boards, fixed):
    """Match persisted PCBs by stable identity, never by an ambiguous name."""
    from dfm_agent.parser import parse_all

    candidates = [Board.from_json(fixed)] if str(fixed).lower().endswith(".json") else parse_all(fixed)
    matched = []
    for board in boards:
        identity = getattr(board, "pcb_id", None)
        choices = (
            [item for item in candidates if getattr(item, "pcb_id", None) == identity]
            if identity is not None
            else candidates
        )
        if len(choices) != 1:
            raise ValueError("修复副本 PCB 无法唯一匹配原板")
        matched.append(choices[0])
    return matched


def _read_fix_result(value):
    if isinstance(value, (str, Path)):
        value = json.loads(Path(value).read_text(encoding="utf-8"))
    if not isinstance(value, dict) or "verification" not in value:
        raise ValueError("修复结果必须包含 verification")
    if "writeback" not in value:
        raise ValueError("修复结果缺少 writeback；请使用 fix --apply JSON")
    return value


def _fix_result_input(fixed, fix_result):
    # Keep the public CLI usable without changing its argument parser.
    if fix_result is None and isinstance(fixed, (str, Path)) and Path(fixed).suffix.lower() == ".json":
        data = json.loads(Path(fixed).read_text(encoding="utf-8"))
        if "verification" in data or "pcbs" in data:
            return None, data
    return fixed, fix_result


def _suggestions_html(result, report):
    suggestions = result.get("manual_suggestions", result.get("plan", {}).get("manual_suggestions", []))
    if not suggestions:
        return ""

    def related(records, item):
        return [record for record in records
                if record.get("rule_id", item.get("rule_id")) == item.get("rule_id")
                and record.get("source_object", record.get("object", record.get("target"))) == item.get("object")]

    def delta(move, key, axis, unit):
        values = move.get(key)
        value = values[axis] if isinstance(values, (list, tuple)) and len(values) == 2 else None
        return "—" if value is None else f"{value:.6f} {unit}"

    cards = []
    verification = result["verification"]
    writeback = result.get("writeback") or {}
    for item in suggestions:
        findings = related(report.get("violations", []), item)
        finding = findings[0] if findings else {}
        move = item.get("move") or {}
        rule = item.get("rule_id", "—")
        state = item.get("status", "unavailable")
        label = "computed（已计算）" if state == "computed" else "不可计算"
        reason = item.get("reason", "未提供原因")
        confirmation = ""
        actions = related(verification.get("actions", []), item)
        planned = related(result.get("plan", {}).get("actions", []), item)
        rejected = [action for action in writeback.get("manual_actions", [])
                    if action.get("action", "move") == "move"
                    and action.get("rule_id", rule) == rule
                    and action.get("source_object", action.get("target"))
                    in {item.get("object"), move.get("target")}]
        moves = [action for action in actions if action.get("action") == "move"]
        # Older accept-moves results retain manual_review on a rejected attempt,
        # replacing the original plan reason with the gate's reason.
        attempts = moves or [action for action in actions if state == "computed"
                             and action.get("status") == "manual_review"
                             and action.get("reason") and any(
                                 p.get("action") == "manual_review" and p.get("reason") != action["reason"]
                                 for p in planned)]
        if attempts:
            failures = rejected + [a for a in attempts if a.get("status") != "applied"]
            if failures:
                confirmation = "被闸门拒绝：" + "；".join(a.get("reason", "未提供原因") for a in failures)
            elif writeback.get("output") and verification.get("remaining_violations") is not None:
                if related(verification["remaining_violations"], item):
                    confirmation = "已确认位移；写回复检仍有本条违规，需人工复核"
                else:
                    confirmation = "已确认并应用"
            else:
                confirmation = "已确认位移；缺少写回或复检证据，应用待确认"
            details = "；".join(a.get("reason", "") for a in moves if a.get("status") == "applied")
            if details:
                confirmation += "；" + details
        displacement = []
        for axis, name in enumerate(("Δx", "Δy")):
            displacement.append(
                f'{name}：{_e(delta(move, "delta_mm", axis, "mm"))} / '
                f'{_e(delta(move, "delta_mil", axis, "mil"))}'
            )
        target = move.get("target")
        target_html = f'<small>移动对象：{_e(target)}</small>' if target else ""
        confirmation_html = f'<p class="recheck-result">{_e(confirmation)}</p>' if confirmation else ""
        cards.append(
            f'<article class="rule-card suggestion-card" data-suggestion-status="{_e(state)}">'
            f'<div class="rule-heading"><h3>{_e(RULE_NAMES.get(rule, rule))}</h3>'
            f'<span class="badge">{_e(label)}</span></div>'
            '<div class="table-wrap"><table><thead><tr><th>规则</th><th>对象</th><th>测量值 / 阈值</th>'
            '<th>建议 Δx / Δy</th><th>状态与原因</th></tr></thead><tbody><tr>'
            f'<td>{_e(rule)}</td><td>{_e(item.get("object", "—"))}{target_html}</td>'
            f'<td>{_e(_mm(item.get("measured_mm", finding.get("measured_mm"))))} / '
            f'{_e(_mm(item.get("threshold_mm", finding.get("threshold_mm"))))}</td>'
            f'<td>{"<br>".join(displacement)}</td><td>{_e(label)}：{_e(reason)}</td>'
            f'</tr></tbody></table></div>{confirmation_html}</article>'
        )
    return '<div class="manual-suggestions"><h3>建议位移（manual_suggestions）</h3>' + "".join(cards) + '</div>'


def _fix_results_html(result, report, source, source_sha256):
    verification = result["verification"]
    writeback = result["writeback"] or {}
    actions = verification.get("actions", [])
    remaining = verification.get("remaining_violations")
    manual = writeback.get("manual_actions", [])
    suggestions = result.get("manual_suggestions", result.get("plan", {}).get("manual_suggestions", []))
    labels = {"written": "已写回并复检确认", "rolled_back": "回滚", "manual_review": "转人工"}

    def matches(item, finding):
        return (
            item.get("rule_id", finding["rule_id"]) == finding["rule_id"]
            and item.get("source_object", item.get("target", item.get("object"))) == finding["object"]
        )

    def disposition(action, finding):
        rejected = [m for m in manual if m.get("target") == action.get("target")
                    and m.get("action", action.get("action")) == action.get("action")]
        reasons = [m.get("reason", "写回阶段转人工") for m in rejected]
        if rejected:
            state = "manual_review"
        elif action.get("status") == "rolled_back":
            state = "rolled_back"
        elif (action.get("status") == "applied" and writeback.get("output") and remaining is not None
              and not any(matches(v, finding) for v in remaining)):
            state = "written"
            reasons.append("副本已写回，离线复检未再发现本条违规")
        else:
            state = "manual_review"
            if action.get("status") == "applied":
                reasons.append(
                    "未生成写回副本" if not writeback.get("output") else
                    "缺少逐项复检明细，无法确认" if remaining is None else
                    "写回后本条违规仍存在，需人工核对"
                )
        if action.get("reason"):
            reasons.append(action["reason"])
        if not reasons:
            reasons.append("副本已写回，离线复检未再发现本条违规" if state == "written" else
                           "候选变更已回退" if state == "rolled_back" else
                           "缺少写回或逐项复检确认；需人工核对")
        return state, "；".join(reasons)

    groups = {}
    written = 0
    for number, finding in enumerate(report["violations"], 1):
        related = [a for a in actions if matches(a, finding)]
        outcomes = [disposition(a, finding) for a in related]
        if not outcomes:
            reasons = [s.get("reason", "") for s in suggestions if matches(s, finding)]
            outcomes = [("manual_review", "；".join(filter(None, reasons)) or "结果 JSON 未提供本条处置记录，需人工核对")]
        else:
            advice = [s.get("reason", "") for s in suggestions if matches(s, finding)]
            if any(advice):
                outcomes[0] = (outcomes[0][0], outcomes[0][1] + "；人工建议：" + "；".join(filter(None, advice)))
        state = ("manual_review" if any(s == "manual_review" for s, _ in outcomes) else
                 "rolled_back" if any(s == "rolled_back" for s, _ in outcomes) else "written")
        written += state == "written"
        rule, tier = finding["rule_id"], finding.get("tier", "below_recommended")
        groups.setdefault((rule, tier), []).append(
            f'<tr data-fix-status="{state}"><td>#{number}</td><td>{_e(finding["object"])}</td>'
            f'<td><span class="badge {state}">{labels[state]}</span></td>'
            f'<td>{_e("；".join(reason for _, reason in outcomes))}</td></tr>'
        )
    cards = []
    for (rule, tier), rows in sorted(groups.items()):
        label = "低于加工极限" if tier == "below_limit" else "低于推荐"
        cards.append(
            f'<article class="rule-card" data-fix-rule="{_e(rule)}" data-fix-tier="{_e(tier)}">'
            f'<div class="rule-heading"><h3>{_e(RULE_NAMES.get(rule, rule))}</h3>'
            f'<span class="badge {_e(tier)}">{label} · {_e(tier)}</span>'
            f'<span class="rule-total">{len(rows)} 项</span></div><div class="table-wrap"><table>'
            '<thead><tr><th>原违规编号</th><th>对象</th><th>处置状态</th><th>具体原因</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></article>'
        )
    baseline = source_sha256 or writeback.get("source_sha256_before")
    current = hashlib.sha256(Path(source).read_bytes()).hexdigest() if Path(source).is_file() else None
    unchanged = "无法确认（缺少修前 SHA-256 或原文件）"
    if baseline and current:
        unchanged = "是" if baseline == current else "否（原文件与修前基准不同）"
    written_actions = sum(
        disposition(a, {"rule_id": a.get("rule_id"), "object": a.get("source_object", a.get("target"))})[0]
        == "written" for a in actions
    )
    before, after = verification.get("violations_before", "未知"), verification.get("violations_after", "未知")
    summary = (
        '<div class="fix-summary"><p class="recheck-result"><strong>离线结果，桌面 DRC 待验证</strong></p>'
        f'<p>修前 → 修后：<strong>{_e(before)} → {_e(after)}</strong> 条 · '
        f'写回项数：<strong>{written_actions}</strong> · 确认消除原违规：{written} 条</p>'
        f'<p>原文件 SHA-256 是否不变：<strong>{_e(unchanged)}</strong></p>'
        f'<small>修前：{_e(baseline or "未提供")}<br>当前：{_e(current or "不可读取")}</small></div>'
    )
    options = ''.join(f'<option value="{state}">{label}</option>' for state, label in labels.items())
    rules = ''.join(f'<option value="{_e(rule)}">{_e(RULE_NAMES.get(rule, rule))}</option>'
                    for rule in sorted({r for r, _ in groups}))
    controls = (
        '<div class="filter-bar"><label>状态 <select data-fix-status-filter><option value="">全部状态</option>'
        + options + '</select></label><label>规则 <select data-fix-rule-filter><option value="">全部规则</option>'
        + rules + '</select></label><label>档位 <select data-fix-tier-filter><option value="">全部档位</option>'
        '<option value="below_limit">below_limit</option><option value="below_recommended">below_recommended</option>'
        '</select></label><span class="filter-count" role="status" aria-live="polite">'
        f'共 {len(report["violations"])} 项</span></div>'
        '<noscript><p class="note">未启用 JavaScript，展示全部修复结果。</p></noscript>'
    )
    note = f'<p class="note">{_e(writeback["note"])}</p>' if writeback.get("note") else ""
    return summary, (
        '<section class="fix-results" id="fix-results"><h2>修复结果</h2>' + note + controls
        + (''.join(cards) or '<p class="ok">原板未发现违规。</p>')
        + _suggestions_html(result, report) + '</section>'
    )


def _written_changes(before, after):
    changes = []
    for kind, collection, fields in (
        ("track", "tracks", ("width",)),
        ("via", "vias", ("hole", "diameter")),
        ("pad", "pads", ("width", "height", "hole")),
        ("text", "texts", ("width", "height")),
    ):
        old, new = getattr(before, collection), getattr(after, collection)
        if len(old) != len(new):
            raise ValueError("修复副本对象数量变化，无法可靠对比写回动作")
        for index, (a, b) in enumerate(zip(old, new, strict=False)):
            a, b = asdict(a), asdict(b)
            if {k: v for k, v in a.items() if k not in fields} != {k: v for k, v in b.items() if k not in fields}:
                raise ValueError("修复副本对象身份或几何位置变化，无法可靠对比写回动作")
            for field in fields:
                x, y = a[field], b[field]
                if x == y or (x is not None and y is not None and math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)):
                    continue
                changes.append((f"{kind}:{index}", field, x, y))
    return changes


def _comparison_svg(board, report, changes, prefix):
    root = ET.fromstring(render_svg(board, report))
    changed = {target.replace(":", "-") for target, _, _, _ in changes}
    for node in root.iter():
        identity = node.get("id")
        if identity in changed:
            node.set("class", node.get("class", "") + " changed-object")
            node.set("data-modified", "true")
        if identity:
            node.set("id", prefix + identity)
        if node.get("aria-labelledby"):
            node.set("aria-labelledby", " ".join(prefix + v for v in node.get("aria-labelledby").split()))
    return ET.tostring(root, encoding="unicode")


def _comparison_html(board, fixed, report, profile, edge, process):
    after = check(fixed, profile=profile, edge=edge, process=process)
    changes = _written_changes(board, fixed)
    before_counts = Counter(v["rule_id"] for v in report["violations"])
    after_counts = Counter(v["rule_id"] for v in after["violations"])
    rows = []
    for rule in sorted(before_counts.keys() | after_counts.keys()):
        a, b = before_counts[rule], after_counts[rule]
        rows.append(
            f'<tr data-rule="{_e(rule)}" data-before="{a}" data-after="{b}">'
            f"<td>{_e(RULE_NAMES.get(rule, rule))}<br><small>{_e(rule)}</small></td>"
            f"<td>{a}</td><td>{b}</td><td>{b - a:+d}</td></tr>"
        )
    a, b = len(report["violations"]), len(after["violations"])
    rows.append(
        f'<tr data-rule="total" data-before="{a}" data-after="{b}">'
        f"<th>合计</th><td>{a}</td><td>{b}</td><td>{b - a:+d}</td></tr>"
    )
    actions = "".join(
        f'<tr data-target="{_e(target)}" data-field="{_e(field)}">'
        f"<td>{_e(target)}</td><td>{_e(field)}</td>"
        f"<td>{_e(_mm(x))} → {_e(_mm(y))}</td></tr>"
        for target, field, x, y in changes
    )
    errors = sum(v.get("severity") == "error" for v in after["violations"])
    return (
        '<section id="fix-comparison"><h2>修复前后对比</h2>'
        "<p>以下数量来自原板与写回副本的独立规则检查；尺寸变化来自两份实际数据，非内存试算。</p>"
        '<div class="table-wrap"><table class="comparison-counts"><thead><tr><th>规则</th>'
        "<th>修复前</th><th>修复后</th><th>变化</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div><h3>已写回动作（尺寸字段）</h3>"
        + (
            '<div class="table-wrap"><table class="written-actions"><thead><tr><th>对象</th>'
            "<th>字段</th><th>前值 → 后值（mm）</th></tr></thead><tbody>" + actions + "</tbody></table></div>"
            if changes
            else "<p>未检测到已写回的尺寸变化。</p>"
        )
        + f'<p class="recheck-result">复检结果：剩余 {b} 条违规，其中错误 {errors} 条；'
        f"{'未发现违规' if not b else '仍有违规，需继续复核'}。"
        f"配置：{_e(after['profile'])} / {_e(after['edge'])} / {_e(process)}。</p>"
        '<p class="note">橙色光晕高亮修改对象；前后图分别显示各自违规。手机可上下浏览。</p>'
        '<div class="comparison-drawings"><figure><figcaption>修复前</figcaption><div class="drawing">'
        + _comparison_svg(board, report, changes, "before-")
        + '</div></figure><figure><figcaption>修复后</figcaption><div class="drawing">'
        + _comparison_svg(fixed, after, changes, "after-")
        + "</div></figure></div></section>"
    )


def _try_version_diff(source, fixed):
    """Return the two demo revisions for a try report, if this is one."""
    source_path = Path(source)
    if fixed is not None and not isinstance(fixed, Board):
        fixed_path = Path(fixed)
        if (source_path.stem, fixed_path.stem) == ("demo", "demo_fixed"):
            return source_path, fixed_path
    if fixed is None and source_path.stem == "demo_fixed":
        original = source_path.with_name(f"demo{source_path.suffix}")
        if original.exists():
            return original, source_path
    return None


def _version_diff_html(diff_report):
    counts = diff_report["counts"]
    rows = []
    for rule, summary in diff_report["by_rule"].items():
        rows.append(
            f'<tr data-rule="{_e(rule)}"><td>{_e(RULE_NAMES.get(rule, rule))}'
            f'<br><small>{_e(rule)}</small></td><td>{summary["resolved"]}</td>'
            f'<td>{summary["added"]}</td><td>{summary["persisting"]}</td></tr>'
        )
    if not rows:
        rows.append('<tr><td>无</td><td>0</td><td>0</td><td>0</td></tr>')
    return (
        '<section id="version-diff"><h2>版本对比</h2>'
        '<div class="hero-metrics version-diff-metrics">'
        f'<div class="metric"><span>已解决</span><strong>{counts["resolved"]}</strong></div>'
        f'<div class="metric"><span>新增</span><strong>{counts["added"]}</strong></div>'
        f'<div class="metric"><span>仍存在</span><strong>{counts["persisting"]}</strong></div></div>'
        '<div class="table-wrap"><table><thead><tr><th>规则</th><th>已解决</th>'
        '<th>新增</th><th>仍存在</th></tr></thead><tbody>'
        + "".join(rows)
        + '</tbody></table></div></section>'
    )


def create_report(
    board: Board,
    source,
    output,
    profile=None,
    edge="cnc",
    agent=False,
    process="standard",
    max_auto_fix=None,
    fixed=None,
    fix_result=None,
    source_sha256=None,
    profile_compare=None,
):
    """Write one responsive Chinese HTML file with embedded CSS and SVG."""
    fixed, fix_result = _fix_result_input(fixed, fix_result)
    if fix_result is not None:
        fix_result = _read_fix_result(fix_result)
        profile = profile or fix_result.get("profile")
    report = check(board, profile=profile, edge=edge, process=process, heuristics=True)
    from dfm_agent.profile_hint import attach
    from dfm_agent.profile_hint import html as profile_hint_html

    attach(board, report, project=source, profile=profile, compare=profile_compare, edge=edge, heuristics=True)
    hint_html = profile_hint_html(report["profile_hint"]) if "profile_hint" in report else ""
    if "coverage" not in report:
        report["coverage"] = coverage_status(board, report, heuristics=True)
    fixed_board = (fixed if isinstance(fixed, Board) else _load_fixed([board], fixed)[0]) if fixed is not None else None
    comparison = _comparison_html(board, fixed_board, report, profile, edge, process) if fixed_board is not None else ""
    version_paths = _try_version_diff(source, fixed)
    version_diff_html = ""
    if version_paths is not None:
        from dfm_agent.diff import compare as compare_versions
        from dfm_agent.diff import render as render_diff

        diff_report = compare_versions(*version_paths)
        version_diff_html = _version_diff_html(diff_report)
        output_path = Path(output)
        (output_path.parent / "diff.json").write_text(render_diff(diff_report, "json"), encoding="utf-8")
        (output_path.parent / "diff.md").write_text(render_diff(diff_report, "md"), encoding="utf-8")
    result_summary, results_html = "", ""
    if fix_result is None:
        fix_plan = plan(board, profile=profile, edge=edge, process=process, max_auto_actions=max_auto_fix, _report=report)
        trial_board, verification = apply_plan(
            board, fix_plan, profile=profile, edge=edge, process=process, max_auto_actions=max_auto_fix, _report=report
        )
        plan_html = '<section><h2>修复计划</h2>' + _fix_html(fix_plan, verification) + '</section>'
    else:
        result_summary, results_html = _fix_results_html(fix_result, report, source, source_sha256)
        plan_html = ""
    bom = _bom_result(source)
    count = len(report["violations"])
    error_count = sum(v.get("severity") == "error" for v in report["violations"])
    source_path = Path(source)
    source_label = source_path.name if source_path.exists() else str(source)
    named_layers = ", ".join(map(str, board.layers)) if board.layers else "未记录"
    overview = (
        f"<dl><div><dt>板框尺寸</dt><dd>{_e(_board_dimensions(board))}</dd></div>"
        f"<div><dt>铜层</dt><dd>{report['layers']} 层（{_e(named_layers)}）</dd></div>"
        f"<div><dt>走线对象</dt><dd>{len(board.tracks)}</dd></div>"
        f"<div><dt>焊盘</dt><dd>{len(board.pads)}</dd></div>"
        f"<div><dt>过孔</dt><dd>{len(board.vias)}</dd></div>"
        f"<div><dt>违规</dt><dd>{count} 项，其中错误 {error_count} 项</dd></div>"
        f"<div><dt>检查配置</dt><dd>{_e(report['profile'])} / {_e(report['edge'])}</dd></div>"
        f"<div><dt>工艺档</dt><dd>{_e(process)} · {_e(report['copper'])}</dd></div></dl>"
    )
    if bom is None:
        bom_html = "<p>未找到可用 BOM 数据或本地库存快照，未执行 BOM 检查。</p>"
    else:
        bom_html = (
            f"<p>检查 {len(bom.get('violations', []))} 项 BOM 提示；快照：{_e(bom.get('snapshot', '本地快照'))}。"
            f"{'该快照为样例数据，不代表实时库存。' if bom.get('is_sample') else ''}</p>"
        )
    agent_html = ""
    if agent:
        agent_html = (
            f"<section><h2>Agent 中文解读</h2><pre>{_e(_agent_text(board, source, profile, edge))}</pre></section>"
        )
    svg = render_svg(board, report)
    heuristics_html = _heuristics_html(report)
    project = getattr(board, "pcb_name", None) or source_path.stem or "PCB"
    title = f"DFM 检查报告 · {project}"
    guide_board = fixed_board if fixed_board is not None else trial_board if fix_result is None else None
    remaining = (
        check(guide_board, profile=profile, edge=edge, process=process)["violations"] if guide_board is not None
        else fix_result["verification"].get("remaining_violations")
    )
    guide_html = _manual_guide_html(
        guide_board, remaining, (fix_result["verification"] if fix_result is not None else verification)["actions"], report
    )
    after_count = (
        fix_result["verification"]["violations_after"] if fix_result is not None else
        len(remaining)
    )
    before_count = fix_result["verification"]["violations_before"] if fix_result is not None else count
    # This is a remediation metric, not an invented manufacturing yield.
    pass_rate = max(0, round((before_count - after_count) / before_count * 100)) if before_count else 100
    mode = "写回副本复检" if fixed_board is not None else "内存试算 · 未写回工程"
    if fix_result is not None:
        mode = "fix --apply 离线复检结果"
    tiers = Counter(v.get("tier", "below_recommended") for v in report["violations"])
    tier_metrics = (
        '<div class="tier-metrics" aria-label="原板阈值等级统计">'
        f'<div class="tier-metric below_limit" data-tier-count="below_limit">'
        f'<span>低于加工极限</span> <strong>{tiers["below_limit"]}</strong><small>红色 · 优先处理</small></div>'
        f'<div class="tier-metric below_recommended" data-tier-count="below_recommended">'
        f'<span>低于推荐</span> <strong>{tiers["below_recommended"]}</strong>'
        '<small>黄色 · 未低于极限或极限未收录</small></div></div>'
    )
    hero = tier_metrics + (
        '<div class="hero-metrics"><div class="metric"><span>修复前违规</span>'
        f'<strong>{before_count:02d}</strong><small>{error_count} 项错误需要优先处理</small></div>'
        '<span class="metric-arrow" aria-hidden="true">→</span><div class="metric">'
        f'<span>修复后违规</span><strong>{after_count:02d}</strong><small>{mode}</small></div>'
        f'<div class="ring" style="--progress:{pass_rate}%" role="img" aria-label="整改通过率 {pass_rate}%">'
        f'<div><strong>{pass_rate}%</strong><span>整改通过率</span></div></div></div>'
        '<p class="rate-note">整改通过率 = 违规净减少数 ÷ 修复前违规数；无违规时记为 100%。不代表制造良率。</p>'
    )
    if not comparison and fix_result is None:
        comparison = (
            '<section id="fix-comparison"><h2>修复前后对比</h2><p class="muted">内存副本试算，工程文件未写回。</p>'
            f'<div class="trial-comparison"><span>原板 <b>{count}</b> 项</span><span aria-hidden="true">→</span>'
            f'<span>试算后 <b>{after_count}</b> 项</span></div></section>'
        )
    document = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title><style>

:root{{color-scheme:light dark;--ink:#20252e;--muted:#626b79;--line:#e1e5eb;--accent:#176b57;--soft:#f6f8fa;--surface:#fff;--canvas:#f0f3f6;--warn:#9a5700;--bad:#bd3343;--blue:#355ec5}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--canvas);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif}}main{{max-width:1280px;margin:auto;padding:28px 36px}}header,section{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:28px;margin-bottom:20px}}header{{border-top:3px solid var(--accent)}}h1{{font-size:30px;letter-spacing:-.8px;line-height:1.3;margin:0 0 10px}}h2{{font-size:18px;margin:0 0 16px;letter-spacing:-.3px}}h3{{font-size:14px;margin:0}}.muted,.note,small{{color:var(--muted)}}p{{max-width:85ch}}a{{color:var(--blue);text-underline-offset:3px}}a:hover{{text-decoration-thickness:2px}}:focus-visible{{outline:3px solid var(--blue);outline-offset:4px}}dl{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px;margin:24px 0 0;border-top:1px solid var(--line);padding-top:20px}}dt{{font-size:12px;color:var(--muted)}}dd{{margin:4px 0 0;font-weight:600;font-size:13px}}.hero-metrics{{display:flex;align-items:center;gap:40px;padding:26px 0 10px}}.metric{{display:grid;gap:2px}}.metric>span{{color:var(--muted)}}.metric strong{{font-size:64px;font-weight:650;line-height:1.2;letter-spacing:-3px;font-variant-numeric:tabular-nums}}.metric:nth-of-type(2) strong{{color:var(--accent)}}.metric-arrow{{color:var(--muted);font-size:28px}}.ring{{width:134px;height:134px;margin-left:auto;border-radius:50%;background:conic-gradient(var(--accent) var(--progress),var(--line) 0);padding:9px;flex-shrink:0}}.ring>div{{border-radius:50%;background:var(--surface);height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center}}.ring strong{{font-size:30px;line-height:1.3}}.ring span,.rate-note{{font-size:11px;color:var(--muted)}}.rate-note{{margin:8px 0 0}}.drawing{{overflow:auto;border:1px solid var(--line);border-radius:8px;background:#fff;background-image:radial-gradient(#cbd4dd 0.65px,transparent 0.65px);background-size:16px 16px;padding:20px}}.drawing svg{{display:block;width:100%;height:auto;max-height:470px;min-width:320px}}.comparison-drawings{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:20px}}.comparison-drawings figure{{margin:0;min-width:0}}.comparison-drawings figcaption{{font-weight:600;margin-bottom:8px}}.comparison-drawings svg{{min-width:0}}.changed-object{{filter:drop-shadow(0 0 2px #ff8c00) drop-shadow(0 0 2px #ff8c00)}}.comparison-counts,.written-actions{{min-width:360px}}.filter-bar{{display:flex;align-items:center;justify-content:space-between;gap:16px;border-bottom:1px solid var(--line);padding:0 0 20px;margin-bottom:20px}}.filter-bar label{{font-weight:600}}select{{font:inherit;background:var(--surface);color:var(--ink);border:1px solid var(--line);border-radius:6px;margin-left:10px;padding:8px 30px 8px 12px}}.filter-count,.rule-total{{font-size:12px;color:var(--muted)}}.rule-card{{border:1px solid var(--line);border-radius:8px;overflow:hidden;margin:14px 0}}.rule-heading{{display:flex;align-items:center;gap:12px;padding:14px 16px;background:var(--soft)}}.rule-total{{margin-left:auto}}.badge{{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:600;border-radius:5px;padding:2px 8px;color:var(--blue);background:color-mix(in srgb,var(--blue) 9%,var(--surface))}}.badge.error{{color:var(--bad);background:color-mix(in srgb,var(--bad) 9%,var(--surface))}}.badge.warning{{color:var(--warn);background:color-mix(in srgb,var(--warn) 9%,var(--surface))}}.badge span{{font-weight:800}}.table-wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;min-width:700px;font-size:13px}}th,td{{text-align:left;vertical-align:top;padding:12px 16px;border-bottom:1px solid var(--line)}}th{{background:var(--soft);font-weight:500;color:var(--muted);white-space:nowrap}}td small{{display:block;font-size:11px}}.rule-card tr:last-child td{{border-bottom:0}}.ok{{color:var(--accent);font-weight:600}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--soft);padding:18px;border-radius:8px;font:inherit}}.note{{font-size:12px}}.manual-suggestions{{margin-top:24px;border-left:3px solid var(--warn);padding:16px 20px;background:var(--soft)}}.manual-suggestions li{{padding:5px 0}}summary{{cursor:pointer;font-size:16px;font-weight:600}}summary span{{font-size:12px;font-weight:400;margin-left:16px}}.sources table{{margin-top:20px}}.trial-comparison{{display:flex;gap:36px;align-items:center}}.trial-comparison b{{font-size:30px}}.recheck-result{{padding:14px 16px;border-left:3px solid var(--accent);background:var(--soft)}}footer{{color:var(--muted);font-size:12px;padding:8px 0 24px}}.pcb-report{{padding:20px}}.pcb-report>h2{{margin-bottom:24px}}[hidden]{{display:none!important}}
@media(prefers-color-scheme:dark){{:root{{--ink:#e2e7ef;--muted:#a3adba;--line:#343d49;--accent:#6ed6b6;--soft:#222a35;--surface:#1b222c;--canvas:#141a22;--warn:#f2bd67;--bad:#ff9099;--blue:#9db8ff}}.drawing{{background-color:#fff;color:#20252e}}}}
@media(max-width:700px){{main{{padding:12px}}header,section{{padding:20px 16px}}h1{{font-size:24px}}dl{{grid-template-columns:repeat(2,minmax(0,1fr))}}.hero-metrics{{gap:18px;flex-wrap:wrap}}.metric strong{{font-size:48px}}.metric small{{max-width:125px}}.ring{{width:110px;height:110px;margin-left:0}}.ring strong{{font-size:24px}}.comparison-drawings{{grid-template-columns:1fr}}.filter-bar{{align-items:flex-start;flex-direction:column}}summary span{{display:block;margin-left:18px}}.rule-heading{{gap:8px;padding:12px}}.drawing{{padding:8px}}}}

.tier-metrics{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:24px}}.tier-metric{{border:1px solid currentColor;border-radius:8px;padding:14px 18px;background:var(--soft)}}.tier-metric strong{{font-size:32px;font-variant-numeric:tabular-nums}}.tier-metric small{{display:block;color:inherit}}.below_limit{{color:var(--bad)}}.below_recommended{{color:var(--warn)}}.tier-filters{{display:flex;flex-wrap:wrap;gap:8px}}.tier-filters button{{min-height:44px;padding:8px 14px;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:6px;cursor:pointer}}.tier-filters button[aria-pressed="true"]{{background:var(--ink);color:var(--surface)}}.filter-bar{{flex-wrap:wrap}}.badge.below_limit{{color:var(--bad);background:color-mix(in srgb,var(--bad) 9%,var(--surface))}}.badge.below_recommended{{color:var(--warn);background:color-mix(in srgb,var(--warn) 9%,var(--surface))}}.findings td{{overflow-wrap:anywhere}}.finding-evidence{{min-width:220px}}.findings tr:target{{outline:2px solid var(--blue);outline-offset:-2px}}
@media(max-width:700px){{.tier-metrics{{gap:10px}}.tier-metric{{padding:12px}}.tier-metric strong{{display:block}}.findings table,.findings tbody,.findings tr,.findings td{{display:block;min-width:0;width:100%}}.findings thead{{display:none}}.findings tr{{padding:10px 0;border-bottom:1px solid var(--line)}}.findings td{{display:grid;grid-template-columns:6em minmax(0,1fr);gap:8px;padding:6px 12px;border:0}}.findings td::before{{content:attr(data-label);color:var(--muted)}}.finding-evidence>div,.finding-evidence>small,.findings td>small{{grid-column:2}}.findings .badge{{justify-self:start}}.rule-heading{{flex-wrap:wrap}}.filter-bar select{{max-width:100%;margin-left:0}}.pcb-report{{padding:12px}}}}
@media print{{:root{{color-scheme:light;--ink:#000;--muted:#444;--line:#ccc;--accent:#176b57;--soft:#f6f8fa;--surface:#fff;--canvas:#fff;--blue:#234f9e;--warn:#805000;--bad:#a12222}}body{{background:#fff;font-size:10pt}}main{{max-width:none;padding:0}}header,section{{box-shadow:none;padding:16px;border-radius:0}}.filter-bar,noscript{{display:none}}.rule-card,figure,tr{{break-inside:avoid}}.rule-card[hidden]{{display:block!important}}.findings tr[hidden]{{display:table-row!important}}.table-wrap,.drawing{{overflow:visible}}table{{min-width:0}}th,td{{padding:6px;overflow-wrap:anywhere}}.drawing svg{{min-width:0;max-height:300px}}details:not([open])>*:not(summary){{display:block}}a{{color:inherit}}.ring{{print-color-adjust:exact}}.comparison-drawings{{grid-template-columns:1fr 1fr}}}}
.fix-summary{{overflow-wrap:anywhere}}.badge.written{{color:var(--accent)}}.badge.rolled_back{{color:var(--bad)}}.badge.manual_review{{color:var(--warn)}}.fix-results td:last-child{{overflow-wrap:anywhere;min-width:250px}}
@media print{{.fix-results tr[hidden]{{display:table-row!important}}}}
.manual-guide .guide-content{{padding:16px;overflow-wrap:anywhere}}.manual-guide li{{padding:5px 0}}
</style></head><body><main><header><h1>{_e(title)}</h1><p class="muted">来源：{_e(source_label)} · 单位：mm · 规则检查为确定性结果</p>{_coverage_html(report["coverage"])}{result_summary}{hero}{overview}</header>
{results_html}
{hint_html}
<section><h2>板图与违规编号</h2><p class="muted">板图中的编号可跳转到下方同号违规记录；板图来自现有解析模型。孔间距连线连接两孔中心，标注值为孔壁间距；孔到板边连线连接孔中心与最近板边点。</p><div class="drawing">{svg}</div></section>
<section class="findings"><h2>违规清单（{count}）</h2>{_violations_html(report)}</section>
{heuristics_html}
{plan_html}
{comparison}
{version_diff_html}
{guide_html}
<section><h2>BOM 检查摘要</h2>{bom_html}</section>{agent_html}{_sources_html(report)}
<footer>由 dfm-agent 本地生成。检查结论受输入几何与规则覆盖范围限制，不等同于原生 DRC 或制造验收。</footer></main><script type="text/javascript">
document.querySelectorAll('.findings').forEach(function(section) {{
  var select = section.querySelector('[data-rule-filter]');
  var buttons = section.querySelectorAll('[data-tier-filter]');
  var tier = '';
  function update() {{
    var count = 0;
    section.querySelectorAll('[data-finding-rule]').forEach(function(card) {{
      var visible = 0;
      card.querySelectorAll('tbody tr[data-tier]').forEach(function(row) {{
        row.hidden = Boolean((select.value && card.dataset.findingRule !== select.value) ||
          (tier && row.dataset.tier !== tier));
        if (!row.hidden) visible++;
      }});
      card.hidden = visible === 0;
      card.querySelector('.rule-total').textContent = visible + ' 项';
      count += visible;
    }});
    section.querySelector('.filter-count').textContent = '显示 ' + count + ' 项';
  }}
  select.addEventListener('change', update);
  buttons.forEach(function(button) {{
    button.addEventListener('click', function() {{
      tier = button.dataset.tierFilter;
      buttons.forEach(function(other) {{
        other.setAttribute('aria-pressed', String(other === button));
      }});
      update();
    }});
  }});
}});
document.querySelectorAll('.fix-results').forEach(function(section) {{
  var status = section.querySelector('[data-fix-status-filter]');
  var rule = section.querySelector('[data-fix-rule-filter]');
  var tier = section.querySelector('[data-fix-tier-filter]');
  function update() {{
    var count = 0;
    section.querySelectorAll('[data-fix-rule]').forEach(function(card) {{
      var visible = 0;
      card.querySelectorAll('[data-fix-status]').forEach(function(row) {{
        row.hidden = Boolean((status.value && row.dataset.fixStatus !== status.value) ||
          (rule.value && card.dataset.fixRule !== rule.value) ||
          (tier.value && card.dataset.fixTier !== tier.value));
        if (!row.hidden) visible++;
      }});
      card.hidden = visible === 0;
      card.querySelector('.rule-total').textContent = visible + ' 项';
      count += visible;
    }});
    section.querySelector('.filter-count').textContent = '显示 ' + count + ' 项';
  }}
  [status, rule, tier].forEach(function(select) {{ select.addEventListener('change', update); }});
}});
</script></body></html>"""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    return output


def create_multi_report(
    boards, source, output, profile=None, edge="cnc", agent=False, process="standard", max_auto_fix=None, fixed=None,
    fix_result=None, source_sha256=None, profile_compare=None,
):
    """Write one HTML report with a distinct, complete section for every PCB."""
    if not boards:
        raise ValueError("工程没有可报告的 PCB")
    fixed, fix_result = _fix_result_input(fixed, fix_result)
    if len(boards) == 1:
        return create_report(
            boards[0], source, output, profile, edge, agent, process, max_auto_fix, fixed, fix_result, source_sha256, profile_compare
        )
    coverage = aggregate_coverage(
        check(b, profile=profile, edge=edge, process=process, heuristics=True)["coverage"] for b in boards
    )
    results = [None] * len(boards)
    if fix_result is not None:
        if isinstance(fix_result, (str, Path)):
            fix_result = json.loads(Path(fix_result).read_text(encoding="utf-8"))
        for index, board in enumerate(boards):
            name = getattr(board, "pcb_name", None) or "PCB"
            if sum((getattr(b, "pcb_name", None) or "PCB") == name for b in boards) > 1:
                name = f"{name} ({getattr(board, 'pcb_index', index + 1)})"
            choices = [p["check"] for p in fix_result.get("pcbs", []) if p.get("name") == name]
            if len(choices) != 1:
                raise ValueError("修复结果 PCB 无法唯一匹配原板")
            results[index] = choices[0]
    fixed_boards = _load_fixed(boards, fixed) if fixed is not None else [None] * len(boards)
    with TemporaryDirectory(prefix="dfm-agent-multi-report-") as temp:
        paths = []
        for index, board in enumerate(boards):
            paths.append(
                create_report(
                    board,
                    source,
                    Path(temp) / f"pcb-{index}.html",
                    profile,
                    edge,
                    agent,
                    process,
                    max_auto_fix,
                    fixed_boards[index],
                    results[index],
                    source_sha256,
                    profile_compare,
                )
            )
        documents = [path.read_text(encoding="utf-8") for path in paths]
    first = documents[0]
    main_match = re.search(r"<main>(.*?)</main>", first, re.S)
    if not main_match:
        raise ValueError("无法组装多 PCB HTML 报告")
    source_name = Path(source).name
    body = []
    for index, (board, document) in enumerate(zip(boards, documents, strict=False), 1):
        match = re.search(r"<main>(.*?)</main>", document, re.S)
        content = match.group(1)
        content = re.sub(r"^<header><h1>.*?</h1>", "<section><h3>PCB 概览</h3>", content, count=1, flags=re.S)
        content = content.replace("</header>", "</section>", 1)
        content = re.sub(r"<footer>.*?</footer>$", "", content, count=1, flags=re.S)
        prefix = f"pcb-{index}-"
        content = re.sub(r'\bid="([^"]+)"', lambda m, prefix=prefix: f'id="{prefix}{m[1]}"', content)
        content = re.sub(r'\bhref="#([^"]+)"', lambda m, prefix=prefix: f'href="#{prefix}{m[1]}"', content)
        content = re.sub(
            r'aria-labelledby="([^"]+)"',
            lambda m, prefix=prefix: 'aria-labelledby="' + " ".join(prefix + v for v in m[1].split()) + '"',
            content,
        )
        name = getattr(board, "pcb_name", None) or "PCB"
        if sum((getattr(item, "pcb_name", None) or "PCB") == name for item in boards) > 1:
            name = f"{name} ({getattr(board, 'pcb_index', index)})"
        body.append(f'<section class="pcb-report"><h2>PCB：{_e(name)}</h2>{content}</section>')
    document = re.sub(
        r"<main>.*?</main>",
        lambda _: (
            f"<main><header><h1>DFM 检查报告 · {_e(source_name)}</h1>"
            f'<p class="muted">来源：{_e(source_name)} · 共 {len(boards)} 块 PCB；以下按板分节显示。</p>{_coverage_html(coverage)}</header>'
            + "".join(body)
            + "</main>"
        ),
        first,
        count=1,
        flags=re.S,
    )
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8")
    return target
