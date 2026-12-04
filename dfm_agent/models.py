from dataclasses import dataclass, field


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


@dataclass
class Pad:
    net: str
    layer: int
    xy: tuple[float, float]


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
