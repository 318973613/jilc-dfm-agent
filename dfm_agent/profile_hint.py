"""Read-only process comparisons, independent of default rule selection."""

import copy
import re
from collections import Counter
from html import escape
from pathlib import Path

from dfm_agent.rules.engine import check

NOTICE = "疑似 FPC：请先核对订单工艺、铜厚、覆盖膜及补强；对照不是修复或制造放行。"


def evidence(board, project=None):
    """Only retained names are available; generic preset stiffener layers prove nothing."""
    candidates = [("pcb_name", getattr(board, "pcb_name", None))]
    if project is not None:
        candidates.append(("project_name", Path(project).name))
    candidates.extend(("layer_name", value) for value in board.layers)
    result = []
    for source, value in candidates:
        if not isinstance(value, str):
            continue
        for keyword in dict.fromkeys(re.findall(
            r"软板|柔性|补强|(?<![a-z])(?:fpc|flex)(?![a-z])", value, re.I
        )):
            result.append(dict(source=source, value=value, keyword=keyword, strength="weak"))
    info = getattr(board, "parser_info", {}) or {}
    count = info.get("unknown_primitives", {}).get("FPC_FILL", 0)
    if count:
        result.append(dict(source="parser_info.unknown_primitives.FPC_FILL", value=count,
                           keyword="FPC_FILL", strength="structural",
                           note="解析器识别到原生类型但未建模其几何，须在编辑器核对"))
    return result


def _indexed(report):
    # Comparisons always use the same PCB and immutable object ordering. This
    # preserves pair identity even when several checks share a rule/object.
    indexed = {}
    occurrences = Counter()
    for finding in report["violations"]:
        key = (finding["rule_id"], finding["object"])
        occurrence = occurrences[key]
        occurrences[key] += 1
        indexed[(*key, occurrence)] = finding
    return indexed


def attach(board, result, *, project=None, profile="auto", compare=None, full=False, **options):
    """Attach advice only; never replace baseline findings or selected options.

    Full rows include both sides of every matched finding, including severity
    changes. Object indexes refer to this exact PCB, not another parsed project.
    """
    signals = evidence(board, project)
    if not compare and (profile not in (None, "auto") or result.get("process") == "fpc" or not signals):
        return result
    original = _indexed(result)
    comparisons = []
    for copper in ("1oz", "0.5oz"):
        trial = check(copy.deepcopy(board), profile=profile, process="fpc", copper=copper, **options)
        current = _indexed(trial)
        rows = []
        counts = Counter()
        for key in dict.fromkeys([*original, *current]):
            before, after = original.get(key), current.get(key)
            status = "added" if before is None else "removed" if after is None else "retained"
            changed = bool(before and after and any(before.get(k) != after.get(k) for k in ("severity", "tier")))
            counts[status] += 1
            counts["severity_changed"] += changed
            sources = []
            for ref in key[1].split("/"):
                kind, _, index = ref.partition(":")
                collection = getattr(board, {"track": "tracks", "via": "vias", "pad": "pads",
                                              "text": "texts"}.get(kind, ""), [])
                if index.isdigit() and int(index) < len(collection):
                    obj = collection[int(index)]
                    sources.append(dict(object=ref, source_id=getattr(obj, "source_id", None),
                                        component=getattr(obj, "component", None),
                                        layer=getattr(obj, "layer", None)))
            rows.append(dict(rule_id=key[0], object=key[1], occurrence=key[2], status=status, source_objects=sources,
                             severity_changed=changed, before=before, after=after))
        entry = dict(process="fpc", copper=copper, total=len(trial["violations"]),
                     removed=counts["removed"], retained=counts["retained"], added=counts["added"],
                     severity_changed=counts["severity_changed"],
                     by_rule=dict(Counter(v["rule_id"] for v in current.values())),
                     added_by_rule=dict(Counter(r["rule_id"] for r in rows if r["status"] == "added")))
        if full or compare:
            entry["rows"] = rows
        comparisons.append(entry)
    result["profile_hint"] = dict(
        notice=NOTICE, evidence=signals, requested=bool(compare),
        pcb=dict(id=getattr(board, "pcb_id", None), name=getattr(board, "pcb_name", None),
                 index=getattr(board, "pcb_index", None)),
        baseline=dict(process=result.get("process"), profile=result.get("profile"), copper=result.get("copper"),
                      total=len(result["violations"])),
        suggested_options=[dict(process="fpc", copper=c) for c in ("1oz", "0.5oz")],
        comparison_scope="同一输入 PCB 的只读复检；不是修复试算后结果；铜厚须按订单确认，不按最少告警选档",
        comparisons=comparisons,
    )
    return result


