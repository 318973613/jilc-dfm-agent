"""Legacy PAD copper sizes, matched by document and retained source identity."""

import json
import math

from dfm_agent.fix.quantization import SCALE_MM

from .eprj2 import _patch_line


def targets_for_archive(archive, meta, boards):
    documents, pads, attrs = {}, [], {}
    for member in archive.namelist():
        if not (member.startswith("FOOTPRINT/") and member.endswith(".efoo")
                or member.startswith("PCB/") and member.endswith(".epcb")):
            continue
        lines = archive.read(member).decode("utf-8").splitlines(keepends=True)
        documents[member] = lines
        scope = None
        for i, line in enumerate(lines):
            if not line.strip():
                continue
            row = json.loads(line.lstrip("\ufeff"))
            if not row:
                continue
            if row[0] == "DOCTYPE":
                scope = (row[1], member[4:-5] if row[1] == "PCB" else member[10:-5])
            elif row[0] == "HEAD" and scope[0] == "FOOTPRINT":
                scope = ("FOOTPRINT", row[1].get("uuid", scope[1]))
            elif row[0] == "ATTR" and scope[0] == "PCB":
                attrs[(scope[1], str(row[3]), row[7])] = row[8]
            elif row[0] == "PAD":
                pads.append((member, i, scope, row[:1] + row[2:]))
    targets = {}
    for board in boards:
        for index, pad in enumerate(board.pads):
            _, raw, component = json.loads(pad._drill_identity)
            scope = ("PCB", str(board.pcb_id))
            if pad.component:
                fp = attrs.get((scope[1], pad.component, "Footprint"))
                if not fp:
                    device = attrs.get((scope[1], pad.component, "Device"), "")
                    fp = meta.get("devices", {}).get(device, {}).get("attributes", {}).get("Footprint")
                scope = ("FOOTPRINT", str(fp))
            matches = [(m, i) for m, i, doc, value in pads if doc == scope and value == raw]
            if len(matches) != 1:
                continue
            angle = float(raw[7])
            if component:
                angle = angle * (-1 if component[2] == 2 else 1) + float(component[5])
            targets[(board.pcb_index, str(board.pcb_id), f"pad:{index}")] = (
                matches[0], abs(angle % 180 - 90) < 1e-6)
    return documents, targets


def patch_size(documents, targets, board, action, pairs):
    key = (board.pcb_index, str(board.pcb_id), action["target"])
    if key not in targets:
        raise ValueError("PAD 源记录缺失或不唯一，无法证明尺寸字段映射；需在编辑器人工修改")
    location, swap = targets[key]
    after = action["after"]
    if not isinstance(after, (list, tuple)) or len(after) != 2 or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in after
    ):
        raise ValueError("PAD 目标宽高必须是两个有限正数")
    size = tuple(reversed(after) if swap else after)
    planned = {(b.pcb_index, str(b.pcb_id), a["target"]): a["after"]
               for b, result in pairs for a in result["verification"]["actions"]
               if a.get("status") == "applied" and a["action"] == "increase_pad_size"}
    for ref, (loc, flipped) in targets.items():
        if loc == location:
            wanted = planned.get(ref)
            if wanted is None or tuple(reversed(wanted) if flipped else wanted) != size:
                raise ValueError("共享封装 PAD 存在未计划或尺寸不同的实例，拒绝联动修改")
    member, index = location
    line = documents[member][index]
    row = json.loads(line.lstrip("\ufeff"))
    shape = row[10]
    if len(shape) != 3 or shape[0] not in {"ELLIPSE", "RECT", "OVAL"}:
        raise ValueError("PAD 形状语义未证明；仅支持 ELLIPSE/RECT/OVAL 的宽高")
    if len(row) > 11 and row[11] != []:
        raise ValueError("PAD 分层覆盖尺寸语义未证明")
    values = tuple(v / SCALE_MM for v in size)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
           or v <= 0 or new < v - 1e-9 for v, new in zip(shape[1:], values, strict=True)):
        raise ValueError("PAD 源宽高无效或请求缩小")
    documents[member][index] = _patch_line(line, [((10, i), v) for i, v in enumerate(values, 1)])
