"""Decode the object records stored by the EPRJ3/V3 ``.epru`` document log.

The log uses one JSON header and one JSON value per line, separated by ``||``.
This adapter converts the geometry-bearing properties observed in V3 records to
the normalized EPRJ2 arrays so both formats share the same geometry decoder.
"""

import json
from pathlib import Path

from dfm_agent.parser.common import ProjectError
from dfm_agent.parser.eprj2 import decode_documents


def _doc_records(text, source):
    docs = []
    current = None
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if "||" not in line:
            raise ProjectError(f"{source} 第 {line_number} 行缺少 V3 记录分隔符；请重新导出工程")
        head_text, value_text = line.split("||", 1)
        try:
            head = json.loads(head_text)
            payload = value_text.rstrip("| \r\t")
            # PAD_NET is a key-only CRDT record in the observed V3 exports.
            value = json.loads(payload) if payload else {}
        except (ValueError, TypeError, RecursionError) as exc:
            raise ProjectError(f"{source} 第 {line_number} 行 V3 JSON 损坏；请重新导出工程") from exc
        if not isinstance(head, dict) or not isinstance(value, dict) or not isinstance(head.get("type"), str):
            raise ProjectError(f"{source} 第 {line_number} 行不是有效 V3 对象记录；请重新导出工程")
        if head["type"] == "DOCHEAD":
            if current is not None:
                docs.append(current)
            current = {"head": value, "records": []}
        elif current is None:
            raise ProjectError(f"{source} 第 {line_number} 行之前缺少 DOCHEAD；请重新导出工程")
        else:
            current["records"].append((head, value))
    if current is not None:
        docs.append(current)
    if not docs:
        raise ProjectError(f"{source} 没有 V3 文档；请重新导出工程")
    return docs


def _record_id(head):
    value = head.get("id")
    if isinstance(value, str) and value.startswith("["):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list) and len(parsed) > 1:
                return str(parsed[1])
        except ValueError:
            pass
    return str(value or head.get("ticket", ""))


def _mil_path(path):
    """Adapt V3 R's mil radius to the legacy direction/radius slots.

    V3 stores [R, x, y, width, height, angle_degrees, radius_mil].
    Keep all lengths in mil for the shared decoder's single mm conversion;
    slot 6 in its older layout is a direction flag, not a length.
    """
    if not isinstance(path, list) or not path:
        return path
    if path[0] == "R" and len(path) == 7:
        return [*path[:6], 0, path[6]]
    if isinstance(path[0], list):
        return [_mil_path(ring) for ring in path]
    return path


def _pad_row(head, value):
    hole = value.get("hole") or {}
    copper = value.get("defaultPad") or {}
    shape = str(copper.get("padType", "RECT"))
    geometry = (
        ["POLY", _mil_path(copper.get("path", []))]
        if shape in ("POLYGON", "POLY")
        else [shape, copper.get("width", 0), copper.get("height", 0)]
    )
    hole_type = str(hole.get("holeType", "ROUND"))
    hole_width, hole_height = hole.get("width", 0), hole.get("height", 0)
    # Observed V3 exports use this exact 1 um value as the empty/default
    # diameter on solid SMT pads. Normalize it at the format boundary so the
    # shared rules engine sees no drill; real drill dimensions remain in mil.
    if (
        hole_type.upper() == "ROUND"
        and isinstance(hole_width, (int, float))
        and isinstance(hole_height, (int, float))
        and abs(hole_width - 0.03937) <= 1e-6
        and abs(hole_height - 0.03937) <= 1e-6
    ):
        hole_width = hole_height = 0
    return [
        "PAD",
        _record_id(head),
        0,
        str(value.get("netName") or ""),
        int(value.get("layerId", 12)),
        str(value.get("num") or ""),
        value.get("centerX", 0),
        value.get("centerY", 0),
        value.get("padAngle", 0),
        [hole_type, hole_width, hole_height],
        geometry,
        {
            "__v3_drill_identity__": value,
            "__v3_hole_angle__": value.get("relativeAngle", 0),
            "__v3_hole_offset__": [value.get("padOffsetX", 0), value.get("padOffsetY", 0)],
            "__v3_plated__": value.get("plated"),
            "__v3_solder_expansion__": [value.get("topSolderExpansion"), value.get("bottomSolderExpansion")],
        },
    ]


