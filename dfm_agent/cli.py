import json
import sys
from dfm_agent.parser.eprj2 import parse


def stats(board):
    return {
        "counts": {"tracks": len(board.tracks), "vias": len(board.vias), "pads": len(board.pads), "texts": len(board.texts), "board_outline": len(board.board_outline)},
        "min_track_width_mm": min((x.width for x in board.tracks), default=None),
        "min_via_hole_mm": min((x.hole for x in board.vias), default=None),
        "min_via_diameter_mm": min((x.diameter for x in board.vias), default=None),
        "layers": sorted(set(board.layers)),
        "units": "mm",
    }


def main():
    if len(sys.argv) != 3 or sys.argv[1] != "stats":
        raise SystemExit("usage: python -m dfm_agent stats <project.eprj2>")
    print(json.dumps(stats(parse(sys.argv[2])), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
