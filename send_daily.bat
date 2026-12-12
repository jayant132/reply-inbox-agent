@echo off
rem Optional: schedule this in Windows Task Scheduler (once a day) instead of clicking "Send now".
cd /d "%~dp0"
call venv\Scripts\activate.bat
python daily_runner.py >> data\send_log.txt 2>&1
