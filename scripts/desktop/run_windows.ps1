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
    Write-Host '错误：没有找到 Python。'
    Write-Host '下一步：安装 Python 3.10 或更高版本，安装时勾选“Add Python to PATH”，然后重新打开此窗口。'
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
        $relativePaths = @(
            '嘉立创EDA专业版\lceda-pro.exe',
            'JLCEDA Pro\lceda-pro.exe',
            'JLCEDA-Pro\lceda-pro.exe',
            'LcedaPro\lceda-pro.exe',
            'Programs\嘉立创EDA专业版\lceda-pro.exe',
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
    Write-Host '没有在 PATH 或常见安装目录找到 lceda-pro CLI；仍将生成失败原因报告。'
}

$arguments = @('-m', 'dfm_agent.desktop', 'run', '--project', $ProjectPath, '--mode', $Mode)
if ($CliPath) { $arguments += @('--cli', $CliPath) }
if ($OutputDirectory) { $arguments += @('--output', $OutputDirectory) }
if ($DryRun) { $arguments += '--dry-run' }

Write-Host "准备执行嘉立创EDA专业版验证，模式：$Mode（offline：离线写回+桌面复验；cli：客户端写回）。"
Write-Host '会在输出目录创建工程副本；offline 生成 fixed.eprj2，cli 在修改前另存备份。'
Push-Location $repoRoot
try {
    & $pythonCommand.Source @arguments
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $exitCode
