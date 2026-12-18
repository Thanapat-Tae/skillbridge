@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Local Python environment not found. Run install.cmd first. 1>&2
    popd
    exit /b 1
)
set "ERRORLEVEL="
".venv\Scripts\python.exe" -I -B windows_runtime.py rollback
set "result=%errorlevel%"
popd
exit /b %result%
