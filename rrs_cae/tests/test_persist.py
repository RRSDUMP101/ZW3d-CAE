"""ข้อมูลต้องยังอยู่หลังปิดแล้วเปิดโปรแกรมใหม่ — รัน: python -m rrs_cae.tests.test_persist

ตั้ง RRS_CAE_EXE=พาธไฟล์ .exe เพื่อทดสอบตัวโปรแกรมที่แพ็กแล้ว
(เคยมีปัญหา .exe เก็บฐานข้อมูลไว้ในโฟลเดอร์ชั่วคราวของ PyInstaller ซึ่งถูกลบทุกครั้งที่ปิด)
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8742"
EXE = os.environ.get("RRS_CAE_EXE")
CMD = ([EXE, "--no-browser"] if EXE
       else [sys.executable, "-m", "rrs_cae.main", "--no-browser"])


def call(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def start():
    p = subprocess.Popen(CMD, cwd=ROOT, stdout=subprocess.DEVNULL,
                         stderr=subprocess.STDOUT)
    for _ in range(240):
        if p.poll() is not None:
            sys.exit(f"เซิร์ฟเวอร์ปิดตัวเอง (exit {p.returncode})")
        try:
            call("/api/state")
            return p
        except Exception:
            time.sleep(0.25)
    stop(p)
    sys.exit("เซิร์ฟเวอร์ไม่ขึ้น")


def stop(p):
    """ปิดทั้งต้นไม้โปรเซส — .exe ไฟล์เดียวมีโปรเซสลูกที่ถือพอร์ตไว้"""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
    for _ in range(40):                     # รอให้พอร์ตว่างก่อนเปิดรอบถัดไป
        try:
            call("/api/state")
            time.sleep(0.25)
        except Exception:
            return


print("ทดสอบ:", " ".join(CMD))
p = start()
before = call("/api/state")
old = before["body"]["payload_kg"]
mark = old + 123
call("/api/body", "POST", {"payload_kg": mark})
stop(p)

p = start()
try:
    after = call("/api/state")
    got = after["body"]["payload_kg"]
    same_heats = after["heat_count"] == before["heat_count"]
    call("/api/body", "POST", {"payload_kg": old})
    # เปิดซ้ำขณะที่ตัวแรกยังรันอยู่ (ดับเบิลคลิกไอคอนอีกครั้ง) ต้องจบเองโดยไม่ error และตัวแรกยังใช้ได้
    try:
        second = subprocess.run(CMD, cwd=ROOT, capture_output=True, timeout=60)
        rc2 = second.returncode
    except subprocess.TimeoutExpired:
        rc2 = "ค้าง"
    first_alive = call("/api/state")["heat_count"] == before["heat_count"]
finally:
    stop(p)

ok = abs(got - mark) < 1e-6 and same_heats and rc2 == 0 and first_alive
print(f"  {'ok  ' if abs(got - mark) < 1e-6 else 'FAIL'} ค่าที่บันทึกยังอยู่หลังเปิดใหม่  "
      f"ตั้ง {mark:g} ได้ {got:g}")
print(f"  {'ok  ' if same_heats else 'FAIL'} จำนวน Heat เท่าเดิม  "
      f"{before['heat_count']} → {after['heat_count']}")
print(f"  {'ok  ' if rc2 == 0 and first_alive else 'FAIL'} เปิดซ้ำแล้วจบเอง ตัวแรกยังทำงาน  "
      f"exit {rc2}")
sys.exit(0 if ok else 1)
