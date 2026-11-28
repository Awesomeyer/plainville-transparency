#requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$SourceDb,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [Parameter(Mandatory = $true)][string]$StartDate,
    [string]$PythonPath = "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe",
    [string]$TaskName = 'King Philip Meeting Pages',
    [switch]$Register
)

$ErrorActionPreference = 'Stop'
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$runner = Join-Path $PSScriptRoot 'run_kp_daily.ps1'
$sourcePath = [IO.Path]::GetFullPath($SourceDb)
$outputPath = [IO.Path]::GetFullPath($OutputDirectory).TrimEnd('\')
$PythonPath = [IO.Path]::GetFullPath($PythonPath)
$previewRoot = [IO.Path]::GetFullPath((Join-Path $repoRoot 'tmp\direct-publication-preview'))
if (!$outputPath.StartsWith($previewRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Output must be a dedicated directory below tmp\direct-publication-preview.'
}
if ($sourcePath.StartsWith($outputPath.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Source database must be outside the output directory.'
}
$parsedDate = [datetime]::ParseExact($StartDate, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
if (!(Test-Path -LiteralPath $sourcePath -PathType Leaf)) { throw 'Source database is missing.' }
if (!(Test-Path -LiteralPath $PythonPath -PathType Leaf)) { throw 'Installed Python is missing.' }
if ($TaskName -eq 'Plainville Transparency Daily') { throw 'Choose a separate task name for the King Philip workflow.' }

function Quote-TaskArgument([string]$Value) {
    if ($Value -match '["\x00-\x1f]') { throw 'Task argument contains an invalid character.' }
    return '"' + $Value + '"'
}

$taskArguments = '-NoProfile -NonInteractive -File ' + (Quote-TaskArgument $runner) +
    ' -SourceDb ' + (Quote-TaskArgument $sourcePath) +
    ' -OutputDirectory ' + (Quote-TaskArgument $outputPath) +
    ' -StartDate ' + (Quote-TaskArgument $parsedDate.ToString('yyyy-MM-dd')) +
    ' -PythonPath ' + (Quote-TaskArgument $PythonPath) + ' -SendAlerts'
$taskPowerShell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$currentZone = [TimeZoneInfo]::Local.Id
$description = [ordered]@{
    task_name = $TaskName
    execute = $taskPowerShell
    arguments = $taskArguments
    working_directory = $repoRoot
    daily_time = '08:00'
    required_timezone = 'Eastern Standard Time'
    current_timezone = $currentZone
    catch_up = 'StartWhenAvailable and current-user logon trigger; daily command skips completed due dates'
    overlap = 'IgnoreNew plus shared process lock'
    email = 'Existing digest recipient; pending failures sent by the scheduled action'
    registered = $false
}
if (!$Register) {
    $description | ConvertTo-Json -Depth 3
    return
}
if ($currentZone -ne 'Eastern Standard Time') {
    throw 'This task requires the Windows system timezone to be Eastern Standard Time for the 08:00 trigger.'
}
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    throw 'A task with this name already exists. Review it before replacing it.'
}
$taskUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $taskPowerShell -Argument $taskArguments -WorkingDirectory $repoRoot
$daily = New-ScheduledTaskTrigger -Daily -At '08:00'
$logon = New-ScheduledTaskTrigger -AtLogOn -User $taskUser
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 24)
$principal = New-ScheduledTaskPrincipal -UserId $taskUser -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($daily, $logon) `
    -Settings $settings -Principal $principal -Description 'Daily King Philip local meeting-page processing.' | Out-Null
$description.registered = $true
$description | ConvertTo-Json -Depth 3
