; NOVA Desktop Windows Installer Script (Inno Setup 6)

#define MyAppName "NOVA"
#define MyAppVersion "0.7.0-beta"
#define MyAppPublisher "NOVA Local AI"
#define MyAppExeName "NOVA.exe"
#define ProjectRoot "c:\Users\dudha\OneDrive\Documents\AI-Agent"

[Setup]
AppId={{8F3B5C1E-4E2A-4D8F-9B61-7A2E9C4D105A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\NOVA
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#ProjectRoot}\installer\output
OutputBaseFilename=NOVA-Desktop-Setup-0.7.0-beta
SetupIconFile={#ProjectRoot}\nova_app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#ProjectRoot}\installer\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\nova_app.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\installer\nova_home.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\nova_app.ico"; Comment: "NOVA — Desktop AI Companion & Assistant"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\nova_app.ico"; Tasks: desktopicon; Comment: "NOVA — Desktop AI Companion & Assistant"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
