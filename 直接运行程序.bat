@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"
set "LOG_FILE=%CD%\WINDOWS_RUN_LOG.txt"

echo 学生一体化成绩系统 Windows 直接运行日志 > "%LOG_FILE%"
echo 时间：%DATE% %TIME% >> "%LOG_FILE%"
echo 当前目录：%CD% >> "%LOG_FILE%"
echo. >> "%LOG_FILE%"

if not exist ".venv\Scripts\python.exe" (
    echo 正在创建 Python 虚拟环境...
    py -3 -m venv .venv >> "%LOG_FILE%" 2>&1
    if errorlevel 1 (
        python -m venv .venv >> "%LOG_FILE%" 2>&1
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo Python 虚拟环境创建失败。请把日志发给我：%LOG_FILE%
    pause
    exit /b 1
)

echo 正在安装依赖...
".venv\Scripts\python.exe" -m pip install --upgrade pip >> "%LOG_FILE%" 2>&1
".venv\Scripts\python.exe" -m pip install -r requirements.txt >> "%LOG_FILE%" 2>&1

echo 正在启动程序...
".venv\Scripts\python.exe" windows_app.py >> "%LOG_FILE%" 2>&1

if errorlevel 1 (
    echo 程序启动失败。请把日志发给我：%LOG_FILE%
    pause
    exit /b 1
)
