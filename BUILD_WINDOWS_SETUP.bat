@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"
call scripts\build_windows_exe.bat
