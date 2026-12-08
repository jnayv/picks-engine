<#
Daily NFL advisory run (advisory only: it recommends and logs; nothing is ever placed anywhere).

Run now (PowerShell, from the engine folder):
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -Status my_status.csv -Lines my_lines.csv
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -DryRun      # show only, store nothing
Schedule it (Task Scheduler, daily at 10:30 AM Eastern by default):
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -InstallTask -EngineDir "$PWD"
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -Uninstall

First run: the 1999-2025 NFL stats files must be in data_cache\nfl_stats. If they are missing, the script copies
them from -ControlData (default: the sportsengine-v2-control-data folder or .zip in your Downloads).

Steps (each must succeed before the next; a failed step stops the run with its exit code):
  1. forecast clock check     py -3 forecast_clock.py status   (the first real picks run migrates an old database
                               automatically, after a verified backup; runbook section 5)
  2. this season's NFL stats   py -3 ingest_cli.py nfl-stats --years <season> --refresh
  3. NFL injury report         py -3 injury_cli.py collect nfl                  (skip with -NoInjuries)
  4. picks                     py -3 picks.py make --refresh --days <Days>      (logged before kickoff, C1)
     (--refresh also imports every finished game's final score, which settles pending picks)
  5. advisory                  py -3 hardened_cli.py advisory --days <Days>     (gated props and leans, prop
                               results from the stats file, grading, calibration report)
  6. reports                   py -3 picks.py report ; py -3 hardened_cli.py report --include-unverified
Output: advisory_out\<date_time>\ leans_gated.csv, props_gated.csv, calibration_report.json;
advisory_out\daily_<date_time>_picks_report.txt and _calibration_all.json; and the run log
advisory_out\daily_<date_time>.log. With -DryRun step 3 is skipped and steps 4-5 store nothing.
#>
param(
    [string]$EngineDir = (Split-Path -Parent $PSScriptRoot),
    [string]$Db = "engine.db",
    [int]$Days = 2,
    [string]$Status = "",
    [string]$Lines = "",
    [switch]$NoInjuries,
    [switch]$NoRefresh,
    [switch]$DryRun,
    [switch]$InstallTask,
    [string]$At = "10:30",
    [switch]$OnlyWhenSignedIn,
    [switch]$Uninstall,
    [string]$ControlData = ""
)

$ErrorActionPreference = "Stop"
$taskName = "SportsEngine daily NFL advisory"

if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        Write-Host "removed: $taskName"
    } else { Write-Host "no task named '$taskName'" }
    return
}

$EngineDir = (Resolve-Path $EngineDir).Path
if (-not (Test-Path (Join-Path $EngineDir "hardened_cli.py"))) { throw "hardened_cli.py not found in $EngineDir" }

$py = (Get-Command py -ErrorAction SilentlyContinue).Source
$pyPre = @("-3")
if (-not $py) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source; $pyPre = @() }
if (-not $py) { throw "Python 3 not found. Install it from python.org (tick 'Add to PATH'), then rerun." }

if ($InstallTask) {
    $et = [System.TimeZoneInfo]::FindSystemTimeZoneById("Eastern Standard Time")
    $h, $m = $At.Split(":")
    $etTime = [DateTime]::SpecifyKind([DateTime]::Today.AddHours([int]$h).AddMinutes([int]$m), [DateTimeKind]::Unspecified)
    $local = [System.TimeZoneInfo]::ConvertTime($etTime, $et, [System.TimeZoneInfo]::Local)
    if ([System.TimeZoneInfo]::Local.Id -ne $et.Id) {
        Write-Warning "This computer is not on Eastern Time. The time was converted for today; rerun after a clock change."
    }
    $extra = ""
    if ($Status) { $extra += " -Status `"$((Resolve-Path $Status).Path)`"" }
    if ($Lines) { $extra += " -Lines `"$((Resolve-Path $Lines).Path)`"" }
    $argsLine = "-NoProfile -ExecutionPolicy Bypass -File `"$EngineDir\windows\daily_advisory.ps1`" -EngineDir `"$EngineDir`" -Db `"$Db`" -Days $Days$extra"
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argsLine -WorkingDirectory $EngineDir
    $trigger = New-ScheduledTaskTrigger -Daily -At $local
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $logon = if ($OnlyWhenSignedIn) { "Interactive" } else { "S4U" }
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType $logon -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal -Description "Advisory only: NFL picks, gated props, grading. Places nothing." -Force | Out-Null
    Write-Host ("registered: {0} daily at {1:HH:mm} local time" -f $taskName, $local)
    return
}

Set-Location $EngineDir
$stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd_HHmm")
New-Item -ItemType Directory -Force -Path "advisory_out" | Out-Null
$log = Join-Path "advisory_out" "daily_$stamp.log"
Start-Transcript -Path $log -Append | Out-Null

$env:PYTHONUTF8 = "1"                       # player names with accents print safely in a Windows console
$env:PYTHONIOENCODING = "utf-8"

function Step([string]$name, [string[]]$cmd, [string]$saveTo = "") {
    Write-Host "`n== $name"
    Write-Host ("   " + $py + " " + (($pyPre + $cmd) -join " "))
    if ($saveTo) { & $py @($pyPre + $cmd) | Tee-Object -FilePath $saveTo } else { & $py @($pyPre + $cmd) }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "STOPPED: '$name' failed with exit code $LASTEXITCODE. Log: $log"
        Stop-Transcript | Out-Null
        exit $LASTEXITCODE
    }
}

