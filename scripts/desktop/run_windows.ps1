[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$ProjectPath,
    [string]$OutputDirectory,
    [string]$CliPath,
    [ValidateSet('offline', 'cli')]
    [string]$Mode = 'offline',
    [switch]$DryRun
)

# Windows PowerShell 5.1 uses the system ANSI encoding for UTF-8 scripts without
# a BOM. This file has a UTF-8 BOM, and child Python output is explicitly UTF-8.
$utf8NoBom = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = $utf8NoBom
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCommand) {
    Write-Host 'Error: Python was not found.'
    Write-Host 'Install Python 3.10+, select Add Python to PATH, then reopen this window.'
    exit 2
}

if (-not $CliPath) {
    $cliCommand = Get-Command lceda-pro.exe -ErrorAction SilentlyContinue
    if (-not $cliCommand) { $cliCommand = Get-Command lceda-pro -ErrorAction SilentlyContinue }
    if ($cliCommand) {
        $CliPath = $cliCommand.Source
    } else {
        $roots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA) |
            Where-Object { $_ -and (Test-Path -LiteralPath $_) }
        $localizedName = -join ([char[]]@(0x5609, 0x7ACB, 0x521B, 0x0045, 0x0044, 0x0041, 0x4E13, 0x4E1A, 0x7248))
        $relativePaths = @(
            "$localizedName\lceda-pro.exe",
            'JLCEDA Pro\lceda-pro.exe',
            'JLCEDA-Pro\lceda-pro.exe',
            'LcedaPro\lceda-pro.exe',
            "Programs\$localizedName\lceda-pro.exe",
            'Programs\JLCEDA Pro\lceda-pro.exe',
            'Programs\lceda-pro\lceda-pro.exe'
        )
        foreach ($root in $roots) {
            foreach ($relative in $relativePaths) {
                $candidate = Join-Path $root $relative
                if (Test-Path -LiteralPath $candidate -PathType Leaf) {
                    $CliPath = (Resolve-Path -LiteralPath $candidate).Path
                    break
                }
            }
            if ($CliPath) { break }
        }
    }
}

if (-not $CliPath) {
    Write-Host 'No lceda-pro CLI found on PATH or in common install locations; the workflow will record its status.'
}

$arguments = @('-m', 'dfm_agent.desktop', 'run', '--project', $ProjectPath, '--mode', $Mode)
if ($CliPath) { $arguments += @('--cli', $CliPath) }
if ($OutputDirectory) { $arguments += @('--output', $OutputDirectory) }
if ($DryRun) { $arguments += '--dry-run' }

Write-Host "Starting desktop verification. Mode: $Mode (offline writeback or client writeback)."
Write-Host 'EPRJ3: pass the project folder or its .eprj3 index; the whole folder is copied and backed up.'
Write-Host 'EPRJ3 always uses offline writeback to fixed.eprj3; native DRC remains pending desktop verification.'
Write-Host 'EPRJ2 offline writes fixed.eprj2; cli backs up the copy before editing.'
Push-Location $repoRoot
try {
    & $pythonCommand.Source @arguments
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $exitCode
