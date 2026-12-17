@echo off
chcp 65001 >nul
title 查询教务系统
cd /d "%~dp0"

set "UV=%USERPROFILE%\AppData\Local\Programs\Python\Python314\Scripts\uv.exe"
if not exist "%UV%" set "UV=uv"

echo [1/2] 检查 aTrust 隧道...
"%UV%" run campus refresh

echo.
echo 退出码: %ERRORLEVEL%
echo 按任意键关闭...
pause >nul
