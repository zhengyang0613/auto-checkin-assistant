; 自动签到助手 V1.2 复刻版 — Inno Setup 安装脚本
; 用法：用 Inno Setup 7 的 ISCC.exe 编译本文件（见 build_installer.bat）
; 产物：release\自动签到助手V1.2-Windows-x64-安装包.exe

#define MyAppName "自动签到助手"
#define MyAppVersion "1.4.1"
#define MyAppPublisher "zhengyang0613"
#define MyAppURL "https://github.com/zhengyang0613/auto-checkin-assistant"
#define MyAppExeName "CheckinAssistant.exe"

[Setup]
AppId={{8C6A2F63-4E1B-4F2E-9B6C-1A7D5E9B2C41}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} V{#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={code:GetDefaultDir}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=release
OutputBaseFilename=CheckinAssistant-V1.4.1-Windows-x64-Setup
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"; Flags: checkedonce

[Files]
Source: "dist\CheckinAssistant\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
function GetDefaultDir(Param: string): string;
begin
  { 有 D 盘就默认装到 D:\CheckinAssistant（避免占用 C 盘），否则用系统标准目录 }
  if DirExists('D:\') then
    Result := 'D:\CheckinAssistant'
  else
    Result := ExpandConstant('{autopf}\CheckinAssistant');
end;
