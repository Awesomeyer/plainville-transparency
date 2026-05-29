param(
    [string]$TaskName = "Plainville Transparency Daily",
    [string]$RepoRoot = "C:\Users\wehme\Dev\plainville-transparency-v3",
    [string]$ExpectedDate = (Get-Date -Format "yyyyMMdd"),
    [switch]$Json
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$LogDir = Join-Path $RepoRoot "logs"
$StatusJsonRaw = $null
$Status = $null
$StatusError = $null

function Test-LogPattern {
    param(
        [string[]]$Lines,
        [string]$Pattern
    )
    return [bool]($Lines | Select-String -Pattern $Pattern -Quiet)
}

function Get-TaskSnapshot {
    param([string]$Name)

    try {
        $task = Get-ScheduledTask -TaskName $Name -ErrorAction Stop
        $info = Get-ScheduledTaskInfo -TaskName $Name -ErrorAction Stop
        $action = $task.Actions | Select-Object -First 1
        return [ordered]@{
            found = $true
            task_name = $Name
            state = [string]$task.State
            last_run_time = if ($info.LastRunTime) { $info.LastRunTime.ToString("s") } else { $null }
            next_run_time = if ($info.NextRunTime) { $info.NextRunTime.ToString("s") } else { $null }
            last_task_result = $info.LastTaskResult
            action_execute = if ($action) { $action.Execute } else { $null }
            action_arguments = if ($action) { $action.Arguments } else { $null }
            action_working_directory = if ($action) { $action.WorkingDirectory } else { $null }
        }
    }
    catch {
        return [ordered]@{
            found = $false
            task_name = $Name
            error = $_.Exception.Message
        }
    }
}

function Get-LatestLogSnapshot {
    param(
        [string]$Directory,
        [string]$DatePrefix
    )

    if (!(Test-Path -LiteralPath $Directory)) {
        return [ordered]@{
            found = $false
            log_dir = $Directory
            expected_date = $DatePrefix
            error = "Log directory does not exist."
        }
    }

    $logs = Get-ChildItem -LiteralPath $Directory -Filter "scheduled-run-$DatePrefix*.log" |
        Sort-Object LastWriteTime -Descending

    $latest = $logs | Select-Object -First 1
    if (!$latest) {
        return [ordered]@{
            found = $false
            log_dir = $Directory
            expected_date = $DatePrefix
            matching_logs = 0
        }
    }

    $lines = Get-Content -LiteralPath $latest.FullName
    return [ordered]@{
        found = $true
        path = $latest.FullName
        expected_date = $DatePrefix
        matching_logs = @($logs).Count
        last_write_time = $latest.LastWriteTime.ToString("s")
        length = $latest.Length
        has_launch_marker = Test-LogPattern -Lines $lines -Pattern "Launching Python process"
        has_python_exit_code = Test-LogPattern -Lines $lines -Pattern "Python exit code:"
        has_runner_exit_code = Test-LogPattern -Lines $lines -Pattern "Runner exit code:"
        has_exception_block = Test-LogPattern -Lines $lines -Pattern "Python launch or execution threw an exception"
        tail = @($lines | Select-Object -Last 12)
    }
}

Push-Location -LiteralPath $RepoRoot
try {
    try {
        $StatusJsonRaw = & uv run python -m pipeline.status --json 2>&1
        if ($LASTEXITCODE -ne 0) {
            $StatusError = "pipeline.status exited with code $LASTEXITCODE`: $StatusJsonRaw"
        }
        else {
            $Status = ($StatusJsonRaw | Out-String | ConvertFrom-Json)
        }
    }
    catch {
        $StatusError = $_.Exception.Message
    }
}
finally {
    Pop-Location
}

$TaskSnapshot = Get-TaskSnapshot -Name $TaskName
$LogSnapshot = Get-LatestLogSnapshot -Directory $LogDir -DatePrefix $ExpectedDate

$SourceCheckRuns = $null
$LatestSourceCheckRunIds = @()
$PriorityBodies = @()
if ($Status) {
    $SourceCheckRuns = $Status.counts.source_check_runs
    $PriorityBodies = @($Status.priority_bodies)
    $LatestSourceCheckRunIds = @(
        $PriorityBodies |
            Where-Object { $_.source_check -and $_.source_check.run_id } |
            ForEach-Object { $_.source_check.run_id } |
            Sort-Object -Unique
    )
}

$ExpectedRunIdPrefix = $ExpectedDate
$HasCurrentDateRunId = [bool](
    $LatestSourceCheckRunIds |
        Where-Object { $_ -like "$ExpectedRunIdPrefix*" } |
        Select-Object -First 1
)

$LogHasFinalMarkers = [bool](
    $LogSnapshot.found -and
    $LogSnapshot.has_python_exit_code -and
    $LogSnapshot.has_runner_exit_code
)

$Report = [ordered]@{
    generated_at = (Get-Date).ToString("s")
    expected_date = $ExpectedDate
    repo_root = $RepoRoot
    task = $TaskSnapshot
    log = $LogSnapshot
    status_error = $StatusError
    source_check_runs = $SourceCheckRuns
    latest_source_check_run_ids = $LatestSourceCheckRunIds
    has_current_date_source_check_run = $HasCurrentDateRunId
    verification = [ordered]@{
        task_found = [bool]$TaskSnapshot.found
        task_last_result_zero = [bool]($TaskSnapshot.found -and $TaskSnapshot.last_task_result -eq 0)
        log_found_for_expected_date = [bool]$LogSnapshot.found
        log_has_final_markers = $LogHasFinalMarkers
        source_check_runs_has_expected_date = $HasCurrentDateRunId
    }
}

if ($Json) {
    $Report | ConvertTo-Json -Depth 8
    exit 0
}

Write-Host "Plainville Scheduled Run Verification"
Write-Host "====================================="
Write-Host "Generated:     $($Report.generated_at)"
Write-Host "Expected date: $ExpectedDate"
Write-Host "Repo root:     $RepoRoot"
Write-Host ""
Write-Host "Task Scheduler"
Write-Host "--------------"
if ($TaskSnapshot.found) {
    Write-Host "Task:             $($TaskSnapshot.task_name)"
    Write-Host "State:            $($TaskSnapshot.state)"
    Write-Host "LastRunTime:      $($TaskSnapshot.last_run_time)"
    Write-Host "NextRunTime:      $($TaskSnapshot.next_run_time)"
    Write-Host "LastTaskResult:   $($TaskSnapshot.last_task_result)"
    Write-Host "Action:           $($TaskSnapshot.action_execute) $($TaskSnapshot.action_arguments)"
    Write-Host "WorkingDirectory: $($TaskSnapshot.action_working_directory)"
}
else {
    Write-Host "Task not found: $($TaskSnapshot.error)"
}

Write-Host ""
Write-Host "Scheduled-Run Log"
Write-Host "-----------------"
if ($LogSnapshot.found) {
    Write-Host "Log:                    $($LogSnapshot.path)"
    Write-Host "LastWriteTime:          $($LogSnapshot.last_write_time)"
    Write-Host "Has launch marker:      $($LogSnapshot.has_launch_marker)"
    Write-Host "Has Python exit code:   $($LogSnapshot.has_python_exit_code)"
    Write-Host "Has Runner exit code:   $($LogSnapshot.has_runner_exit_code)"
    Write-Host "Has exception block:    $($LogSnapshot.has_exception_block)"
    Write-Host "Tail:"
    foreach ($line in $LogSnapshot.tail) {
        Write-Host "  $line"
    }
}
else {
    Write-Host "No scheduled-run log found for $ExpectedDate in $LogDir"
}

Write-Host ""
Write-Host "Application Evidence"
Write-Host "--------------------"
if ($StatusError) {
    Write-Host "pipeline.status error: $StatusError"
}
else {
    Write-Host "source_check_runs:              $SourceCheckRuns"
    Write-Host "latest source_check run ids:    $($LatestSourceCheckRunIds -join ', ')"
    Write-Host "has expected-date run id:       $HasCurrentDateRunId"
}

Write-Host ""
Write-Host "Verification Summary"
Write-Host "--------------------"
Write-Host "task found:                      $($Report.verification.task_found)"
Write-Host "task last result zero:           $($Report.verification.task_last_result_zero)"
Write-Host "log found for expected date:     $($Report.verification.log_found_for_expected_date)"
Write-Host "log has final markers:           $($Report.verification.log_has_final_markers)"
Write-Host "source_check run for date:       $($Report.verification.source_check_runs_has_expected_date)"
