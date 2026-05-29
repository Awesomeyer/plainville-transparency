param(
    [string]$TrustedPython = "C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe",
    [switch]$ForceDigest,
    [switch]$WhatIfRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $RepoRoot "logs"
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$LogPath = Join-Path $LogDir "scheduled-run-$Timestamp.log"
$SitePackages = Join-Path $RepoRoot ".venv\Lib\site-packages"

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-RunnerLog {
    param([string]$Message)
    $line = "$(Get-Date -Format o) $Message"
    Add-Content -LiteralPath $LogPath -Value $line
}

if (-not (Test-Path -LiteralPath $TrustedPython)) {
    Write-RunnerLog "Trusted Python not found: $TrustedPython"
    throw "Trusted Python not found: $TrustedPython"
}

if (-not (Test-Path -LiteralPath $SitePackages)) {
    Write-RunnerLog "Project site-packages not found: $SitePackages"
    throw "Project site-packages not found: $SitePackages"
}

$PythonPathParts = @($RepoRoot, $SitePackages)
if ($env:PYTHONPATH) {
    $PythonPathParts += $env:PYTHONPATH
}
$env:PYTHONPATH = ($PythonPathParts -join ";")

Set-Location $RepoRoot

$Arguments = @("-m", "pipeline.scheduler", "--run-now")
if ($ForceDigest) {
    $Arguments += "--digest"
}

if ($WhatIfRun) {
    Write-Host "Would run from $RepoRoot"
    Write-Host "Trusted Python: $TrustedPython"
    Write-Host "PYTHONPATH: $env:PYTHONPATH"
    Write-Host ("Arguments: " + ($Arguments -join " "))
    Write-Host "Log path: $LogPath"
    exit 0
}

Write-RunnerLog "Starting Plainville scheduled runner"
Write-RunnerLog "RepoRoot: $RepoRoot"
Write-RunnerLog "TrustedPython: $TrustedPython"
Write-RunnerLog "PYTHONPATH: $env:PYTHONPATH"
Write-RunnerLog ("Arguments: " + ($Arguments -join " "))

$Output = & $TrustedPython @Arguments 2>&1
$ExitCode = $LASTEXITCODE
if ($Output) {
    $Output | Tee-Object -FilePath $LogPath -Append
}

Write-RunnerLog "Python exit code: $ExitCode"
exit $ExitCode
