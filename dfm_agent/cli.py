import json
import sys
import argparse
from dfm_agent.parser.eprj2 import parse
from dfm_agent.rules.engine import check
from dfm_agent.models import Board
from dfm_agent.fix import plan, apply_plan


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
    p_fix = sub.add_parser("fix"); p_fix.add_argument("project"); p_fix.add_argument("--dry-run",action="store_true"); p_fix.add_argument("--rules"); p_fix.add_argument("--layers",type=int,default=2); p_fix.add_argument("--copper",default="1oz")
    p_agent = sub.add_parser("agent"); p_agent.add_argument("project"); p_agent.add_argument("request"); p_agent.add_argument("--api",choices=["chat","responses"],default="chat")
    args = parser.parse_args()
    if args.command == "agent":
        from dfm_agent.agent.runner import run
        board = Board.from_json(args.project) if str(args.project).lower().endswith(".json") else parse(args.project)
        from dfm_agent.agent.client import OpenAIClient
        path, _ = run(board,args.request,args.project,OpenAIClient(api=args.api))
        print(f"报告已写入 {path}")
        return
    board = Board.from_json(args.project) if str(args.project).lower().endswith(".json") else parse(args.project)
    if args.command == "stats": result = stats(board)
    elif args.command == "check": result = check(board,args.rules,args.layers,args.copper)
    else:
        fix_plan = plan(board,args.rules,args.layers,args.copper)
        _, verification = apply_plan(board,fix_plan,args.rules,args.layers,args.copper)
        result = {"plan":fix_plan,"verification":verification}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
