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
AppPublisherURL=https://github.com/Tinylathe/jarvis
AppSupportURL=https://github.com/Tinylathe/jarvis/issues
DefaultDirName={code:DefaultFolder}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
SetupMutex=JarvisSetupIsRunning
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
ExtraDiskSpaceRequired=3200000000
OutputBaseFilename=IvarenSetup
SetupIconFile={#Files}\assets\jarvis.ico
UninstallDisplayIcon={app}\assets\jarvis.ico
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
FinishedLabelNoIcons=First, connect ChatGPT or Claude in Ivaren's window. Then say "Hey Jarvis" or type.
FinishedLabel=First, connect ChatGPT or Claude in Ivaren's window. Then say "Hey Jarvis" or type.

[Tasks]
Name: "desktopicon"; Description: "Put an Ivaren shortcut on my desktop"
Name: "autostart"; Description: "Start Ivaren when I sign in to Windows"

; Only folders that Ivaren made itself. PrepareToInstall has checked that {app} is Ivaren's.
[InstallDelete]
; Left over from when it was called Jarvis (until 0.3.1). The check comes first: it needs the old program files.
Type: files; Name: "{userprograms}\Jarvis.lnk"; Check: WasInstalled
Type: files; Name: "{app}\Install-Jarvis.bat"; Check: WasInstalled
Type: filesandordirs; Name: "{app}\src\jarvis"

[Files]
Source: "{#Files}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Ivaren"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m jarvis --show"; WorkingDir: "{app}"; IconFilename: "{app}\assets\jarvis.ico"

[Run]
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m jarvis --show"; WorkingDir: "{app}"; Description: "Open Ivaren now"; Flags: postinstall nowait skipifsilent; Check: SetupWorked

[UninstallDelete]
Type: filesandordirs; Name: "{app}\src\jarvis"
Type: filesandordirs; Name: "{app}\src\jarvis.egg-info"
Type: dirifempty; Name: "{app}\src"
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\models"
Type: dirifempty; Name: "{app}"

[Code]
var
  CityPage: TInputQueryWizardPage;
  NotesPage: TInputOptionWizardPage;
  Worked: Boolean;
  Skipped: String;

function SetupWorked: Boolean;
begin
  Result := Worked;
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
  Result := FileExists(Folder + '\src\jarvis\__init__.py') and FileExists(Folder + '\setup.ps1');
end;

function DefaultFolder(Param: String): String;
begin
  { Until 0.3.1 it was called Jarvis: a copy installed then is updated where it is. }
  Result := ExpandConstant('{localappdata}\Programs\Ivaren');
  if IsIvaren(ExpandConstant('{localappdata}\Programs\Jarvis')) and not DirExists(Result) then
    Result := ExpandConstant('{localappdata}\Programs\Jarvis');
end;

function WasInstalled: Boolean;
begin
  Result := IsIvaren(ExpandConstant('{app}'));
end;

function HasForeignFiles(const Folder: String): Boolean;
var
  Found: TFindRec;
begin
  Result := False;
  if FindFirst(Folder + '\*', Found) then
  try
    repeat
      if (Found.Name <> '.') and (Found.Name <> '..') then
        Result := True;
    until Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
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
  if FileExists(ExpandConstant('{app}\scripts\stop-jarvis.ps1')) then
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\scripts\stop-jarvis.ps1') + '"',
      '', SW_HIDE, ewWaitUntilTerminated, Code);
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
  else if (Trim(S) <> '') and (Pos('[OK]', S) = 0) and (Length(S) < 200) then
    WizardForm.FilenameLabel.Caption := Trim(S);
end;

procedure RunSetup;
var
  Options, City: String;
  Code: Integer;
  Again: Boolean;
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
    Again := False;
    if not ExecAndLogOutput('powershell.exe', Options, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code, @ShowProgress) then
      Code := -1;
    Worked := Code = 0;
    if not Worked then
      Again := SuppressibleMsgBox('Ivaren could not be set up completely. Most often the internet connection was interrupted.' + #13#10#13#10 +
        'Try again? It continues where it stopped.', mbError, MB_RETRYCANCEL, IDCANCEL) = IDRETRY;
  until not Again;
  WizardForm.ProgressGauge.Style := npbstNormal;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    RunSetup;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectTasks then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
  if CurPageID <> wpFinished then
    Exit;
  if not Worked then
  begin
    WizardForm.FinishedHeadingLabel.Caption := 'Ivaren is not ready yet';
    WizardForm.FinishedLabel.Caption := 'A part of the setup did not finish.' + #13#10#13#10 +
      'Check your internet connection and run IvarenSetup again. Details: ' + ExpandConstant('{log}');
  end
  else if Skipped <> '' then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 + 'Optional parts that were skipped:' + Skipped;
end;

function GetCustomSetupExitCode: Integer;
begin
  if Worked then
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
