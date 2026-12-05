"""Dependency-free SVG preview of the geometry actually present in a Board.

All model lengths are millimetres. EDA Cartesian Y points up; only the SVG
viewport flips Y. Missing parser geometry is never reconstructed here.
"""

from __future__ import annotations

import math
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from dfm_agent.models import Board

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
COLORS = {1: "#c73535", 2: "#286cc4", 3: "#755500", 4: "#6c549c", 11: "#273b34"}
RULE_NAMES = {
    "min_track_width": "走线宽度不足",
    "min_clearance": "走线间距不足",
    "min_via_hole": "过孔孔径不足",
    "min_via_annular_ring": "过孔焊环不足",
    "min_silk_width": "丝印线宽不足",
    "min_silk_height": "丝印字高不足",
    "copper_to_board_edge": "铜到板边距离不足",
    "outside_board": "走线与板边相交",
    "via_hole_spacing": "过孔孔间距不足",
    "pth_hole_spacing": "焊盘孔间距不足",
    "drill_to_board_edge": "孔壁到板边距离不足",
    "pad_track_clearance": "焊盘与走线间距不足",
    "silk_pad_overlap": "丝印与焊盘重叠",
    "via_board_edge": "过孔到板边距离不足",
    "acute_trace_angle": "走线锐角",
    "isolated_short_trace": "孤立短走线",
    "min_pth_annular_ring": "插件孔焊环不足",
}


def _n(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("坐标和尺寸必须是有限数值")
    return f"{value:.9g}"


def _clean(value):
    # XML 1.0 cannot encode most control characters, even as character refs.
    return "".join(
        c
        for c in str(value)
        if c in "\t\n\r" or 0x20 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF
    )


def _el(parent, tag, text=None, **attrs):
    node = ET.SubElement(parent, f"{{{NS}}}{tag}", {k.replace("_", "-"): _clean(v) for k, v in attrs.items()})
    if text is not None:
        node.text = _clean(text)
    return node


def _color(layer):
    return COLORS.get(layer, "#777777")


def _points(points):
    return " ".join(f"{_n(x)},{_n(y)}" for x, y in points)


def _arc(arc):
    """SVG path and conservative bounds for a signed Cartesian sweep in degrees."""
    x1, y1 = arc["start"]
    x2, y2 = arc["end"]
    angle = float(arc["angle"])
    chord = math.hypot(x2 - x1, y2 - y1)
    if chord == 0 or not 0 < abs(angle) < 360:
        raise ValueError("圆弧需要不同端点及绝对值在 0~360 度之间的 angle")
    radius = chord / (2 * math.sin(math.radians(abs(angle)) / 2))
    offset = chord / (2 * math.tan(math.radians(angle) / 2))
    cx = (x1 + x2) / 2 - (y2 - y1) / chord * offset
    cy = (y1 + y2) / 2 + (x2 - x1) / chord * offset
    path = (
        f"M {_n(x1)} {_n(y1)} A {_n(radius)} {_n(radius)} 0 {int(abs(angle) > 180)} {int(angle > 0)} {_n(x2)} {_n(y2)}"
    )
    return path, [(cx - radius, cy - radius), (cx + radius, cy + radius)]


def _pour_loops(pour):
    """Accept millimetre point loops, not opaque/native unscaled command streams."""
    path = pour.get("points", pour.get("path", []))
    if not isinstance(path, (list, tuple)) or not path:
        return []

    def is_point(p):
        return isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(x, (int, float)) for x in p)

    if all(is_point(p) for p in path):
        return [path]
    if all(isinstance(loop, (list, tuple)) and loop and all(is_point(p) for p in loop) for loop in path):
        return path
    return []


def _location(board, violation):
    xy = violation.get("location")
    if isinstance(xy, (list, tuple)) and len(xy) == 2:
        return xy
    # Findings without locations can still be anchored to a known Board object.
    for ref in str(violation.get("object", "")).split("/"):
        kind, _, index = ref.partition(":")
        collection = {"track": board.tracks, "via": board.vias, "pad": board.pads, "text": board.texts}.get(kind)
        if collection is not None and index.isdigit() and int(index) < len(collection):
            obj = collection[int(index)]
            return (obj.points[0] if obj.points else None) if kind == "track" else obj.xy
    return None


