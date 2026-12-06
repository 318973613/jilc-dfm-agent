"""Surgical V3 object-log edits, preserving untouched ZIP member bytes."""

from __future__ import annotations

import copy
import io
import json
import math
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


def _pad_targets(lines, boards):
    """Match retained V3 source identities, never infer a pad from its number.

    PCB pads precede expanded footprint pads in the parser. Matching the full
    retained source object also handles embedded libraries without shifting IDs.
    Ambiguous identical records remain manual work.
    """
    records = []
    scope = None
    attrs, devices = {}, {}
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        head, payload = line.split("||", 1)
        header = json.loads(head.lstrip("\ufeff"))
        raw = json.loads(payload.rstrip("| \r\n\t") or "{}")
        kind = header.get("type")
        if kind == "DOCHEAD":
            scope = (raw.get("docType"), str(raw.get("uuid", "")))
        elif kind == "ATTR" and scope:
            attrs[(scope, str(raw.get("parentId")), raw.get("key"))] = raw.get("value")
        elif kind == "META" and scope and scope[0] == "DEVICE":
            devices[scope[1]] = raw.get("attributes", {}).get("Footprint")
        elif kind == "PAD":
            records.append((i, scope, raw))
    targets = {}
    for board in boards:
        for index, pad in enumerate(board.pads):
            identity = json.loads(pad._drill_identity)
            value = identity[1][-1].get("__v3_drill_identity__")
            scope = ("PCB", str(board.pcb_id))
            if pad.component:
                fp = attrs.get((scope, pad.component, "Footprint")) or devices.get(
                    str(attrs.get((scope, pad.component, "Device"), "")))
                scope = ("FOOTPRINT", str(fp))
            matches = [i for i, doc, raw in records if doc == scope and raw == value]
            if len(matches) != 1:
                continue
            component = identity[2]
            angle = float(value.get("padAngle", 0))
            if component:
                angle = angle * (-1 if component[2] == 2 else 1) + float(component[5])
            targets[(board.pcb_index, str(board.pcb_id), f"pad:{index}")] = (
                matches[0], abs(angle % 180 - 90) < 1e-6,
            )
    return targets


def _patch_pad_size(lines, board, action, targets, pairs):
    """Patch only documented TPadDef width/height, in native mil axes.

    ELLIPSE (including circles), RECT and OVAL are defined in the official
    easyeda-format-skill schemas/t-pad-def.json. Other variants fail closed.
    """
    key = (board.pcb_index, str(board.pcb_id), action["target"])
    if key not in targets:
        raise ValueError("PAD 源记录缺失或不唯一，无法证明尺寸字段映射")
    line_index, swap = targets[key]
    after = action["after"]
    if not isinstance(after, (list, tuple)) or len(after) != 2 or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in after
    ):
        raise ValueError("PAD 目标宽高必须是两个有限正数")
    width, height = reversed(after) if swap else after
    # A library record may serve many components/PCBs. Every reference must
    # explicitly request the same native dimensions; never edit a silent user.
    planned = {
        (b.pcb_index, str(b.pcb_id), a["target"]): a["after"]
        for b, result in pairs for a in result["verification"]["actions"]
        if a.get("status") == "applied" and a.get("action") == "increase_pad_size"
    }
    for ref, (location, flipped) in targets.items():
        if location == line_index:
            wanted = planned.get(ref)
            if wanted is None or tuple(reversed(wanted) if flipped else wanted) != (width, height):
                raise ValueError("共享封装 PAD 存在未计划或尺寸不同的实例，拒绝联动修改")
    line = lines[line_index]
    value = json.loads(line.split("||", 1)[1].rstrip("| \r\n\t"))
    copper = value.get("defaultPad")
    if not isinstance(copper, dict) or copper.get("padType") not in {"ELLIPSE", "RECT", "OVAL"}:
        raise ValueError("PAD 形状语义未证明；仅支持 ELLIPSE/RECT/OVAL 的 width/height")
    if value.get("specialPad", []) != []:
        raise ValueError("PAD specialPad 分层覆盖的尺寸语义尚未支持")
    allowed = {"padType", "width", "height"} | ({"radius"} if copper["padType"] == "RECT" else set())
    if set(copper) - allowed:
        raise ValueError("PAD defaultPad 含未知几何字段")
    if copper.get("padType") == "RECT" and copper.get("radius", 0) != 0:
        raise ValueError("圆角 RECT 的重解析几何尚不能证明一致")
    for name, dimension in (("width", width), ("height", height)):
        old = copper.get(name)
        if isinstance(old, bool) or not isinstance(old, (int, float)) or not math.isfinite(old) or old <= 0:
            raise ValueError("PAD 源宽高必须是有限正数")
        if dimension / _SCALE_MM < old - 1e-9:
            raise ValueError("increase_pad_size 不允许缩小焊盘")
    # Locate the direct defaultPad value with the JSON decoder, skipping nested
    # lookalikes and retaining whitespace, headers, CRLF and all opaque bytes.
    decoder = json.JSONDecoder()
    pos = line.index("||") + 2
    while line[pos].isspace():
        pos += 1
    pos += 1
    spans = []
    while True:
        while line[pos].isspace() or line[pos] == ",":
            pos += 1
        if line[pos] == "}":
            break
        name, pos = decoder.raw_decode(line, pos)
        while line[pos].isspace():
            pos += 1
        pos += 1  # colon; the full line was already parsed above
        while line[pos].isspace():
            pos += 1
        _, end = decoder.raw_decode(line, pos)
        if name == "defaultPad":
            spans.append((pos, end))
        pos = end
    if len(spans) != 1:
        raise ValueError("PAD defaultPad 字段缺失或重复")
    start, end = spans[0]
    patched = "||" + line[start:end]
    for name, dimension in (("width", width), ("height", height)):
        patched = _patch_property(patched, name, dimension / _SCALE_MM)
    lines[line_index] = line[:start] + patched[2:] + line[end:]


def _verify_pad_sizes(before, after, actions):
    """Require reparsed pad dimensions to equal the applied in-memory plan."""
    planned = {a["target"]: a["after"] for a in actions if a["action"] == "increase_pad_size"}
    for index, (old, new) in enumerate(zip(before.pads, after.pads, strict=True)):
        wanted = planned.get(f"pad:{index}", (old.width, old.height))
        actual = (new.width, new.height)
        if any(a != b and (a is None or b is None or not math.isclose(a, b, rel_tol=0, abs_tol=1e-9))
               for a, b in zip(actual, wanted, strict=True)):
            raise ValueError(f"写回复检 PAD 尺寸与计划不符：pad:{index}")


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
    pad_targets = _pad_targets(lines, parse_all(source))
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
                if action["action"] == "increase_pad_size":
                    _patch_pad_size(lines, board, action, pad_targets, pairs)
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
                        "reason": f"需人工（V3 写回拒绝：{exc}）",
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
            _verify_pad_sizes(before, after, mapped[key])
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
