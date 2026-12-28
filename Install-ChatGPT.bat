@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m pip install "PyJWT[crypto]>=2.10,<3"
) else (
  python -m pip install "PyJWT[crypto]>=2.10,<3"
)
pause