function Ensure-Stats {
    $dir = Join-Path $EngineDir "data_cache\nfl_stats"
    $missing = @(1999..2025 | Where-Object { -not (Test-Path (Join-Path $dir "stats_player_week_$_.csv")) })
    if ($missing.Count -eq 0) { return }
    $src = $ControlData
    if (-not $src) {
        $src = @("$HOME\Downloads\sportsengine-v2-control-data", "$HOME\Downloads\sportsengine-v2-control-data.zip") |
            Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $src) {
        Write-Host "STOPPED: data_cache\nfl_stats is missing $($missing.Count) of the 1999-2025 stats files and no control data was found. Pass -ControlData <folder or .zip> (runbook section 2)."
        Stop-Transcript | Out-Null
        exit 2
    }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    if ($src -like "*.zip") {
        Write-Host "== copying NFL stats 1999-2025 from $src"
        Expand-Archive -Path $src -DestinationPath $dir -Force
    } else {
        $one = Get-ChildItem -Path $src -Recurse -Filter "stats_player_week_2025.csv" | Select-Object -First 1
        if (-not $one) { Write-Host "STOPPED: no stats_player_week_2025.csv under $src"; Stop-Transcript | Out-Null; exit 2 }
        Write-Host "== copying NFL stats 1999-2025 from $($one.DirectoryName)"
        Get-ChildItem -Path $one.DirectoryName -Filter "stats_player_week_*.csv" | Copy-Item -Destination $dir -Force
    }
    $still = @(1999..2025 | Where-Object { -not (Test-Path (Join-Path $dir "stats_player_week_$_.csv")) })
    if ($still.Count -gt 0) { Write-Host "STOPPED: still missing stats for $($still -join ', ')"; Stop-Transcript | Out-Null; exit 2 }
}

try {
    Ensure-Stats
    $now = Get-Date
    $season = if ($now.Month -ge 3) { $now.Year } else { $now.Year - 1 }
    Step "forecast clock (C1) status" @("forecast_clock.py", "status", "--db", $Db)
    if (-not $NoRefresh) { Step "NFL stats $season" @("ingest_cli.py", "nfl-stats", "--years", "$season", "--refresh") }
    if (-not $NoInjuries -and -not $DryRun) { Step "NFL injury report" @("injury_cli.py", "collect", "nfl", "--db", $Db) }
    $make = @("picks.py", "make", "--days", "$Days", "--db", $Db)
    if (-not $NoRefresh) { $make += "--refresh" }
    if ($DryRun) { $make += "--dry-run" }
    Step "picks (control model)" $make
    $adv = @("hardened_cli.py", "advisory", "--db", $Db, "--days", "$Days")
    if ($Status) { $adv += @("--status", $Status) }
    if ($Lines) { $adv += @("--lines", $Lines) }
    if ($DryRun) { $adv += "--no-log" }
    Step "advisory (gate, ranges, grading)" $adv
    Step "picks report (straight-up record, Brier vs market)" @("picks.py", "report", "--db", $Db) (Join-Path "advisory_out" "daily_$($stamp)_picks_report.txt")
    Step "calibration report, all picks incl. those made before C1" @("hardened_cli.py", "report", "--db", $Db, "--include-unverified") (Join-Path "advisory_out" "daily_$($stamp)_calibration_all.json")
    Write-Host "`nDone. Review advisory_out\ (newest folder). Advisory only: nothing was placed anywhere. Log: $log"
} finally {
    Stop-Transcript -ErrorAction SilentlyContinue | Out-Null
}
