"""Compare DFM findings between two project revisions."""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict, deque
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from dfm_agent.models import Board
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check

_INDEX_OBJECT_ID = re.compile(
    r"(?:(?:track|via|pad|text|polygon|copper_polygon|fill|teardrop|pour):\d+)"
    r"(?:/(?:track|via|pad|text|polygon|copper_polygon|fill|teardrop|pour):\d+)*"
)


def _pcb_label(board):
    return getattr(board, "pcb_name", None) or "PCB"


def _object_parts(finding):
    return [part for part in re.split(r"[/|]", str(finding.get("object", "unknown"))) if part]


def _layer_for(board, name):
    match = re.fullmatch(r"(track|via|pad|text|polygon|copper_polygon):(\d+)", name)
    if not match:
        return None
    kind, raw_index = match.groups()
    index = int(raw_index)
    attributes = {
        "track": "tracks",
        "via": "vias",
        "pad": "pads",
        "text": "texts",
        "polygon": "copper_polygons",
        "copper_polygon": "copper_polygons",
    }
    attribute = attributes[kind]
    objects = getattr(board, attribute, [])
    if index >= len(objects):
        return None
    return getattr(objects[index], "layer", None)


def _fingerprint(board, finding):
    parts = _object_parts(finding)
    object_type = "/".join(part.split(":", 1)[0] for part in parts) or "unknown"
    layer = None
    for part in parts:
        layer = _layer_for(board, part)
        if layer is not None:
            break
    location = finding.get("location")
    if isinstance(location, (list, tuple)) and len(location) >= 2:
        try:
            point = tuple(
                float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                for value in location[:2]
            )
        except (InvalidOperation, TypeError, ValueError):
            point = None
    else:
        point = None
    return finding.get("rule_id"), layer, object_type, point


def _match_key(board, finding):
    rule_id = finding.get("rule_id")
    native_id = finding.get("native_id", finding.get("object_id"))
    if native_id is not None and str(native_id) and not _INDEX_OBJECT_ID.fullmatch(str(native_id)):
        return "native", rule_id, str(native_id)
    return "geometry", *_fingerprint(board, finding)


def _checked_projects(old_path, new_path, pcb=None):
    results = []
    for path in (old_path, new_path):
        if str(path).lower().endswith(".json"):
            board = Board.from_json(path)
            if pcb not in (None, "1", getattr(board, "pcb_name", None)):
                raise ValueError(f"Board JSON 只有一块板，找不到 PCB“{pcb}”")
            boards = [board]
        else:
            boards = parse_all(path, pcb)
        counts = defaultdict(int)
        for board in boards:
            counts[_pcb_label(board)] += 1
        projects = {}
        for board in boards:
            name = _pcb_label(board)
            if counts[name] > 1:
                name = f"{name} ({getattr(board, 'pcb_index', '?')})"
            projects[name] = (board, check(board, profile="auto"))
        results.append(projects)
    return results


def _record(board_name, key, finding):
    return {"pcb": board_name, "match_key": list(key), **finding}


def compare(old_path, new_path, pcb=None):
    """Return added, resolved and persistent findings for two projects."""
    old_projects, new_projects = _checked_projects(old_path, new_path, pcb)
    all_names = sorted(set(old_projects) | set(new_projects))
    old_findings = []
    new_findings = []
    for name in all_names:
        if name in old_projects:
            board, report = old_projects[name]
            old_findings.extend((name, board, item) for item in report["violations"])
        if name in new_projects:
            board, report = new_projects[name]
            new_findings.extend((name, board, item) for item in report["violations"])

    old_index = defaultdict(deque)
    for name, board, finding in old_findings:
        old_index[(name, *_match_key(board, finding))].append((board, finding))

    added, resolved, persisting = [], [], []
    matched_old = set()
    for name, board, finding in new_findings:
        key = (name, *_match_key(board, finding))
        bucket = old_index[key]
        if not bucket:
            added.append(_record(name, key[1:], finding))
            continue
        _, old_finding = bucket.popleft()
        matched_old.add(id(old_finding))
        item = _record(name, key[1:], finding)
        item["before_measured_mm"] = old_finding.get("measured_mm")
        item["after_measured_mm"] = finding.get("measured_mm")
        before = old_finding.get("measured_mm")
        after = finding.get("measured_mm")
        has_measurements = isinstance(before, (int, float)) and isinstance(after, (int, float))
        item["measured_change_mm"] = round(after - before, 6) if has_measurements else None
        persisting.append(item)

    for name, board, finding in old_findings:
        if id(finding) not in matched_old:
            key = (name, *_match_key(board, finding))
            resolved.append(_record(name, key[1:], finding))

    by_rule = {}
    rule_ids = {item.get("rule_id", "unknown") for group in (added, resolved, persisting) for item in group}
    for rule_id in sorted(rule_ids):
        by_rule[rule_id] = {
            "added": sum(item.get("rule_id") == rule_id for item in added),
            "resolved": sum(item.get("rule_id") == rule_id for item in resolved),
            "persisting": sum(item.get("rule_id") == rule_id for item in persisting),
        }
    return {
        "old_project": str(old_path),
        "new_project": str(new_path),
        "units": "mm",
        "counts": {"added": len(added), "resolved": len(resolved), "persisting": len(persisting)},
        "added": added,
        "resolved": resolved,
        "persisting": persisting,
        "by_rule": by_rule,
    }


