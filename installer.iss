; IN-code 工程版 安装包脚本（Inno Setup 6）
; 先运行 PyInstaller 生成 dist\IN-code，再执行本脚本

#define APP_NAME "IN-code 工程版"
#define APP_VERSION "3.1.0"
#define SRC_DIR "dist\IN-code"
#define OUT_DIR "installer"

[Setup]
AppName={#APP_NAME}
AppVersion={#APP_VERSION}
AppPublisher=ITNeurn
AppURL=https://github.com/ITNeurn/IN-code-Pro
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

[Files]
Source: "{#SRC_DIR}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#APP_NAME}"; Filename: "{app}\IN-code.exe"
Name: "{group}\卸载 {#APP_NAME}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#APP_NAME}"; Filename: "{app}\IN-code.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\IN-code.exe"; Description: "立即运行 {#APP_NAME}"; Flags: nowait postinstall skipifsilent
