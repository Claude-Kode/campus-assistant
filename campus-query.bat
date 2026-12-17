@echo off
chcp 65001 >nul
title Campus Query
cd /d "%~dp0"

set "UV=%USERPROFILE%\AppData\Local\Programs\Python\Python314\Scripts\uv.exe"
if not exist "%UV%" set "UV=uv"

"%UV%" run campus refresh

echo.
echo exit=%ERRORLEVEL%
pause >nul
