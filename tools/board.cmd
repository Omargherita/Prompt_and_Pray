@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0board.ps1" %*
exit /b %ERRORLEVEL%
