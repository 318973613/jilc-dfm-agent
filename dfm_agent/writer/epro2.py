"""Surgical V3 object-log edits, preserving untouched ZIP member bytes."""

from __future__ import annotations

import copy
import io
import json
import os
import struct
import tempfile
import zipfile
from pathlib import Path

from dfm_agent.parser import parse_all
from dfm_agent.parser.epru import _array_record
from dfm_agent.rules.engine import check

from .eprj2 import _RULE_FOR_ACTION, _SCALE_MM, _attach_writeback, _number, _object_counts, _safe_destination
from .verification import attach_verified_report, retry_writeback, validate_written


def _patch_property(line, field, value):
    """Replace one direct JSON property value; retain all other source bytes."""
    start = line.index("||") + 2
    decoder = json.JSONDecoder()
    pos = start
    while line[pos].isspace():
        pos += 1
    if line[pos] != "{":
        raise ValueError("V3 图元属性不是对象")
    pos += 1
    matches = []
    while True:
        while line[pos].isspace() or line[pos] == ",":
            pos += 1
        if line[pos] == "}":
            break
        key, pos = decoder.raw_decode(line, pos)
        while line[pos].isspace():
            pos += 1
        if line[pos] != ":":
            raise ValueError("V3 属性缺少冒号")
        pos += 1
        while line[pos].isspace():
            pos += 1
        old, end = decoder.raw_decode(line, pos)
        if key == field:
            if isinstance(old, bool) or not isinstance(old, (int, float)):
                raise ValueError("V3 尺寸字段不是数值")
            matches.append((pos, end))
        pos = end
    if len(matches) != 1:
        raise ValueError(f"V3 尺寸字段缺失或重复：{field}")
    start, end = matches[0]
    token = (("-" if value < 0 else "") + _number(abs(value))
             if field in {"startX", "startY", "endX", "endY", "centerX", "centerY", "x", "y"}
             else _number(value))
    return line[:start] + token + line[end:]


def _targets(lines):
    """Use the parser's document and geometry ordering, including non-PCBs."""
    docs = {}
    current = None
    index = 0
    for line_index, line in enumerate(lines):
        if not line.strip():
            continue
        head_text, payload = line.split("||", 1)
        head = json.loads(head_text.lstrip("\ufeff"))
        value = json.loads(payload.rstrip("| \r\n\t") or "{}")
        if head["type"] == "DOCHEAD":
            current = None
            if value.get("docType") == "PCB":
                index += 1
                current = {"track": [], "via": [], "text": []}
                docs[(index, str(value.get("uuid", "")))] = current
        elif current is not None and head["type"] in ("LINE", "VIA", "STRING", "ATTR"):
            row = _array_record(head, value)
            if head["type"] == "LINE" and row[4] != 11:
                current["track"].append(line_index)
            elif head["type"] == "VIA":
                current["via"].append(line_index)
            elif (head["type"] == "STRING" and int(row[3]) in (3, 4)) or (
                head["type"] == "ATTR" and int(row[4]) in (3, 4) and (row[9] or row[10])
            ):
                current["text"].append(line_index)
    return docs


