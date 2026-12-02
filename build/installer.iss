; Instalator Inno Setup 6 - budować DOPIERO po przejściu testów wersji BIN.
; Kompilacja: build\build_installer.bat  (albo otwórz ten plik w Inno Setup i Compile)

#define AppName "Niezbędnik wdrożeniowca"
#define AppVersion "1.0.0"
#define AppExe "NiezbednikWdrozeniowca.exe"

[Setup]
AppId={{6C1F2B9E-7A55-4E8B-9D1F-2B6E5C0D9A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Piotr Zyliński
DefaultDirName={autopf}\Niezbednik wdrozeniowca
DefaultGroupName={#AppName}
OutputDir=..\instalator
OutputBaseFilename=Niezbednik_wdrozeniowca_setup_{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\bin\NiezbednikWdrozeniowca\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Odinstaluj {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
