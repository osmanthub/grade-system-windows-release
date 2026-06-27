# Windows 11 发布与安装说明

本说明用于把“学生一体化成绩系统”做成可以分享给别人的 Windows 11 桌面程序。

## 当前结论

不要再把 macOS 桌面上的“Windows11 一键安装包生成版”文件夹当成最终安装包发给别人。那个文件夹只是源码构建包，普通用户双击里面的 `.bat` 很容易受 Python、PowerShell、网络、杀毒软件、路径权限影响而失败。

真正能分享给普通 Windows 用户的是构建完成后的：

```text
学生一体化成绩系统_Setup.exe
```

普通用户不需要 Python，不需要 PyInstaller，不需要 Inno Setup。

## 目标

Windows 版必须满足：

- 别人电脑上不需要预先安装 Python。
- 双击 `.exe` 可以打开程序。
- 生成 Excel 成绩统计报告和 Word 课程目标达成度分析报告的功能不删减。
- 与当前 macOS 版使用同一套后端计算逻辑。
- 支持 5 个标签流程：基本设置、题型与目标、成绩录入、成绩统计报告、课程目标达成度分析。
- 成绩录入表包含 `序号` 列，序号自动生成，不参与粘贴导入。
- 每门课生成独立课程流程文件夹，并在 Windows 用户的 `%APPDATA%\学生一体化成绩系统\课程记录索引.json` 中记录最近课程。
- 程序和安装包使用 `assets\AppIcon.ico` 作为图标。

## 推荐发布方式：GitHub Actions 自动生成 Setup.exe

这是当前最稳的 Windows 发布方式，因为构建发生在真正的 Windows runner 中，不依赖你的 Mac，也不依赖普通用户电脑。

项目已经提供自动构建文件：

```text
.github\workflows\build-windows-release.yml
```

操作步骤：

1. 把项目推送到 GitHub 仓库。
2. 打开 GitHub 仓库页面。
3. 进入 `Actions`。
4. 选择 `Build Windows Release`。
5. 点击 `Run workflow`。
6. 等待构建完成。
7. 在本次 workflow 的 `Artifacts` 区域下载：

```text
学生一体化成绩系统-Windows11-Setup
```

下载解压后应看到：

```text
学生一体化成绩系统_Setup.exe
学生一体化成绩系统_Windows11_便携版.zip
windows_setup_build.log
```

把 `学生一体化成绩系统_Setup.exe` 发给普通 Windows 11 用户即可。

## 备用发布方式：在 Windows 11 电脑上本地构建

只有在不用 GitHub Actions 时，才需要在 Windows 11 电脑上本地构建。

必须在 Windows 11 电脑上构建 Windows 可执行程序。macOS 不能可靠地直接生成 Windows `.exe`。

Windows 11 构建电脑需要：

- Python 3.10 或更新版本。
- 可联网安装依赖，或已经准备好 pip 依赖缓存。
- 脚本会用 PyInstaller 直接生成一个不依赖 Inno Setup 的一键安装器；如果该路径失败，才会尝试备用安装器流程。

## Windows 11 本地一键打包

把整个项目文件夹复制到 Windows 11 电脑后，双击：

```text
一键生成Windows安装包.bat
```

也可以双击 `scripts\build_windows_exe.bat`，二者进入同一个打包流程。

脚本会执行以下步骤：

1. 创建 `.venv` 虚拟环境。
2. 安装 `requirements.txt` 和 `pyinstaller`。
3. 运行 `windows_app.py --self-test`，验证 Excel/Word 后端能生成并读回工作簿。
4. 生成并嵌入 Windows 程序图标。
5. 用 PyInstaller 生成自包含 Windows 程序目录。
6. 生成便携 zip。
7. 用 PyInstaller 再生成一个一键安装器 `学生一体化成绩系统_Setup.exe`。
8. 这个 `Setup.exe` 会把程序安装到当前 Windows 用户目录，并创建桌面快捷方式和开始菜单快捷方式。

## 生成产物

可直接运行的程序目录：

```text
release\windows\学生一体化成绩系统\
```

主程序：

```text
release\windows\学生一体化成绩系统\学生一体化成绩系统.exe
```

可发给别人解压使用的便携包：

```text
release\windows\学生一体化成绩系统_Windows11_便携版.zip
```

正常情况下会生成一键安装包：

```text
release\windows\学生一体化成绩系统_Setup.exe
```

推荐给普通用户分享 `学生一体化成绩系统_Setup.exe`；如果对方电脑不允许安装软件，则分享 `学生一体化成绩系统_Windows11_便携版.zip`。

## 不能作为最终交付物的文件

以下内容不能直接发给普通用户当安装包：

```text
学生一体化成绩系统_Windows11一键安装包生成版
学生一体化成绩系统_Windows11一键安装包生成版.zip
BUILD_WINDOWS_SETUP.bat
一键生成Windows安装包.bat
scripts\build_windows_exe.bat
```

这些是给构建电脑或 GitHub Actions 使用的源码和脚本。普通用户收到后仍然需要构建环境，因此不符合“直接安装使用”的要求。

## 用户安装方式

### 安装包方式

1. 双击 `学生一体化成绩系统_Setup.exe`。
2. 按安装向导完成安装。
3. 从开始菜单或桌面快捷方式启动。

### 便携版方式

1. 解压 `学生一体化成绩系统_Windows11_便携版.zip`。
2. 进入解压后的 `学生一体化成绩系统` 文件夹。
3. 双击 `学生一体化成绩系统.exe`。

## 验证

打包脚本已经内置后端自检。构建完成后，建议在 Windows 11 上再手工验证：

1. 打开程序。
2. 在“基本设置”中填写课程名称、班级和学期。
3. 在“题型与目标”中修改题型数量和分值，确认“成绩录入”列同步变化。
4. 在“成绩录入”中粘贴或输入两名学生成绩。
5. 在“成绩统计报告”中生成 Excel。
6. 在“课程目标达成度分析”中生成 Word。
7. 关闭程序后重新打开，使用“从 Excel 同步成绩”读回刚才生成的 Excel。

## 注意

- Windows 版入口是 `windows_app.py`，不是旧的 `app.py` 或 `web_app.py`。
- `一键生成Windows安装包.bat` 和 `scripts\build_windows_exe.bat` 会打包当前 5 标签桌面版。
- 不要只发送项目源码给普通用户；普通用户应收到安装包或便携 zip。
- 如果 Windows Defender 首次扫描时间较长，属于 PyInstaller 程序常见现象，等待扫描结束后再打开。
