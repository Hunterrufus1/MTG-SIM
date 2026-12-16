; Windows installer for mtg-sim (Inno Setup 6). Built by the "App downloads" workflow:
;   iscc /DAppVersion=0.1.0 /DSourceDir=dist\mtg-sim /DOutputDir=dist packaging\windows\mtg-sim.iss
; Installs for the current user only (no administrator prompt) into %LOCALAPPDATA%\Programs\MTG Sim,
; with Start menu and optional desktop shortcuts and an uninstaller. Decks and runs live in
; %LOCALAPPDATA%\mtg-sim and are kept on uninstall and upgrade.
; The app updates itself by running a newer installer over itself (backend/app/updates.py):
;   MTG-Sim-Setup-<new>.exe /SILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /CLOSEAPPLICATIONS [/relaunch=1]
; /relaunch=1 starts the app again when the install is done ("Restart now" in the app).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\mtg-sim"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{6B2E5A8C-3F4D-4E7A-9C1B-7D2F0A5E8B31}
AppName=MTG Sim
AppVersion={#AppVersion}
AppPublisher=mtg-sim
AppPublisherURL=https://github.com/hunterrufus1/mtg-sim
AppSupportURL=https://github.com/hunterrufus1/mtg-sim/issues
DefaultDirName={localappdata}\Programs\MTG Sim
DefaultGroupName=MTG Sim
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=MTG-Sim-Setup-{#AppVersion}
SetupIconFile={#SourceDir}\mtg-sim.ico
UninstallDisplayIcon={app}\mtg-sim.ico
UninstallDisplayName=MTG Sim
LicenseFile={#SourceDir}\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Add a shortcut on the desktop"; GroupDescription: "Shortcuts:"

[InstallDelete]
; an upgrade replaces the app's own files, so packages left from an older version can't linger
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\java"
Type: filesandordirs; Name: "{app}\forge"
Type: filesandordirs; Name: "{app}\web"
Type: filesandordirs; Name: "{app}\engine"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MTG Sim"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.bundle"; WorkingDir: "{app}"; IconFilename: "{app}\mtg-sim.ico"; Comment: "Simulate Commander pods with the Forge engine"
Name: "{group}\MTG Sim (with log window)"; Filename: "{app}\MTG Sim (with log window).cmd"; WorkingDir: "{app}"; IconFilename: "{app}\mtg-sim.ico"
Name: "{group}\Uninstall MTG Sim"; Filename: "{uninstallexe}"
Name: "{userdesktop}\MTG Sim"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.bundle"; WorkingDir: "{app}"; IconFilename: "{app}\mtg-sim.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.bundle"; WorkingDir: "{app}"; Description: "Start MTG Sim now"; Flags: nowait postinstall skipifsilent
; after an update from inside the app, start the new version
Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.bundle"; WorkingDir: "{app}"; Flags: nowait; Check: Relaunch

[Code]
function Relaunch: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
