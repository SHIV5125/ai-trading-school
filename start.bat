@echo off
start "" http://localhost:8765
powershell -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0server.ps1"
pause
