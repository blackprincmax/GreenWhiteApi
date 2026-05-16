@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "PROJECT_DIR="

if exist "%SCRIPT_DIR%web_app.py" set "PROJECT_DIR=%SCRIPT_DIR%"
if not defined PROJECT_DIR if exist "%SCRIPT_DIR%SmartUP_visits\web_app.py" set "PROJECT_DIR=%SCRIPT_DIR%SmartUP_visits"
if not defined PROJECT_DIR if exist "%SCRIPT_DIR%SmartUP Visits\web_app.py" set "PROJECT_DIR=%SCRIPT_DIR%SmartUP Visits"
if not defined PROJECT_DIR if exist "%USERPROFILE%\Desktop\SmartUP_visits\web_app.py" set "PROJECT_DIR=%USERPROFILE%\Desktop\SmartUP_visits"
if not defined PROJECT_DIR if exist "%USERPROFILE%\Desktop\SmartUP Visits\web_app.py" set "PROJECT_DIR=%USERPROFILE%\Desktop\SmartUP Visits"
if not defined PROJECT_DIR if exist "%USERPROFILE%\Downloads\SmartUP_visits\web_app.py" set "PROJECT_DIR=%USERPROFILE%\Downloads\SmartUP_visits"
if not defined PROJECT_DIR if exist "%USERPROFILE%\Downloads\SmartUP Visits\web_app.py" set "PROJECT_DIR=%USERPROFILE%\Downloads\SmartUP Visits"

if not defined PROJECT_DIR (
  echo Could not find the SmartUP_visits project folder.
  echo.
  echo Put this launcher on Desktop and extract the folder on Desktop or Downloads as:
  echo   %USERPROFILE%\Desktop\SmartUP_visits
  echo.
  pause
  exit /b 1
)

cd /d "%PROJECT_DIR%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_DIR%\Launch_SmartUP_Visits.ps1"
