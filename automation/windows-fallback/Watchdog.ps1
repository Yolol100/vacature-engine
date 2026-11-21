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
        # A smoke or free-account check cannot satisfy a full public sweep.
        $isSweep = ($_.event -eq 'schedule' -or
            ($_.event -eq 'workflow_dispatch' -and
             $_.display_title -in @('Public radar: full','Public radar: deep')))
        if (-not $isSweep) { return $false }
        try {
            ($now - [DateTimeOffset]::Parse($_.created_at)).TotalMinutes -le 40
        } catch { $false }
    })
    if ($pending.Count -gt 0) {
        Write-WatchdogStatus ('SKIP_ACTIVE_FULL_SCAN: GitHub run #' + $pending[0].id)
        exit 0
    }

    # GitHub "success" includes smoke and account-only checks. For freshness,
    # require the actually PUBLISHED public JSON, not an unrelated run's end time.
    # This also handles older full runs before the run-name change.
    $publicResponse = & $gh api "repos/$repo/contents/latest.json?ref=radar-public-data"
    if ($LASTEXITCODE -ne 0) { throw 'GitHub public snapshot could not be read' }
    $publicFile = ConvertFrom-Json -InputObject ($publicResponse -join [Environment]::NewLine)
    if ($publicFile.encoding -ne 'base64' -or -not $publicFile.content) {
        throw 'Missing canonical published JSON'
    }
    $publicText = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(
        ($publicFile.content -replace '\s', '')))
    $snapshot = ConvertFrom-Json -InputObject $publicText
    if ($snapshot.schema_version -ne 1 -or
        $snapshot.source_count -lt 1 -or
        $snapshot.summary.registered -ne $snapshot.source_count -or
        $snapshot.summary.attempted -lt 1 -or
        $snapshot.sources.Count -ne $snapshot.source_count) {
        throw 'Published snapshot schema or coverage is invalid'
    }
    $publishedAt = [DateTimeOffset]::Parse($snapshot.generated_at)
    $ageMinutes = ($now - $publishedAt).TotalMinutes
    if ($ageMinutes -ge -2 -and $ageMinutes -le 26) {
        Write-WatchdogStatus ('SKIP_RECENT_PUBLICATION: public JSON is fresh (' +
            [Math]::Floor([Math]::Max(0, $ageMinutes)) + 'm)')
        exit 0
    }

    if ($VerifyOnly) {
        Write-WatchdogStatus 'DRYRUN_WOULD_DISPATCH: public snapshot is stale and no full scan is active'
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
