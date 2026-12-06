"""Offline scalar edits to legacy EPRO archives, restricted to PCB sections."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path

from dfm_agent.fix.quantization import SCALE_MM
from dfm_agent.parser import parse_all
from dfm_agent.parser.archive import MAX_MEMBER, MAX_TOTAL, _sections
from dfm_agent.rules.engine import check

from .eprj2 import _RULE_FOR_ACTION, _attach_writeback, _object_counts, _patch_line, _safe_destination
from .epro2 import _rewrite_zip, _verify_pad_sizes
from .legacy_pads import patch_size, targets_for_archive
from .verification import attach_verified_report, retry_writeback, validate_written


def _targets(text, member):
    # Validate exactly the same document boundaries as the archive parser.
    sections = _sections(text.lstrip("\ufeff"), member)
    if sum(kind == "PCB" for kind, _ in sections) != 1:
        raise ValueError(f"{member} 应包含唯一 PCB 段")
    lines = text.splitlines(keepends=True)
    targets = {"track": [], "via": [], "text": []}
    current = None
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        row = json.loads(line.lstrip("\ufeff"))
        if not row:
            continue
        kind = row[0]
        if kind == "DOCTYPE":
            current = row[1]
        elif current == "PCB":
            if kind == "LINE" and int(row[4]) != 11:
                targets["track"].append((index, 9, None))
            elif kind == "ARC":
                targets["track"].append((index, None, None))
            elif kind == "VIA":
                targets["via"].append((index, 8, None))
            elif kind == "STRING" and int(row[3]) in (3, 4):
                targets["text"].append((index, 9, 8))
            elif kind == "ATTR" and int(row[4]) in (3, 4) and (row[9] or row[10]):
                targets["text"].append((index, 13, 12))
    return lines, targets


def _patch_action(lines, targets, action):
    if action.get("move_mode") == "clearance_jog":
        raise ValueError("旧版 EPRO 无法安全拆分 LINE，jog 需在编辑器人工写回")
    kind = action["action"]
    if kind == "move":
        staged = list(lines)
        for target, points in action["after"].items():
            category, raw = target.split(":")
            index = int(raw)
            if category not in {"track", "via"} or index < 0:
                raise ValueError("位移目标无效")
            line, _, _ = targets[category][index]
            row = json.loads(staged[line])
            if row[0] not in {"LINE", "VIA"}:
                raise ValueError("位移仅支持 LINE/VIA")
            fields = (5, 6, 7, 8) if category == "track" else (5, 6)
            values = [v / SCALE_MM for point in points for v in point]
            staged[line] = _patch_line(staged[line], [((f,), v) for f, v in zip(fields, values, strict=True)])
        lines[:] = staged
        return
    if kind == "increase_silk_height_move":
        category, raw_index = action["target"].split(":")
        if category != "text" or int(raw_index) < 0:
            raise ValueError("联合增高目标无效")
        line, _, height = targets[category][int(raw_index)]
        row = json.loads(lines[line].lstrip("\ufeff"))
        fields = (4, 5) if row[0] == "STRING" else (5, 6)
        updates = [((height,), action["after"]["height"] / SCALE_MM)]
        updates.extend(((f,), (a + d) / SCALE_MM)
                       for f, a, d in zip(fields, action["origin"], action["after"]["delta"], strict=True))
        lines[line] = _patch_line(lines[line], updates, signed=True)
        return
    if kind not in ("neck_track", "increase_via_hole", "increase_via_diameter",
                    "increase_silk_width", "increase_silk_height", "move_silk_text", "translate_silk"):
        raise ValueError(f"旧版 EPRO 仅支持 VIA 外径及 STRING/可见 ATTR 丝印尺寸；{kind} 需在编辑器人工修改")
    category, raw_index = action["target"].split(":", 1)
    index = int(raw_index)
    expected = ("track" if kind == "neck_track" else "via"
                if kind in ("increase_via_diameter", "increase_via_hole") else "text")
    if category != expected or index < 0:
        raise ValueError(f"{action['target']} 目标类别或序号无效")
    if index >= len(targets[category]):
        raise ValueError(f"{action['target']} 不存在于 PCB 段的可写图元中")
    line, width, height = targets[category][index]
    if kind in ("move_silk_text", "translate_silk"):
        row = json.loads(lines[line].lstrip("\ufeff"))
        fields = (4, 5) if row[0] == "STRING" else (5, 6)
        lines[line] = _patch_line(lines[line], [
            ((field,), row[field] + delta / SCALE_MM)
            for field, delta in zip(fields, action["after"], strict=True)
        ], signed=True)
        return
    if kind == "neck_track":
        if width is None:
            raise ValueError("收窄仅支持 LINE 线宽")
        lines[line] = _patch_line(lines[line], [((width,), action["after"] / SCALE_MM)])
        return
    if kind == "increase_via_hole":
        lines[line] = _patch_line(lines[line], [
            ((7,), action["after"]["hole"] / SCALE_MM),
            ((8,), action["after"]["diameter"] / SCALE_MM),
        ])
        return
    field = height if kind == "increase_silk_height" else width
    # _patch_line uses fix.quantization.native_number and checks numeric tokens.
    patched = _patch_line(lines[line], [((field,), action["after"] / SCALE_MM)])
    lines[line] = patched


def _mark_skipped(result, skipped):
    for failure in skipped:
        for action in result["verification"]["actions"]:
            if (action.get("target"), action.get("action")) == (failure["target"], failure["action"]):
                action.update(status="manual_review", reason=failure["reason"])


@retry_writeback
def write_applied_actions(
    source, output, board_results, *, rules=None, layers=2, copper="1oz",
    profile=None, edge="cnc", process="standard", force=False,
):
    """Stage from the original, reparse, reject failing items, then publish a copy."""
    source = Path(source).expanduser().resolve()
    output = Path(output).expanduser().absolute()
    _safe_destination(source, output)
    if output.exists() and not force:
        raise ValueError(f"输出文件已存在：{output}；如需覆盖请显式使用 --force")
    pairs = list(board_results)
    if not pairs:
        raise ValueError("没有可写回的 PCB")
    # Validate container, libraries and all PCB documents before editing any data.
    originals = {(b.pcb_index, str(b.pcb_id)): b for b in parse_all(source)}
    with zipfile.ZipFile(source) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or "project.json" not in names or "project2.json" in names:
            raise ValueError("旧版 EPRO 写回需要唯一成员和 project.json，不能包含 V3 project2.json")
        if any(i.file_size > MAX_MEMBER for i in archive.infolist()) or sum(
            i.file_size for i in archive.infolist()
        ) > MAX_TOTAL:
            raise ValueError("工程包解压大小超限，拒绝写回")
        meta = json.loads(archive.read("project.json").decode("utf-8-sig"))
        docs = {(i, str(uid)): f"PCB/{uid}.epcb" for i, uid in enumerate(meta["pcbs"], 1)}
        pad_documents, pad_targets = {}, {}
        if any(a.get("status") == "applied" and a["action"] == "increase_pad_size"
               for _, result in pairs for a in result["verification"]["actions"]):
            pad_documents, pad_targets = targets_for_archive(archive, meta, originals.values())
        staged, mapped, skipped, baselines = {}, {}, {}, {}
        applied_count = 0
        for board, result in pairs:
            key = (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", "")))
            if key not in docs or key in baselines:
                raise ValueError("无法唯一识别需要写回的 PCB 文档")
            before = originals[key]
            if before != board:
                raise ValueError("输入 PCB 与原工程不一致，拒绝写回")
            baselines[key] = before
            mapped[key], skipped[key] = [], []
            member = docs[key]
            original = archive.read(member)
            lines, targets = _targets(original.decode("utf-8"), member)
            for action in result["verification"]["actions"]:
                if action.get("status") != "applied":
                    continue
                applied_count += 1
                try:
                    if action["action"] == "increase_pad_size":
                        patch_size(pad_documents, pad_targets, board, action, pairs)
                    else:
                        _patch_action(lines, targets, action)
                except (ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
                    reason = f"{_RULE_FOR_ACTION.get(action.get('action'), action.get('action'))}：需人工（{exc}）"
                    skipped[key].append(dict(target=action.get("target"), action=action.get("action"), reason=reason))
                    continue
                mapped[key].append(action)
            payload = "".join(lines).encode("utf-8")
            if payload != original:
                staged[member] = payload
        for member, pad_lines in pad_documents.items():
            payload = "".join(pad_lines).encode("utf-8")
            if payload != archive.read(member):
                # Merge scalar PCB edits when standalone pads share the member.
                if member in staged:
                    scalar = staged[member].decode("utf-8").splitlines(keepends=True)
                    original_lines = archive.read(member).decode("utf-8").splitlines(keepends=True)
                    for i, line in enumerate(pad_lines):
                        if line != original_lines[i]:
                            scalar[i] = line
                    payload = "".join(scalar).encode("utf-8")
                staged[member] = payload
    if applied_count and not any(mapped.values()):
        for board, result in pairs:
            key = (board.pcb_index, str(board.pcb_id))
            _mark_skipped(result, skipped[key])
            _attach_writeback(result, None, skipped[key], "所有动作均需人工；未生成副本。")
            attach_verified_report(result, check(
                baselines[key], rules, layers, copper, profile=profile, edge=edge, process=process,
            ))
        return None
    fd, name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
    os.close(fd)
    temp = Path(name)
    try:
        temp.write_bytes(source.read_bytes())
        # The raw ZIP helper edits one member at a time; every retry starts above
        # from the original, never from an earlier failed candidate.
        for member, payload in staged.items():
            _rewrite_zip(temp, temp, member, payload)
        reparsed = {(b.pcb_index, str(b.pcb_id)): b for b in parse_all(temp)}
        if reparsed.keys() != originals.keys():
            raise ValueError("写回后 PCB 文档集合变化，已取消输出")
        reports = {}
        for key, before in originals.items():
            after = reparsed[key]
            if _object_counts(before) != _object_counts(after):
                raise ValueError("写回后 PCB 对象数发生变化，已取消输出")
            _verify_pad_sizes(before, after, mapped.get(key, []))
            reports[key] = validate_written(
                key, before, after, mapped.get(key, []), check, _RULE_FOR_ACTION,
                (rules, layers, copper, profile, edge, process),
            )
        _safe_destination(source, output)
        if output.exists() and not force:
            raise ValueError(f"输出文件已存在：{output}")
        os.replace(temp, output)
        for board, result in pairs:
            key = (board.pcb_index, str(board.pcb_id))
            _mark_skipped(result, skipped[key])
            _attach_writeback(result, output, skipped[key], "旧版 EPRO 副本已离线复检，待桌面验证。")
            attach_verified_report(result, reports[key])
        return output
    finally:
        temp.unlink(missing_ok=True)
