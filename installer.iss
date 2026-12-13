; IN-code 工程版 安装包脚本（Inno Setup 6）
; 先运行 PyInstaller 生成 dist\IN-code，再执行本脚本

#define APP_NAME "IN-code 工程版"
#define APP_VERSION "3.1.10"
#define SRC_DIR "dist\IN-code"
#define OUT_DIR "installer"

[Setup]
AppName={#APP_NAME}
AppVersion={#APP_VERSION}
AppPublisher=ITNeurn
DefaultDirName={autopf}\IN-code-Pro
DefaultGroupName={#APP_NAME}
OutputDir={#OUT_DIR}
OutputBaseFilename=IN-code-Pro-Setup-{#APP_VERSION}
Compression=lzma2/normal
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："
Name: "fileassoc"; Description: "把 .py/.c/.cpp/.java/.exe 注册为「用 IN-code 打开」"; GroupDescription: "附加任务："

[Files]
Source: "{#SRC_DIR}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#APP_NAME}"; Filename: "{app}\IN-code.exe"
Name: "{group}\卸载 {#APP_NAME}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#APP_NAME}"; Filename: "{app}\IN-code.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\IN-code.exe"; Description: "立即运行 {#APP_NAME}"; Flags: nowait postinstall skipifsilent

; ============ 文件关联 ============
; 每个扩展名：注册 ProgID + 打开命令 + 「打开方式」菜单
[Registry]
; --- .py ---
Root: HKA; Subkey: "Software\Classes\.py"; ValueType: string; ValueName: ""; ValueData: "IN-code.Source"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\IN-code.Source"; ValueType: string; ValueName: ""; ValueData: "Python 源代码 (IN-code)"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\IN-code.Source\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\IN-code.exe,0"
Root: HKA; Subkey: "Software\Classes\IN-code.Source\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\IN-code.exe"" ""%1"""

; --- .c ---
Root: HKA; Subkey: "Software\Classes\.c"; ValueType: string; ValueName: ""; ValueData: "IN-code.Source"; Flags: uninsdeletekeyifempty

; --- .cpp ---
Root: HKA; Subkey: "Software\Classes\.cpp"; ValueType: string; ValueName: ""; ValueData: "IN-code.Source"; Flags: uninsdeletekeyifempty

; --- .java ---
Root: HKA; Subkey: "Software\Classes\.java"; ValueType: string; ValueName: ""; ValueData: "IN-code.Source"; Flags: uninsdeletekeyifempty

; --- .exe（解包） ---
Root: HKA; Subkey: "Software\Classes\.exe\OpenWithProgIds"; ValueType: string; ValueName: "IN-code.Exe"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\IN-code.Exe"; ValueType: string; ValueName: ""; ValueData: "PyInstaller exe（用 IN-code 解包）"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\IN-code.Exe\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\IN-code.exe,0"
Root: HKA; Subkey: "Software\Classes\IN-code.Exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\IN-code.exe"" ""%1"""

; 通知资源管理器刷新关联（可选，不刷新也能用）
Root: HKCR; Subkey: "Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.py"; ValueType: string; ValueName: ""; ValueData: ""; Flags: dontcreatekey uninsdeletekeyifempty
