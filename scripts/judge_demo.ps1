# Offline review demo (Windows PowerShell 5.1+ / PowerShell 7).
# Usage: powershell -File scripts/judge_demo.ps1 [-OutputDir PATH]
param([Parameter(Position = 0)][string]$OutputDir)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonBin = if ($env:PYTHON) { $env:PYTHON } else { 'python' }
$savedPath = $env:PYTHONPATH
$savedBytecode = $env:PYTHONDONTWRITEBYTECODE
$savedUtf8 = $env:PYTHONUTF8
$savedConsoleEncoding = [Console]::OutputEncoding
$savedOutputEncoding = $OutputEncoding
# Handle native exit codes explicitly, including under PowerShell 7.3+.
$PSNativeCommandUseErrorActionPreference = $false
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $OutputEncoding = [Console]::OutputEncoding
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONPATH = "$repoRoot;$savedPath"
    # Python resolves junctions/symlinks and honours TMPDIR before any writes.
    $prepare = @'
import sys, tempfile
from pathlib import Path
repo = Path(sys.argv[1]).resolve()
requested = sys.argv[2] if len(sys.argv) > 2 else ''
if requested:
    output = Path(requested).expanduser().resolve()
    if output == repo or repo in output.parents:
        sys.exit('Output directory must be outside the repository')
    output.mkdir(parents=True, exist_ok=False)
else:
    base = Path(tempfile.gettempdir()).resolve()
    if base == repo or repo in base.parents:
        sys.exit('TMPDIR must be outside the repository')
    output = Path(tempfile.mkdtemp(prefix='dfm-judge-', dir=base))
print(output)
'@
    $output = & $pythonBin -c $prepare $repoRoot $OutputDir
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create output directory' }
    Push-Location $output
    try {
        function Invoke-Dfm {
            param([string]$File, [string[]]$CliArgs, [switch]$AllowFailure)
            # Do not use >: Windows PowerShell writes UTF-16 by default.
            & $pythonBin -m dfm_agent @CliArgs | Set-Content -Encoding UTF8 -LiteralPath $File
            if ($LASTEXITCODE -ne 0) {
                if ($AllowFailure) { Write-Warning "doctor failed; continuing. See $output/doctor.txt" }
                else { throw "dfm-agent $CliArgs failed ($LASTEXITCODE)" }
            }
        }
        Write-Host '[1/8] doctor (optional diagnostics)'
        Invoke-Dfm -File 'doctor.txt' -CliArgs @('doctor') -AllowFailure
        Get-Content -LiteralPath 'doctor.txt'
        Write-Host '[2/8] try --format eprj3'
        Invoke-Dfm -File 'try.txt' -CliArgs @('try', '--format', 'eprj3', '-o', "$output/try")
        $sourceProject = "$output/try/demo.eprj3"
        $fixedProject = "$output/demo_fixed.eprj3"
        Write-Host '[3/8] check: text + json + sarif'
        foreach ($format in @('text', 'json', 'sarif')) {
            $ext = if ($format -eq 'text') { 'txt' } else { $format }
            Invoke-Dfm -File "check_before.$ext" -CliArgs @('check', $sourceProject, '--format', $format)
        }
        Write-Host '[4/8] fix --dry-run'
        Invoke-Dfm -File 'fix_dry_run.json' -CliArgs @('fix', $sourceProject, '--dry-run', '--format', 'json')
        Write-Host '[5/8] fix --apply (copy)'
        Invoke-Dfm -File 'fix_apply.json' -CliArgs @('fix', $sourceProject, '--apply', '-o', $fixedProject, '--format', 'json')
        Write-Host '[6/8] check: re-read the saved copy'
        foreach ($format in @('text', 'json', 'sarif')) {
            $ext = if ($format -eq 'text') { 'txt' } else { $format }
            Invoke-Dfm -File "check_after.$ext" -CliArgs @('check', $fixedProject, '--format', $format)
        }
        Write-Host '[7/8] report: HTML comparison'
        Invoke-Dfm -File 'report.txt' -CliArgs @('report', $sourceProject, '--fixed', $fixedProject, '-o', "$output/report.html")
        $before = @((Get-Content -Raw 'check_before.json' | ConvertFrom-Json).violations).Count
        $after = @((Get-Content -Raw 'check_after.json' | ConvertFrom-Json).violations).Count
        @{violations_before = $before; violations_after = $after} | ConvertTo-Json |
            Set-Content -Encoding UTF8 'summary.json'
        Write-Host '[8/8] Summary'
        Write-Host "| Item | Result |`n| --- | --- |"
        Write-Host "| Before violations | $before |`n| After violations | $after |"
        foreach ($name in @('doctor.txt', 'try.txt', 'try/demo.eprj3', 'demo_fixed.eprj3',
            'check_before.txt', 'check_before.json', 'check_before.sarif', 'fix_dry_run.json',
            'fix_apply.json', 'check_after.txt', 'check_after.json', 'check_after.sarif',
            'report.txt', 'report.html', 'summary.json')) {
            Write-Host "| $name | $output/$name |"
        }
        if ($after -ge $before) { throw 'Demo repair did not reduce violations' }
    } finally { Pop-Location }
} finally {
    $env:PYTHONPATH = $savedPath
    $env:PYTHONDONTWRITEBYTECODE = $savedBytecode
    $env:PYTHONUTF8 = $savedUtf8
    [Console]::OutputEncoding = $savedConsoleEncoding
    $OutputEncoding = $savedOutputEncoding
}
