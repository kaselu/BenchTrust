@echo off
setlocal
cd /d "%~dp0BenchTrust"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 -m fieldlab.server
) else (
  python -B -X utf8 -m fieldlab.server
)
if errorlevel 1 pause
