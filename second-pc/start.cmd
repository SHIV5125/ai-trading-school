@echo off
rem Double-click. What it does: backend/research/second_pc.py
cd /d "%~dp0..\backend"
set "DB_PASSWORD=none"
if not exist ".venv\Scripts\python.exe" (echo This PC is not set up yet. See docs\second-pc.md) else .venv\Scripts\python.exe -m research.second_pc start
pause
