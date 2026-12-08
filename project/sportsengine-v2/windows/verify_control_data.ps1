<#
Checks that the 27 frozen NFL stats files used by the real-data control tests are present and are
byte-for-byte the files the golden results were made from (SHA-256 in tests\golden\real_inputs_sha256.txt).

    powershell -ExecutionPolicy Bypass -File windows\verify_control_data.ps1 [-DataDir data_cache\nfl_stats]
#>
param([string]$DataDir = "data_cache\nfl_stats")
$bad = 0
foreach ($line in Get-Content "tests\golden\real_inputs_sha256.txt") {
    $want, $name = $line -split "\s+", 2
    $p = Join-Path $DataDir $name
    if (-not (Test-Path $p)) { Write-Host "MISSING  $name"; $bad++; continue }
    $got = (Get-FileHash -Algorithm SHA256 $p).Hash.ToLower()
    if ($got -ne $want) { Write-Host "DIFFERENT $name"; $bad++ } else { Write-Host "ok       $name" }
}
if ($bad) { Write-Host "$bad file(s) missing or different: the real-data control tests will skip or fail."; exit 1 }
Write-Host "All 27 frozen input files present and identical."
