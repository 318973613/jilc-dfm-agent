"""Review scripts exercise the public offline CLI without dirtying the checkout."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _git_status():
    return subprocess.check_output(
        ['git', 'status', '--porcelain', '--untracked-files=all'], cwd=ROOT, text=True
    )


@pytest.mark.skipif(shutil.which('bash') is None, reason='bash is unavailable')
@pytest.mark.parametrize('explicit_output,doctor_fails', [(False, False), (True, False), (True, True)])
def test_bash_demo_is_offline_and_preserves_checkout(tmp_path, explicit_output, doctor_fails):
    status = _git_status()
    env = os.environ.copy()
    for name in list(env):
        if name.endswith('API_KEY'):
            env.pop(name)
    env.update(TMPDIR=str(tmp_path), PYTHON=sys.executable)
    if doctor_fails:
        wrapper = tmp_path / 'python wrapper'
        wrapper.write_text(
            '#!/usr/bin/env bash\n'
            'if [[ "${3:-}" == doctor ]]; then echo "simulated doctor failure"; exit 7; fi\n'
            f'exec {shlex.quote(sys.executable)} "$@"\n',
            encoding='utf-8',
        )
        wrapper.chmod(0o755)
        env['PYTHON'] = str(wrapper)
    args = ['bash', str(ROOT / 'scripts/judge_demo.sh')]
    if explicit_output:
        args.append(str(tmp_path / 'review output'))
    result = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, encoding='utf-8', timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    if doctor_fails:
        assert 'doctor failed; continuing' in result.stderr
    before = int(re.search(r'\| Before violations \| (\d+) \|', result.stdout)[1])
    after = int(re.search(r'\| After violations \| (\d+) \|', result.stdout)[1])
    assert before > after
    report = Path(re.search(r'\| report.html \| (.*?) \|', result.stdout)[1])
    assert report.is_relative_to(tmp_path)
    assert '<html' in report.read_text(encoding='utf-8')
    output = report.parent
    for phase, count in [('before', before), ('after', after)]:
        assert (output / f'check_{phase}.txt').stat().st_size > 0
        check = json.loads((output / f'check_{phase}.json').read_text(encoding='utf-8'))
        assert len(check['violations']) == count
        sarif = json.loads((output / f'check_{phase}.sarif').read_text(encoding='utf-8'))
        assert sarif['version'] == '2.1.0'
    for name in ('doctor.txt', 'fix_dry_run.json', 'fix_apply.json', 'summary.json'):
        assert (output / name).stat().st_size > 0
    assert (output / 'try/demo.eprj3/demo.eprj3').is_file()
    assert (output / 'demo_fixed.eprj3/demo.eprj3').is_file()
    assert _git_status() == status


def test_powershell_has_the_same_offline_steps():
    path = ROOT / 'scripts/judge_demo.ps1'
    assert path.is_file()
    script = path.read_text(encoding='utf-8')
    for keyword in (
        'doctor', 'try', 'eprj3', 'check', 'text', 'json', 'sarif', '--dry-run', '--apply',
        'report', '--fixed', 'report.html', 'Before violations', 'After violations',
        'TMPDIR', 'OutputDir', 'PYTHONDONTWRITEBYTECODE', 'LASTEXITCODE', 'AllowFailure',
    ):
        assert keyword in script
    assert "'--agent'" not in script
