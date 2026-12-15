; Inno Setup Script for Course Paper Writer (Windows x64)
; Installs cleanly into per-user AppData (no administrator UAC required).

#ifndef AppVersion
  #define AppVersion "0.4.10"
#endif

[Setup]
AppId={{7A4E6E61-4F0D-4B5A-98D7-66C106884F2C}
AppName=Course Paper Writer
AppVersion={#AppVersion}
AppPublisher=Course Paper Writer Open Source
DefaultDirName={localappdata}\Programs\CoursePaperWriter
DefaultGroupName=Course Paper Writer
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=CoursePaperWriter-Setup-Windows-x64-v{#AppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\CoursePaperWriter.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: checkedonce

[Files]
Source: "..\dist\CoursePaperWriter\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Course Paper Writer"; Filename: "{app}\CoursePaperWriter.exe"
Name: "{autodesktop}\Course Paper Writer"; Filename: "{app}\CoursePaperWriter.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CoursePaperWriter.exe"; Description: "Launch Course Paper Writer"; Flags: nowait postinstall skipifsilent
