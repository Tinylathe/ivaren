; Builds IvarenSetup.exe with Inno Setup 6 (free): installer\build.ps1
; The wizard copies Ivaren into your own user folder (no administrator), then runs setup.ps1 with your choices.
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Files
  #error Run installer\build.ps1
#endif

[Setup]
AppId={{6B0B6A34-52C5-4C5B-9C0F-6D4A2F1E7A11}
AppName=Ivaren
AppVersion={#Version}
AppVerName=Ivaren {#Version}
AppPublisherURL=https://github.com/Tinylathe/ivaren
AppSupportURL=https://github.com/Tinylathe/ivaren/issues
DefaultDirName={localappdata}\Programs\Ivaren
UsePreviousAppDir=no
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
SetupMutex=IvarenSetupIsRunning
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
ExtraDiskSpaceRequired=3200000000
OutputBaseFilename=IvarenSetup
SetupIconFile={#Files}\assets\ivaren.ico
UninstallDisplayIcon={app}\assets\ivaren.ico
WizardStyle=modern dynamic
WizardImageFile=wizard.png
WizardSmallImageFile=wizard-small.png
WizardImageFileDynamicDark=wizard.png
WizardSmallImageFileDynamicDark=wizard-small.png
Compression=lzma2
SolidCompression=yes
CloseApplications=no
SetupLogging=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel2=This installs Ivaren {#Version}, a voice assistant for your own PC.%n%nIt needs an internet connection and about 3 GB of space, and takes 5 to 15 minutes.
WelcomeLabel1=Welcome to Ivaren
WizardSelectTasks=Starting Ivaren
SelectTasksDesc=How would you like to open it?
SelectTasksLabel2=Choose what you want, then click Install.
FinishedHeadingLabel=Ivaren is ready
FinishedLabelNoIcons=First, connect ChatGPT or Claude in Ivaren's window. Then say "Hey Ivaren" or type.
FinishedLabel=First, connect ChatGPT or Claude in Ivaren's window. Then say "Hey Ivaren" or type.

[Tasks]
Name: "desktopicon"; Description: "Put an Ivaren shortcut on my desktop"
Name: "autostart"; Description: "Start Ivaren when I sign in to Windows"

; Only folders that Ivaren made itself. PrepareToInstall has checked that {app} is Ivaren's.
[InstallDelete]
Type: filesandordirs; Name: "{app}\src\ivaren"

[Files]
Source: "{#Files}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Ivaren"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m ivaren --show"; WorkingDir: "{app}"; IconFilename: "{app}\assets\ivaren.ico"

[Run]
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m ivaren --show"; WorkingDir: "{app}"; Description: "Open Ivaren now"; Flags: postinstall nowait skipifsilent; Check: SetupWorked

[UninstallDelete]
Type: filesandordirs; Name: "{app}\src\ivaren"
Type: filesandordirs; Name: "{app}\src\ivaren.egg-info"
Type: dirifempty; Name: "{app}\src"
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\models"
Type: dirifempty; Name: "{app}"

[Code]
var
  CityPage: TInputQueryWizardPage;
  NotesPage: TInputOptionWizardPage;
  SetupCode: Integer;
  Skipped, Notes, Setting: String;

function SetupWorked: Boolean;
begin
  Result := SetupCode = 0;
end;

function ObsidianFound: Boolean;
begin
  Result := FileExists(ExpandConstant('{localappdata}\Programs\Obsidian\Obsidian.exe')) or
    FileExists(ExpandConstant('{localappdata}\Obsidian\Obsidian.exe')) or
    FileExists(ExpandConstant('{commonpf64}\Obsidian\Obsidian.exe'));
end;

function ObsidianOpen: Boolean;
var
  Wmi: Variant;
begin
  try
    Wmi := CreateOleObject('WbemScripting.SWbemLocator');
    Wmi := Wmi.ConnectServer('.', 'root\cimv2');
    Result := Wmi.ExecQuery('SELECT ProcessId FROM Win32_Process WHERE Name = ''Obsidian.exe''').Count > 0;
  except
    Result := False;
  end;
end;

procedure InitializeWizard;
var
  Yes: String;
begin
  SetupCode := -1;
  CityPage := CreateInputQueryPage(wpWelcome, 'Your city', 'Ivaren can show the weather.',
    'Type your city, or leave this empty. The weather comes from open-meteo.com, which receives the city''s name.');
  CityPage.Add('City (optional):', False);

  NotesPage := CreateInputOptionPage(CityPage.ID, 'Your notes', 'Would you like to see Ivaren''s notes in Obsidian?',
    'Ivaren writes what it remembers as plain notes in a folder on this PC. Obsidian is a free app, made by ' +
    'another company, that shows them nicely and links them together. Ivaren also works without it.', True, False);
  if ObsidianFound then
    Yes := 'Yes, add Ivaren''s notes to my Obsidian (recommended)'
  else
    Yes := 'Yes, install Obsidian and set it up for me (recommended)';
  NotesPage.Add(Yes);
  NotesPage.Add('No, thanks');
  { A silent installation never adds Obsidian unless it is asked to: /OBSIDIAN=yes }
  if WizardSilent and (CompareText(ExpandConstant('{param:OBSIDIAN|no}'), 'yes') <> 0) then
    NotesPage.SelectedValueIndex := 1
  else
    NotesPage.SelectedValueIndex := 0;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = NotesPage.ID) and (NotesPage.SelectedValueIndex = 0) and not WizardSilent and ObsidianOpen then
  begin
    MsgBox('Obsidian is open. Please close it first, so that your notes can be added to it.', mbInformation, MB_OK);
    Result := False;
  end;
end;

function IsIvaren(const Folder: String): Boolean;
begin
  { The second one: what is left when an update was cut short. Then this one finishes it. }
  Result := FileExists(Folder + '\setup.ps1') and
    (FileExists(Folder + '\src\ivaren\__init__.py') or FileExists(Folder + '\.venv\Scripts\pythonw.exe'));
end;

function HasForeignFiles(const Folder: String): Boolean;
{ Without the chats and logs, which stay when Ivaren is uninstalled. }
var
  Found: TFindRec;
begin
  Result := False;
  if FindFirst(Folder + '\*', Found) then
  try
    repeat
      if (Found.Name <> '.') and (Found.Name <> '..') and (CompareText(Found.Name, 'data') <> 0) and (CompareText(Found.Name, 'logs') <> 0) then
        Result := True;
    until Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

procedure StopIvaren(const Script: String);
var
  Code: Integer;
begin
  if FileExists(Script) then
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + Script + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function RenameOldCopy(const App: String): Boolean;
{ Until 0.3.1 it was called Jarvis: that copy gets the new folder name, with its downloads, chats and logs. }
var
  Old: String;
begin
  Result := True;
  Old := ExpandConstant('{localappdata}\Programs\Jarvis');
  if not DirExists(App) and not DirExists(Old + '\.git') and FileExists(Old + '\src\jarvis\__init__.py') and FileExists(Old + '\setup.ps1') then
  begin
    StopIvaren(Old + '\scripts\stop-jarvis.ps1');
    Result := RenameFile(Old, App);
  end;
  { This part also finishes an update that was cut short. }
  if not Result or not DirExists(App + '\src\jarvis') then
    Exit;
  { Its program files go, so that the uninstaller knows every file and folder that replaces them. }
  DelTree(App + '\scripts', True, True, True);
  DelTree(App + '\assets', True, True, True);
  DelTree(App + '\docs', True, True, True);
  DelTree(App + '\installer', True, True, True);
  DelTree(App + '\tests', True, True, True);
  DelTree(App + '\.github', True, True, True);
  DelTree(App + '\unins000.*', False, True, False);
  DeleteFile(App + '\Install-Jarvis.bat');
  DeleteFile(ExpandConstant('{userprograms}\Jarvis.lnk'));
  DelTree(App + '\src', True, True, True);   { the last one: it is the sign that this has to be done }
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  App: String;
begin
  Result := '';
  App := ExpandConstant('{app}');
  if DirExists(App + '\.git') or (not IsIvaren(App) and HasForeignFiles(App)) then
  begin
    Result := 'The folder ' + App + ' contains something that isn''t Ivaren, so nothing was changed.' + #13#10#13#10 +
      'Move or rename that folder, then run IvarenSetup again.';
    Exit;
  end;
  StopIvaren(App + '\scripts\stop-ivaren.ps1');
  if not RenameOldCopy(App) then
    Result := 'The folder ' + ExpandConstant('{localappdata}\Programs\Jarvis') + ' is in use, so nothing was changed.' + #13#10#13#10 +
      'Close the windows that show it and the programs you opened by voice or chat, or restart the PC. Then run IvarenSetup again.';
end;

procedure ShowProgress(const S: String; const Error, FirstLine: Boolean);
begin
  Log(S);
  if Copy(S, 1, 3) = '-> ' then
  begin
    WizardForm.StatusLabel.Caption := Copy(S, 4, Length(S)) + '...';
    WizardForm.FilenameLabel.Caption := '';
  end
  else if Pos('Skipped (optional). ', S) = 1 then
    Skipped := Skipped + #13#10#13#10 + Copy(S, 21, Length(S))
  else if Pos('Note. ', S) = 1 then
  begin
    if Pos(Copy(S, 7, Length(S)), Notes) = 0 then
      Notes := Notes + #13#10#13#10 + Copy(S, 7, Length(S));
  end
  else if Pos('Your settings file', Trim(S)) = 1 then
    Setting := Trim(S)
  else if (Trim(S) <> '') and (Pos('[OK]', S) = 0) and (Length(S) < 200) then
    WizardForm.FilenameLabel.Caption := Trim(S);
end;

function Problem(const ThenDo: String): String;
{ setup.ps1 ends with 2 or 3 when the settings and notes of an older version could not be moved. }
begin
  case SetupCode of
    2: Result := Setting + #13#10#13#10 + 'Nothing was moved or lost. Open that file with Notepad and correct the line, then ' + ThenDo;
    3: Result := 'Some of your older settings or notes are in use, so they could not be moved. Nothing was lost.' + #13#10#13#10 +
      'Close Obsidian and the windows that show your notes or files, then ' + ThenDo;
  else
    Result := 'A part of the setup did not finish. Most often the internet connection was interrupted.' + #13#10#13#10 +
      'Check it, then ' + ThenDo + ' It continues where it stopped.';
  end;
end;

procedure RunSetup;
var
  Options, City: String;
begin
  Options := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\setup.ps1') + '" -NoQuestions';
  City := Trim(CityPage.Values[0]);
  StringChangeEx(City, '"', '', True);
  StringChangeEx(City, '\', '', True);
  if (City <> '') and (City[1] <> '-') then
    Options := Options + ' -City "' + City + '"';
  if NotesPage.SelectedValueIndex = 0 then
    Options := Options + ' -WithObsidian';
  if not WizardIsTaskSelected('desktopicon') then
    Options := Options + ' -NoShortcut';
  if WizardIsTaskSelected('autostart') then
    Options := Options + ' -Autostart'
  else
    Options := Options + ' -NoAutostart';

  WizardForm.ProgressGauge.Style := npbstMarquee;
  repeat
    Skipped := '';
    if not ExecAndLogOutput('powershell.exe', Options, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, SetupCode, @ShowProgress) then
      SetupCode := -1;
  until (SetupCode = 0) or (SuppressibleMsgBox(Problem('try again.'), mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY);
  if Notes <> '' then
    SuppressibleMsgBox(Trim(Notes), mbInformation, MB_OK, IDOK);
  WizardForm.ProgressGauge.Style := npbstNormal;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    RunSetup;
end;

procedure ShowFinishedText(const S: String);
{ The label doesn't grow by itself, and the box "Open Ivaren now" is right below it. }
var
  More: Integer;
begin
  WizardForm.FinishedLabel.Caption := S;
  More := WizardForm.FinishedLabel.AdjustHeight;
  WizardForm.RunList.Top := WizardForm.RunList.Top + More;
  WizardForm.RunList.Height := WizardForm.RunList.Height - More;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectTasks then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
  if CurPageID <> wpFinished then
    Exit;
  if SetupCode <> 0 then
  begin
    WizardForm.FinishedHeadingLabel.Caption := 'Ivaren is not ready yet';
    ShowFinishedText(Problem('run IvarenSetup again.') + #13#10#13#10 + 'Details: ' + ExpandConstant('{log}'));
  end
  else if Skipped <> '' then
    ShowFinishedText(WizardForm.FinishedLabel.Caption + #13#10#13#10 + 'Optional parts that were skipped:' + Skipped);
end;

function GetCustomSetupExitCode: Integer;
begin
  if SetupCode = 0 then
    Result := 0
  else
    Result := 1;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Options: String;
  Code: Integer;
begin
  if CurUninstallStep <> usUninstall then
    Exit;
  Options := '';
  if SuppressibleMsgBox('Also delete Ivaren''s settings, its ChatGPT sign-in and its chat index?' + #13#10#13#10 +
    'Your notes and Obsidian stay in any case.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    Options := ' -AlsoData';
  Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\scripts\uninstall.ps1') + '" -KeepFolder' + Options,
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;
