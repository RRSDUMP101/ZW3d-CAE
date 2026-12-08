; ตัวติดตั้ง RRS CAE สำหรับ Windows (Inno Setup 6)
; สร้างหลัง build_exe.bat:  iscc rrs_cae\installer\RRS_CAE.iss  ได้ rrs_cae\dist\RRS_CAE_Setup.exe
;
; ติดตั้งให้ผู้ใช้คนเดียวที่ %LOCALAPPDATA%\Programs\RRS CAE โดยไม่ต้องใช้สิทธิ์ admin
; ข้อมูลของผู้ใช้อยู่ที่ %LOCALAPPDATA%\RRS CAE (ตั้งแต่รุ่น 2.8) ตัวติดตั้งไม่วางและไม่ลบข้อมูล
; โฟลเดอร์ data ข้าง RRS_CAE.exe ของรุ่น 2.7 ลงไปถูกปล่อยไว้ โปรแกรมคัดลอกไปที่ใหม่เองตอนเปิดครั้งแรก

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B0E8C1A-4F0E-4E58-9C55-7A1B2F3D9C21}
AppName=RRS CAE
AppVersion={#AppVersion}
AppPublisher=RRS
DefaultDirName={localappdata}\Programs\RRS CAE
DefaultGroupName=RRS CAE
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=RRS_CAE_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=RRS_CAE.ico
UninstallDisplayIcon={app}\RRS_CAE.exe
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\RRS_CAE.exe"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
; โฟลเดอร์ข้อมูล: สร้างไว้ให้ทางลัดใน Start Menu ใช้ได้ทันที ถอนการติดตั้งไม่ลบ
Name: "{localappdata}\RRS CAE"; Flags: uninsneveruninstall

[Icons]
Name: "{group}\RRS CAE"; Filename: "{app}\RRS_CAE.exe"; WorkingDir: "{app}"
Name: "{group}\โฟลเดอร์ข้อมูล RRS CAE"; Filename: "{localappdata}\RRS CAE"
Name: "{group}\{cm:UninstallProgram,RRS CAE}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\RRS CAE"; Filename: "{app}\RRS_CAE.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\RRS_CAE.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,RRS CAE}"; Flags: nowait postinstall skipifsilent

[Code]
// RRS CAE ที่เปิดค้างอยู่ล็อกไฟล์ RRS_CAE.exe ไว้ ตัวติดตั้งจึงเขียนทับไม่ได้
// สั่งปิดทางเดียวกับเมนู ไฟล์ > ปิดโปรแกรม แล้วรอให้ไฟล์ถูกปล่อย — ไม่มีตัวไหนเปิดอยู่ก็ข้ามไปเงียบ ๆ
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Http: Variant;
begin
  Result := '';
  try
    Http := CreateOleObject('WinHttp.WinHttpRequest.5.1');
    Http.SetTimeouts(1000, 1000, 2000, 2000);
    Http.Open('POST', 'http://127.0.0.1:8742/api/shutdown', False);
    Http.SetRequestHeader('Content-Type', 'application/json');
    Http.Send('{}');
    Sleep(2500);
  except
  end;
end;
