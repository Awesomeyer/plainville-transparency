param(
    [string]$TaskName = "Plainville Transparency Daily",
    [string]$At = "08:00",
    [switch]$ForceDigest,
    [switch]$WhatIfRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Runner = Join-Path $PSScriptRoot "run_pipeline.ps1"

if (-not (Test-Path $Runner)) {
    throw "Runner script not found: $Runner"
}

$RunnerArguments = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", "`"$Runner`""
)
if ($ForceDigest) {
    $RunnerArguments += "-ForceDigest"
}

if ($WhatIfRun) {
    Write-Host "Would register scheduled task:"
    Write-Host "  Name: $TaskName"
    Write-Host "  Time: $At daily"
    Write-Host "  Working directory: $RepoRoot"
    Write-Host "  Command: powershell.exe $($RunnerArguments -join ' ')"
    exit 0
}

$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument ($RunnerArguments -join " ") `
    -WorkingDirectory $RepoRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $At
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -StartWhenAvailable `
    -DontStopIfGoingOnBatteries `
    -WakeToRun `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Runs the Plainville Transparency pipeline daily. Digest sends only on configured weekly day unless ForceDigest was used." `
    -Force | Out-Null

Write-Host "Registered scheduled task: $TaskName"
Write-Host "Daily run time: $At"
Write-Host "Runner: $Runner"
Write-Host "Reliability policy: allow start on battery, do not stop on battery change, wake to run"
