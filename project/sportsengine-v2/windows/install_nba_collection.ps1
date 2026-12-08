<#
Registers (or removes) the two Windows Task Scheduler tasks that collect ESPN's NBA injury list at
11 AM and 5 PM Eastern Time. Paper research only: the tasks just download and store the list.

Install (PowerShell, from the engine folder):
    powershell -ExecutionPolicy Bypass -File windows\install_nba_collection.ps1 -EngineDir "$PWD"
Remove:
    powershell -ExecutionPolicy Bypass -File windows\install_nba_collection.ps1 -Uninstall
Check what happened:
    py -3 injury_cli.py coverage nba --db engine.db --days 7

Each task runs:  py -3 injury_cli.py collect nba --db engine.db --slot 11am   (or 5pm)
Settings: start as soon as possible after a missed start (computer off or asleep), never run two
copies at once, stop after 15 minutes, restart up to 3 times 10 minutes apart if the task fails.
The collector itself also tries 3 times, 2 minutes apart, and records every attempt.
#>
param(
    [string]$EngineDir = (Get-Location).Path,
    [switch]$Uninstall,
    [switch]$OnlyWhenSignedIn
)

$ErrorActionPreference = "Stop"
$names = @{ "11am" = "SportsEngine NBA injuries 11AM"; "5pm" = "SportsEngine NBA injuries 5PM" }

if ($Uninstall) {
    foreach ($n in $names.Values) {
        if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $n -Confirm:$false
            Write-Host "removed: $n"
        }
    }
    return
}

$EngineDir = (Resolve-Path $EngineDir).Path
if (-not (Test-Path (Join-Path $EngineDir "injury_cli.py"))) { throw "injury_cli.py not found in $EngineDir" }

# Python: prefer the py launcher, else python.exe on PATH.
$py = (Get-Command py -ErrorAction SilentlyContinue).Source
$pyArgs = "-3 "
if (-not $py) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source; $pyArgs = "" }
if (-not $py) { throw "Python 3 not found. Install it from python.org (tick 'Add to PATH'), then rerun." }

# 11:00 and 17:00 Eastern converted to this computer's local time (correct even if it is not on ET).
$et = [System.TimeZoneInfo]::FindSystemTimeZoneById("Eastern Standard Time")
function LocalTimeFor([int]$hourEt) {
    $today = [DateTime]::SpecifyKind([DateTime]::Today.AddHours($hourEt), [DateTimeKind]::Unspecified)
    return [System.TimeZoneInfo]::ConvertTime($today, $et, [System.TimeZoneInfo]::Local)
}
if ([System.TimeZoneInfo]::Local.Id -ne $et.Id) {
    Write-Warning "This computer is not on Eastern Time. Times were converted for today; if your zone and ET change clocks on different dates, rerun this script after each change."
}

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 10) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

if ($OnlyWhenSignedIn) {
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
} else {
    # S4U = run whether or not you are signed in, without storing your password.
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType S4U -RunLevel Limited
}

foreach ($slot in @("11am", "5pm")) {
    $hour = @{ "11am" = 11; "5pm" = 17 }[$slot]
    $at = LocalTimeFor $hour
    $taskArgs = "$pyArgs""$EngineDir\injury_cli.py"" collect nba --db ""$EngineDir\engine.db"" --raw-dir ""$EngineDir\data\nba_snapshots"" --slot $slot"
    $action = New-ScheduledTaskAction -Execute $py -Argument $taskArgs -WorkingDirectory $EngineDir
    $trigger = New-ScheduledTaskTrigger -Daily -At $at
    try {
        Register-ScheduledTask -TaskName $names[$slot] -Action $action -Trigger $trigger -Settings $settings `
            -Principal $principal -Description "Paper research: save ESPN NBA injury list ($slot ET)" -Force | Out-Null
    } catch {
        Write-Warning "Could not register '$($names[$slot])' to run while signed out ($($_.Exception.Message)). Rerun as administrator, or add -OnlyWhenSignedIn."
        throw
    }
    Write-Host ("registered: {0} daily at {1:HH:mm} local time" -f $names[$slot], $at)
}
Write-Host "Done. Test now with:  $py $pyArgs`"$EngineDir\injury_cli.py`" collect nba --db `"$EngineDir\engine.db`" --slot 5pm"
