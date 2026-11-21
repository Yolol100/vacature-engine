# Install a user-scoped fallback that checks GitHub at :22 and :52
# every hour (30 minutes) and dispatches ONLY when no recent scan ran.
# Reversal: Unregister-ScheduledTask -TaskName 'Webactueel Vacature Radar GitHub Fallback' -Confirm:$false
[CmdletBinding()]
param([switch]$Upgrade)
$ErrorActionPreference = 'Stop'
$taskName = 'Webactueel Vacature Radar GitHub Fallback'
$targetDir = Join-Path $env:LOCALAPPDATA 'Webactueel\VacatureRadar'
$source = Join-Path $PSScriptRoot 'Watchdog.ps1'
$target = Join-Path $targetDir 'Watchdog.ps1'
if (-not (Test-Path -LiteralPath $source)) { throw 'Repository Watchdog.ps1 missing' }
$command = Get-Command 'gh.exe' -ErrorAction SilentlyContinue
if (-not $command) { throw 'Authenticated GitHub CLI is required' }

$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing) {
    $taskActions = @($existing.Actions)
    if ($taskActions.Count -ne 1 -or
        -not [string]::Equals($taskActions[0].Execute,
                (Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'),
                [System.StringComparison]::OrdinalIgnoreCase) -or
        -not $taskActions[0].Arguments.Contains($target)) {
        throw 'Scheduled-task name collision: existing task unchanged'
    }
    if ((Test-Path -LiteralPath $target) -and
        (Get-FileHash $source -Algorithm SHA256).Hash -eq
        (Get-FileHash $target -Algorithm SHA256).Hash) {
        Write-Output 'NO_CHANGE: user-scoped GitHub fallback already installed'
        return
    }
    if (-not $Upgrade) {
        throw 'Existing authorized task has different code; specify -Upgrade after review'
    }
    if ($existing.State -ne 'Ready' -or @($existing.Triggers).Count -ne 1 -or
        $existing.Triggers[0].Repetition.Interval -ne 'PT30M' -or
        $existing.Principal.LogonType -ne 'Interactive' -or
        -not [string]::Equals($existing.Principal.UserId,
            ($env:USERDOMAIN + '\' + $env:USERNAME),
            [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Unexpected task state, trigger or owner: no upgrade performed'
    }
    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
        throw 'Installed watchdog missing: no upgrade performed'
    }
    $backup = Join-Path $targetDir 'Watchdog.ps1.previous'
    $pending = Join-Path $targetDir 'Watchdog.ps1.pending'
    if ((Test-Path -LiteralPath $backup) -or (Test-Path -LiteralPath $pending)) {
        throw 'Existing rollback or pending file: inspect before upgrading'
    }
    $oldHash = (Get-FileHash $target -Algorithm SHA256).Hash
    $newHash = (Get-FileHash $source -Algorithm SHA256).Hash
    Copy-Item -LiteralPath $target -Destination $backup -ErrorAction Stop
    try {
        Copy-Item -LiteralPath $source -Destination $pending -ErrorAction Stop
        if ((Get-FileHash $pending -Algorithm SHA256).Hash -ne $newHash) {
            throw 'Staged watchdog SHA256 mismatch'
        }
        Move-Item -LiteralPath $pending -Destination $target -Force -ErrorAction Stop
        if ((Get-FileHash $target -Algorithm SHA256).Hash -ne $newHash) {
            throw 'Installed watchdog SHA256 mismatch'
        }
        $exe = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
        & $exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $target -VerifyOnly
        if ($LASTEXITCODE -ne 0) { throw 'Read-only watchdog verification failed' }
        Write-Output ('UPGRADED: user task preserved, old SHA256=' + $oldHash)
        Write-Output ('NEW_SHA256=' + $newHash)
        Write-Output ('ROLLBACK_BACKUP=' + $backup)
        return
    } catch {
        if (Test-Path -LiteralPath $backup) {
            Copy-Item -LiteralPath $backup -Destination $target -Force
        }
        throw 'Upgrade failed; prior watchdog restored'
    } finally {
        if (Test-Path -LiteralPath $pending) {
            Remove-Item -LiteralPath $pending -Force
        }
    }
}

New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
Copy-Item -LiteralPath $source -Destination $target -Force

$now = Get-Date
$next = $now.Date.AddHours($now.Hour).AddMinutes(22)
while ($next -le (Get-Date).AddSeconds(60)) { $next = $next.AddMinutes(30) }
$trigger = New-ScheduledTaskTrigger -Once -At $next -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Days 3650)

$exe = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$argString = '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $target + '"'
$action = New-ScheduledTaskAction -Execute $exe -Argument $argString
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId ($env:USERDOMAIN + '\' + $env:USERNAME) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'User-scoped public GitHub Radar fallback; only if no recent successful full scan.' | Out-Null
$current = Get-ScheduledTask -TaskName $taskName
if ($current.State -eq 'Disabled' -or -not $current.Triggers -or
    $current.Triggers[0].Repetition.Interval -ne 'PT30M' -or
    $current.Actions[0].Arguments -notlike ('*' + $target + '*')) {
    throw 'Task registration returned unexpected values; inspect immediately'
}
Write-Output ('INSTALLED: ' + $taskName)
Write-Output ('NEXT_LOCAL: ' + $next.ToString('yyyy-MM-ddTHH:mm:ss'))
Write-Output ('REPETITION: ' + $current.Triggers[0].Repetition.Interval)
Write-Output ('RUN_AS: ' + $principal.UserId)
Write-Output ('FILE_SHA256: ' + (Get-FileHash $target -Algorithm SHA256).Hash)
