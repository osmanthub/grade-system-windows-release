$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$AppName = "学生一体化成绩系统"
$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$DistDir = Join-Path $RootDir "release\windows"
$AppDir = Join-Path $DistDir $AppName
$WorkDir = Join-Path $RootDir "build\pyinstaller_windows"
$SpecDir = Join-Path $RootDir "build\windows_spec"
$SetupWorkDir = Join-Path $RootDir "build\pyinstaller_windows_setup"
$SetupSpecDir = Join-Path $RootDir "build\windows_setup_spec"
$SetupPayloadDir = Join-Path $RootDir "build\windows_setup_payload\app"
$PyInstallerConfigDir = Join-Path $RootDir "build\pyinstaller_config"
$SetupPath = Join-Path $DistDir "${AppName}_Setup.exe"
$PortableZipPath = Join-Path $DistDir "${AppName}_Windows11_便携版.zip"
$VenvPython = Join-Path $RootDir ".venv\Scripts\python.exe"
$BuildLogPath = Join-Path $RootDir "build\windows_setup_build.log"
$IconPath = Join-Path $RootDir "assets\AppIcon.ico"

New-Item -ItemType Directory -Force -Path (Split-Path $BuildLogPath -Parent) | Out-Null
try {
    Start-Transcript -Path $BuildLogPath -Force | Out-Null
} catch {
    Write-Host "无法开启构建日志：$($_.Exception.Message)" -ForegroundColor DarkYellow
}

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "== $Message ==" -ForegroundColor Cyan
}

function Assert-File([string]$Path, [string]$Message) {
    if (-not (Test-Path $Path)) {
        throw "$Message：$Path"
    }
}

function Get-PythonLauncher {
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        return @($py.Source, "-3")
    }
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($python) {
        return @($python.Source)
    }
    return $null
}

function Ensure-PythonLauncher {
    $launcher = Get-PythonLauncher
    if ($launcher) {
        return $launcher
    }

    Write-Step "自动安装 Python"
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "未找到 Python，也未检测到 winget。请先安装 Python 3.10 或更高版本，并勾选 Add Python to PATH。"
    }

    & $winget.Source install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements

    $commonPython = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$env:ProgramFiles(x86)\Python312\python.exe"
    )
    foreach ($candidate in $commonPython) {
        if ($candidate -and (Test-Path $candidate)) {
            return @($candidate)
        }
    }

    $launcher = Get-PythonLauncher
    if ($launcher) {
        return $launcher
    }

    throw "Python 已尝试安装，但当前命令窗口仍未找到 python.exe。请重新打开本文件夹，再次双击一键脚本。"
}

function Ensure-Venv {
    if (Test-Path $VenvPython) {
        return
    }
    Write-Step "创建 Python 虚拟环境"
    $launcher = Ensure-PythonLauncher
    $exe = $launcher[0]
    $args = @()
    if ($launcher.Count -gt 1) {
        $args += $launcher[1..($launcher.Count - 1)]
    }
    $args += @("-m", "venv", ".venv")
    Push-Location $RootDir
    try {
        & $exe @args
    } finally {
        Pop-Location
    }
    Assert-File $VenvPython "虚拟环境创建失败，未找到 python.exe"
}

function Get-IsccPath {
    $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }

    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }
    return $null
}

function Ensure-InnoSetup {
    $iscc = Get-IsccPath
    if ($iscc) {
        return $iscc
    }

    Write-Step "自动安装 Inno Setup 编译器"
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "未检测到 Inno Setup，也未检测到 winget。请在 Windows 11 上先安装 Inno Setup 6，或更新系统后重新运行本脚本。"
    }

    & $winget.Source install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements
    $iscc = Get-IsccPath
    if (-not $iscc) {
        throw "Inno Setup 安装后仍未找到 ISCC.exe。请重新打开命令窗口或重启电脑后再次运行本脚本。"
    }
    return $iscc
}

