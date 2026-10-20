"""ชุดทดสอบตามเอกสารแผนงาน — รันด้วย: python -m rrs_cae.tests.test_calc"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from rrs_cae.calc import chemistry, load, plate   # noqa: E402
from rrs_cae.db import grades                      # noqa: E402

SS400 = next(g for g in grades.as_dicts() if g["name"] == "SS400")
BODY = {"len_mm": 2670, "wid_mm": 1960, "ht_mm": 300,
        "payload_kg": 1800, "df": 1.5, "cargo_key": "sand"}

PASS, FAIL = [], []


def check(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append(name)
    mark = "ok  " if ok else "FAIL"
    print(f"  {mark} {name:<52} ได้ {got:>12.5f}  ต้องการ {want:g} ±{tol:g}")


def check_eq(name, got, want):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print(f"  {'ok  ' if ok else 'FAIL'} {name:<52} ได้ {got!r:>12}  ต้องการ {want!r}")


print("\n[1] เคมี — CE IIW ของ Heat 901000 (ใบเซอร์ให้ 0.14)")
h901000 = {"c": .06, "si": .18, "mn": .38, "p": .011, "s": .002, "cr": .04,
           "mo": 0, "ni": .05, "cu": .12, "v": 0, "b": .0003, "ce_cert": .14}
check("CE IIW คำนวณ", chemistry.ce_iiw(h901000), 0.143, 0.001)
check_eq("เทียบกับใบเซอร์แล้วตรงกัน", chemistry.ce_check(h901000)["ok"], True)

print("\n[2] เคมี — จับการคีย์ผิด (Mn .53 แทน .38)")
bad = dict(h901000, mn=.53)
check_eq("ต้องจับได้ว่าไม่ตรง", chemistry.ce_check(bad)["ok"], False)

print("\n[3] ตรวจรับ — YS ต่ำกว่าสเปกต้องไม่ผ่าน")
check_eq("YS 240 ต่ำกว่า 245", chemistry.spec_check(
    {"ys": 240, "ts": 420, "el": 30}, SS400)["ok"], False)
check_eq("YS 328 ผ่าน", chemistry.spec_check(
    {"ys": 328, "ts": 424, "el": 38}, SS400)["ok"], True)
check_eq("TS 520 เกินค่าสูงสุด 510", chemistry.spec_check(
    {"ys": 328, "ts": 520, "el": 38}, SS400)["ok"], False)

print("\n[4] ขนาดกระบะ 1,960 x 2,670 x 300 บรรทุก 1,800 กก.")
geo = load.geometry(BODY)
check("พื้นที่พื้น (ตร.ม.)", geo["area_m2"], 5.233, 0.001)
check("ความจุ (ลบ.ม.)", geo["volume_m3"], 1.570, 0.001)
check("ความหนาแน่นสูงสุดที่ไม่เกินพิกัด", geo["rho_max"], 1147, 1)

print("\n[5] Pressure แต่ละกรณีบรรทุก (DF 1.5)")
cs = {c["key"]: c for c in load.cases(BODY)}
check("พิกัด 1.8 ตัน — น้ำหนัก", cs["rated"]["mass_kg"], 1800, 1)
check("พิกัด 1.8 ตัน — Pressure ออกแบบ", cs["rated"]["p_design"], 0.00506, 0.00002)
check("ทรายแห้งเต็มขอบ — น้ำหนัก", cs["sand"]["mass_kg"], 2355, 1)
check("ทรายแห้งเต็มขอบ — Pressure ออกแบบ", cs["sand"]["p_design"], 0.00662, 0.00002)
check("กรวดชื้นเต็มขอบ — Pressure ออกแบบ", cs["wet"]["p_design"], 0.00795, 0.00002)

print("\n[6] แผ่นพื้น ที่ Pressure 0.00662 MPa")
p = cs["sand"]["p_design"]
a = plate.evaluate(p, 400, 2.0, SS400, 1.5)
check("t 2.0 / คาน 400 — ความเค้นต่ำ", a["stress_lo"], 132, 1)
check("t 2.0 / คาน 400 — ความเค้นสูง", a["stress_hi"], 199, 1)
check("t 2.0 / คาน 400 — ยุบต่ำ", a["defl_lo"], 3.2, 0.1)
check("t 2.0 / คาน 400 — ยุบสูง", a["defl_hi"], 16.1, 0.1)
# ขอบล่าง 132 ยังผ่านเกณฑ์ 163 แต่ขอบบน 199 ไม่ผ่าน จึงเป็น "ก้ำกึ่ง"
check_eq("t 2.0 / คาน 400 — ผลประเมิน", a["verdict"], "marginal")
# เกินเกณฑ์จริงต้องเป็นตอนที่แม้ขอบล่างก็ไม่ผ่าน
check_eq("t 2.0 / คาน 500 — เกินเกณฑ์",
         plate.evaluate(p, 500, 2.0, SS400, 1.5)["verdict"], "fail")
check_eq("t 2.0 ยุบเกิน 2 เท่าความหนา ต้องเตือน Large Displacement",
         a["large_displacement"], True)

b = plate.evaluate(p, 300, 2.0, SS400, 1.5)
check("t 2.0 / คาน 300 — ความเค้นต่ำ", b["stress_lo"], 74, 1)
check("t 2.0 / คาน 300 — ความเค้นสูง", b["stress_hi"], 112, 1)
check_eq("t 2.0 / คาน 300 — ผลประเมิน", b["verdict"], "pass")

c3 = plate.evaluate(p, 400, 3.0, SS400, 1.5)
check("t 3.0 / คาน 400 — ความเค้นสูง", c3["stress_hi"], 88, 1)
check_eq("t 3.0 / คาน 400 — ผลประเมิน", c3["verdict"], "pass")

print("\n[7] เกณฑ์ความเค้น SS400 ที่ DF 1.5")
check("Allowable", plate.allowable(SS400["ys_min"], 1.5), 163.3, 0.1)

print("\n[8] ตารางและข้อเสนอ")
m = plate.matrix(p, SS400, 1.5)
check_eq("ตารางครบ 36 ช่อง", len(m), 36)
sg = plate.suggest(p, SS400, 1.5)
check_eq("มีตัวเลือกที่ผ่านทั้งความเค้นและระยะยุบ", len(sg) > 0, True)
if sg:
    print(f"       ตัวเลือกบางที่สุดที่ผ่าน: t {sg[0]['thk']} มม. "
          f"คานทุก {sg[0]['span']:g} มม. "
          f"({sg[0]['stress_hi']:.0f} MPa, ยุบ {sg[0]['defl_hi']:.1f} มม.)")

print(f"\n{'=' * 72}\nผ่าน {len(PASS)} ข้อ ไม่ผ่าน {len(FAIL)} ข้อ")
if FAIL:
    for f in FAIL:
        print("  ไม่ผ่าน:", f)
sys.exit(1 if FAIL else 0)
