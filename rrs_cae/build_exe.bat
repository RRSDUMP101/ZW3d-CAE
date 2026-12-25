@echo off
REM แพ็กเป็นไฟล์เดียวสำหรับ Windows — รันบนเครื่องที่มี Python 3.11 ขึ้นไปและ pip แล้ว
REM ได้ dist\RRS_CAE.exe ไฟล์เดียว ข้อมูลตั้งต้นอยู่ในตัว ข้อมูลผู้ใช้เก็บที่ %%LOCALAPPDATA%%\RRS CAE
REM ถ้าเคยรันจากซอร์สจนโฟลเดอร์ data เปลี่ยน ให้ git checkout -- data ก่อนสร้าง
chcp 65001 >nul
setlocal
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller pdfplumber numpy anthropic
if errorlevel 1 goto fail

REM ไฟล์ค้างจากการรันจากซอร์สต้องไม่ติดไปเป็นข้อมูลตั้งต้น — data\cad คือ Mesh จากไฟล์แบบของลูกค้า ห้ามติดไปเด็ดขาด
del /q "data\*.db-wal" "data\*.db-shm" "data\*.log" "data\install.json" "data\ai_key.*" 2>nul
if exist "data\backups" rmdir /s /q "data\backups"
if exist "data\ccx" rmdir /s /q "data\ccx"
if exist "data\cad" rmdir /s /q "data\cad"
if exist "data\cad" goto dirty
REM รูปถ่ายประกอบผลวัด (2.13) เป็นรูปของคันที่ผลิตจริง ห้ามติดไปกับตัวโปรแกรม
if exist "data\measure_photos" rmdir /s /q "data\measure_photos"
if exist "data\measure_photos" goto dirty

REM ข้อมูลตั้งต้นต้องตรงกับใน git ทุกไฟล์ (ฐานข้อมูลที่ถูกแก้ หรือไฟล์ส่งออกที่เพิ่มมา = ไม่สร้าง)
git --version >nul 2>nul
if errorlevel 1 goto nogit
set "DIRTY="
for /f "delims=" %%L in ('git status --porcelain --untracked-files^=all --ignored -- data') do set "DIRTY=1"
if defined DIRTY goto dirty

python stamp_build.py
if errorlevel 1 goto fail

python -m PyInstaller --noconfirm --clean --onefile --name RRS_CAE ^
  --icon "installer\RRS_CAE.ico" ^
  --paths .. ^
  --add-data "web;rrs_cae/web" ^
  --add-data "db/schema.sql;rrs_cae/db" ^
  --add-data "zw3d_addon;rrs_cae/zw3d_addon" ^
  --add-data "data;rrs_cae/starter_data" ^
  --add-data "..\docs\RRS_FEA.md;rrs_cae/manual" ^
  --add-data "README.md;rrs_cae/manual" ^
  --collect-all pdfplumber ^
  --collect-all pdfminer ^
  --hidden-import anthropic ^
  --collect-submodules anthropic ^
  --recursive-copy-metadata anthropic ^
  run.py
if errorlevel 1 goto fail

echo.
echo เสร็จแล้ว: dist\RRS_CAE.exe
echo ย้ายข้อมูลไปเครื่องอื่นด้วยเมนู ไฟล์ - สำรองข้อมูล แล้วกู้คืนที่เครื่องใหม่
if not defined CI pause
exit /b 0

:dirty
echo.
echo โฟลเดอร์ data ไม่ตรงกับข้อมูลตั้งต้นใน git (รายการด้านล่าง) — ไม่สร้าง เพื่อไม่ให้ข้อมูลทดสอบหรือไฟล์ลูกค้าติดไป
git status --short --untracked-files=all --ignored -- data
echo แก้: git checkout -- data แล้วลบไฟล์ที่เพิ่มมาในรายการ แล้วสร้างใหม่
goto fail

:nogit
echo.
echo ไม่พบ git — ตรวจไม่ได้ว่าโฟลเดอร์ data ตรงกับข้อมูลตั้งต้น ไม่สร้าง
goto fail

:fail
echo.
echo สร้างไม่สำเร็จ ดูข้อความด้านบน
if not defined CI pause
exit /b 1
