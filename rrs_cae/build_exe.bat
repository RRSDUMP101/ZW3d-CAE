@echo off
REM แพ็กเป็นไฟล์เดียวสำหรับ Windows — รันบนเครื่องที่มี Python 3.11 ขึ้นไปและ pip แล้ว
REM ได้ dist\RRS_CAE.exe กับ dist\data\ (ฐานข้อมูลและใบเซอร์) ต้องวางไว้คู่กันเสมอ
chcp 65001 >nul
setlocal
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller pdfplumber numpy
if errorlevel 1 goto fail

python -m PyInstaller --noconfirm --clean --onefile --name RRS_CAE ^
  --paths .. ^
  --add-data "web;rrs_cae/web" ^
  --add-data "db/schema.sql;rrs_cae/db" ^
  --add-data "zw3d_addon;rrs_cae/zw3d_addon" ^
  --collect-all pdfplumber ^
  --collect-all pdfminer ^
  run.py
if errorlevel 1 goto fail

REM ข้อมูลตั้งต้น คัดลอกเฉพาะครั้งแรก ไม่ทับฐานข้อมูลที่ใช้งานอยู่
if not exist "dist\data\rrs.db" xcopy /E /I /Y /Q "data" "dist\data" >nul

echo.
echo เสร็จแล้ว: dist\RRS_CAE.exe และโฟลเดอร์ dist\data
echo ย้ายไปเครื่องอื่นให้คัดลอก RRS_CAE.exe กับโฟลเดอร์ data ไปด้วยกัน
if not defined CI pause
exit /b 0

:fail
echo.
echo สร้างไม่สำเร็จ ดูข้อความด้านบน
if not defined CI pause
exit /b 1
