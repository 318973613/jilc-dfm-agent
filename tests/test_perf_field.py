"""Field check profiler and exact JSON comparator; runnable without pytest.

python tests/test_perf_field.py measure --output /tmp/field-before
python tests/test_perf_field.py measure --output /tmp/field-after
python tests/test_perf_field.py compare /tmp/field-before /tmp/field-after
"""

import argparse
import cProfile
import hashlib
import json
import platform
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dfm_agent.parser import parse_all  # noqa: E402
from dfm_agent.rules.engine import check  # noqa: E402


def canonical(items):
    return sorted(json.dumps(v, sort_keys=True, ensure_ascii=False) for v in items)


def measure(root, output):
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in sorted(root.iterdir()):
        if path.suffix.lower() not in {'.epro', '.epro2', '.epru', '.eprj2', '.eprj3'}:
            continue
        for pcb in ('1', '2'):
            row = dict(project=path.name, pcb=pcb, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            try:
                started = perf_counter()
                boards = parse_all(path, pcb)
                row['parse_seconds'] = perf_counter() - started
            except ValueError as exc:
                row['unavailable'] = str(exc)
            else:
                assert len(boards) == 1
                board = boards[0]
                started = perf_counter()
                result = check(board)
                row['seconds'] = perf_counter() - started
                profiler = cProfile.Profile()
                profiled = profiler.runcall(check, board)
                assert canonical(result['violations']) == canonical(profiled['violations'])
                stem = f'{len(rows):02d}'
                profiler.dump_stats(str(output / f'{stem}.prof'))
                (output / f'{stem}.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
                row.update(result=f'{stem}.json', profile=f'{stem}.prof', violations=len(result['violations']))
            rows.append(row)
            (output / 'results.json').write_text(json.dumps(dict(platform=platform.platform(),
                                                               python=sys.version, rows=rows), indent=2))
            print(json.dumps(row, ensure_ascii=False), flush=True)


def compare(before, after):
    first, second = [json.loads((p / 'results.json').read_text())['rows'] for p in (before, after)]
    assert len(first) == len(second)
    for a, b in zip(first, second, strict=True):
        for key in ('project', 'pcb', 'sha256', 'unavailable'):
            assert a.get(key) == b.get(key), (key, a, b)
        if 'unavailable' in a:
            continue
        av, bv = [json.loads((p / row['result']).read_text()) for p, row in ((before, a), (after, b))]
        assert canonical(av.pop('violations')) == canonical(bv.pop('violations')), (a['project'], a['pcb'])
        assert av == bv
        print(f"{a['project']} PCB {a['pcb']}: {a['violations']} identical; "
              f"{a['seconds']:.6f}s -> {b['seconds']:.6f}s", flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('measure')
    run.add_argument('--root', type=Path, default=Path('/workspace/work/fieldtest'))
    run.add_argument('--output', type=Path, required=True)
    diff = sub.add_parser('compare')
    diff.add_argument('before', type=Path)
    diff.add_argument('after', type=Path)
    args = parser.parse_args()
    if args.command == 'measure':
        measure(args.root, args.output)
    else:
        compare(args.before, args.after)
