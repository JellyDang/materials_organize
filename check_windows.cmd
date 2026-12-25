@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
set PYTHONUTF8=1
if exist "runtime\python.exe" (
  "runtime\python.exe" scripts\windows_start.py
  goto finish
)
where py >nul 2>nul
if errorlevel 1 (
  python scripts\windows_start.py
) else (
  py -3 scripts\windows_start.py
)
:finish
set "status=%errorlevel%"
popd
pause
exit /b %status%