def text(hint):
    lines = ["profile_hint：" + hint["notice"], f"PCB：{hint['pcb']}", hint["comparison_scope"]]
    for item in hint["evidence"]:
        strength = "弱证据" if item["strength"] == "weak" else "原生图元类型"
        lines.append(f"依据（{strength}）：{item['source']}={item['value']}（{item['keyword']}）"
                     + ("；" + item["note"] if item.get("note") else ""))
    lines.append(f"当前 {hint['baseline']['process']} / {hint['baseline']['copper']}：{hint['baseline']['total']} 条")
    for c in hint["comparisons"]:
        lines.append(f"建议复核 --process fpc --copper {c['copper']}：{c['total']} 条；"
                     f"消失 {c['removed']}，保留 {c['retained']}，新增 {c['added']}，分级变化 {c['severity_changed']}")
        lines += [f"新增 {rule}：{count} 条" for rule, count in c["added_by_rule"].items()]
        if "rows" in c:
            lines.append("规则 | 对象 | 状态 | 原分级 → FPC 分级 | 实测 mm | 原阈值 → FPC 阈值 mm | 原生对象 ID")
            for row in c["rows"]:
                before, after = row["before"] or {}, row["after"] or {}
                source_ids = ", ".join(f"{s['object']}={s['source_id'] or '未保留'}" for s in row["source_objects"])
                lines.append(f"{row['rule_id']} | {row['object']} | {row['status']} | "
                             f"{before.get('tier', '-')} → {after.get('tier', '-')} | "
                             f"{(after or before).get('measured_mm', '-')} | "
                             f"{before.get('threshold_mm', '-')} → {after.get('threshold_mm', '-')} | {source_ids}")
    return "\n".join(lines)


def html(hint):
    return ('<section class="profile-hint"><h2>FPC 工艺对照 · profile_hint</h2><pre>'
            + escape(text(hint)) + '</pre></section>')


def run_guide(args):
    """Scope presentation adapters around the current guide CLI implementation."""
    from unittest.mock import patch

    from dfm_agent import manual_guide

    build = manual_guide.build_guide
    markdown = manual_guide.render_markdown
    render_html = manual_guide.render_html

    def with_hint(board, **kwargs):
        guide = build(board, **kwargs)
        options = {key: kwargs[key] for key in ("profile", "edge", "process", "copper") if key in kwargs}
        report = check(board, **options)
        options.pop("copper", None)
        options.pop("process", None)
        attach(board, report, project=args.project, compare=getattr(args, "profile_compare", None), **options)
        if "profile_hint" in report:
            guide["profile_hint"] = report["profile_hint"]
        return guide

    def with_markdown(guide):
        return markdown(guide) + ("\n```text\n" + text(guide["profile_hint"]) + "\n```\n"
                                  if "profile_hint" in guide else "")

    def with_html(guides):
        content = render_html(guides)
        hints = "".join(html(g["profile_hint"]) for g in guides if "profile_hint" in g)
        return content.replace("</main>", hints + "</main>")

    with (patch.object(manual_guide, "build_guide", with_hint),
          patch.object(manual_guide, "render_markdown", with_markdown),
          patch.object(manual_guide, "render_html", with_html)):
        args.guide_handler(args)
