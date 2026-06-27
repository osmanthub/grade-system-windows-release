# Windows 桌面安装文件包说明

这个文件夹包含在 Windows 11 上生成“学生一体化成绩系统”安装程序所需的全部项目文件。它不是最终安装包。

当前 Windows 版已同步到最新一体化流程：5 个标签、题型与成绩录入联动、成绩录入序号列、Excel 同步、课程流程文件、课程目标达成度 Word 报告和程序图标。

重要说明：

- 这个文件夹用于在 Windows 11 上一键生成真正可分享的 `Setup.exe`。
- 这个文件夹本身不能直接发给普通用户当安装包。
- macOS 不能可靠地直接生成 Windows `.exe` 或 Windows 安装包。
- 更推荐使用 GitHub Actions 自动在 Windows runner 中生成 `Setup.exe`。
- 如果不用 GitHub Actions，才需要把这个完整文件夹复制到 Windows 11 电脑上，再运行一键打包脚本。
- 生成完成后，普通用户只需要 `release\windows\学生一体化成绩系统_Setup.exe` 或便携 zip，不需要 Python。

## 推荐方式：GitHub Actions 生成最终安装包

项目根目录已经包含：

```text
.github\workflows\build-windows-release.yml
```

把项目推送到 GitHub 后，在仓库页面进入：

```text
Actions -> Build Windows Release -> Run workflow
```

构建完成后下载 artifact：

```text
学生一体化成绩系统-Windows11-Setup
```

里面的：

```text
学生一体化成绩系统_Setup.exe
```

才是可以分享给普通 Windows 用户直接安装的软件。

## 在 Windows 11 上生成安装包

1. 把整个文件夹复制到 Windows 11 电脑。
2. 双击：

```text
一键生成Windows安装包.bat
```

也可以双击：

```text
scripts\build_windows_exe.bat
```

3. 脚本会自动创建虚拟环境、安装依赖、运行后端自检，并用 PyInstaller 打包桌面程序。
   - 打包前会运行 `windows_app.py --self-test`，自动生成临时 Excel/Word 并读回检查。
   - 打包时会生成并嵌入 `assets\AppIcon.ico` 程序图标。
   - 脚本会用 PyInstaller 再生成一个不依赖 Inno Setup 的 `Setup.exe`，这个安装器会复制程序并创建桌面、开始菜单快捷方式。
4. 生成的可直接运行程序位于：

```text
release\windows\学生一体化成绩系统\学生一体化成绩系统.exe
```

5. 生成的便携压缩包位于：

```text
release\windows\学生一体化成绩系统_Windows11_便携版.zip
```

6. 正常情况下会生成一键安装包：

```text
release\windows\学生一体化成绩系统_Setup.exe
```

这个 `Setup.exe` 才是可以直接发给普通 Windows 用户安装的软件安装文件。

## 分享给别人

优先分享：

```text
release\windows\学生一体化成绩系统_Setup.exe
```

对方双击安装后即可从开始菜单或桌面快捷方式启动。

如果对方电脑不允许安装软件，可分享：

```text
release\windows\学生一体化成绩系统_Windows11_便携版.zip
```

对方解压后进入 `学生一体化成绩系统` 文件夹，双击 `学生一体化成绩系统.exe` 即可使用。

## 包内关键文件

- `windows_app.py`：Windows 11 桌面程序入口。
- `assets\AppIcon.ico`：Windows 程序和安装包图标。
- `backend_generate.py`：生成 Excel 和 Word 的统一后端。
- `backend_import_workbook.py`：从 Excel 同步成绩到 App 的导入后端。
- `grade_workbook.py`：Excel 成绩统计工作簿生成逻辑。
- `generate_course_attainment_report.py`：Word 课程目标达成度报告生成逻辑。
- `requirements.txt`：Python 依赖清单。
- `run_windows.bat`：开发调试启动脚本。
- `scripts\build_windows_exe.bat`：生成 Windows 可执行程序、便携 zip 和安装包的脚本。
- `scripts\build_windows_setup.ps1`：Windows 一键打包主脚本，会自动准备依赖、打包程序并生成 `Setup.exe`。
- `scripts\windows_setup_launcher.py`：不依赖 Inno Setup 的安装器入口，最终会被打包成 `Setup.exe`。
- `scripts\windows_installer.iss`：备用 Inno Setup 安装器配置。
- `docs\WINDOWS_11_发布与安装说明.md`：详细发布说明。
- `一键生成Windows安装包.bat`：放在根目录，Windows 电脑上直接双击这个文件即可。

## 注意

Windows 打包电脑需要能安装 Python 依赖。如果电脑完全离线，应提前准备 Windows 对应版本的 Python wheel 缓存；macOS 上的 `.venv` 不能作为 Windows 依赖复制使用。Inno Setup 现在只是备用方案，不再是生成 `Setup.exe` 的必要条件。
