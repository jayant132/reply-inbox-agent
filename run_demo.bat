@echo off
rem Preview the dashboard with FAKE data. Nothing is sent, your real data is not touched.
cd /d "%~dp0"
call venv\Scripts\activate.bat
echo Open http://127.0.0.1:8001 in your browser.
python -m tools.demo
pause
