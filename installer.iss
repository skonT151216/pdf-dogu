; PDF 도구 설치 프로그램 (Inno Setup 6)
; GitHub Actions가 PyInstaller 결과물(dist\PDF도구)을 묶어 설치 파일을 만든다.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{7B6C2E1A-4F3D-4C8E-9A51-2D7E3B9C6F10}
AppName=PDF 도구
AppVersion={#AppVersion}
AppPublisher=선학중학교
DefaultDirName={autopf}\PDFTool
DefaultGroupName=PDF 도구
DisableProgramGroupPage=yes
; 관리자 권한 없이도 설치되게(설치할 때 '현재 사용자만/모든 사용자' 선택)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=PDFTool_Setup_{#AppVersion}
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\PDFTool.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕 화면에 바로가기 만들기"; GroupDescription: "추가 작업:"

[Files]
Source: "dist\PDFTool\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PDF 도구"; Filename: "{app}\PDFTool.exe"
Name: "{group}\PDF 도구 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\PDF 도구"; Filename: "{app}\PDFTool.exe"; Tasks: desktopicon

[Registry]
; 한글 자동화 보안모듈 등록 — 변환할 때 '파일 접근 허용' 창이 뜨지 않게 한다
Root: HKCU; Subkey: "Software\HNC\HwpAutomation\Modules"; ValueType: string; \
  ValueName: "FilePathCheckerModule"; ValueData: "{app}\_internal\hwp_security\FilePathCheckerModuleExample.dll"; \
  Flags: uninsdeletevalue

[Run]
Filename: "{app}\PDFTool.exe"; Description: "PDF 도구 실행"; Flags: nowait postinstall skipifsilent
; 자동 업데이트(조용한 설치) 후에는 프로그램을 다시 띄운다
Filename: "{app}\PDFTool.exe"; Flags: nowait; Check: WizardSilent
