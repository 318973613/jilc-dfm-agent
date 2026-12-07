"""Read PCB documents and their local footprint libraries from EPRJ2 SQLite."""

import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from dfm_agent.models import Board, CopperPolygon, Pad, Text, Track, Via
from dfm_agent.parser.common import ProjectError, copper_layer_ids, legacy_board, number, report_unknown, select_boards

SCALE_MM = 0.0254


def records(data, context="PCB"):
    if not isinstance(data, str):
        raise ProjectError(f"{context} 的记录不是文本；请重新导出 EPRJ2 工程")
    for line_number, line in enumerate(data.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except (ValueError, TypeError, RecursionError) as exc:
            raise ProjectError(f"{context} 第 {line_number} 行 JSON 损坏；请在编辑器中修复后重新导出") from exc
        if r == []:  # Legacy footprint files contain explicit empty placeholders.
            continue
        if not isinstance(r, list) or not r or not isinstance(r[0], str):
            raise ProjectError(f"{context} 第 {line_number} 行记录结构错误（应为非空图元数组）；请重新导出 EPRJ2")
        yield r


def arc_points(start, end, angle):
    """Flatten a signed circular sweep, with steps no larger than one degree."""
    theta = math.radians(angle)
    if not 0 < abs(angle) < 360 or math.dist(start, end) < 1e-12:
        return [start, end]
    tangent = math.tan(theta / 2)
    if tangent == 0:
        raise ProjectError("圆弧角度过小，无法安全计算坐标；请在编辑器中修复圆弧后重新导出")
    dx, dy = end[0] - start[0], end[1] - start[1]
    cx = (start[0] + end[0]) / 2 - dy / (2 * tangent)
    cy = (start[1] + end[1]) / 2 + dx / (2 * tangent)
    n = max(2, math.ceil(abs(angle)))
    a = math.atan2(start[1] - cy, start[0] - cx)
    rad = math.dist(start, (cx, cy))
    points = (
        [start]
        + [(cx + rad * math.cos(a + theta * i / n), cy + rad * math.sin(a + theta * i / n)) for i in range(1, n)]
        + [end]
    )
    # Finite source fields can still overflow/cancel during arc interpolation.
    for point in points:
        for coordinate in point:
            number(coordinate)
    return points


def path_points(path):
    """Native mil path: R/CIRCLE or x,y,L,x,y,...,ARC,sweep,x,y."""
    if not isinstance(path, list) or not path:
        raise ProjectError("路径为空或结构错误；请在编辑器中修复板框/敷铜路径")
    if isinstance(path[0], list):
        return [ring for p in path for ring in path_points(p)]
    if path[0] == "R":
        x, y, w, h = map(number, path[1:5])
        angle = math.radians(number(path[5])) if len(path) > 5 else 0
        # Rectangle height extends downwards in the native Cartesian canvas.
        radius = min(abs(w) / 2, abs(h) / 2, number(path[7])) if len(path) > 7 else 0
        if radius > 0 and w > 0 and h > 0:
            pts = []
            for cx, cy, a in [
                (w - radius, -radius, 90),
                (w - radius, -h + radius, 0),
                (radius, -h + radius, -90),
                (radius, -radius, -180),
            ]:
                pts.extend(
                    (cx + radius * math.cos(math.radians(a - i)), cy + radius * math.sin(math.radians(a - i)))
                    for i in range(91)
                )
            pts.append(pts[0])
        else:
            pts = [(0, 0), (w, 0), (w, -h), (0, -h), (0, 0)]
        if len(path) > 6 and path[6]:
            pts.reverse()
        pts = [
            (x + a * math.cos(angle) - b * math.sin(angle), y + a * math.sin(angle) + b * math.cos(angle))
            for a, b in pts
        ]
    elif path[0] == "CIRCLE":
        x, y, r = map(number, path[1:4])
        pts = [(x + r * math.cos(math.tau * i / 360), y + r * math.sin(math.tau * i / 360)) for i in range(361)]
        pts[-1] = pts[0]
    else:
        pts = [(number(path[0]), number(path[1]))]
        i = 2
        while i < len(path):
            token = path[i]
            if token == "L":
                i += 1
            elif token in ("ARC", "CARC"):
                end = (number(path[i + 2]), number(path[i + 3]))
                pts.extend(arc_points(pts[-1], end, number(path[i + 1]))[1:])
                i += 4
            elif isinstance(token, (int, float)):
                pts.append((number(token), number(path[i + 1])))
                i += 2
            else:
                raise ProjectError(f"不支持的路径命令 {token}；请将该曲线转换为直线/圆弧后重新导出")
    return [[(x * SCALE_MM, y * SCALE_MM) for x, y in pts]]


def _transform(x, y, component):
    if component is None:
        return x, y
    # Bottom-side footprints are mirrored in local Y before rotation.
    if int(component[3]) == 2:
        y = -y
    a = math.radians(number(component[6]))
    return (
        number(component[4]) + x * math.cos(a) - y * math.sin(a),
        number(component[5]) + x * math.sin(a) + y * math.cos(a),
    )


def _transform_geometry(x, y, component):
    """Transform an already millimetre-scaled footprint path."""
    if component is None:
        return x, y
    if int(component[3]) == 2:
        y = -y
    a = math.radians(number(component[6]))
    return (
        number(component[4]) * SCALE_MM + x * math.cos(a) - y * math.sin(a),
        number(component[5]) * SCALE_MM + x * math.sin(a) + y * math.cos(a),
    )


def _retain_image(board, row, component=None):
    """Retain a deliberately enlarged rectangle, never synthetic rule geometry."""
    info = dict(source_id=str(row[1]) if len(row) > 1 else "?", known=False,
                layer=None, bbox_mm=None, transform=None)
    board.parser_info.setdefault("image_envelopes", []).append(info)
    try:
        # 11 fields plus the optional legacy locked flag are understood.
        if len(row) not in (11, 12):
            return
        layer = row[3]
        if isinstance(layer, bool) or not isinstance(layer, int):
            return
        info["layer"] = _component_layer(layer, component)
        values = row[4:9]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
            return
        x, y, width, height, angle = values
        mirror = row[9]
        if (width <= 0 or height <= 0 or not isinstance(mirror, (int, bool)) or mirror not in (0, 1)
                or not isinstance(row[10], (list, str))
                or (len(row) == 12 and (type(row[11]) not in (int, bool) or row[11] not in (0, 1)))):
            return
        a = math.radians(angle)
        points = []
        # +/- full width/height covers both corner and centre anchor conventions.
        # Reflect locally, rotate about start, then apply the footprint transform.
        for dx, dy in ((-width, -height), (width, -height), (width, height), (-width, height)):
            if mirror:
                dx = -dx
            px, py = x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a)
            points.append(_transform_geometry(px * SCALE_MM, py * SCALE_MM, component))
        box = [min(p[0] for p in points), min(p[1] for p in points),
               max(p[0] for p in points), max(p[1] for p in points)]
        if not all(math.isfinite(v) for v in box) or box[0] >= box[2] or box[1] >= box[3]:
            return
        info.update(known=True, bbox_mm=box, transform=dict(angle=angle, mirror=mirror, component=component))
    except (ValueError, TypeError, IndexError, OverflowError):
        pass  # Unknown images remain a whole-board veto for text moves.


