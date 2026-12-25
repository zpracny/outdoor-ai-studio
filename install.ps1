# Outdoor AI Studio - installation for Windows 11 (no administrator rights, nothing installed into the system).
# Usage:  powershell -ExecutionPolicy Bypass -File install.ps1 [-Workspace DIR] [-ProjectsDir DIR] [-Codex] [-ForceSkills] [-NoMediaGuard] [-Lang en|cs]
# Safe to run again: an existing configuration is kept, other skills of the same name are not overwritten.
param(
    [string]$Workspace,
    [string]$ProjectsDir,
    [switch]$Codex,
    [switch]$NoClaude,
    [switch]$ForceSkills,
    [switch]$NoQsvTest,
    [switch]$NoMediaGuard,
    [string]$Lang
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'

$py = $null
foreach ($c in @(@('python'), @('py', '-3'))) {
    $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $extra = @($c | Select-Object -Skip 1)
    $ok = & $cmd.Source @extra -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { $py = @{ exe = $cmd.Source; args = $extra }; break }
}
if (-not $py) {
    # Before Python is found the message catalog is not available: English (public default) + Czech line
    Write-Host 'Python 3.10+ was not found. Install it (no administrator rights needed) and run the installation again:'
    Write-Host '  winget install Python.Python.3.13      or  https://www.python.org/downloads/'
    Write-Host '(CS) Python 3.10+ nebyl nalezen - nainstaluj ho (bez prav spravce) a spust instalaci znovu.'
    exit 1
}

$a = @((Join-Path $root 'tools\install.py'))
if ($Workspace) { $a += @('--workspace', $Workspace) }
if ($ProjectsDir) { $a += @('--projects-dir', $ProjectsDir) }
if ($Codex) { $a += '--codex' }
if ($NoClaude) { $a += '--no-claude' }
if ($ForceSkills) { $a += '--force-skills' }
if ($NoQsvTest) { $a += '--no-qsv-test' }
if ($NoMediaGuard) { $a += '--no-media-guard' }
if ($Lang) { $a += @('--lang', $Lang) }
& $py.exe @($py.args) @a
exit $LASTEXITCODE
