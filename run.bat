@echo off
rem Start Robot System Optimizer v2 (Qt). Optional argument: a project folder.
rem Uses the bundled environment in env\ (portable zip, scripts\make_portable.py) when present,
rem otherwise the Miniforge "rso2" environment.
setlocal
cd /d "%~dp0"
set "ENV=%~dp0env"
if exist "%ENV%\python.exe" goto portable
set "PY=%USERPROFILE%\miniforge3\envs\rso2\python.exe"
if exist "%PY%" goto run
echo No Python environment found: neither "%ENV%" nor "%PY%".
exit /b 1

:portable
set "PY=%ENV%\python.exe"
if exist "%ENV%\.unpacked" goto run
echo First start: preparing the bundled Python environment (once, about a minute)...
"%ENV%\Scripts\conda-unpack.exe"
if errorlevel 1 goto unpackfail
echo done> "%ENV%\.unpacked"
goto run

:unpackfail
echo conda-unpack failed. Unzip the bundle again into a folder you can write to and retry.
exit /b 1

:run
echo Starting Robot System Optimizer v2; the window opens in a few seconds...
"%PY%" -m app %*