def _copper_layer(layer):
    return layer in (1, 2, 12) or 15 <= layer <= 46


def _component_layer(layer, component):
    if component is not None and int(component[3]) == 2:
        if layer in (1, 2):
            return 3 - layer
        if layer in (3, 4):
            return 7 - layer
    return layer


def _copper_path(path, component=None):
    rings = path_points(path)
    if component is None:
        return rings
    return [[_transform_geometry(x, y, component) for x, y in ring] for ring in rings]


def _pad(r, component=None, net=None):
    shape, hole = r[10], r[9]
    x, y = _transform(number(r[6]), number(r[7]), component)
    polygon = []
    if shape[0] in ("POLY", "POLYGON"):
        # Native paths already include pad center/angle/offset in the owning
        # document's coordinates. Applying r[8] again would double-rotate them.
        path = shape[1]
        if not isinstance(path, list) or any(isinstance(v, str) and v != "L" for v in path):
            raise ProjectError("多边形焊盘须为单环直线轮廓；不支持的路径命令不能用于安全间距证明")
        rings = path_points(path)
        if len(rings) != 1 or len(set(rings[0])) < 3:
            raise ProjectError("多边形焊盘轮廓至少需要三个不同顶点")
        polygon = rings[0]
        # Compute area relative to the first point to avoid cancellation for
        # small polygons far from the document origin.
        ox, oy = polygon[0]
        area = sum(
            (a[0] - ox) * (b[1] - oy) - (b[0] - ox) * (a[1] - oy)
            for a, b in zip(polygon, [*polygon[1:], polygon[0]], strict=True)
        )
        if abs(area) < 1e-15:
            raise ProjectError("多边形焊盘轮廓面积为零，无法证明安全间距")
        if polygon[-1] != polygon[0]:
            polygon.append(polygon[0])
        polygon = [_transform_geometry(px, py, component) for px, py in polygon]
        w, h = None, None
    elif shape[0] == "NGON":
        w = h = number(shape[1]) * SCALE_MM
    else:
        w, h = number(shape[1]) * SCALE_MM, number(shape[2]) * SCALE_MM
    # Keep the historical width/height convention for quarter turns. Preserve
    # other rotations as parser geometry metadata, including bottom mirroring.
    angle = number(r[8]) * (-1 if component is not None and int(component[3]) == 2 else 1)
    angle += number(component[6]) if component else 0
    if w is not None and abs(angle % 180 - 90) < 1e-6:
        w, h = h, w
        angle = 0
    layer = int(r[4])
    if component is not None and int(component[3]) == 2 and layer in (1, 2):
        layer = 3 - layer
    pad = Pad(
        str(r[3] or "") if net is None else net,
        layer,
        (x * SCALE_MM, y * SCALE_MM),
        str(shape[0]),
        w,
        h,
        min(number(hole[1]), number(hole[2])) * SCALE_MM if hole else None,
        str(component[1]) if component else None,
        polygon,
    )
    pad.rotation_degrees = angle % 180
    if hole:
        # Native PAD[9] = [type, width, height]; PAD[14] is hole's
        # rotation relative to PAD[8], independent of copper quarter turns.
        pad.hole_shape = str(hole[0]).upper()
        pad.hole_width_mm = number(hole[1]) * SCALE_MM
        pad.hole_height_mm = number(hole[2]) * SCALE_MM
        marker = r[11] if len(r) > 11 and isinstance(r[11], dict) else {}
        relative = marker.get("__v3_hole_angle__", r[14] if len(r) > 14 else 0)
        drill_angle = number(r[8]) + number(0 if relative is None else relative)
        if component is not None and int(component[3]) == 2:
            drill_angle = -drill_angle
        pad.hole_rotation_degrees = (drill_angle + (number(component[6]) if component else 0)) % 180
        offset = marker.get("__v3_hole_offset__", r[12:14] if len(r) > 13 else [0, 0])
        hx, hy = _transform(
            number(r[6]) + number(0 if offset[0] is None else offset[0]),
            number(r[7]) + number(0 if offset[1] is None else offset[1]), component,
        )
        pad.hole_xy = (hx * SCALE_MM, hy * SCALE_MM)
    mask_expansions = []
    if len(r) > 17:
        mask_expansions.extend(
            value for value in r[17:19] if isinstance(value, (int, float)) and not isinstance(value, bool)
        )
    # V3 PAD objects explicitly carry ``plated``. The private marker is added
    # only by the V3 adapter; older arrays do not encode a reliable value.
    if len(r) > 11 and isinstance(r[11], dict) and "__v3_plated__" in r[11]:
        pad.plated = r[11]["__v3_plated__"]
    if len(r) > 11 and isinstance(r[11], dict) and "__v3_solder_expansion__" in r[11]:
        mask_expansions.extend(
            value
            for value in r[11]["__v3_solder_expansion__"]
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        )
    if mask_expansions:
        # Preserve a conservative scalar bound for consumers that do not yet
        # distinguish the board sides. Negative values shrink an opening and
        # therefore do not enlarge this bound.
        pad.mask_expansion_mm = max(0.0, *(number(value) * SCALE_MM for value in mask_expansions))
    # Keep native hole shape, both axes, span/plating and unknown tail fields.
    # Component placement participates too; source object IDs do not.
    pad._drill_identity = json.dumps(
        ["eprj2-pad", r[:1] + r[2:], component[:1] + component[2:] if component else None], sort_keys=True
    )
    return pad


