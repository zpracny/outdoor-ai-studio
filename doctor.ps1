# Outdoor AI Studio - environment check. Usage: powershell -ExecutionPolicy Bypass -File doctor.ps1 [doctor options]
# Hardware facts (CPU, RAM, GPU, free disk) come from Windows here; Python, FFmpeg, filters, QSV test, font and
# configuration are checked by `python run_studio.py doctor` (studio/doctor.py), which writes reports\hardware.json.
# No path of a particular computer is assumed. Nothing is installed or changed on the system.
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'

function Find-Python {
    foreach ($c in @(@('python'), @('py', '-3'))) {
        $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $exe = $cmd.Source
        $extra = @($c | Select-Object -Skip 1)
        $v = & $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v) { return @{ exe = $exe; args = $extra; version = "$v".Trim() } }
    }
    return $null
}

$hw = [ordered]@{}
try {
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    $cs = Get-CimInstance Win32_ComputerSystem
    $hw.cpu = $cpu.Name; $hw.cores = $cpu.NumberOfCores; $hw.threads = $cpu.NumberOfLogicalProcessors
    $hw.ram_gb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
    $hw.gpu = @(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name)
    $hw.disks = @(Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Used -ne $null } |
        ForEach-Object { [ordered]@{ drive = $_.Name; free_gb = [math]::Round($_.Free / 1GB, 1) } })
} catch { $hw.error = "$_" }

$py = Find-Python
if (-not $py) {
    # Before Python is found the message catalog is not available: English (public default) + Czech line
    Write-Host 'BLOCKER: Python 3 was not found (python / py -3). Install Python 3.10+ from python.org or'
    Write-Host '         with: winget install Python.Python.3.13   (no administrator rights, current user only)'
    Write-Host '(CS) BLOKUJE: Python 3 nebyl nalezen - nainstaluj Python 3.10+ (winget install Python.Python.3.13).'
    exit 1
}
$env:OAS_DOCTOR_HW = ($hw | ConvertTo-Json -Depth 4 -Compress)
& $py.exe @($py.args) (Join-Path $root 'run_studio.py') doctor @args
$rc = $LASTEXITCODE
Remove-Item Env:\OAS_DOCTOR_HW -ErrorAction SilentlyContinue
exit $rc
