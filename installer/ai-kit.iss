; The Windows installer (Inno Setup 6). tools/make_windows_installer.py fills a folder with the kit's code, its window's own
; Python and "AI Kit.exe", then runs this. For one user, without administrator rights: nothing in Windows itself is changed.
; Models and program parts are not in it: the kit gets them after the first start, into the data folder chosen here.

#ifndef Version
  #error Run tools/make_windows_installer.py
#endif

[Setup]
AppId={{6B0C6E0E-4C5B-4F0E-9B57-7F1D3C8A21A5}
AppName=AI Kit
AppVersion={#Version}
AppVerName=AI Kit {#Version}
AppPublisher=jinst255
AppPublisherURL=https://github.com/jinst255/AI-toolkit
LicenseFile={#Stage}\LICENSE
DefaultDirName={autopf}\AI Kit
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex=Local\jinst255.AIKit.open
OutputDir={#Out}
OutputBaseFilename=AI-Kit-Setup-{#Version}
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\AI Kit.exe
UninstallDisplayName=AI Kit
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Put an icon on the desktop"

[InstallDelete]
; a new version over an old one: nothing of the old code stays behind
Type: filesandordirs; Name: "{app}\launcher"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\sandbox"
Type: filesandordirs; Name: "{app}\skills"
Type: filesandordirs; Name: "{app}\docs"
Type: filesandordirs; Name: "{app}\catalog"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\installer"
Type: filesandordirs; Name: "{app}\parts"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\runtime.new"
Type: filesandordirs; Name: "{app}\runtime.old"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\AI Kit"; Filename: "{app}\AI Kit.exe"; WorkingDir: "{app}"; AppUserModelID: "jinst255.AIKit"
Name: "{autodesktop}\AI Kit"; Filename: "{app}\AI Kit.exe"; WorkingDir: "{app}"; AppUserModelID: "jinst255.AIKit"; Tasks: desktopicon

[Run]
Filename: "{app}\AI Kit.exe"; Description: "Open the AI Kit"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; the sandboxes' own entries in Windows (AppContainer profiles)
Filename: "{app}\runtime\python.exe"; Parameters: "-X utf8 ""{app}\tools\uninstall_windows.py"""; Flags: runhidden waituntilterminated; RunOnceId: "boxes"

[UninstallDelete]
; what updates and Python added to the program's own folders. The data folder is never touched.
Type: filesandordirs; Name: "{app}\launcher"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\sandbox"
Type: filesandordirs; Name: "{app}\skills"
Type: filesandordirs; Name: "{app}\docs"
Type: filesandordirs; Name: "{app}\catalog"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\installer"
Type: filesandordirs; Name: "{app}\parts"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\runtime.new"
Type: filesandordirs; Name: "{app}\runtime.old"
Type: files; Name: "{app}\.version.json"
Type: files; Name: "{app}\data-folder.txt"

[Code]
var
  DataPage: TInputDirWizardPage;
  KeptData: String;

function Before(Folder: String): String;
var
  Lines: TArrayOfString;
begin
  Result := '';
  if LoadStringsFromFile(AddBackslash(Folder) + 'data-folder.txt', Lines) and (GetArrayLength(Lines) > 0) then
    Result := Trim(Lines[0]);
end;

procedure InitializeWizard;
begin
  DataPage := CreateInputDirPage(wpSelectDir, 'Where should models and your files go?',
    'This folder gets big: 25 GB is comfortable to start with, more for more models.',
    'Models, program parts, chats and everything you make go here. It is separate from the program, so updating or removing ' +
    'the AI Kit never touches it. A fast drive (SSD) with a lot of space is best.', False, 'AI-Kit');
  DataPage.Add('');
  DataPage.Values[0] := ExpandConstant('{param:DATA|{%USERPROFILE}\AI-Kit}');
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Old: String;
begin
  if (CurPageID = DataPage.ID) and (ExpandConstant('{param:DATA|}') = '') then
  begin
    Old := Before(WizardDirValue);
    if (Old <> '') and (Old <> KeptData) then
    begin
      DataPage.Values[0] := Old;
      KeptData := Old;
    end;
  end;
end;

function DataProblem(Folder: String): String;
var
  App: String;
begin
  Result := '';
  App := AddBackslash(Lowercase(WizardDirValue));
  if (Length(Folder) < 4) or (Folder[2] <> ':') then
    Result := 'Choose a folder on a drive of this computer (like D:\AI-Kit), not a whole drive or a network folder.'
  else if (Pos(App, AddBackslash(Lowercase(Folder))) = 1) or (Pos(AddBackslash(Lowercase(Folder)), App) = 1) then
    Result := 'The data folder and the program''s folder must be apart, so that removing the program never touches your files.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Why: String;
begin
  Result := True;
  if CurPageID = DataPage.ID then
  begin
    Why := DataProblem(DataPage.Values[0]);
    if Why <> '' then
    begin
      SuppressibleMsgBox(Why, mbError, MB_OK, IDOK);
      Result := False;
    end;
  end;
end;

function DataFolder: String;
var
  Old: String;
begin
  Result := RemoveBackslashUnlessRoot(DataPage.Values[0]);
  if WizardSilent and (ExpandConstant('{param:DATA|}') = '') then
  begin
    Old := Before(WizardDirValue);
    if Old <> '' then
      Result := Old;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := DataProblem(DataFolder);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    SetArrayLength(Lines, 1);
    Lines[0] := DataFolder;
    ForceDirectories(Lines[0]);
    if not SaveStringsToUTF8FileWithoutBOM(ExpandConstant('{app}\data-folder.txt'), Lines, False) then
      SuppressibleMsgBox('The choice of the data folder could not be saved. The AI Kit will use the folder AI-Kit in your user folder.', mbError, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    KeptData := Before(ExpandConstant('{app}'));
  if (CurUninstallStep = usPostUninstall) and (KeptData <> '') and not UninstallSilent then
    MsgBox('The AI Kit is removed. Your models, chats and files are still in' + #13#10 + KeptData + #13#10 +
           'Delete that folder yourself if you do not need them any more.', mbInformation, MB_OK);
end;
