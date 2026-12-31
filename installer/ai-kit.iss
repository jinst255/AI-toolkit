; The Windows installer (Inno Setup 6). tools/make_windows_installer.py fills a folder with the kit's code, its window's own
; Python and "AI Kit.exe", then runs this. For one user, without administrator rights: nothing in Windows itself is changed.
; Everything is in one folder, as on Linux: the program, and beside it models, home and outputs, which the kit fills later. Installing a
; new version, repairing and removing touch only the program's own files there.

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
DefaultDirName={%USERPROFILE}\AI-Kit
DirExistsWarning=no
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

[Messages]
SelectDirDesc=Where should the AI Kit go?
SelectDirLabel3=Everything is in this one folder: the program, the models, and in "outputs" all that you and the Agent make. A fast drive (SSD) with a lot of space is best: 25 GB is comfortable to start with, more for more models.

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
; (parts also holds the notes about which program parts are here: they stay)
Type: filesandordirs; Name: "{app}\parts\acestep.cpp"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\runtime.new"
Type: filesandordirs; Name: "{app}\runtime.old"

[Dirs]
Name: "{app}\outputs"; Flags: uninsneveruninstall

[Files]
Source: "{#Stage}\*"; Excludes: "\data-folder.txt"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; "." = everything is here. (An earlier test version has the path of a data folder of its own in it: that stays.)
Source: "{#Stage}\data-folder.txt"; DestDir: "{app}"; Flags: onlyifdoesntexist

[Icons]
Name: "{autoprograms}\AI Kit"; Filename: "{app}\AI Kit.exe"; WorkingDir: "{app}"; AppUserModelID: "jinst255.AIKit"
Name: "{autodesktop}\AI Kit"; Filename: "{app}\AI Kit.exe"; WorkingDir: "{app}"; AppUserModelID: "jinst255.AIKit"; Tasks: desktopicon
Name: "{autoprograms}\AI Kit - My files"; Filename: "{app}\outputs"; Comment: "Everything you and the Agent made"

[Run]
Filename: "{app}\AI Kit.exe"; Description: "Open the AI Kit"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; the sandboxes' own entries in Windows (AppContainer profiles)
Filename: "{app}\runtime\python.exe"; Parameters: "-X utf8 ""{app}\tools\uninstall_windows.py"""; Flags: runhidden waituntilterminated; RunOnceId: "boxes"

[UninstallDelete]
; what updates and Python added to the program's own folders. models, home, outputs and the rest of the folder are never touched.
Type: filesandordirs; Name: "{app}\launcher"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\sandbox"
Type: filesandordirs; Name: "{app}\skills"
Type: filesandordirs; Name: "{app}\docs"
Type: filesandordirs; Name: "{app}\catalog"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\installer"
Type: filesandordirs; Name: "{app}\parts\acestep.cpp"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\runtime.new"
Type: filesandordirs; Name: "{app}\runtime.old"
Type: files; Name: "{app}\.version.json"
Type: files; Name: "{app}\data-folder.txt"

[Code]
// The program's folders (docs, tests, tools...) are made anew by every installation: never in a folder with somebody's other things in it.
function FolderProblem(Folder: String): String;
var
  F: TFindRec;
  Mine, Other: Boolean;
begin
  Result := '';
  if (Length(Folder) < 4) or (Folder[2] <> ':') then
  begin
    Result := 'Choose a folder on a drive of this computer (like D:\AI-Kit), not a whole drive or a network folder.';
    exit;
  end;
  Folder := AddBackslash(Folder);
  if DirExists(Folder + '.git') then
  begin
    Result := 'This folder is a copy of the AI Kit''s code (git). Choose another one, like AI-Kit in your user folder.';
    exit;
  end;
  Mine := FileExists(Folder + 'AI Kit.exe') or (DirExists(Folder + 'home') and (DirExists(Folder + 'models') or DirExists(Folder + 'outputs')));
  Other := False;
  if FindFirst(Folder + '*', F) then
  try
    repeat
      if (F.Name <> '.') and (F.Name <> '..') then
        Other := True;
    until Other or not FindNext(F);
  finally
    FindClose(F);
  end;
  if Other and not Mine then
    Result := 'There are other things in this folder. Choose an empty or a new one, like ' + Folder + 'AI-Kit.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Why: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    Why := FolderProblem(WizardDirValue);
    if Why <> '' then
    begin
      SuppressibleMsgBox(Why, mbError, MB_OK, IDOK);
      Result := False;
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := FolderProblem(WizardDirValue);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DirExists(ExpandConstant('{app}')) and not UninstallSilent then
    MsgBox('The AI Kit is removed. Your models, chats and files are still in' + #13#10 + ExpandConstant('{app}') + #13#10 +
           'Delete that folder yourself if you do not need them any more.', mbInformation, MB_OK);
end;
