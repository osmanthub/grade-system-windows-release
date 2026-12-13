#define ReviewName "学生一体化成绩系统审核版"
[Setup]
AppId={{313229C5-D633-4887-9606-136A57E1B53F}
AppName={#ReviewName}
AppVersion=2.3.1
VersionInfoVersion=2.3.1.0
AppPublisher=osmanthub
DefaultDirName={localappdata}\Programs\GradeSystemReview
DefaultGroupName={#ReviewName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
OutputDir=..\artifacts
OutputBaseFilename=GradeSystem-2.3.1-Windows-x64-Setup
SetupIconFile=..\assets\AppIcon.ico
UninstallDisplayIcon={app}\GradeSystemReview.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
[Files]
Source: "..\dist\GradeSystemReview\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\{#ReviewName}"; Filename: "{app}\GradeSystemReview.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#ReviewName}"; Filename: "{app}\GradeSystemReview.exe"; WorkingDir: "{app}"
[Run]
Filename: "{app}\GradeSystemReview.exe"; Description: "启动{#ReviewName}"; Flags: postinstall nowait skipifsilent