def _text_origin(value):
    """Normalize the observed legacy origin enum and named V3 alignments."""
    if value is None:
        return "LEFT_BOTTOM"
    if type(value) in (int, float):
        # Legacy origins enumerate top/middle/bottom within each column.
        origins = (
            "LEFT_TOP", "LEFT_MIDDLE", "LEFT_BOTTOM",
            "CENTER_TOP", "CENTER_MIDDLE", "CENTER_BOTTOM",
            "RIGHT_TOP", "RIGHT_MIDDLE", "RIGHT_BOTTOM",
        )
        return origins[int(value) - 1] if value in range(1, 10) else None
    if isinstance(value, str):
        value = value.upper().replace("-", "_")
        if value in {
            "LEFT_BOTTOM", "LEFT_MIDDLE", "LEFT_TOP",
            "CENTER_BOTTOM", "CENTER_MIDDLE", "CENTER_TOP",
            "RIGHT_BOTTOM", "RIGHT_MIDDLE", "RIGHT_TOP",
        }:
            return value
    return None


def _text_bbox_mm(x, y, text, height, stroke, origin="LEFT_BOTTOM", angle=0, mirror=False, layer=3):
    """Estimate text bounds using 0.7×height per character, then transform."""
    origin = _text_origin(origin)
    if origin is None or height <= 0:
        return None
    lines = str(text).splitlines() or [""]
    nominal_width = max((len(line) for line in lines), default=0) * height * 0.7
    nominal_height = len(lines) * height
    horizontal, vertical = origin.split("_")
    left = -nominal_width / 2 if horizontal == "CENTER" else -nominal_width if horizontal == "RIGHT" else 0
    bottom = -nominal_height / 2 if vertical == "MIDDLE" else -nominal_height if vertical == "TOP" else 0
    pad = max(0.0, stroke) / 2
    corners = [
        (left - pad, bottom - pad),
        (left + nominal_width + pad, bottom - pad),
        (left + nominal_width + pad, bottom + nominal_height + pad),
        (left - pad, bottom + nominal_height + pad),
    ]
    radians = math.radians(number(angle))
    cosine, sine = math.cos(radians), math.sin(radians)
    points = []
    for px, py in corners:
        # Alignment is local; side/explicit reflection acts on board X after
        # rotation. Reflecting local X first gives the wrong side at 90 degrees.
        rx, ry = px * cosine - py * sine, px * sine + py * cosine
        if (layer == 4) != mirror:
            rx = -rx
        points.append((x + rx, y + ry))
    return [
        min(point[0] for point in points),
        min(point[1] for point in points),
        max(point[0] for point in points),
        max(point[1] for point in points),
    ]


def _text_transform(r, kind):
    """Read optional geometry metadata without changing legacy text fields."""
    marker_index = 10 if kind == "STRING" else 14
    if len(r) > marker_index and isinstance(r[marker_index], dict):
        metadata = r[marker_index].get("__text_geometry__", {})
        angle = metadata.get("angle")
        mirror = metadata.get("mirror", False)
        mirrored = mirror is True or type(mirror) is int and mirror == 1
        return metadata.get("origin"), 0 if angle is None else angle, mirrored
    # Reverse (STRING[14]/ATTR[18]) is a glyph option, not mirroring.
    origin_index, angle_index, mirror_index = (12, 13, 16) if kind == "STRING" else (16, 17, 20)
    origin = r[origin_index] if len(r) > origin_index else None
    angle = r[angle_index] if len(r) > angle_index else 0
    mirror = r[mirror_index] if len(r) > mirror_index else False
    mirrored = mirror is True or type(mirror) is int and mirror == 1
    return origin, 0 if angle is None else angle, mirrored


# Metadata is deliberately separate from unsupported geometry.
METADATA = set(
    (
        "DOCTYPE HEAD CANVAS LAYER_PHYS ACTIVE_LAYER NET RULE_TEMPLATE RULE RULE_SELECTOR "
        "PRIMITIVE SILK_OPTS CONNECT GROUP PREFERENCE PANELIZE PANELIZE_STAMP PANELIZE_SIDE "
        "PROP"
    ).split()
)
MIN_FIELDS = {
    "LAYER": 4,
    "LINE": 10,
    "ARC": 11,
    "VIA": 9,
    "PAD": 11,
    "STRING": 10,
    "ATTR": 11,
    "POUR": 9,
    "POLY": 7,
    "COMPONENT": 7,
    "PAD_NET": 4,
    "FILL": 9,
    "TEARDROP": 6,
    "IMAGE": 1,
    "REGION": 7,
}


def _read_project(path):
    source = Path(path).expanduser().resolve()
    try:
        with source.open("rb") as stream:
            header = stream.read(16)
        if header != b"SQLite format 3\x00":
            raise ProjectError(f"不是 SQLite EPRJ2 工程：{source}；请从嘉立创EDA专业版导出 .eprj2，勿仅修改扩展名")
        # immutable avoids SQLite trying to create -shm in read-only directories.
        # Do not use it with a live WAL: uncheckpointed project data must be read.
        wal = Path(str(source) + "-wal")
        active_wal = wal.exists() and wal.stat().st_size > 0
        readonly = not (source.parent.stat().st_mode & 0o222) or not (source.stat().st_mode & 0o222)
        options = "?mode=ro&immutable=1" if readonly and not active_wal else "?mode=ro"
        with closing(sqlite3.connect(source.as_uri() + options, uri=True)) as db:
            db.execute("BEGIN")  # Keep documents and footprint libraries in one snapshot.
            columns = {r[1] for r in db.execute("PRAGMA table_info(documents)")}
            if not columns:
                raise ProjectError("工程为空或缺少 documents 表；请从编辑器重新导出完整 EPRJ2 工程（no PCB document）")
            if not {"docType", "dataStr"} <= columns:
                raise ProjectError("documents 表缺少 docType/dataStr；工程版本不受支持，请重新导出 EPRJ2")
            id_column = "uuid" if "uuid" in columns else "rowid"
            title = "display_title" if "display_title" in columns else "''"
            fallback = "title" if "title" in columns else "''"
            order = "sort_ticket, rowid" if "sort_ticket" in columns else "rowid"
            rows = db.execute(
                f"SELECT {id_column},{title},{fallback},dataStr FROM documents WHERE docType=3 ORDER BY {order}"
            ).fetchall()
            if not rows:
                empty = db.execute("SELECT count(*) FROM documents").fetchone()[0] == 0
                raise ProjectError(
                    ("工程为空，没有 PCB 文档" if empty else "工程没有 PCB 文档")
                    + "（no PCB document, documents.docType=3）；请添加 PCB 并保存后重试"
                )
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            footprints = (
                {str(uid): data for uid, data in db.execute("SELECT uuid,dataStr FROM components WHERE docType=4")}
                if "components" in tables
                else {}
            )
            device_footprints = (
                {
                    str(uid): str(value)
                    for uid, value in db.execute("SELECT device_uuid,value FROM attributes WHERE key='Footprint'")
                }
                if "attributes" in tables
                else {}
            )
            copper_cache = db.execute("SELECT path,dataStr FROM coppers").fetchall() if "coppers" in tables else []
        return rows, footprints, device_footprints, copper_cache
    except ProjectError:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise ProjectError(
            (
                f"无法只读打开工程“{source}”：文件不存在、权限不足、数据库损坏或表结构不兼容；"
                f"请检查路径/读取权限，必要时连同 -wal/-shm 复制到可读目录后重试"
            )
        ) from exc


def parse_all(path, pcb=None):
    """Return isolated boards in document sort order; ordinal selectors are 1-based."""
    return decode_documents(*_read_project(path), pcb=pcb)