function Write-IExpressDirective([string]$DirectivePath, [string]$SourceDir, [string]$EntryExe, [string]$OutputExe) {
    $escapedSource = $SourceDir.Replace("\", "\\")
    $escapedOutput = $OutputExe.Replace("\", "\\")
    $files = Get-ChildItem -Path $SourceDir -Recurse -File | Sort-Object FullName
    $fileLines = New-Object System.Collections.Generic.List[string]
    $index = 0
    foreach ($file in $files) {
        $relative = [System.IO.Path]::GetRelativePath($SourceDir, $file.FullName)
        $fileLines.Add("FILE$index=`"$relative`"")
        $index += 1
    }
    $fileSection = $fileLines -join "`r`n"
    $fileCount = $files.Count
    $directive = @"
[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=
DisplayLicense=
FinishMessage=
TargetName=$escapedOutput
FriendlyName=$AppName
AppLaunched=$EntryExe
PostInstallCmd=<None>
AdminQuietInstCmd=$EntryExe
UserQuietInstCmd=$EntryExe
SourceFiles=SourceFiles
[Strings]
FILE_COUNT=$fileCount
[SourceFiles]
SourceFiles0=$escapedSource
[SourceFiles0]
$fileSection
"@
    $utf8NoBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($DirectivePath, $directive, $utf8NoBom)
}

function Build-IExpressSetup {
    Write-Step "使用 Windows 内置 IExpress 生成备用 Setup.exe"
    $iexpress = Join-Path $env:WINDIR "System32\iexpress.exe"
    if (-not (Test-Path $iexpress)) {
        throw "Inno Setup 不可用，且未找到 Windows 内置 iexpress.exe，无法生成 Setup.exe。已生成便携版 zip：$PortableZipPath"
    }
    $directivePath = Join-Path $RootDir "build\windows_iexpress_setup.sed"
    New-Item -ItemType Directory -Force -Path (Split-Path $directivePath -Parent) | Out-Null
    Write-IExpressDirective -DirectivePath $directivePath -SourceDir $AppDir -EntryExe "${AppName}.exe" -OutputExe $SetupPath
    & $iexpress /N /Q $directivePath
    Assert-File $SetupPath "IExpress 编译结束，但未找到备用安装包"
}

function Build-PyInstallerSetup {
    Write-Step "生成一键安装 Setup.exe"
    if (Test-Path $SetupPath) {
        Remove-Item $SetupPath -Force
    }
    if (Test-Path $SetupPayloadDir) {
        Remove-Item $SetupPayloadDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $SetupPayloadDir | Out-Null
    Copy-Item (Join-Path $AppDir "*") $SetupPayloadDir -Recurse -Force

    $launcherPath = Join-Path $RootDir "scripts\windows_setup_launcher.py"
    Assert-File $launcherPath "缺少 Windows 安装器启动脚本"

    $dataArg = "$SetupPayloadDir;payload\app"
    & $VenvPython -m PyInstaller -y `
        --windowed `
        --onefile `
        --name "${AppName}_Setup" `
        --icon $IconPath `
        --distpath $DistDir `
        --workpath $SetupWorkDir `
        --specpath $SetupSpecDir `
        --add-data $dataArg `
        $launcherPath

    Assert-File $SetupPath "PyInstaller 编译结束，但未找到一键安装包"
    Write-Host "已生成不依赖 Inno Setup 的安装包。" -ForegroundColor Green
}

function Build-InnoSetup {
    if (Test-Path $SetupPath) {
        Remove-Item $SetupPath -Force
    }
    try {
        Write-Step "尝试使用 Inno Setup 生成安装包"
        $iscc = Ensure-InnoSetup
        $installerSource = Join-Path $RootDir "scripts\windows_installer.iss"
        $installerBuild = Join-Path $RootDir "scripts\windows_installer.generated.iss"
        $installerContent = Get-Content -Raw -Encoding UTF8 $installerSource
        $utf8WithBom = New-Object System.Text.UTF8Encoding $true
        [System.IO.File]::WriteAllText($installerBuild, $installerContent, $utf8WithBom)
        & $iscc $installerBuild
        Assert-File $SetupPath "Inno Setup 编译结束，但未找到安装包"
        Write-Host "已使用 Inno Setup 生成安装包。" -ForegroundColor Green
    } catch {
        Write-Host ""
        Write-Host "Inno Setup 安装包生成失败，改用 Windows 内置备用安装器。" -ForegroundColor Yellow
        Write-Host $_.Exception.Message -ForegroundColor DarkYellow
        Build-IExpressSetup
        Write-Host "已使用 IExpress 生成备用安装包。" -ForegroundColor Green
    }
}

function Build-SetupPackage {
    try {
        Build-PyInstallerSetup
    } catch {
        Write-Host ""
        Write-Host "PyInstaller 安装包生成失败，改用备用安装器流程。" -ForegroundColor Yellow
        Write-Host $_.Exception.Message -ForegroundColor DarkYellow
        Build-InnoSetup
    }
}

Write-Host "学生一体化成绩系统 Windows Setup 一键生成工具" -ForegroundColor Green
Write-Host "项目目录：$RootDir"

Assert-File (Join-Path $RootDir "windows_app.py") "缺少 Windows 程序入口"
Assert-File (Join-Path $RootDir "backend_generate.py") "缺少 Excel/Word 后端"
Assert-File (Join-Path $RootDir "backend_import_workbook.py") "缺少 Excel 同步后端"
Assert-File (Join-Path $RootDir "requirements.txt") "缺少 Python 依赖文件"
Assert-File (Join-Path $RootDir "scripts\windows_setup_launcher.py") "缺少 Windows 一键安装器脚本"
Assert-File $IconPath "缺少 Windows 程序图标"

Ensure-Venv

Write-Step "安装打包依赖"
Push-Location $RootDir
try {
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r requirements.txt pyinstaller

    Write-Step "生成程序图标"
    & $VenvPython assets\generate_app_icon.py

    Write-Step "运行后端自检"
    & $VenvPython windows_app.py --self-test

    Write-Step "生成 Windows 桌面程序"
    if (Test-Path $AppDir) {
        Remove-Item $AppDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

    $env:PYINSTALLER_CONFIG_DIR = $PyInstallerConfigDir
    & $VenvPython -m PyInstaller -y `
        --windowed `
        --onedir `
        --name $AppName `
        --icon $IconPath `
        --distpath $DistDir `
        --workpath $WorkDir `
        --specpath $SpecDir `
        --collect-all openpyxl `
        --collect-all docx `
        --collect-all lxml `
        windows_app.py

    $AppExe = Join-Path $AppDir "${AppName}.exe"
    Assert-File $AppExe "PyInstaller 打包失败，未找到主程序"

    Copy-Item README.md (Join-Path $AppDir "README.md") -Force
    Copy-Item requirements.txt (Join-Path $AppDir "requirements.txt") -Force
    if (Test-Path "docs") {
        Copy-Item docs (Join-Path $AppDir "docs") -Recurse -Force
    }

    Write-Step "生成便携压缩包"
    if (Test-Path $PortableZipPath) {
        Remove-Item $PortableZipPath -Force
    }
    Compress-Archive -Path $AppDir -DestinationPath $PortableZipPath -Force
    & $VenvPython scripts\verify_windows_release_payload.py $PortableZipPath
    if ($LASTEXITCODE -ne 0) {
        throw "Windows release payload verification failed"
    }

    Build-SetupPackage
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "完成。请把这个安装包发给 Windows 用户：" -ForegroundColor Green
Write-Host $SetupPath -ForegroundColor Yellow
Write-Host ""
Write-Host "备用便携版：" -ForegroundColor Green
Write-Host $PortableZipPath -ForegroundColor Yellow
Write-Host ""
Write-Host "构建日志：" -ForegroundColor Green
Write-Host $BuildLogPath -ForegroundColor Yellow

try {
    Stop-Transcript | Out-Null
} catch {
}
