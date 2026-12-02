#ifndef AppVersion
  #error "AppVersion must be supplied by the build script"
#endif
#define AppMutexName "Vocab1337.InstalledApp"

[Setup]
AppId=Vocab1337
AppName=Vocab1337
AppVersion={#AppVersion}
AppPublisher=Vocab1337
AppPublisherURL=https://github.com/LeLeAAu/vocab1337
DefaultDirName={localappdata}\Programs\Vocab1337
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex={#AppMutexName}
CloseApplications=no
RestartApplications=no
OutputDir=..\dist
OutputBaseFilename=Vocab1337-Setup
UninstallDisplayIcon={app}\Vocab1337.exe
WizardStyle=modern

[Files]
Source: "..\dist\Vocab1337\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[INI]
Filename: "{app}\vocab1337-install.ini"; Section: "Install"; Key: "Managed"; String: "1"; Flags: uninsdeletesection

[Icons]
Name: "{autoprograms}\Vocab1337"; Filename: "{app}\Vocab1337.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Vocab1337.exe"; WorkingDir: "{app}"; Description: "Open Vocab1337"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Vocab1337.exe"; WorkingDir: "{app}"; Flags: nowait; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
var
  Index: Integer;
begin
  Result := False;
  for Index := 1 to ParamCount do
    if CompareText(ParamStr(Index), '/VOCAB1337UPDATE') = 0 then
    begin
      Result := True;
      Exit;
    end;
end;

function InitializeSetup: Boolean;
var
  Attempt: Integer;
begin
  Result := True;
  if not IsUpdate then
    Exit;

  for Attempt := 1 to 60 do
  begin
    if not CheckForMutexes('{#AppMutexName}') then
      Exit;
    Sleep(500);
  end;

  MsgBox('Close all Vocab1337 windows and try the update again.', mbError, MB_OK);
  Result := False;
end;
