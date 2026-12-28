@echo off
cd /d "%~dp0"
py -3 -m pip install --target .deps playwright
pause