def _rewrite_zip(source, destination, member, payload):
    """Copy raw local entries; only regenerate the changed member.

    Central records keep their original bytes except relocated local offsets.
    ZIP64 is refused rather than silently truncating its offset fields.
    """
    raw = source.read_bytes()
    with zipfile.ZipFile(source) as archive:
        infos = archive.infolist()
        if (
            len(infos) >= 65535
            or archive.start_dir >= 0xFFFFFFFF
            or any(
                i.file_size >= 0xFFFFFFFF or i.header_offset >= 0xFFFFFFFF or i.compress_size >= 0xFFFFFFFF
                for i in infos
            )
        ):
            raise ValueError("暂不支持 ZIP64 V3 写回")
        central = {}
        pos = archive.start_dir
        for info in infos:
            if raw[pos : pos + 4] != b"PK\x01\x02":
                raise ValueError("ZIP 中央目录结构不兼容")
            lengths = struct.unpack_from("<3H", raw, pos + 28)
            end = pos + 46 + sum(lengths)
            central[info.filename] = raw[pos:end]
            pos = end
        trailer = raw[pos:]
        if trailer[:4] != b"PK\x05\x06":
            raise ValueError("暂不支持扩展 ZIP 目录写回")
        ordered = sorted(infos, key=lambda i: i.header_offset)
        offsets = {}
        with destination.open("wb") as stream:
            stream.write(raw[: ordered[0].header_offset])
            for idx, info in enumerate(ordered):
                offsets[info.filename] = stream.tell()
                end = ordered[idx + 1].header_offset if idx + 1 < len(ordered) else archive.start_dir
                if info.filename != member:
                    stream.write(raw[info.header_offset : end])
                    continue
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, "w") as replacement:
                    replacement.writestr(copy.copy(info), payload)
                with zipfile.ZipFile(buffer) as replacement:
                    replacement_raw = buffer.getvalue()
                    stream.write(replacement_raw[: replacement.start_dir])
                    central[member] = replacement_raw[replacement.start_dir : -22]
            directory_start = stream.tell()
            for info in infos:
                record = bytearray(central[info.filename])
                struct.pack_into("<L", record, 42, offsets[info.filename])
                stream.write(record)
            directory_size = stream.tell() - directory_start
            trailer = bytearray(trailer)
            struct.pack_into("<2L", trailer, 12, directory_size, directory_start)
            stream.write(trailer)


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
    source, output = Path(source), Path(output)
    _safe_destination(source, output)
    if output.exists() and not force:
        raise ValueError(f"输出文件已存在：{output}；如需覆盖请显式使用 --force")
    pairs = list(board_results)
    if not pairs:
        raise ValueError("没有可写回的 PCB")
    with zipfile.ZipFile(source) as archive:
        names = archive.namelist()
        logs = [n for n in names if n.lower().endswith(".epru")]
        if len(names) != len(set(names)) or "project2.json" not in names or len(logs) != 1:
            raise ValueError("暂不支持写回 .epro2；需要唯一 V3 .epru 日志和 project2.json")
        member = logs[0]
        original = archive.read(member)
    # Retain a UTF-8 BOM as well as the exact line endings.
    text = original.decode("utf-8")
    lines = text.splitlines(keepends=True)
    docs = _targets(lines)
    mapped, skipped, baselines = {}, {}, {}
    applied_count = 0
    for board, result in pairs:
        key = (getattr(board, "pcb_index", None), str(getattr(board, "pcb_id", "")))
        if key not in docs or key in baselines:
            raise ValueError("无法唯一识别需要写回的 PCB 文档")
        baselines[key] = board
        mapped[key], skipped[key] = [], []
        for action in result["verification"]["actions"]:
            if action.get("status") != "applied":
                continue
            applied_count += 1
            try:
                category, index = action["target"].split(":", 1)
                if action["action"] == "move":
                    from .moves import patch_properties

                    patch_properties(lines, docs[key], action, _patch_property)
                    mapped[key].append(action)
                    continue
                if action["action"] == "increase_silk_height_move":
                    if category != "text" or int(index) < 0:
                        raise ValueError("联合增高目标无效")
                    line_index = docs[key][category][int(index)]
                    patched = _patch_property(lines[line_index], "fontSize", action["after"]["height"] / _SCALE_MM)
                    for field_name, a, d in zip(("x", "y"), action["origin"], action["after"]["delta"], strict=True):
                        patched = _patch_property(patched, field_name, (a + d) / _SCALE_MM)
                    lines[line_index] = patched
                    mapped[key].append(action)
                    continue
                if action["action"] == "increase_via_hole":
                    if category != "via" or int(index) < 0:
                        raise ValueError("增孔目标类别或序号不匹配")
                    line_index = docs[key][category][int(index)]
                    patched = lines[line_index]
                    for key_name, field_name in (("hole", "holeDiameter"), ("diameter", "viaDiameter")):
                        patched = _patch_property(patched, field_name, float(action["after"][key_name]) / _SCALE_MM)
                    lines[line_index] = patched
                    mapped[key].append(action)
                    continue
                field = {
                    "widen_track": ("track", "width"),
                    "neck_track": ("track", "width"),
                    "increase_via_diameter": ("via", "viaDiameter"),
                    "increase_silk_width": ("text", "strokeWidth"),
                    "increase_silk_height": ("text", "fontSize"),
                    "translate_silk": (category, ""),
                    "move_silk_text": (category, ""),
                }[
                    action["action"]
                ]
                if action["action"] in ("translate_silk", "move_silk_text"):
                    if category not in ("track", "text") or len(action["after"]) != 2:
                        raise ValueError("丝印平移目标或向量无效")
                    line_index = docs[key][category][int(index)]
                    dx, dy = (float(v) / _SCALE_MM for v in action["after"])
                    names = ("startX", "startY", "endX", "endY") if category == "track" else ("x", "y")
                    deltas = (dx, dy, dx, dy) if category == "track" else (dx, dy)
                    for name, delta in zip(names, deltas, strict=True):
                        payload = lines[line_index].split("||", 1)[1]
                        value = json.loads(payload.rstrip("| \r\n\t") or "{}")
                        lines[line_index] = _patch_property(lines[line_index], name, float(value[name]) + delta)
                    mapped[key].append(action)
                    continue
                if category != field[0] or int(index) < 0:
                    raise ValueError("图元类别不匹配")
                line_index = docs[key][category][int(index)]
                lines[line_index] = _patch_property(lines[line_index], field[1], float(action["after"]) / _SCALE_MM)
                mapped[key].append(action)
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                skipped[key].append(
                    {
                        "target": action.get("target"),
                        "action": action.get("action"),
                        "reason": f"需人工（V3 仅支持 LINE 线宽、VIA 外径、原生丝印尺寸：{exc}）",
                    }
                )
    if applied_count and not any(mapped.values()):
        for board, result in pairs:
            key = (board.pcb_index, str(board.pcb_id))
            _attach_writeback(result, None, skipped[key], "所有已应用动作均无法映射；未生成副本。")
        return None
    fd, name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
    os.close(fd)
    temp = Path(name)
    try:
        payload = "".join(lines).encode("utf-8")
        if payload == original:
            temp.write_bytes(source.read_bytes())
        else:
            _rewrite_zip(source, temp, member, payload)
        reparsed = {(b.pcb_index, str(b.pcb_id)): b for b in parse_all(temp)}
        verified_reports = {}
        for key, before in baselines.items():
            after = reparsed.get(key)
            from .moves import logical_written_board

            if after is not None:
                after = logical_written_board(before, after, mapped[key])
            if after is None or _object_counts(before) != _object_counts(after):
                raise ValueError("写回后 PCB 对象数发生变化，已取消输出")
            verified_reports[key] = validate_written(
                key, before, after, mapped[key], check, _RULE_FOR_ACTION,
                (rules, layers, copper, profile, edge, process),
            )
        _safe_destination(source, output)
        if output.exists() and not force:
            raise ValueError(f"输出文件已存在：{output}")
        os.replace(temp, output)
        for board, result in pairs:
            key = (board.pcb_index, str(board.pcb_id))
            _attach_writeback(result, output, skipped[key], "V3 副本已离线复检，待桌面验证。")
            attach_verified_report(result, verified_reports[key])
        return output
    finally:
        temp.unlink(missing_ok=True)
