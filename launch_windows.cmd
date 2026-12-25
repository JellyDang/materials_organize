@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
set PYTHONUTF8=1
if exist "runtime\pythonw.exe" (
  start "" "runtime\pythonw.exe" "main.py" %*
) else (
  py -3 main.py %*
  if errorlevel 1 pause
)
popd
