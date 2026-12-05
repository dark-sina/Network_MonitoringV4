; Inno Setup script for Network Monitor 4 — produces a single setup .exe.
;
; Build (PyInstaller build must exist in dist\NetworkMonitor4 first):
;
;     .venv\Scripts\python.exe scripts\make_installer.py
;
; The output name matters: netmon/updater.py downloads the release asset
; "NetworkMonitor-Setup-<version>.exe" and runs it with /SILENT, and
; netmon/updater.py's docstring points at this file.
;
; Per-user install by default (no UAC prompt just to install); the installer
; offers "install for all users" when started by an administrator.

#ifndef AppVer
  #define AppVer "0.0.0"
#endif

#define AppName "Network Monitor"
#define AppExe "NetworkMonitor4.exe"
#define AppPublisher "dark-sina"
#define AppUrl "https://github.com/dark-sina/Network_MonitoringV4"
#define RepoRoot ".."

[Setup]
; Stable AppId: keep it unchanged so upgrades replace, not duplicate, the app.
AppId={{8F3C2A64-5B7E-4F1D-9C3A-6E5D2B1A7C40}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}/issues
AppUpdatesURL={#AppUrl}/releases
VersionInfoVersion={#AppVer}
VersionInfoDescription={#AppName} Setup
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVer}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile={#RepoRoot}\LICENSE
OutputDir={#RepoRoot}\dist
OutputBaseFilename=NetworkMonitor-Setup-{#AppVer}
SetupIconFile={#RepoRoot}\app_icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVer}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; x64 only: the bundled Qt WebEngine and the Win32 probes are 64-bit.
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Default to a per-user install; an admin can pick "all users" instead.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; Ask the running app to close (it holds the history DB open).
CloseApplications=yes
CloseApplicationsFilter=NetworkMonitor4.exe
RestartApplications=no
AllowNoIcons=yes
ShowLanguageDialog=no
DisableReadyMemo=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce
Name: "autostart"; Description: "Start {#AppName} when I sign in"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
; The whole PyInstaller one-folder build (exe + _internal).
Source: "{#RepoRoot}\dist\NetworkMonitor4\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs; \
    Excludes: "netmon.log;netmon.log.*;netmon_history.db;automation_rules.json;custom_game_servers.json;netmon_settings.json;*.pyc;__pycache__"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Optional autostart, stored per user so no elevation is needed.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "NetworkMonitor4"; ValueData: """{app}\{#AppExe}"""; \
    Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Only build/cache leftovers — never %APPDATA%\NetworkMonitor4 (settings,
; PIN hash, channels) or netmon_history.db: those are the user's data.
Type: filesandordirs; Name: "{app}\_internal\PySide6\translations\.qm-tmp"
Type: files; Name: "{app}\netmon.log"
Type: files; Name: "{app}\netmon.log.1"
Type: files; Name: "{app}\netmon.log.2"
Type: files; Name: "{app}\netmon.log.3"
Type: files; Name: "{app}\netmon_history.db"
Type: files; Name: "{app}\automation_rules.json"
Type: files; Name: "{app}\custom_game_servers.json"
Type: files; Name: "{app}\netmon_settings.json"
Type: filesandordirs; Name: "{app}"