def _array_record(head, value):
    """Map one documented V3 property object to an equivalent legacy record."""
    kind = head["type"]
    if kind == "NET":
        # The declaration name is in the composite key, NOT netName/payload.
        raw_id = head.get("id")
        try:
            parts = json.loads(raw_id) if isinstance(raw_id, str) else raw_id
        except ValueError:
            parts = None
        if isinstance(parts, list) and len(parts) == 2 and parts[0] == "NET" and isinstance(parts[1], str):
            return ["NET", parts[1]]
        return ["NET"]  # Retain an unreadable declaration as unknown evidence.
    if kind == "IMAGE":
        # Keep the unsupported-geometry diagnostic even when an avoidance box
        # is available. Unknown properties must not silently permit movement.
        allowed = {"partitionId", "groupId", "layerId", "startX", "startY", "width", "height",
                   "angle", "mirror", "path", "locked", "zIndex", "specialColor"}
        row = (["IMAGE", _record_id(head), 0, value.get("layerId"),
                *(value.get(k) for k in ("startX", "startY", "width", "height", "angle", "mirror", "path"))]
               if value.keys() <= allowed else ["IMAGE", _record_id(head)])
        return ["V3_UNSUPPORTED_IMAGE", row]
    # Validate before falsey containers lose their type through ``or 0/{}``.
    if "layerId" in value and (
        isinstance(value["layerId"], bool) or not isinstance(value["layerId"], (int, float, str))
    ):
        raise ProjectError(f"V3 图元 {kind} 的 layerId 字段类型错误；请重新保存工程")
    if kind == "PAD":
        for key in ("hole", "defaultPad"):
            if key in value and value[key] is not None and not isinstance(value[key], dict):
                raise ProjectError(f"V3 焊盘 {key} 字段必须是对象；请重新保存工程")
    ident = _record_id(head)
    net = str(value.get("netName") or "")
    layer = int(value.get("layerId", 0) or 0)
    if kind == "LAYER":
        layer_id = int(_record_id(head))
        enabled = 3 if value.get("use", False) else 0
        return ["LAYER", layer_id, str(value.get("layerType", "")), str(value.get("layerName", "")), enabled]
    if kind == "LINE":
        return [
            "LINE",
            ident,
            0,
            net,
            layer,
            value.get("startX", 0),
            value.get("startY", 0),
            value.get("endX", 0),
            value.get("endY", 0),
            value.get("width", 0),
        ]
    if kind == "VIA":
        return [
            "VIA",
            ident,
            0,
            net,
            layer,
            value.get("centerX", 0),
            value.get("centerY", 0),
            value.get("holeDiameter", 0),
            value.get("viaDiameter", 0),
            {"__v3_drill_identity__": value},
        ]
    if kind == "PAD":
        return _pad_row(head, value)
    if kind == "POLY":
        return ["POLY", ident, 0, net, layer, value.get("width", 0), _mil_path(value.get("path", []))]
    if kind == "FILL":
        return [
            "FILL",
            ident,
            0,
            net,
            layer,
            value.get("width", 0),
            value.get("fillStyle", ""),
            _mil_path(value.get("path", [])),
            value.get("isBridgingCopper", False),
        ]
    if kind == "TEARDROP":
        return ["TEARDROP", ident, net, layer, _mil_path(value.get("path", [])), 0]
    if kind == "POUR":
        return [
            "POUR",
            ident,
            0,
            net,
            layer,
            value.get("name", ""),
            value.get("order", 0),
            value.get("pourType", {}),
            _mil_path(value.get("path", [])),
        ]
    if kind == "REGION":
        return [
            "REGION",
            ident,
            0,
            layer,
            value.get("width", 0),
            value.get("prohibitType", []),
            _mil_path(value.get("path", [])),
            0,
            value.get("name"),
            value.get("regionType", "PROHIBIT"),
        ]
    if kind == "STRING":
        return [
            "STRING",
            ident,
            0,
            layer,
            value.get("x", 0),
            value.get("y", 0),
            value.get("text", ""),
            value.get("origin", ""),
            value.get("fontSize", 0),
            value.get("strokeWidth", 0),
        ]
    if kind == "COMPONENT":
        return ["COMPONENT", ident, 0, layer, value.get("x", 0), value.get("y", 0), value.get("angle", 0)]
    if kind == "ATTR":
        return [
            "ATTR",
            ident,
            0,
            str(value.get("parentId", "")),
            layer,
            value.get("x", 0),
            value.get("y", 0),
            str(value.get("key", "")),
            value.get("value", ""),
            bool(value.get("keyVisible")),
            bool(value.get("valueVisible")),
            value.get("fontFamily", "default"),
            value.get("fontSize", 0),
            value.get("strokeWidth", 0),
        ]
    if kind == "PAD_NET":
        # V3 uses a composite id ["PAD_NET", componentId, padNumber].
        raw_id = head.get("id")
        try:
            parts = json.loads(raw_id) if isinstance(raw_id, str) else []
        except ValueError:
            parts = []
        if len(parts) >= 3:
            return ["PAD_NET", str(parts[1]), str(parts[2]), str(value.get("padNet") or "")]
    if kind == "ARC" and all(key in value for key in ("startX", "startY", "endX", "endY", "angle", "width")):
        return [
            "ARC", ident, 0, net, layer, value["startX"], value["startY"],
            value["endX"], value["endY"], value["angle"], value["width"],
        ]
    if kind in ("ARC", "CIRCLE"):
        # Older common records support circular arcs but V3 field variants are
        # not yet established; retain them as unsupported instead of guessing.
        # They cannot use the legacy ARC/CIRCLE names here because the shared
        # decoder would interpret their fields as the legacy positional schema.
        return ["V3_UNSUPPORTED_" + kind]
    if kind in (
        "META",
        "CANVAS",
        "ACTIVE_LAYER",
        "PREFERENCE",
        "LAYER_PHYS",
        "RULE",
        "RULE_SELECTOR",
        "PRIMITIVE",
        "DOCHEAD",
        "BOARD",
        "POURED",
    ):
        return None
    return [kind]


