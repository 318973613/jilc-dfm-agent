"""Scoped multi-PCB CLI: python -m dfm_agent.parser {stats,check} PROJECT."""
import argparse
import json
import sys
from dfm_agent.parser import parse_all


def _main(argv=None):
    from dfm_agent.cli import stats, _display_values, _layer_notice
    from dfm_agent.rules.engine import check
    parser = argparse.ArgumentParser(description='只读解析/检查全部 PCB；每板独立输出，序号从 1 开始')
    parser.add_argument('command', choices=['stats', 'check'])
    parser.add_argument('project')
    parser.add_argument('--pcb', help='PCB 的完整名称或从 1 开始的序号；默认全部')
    parser.add_argument('--rules')
    parser.add_argument('--profile', choices=['2layer', '4layer', '6layer'])
    parser.add_argument('--layers', type=int, default=2)
    parser.add_argument('--copper', default='1oz')
    parser.add_argument('--edge', choices=['cnc', 'vcut'], default='cnc')
    parser.add_argument('--debug', action='store_true', help='出错时显示完整异常栈')
    args = parser.parse_args(argv)
    groups = []
    for board in parse_all(args.project, args.pcb):
        points = [p for ring in board.board_outline for p in ring]
        size = [max(p[i] for p in points) - min(p[i] for p in points) for i in (0, 1)] if points else None
        result = stats(board) if args.command == 'stats' else check(board, args.rules, args.layers, args.copper, profile=args.profile, edge=args.edge)
        if args.command == 'check' and args.profile is None:
            notice = _layer_notice(board)
            if notice:
                result['detected_copper_layer_count'] = board.parser_info['copper_layer_count']
                result['layer_notice'] = notice
        groups.append({'pcb': {'index': board.pcb_index, 'name': board.pcb_name, 'id': board.pcb_id},
                       'outline_size_mm': size, 'parser': board.parser_info, 'result': result})
    print(json.dumps(_display_values({'pcb_count': len(groups), 'pcbs': groups}), ensure_ascii=False, indent=2))


def main():
    try:
        _main()
    except Exception as exc:
        if '--debug' in sys.argv:
            import traceback
            traceback.print_exc()
        print(f'错误：{exc}。请检查工程路径、读取权限或用编辑器重新导出；--debug 可显示诊断栈。', file=sys.stderr)
        raise SystemExit(2)


if __name__ == '__main__':
    main()
