"""Single-file, dependency-free Chinese DFM report generation."""

from __future__ import annotations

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
from dfm_agent.rules.engine import check


def _e(value):
    return escape(str(value), quote=True)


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


def _violations_html(report):
    violations = report["violations"]
    order = {"error": 0, "warning": 1, "info": 2}
    groups = []
    for severity in sorted({v.get("severity", "warning") for v in violations}, key=lambda s: order.get(s, 3)):
        rows = []
        for number, item in enumerate(violations, 1):
            if item.get("severity", "warning") != severity:
                continue
            rule_name = RULE_NAMES.get(item.get("rule_id"), item.get("rule_id", "未知规则"))
            measured = _mm(item.get("measured_mm"))
            threshold = _mm(item.get("threshold_mm"))
            source = item.get("source", "")
            source_html = (
                f'<a href="{_e(source)}" rel="noreferrer">官方来源</a>'
                if str(source).startswith(("https://", "http://"))
                else "未提供来源链接"
            )
            approximation = item.get("approximation")
            detail = f"<small>{_e(approximation)}</small>" if approximation else ""
            rows.append(
                f'<tr id="finding-{number}"><td><a href="#violation-{number}">#{number}</a></td>'
                f"<td>{_e(rule_name)}<br>{detail}</td><td>{_e(item.get('object', '—'))}</td>"
                f"<td>{_e(measured)} / {_e(threshold)}</td><td>{_e(_position(item.get('location')))}</td>"
                f"<td>{source_html}</td></tr>"
            )
        label = {"error": "错误", "warning": "警告", "info": "提示"}.get(severity, severity)
        groups.append(
            f'<h3>{_e(label)}（{len(rows)}）</h3><div class="table-wrap"><table>'
            "<thead><tr><th>编号</th><th>规则</th><th>对象</th><th>测量值 / 阈值</th>"
            f"<th>位置</th><th>来源</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )
    return "".join(groups) if groups else '<p class="ok">未发现违规。</p>'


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
        "<h3>人工处理建议（不自动移动）</h3><ul>"
        + "".join("<li>" + _e(suggestion_text(item)) + "</li>" for item in manual) + "</ul>"
        if manual else ""
    )
    results = verification["actions"]
    if not results:
        return '<p class="ok">没有需要规划的修复项。</p>'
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
):
    """Write one responsive Chinese HTML file with embedded CSS and SVG."""
    report = check(board, profile=profile, edge=edge, process=process, heuristics=True)
    fixed_board = (fixed if isinstance(fixed, Board) else _load_fixed([board], fixed)[0]) if fixed is not None else None
    comparison = _comparison_html(board, fixed_board, report, profile, edge, process) if fixed_board is not None else ""
    fix_plan = plan(board, profile=profile, edge=edge, process=process, max_auto_actions=max_auto_fix, _report=report)
    _, verification = apply_plan(
        board, fix_plan, profile=profile, edge=edge, process=process, max_auto_actions=max_auto_fix, _report=report
    )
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
        f"<div><dt>检查配置</dt><dd>{_e(report['profile'])} / {_e(report['edge'])}</dd></div></dl>"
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
    title = f"DFM 检查报告 · {source_path.stem or 'PCB'}"
    document = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title><style>
:root{{--ink:#17221d;--muted:#58675f;--line:#d9e1dc;--accent:#176b4b;--soft:#f4f7f5;--warn:#fff3d8;--bad:#fde7ed}}
*{{box-sizing:border-box}}body{{margin:0;background:#eef2ef;color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1200px;margin:auto;padding:clamp(14px,3vw,32px)}}header,section{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:clamp(16px,3vw,26px);margin-bottom:18px;box-shadow:0 2px 8px #16251b0a}}
h1{{font-size:clamp(1.5rem,4vw,2.2rem);margin:0 0 4px}}h2{{font-size:1.25rem;margin:0 0 16px}}h3{{font-size:1rem;margin:20px 0 8px;color:var(--accent)}}.muted,.note,small{{color:var(--muted)}}
dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:16px 0 0}}dl div{{background:var(--soft);padding:12px;border-radius:9px}}dt{{font-size:.82rem;color:var(--muted)}}dd{{margin:2px 0 0;font-weight:650}}
.drawing{{overflow:auto;border:1px solid var(--line);border-radius:10px}}.drawing svg{{display:block;width:100%;height:auto;min-width:560px}}
.comparison-drawings{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}.comparison-drawings figure{{margin:0;min-width:0}}.comparison-drawings figcaption{{font-weight:650;margin-bottom:8px}}.comparison-drawings svg{{min-width:0}}.changed-object{{filter:drop-shadow(0 0 2px #ff8c00) drop-shadow(0 0 2px #ff8c00)}}.comparison-counts,.written-actions{{min-width:360px}}
.table-wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;min-width:760px;font-size:.92rem}}th,td{{text-align:left;vertical-align:top;padding:10px;border-bottom:1px solid var(--line)}}th{{background:var(--soft);white-space:nowrap}}td small{{display:block;margin-top:3px}}a{{color:#075f9b}}.ok{{color:var(--accent);font-weight:650}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--soft);padding:14px;border-radius:9px;font:inherit}}.note{{font-size:.9rem}}footer{{text-align:center;color:var(--muted);font-size:.85rem;padding:8px}}
@media(max-width:600px){{body{{font-size:15px}}main{{padding:10px}}header,section{{border-radius:10px;padding:14px}}.comparison-drawings{{grid-template-columns:1fr}}}}
@media print{{body{{background:#fff}}header,section{{box-shadow:none;break-inside:avoid}}}}
</style></head><body><main><header><h1>{_e(title)}</h1><p class="muted">来源：{_e(source_label)} · 单位：mm · 规则检查为确定性结果</p>{overview}</header>
<section><h2>板图与违规编号</h2><p class="muted">板图中的编号可跳转到下方同号违规记录；板图来自现有解析模型。孔间距连线连接两孔中心，标注值为孔壁间距；孔到板边连线连接孔中心与最近板边点。</p><div class="drawing">{svg}</div></section>
<section><h2>违规清单（{count}）</h2>{_violations_html(report)}</section>
{heuristics_html}
<section><h2>修复计划</h2>{_fix_html(fix_plan, verification)}</section>
{comparison}
<section><h2>BOM 检查摘要</h2>{bom_html}</section>{agent_html}
<footer>由 dfm-agent 本地生成。检查结论受输入几何与规则覆盖范围限制，不等同于原生 DRC 或制造验收。</footer></main></body></html>"""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    return output


def create_multi_report(
    boards, source, output, profile=None, edge="cnc", agent=False, process="standard", max_auto_fix=None, fixed=None
):
    """Write one HTML report with a distinct, complete section for every PCB."""
    if not boards:
        raise ValueError("工程没有可报告的 PCB")
    if len(boards) == 1:
        return create_report(boards[0], source, output, profile, edge, agent, process, max_auto_fix, fixed)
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
            f'<p class="muted">来源：{_e(source_name)} · 共 {len(boards)} 块 PCB；以下按板分节显示。</p></header>'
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
