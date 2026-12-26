@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m radgiver %*) || (python -m radgiver %*)
if errorlevel 1 pause
