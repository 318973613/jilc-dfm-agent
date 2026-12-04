import json
import sys
import argparse
from dfm_agent.parser.eprj2 import parse
from dfm_agent.rules.engine import check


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
    parser = argparse.ArgumentParser(prog="python -m dfm_agent")
    sub = parser.add_subparsers(dest="command", required=True)
    p_stats = sub.add_parser("stats"); p_stats.add_argument("project")
    p_check = sub.add_parser("check"); p_check.add_argument("project"); p_check.add_argument("--rules"); p_check.add_argument("--layers",type=int,default=2); p_check.add_argument("--copper",default="1oz")
    args = parser.parse_args()
    board = parse(args.project)
    result = stats(board) if args.command == "stats" else check(board,args.rules,args.layers,args.copper)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
