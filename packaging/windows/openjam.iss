; Instalador do OpenJam para Windows (Inno Setup 6).
; Uso (depois do PyInstaller):  iscc /DAppVersion=0.3.0 packaging\windows\openjam.iss
; Gera dist\OpenJam-<versão>-windows-setup.exe

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0D6E51-3C2F-4C1E-9E2A-0A5C0F7D4A11}
AppName=OpenJam
AppVersion={#AppVersion}
AppVerName=OpenJam {#AppVersion}
AppPublisher=OpenJam
AppPublisherURL=https://github.com/alissonSCA/OpenJam
AppSupportURL=https://github.com/alissonSCA/OpenJam/issues
AppUpdatesURL=https://github.com/alissonSCA/OpenJam/releases
DefaultDirName={autopf}\OpenJam
DefaultGroupName=OpenJam
DisableProgramGroupPage=yes
; Instala só para o usuário (sem pedir administrador); dá para escolher "todos os usuários".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=OpenJam-{#AppVersion}-windows-setup
SetupIconFile=..\..\build\openjam.ico
UninstallDisplayIcon={app}\OpenJam.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\OpenJam\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\OpenJam"; Filename: "{app}\OpenJam.exe"
Name: "{group}\OpenJam Professor"; Filename: "{app}\OpenJam.exe"; Parameters: "--professor"
Name: "{group}\Desinstalar o OpenJam"; Filename: "{uninstallexe}"
Name: "{autodesktop}\OpenJam"; Filename: "{app}\OpenJam.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\OpenJam.exe"; Description: "{cm:LaunchProgram,OpenJam}"; Flags: nowait postinstall skipifsilent
