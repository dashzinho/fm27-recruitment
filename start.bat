@echo off
cd /d "%~dp0"
echo Starting FM27 Recruitment Board (close this window to stop)...
where uv >nul 2>nul
if errorlevel 1 (python fm27.py --serve --open) else (uv run fm27.py --serve --open)
if %errorlevel%==9009 echo Neither uv nor Python was found. Install uv from https://docs.astral.sh/uv/ and start this again.
pause
