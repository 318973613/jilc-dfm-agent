"""Surgical offline edits for folder-based EasyEDA Pro EPRJ3 projects."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from copy import copy
from pathlib import Path

from dfm_agent.parser import parse_all
from dfm_agent.parser.epru import _array_record, _doc_records
from dfm_agent.rules.engine import check, resolve_profile

from .eprj2 import _RULE_FOR_ACTION, _SCALE_MM, _attach_writeback, _object_counts, _safe_destination
from .epro2 import _pad_targets, _patch_pad_size, _patch_property, _verify_pad_sizes
from .verification import attach_verified_report, retry_writeback, validate_written


def _remaining_targets(board, actions, rules, layers, copper, profile, edge, process):
    """Recheck scalar target rules on reparsed objects, preserving global IDs.

    Writeback only tests track width and via annular ring; both depend solely
    on the target's dimensions. Application already performs the full safety
    check. A whole-board check here repeats unrelated pairwise drill checks.
    """
    if not actions:
        return set()
    profile = resolve_profile(board, profile, layers)[0]
    local = copy(board)
    mapping = {}
    for kind, collection in (("track", "tracks"), ("via", "vias")):
        indices = sorted({int(a["target"].split(":")[1]) for a in actions if a["target"].startswith(kind + ":")})
        setattr(local, collection, [getattr(board, collection)[index] for index in indices])
        mapping.update({f"{kind}:{i}": f"{kind}:{index}" for i, index in enumerate(indices)})
    return {
        (item["rule_id"], mapping.get(item["object"], item["object"]))
        for item in check(local, rules, layers, copper, profile=profile, edge=edge, process=process)["violations"]
        if item["rule_id"] in _RULE_FOR_ACTION.values()
    }


def _targets(root: Path):
    """Map parser-order PCB documents to raw LINE/VIA record line numbers."""
    result = {}
    board_index = 0
    for source in sorted(root.rglob("*.epcb2")):
        text = source.read_bytes().decode("utf-8-sig")
        _doc_records(text, str(source))  # Validate record boundaries before staging edits.
        lines = text.splitlines(keepends=True)
        line_index = 0
        current = None
        for line in lines:
            if not line.strip():
                line_index += 1
                continue
            head_text, payload = line.split("||", 1)
            head = json.loads(head_text.lstrip("\ufeff"))
            value = json.loads(payload.rstrip("| \r\n\t") or "{}")
            if head.get("type") == "DOCHEAD":
                current = None
                if value.get("docType") == "PCB":
                    board_index += 1
                    current = {"track": [], "via": [], "text": []}
                    result[(board_index, str(value.get("uuid", "")))] = {
                        "source": source,
                        "lines": lines,
                        "targets": current,
                    }
            elif current is not None and head.get("type") in ("LINE", "VIA", "STRING", "ATTR"):
                row = _array_record(head, value)
                if head["type"] == "LINE" and int(row[4]) != 11:
                    current["track"].append(line_index)
                elif head["type"] == "VIA":
                    current["via"].append(line_index)
                elif (head["type"] == "STRING" and int(row[3]) in (3, 4)) or (
                    head["type"] == "ATTR" and int(row[4]) in (3, 4) and (row[9] or row[10])
                ):
                    current["text"].append(line_index)
            line_index += 1
    return result


def _safe_project_destination(source: Path, output: Path) -> None:
    _safe_destination(source, output)
    output_real = output.resolve()
    if source == output_real or source in output_real.parents:
        raise ValueError("输出工程不能位于输入工程目录内")
    if output.is_symlink():
        raise ValueError("EPRJ3 输出目录不能是符号链接")
    if output.exists() and not output.is_dir():
        raise ValueError("EPRJ3 输出路径必须是目录")


def _publish_directory(staged: Path, output: Path, force: bool) -> None:
    backup = None
    if output.exists():
        if not force:
            raise ValueError(f"输出目录已存在：{output}；如需覆盖请显式使用 --force")
        backup = output.with_name(f".{output.name}.dfm-backup")
        counter = 0
        while backup.exists():
            counter += 1
            backup = output.with_name(f".{output.name}.dfm-backup-{counter}")
        os.replace(output, backup)
    try:
        os.replace(staged, output)
    except Exception:
        if backup is not None:
            os.replace(backup, output)
        raise
    if backup is not None:
        shutil.rmtree(backup)


@retry_writeback
def write_applied_actions(
    source,
    output,
    board_results,
    *,
    rules=None,
    layers=2,
    copper="1oz",
    profile=None,
    edge="cnc",
    process="standard",
    force=False,
):
    """Copy a complete EPRJ3 folder and patch only applied native scalar dimensions."""
    source = Path(source).expanduser().resolve()
    if source.is_file() and source.suffix.lower() == ".eprj3":
        source = source.parent
    output = Path(output).expanduser().absolute()
    _safe_project_destination(source, output)
    pairs = list(board_results)
    if not source.is_dir() or not list(source.glob("*.eprj3")):
        raise ValueError("EPRJ3 写回需要包含 .eprj3 索引文件的工程目录")
    if any(path.is_symlink() for path in source.rglob("*")):
        raise ValueError("EPRJ3 工程包含符号链接，拒绝写回以避免修改工程外文件")
    if not pairs:
        raise ValueError("没有可写回的 PCB")
    if output.exists() and not force:
        raise ValueError(f"输出目录已存在：{output}；如需覆盖请显式使用 --force")

    source_targets = _targets(source)
    all_boards = parse_all(source)
    for entry in source_targets.values():
        entry["pad_targets"] = _pad_targets(entry["lines"], all_boards)
    baselines, mapped, skipped = {}, {}, {}
    for board, result in pairs:
        key = (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", "")))
        if key[0] is None or key in baselines or key not in source_targets:
            raise ValueError("无法唯一识别需要写回的 PCB 文档")
        baselines[key] = board
        mapped[key], skipped[key] = [], []
        entry = source_targets[key]
        lines = entry["lines"]
        for action in result["verification"]["actions"]:
            if action.get("status") != "applied":
                continue
            target = str(action.get("target", ""))
            try:
                category, raw_index = target.split(":", 1)
                index = int(raw_index)
                kind = action.get("action")
                if action["action"] == "move":
                    from .moves import patch_properties

                    patch_properties(lines, entry["targets"], action, _patch_property)
                    mapped[key].append(action)
                    continue
                if action["action"] == "increase_silk_height_move":
                    if category != "text" or index < 0:
                        raise ValueError("联合增高目标无效")
                    line_index = entry["targets"][category][index]
                    patched = _patch_property(lines[line_index], "fontSize", action["after"]["height"] / _SCALE_MM)
                    for field_name, a, d in zip(("x", "y"), action["origin"], action["after"]["delta"], strict=True):
                        patched = _patch_property(patched, field_name, (a + d) / _SCALE_MM)
                    lines[line_index] = patched
                    mapped[key].append(action)
                    continue
                if action["action"] == "increase_pad_size":
                    _patch_pad_size(lines, board, action, entry["pad_targets"], pairs)
                    mapped[key].append(action)
                    continue
                if action["action"] == "increase_via_hole":
                    if category != "via" or int(index) < 0:
                        raise ValueError("增孔目标类别或序号不匹配")
                    line_index = entry["targets"][category][index]
                    patched = lines[line_index]
                    for key_name, field_name in (("hole", "holeDiameter"), ("diameter", "viaDiameter")):
                        patched = _patch_property(patched, field_name, float(action["after"][key_name]) / _SCALE_MM)
                    lines[line_index] = patched
                    mapped[key].append(action)
                    continue
                field_category, field = {
                    "widen_track": ("track", "width"),
                    "neck_track": ("track", "width"),
                    "increase_via_diameter": ("via", "viaDiameter"),
                    "increase_silk_width": ("text", "strokeWidth"),
                    "increase_silk_height": ("text", "fontSize"),
                    "translate_silk": (category, ""),
                    "move_silk_text": (category, ""),
                }[kind]
                indexes = entry["targets"][category]
                if category != field_category or index < 0 or index >= len(indexes):
                    raise ValueError("图元类别或序号不匹配")
                line_index = indexes[index]
                if kind in ("translate_silk", "move_silk_text"):
                    if category not in ("track", "text") or len(action["after"]) != 2:
                        raise ValueError("丝印平移目标或向量无效")
                    dx, dy = (float(v) / _SCALE_MM for v in action["after"])
                    names = ("startX", "startY", "endX", "endY") if category == "track" else ("x", "y")
                    deltas = (dx, dy, dx, dy) if category == "track" else (dx, dy)
                    for name, delta in zip(names, deltas, strict=True):
                        head_text, payload = lines[line_index].split("||", 1)
                        value = json.loads(payload.rstrip("| \r\n\t") or "{}")
                        lines[line_index] = _patch_property(lines[line_index], name, float(value[name]) + delta)
                else:
                    lines[line_index] = _patch_property(
                        lines[line_index], field, float(action["after"]) / _SCALE_MM
                    )
                mapped[key].append(action)
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                skipped[key].append(
                    {
                        "target": target,
                        "action": action.get("action"),
                        "reason": f"需人工（EPRJ3 写回拒绝：{exc}）",
                    }
                )

    staging = Path(tempfile.mkdtemp(prefix=f".{output.name}.", dir=output.parent))
    try:
        shutil.copytree(source, staging, dirs_exist_ok=True, symlinks=True)
        for key, actions in mapped.items():
            if not actions:
                continue
            entry = source_targets[key]
            source_file = entry["source"]
            if source_file.parent.name != "pcb":
                raise ValueError(f"目标 PCB 不在 pcb/ 目录，拒绝修改：{source_file}")
            destination = staging / source_file.relative_to(source)
            text = "".join(entry["lines"])
            bom = "\ufeff" if source_file.read_bytes().startswith(b"\xef\xbb\xbf") else ""
            destination.write_text(bom + text, encoding="utf-8", newline="")

        reparsed = {
            (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", ""))): board
            for board in parse_all(staging)
        }
        verified_reports = {}
        for key, before in baselines.items():
            after = reparsed.get(key)
            from .moves import logical_written_board

            if after is not None:
                after = logical_written_board(before, after, mapped[key])
            if after is None or _object_counts(before) != _object_counts(after):
                raise ValueError("写回后 PCB 对象数发生变化，已取消输出")
            _verify_pad_sizes(before, after, mapped[key])
            verified_reports[key] = validate_written(
                key, before, after, mapped[key], check, _RULE_FOR_ACTION,
                (rules, layers, copper, profile, edge, process),
            )
        _publish_directory(staging, output, force)
        staging = None
        for board, result in pairs:
            key = (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", "")))
            _attach_writeback(result, output, skipped[key], "EPRJ3 工程副本已离线复检；请在编辑器中打开并复核。")
            attach_verified_report(result, verified_reports[key])
        return output
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
