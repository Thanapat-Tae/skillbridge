@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

if exist ".venv" goto existing
where.exe uv.exe >nul 2>&1
if errorlevel 1 goto missing_uv

rem Ignore uv config and inherited destination/directory overrides for this run.
set "UV_CONFIG_FILE="
set "UV_WORKING_DIR="
set "UV_PROJECT="
set "UV_TARGET="
set "UV_PREFIX="
set "UV_PIP_TARGET="
set "UV_PIP_PREFIX="
set "UV_SYSTEM_PYTHON="
echo Creating a local Python 3.13 environment...
uv.exe --no-config venv --python 3.13 "%~dp0.venv"
if errorlevel 1 goto failed
echo Installing SkillBridge...
uv.exe --no-config pip install --python "%~dp0.venv\Scripts\python.exe" "%~dp0."
if errorlevel 1 goto failed

".venv\Scripts\python.exe" -I -c "from importlib.metadata import version; from skillbridge.__main__ import create_server; print('Installed SkillBridge ' + version('skillbridge'))"
if errorlevel 1 goto failed

echo.
echo Candidate skill directories (not authorized automatically):
".venv\Scripts\python.exe" -I -X utf8 -c "from pathlib import Path; import os; home = os.environ.get('USERPROFILE'); [print('  ' + str(p)) for p in (Path(home) / d / 'skills' for d in ('.agents', '.claude', '.codex')) if p.is_dir()] if home else print('  USERPROFILE is not set; choose your skill roots manually.')"
if errorlevel 1 echo Warning: Could not list candidate skill directories. Choose roots manually. 1>&2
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
