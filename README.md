# RRS CAE — วิเคราะห์โครงสร้างกระบะ ทะเบียนวัสดุ และค่าตั้งต้นสำหรับ ZW3D Simulation

โปรแกรม CAE สำหรับงานผลิตกระบะดั้มพ์ กระบะพื้นเรียบ และหางลากของ RRS

- **โครงสร้าง FEA** — ตัวแก้ไฟไนต์เอลิเมนต์ที่ RRS สร้างเอง กรอกขนาด หน้าตัด และน้ำหนักบรรทุก
  แล้วโปรแกรมสร้าง Mesh วิเคราะห์ทุกกรณีโหลด และสรุปผ่าน/ไม่ผ่านให้เอง — รายละเอียดที่ [docs/RRS_FEA.md](docs/RRS_FEA.md)
- บันทึกใบเซอร์เหล็ก คำนวณโหลดพื้นกระบะ ตรวจความหนาเบื้องต้น และออกชุดไฟล์สำหรับตั้ง Study ใน ZW3D Simulation

![กระบะดั้มพ์ตอนเริ่มยก](docs/fea_dump_lift.png)

หน้าจอจัดวางแบบ ZW3D (Ribbon · Study Manager · Viewport 3 มิติ · หน้าต่างข้อความ · Status bar)

![หน้าจอหลัก](docs/screen_stress.png)

## เปิดใช้

```
pip install numpy pdfplumber
python -m rrs_cae.main
```

เบราว์เซอร์เปิดที่ `http://127.0.0.1:8742/` เอง — รายละเอียดทั้งหมดอยู่ที่ [rrs_cae/README.md](rrs_cae/README.md)

| Displacement | ตารางความหนา × ระยะคาน |
|---|---|
| ![](docs/screen_displacement.png) | ![](docs/screen_matrix.png) |

`RRS_CAE_v1.zip` คือไฟล์ต้นฉบับที่อัปโหลดไว้ โค้ดที่ใช้งานอยู่คือโฟลเดอร์ `rrs_cae/`
