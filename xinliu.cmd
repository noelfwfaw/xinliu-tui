@echo off
setlocal
chcp 65001 >nul 2>nul
title XinLiu TUI
set "PYTHONUTF8=1"
cd /d "%~dp0"

rem Prefer a project virtualenv, then fall back to the Python on PATH.
set "PYEXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYEXE=%~dp0.venv\Scripts\python.exe"

"%PYEXE%" -c "import sys" >nul 2>nul
if errorlevel 1 (
  echo.
  echo Python 3.11+ was not found.
  echo Install Python, or create a .venv in this folder first.
  echo.
  if not defined XINLIU_NO_PAUSE pause
  exit /b 1
)

rem A wider console makes the metric strip and the side panel fit.  Do not
rem resize a Windows Terminal window; the user controls its viewport.
if not defined WT_SESSION mode con cols=120 lines=36 >nul 2>nul

if "%~1"=="" goto run_default
if exist "%~1" goto run_file

"%PYEXE%" -m xinliu_tui %*
set "RC=%ERRORLEVEL%"
goto done

:run_file
"%PYEXE%" -m xinliu_tui --article "%~1"
set "RC=%ERRORLEVEL%"
goto done

:run_default
"%PYEXE%" -m xinliu_tui
set "RC=%ERRORLEVEL%"

:done
if not "%RC%"=="0" (
  echo.
  echo XinLiu exited with code %RC%.
)
echo.
if not defined XINLIU_NO_PAUSE pause
exit /b %RC%
