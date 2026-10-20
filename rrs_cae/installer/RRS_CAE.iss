; ตัวติดตั้ง RRS CAE สำหรับ Windows (Inno Setup 6)
; สร้างหลัง build_exe.bat:  iscc rrs_cae\installer\RRS_CAE.iss  ได้ rrs_cae\dist\RRS_CAE_Setup.exe
;
; ติดตั้งให้ผู้ใช้คนเดียวที่ %LOCALAPPDATA%\Programs\RRS CAE โดยไม่ต้องใช้สิทธิ์ admin
; เพราะโปรแกรมเขียนฐานข้อมูลลงโฟลเดอร์ data ข้าง RRS_CAE.exe ซึ่ง Program Files เขียนไม่ได้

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
UninstallDisplayIcon={app}\RRS_CAE.exe
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\RRS_CAE.exe"; DestDir: "{app}"; Flags: ignoreversion
; ข้อมูลตั้งต้น: ติดตั้งเฉพาะครั้งแรก ติดตั้งทับรุ่นใหม่หรือถอนการติดตั้งก็ไม่ลบใบเซอร์และ Study ที่บันทึกไว้
Source: "..\data\*"; DestDir: "{app}\data"; Flags: recursesubdirs createallsubdirs onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\RRS CAE"; Filename: "{app}\RRS_CAE.exe"; WorkingDir: "{app}"
Name: "{group}\โฟลเดอร์ข้อมูล RRS CAE"; Filename: "{app}\data"
Name: "{group}\{cm:UninstallProgram,RRS CAE}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\RRS CAE"; Filename: "{app}\RRS_CAE.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\RRS_CAE.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,RRS CAE}"; Flags: nowait postinstall skipifsilent
