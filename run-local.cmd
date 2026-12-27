@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if /i "%~1"=="setup" goto setup
if not exist "%PY%" (
    echo Run run-local.cmd setup first.
    exit /b 1
)
goto launch

:setup
if exist "%PY%" goto dependencies
py -3.13 -m venv .venv || exit /b 1
:dependencies
"%PY%" -E -s -m pip install -r requirements.txt || exit /b 1
"%PY%" -E -s -m pip check || exit /b 1

:launch
"%PY%" -E -s -B run_local.py %*
exit /b %errorlevel%
