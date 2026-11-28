param([string]$Url, [string]$Out, [int]$Budget = 15000, [int]$W = 1400, [int]$H = 900)
$edge = Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"
$tmp = Join-Path $env:TEMP ("edge-prof-" + [guid]::NewGuid().ToString("N"))
& $edge --headless=new --disable-gpu --hide-scrollbars --no-first-run --no-default-browser-check "--user-data-dir=$tmp" "--window-size=$W,$H" "--virtual-time-budget=$Budget" "--screenshot=$Out" $Url 2>$null | Out-Null
if (Test-Path $Out) { Write-Output "SHOT $Out $((Get-Item $Out).Length) bytes" } else { Write-Output "NOSHOT" }
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