def _markdown(report):
    labels = (("added", "新增"), ("resolved", "已解决"), ("persisting", "仍存在"))
    lines = [
        "# DFM 版本对比",
        "",
        f"旧工程：`{report['old_project']}`  ",
        f"新工程：`{report['new_project']}`  ",
        (
            f"数量：新增 {report['counts']['added']}，已解决 {report['counts']['resolved']}，"
            f"仍存在 {report['counts']['persisting']}"
        ),
    ]
    for key, label in labels:
        lines.extend(("", f"## {label}（{report['counts'][key]}）"))
        if not report[key]:
            lines.append("无")
        for item in report[key]:
            line = f"- {item.get('pcb', 'PCB')} / `{item.get('rule_id')}` / {item.get('object')}"
            if key == "persisting":
                line += (
                    f"：{item.get('before_measured_mm')} → {item.get('after_measured_mm')} mm"
                    f"（变化 {item.get('measured_change_mm')} mm）"
                )
            elif item.get("measured_mm") is not None:
                line += f"：{item['measured_mm']} mm"
            lines.append(line)
    lines.extend(("", "## 按规则汇总", "", "| 规则 | 新增 | 已解决 | 仍存在 |", "| --- | ---: | ---: | ---: |"))
    lines.extend(
        f"| {rule} | {counts['added']} | {counts['resolved']} | {counts['persisting']} |"
        for rule, counts in report["by_rule"].items()
    )
    if not report["by_rule"]:
        lines.append("| 无 | 0 | 0 | 0 |")
    return "\n".join(lines) + "\n"


def _html(report):
    labels = (("added", "新增"), ("resolved", "已解决"), ("persisting", "仍存在"))

    def esc(value):
        return html.escape(str(value))

    chunks = [
        "<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\"><title>DFM 版本对比</title>",
        "<style>body{font:15px system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem}"
        "table{border-collapse:collapse;width:100%}"
        "th,td{border:1px solid #ccc;padding:.45rem;text-align:left}"
        "code{overflow-wrap:anywhere}</style>",
        "<h1>DFM 版本对比</h1>",
        f"<p>旧工程：<code>{esc(report['old_project'])}</code><br>新工程：<code>{esc(report['new_project'])}</code></p>",
        (
            f"<p>新增 {report['counts']['added']}，已解决 {report['counts']['resolved']}，"
            f"仍存在 {report['counts']['persisting']}</p>"
        ),
    ]
    for key, label in labels:
        chunks.append(f"<h2>{label}（{report['counts'][key]}）</h2>")
        chunks.append("<ul>")
        for item in report[key]:
            text = f"{item.get('pcb', 'PCB')} / {item.get('rule_id')} / {item.get('object')}"
            if key == "persisting":
                text += (
                    f"：{item.get('before_measured_mm')} → {item.get('after_measured_mm')} mm"
                    f"（变化 {item.get('measured_change_mm')} mm）"
                )
            elif item.get("measured_mm") is not None:
                text += f"：{item['measured_mm']} mm"
            chunks.append(f"<li>{esc(text)}</li>")
        if not report[key]:
            chunks.append("<li>无</li>")
        chunks.append("</ul>")
    chunks.extend(
        (
            "<h2>按规则汇总</h2><table><thead><tr><th>规则</th><th>新增</th>"
            "<th>已解决</th><th>仍存在</th></tr></thead><tbody>"
        )
    )
    for rule, counts in report["by_rule"].items():
        chunks.append(
            f"<tr><td>{esc(rule)}</td><td>{counts['added']}</td><td>{counts['resolved']}</td>"
            f"<td>{counts['persisting']}</td></tr>"
        )
    chunks.append("</tbody></table></html>")
    return "\n".join(chunks) + "\n"


def render(report, output_format="json"):
    if output_format == "json":
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if output_format == "md":
        return _markdown(report)
    if output_format == "html":
        return _html(report)
    raise ValueError(f"不支持的 diff 格式：{output_format}")


def run_diff(old_path, new_path, pcb=None, output_format="md", output=None):
    report = compare(old_path, new_path, pcb)
    rendered = render(report, output_format)
    if output:
        destination = Path(output).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered, encoding="utf-8")
        print(f"DFM 对比报告已写入 {destination}")
    else:
        print(rendered, end="")
    return int(any(item.get("severity") == "error" for item in report["added"]))
