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
$target = Join-Path $env:RUNNER_TEMP '审核验证\应用'
$p=Start-Process -FilePath $file -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="' + $target + '"') -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "Setup exit $($p.ExitCode)" }
python scripts/verify_review_tree.py "$target"
Assert-Success 'Installed content scan'
$appPath = Join-Path $target 'GradeSystemReview.exe'
if ((Get-FileHash $appPath).Hash -ne (Get-FileHash 'dist/GradeSystemReview/GradeSystemReview.exe').Hash) { throw 'Installed executable mismatch' }
$env:APPDATA=Join-Path $env:RUNNER_TEMP '审核验证\空白用户'
$proc=Start-Process -FilePath $appPath -WorkingDirectory $target -PassThru
try {
    for ($i=0;$i -lt 70;$i++) {
        Start-Sleep -Milliseconds 500
        $proc.Refresh()
        if ($proc.HasExited) {throw 'App quit on launch'}
        if ($proc.MainWindowTitle -like '*2.3.2*' -and $proc.Responding) {break}
    }
    Write-Host "Installed title: $($proc.MainWindowTitle)"
    if ($proc.MainWindowTitle -notlike '*2.3.2*' -or !$proc.Responding) { throw 'No running review window' }
    foreach ($f in (Get-ChildItem $env:APPDATA -Recurse -File -Filter '*.json' -ErrorAction SilentlyContinue)) {
        $data = Get-Content -Raw -LiteralPath $f.FullName | ConvertFrom-Json
        if ($data.course_name -or $data.class_name -or $data.term -or ($data.students | Where-Object { $_.name -or $_.student_id -or $_.usual -or ($_.scores | Where-Object { $_ }) })) { throw 'First launch contains course, roster or grades' }
    }
    Write-Host 'Installed app started, responsive and clean'
} finally {
    if (!$proc.HasExited) {
        $null=$proc.CloseMainWindow()
        if (!$proc.WaitForExit(10000)) {$proc.Kill()}
    }
}
