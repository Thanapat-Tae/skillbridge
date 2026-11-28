@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

if exist ".venv" goto existing
where.exe uv.exe >nul 2>&1
if errorlevel 1 goto missing_uv

echo Creating a local Python 3.13 environment...
uv.exe venv --python 3.13 .venv
if errorlevel 1 goto failed
echo Installing SkillBridge...
uv.exe pip install --python ".venv\Scripts\python.exe" .
if errorlevel 1 goto failed

".venv\Scripts\python.exe" -I -c "from importlib.metadata import version; from skillbridge.__main__ import create_server; print('Installed SkillBridge ' + version('skillbridge'))"
if errorlevel 1 goto failed

echo.
echo Candidate skill directories (not authorized automatically):
if exist "%USERPROFILE%\.agents\skills\." echo   "%USERPROFILE%\.agents\skills"
if exist "%USERPROFILE%\.claude\skills\." echo   "%USERPROFILE%\.claude\skills"
if exist "%USERPROFILE%\.codex\skills\." echo   "%USERPROFILE%\.codex\skills"
echo.
echo Installation complete. No tunnel or plugin was created.
echo Review and explicitly set SKILLBRIDGE_ROOTS before starting the server.
echo See docs\installation.md for local startup and manual tunnel setup.
popd
exit /b 0

:existing
echo A .venv already exists. Refusing to modify it. 1>&2
echo Use the manual installation instructions or a fresh checkout. 1>&2
popd
exit /b 1

:missing_uv
echo uv.exe not found. Install uv and reopen CMD, then retry. 1>&2
echo   winget install --id astral-sh.uv -e 1>&2
popd
exit /b 1

:failed
echo Installation failed. Any partial .venv has been left intact. 1>&2
echo Review the error and use a fresh checkout or the manual instructions. 1>&2
popd
exit /b 1
