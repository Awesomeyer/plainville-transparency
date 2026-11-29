#requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$SourceDb,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [string]$StartDate,
    [string]$PythonPath = "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
    [switch]$SendAlerts
)

$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$previousPythonPath = $env:PYTHONPATH
$resultCode = 2
Push-Location -LiteralPath $repoRoot
try {
    if (!(Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
        throw "Installed Python is missing: $PythonPath"
    }
    $env:PYTHONPATH = "$repoRoot;$repoRoot\.venv\Lib\site-packages"
    $runArgs = @('-B', '-m', 'pipeline.kp_daily', '--source-db', $SourceDb,
                 '--output', $OutputDirectory)
    if ($StartDate) { $runArgs += @('--start-date', $StartDate) }
    if ($SendAlerts) { $runArgs += '--send-alerts' }
    & $PythonPath @runArgs
    $resultCode = $LASTEXITCODE
    # Publishing reuses saved output and does not start another processing job.
    $publishConfig = Join-Path $OutputDirectory 'hosted-site.json'
    if ($resultCode -eq 0 -and (Test-Path -LiteralPath $publishConfig -PathType Leaf)) {
        $config = Get-Content -LiteralPath $publishConfig -Raw | ConvertFrom-Json
        if ($config.enabled -eq $true) {
            & (Join-Path $PSScriptRoot 'publish_kp_site.ps1') `
                -OutputDirectory $OutputDirectory -PythonPath $PythonPath
            $resultCode = $LASTEXITCODE
        }
    }
}
finally {
    $env:PYTHONPATH = $previousPythonPath
    Pop-Location
}
exit $resultCode
