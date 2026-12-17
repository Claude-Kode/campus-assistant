@echo off
chcp 65001 >nul
cd /d "%~dp0\.."

set "UV=%USERPROFILE%\AppData\Local\Programs\Python\Python314\Scripts\uv.exe"
if not exist "%UV%" set "UV=uv"

"%UV%" run python scripts\daily_exams.py >> data\out\daily.log 2>&1
