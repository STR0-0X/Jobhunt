@echo off
REM Fill each saved job's application form in a browser. You click Submit.
REM Double-click. Runs from the repository folder without installing anything.
setlocal
cd /d "%~dp0\..\.."
set PYTHONPATH=%CD%\src
set PY=
where py >nul 2>&1 && set PY=py -3
if not defined PY (where python >nul 2>&1 && set PY=python)
if not defined PY (
  echo Python was not found. Install it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during setup.
  pause
  exit /b 1
)
%PY% -c "import playwright" >nul 2>&1
if errorlevel 1 (
  echo Installing Playwright, one time only...
  %PY% -m pip install --user --quiet playwright
)
%PY% -m jobhunt fill
pause
