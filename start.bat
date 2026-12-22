@echo off
cd /d "%~dp0"
echo Starting FM27 Recruitment Board (close this window to stop)...
where uv >nul 2>nul
if errorlevel 1 (python fm27.py --serve --open) else (uv run fm27.py --serve --open)
pause
