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

# Signal B (application-level evidence) requires:
#   - source_check_runs has a current-date run id (HasCurrentDateRunId)
#   - all priority bodies recorded source_check.status == "success" for that run id
#   - pipeline.status --json returned ok=true
# See plainville-transparency-v3/docs/automation-architecture-rethink-2026-05-31.md.
$PriorityBodiesCount = @($PriorityBodies).Count
$PriorityBodiesSuccessForDate = 0
$PriorityBodiesFailedOrMissingForDate = @()
foreach ($body in $PriorityBodies) {
    $sc = $body.source_check
    $isSuccessForDate = [bool](
        $sc -and
        $sc.run_id -and
        $sc.run_id -like "$ExpectedRunIdPrefix*" -and
        $sc.status -eq "success"
    )
    if ($isSuccessForDate) {
        $PriorityBodiesSuccessForDate++
    }
    else {
        $bodySlug = if ($body.body_slug) { $body.body_slug } else { "<unknown>" }
        $PriorityBodiesFailedOrMissingForDate += [ordered]@{
            body_slug = $bodySlug
            source_check_run_id = if ($sc) { $sc.run_id } else { $null }
            source_check_status = if ($sc) { $sc.status } else { $null }
        }
    }
}
$AllPriorityBodiesSuccessForDate = [bool](
    $PriorityBodiesCount -gt 0 -and
    $PriorityBodiesSuccessForDate -eq $PriorityBodiesCount
)
$PipelineStatusOk = [bool]($Status -and $Status.ok)

# Signal A (Task Scheduler wrapper exit) requires:
#   - task found, LastTaskResult == 0, scheduled-run log for the expected date,
#     and the log contains both Python and Runner exit code markers.
# Signal A is recorded but not gating per the 2026-05-31 trust standard.
$SignalAPass = [bool](
    $TaskSnapshot.found -and
    $TaskSnapshot.last_task_result -eq 0 -and
    $LogSnapshot.found -and
    $LogHasFinalMarkers
)
$SignalBPass = [bool](
    $HasCurrentDateRunId -and
    $AllPriorityBodiesSuccessForDate -and
    $PipelineStatusOk
)
$CanonicalVerdict = if ($SignalBPass) { "pass" } else { "fail" }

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
    priority_bodies_count = $PriorityBodiesCount
    priority_bodies_success_for_date_count = $PriorityBodiesSuccessForDate
    priority_bodies_failed_or_missing_for_date = $PriorityBodiesFailedOrMissingForDate
    pipeline_status_ok = $PipelineStatusOk
    signal_a_pass = $SignalAPass
    signal_b_pass = $SignalBPass
    canonical_verdict = $CanonicalVerdict
    verification = [ordered]@{
        # Signal A (wrapper / Task Scheduler) - logged but not gating.
        task_found = [bool]$TaskSnapshot.found
        task_last_result_zero = [bool]($TaskSnapshot.found -and $TaskSnapshot.last_task_result -eq 0)
        log_found_for_expected_date = [bool]$LogSnapshot.found
        log_has_final_markers = $LogHasFinalMarkers
        signal_a_pass = $SignalAPass
        # Signal B (application-level evidence) - canonical trust signal.
        source_check_runs_has_expected_date = $HasCurrentDateRunId
        all_priority_bodies_success_for_date = $AllPriorityBodiesSuccessForDate
        pipeline_status_ok = $PipelineStatusOk
        signal_b_pass = $SignalBPass
        canonical_verdict = $CanonicalVerdict
    }
}

if ($Json) {
    $Report | ConvertTo-Json -Depth 8
    if ($SignalBPass) { exit 0 } else { exit 1 }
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
    Write-Host "pipeline.status ok:             $PipelineStatusOk"
    Write-Host "source_check_runs:              $SourceCheckRuns"
    Write-Host "latest source_check run ids:    $($LatestSourceCheckRunIds -join ', ')"
    Write-Host "has expected-date run id:       $HasCurrentDateRunId"
    Write-Host "priority bodies (total):        $PriorityBodiesCount"
    Write-Host "priority bodies success today:  $PriorityBodiesSuccessForDate"
    if (-not $AllPriorityBodiesSuccessForDate -and $PriorityBodiesFailedOrMissingForDate.Count -gt 0) {
        Write-Host "priority bodies not success-for-date:"
        foreach ($missing in $PriorityBodiesFailedOrMissingForDate) {
            $missingRun = if ($missing.source_check_run_id) { $missing.source_check_run_id } else { "<none>" }
            $missingStatus = if ($missing.source_check_status) { $missing.source_check_status } else { "<none>" }
            Write-Host "  $($missing.body_slug): run_id=$missingRun status=$missingStatus"
        }
    }
}

Write-Host ""
Write-Host "Signal A (wrapper / Task Scheduler) - logged, not gating"
Write-Host "--------------------------------------------------------"
Write-Host "task found:                      $($Report.verification.task_found)"
Write-Host "task last result zero:           $($Report.verification.task_last_result_zero)"
Write-Host "log found for expected date:     $($Report.verification.log_found_for_expected_date)"
Write-Host "log has final markers:           $($Report.verification.log_has_final_markers)"
$SignalALabel = if ($SignalAPass) { "PASS" } else { "FAIL" }
Write-Host "Signal A:                        $SignalALabel"

Write-Host ""
Write-Host "Signal B (application evidence) - canonical trust signal"
Write-Host "--------------------------------------------------------"
Write-Host "source_check run for date:       $($Report.verification.source_check_runs_has_expected_date)"
Write-Host "all priority bodies success:     $($Report.verification.all_priority_bodies_success_for_date)"
Write-Host "pipeline.status ok:              $($Report.verification.pipeline_status_ok)"
$SignalBLabel = if ($SignalBPass) { "PASS" } else { "FAIL" }
Write-Host "Signal B:                        $SignalBLabel"

Write-Host ""
Write-Host "Canonical Verdict"
Write-Host "-----------------"
$VerdictLabel = if ($SignalBPass) { "PASS" } else { "FAIL" }
Write-Host "Daily automation trustworthy:    $VerdictLabel"
if ($SignalBPass -and -not $SignalAPass) {
    Write-Host ""
    Write-Host "Note: Signal A failed but Signal B passed. Per the 2026-05-31 trust standard,"
    Write-Host "Signal B is canonical and Signal A is no longer gating. The wrapper failure"
    Write-Host "is a separate robustness item, not a Signal B blocker."
    Write-Host "Reference: docs/automation-architecture-rethink-2026-05-31.md"
}
elseif (-not $SignalBPass) {
    Write-Host ""
    Write-Host "Note: Signal B failed. The pipeline does not have a complete current-date"
    Write-Host "run with all priority bodies success and pipeline.status ok=true. Diagnose"
    Write-Host "before treating today's automation as trustworthy."
}

if ($SignalBPass) { exit 0 } else { exit 1 }