def decode_documents(rows, footprints, device_footprints, copper_cache, pcb=None):
    boards = []
    for index, (docid, display_title, title, _data) in enumerate(rows, 1):
        board = Board()
        board.pcb_id, board.pcb_name, board.pcb_index = str(docid), str(display_title or title or docid), index
        board.parser_info = {
            "unknown_primitives": Counter(),
            "ignored_metadata": Counter(),
            "missing_footprints": [],
            "silkscreen_images": 0,
            "regions": [],
            "keepout_objects": [],
        }
        boards.append(board)
    selected = select_boards(boards, pcb)
    for board in selected:
        docid, display_title, title, data = rows[board.pcb_index - 1]
        context = f"PCB“{board.pcb_name}”"
        rs = list(records(data, context))
        if not rs:
            raise ProjectError(f"{context} 文档为空；请在编辑器中添加图元并保存后重试")
        for line, r in enumerate(rs, 1):
            minimum = MIN_FIELDS.get(r[0], 1)
            if len(r) < minimum:
                raise ProjectError(f"{context} 第 {line} 条 {r[0]} 记录字段不足；请修复后重新导出")
        declarations = [r for r in rs if r[0] == "NET"]
        board.net_table_names = [r[1] for r in declarations if len(r) > 1 and isinstance(r[1], str)]
        board.net_table_status = (
            "known" if declarations and len(board.net_table_names) == len(declarations) else "unknown"
        )
        pours = {}
        components = {str(r[1]): r for r in rs if r[0] == "COMPONENT"}
        attrs = {(str(r[3]), str(r[7])): r[8] for r in rs if r[0] == "ATTR" and len(r) > 8}
        nets = {(str(r[1]), str(r[2])): str(r[3] or "") for r in rs if r[0] == "PAD_NET"}
        # In native layer settings, IDs 1/2 are the outer copper layers and
        # 15..46 are signal layers. The fourth LAYER field is the enabled/use
        # flag (3 for enabled, 0 for disabled in the observed EPRJ2 exports).
        layer_settings = {}
        for r in rs:
            if r[0] != "LAYER" or len(r) < 5:
                continue
            try:
                layer_id = int(r[1])
                enabled = bool(int(r[4]))
            except (ValueError, TypeError, OverflowError):
                continue
            layer_type = str(r[2]).upper()
            if (
                layer_id in (1, 2)
                or 15 <= layer_id <= 46
                or layer_type in ("SIGNAL", "POWER", "PLANE", "INNER_POWER", "INTERNAL_PLANE")
            ):
                layer_settings[layer_id] = enabled
        configured_copper_layers = {layer for layer, enabled in layer_settings.items() if enabled}
        for r in rs:
            k = r[0]
            try:
                starts = {key: len(getattr(board, key)) for key in ("tracks", "vias")}
                if k == "LAYER":
                    board.layers.append(str(r[3]))
                elif k == "REGION":
                    from dfm_agent.parser.regions import region

                    board.parser_info["regions"].append(region(r, path_points))
                elif k == "LINE":
                    if int(r[4]) == 11:
                        board.board_outline.append(
                            [
                                (number(r[5]) * SCALE_MM, number(r[6]) * SCALE_MM),
                                (number(r[7]) * SCALE_MM, number(r[8]) * SCALE_MM),
                            ]
                        )
                    else:
                        board.tracks.append(
                            Track(
                                number(r[9]) * SCALE_MM,
                                int(r[4]),
                                str(r[3] or ""),
                                [
                                    (number(r[5]) * SCALE_MM, number(r[6]) * SCALE_MM),
                                    (number(r[7]) * SCALE_MM, number(r[8]) * SCALE_MM),
                                ],
                            )
                        )
                elif k == "ARC":
                    a = dict(
                        net=str(r[3] or ""),
                        layer=int(r[4]),
                        start=(number(r[5]) * SCALE_MM, number(r[6]) * SCALE_MM),
                        end=(number(r[7]) * SCALE_MM, number(r[8]) * SCALE_MM),
                        angle=number(r[9]),
                        width=number(r[10]) * SCALE_MM,
                    )
                    board.arcs.append(a)
                    pts = arc_points(a["start"], a["end"], a["angle"])
                    if a["layer"] == 11:
                        board.board_outline.append(pts)
                    else:
                        board.tracks.append(Track(a["width"], a["layer"], a["net"], pts))
                elif k == "VIA":
                    board.vias.append(
                        Via(
                            number(r[7]) * SCALE_MM,
                            number(r[8]) * SCALE_MM,
                            str(r[3] or ""),
                            (number(r[5]) * SCALE_MM, number(r[6]) * SCALE_MM),
                        )
                    )
                    # Do not infer a through span or plating from absent fields.
                    # Preserve the native layer and all tail fields losslessly.
                    board.vias[-1]._drill_identity = json.dumps(["eprj2-via", r[:1] + r[2:]], sort_keys=True)
                elif k == "PAD":
                    board.pads.append(_pad(r))
                elif k == "COMPONENT":
                    for value in r[4:7]:
                        number(value)
                    board.parser_info["keepout_objects"].append(
                        dict(
                            id=str(r[1]),
                            kind="COMPONENT",
                            layer=int(r[3]),
                            points=[(number(r[4]) * SCALE_MM, number(r[5]) * SCALE_MM)],
                            radius=0,
                        )
                    )
                elif k == "STRING" and int(r[3]) in (3, 4):
                    origin, angle, mirror = _text_transform(r, k)
                    x, y = number(r[4]) * SCALE_MM, number(r[5]) * SCALE_MM
                    stroke, height = number(r[9]) * SCALE_MM, number(r[8]) * SCALE_MM
                    value = str(r[6])
                    board.texts.append(
                        Text(
                            int(r[3]),
                            (x, y),
                            value,
                            stroke,
                            height,
                            _text_bbox_mm(x, y, value, height, stroke, origin, angle, mirror, int(r[3])),
                        )
                    )
                elif k == "ATTR" and int(r[4]) in (3, 4) and (r[9] or r[10]):
                    text = (str(r[7]) + ": " if r[9] else "") + (str(r[8]) if r[10] else "")
                    origin, angle, mirror = _text_transform(r, k)
                    x, y = number(r[5]) * SCALE_MM, number(r[6]) * SCALE_MM
                    stroke, height = number(r[13]) * SCALE_MM, number(r[12]) * SCALE_MM
                    board.texts.append(
                        Text(
                            int(r[4]),
                            (x, y),
                            text,
                            stroke,
                            height,
                            _text_bbox_mm(x, y, text, height, stroke, origin, angle, mirror, int(r[4])),
                        )
                    )
                elif k == "POUR":
                    pour = dict(
                        id=str(r[1]), net=str(r[3] or ""), layer=int(r[4]), points=path_points(r[8]), filled=False
                    )
                    pours[str(r[1])] = pour
                    board.pours.append(pour)
                elif k == "FILL":
                    layer = int(r[4])
                    if _copper_layer(layer):
                        board.copper_polygons.append(
                            CopperPolygon(str(r[3] or ""), layer, _copper_path(r[7]), "fill", str(r[1]))
                        )
                elif k == "TEARDROP":
                    layer = int(r[3])
                    if _copper_layer(layer):
                        board.copper_polygons.append(
                            CopperPolygon(str(r[2] or ""), layer, _copper_path(r[4]), "teardrop", str(r[1]))
                        )
                elif k == "V3_UNSUPPORTED_IMAGE":
                    _retain_image(board, r[1])
                    board.parser_info["unknown_primitives"][k] += 1
                elif k == "IMAGE":
                    _retain_image(board, r)
                    if (not board.parser_info["image_envelopes"][-1]["known"]
                            or board.parser_info["image_envelopes"][-1]["layer"] in (3, 4)):
                        board.silkscreen_images += 1
                        board.parser_info["silkscreen_images"] += 1
                elif k == "POLY" and int(r[4]) == 11:
                    board.board_outline.extend(path_points(r[6]))
                elif k in METADATA:
                    board.parser_info["ignored_metadata"][k] += 1
                elif k not in MIN_FIELDS:
                    board.parser_info["unknown_primitives"][k] += 1
                for key, kind in (("tracks", "TRACK"), ("vias", "VIA")):
                    for obj in getattr(board, key)[starts[key] :]:
                        obj.source_id = str(r[1])
                        board.parser_info["keepout_objects"].append(
                            dict(
                                id=str(r[1]),
                                kind=kind,
                                layer=obj.layer if kind == "TRACK" else 12,
                                points=obj.points if kind == "TRACK" else [obj.xy],
                                radius=obj.width / 2 if kind == "TRACK" else obj.diameter / 2,
                            )
                        )
            except (ValueError, TypeError, IndexError, KeyError, OverflowError, RecursionError) as exc:
                raise ProjectError(
                    f"{context} 图元 {k}/{r[1] if len(r) > 1 else '?'} 无法解析：{exc}；请修复此图元后重新导出"
                ) from exc
        # Legacy POURED caches use 10 mil coordinates (unlike PCB's mil).
        # Restrict the cache to this PCB and its existing parent POUR records.
        for cache_path, cache_data in copper_cache:
            if not str(cache_path).startswith(str(docid) + "_"):
                continue
            for r in records(cache_data, context + " 铺铜缓存"):
                if r[0] != "POURED" or len(r) < 6 or str(r[2]) not in pours:
                    continue
                try:
                    polygons = path_points(r[5])
                    polygons = [[(10 * x, 10 * y) for x, y in ring] for ring in polygons]
                    pour = pours[str(r[2])]
                    if len(r) > 6 and isinstance(r[6], dict) and r[6].get("__v3_poured__"):
                        # Retain V3 strokes separately: an open stroked path is
                        # not a solid polygon. All dimensions here are in mm.
                        pour.setdefault("fill_geometry", []).append(
                            dict(id=str(r[1]), points=polygons,
                                 stroke_width=number(r[3]) * 10 * SCALE_MM, fill=bool(r[4]))
                        )
                        if not r[4]:
                            continue
                    pour.setdefault("fill_points", []).append(polygons)
                except (ValueError, TypeError, IndexError, OverflowError, RecursionError) as exc:
                    raise ProjectError(f"{context} 铺铜缓存损坏；请在编辑器中重新铺铜并保存") from exc
        for cid, component in components.items():
            fp = attrs.get((cid, "Footprint")) or device_footprints.get(str(attrs.get((cid, "Device"), "")))
            if not fp or str(fp) not in footprints:
                raise ProjectError(
                    f"{context} 元件 {cid} 缺少可读取的封装 {fp}；请在编辑器中更新封装并导出包含本地库的完整工程"
                )
            for r in records(footprints.get(str(fp), ""), f"{context} 封装 {fp}"):
                try:
                    if r[0] == "PAD":
                        board.pads.append(_pad(r, component, nets.get((cid, str(r[5])), "")))
                    elif r[0] == "FILL":
                        layer = int(r[4])
                        if _copper_layer(layer):
                            layer = _component_layer(layer, component)
                            board.copper_polygons.append(
                                CopperPolygon("", layer, _copper_path(r[7], component), "fill", str(r[1]))
                            )
                    elif r[0] == "V3_UNSUPPORTED_IMAGE":
                        _retain_image(board, r[1], component)
                        board.parser_info["unknown_primitives"]["footprint:" + r[0]] += 1
                    elif r[0] == "IMAGE":
                        _retain_image(board, r, component)
                        if (not board.parser_info["image_envelopes"][-1]["known"]
                            or board.parser_info["image_envelopes"][-1]["layer"] in (3, 4)):
                            board.silkscreen_images += 1
                            board.parser_info["silkscreen_images"] += 1
                    elif r[0] not in MIN_FIELDS and r[0] not in METADATA:
                        board.parser_info["unknown_primitives"]["footprint:" + r[0]] += 1
                except (ValueError, TypeError, IndexError, KeyError, OverflowError, RecursionError) as exc:
                    raise ProjectError(f"{context} 元件 {cid} 的封装 {fp} 损坏：{exc}；请更新封装后保存") from exc
        actual_copper_layers = copper_layer_ids(board, configured_copper_layers)
        board.parser_info["copper_layer_count"] = len(actual_copper_layers) or None
        board.parser_info["copper_layer_ids"] = sorted(actual_copper_layers)
        board.parser_info["unknown_primitives"] = dict(board.parser_info["unknown_primitives"])
        board.parser_info["ignored_metadata"] = dict(board.parser_info["ignored_metadata"])
        report_unknown(board)
    return selected


def parse(path: str | Path, pcb=None) -> Board:
    return legacy_board(parse_all(path, pcb))
