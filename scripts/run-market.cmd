@echo off
setlocal
set "PYTHONUTF8=1"
set "PY="
if exist "%~dp0..\.local-python" set /p PY=<"%~dp0..\.local-python"
if defined PY if exist "%PY%" goto run
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY%" goto run
where py.exe >nul 2>&1
if not errorlevel 1 (
  py.exe -3.12 -X utf8 -B "%~dp0q22_market.py" %*
  exit /b
)
echo No working Python 3.12 found. Install Python 3.12 x64 or configure .local-python. 1>&2
exit /b 3
:run
"%PY%" -X utf8 -B "%~dp0q22_market.py" %*
exit /b %ERRORLEVEL%
