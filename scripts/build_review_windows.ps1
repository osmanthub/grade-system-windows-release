$ErrorActionPreference='Stop'
Set-Location "$PSScriptRoot/.."
function Assert-Success([string]$step) { if ($LASTEXITCODE -ne 0) { throw "$step failed ($LASTEXITCODE)" } }
New-Item -ItemType Directory -Path artifacts -Force | Out-Null
python -m PyInstaller -y --clean --noconsole --onedir --name GradeSystemReview --version-file scripts/review_version.txt --icon assets/AppIcon.ico --add-data 'assets/ReviewSans.ttf;assets' --add-data 'assets/ReviewSans-OFL.txt;assets' --collect-data reportlab --collect-data docx --collect-all pypdfium2 --collect-all pypdfium2_raw --hidden-import PIL._tkinter_finder windows_app.py
Assert-Success 'Freeze'
python scripts/verify_review_tree.py dist/GradeSystemReview
Assert-Success 'Privacy scan'
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (!(Test-Path $iscc)) {
    choco install innosetup --no-progress -y
    Assert-Success 'Install Inno Setup'
}
& $iscc /Qp scripts/review_setup.iss
Assert-Success 'Setup'
$file = (Get-Item artifacts/*Setup.exe).FullName
$target = Join-Path $env:LOCALAPPDATA 'Programs\GradeSystemReview'
if (Test-Path $target) { throw 'Default installation directory is already in use. Run this check on a clean Windows runner.' }
$p=Start-Process -FilePath $file -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "Setup exit $($p.ExitCode)" }
python scripts/verify_review_tree.py "$target"
Assert-Success 'Installed content scan'
$appPath = Join-Path $target 'GradeSystemReview.exe'
if ((Get-FileHash $appPath).Hash -ne (Get-FileHash 'dist/GradeSystemReview/GradeSystemReview.exe').Hash) { throw 'Installed executable mismatch' }
$desktop=[Environment]::GetFolderPath('DesktopDirectory')
$lnk=Join-Path $desktop '学生一体化成绩系统审核版.lnk'
if (!(Test-Path -LiteralPath $lnk)) {
    Get-ChildItem -LiteralPath $desktop -Filter '*.lnk' | Select-Object Name | Format-List
    throw 'Desktop shortcut missing after default installation'
}
Write-Host 'Verified per-user installation and Chinese shortcut name'
$env:APPDATA=Join-Path $env:RUNNER_TEMP '审核验证\空白用户'
$oldPath=$env:Path
try {
    $env:Path="$env:WINDIR\system32;$env:WINDIR"
    $env:PYTHONHOME=$null
    $env:PYTHONPATH=$null
    Start-Process -FilePath $lnk -WorkingDirectory $desktop
    for ($i=0;$i -lt 20;$i++) {
        Start-Sleep -Milliseconds 400
        $proc=Get-Process -Name GradeSystemReview -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $appPath } | Select-Object -First 1
        if ($proc) { break }
    }
    if (!$proc) { throw 'Could not start installed application through its desktop shortcut' }
    Write-Host 'Desktop shortcut started the installed executable with the system-only PATH'
} finally {
    $env:Path=$oldPath
}
try {
    for ($i=0;$i -lt 70;$i++) {
        Start-Sleep -Milliseconds 500
        $proc.Refresh()
        if ($proc.HasExited) {throw 'App quit on launch'}
        if ($proc.MainWindowTitle -like '*2.3.5*' -and $proc.Responding) {break}
    }
    Write-Host "Installed title: $($proc.MainWindowTitle)"
    if ($proc.MainWindowTitle -notlike '*2.3.5*' -or !$proc.Responding) { throw 'No running review window' }
    foreach ($f in (Get-ChildItem $env:APPDATA -Recurse -File -Filter '*.json' -ErrorAction SilentlyContinue)) {
        $data = Get-Content -Raw -LiteralPath $f.FullName | ConvertFrom-Json
        if ($data.course_name -or $data.class_name -or $data.term -or ($data.students | Where-Object { $_.name -or $_.student_id -or $_.usual -or ($_.scores | Where-Object { $_ }) })) { throw 'First launch contains course, roster or grades' }
    }
    Write-Host 'Installed app started, responsive and clean'
    python scripts/verify_installed_scrolling.py ($proc.MainWindowHandle.ToInt64()) $proc.Id
    Assert-Success 'Installed window wheel test'
} finally {
    if (!$proc.HasExited) {
        $null=$proc.CloseMainWindow()
        if (!$proc.WaitForExit(10000)) {$proc.Kill()}
    }
}
