@echo off
rem Start Robot System Optimizer v2 (Qt). Optional argument: a project folder.
cd /d "%~dp0"
echo Starting Robot System Optimizer v2; the window opens in a few seconds...
"%USERPROFILE%\miniforge3\envs\rso2\python.exe" -m app %*
