# 一键拉起 WickMind：FastAPI(:8000) + Next.js(:3000)，各开一个窗口。
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = $PSScriptRoot
$py = "D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\python.exe"

Start-Process powershell -ArgumentList @(
  "-NoExit", "-Command",
  "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Set-Location '$root'; & '$py' -m uvicorn app.main:app --app-dir backend --reload --port 8000"
)
Start-Process powershell -ArgumentList @(
  "-NoExit", "-Command",
  "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Set-Location '$root\frontend'; pnpm dev"
)
Write-Host "后端 http://127.0.0.1:8000/api/health   前端 http://localhost:3000"
