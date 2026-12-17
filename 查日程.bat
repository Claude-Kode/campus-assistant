@echo off
chcp 65001 >nul
title 本周日程
cd /d "%~dp0"
set "UV=%USERPROFILE%\AppData\Local\Programs\Python\Python314\Scripts\uv.exe"
if not exist "%UV%" set "UV=uv"
"%UV%" run campus cal week
echo.
"%UV%" run campus cal export --days 7
echo.
pause >nul
