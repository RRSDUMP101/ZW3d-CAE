"""เปิดแบบแอป macOS: เซิร์ฟเวอร์แยกไปรันเบื้องหลัง เปิดซ้ำได้ และปิดจากเมนูได้

รัน: python -m rrs_cae.tests.test_launch
ตั้ง RRS_CAE_EXE=พาธไฟล์ใน RRS CAE.app/Contents/MacOS เพื่อทดสอบแอปที่แพ็กแล้ว
(จากซอร์สใช้ --detach ซึ่งทำงานเหมือนกัน)
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8742"
EXE = os.environ.get("RRS_CAE_EXE")
CMD = [EXE] if EXE else [sys.executable, "-m", "rrs_cae.main", "--detach"]
ENV = dict(os.environ, BROWSER="true")      # ไม่ต้องเปิดเบราว์เซอร์จริงบนเครื่องทดสอบ
PASS, FAIL = [], []


def ok(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}{('  ' + extra) if extra else ''}")


def call(path, method="GET", body=None, ctype="application/json"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def up():
    try:
        call("/api/state")
        return True
    except Exception:
        return False


def launch():
    t = time.time()
    r = subprocess.run(CMD, cwd=ROOT, env=ENV, capture_output=True, timeout=90)
    return r.returncode, time.time() - t, r.stdout.decode("utf-8", "replace")


print("ทดสอบ:", " ".join(CMD))
if up():
    sys.exit("พอร์ต 8742 มีโปรแกรมอื่นใช้อยู่ ปิดก่อนทดสอบ")
try:
    rc, _, out = launch()
    ok("ตัวเรียกจบเองและเซิร์ฟเวอร์ยังรันอยู่", rc == 0 and up(), f"exit {rc} {out[-300:]}")
    st = call("/api/state") if up() else {}
    ok("มีข้อมูลตั้งต้น", st.get("heat_count", 0) >= 11, f"{st.get('heat_count')} Heat")

    rc, dt, out = launch()
    ok("คลิกไอคอนซ้ำ: จบเร็วโดยไม่เปิดเซิร์ฟเวอร์ตัวที่สอง", rc == 0 and dt < 15 and up(),
       f"exit {rc} {dt:.1f}s")

    # รุ่น 2.69: มีหน้าเว็บเปิดอยู่ (ส่งสัญญาณมา) เปิดโปรแกรมซ้ำต้องไม่เปิดแท็บใหม่ แต่บอกหน้าที่เปิดอยู่แทน
    n0 = call("/api/alive?tab=launchtest").get("raise", 0)
    rc, dt, out = launch()
    n1 = call("/api/alive?tab=launchtest").get("raise", 0)
    ok("เปิดซ้ำขณะมีหน้าเปิดอยู่: จบเอง ไม่เปิดแท็บใหม่ และแจ้งหน้าที่เปิดอยู่", rc == 0 and up() and n1 == n0 + 1,
       f"exit {rc} {dt:.1f}s raise {n0}->{n1}")
    call("/api/alive?tab=launchtest&bye=1")
    rc, dt, out = launch()
    ok("ปิดหน้าไปแล้ว เปิดซ้ำ: เปิดหน้าใหม่ตามเดิม (ไม่นับเป็นการแจ้งหน้าเดิม)", rc == 0 and up()
       and call("/api/alive?tab=launchtest").get("raise", 0) == n1, f"exit {rc}")
    call("/api/alive?tab=launchtest&bye=1")

    try:
        call("/api/shutdown", "POST", {}, ctype="text/plain")
        ok("สั่งปิดแบบไม่ใช่ JSON (ฟอร์มจากเว็บอื่น) ต้องถูกปฏิเสธ", False)
    except urllib.error.HTTPError as e:
        ok("สั่งปิดแบบไม่ใช่ JSON (ฟอร์มจากเว็บอื่น) ต้องถูกปฏิเสธ", e.code == 415 and up())

    ok("เมนูปิดโปรแกรมตอบรับ", call("/api/shutdown", "POST", {}).get("ok") is True)
    for _ in range(40):
        if not up():
            break
        time.sleep(0.25)
    ok("เซิร์ฟเวอร์ปิดจริง", not up())
finally:
    if up():
        try:
            call("/api/shutdown", "POST", {})
        except Exception:
            pass

print(f"\n{'=' * 70}\nผ่าน {len(PASS)} ข้อ ไม่ผ่าน {len(FAIL)} ข้อ")
for x in FAIL:
    print("  ไม่ผ่าน:", x)
sys.exit(1 if FAIL else 0)
