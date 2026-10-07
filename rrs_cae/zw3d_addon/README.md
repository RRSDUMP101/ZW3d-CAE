# RRSZW3D — add-on เชื่อม RRS CAE กับ ZW3D WuKong 2027

add-on ภาษา C++ ตามคู่มือ **ZW3D API Introduction / Reference Manual 2027** ของ ZWSOFT
อ่านแพ็กเกจ `rrs_zw3d.ini` ที่ RRS CAE ส่งออก แล้วทำส่วนที่ API ของรุ่น 2027 ทำได้ให้อัตโนมัติ

| ขั้นใน ZW3D | ทำโดย | ฟังก์ชัน API 2027 |
|---|---|---|
| สร้างวัสดุ (ไลบรารี `RRS CAE` › หมวดตามเกรด) | add-on | `ZwMaterialLibraryMaterialCreate` |
| Density · E · Poisson · Yield · Tensile · ค่าความร้อน | add-on | `ZwMaterialGeneralPropertyListSet` (หน่วย SI) |
| อ่านค่าที่ ZW3D เก็บจริงกลับมาตรวจ | add-on | `ZwMaterialGeneralPropertyGet` |
| กำหนดวัสดุออกแบบให้ทุก Shape ของ Part | add-on | `ZwEntityMaterialSet` |
| ตรวจความหนา Sheet Metal เทียบแบบ | add-on | `ZwSheetMetalAttributeGet` |
| มวลชิ้นงาน | add-on | `ZwPhysicalAttributeCalculate` / `Get` |
| บันทึกว่า .Z3 นี้ตั้งค่าจาก Study ไหน | add-on | `ZwFileCustomDataSet` (แท็ก `RRS_STUDY`) |
| Study · Shell · Constraint · Pressure · Gravity · Mesh · รัน · อ่านผล | **คีย์เอง** | ไม่มีใน API 2027 |

`RRSShowSetup` แสดงค่าของขั้นที่ต้องคีย์เองให้ครบในหน้าต่างเดียว

## คำสั่ง

| คำสั่ง | ทำอะไร |
|---|---|
| `RRSMaterialSync` | เลือก `rrs_zw3d.ini` › สร้าง/อัปเดตวัสดุ › กำหนดวัสดุให้ Part ที่เปิดอยู่ › ตรวจโมเดล › เขียน `rrs_zw3d_report.ini` ไว้ข้างแพ็กเกจ |
| `RRSModelCheck` | ตรวจเฉพาะโมเดล (ความหนา มวล วัสดุ) แล้วเขียนรายงาน ไม่แตะไลบรารีวัสดุ |
| `RRSShowSetup` | แสดงค่า Simulation ที่ต้องคีย์เอง |

รันซ้ำได้: วัสดุที่มีอยู่แล้วจะถูกอัปเดตค่า (สถานะ `updated`) ไม่สร้างซ้ำ

## Build (ครั้งเดียว)

ต้องมี Windows 10/11, ZW3D WuKong 2027 และ Visual Studio 2017, 2019 หรือ 2022

1. ติดตั้ง `ZW3DTemplateVSIXProject.vsix` จากโฟลเดอร์ `api` ใน ZW3D
2. สร้างโปรเจกต์ชื่อ **RRSZW3D** จากเทมเพลต ZW3D
3. แทน `RRSZW3D.h`, `RRSZW3D.cpp`, `RRSZW3D.def` ด้วยไฟล์ในโฟลเดอร์นี้ และเพิ่ม `rrs_ini.hpp`
4. Build แบบ **x64 Release** ได้ `x64\Release\RRSZW3D.dll`

ไม่ใช้เทมเพลตก็ได้: ตั้ง include ไปที่โฟลเดอร์ `api\inc` และ lib ไปที่ไลบรารี API ของ ZW3D
แล้วใส่ `RRSZW3D.def` ที่ Linker › Input › Module Definition File ตามบทที่ 2 ของ API Introduction

## ติดตั้งใน ZW3D