def _drill_segment(board, violation):
    """Use finding evidence to connect hole centers or the nearest outline point."""
    rule = violation.get("rule_id")
    if rule in ("via_hole_spacing", "pth_hole_spacing"):
        objects = violation.get("objects", [])
        if len(objects) == 2:
            points = [_location(board, obj) for obj in objects]
        else:
            points = [_location(board, {"object": ref}) for ref in violation.get("object", "").split("/")]
        if len(points) == 2 and all(point is not None for point in points):
            return points
    elif rule == "drill_to_board_edge":
        xy = _location(board, violation)
        edge = violation.get("edge_segment_mm")
        if xy is not None and edge is not None and len(edge) == 2:
            (ax, ay), (bx, by) = edge
            dx, dy = bx - ax, by - ay
            length_squared = dx * dx + dy * dy
            t = max(0, min(1, ((xy[0] - ax) * dx + (xy[1] - ay) * dy) / length_squared)) if length_squared else 0
            return [xy, (ax + t * dx, ay + t * dy)]
    return None


def render_svg(board: Board, check: dict | None = None) -> str:
    """Return a standalone, UTF-8-ready SVG with optional check JSON findings."""
    violations = (check or {}).get("violations", [])
    heuristics = (check or {}).get("heuristics", [])
    root = ET.Element(
        f"{{{NS}}}svg",
        {"version": "1.1", "role": "img", "font-family": "sans-serif", "aria-labelledby": "title description"},
    )
    _el(root, "title", "PCB 几何与 DFM 违规预览", id="title")
    _el(root, "desc", "单位毫米；X 向右、Y 向上。几何来自 Board，缺失数据不补画。", id="description")
    geometry = _el(root, "g", id="geometry", data_units="mm", data_y_axis="up")
    bounds = []
    notes = []

    def include(points, radius=0):
        for x, y in points:
            # Validate before using coordinates in viewBox calculations.
            _n(x)
            _n(y)
            bounds.extend(((x - radius, y - radius), (x + radius, y + radius)))

    for i, poly in enumerate(board.copper_polygons):
        rings = _pour_loops({"points": poly.rings})
        if not rings:
            notes.append(f"铜多边形 {i + 1} 路径未归一，未绘制")
            continue
        d = " ".join("M " + _points(ring) + " Z" for ring in rings)
        g = _el(
            geometry,
            "g",
            id=f"copper-polygon-{i}",
            **{"class": "copper-polygon"},
            data_layer=poly.layer,
            data_net=poly.net,
            data_kind=poly.kind,
        )
        _el(g, "title", f"{poly.kind} 铜多边形 {poly.source_id or i}，网络 {poly.net}，层 {poly.layer}")
        _el(
            g,
            "path",
            d=d,
            fill=_color(poly.layer),
            fill_opacity="0.38",
            fill_rule="evenodd",
            stroke=_color(poly.layer),
            stroke_width="0.08",
        )
        include([p for ring in rings for p in ring])

    # Pours are outlines only: no claim to represent a solved copper fill.
    for i, pour in enumerate(board.pours):
        loops = _pour_loops(pour)
        if not loops:
            notes.append(f"铺铜 {i + 1} 路径未归一，未绘制")
            continue
        layer = pour.get("layer", 1)
        g = _el(geometry, "g", id=f"pour-{i}", **{"class": "pour"}, data_layer=layer)
        for loop in loops:
            _el(
                g,
                "polygon",
                points=_points(loop),
                fill="none",
                stroke=_color(layer),
                stroke_width="0.12",
                stroke_dasharray="0.6 0.4",
            )
            include(loop, 0.06)

    # ARC parser records may also have a chord in Board.tracks. Render that
    # object's curve once, while keeping its original track index for findings.
    arc_tracks = {}
    used_arcs = set()
    for ai, arc in enumerate(board.arcs):
        for ti, track in enumerate(board.tracks):
            if (
                ti not in arc_tracks
                and track.layer == arc.get("layer")
                and len(track.points) == 2
                and track.width == arc.get("width")
                and (
                    track.points == [tuple(arc["start"]), tuple(arc["end"])]
                    or track.points == [tuple(arc["end"]), tuple(arc["start"])]
                )
            ):
                arc_tracks[ti] = arc
                used_arcs.add(ai)
                break
    for i, track in sorted(enumerate(board.tracks), key=lambda item: item[1].layer == 1):
        if not track.points:
            continue
        attrs = {
            "id": f"track-{i}",
            "class": "track" if track.layer in (1, 2) else "board-outline" if track.layer == 11 else "layer-line",
            "data-layer": str(track.layer),
            "fill": "none",
            "stroke": _color(track.layer),
            "stroke-width": _n(track.width),
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
        }
        if i in arc_tracks:
            d, box = _arc(arc_tracks[i])
            node = _el(geometry, "path", d=d, **attrs)
            include(box, track.width / 2)
        else:
            node = _el(geometry, "polyline", points=_points(track.points), **attrs)
            include(track.points, track.width / 2)
        _el(node, "title", f"走线 {i}，网络 {track.net}，线宽 {_n(track.width)} mm")
    for i, arc in enumerate(board.arcs):
        if i in used_arcs:
            continue
        d, box = _arc(arc)
        layer = arc.get("layer", 11)
        width = arc.get("width", 0.15)
        _el(
            geometry,
            "path",
            d=d,
            id=f"arc-{i}",
            **{"class": "board-outline" if layer == 11 else "track"},
            data_layer=layer,
            fill="none",
            stroke=_color(layer),
            stroke_width=_n(width),
        )
        include(box, width / 2)
    for i, poly in enumerate(board.board_outline):
        _el(
            geometry,
            "polyline",
            id=f"outline-{i}",
            **{"class": "board-outline"},
            points=_points(poly),
            fill="none",
            stroke=COLORS[11],
            stroke_width="0.18",
            stroke_linejoin="round",
        )
        include(poly, 0.09)

    for i, pad in enumerate(board.pads):
        x, y = pad.xy
        g = _el(geometry, "g", id=f"pad-{i}", **{"class": "pad"}, data_layer=pad.layer)
        _el(g, "title", f"焊盘 {i}，网络 {pad.net}，形状 {pad.shape}")
        w, h = pad.width, pad.height
        shape = (pad.shape or "").upper()
        if w and h and shape in ("ELLIPSE", "ROUND", "CIRCLE", "OVAL", "OBLONG", "RECT", "RECTANGLE"):
            if shape in ("RECT", "RECTANGLE", "OVAL", "OBLONG"):
                attrs = {"rx": _n(min(w, h) / 2)} if shape in ("OVAL", "OBLONG") else {}
                _el(
                    g,
                    "rect",
                    x=_n(x - w / 2),
                    y=_n(y - h / 2),
                    width=_n(w),
                    height=_n(h),
                    fill=_color(pad.layer),
                    **attrs,
                )
            else:
                _el(g, "ellipse", cx=_n(x), cy=_n(y), rx=_n(w / 2), ry=_n(h / 2), fill=_color(pad.layer))
            include([(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)])
        else:
            # A cross means unknown geometry, not a fabricated 0.5mm pad.
            g.set("data-geometry", "unknown")
            _el(
                g,
                "path",
                d=f"M {_n(x - 0.3)} {_n(y)} h .6 M {_n(x)} {_n(y - 0.3)} v .6",
                stroke=_color(pad.layer),
                stroke_width="0.08",
            )
            include([pad.xy], 0.3)
            notes.append(f"焊盘 {i + 1} 形状或尺寸缺失，仅标中心")
        if pad.hole:
            _el(g, "circle", cx=_n(x), cy=_n(y), r=_n(pad.hole / 2), fill="#ffffff", **{"class": "drill"})
            include([pad.xy], pad.hole / 2)
    for i, via in enumerate(board.vias):
        x, y = via.xy
        g = _el(geometry, "g", id=f"via-{i}", **{"class": "via"})
        _el(g, "title", f"过孔 {i}，外径 {_n(via.diameter)} mm，孔径 {_n(via.hole)} mm")
        _el(g, "circle", cx=_n(x), cy=_n(y), r=_n(via.diameter / 2), fill="#927025")
        _el(g, "circle", cx=_n(x), cy=_n(y), r=_n(via.hole / 2), fill="#ffffff", **{"class": "drill"})
        include([via.xy], via.diameter / 2)

    for i, text in enumerate(board.texts):
        x, y = text.xy
        height = text.height if text.height and text.height > 0 else 1.0
        lines = text.text.replace("\\n", "\n").splitlines() or [""]
        g = _el(geometry, "g", transform=f"translate({_n(x)} {_n(y)}) scale(1 -1)")
        node = _el(
            g,
            "text",
            id=f"text-{i}",
            **{"class": "silkscreen"},
            data_layer=text.layer,
            x="0",
            y="0",
            font_size=_n(height),
            fill=_color(text.layer),
        )
        if not text.height or text.height <= 0:
            node.set("data-font-size-fallback", "1mm")
        for j, line in enumerate(lines):
            _el(node, "tspan", line, x="0", y=_n(j * height * 1.3))
        # Show the exact anchor even if the text's font metrics are unavailable.
        _el(
            g,
            "path",
            d="M -.2 0 h .4 M 0 -.2 v .4",
            stroke=_color(text.layer),
            stroke_width="0.06",
            **{"class": "text-anchor"},
        )
        include([(x, y + height), (x + max(map(len, lines)) * height, y - len(lines) * height * 1.3)])
    locations = [_location(board, v) for v in violations]
    heuristic_locations = [_location(board, finding) for finding in heuristics]
    drill_segments = [_drill_segment(board, v) for v in violations]
    for segment in drill_segments:
        if segment is not None:
            include(segment)
    for xy in locations:
        if xy is not None:
            include([xy])
    for xy in heuristic_locations:
        if xy is not None:
            include([xy])
    if not bounds:
        bounds = [(0, 0), (10, 10)]
    xmin, xmax = min(p[0] for p in bounds), max(p[0] for p in bounds)
    ymin, ymax = min(p[1] for p in bounds), max(p[1] for p in bounds)
    spanx, spany = max(xmax - xmin, 1), max(ymax - ymin, 1)
    scale = min(800 / spanx, 680 / spany)
    height = max(760, 230 + (len(violations) + len(heuristics)) * 58 + len(notes) * 24)
    root.set("width", "1200")
    root.set("height", str(height))
    root.set("viewBox", f"0 0 1200 {height}")
    root.insert(2, ET.Element(f"{{{NS}}}rect", {"width": "1200", "height": str(height), "fill": "#ffffff"}))
    geometry.set(
        "transform", f"translate({_n(30 - xmin * scale)} {_n(40 + ymax * scale)}) scale({_n(scale)} {_n(-scale)})"
    )
    listing_offset = 26 if heuristics else 0
    for i, (v, xy) in enumerate(zip(violations, locations, strict=False), 1):
        if xy is None:
            continue
        x, y = xy
        color = "#c32677" if v.get("severity") == "error" else "#d07400"
        g = _el(geometry, "g", id=f"violation-{i}", **{"class": "violation"}, data_rule=v.get("rule_id", ""))
        _el(g, "title", f"{i}. {RULE_NAMES.get(v.get('rule_id'), '未识别规则')}：{v.get('object', '')}")
        segment = drill_segments[i - 1]
        if segment is not None:
            (ax, ay), (bx, by) = segment
            _el(
                g,
                "line",
                **{"class": "drill-distance"},
                x1=_n(ax),
                y1=_n(ay),
                x2=_n(bx),
                y2=_n(by),
                stroke=color,
                stroke_width=_n(1.8 / scale),
            )
            if v.get("measured_mm") is not None:
                measurement = _el(g, "g", transform=f"translate({_n((ax + bx) / 2)} {_n((ay + by) / 2)}) scale(1 -1)")
                _el(
                    measurement,
                    "text",
                    f"{_n(v['measured_mm'])} mm",
                    **{"class": "drill-measurement"},
                    x="0",
                    y=_n(-12 / scale),
                    text_anchor="middle",
                    font_size=_n(12 / scale),
                    fill=color,
                )
        _el(g, "circle", cx=_n(x), cy=_n(y), r=_n(9 / scale), fill="none", stroke=color, stroke_width=_n(1.8 / scale))
        label = _el(g, "g", transform=f"translate({_n(x)} {_n(y)}) scale(1 -1)")
        _el(
            label,
            "text",
            str(i),
            x="0",
            y="0",
            text_anchor="middle",
            dominant_baseline="central",
            font_size=_n(10 / scale),
            fill=color,
        )

    legend = _el(root, "g", id="legend", transform="translate(870 32)", fill="#25352e", font_size="14")
    _el(legend, "text", "PCB 几何预览", x="0", y="0", font_size="20")
    _el(legend, "text", "单位：mm；X 向右，Y 向上", x="0", y="28")
    for j, (name, color) in enumerate(
        (
            ("顶层走线/填充", COLORS[1]),
            ("底层走线/填充", COLORS[2]),
            ("板框（按解析数据）", COLORS[11]),
            ("过孔 / 焊盘 / 丝印锚点", "#927025"),
        )
    ):
        _el(legend, "line", x1="0", x2="22", y1=str(54 + j * 23), y2=str(54 + j * 23), stroke=color, stroke_width="3")
        _el(legend, "text", name, x="32", y=str(59 + j * 23))
    _el(
        legend,
        "text",
        f"违规：{len(violations)} 项" if check is not None else "未加载检查报告",
        x="0",
        y="160",
        font_weight="bold",
    )
    for i, (v, xy) in enumerate(zip(violations, locations, strict=False), 1):
        y = 190 + listing_offset + (i - 1) * 58
        color = "#c32677" if v.get("severity") == "error" else "#d07400"
        _el(
            legend,
            "text",
            f"{i}. {RULE_NAMES.get(v.get('rule_id'), '未识别规则')}" + ("（无坐标）" if xy is None else ""),
            x="0",
            y=str(y),
            fill=color,
        )
        _el(legend, "text", str(v.get("object", "")), x="16", y=str(y + 18), font_size="12")
        detail = f"{v.get('measured_mm', '?')} / {v.get('threshold_mm', '?')}" + (
            " 度" if v.get("rule_id") == "acute_trace_angle" else " mm"
        )
        _el(legend, "text", detail, x="16", y=str(y + 35), font_size="12")
    if heuristics:
        _el(
            legend,
            "text",
            f"启发式提示：{len(heuristics)} 项（非制造违规）",
            x="0",
            y="180",
            fill="#7e3fb2",
            font_weight="bold",
        )
    for i, (finding, xy) in enumerate(zip(heuristics, heuristic_locations, strict=False), 1):
        if xy is not None:
            x, y = xy
            marker = _el(
                geometry,
                "g",
                id=f"heuristic-{i}",
                **{"class": "heuristic"},
                data_rule=finding.get("rule_id", ""),
            )
            angle = finding.get("angle_degrees", finding.get("measured_degrees", "?"))
            _el(marker, "title", f"H{i}. 锐角顶点，角度 {angle}°；非制造违规")
            _el(
                marker,
                "circle",
                cx=_n(x),
                cy=_n(y),
                r=_n(12 / scale),
                fill="#ffffff",
                fill_opacity="0.8",
                stroke="#7e3fb2",
                stroke_width=_n(2 / scale),
            )
            _el(marker, "circle", cx=_n(x), cy=_n(y), r=_n(2.5 / scale), fill="#7e3fb2")
        y = 190 + listing_offset + (len(violations) + i - 1) * 58
        angle = finding.get("angle_degrees", finding.get("measured_degrees", "?"))
        _el(
            legend,
            "text",
            f"H{i}. 锐角 {angle}°" + ("（无坐标）" if xy is None else ""),
            x="0",
            y=str(y),
            fill="#7e3fb2",
        )
        _el(legend, "text", str(finding.get("object", "")), x="16", y=str(y + 18), font_size="12")
        if xy is not None:
            _el(legend, "text", f"顶点 ({_n(xy[0])}, {_n(xy[1])}) mm", x="16", y=str(y + 35), font_size="12")
    for j, note in enumerate(notes):
        _el(
            legend,
            "text",
            note,
            x="0",
            y=str(190 + listing_offset + (len(violations) + len(heuristics)) * 58 + j * 24),
            font_size="12",
        )
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def render(board: Board, output: str | Path, check: dict | None = None) -> Path:
    """Write an SVG; never modify the input Board or report."""
    output = Path(output)
    output.write_text(render_svg(board, check), encoding="utf-8")
    return output


def convert_png(svg: str | Path, output: str | Path | None = None) -> Path | None:
    """Use an installed optional converter; return None if neither is present."""
    svg = Path(svg)
    output = Path(output) if output is not None else svg.with_suffix(".png")
    if svg.resolve() == output.resolve():
        raise ValueError("PNG 输出不能覆盖 SVG")
    try:
        import cairosvg
    except ImportError:
        converter = shutil.which("rsvg-convert")
        if not converter:
            return None
        subprocess.run([converter, "-o", str(output), str(svg)], check=True, capture_output=True)
    else:
        cairosvg.svg2png(url=str(svg), write_to=str(output))
    return output
