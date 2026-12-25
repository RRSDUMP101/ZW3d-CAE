"""ทดสอบ API ทั้งเส้นทาง — รัน: python -m rrs_cae.tests.test_api"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
BASE = "http://127.0.0.1:8742"
PASS, FAIL = [], []


def ok(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}{('  ' + extra) if extra else ''}")


def call(path, method="GET", body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        b = r.read()
        return b if raw else json.loads(b)


# RRS_CAE_EXE=พาธไฟล์ .exe เพื่อทดสอบตัวโปรแกรมที่แพ็กแล้วแทนซอร์สโค้ด
EXE = os.environ.get("RRS_CAE_EXE")
cmd = ([EXE, "--no-browser"] if EXE
       else [sys.executable, "-m", "rrs_cae.main", "--no-browser"])
print("ทดสอบ:", " ".join(cmd))
# รุ่น 2.76: ผู้ช่วย AI ถูกชี้ไปที่เซิร์ฟเวอร์ Claude จำลองในเครื่องเสมอ — ชุดทดสอบไม่ออกอินเทอร์เน็ตและไม่ใช้กุญแจหรือบัญชีจริง
from rrs_cae.tests import fake_claude  # noqa: E402
FAKE, FAKE_URL = fake_claude.start()
ENV = {k: v for k, v in os.environ.items() if not k.upper().startswith("ANTHROPIC_")}
ENV["RRS_CAE_AI_URL"] = FAKE_URL
for _k in (("NO_PROXY",) if os.name == "nt" else ("NO_PROXY", "no_proxy")):
    ENV[_k] = ",".join(x for x in (ENV.get(_k, ""), "127.0.0.1", "localhost") if x)
proc = subprocess.Popen(cmd, cwd=ROOT, env=ENV, stdout=subprocess.DEVNULL,
                        stderr=subprocess.STDOUT)
try:
    for _ in range(240):
        if proc.poll() is not None:
            print(f"เซิร์ฟเวอร์ปิดตัวเอง (exit {proc.returncode})"); sys.exit(1)
        try:
            call("/api/state"); break
        except Exception:
            time.sleep(0.25)
    else:
        print("เซิร์ฟเวอร์ไม่ขึ้น"); sys.exit(1)

    print("\n[1] สถานะและทะเบียน")
    st = call("/api/state")
    ok("โหลดสถานะได้", "body" in st and "eval" in st)
    ok("บอกเลขรุ่นของโปรแกรม", bool(st.get("version")), str(st.get("version")))
    ok(f"มี {st['heat_count']} Heat ในทะเบียน", st["heat_count"] >= 11)
    ok("รู้ว่า YS ต่ำสุดคือ Heat 909940",
       st["lowest"] and st["lowest"]["heat_no"] == "909940",
       f"ได้ {st['lowest']}")
    hs = call("/api/heats")["heats"]
    ok("ทุก Heat ผ่านการตรวจ CE",
       all(h["ce_check"]["ok"] for h in hs),
       str([h["heat_no"] for h in hs if not h["ce_check"]["ok"]]))
    ok("ทุก Heat ผ่านการตรวจรับ",
       all(h["spec_check"]["ok"] for h in hs))

    print("\n[2] แก้ขนาดกระบะแล้วค่าต้องเปลี่ยนตาม")
    call("/api/body", "POST", {"payload_kg": 3600})
    a = call("/api/state")
    doubled = abs(a["load"]["cases"][0]["mass_kg"] - 3600) < 1
    ok("น้ำหนักพิกัดอัปเดต", doubled)
    call("/api/body", "POST", {"payload_kg": 1800})
    b = call("/api/state")
    ok("คืนค่าเดิมได้", abs(b["load"]["cases"][0]["mass_kg"] - 1800) < 1)
    ok("Pressure ทรายเต็มขอบ 0.00662 MPa",
       abs(b["load"]["selected"]["p_design"] - 0.00662) < 2e-5,
       f"ได้ {b['load']['selected']['p_design']:.5f}")

    print("\n[3] ตารางความหนา")
    m = call("/api/matrix?thk=2.0&span=400")
    ok("ตารางครบ 36 ช่อง", len(m["cells"]) == 36)
    ok("t2.0/S400 ประเมินเป็นก้ำกึ่ง", m["current"]["verdict"] == "marginal",
       m["current"]["verdict"])
    m2 = call("/api/matrix?thk=2.0&span=300")
    ok("t2.0/S300 ผ่านเกณฑ์", m2["current"]["verdict"] == "pass")

    print("\n[4] วัสดุ")
    mats = call("/api/materials")["materials"]
    names = [x["name"] for x in mats]
    ok("มีวัสดุมาตรฐาน", "SS400_STD_DESIGN" in names)
    ok("มีวัสดุจากล็อตที่ YS ต่ำสุด", "SS400_CERT_H909940" in names, str(names))

    print("\n[5] Study และการกรอกผลกลับ")
    before = len(call("/api/studies")["studies"])
    sid = call("/api/study", "POST", {})["id"]
    after = call("/api/studies")["studies"]
    ok("สร้าง Study ได้", len(after) == before + 1)
    s = next(x for x in after if x["id"] == sid)
    ok("Study ผูกกับ Heat ที่ความหนาตรงกัน", len(s["heats"]) > 0, str(s["heats"]))
    ok("ยังไม่มีผล FoS", s["fos_actual"] is None)
    call("/api/study", "PATCH", {"id": sid, "fos_actual": 1.72,
                                 "stress_actual": 142})
    s2 = next(x for x in call("/api/studies")["studies"] if x["id"] == sid)
    ok("กรอก FoS กลับเข้ามาได้", abs(s2["fos_actual"] - 1.72) < 1e-6)

    print("\n[6] ไฟล์ส่งออก")
    mcsv = call("/api/export/material", raw=True).decode("utf-8")
    ok("material.csv มีหัวตารางถูกต้อง",
       "Young's Modulus (MPa)" in mcsv and "7.850e-09" in mcsv)
    ok("material.csv มีวัสดุที่สร้างไว้", "SS400_STD_DESIGN" in mcsv)
    js = json.loads(call("/api/export/loadcase", raw=True).decode("utf-8"))
    ok("loadcase.json ระบบหน่วยถูกต้อง", js["unitSystem"] == "mm-N-MPa")
    ok("loadcase.json มีค่า Pressure",
       abs(js["study"]["pressure_MPa"] - 0.00662) < 2e-5)
    ok("loadcase.json มี Gravity เป็น mm/s²",
       js["study"]["gravity"]["value_mm_s2"] == 9810)
    md = call("/api/export/setup", raw=True).decode("utf-8")
    ok("study_setup.md มีตารางค่าตั้งค่า", "ค่าที่ต้องกรอกใน ZW3D" in md)
    ok("study_setup.md เตือน Large Displacement",
       "Membrane Action" in md)
    tr = call("/api/export/trace", raw=True).decode("utf-8")
    ok("traceability.csv มี Study ที่เพิ่งสร้าง", "Floor_t2_S400" in tr)
    # Study ความหนา 2.0 มม. ต้องผูกกับ Heat ที่หนา 2.0 มม. เท่านั้น
    ok("traceability.csv มี Heat No. ตรงกับความหนาของ Study",
       all(h in tr for h in s["heats"]), str(s["heats"]))
    ok("ไม่เอา Heat ความหนาอื่นมาปน", "909940" not in tr)

    print("\n[7] เขียนไฟล์ทั้งชุด")
    r = call("/api/export-all", "POST", {})
    d = Path(r["dir"])
    ok("สร้างโฟลเดอร์ Study", d.is_dir(), str(d))
    ok("เขียนครบ 5 ไฟล์", len(list(d.glob("*"))) >= 5,
       str(sorted(x.name for x in d.glob("*"))))

    print("\n[8] จัดการข้อผิดพลาด")
    try:
        call("/api/import-pdf", "POST", {"path": "/ไม่มีไฟล์นี้.pdf"})
        ok("ไฟล์ไม่มีต้องขึ้น error", False)
    except urllib.error.HTTPError as e:
        ok("ไฟล์ไม่มีต้องขึ้น error", e.code == 404)
    try:
        call("/api/heat", "POST", {"cert": {}, "heat": {}})
        ok("กรอกไม่ครบต้องขึ้น error", False)
    except urllib.error.HTTPError as e:
        ok("กรอกไม่ครบต้องขึ้น error", e.code == 400)

    call("/api/study", "DELETE" if False else "DELETE") if False else None
    urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/api/study?id={sid}", method="DELETE"), timeout=10).read()
    ok("ลบ Study ได้", len(call("/api/studies")["studies"]) == before)

    print("\n[9] อัปโหลด PDF จากเบราว์เซอร์และหน้าจอแบบ ZW3D")

    def upload(name, data):
        req = urllib.request.Request(
            f"{BASE}/api/upload-pdf?name={urllib.parse.quote(name)}",
            data=data, method="POST",
            headers={"Content-Type": "application/pdf"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code >= 500:   # ให้ log บอกสาเหตุจากเซิร์ฟเวอร์ ไม่ใช่แค่ HTTP 500
                print(f"  อัปโหลด {name} ได้ HTTP {e.code}: "
                      f"{e.read().decode('utf-8', 'replace')[:500]}")
            raise

    pdf = ROOT / "rrs_cae" / "data" / "certs" / "hr_2_0.pdf"
    up = upload("hr_2_0.pdf", pdf.read_bytes())
    ok("อัปโหลดใบเซอร์เดิมซ้ำแล้วอัปเดต ไม่เพิ่มแถวซ้ำ",
       up["updated"] and not up["added"], str(up.get("updated")))
    ok("จำนวน Heat เท่าเดิมหลังอัปโหลดซ้ำ",
       call("/api/state")["heat_count"] == st["heat_count"])
    try:
        upload("not_a_pdf.pdf", b"hello")
        ok("ไฟล์ที่ไม่ใช่ PDF ต้องขึ้น error", False)
    except urllib.error.HTTPError as e:
        ok("ไฟล์ที่ไม่ใช่ PDF ต้องขึ้น error", e.code == 400)
    html = call("/", raw=True).decode("utf-8")
    ok("หน้าจอหลักมี Ribbon และ Manager", 'id="ribbon"' in html
       and 'id="manager"' in html and 'id="viewport"' in html)
    ok("ไฟล์สคริปต์ Viewport โหลดได้",
       b"Viewport" in call("/viewport.js", raw=True))
    # [2.19] ไอคอนโปรแกรม: หน้าเว็บ ตัวโปรแกรม และตัวติดตั้งใช้ไอคอนชุดเดียวกัน
    ok("หน้าจอหลักอ้างไอคอนโปรแกรม", 'href="icon.svg"' in html
       and 'href="icon.png"' in html and 'href="data:,"' not in html)
    with urllib.request.urlopen(BASE + "/icon.svg") as r:
        ok("ไอคอน SVG โหลดได้และบอกชนิดถูก",
           "svg" in (r.headers.get("Content-Type") or "") and b"<svg" in r.read(400))
    with urllib.request.urlopen(BASE + "/icon.png") as r:
        ok("ไอคอน PNG โหลดได้และบอกชนิดถูก",
           (r.headers.get("Content-Type") or "").startswith("image/png")
           and r.read(8) == b"\x89PNG\r\n\x1a\n")
    import struct
    root = Path(__file__).resolve().parents[1]
    ico = (root / "installer" / "RRS_CAE.ico").read_bytes()
    n = struct.unpack("<HHH", ico[:6])
    sizes = sorted((ico[6 + 16 * i] or 256) for i in range(n[2]))
    ok("ไฟล์ .ico มีครบทุกขนาดที่ Windows ใช้", n[:2] == (0, 1)
       and sizes == [16, 24, 32, 48, 64, 128, 256], str(sizes))
    ok("ไฟล์ .icns ของ macOS ถูกรูปแบบ",
       (root / "installer" / "RRS_CAE.icns").read_bytes()[:4] == b"icns")
    bat = (root / "build_exe.bat").read_text(encoding="utf-8")
    iss = (root / "installer" / "RRS_CAE.iss").read_text(encoding="utf-8-sig")
    ok("สคริปต์สร้าง .exe และตัวติดตั้งใส่ไอคอน",
       '--icon "installer\\RRS_CAE.ico"' in bat and "SetupIconFile=RRS_CAE.ico" in iss
       and "--icon installer/RRS_CAE.icns" in (root / "build_mac.sh").read_text(encoding="utf-8"))

    print("\n[10] เชื่อมต่อ ZW3D WuKong 2027")
    zp = call("/api/zw3d/package")
    ok("สร้างแพ็กเกจ ZW3D ได้", zp["error"] is None and zp["ini"], str(zp.get("error")))
    ok("แพ็กเกจกำหนดวัสดุออกแบบ", zp["package"]["assign"] == "SS400_STD_DESIGN")
    zini = call("/api/export/zw3d", raw=True)
    ok("ดาวน์โหลด rrs_zw3d.ini เป็น ASCII", zini.isascii() and b"[material.1]" in zini)
    zdir = Path(call("/api/export-all", "POST", {})["dir"])
    ok("เขียนทั้งชุดมี rrs_zw3d.ini", (zdir / "rrs_zw3d.ini").is_file())
    zpkg = zp["package"]
    rep = ["[report]", "schema=rrs-zw3d-report/1", "command=RRSMaterialSync",
           f"study={zpkg['study']['name']}", "zw3d_file=champ_floor",
           f"assigned={zpkg['assign']}", "assign_status=ok",
           f"sheet_metal_thickness_mm={zpkg['study']['thickness_mm']}", "mass_kg=21.5"]
    for i, m in enumerate(zpkg["materials"], 1):
        rep += [f"[material.{i}]", f"name={m['name']}", "status=created"]
        rep += [f"{k}={v}" for k, v in m["values"].items()]
    zr = call("/api/zw3d/report", "POST", {"text": "\r\n".join(rep)})
    ok("รับรายงานจาก add-on แล้วผ่านการตรวจ", zr["ok"],
       str([c for c in zr["checks"] if not c["ok"]]))
    ok("หน้าสถานะเห็นรายงานล่าสุด",
       call("/api/state")["zw3d_last"]["id"] == zr["id"])
    try:
        call("/api/zw3d/report", "POST", {"text": "hello"})
        ok("ข้อความที่ไม่ใช่รายงานต้องขึ้น error", False)
    except urllib.error.HTTPError as e:
        ok("ข้อความที่ไม่ใช่รายงานต้องขึ้น error", e.code == 400)
    urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/api/zw3d/report?id={zr['id']}", method="DELETE"), timeout=10).read()
    ok("ลบรายงานทดสอบได้",
       all(r["id"] != zr["id"] for r in call("/api/zw3d/reports")["reports"]))
    import io
    import zipfile
    zz = zipfile.ZipFile(io.BytesIO(call("/api/zw3d/addon", raw=True)))
    ok("ดาวน์โหลดซอร์ส add-on ได้ครบ",
       {"RRSZW3D/RRSZW3D.cpp", "RRSZW3D/RRSZW3D.def", "RRSZW3D/rrs_ini.hpp"}
       <= set(zz.namelist()), str(zz.namelist()))

    print("\n[FEA] วิเคราะห์โครงสร้างด้วยตัวแก้ของ RRS")
    d = call("/api/fea/defaults?kind=dump")
    ok("ค่าตั้งต้นกระบะดั้มพ์ครบ", d["spec"]["kind"] == "dump" and "SS400" in d["materials"]
       and "lift" in d["spec"])
    ok("ทะเบียนรุ่นรถมี Ford Ranger Super Duty พิกัด GVM 4,500",
       any(v["name"].startswith("Ford Ranger Super Duty") and v["gvm"] == 4500 for v in d["vehicles"]))
    sec = call("/api/fea/section?spec=" + urllib.parse.quote("c 180x70x20x3"))
    # 2.12: คิดรัศมีพับด้านใน = t (เดิมมุมฉาก A 1044 · Zy 58200)
    ok("คุณสมบัติหน้าตัด C 180×70×20×3 (มุมพับโค้ง)", abs(sec["A"] - 1020.8) < 1 and abs(sec["Zy"] - 56140) < 100,
       f"A {sec['A']:.0f} Zy {sec['Zy']:.0f}")
    _r6 = call("/api/fea/section?spec=" + urllib.parse.quote("box 100x50x3 r4"))
    ok("เหล็กกล่องกำหนดรัศมีมุมเอง (r4): ยังนับเป็นขนาดในสต็อก · คำเรียกบอกรัศมี",
       _r6["stock"] is True and "รัศมี 4" in _r6["label"] and _r6["pieces"][0]["dims"].get("r") == 4.0
       and _r6["A"] > call("/api/fea/section?spec=box%20100x50x3")["A"], _r6.get("label"))
    ok("หน้าตัดมีคำเรียกภาษาไทยและค่าแยกช่อง (ฟอร์มเลือกหน้าตัด)",
       sec["label"] == "C พับมีขอบ 180×70 ขอบ 20 หนา 3 มม." and sec["pieces"][0]["kind"] == "c"
       and sec["pieces"][0]["dims"] == {"h": 180.0, "b": 70.0, "t": 3.0, "lip": 20.0} and sec["stock"] is True, sec.get("label"))
    q = lambda t: call("/api/fea/section?spec=" + urllib.parse.quote(t))
    ok("เหล็กกล่องที่มีในสต็อก = มี · ขนาดที่ไม่มี = บอกว่าไม่มีและบอกเหตุผล",
       q("box 100x50x3")["stock"] is True and q("box 50x100x3@90")["stock"] is True
       and q("box 120x60x3")["stock"] is False and "ไม่มีขนาดนี้" in q("box 120x60x3")["stock_note"])
    ok("ชิ้นพับ: ดูจากความหนาแผ่นที่มี · หน้าตัดประกอบ: ทุกชิ้นต้องมี",
       q("hat 60x80x3")["stock"] is True and q("hat 60x80x2.7")["stock"] is False
       and "2.7" in q("hat 60x80x2.7")["stock_note"]
       and q("box 100x50x3 + box 75x38x3 ^62.5 >44")["stock"] is True
       and q("box 100x50x3 + box 80x40x3 ^62.5")["stock"] is False
       and q("box 100x50x3 + box 75x38x3 ^62.5 >44")["label"].startswith("หน้าตัดประกอบ 2 ชิ้น"))
    ok("ค่าตั้งต้นส่งรายการสต็อกพร้อมคำเรียกภาษาไทย ให้ฟอร์มเลือกได้โดยไม่ต้องพิมพ์รหัส",
       {"sec": "box 100x50x3", "label": "เหล็กกล่อง 100×50 หนา 3 มม."} in d["stock"]["tubes"] and 3.0 in d["stock"]["plates"])
    spec = dict(d["spec"], name="ทดสอบ API ดั้มพ์", mesh=80)
    req = urllib.request.Request(BASE + "/api/fea/run", data=json.dumps({"spec": spec, "save": True}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        fr = json.loads(resp.read())
    ok("วิเคราะห์กระบะดั้มพ์ได้ผลครบทุกกรณี", {c["key"] for c in fr["cases"]} >=
       {"road", "static", "lift", "lift_rear"} and fr["status"] in ("pass", "marginal", "fail"),
       f"{fr.get('status')} {fr.get('seconds')} วินาที")
    ok("มีข้อมูลภาพ 3 มิติและค่าความปลอดภัยต่ำสุด", len(fr["mesh"]["xyz"]) == 3 * fr["model"]["nodes"]
       and fr["min_sf"]["value"] > 0)
    ok("บันทึกแล้วได้เลขรายงาน", bool(fr["id"]) and fr["report_no"].startswith("RRS-FEA-"), fr["report_no"])
    ms = call("/api/fea/models")["models"]
    ok("แบบที่บันทึกอยู่ในทะเบียน", any(m["id"] == fr["id"] and m["status"] == fr["status"] for m in ms))
    rep = call(f"/api/fea/report?id={fr['id']}", raw=True).decode("utf-8")
    ok("รายงานคำนวณมีเลขที่และผลตรวจ", fr["report_no"] in rep and "กรณีโหลด" in rep and "วิศวกรผู้รับรอง" in rep)
    ok("รายงานบอกเทียบเกณฑ์ออกแบบ ร้อยละของจุดคราก และตำแหน่งที่ยุบมากสุด",
       "เทียบเกณฑ์ออกแบบ" in rep and "ของจุดคราก" in rep and "ระยะยุบสูงสุดที่น้ำหนักใช้งาน" in rep)
    pc = next(c for c in fr["cases"] if c["key"] == "point")
    ok("ของหนักชิ้นเดียว: บอกน้ำหนักจอดนิ่ง ขณะวิ่ง และตัวจำกัด", pc["point"]["governs"] in ("defl", "stress")
       and pc["point"]["allow_kg"] <= pc["point"]["allow_static_kg"] + 1e-6
       and "point0" not in fr["mesh"]["cases"], str(pc["point"].get("by")))
    try:
        call("/api/fea/run", "POST", {"spec": {"kind": "dump", "cross": {"sec": "zzz 1x2"}}})
        ok("หน้าตัดผิดต้องตอบ 400 พร้อมข้อความ", False)
    except urllib.error.HTTPError as e:
        ok("หน้าตัดผิดต้องตอบ 400 พร้อมข้อความ", e.code == 400 and "หน้าตัด" in json.loads(e.read())["error"])
    tr = call("/api/fea/run", "POST", {"spec": {"kind": "trailer", "mesh": 120}, "detail": False})
    ok("หางลากตามแบบเดิม: แรงกดลูกบอลติดลบและผลไม่ผ่าน", tr["status"] == "fail" and any(
        c["key"] == "uniform" and c["trailer"]["ball_pct"] < 0 for c in tr["cases"]))
    ok("ผลมีคำตอบภาษาคนและข้อมูลภาพรวมทุกกรณี", {a["key"] for a in fr["answers"]} >= {"load", "defl", "lift"}
       and len(fr["mesh"]["env"]["nu"]) == fr["model"]["nodes"])
    ok("รายงานมีส่วนสรุปสำหรับผู้ใช้งาน", "สรุปสำหรับผู้ใช้งาน" in rep)

    def long_post(path, body):
        rq = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST",
                                    headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(rq, timeout=300) as resp:
            return json.loads(resp.read())

    def bad_post(path, body):
        try:
            long_post(path, body)
            return 200, ""
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read()).get("error", "")

    # ---- ผลบนจอ กับ ฉบับที่บันทึกในทะเบียน ต้องไม่ปนกัน
    ok("บันทึกแล้วผลตรงกับฉบับในทะเบียน", fr["saved"] is True and fr["rev"] == 1 and fr["report_no"].endswith("-R1"))
    ok("ยังไม่ได้กรอกข้อมูลรถ = ยังตรวจไม่ครบ", any(q["key"] == "vehicle" for q in fr["pending"])
       and "ยังตรวจไม่ครบ" in rep and "น้ำหนักลงเพลา" in rep)
    same = long_post("/api/fea/run", {"id": fr["id"], "spec": fr["spec"], "detail": False})
    ok("วิเคราะห์ซ้ำค่าเดิมโดยไม่บันทึก: ยังตรงกับฉบับเดิม", same["saved"] is True and same["report_no"] == fr["report_no"])
    # ---- การ์ดสถานะงาน (2.20): มากับผลทุกครั้ง · ไม่ทำให้ฉบับที่บันทึกไว้กลายเป็นยังไม่บันทึก · สถานะงานเป็นส่วนหนึ่งของฉบับ
    rdy = same.get("ready") or {}
    ok("ผลวิเคราะห์มีการ์ดสถานะงาน: คำตัดสิน รายการ ที่มาของเกณฑ์ และสิ่งที่ไม่ได้ตรวจ",
       rdy.get("state") in ("nodata", "fail", "open", "pass") and isinstance(rdy.get("items"), list) and rdy.get("stage") is None
       and any(i["k"] == "stage" and i["sev"] == "open" for i in rdy["items"]) and rdy["basis"].startswith("ตัดสินด้วย: ")
       and "รอยเชื่อม" in rdy["unchecked"] and len(rdy["criteria"]) >= 5, str(rdy.get("state")))
    ok("แบบตั้งต้นจากเซิร์ฟเวอร์ไม่มีสถานะงาน (โปรแกรมไม่เดาให้)",
       all("stage" not in call(f"/api/fea/defaults?kind={k}")["spec"] for k in ("dump", "flat", "trailer")))
    stg = long_post("/api/fea/run", {"id": fr["id"], "spec": {**fr["spec"], "stage": "built"}, "detail": False})
    ok("ตอบสถานะงานบนงานที่บันทึกแล้ว: ตัวเลขเดิม แต่ต้องบันทึกเป็นฉบับใหม่ (สถานะงานอยู่ในฉบับและรายงาน)",
       stg["saved"] is False and stg["spec"]["stage"] == "built" and stg["ready"]["stage"] == "built"
       and not any(i["k"] == "stage" for i in stg["ready"]["items"]) and stg["status"] == same["status"])
    chg = long_post("/api/fea/run", {"id": fr["id"], "spec": {**fr["spec"], "payload_kg": 900}, "detail": False})
    ok("แก้ค่าแล้วยังไม่บันทึก: บอกว่าไม่ตรงกับฉบับในทะเบียน และเลขที่เป็นของฉบับที่เก็บจริง",
       chg["saved"] is False and chg["id"] == fr["id"] and chg["report_no"] == fr["report_no"], chg["report_no"])
    sv2 = long_post("/api/fea/run", {"id": fr["id"], "spec": {**fr["spec"], "payload_kg": 900, "floor": {**fr["spec"]["floor"], "mat": "S700MC"}},
                                     "save": True, "detail": False})
    ok("บันทึกซ้ำได้ฉบับถัดไป", sv2["saved"] is True and sv2["rev"] == 2 and sv2["report_no"].endswith("-R2"), sv2["report_no"])
    rep2 = call(f"/api/fea/report?id={fr['id']}", raw=True).decode("utf-8")
    ok("เหล็กที่ไม่มีในสต็อกถูกเตือนทั้งในผลและรายงาน", sv2["offstock"] == ["S700MC"] and "ไม่มีในสต็อก" in rep2
       and sv2["report_no"] in rep2, str(sv2["offstock"]))
    mrow = next(m for m in call("/api/fea/models")["models"] if m["id"] == fr["id"])
    ok("ทะเบียนบอกจำนวนข้อที่ยังไม่ได้ตรวจและเหล็กนอกสต็อก", mrow["pending"] >= 1 and mrow["offstock"] == ["S700MC"])
    ok("ค่าตั้งต้นส่งรายการเกรดในสต็อกให้ฟอร์ม", d.get("stock_grades") == ["SS400"])
    code, msg = bad_post("/api/fea/stock", {"plates": [3], "tubes": [], "grades": ["SS400", "เหล็กวิเศษ"]})
    ok("เกรดเหล็กที่ไม่รู้จักถูกปฏิเสธ", code == 400 and "เหล็กวิเศษ" in msg, msg)
    sg = long_post("/api/fea/stock", {"plates": [3], "tubes": ["box 100x50x3"], "grades": ["ss400", "s700mc"]})
    ok("เพิ่มเกรดที่ซื้อได้ในสต็อก แล้วไม่ถูกเตือน", sg["stock"]["grades"] == ["SS400", "S700MC"] and long_post(
        "/api/fea/run", {"id": fr["id"], "spec": sv2["spec"], "detail": False})["offstock"] == [])
    long_post("/api/fea/stock", {"reset": True})
    code, msg = bad_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 100, "L": 2000}, "detail": False})
    ok("ย่อพื้นแล้วตำแหน่งคานขวางเกินพื้น ต้องแจ้ง ไม่คำนวณเงียบ ๆ", code == 400 and "อยู่นอกพื้น" in msg, msg)
    # 2.12 ขั้น 6: สมมติฐานที่ปรับได้ ส่งกลับในผลและในค่าที่บันทึก
    fw = long_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 100, "floor": {"weld": {"pitch": 300}},
                                             "mounts": {"k": 5000}}, "detail": False})
    ok("พื้นเรียบ: การเชื่อมแผ่นพื้นและความแข็งจุดยึดกลับมาในค่าที่ใช้ และมีรายการสมมติฐาน",
       fw["spec"]["floor"]["weld"] == {"pitch": 300} and fw["spec"]["mounts"]["k"] == 5000
       and any("ทุก 300 มม." in a_["t"] for a_ in fw["assumptions"]) and any(c["key"] == "pallet_road" for c in fw["cases"]))
    code, msg = bad_post("/api/fea/run", {"spec": {"kind": "trailer", "mesh": 120, "chassis": {"sec": "channel 150x60x4"}}, "detail": False})
    ok("ข้อมูลแชสซีใช้กับพื้นเรียบเท่านั้น: หางลากต้องแจ้ง", code == 400 and "แชสซี" in msg, msg)
    vok = long_post("/api/fea/run", {"spec": {"kind": "dump", "mesh": 100, "vehicle": {
        "name": "ทดสอบ", "wheelbase": 3270, "body_x0": 1300, "kerb_front": 1300, "kerb_rear": 1000, "gvm": 4500}}, "detail": False})
    ok("กรอกข้อมูลรถครบแล้วไม่ค้างเรื่องน้ำหนักลงเพลา", not any(q["key"] == "vehicle" for q in vok["pending"]))

    # 2.12 ขั้น 7: ทะเบียนผลวัดจริง → เทียบกับโมเดล → ปรับเทียบ → รายงานประทับ "ตรวจเทียบกับการวัดจริง"
    fm = long_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 100, "name": "ทดสอบ API ผลวัด", "mounts": {"x": [27, 783, 1675, 2180]}},
                                    "save": True, "detail": False})
    ml = call(f"/api/fea/measures?id={fm['id']}")
    ok("ผลวัด: แบบใหม่ยังไม่มีผลวัด และส่งรายการชนิด/การอ้างอิงให้ฟอร์ม",
       ml["measures"] == [] and "defl" in ml["types"] and "bay" in ml["refs"] and "mounts_k" in ml["params"])
    pts = [{"name": f"M{i}", "x": x, "y": y, "ref": "mount", "values": [v]}
           for i, (x, y, v) in enumerate([(27, -590, 0.05), (783, -590, 0.6), (1675, 590, 0.6), (2180, 590, 0.3)])]
    rec = {"type": "defl", "date": "2026-12-01", "serial_no": "F-API-1", "instrument": "ไดอัลเกจ 0.01", "cal_cert": "C-77",
           "operator": "ทดสอบ", "support": "rest", "load_desc": "พาเลท 2 ใบ", "steps": [100],
           "loads": [{"kg": 1000, "x": 800, "y": 0, "a": 1200, "b": 1000}, {"kg": 1000, "x": 1900, "y": 0, "a": 1200, "b": 1000}],
           "points": pts}
    code, msg = bad_post("/api/fea/measure", {"model_id": fm["id"], "rec": {**rec, "date": "1/12/2026"}})
    ok("ผลวัด: วันที่ผิดรูปแบบถูกปฏิเสธเป็นภาษาไทย", code == 400 and "วันที่" in msg, msg)
    sm = long_post("/api/fea/measure", {"model_id": fm["id"], "rec": rec})
    ok("ผลวัด: บันทึกแล้วได้เลขที่ RRS-M-…", sm["measure"]["no"].startswith("RRS-M-") and sm["measure"]["serial_no"] == "F-API-1")
    cmp_ = long_post("/api/fea/measure/compare", {"id": sm["measure"]["id"]})
    ok("ผลวัด: เทียบกับฉบับในทะเบียนได้ตารางครบทุกจุด และเก็บผลไว้",
       len(cmp_["rows"]) == 4 and cmp_["from_saved"] and cmp_["model_rev"] == fm["rev"] and "mounts_k" in cmp_["params"]
       and call(f"/api/fea/measures?id={fm['id']}")["measures"][0]["result"]["status"] == cmp_["status"], cmp_["status"])
    rep_m = call(f"/api/fea/report?id={fm['id']}", raw=True).decode("utf-8")
    ok("รายงาน: ประทับ \"ตรวจเทียบกับการวัดจริง เลขที่ … วันที่ …\" และมีตารางผลวัด",
       f"ตรวจเทียบกับการวัดจริง เลขที่ {sm['measure']['no']}" in rep_m and "ผลวัดจริงเทียบกับโมเดล" in rep_m)
    # รุ่น 2.16: งานคำนวณของหน้าวิเคราะห์รันเบื้องหลังพร้อมร้อยละ ให้หน้าต่างสถานะแสดงระหว่างรอ
    def job_wait(path, body):
        jb = long_post(path, {**body, "job": True})
        seen, st_ = [], {"done": False}
        for _ in range(6000):
            st_ = call(f"/api/fea/job?id={jb['job']}")
            seen.append(st_["progress"])
            if st_["done"]:
                break
            time.sleep(0.05)
        return jb["job"], st_, seen

    def steady(seen):
        pcs = [float(p.get("pct") or 0) for p in seen]
        return (all(b >= a - 1e-9 for a, b in zip(pcs, pcs[1:])) and min(pcs) >= 0 and max(pcs) <= 100
                and all(p.get("text") for p in seen)
                and all(float(p.get("to", p.get("pct") or 0)) >= float(p.get("pct") or 0) - 1e-9 for p in seen))

    _jm, jc, seen_c = job_wait("/api/fea/measure/compare", {"id": sm["measure"]["id"]})
    ok("หน้าต่างสถานะ: เทียบผลวัดแบบงานเบื้องหลังได้ผลเดียวกัน ร้อยละไม่ถอยหลัง",
       jc["done"] and not jc["error"] and jc["result"]["status"] == cmp_["status"] and len(jc["result"]["rows"]) == len(cmp_["rows"])
       and steady(seen_c) and float(seen_c[-1].get("pct") or 0) >= 90, str([p.get("pct") for p in seen_c][-4:]))
    cal = long_post("/api/fea/measure/calibrate", {"id": sm["measure"]["id"], "param": "mounts_k"})
    _jm, jk, seen_k = job_wait("/api/fea/measure/calibrate", {"id": sm["measure"]["id"], "param": "mounts_k"})
    _k0 = float(cal["spec"]["mounts"]["k"] or 0)
    ok("หน้าต่างสถานะ: ปรับเทียบจากผลวัดแบบงานเบื้องหลังได้ค่าเดียวกัน บอกรอบที่คำนวณ",
       jk["done"] and not jk["error"] and jk["result"]["ok"] == cal["ok"]
       and abs(float(jk["result"]["spec"]["mounts"]["k"] or 0) - _k0) <= 1e-6 * max(1.0, _k0)
       and steady(seen_k), str(sorted({p.get("text") for p in seen_k})[:3]))
    ok("ปรับเทียบความแข็งจุดยึดจากผลวัด: ได้ค่าในช่วง และที่มาเป็นเลขที่ผลวัด",
       cal["ok"] and 200 <= (cal["spec"]["mounts"]["k"] or 2e5) <= 2e5 and cal["spec"]["calib"]["mounts_k"]["no"] == sm["measure"]["no"]
       and "materials" not in cal["spec"], cal.get("value") or cal.get("msg"))
    fc = long_post("/api/fea/run", {"id": fm["id"], "spec": cal["spec"], "save": True, "detail": False})
    ok("บันทึกแบบที่ปรับเทียบแล้ว: ผลบอก \"ปรับเทียบแล้ว\" และผลวัดเดิมต้องเทียบใหม่กับฉบับนี้",
       fc["rev"] == 2 and any(c_["k"] == "mounts_k" and c_["done"] for c_ in fc["calib"])
       and "ตรวจเทียบกับการวัดจริง" not in call(f"/api/fea/report?id={fm['id']}", raw=True).decode("utf-8"))
    fy = long_post("/api/fea/fy", {"spec": fc["spec"]})
    ok("ตรวจกำลังครากกับใบเซอร์: ทุกชิ้นส่วนมีค่าที่ใช้คำนวณ (ข้อมูลประกอบ ไม่เปลี่ยนค่า)",
       fy["rows"] and all(r_["fy_used"] > 0 and r_["status"] in ("none", "pass", "fail") for r_ in fy["rows"]))
    call(f"/api/fea/measure?id={sm['measure']['id']}", "DELETE")
    ok("ลบผลวัดได้", call(f"/api/fea/measures?id={fm['id']}")["measures"] == [])
    # 2.12 ตรวจทาน: Strain gauge แผ่นพื้น (ค่า numpy) เทียบผ่าน API ได้ — เดิมตอบ 400 "ค่าที่กรอกไม่ถูกต้อง"
    rs = {**rec, "type": "strain", "points": [{"name": "F1", "member": "floor", "x": 1580, "y": 468, "face": "top", "values": [80]},
                                              {"name": "S1", "type": "defl", "ref": "bay", "x": 1580, "y": 468, "values": [6]}]}
    ss = long_post("/api/fea/measure", {"model_id": fm["id"], "rec": rs})
    cs = long_post("/api/fea/measure/compare", {"id": ss["measure"]["id"]})
    saved_r = call(f"/api/fea/measures?id={fm['id']}")["measures"][0]["result"]
    ok("ผลวัด Strain gauge แผ่นพื้น: เทียบและเก็บผลได้ (ไม่ล่ม) คลาดในช่วงที่คาด = 0",
       len(cs["rows"]) == 2 and saved_r and saved_r["rows"][1]["inside"] in (True, False)
       and all(r_["err_pct"] == 0.0 for r_ in cs["rows"] if r_.get("inside")), str([(r_["name"], r_["status"]) for r_ in cs["rows"]]))
    code, msg = bad_post("/api/fea/measure", {"model_id": fm["id"], "rec": "abc"})
    ok("ผลวัดที่ไม่ใช่ชุดข้อมูล: 400 ข้อความไทย (เดิม 500)", code == 400 and "ผลวัด" in msg, msg)
    code, msg = bad_post("/api/fea/measure", {"model_id": fr["id"], "id": ss["measure"]["id"], "rec": rs})
    ok("แก้ผลวัดของแบบอื่นไม่ได้ (เดิมตอบเหมือนบันทึกแล้ว)", code == 400 and "แบบอื่น" in msg, msg)
    try:
        call("/api/fea/measures?id=abc")
        code, msg = 200, ""
    except urllib.error.HTTPError as e:
        code, msg = e.code, json.loads(e.read()).get("error", "")
    ok("เลขที่แบบไม่ใช่ตัวเลข: ข้อความไทย (เดิม invalid literal for int())", code == 400 and "ตัวเลข" in msg, msg)
    sd = long_post("/api/fea/measure", {"model_id": fm["id"], "rec": {**rs, "date": 20261201}})
    ok("วันที่ 20261201 เก็บเป็น 2026-12-01", sd["measure"]["date"] == "2026-12-01", sd["measure"]["date"])
    for m_ in call(f"/api/fea/measures?id={fm['id']}")["measures"]:
        call(f"/api/fea/measure?id={m_['id']}", "DELETE")

    # 2.13 ขั้น 3: รูปถ่ายประกอบผลวัด — เพิ่ม ดู คำอธิบาย ลบ ขนาด ชนิดไฟล์ ความเป็นเจ้าของ รายงาน และไฟล์สำรอง
    print("\n[2.13-3] รูปถ่ายประกอบผลวัด")
    import base64 as _b64
    import http.client as _hc
    import io as _io
    import struct as _st
    import zipfile as _zf
    import zlib as _zl

    def _png(w, h):
        rows = b"".join(b"\x00" + b"".join(bytes([(x * 7) % 256, (y * 5) % 256, 90]) for x in range(w)) for y in range(h))
        ch = lambda t, d: _st.pack(">I", len(d)) + t + d + _st.pack(">I", _zl.crc32(t + d) & 0xFFFFFFFF)
        return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", _st.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + ch(b"IDAT", _zl.compress(rows)) + ch(b"IEND", b""))

    # ส่วนหัว JPEG พอให้ตรวจชนิดและขนาดได้ (โปรแกรมไม่ถอดรหัสรูป)
    _jpg = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            b"\xff\xc0\x00\x11\x08\x03\x00\x04\x00\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01\xff\xd9")
    _du = lambda b_, m_="image/png": f"data:{m_};base64," + _b64.b64encode(b_).decode()
    _dd = Path(call("/api/app")["data_dir"]) / "measure_photos"

    def photo_add(mid_, meas_, data, **kw):
        return bad_post("/api/fea/measure/photo", {"model_id": mid_, "id": meas_, "data": data, **kw})

    def raw_get(path):
        try:
            with urllib.request.urlopen(BASE + path, timeout=20) as r_:
                return r_.status, r_.read(), r_.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            return e.code, e.read(), ""

    pm = long_post("/api/fea/measure", {"model_id": fm["id"], "rec": {**rs, "serial_no": "F-PHOTO"}})["measure"]
    ok("ผลวัดใหม่ยังไม่มีรูป", pm["photos"] == [], str(pm["photos"]))
    img = _png(64, 48)
    r_ = long_post("/api/fea/measure/photo", {"model_id": fm["id"], "id": pm["id"], "name": "C:\\รูป\\IMG_0001.png",
                                              "caption": "  จุด F1   เกจ  ", "data": _du(img), "thumb": _du(_png(16, 12))})
    ph = r_["photo"]
    ok("เพิ่มรูป PNG: ชื่อไฟล์สุ่มใหม่ ขนาดอ่านจากไฟล์ คำอธิบายตัดช่องว่าง เก็บชื่อเดิมเฉพาะชื่อไฟล์",
       ph["f"].endswith(".png") and ph["t"] and (ph["w"], ph["h"]) == (64, 48) and ph["caption"] == "จุด F1 เกจ"
       and "IMG_0001" in ph["name"] and "\\" not in ph["name"] and "IMG" not in ph["f"], str(ph))
    ok("ไฟล์รูปอยู่ในโฟลเดอร์ข้อมูล measure_photos/<เลขที่ผลวัด>", (_dd / str(pm["id"]) / ph["f"]).is_file()
       and (_dd / str(pm["id"]) / ph["t"]).is_file())
    q_ = f"model={fm['id']}&id={pm['id']}&f={ph['f']}"
    code, body_, ct = raw_get(f"/api/fea/measure/photo?{q_}")
    ok("ดูรูปเต็มได้ ไฟล์ตรงกับที่ส่ง ชนิด image/png", code == 200 and body_ == img and ct == "image/png", f"{code} {ct}")
    code, body_, ct = raw_get(f"/api/fea/measure/photo?{q_}&thumb=1")
    ok("ดูภาพย่อได้ (เล็กกว่ารูปเต็ม)", code == 200 and 0 < len(body_) < len(img), f"{code} {len(body_)}")
    lj = long_post("/api/fea/measure/photo", {"model_id": fm["id"], "id": pm["id"], "data": _du(_jpg, "image/jpeg")})["photo"]
    ok("เพิ่มรูป JPEG ไม่มีภาพย่อได้ ขนาดอ่านจากส่วนหัว 1024×768", lj["f"].endswith(".jpg") and lj["t"] is None
       and (lj["w"], lj["h"]) == (1024, 768), str(lj))
    code, body_, ct = raw_get(f"/api/fea/measure/photo?model={fm['id']}&id={pm['id']}&f={lj['f']}&thumb=1")
    ok("ไม่มีภาพย่อ: ส่งรูปเต็มแทน", code == 200 and body_ == _jpg and ct == "image/jpeg", f"{code} {ct}")
    lst = call(f"/api/fea/measure/photos?model={fm['id']}&id={pm['id']}")
    ok("รายการรูปของผลวัด: 2 รูป เรียงตามที่เพิ่ม และบอกขีดจำกัด", [x["f"] for x in lst["photos"]] == [ph["f"], lj["f"]]
       and lst["max_mb"] == 15 and lst["max_n"] >= 20, str(lst)[:200])
    ok("รายการผลวัดส่งรูปมาด้วย", [x["f"] for x in next(m_ for m_ in call(f"/api/fea/measures?id={fm['id']}")["measures"]
                                                       if m_["id"] == pm["id"])["photos"]] == [ph["f"], lj["f"]])
    rq = urllib.request.Request(BASE + "/api/fea/measure/photo", method="PATCH", headers={"Content-Type": "application/json"},
                                data=json.dumps({"model_id": fm["id"], "id": pm["id"], "f": ph["f"], "caption": "ใบชั่ง 1234"}).encode())
    with urllib.request.urlopen(rq, timeout=20) as r2:
        cp_ = json.loads(r2.read())
    ok("แก้คำอธิบายรูปได้", cp_["photo"]["caption"] == "ใบชั่ง 1234" and cp_["photos"][1]["f"] == lj["f"], str(cp_["photo"]))
    # ชนิดไฟล์ที่ไม่รับ ขนาด และความเป็นเจ้าของ
    code, msg = photo_add(fm["id"], pm["id"], _du(b"\x00\x00\x00\x18ftypheic" + b"0" * 64, "image/heic"))
    ok("HEIC ถูกปฏิเสธพร้อมวิธีแก้เป็นภาษาไทย", code == 400 and "HEIC" in msg and "JPEG" in msg, msg)
    code, msg = photo_add(fm["id"], pm["id"], _du(b"GIF89a" + b"0" * 64, "image/gif"))
    ok("GIF ถูกปฏิเสธ: รับเฉพาะ JPEG/PNG/WebP", code == 400 and "JPEG" in msg, msg)
    code, msg = photo_add(fm["id"], pm["id"], _du(b"%PDF-1.4 not an image", "image/png"))
    ok("ไฟล์ที่ไม่ใช่รูป (บอกชนิดผิด) ถูกปฏิเสธจากเนื้อไฟล์", code == 400 and "ไม่ใช่รูป" in msg, msg)
    code, msg = photo_add(fm["id"], pm["id"], "")
    ok("ไม่ได้ส่งรูป: ข้อความไทย", code == 400 and "รูป" in msg, msg)
    code, msg = photo_add(fm["id"], pm["id"], _du(_jpg[:-2] + b"\x00" * (15 * 1024 * 1024 + 10), "image/jpeg"))
    ok("รูปใหญ่เกิน 15 MB ถูกปฏิเสธ", code == 400 and "15 MB" in msg, msg)
    cn = _hc.HTTPConnection("127.0.0.1", int(BASE.rsplit(":", 1)[1]), timeout=20)
    try:
        cn.putrequest("POST", "/api/fea/measure/photo")
        cn.putheader("Content-Type", "application/json")
        cn.putheader("Content-Length", str(40 * 1024 * 1024))
        cn.endheaders()
        rr = cn.getresponse()
        big = (rr.status, json.loads(rr.read()).get("error", ""))
    except OSError as e:
        big = (0, str(e))
    finally:
        cn.close()
    ok("คำขอใหญ่เกินขีดจำกัด: 413 ก่อนรับข้อมูล", big[0] == 413 and "15 MB" in big[1], str(big))
    other = long_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 120, "name": "ทดสอบ API รูปแบบอื่น"}, "save": True, "detail": False})
    code, msg = photo_add(other["id"], pm["id"], _du(img))
    ok("เพิ่มรูปให้ผลวัดของแบบอื่นไม่ได้", code == 400 and "แบบอื่น" in msg, msg)
    code, body_, _ = raw_get(f"/api/fea/measure/photo?model={other['id']}&id={pm['id']}&f={ph['f']}")
    ok("ดูรูปผ่านแบบอื่นไม่ได้", code == 404 and "แบบอื่น" in json.loads(body_)["error"], body_[:120].decode("utf-8", "replace"))
    code, body_, _ = raw_get(f"/api/fea/measure/photo?model={fm['id']}&id={pm['id']}&f=../../rrs.db")
    ok("ชื่อไฟล์ที่ไม่อยู่ในรายการ (ชี้ออกนอกโฟลเดอร์) ไม่ถูกส่ง", code == 404 and b"SQLite" not in body_)
    code, msg = photo_add(fm["id"], 0, _du(img))
    ok("ผลวัดที่ยังไม่บันทึก: บอกให้บันทึกก่อน", code == 400 and "บันทึกผลวัดก่อน" in msg, msg)
    code, msg = bad_post("/api/fea/measure/photo", {"model_id": fm["id"], "id": "abc", "data": _du(img)})
    ok("เลขที่ผลวัดไม่ใช่ตัวเลข: ข้อความไทย", code == 400 and "ตัวเลข" in msg, msg)
    tp = urllib.request.Request(BASE + "/api/fea/measure/photo", method="POST", headers={"Content-Type": "text/plain"},
                                data=json.dumps({"model_id": fm["id"], "id": pm["id"], "data": _du(img)}).encode())
    try:
        urllib.request.urlopen(tp, timeout=20).read()
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    ok("เพิ่มรูปต้องส่งแบบ JSON (กันเว็บอื่นส่งฟอร์มมา)", code == 415, str(code))
    ok("หลังถูกปฏิเสธทุกแบบ ยังมีรูปครบ 2 รูป", len(call(f"/api/fea/measure/photos?model={fm['id']}&id={pm['id']}")["photos"]) == 2)
    # แก้ผลวัดแล้วรูปเดิมยังอยู่ (ฟอร์มไม่ส่งรูป หรือส่งรายการเก่ามาก็ไม่ทับ)
    ed = long_post("/api/fea/measure", {"model_id": fm["id"], "id": pm["id"], "rec": {**rs, "serial_no": "F-PHOTO-2", "photos": ["x"]}})
    ok("แก้ผลวัดแล้วรูปเดิมยังอยู่", ed["measure"]["serial_no"] == "F-PHOTO-2"
       and [x["f"] for x in ed["measure"]["photos"]] == [ph["f"], lj["f"]], str(ed["measure"]["photos"])[:160])
    # รายงาน: ภาพย่อฝังในหน้าพร้อมคำอธิบาย
    long_post("/api/fea/measure/compare", {"id": pm["id"]})
    rep_p = call(f"/api/fea/report?id={fm['id']}", raw=True).decode("utf-8")
    ok("รายงาน: พิมพ์รูปถ่ายประกอบผลวัดพร้อมคำอธิบาย (ฝังในหน้า)", f"รูปถ่ายประกอบผลวัด {pm['no']}" in rep_p
       and "ใบชั่ง 1234" in rep_p and "data:image/png;base64," in rep_p and "data:image/jpeg;base64," in rep_p
       and "/api/fea/measure/photo" not in rep_p)
    # รูปใหญ่เกิน 2 MB ที่ไม่มีภาพย่อ (เบราว์เซอร์ย่อไม่ได้): รายงานบอกว่าใหญ่เกินจะพิมพ์ ไม่ใช่ "ไม่พบไฟล์รูป"
    pm3 = long_post("/api/fea/measure", {"model_id": fm["id"], "rec": {**rs, "serial_no": "F-BIG"}})["measure"]
    _rows = b"".join(b"\x00" + bytes(range(256)) * 11 + bytes((y_ * 13 + k_) % 256 for k_ in range(184)) for y_ in range(800))
    _chk = lambda t, d: _st.pack(">I", len(d)) + t + d + _st.pack(">I", _zl.crc32(t + d) & 0xFFFFFFFF)
    _big = (b"\x89PNG\r\n\x1a\n" + _chk(b"IHDR", _st.pack(">IIBBBBB", 1000, 800, 8, 2, 0, 0, 0))
            + _chk(b"IDAT", _zl.compress(_rows, 0)) + _chk(b"IEND", b""))
    bp = long_post("/api/fea/measure/photo", {"model_id": fm["id"], "id": pm3["id"], "caption": "BIGPHOTO", "data": _du(_big)})["photo"]
    long_post("/api/fea/measure/compare", {"id": pm3["id"]})
    rep_b = call(f"/api/fea/report?id={fm['id']}", raw=True).decode("utf-8")
    _fig = rep_b[rep_b.rfind("<figure", 0, rep_b.index("BIGPHOTO")):rep_b.index("BIGPHOTO")]
    ok("รายงาน: รูปเกิน 2 MB ไม่มีภาพย่อ บอกว่าใหญ่เกินจะพิมพ์ (ไม่ใช่ไม่พบไฟล์)", len(_big) > 2 * 1024 * 1024 and not bp.get("t")
       and "รูปใหญ่เกินกว่าจะพิมพ์ในรายงาน" in _fig and "ไม่พบไฟล์รูป" not in _fig, _fig[:160])
    call(f"/api/fea/measure?id={pm3['id']}", "DELETE")
    # ไฟล์สำรองฉบับเต็มมีรูป
    zb = call("/api/backup", raw=True)
    zn = _zf.ZipFile(_io.BytesIO(zb)).namelist()
    ok("ไฟล์สำรองข้อมูลมีรูปถ่ายผลวัด", f"measure_photos/{pm['id']}/{ph['f']}" in zn and f"measure_photos/{pm['id']}/{ph['t']}" in zn
       and f"measure_photos/{pm['id']}/{lj['f']}" in zn, str([n for n in zn if "photo" in n]))
    # ลบรูป · ลบผลวัด · ลบแบบ = ไฟล์ถูกลบด้วย
    rq = urllib.request.Request(f"{BASE}/api/fea/measure/photo?model={fm['id']}&id={pm['id']}&f={ph['f']}", method="DELETE")
    with urllib.request.urlopen(rq, timeout=20) as r2:
        dl = json.loads(r2.read())
    ok("ลบรูปได้ ไฟล์และภาพย่อถูกลบ รูปอื่นยังอยู่", [x["f"] for x in dl["photos"]] == [lj["f"]]
       and not (_dd / str(pm["id"]) / ph["f"]).exists() and not (_dd / str(pm["id"]) / ph["t"]).exists()
       and (_dd / str(pm["id"]) / lj["f"]).is_file())
    code, _b, _c = raw_get(f"/api/fea/measure/photo?{q_}")
    ok("รูปที่ลบแล้วดูไม่ได้", code == 404, str(code))
    call(f"/api/fea/measure?id={pm['id']}", "DELETE")
    ok("ลบผลวัดแล้วโฟลเดอร์รูปถูกลบ", not (_dd / str(pm["id"])).exists())
    pm2 = long_post("/api/fea/measure", {"model_id": other["id"], "rec": rs})["measure"]
    long_post("/api/fea/measure/photo", {"model_id": other["id"], "id": pm2["id"], "data": _du(img)})
    urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/fea/model?id={other['id']}", method="DELETE"), timeout=10).read()
    ok("ลบแบบแล้วรูปของผลวัดในแบบนั้นถูกลบ", not (_dd / str(pm2["id"])).exists())
    from rrs_cae import photos as _ph
    ok("ผลวัดรุ่นก่อนที่เก็บรูปเป็นข้อความ: แสดงเป็นคำอธิบายที่ไม่มีไฟล์ ไม่ล่ม",
       _ph.norm(["P1 เกจ", {"caption": "x"}, None, ""]) == [{"f": None, "caption": "P1 เกจ"}, {"f": None, "caption": "x"}])

    cp = long_post("/api/fea/capacity", {"spec": {"kind": "dump", "mesh": 100}})
    ok("หาน้ำหนักบรรทุกสูงสุดได้", cp["payload_max"] > 1800 and cp["governed"], f'{cp["payload_max"]} กก.')
    ok("บรรทุกสูงสุด: คำนวณยืนยันที่ค่านั้นแล้วผ่าน (บอกผ่านได้เฉพาะเมื่อยืนยันแล้ว)",
       cp["status_at_max"] in ("pass", "marginal") and cp["confirm_fails"] == [] and "payload_min" in cp, cp.get("status_at_max"))
    cf = long_post("/api/fea/capacity", {"spec": {"kind": "flat", "mesh": 100}})
    ok("บรรทุกสูงสุด พื้นเรียบ: ชื่อกรณีที่จำกัดไม่มีน้ำหนักตามพิกัด (เดิม \"ใบละ 1,000 กก.\" ข้างน้ำหนักที่หาได้)",
       not cf["governed"] or "กก." not in cf["governed"]["case"], str(cf.get("governed")))
    ct = long_post("/api/fea/capacity", {"spec": {"kind": "trailer"}})
    ok("บรรทุกสูงสุด หางลากแบบเดิม: 0 กก. ติดแรงกดลูกบอล (เดิมบอก 590 กก. ทุกรายการผ่าน)",
       ct["payload_max"] == 0 and "ลูกบอล" in ct["governed"]["what"] and ct["status_at_max"] == "fail", str(ct["governed"]))
    weak = {"kind": "dump", "mesh": 100, "payload_kg": 3000, "floor": {"t": 2.0}, "rails": {"sec": "box 75x45x2.3"}}
    av = long_post("/api/fea/advise", {"spec": weak, "wait": True})
    ok("ผู้ช่วยแก้แบบคืนรายการเปลี่ยนและสเปกใหม่", av["after"]["status"] != "fail" and av["changes"]
       and "materials" not in av["spec"], str([c["part"] for c in av["changes"]]))
    ok("ผู้ช่วย: ผลมีคีย์ proposal เสมอ — แบบที่แก้แล้วผ่านครบไม่มีข้อเสนอทางเลือก (null)", "proposal" in av and av["proposal"] is None)
    pp = long_post("/api/fea/proposal", {"spec": {"kind": "flat", "mesh": 150}})
    ok("ข้อเสนอทางเลือกของแบบบนจอ (ปุ่มแยก): คืนทางเลือกและพิกัดเดิม · แบบที่ผ่านทุกข้อคืน proposal เป็น null",
       pp["proposal"] and pp["proposal"]["design"] == "แบบปัจจุบัน" and len(pp["proposal"]["options"]) == 1
       and abs(pp["rated"] - pp["proposal"]["rated"]) < 1e-6
       and long_post("/api/fea/proposal", {"spec": av["spec"]})["proposal"] is None, str(pp["proposal"] and pp["proposal"]["options"][0]["payload"]))
    ok("ข้อเสนอทางเลือก: น้ำหนักบรรทุกพิกัด 0 ต้องแจ้งให้กรอกก่อน (ไม่คิดจากค่าที่ผู้ใช้ไม่ได้กรอก)",
       (lambda c: c[0] == 400 and "น้ำหนักบรรทุกพิกัดมากกว่า 0" in c[1])(bad_post("/api/fea/proposal", {"spec": {"kind": "flat", "mesh": 150, "payload_kg": 0}})))
    _jp, pw, seen_p = job_wait("/api/fea/proposal", {"spec": {"kind": "flat", "mesh": 150}})
    ok("ข้อเสนอทางเลือกแบบงานเบื้องหลัง: มีร้อยละความคืบหน้าไม่ถอยหลัง ผลเท่ากับแบบตอบทันที",
       pw["done"] and not pw["error"] and steady(seen_p)
       and abs(pw["result"]["proposal"]["options"][0]["payload"] - pp["proposal"]["options"][0]["payload"]) < 1e-6, str(len(seen_p)))
    jb = long_post("/api/fea/advise", {"spec": weak, "mode": "retrofit"})
    st = {"done": False}
    for _ in range(600):
        st = call(f"/api/fea/job?id={jb['job']}")
        if st["done"]:
            break
        time.sleep(0.25)
    ok("ผู้ช่วยแก้แบบรันเบื้องหลังและถามความคืบหน้าได้", st["done"] and not st["error"]
       and st["result"]["mode"] == "retrofit" and st["result"]["after"]["status"] != "fail"
       and st["progress"]["runs"] >= 2, str(st.get("error")))
    tsp = {"kind": "trailer", "mesh": 120}
    sync = long_post("/api/fea/run", {"spec": tsp})
    jid, jr, seen_r = job_wait("/api/fea/run", {"spec": tsp})
    ok("หน้าต่างสถานะ: วิเคราะห์แบบงานเบื้องหลังได้ผลเดียวกับแบบรอคำตอบ (รวมภาพ Mesh และคำตอบภาษาคน)",
       jr["done"] and not jr["error"] and jr["result"]["status"] == sync["status"] and "mesh" in jr["result"] and jr["result"]["answers"]
       and abs(jr["result"]["worst"]["util"] - sync["worst"]["util"]) <= 1e-9 * max(1.0, sync["worst"]["util"])
       and len(jr["result"]["cases"]) == len(sync["cases"]), str(jr.get("error")))
    ok("หน้าต่างสถานะ: ร้อยละไม่ถอยหลัง อยู่ใน 0–100 จบเกิน 95 % และมีข้อความขั้นตอนทุกครั้ง",
       steady(seen_r) and float(seen_r[-1].get("pct") or 0) >= 95, str([(p.get("pct"), p.get("text")) for p in seen_r][-2:]))
    try:
        call(f"/api/fea/job?id={jid}")
        gone = False
    except urllib.error.HTTPError as e:
        gone = e.code == 404
    ok("หน้าต่างสถานะ: ส่งผลวิเคราะห์ให้หน้าจอแล้วไม่เก็บค้างในหน่วยความจำ", gone)
    _j, jb_, _s = job_wait("/api/fea/run", {"spec": {"kind": "trailer", "mesh": 120, "floor": {"t": 0.1}}})
    ok("หน้าต่างสถานะ: ค่าผิดในงานเบื้องหลังคืนข้อความภาษาไทย งานไม่ค้าง",
       jb_["done"] and jb_["result"] is None and "ความหนา" in (jb_["error"] or ""), str(jb_.get("error")))
    cap_s = long_post("/api/fea/capacity", {"spec": tsp})
    _j, jcap, seen_cap = job_wait("/api/fea/capacity", {"spec": tsp})
    ok("หน้าต่างสถานะ: หาน้ำหนักบรรทุกสูงสุดแบบงานเบื้องหลังได้คำตอบเดียวกัน บอกรอบและน้ำหนักที่ลอง",
       jcap["done"] and not jcap["error"]
       and abs(jcap["result"]["payload_max"] - cap_s["payload_max"]) <= 1e-6 * max(1.0, cap_s["payload_max"])
       and steady(seen_cap) and (len(seen_cap) < 3 or any("รอบที่" in p["text"] for p in seen_cap)), str(seen_cap[-1]))
    sk = call("/api/fea/stock")
    ok("อ่านรายการสต็อกเหล็กได้", 3.0 in sk["stock"]["plates"] and "box 100x50x3" in sk["stock"]["tubes"]
       and sk["stock"]["grades"] == ["SS400"])
    sv = long_post("/api/fea/stock", {"plates": ["3", "4.5"], "tubes": ["box 60x60x3"], "brake_len": 2000})
    ok("บันทึกรายการสต็อกเหล็กได้", sv["saved"] and sv["stock"]["plates"] == [3.0, 4.5]
       and sv["stock"]["tubes"] == ["box 60x60x3"] and sv["stock"]["brake_len"] == 2000)
    try:
        long_post("/api/fea/stock", {"plates": [3], "tubes": ["กล่องอะไรสักอย่าง"]})
        ok("ขนาดเหล็กที่อ่านไม่ออกต้องถูกปฏิเสธ", False)
    except urllib.error.HTTPError as e:
        ok("ขนาดเหล็กที่อ่านไม่ออกต้องถูกปฏิเสธ", e.code == 400)
    a2 = long_post("/api/fea/advise", {"spec": weak, "wait": True})
    ok("ผู้ช่วยใช้รายการสต็อกที่บันทึกไว้", a2["stock"]["tubes"] == ["box 60x60x3"]
       and "100x50" not in str([c.get("sec") for c in a2["changes"]]).replace("100x50x3.2", ""),
       str([c.get("sec") for c in a2["changes"]]))
    rs = long_post("/api/fea/stock", {"reset": True})
    ok("คืนค่ารายการสต็อกเป็นค่าตั้งต้นได้", not rs["saved"] and "box 100x50x3" in rs["stock"]["tubes"])
    # นำเข้าไฟล์แบบ STEP จาก ZW3D
    from rrs_cae.tests import stepgen

    def cad_upload(name, data):
        rq = urllib.request.Request(f"{BASE}/api/fea/import?name={urllib.parse.quote(name)}", data=data, method="POST",
                                    headers={"Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(rq, timeout=120) as resp:
            return json.loads(resp.read())

    jb = cad_upload("กระบะทดสอบ.stp", stepgen.flat_tray())
    st = {"done": False}
    for _ in range(600):
        st = call(f"/api/fea/job?id={jb['job']}")
        if st["done"]:
            break
        time.sleep(0.2)
    im = st.get("result") or {}
    ok("นำเข้าไฟล์ STEP แล้วได้ค่าโครงสร้างพร้อมใช้", st["done"] and not st["error"] and im["spec"]["kind"] == "flat"
       and im["spec"]["cross"]["x"] == stepgen.SPEC["cross_x"] and im["spec"]["rails"]["sec"] == "box 100x50x3"
       and im["spec"]["name"].startswith("กระบะทดสอบ") and im["info"]["solids"] == 18, str(st.get("error")))
    ok("ผลนำเข้ามีตารางชิ้นส่วนและรายการให้ตรวจ", {g["role"] for g in im["groups"]} >= {"floor", "cross", "rail", "mount"}
       and im["warnings"] and im["others"])
    ag = long_post("/api/fea/import/again", {"token": im["token"], "kind": "flat", "flip": True})
    ok("สลับหน้า-ท้ายได้โดยไม่ต้องส่งไฟล์ซ้ำ", ag["info"]["flip"] and ag["spec"]["cross"]["x"][0] == 450
       and ag["file"] == "กระบะทดสอบ.stp")
    fi = long_post("/api/fea/run", {"spec": {**im["spec"], "mesh": 100}})
    ok("แบบที่นำเข้าบอกค่าที่ไม่ได้อ่านจากแบบ และผลขึ้นว่ายังตรวจไม่ครบ", any("payload_kg" in x["p"] for x in im["spec"]["assumed"])
       and sum(q["key"] == "assumed" for q in fi["pending"]) == len(im["spec"]["assumed"]), str(len(im["spec"]["assumed"])))
    cf = long_post("/api/fea/run", {"spec": {**im["spec"], "mesh": 100, "assumed": []}, "detail": False})
    ok("ยืนยันค่าตั้งต้นครบแล้วไม่ค้าง", not any(q["key"] == "assumed" for q in cf["pending"]))
    ok("วิเคราะห์ค่าที่นำเข้าได้", fi["status"] in ("pass", "marginal", "fail") and fi["model"]["nodes"] > 300, fi["status"])
    # ภาพ 3 มิติจากรูปทรงจริงในไฟล์ที่นำเข้า
    cd = im["spec"].get("cad") or {}
    cm = call(f"/api/fea/cad?id={cd.get('id')}")
    ok("ผลนำเข้าแนบภาพแบบจากไฟล์ และเรียกดูได้", cd.get("file") == "กระบะทดสอบ.stp" and cd["solids"] == 18
       and cm["pieces"] == cd["pieces"] == len(cm["ps"]) and cm["id"] == cd["id"] and "mesh" not in im, str(cd))
    ok("สลับหน้า-ท้ายได้ภาพแบบอีกชุด", ag["spec"]["cad"]["id"] != cd["id"]
       and call(f"/api/fea/cad?id={ag['spec']['cad']['id']}")["pieces"] == cd["pieces"])
    ok("วิเคราะห์ค่าที่นำเข้า: ภาพแบบยังตรงกับที่คำนวณ", fi.get("cad_changed") is False and fi["spec"]["cad"]["id"] == cd["id"])
    f2 = long_post("/api/fea/run", {"spec": {**im["spec"], "mesh": 100, "L": float(im["spec"]["L"]), "payload": {"kg": 1500}}})
    ok("เปลี่ยนน้ำหนักบรรทุกหรือรูปแบบตัวเลข ไม่นับว่าแก้แบบ", f2.get("cad_changed") is False)
    f3 = long_post("/api/fea/run", {"spec": {**im["spec"], "mesh": 100, "cross": {**im["spec"]["cross"], "sec": "hat 80x50x3x20"}}})
    ok("แก้โครงสร้างหลังนำเข้า: แจ้งว่าภาพแบบไม่ตรงกับที่คำนวณแล้ว", f3.get("cad_changed") is True)
    f4 = long_post("/api/fea/run", {"spec": {**im["spec"], "mesh": 100, "floor": {**im["spec"]["floor"], "structural": True}}, "detail": False})
    ok("เปิดฟอร์มแล้วกด ✓ โดยไม่แก้อะไร ไม่ถือว่าแก้แบบหลังนำเข้า", f4["cad_changed"] is False)
    code, msg = bad_post("/api/fea/import/again", {"token": im["token"], "solid_t": 40})
    ok("ความหนาผนังของชิ้นแท่งตันที่เป็นไปไม่ได้ถูกปฏิเสธ", code == 400 and "ความหนาผนัง" in msg, msg)
    ia = long_post("/api/fea/import/again", {"token": im["token"], "solid_t": 3})
    ok("นำเข้าซ้ำพร้อมความหนาผนังได้", ia["spec"]["L"] == im["spec"]["L"] and "solid" in ia["info"])
    ok("แบบที่ไม่ได้นำเข้าจากไฟล์ไม่มีสถานะภาพแบบ", "cad_changed" not in long_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 100}}))
    # 2.13: หางลากตู้ทึบ (ผิวตู้ 0.7 มม.) นำเข้า → ใช้ค่า → วิเคราะห์ได้ (2.12: "ความหนาแผ่นพื้นต้องอยู่ในช่วง 0.8–25 มม.")
    jx = cad_upload("หางลากตู้ทึบ.stp", stepgen.box_trailer())
    for _ in range(600):
        sx_ = call(f"/api/fea/job?id={jx['job']}")
        if sx_["done"]:
            break
        time.sleep(0.2)
    bx = long_post("/api/fea/import/again", {"token": (sx_.get("result") or {}).get("token"), "kind": "trailer"})
    ok("นำเข้าหางลากตู้ทึบ: พื้นหนาตามแผ่นพื้นจริง และมีข้อมูลตู้", not sx_["error"] and abs(bx["spec"]["floor"]["t"] - 3.0) < 1e-6
       and bx["spec"]["box"]["from_file"] and bx["info"]["box_n"] > 0, str(sx_["error"] or bx["spec"].get("box")))
    bf = long_post("/api/fea/run", {"spec": {**bx["spec"], "mesh": 100}, "detail": False})
    ok("หางลากตู้ทึบ: วิเคราะห์ได้ และน้ำหนักตู้อยู่ในผลเป็นรายการวางรอบขอบ (ผนังที่อยู่ในโมเดลหักออก ไม่นับซ้ำ)",
       bf["status"] in ("pass", "marginal", "fail") and any(e["at"] == "ring" and abs(e["kg"] + e.get("box_deduct", 0) - bx["spec"]["box"]["kg"]) < 0.5
                                                            for e in bf["mass"]["extra"])
       and bx["spec"]["box"]["enabled"] and "box_note" in bf and bf["box"]["judged"] == "frame", bf["status"])
    # 2.13 ขั้น 2: หางลากมีผนังตู้ → บันทึก → ผลวัดท้ายตก → เทียบ (ขอบเขต) → ปรับเทียบ "ผนังตู้" → ตัดสินที่แบบที่ปรับเทียบ
    fb = long_post("/api/fea/run", {"spec": {"kind": "trailer", "mesh": 100, "name": "ทดสอบ API ผนังตู้", "box": {}}, "save": True, "detail": False})
    ok("หางลากมีผนังตู้: ผลมีขอบเขตและกล่องผนังตู้ยังไม่ได้ปรับเทียบ", "ยังไม่ใช่คำตัดสิน" in fb.get("box_note", "")
       and not fb["box"]["calibrated"] and fb["box"]["tail_drop"]["skin"] < fb["box"]["tail_drop"]["judged"]
       and any(c_["k"] == "box" and not c_["done"] for c_ in fb["calib"]))
    rb = {"type": "level", "date": "2026-12-02", "support": "tow", "load_desc": "พาเลท 2 × 1.6 ตัน",
          "loads": [{"kg": 1600, "x": 1425, "a": 1200, "b": 1000}, {"kg": 1600, "x": 4275, "a": 1200, "b": 1000}],
          "points": [{"name": "ท้าย", "type": "level", "x": 5700, "y": 0, "ref": "tow_line", "values": [12.0]}]}
    smb = long_post("/api/fea/measure", {"model_id": fb["id"], "rec": rb})
    cb = long_post("/api/fea/measure/compare", {"id": smb["measure"]["id"]})
    ok("ผลวัดท้ายตกของหางมีผนังตู้: เทียบกับขอบเขต และมีปุ่มปรับเทียบผนังตู้", "box" in cb["params"]
       and cb["rows"][0].get("box_range") and "ขอบเขต" in cb["rows"][0].get("note", ""), str(cb["rows"][0].get("box_range")))
    ok("ผลวัดท้ายตกในขอบเขตผนังตู้ที่ยังไม่ปรับเทียบ: \"อยู่ในขอบเขต\" (ข้อมูล) ไม่ใช่ผ่าน ไม่นับในผ่าน x จาก n",
       cb["rows"][0]["status"] == "info" and cb["rows"][0].get("verdict") == "อยู่ในขอบเขต" and cb["rows"][0].get("err_pct") is None
       and cb["n"] == 0 and cb["n_box"] == 1 and cb["status"] == "info", str({k: cb[k] for k in ("status", "n", "n_box")}))
    cbx = long_post("/api/fea/measure/calibrate", {"id": smb["measure"]["id"], "param": "box"})
    ok("ปรับเทียบผนังตู้ผ่าน API: ได้ตัวคูณในช่วง ที่มาเป็นเลขที่ผลวัด", cbx["ok"] and 1e-5 <= cbx["spec"]["box"]["skin_E_factor"] <= 1
       and cbx["spec"]["calib"]["box"]["no"] == smb["measure"]["no"], cbx.get("value") or cbx.get("msg"))
    fbc = long_post("/api/fea/run", {"id": fb["id"], "spec": cbx["spec"], "save": True, "detail": False})
    ok("หางมีผนังตู้ที่ปรับเทียบแล้ว: ผลบอก \"ปรับเทียบแล้ว\" ตัดสินที่แบบที่ปรับเทียบ", fbc["box"]["calibrated"]
       and "ปรับเทียบแล้ว" in fbc["box_note"] and any(c_["k"] == "box" and c_["done"] for c_ in fbc["calib"]))
    rep_b = call(f"/api/fea/report?id={fb['id']}", raw=True).decode("utf-8")
    ok("รายงานหางมีผนังตู้: มีข้อความผนังตู้", "ผนังตู้ปรับเทียบแล้ว" in rep_b)
    for bad in ("000000000000-flat", "../rrs", ""):
        try:
            call(f"/api/fea/cad?id={urllib.parse.quote(bad)}")
            ok(f"ภาพแบบที่ไม่มี ({bad or 'ว่าง'}) ต้องแจ้งไม่พบ", False)
        except urllib.error.HTTPError as e:
            ok(f"ภาพแบบที่ไม่มี ({bad or 'ว่าง'}) ต้องแจ้งไม่พบ", e.code in (400, 404))
    for nm, word in (("พื้นเรียบ.Z3", "Export"), ("หางลาก.igs", "IGES"), ("notes.stp", "STEP")):
        try:
            cad_upload(nm, b"not a cad file")
            ok(f"ไฟล์ {nm} ต้องถูกปฏิเสธพร้อมคำแนะนำ", False)
        except urllib.error.HTTPError as e:
            msg = json.loads(e.read()).get("error", "")
            ok(f"ไฟล์ {nm} ต้องถูกปฏิเสธพร้อมคำแนะนำ", e.code == 415 and word in msg, msg[:60])
    try:
        long_post("/api/fea/import/again", {"token": "ไม่มี"})
        ok("โทเคนนำเข้าที่ไม่มีต้องแจ้งให้นำเข้าใหม่", False)
    except urllib.error.HTTPError as e:
        ok("โทเคนนำเข้าที่ไม่มีต้องแจ้งให้นำเข้าใหม่", e.code == 404)
    ip = long_post("/api/fea/inp", {"spec": {"kind": "dump", "mesh": 100}, "case": "lift"})
    ok("ส่งออกไฟล์ CalculiX .inp", ip["name"].endswith(".inp") and "*BEAM SECTION" in ip["text"])
    cs = call("/api/fea/ccx")
    ok("สถานะตัวแก้ CalculiX ตอบได้", "found" in cs)
    # ---- เอกสารและงานต่อเนื่อง (2.10): ประวัติฉบับ · เทียบ · รายงานมีรูปและลูกค้า · นำเข้าแบบแก้ไข
    mid = fr["id"]
    rv = call(f"/api/fea/revs?id={mid}")["revs"]
    ok("ทุกครั้งที่บันทึกเป็นฉบับใหม่ ฉบับเก่ายังอยู่", [v["rev"] for v in rv] == list(range(len(rv), 0, -1)) and len(rv) >= 2
       and rv[-1]["report_no"].endswith("-R1"), str([v["rev"] for v in rv]))
    old = call(f"/api/fea/model?id={mid}&rev=1")
    ok("เปิดฉบับเก่าได้ค่าของฉบับนั้น", old["opened_rev"] == 1 and old["spec"]["payload_kg"] == fr["spec"]["payload_kg"]
       and old["report_no"].endswith("-R1") and old["rev"] == len(rv))
    ok("รายการฉบับแบบย่อของทุกแบบ ใช้ทำรายการเลือกเทียบ", any(v["id"] == mid and v["rev"] == 1 for v in call("/api/fea/revs")["revs"]))
    cp = long_post("/api/fea/compare", {"a": {"id": mid, "rev": 1}, "b": {"id": mid, "rev": 2}})
    ok("เทียบสองฉบับ: บอกค่าที่ต่างเป็นภาษาไทย", any(d["path"] == "payload_kg" and d["b"] == "900" and "น้ำหนักบรรทุก" in d["label"] for d in cp["spec"])
       and any(d["path"] == "floor.mat" and d["b"] == "S700MC" for d in cp["spec"]), str([d["path"] for d in cp["spec"]]))
    ok("เทียบสองฉบับ: บอกผลที่เปลี่ยนและการใช้กำลังรายรายการ", cp["results"][0]["label"] == "ผลรวม" and len(cp["checks"]) > 3
       and cp["a"]["report_no"].endswith("-R1") and cp["b"]["report_no"].endswith("-R2"))
    ok("เทียบสองฉบับที่คำนวณด้วย 2.12: ไม่มีป้ายวิธีเดิม · รายการแบบบอกรุ่นโปรแกรมที่คำนวณ",
       not cp.get("version_note") and cp["a"].get("old_method") is False and cp["b"].get("old_method") is False
       and next(m for m in call("/api/fea/models")["models"] if m["id"] == mid).get("old_method") is False,
       str((cp.get("version_note"), cp["a"].get("program_version"))))
    ok("เทียบสองฉบับ: รายการเดียวกันจับคู่เป็นแถวเดียว (ไม่มีแถวที่ฝั่งหนึ่งว่าง)",
       all(x["a"] is not None and x["b"] is not None for x in cp["checks"]),
       str([x["what"] for x in cp["checks"] if x["a"] is None or x["b"] is None][:3]))
    # แบบนี้เริ่มจากค่าตั้งต้นดั้มพ์ (ค่าตัวอย่าง) — ตอนกรอกลูกค้าและเลขที่งาน ผู้ใช้ยืนยันค่าตัวอย่างทุกเรื่องแล้ว (2.12)
    ok("แบบที่เริ่มจากค่าตั้งต้นยังมีรายการค่าตัวอย่างค้างจนกว่าจะยืนยัน", any(a.get("k") == "example" for a in fr["spec"].get("assumed", [])))
    sv3 = long_post("/api/fea/run", {"id": mid, "save": True, "detail": False,
                                     "spec": {**fr["spec"], "assumed": [], "customer": "บริษัท ทดสอบ จำกัด", "so_no": "SO-6912-001", "by": "ผู้ทดสอบ"}})
    ok("ชื่อลูกค้า เลขที่งาน และผู้คำนวณ เก็บไปกับแบบ", sv3["saved"] and sv3["spec"]["customer"] == "บริษัท ทดสอบ จำกัด"
       and next(m for m in call("/api/fea/models")["models"] if m["id"] == mid)["customer"] == "บริษัท ทดสอบ จำกัด")
    px = "data:image/jpeg;base64," + "A" * 400
    im = long_post("/api/fea/images", {"id": mid, "rev": sv3["rev"], "images": [{"title": "มองจากด้านบน", "data": px}]})
    rp3 = call(f"/api/fea/report?id={mid}", raw=True).decode("utf-8")
    ok("รายงานมีรูป ชื่อลูกค้า เลขที่งาน ผู้คำนวณ และประวัติฉบับ", im["n"] == 1 and px in rp3 and "บริษัท ทดสอบ จำกัด" in rp3
       and "SO-6912-001" in rp3 and "ผู้ทดสอบ" in rp3 and "ประวัติการแก้ไข" in rp3)
    rp1 = call(f"/api/fea/report?id={mid}&rev=1", raw=True).decode("utf-8")
    ok("รายงานของฉบับเก่ายังพิมพ์ได้ และเตือนว่าไม่ใช่ฉบับล่าสุด", "-R1" in rp1 and "ฉบับเก่า" in rp1 and px not in rp1)
    try:
        long_post("/api/fea/images", {"id": mid, "rev": sv3["rev"], "images": [{"title": "x", "data": "javascript:alert(1)"}]})
        ok("ภาพที่ไม่ใช่รูปต้องถูกปฏิเสธ", False)
    except urllib.error.HTTPError as e:
        ok("ภาพที่ไม่ใช่รูปต้องถูกปฏิเสธ", e.code == 400)
    fresh = call(f"/api/fea/defaults?kind={fr['spec']['kind']}")["spec"]
    fresh = {**fresh, "L": fresh["L"], "name": "ไฟล์แก้ไขรอบ 2", "floor": {**fresh["floor"], "t": 4.5},
             "assumed": [{"t": "น้ำหนักบรรทุกเป็นค่าตั้งต้น", "p": ["payload_kg"]}]}
    cr = long_post("/api/fea/import/carry", {"spec": fresh, "base_id": mid})
    ok("นำเข้าแบบแก้ไข: คงน้ำหนักบรรทุก ลูกค้า และชื่อแบบเดิม รูปทรงตามไฟล์ใหม่",
       cr["spec"]["payload_kg"] == sv3["spec"]["payload_kg"] and cr["spec"]["customer"] == "บริษัท ทดสอบ จำกัด"
       and cr["spec"]["name"] == sv3["spec"]["name"] and cr["spec"]["floor"]["t"] == 4.5 and "assumed" not in cr["spec"]
       and cr["base"]["id"] == mid and any(d["path"] == "floor.t" for d in cr["changes"])
       and any(d["path"] == "customer" for d in cr["carried"]), str([d["path"] for d in cr["carried"]]))
    try:
        long_post("/api/fea/import/carry", {"spec": {**fresh, "kind": "trailer" if fresh["kind"] != "trailer" else "flat"}, "base_id": mid})
        ok("แบบแก้ไขคนละชนิดงานต้องถูกปฏิเสธ", False)
    except urllib.error.HTTPError as e:
        ok("แบบแก้ไขคนละชนิดงานต้องถูกปฏิเสธ", e.code == 400)
    urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/fea/model?id={fr['id']}", method="DELETE"),
                           timeout=10).read()
    ok("ลบแบบแล้วประวัติฉบับหายไปด้วย", not call(f"/api/fea/revs?id={mid}")["revs"])
    ok("ลบแบบทดสอบได้", all(m["id"] != fr["id"] for m in call("/api/fea/models")["models"]))

    hm = call("/help/measure", raw=True).decode("utf-8")
    ok("ขั้นตอนวัดของจริงเปิดจากโปรแกรมได้ (/help/measure ไม่ต้องมีโฟลเดอร์ docs)",
       "<h1>" in hm and "<table>" in hm and "ไดอัลเกจ" in hm and "พิมพ์" in hm)
    print("\n[FEA 2.12] ค่าตัวอย่าง · ค่าที่เป็นไปไม่ได้ · หน้าจอไม่ค้างระหว่างคำนวณ")
    exs = [a for a in d["spec"].get("assumed", []) if a.get("k") == "example"]
    ok("แบบใหม่จากค่าตั้งต้นดั้มพ์: ขนาด หน้าตัด ตำแหน่งกระบอก และน้ำหนักบรรทุก ติดป้ายค่าตัวอย่าง", len(exs) == 4, str(len(exs)))
    ok("ผลและรายงานของแบบค่าตัวอย่าง: ประทับ 'ห้ามใช้อ้างอิงการผลิต'", fr.get("example") is True
       and "ห้ามใช้อ้างอิงการผลิต" in rep)
    ok("แบบที่ไม่มีค่าตัวอย่างค้าง: ไม่ประทับ", vok.get("example") is False and tr.get("example") is False)
    for bad, word in (({"kind": "dump", "mesh": 100, "cross": {"pitch": 0}}, "ระยะห่างคานขวาง"),
                      ({"kind": "dump", "mesh": 100, "lift": {"cyl_angle": 0}}, "มุมกระบอก"),
                      ({"kind": "trailer", "mesh": 100, "pallets": [{"kg": 1600, "x": 9000, "a": 1200, "b": 1000}]}, "พาเลท")):
        code, msg = bad_post("/api/fea/run", {"spec": bad, "detail": False})
        ok(f"ค่าที่เป็นไปไม่ได้ ({word}): ตอบ 400 ภาษาไทย ไม่ใช่ 500", code == 400 and word in msg, f"{code} {msg[:70]}")
    import threading
    done = {}

    def _slow():
        long_post("/api/fea/run", {"spec": {"kind": "dump", "mesh": 50}, "detail": False})
        done["run"] = time.monotonic()
    th = threading.Thread(target=_slow)
    th.start()
    time.sleep(0.5)
    t0 = time.monotonic()
    call("/api/state")
    done["state"] = time.monotonic()
    th.join(300)
    ok("ระหว่างคำนวณ FEA หน้าจออื่นยังใช้ได้ (/api/state ตอบก่อนคำนวณเสร็จ)",
       done["state"] < done.get("run", 1e18) and done["state"] - t0 < 2.0,
       f"state {done['state'] - t0:.2f} วินาที · คำนวณเสร็จหลังจากนั้น {done.get('run', 0) - done['state']:.1f} วินาที")

    # ---- รุ่น 2.57: คลังชุดยก คลังกระบอก และไฟล์งาน (ส่งออก/นำเข้าเป็นไฟล์เดียว)
    print("\n[2.57] คลังชุดยก คลังกระบอก และไฟล์งาน")
    KN, CN = "ชุดยกทดสอบ API 2.57", "กระบอกทดสอบ API 2.57"
    lb0 = call("/api/fea/lib")
    ok("คลัง: อ่านคลังชุดยกและคลังกระบอกได้", isinstance(lb0.get("kits"), list) and isinstance(lb0.get("cyls"), list))
    dsp = call("/api/fea/defaults?kind=dump")["spec"]
    klift = {**dsp["lift"], "type": "scissor", "hinge_x": 1700, "cyl_x": 800,
             "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160, "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42},
             "parts": {"pin_d": 35}, "rated_kg": 3000}
    code, msg = bad_post("/api/fea/lib", {"kind": "kit", "name": " ", "lift": klift})
    ok("คลังชุดยก: ไม่ตั้งชื่อ = ตอบ 400 พร้อมเหตุผล", code == 400 and "ตั้งชื่อ" in msg, f"{code} {msg[:50]}")
    code, msg = bad_post("/api/fea/lib", {"kind": "kit", "name": KN, "lift": {**klift, "mech": {"top_d": 40}}})
    ok("คลังชุดยก: สลักยังกรอกไม่ครบ = ตอบ 400 บอกว่าต้องกรอกอะไร", code == 400 and "สลัก" in msg, f"{code} {msg[:50]}")
    code, msg = bad_post("/api/fea/lib", {"kind": "อื่น", "name": "x"})
    ok("คลัง: ชนิดรายการที่ไม่รู้จัก = ตอบ 400", code == 400 and "ไม่รู้จัก" in msg, f"{code} {msg[:50]}")
    sv = long_post("/api/fea/lib", {"kind": "kit", "name": KN, "lift": klift})
    kit = next(it for it in sv["kits"] if it["name"] == KN)
    ok("คลังชุดยก: บันทึกจากคันที่กรอกสลักครบ → เก็บระยะสลักของชุดแขน ตำแหน่งติดตั้งอ้างอิง ชิ้นส่วน และพิกัด",
       sv["saved"] == KN and sv["replaced"] is False and abs(kit["kit"]["ac"] - 610) < 0.01 and abs(kit["ref"]["base_dx"] - 180) < 1e-6
       and kit["parts"] == {"pin_d": 35} and abs(kit["rated_kg"] - 3000) < 1e-6, str(kit)[:100])
    sv2 = long_post("/api/fea/lib", {"kind": "kit", "name": KN.upper(), "lift": {**klift, "rated_kg": 3500}})
    ok("คลังชุดยก: ชื่อซ้ำ (ไม่สนตัวพิมพ์) = แทนรายการเดิม ไม่เพิ่มแถว",
       sv2["replaced"] is True and sum(1 for it in sv2["kits"] if it["name"].lower() == KN.lower()) == 1 and len(sv2["kits"]) == len(sv["kits"]))
    long_post("/api/fea/lib", {"kind": "kit", "name": KN, "lift": klift})
    cy = long_post("/api/fea/lib", {"kind": "cyl", "name": CN, "item": {"bore": 100, "rod": 60, "pressure": 160, "min": 600, "stroke": 413}})
    c1 = next(it for it in cy["cyls"] if it["name"] == CN)
    ok("คลังกระบอก: บันทึกได้ และคิดความยาวยืดสุดจากหดสุด + ระยะชัก", abs(c1["max"] - 1013) < 1e-6 and abs(c1["bore"] - 100) < 1e-9, str(c1))
    cy2 = long_post("/api/fea/lib", {"kind": "cyl", "lift": {"cyl_name": CN + " ข", "bore": 90, "cyl_rod": 50, "cyl_min": 580, "cyl_max": 980}})
    c2 = next(it for it in cy2["cyls"] if it["name"] == CN + " ข")
    ok("คลังกระบอก: บันทึกจากค่าชุดยกในฟอร์มก็ได้ (ชื่อมาจากช่องชื่อ/รุ่นของกระบอก)", abs(c2["stroke"] - 400) < 1e-6 and abs(c2["rod"] - 50) < 1e-9, str(c2))
    code, msg = bad_post("/api/fea/lib", {"kind": "cyl", "name": "x", "item": {"bore": 50, "rod": 60}})
    ok("คลังกระบอก: ก้านใหญ่กว่าลูกสูบ = ตอบ 400", code == 400 and "ก้าน" in msg, f"{code} {msg[:50]}")
    ok("คลัง: รายการที่บันทึกยังอยู่เมื่ออ่านใหม่", any(it["name"] == KN for it in call("/api/fea/lib")["kits"]) and any(it["name"] == CN for it in call("/api/fea/lib")["cyls"]))
    js = {**dsp, "name": "งานทดสอบไฟล์งาน 2.57", "mesh": 150, "customer": "ลูกค้าทดสอบ",
          "lift": {**dsp["lift"], "type": "scissor", "hinge_x": 1800, "cyl_x": 900, "kit": kit["kit"], "cyl_name": CN, "bore": 100, "cyl_rod": 60,
                   "cyl_min": 600, "cyl_stroke": 413, "mech": {"top_d": 40, "hinge_d": 150, "base_x": 1080, "base_d": 160}}}
    ex = long_post("/api/fea/jobfile/export", {"spec": {**js, "id": 77, "rev": 3}})
    jf = ex["file"]
    ok("ไฟล์งาน: ส่งออกได้ไฟล์เดียว มีรุ่นโปรแกรม ชนิดแบบ เกรดเหล็กที่ใช้ และค่าของแบบที่ตรวจแล้ว (ไม่พารหัสทะเบียนของเครื่องต้นทางไป)",
       ex["filename"].endswith(".rrsjob.json") and jf["format"] == "rrs-cae-job" and jf["app"] == call("/api/state")["version"] and jf["kind"] == "dump"
       and "SS400" in jf["materials"] and not ({"id", "rev", "materials", "cad"} & set(jf["spec"])) and jf["name"] == js["name"], ex["filename"])
    jm = jf["spec"]["lift"]["mech"]
    ok("ชุดยกจากคลัง: ติดตั้งถอยหลัง 100 มม. → สลักหัวเข่าและสลักปลายก้านที่โปรแกรมคิดให้ย้ายตาม 100 มม.",
       abs(jm["knee_x"] - 300) < 0.05 and abs(jm["knee_d"] - 150) < 0.05 and abs(jm["rod_x"] - 480) < 0.05 and abs(jm["rod_d"] - 42) < 0.05, str(jm))
    im = long_post("/api/fea/jobfile/import", {"file": json.loads(json.dumps(jf))})
    ok("ไฟล์งาน: นำเข้ากลับได้ค่าเดิมครบ (ชุดยกจากคลัง ชื่อกระบอก ตำแหน่งสลัก ลูกค้า) และยังไม่ผูกกับทะเบียน",
       im["spec"]["lift"]["kit"]["name"] == KN and im["spec"]["lift"]["cyl_name"] == CN and im["spec"]["lift"]["mech"] == jm
       and im["spec"].get("customer") == "ลูกค้าทดสอบ" and im["name"] == js["name"] and "id" not in im["spec"] and im["app"] == jf["app"])
    jr = long_post("/api/fea/run", {"spec": im["spec"], "detail": False})
    ok("ไฟล์งาน: แบบที่นำเข้าวิเคราะห์ได้ทันที และผลระยะชักบอกชื่อชุดยก/กระบอกที่ใช้คิด",
       jr["status"] in ("pass", "marginal", "fail") and jr["hoist_stroke"]["kit_name"] == KN and jr["hoist_stroke"]["cyl_name"] == CN, jr["status"])
    for badf, word in (({"a": 1}, "ไม่ใช่ไฟล์งาน"), ({**jf, "format_v": 99}, "รุ่นใหม่กว่า"), ({**jf, "spec": {**jf["spec"], "v": 999}}, "รุ่นใหม่กว่า"),
                       ({**jf, "spec": {**jf["spec"], "floor": {**jf["spec"]["floor"], "mat": "เกรดที่ไม่มี"}}}, "เกรดเหล็ก"),
                       ({**jf, "spec": {**jf["spec"], "L": -5}}, "ไม่ผ่านการตรวจ"), ({**jf, "spec": {**jf["spec"], "kind": "boat"}}, "ชนิดของแบบ")):
        code, msg = bad_post("/api/fea/jobfile/import", {"file": badf})
        ok(f"ไฟล์งานที่ใช้ไม่ได้ ({word}): ตอบ 400 ภาษาไทย ไม่ใช่ 500", code == 400 and word in msg, f"{code} {msg[:60]}")
    code, msg = bad_post("/api/fea/jobfile/export", {"spec": {**js, "lift": {**js["lift"], "mech": {**js["lift"]["mech"], "base_x": 3000}}}})
    ok("ไฟล์งาน: แบบที่ยังมีค่าผิดส่งออกไม่ได้ บอกให้แก้ในฟอร์มก่อน", code == 400 and "ส่งออกไม่ได้" in msg and "ติดตั้งที่ตำแหน่งนี้ไม่ได้" in msg, f"{code} {msg[:60]}")
    try:
        call("/api/fea/lib?kind=kit&name=" + urllib.parse.quote("ไม่มีชื่อนี้"), "DELETE")
        ok("คลัง: ลบรายการที่ไม่มี = ตอบ 400", False)
    except urllib.error.HTTPError as e:
        ok("คลัง: ลบรายการที่ไม่มี = ตอบ 400", e.code == 400)
    call("/api/fea/lib?kind=cyl&name=" + urllib.parse.quote(CN + " ข"), "DELETE")
    call("/api/fea/lib?kind=cyl&name=" + urllib.parse.quote(CN), "DELETE")
    lb1 = call("/api/fea/lib?kind=kit&name=" + urllib.parse.quote(KN), "DELETE")
    ok("คลัง: ลบรายการทดสอบออกแล้วคลังกลับเป็นเหมือนก่อนทดสอบ", lb1 == lb0, f'{len(lb1["kits"])} ชุดยก · {len(lb1["cyls"])} กระบอก')

    # ---- รุ่น 2.61: บันทึกผู้รับรองผูกกับฉบับ · กันลบแบบที่รับรองแล้ว · เอกสารส่งฝ่ายผลิต
    print("\n[2.61] บันทึกผู้รับรองผูกกับฉบับ และเอกสารส่งฝ่ายผลิต")
    asp = call("/api/fea/defaults?kind=flat")["spec"]
    td61 = time.strftime("%Y-%m-%d")
    # ค่าตัวอย่างของโปรแกรมมีเครื่องหมายเฉพาะกระบะดั้มพ์ (พื้นเรียบและหางลากยังไม่มี)
    ex61 = long_post("/api/fea/run", {"spec": {**call("/api/fea/defaults?kind=dump")["spec"], "name": "ทดสอบ API 2.61 (ค่าตัวอย่าง)", "mesh": 120},
                                      "save": True, "detail": False})
    code, msg = bad_post("/api/fea/approve", {"id": ex61["id"], "by": "ผู้ทดสอบ", "date": td61})
    ok("รับรอง: แบบที่ยังเป็นค่าตัวอย่างของโปรแกรม รับรองไม่ได้ (400 พร้อมเหตุผล)", ex61["example"] is True and code == 400 and "ค่าตัวอย่าง" in msg, f"{code} {msg[:60]}")
    pk_ex = call(f"/api/fea/pack?id={ex61['id']}", raw=True).decode("utf-8")
    ok("เอกสารส่งฝ่ายผลิตของค่าตัวอย่าง: แถบ \"ห้ามใช้ผลิต\" บอกเหตุ และไม่มีช่องลงชื่อ",
       "ห้ามใช้ผลิต" in pk_ex and "เป็นค่าตัวอย่างของโปรแกรม" in pk_ex and 'class="sign"' not in pk_ex and "รับรองแล้ว · ฉบับ" not in pk_ex)
    rsp = {**asp, "assumed": [a for a in asp.get("assumed") or [] if a.get("k") != "example"],
           "name": "ทดสอบ API 2.61", "mesh": 150, "stage": "new", "payload_kg": 250}
    r61 = long_post("/api/fea/run", {"spec": rsp, "save": True, "detail": False})
    m61 = r61["id"]
    n_open = sum(1 for i in r61["ready"]["items"] if i["sev"] == "open")
    ok("แบบทดสอบการรับรอง: ไม่ใช่ค่าตัวอย่าง ผลไม่ตก และยังมีเรื่องค้าง (ยังไม่มีการรับรอง)",
       r61["example"] is False and r61["status"] != "fail" and r61["ready"]["state"] == "open" and n_open >= 1 and r61["approval"] is None,
       f'{r61["status"]} {r61["ready"]["state"]} ค้าง {n_open}')
    A61 = {"id": m61, "rev": 1, "by": "วิศวกร ทดสอบ", "date": td61, "note": "ตรวจเรื่องค้างกับของจริงแล้ว"}
    for patch_, word in (({"by": " "}, "ชื่อผู้รับรอง"), ({"date": "2026-13-40"}, "วันที่รับรองไม่ถูกต้อง"), ({"date": "2999-01-01"}, "อนาคต"),
                         ({"date": "2001-01-01"}, "ก่อนวันที่บันทึกฉบับนี้"), ({"note": ""}, "เรื่องค้าง"), ({"rev": 7}, "ไม่ใช่ฉบับล่าสุด"), ({"id": "x"}, "เลขที่แบบ")):
        code, msg = bad_post("/api/fea/approve", {**A61, **patch_})
        ok(f"รับรอง: ค่าที่ใช้ไม่ได้ ({word}) = ตอบ 400 ภาษาไทย", code == 400 and word in msg, f"{code} {msg[:70]}")
    tp61 = urllib.request.Request(BASE + "/api/fea/approve", method="POST", headers={"Content-Type": "text/plain"}, data=json.dumps(A61).encode())
    try:
        urllib.request.urlopen(tp61, timeout=20).read()
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    ok("รับรองต้องส่งแบบ JSON (กันเว็บอื่นส่งฟอร์มมา) และยังไม่มีบันทึกเกิดขึ้น", code == 415 and call(f"/api/fea/events?id={m61}")["events"] == [], str(code))
    a61 = long_post("/api/fea/approve", A61)
    ap61 = a61["approval"] or {}
    ok("รับรอง: บันทึกชื่อ วันที่ ฉบับ เหตุผล และสถานะตอนรับรอง — ผูกกับเลขรายงานของฉบับ",
       ap61.get("rev") == 1 and ap61.get("by") == "วิศวกร ทดสอบ" and ap61.get("date") == td61 and ap61.get("state") == "open"
       and ap61.get("report_no", "").endswith("-R1") and ap61.get("type") == "approve" and len(a61["events"]) == 1, str(ap61)[:120])
    code, msg = bad_post("/api/fea/approve", A61)
    ok("รับรองซ้ำฉบับเดิม = ตอบ 400 บอกว่ารับรองไว้แล้วโดยใคร", code == 400 and "รับรองไว้แล้ว" in msg and "วิศวกร ทดสอบ" in msg, f"{code} {msg[:60]}")
    row61 = next(m for m in call("/api/fea/models")["models"] if m["id"] == m61)
    ok("ทะเบียนแบบ: บอกฉบับที่รับรองและว่าเป็นฉบับล่าสุด พร้อมสถานะงานของฉบับล่าสุด",
       (row61.get("approval") or {}).get("rev") == 1 and row61["approval"]["current"] is True and row61.get("ready") == "open", str(row61.get("approval"))[:100])
    ok("เปิดแบบ และวิเคราะห์โดยไม่บันทึก: ได้การรับรองที่มีผลอยู่กลับมาด้วย",
       (call(f"/api/fea/model?id={m61}").get("approval") or {}).get("rev") == 1
       and (long_post("/api/fea/run", {"id": m61, "spec": r61["spec"], "save": False, "detail": False}).get("approval") or {}).get("rev") == 1)
    try:
        urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/fea/model?id={m61}", method="DELETE"), timeout=10).read()
        code, msg = 200, ""
    except urllib.error.HTTPError as e:
        code, msg = e.code, json.loads(e.read()).get("error", "")
    ok("ลบแบบที่รับรองแล้ว = ถูกปฏิเสธ (400) บอกให้ถอนการรับรองก่อน และแบบยังอยู่",
       code == 400 and "ถอนการรับรองก่อน" in msg and any(m["id"] == m61 for m in call("/api/fea/models")["models"]), f"{code} {msg[:60]}")
    pk61 = call(f"/api/fea/pack?id={m61}", raw=True).decode("utf-8")
    ok("เอกสารส่งฝ่ายผลิตของฉบับที่รับรอง: แถบ \"รับรองแล้ว\" ชื่อ วันที่ เหตุผล · บอกว่าชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ · มีช่องลงชื่อ",
       "รับรองแล้ว · ฉบับ R1" in pk61 and "วิศวกร ทดสอบ" in pk61 and "ตรวจเรื่องค้างกับของจริงแล้ว" in pk61 and "ไม่ใช่ลายมือชื่อ" in pk61
       and 'class="sign"' in pk61 and 'class="band stop"' not in pk61 and "รับรองทั้งที่ยังมีเรื่องค้าง" in pk61)
    ok("เอกสารส่งฝ่ายผลิต: มีรายการเหล็กโครงหลักพร้อมช่อง \"ตรวจแล้ว\" · บอกสิ่งที่ไม่ได้ตรวจ · ไม่เรียกตัวเองว่าใบเบิกเหล็ก/ใบอนุมัติผลิต",
       "รายการเหล็กโครงหลัก (ยังไม่ครบทั้งคัน)" in pk61 and "ตรวจแล้ว" in pk61 and "สิ่งที่โปรแกรมไม่ได้ตรวจ: รอยเชื่อม" in pk61
       and "ใบเบิกเหล็ก" not in pk61 and "ใบอนุมัติผลิต" not in pk61 and "พร้อมผลิต" not in pk61)
    rp61 = call(f"/api/fea/report?id={m61}", raw=True).decode("utf-8")
    ok("รายงานคำนวณของฉบับที่รับรอง: พิมพ์ \"รับรองแล้ว\" พร้อมชื่อและวันที่จากบันทึก", "data-approval" in rp61 and "รับรองแล้ว · ฉบับ R1" in rp61 and "วิศวกร ทดสอบ" in rp61)
    r61b = long_post("/api/fea/run", {"id": m61, "spec": {**r61["spec"], "payload_kg": 240}, "save": True, "detail": False})
    row61 = next(m for m in call("/api/fea/models")["models"] if m["id"] == m61)
    ok("บันทึกฉบับใหม่ทับแบบที่รับรองแล้ว: ฉบับใหม่ยังไม่ได้รับรอง — บันทึกการรับรองเดิมยังผูกกับ R1",
       r61b["rev"] == 2 and (r61b.get("approval") or {}).get("rev") == 1 and row61["approval"]["current"] is False and row61["rev"] == 2)
    pk2 = call(f"/api/fea/pack?id={m61}", raw=True).decode("utf-8")
    pk1 = call(f"/api/fea/pack?id={m61}&rev=1", raw=True).decode("utf-8")
    ok("เอกสารส่งฝ่ายผลิตของฉบับใหม่ที่ยังไม่ได้รับรอง: \"ห้ามใช้ผลิต\" เพราะยังตรวจไม่ครบ (บอกว่าฉบับที่รับรองคือ R1) · ของ R1: \"ห้ามใช้ผลิต\" เพราะไม่ใช่ฉบับล่าสุด",
       'class="band stop"' in pk2 and "ยังตรวจไม่ครบ" in pk2 and "ฉบับที่รับรองไว้คือ R1" in pk2 and "รับรองแล้ว · ฉบับ" not in pk2 and 'class="sign"' not in pk2
       and 'class="band stop"' in pk1 and "ไม่ใช่ฉบับล่าสุด (ล่าสุดคือ R2)" in pk1 and "มีบันทึกผู้รับรองของฉบับนี้" in pk1)
    rp2 = call(f"/api/fea/report?id={m61}", raw=True).decode("utf-8")
    ok("รายงานของฉบับใหม่: บอกว่าฉบับที่รับรองคือ R1 และฉบับนี้ยังไม่ได้รับรอง", "ฉบับที่รับรองคือ R1" in rp2 and "รับรองแล้ว · ฉบับ R2" not in rp2)
    code, msg = bad_post("/api/fea/approve", A61)
    ok("รับรองฉบับเก่าหลังมีฉบับใหม่ = ตอบ 400 (รับรองได้เฉพาะฉบับล่าสุด)", code == 400 and "ไม่ใช่ฉบับล่าสุด" in msg, f"{code} {msg[:60]}")
    for patch_, word in (({"by": ""}, "ชื่อผู้ถอนการรับรอง"), ({"note": "สั้น"}, "เหตุผลที่ถอนการรับรอง")):
        code, msg = bad_post("/api/fea/withdraw", {"id": m61, "by": "วิศวกร ทดสอบ", "note": "แบบเปลี่ยนแล้ว ต้องตรวจใหม่", **patch_})
        ok(f"ถอนการรับรอง: ต้องพิมพ์ชื่อและเหตุผล ({word}) = ตอบ 400", code == 400 and word in msg, f"{code} {msg[:60]}")
    w61 = long_post("/api/fea/withdraw", {"id": m61, "by": "วิศวกร ทดสอบ", "note": "แบบเปลี่ยนแล้ว ต้องตรวจใหม่"})
    ev61 = call(f"/api/fea/events?id={m61}")
    ok("ถอนการรับรอง: เพิ่มแถวใหม่ (แถวรับรองเดิมยังอยู่) และไม่มีการรับรองที่มีผลอยู่แล้ว",
       w61["approval"] is None and [x["type"] for x in ev61["events"]] == ["withdraw", "approve"] and ev61["events"][0]["rev"] == 1
       and ev61["approval"] is None and next(m for m in call("/api/fea/models")["models"] if m["id"] == m61)["approval"] is None)
    code, msg = bad_post("/api/fea/withdraw", {"id": m61, "by": "วิศวกร ทดสอบ", "note": "ถอนซ้ำอีกครั้ง"})
    ok("ถอนซ้ำเมื่อไม่มีการรับรองที่มีผลอยู่ = ตอบ 400", code == 400 and "ไม่มีการรับรอง" in msg, f"{code} {msg[:60]}")
    a62 = long_post("/api/fea/approve", {**A61, "rev": 2})
    ok("รับรองฉบับล่าสุดใหม่ได้หลังถอน — ประวัติมีสามแถวเรียงใหม่ก่อน", (a62["approval"] or {}).get("rev") == 2 and [x["type"] for x in a62["events"]] == ["approve", "withdraw", "approve"])
    long_post("/api/fea/withdraw", {"id": m61, "by": "วิศวกร ทดสอบ", "note": "จบการทดสอบ ลบแบบทดสอบ"})
    code, _b, _ct = raw_get("/api/fea/pack?id=99999999")
    ok("เอกสารส่งฝ่ายผลิตของแบบที่ไม่มี = 404 ไม่ใช่ 500", code == 404, str(code))
    print("\n[2.62] ใบบันทึกทดสอบคันแรก และชนิดการวัดของดั้มพ์ / กระบะบนรถ")
    code, ts_b, ts_ct = raw_get(f"/api/fea/testsheet?id={ex61['id']}")
    ts_ex = ts_b.decode("utf-8")
    ok("ใบบันทึกทดสอบคันแรก (ดั้มพ์ ค่าตัวอย่าง): เปิดเป็นหน้า HTML มีหัวข้อชุดยก แถบเตือนค่าตัวอย่าง และไม่มีคำว่าผ่าน",
       code == 200 and ts_ct.startswith("text/html") and "ใบบันทึกทดสอบคันแรก" in ts_ex and "ชุดยกดั้มพ์</h2>" in ts_ex
       and "ค่าตัวอย่างของโปรแกรม" in ts_ex and 'class="band stop"' in ts_ex and "ผ่าน" not in ts_ex and "ไม่มีช่องตัดสิน" in ts_ex, f"{code} {ts_ct}")
    ts1 = call(f"/api/fea/testsheet?id={m61}&rev=1", raw=True).decode("utf-8")
    ts2 = call(f"/api/fea/testsheet?id={m61}", raw=True).decode("utf-8")
    ok("ใบบันทึกทดสอบคันแรก (พื้นเรียบ): ฉบับเก่าบอกว่าไม่ใช่ฉบับล่าสุด · ฉบับล่าสุดไม่มีคำเตือนนั้น · อ้างเลขรายงานของฉบับ · ไม่มีหัวข้อชุดยก",
       "ไม่ใช่ฉบับล่าสุด (ล่าสุดคือ R2)" in ts1 and "-R1" in ts1 and "ไม่ใช่ฉบับล่าสุด" not in ts2 and "-R2" in ts2
       and "ชุดยกดั้มพ์</h2>" not in ts2 and "ยังไม่เคยชั่ง" in ts2 and "จุดอ้างอิงของเกจ" in ts2 and "ผ่าน" not in ts2)
    code, _b, _ct = raw_get("/api/fea/testsheet?id=99999999")
    ok("ใบบันทึกทดสอบคันแรกของแบบที่ไม่มี = 404 ไม่ใช่ 500", code == 404, str(code))
    ok("เอกสารส่งฝ่ายผลิต: มีลิงก์ไปใบบันทึกทดสอบคันแรกของฉบับเดียวกัน",
       f"/api/fea/testsheet?id={m61}&rev=1" in call(f"/api/fea/pack?id={m61}&rev=1", raw=True).decode("utf-8"))
    ml62 = call(f"/api/fea/measures?id={ex61['id']}")
    ok("ผลวัดจริง: ชนิดการวัดมีมุมยกสุดของดั้มพ์ และชั่งเพลาหน้า / หลัง / ทั้งคัน ของรถ",
       all(k in ml62["types"] for k in ("tilt_max", "weigh_front", "weigh_rear", "weigh_vehicle")) and "ตอนเริ่มยก" in ml62["types"]["cyl_pressure"]["label"],
       str(sorted(ml62["types"]))[:120])
    code, msg = bad_post("/api/fea/measure", {"model_id": ex61["id"], "rec": {"date": td61, "type": "tilt_max", "points": [{"name": "T", "values": [120]}]}})
    ok("ผลวัดจริง: มุมยกสุด 120° ถูกปฏิเสธ (400) เป็นภาษาไทย", code == 400 and "มุมยก" in msg, f"{code} {msg[:60]}")
    sm62 = long_post("/api/fea/measure", {"model_id": ex61["id"], "rec": {"date": td61, "type": "tilt_max", "serial_no": "D-API-62", "points": [
        {"name": "T", "type": "tilt_max", "values": [46]}, {"name": "R", "type": "weigh_rear", "values": [1500]}]}})
    cm62 = long_post("/api/fea/measure/compare", {"id": sm62["measure"]["id"]})
    rw62 = {r["name"]: r for r in cm62["rows"]}
    ok("ผลวัดจริง: แบบที่ยังไม่กรอกชุดยกแบบกรรไกรและข้อมูลรถ — มุมยกสุดและน้ำหนักลงเพลาเป็นแถวข้อมูลพร้อมเหตุผล ไม่ตัดสิน",
       rw62["T"]["status"] == "info" and rw62["R"]["status"] == "info" and rw62["R"]["model"] is None and "ข้อมูลรถ" in (rw62["R"].get("note") or "")
       and cm62["status"] not in ("pass", "fail"), cm62["status"])
    rp62 = call(f"/api/fea/report?id={ex61['id']}", raw=True).decode("utf-8")
    ok("รายงาน: ผลวัดที่ยังไม่มีแถวตัดสินได้ ตราเป็นกรอบเทา (ไม่ใช่เขียว)", 'data-stamp="info"' in rp62 and 'data-stamp="pass"' not in rp62)
    call(f"/api/fea/measure?id={sm62['measure']['id']}", "DELETE")
    ok("ลบผลวัดทดสอบของ 2.62 แล้ว", call(f"/api/fea/measures?id={ex61['id']}")["measures"] == [])
    print("\n[2.63] ใบสั่งงานช่างที่เก็บกับฉบับ")
    b63 = {**rsp, "name": "ทดสอบ API 2.63"}
    xn63 = round((b63["cross"]["x"][0] + b63["cross"]["x"][1]) / 2)
    f63 = {**b63, "cross": {**b63["cross"], "x": sorted(b63["cross"]["x"] + [xn63])}}
    w63 = {"mode": "redesign", "focus": "all", "ball": "fix", "base": b63, "fixed": f63, "notes": [], "rule_notes": [],
           "changes": [{"part": "คานขวาง <i>", "from": "5 เส้น", "to": "6 เส้น", "how": "เพิ่มคานขวาง",
                        "detail": {"what": "เพิ่มคานขวาง 1 เส้น", "where": [f"ที่ระยะ {xn63} มม. จากขอบหน้าพื้น"], "check": "วัดจากขอบหน้าพื้น"}}]}
    r63 = long_post("/api/fea/run", {"spec": f63, "save": True, "detail": False, "workorder": w63})
    m63 = r63["id"]
    ok("บันทึกผลพร้อมใบสั่งงานช่างของผู้ช่วย: ตอบกลับบอกว่าเก็บกับฉบับแล้ว (1 ข้อ มีรายการตัดเหล็ก)",
       r63["saved"] and r63["rev"] == 1 and (r63.get("workorder") or {}).get("n") == 1 and r63["workorder"]["rows"] >= 1
       and r63["workorder"]["edited"] is False, str(r63.get("workorder")))
    code, wo_b, wo_ct = raw_get(f"/api/fea/workorder?id={m63}")
    wo63 = wo_b.decode("utf-8")
    ok("ใบสั่งงานช่างของฉบับ: เปิดเป็นหน้า HTML มีเลขรายงาน สิ่งที่ต้องทำ รายการตัดเหล็ก ผังคานขวาง และข้อความถูก escape",
       code == 200 and wo_ct.startswith("text/html") and r63["report_no"] in wo63 and "1. สิ่งที่ต้องทำ" in wo63 and "2. รายการตัดเหล็ก" in wo63
       and "3. ผังตำแหน่งคานขวาง" in wo63 and f"{xn63:,}" in wo63 and "คานขวาง &lt;i&gt;" in wo63 and "<i>" not in wo63
       and "โปรแกรมไม่ได้ตรวจกำลังของรอยเชื่อม" in wo63, f"{code} {wo_ct}")
    pk63 = call(f"/api/fea/pack?id={m63}", raw=True).decode("utf-8")
    ok("เอกสารส่งฝ่ายผลิต: มีใบสั่งงานช่างของฉบับเป็นหน้าต่อ พร้อมลิงก์ใบเดี่ยว",
       "ใบสั่งงานช่าง — แก้แบบก่อนผลิต" in pk63 and "1. สิ่งที่ต้องทำ" in pk63 and f"/api/fea/workorder?id={m63}&rev=1" in pk63 and "data-nowork" not in pk63)
    r63b = long_post("/api/fea/run", {"id": m63, "spec": {**f63, "payload_kg": 240}, "save": True, "detail": False})
    rv63 = {v["rev"]: v.get("work") for v in call(f"/api/fea/revs?id={m63}")["revs"]}
    pk63b = call(f"/api/fea/pack?id={m63}", raw=True).decode("utf-8")
    code, _b, _ct = raw_get(f"/api/fea/workorder?id={m63}")
    code1, _b, _ct = raw_get(f"/api/fea/workorder?id={m63}&rev=1")
    code9, _b, _ct = raw_get("/api/fea/workorder?id=99999999")
    ok("ฉบับถัดไปไม่มีใบสั่งงานของตัวเอง: ประวัติบอกเฉพาะ R1 · เอกสารของ R2 ชี้ไป R1 · ขอใบของ R2 หรือแบบที่ไม่มี = 404",
       r63b["rev"] == 2 and "workorder" not in r63b and rv63 == {1: True, 2: False} and "data-nowork" in pk63b
       and "ใบสั่งงานช่างล่าสุดอยู่กับฉบับ R1" in pk63b and code == 404 and code1 == 200 and code9 == 404, f"{rv63} {code} {code1} {code9}")
    r63c = long_post("/api/fea/run", {"id": m63, "spec": {**f63, "payload_kg": 240}, "save": True, "detail": False, "workorder": {"changes": "x"}})
    ok("ใบสั่งงานที่ข้อมูลผิดรูป: ฉบับยังถูกบันทึก และตอบเหตุที่ไม่ได้เก็บใบ", r63c["saved"] and r63c["rev"] == 3 and "ใบสั่งงานช่าง" in (r63c.get("workorder_err") or ""),
       str(r63c.get("workorder_err")))
    urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/fea/model?id={m63}", method="DELETE"), timeout=10).read()
    ok("ลบแบบทดสอบของ 2.63 แล้ว", not any(m["id"] == m63 for m in call("/api/fea/models")["models"]))
    print("\n[2.64] เฟรมล่างตอนยก · เทบนพื้นเอียงข้าง · ผนังบางโก่งเฉพาะที่")
    d64 = call("/api/fea/defaults?kind=dump")["spec"]
    d64["mesh"] = 150
    d64["lift"].update({"type": "scissor", "hinge_x": 2250, "cyl_x": 800, "tilt_stop": 45,
                        "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160, "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42},
                        "sub_sec": "channel 150x75x6", "sub_mounts": [300, 1100, 1900], "side_slope": 8, "load_off_y": 200, "hinge_span": 800})
    r64 = long_post("/api/fea/run", {"spec": d64, "save": False, "detail": False})
    lt64 = r64.get("lift_through") or {}
    ok("วิเคราะห์ดั้มพ์ที่กรอกเฟรมล่างและมุมเอียงข้าง: ผลมีเฟรมล่างตอนยกและพื้นเอียงข้าง",
       (lt64.get("sub") or {}).get("stress", {}).get("value", 0) > 0 and len(lt64["sub"]["mounts"]) == 3
       and (lt64.get("lateral") or {}).get("slope_src") == "given" and lt64["lateral"]["hinge"]["ratio"] > 1.0, str(lt64.get("sub"))[:200])
    k64 = [q for q in r64["rules"] if str(q.get("key")).startswith(("sub_", "side_s_", "buckle_"))]
    ok("แถวใหม่ของรุ่น 2.64 เป็นแถวข้อมูลทั้งหมด ไม่รวมในผลตัดสิน", len(k64) >= 4 and all(q["status"] == "info" for q in k64), str(len(k64)))
    code64, err64 = bad_post("/api/fea/run", {"spec": {**d64, "lift": {**d64["lift"], "sub_mounts": [500]}}, "save": False, "detail": False})
    ok("จุดยึดเฟรมล่างจุดเดียว: ปฏิเสธพร้อมข้อความไทย", code64 == 400 and "อย่างน้อย 2 จุด" in err64, f"{code64} {err64}")
    rf64 = long_post("/api/fea/run", {"spec": {**rsp, "name": "ทดสอบ API 2.64", "rails": {**rsp["rails"], "sec": "angle 100x90x2"}}, "save": False, "detail": False})
    ok("ผนังบาง: เหล็กฉากขาบางมีผลผนังบางโก่งเฉพาะที่ในคำตอบ", any("ฉาก" in q["sec"] for q in (rf64.get("buckle") or {}).get("rows", [])),
       str((rf64.get("buckle") or {}).get("rows"))[:200])

    print("\n[2.69] เปิดโปรแกรมซ้ำไม่เปิดแท็บใหม่ซ้อน: หน้าเว็บส่งสัญญาณว่ายังเปิดอยู่")
    call("/api/alive?tab=t69a&bye=1")
    a69 = call("/api/alive?tab=t69a")
    s69 = call("/api/state")
    ok("หน้าเว็บส่งสัญญาณแล้ว สถานะโปรแกรมบอกว่ามีหน้าเปิดอยู่", isinstance(s69.get("page_age"), (int, float)) and 0 <= s69["page_age"] < 30,
       str(s69.get("page_age")))
    r69 = call("/api/raise", "POST", {})
    ok("เปิดโปรแกรมซ้ำ: ตัวนับเพิ่มให้หน้าที่เปิดอยู่รู้และบอกผู้ใช้", r69.get("raise") == a69.get("raise", 0) + 1
       and call("/api/alive?tab=t69a").get("raise") == r69.get("raise"), str(r69))
    call("/api/alive?tab=t69a&bye=1")
    ok("ปิดหน้าเว็บแล้ว (ไม่มีแท็บอื่นเปิดอยู่) สถานะกลับเป็นไม่มีหน้าเปิด — เปิดโปรแกรมครั้งหน้าจะเปิดหน้าใหม่",
       call("/api/state").get("page_age") is None, str(call("/api/state").get("page_age")))

    print("\n[2.68] แนะนำตำแหน่งติดตั้งชุดยก")
    n68 = len(call("/api/fea/models")["models"])
    d68 = json.loads(json.dumps(d64))
    d68["lift"].pop("tilt_stop", None)
    d68["lift"].update({"cyl_y": [-200, 200], "bore": 100, "pressure": 160, "cyl_rod": 50, "cyl_min": 500, "cyl_stroke": 350})
    m68 = long_post("/api/fea/mount", {"spec": d68, "opts": {"want": 45, "d_max": 320, "fix": {"hinge": False}}})
    ok("API แนะนำตำแหน่งติดตั้ง: ได้ตำแหน่งแนะนำพร้อมค่าที่จะเติมลงฟอร์ม และตำแหน่งปัจจุบันไว้เทียบ",
       len(m68.get("cands", [])) >= 1 and "lift.cyl_x" in m68["cands"][0]["act"] and m68["now"]["pos"]["cyl_x"] == d68["lift"]["cyl_x"]
       and m68["goal"] == "force", str(len(m68.get("cands", []))))
    c68, e68 = bad_post("/api/fea/mount", {"spec": d68, "opts": {"goal": "tilt", "want": 300}})
    ok("API แนะนำตำแหน่งติดตั้ง: ตัวเลือกนอกช่วงแจ้งเป็นภาษาไทย (400)", c68 == 400 and "มุมยกที่ต้องการ" in e68, f"{c68} {e68[:60]}")
    c68, e68 = bad_post("/api/fea/mount", {"spec": {"kind": "flat"}, "opts": {"want": 40}})
    ok("API แนะนำตำแหน่งติดตั้ง: งานที่ไม่ใช่ดั้มพ์ = 400 บอกเหตุ", c68 == 400 and "กระบะดั้มพ์" in e68, f"{c68} {e68[:60]}")
    ok("API แนะนำตำแหน่งติดตั้ง: ไม่บันทึกอะไรลงทะเบียนแบบ", len(call("/api/fea/models")["models"]) == n68)

    print("\n[2.67] วิเคราะห์เชิงลึก")
    ad67 = r64.get("adv") or {}
    ok("ผลวิเคราะห์จาก API มีวิเคราะห์เชิงลึกครบทุกหัวข้อ (ดั้มพ์มีหัวข้อ 7 จำลองการไหล ตั้งแต่รุ่น 2.71)",
       [q["k"] for q in ad67.get("sections", [])][:6] == ["fatigue", "weld", "buckling", "subframe", "dynamic", "payload"]
       and [q["k"] for q in ad67.get("sections", [])][6:] in ([], ["flow"]), str(len(ad67.get("sections", []))))
    r67 = long_post("/api/fea/run", {"spec": {**d64, "adv": {"trips_day": 30, "brake_g": 0.7, "fat": ""}}, "detail": False})
    ok("ช่องวิเคราะห์เชิงลึก: ค่าที่กรอกถูกเก็บในแบบและใช้คำนวณ ช่องว่างถูกตัดทิ้ง",
       r67["spec"].get("adv") == {"trips_day": 30.0, "brake_g": 0.7} and r67["adv"]["inputs"] == {"trips_day": 30.0, "brake_g": 0.7}, str(r67["spec"].get("adv")))
    ok("ช่องวิเคราะห์เชิงลึก: ผลตัดสินไม่เปลี่ยน", r67["status"] == r64["status"], r67["status"])
    c67, e67 = bad_post("/api/fea/run", {"spec": {**d64, "adv": {"corner_g": 9}}, "detail": False})
    ok("ช่องวิเคราะห์เชิงลึก: ค่านอกช่วงแจ้งเป็นภาษาไทย (400)", c67 == 400 and "ความเร่งด้านข้าง" in e67, f"{c67} {e67[:100]}")
    print("\n[2.71] เบรก/เข้าโค้งในโมเดล · จำลองการไหล · ช่วงคานยาว")
    ck71 = {c["key"]: c for c in r64["cases"]}
    ok("API: ผลวิเคราะห์มีกรณีเบรกและเข้าโค้งในโมเดล เป็นข้อมูล ไม่รวมในผลตัดสิน",
       all(ck71.get(k, {}).get("status") == "info" and ck71[k].get("advisory") for k in ("brake", "corner")), str(sorted(ck71)))
    r71 = long_post("/api/fea/run", {"spec": {**d64, "adv": {"lift_s": 15, "fat_weld": 50, "flow_start": 35, "flow_end": 50}}, "detail": False})
    fl71 = next((q for q in r71["adv"]["sections"] if q["k"] == "flow"), None) or {}
    ok("API: ช่องเวลายกและชั้นรายละเอียดความล้าของรอยเชื่อมถูกเก็บในแบบ หัวข้อจำลองการไหลใช้ค่าที่กรอก",
       r71["spec"]["adv"].get("lift_s") == 15.0 and r71["spec"]["adv"].get("fat_weld") == 50.0 and (fl71.get("sim") or {}).get("lift_s") == 15
       and (fl71.get("sim") or {}).get("fric") == 35 and fl71.get("table"), str(r71["spec"].get("adv")))
    ok("API: ช่องของรุ่น 2.71 ไม่เปลี่ยนผลตัดสิน", r71["status"] == r64["status"], r71["status"])
    c71, e71 = bad_post("/api/fea/run", {"spec": {**d64, "adv": {"lift_s": 900}}, "detail": False})
    ok("API: เวลายกนอกช่วงแจ้งเป็นภาษาไทย (400)", c71 == 400 and "เวลายก" in e71, f"{c71} {e71[:100]}")
    rf71 = long_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 150, "rails": {"x0": "", "x1": None}}, "detail": False})
    ok("API พื้นเรียบ: เว้นช่วงคานยาวว่าง = คานยาวตลอดความยาวพื้น วิเคราะห์ได้",
       rf71.get("status") in ("pass", "marginal", "fail") and "x1" not in rf71["spec"]["rails"] and "x0" not in rf71["spec"]["rails"], str(rf71["spec"]["rails"]))
    print("\n[2.66] ค่าที่ต้องวัดจริง")
    tm66 = r64.get("tomeasure") or {}
    ok("ผลวิเคราะห์มีรายการค่าที่ต้องวัดจริง แยกสามกลุ่ม", [g["k"] for g in tm66.get("groups", [])] == ["shop", "veh", "qc"] and tm66.get("total", 0) > 20, str(tm66.get("count")))
    s66 = long_post("/api/fea/run", {"spec": d64, "save": True, "detail": False})
    m66 = s66["id"]
    st66, pg66, _c66 = raw_get(f"/api/fea/tomeasure?id={m66}")
    stq, pgq, _c66 = raw_get(f"/api/fea/tomeasure?id={m66}&who=qc")
    ok("ใบค่าที่ต้องวัดจริง: เปิดจากฉบับที่บันทึกได้ ทั้งหมดและแยกฝ่าย มีเลขรายงานและช่องวัดได้",
       st66 == 200 and stq == 200 and s66["report_no"] in pg66.decode("utf-8") and "วัดได้" in pg66.decode("utf-8") and len(pgq) < len(pg66)
       and "ฝ่ายตรวจสอบ" in pgq.decode("utf-8"), str(st66))
    ok("ใบค่าที่ต้องวัดจริง: กลุ่มผู้วัดไม่ถูกต้อง = 400 · ไม่พบแบบ = 404",
       raw_get(f"/api/fea/tomeasure?id={m66}&who=zz")[0] == 400 and raw_get("/api/fea/tomeasure?id=999999")[0] == 404)
    call(f"/api/fea/model?id={m66}", "DELETE")
    ok("ลบแบบทดสอบของ 2.66 แล้ว", not any(m["id"] == m66 for m in call("/api/fea/models")["models"]))

    for i_ in (m61, ex61["id"]):
        urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/fea/model?id={i_}", method="DELETE"), timeout=10).read()
    ok("ถอนแล้วลบแบบทดสอบได้ และบันทึกการรับรองของแบบนั้นหายไปด้วย",
       not any(m["id"] in (m61, ex61["id"]) for m in call("/api/fea/models")["models"]) and call(f"/api/fea/events?id={m61}")["events"] == [])

    print("\n[2.70] ตรวจทั้งระบบ: เซิร์ฟเวอร์รับเฉพาะคำขอของหน้าโปรแกรม และตอบค่าที่ผิดรูปเป็นภาษาไทย")
    import http.client

    def raw70(method, path, body=None, headers=None):
        """ส่งคำขอพร้อมหัวข้อที่กำหนดเอง คืน (รหัส, ข้อความผิดพลาด)"""
        c70 = http.client.HTTPConnection("127.0.0.1", 8742, timeout=30)
        try:
            c70.putrequest(method, path, skip_host=True)
            hd = {"Host": "127.0.0.1:8742", "Content-Type": "application/json", **(headers or {})}
            data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
            if data is not None:
                hd["Content-Length"] = str(len(data))
            for k, v in hd.items():
                c70.putheader(k, v)
            c70.endheaders()
            if data is not None:
                c70.send(data)
            r70 = c70.getresponse()
            b70 = r70.read()
            try:
                return r70.status, str(json.loads(b70).get("error", ""))
            except Exception:
                return r70.status, ""
        finally:
            c70.close()

    n70 = len(call("/api/fea/models")["models"])
    g70 = raw70("POST", "/api/raise", {}, {"Origin": "http://evil.example"})
    ok("คำขอเขียนจากหน้าเว็บอื่น (Origin ต่างเครื่อง): ปฏิเสธ 403 พร้อมข้อความไทย", g70[0] == 403 and "หน้าโปรแกรม" in g70[1], str(g70))
    ok("คำขอที่เบราว์เซอร์บอกว่ามาข้ามเว็บ (ไม่มี Origin): ปฏิเสธ 403",
       raw70("POST", "/api/raise", {}, {"Sec-Fetch-Site": "cross-site"})[0] == 403)
    ok("ชื่อเครื่องในคำขอไม่ใช่เครื่องนี้ (กัน DNS rebinding): ปฏิเสธ 403 แม้เป็นคำขออ่าน",
       raw70("GET", "/api/state", None, {"Host": "evil.example:8742"})[0] == 403)
    ok("หน้าโปรแกรมเอง (Origin ของเครื่องนี้) และโปรแกรมอื่นบนเครื่องที่ไม่ส่ง Origin: ใช้ได้ตามเดิม",
       raw70("GET", "/api/state", None, {"Origin": "http://127.0.0.1:8742"})[0] == 200
       and raw70("POST", "/api/raise", {}, {"Origin": "http://localhost:8742", "Host": "localhost:8742"})[0] == 200
       and raw70("POST", "/api/raise", {})[0] == 200)
    b70 = raw70("POST", "/api/fea/run", b"{not json")
    ok("เนื้อคำขอไม่ใช่ JSON: ตอบ 400 เป็นภาษาไทย ไม่ใช่ข้อผิดพลาดภายใน", b70[0] == 400 and b70[1] and "Traceback" not in b70[1], str(b70))
    b70 = raw70("POST", "/api/fea/run", b"[1, 2, 3]")
    ok("เนื้อคำขอเป็น JSON แต่ไม่ใช่ก้อนข้อมูล: ตอบ 400", b70[0] == 400 and bool(b70[1]), str(b70))
    b70 = raw70("POST", "/api/fea/run", b'{"spec": {"kind": "flat", "payload_kg": NaN}}')
    ok("ตัวเลขที่ไม่ใช่จำนวน (NaN): ตอบ 400 ไม่เขียนค่าเสียลงทะเบียน", b70[0] == 400 and bool(b70[1]), str(b70))
    b70 = raw70("GET", "/api/fea/model?id=abc")
    ok("เลขแบบที่ไม่ใช่ตัวเลข: ตอบ 400 เป็นภาษาไทย", b70[0] == 400 and bool(b70[1]), str(b70))
    b70 = raw70("PUT", "/api/state", {})
    ok("คำขอชนิดที่โปรแกรมไม่รับ (PUT): ตอบ 405", b70[0] == 405 and "ไม่รับ" in b70[1], str(b70))
    b70 = bad_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 0}})
    ok("Mesh 0: ตอบ 400 บอกช่วงที่รับ", b70[0] == 400 and "20–200" in b70[1], str(b70))
    c70 = long_post("/api/fea/run", {"spec": {"kind": "flat", "mesh": 900}, "detail": False})
    ok("Mesh 900: ปรับเป็น 200 และบอกในผล (ไม่เปลี่ยนเงียบ)", abs(c70["spec"]["mesh"] - 200) < 1e-9 and "900" in str(c70.get("mesh_clamp_note")),
       str(c70.get("mesh_clamp_note"))[:60])
    # บันทึกทับแบบคนละชนิด (เลขแบบค้างจากข้อมูลชุดอื่น) ต้องไม่ทำ
    t70 = long_post("/api/fea/run", {"spec": {"kind": "trailer", "mesh": 150, "name": "ทดสอบ 2.70"}, "save": True, "detail": False})
    k70 = bad_post("/api/fea/run", {"id": t70["id"], "spec": {"kind": "flat", "mesh": 150, "name": "ทดสอบ 2.70"}, "save": True, "detail": False})
    m70 = next(m for m in call("/api/fea/models")["models"] if m["id"] == t70["id"])
    ok("สั่งบันทึกทับแบบที่เป็นคนละชนิดในทะเบียน: ปฏิเสธ บอกให้บันทึกเป็นแบบใหม่ และแบบเดิมไม่ถูกแตะ",
       k70[0] == 400 and "คนละชนิด" in k70[1] and m70["kind"] == "trailer" and m70["rev"] == t70["rev"], str(k70))
    urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/fea/model?id={t70['id']}", method="DELETE"), timeout=10).read()
    ok("ชุดทดสอบ 2.70 ไม่ทิ้งแบบไว้ในทะเบียน", len(call("/api/fea/models")["models"]) == n70)
    st70 = call("/api/state")
    ok("รุ่นของโปรแกรมที่เซิร์ฟเวอร์บอก ตรงกับรุ่นในโค้ด", st70.get("version") == __import__("rrs_cae").__version__ or bool(EXE), str(st70.get("version")))

    # ---- รุ่น 2.73: ยกเลิกงานคำนวณที่กำลังรัน (POST /api/fea/job/cancel)
    n73 = len(call("/api/fea/models")["models"])
    sp73 = {"kind": "dump"}              # งานยาวพอให้คำสั่งยกเลิกไปถึงก่อนงานจบ (Mesh ตั้งต้น)

    def end73(jid, limit=180.0):
        t_, st_ = time.time(), {"done": False}
        while time.time() - t_ < limit:
            st_ = call(f"/api/fea/job?id={jid}")
            if st_["done"]:
                break
            time.sleep(0.05)
        return st_

    j73 = long_post("/api/fea/run", {"spec": sp73, "save": True, "job": True})
    time.sleep(0.5)
    c73 = long_post("/api/fea/job/cancel", {"id": j73["job"]})
    mid73 = call(f"/api/fea/job?id={j73['job']}")
    s73 = end73(j73["job"])
    ok("ยกเลิกงาน: สั่งยกเลิกงานวิเคราะห์ที่กำลังรัน งานจบด้วย cancelled ไม่มีผล ไม่มีข้อผิดพลาด",
       c73["ok"] and c73["cancelling"] and (mid73["done"] or mid73["cancelling"]) and s73["done"] and s73.get("cancelled") is True
       and not s73.get("result") and not s73.get("error"), str({k_: s73.get(k_) for k_ in ("done", "cancelled", "error")}))
    ok("ยกเลิกงาน: งานที่สั่งบันทึกด้วย ไม่มีแบบถูกบันทึกลงทะเบียน", len(call("/api/fea/models")["models"]) == n73)
    try:
        call(f"/api/fea/job?id={j73['job']}")
        gone73 = False
    except urllib.error.HTTPError as e:
        gone73 = e.code == 404
    ok("ยกเลิกงาน: งานที่ยกเลิกแล้วไม่ค้างในหน่วยความจำ และสั่งยกเลิกซ้ำไม่เป็นข้อผิดพลาด",
       gone73 and long_post("/api/fea/job/cancel", {"id": j73["job"]}) == {"ok": False, "done": True, "cancelling": False}
       and long_post("/api/fea/job/cancel", {"id": "ไม่มีงานนี้"})["ok"] is False and long_post("/api/fea/job/cancel", {})["ok"] is False)
    _j73, a73, _s73 = job_wait("/api/fea/run", {"spec": tsp})
    ok("ยกเลิกงาน: งานถัดไปคำนวณได้ตามปกติ (ไม่มีอะไรล็อกค้าง)", a73["done"] and a73.get("cancelled") is False and not a73["error"]
       and a73["result"]["status"] == sync["status"], str(a73.get("error")))
    # งานที่ยังรอคิว: ยกเลิกได้ทันที งานที่รันอยู่ก่อนหน้าไม่ถูกกระทบ
    q1 = long_post("/api/fea/run", {"spec": sp73, "job": True})
    q2 = long_post("/api/fea/run", {"spec": sp73, "job": True})
    time.sleep(0.4)
    long_post("/api/fea/job/cancel", {"id": q2["job"]})
    e2 = end73(q2["job"], 30.0)
    e1 = end73(q1["job"])
    ok("ยกเลิกงาน: งานที่รอคิวอยู่ถูกยกเลิกได้ งานที่รันอยู่ก่อนหน้าเดินต่อจนได้ผล",
       e2["done"] and e2.get("cancelled") is True and not e2.get("result")
       and e1["done"] and e1.get("cancelled") is False and not e1["error"] and e1["result"]["status"] in ("pass", "warn", "fail"),
       str((e2.get("cancelled"), e1.get("cancelled"), e1.get("error"))))
    # ผู้ช่วยแก้แบบ (หลายรอบคำนวณ): หยุดกลางทางได้ ไม่มีข้อเสนอค้าง
    ja73 = long_post("/api/fea/advise", {"spec": weak, "mode": "retrofit"})
    time.sleep(1.0)
    long_post("/api/fea/job/cancel", {"id": ja73["job"]})
    ea73 = end73(ja73["job"])
    ok("ยกเลิกงาน: ผู้ช่วยแก้แบบหยุดกลางทางได้ ไม่มีข้อเสนอและไม่มีข้อผิดพลาด",
       ea73["done"] and ea73.get("cancelled") is True and not ea73.get("result") and not ea73.get("error"), str(ea73.get("error")))
    sy73 = long_post("/api/fea/run", {"spec": tsp})
    ok("ยกเลิกงาน: หลังยกเลิกหลายงาน คำขอแบบรอคำตอบยังได้ผลเท่าเดิม ทะเบียนแบบไม่เปลี่ยน",
       sy73["status"] == sync["status"] and abs(sy73["worst"]["util"] - sync["worst"]["util"]) <= 1e-9 * max(1.0, sync["worst"]["util"])
       and len(call("/api/fea/models")["models"]) == n73)

    print("\n[2.76] แท็บผู้ช่วย AI — คุยกับเซิร์ฟเวอร์ Claude จำลองในเครื่องเท่านั้น ไม่ออกอินเทอร์เน็ต ไม่ใช้กุญแจจริง")

    def ai_post(path, body):
        try:
            return 200, long_post(path, body)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def ai_ask(text, ctx=None, conv=None, wait=180.0):
        code, r = ai_post("/api/ai/send", {"text": text, "conversation": conv, "context": ctx or {}})
        evs, n, t0 = [], 0, time.time()
        while code == 200 and time.time() - t0 < wait:
            p = call(f"/api/ai/poll?id={r['turn']}&since={n}")
            evs += p["events"]
            n = p["next"]
            if p["done"]:
                break
            time.sleep(0.1)
        return code, r, evs

    def ai_kinds(evs):
        return [e["t"] for e in evs]

    def ai_text(evs):
        return "".join(e["d"] for e in evs if e["t"] == "text")

    def fake_requests():
        with urllib.request.urlopen(FAKE_URL + "/_requests", timeout=20) as resp:
            return json.loads(resp.read())["requests"]

    ai0 = call("/api/ai/status")
    ok("ผู้ช่วย AI: ถามสถานะได้เสมอ ยังไม่ตั้งค่า = ยังใช้ไม่ได้ และรายการรุ่นโมเดลมีค่าตั้งต้น",
       ai0["configured"] is False and ai0["custom_url"] is True and ai0["busy"] is False
       and ai0["model"] in [m["id"] for m in ai0["models"]] and len(ai0["models"]) >= 3, json.dumps(ai0, ensure_ascii=False)[:300])
    ok("ผู้ช่วย AI: หาคู่มือครบทั้งสามเล่ม (ผู้ช่วยค้นคู่มือได้แม้ในตัวโปรแกรมที่แพ็กแล้ว)",
       ai0.get("manual_books") == ["app", "fea", "measure"], str(ai0.get("manual_books")))
    AI_SDK = bool(ai0["sdk"])
    if not AI_SDK and (EXE or os.environ.get("CI")):
        ok("ผู้ช่วย AI: ชุดเชื่อมต่อ Claude (แพ็กเกจ anthropic) ติดมากับโปรแกรม", False, "status.sdk = False")
    if ai0["key_stored"]:
        # เครื่องของผู้พัฒนาที่ตั้งกุญแจจริงไว้ในโฟลเดอร์ข้อมูลนี้: ไม่แตะกุญแจ ไม่ทดสอบต่อ (บน CI ต้องไม่มีกุญแจค้าง)
        ok("ผู้ช่วย AI: ไม่มีกุญแจค้างในโฟลเดอร์ข้อมูลก่อนทดสอบ", not (EXE or os.environ.get("CI")), "พบกุญแจที่เก็บไว้ — ข้ามการทดสอบผู้ช่วย AI")
        print("  ข้าม: มีกุญแจ API เก็บอยู่ในโฟลเดอร์ข้อมูลนี้ ชุดทดสอบไม่แตะกุญแจจริง")
    else:
        try:
            n_before = len(fake_requests())
            code, r = ai_post("/api/ai/send", {"text": "สวัสดี"})
            ok("ผู้ช่วย AI: ยังไม่ตั้งกุญแจ ส่งคำถามไม่ได้ ตอบเป็นภาษาไทย และไม่มีอะไรออกจากโปรแกรม",
               code == 400 and bool(r.get("error")) and len(fake_requests()) == n_before, str((code, r)))
            code, r = ai_post("/api/ai/settings", {"key": "has space"})
            ok("ผู้ช่วย AI: กุญแจที่มีช่องว่างถูกปฏิเสธ", code == 400, str((code, r)))
            code, r = ai_post("/api/ai/settings", {"key": "bad-key"})
            ok("ผู้ช่วย AI: บันทึกกุญแจได้ สถานะบอกแค่ 4 ตัวท้าย ไม่คืนตัวกุญแจ",
               code == 200 and r["configured"] is True and r["source"] == "file" and r["key_stored"] is True
               and r["key_tail"] == "-key" and "bad-key" not in json.dumps(r), json.dumps(r, ensure_ascii=False)[:200])
            if AI_SDK:
                code, r = ai_post("/api/ai/test", {})
                ok("ผู้ช่วย AI: ทดสอบการเชื่อมต่อด้วยกุญแจผิด ได้ข้อความภาษาไทย ไม่มีตัวกุญแจในข้อความ",
                   code == 400 and "กุญแจ" in r.get("error", "") and "bad-key" not in r.get("error", ""), str((code, r)))
                code, r, evs = ai_ask("สวัสดี")
                ok("ผู้ช่วย AI: ถามด้วยกุญแจผิด จบด้วยข้อผิดพลาดเรื่องกุญแจ ไม่ค้าง",
                   code == 200 and any(e["t"] == "error" and e.get("code") == "auth" for e in evs)
                   and ai_kinds(evs)[-1] == "done" and evs[-1]["stop"] == "error", str(ai_kinds(evs)))
            code, r = ai_post("/api/ai/settings", {"key": "test-key-0001", "model": "claude-opus-5-6", "effort": "low"})
            ok("ผู้ช่วย AI: เปลี่ยนกุญแจ รุ่นโมเดล และระดับการคิดได้",
               code == 200 and r["model"] == "claude-opus-5-6" and r["effort"] == "low" and r["key_tail"] == "0001", str((code, r.get("model"))))
            code, r = ai_post("/api/ai/settings", {"model": "gpt-x"})
            ok("ผู้ช่วย AI: รุ่นโมเดลนอกรายการถูกปฏิเสธ", code == 400, str((code, r)))
            # ตัวกุญแจต้องไม่ออกทางไหนเลย: สถานะโปรแกรม สถานะผู้ช่วย ไฟล์สำรอง
            zai = _zf.ZipFile(_io.BytesIO(call("/api/backup", raw=True)))
            ok("ผู้ช่วย AI: ตัวกุญแจไม่อยู่ในสถานะของโปรแกรม และไม่อยู่ในไฟล์สำรอง (ทั้งชื่อไฟล์และเนื้อไฟล์)",
               "test-key-0001" not in json.dumps(call("/api/state")) and "test-key-0001" not in json.dumps(call("/api/ai/status"))
               and not any("ai_key" in n for n in zai.namelist())
               and not any(b"test-key-0001" in zai.read(n) for n in zai.namelist()), str([n for n in zai.namelist() if "ai" in n.lower()][:5]))
            if not AI_SDK:
                code, r = ai_post("/api/ai/send", {"text": "สวัสดี"})
                ok("ผู้ช่วย AI: เครื่องที่ไม่มีแพ็กเกจ anthropic ส่งคำถามไม่ได้ และบอกเหตุเป็นภาษาไทย", code == 400 and bool(r.get("error")), str((code, r)))
                print("  ข้าม: เครื่องนี้ไม่มีแพ็กเกจ anthropic — ไม่ได้ทดสอบการสนทนา (pip install anthropic แล้วรันใหม่)")
            else:
                code, r = ai_post("/api/ai/test", {})
                ok("ผู้ช่วย AI: ทดสอบการเชื่อมต่อผ่าน", code == 200 and r.get("ok") is True, str((code, r)))
                code, r, evs = ai_ask("สวัสดี")
                aconv = r.get("conversation")
                ok("ผู้ช่วย AI: ถามตอบธรรมดา ได้ข้อความทยอยมา ยอดโทเคน และจบปกติ",
                   code == 200 and "คำตอบจำลอง" in ai_text(evs) and "usage" in ai_kinds(evs) and "think" in ai_kinds(evs)
                   and ai_kinds(evs)[-1] == "done" and evs[-1]["stop"] == "end", str(ai_kinds(evs)))
                aspec = call("/api/fea/defaults?kind=flat")["spec"]
                actx = {"spec": dict(aspec, customer="ลูกค้าลับ จำกัด", so_no="SO-SECRET-776"), "id": None, "dirty": True}
                code, r, evs = ai_ask("[tool] ดูแบบ", actx, aconv)
                ok("ผู้ช่วย AI: ผู้ช่วยเรียกเครื่องมืออ่านแบบบนหน้าจอได้ และคุยต่อในบทสนทนาเดิม",
                   "tool" in ai_kinds(evs) and any(e["t"] == "tool_done" and e["ok"] for e in evs) and "สำเร็จ" in ai_text(evs)
                   and r.get("conversation") == aconv and not r.get("restarted"), str((ai_kinds(evs), ai_text(evs)[:120])))
                code, r, evs = ai_ask("[card] ลองลดน้ำหนัก", actx, aconv)
                acards = [e["card"] for e in evs if e["t"] == "card"]
                ok("ผู้ช่วย AI: ลองเปลี่ยนค่าแล้วคำนวณจริง และเสนอเป็นการ์ดพร้อมผลก่อน–หลัง",
                   len(acards) == 1 and acards[0]["after"]["status"] and acards[0]["before"]["status"]
                   and acards[0]["changes"] == [{"path": "payload_kg", "value": 1500}],
                   str([e for e in evs if e["t"] in ("tool_done", "error")])[:300])
                if acards:
                    code, r2 = ai_post("/api/ai/apply", {"spec": aspec, "changes": acards[0]["changes"]})
                    ok("ผู้ช่วย AI: กดใช้การ์ด = โปรแกรมคืนแบบใหม่ให้หน้าจอ (ผู้ช่วยแก้แบบเองไม่ได้) พร้อมรายการที่เปลี่ยน",
                       code == 200 and r2["spec"]["payload_kg"] == 1500 and aspec["payload_kg"] != 1500 and len(r2["changes"]) == 1, str((code, r2.get("changes"))))
                code, r2 = ai_post("/api/ai/apply", {"spec": aspec, "changes": [{"path": "limits.sf", "value": 1.0}]})
                ok("ผู้ช่วย AI: ข้อเสนอที่แตะเกณฑ์ตัดสินถูกปฏิเสธ", code == 400 and bool(r2.get("error")), str((code, r2)))
                code, r, evs = ai_ask("[badtool] x", actx, aconv)
                ok("ผู้ช่วย AI: ผู้ช่วยขอเปลี่ยนค่านอกรายการที่อนุญาต เครื่องมือปฏิเสธ และรอบนั้นจบได้",
                   any(e["t"] == "tool_done" and e["ok"] is False for e in evs) and evs[-1].get("stop") == "end", str(ai_kinds(evs)))
                # ตอบได้ทีละคำถาม · หยุดกลางทางได้
                code, r = ai_post("/api/ai/send", {"text": "[slow] x", "conversation": aconv, "context": actx})
                time.sleep(0.6)
                ast = call("/api/ai/status")
                code2, r2 = ai_post("/api/ai/send", {"text": "ซ้อน", "conversation": aconv})
                code3, r3 = ai_post("/api/ai/settings", {"model": "claude-sonnet-5-6"})
                t0 = time.time()
                ai_post("/api/ai/stop", {"id": r["turn"]})
                p = {"done": False, "events": []}
                while time.time() - t0 < 20 and not p["done"]:
                    p = call(f"/api/ai/poll?id={r['turn']}&since=0")
                    time.sleep(0.1)
                ok("ผู้ช่วย AI: ระหว่างตอบ ส่งคำถามซ้อนและเปลี่ยนการตั้งค่าไม่ได้ (409) · กดหยุดแล้วจบทันที",
                   ast["busy"] and ast["turn"] == r["turn"] and code2 == 409 and code3 == 409
                   and p["done"] and p["events"][-1].get("stop") == "cancel", str((code2, code3, ai_kinds(p["events"])[-3:])))
                code, r, evs = ai_ask("หลังหยุด", actx, aconv)
                ok("ผู้ช่วย AI: หลังกดหยุด บทสนทนายังใช้ต่อได้", code == 200 and evs[-1].get("stop") == "end", str(ai_kinds(evs)))
                alog = call(f"/api/ai/conversation?id={aconv}")
                ok("ผู้ช่วย AI: โหลดหน้าใหม่ได้บทสนทนาเดิมคืน (คำถาม คำตอบ การ์ด ยอดใช้)",
                   alog.get("found") and len(alog["log"]) >= 6 and alog["log"][0]["q"] == "สวัสดี"
                   and any(x.get("cards") for x in alog["log"]) and alog["usage"]["in"] > 0, str(len(alog.get("log", []))))
                # สิ่งที่ออกจากโปรแกรมจริง (อ่านจากเซิร์ฟเวอร์จำลอง)
                areq = fake_requests()
                alast = areq[-1]["body"]
                anames = [t["name"] for t in alast["tools"]]
                ok("ผู้ช่วย AI: คำขอที่ส่งออกใช้รุ่นและระดับการคิดที่เลือก แบบสตรีม เครื่องมือเรียงคงที่ และเปิดรุ่นสำรอง",
                   alast["model"] == "claude-opus-5-6" and alast["stream"] is True and alast["output_config"] == {"effort": "low"}
                   and alast["thinking"]["type"] == "adaptive" and anames == sorted(anames) and len(anames) >= 8
                   and all(t.get("eager_input_streaming") for t in alast["tools"]) and alast.get("fallbacks") == "default"
                   and "server-side-fallback" in areq[-1]["beta"], str((alast["model"], alast.get("output_config"), areq[-1]["beta"])))
                ok("ผู้ช่วย AI: กุญแจที่โปรแกรมเก็บไว้ถูกอ่านกลับมาครบและตรงกับที่วาง (บน Windows = ผ่านการเข้ารหัสของระบบไปกลับ)",
                   areq[-1]["key"] == {"tail": "0001", "len": len("test-key-0001")}, str(areq[-1]["key"]))
                ablob = json.dumps(areq, ensure_ascii=False)
                ok("ผู้ช่วย AI: ชื่อลูกค้าและเลขที่ใบสั่งขายของแบบบนหน้าจอไม่ถูกส่งออก และไม่มีตัวกุญแจในเนื้อคำขอ",
                   "ลูกค้าลับ" not in ablob and "SO-SECRET-776" not in ablob and "test-key-0001" not in ablob
                   and "สถานะหน้าจอ" in ablob)
                ok("ผู้ช่วย AI: คำสั่งระบบและรายการเครื่องมือเหมือนกันทุกคำขอ (ใช้แคชได้ และไม่มีข้อมูลของแบบปนอยู่)",
                   len({json.dumps([x["body"]["system"], x["body"]["tools"]], sort_keys=True, ensure_ascii=False) for x in areq}) == 1)
                ai_post("/api/ai/new", {"conversation": aconv})
                ok("ผู้ช่วย AI: เริ่มบทสนทนาใหม่ = ของเดิมถูกทิ้ง", call(f"/api/ai/conversation?id={aconv}") == {"found": False})
        finally:
            # ต้องลบกุญแจทดสอบเสมอ — ชุดทดสอบหน้าจอใช้โฟลเดอร์ข้อมูลเดียวกันและคาดว่ายังไม่ตั้งค่า
            for _ in range(100):
                if not call("/api/ai/status")["busy"]:
                    break
                time.sleep(0.1)
            code, r = ai_post("/api/ai/settings", {"clear_key": True})
            ok("ผู้ช่วย AI: ลบกุญแจได้ กลับเป็นยังไม่ตั้งค่า", code == 200 and r["configured"] is False and r["key_stored"] is False, str((code, r.get("source"))))

finally:
    FAKE.shutdown()
    if os.name == "nt":       # .exe ไฟล์เดียวมีโปรเซสลูก ต้องปิดทั้งต้นไม้
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()

print(f"\n{'=' * 70}\nผ่าน {len(PASS)} ข้อ ไม่ผ่าน {len(FAIL)} ข้อ")
for x in FAIL:
    print("  ไม่ผ่าน:", x)
sys.exit(1 if FAIL else 0)
