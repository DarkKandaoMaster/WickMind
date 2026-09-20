@echo off
rem Double-click to launch WickMind dev environment: backend (uvicorn :8000) + frontend (pnpm dev :3000),
rem each in its own console window. ROOT is taken from this file's location; edit PY if the path changes.
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "PY=D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\python.exe"

start "WickMind backend"  cmd /k "chcp 65001 >nul && cd /d %ROOT% && %PY% -m uvicorn app.main:app --app-dir backend --reload --port 8000"
start "WickMind frontend" cmd /k "chcp 65001 >nul && cd /d %ROOT%\frontend && pnpm dev"

echo backend  http://127.0.0.1:8000/api/health
echo frontend http://localhost:3000
