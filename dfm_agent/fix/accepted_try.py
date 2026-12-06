"""Confirmed-move demo workflow, leaving the default quickstart untouched."""

import json
import subprocess
import sys
from pathlib import Path

from dfm_agent.quickstart import _project_hash, generate_demo, generate_demo_eprj3


def run(output, project_format, accept_moves):
    directory = Path(output).expanduser().absolute()
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise FileExistsError(f'请使用空输出目录：{directory}')
    source = directory / f'demo.{project_format}'
    fixed = directory / f'demo_fixed.{project_format}'
    (generate_demo if project_format == 'eprj2' else generate_demo_eprj3)(source)
    digest = _project_hash(source)

    def command(args, filename=None):
        result = subprocess.run([sys.executable, '-m', 'dfm_agent', *map(str, args)],
                                capture_output=True, text=True, check=True)
        if filename:
            (directory / filename).write_text(result.stdout, encoding='utf-8')
            return json.loads(result.stdout)
        return None

    command(['stats', source], 'stats.json')
    before = command(['check', source], 'check_before.json')
    flag = ['--accept-moves=' + accept_moves]
    command(['fix', source, '--dry-run', *flag], 'fix_dry_run.json')
    applied = command(['fix', source, '--apply', '-o', fixed, *flag], 'fix_apply.json')
    after = command(['check', fixed], 'check_after.json')
    command(['render', fixed, '--check', directory / 'check_after.json', '-o', directory / 'demo_fixed.svg'])
    command(['report', fixed, '-o', directory / 'report.html'])
    diff_counts = json.loads((directory / 'diff.json').read_text(encoding='utf-8'))['counts']
    unchanged = digest == _project_hash(source)
    if not unchanged:
        raise RuntimeError('原文件 SHA-256 发生变化')
    summary = dict(violations_before=len(before['violations']), violations_after=len(after['violations']),
                   profile=before['profile'], format=project_format, original_unchanged=unchanged,
                   original_sha256=digest, diff_resolved=diff_counts['resolved'],
                   diff_added=diff_counts['added'], diff_persisting=diff_counts['persisting'])
    (directory / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"完成：违规 {summary['violations_before']} → {summary['violations_after']} 条；原工程 SHA-256 不变。")
    for action in applied['verification']['actions']:
        if action['status'] != 'applied':
            print(f"{action['target']}：{action['reason']}")
    for action in applied.get('writeback', {}).get('manual_actions', []):
        print(f"{action['target']}：{action['reason']}")
    print(f"请打开 {directory / 'report.html'}")
    return summary
