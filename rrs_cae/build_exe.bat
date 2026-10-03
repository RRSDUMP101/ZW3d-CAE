@echo off
REM แพ็กเป็นไฟล์เดียวสำหรับ Windows — รันบนเครื่องที่มี Python และ pip แล้ว
pip install pyinstaller pdfplumber
pyinstaller --onefile --name RRS_CAE ^
  --add-data "web;rrs_cae/web" ^
  --add-data "db/schema.sql;rrs_cae/db" ^
  --collect-all pdfplumber ^
  --collect-all pdfminer ^
  run.py
echo.
echo ไฟล์อยู่ที่ dist\RRS_CAE.exe
pause
