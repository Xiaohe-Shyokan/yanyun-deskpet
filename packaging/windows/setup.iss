#define AppName "燕云桌宠"
#define AppExe "YanyunDeskpet.exe"

[Setup]
AppId=XiaoheShyokan.YanyunDeskpet
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName}安装程序
AppPublisher={#AppName}项目
DefaultDirName={localappdata}\Programs\YanyunDeskpet
DefaultGroupName={#AppName}
DisableDirPage=no
DisableProgramGroupPage=yes
DisableWelcomePage=no
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
SetupIconFile={#AppIcon}
OutputBaseFilename=YanyunDeskpet-Setup-x64-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "zhcn"; MessagesFile: "ChineseSimplified.isl"

[Messages]
zhcn.WelcomeLabel2=系统检查已通过。下一步可选择安装目录，桌宠和全部运行组件会装在一起。%n%n单击“下一步”继续。

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "qt-licenses\*"; DestDir: "{app}\_internal\LICENSES\Qt"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\角色生成指南.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\examples\motion-reference\*"; DestDir: "{app}\examples\motion-reference"; Flags: ignoreversion
Source: "..\..\examples\pose-references\*"; DestDir: "{app}\examples\pose-references"; Flags: ignoreversion recursesubdirs
Source: "..\..\examples\style-references\chibi-pixel.png"; DestDir: "{app}\examples\style-references"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#AppName}使用说明"; Filename: "{sys}\notepad.exe"; Parameters: """{app}\README.md"""; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#AppExe}"; Description: "启动燕云桌宠"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