def _footprints(docs):
    result = {}
    for doc in docs:
        head = doc["head"]
        if head.get("docType") != "FOOTPRINT":
            continue
        uid = str(head.get("uuid") or "")
        records = []
        for obj_head, value in doc["records"]:
            if obj_head["type"] in ("PAD", "FILL", "TEARDROP", "IMAGE"):
                row = _array_record(obj_head, value)
                if row is not None:
                    records.append(row)
        result[uid] = "\n".join(json.dumps(row, ensure_ascii=False) for row in records)
    return result


def _device_footprints(docs):
    result = {}
    for doc in docs:
        head = doc["head"]
        if head.get("docType") != "DEVICE":
            continue
        uid = str(head.get("uuid") or "")
        for obj_head, value in doc["records"]:
            if obj_head["type"] == "META":
                attrs = value.get("attributes", {})
                if isinstance(attrs, dict) and attrs.get("Footprint"):
                    result[uid] = str(attrs["Footprint"])
    return result


def _copper_cache(docs, pcb_uuid):
    poured = []
    for doc in docs:
        if doc["head"].get("docType") != "PCB" or str(doc["head"].get("uuid")) != str(pcb_uuid):
            continue
        for head, value in doc["records"]:
            if head["type"] != "POURED":
                continue
            raw_id = head.get("id")
            try:
                parts = json.loads(raw_id) if isinstance(raw_id, str) else []
            except ValueError:
                parts = []
            parent = str(parts[1]) if len(parts) > 1 else ""
            for fill in value.get("pourFill", []):
                if not isinstance(fill, dict) or not fill.get("path"):
                    continue
                # V3 POURED already stores internal 10 mil coordinates AND
                # stroke widths, unlike the parent POUR's mil coordinates.
                # Leave path commands/angles untouched for the shared decoder.
                poured.append(["POURED", str(fill.get("id", _record_id(head))), parent,
                               fill.get("strokeWidth", 0), fill.get("fill", True), fill["path"],
                               {"__v3_poured__": True}])
    if not poured:
        return []
    return [(str(pcb_uuid) + "_v3", "\n".join(json.dumps(r, ensure_ascii=False) for r in poured))]


def decode_text(text, source="<epru>", pcb=None):
    """Translate malformed V3 fields consistently for logs, folders and ZIPs."""
    try:
        return _decode_text(text, source, pcb)
    except ProjectError:
        raise
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError, RecursionError) as exc:
        raise ProjectError(f"V3 工程日志“{source}”字段类型或数值无效；请检查图元并在编辑器中重新保存") from exc


def _decode_text(text, source, pcb=None):
    docs = _doc_records(text, source)
    pcb_docs = [doc for doc in docs if doc["head"].get("docType") == "PCB"]
    if not pcb_docs:
        raise ProjectError(f"{source} 没有 PCB 文档；请在 V3 工程中添加并保存 PCB 后重试")
    rows = []
    for doc in pcb_docs:
        head = doc["head"]
        uid = str(head.get("uuid") or "")
        title = uid
        normalized = []
        for obj_head, value in doc["records"]:
            if obj_head["type"] == "META" and value.get("title"):
                title = str(value["title"])
            row = _array_record(obj_head, value)
            if row is not None:
                if obj_head["type"] in ("STRING", "ATTR"):
                    origin = value.get("origin", value.get("align"))
                    angle = value.get("angle", value.get("rotation", 0))
                    mirror = value.get("mirror", False)
                    marker_index = 10 if obj_head["type"] == "STRING" else 14
                    while len(row) <= marker_index:
                        row.append(None)
                    row[marker_index] = {
                        "__text_geometry__": {"origin": origin, "angle": angle, "mirror": mirror}
                    }
                normalized.append(row)
        if not uid:
            raise ProjectError(f"{source} 的 PCB 文档没有 UUID；请重新导出工程")
        # Append newly supported arcs so existing straight-track indices remain
        # stable for consumers comparing reports from older parser versions.
        normalized = [r for r in normalized if r[0] != "ARC"] + [r for r in normalized if r[0] == "ARC"]
        rows.append((uid, title, title, "\n".join(json.dumps(r, ensure_ascii=False) for r in normalized)))
    # Reuse legacy board selection and geometry transforms for components and
    # their local footprint pads. The cache is restricted to each PCB UUID.
    caches = [cache for doc in pcb_docs for cache in _copper_cache(docs, doc["head"].get("uuid"))]
    return decode_documents(rows, _footprints(docs), _device_footprints(docs), caches, pcb)


def parse_file_all(path, pcb=None):
    source = Path(path).expanduser()
    try:
        return decode_text(source.read_text(encoding="utf-8-sig"), str(source), pcb)
    except ProjectError:
        raise
    except (OSError, UnicodeError) as exc:
        raise ProjectError(f"无法读取 V3 工程日志“{source}”；请检查路径、权限和 UTF-8 编码") from exc
