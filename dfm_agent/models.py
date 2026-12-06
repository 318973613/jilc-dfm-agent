import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path


def point_polygon_distance(point, polygon):
    """Unsigned distance to a filled simple polygon in mm (concave is valid).

    Vertices are board coordinates, with optional repeated closing vertex.
    Interior and boundary points return zero. No bounding-box approximation.
    Shared by geometry consumers; an absent outline is never safe geometry.
    """
    if len(set(polygon)) < 3:
        raise ValueError("多边形焊盘轮廓至少需要三个不同顶点")
    x, y = point
    inside = False
    distance = float("inf")
    for a, b in zip(polygon, [*polygon[1:], polygon[0]], strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy))) if dx or dy else 0
        distance = min(distance, math.hypot(x - a[0] - t * dx, y - a[1] - t * dy))
        if (a[1] > y) != (b[1] > y) and x < a[0] + (y - a[1]) * dx / dy:
            inside = not inside
    return 0.0 if inside else distance


@dataclass
class Track:
    width: float
    layer: int
    net: str
    points: list[tuple[float, float]]


@dataclass
class Via:
    hole: float
    diameter: float
    net: str
    xy: tuple[float, float]
    layer: int | None = None


@dataclass
class Pad:
    net: str
    layer: int
    xy: tuple[float, float]
    shape: str | None = None
    width: float | None = None
    height: float | None = None
    hole: float | None = None
    component: str | None = None
    # Actual copper outline in board mm, not pad-local coordinates or a hull.
    polygon: list[tuple[float, float]] = field(default_factory=list)
    rotation_degrees: float = 0
    # Conservative non-negative bound from the available solder-mask expansion
    # fields; None means the source format did not provide the value.
    mask_expansion_mm: float | None = None


@dataclass
class Text:
    layer: int
    xy: tuple[float, float]
    text: str
    width: float | None = None
    height: float | None = None
    # Approximate axis-aligned text bounds in board mm; None if geometry data
    # needed for the approximation is unavailable.
    bbox_mm: list[float] | None = field(default=None, compare=False)


@dataclass
class CopperPolygon:
    net: str
    layer: int
    rings: list[list[tuple[float, float]]]
    kind: str = "fill"
    source_id: str | None = None


@dataclass
class Board:
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    pads: list[Pad] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)
    board_outline: list[list[tuple[float, float]]] = field(default_factory=list)
    layers: list[str] = field(default_factory=list)
    pours: list[dict] = field(default_factory=list)
    arcs: list[dict] = field(default_factory=list)
    copper_polygons: list[CopperPolygon] = field(default_factory=list)
    silkscreen_images: int = 0

    # Raw per-PCB NET declaration spellings, including the empty net if declared.
    net_table_names: list[str] = field(default_factory=list)
    net_table_status: str = "unknown"

    def to_dict(self):
        return asdict(self)

    def to_json(self, path=None):
        value = json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
        if path is not None:
            Path(path).write_text(value, encoding="utf-8")
        return value

    @classmethod
    def from_dict(cls, data):
        return cls(
            tracks=[
                Track(x["width"], x["layer"], x["net"], [tuple(p) for p in x["points"]]) for x in data.get("tracks", [])
            ],
            vias=[
                Via(x["hole"], x["diameter"], x["net"], tuple(x["xy"]), x.get("layer")) for x in data.get("vias", [])
            ],
            pads=[
                Pad(
                    x["net"],
                    x["layer"],
                    tuple(x["xy"]),
                    x.get("shape"),
                    x.get("width"),
                    x.get("height"),
                    x.get("hole"),
                    x.get("component"),
                    [tuple(p) for p in x.get("polygon", [])],
                    x.get("rotation_degrees", 0),
                    x.get("mask_expansion_mm"),
                )
                for x in data.get("pads", [])
            ],
            texts=[
                Text(
                    x["layer"], tuple(x["xy"]), x["text"], x.get("width"), x.get("height"),
                    x.get("bbox_mm"),
                )
                for x in data.get("texts", [])
            ],
            board_outline=[[tuple(p) for p in poly] for poly in data.get("board_outline", [])],
            layers=data.get("layers", []),
            pours=data.get("pours", []),
            arcs=data.get("arcs", []),
            copper_polygons=[
                CopperPolygon(
                    x["net"],
                    x["layer"],
                    [[tuple(p) for p in ring] for ring in x["rings"]],
                    x.get("kind", "fill"),
                    x.get("source_id"),
                )
                for x in data.get("copper_polygons", [])
            ],
            silkscreen_images=data.get("silkscreen_images", 0),
            net_table_names=data.get("net_table_names", []),
            net_table_status=data.get("net_table_status", "unknown"),
        )

    @classmethod
    def from_json(cls, source):
        if isinstance(source, str) and source.lstrip().startswith("{"):
            return cls.from_dict(json.loads(source))
        if isinstance(source, (str, Path)) and Path(source).exists():
            data = json.loads(Path(source).read_text(encoding="utf-8"))
        else:
            data = json.loads(source)
        return cls.from_dict(data)
