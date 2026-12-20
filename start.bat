@echo off
setlocal
set "PYTHONUTF8=1"
pushd "%~dp0"
if errorlevel 1 exit /b 1

echo [ModelTest] Preparing the local Python environment...
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" start.py %*
    goto finished
)
py -3 --version >nul 2>&1
if not errorlevel 1 (
    py -3 start.py %*
    goto finished
)
python --version >nul 2>&1
if not errorlevel 1 (
    python start.py %*
    goto finished
)
echo [ModelTest] Python 3.10+ was not found. Python 3.13 is recommended.
echo Install Python from https://www.python.org/downloads/windows/
echo Enable "Add python.exe to PATH", then run start.bat again.
popd
pause
exit /b 1

:finished
set "MODELTEST_EXIT=%ERRORLEVEL%"
popd
if not "%MODELTEST_EXIT%"=="0" (
    echo [ModelTest] Startup failed. See the error above.
    pause
)
exit /b %MODELTEST_EXIT%
