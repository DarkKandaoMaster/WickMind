@echo off
rem 上课用：用单独的 Chrome / Edge 配置打开 WickMind 课堂页 https://47.97.245.232/teacher/live 。
rem 公网 2026-10-26 起有 HTTPS（Let's Encrypt 证书，浏览器不报警告），浮窗（Document Picture-in-Picture）、复制按钮都能用，
rem 不再需要 --unsafely-treat-insecure-origin-as-secure 参数（Edge 129 实测那个参数下浮窗会被浏览器立刻关掉）。
rem 单独的用户数据目录只是为了不和平时的浏览器混在一起（第一次要登录一次），不影响平时用的 Chrome。
rem 用法：双击；或 课堂-启动Chrome.bat https://别的地址
set "ORIGIN=%~1"
if "%ORIGIN%"=="" set "ORIGIN=https://47.97.245.232"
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
start "" "%CHROME%" --user-data-dir="%PROFILE%" --no-first-run --no-default-browser-check "%ORIGIN%/teacher/live"
