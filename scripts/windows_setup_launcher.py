from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path


APP_NAME = "学生一体化成绩系统"
EXE_NAME = f"{APP_NAME}.exe"


def message(text: str, title: str = APP_NAME, flags: int = 0x40) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags)


def bundle_root() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def install_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Programs" / APP_NAME
    return Path.home() / "AppData" / "Local" / "Programs" / APP_NAME


def start_menu_dir() -> Path:
    app_data = os.environ.get("APPDATA")
    if app_data:
        return Path(app_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
    return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME


def desktop_shortcut_path() -> Path:
    return Path.home() / "Desktop" / f"{APP_NAME}.lnk"


def run_quiet(command: list[str]) -> None:
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def create_shortcut(shortcut: Path, target: Path, working_dir: Path, icon: Path | None = None) -> None:
    shortcut.parent.mkdir(parents=True, exist_ok=True)
    icon_target = icon or target
    ps = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut('{str(shortcut)}')
$Shortcut.TargetPath = '{str(target)}'
$Shortcut.WorkingDirectory = '{str(working_dir)}'
$Shortcut.IconLocation = '{str(icon_target)}'
$Shortcut.Save()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=True,
    )


def write_uninstaller(target_dir: Path) -> Path:
    script = target_dir / f"卸载{APP_NAME}.cmd"
    menu = start_menu_dir()
    desktop = desktop_shortcut_path()
    target_parent = target_dir.parent
    target_name = target_dir.name
    content = f"""@echo off
chcp 65001 >nul
taskkill /IM "{EXE_NAME}" /F >nul 2>nul
del "{desktop}" >nul 2>nul
rmdir /S /Q "{menu}" >nul 2>nul
cd /d "{target_parent}"
start "" cmd /c "timeout /t 1 /nobreak >nul & rmdir /S /Q "{target_name}""
"""
    script.write_text(content, encoding="utf-8")
    return script


def install() -> Path:
    source = bundle_root() / "payload" / "app"
    if not source.exists():
        raise RuntimeError(f"安装包内容不完整，缺少：{source}")

    target = install_dir()
    run_quiet(["taskkill", "/IM", EXE_NAME, "/F"])
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target)

    app_exe = target / EXE_NAME
    if not app_exe.exists():
        raise RuntimeError(f"安装失败，未找到主程序：{app_exe}")

    uninstaller = write_uninstaller(target)
    menu_dir = start_menu_dir()
    create_shortcut(menu_dir / f"{APP_NAME}.lnk", app_exe, target)
    create_shortcut(menu_dir / f"卸载 {APP_NAME}.lnk", uninstaller, target, icon=app_exe)
    create_shortcut(desktop_shortcut_path(), app_exe, target)
    return app_exe


def main() -> int:
    try:
        app_exe = install()
    except Exception as exc:
        message(f"安装失败：\n{exc}", "安装失败", 0x10)
        return 1

    result = message(
        f"{APP_NAME} 已安装完成。\n\n是否现在打开程序？",
        "安装完成",
        0x40 | 0x04,
    )
    if result == 6:
        subprocess.Popen([str(app_exe)], cwd=str(app_exe.parent))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