- โหลดผ่าน **Applications and Plugin Manager › Load DLL** (ZW3D จำไว้โหลดครั้งต่อไป) หรือ
- วาง `RRSZW3D.dll` ในโฟลเดอร์ `apilibs` ของผู้ใช้ `%appdata%\ZWSOFT\ZW3D\<รุ่น>\custom\apilibs`

หน้าต่าง Output ของ ZW3D จะขึ้น `RRS CAE add-on 1.0.0 loaded`

เพิ่มปุ่มบน Ribbon: คลิกขวาที่ Ribbon › **Custom…** › แท็บ Commands › `+` สร้างคำสั่งที่เรียก
`RRSMaterialSync`, `RRSModelCheck`, `RRSShowSetup` แล้วสร้างไฟล์ `.zcui` ที่แท็บ Transfer (บทที่ 3 ของ API Introduction)

## ลำดับใช้งาน

1. **RRS CAE** › Ribbon `ZW3D 2027` › เขียนทั้งชุด › วางโฟลเดอร์ `Floor_t…_S…` ไว้ข้างไฟล์ `.Z3`
2. **ZW3D** › เปิด `.Z3` พื้นกระบะ › `RRSMaterialSync` › เลือก `rrs_zw3d.ini`
3. **RRS CAE** › นำเข้ารายงาน › เลือก `rrs_zw3d_report.ini` — ระบบเทียบค่าที่ ZW3D เก็บจริงกับแพ็กเกจ
4. **ZW3D** › `RRSShowSetup` › คีย์ Study, Shell, Constraint, Pressure, Gravity, Mesh › รัน
5. **RRS CAE** › กรอกความเค้นสูงสุดและ FoS ที่หน้า Study ที่บันทึก

## รูปแบบไฟล์

`rrs_zw3d.ini` (RRS CAE เขียน) และ `rrs_zw3d_report.ini` (add-on เขียน) เป็น INI ตัวอักษร ASCII
บรรทัดจบด้วย CRLF ค่าวัสดุเป็นหน่วย SI ทุกตัว (`ZW_UNIT_SYSTEM_SI`):
Density kg/m³, E/Yield/Tensile Pa, การขยายตัว 1/K, การนำความร้อน W/(m·K), ความจุความร้อน J/(kg·K)

## สิ่งที่ยังต้องยืนยันบนเครื่องจริง

ทดสอบแล้วว่าคอมไพล์ผ่านกับ header ของ ZW3D 2027 (g++ และ clang++ ไม่มี warning)
และรันครบทุกคำสั่งกับ API จำลองใน `test/fake_zw3d.cpp` แต่ยังไม่ได้รันใน ZW3D จริง สิ่งที่ควรดูรอบแรก:

- `ZwSheetMetalAttributeGet` คืนความหนาเป็น mm หรือไม่ (add-on ถือว่าเป็น mm เพราะเป็นหน่วยภายในของ ZW3D) ถ้าไม่ตรง RRS CAE จะขึ้นว่าความหนาไม่ตรงแบบ
- วัสดุในไลบรารี `RRS CAE` เลือกใช้ใน Simulation Study ได้ทันทีหรือไม่
- หน่วยที่ `ZwMaterialGeneralPropertyGet` คืนมา — RRS CAE รู้จัก Pa, kPa, MPa, GPa, N/mm², kg/m³, g/cm³ ถ้าเป็นหน่วยอื่นจะแจ้งว่าไม่รู้จักหน่วย

## ทดสอบบนเครื่องที่ไม่มี ZW3D

```
python tools/zw3d_headers.py /tmp/zw3d_api          # ดึง header 2027 จาก Reference Manual (ต้องมี 7z)
ZW3D_API_INCLUDE=/tmp/zw3d_api python -m rrs_cae.tests.test_zw3d
```

header เป็นลิขสิทธิ์ของ ZWSOFT สคริปต์จึงดาวน์โหลดใหม่ทุกครั้ง ไม่เก็บไว้ใน repo
