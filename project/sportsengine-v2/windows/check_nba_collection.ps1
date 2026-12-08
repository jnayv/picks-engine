<#
Checks that the two NBA injury collection tasks are registered AND are actually collecting.
Paper research only. Run from the engine folder:

    powershell -ExecutionPolicy Bypass -File windows\check_nba_collection.ps1

It prints, for each task: whether it exists, its state, last run time, last result code and next run
time. Then it runs `injury_cli.py health nba`, which reads the database and says HEALTHY only if
every slot due in the last 2 days has a successful snapshot (ok / unchanged / partial). A failed or
missed slot is named. Exit code 0 only if both tasks exist, neither last run failed, and health
passes. Right after installing, health will say NOT HEALTHY until both slots have run once.
#>
param([string]$EngineDir = (Get-Location).Path, [int]$Days = 2)

$EngineDir = (Resolve-Path $EngineDir).Path
$names = @("SportsEngine NBA injuries 11AM", "SportsEngine NBA injuries 5PM")
$problems = 0

foreach ($n in $names) {
    $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
    if (-not $t) {
        Write-Host "MISSING: task '$n' is not registered. Run windows\install_nba_collection.ps1."
        $problems++
        continue
    }
    $i = Get-ScheduledTaskInfo -TaskName $n
    # LastTaskResult: 0 = success, 1 = the collector ran but every attempt failed, 2 = another
    # collection was already running, 267011 (0x41303) = has never run yet.
    $never = ($i.LastTaskResult -eq 267011)
    $resultText = if ($never) { "has not run yet" } else { "0x{0:X}" -f $i.LastTaskResult }
    Write-Host ("{0}: state={1}  last run={2}  last result={3}  next run={4}" -f $n, $t.State, $i.LastRunTime, $resultText, $i.NextRunTime)
    Write-Host ("    runs: {0} {1}" -f $t.Actions[0].Execute, $t.Actions[0].Arguments)
    if ($t.State -eq "Disabled") { Write-Host "    PROBLEM: task is disabled"; $problems++ }
    if (-not $never -and $i.LastTaskResult -ne 0) { Write-Host "    PROBLEM: last run did not succeed"; $problems++ }
}

$py = (Get-Command py -ErrorAction SilentlyContinue).Source
$pyArgs = @("-3")
if (-not $py) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source; $pyArgs = @() }
if (-not $py) { Write-Host "Python 3 not found"; exit 1 }

Write-Host ""
& $py @pyArgs (Join-Path $EngineDir "injury_cli.py") health nba --db (Join-Path $EngineDir "engine.db") --days $Days
if ($LASTEXITCODE -ne 0) { $problems++ }

Write-Host ""
if ($problems -eq 0) { Write-Host "VERIFIED: both tasks registered and collecting." ; exit 0 }
Write-Host "NOT VERIFIED: $problems problem(s) above. Raw responses and error files are in data\nba_snapshots."
exit 1
