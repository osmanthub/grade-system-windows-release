@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"
set "LOG_FILE=%CD%\WINDOWS_ENV_CHECK_LOG.txt"
set "DESKTOP_LOG=%USERPROFILE%\Desktop\学生一体化成绩系统_WINDOWS_ENV_CHECK_LOG.txt"

echo 学生一体化成绩系统 Windows 环境检查 > "%LOG_FILE%"
echo 时间：%DATE% %TIME% >> "%LOG_FILE%"
echo 当前目录：%CD% >> "%LOG_FILE%"
echo 用户：%USERNAME% >> "%LOG_FILE%"
echo 计算机：%COMPUTERNAME% >> "%LOG_FILE%"
echo. >> "%LOG_FILE%"

echo ==== 系统版本 ==== >> "%LOG_FILE%"
ver >> "%LOG_FILE%" 2>&1
echo. >> "%LOG_FILE%"

echo ==== 文件是否存在 ==== >> "%LOG_FILE%"
if exist "windows_app.py" (echo windows_app.py: OK >> "%LOG_FILE%") else (echo windows_app.py: MISSING >> "%LOG_FILE%")
if exist "scripts\build_windows_setup.ps1" (echo scripts\build_windows_setup.ps1: OK >> "%LOG_FILE%") else (echo scripts\build_windows_setup.ps1: MISSING >> "%LOG_FILE%")
if exist "scripts\windows_setup_launcher.py" (echo scripts\windows_setup_launcher.py: OK >> "%LOG_FILE%") else (echo scripts\windows_setup_launcher.py: MISSING >> "%LOG_FILE%")
if exist "requirements.txt" (echo requirements.txt: OK >> "%LOG_FILE%") else (echo requirements.txt: MISSING >> "%LOG_FILE%")
echo. >> "%LOG_FILE%"

echo ==== PowerShell ==== >> "%LOG_FILE%"
where powershell >> "%LOG_FILE%" 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "$PSVersionTable.PSVersion; Get-ExecutionPolicy -List" >> "%LOG_FILE%" 2>&1
echo. >> "%LOG_FILE%"

echo ==== Python ==== >> "%LOG_FILE%"
where py >> "%LOG_FILE%" 2>&1
py -3 --version >> "%LOG_FILE%" 2>&1
where python >> "%LOG_FILE%" 2>&1
python --version >> "%LOG_FILE%" 2>&1
echo. >> "%LOG_FILE%"

echo ==== Winget ==== >> "%LOG_FILE%"
where winget >> "%LOG_FILE%" 2>&1
winget --version >> "%LOG_FILE%" 2>&1
echo. >> "%LOG_FILE%"

echo ==== 路径长度 ==== >> "%LOG_FILE%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "'PathLength=' + (Get-Location).Path.Length" >> "%LOG_FILE%" 2>&1

copy "%LOG_FILE%" "%DESKTOP_LOG%" >nul 2>nul

echo 环境检查完成。
echo 请把下面这个日志文件发给我：
echo %LOG_FILE%
echo 桌面也复制了一份：
echo %DESKTOP_LOG%
pause
