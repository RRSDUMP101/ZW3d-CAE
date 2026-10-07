"""ทดสอบแพ็กเกจ ZW3D WuKong 2027 และการตรวจรายงานจาก add-on

รัน: python -m rrs_cae.tests.test_zw3d

ถ้าตั้ง ZW3D_API_INCLUDE เป็นโฟลเดอร์ header ของ ZW3D 2027
(สร้างด้วย python rrs_cae/zw3d_addon/tools/zw3d_headers.py <โฟลเดอร์>) และมี g++
ชุดนี้จะคอมไพล์ add-on กับ API จำลอง รันจริง แล้วตรวจรายงานที่ได้ด้วย
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rrs_cae import service                    # noqa: E402
from rrs_cae.db import repo                    # noqa: E402
from rrs_cae.export import zw3d as zx          # noqa: E402

PASS, FAIL, SKIP = [], [], []


def ok(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}{('  ' + extra) if extra else ''}")


def report_from(pkg, **over):
    """รายงานแบบเดียวกับที่ add-on เขียน (RRSMaterialSync สำเร็จทุกขั้น)"""
    rep = {"schema": zx.REPORT_SCHEMA, "addon_version": "1.0.0",
           "command": "RRSMaterialSync", "study": pkg["study"]["name"],
           "zw3d_file": "champ_floor", "created_at": "2026-10-07T10:00:00",
           "assigned": pkg["assign"], "assign_status": "ok",
           "sheet_metal_status": "ok",
           "sheet_metal_thickness_mm": f"{pkg['study']['thickness_mm']:g}",
           "mass_status": "ok", "mass_kg": "21.5", "part_material": pkg["assign"]}
    rep.update(over.pop("report", {}))
    L = ["; test", "[report]"] + [f"{k}={v}" for k, v in rep.items()]
    units = over.pop("units", {})
    values = over.pop("values", {})
    for i, m in enumerate(pkg["materials"], 1):
        L += ["", f"[material.{i}]", f"name={m['name']}",
              f"status={over.get('status', 'created')}"]
        for k, v in m["values"].items():
            v = values.get((m["name"], k), v)
            L += [f"{k}={v:.10g}", f"{k}_unit={units.get(k, 'Pa' if k.endswith('_pa') else '')}"]
    return "\r\n".join(L) + "\r\n"


tmp = tempfile.mkdtemp()
try:
    db = Path(tmp) / "rrs.db"
    shutil.copy(ROOT / "rrs_cae" / "data" / "rrs.db", db)
    con = repo.connect(db)
    repo.init(con)
    st = service.design_state(con)
    gm = service.grade_map(con)
    pkg = zx.package(st, gm)

    print("\n[1] แพ็กเกจที่ส่งไป ZW3D")
    names = [m["name"] for m in pkg["materials"]]
    ok("มีวัสดุ STD และ CERT", names == ["SS400_STD_DESIGN", "SS400_CERT_H909940"], str(names))
    ok("กำหนดวัสดุออกแบบ = STD", pkg["assign"] == "SS400_STD_DESIGN")
    std = pkg["materials"][0]["values"]
    ok("E เป็น Pa (206 GPa)", abs(std["elastic_modulus_pa"] - 2.06e11) < 1)
    ok("Yield STD 245 MPa เป็น Pa", abs(std["yield_strength_pa"] - 245e6) < 1)
    ok("Yield CERT มาจาก Heat ที่ YS ต่ำสุด (292 MPa)",
       abs(pkg["materials"][1]["values"]["yield_strength_pa"] - 292e6) < 1)
    ok("Density 7850 kg/m³", std["density_kg_m3"] == 7850)
    ok("Pressure ตรงกับหน้าคำนวณโหลด",
       abs(pkg["study"]["pressure_mpa"] - st["load"]["selected"]["p_design"]) < 1e-12)
    ok("คานรองพื้น 8 ตัวที่ระยะ 400 มม.", pkg["study"]["cross_members"] == 8)
    autos = [s["key"] for s in pkg["steps"] if s["mode"] == "auto"]
    manual = [s["key"] for s in pkg["steps"] if s["mode"] == "manual"]
    ok("add-on ทำเฉพาะวัสดุ ความหนา มวล", autos == ["material", "assign", "thickness", "mass"],
       str(autos))
    ok("Simulation ทั้งหมดยังเป็นงานมือ",
       manual == ["study", "shell", "constraint", "pressure", "gravity", "mesh", "run"])

    print("\n[2] ไฟล์ rrs_zw3d.ini")
    ini = zx.ini_text(pkg)
    ok("ASCII ล้วน", all(ord(c) < 128 for c in ini))
    ok("บรรทัดจบด้วย CRLF", "\r\n" in ini and "\n" not in ini.replace("\r\n", ""))
    p = zx.parse_ini(ini)
    ok("schema ถูกต้อง", p["package"]["schema"] == zx.SCHEMA)
    ok("อ่านกลับได้ครบ 2 วัสดุ", p["package"]["material_count"] == "2"
       and p["material.2"]["name"] == "SS400_CERT_H909940")
    ok("ตัวเลขอ่านกลับได้ตรง", float(p["material.1"]["elastic_modulus_pa"]) == 2.06e11)
    bad = dict(pkg, materials=[dict(pkg["materials"][0], name="เหล็ก")])
    bad["problems"] = ["ชื่อไม่ใช่ ASCII"]
    try:
        zx.ini_text(bad)
        ok("ชื่อวัสดุภาษาไทยต้องถูกปฏิเสธ", False)
    except ValueError:
        ok("ชื่อวัสดุภาษาไทยต้องถูกปฏิเสธ", True)
    rows = [{"name": "เหล็กพิเศษ", "grade_name": "SS400", "src": "STD", "df_mat": 1.5}]
    st2 = dict(st, materials=rows)
    ok("package() แจ้งปัญหาชื่อไม่ใช่ ASCII", zx.package(st2, gm)["problems"] != [])

    print("\n[3] ตรวจรายงานจาก add-on")
    r = zx.evaluate_report(report_from(pkg), pkg)
    ok("รายงานครบถ้วนผ่าน", r["ok"], str([c for c in r["checks"] if not c["ok"]]))
    ok("อ่านมวล 21.5 kg", r["mass_kg"] == 21.5)
    r = zx.evaluate_report(report_from(pkg, units={"elastic_modulus_pa": "MPa"},
                                       values={("SS400_STD_DESIGN", "elastic_modulus_pa"): 206000.0,
                                               ("SS400_CERT_H909940", "elastic_modulus_pa"): 206000.0}),
                           pkg)
    ok("ค่าที่ ZW3D คืนเป็น MPa แปลงหน่วยแล้วผ่าน", r["ok"])
    r = zx.evaluate_report(report_from(pkg, values={("SS400_STD_DESIGN", "yield_strength_pa"): 235e6}),
                           pkg)
    ok("Yield ที่ ZW3D เก็บไม่ตรงต้องไม่ผ่าน", not r["ok"])
    r = zx.evaluate_report(report_from(pkg, report={"sheet_metal_thickness_mm": "2.5"}), pkg)
    ok("ความหนาโมเดลไม่ตรงแบบต้องไม่ผ่าน", not r["ok"]
       and any(c["key"] == "thickness" and c["ok"] is False for c in r["checks"]))
    r = zx.evaluate_report(report_from(pkg, report={"study": "Floor_t3_S300"}), pkg)
    ok("รายงานของ Study อื่นต้องไม่ผ่าน", not r["ok"])
    r = zx.evaluate_report(report_from(pkg, status="error:create:-10000"), pkg)
    ok("สร้างวัสดุไม่สำเร็จต้องไม่ผ่าน", not r["ok"])
    r = zx.evaluate_report(report_from(pkg, report={"assign_status": "error:assign:-10000"}), pkg)
    ok("กำหนดวัสดุไม่สำเร็จต้องไม่ผ่าน", not r["ok"])
    model_only = "[report]\r\nschema=rrs-zw3d-report/1\r\ncommand=RRSModelCheck\r\n" \
                 "study=Floor_t2_S400\r\nsheet_metal_thickness_mm=2\r\nmass_kg=20\r\n"
    r = zx.evaluate_report(model_only, pkg)
    ok("รายงาน RRSModelCheck (ไม่มีส่วนวัสดุ) ผ่าน", r["ok"], str(r["checks"]))
    for text, name in (("hello", "ไม่ใช่รายงาน"),
                       ("[report]\nschema=other/9\n", "schema ผิด")):
        try:
            zx.evaluate_report(text, pkg)
            ok(f"{name} ต้องถูกปฏิเสธ", False)
        except ValueError:
            ok(f"{name} ต้องถูกปฏิเสธ", True)

    print("\n[4] add-on C++ กับ API จำลอง")
    inc = os.environ.get("ZW3D_API_INCLUDE")
    gxx = shutil.which("g++")
    if not inc or not gxx:
        SKIP.append("addon")
        print("  ข้าม — ตั้ง ZW3D_API_INCLUDE และติดตั้ง g++ เพื่อทดสอบส่วนนี้")
    else:
        addon = ROOT / "rrs_cae" / "zw3d_addon"
        exe = Path(tmp) / "fake_zw3d"
        b = subprocess.run([gxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", f"-I{addon}",
                            f"-I{inc}", str(addon / "RRSZW3D.cpp"),
                            str(addon / "test" / "fake_zw3d.cpp"), "-o", str(exe)],
                           capture_output=True, text=True)
        ok("คอมไพล์กับ header ZW3D 2027 ไม่มี warning", b.returncode == 0, b.stderr[:800])
        if b.returncode == 0:
            pkg_path = Path(tmp) / zx.INI_NAME
            pkg_path.write_text(ini, encoding="ascii", newline="")
            run = subprocess.run([str(exe), str(pkg_path)], capture_output=True, text=True)
            ok("RRSMaterialSync รันสำเร็จสองรอบ (สร้าง แล้วอัปเดต)", run.returncode == 0,
               run.stdout[-500:])
            rep_path = Path(tmp) / zx.REPORT_NAME
            ok("เขียนรายงานข้างไฟล์แพ็กเกจ", rep_path.is_file())
            if rep_path.is_file():
                r = zx.evaluate_report(rep_path.read_text(encoding="utf-8"), pkg)
                ok("รายงานจาก add-on ผ่านการตรวจ", r["ok"],
                   str([c for c in r["checks"] if not c["ok"]]))
                ok("รอบสองเป็นการอัปเดตวัสดุเดิม",
                   all(m["status"] == "updated" for m in r["materials"]))
    con.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{'=' * 70}\nผ่าน {len(PASS)} ข้อ ไม่ผ่าน {len(FAIL)} ข้อ"
      + (f" ข้าม {len(SKIP)} ส่วน" if SKIP else ""))
for x in FAIL:
    print("  ไม่ผ่าน:", x)
sys.exit(1 if FAIL else 0)
