; SkonPDF 설치 프로그램 (Inno Setup 6)
; GitHub Actions가 PyInstaller 결과물(dist\SkonPDF)을 묶어 설치 파일을 만든다.
; 예전 이름은 "PDF 도구"(PDFTool.exe). AppId는 그대로 두어 이미 설치된 PC에서는 같은 자리에 덮어써 업데이트된다.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
; 연결 프로그램 등록이 바로 보이게 탐색기에 알린다
ChangesAssociations=yes
AppId={{7B6C2E1A-4F3D-4C8E-9A51-2D7E3B9C6F10}
AppName=SkonPDF
AppVersion={#AppVersion}
AppPublisher=선학중학교
AppCopyright=© 2026 SkonPDF · 학교 선생님들을 위해 만들었으며, 누구나 자유롭게 사용할 수 있습니다.
; 설치 첫 화면에 저작권·자유 이용 안내를 보여 준다(동의 버튼 없이 "다음"만)
InfoBeforeFile=installer_info.txt
DefaultDirName={autopf}\SkonPDF
DefaultGroupName=SkonPDF
; 예전 시작 메뉴 폴더("PDF 도구")를 다시 쓰지 않고 새 이름 폴더를 만든다(예전 것은 아래 InstallDelete가 지움)
UsePreviousGroup=no
DisableProgramGroupPage=yes
; 관리자 권한 없이도 설치되게(설치할 때 '현재 사용자만/모든 사용자' 선택)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=SkonPDF_Setup_{#AppVersion}
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\SkonPDF.exe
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
Source: "dist\SkonPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; "PDF 도구"(PDFTool) 시절에 설치된 실행 파일과 바로가기를 지운다 — 옛 바로가기로 옛 버전이 켜지지 않게
Type: files; Name: "{app}\PDFTool.exe"
Type: files; Name: "{autodesktop}\PDF 도구.lnk"
Type: files; Name: "{autoprograms}\PDF 도구\PDF 도구.lnk"
Type: files; Name: "{autoprograms}\PDF 도구\PDF 도구 제거.lnk"
Type: dirifempty; Name: "{autoprograms}\PDF 도구"

[Icons]
Name: "{group}\SkonPDF"; Filename: "{app}\SkonPDF.exe"
Name: "{group}\SkonPDF 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SkonPDF"; Filename: "{app}\SkonPDF.exe"; Tasks: desktopicon

[Registry]
; 한글 자동화 보안모듈 등록 — 변환할 때 '파일 접근 허용' 창이 뜨지 않게 한다
Root: HKCU; Subkey: "Software\HNC\HwpAutomation\Modules"; ValueType: string; \
  ValueName: "FilePathCheckerModule"; ValueData: "{app}\_internal\hwp_security\FilePathCheckerModuleExample.dll"; \
  Flags: uninsdeletevalue
; PDF 파일의 '연결 프로그램' 목록에 SkonPDF를 넣는다(기본 프로그램은 바꾸지 않음 — 쓰는 분이 고를 때만)
Root: HKA; Subkey: "Software\Classes\SkonPDF.pdf"; ValueType: string; ValueName: ""; ValueData: "PDF 문서 (SkonPDF)"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SkonPDF.pdf\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\SkonPDF.exe,0"
Root: HKA; Subkey: "Software\Classes\SkonPDF.pdf\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\SkonPDF.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "SkonPDF.pdf"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\SkonPDF.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "SkonPDF"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\SkonPDF.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\Applications\SkonPDF.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\SkonPDF.exe"" ""%1"""

[Run]
Filename: "{app}\SkonPDF.exe"; Description: "SkonPDF 실행"; Flags: nowait postinstall skipifsilent
; 자동 업데이트(조용한 설치) 후에는 프로그램을 다시 띄운다
Filename: "{app}\SkonPDF.exe"; Flags: nowait; Check: WizardSilent
