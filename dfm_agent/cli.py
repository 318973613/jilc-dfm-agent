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
    p_bom = sub.add_parser("bom"); p_bom.add_argument("source"); p_bom.add_argument("--snapshot",default="data/jlc_parts_snapshot.csv"); p_bom.add_argument("--output")
    p_desktop = sub.add_parser("desktop"); p_desktop.add_argument("project"); p_desktop.add_argument("--dry-run",action="store_true")
    p_render = sub.add_parser("render", help="生成 SVG 几何预览"); p_render.add_argument("project"); p_render.add_argument("--check"); p_render.add_argument("-o", "--output", required=True); p_render.add_argument("--png", nargs="?", const="", metavar="PATH", help="额外输出 PNG，默认与 SVG 同名")
    p_report = sub.add_parser("report", help="生成单文件中文 HTML DFM 报告")
    p_report.add_argument("source", help="工程路径或 Board JSON")
    p_report.add_argument("--profile", choices=["2layer", "4layer", "6layer"], default=None)
    p_report.add_argument("--edge", choices=["cnc", "vcut"], default="cnc")
    p_report.add_argument("--agent", action="store_true", help="加入 Agent 中文解读；无密钥时使用离线模板")
    p_report.add_argument("-o", "--output", required=True, help="HTML 输出路径")
    from dfm_agent.agent.client import VENDOR_CHOICES
    for p in (p_agent, p_report):
        p.add_argument("--vendor", choices=VENDOR_CHOICES, default=None,
                       help="模型厂商，优先于 DFM_VENDOR；无密钥时使用离线模板")
    for p in (p_check, p_agent):
        p.add_argument("--profile", choices=["2layer", "4layer", "6layer"], default=None)
        p.add_argument("--edge", choices=["cnc", "vcut"], default="cnc")
    args = parser.parse_args()
    if args.command == "render":
        from pathlib import Path
        from dfm_agent.parser import parse as parse_project
        from dfm_agent.render import render, convert_png
        board = Board.from_json(args.project) if str(args.project).lower().endswith(".json") else parse_project(args.project)
        report = json.loads(Path(args.check).read_text(encoding="utf-8")) if args.check else None
        output = render(board, args.output, report)
        print(f"SVG 已写入 {output}")
        if args.png is not None:
            png = convert_png(output, args.png or None)
            if png is None:
                print("PNG 未生成：请安装可选 cairosvg 或系统 rsvg-convert；SVG 已保留。", file=sys.stderr)
            else:
                print(f"PNG 已写入 {png}")
        return
    if args.command == "desktop":
        from dfm_agent.desktop import main as desktop_main
        desktop_main(args.project); return
    if args.command == "report":
        from dfm_agent.parser import parse as parse_project
        from dfm_agent.report_html import create_report
        board = Board.from_json(args.source) if str(args.source).lower().endswith(".json") else parse_project(args.source)
        from dfm_agent.agent.client import vendor_context
        with vendor_context(args.vendor):
            output = create_report(board, args.source, args.output, profile=args.profile,
                                   edge=args.edge, agent=args.agent)
        print(f"HTML 报告已写入 {output}")
        return
    if args.command == "agent":
        from dfm_agent.agent.runner import run
        board = Board.from_json(args.project) if str(args.project).lower().endswith(".json") else parse(args.project)
        from dfm_agent.agent.client import OpenAIClient
        try:
            client = OpenAIClient(api=args.api, vendor=args.vendor)
        except ValueError as exc:
            parser.error(str(exc))
        path, _ = run(board,args.request,args.project,client, profile=args.profile, edge=args.edge)
        print(f"报告已写入 {path}")
        return
    if args.command == "bom":
        from dfm_agent.bom import check as bom_check, extract_project
        from pathlib import Path
        source=Path(args.source)
        result=extract_project(source) if source.suffix.lower() not in ('.json',) else json.loads(source.read_text(encoding='utf-8'))
        if args.output: Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        result=bom_check(result,args.snapshot)
        print(json.dumps(result,ensure_ascii=False,indent=2)); return
    board = Board.from_json(args.project) if str(args.project).lower().endswith(".json") else parse(args.project)
    if args.command == "stats": result = stats(board)
    elif args.command == "check": result = check(board,args.rules,args.layers,args.copper,profile=args.profile,edge=args.edge)
    else:
        fix_plan = plan(board,args.rules,args.layers,args.copper)
        _, verification = apply_plan(board,fix_plan,args.rules,args.layers,args.copper)
        result = {"plan":fix_plan,"verification":verification}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
