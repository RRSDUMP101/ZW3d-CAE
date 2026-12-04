"""RRS CAE — วิเคราะห์โครงสร้างกระบะ ทะเบียนวัสดุ และค่าตั้งต้นสำหรับ ZW3D"""

# เลขรุ่นที่แสดงบนแถบชื่อของโปรแกรม ใช้ตอบว่าเครื่องนี้เปิดรุ่นไหนอยู่
__version__ = "2.9"

# เวลาและ commit ที่สร้างไฟล์ติดตั้ง — stamp_build.py เขียน _build.py ตอนแพ็ก รันจากซอร์สจะว่าง
try:
    from ._build import BUILD, SHA
except ImportError:
    BUILD, SHA = "", ""
