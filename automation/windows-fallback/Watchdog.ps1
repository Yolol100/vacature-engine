# Public vacancy scan fallback for GitHub's best-effort cron scheduler.
# Uses the current Windows user's EXISTING gh CLI login, never a token file.
# Task must run only under the owning user's interactive Windows session.
# No applicant data, no secrets, no elevated privileges and no job submission.
[CmdletBinding()]
param([switch]$VerifyOnly)

$ErrorActionPreference = 'Stop'
$repo = 'Yolol100/vacature-engine'
$workflow = 'vacature-public-browser-30m.yml'
$logPath = Join-Path $PSScriptRoot 'watchdog.log'
$mutex = New-Object System.Threading.Mutex($false, 'Local\WebactueelVacatureRadarGithubWatchdog')
$acquired = $false

function Write-WatchdogStatus([string]$status) {
    $line = ([DateTimeOffset]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')) + ' ' + $status
    Write-Output $line
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

try {
    $acquired = $mutex.WaitOne(0)
    if (-not $acquired) {
        Write-WatchdogStatus 'SKIP_LOCK: an earlier watchdog is checking'
        exit 0
    }

    $env:GH_PROMPT_DISABLED = '1'
    $env:GH_NO_UPDATE_NOTIFIER = '1'
    $env:GH_HTTP_TIMEOUT = '15'
    $ghCmd = Get-Command 'gh.exe' -ErrorAction SilentlyContinue
    if (-not $ghCmd) {
        Write-WatchdogStatus 'BLOCKED_GH_MISSING: GitHub CLI not on user PATH'
        exit 2
    }
    $gh = $ghCmd.Source

    $response = & $gh api "repos/$repo/actions/workflows/$workflow/runs?per_page=25"
    if ($LASTEXITCODE -ne 0) { throw 'GitHub API did not return a workflow history' }
    $history = ConvertFrom-Json -InputObject ($response -join [Environment]::NewLine)
    if ($null -eq $history.workflow_runs) { throw 'Missing workflow_runs from GitHub' }

    $now = [DateTimeOffset]::UtcNow
    $pending = @($history.workflow_runs | Where-Object {
        if ($_.status -notin @('queued','waiting','pending','in_progress','requested')) { return $false }
        try {
            ($now - [DateTimeOffset]::Parse($_.created_at)).TotalMinutes -le 40
        } catch { $false }
    })
    if ($pending.Count -gt 0) {
        Write-WatchdogStatus ('SKIP_ACTIVE: GitHub scan queued/running #' + $pending[0].id)
        exit 0
    }

    $recent = @($history.workflow_runs | Where-Object {
        if ($_.conclusion -ne 'success') { return $false }
        try {
            # Never use the GitHub workflow's creation time as scan evidence.
            # Only an actual successful run updated in the last 26 minutes.
            ($now - [DateTimeOffset]::Parse($_.updated_at)).TotalMinutes -le 26
        } catch { $false }
    })
    if ($recent.Count -gt 0) {
        Write-WatchdogStatus ('SKIP_RECENT_SUCCESS: GitHub run #' + $recent[0].id)
        exit 0
    }

    if ($VerifyOnly) {
        Write-WatchdogStatus 'DRYRUN_WOULD_DISPATCH: no recent successful or active GitHub run'
        exit 0
    }

    # The global GitHub concurrency group serializes simultaneous runs.
    # This dispatch uses the preexisting "full" public-only scanner.
    & $gh workflow run $workflow --repo $repo --ref main -f mode=full | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'GitHub workflow dispatch failed' }
    Write-WatchdogStatus 'DISPATCH_REQUESTED: 30-minute GitHub schedule appears missed'
    exit 0
} catch {
    # Do NOT log errors that might contain command lines, URLs or tokens.
    Write-WatchdogStatus 'BLOCKED: GitHub check or dispatch unavailable'
    exit 2
} finally {
    if ($acquired) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
