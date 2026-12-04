from dataclasses import dataclass, field
from dataclasses import asdict
import json
from pathlib import Path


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


@dataclass
class Text:
    layer: int
    xy: tuple[float, float]
    text: str
    width: float | None = None
    height: float | None = None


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
            tracks=[Track(x["width"], x["layer"], x["net"], [tuple(p) for p in x["points"]]) for x in data.get("tracks", [])],
            vias=[Via(x["hole"], x["diameter"], x["net"], tuple(x["xy"]), x.get("layer")) for x in data.get("vias", [])],
            pads=[Pad(x["net"], x["layer"], tuple(x["xy"]), x.get("shape"), x.get("width"), x.get("height"), x.get("hole"), x.get("component")) for x in data.get("pads", [])],
            texts=[Text(x["layer"], tuple(x["xy"]), x["text"], x.get("width"), x.get("height")) for x in data.get("texts", [])],
            board_outline=[[tuple(p) for p in poly] for poly in data.get("board_outline", [])], layers=data.get("layers", []), pours=data.get("pours", []), arcs=data.get("arcs", []))

    @classmethod
    def from_json(cls, source):
        if isinstance(source, (str, Path)) and Path(source).exists():
            data = json.loads(Path(source).read_text(encoding="utf-8"))
        else:
            data = json.loads(source)
        return cls.from_dict(data)
