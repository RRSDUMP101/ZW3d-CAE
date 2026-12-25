#!/bin/sh
# แพ็กเป็นแอป macOS — รันบน Mac ที่มี Python 3.11 ขึ้นไป:  sh rrs_cae/build_mac.sh
# ได้ dist/RRS CAE.app และ dist/RRS_CAE_macOS_<AppleSilicon|Intel>.dmg สำหรับเครื่องแบบเดียวกับที่ build
#
# ข้อมูลตั้งต้นในโฟลเดอร์ data ถูกแพ็กไปด้วย และคัดลอกไป ~/Library/Application Support/RRS CAE
# ตอนเปิดแอปครั้งแรกเท่านั้น — ถ้าเคยรันจากซอร์สจนข้อมูลเปลี่ยน ให้ git checkout -- data ก่อน build
set -eu
cd "$(dirname "$0")"

python3 -m pip install --upgrade pyinstaller pdfplumber numpy anthropic
# cryptography (pdfminer ใช้เปิด PDF) รุ่นใหม่ไม่มี wheel สำหรับ Mac Intel จึงถูก build จากซอร์สโดยลิงก์ OpenSSL ของ Homebrew
# แล้วชนกับ OpenSSL รุ่นเก่าที่ติดมากับ Python ในแอป (Symbol not found: _SSL_get0_group_name) อ่านใบเซอร์ไม่ได้
# บังคับใช้ wheel สำเร็จรูปซึ่งมี OpenSSL ในตัว — pip เลือกรุ่นล่าสุดที่มี wheel สำหรับเครื่องนี้
python3 -m pip install --force-reinstall --no-deps --only-binary=:all: cryptography

# ไฟล์ค้างจากการรันจากซอร์สต้องไม่ติดไปเป็นข้อมูลตั้งต้น — data/cad คือ Mesh จากไฟล์แบบของลูกค้า ห้ามติดไปเด็ดขาด
# รูปถ่ายประกอบผลวัด (2.13) เป็นรูปของคันที่ผลิตจริง ห้ามติดไปกับตัวโปรแกรม
rm -rf data/*.db-wal data/*.db-shm data/*.log data/install.json data/ai_key.* data/backups data/ccx data/cad data/measure_photos

# ข้อมูลตั้งต้นต้องตรงกับใน git ทุกไฟล์ (ฐานข้อมูลที่ถูกแก้ หรือไฟล์ส่งออกที่เพิ่มมา = ไม่สร้าง)
if ! command -v git >/dev/null 2>&1; then
  echo "ไม่พบ git — ตรวจไม่ได้ว่าโฟลเดอร์ data ตรงกับข้อมูลตั้งต้น ไม่สร้าง" >&2
  exit 1
fi
DIRTY="$(git status --porcelain --untracked-files=all --ignored -- data)"
if [ -n "$DIRTY" ]; then
  echo "โฟลเดอร์ data ไม่ตรงกับข้อมูลตั้งต้นใน git — ไม่สร้าง เพื่อไม่ให้ข้อมูลทดสอบหรือไฟล์ลูกค้าติดไป:" >&2
  echo "$DIRTY" >&2
  echo "แก้: git checkout -- data แล้วลบไฟล์ที่เพิ่มมาในรายการ แล้วสร้างใหม่" >&2
  exit 1
fi

python3 stamp_build.py

python3 -m PyInstaller --noconfirm --clean --windowed --name "RRS CAE" \
  --osx-bundle-identifier th.co.rrs.cae \
  --icon installer/RRS_CAE.icns \
  --paths .. \
  --add-data "web:rrs_cae/web" \
  --add-data "db/schema.sql:rrs_cae/db" \
  --add-data "zw3d_addon:rrs_cae/zw3d_addon" \
  --add-data "data:rrs_cae/starter_data" \
  --add-data "../docs/RRS_FEA.md:rrs_cae/manual" \
  --add-data "README.md:rrs_cae/manual" \
  --collect-all pdfplumber \
  --collect-all pdfminer \
  --hidden-import anthropic \
  --collect-submodules anthropic \
  --recursive-copy-metadata anthropic \
  run.py

APP="dist/RRS CAE.app"
# เซ็นแบบ ad-hoc ทั้งแอปอีกรอบ ให้ลายเซ็นตรงกับไฟล์ทั้งหมดที่แพ็กเข้าไป (Apple Silicon รันไฟล์ที่ไม่มีลายเซ็นไม่ได้)
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

case "$(uname -m)" in
  arm64) ARCH=AppleSilicon ;;
  *)     ARCH=Intel ;;
esac
DMG="dist/RRS_CAE_macOS_$ARCH.dmg"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname "RRS CAE" -srcfolder "$STAGE" -ov -format UDZO "$DMG"
rm -rf "$STAGE"

echo
echo "เสร็จแล้ว: $APP และ $DMG"
echo "เปิด .dmg แล้วลาก RRS CAE ไปที่ Applications"
