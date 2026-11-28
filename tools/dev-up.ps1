param([switch]$Mock, [switch]$Fast)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path ((conda info --base).Trim()) "envs/myenv/python.exe"
$sp = Join-Path $env:TEMP "wickmind-dev"; New-Item -ItemType Directory -Force $sp | Out-Null
$env:PYTHONIOENCODING = "utf-8"
$args8000 = if ($Mock) { @("tools\mock_server.py","--port","8000") + $(if ($Fast) { @("--fast") } else { @() }) } else { @("-m","uvicorn","app.main:app","--app-dir","backend","--port","8000") }
$b = Start-Process -FilePath $py -ArgumentList $args8000 -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$sp\backend.out.log" -RedirectStandardError "$sp\backend.err.log"
$f = Start-Process -FilePath "cmd.exe" -ArgumentList @("/c","pnpm dev > `"$sp\frontend.log`" 2>&1") -WorkingDirectory "$root\frontend" -WindowStyle Hidden -PassThru
"$($b.Id) $($f.Id)" | Set-Content "$sp\pids.txt"
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
  Start-Sleep -Seconds 1
  try {
    $h = Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 2
    $p = Invoke-WebRequest "http://localhost:3000/" -TimeoutSec 5 -UseBasicParsing
    if ($h.ok -and $p.StatusCode -eq 200) { $ok = $true; break }
  } catch {}
}
if ($ok) { Write-Output "UP backend=$($b.Id) frontend=$($f.Id)" } else { Write-Output "TIMEOUT"; exit 1 }
