"""Apply safety-gated geometry changes to a copy of an EPRJ2 SQLite file."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import tempfile
from pathlib import Path
from uuid import uuid4

from dfm_agent.fix.quantization import native_number as _number
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check

from .verification import attach_verified_report, retry_writeback, validate_written

_SCALE_MM = 0.0254
_RULE_FOR_ACTION = {
    "move": "copper_to_board_edge",
    "widen_track": "min_track_width",
    "neck_track": "min_clearance",
    "increase_via_diameter": "min_via_annular_ring",
    "increase_via_hole": "min_via_hole",
    "increase_pad_size": "min_pth_annular_ring",
    "increase_silk_width": "min_silk_width",
    "increase_silk_height": "min_silk_height",
    "translate_silk": "silk_outside_board",
    "move_silk_text": "silk_pad_overlap",
    "increase_silk_height_move": "min_silk_height",
}
_PACKAGE_PAD_REASON = "需人工（封装内焊盘，需在封装编辑器修改）"



def _items(text: str, start: int) -> list[tuple[int, int]]:
    """Return spans for direct children of a JSON array, retaining source text."""
    decoder = json.JSONDecoder()
    i = start
    while i < len(text) and text[i].isspace():
        i += 1
    if i >= len(text) or text[i] != "[":
        raise ValueError("目标字段不是 JSON 数组")
    i += 1
    spans = []
    while True:
        while i < len(text) and (text[i].isspace() or text[i] == ","):
            i += 1
        if i >= len(text):
            raise ValueError("JSON 数组未闭合")
        if text[i] == "]":
            return spans
        _, end = decoder.raw_decode(text, i)
        spans.append((i, end))
        i = end


def _field_span(text: str, path: tuple[int, ...]) -> tuple[int, int]:
    start = 0
    span = None
    for index in path:
        children = _items(text, start)
        if index < 0 or index >= len(children):
            raise ValueError("目标图元字段不存在")
        span = children[index]
        start = span[0]
    assert span is not None
    return span


def _patch_line(line: str, updates: list[tuple[tuple[int, ...], object]], *, signed=False) -> str:
    spans = []
    for path, value in updates:
        start, end = _field_span(line, path)
        old = json.loads(line[start:end])
        if isinstance(old, bool) or not isinstance(old, (int, float)):
            raise ValueError("目标尺寸字段不是数值，拒绝写回")
        spans.append((start, end, ("-" if value < 0 else "") + _number(abs(value)) if signed else _number(value)))
    for start, end, value in sorted(spans, reverse=True):
        line = line[:start] + value + line[end:]
    return line


def _target_updates(data: str, actions: list[dict]) -> tuple[str, set[int]]:
    lines = data.splitlines(keepends=True)
    tracks, vias, pads, texts = [], [], [], []
    for line_index, line in enumerate(lines):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, list) or not record or not isinstance(record[0], str):
            continue
        kind = record[0]
        if kind == "LINE" and int(record[4]) != 11:
            tracks.append((line_index, "LINE"))
        elif kind == "ARC":
            tracks.append((line_index, "ARC"))
        elif kind == "VIA":
            vias.append((line_index, "VIA"))
        elif kind == "PAD":
            pads.append((line_index, "PAD"))
        elif kind == "STRING" and int(record[3]) in (3, 4):
            texts.append((line_index, "STRING"))
        elif kind == "ATTR" and int(record[4]) in (3, 4) and (record[9] or record[10]):
            texts.append((line_index, "ATTR"))

    pending: dict[int, list[tuple[tuple[int, ...], object]]] = {}
    for action in actions:
        kind = action.get("action")
        target = str(action.get("target", ""))
        try:
            category, raw_index = target.split(":", 1)
            index = int(raw_index)
        except (ValueError, TypeError):
            raise ValueError(f"无法定位已应用动作目标：{target}") from None
        if kind == "move":
            # Patch the entire connected endpoint transaction atomically.
            moved_lines = list(lines)
            for moved_target, points in action["after"].items():
                moved_kind, moved_index = moved_target.split(":")
                mi = int(moved_index)
                if mi < 0 or moved_kind not in {"track", "via"}:
                    raise ValueError("位移目标无效")
                line_index, primitive = (tracks if moved_kind == "track" else vias)[mi]
                if moved_kind == "track" and action.get("move_mode") == "clearance_jog":
                    if primitive != "LINE" or len(points) < 2:
                        raise ValueError("jog 仅支持至少两点 LINE 拆段")
                    original = moved_lines[line_index]
                    records = []
                    for si, (a, b) in enumerate(zip(points, points[1:], strict=False)):
                        record = _patch_line(original, [((f,), v/_SCALE_MM)
                                             for f, v in zip((5, 6, 7, 8), [*a, *b], strict=True)], signed=True)
                        if si:
                            start, end = _field_span(record, (1,))
                            record = record[:start] + json.dumps(uuid4().hex) + record[end:]
                        records.append(record.rstrip("\r\n") + ("\r\n" if original.endswith("\r\n") else "\n"))
                    moved_lines[line_index] = "".join(records)
                    continue
                if primitive not in {"LINE", "VIA"} or len(points) != (2 if moved_kind == "track" else 1):
                    raise ValueError("位移仅支持原生 LINE/VIA")
                fields = (5, 6, 7, 8) if moved_kind == "track" else (5, 6)
                values = [v / _SCALE_MM for point in points for v in point]
                moved_lines[line_index] = _patch_line(
                    moved_lines[line_index], [((f,), v) for f, v in zip(fields, values, strict=True)], signed=True,
                )
            lines = moved_lines
        elif kind in ("widen_track", "neck_track") and category == "track" and 0 <= index < len(tracks):
            line_index, primitive = tracks[index]
            if primitive != "LINE":
                raise ValueError(f"{target} 是 ARC 曲线；当前写回仅支持 LINE 线宽")
            pending.setdefault(line_index, []).append(((9,), float(action["after"]) / _SCALE_MM))
        elif kind == "increase_via_hole" and category == "via" and 0 <= index < len(vias):
            line_index, _ = vias[index]
            pending.setdefault(line_index, []).extend([
                ((7,), float(action["after"]["hole"]) / _SCALE_MM),
                ((8,), float(action["after"]["diameter"]) / _SCALE_MM),
            ])
        elif kind == "increase_via_diameter" and category == "via" and 0 <= index < len(vias):
            line_index, _ = vias[index]
            pending.setdefault(line_index, []).append(((8,), float(action["after"]) / _SCALE_MM))
        elif kind == "increase_silk_height_move" and category == "text" and 0 <= index < len(texts):
            line_index, primitive = texts[index]
            fields = (4, 5) if primitive == "STRING" else (5, 6)
            origin = action["origin"]
            updates = [((f,), (a + d) / _SCALE_MM)
                       for f, a, d in zip(fields, origin, action["after"]["delta"], strict=True)]
            updates.append(((8 if primitive == "STRING" else 12,), action["after"]["height"] / _SCALE_MM))
            # Stage all fields locally; a rejected item cannot leave half a move.
            lines[line_index] = _patch_line(lines[line_index], updates, signed=True)
        elif kind in ("increase_silk_width", "increase_silk_height") and category == "text" and 0 <= index < len(texts):
            line_index, primitive = texts[index]
            field = (9 if primitive == "STRING" else 13) if kind == "increase_silk_width" else (
                8 if primitive == "STRING" else 12
            )
            pending.setdefault(line_index, []).append(((field,), float(action["after"]) / _SCALE_MM))
        elif kind in ("translate_silk", "move_silk_text") and category in ("track", "text"):
            delta = action["after"]
            if not isinstance(delta, (list, tuple)) or len(delta) != 2:
                raise ValueError("丝印平移向量无效")
            dx, dy = float(delta[0]) / _SCALE_MM, float(delta[1]) / _SCALE_MM
            if category == "track" and 0 <= index < len(tracks):
                line_index, primitive = tracks[index]
                if primitive != "LINE":
                    raise ValueError("当前只支持平移原生 LINE 丝印线段")
                paths = [(5, float(dx)), (6, float(dy)), (7, float(dx)), (8, float(dy))]
            elif category == "text" and 0 <= index < len(texts):
                line_index, primitive = texts[index]
                paths = [(4, float(dx)), (5, float(dy))] if primitive == "STRING" else (
                    [(5, float(dx)), (6, float(dy))]
                )
            else:
                raise ValueError("丝印平移目标序号无效")
            record = json.loads(lines[line_index])
            updates = []
            for field, delta_value in paths:
                if (
                    field >= len(record)
                    or isinstance(record[field], bool)
                    or not isinstance(record[field], (int, float))
                ):
                    raise ValueError("丝印坐标字段无效")
                updates.append(((field,), record[field] + delta_value))
            lines[line_index] = _patch_line(lines[line_index], updates)
        elif kind == "increase_pad_size" and category == "pad" and 0 <= index < len(pads):
            line_index, _ = pads[index]
            record = json.loads(lines[line_index])
            shape = record[10] if len(record) > 10 else None
            after = action["after"]
            if not isinstance(shape, list) or len(shape) < 2:
                raise ValueError(f"{target} 没有可写回的原生 PAD 尺寸字段")
            width, height = (float(after[0]) / _SCALE_MM, float(after[1]) / _SCALE_MM)
            if shape[0] == "NGON":
                if not math.isclose(width, height, rel_tol=0, abs_tol=1e-9):
                    raise ValueError(f"{target} 的多边形焊盘不支持非等宽高写回")
                paths = [(10, 1)]
            else:
                if len(shape) < 3:
                    raise ValueError(f"{target} 的 PAD 尺寸字段不完整")
                paths = [(10, 1), (10, 2)]
            pending.setdefault(line_index, []).extend(zip(paths, (width, height), strict=False))
        else:
            raise ValueError(f"已应用动作无法映射到 PCB 原生图元：{target} / {kind}")

    changed = set(pending)
    for line_index, updates in pending.items():
        lines[line_index] = _patch_line(lines[line_index], updates)
    return "".join(lines), changed


def _safe_destination(source: Path, output: Path) -> None:
    source_real = source.resolve()
    output_real = output.resolve()
    if source_real == output_real:
        raise ValueError("输出路径不能与输入工程相同")
    if not output.parent.is_dir():
        raise ValueError(f"输出目录不存在：{output.parent}")


def _package_pad(board, action: dict) -> bool:
    if action.get("action") != "increase_pad_size":
        return False
    try:
        category, raw_index = str(action.get("target", "")).split(":", 1)
        index = int(raw_index)
        return category == "pad" and board.pads[index].component is not None
    except (ValueError, TypeError, IndexError, AttributeError):
        return False


def _attach_writeback(fix_result: dict, output: Path | None, skipped: list[dict], note=None):
    fix_result["writeback"] = {
        "output": str(output) if output is not None else None,
        "manual_actions": skipped,
    }
    if note:
        fix_result["writeback"]["note"] = note


def _copy_database(source: Path, destination: Path) -> None:
    uri = source.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as src, sqlite3.connect(destination) as dst:
        src.backup(dst)


def _document_rows(db: sqlite3.Connection):
    columns = {row[1] for row in db.execute("PRAGMA table_info(documents)")}
    if not {"docType", "dataStr"} <= columns:
        raise ValueError("工程缺少 documents.docType/dataStr，暂不支持写回")
    order = "sort_ticket, rowid" if "sort_ticket" in columns else "rowid"
    return db.execute(f"SELECT rowid, dataStr FROM documents WHERE docType=3 ORDER BY {order}").fetchall()


def _object_counts(board) -> tuple[int, int, int, int, int]:
    return (len(board.tracks), len(board.vias), len(board.pads), len(board.texts), len(board.board_outline))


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
) -> Path | None:
    """Write only `applied` actions to a verified copy and atomically publish it.

    ``board_results`` is an iterable of ``(parsed_board, fix_result)`` pairs, with
    each fix result containing the regular ``verification`` object from apply_plan.
    """
    source = Path(source).expanduser().resolve()
    output = Path(output).expanduser().absolute()
    if source.suffix.lower() == ".epro2":
        from .epro2 import write_applied_actions as write_v3

        return write_v3(
            source,
            output,
            board_results,
            rules=rules,
            layers=layers,
            copper=copper,
            profile=profile,
            edge=edge,
            process=process,
            force=force,
        )
    if source.suffix.lower() != ".eprj2":
        suffix = source.suffix.lower()
        if suffix in (".epro", ".epro2", ".json"):
            raise ValueError(f"暂不支持写回 {suffix}；目前仅支持 SQLite .eprj2 工程")
        raise ValueError("目前仅支持写回 SQLite .eprj2 工程")
    _safe_destination(source, output)
    board_results = list(board_results)
    if not board_results:
        if output.exists() and not force:
            raise ValueError(f"输出文件已存在：{output}；如需覆盖请显式使用 --force")
        raise ValueError("没有可写回的 PCB")
    baselines = {}
    applied_by_board = {}
    for board, fix_result in board_results:
        verification = fix_result["verification"]
        actions = [a for a in verification["actions"] if a.get("status") == "applied"]
        key = (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", "")))
        if key[0] is None or key in baselines:
            raise ValueError("无法唯一识别需要写回的 PCB 文档")
        baselines[key] = board
        applied_by_board[key] = actions

    # Stage token-level edits against the source before creating a destination.
    # This lets an all-package-pad run report manual work without leaving a copy.
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as db:
        source_rows = _document_rows(db)
    staged_docs = {}
    mapped_by_board = {}
    skipped_by_board = {key: [] for key in baselines}
    mapped_count = 0
    applied_count = sum(len(actions) for actions in applied_by_board.values())
    for key, actions in applied_by_board.items():
        index = key[0]
        if index < 1 or index > len(source_rows):
            raise ValueError("PCB 文档索引已变化，拒绝写回")
        rowid, data = source_rows[index - 1]
        mapped = []
        # Split in descending index order after scalar edits, so rescanning
        # cannot shift the original targets of later actions.
        actions = sorted(actions, key=lambda a: (a.get("move_mode") == "clearance_jog",
                                                -int(a["target"].split(":")[1])))
        for action in actions:
            target = str(action.get("target", ""))
            if _package_pad(baselines[key], action):
                skipped_by_board[key].append(
                    {
                        "target": target,
                        "action": action.get("action"),
                        "reason": _PACKAGE_PAD_REASON,
                    }
                )
                continue
            try:
                data, _ = _target_updates(data, [action])
            except (ValueError, TypeError, IndexError, KeyError, json.JSONDecodeError) as exc:
                skipped_by_board[key].append(
                    {
                        "target": target,
                        "action": action.get("action"),
                        "reason": f"需人工（无法映射到 PCB 原生图元：{exc}）",
                    }
                )
                continue
            mapped.append(action)
            mapped_count += 1
        if mapped:
            staged_docs[rowid] = data
        mapped_by_board[key] = mapped

    if applied_count and not mapped_count:
        note = "所有通过安全闸门的动作均无法映射到 PCB 原生图元；未生成副本。"
        for key, fix_result in board_results:
            result_key = (getattr(key, "pcb_index", None), str(getattr(key, "pcb_id", "")))
            _attach_writeback(fix_result, None, skipped_by_board[result_key], note)
        return None

    if output.exists() and not force:
        raise ValueError(f"输出文件已存在：{output}；如需覆盖请显式使用 --force")

    fd, temp_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        _copy_database(source, temp)
        with sqlite3.connect(temp) as db:
            rows = _document_rows(db)
            source_rowids = {rowid for rowid, _ in rows}
            for rowid, patched in staged_docs.items():
                if rowid not in source_rowids:
                    raise ValueError("PCB 文档索引已变化，拒绝写回")
                db.execute("UPDATE documents SET dataStr=? WHERE rowid=?", (patched, rowid))

        reparsed = parse_all(temp)
        by_key = {(getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", ""))): board for board in reparsed}
        verified_reports = {}
        for key, before in baselines.items():
            after = by_key.get(key)
            if after is None:
                raise ValueError("写回副本重解析后找不到目标 PCB")
            from .moves import logical_written_board

            after = logical_written_board(before, after, mapped_by_board[key])
            if _object_counts(before) != _object_counts(after):
                raise ValueError("写回后 PCB 对象数发生变化，已取消输出")
            verified_reports[key] = validate_written(
                key, before, after, mapped_by_board[key], check, _RULE_FOR_ACTION,
                (rules, layers, copper, profile, edge, process),
            )

        # The source is never the destination; the verified temporary DB is now
        # the only file eligible for publication.
        if output.exists() and not force:
            raise ValueError(f"输出文件已存在：{output}；如需覆盖请显式使用 --force")
        os.replace(temp, output)
        for board, fix_result in board_results:
            key = (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", "")))
            _attach_writeback(fix_result, output, skipped_by_board[key])
            attach_verified_report(fix_result, verified_reports[key])
        return output
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass
