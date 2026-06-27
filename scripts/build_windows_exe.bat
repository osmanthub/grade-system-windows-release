@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0\.."

set "ROOT_DIR=%CD%"
set "LOG_FILE=%ROOT_DIR%\WINDOWS_BUILD_LOG.txt"
set "DESKTOP_LOG=%USERPROFILE%\Desktop\学生一体化成绩系统_WINDOWS_BUILD_LOG.txt"

echo 学生一体化成绩系统 Windows 构建日志 > "%LOG_FILE%"
echo 启动时间：%DATE% %TIME% >> "%LOG_FILE%"
echo 当前目录：%ROOT_DIR% >> "%LOG_FILE%"
echo 用户：%USERNAME% >> "%LOG_FILE%"
echo 计算机：%COMPUTERNAME% >> "%LOG_FILE%"
echo. >> "%LOG_FILE%"

echo 正在生成 Windows Setup 安装包，请不要关闭这个窗口。
echo 日志文件：
echo %LOG_FILE%
echo.

where powershell >> "%LOG_FILE%" 2>&1
if errorlevel 1 (
    echo 未找到 powershell，无法继续。>> "%LOG_FILE%"
    copy "%LOG_FILE%" "%DESKTOP_LOG%" >nul 2>nul
    echo 未找到 powershell，无法继续。请把日志发给我：%LOG_FILE%
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%\scripts\build_windows_setup.ps1" >> "%LOG_FILE%" 2>&1
set EXIT_CODE=%ERRORLEVEL%

echo. >> "%LOG_FILE%"
echo 结束时间：%DATE% %TIME% >> "%LOG_FILE%"
echo 退出码：%EXIT_CODE% >> "%LOG_FILE%"
copy "%LOG_FILE%" "%DESKTOP_LOG%" >nul 2>nul

echo.
if "%EXIT_CODE%"=="0" (
    echo Windows Setup 安装包生成完成。
    echo 安装包位置：
    echo %ROOT_DIR%\release\windows\学生一体化成绩系统_Setup.exe
) else (
    echo Windows Setup 安装包生成失败，错误码：%EXIT_CODE%
    echo 请把这个日志文件发给我：
    echo %LOG_FILE%
    echo 桌面也复制了一份：
    echo %DESKTOP_LOG%
)
echo.
pause
exit /b %EXIT_CODE%
