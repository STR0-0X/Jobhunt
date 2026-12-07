@echo off
REM Write the letter and answers for every saved job.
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
%PY% -m jobhunt check 60 --saved
%PY% -m jobhunt draft --shortlist
if exist applications start "" applications
pause
