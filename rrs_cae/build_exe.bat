@echo off
REM แพ็กเป็นไฟล์เดียวสำหรับ Windows — รันบนเครื่องที่มี Python 3.11 ขึ้นไปและ pip แล้ว
REM ได้ dist\RRS_CAE.exe ไฟล์เดียว ข้อมูลตั้งต้นอยู่ในตัว ข้อมูลผู้ใช้เก็บที่ %%LOCALAPPDATA%%\RRS CAE
REM ถ้าเคยรันจากซอร์สจนโฟลเดอร์ data เปลี่ยน ให้ git checkout -- data ก่อนสร้าง
chcp 65001 >nul
setlocal
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller pdfplumber numpy
if errorlevel 1 goto fail

REM ไฟล์ค้างจากการรันจากซอร์สต้องไม่ติดไปเป็นข้อมูลตั้งต้น
del /q "data\*.db-wal" "data\*.db-shm" "data\*.log" "data\install.json" 2>nul
if exist "data\backups" rmdir /s /q "data\backups"
if exist "data\ccx" rmdir /s /q "data\ccx"

python stamp_build.py
if errorlevel 1 goto fail

python -m PyInstaller --noconfirm --clean --onefile --name RRS_CAE ^
  --paths .. ^
  --add-data "web;rrs_cae/web" ^
  --add-data "db/schema.sql;rrs_cae/db" ^
  --add-data "zw3d_addon;rrs_cae/zw3d_addon" ^
  --add-data "data;rrs_cae/starter_data" ^
  --collect-all pdfplumber ^
  --collect-all pdfminer ^
  run.py
if errorlevel 1 goto fail

echo.
echo เสร็จแล้ว: dist\RRS_CAE.exe
echo ย้ายข้อมูลไปเครื่องอื่นด้วยเมนู ไฟล์ - สำรองข้อมูล แล้วกู้คืนที่เครื่องใหม่
if not defined CI pause
exit /b 0

:fail
echo.
echo สร้างไม่สำเร็จ ดูข้อความด้านบน
if not defined CI pause
exit /b 1
