@echo off
cd /d "%~dp0"
set NEW_VISITS_PORT=5065
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" web_app.py
) else if exist "%USERPROFILE%\Desktop\SmartUP_visits\.venv\Scripts\python.exe" (
  "%USERPROFILE%\Desktop\SmartUP_visits\.venv\Scripts\python.exe" web_app.py
) else (
  py -3 web_app.py
)
