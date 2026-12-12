@echo off
cd /d "%~dp0"
call venv\Scripts\activate.bat
echo Open http://localhost:8000 in your browser. Leave this window open while sending.
python -m uvicorn ui.dashboard:app --host 127.0.0.1 --port 8000
pause
