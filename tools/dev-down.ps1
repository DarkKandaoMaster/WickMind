$sp = Join-Path $env:TEMP "wickmind-dev"; New-Item -ItemType Directory -Force $sp | Out-Null
foreach ($port in 8000, 3000) {
  Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
    $procId = $_.OwningProcess
    try { taskkill /PID $procId /T /F | Out-Null } catch {}
  }
}
if (Test-Path "$sp\pids.txt") {
  foreach ($procId in (Get-Content "$sp\pids.txt") -split " ") { try { taskkill /PID $procId /T /F 2>$null | Out-Null } catch {} }
  Remove-Item "$sp\pids.txt"
}
Start-Sleep -Seconds 1
$left = @(Get-NetTCPConnection -LocalPort 8000,3000 -State Listen -ErrorAction SilentlyContinue)
Write-Output "DOWN remaining=$($left.Count)"
