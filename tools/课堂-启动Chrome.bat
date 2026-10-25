@echo off
rem 上课用：用单独的 Chrome 配置启动，并把公网 HTTP 地址当作安全站点，
rem 这样画中画浮窗（Document Picture-in-Picture）和麦克风都能用，不需要 HTTPS。
rem 只影响这个快捷方式启动的 Chrome，不影响平时用的 Chrome。
rem 用法：双击；或 课堂-启动Chrome.bat http://你的地址:3000
set "ORIGIN=%~1"
if "%ORIGIN%"=="" set "ORIGIN=http://47.97.245.232:3000"
set "PROFILE=%LOCALAPPDATA%\WickMindChrome"
set "CHROME="
for %%P in ("%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe") do (
  if not defined CHROME if exist %%P set "CHROME=%%~P"
)
if not defined CHROME (
  echo 没找到 Chrome 或 Edge，请先安装 Chrome。
  pause
  exit /b 1
)
start "" "%CHROME%" --user-data-dir="%PROFILE%" --unsafely-treat-insecure-origin-as-secure=%ORIGIN% --no-first-run --no-default-browser-check "%ORIGIN%/teacher/live"
