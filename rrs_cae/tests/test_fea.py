"""ทดสอบตัวแก้ RRS FEA เทียบสูตรตำรา และตรึงผลของกรณีใช้งานจริง — รัน: python -m rrs_cae.tests.test_fea"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np                                     # noqa: E402

from rrs_cae.fea import body, sections as sx, solver   # noqa: E402
from rrs_cae.fea.model import Model, material          # noqa: E402

PASS, FAIL = [], []
E, NU = 206000.0, 0.3
G = E / (2 * (1 + NU))
ST = material("SS400", E, NU, 7850, 245)


def near(name, got, want, pct):
    err = abs(got / want - 1) * 100 if want else abs(got)
    ok = err <= pct
    (PASS if ok else FAIL).append(name)
    print(f"  {'ok  ' if ok else 'FAIL'} {name:<58} ได้ {got:>11.5g}  ตำรา {want:>11.5g}  คลาด {err:5.2f} % (ยอม {pct:g} %)")


def ok(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}{('  ' + extra) if extra else ''}")


# ------------------------------------------------------------------ หน้าตัด
print("\n[1] หน้าตัด")
# 2.12: คิดรัศมีพับ (เดิมมุมฉาก: C 180×70×20×3 = 1044 มม.² · 5.235e6 · 58.2e3 · กล่อง 100×50×2.3 = 17.64e3 · 5.25 กก./ม.)
# ค่าใหม่เทียบรูปโค้งจริงอีกครั้งใน [2.12-3]
c = sx.parse("c 180x70x20x3")
near("C 180×70×20×3 พื้นที่ (รัศมีพับใน = t)", c.A, 1020.8, 0.1)
near("C 180×70×20×3 Iy", c.Iy, 5.052e6, 0.2)
near("C 180×70×20×3 Zy", c.Zy, 56.14e3, 0.2)
b = sx.parse("box 100x50x2.3")
near("กล่อง 100×50×2.3 Zy (มุมโค้ง ตาราง JIS G3466 = 17.0 ซม.³)", b.Zy, 16.97e3, 0.3)
near("กล่อง 100×50×2.3 กก./ม. (ตาราง JIS = 5.14)", b.mass_per_m(), 5.14, 0.5)
near("กล่องวางนอน สลับแกน", sx.parse("box 100x50x2.3@90").Iy, b.Iz, 0.001)
try:
    sx.parse("abc 1x2")
    ok("หน้าตัดที่ไม่รู้จักต้องแจ้งข้อผิดพลาด", False)
except ValueError:
    ok("หน้าตัดที่ไม่รู้จักต้องแจ้งข้อผิดพลาด", True)

# ------------------------------------------------------------------ คาน
print("\n[2] คาน 3 มิติ")
L, P = 2000.0, 1000.0
m = Model()
ns = [m.node(x, 0, 0) for x in np.linspace(0, L, 21)]
for a, c2 in zip(ns, ns[1:]):
    m.beam(a, c2, b, ST, "b")
m.fix(ns[0], "x y z rx ry rz")
m.case("tip").force(ns[-1], fz=-P)
m.case("lat").force(ns[-1], fy=P)
m.case("tor").force(ns[-1], mx=1e5)
r = solver.solve(m)
near("คานยื่น ปลายตก (ดัด+เฉือน)", -r["tip"]["u"][ns[-1], 2], P * L ** 3 / (3 * E * b.Iy) + P * L / (G * b.Asz), 0.01)
near("คานยื่น ดัดด้านข้าง", r["lat"]["u"][ns[-1], 1], P * L ** 3 / (3 * E * b.Iz) + P * L / (G * b.Asy), 0.01)
near("คานยื่น มุมบิด", r["tor"]["u"][ns[-1], 3], 1e5 * L / (G * b.J), 0.01)
near("คานยื่น โมเมนต์ที่โคน", abs(r["tip"]["reactions"][ns[0]][4]), P * L, 0.001)
near("คานยื่น ความเค้นที่โคน", r["tip"]["beam_stress"][0], P * L / b.Zy, 0.2)

m = Model()
ns = [m.node(x, 0, 0) for x in np.linspace(0, L, 41)]
for a, c2 in zip(ns, ns[1:]):
    m.beam(a, c2, b, ST, "b")
m.fix(ns[0], "x y z rx")
m.fix(ns[-1], "y z")
m.case("g").gravity = (0, 0, -9810.0)
r = solver.solve(m)["g"]
w = ST["rho"] * b.A * 9810
near("คานช่วงเดียว น้ำหนักตัวเอง ยุบกลางช่วง", -r["u"][ns[20], 2],
     5 * w * L ** 4 / (384 * E * b.Iy) + w * L ** 2 / (8 * G * b.Asz), 0.01)
near("คานช่วงเดียว แรงปฏิกิริยา", r["reactions"][ns[0]][2], w * L / 2, 0.001)
near("มวลจากโมเดล", m.mass_by_group()["b"], b.mass_per_m() * 2, 0.001)


# ------------------------------------------------------------------ แผ่น
def plate(n, clamp=False, a=1000.0, t=5.0, q=0.01):
    m = Model()
    xs = np.linspace(0, a, n + 1)
    for i in range(n):
        for j in range(n):
            m.shell(m.node(xs[i], xs[j], 0), m.node(xs[i + 1], xs[j], 0), m.node(xs[i + 1], xs[j + 1], 0),
                    m.node(xs[i], xs[j + 1], 0), t, ST, "p")
    for i in range(n + 1):
        for j in range(n + 1):
            if i in (0, n) or j in (0, n):
                m.fix(m.node(xs[i], xs[j], 0), "x y z rx ry rz" if clamp else "z")
    m.fix(m.node(0, 0, 0), "x y")
    m.fix(m.node(a, 0, 0), "y")
    m.case("q").shell_traction = [(i, (0, 0, -q)) for i in range(len(m.shells))]
    r = solver.solve(m)["q"]
    D = E * t ** 3 / (12 * (1 - NU ** 2))
    mid = m.node(a / 2, a / 2, 0)
    return -r["u"][mid, 2] / (q * a ** 4 / D), r["node_vm"][mid] / (6 * q * a * a / t ** 2), r


print("\n[3] แผ่น Shell (Timoshenko: แผ่นสี่เหลี่ยมจัตุรัสรับแรงดันสม่ำเสมอ)")
wc, sc, _ = plate(16)
near("วางอิสระสี่ด้าน ยุบกลางแผ่น 0.00406 qa⁴/D", wc, 0.004062, 0.3)
near("วางอิสระสี่ด้าน โมเมนต์กลางแผ่น 0.0479 qa²", sc, 0.0479, 0.3)
wc, _, r = plate(16, clamp=True)
near("ยึดแน่นสี่ด้าน ยุบกลางแผ่น 0.00126 qa⁴/D", wc, 0.00126, 0.5)
wc, _, r = plate(32, clamp=True)
near("ยึดแน่นสี่ด้าน ความเค้นที่กลางขอบ 0.0513 qa²", r["node_vm"].max() / (6 * 0.01 * 1e6 / 25),
     0.0513 * np.sqrt(1 - NU + NU ** 2), 4.0)

print("\n[4] เมมเบรน และแผ่นกับคานทำงานร่วมกัน")
m = Model()
Lm, hm, tm = 1000.0, 100.0, 5.0
xs, zs = np.linspace(0, Lm, 21), np.linspace(0, hm, 3)
for i in range(20):
    for j in range(2):
        m.shell(m.node(xs[i], 0, zs[j]), m.node(xs[i + 1], 0, zs[j]), m.node(xs[i + 1], 0, zs[j + 1]),
                m.node(xs[i], 0, zs[j + 1]), tm, ST, "w")
for z in zs:
    m.fix(m.node(0, 0, z), "x y z rx ry rz")
lc = m.case("p")
for k, z in enumerate(zs):
    lc.force(m.node(Lm, 0, z), fz=-P / 2 * (0.5 if k in (0, 2) else 1))
r = solver.solve(m)["p"]
I = tm * hm ** 3 / 12
near("แผ่นตั้งเป็นคานยื่น (ดัดในระนาบ) ปลายตก", -r["u"][m.node(Lm, 0, 0), 2],
     P * Lm ** 3 / (3 * E * I) + 1.2 * P * Lm / (G * hm * tm), 1.0)

m = Model()
Lt, Bt, tp = 2000.0, 400.0, 4.0
rib = sx.flat(80, 6)
xs, ys = np.linspace(0, Lt, 41), np.linspace(-Bt / 2, Bt / 2, 9)
for i in range(40):
    for j in range(8):
        m.shell(m.node(xs[i], ys[j], 0), m.node(xs[i + 1], ys[j], 0), m.node(xs[i + 1], ys[j + 1], 0),
                m.node(xs[i], ys[j + 1], 0), tp, ST, "p")
    m.beam(m.node(xs[i], 0, 0), m.node(xs[i + 1], 0, 0), rib, ST, "rib", off=(0, 0, -(tp / 2 + 40)))
for y in ys:
    m.fix(m.node(0, y, 0), "z")
    m.fix(m.node(Lt, y, 0), "z")
m.fix(m.node(0, 0, 0), "x y")
m.fix(m.node(Lt, 0, 0), "y")
q = 0.002
m.case("q").shell_traction = [(i, (0, 0, -q)) for i in range(len(m.shells))]
r = solver.solve(m)["q"]
A1, A2, z2 = Bt * tp, rib.A, -(tp / 2 + 40)
zc = A2 * z2 / (A1 + A2)
It = Bt * tp ** 3 / 12 + A1 * zc ** 2 + rib.Iy + A2 * (z2 - zc) ** 2
near("แผ่น + ครีบเยื้องศูนย์ = คานตัวที ยุบกลางช่วง", -r["u"][m.node(Lt / 2, 0, 0), 2],
     5 * q * Bt * Lt ** 4 / (384 * E * It), 5.0)
near("แผ่น + ครีบเยื้องศูนย์ ความเค้นใต้ครีบ", r["beam_stress"][20],
     q * Bt * Lt ** 2 / 8 * abs(-(tp / 2 + 80) - zc) / It, 2.5)

print("\n[5] ตัวแก้บล็อกสามแนวทแยง เทียบการแก้เมทริกซ์เต็ม")
asm = solver._assemble(m)
nd = 6 * asm["nn"]
K = np.zeros((nd, nd))
np.add.at(K, (asm["rows"], asm["cols"]), asm["vals"])
fixed = np.zeros(nd, bool)
for node, dofs in m.supports["default"].items():
    for d in dofs:
        fixed[6 * node + d] = True
F, _ = solver._load_vector(m, asm, m.cases[0])
free = ~fixed
ud = np.zeros(nd)
ud[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])
ub = solver._solve_block(asm, m.coords, fixed, F[:, None])[:, 0]
ok("ผลตรงกับการแก้เมทริกซ์เต็ม", np.abs(ub - ud).max() <= 1e-7 * np.abs(ud).max(),
   f"ต่างสูงสุด {np.abs(ub - ud).max():.2e} จาก {np.abs(ud).max():.3f}")

m2 = Model()
a, c2 = m2.node(0, 0, 0), m2.node(1000, 0, 0)
m2.beam(a, c2, b, ST, "b")
m2.fix(a, "z")
m2.case("p").force(c2, fz=-1)
try:
    solver.solve(m2)
    ok("โมเดลที่จุดรองรับไม่พอต้องแจ้งว่าไม่มั่นคง", False)
except solver.Unstable:
    ok("โมเดลที่จุดรองรับไม่พอต้องแจ้งว่าไม่มั่นคง", True)

# ------------------------------------------------------------------ โมเดลกระบะ
print("\n[6] โมเดลกระบะ: สมดุลแรง และกรณีใช้งาน")
res = {}
for kind in ("dump", "flat", "trailer"):
    r = res[kind] = body.analyze({"kind": kind}, detail=(kind == "dump"))
    bal = max(abs(sum(x["kg"] for x in c["reactions"] if "ไม่อยู่บนโครง" not in x["label"]) - c["total_kg"])
              for c in r["cases"])
    ok(f"{kind}: ผลรวมแรงที่จุดรองรับ = น้ำหนักบนโครง ทุกกรณี", bal < 0.01, f"ต่างสูงสุด {bal:.2e} กก.")
    ok(f"{kind}: แรงไม่สมดุลที่จุดต่อน้อยมาก", max(c["unbalance"] for c in r["cases"]) < 0.01)
d = res["dump"]
by = {c["key"]: c for c in d["cases"]}
ok("ดั้มพ์: มีกรณีวิ่ง จอด เริ่มยก ของกองท้าย ดันฝาข้าง และกดเป็นจุด",
   {"road", "static", "lift", "lift_rear", "side", "point"} <= set(by), str(list(by)))
near("ดั้มพ์: น้ำหนักบนโครง = โครง + 1,800 กก.", by["static"]["total_kg"], d["mass"]["body_kg"] + 1800, 0.01)
hinge = next(x["kg"] for x in by["lift"]["reactions"] if x["label"] == "บานพับท้าย")
cyl = next(x["kg"] for x in by["lift"]["reactions"] if x["label"] == "หัวกระบอก")
W = by["lift"]["total_kg"]
xg = (d["mass"]["body_kg"] * d["mass"]["cg_x"] + 1800 * 1200) / W
near("ดั้มพ์: แรงที่หัวกระบอกตรงกับสมดุลโมเมนต์รอบบานพับ", cyl, W * (2250 - xg) / (2250 - 900), 0.05)
ok("ดั้มพ์: กรณีกดเป็นจุดบอกน้ำหนักที่พื้นรับได้", by["point"].get("point", {}).get("allow_static_kg", 0) > 0)
ok("ดั้มพ์: ข้อมูลภาพ 3 มิติครบทุกกรณี", set(d["mesh"]["cases"]) == set(by)
   and len(d["mesh"]["cases"]["road"]["vm"]) == d["model"]["nodes"])
fine = body.analyze({"kind": "dump", "mesh": 25}, detail=False)   # ตั้งต้น 35 (2.12 ขั้น 4) เทียบ 25
bf = {c["key"]: c for c in fine["cases"]}


def val(case, part, kind_):
    return max(k["value"] for k in case["checks"] if k["part"] == part and k["kind"] == kind_)


near("ดั้มพ์: ความเค้นคานยาวตอนยก ไม่เปลี่ยนเมื่อ Mesh ละเอียดขึ้น", val(by["lift"], "rail", "stress"),
     val(bf["lift"], "rail", "stress"), 5.0)
near("ดั้มพ์: พื้นยุบระหว่างคาน ไม่เปลี่ยนเมื่อ Mesh ละเอียดขึ้น", val(by["road"], "floor", "defl"),
     val(bf["road"], "floor", "defl"), 8.0)

print("\n[7] หางลาก Ford: ตามแบบ 3 มิติ (คานแม่ 100×50×3 + ท่อขอบ 75×38×3) เทียบแบบแก้ไข")
rail = sx.parse("box 100x50x3 + box 75x38x3 ^62.5 >44")
near("หน้าตัดประกอบ: พื้นที่ = ผลรวมสองชิ้น", rail.A, sx.box(100, 50, 3).A + sx.box(75, 38, 3).A, 0.001)
_b1, _b2 = sx.box(100, 50, 3), sx.box(75, 38, 3)
near("หน้าตัดประกอบ: Iy ตามทฤษฎีแกนขนาน", rail.Iy, _b1.Iy + _b2.Iy + _b1.A * _b2.A / (_b1.A + _b2.A) * 62.5 ** 2, 0.01)
ok("หน้าตัดประกอบ: ลึก 150 มม. และแข็งแรงกว่าคานแม่เดี่ยวเกิน 2 เท่า", abs(rail.h - 150) < 0.01
   and rail.Zy > 2 * sx.box(100, 50, 2.3).Zy)
t = res["trailer"]
tb = {c["key"]: c for c in t["cases"]}
ok("แบบเดิม (ศูนย์เพลาหน้ากึ่งกลางตู้ 216 มม.): แรงกดลูกบอลติดลบ", -7 < tb["uniform"]["trailer"]["ball_pct"] < -2,
   f'{tb["uniform"]["trailer"]["ball_pct"]:.1f} %')
ok("แบบเดิม: คานยาวเกินเกณฑ์ตอนจอดนิ่ง แต่ยังไม่ถึงจุดคราก (ตรงกับที่ทดสอบ: โก่งแล้วคืนรูป)",
   163.3 < val(tb["pallet"], "rail", "stress") < 245, f'{val(tb["pallet"], "rail", "stress"):.0f} MPa')
ok("แบบเดิม: ผลรวมไม่ผ่าน", t["status"] == "fail")
# 2.12 B2: เดิมตรึง "น้ำหนักหางเปล่า 1.3 ตัน" (โมเดล 1,290.5 กก. เพราะส่วนเพิ่มตั้งต้นถูกตั้งให้ได้ 1,300) — ค่านั้นยังไม่ได้ชั่ง
# แทนด้วย: ใบชั่ง 1,300 กก. → ปรับเทียบส่วนที่ไม่อยู่ในโมเดล แล้วน้ำหนักในโมเดลตรงกับใบชั่ง และบอกที่มา "ชั่งจริง"
_w13 = body.calibrate({"kind": "trailer"}, {"total": 1300, "date": "2026-12-02"})
_t13 = body.analyze(_w13["spec"], detail=False, bounds=False)
near("แบบเดิม ชั่งได้ 1,300 กก.: ปรับเทียบแล้วน้ำหนักหางเปล่าในโมเดลตรงกับใบชั่ง",
     {c["key"]: c for c in _t13["cases"]}["empty"]["trailer"]["gross_kg"], 1300, 0.1)
ok("แบบเดิม ชั่งแล้ว: ข้อกำหนดน้ำหนักบอกที่มา \"ชั่งจริง\"", all(r.get("basis") == "ชั่งจริง" for r in _t13["rules"]))
_FIX = {"kind": "trailer", "rails": {"sec": "c 180x70x20x3", "mat": "S700MC"},
        "floor": {"t": 4, "mat": "AL5052_H32"}, "tow": {"axle_x": 3450}}
fix = body.analyze(_FIX, detail=False)
fb = {c["key"]: c for c in fix["cases"]}
# 2.14: เกณฑ์ 10–15 % (เดิม 4–10 % ใช้เพลาหลังกึ่งกลาง 330 มม. ได้ 8.8 / 7.4 %) — เพลาหลังกึ่งกลาง 600 มม. ได้กลางช่วง
ok("แบบแก้ (เพลาหลังกึ่งกลาง 600 มม.): แรงกดลูกบอลอยู่ในช่วง 10–15 % ทั้งเปล่าและบรรทุกเต็ม",
   10 <= fb["uniform"]["trailer"]["ball_pct"] <= 15 and 10 <= fb["empty"]["trailer"]["ball_pct"] <= 15,
   f'{fb["empty"]["trailer"]["ball_pct"]:.1f} / {fb["uniform"]["trailer"]["ball_pct"]:.1f} %')
ok("แบบแก้: น้ำหนักหางเปล่าไม่เกิน 1,300 กก.", fb["empty"]["trailer"]["gross_kg"] <= 1300,
   f'{fb["empty"]["trailer"]["gross_kg"]:.0f} กก.')
ok("แบบแก้ (C 180×70×20×3 S700MC): คานยาวผ่านขณะวิ่ง",
   all(k["status"] == "pass" for k in fb["road"]["checks"] if k["part"] == "rail" and k["kind"] == "stress"))
# 2.12 B2: ยังไม่ชั่ง น้ำหนักรวม 96 % ของเกณฑ์ = ก้ำกึ่ง (เดิม "ผ่านทุกข้อ") — ชั่งแล้วกลับเป็นผ่าน ดู [2.12-7]
ok("แบบแก้: ข้อกำหนดน้ำหนักไม่มีข้อไม่ผ่าน (น้ำหนักรวม 96 % ยังเป็นค่าประมาณ = ก้ำกึ่ง)",
   all(k["status"] != "fail" for k in fix["rules"]) and {k["key"]: k for k in fix["rules"]}["gross"]["status"] == "marginal",
   str([(k["key"], k["status"]) for k in fix["rules"] if k["status"] != "pass"]))
bare = body.analyze({"kind": "trailer", "floor": {"structural": False}, "spine": None,
                     "tow": {"hanger_dx": 0}}, detail=False)
bb = {c["key"]: c for c in bare["cases"]}
# สูตรคานมือ: คานแม่ 2 เส้นรับเท่ากัน รองรับที่หัวลากกับเพลาจุดเดียว โมเมนต์เหนือเพลา = ของที่อยู่หลังเพลา × แขน
m_hand = (1600 * (4275 - 2634) + bare["mass"]["body_kg"] * (3066 / 5700) * 3066 / 2) * 9.81 / 2
near("คานแม่เปล่า เพลาจุดเดียว ไม่มีคานกลาง: ความเค้นใกล้สูตรคานมือ M ÷ Z (พื้นยังช่วยเล็กน้อย)",
     val(bb["pallet"], "rail", "stress"), m_hand / rail.Zy, 20.0)

print("\n[8] น้ำหนักลงเพลารถ")
ax = body.axle_loads({"wheelbase": 3000, "kerb_front": 1200, "kerb_rear": 800, "body_x0": 1500,
                      "gvm": 4500, "gawr_f": 1900, "gawr_r": 2800, "crew_kg": 0}, 400, 1000, 1000, 1500)
near("เพลาหลัง = รถเปล่า + โมเมนต์ของกระบะและของบรรทุก", ax["rear"], 800 + 400 * 2500 / 3000 + 1000, 0.001)
near("เพลาหน้า", ax["front"], 1200 + 400 * 500 / 3000, 0.001)
near("น้ำหนักบรรทุกสูงสุด จำกัดด้วยเพลาหลัง", ax["payload_max"], 2800 - 800 - 400 * 2500 / 3000, 0.01)
ok("ไม่มีข้อมูลรถ = ไม่คำนวณ", body.axle_loads({"gvm": 4500}, 1, 1, 1, 1) is None)

print("\n[9] ผู้ช่วย: คำตอบภาษาคน น้ำหนักบรรทุกสูงสุด และการแนะนำแก้แบบ")
from rrs_cae.fea import assist, calculix          # noqa: E402

ans = {a["key"]: a for a in assist.answers(res["dump"])}
ok("ดั้มพ์: ตอบครบ รับน้ำหนัก ยุบ ยกดั้มพ์ น้ำหนักรถ ของหนักเป็นจุด",
   {"load", "defl", "lift", "weight", "point"} <= set(ans), str(list(ans)))
ok("ดั้มพ์: คำตอบตรงกับผลตรวจ", ans["load"]["status"] == "pass" and ans["lift"]["status"] == "pass"
   and ans["weight"]["status"] == "info")
ta = {a["key"]: a for a in assist.answers(res["trailer"])}
ok("หางลากแบบเดิม: บอกว่าแรงกดลูกบอลติดลบ ต้องย้ายเพลาไปทางท้าย",
   ta["weight"]["status"] == "fail" and "ย้ายเพลา" in ta["weight"]["a"])
cap = assist.capacity({"kind": "dump", "mesh": 80})
chk = body.analyze({"kind": "dump", "mesh": 80, "payload_kg": cap["payload_max"]}, detail=False)
over = body.analyze({"kind": "dump", "mesh": 80, "payload_kg": cap["payload_max"] * 1.06}, detail=False)
ok("ดั้มพ์: น้ำหนักบรรทุกสูงสุดมากกว่าพิกัดที่ผ่านอยู่", cap["payload_max"] > 1800, f'{cap["payload_max"]} กก.')
ok("ดั้มพ์: ที่น้ำหนักสูงสุดยังผ่าน และเกินไป 6 % ไม่ผ่าน", chk["status"] != "fail" and over["status"] == "fail",
   f'{chk["status"]} / {over["status"]}')
weak = {"kind": "dump", "mesh": 80, "payload_kg": 3000, "floor": {"t": 2.0}, "rails": {"sec": "box 75x45x2.3"}}
seen = []
adv = assist.advise(weak, progress=seen.append)
ok("ดั้มพ์โครงบาง: ผู้ช่วยแก้จนผ่าน และบอกรายการที่เปลี่ยน",
   adv["before"]["status"] == "fail" and adv["after"]["status"] != "fail" and len(adv["changes"]) >= 1,
   f'{[c["part"] for c in adv["changes"]]}')
ok("ดั้มพ์โครงบาง: สเปกที่แนะนำวิเคราะห์แล้วผ่านจริง",
   body.analyze(adv["spec"], detail=False)["status"] != "fail")
ok("ผู้ช่วยรายงานความคืบหน้าระหว่างคำนวณ", len(seen) >= 3 and all("text" in q and "runs" in q for q in seen))
STOCK = assist.stock_of(None)


def from_stock(spec, base) -> bool:
    """ทุกชิ้นในสเปกที่แก้แล้ว เป็นชิ้นเดิม หรือท่อในสต็อก หรือชิ้นพับ/เหล็กแบนจากความหนาแผ่นในสต็อก"""
    keep = {pc for path in assist.PATH_LABEL for pc, _, _ in
            sx._split(assist._norm((base.get(path[0]) or {}).get(path[1]) or "x 1").replace("@90", ""))}
    for path in assist.PATH_LABEL:
        txt = (spec.get(path[0]) or {}).get(path[1])
        for pc, _, _ in (sx._split(assist._norm(txt).replace("@90", "")) if txt else []):
            if pc in keep or pc in STOCK["tubes"]:
                continue
            t = float(pc.replace(" ", "").split("x")[-1])
            if pc.split()[0] == "box" or t not in STOCK["plates"]:
                return False
    return float(spec["floor"]["t"]) in STOCK["plates"] + [float(base["floor"]["t"])]


ok("ดั้มพ์โครงบาง: ใช้เฉพาะเหล็กในสต็อก และไม่เปลี่ยนเกรดเหล็ก",
   from_stock(adv["spec"], body.normalize(weak))
   and all(adv["spec"][k].get("mat", "SS400") == "SS400" for k in ("floor", "cross", "rails", "edge"))
   and not any(g in str(adv["changes"]) + str(adv["notes"]) for g in ("S355", "S500", "S700", "SM490")))
radv = assist.advise(weak, mode="retrofit")
base_w = body.normalize(weak)
ok("โหมดเสริมของที่ผลิตแล้ว: ผ่านโดยไม่รื้อชิ้นเดิม (หน้าตัดใหม่ = ชิ้นเดิม + ชิ้นเสริม)",
   radv["after"]["status"] != "fail" and float(radv["spec"]["floor"]["t"]) == 2.0
   and all(assist._norm(radv["spec"][a][k]).startswith(assist._norm(base_w[a][k]))
           for a, k in assist.PATH_LABEL if (base_w.get(a) or {}).get(k)),
   f'{[(c["part"], c["how"]) for c in radv["changes"]]}')
ok("เสริมแล้วหนักกว่าการออกแบบใหม่ (เปลี่ยนขนาดได้เบากว่า)",
   radv["after"]["body_kg"] >= adv["after"]["body_kg"] - 1.0,
   f'{radv["after"]["body_kg"]:.0f} / {adv["after"]["body_kg"]:.0f} กก.')
fadv = assist.advise({"kind": "flat"})
ok("พื้นเรียบ Ford ตามแบบ: แก้ผ่านด้วยการเพิ่มคานขวาง เบากว่าเปลี่ยนพื้นเป็น 3 มม.",
   fadv["after"]["status"] != "fail" and fadv["after"]["body_kg"] - fadv["before"]["body_kg"] < 60
   and from_stock(fadv["spec"], body.normalize({"kind": "flat"})),
   f'+{fadv["after"]["body_kg"] - fadv["before"]["body_kg"]:.0f} กก. {[c["part"] for c in fadv["changes"]]}')
tadv = assist.advise({"kind": "trailer", "mesh": 120})
axle = next((c for c in tadv["changes"] if c["part"] == "ตำแหน่งชุดเพลา"), None)
ok("หางลาก: ผู้ช่วยย้ายเพลาไปทางท้าย", bool(axle) and tadv["spec"]["tow"]["axle_x"] > 2625, str(axle))
after = body.analyze(tadv["spec"], detail=False)
# 2.12 ขั้น 5: น้ำหนักตู้วางรอบขอบ (ประตูท้าย ผนังหน้าอยู่ที่ปลาย) คานยาวหลังแก้ ไม่เกิน 100 % → 102.5 % ที่ Mesh 120
#   เหล็กในสต็อกภายในความลึกที่ยอมให้ไม่พอ — ผู้ช่วยต้องบอกตรง ๆ ว่ายังเกิน ไม่ใช่บอกว่าผ่าน
_left = [k for c in after["cases"] if not c.get("advisory") for k in c["checks"] if k["status"] == "fail"]
ok("หางลาก: หลังแก้ แรงกดลูกบอลอยู่ในเกณฑ์ · รายการโครงที่ยังเกินบอกตรง ๆ ในบันทึกของผู้ช่วย",
   all(k["status"] == "pass" for k in after["rules"] if "ลูกบอล" in k["what"])
   and all(any(n.startswith(k["label"]) and "ยังเกิน" in n for n in tadv["notes"]) for k in _left)
   and len({k["label"] for k in _left}) <= 1, str([(k["label"], round(k["util"] * 100, 1)) for k in _left]))
fb = tadv["fallback"]
ok("หางลาก: น้ำหนักเปล่าเกินเกณฑ์ บอกตรง ๆ พร้อมน้ำหนักบรรทุกที่ผ่านได้จริง",
   tadv["after"]["status"] == "fail" and fb and 2000 < fb["payload_max"] < 3200
   and any("หางเปล่า" in q["what"] for q in fb["fixed"]) and any("หางเปล่า" in n for n in tadv["rule_notes"]),
   str(fb and fb["payload_max"]))
ok("หางลาก: คานยาว 5.7 ม. ไม่เสนอชิ้นพับ (ยาวเกินเครื่องพับ) ใช้ท่อในสต็อก",
   from_stock(tadv["spec"], body.normalize({"kind": "trailer"}))
   and "channel" not in tadv["spec"]["rails"]["sec"] and "hat" not in tadv["spec"]["rails"]["sec"])
def buildable(a, base) -> list:
    """ทางแก้ของผู้ช่วยผลิตได้จริง: ลึกขึ้นไม่เกิน 50 มม. · ท่อกล่องยังเป็นท่อกล่อง · เสริมชั้นเดียว · ชิ้นพับพับได้"""
    bad = []
    for path in assist.PATH_LABEL:
        old, new = (base.get(path[0]) or {}).get(path[1]), (a["spec"].get(path[0]) or {}).get(path[1])
        if not old or not new or assist._norm(old) == assist._norm(new):
            continue
        c0, c1 = sx.parse(old), sx.parse(new)
        if c1.h > c0.h + 50 + 1e-6 or (assist.family(old) == "box" and assist.family(new) != "box") \
                or len(sx._split(assist._norm(new).replace("@90", ""))) > max(2, len(sx._split(assist._norm(old).replace("@90", "")))) \
                or not assist.bendable(new, STOCK["bend_t"]):
            bad.append(f"{path}: {old} → {new}")
    xs = a["spec"]["cross"].get("x") if a["spec"].get("cross") else None
    if xs and xs != (base.get("cross") or {}).get("x"):
        g = [b_ - a_ for a_, b_ in zip(xs, xs[1:])]
        if min(g) < assist.MIN_PITCH - 1e-6 or max(g) - min(g) > 2:
            bad.append(f"คานขวาง {xs}")
    return bad


for _nm, _a, _b in (("ดั้มพ์โครงบาง", adv, body.normalize(weak)), ("พื้นเรียบ", fadv, body.normalize({"kind": "flat"})),
                    ("หางลาก", tadv, body.normalize({"kind": "trailer"}))):
    _bad = buildable(_a, _b)
    ok(f"{_nm}: ทางแก้ผลิตได้จริง (ชนิดเหล็กเดิม ลึกขึ้นไม่เกิน 50 มม. เสริมชั้นเดียว คานขวางห่างเท่ากัน ≥ 250 มม.)",
       not _bad, str(_bad))
_rt = assist.advise({"kind": "dump", "mesh": 100, "floor": {"t": 1.5}}, mode="retrofit", max_runs=10)
_rx = _rt["spec"]["cross"].get("x") if _rt["spec"] else None
_g0 = body._cross_positions(body.normalize({"kind": "dump"}))
ok("โหมดเสริม: คานที่แทรกไม่ถี่กว่า 175 มม. และไม่ย้ายคานเดิม",
   not _rx or (all(any(abs(x - y) < 1 for y in _rx) for x in _g0)
               and all(b_ - a_ >= assist.RETRO_MIN_PITCH - 1 or any(abs(a_ - y) < 1 for y in _g0) and any(abs(b_ - y) < 1 for y in _g0)
                       for a_, b_ in zip(_rx, _rx[1:]))), str(_rx))
_wf = fadv["work"]
_cx = [r_ for r_ in _wf["rows"] if r_["part"].startswith("คานขวาง")] if _wf else []
ok("พื้นเรียบ: ใบสั่งงานบอกการวางคานขวางทั้งชุดใหม่ พร้อมระยะทุกเส้น",
   not fadv["spec"]["cross"].get("x") or (_cx and ("ทั้งชุด" in _cx[0]["action"] or "เพิ่ม" in _cx[0]["action"])
                                          and _cx[0]["qty"] >= 1), str(_cx[:1]))

nxt = assist.next_section("box 100x50x2.3")
ok("ขนาดถัดไปจากสต็อกแข็งแรงกว่าเดิม", sx.parse(nxt).Zy > sx.parse("box 100x50x2.3").Zy * 1.05, nxt)
ok("กันผนังบาง: ราง 210×70×3 ไม่ผ่าน · กล่อง 100×50×3 ผ่าน",
   not assist.compact("channel 210x70x3") and assist.compact("box 100x50x3"))
ok("รายการสต็อก: รับรูปแบบเก่า (ความหนาแผ่น) และทิ้งขนาดที่อ่านไม่ออก",
   assist.stock_of([3, 4.5])["plates"] == [3.0, 4.5]
   and assist.stock_of({"tubes": ["box 60x60x3", "abc"]})["tubes"] == ["box 60x60x3"])
long_c = [t for t, _ in assist.candidates("box 100x50x3", STOCK, "redesign", length=5700)]
short_c = [t for t, _ in assist.candidates("box 100x50x3", STOCK, "redesign", length=1800)]
ok("ท่อกล่องไม่ถูกเปลี่ยนเป็นรางพับ ทั้งชิ้นยาวและชิ้นสั้น (คงชนิดเหล็กเดิม)",
   not any(assist.family(t) != "box" for t in long_c + short_c) and len(short_c) > 10)
hat_c = [t for t, h in assist.candidates("hat 60x60x3", STOCK, "redesign", room=50) if h == "replace"]
ok("ชิ้นพับ: ทางเลือกพับได้จริง (ไม่หนาเกินเครื่องพับ ขายาวพอ) และไม่ลึกขึ้นเกิน 50 มม.",
   hat_c and all(assist.bendable(t, STOCK["bend_t"]) for t in hat_c if assist.family(t) == "hat")
   and not any(t.startswith("hat") and float(t.split()[1].split("x")[0]) > 110 for t in hat_c)
   and not assist.bendable("hat 40x20x7") and assist.bendable("hat 77x95x3") and not assist.bendable("channel 200x65x7"))
ok("เสริมได้ชั้นเดียว: ชิ้นที่เสริมแล้วไม่มีทางเลือกเสริมซ้อนอีกชั้น",
   not any(h != "replace" for _, h in assist.candidates("box 100x50x3 + flat 50x6@90 ^-53", STOCK, "redesign")))
ok("โหมดเสริม: ทางเลือกทุกตัวคงชิ้นเดิมไว้",
   all(t.startswith("box 100x50x3 + ") for t, _ in assist.candidates("box 100x50x3", STOCK, "retrofit")))
u = sx.parse(sx.add_piece("box 100x50x3", "box 100x50x3", "under"))
ok("ท่อซ้อนสองชั้น: ลึก 200 มม. พื้นที่สองเท่า ความเฉื่อยมากกว่า 4 เท่า",
   abs(u.h - 200) < 1e-6 and abs(u.A / sx.parse("box 100x50x3").A - 2) < 1e-9
   and u.Iy > 4 * sx.parse("box 100x50x3").Iy)
rf = sx.parse(sx.replace_first("box 100x50x3 + box 75x38x3 ^62.5 >44", "box 150x75x4.5"))
ok("เปลี่ยนชิ้นหลักของหน้าตัดประกอบ: ชิ้นประกบยังชิดผิวบน", abs(rf.h - 200) < 1e-6, f"{rf.h:g}")
mesh = body.analyze({"kind": "trailer", "mesh": 150})["mesh"]
ok("ข้อมูลภาพ 3 มิติ: มีรูปหน้าตัดจริงของคานทุกเส้น และชิ้นส่วนประกอบภาพของหางลาก",
   all(len(b_) == 13 and mesh["secs"][b_[8]]["rects"] for b_ in mesh["beams"])
   and sum(d["c"] == "tyre" for d in mesh["decor"]) == 4 and len(mesh["patches"]) == 2)
_dc = {d["c"] for d in mesh["decor"]}
_m2 = body.analyze({"kind": "trailer", "mesh": 150, "tow": {**body.defaults("trailer")["tow"], "axle_x": 2540,
                    "wheels": {"x": [2240, 2840], "r": 325, "w": 200, "y": 1060, "z": -377}}})["mesh"]
_ax = sorted({round(d["p"][0]) for d in _m2["decor"] if d["c"] == "tyre"})
ok("ภาพหางลาก: มีหูแหนบ โตงเตง แหนบ · ล้อที่อ่านจากไฟล์แบบวาดตรงตำแหน่งและขนาดจริง",
   {"hanger", "equalizer", "spring", "axle"} <= _dc and _ax == [2240, 2840]
   and all(abs(d["r"] - 325) < 1e-6 for d in _m2["decor"] if d["c"] == "tyre"), str(_ax))
ok("เหล็กกล่องวาดเป็นก้อนกลวง · ตัวยูวาดทีละแผ่น",
   sx.draw_rects(sx.parse("box 100x50x3")) == [[50.0, 100.0, 0.0, 0.0, 3.0, 0]]
   and len(sx.draw_rects(sx.parse("hat 60x60x3"))) == 3
   and len(sx.draw_rects(sx.parse("box 100x50x3 + box 75x38x3 ^62.5 >44"))) == 2)

print("\n[10] ส่งออก CalculiX (.inp) และตรวจซ้ำด้วย ccx ถ้ามีในเครื่อง")
import shutil                                       # noqa: E402
import subprocess                                   # noqa: E402
import tempfile                                     # noqa: E402
# 2.77: ข้อเทียบกับ CalculiX ใช้โมเดลแบบที่ไฟล์ CalculiX แทนได้ (inner_dofs=False: ไม่มีองศาอิสระภายในของคาน
#   = เอว/ขาตั้งงอได้และการบิดงอของปีก ซึ่งไฟล์ .inp ไม่มี) ทั้งฝั่ง RRS และไฟล์ — โปรแกรมทำแบบเดียวกันใน service.fea_ccx
m, meta = body.build({"kind": "dump", "mesh": 100}, inner_dofs=False)
inp = calculix.to_inp(m, "lift", "test")
ok("ไฟล์ .inp มีจุดต่อ แผ่น คาน วัสดุ จุดรองรับ และโหลด",
   all(k in inp for k in ("*NODE", "TYPE=S8R", "TYPE=B32R", "*SHELL SECTION", "*BEAM SECTION", "*BOUNDARY",
                          "*CLOAD", "*STATIC")))
ok("ไฟล์ .inp เป็นอักขระ ASCII ล้วน (PrePoMax และ ccx อ่านได้)", inp.isascii())
ccx = shutil.which("ccx") or shutil.which("ccx_dynamic") or shutil.which("ccx_static")
if ccx:
    r = solver.solve(m)["lift"]
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "j.inp").write_text(inp, encoding="ascii")
        subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600, env=calculix.run_env())   # 2.75: เรียกแบบเดียวกับโปรแกรม
        d = calculix.read_dat(Path(tmp, "j.dat").read_text())
    lab = meta["sup"]["lift"]["labels"]
    for name in ("บานพับท้าย", "หัวกระบอก"):
        ns = [n for n, l in lab.items() if l == name]
        near(f"CalculiX: แรงที่{name}ตรงกับ RRS FEA", sum(d["rf"][n][2] for n in ns),
             sum(float(r["reactions"][n][2]) for n in ns), 1.0)
    ids = sorted(d["u"])
    uc = np.array([d["u"][i][2] for i in ids])
    ur = r["u"][ids, 2]
    near("CalculiX: รูปร่างการยุบสอดคล้องกัน (สหสัมพันธ์)", float(np.corrcoef(uc, ur)[0, 1]), 1.0, 1.0)
    near("CalculiX: ระยะยุบสูงสุดใกล้เคียง (คานสั้นของ ccx แข็งกว่า)", float(np.abs(uc).max()),
         float(np.abs(ur).max()), 16.0)
else:
    print("  ข้าม  ไม่มี ccx ในเครื่องนี้")

# ------------------------------------------------------------------ นำเข้าไฟล์แบบจาก ZW3D (STEP)
print("\n[นำเข้า] อ่านไฟล์ STEP แล้วจำแนกเป็นค่าโครงสร้าง")
from rrs_cae.cadimport import recognize, step   # noqa: E402
from rrs_cae.tests import stepgen               # noqa: E402

G0 = stepgen.SPEC
cad = step.read(stepgen.flat_tray())
ok("อ่านชิ้นงานครบทุกชิ้นพร้อมชื่อภาษาไทย", len(cad["solids"]) == 18 and cad["unit"] == 1.0
   and cad["solids"][0]["name"] == "พื้น" and cad["solids"][0]["path"].startswith("กระบะพื้นเรียบทดสอบ/"),
   f'{len(cad["solids"])} ชิ้น')
fl0 = cad["solids"][0]
ok("ตำแหน่งวางในชุดประกอบถูก (กรอบของแผ่นพื้น)", np.allclose(fl0["pts"].min(axis=0), [0, -3, -900])
   and np.allclose(fl0["pts"].max(axis=0), [3000, 0, 900]))
near("พื้นที่ผิวระนาบของแผ่นพื้น", float(fl0["planes"][:, 4].sum()), 2 * (3000 * 1800 + 3000 * 3 + 1800 * 3), 0.001)
rc = recognize.recognize(cad)
sp = rc["spec"]
ok("หาแกนตั้ง แกนยาว และทิศหน้าจากแบบได้เอง", rc["info"]["up"] == "+Y" and rc["info"]["length_axis"] == "X"
   and rc["info"]["front_known"] and rc["info"]["kind"] == "flat", str(rc["info"]))
ok("ขนาดพื้นและความหนาตรงกับแบบ", (sp["L"], sp["W"], sp["floor"]["t"]) == (3000, 1800, 3.0))
ok("คานขวาง: หน้าตัดตัวยูมีปีกและตำแหน่งจากหน้ากระบะ", sp["cross"]["sec"] == "hat 60x50x2x20"
   and sp["cross"]["x"] == G0["cross_x"], f'{sp["cross"]["sec"]} {sp["cross"]["x"]}')
ok("คานยาว: กล่อง ระยะห่าง และซ้อนใต้คานขวาง", sp["rails"]["sec"] == "box 100x50x3" and sp["rails"]["spacing"] == 900
   and sp["rails"]["stacked"] is True and (sp["rails"]["x0"], sp["rails"]["x1"]) == (50, 2950), str(sp["rails"]))
ok("คานขอบข้าง หน้า ท้าย เป็นราง", sp["edge"]["sec"] == sp["edge"]["front"] == sp["edge"]["rear"] == "channel 60x40x3",
   str(sp["edge"]))
ok("ฝาหน้าและจุดยึดแชสซีอ่านจากแบบ", sp["front"] == {"h": 400, "t": 2.0} and sp["mounts"]["x"] == G0["mount_x"],
   f'{sp["front"]} {sp["mounts"]}')
# 2.12 ขั้น 5: ปริมาตรจริงจากผิว (Divergence) แทนเส้นรอบรูป × 1.08 — เดิม 30.5 กก. (ค่าประมาณ) → ชิ้นอื่น 28.48 กก. พอดี
# + ส่วนที่โมเดลคิดขาดรายกลุ่ม (คานขอบ/คานยาวในแบบหนักกว่าในโมเดลเล็กน้อย) = 30 กก.
_loose = ((300 * 400 - 296 * 396) * 500 + 5 * 250 * 300 + 3 * (50 * 50 - 44 * 44) * 1100) * 7.85e-6
near("ชิ้นส่วนที่ไม่ใช่โครงสร้าง: น้ำหนักจากปริมาตรจริง (กก.)", rc["info"]["mass"]["loose_kg"], _loose, 0.3)
ok("น้ำหนักส่วนที่ไม่อยู่ในโมเดล = ชิ้นอื่น + ส่วนที่โมเดลคิดขาดรายกลุ่ม (ไม่ติดลบ)",
   sp["extra_kg"] == round(rc["info"]["mass"]["loose_kg"] + rc["info"]["mass"]["add_kg"]) == 30
   and all(g["add_kg"] >= 0 for g in rc["info"]["mass"]["groups"]), f'{sp["extra_kg"]} {rc["info"]["mass"]}')
ok("แยกชิ้นส่วนอื่นออกจากโครงสร้าง", {g["names"][0] for g in rc["others"]} == {"กล่องเครื่องมือ", "แผ่นกันโคลน"})
ri = body.analyze({**sp, "mesh": 100}, detail=False)
ok("ค่าที่นำเข้าวิเคราะห์ได้ทันที", ri["status"] in ("pass", "marginal", "fail") and ri["mass"]["body_kg"] > 250,
   f'{ri["status"]} โครง {ri["mass"]["body_kg"]:.0f} กก.')
cad2 = step.read(stepgen.flat_tray(names=False))
r2 = recognize.recognize(cad2)
ok("ไม่มีชื่อบอกหน้า-ท้าย ก็หาทิศหน้าจากฝาหน้าได้", r2["info"]["front_known"] and r2["spec"]["cross"]["x"] == G0["cross_x"])
r3 = recognize.recognize(cad2, "flat", flip=True)
ok("สลับหน้า-ท้าย: ตำแหน่งคานขวางกลับด้าน", r3["spec"]["cross"]["x"] == sorted(3000 - x for x in G0["cross_x"])
   and "front" not in r3["spec"], str(r3["spec"]["cross"]["x"]))
r4 = recognize.recognize(cad, "trailer")
ok("เลือกชนิดงานเองได้ และเตือนค่าที่อ่านจากแบบไม่ได้", r4["spec"]["kind"] == "trailer" and r4["spec"]["tow"]["axle_x"] == 1560
   and any("เพลา" in w for w in r4["warnings"]))
# หางลาก: คันลากที่ยื่นเลยหน้าตู้ → อ่านตำแหน่งหัวลากและจุดยึดจากแบบ (เพลาไม่มีล้อในแบบ จึงยังเป็นค่าประมาณ)
r5 = recognize.recognize(step.read(stepgen.flat_tray({"extra": [
    ("คันลาก", stepgen.box(100, 50, 3), 2200, (3000 - 700, -3 - 60 - 100 - 100, 25), (1, 0, 0), (0, 0, -1))]})))
t5 = r5["spec"].get("tow") or {}
ok("หางลาก: รู้ชนิดงานจากคันลาก และอ่านหัวลาก/จุดยึดคันลากจากแบบ", r5["info"]["kind"] == "trailer"
   and (t5.get("coupling_x"), t5.get("attach_x"), t5.get("tongue")) == (-1500, 700, True)
   and any("หัวลากและคันลากอ่านจากแบบ" in w_ for w_ in r5["warnings"])
   and any("ชุดเพลาอ่านจากแบบไม่ได้" in w_ for w_ in r5["warnings"]), f'{t5} {r5["info"]["kind"]}')
zs = sx.parse("hat 77x52.5x1.5x28.5")
ok("หน้าตัดตัวยูมีปีกจากแบบจริงอ่านเป็นค่าหน้าตัดได้", abs(zs.b - 109.5) < 1e-9 and zs.Iy > sx.parse("hat 77x52.5x1.5").Iy)
# หน้าตัดไม่สมมาตร (ตัว Z ปีกไม่เท่า) แทนด้วยรางปีกเท่าที่โมดูลัสหน้าตัดเท่าของจริง
zw = stepgen.Writer()
zsec = [[(0, 0), (56, 0), (56, 2), (2, 2), (2, 100), (-36, 100), (-36, 98), (0, 98)]]
zb = zw.solid("z", zsec, 2600)
zpd, zrep = zw.product("z", [zb, zw.axis()], brep=True)
zm = step.read(zw.text())["solids"][0]
zsol = {"lo": zm["pts"].min(axis=0), "hi": zm["pts"].max(axis=0), "planes": zm["planes"],
        "t": recognize._thickness(zm["planes"])}
zr = recognize._section(zsol, 2, 0, 1)
za = 2 * 100 + 54 * 2 + 36 * 2
zc = (54 * 2 * 1 + 36 * 2 * 99 + 200 * 50) / za
ziy = 2 * 100 ** 3 / 12 + 200 * (50 - zc) ** 2 + 108 * (1 - zc) ** 2 + 72 * (99 - zc) ** 2
ok("ตัว Z: อ่านความหนาและบอกว่าแทนด้วยรางเทียบเท่า", zsol["t"] == 2.0 and zr["sec"].startswith("channel 100x")
   and "ตัว Z" in zr["note"], f'{zr["sec"]} — {zr["note"]}')
near("ตัว Z: โมดูลัสหน้าตัดของรางเทียบเท่า เท่าของจริง", sx.parse(zr["sec"]).Zy, ziy / max(zc, 100 - zc), 4.0)
# ภาพ 3 มิติจากรูปทรงจริงในไฟล์แบบ (ผิวของทุกชิ้น → ท่อนผิวในพิกัดโมเดล)
from rrs_cae.cadimport import mesh as cadmesh   # noqa: E402

cadf = step.read(stepgen.flat_tray(), faces=True)
ok("อ่านผิวเพิ่มแล้วข้อมูลที่ใช้จำแนกไม่เปลี่ยน", "faces" not in cad["solids"][0] and all(
    np.array_equal(a_["pts"], b_["pts"]) and np.array_equal(a_["planes"], b_["planes"])
    for a_, b_ in zip(cad["solids"], cadf["solids"])))
ff = cadf["solids"][0]["faces"]
fvol, fo = 0.0, 0
for (nring, fn, _flag, _col), m_ in zip(ff["polys"], ff["rings"]):
    fq = ff["pts"][fo:fo + m_]
    fo += m_
    fr = np.roll(fq, -1, axis=0)
    fvol += float(fq[0] @ np.asarray(fn)) * float(np.linalg.norm(np.cross(fq, fr).sum(axis=0))) / 6
ok("ผิวแผ่นพื้นครบ 6 ด้าน หันออกนอกชิ้นงาน", len(ff["polys"]) == 6 and sum(ff["rings"]) == len(ff["pts"]) == 24
   and all(p_[0] == 1 for p_ in ff["polys"]))
near("ปริมาตรจากผิวของแผ่นพื้น (ทิศผิวถูก → ค่าบวกเท่าของจริง)", fvol, 3000 * 1800 * 3, 0.001)
rv = recognize.recognize(cadf)
vm = rv["mesh"]
vs = {s_["n"]: s_["b"] for s_ in vm["solids"]}
ok("ไม่ได้ขออ่านผิว ก็ไม่มีภาพแบบ และค่าโครงสร้างเท่าเดิม", rc["mesh"] is None and rv["spec"] == rc["spec"])
ok("ภาพแบบอยู่ในพิกัดเดียวกับโมเดลคำนวณ (พื้นที่ z=0 ฝาหน้าที่ x=0)", vs["พื้น"] == [0.0, -900.0, -1.5, 3000.0, 900.0, 1.5]
   and vs["ฝาหน้า"] == [0.0, -900.0, 1.5, 2.0, 900.0, 401.5] and (vm["L"], vm["W"], vm["tf"]) == (3000, 1800, 3.0),
   f'{vs["พื้น"]} {vs["ฝาหน้า"]}')
ok("ภาพแบบมีทุกชิ้นรวมชิ้นที่ไม่ใช่โครงสร้าง พร้อมบทบาท", len(vm["solids"]) == 18
   and {s_["r"] for s_ in vm["solids"]} >= {"floor", "cross", "rail", "edge", "mount", "front", "other"})
vv = np.asarray(vm["v"]).reshape(-1, 3)
vo, vmax = 0, 0.0
for n_ in vm["rl"]:
    ve = np.sort(np.ptp(vv[vm["ri"][vo:vo + n_]], axis=0))
    if ve[1] >= cadmesh.MIN_WIDTH:              # ขอบความหนาแผ่น (แคบ) ไม่ต้องตัด
        vmax = max(vmax, float(ve[2]))
    vo += n_
ok("ผิวยาวถูกตัดเป็นท่อนสั้น และดัชนีจุดครบ", vmax <= cadmesh.MAX_PIECE * 1.3 + 1e-6 and vo == len(vm["ri"]) == len(vm["re"])
   and len(vm["ps"]) == vm["pieces"] == len(vm["rn"]) and len(vm["pn"]) == 3 * vm["pieces"] and vm["dropped"] == 0,
   f'ท่อนยาวสุด {vmax:.0f} มม. · {vm["pieces"]} ท่อน')
vtop = sum(1 for k_ in range(vm["pieces"]) if vm["solids"][vm["ps"][k_]]["r"] == "floor" and vm["pn"][3 * k_ + 2] == 100)
ok("ผิวบนของแผ่นพื้นหันขึ้น (แนวตั้งฉากตามพิกัดโมเดล)", vtop >= 3000 * 1800 / (cadmesh.MAX_PIECE * 1.3) ** 2, f"{vtop} ท่อน")
vf = recognize.recognize(cadf, "flat", flip=True)["mesh"]
ok("สลับหน้า-ท้าย: ภาพแบบกลับด้านตามค่าโครงสร้าง", {s_["n"]: s_["b"] for s_ in vf["solids"]}["ฝาหน้า"][0] == 2998.0
   and vf["box"][2] == vm["box"][2])
tA, tb = cadmesh.transform(0, 2, 1, False, -1.0, 100.0, 3100.0, 40.0, 7.0)
ok("การย้ายพิกัดเป็นการหมุนล้วน ไม่กลับซ้ายขวา", abs(float(np.linalg.det(tA)) - 1) < 1e-12
   and np.allclose(tA @ np.array([3100.0, 7.0, 40.0]) + tb, 0))
vb = cadmesh.build([{"name": s_["name"], "role": "other", "raw": s_} for s_ in cadf["solids"]], np.eye(3), np.zeros(3), budget=300)
ok("แบบที่ผิวเยอะเกินงบ: ตัดผิวเล็กที่มองไม่เห็นออกก่อน", 0 < vb["pieces"] < vm["pieces"] and vb["dropped"] == vm["pieces"] - vb["pieces"],
   f'{vm["pieces"]} → {vb["pieces"]}')
try:
    step.read(b"this is not a step file")
    ok("ไฟล์ที่ไม่ใช่ STEP ต้องถูกปฏิเสธ", False)
except step.StepError:
    ok("ไฟล์ที่ไม่ใช่ STEP ต้องถูกปฏิเสธ", True)
try:
    recognize.recognize({"solids": [s for s in cad["solids"] if s["name"] != "พื้น"]})
    ok("แบบที่ไม่มีแผ่นพื้นต้องแจ้งให้ผู้ใช้ทราบ", False)
except recognize.RecognizeError as e:
    ok("แบบที่ไม่มีแผ่นพื้นต้องแจ้งให้ผู้ใช้ทราบ", "แผ่นพื้น" in str(e))

# ---- โครงสองชั้น: คานยาวคู่ใน (วาดเป็นแท่งตัน) + คานขวางล่างระดับคานยาว
ex = [("คานใน", stepgen.rect(50, 100), 3000, (0, -103, sg * 300 + 25), (1, 0, 0), (0, 0, -1)) for sg in (-1, 1)] \
    + [("คานล่าง", stepgen.box(100, 50, 3), 850, (x, -163, -425), (0, 0, 1), (1, 0, 0)) for x in (1000, 2000)]
cad6 = step.read(stepgen.flat_tray({"extra": ex}))
r6 = recognize.recognize(cad6)
s6 = r6["spec"]
ok("คานยาวคู่ในและคานขวางล่างอ่านจากแบบ", s6.get("inner") == {"sec": "flat 100x50", "spacing": 600, "mat": "SS400"}
   and s6["lower"]["sec"] == "box 100x50x3" and len(s6["lower"]["x"]) == 2 and "secs" not in s6["lower"],
   f'{s6.get("inner")} {s6.get("lower")}')
ok("ชิ้นที่วาดเป็นแท่งตันถูกแจ้งให้ยืนยัน", r6["info"]["solid"]["n"] == 2 and r6["info"]["solid"]["t"] is None
   and any("inner.sec" in a["p"] for a in s6["assumed"]), str(r6["info"]["solid"]))
r7 = recognize.recognize(cad6, solid_t=3)
s7 = r7["spec"]
ok("บอกความหนาผนังแล้วแท่งตันคิดเป็นเหล็กกล่อง", s7["inner"]["sec"] == "box 100x50x3" and r7["info"]["solid"]["t"] == 3
   and not any("inner.sec" in a["p"] for a in s7["assumed"]), str(s7["inner"]))
kg_in = lambda r: next(g["kg"] for g in r["groups"] if g["role"] == "inner")
near("น้ำหนักคานคู่ในตามเหล็กกล่อง (กก.)", kg_in(r7), 2 * sx.parse("box 100x50x3").A * 3000 * 7.85e-6, 1.0)
ok("แท่งตันหนักกว่าเหล็กกล่องหลายเท่า (เดิมคิดเกินจริง)", kg_in(r6) > 4 * kg_in(r7), f"{kg_in(r6):.0f} → {kg_in(r7):.0f} กก.")
a6 = body.analyze({**s7, "mesh": 100}, detail=False)
b6 = body.analyze({**s7, "mesh": 100, "inner": None, "lower": None}, detail=False)
grp6 = {g["label"] for g in a6["mass"]["groups"]}
# กรณีเบรก/เข้าโค้ง (รุ่น 2.71) เป็นข้อมูล ไม่อยู่ในผลตัดสิน — ข้อนี้เทียบเฉพาะกรณีโหลดเดิม
cr = lambda r: max(k["util"] for c in r["cases"] if c["key"] not in ("brake", "corner")
                   for k in c["checks"] if k["part"] == "cross" and k["kind"] == "stress")
ok("คานคู่ในและคานขวางล่างอยู่ในโมเดลและช่วยรับแรง", {"คานยาวคู่ในใต้พื้น", "คานขวางล่าง (ระดับคานยาว)"} <= grp6 and cr(a6) < 0.8 * cr(b6),
   f"คานขวาง {cr(b6) * 100:.0f} % → {cr(a6) * 100:.0f} %")
try:
    body.normalize({"kind": "flat", "inner": {"sec": "box 100x50x3", "spacing": 5000}})
    ok("ระยะห่างคานคู่ในที่เกินความกว้างพื้นต้องถูกแจ้ง", False)
except ValueError as e:
    ok("ระยะห่างคานคู่ในที่เกินความกว้างพื้นต้องถูกแจ้ง", "คานยาวคู่ใน" in str(e))
# ---- หางลากเพลาคู่มีโตงเตง: แรงเข้าคานยาวที่หูหน้า · โตงเตง · หูหลัง ต้องเป็น 1 : 2 : 1
from rrs_cae.fea.solver import solve   # noqa: E402
mt, mmeta = body.build({"kind": "trailer", "mesh": 100})
rt = next(iter(solve(mt).values()))
Xt = mt.coords
hang = {}
for k, bm in enumerate(mt.beams):
    if bm.sec.name == "strut" and abs(Xt[bm.n1][2] - Xt[mmeta["RN"][mmeta["jr"][0]][mmeta["ir"][0]]][2]) < 1e-6 and Xt[bm.n1][1] < 0:
        x = round(float(Xt[bm.n1][0]))
        hang[x] = hang.get(x, 0.0) + abs(float(rt["beam_force"][k][0]))
hx = sorted(hang)
ok("ค่าตั้งต้นหางลากใช้ระยะหูแหนบจากแบบจริง: ศูนย์ 2,540 หู ±870 มีโตงเตง", hx == [1670, 2540, 3410], str(hx))
near("แรงที่โตงเตง = 2 เท่าของหูหน้า", hang[2540] / hang[1670], 2.0, 0.01)
near("หูหน้าและหูหลังรับเท่ากัน", hang[3410] / hang[1670], 1.0, 0.01)
r2pt = body.analyze({"kind": "trailer", "mesh": 100, "tow": {"equalizer": False}}, detail=False)
ok("ไม่มีโตงเตงยังวิเคราะห์ได้ (หูแหนบ 2 จุด)", r2pt["status"] in ("pass", "marginal", "fail"))

# ---- ค่าที่ไม่ได้อ่านจากแบบต้องถูกบอก ไม่ใช่ใส่ค่าตั้งต้นเงียบ ๆ
asm = {p for a in rc["spec"]["assumed"] for p in a["p"]}
ok("แบบพื้นเรียบที่อ่านได้ครบ: ค้างแต่น้ำหนักบรรทุก", asm == {"payload_kg"}, str(asm))
rd = recognize.recognize(cad, "dump")
asd = {p for a in rd["spec"]["assumed"] for p in a["p"]}
ok("นำเข้าเป็นดั้มพ์: ชุดยก ฝาข้าง ขอบบนหน้าโปร เป็นค่าตั้งต้นที่ต้องยืนยัน",
   {"lift.cyl_x", "lift.cyl_sec", "front.top", "payload_kg"} <= asd and any(p.startswith("sides") for p in asd), str(sorted(asd)))
ok("ค่าที่ต้องยืนยันติดไปกับแบบหลังวิเคราะห์", body.normalize(rd["spec"])["assumed"] == rd["spec"]["assumed"])
for bad_spec, word in (({"kind": "flat", "L": 2000}, "ตำแหน่งคานขวาง"), ({"kind": "flat", "cross": {"x": None}, "L": 2000}, "ตำแหน่งจุดยึด")):
    try:
        body.normalize(bad_spec)
        ok(f"{word}ที่เกินความยาวพื้นต้องถูกแจ้ง", False)
    except ValueError as e:
        ok(f"{word}ที่เกินความยาวพื้นต้องถูกแจ้ง", word in str(e) and "อยู่นอกพื้น" in str(e), str(e))
ok("ข้อมูลรถไม่ครบ = ยังคำนวณน้ำหนักลงเพลาไม่ได้", not body.vehicle_ready(None) and not body.vehicle_ready({"wheelbase": 3270})
   and body.vehicle_ready({"wheelbase": 3270, "body_x0": 1300, "kerb_front": 1300, "kerb_rear": 1000}))

# ---- ใบสั่งงานช่าง: รายการตัดเหล็กจากสิ่งที่ผู้ช่วยเปลี่ยน (2.10)
import copy  # noqa: E402
from rrs_cae.fea import assist as _as  # noqa: E402
_b = body.normalize(body.defaults("dump"))
_a = copy.deepcopy(_b)
_a["rails"]["sec"] = _b["rails"]["sec"] + " + flat 50x6 ^-53"
_a["cross"]["x"] = [100, 500, 700, 900, 1300, 1700, 2100, 2300]
_a["floor"]["t"] = 4.0
_w = _as.worklist({**_b, "cross": {**_b["cross"], "x": [100, 500, 900, 1300, 1700, 2100, 2300]}}, _a)
_rl = next(r for r in _w["rows"] if r["part"] == "คานยาว")
ok("ใบสั่งงาน: ชิ้นเสริมบอกเฉพาะเหล็กที่เพิ่ม จำนวน ความยาว และน้ำหนัก",
      "เสริม" in _rl["action"] and _rl["qty"] == 2 and _rl["len"] == 2400 and abs(_rl["kg"] - 2 * 2.4 * 50 * 6 * 7.85e-3) < 0.1
      and "แบน" in _rl["sec"], str(_rl))
_cx = next(r for r in _w["rows"] if "เพิ่มคานขวาง" in r["action"])
ok("ใบสั่งงาน: คานขวางที่เพิ่มบอกตำแหน่งวัดจากหน้า", _cx["qty"] == 1 and "700" in _cx["where"] and _w["plan"]["new"] == [700]
      and len(_w["plan"]["cross"]) == 8, str(_cx))
_fl = next(r for r in _w["rows"] if r["part"] == "แผ่นพื้น")
ok("ใบสั่งงาน: แผ่นพื้นบอกขนาดแผ่นและน้ำหนัก", abs(_fl["kg"] - 2400 * 1750 * 4 * 7.85e-6) < 0.2 and "4" in _fl["sec"]
      and abs(_w["total_kg"] - sum(r["kg"] for r in _w["rows"])) < 0.2, str(_fl))

# ------------------------------------------------------------------ 2.12 ค่าที่แสดงต้องเท่ากับค่าที่คำนวณ
print("\n[2.12] ค่าที่แสดงบนจอ = ค่าที่คำนวณ (น้ำหนักใช้งาน) · ของหนักชิ้นเดียว · บรรทุกสูงสุด · ใบสั่งงาน")
d = res["dump"]
dm, dcs = d["mesh"], {c["key"]: c for c in d["cases"]}
for key in ("road", "lift", "point"):
    uz = np.array(dm["cases"][key]["u"]).reshape(-1, 3)[:, 2]
    near(f"ดั้มพ์ {key}: ระยะยุบบนภาพ 3 มิติ = ระยะยุบสูงสุดในตาราง (น้ำหนักใช้งาน)", float(-uz.min()), dcs[key]["max_dz"], 1.0)
    # จุดที่ยุบเท่ากัน (ซ้าย-ขวาสมมาตร) ถือว่าเป็นจุดสูงสุดได้ทุกจุด
    tops = np.array(dm["xyz"]).reshape(-1, 3)[uz <= uz.min() + 1e-6 * max(1.0, -uz.min())]
    ok(f"ดั้มพ์ {key}: บอกตำแหน่ง x, y ของจุดที่ยุบมากสุด ตรงกับจุดบนภาพ",
       any(abs(q[0] - dcs[key]["max_dz_at"][0]) < 1 and abs(q[1] - dcs[key]["max_dz_at"][1]) < 1 for q in tops),
       str(dcs[key]["max_dz_at"]))
ok("ภาพ 3 มิติ: ส่งตัวคูณของแต่ละกรณี (ความเค้นยังเป็นค่าคูณตัวคูณ)", dm["cases"]["road"]["gf"] == 1.5 and dm["cases"]["static"]["gf"] == 1.0)
ok("ภาพ 3 มิติ: กรณีช่วยคำนวณ (น้ำหนักโครงอย่างเดียว) ไม่แสดง", "point0" not in dm["cases"] and "point0" not in dcs)
judged_keys = [c["key"] for c in d["cases"] if not c["advisory"]]
env_bs = np.max([dm["cases"][k]["beam_stress"] for k in judged_keys], axis=0)
ok("ภาพรวมทุกกรณี: ความเค้นคาน = ค่าสูงสุดรายชิ้นจากกรณีที่ใช้ตัดสิน",
   len(dm["env"]["beam_stress"]) == len(dm["beams"]) and np.allclose(dm["env"]["beam_stress"], env_bs, atol=0.011))
ok("ภาพรวมทุกกรณี: มีความเค้นแผ่นรายจุดให้เมาส์ชี้", len(dm["env"]["vm"]) == d["model"]["nodes"])
hot_ok = all(dm["cases"][k]["nu"][n] == 0 and dm["cases"][k]["vm"][n] > 0 for k in dm["cases"] for n in dm["cases"][k]["hot"])
ok("จุดรองรับที่ไม่นำมาตัดสิน: ส่งรายการให้ภาพบอกว่า 'ไม่นำมาตัดสิน' (ไม่ใช่ 0 %)", hot_ok)
# A6 ของหนักชิ้นเดียว: ซ้อนผลน้ำหนักโครง + ชิ้นหนัก แล้วยืนยันด้วยการคำนวณซ้ำที่ค่าที่ได้ (เดิม 356 กก. → ยืนยันแล้วยุบ 150 %)
pt = dcs["point"]["point"]
spt = body.normalize({"kind": "dump"})
spt["point"] = {**spt["point"], "kg": pt["allow_static_kg"]}
rp = next(c for c in body.analyze(spt, detail=False)["cases"] if c["key"] == "point")
u_sag = next(k["util"] for k in rp["checks"] if k.get("key") == "floor_sag")
u_vm = next(k["util"] for k in rp["checks"] if k.get("key") == "vm" and k["part"] == "floor") / rp["factor"]
ok("ของหนักชิ้นเดียว (ดั้มพ์): ที่น้ำหนักที่โปรแกรมบอก พื้นยุบไม่เกินเกณฑ์ (≤ 1.01) และไม่เผื่อเกินไป (≥ 0.97)",
   0.97 <= u_sag <= 1.01 and u_vm <= 1.01, f'{pt["allow_static_kg"]:.1f} กก. → ยุบ {u_sag:.3f} ความเค้นจอดนิ่ง {u_vm:.3f}')
ok("ของหนักชิ้นเดียว (ดั้มพ์): บอกตัวจำกัด (พื้นยุบ) และน้ำหนักขณะวิ่งไม่มากกว่าตอนจอด",
   pt["governs"] == "defl" and pt["allow_kg"] <= pt["allow_static_kg"] + 1e-6 and not pt["dead_over"], str(pt.get("by")))
fpt = next(c for c in res["flat"]["cases"] if c["key"] == "point")["point"]
# 2.12 ขั้น 4: แผ่น 1.2 มม. ยุบหลายเท่าความหนา คิดแรงดึงในแผ่นแล้ว (ตัดสินที่ค่าบน ขอบเลื่อนเข้าได้)
#   เดิม (เชิงเส้น): ยุบเกินเกณฑ์ 1.89 เท่าแม้ไม่มีของ (dead_over) · รับของชิ้นเดียว 101/94 กก.
#   ใหม่: ไม่มีของ 0.87 เท่าเกณฑ์ · รับของชิ้นเดียวราว 50–60 กก.
#   2.12 ขั้น 5: น้ำหนักส่วนที่ไม่อยู่ในโมเดลของพื้นเรียบ (ฝาข้าง บังโคลน ตะแกรงหน้า 250 กก.) วางรอบขอบพื้น ไม่ได้กดแผ่นพื้น
#   ไม่มีของ 0.87 → 0.26 เท่าเกณฑ์ · รับของชิ้นเดียว 60 → 137 กก. (แผ่ทั่วพื้นแบบเดิมยังได้ 0.873 / 59.9 กก. เท่าเดิม)
ok("ของหนักชิ้นเดียว (พื้นเรียบ 1.2 มม.): คิดแรงดึงในแผ่นแล้ว ไม่มีของยังไม่เกินเกณฑ์ (เดิมเชิงเส้น 1.89 เท่า)",
   not fpt["dead_over"] and 0.2 < fpt["dead_util"]["defl"] < 0.35 and 110 <= fpt["allow_static_kg"] <= 160,
   f'{fpt["dead_util"]} · {fpt["allow_static_kg"]:.0f} กก.')
fa = {a["key"]: a for a in assist.answers(res["flat"])}
ok("คำตอบของหนักชิ้นเดียว: บอกทั้งจอดนิ่งและขณะวิ่ง",
   "จอดนิ่ง" in fa["point"]["a"] and "ขณะวิ่ง" in fa["point"]["a"], fa["point"]["a"])
# A7 น้ำหนักบรรทุกสูงสุดต้องคิดแรงกดลูกบอล และยืนยันด้วยการคำนวณ (เดิม: หางลาก 590 กก. "ทุกรายการผ่าน" ที่จริงไม่ผ่าน)
ct = assist.capacity({"kind": "trailer"})
ok("บรรทุกสูงสุด หางลากแบบเดิม: 0 กก. ติดแรงกดลูกบอล ไม่บอกว่าผ่าน",
   ct["payload_max"] == 0 and "ลูกบอล" in ct["governed"]["what"] and ct["status_at_max"] == "fail", str(ct["governed"]))
tball = {"kind": "trailer", "rails": {"sec": "c 180x70x20x3", "mat": "S700MC"}, "floor": {"t": 4, "mat": "AL5052_H32"},
         "tow": {"axle_x": 3180}, "rules": {"ball_min": 8.0}}
cb = assist.capacity(tball)
r_at = body.analyze(assist._scaled(tball, cb["payload_max"], cb["rated"]), detail=False)
r_over = body.analyze(assist._scaled(tball, cb["payload_max"] + 20, cb["rated"]), detail=False)
ball = lambda r: [k["status"] for k in r["rules"] if "ลูกบอล" in k["what"]]
ok("บรรทุกสูงสุด หางลากแรงกดลูกบอลขั้นต่ำ 8 %: ติดแรงกดลูกบอล ที่ค่านั้นผ่าน เกินไป 20 กก. ไม่ผ่าน",
   "ลูกบอล" in cb["governed"]["what"] and cb["status_at_max"] != "fail" and r_at["status"] != "fail"
   and "fail" in ball(r_over), f'{cb["payload_max"]} กก. {cb["status_at_max"]}')
# C7 ร้อยละกับสถานะใช้เกณฑ์เดียวกัน
ok("ร้อยละที่แสดง: 99.79 % ที่ผ่าน = 99 % · เกินไป 0.03 % = 101 % · 29 % = 29 %",
   body.pct(0.9979) == 99 and body.pct(1.0003) == 101 and body.pct(0.29) == 29 and body.pct(1.0) == 100)
_rr = []
body._rule_row(_rr, "ทดสอบ", 1300.4, 1300, "กก.")
ok("ข้อกำหนดน้ำหนักใช้เกณฑ์ไม่ผ่านเดียวกับผลตรวจ (เกิน 100 % = ไม่ผ่าน)", _rr[0]["status"] == "fail" and body._status(0.9) == "marginal")
# C8 กุญแจคงที่: เพิ่มคานขวางแล้วช่วงพื้นเปลี่ยน ยังจับคู่ก่อน-หลังได้
r5 = body.analyze({"kind": "flat", "mesh": 100}, detail=False)
r8 = body.analyze({"kind": "flat", "mesh": 100, "cross": {"x": None, "pitch": 300}}, detail=False)
k5 = {assist.check_key(k): k for c in r5["cases"] for k in c["checks"]}
k8 = {assist.check_key(k): k for c in r8["cases"] for k in c["checks"]}
fk = ("road", "floor", "floor_sag")
ok("เทียบสองฉบับ: พื้นยุบก่อน-หลังเพิ่มคานขวางจับคู่เป็นรายการเดียว", fk in k5 and fk in k8
   and k5[fk]["what"] != k8[fk]["what"], f'{k5.get(fk, {}).get("what")} → {k8.get(fk, {}).get("what")}')
old_row = {kk: v for kk, v in k5[fk].items() if kk != "key"}
ok("ผลที่บันทึกจากรุ่นก่อน (ไม่มี key) ได้กุญแจเดียวกับรุ่นใหม่", assist.check_key(old_row) == fk)
# C9 ใบสั่งงาน: หน้าตัดประกอบเปลี่ยน — ทีละชิ้นพร้อมตำแหน่ง ไม่ซ้ำ ไม่สั่งเหล็กที่ไม่ใช้
_tb = body.normalize(body.defaults("trailer"))
_ta = copy.deepcopy(_tb)
_ta["rails"]["sec"] = "box 100x50x3 + box 100x50x3 ^-100"
_tw = [r for r in _as.worklist(_tb, _ta)["rows"] if r["part"] == "คานยาว"]
_kg1 = sx.box(100, 50, 3).A * 7.85e-6 * 2 * 5700
ok("ใบสั่งงาน หน้าตัดประกอบ: ชิ้นหลักคงเดิม (0 กก.) ชิ้นใหม่บอกตำแหน่งใต้ 100 มม. ท่อขอบเดิมบอกว่าไม่ใช้แล้ว",
   len(_tw) == 3 and _tw[0]["kg"] == 0 and "คงชิ้นเดิม" in _tw[0]["action"]
   and "ชิ้นที่ 2/2" in _tw[1]["action"] and "ต่ำกว่า" in _tw[1]["where"] and "100" in _tw[1]["where"]
   and abs(_tw[1]["kg"] - _kg1) < 0.2 and "ไม่ใช้แล้ว" in _tw[2]["action"] and _tw[2]["kg"] == 0
   and "75" in _tw[2]["sec"], str([(r["action"], r["kg"]) for r in _tw]))

# ------------------------------------------------------------------ 2.12 ขั้น 2: แบบที่บันทึกไว้ ค่าตัวอย่าง ค่าผิด เครื่องสำนักงาน CalculiX
print("\n[2.12-2] แบบจากรุ่นเก่า · ค่าตัวอย่าง · ค่าที่เป็นไปไม่ได้ · หน่วยความจำ · ตรวจซ้ำด้วย CalculiX")
import json as _json      # noqa: E402
import re as _re          # noqa: E402
import sqlite3 as _sq     # noqa: E402
from rrs_cae.fea import report as _rep, specver  # noqa: E402
# C1 แบบหางลากที่บันทึกจากรุ่น 2.6 (ยังไม่มีตัวเลือกโตงเตง) — ค่าตั้งต้นของ 2.6 ตามที่ service.fea_run บันทึกลงทะเบียน
_old26 = {"kind": "trailer", "name": "หางลากตู้ทึบ Ford 5.70 × 1.80 ม.", "L": 5700.0, "W": 1800.0, "mesh": 75.0,
          "floor": {"t": 3.0, "mat": "SS400"}, "cross": {"sec": "box 50x50x2.3", "pitch": 600, "first": 450, "mat": "SS400"},
          "spine": {"sec": "box 75x38x3", "mat": "SS400"},
          "rails": {"sec": "box 100x50x3 + box 75x38x3 ^62.5 >44", "spacing": 1712, "stacked": False, "mat": "SS400"},
          "edge": {"front": "box 75x38x3", "rear": "box 75x38x3", "mat": "SS400"}, "extra_kg": 511, "unsprung_kg": 250,
          "payload_kg": 3200.0, "df": 2.0,
          "tow": {"coupling_x": -1556, "axle_x": 2634, "hanger_dx": 490, "drawbar": "box 100x50x3", "attach_x": 700,
                  "tongue": True, "cross": "box 100x50x3"},
          "pallets": [{"kg": 1600, "x": 1425, "a": 1200, "b": 1000}, {"kg": 1600, "x": 4275, "a": 1200, "b": 1000}],
          "rules": {"gross_max": 4500, "tare_max": 1300, "ball_min": 4.0, "ball_max": 10.0, "tail_drop": 20.0},
          "limits": {"sf": 1.5, "floor_ratio": 150.0, "beam_ratio": 250.0, "cantilever_ratio": 125.0}}
_mg = specver.migrate_saved(_old26)
ok("แบบเก่า (ไม่มีเลขรุ่น): เติมโตงเตง = ไม่มี ตามที่เคยคำนวณ และขึ้นรายการให้ตรวจ",
   _mg["tow"]["equalizer"] is False and _mg["v"] == specver.SPEC_VERSION
   and any(a["p"] == ["tow.equalizer"] for a in _mg["assumed"]) and "equalizer" not in _old26["tow"])
ok("แปลงซ้ำไม่เพิ่มรายการซ้ำ และแบบรุ่นปัจจุบันไม่ถูกแตะ", specver.migrate_saved(_mg) is _mg
   and len(specver.migrate_saved({**_old26, "assumed": _mg["assumed"]})["assumed"]) == len(_mg["assumed"]) == 3)
ok("ค่าแบบที่ไม่มีเลขรุ่นในการคำนวณปกติ = แบบรุ่นนี้ (ยังมีโตงเตงตามแบบจริง)",
   body.normalize({"kind": "trailer"})["tow"]["equalizer"] is True and body.normalize({"kind": "dump"})["v"] == specver.SPEC_VERSION)
_rail = lambda r: max(k["value"] for c in r["cases"] for k in c["checks"] if k["part"] == "rail" and k["kind"] == "stress")
_tdrop = lambda r: next(c["trailer"]["tail_drop"] for c in r["cases"] if c["key"] == "uniform")
_r_as = body.analyze(_old26, detail=False)
_r_mg = body.analyze(_mg, detail=False)
# ค่าตอนบันทึกใน 2.6 = 376.4 MPa · 48.57 มม. (มุมฉาก สูตรไม่มีเครื่องหมาย) — 2.12 ขั้น 3 คิดมุมโค้งและ Iyz
# ค่าจึงสูงขึ้นราว 5 % / 3 % ตามหน้าตัดจริง แต่ต้องเท่ากับการคำนวณแบบเดิม "ไม่มีโตงเตง" ในรุ่นนี้พอดี
_r_ne = body.analyze({**_old26, "extra_at": "floor", "tow": {**_old26["tow"], "equalizer": False}}, detail=False)
near("แบบหางลาก 2.6 เปิดใน 2.12: ความเค้นคานยาว = แบบเดิมไม่มีโตงเตง", _rail(_r_mg), _rail(_r_ne), 0.01)
near("แบบหางลาก 2.6 เปิดใน 2.12: ท้ายตก = แบบเดิมไม่มีโตงเตง", _tdrop(_r_mg), _tdrop(_r_ne), 0.01)
ok("แบบหางลาก 2.6: ต่างจากค่าที่บันทึก (376.4 MPa · 48.57 มม.) เฉพาะผลของมุมโค้งและ Iyz (ไม่เกิน +8 % / +4 %)",
   376.4 < _rail(_r_mg) < 376.4 * 1.08 and 48.57 < _tdrop(_r_mg) < 48.57 * 1.04,
   f"{_rail(_r_mg):.1f} MPa · {_tdrop(_r_mg):.2f} มม.")
ok("ถ้าไม่แปลง ผลเปลี่ยนเอง (+16 %) ทั้งที่แบบไม่ได้เปลี่ยน", _rail(_r_as) > 1.1 * _rail(_r_mg), f"{_rail(_r_as):.1f} MPa")
with tempfile.TemporaryDirectory() as _tmp:
    from rrs_cae.db import repo as _repo
    _con = _repo.connect(Path(_tmp, "t.db"))
    _repo.init(_con)
    _con.execute("INSERT INTO fea_model (name,kind,spec,status,summary,rev,created_at,updated_at) VALUES (?,?,?,?,?,1,?,?)",
                 ("เก่า", "trailer", _json.dumps(_old26, ensure_ascii=False), "fail", None, "2026-12-04", "2026-12-04"))
    _con.execute("INSERT OR IGNORE INTO fea_rev (model_id,rev,name,spec,status,summary,saved_at) "
                 "SELECT id,rev,name,spec,status,summary,updated_at FROM fea_model")
    _mid = _con.execute("SELECT id FROM fea_model").fetchone()[0]
    _row = _repo.fea_model_get(_con, _mid)
    _rv = _repo.fea_rev_get(_con, _mid, 1)
    _mid2 = _repo.fea_model_save(_con, None, "ใหม่", "dump", {"kind": "dump"}, "pass", None)
    _raw = _json.loads(_con.execute("SELECT spec FROM fea_model WHERE id=?", (_mid2,)).fetchone()[0])
    _con.close()
ok("อ่านแบบเก่าจากทะเบียน (ฉบับล่าสุดและประวัติ) ได้แบบที่แปลงแล้ว", _row["spec"]["tow"]["equalizer"] is False
   and _rv["spec"]["tow"]["equalizer"] is False and _row["spec"]["v"] == specver.SPEC_VERSION)
ok("บันทึกแบบแล้วติดเลขรุ่นของรูปแบบค่าแบบ", _raw.get("v") == specver.SPEC_VERSION)
# C2 ค่าตัวอย่าง: อยู่ในรายการเฉพาะแบบใหม่จากหน้าจอ ไม่อยู่ใน defaults()/normalize()
_ex = body.EXAMPLE_ASSUMED["dump"]
_nd = body.normalize({"kind": "dump"})
ok("ค่าตั้งต้นดั้มพ์ไม่มีรายการ 'ค่าตัวอย่าง' ในตัว (ยืนยันแล้วไม่กลับมาเอง)",
   "assumed" not in body.defaults("dump") and "assumed" not in _nd and not body.is_example(_nd))
ok("รายการค่าตัวอย่างชี้ช่องที่มีอยู่จริงในฟอร์ม", all(body._get(_nd, p) is not None for a in _ex for p in a["p"])
   and all(a["k"] == "example" for a in _ex))
_rx = body.analyze({**_nd, "mesh": 100, "assumed": [dict(a) for a in _ex]}, detail=False)
_h1, _h0 = _rep.html({**_rx, "pending": []}), _rep.html({**d, "pending": []})
ok("รายงานของแบบที่ยังเป็นค่าตัวอย่าง: ประทับ 'ห้ามใช้อ้างอิงการผลิต' · แบบจริงไม่ประทับ",
   body.EXAMPLE_STAMP in _h1 and "ค่าตัวอย่าง" not in _h0)
# C3 ค่าที่เป็นไปไม่ได้: บอกช่องที่ต้องแก้เป็นภาษาไทย (เดิม: คำนวณเงียบ ๆ, HTTP 500, หรือ "ค่าที่กรอกไม่ครบ: 42")
_bad = [({"kind": "dump", "cross": {"pitch": 0}}, "ระยะห่างคานขวาง"),
        ({"kind": "dump", "cross": {"pitch": -400}}, "ระยะห่างคานขวาง"),
        ({"kind": "dump", "lift": {"cyl_angle": 0}}, "มุมกระบอก"),
        ({"kind": "dump", "lift": {"cyl_angle": 90}}, "มุมกระบอก"),
        ({"kind": "dump", "lift": {"hinge_x": 5000}}, "บานพับท้าย"),
        ({"kind": "dump", "lift": {"cyl_x": 2400}}, "หัวกระบอก"),
        ({"kind": "dump", "sides": {"h": -100}}, "ความสูงฝาข้าง"),
        ({"kind": "dump", "point": {"kg": -50}}, "ของหนักชิ้นเดียว"),
        ({"kind": "dump", "bulk": {"rho": 0}}, "ความหนาแน่น"),
        ({"kind": "dump", "floor": {"mat": "SS-400"}}, "ไม่รู้จักวัสดุ"),
        ({"kind": "dump", "L": ""}, "ความยาวพื้น"),
        ({"kind": "dump", "rails": {"spacing": 0}}, "ระยะห่างคานยาว"),
        ({"kind": "trailer", "tow": {"axle_x": 6000}}, "ศูนย์ชุดเพลา"),
        ({"kind": "trailer", "tow": {"axle_x": -100}}, "ศูนย์ชุดเพลา"),
        ({"kind": "trailer", "tow": {"coupling_x": 0}}, "หัวลาก"),
        ({"kind": "trailer", "pallets": [{"kg": 1600, "x": 9000, "a": 1200, "b": 1000}]}, "พาเลทใบที่ 1"),
        ({"kind": "trailer", "pallets": [{"kg": "หนึ่งพัน", "x": 1000, "a": 1200, "b": 1000}]}, "ตัวเลข"),
        ({"kind": "flat", "mounts": {"x": [27, 783, 1675, 2660]}, "rails": {"x1": 2633}}, "จุดยึด")]
_miss = []
for _sp, _word in _bad:
    try:
        body.normalize(_sp)
        _miss.append((_sp, "ไม่แจ้ง"))
    except ValueError as _e:
        if _word not in str(_e) or not _re.search("[฀-๿]", str(_e)):
            _miss.append((_sp, str(_e)))
ok(f"ค่าที่เป็นไปไม่ได้ {len(_bad)} แบบ: แจ้งเป็นภาษาไทยพร้อมชื่อช่อง", not _miss, str(_miss[:2]))
for _t in ("box 100x50x30", "pipe 60x30", "channel 75x40x40", "c 180x70x2x3"):
    try:
        sx.parse(_t)
        ok(f"หน้าตัด '{_t}' ที่เป็นไปไม่ได้ถูกปฏิเสธ (เดิม A = 5,400 มม.² มากกว่าแท่งตัน)", False)
    except ValueError as _e:
        ok(f"หน้าตัด '{_t}' ที่เป็นไปไม่ได้ถูกปฏิเสธ (เดิม A = 5,400 มม.² มากกว่าแท่งตัน)", "เป็นไปไม่ได้" in str(_e), str(_e)[:60])
try:
    body.build({"kind": "dump", "point": {"kg": 300, "x": 2390, "y": 2000, "a": 200, "b": 200}})
    ok("ของหนักชิ้นเดียววางนอกพื้น: แจ้ง ไม่ยืดพื้นออกไปเอง", False)
except ValueError as _e:
    ok("ของหนักชิ้นเดียววางนอกพื้น: แจ้ง ไม่ยืดพื้นออกไปเอง", "นอกพื้น" in str(_e) or "ตำแหน่งของหนัก" in str(_e), str(_e))
# น้ำหนักบรรทุกที่แสดง = น้ำหนักที่ลงโครงจริงทุกกรณี (เดิม หางลากยาว 5.1 ม. กรณีของอยู่ครึ่งท้าย ลง 3,212.5 กก. แต่แสดง 3,200)
_t51 = body.analyze({"kind": "trailer", "L": 5100, "mesh": 75, "pallets": [{"kg": 1600, "x": 1425, "a": 1200, "b": 1000},
                                                                          {"kg": 1600, "x": 3800, "a": 1200, "b": 1000}]}, detail=False)
_gap = max(abs(c["total_kg"] - _t51["mass"]["body_kg"] - c["payload_kg"]) for c in _t51["cases"])
ok("น้ำหนักที่ลงโครงเท่าน้ำหนักบรรทุกที่แสดงทุกกรณี (หางลาก 5.1 ม. กรณีครึ่งท้าย เดิมเกิน 12.5 กก.)", _gap < 0.05, f"{_gap:.3f} กก.")
# C4 หน่วยความจำ: ประมาณก่อนจองเมทริกซ์ ไม่พอ = ข้อความไทย (เดิม Mesh 20 ใช้ 9.4 GB 248 วินาที หรือ MemoryError ภาษาอังกฤษ)
solver.MEM_LIMIT = 1e8
try:
    body.analyze({"kind": "dump", "mesh": 100}, detail=False)
    ok("หน่วยความจำไม่พอ: แจ้งเป็นภาษาไทยก่อนเริ่มแก้สมการ", False)
except ValueError as _e:
    ok("หน่วยความจำไม่พอ: แจ้งเป็นภาษาไทยก่อนเริ่มแก้สมการ", "หน่วยความจำ" in str(_e) and "Mesh" in str(_e), str(_e)[:70])
finally:
    solver.MEM_LIMIT = None
body.analyze({"kind": "dump", "mesh": 50}, detail=False)
ok("ประมาณหน่วยความจำ ดั้มพ์ Mesh 50: 1–3 GB (วัดจริง 0.5 GB)", 1e9 < solver.LAST_NEED < 3e9, f"{solver.LAST_NEED / 1e9:.2f} GB")
ok("Mesh หยาบกว่า 75 มม.: ผลบอกว่าความเค้นอาจต่ำกว่าจริง · 75 มม. ไม่เตือน",
   "mesh_note" in _rx and "mesh_note" not in body.analyze({"kind": "trailer"}, detail=False))
# A11 CalculiX: เครื่องหมายระยะเยื้องศูนย์คานถูก (เดิมคานใต้พื้นไปอยู่เหนือพื้น) · เทียบความเค้นแผ่นพื้น
_cm = Model()
_ns = [_cm.node(100.0 * k, 0.0, 0.0) for k in range(21)]
_bs = sx.parse("box 100x50x3")
for _a, _b in zip(_ns, _ns[1:]):
    _cm.beam(_a, _b, _bs, ST, "rail", off=(0.0, 30.0, -51.5))
_cm.fix(_ns[0], "x y z rx ry rz", "c")
_cm.case("ax", "c").node_forces = [(_ns[-1], (10000.0, 0, 0, 0, 0, 0))]
_cinp = calculix.to_inp(_cm, "ax", "offs")
_o1 = [float(v) for v in _re.findall(r"OFFSET1=(-?[0-9.eE+-]+)", _cinp)]
ok("ไฟล์ .inp: คานที่ศูนย์อยู่ต่ำกว่าจุดต่อ เขียน OFFSET1 เป็นบวกทุกชิ้น (ระยะจากศูนย์ชิ้นถึงจุดต่อ)", _o1 and min(_o1) > 0, str(_o1[:4]))
_ur = solver.solve(_cm)["ax"]["u"][_ns[-1]]
ok("RRS: ดึงคานที่ศูนย์อยู่ต่ำกว่าจุดต่อ ปลายคานโก่งลง (uz < 0) และเยื้องข้าง +y โก่งไป +y", _ur[2] < 0 and _ur[1] > 0,
   f"uz {_ur[2]:.3f} uy {_ur[1]:.3f}")
# ccx 2.21 ที่รันหลายเธรดให้ความเค้นผิดเป็นครั้งคราวกับไฟล์ .inp เดียวกัน (วัดบนเครื่องทดสอบลินุกซ์: แผ่น 64 เอลิเมนต์ข้างล่าง
# ผิด 5 จาก 150 รอบที่ 4 เธรด · ถูกทั้ง 150 รอบที่เธรดเดียว) — โมเดลเล็กสองตัวนี้จึงรันเธรดเดียวเหมือนจุดอื่นในไฟล์
# รุ่น 2.75: วัดซ้ำกับโมเดลใหญ่ขึ้น (1,024 และ 3,136 เอลิเมนต์) ก็ผิดเป็นครั้งคราวเช่นกัน (5 จาก 100 · 3 จาก 40 รอบ) ต้นเหตุคือ
# ตัวแก้สมการที่รันหลายเธรด — โปรแกรมจึงเรียก ccx ด้วย calculix.run_env() (ตัวแก้สมการเธรดเดียว) เสมอ
# ระหว่างทำรุ่น 2.75 ชุดทดสอบนี้เองเจอค่าผิดกับโมเดลขนาดจริง: ดั้มพ์ตอนยก ความเค้นแผ่นพื้นจาก ccx ได้ 52,659 MPa
# ในการรันรอบหนึ่ง (รอบอื่นได้ 24.5 MPa) — ข้อที่เรียก ccx โดยไม่กำหนดตัวแปร จึงเปลี่ยนมาเรียกด้วย calculix.run_env() ทั้งหมด
_ccx1 = dict(__import__("os").environ, OMP_NUM_THREADS="1")
_base75 = {"PATH": "x", "OMP_NUM_THREADS": "4"}
_env75 = calculix.run_env(_base75)
ok("2.75 เรียก CalculiX: ตัวแก้สมการเธรดเดียว (CCX_NPROC_EQUATION_SOLVER=1) ส่วนอื่นคงจำนวนเธรดเดิม · ไม่ทับค่าที่ผู้ใช้ตั้งเอง · ไม่แก้ตัวแปรของโปรแกรมเอง",
   _env75 == {"PATH": "x", "OMP_NUM_THREADS": "4", "CCX_NPROC_EQUATION_SOLVER": "1"}
   and calculix.run_env({"CCX_NPROC_EQUATION_SOLVER": "3"})["CCX_NPROC_EQUATION_SOLVER"] == "3"
   and calculix.run_env()["CCX_NPROC_EQUATION_SOLVER"] == __import__("os").environ.get("CCX_NPROC_EQUATION_SOLVER", "1")
   and "CCX_NPROC_EQUATION_SOLVER" not in _base75, str(sorted(_env75)))
import inspect as _insp75                                                # noqa: E402
from rrs_cae import service as _svc75                                    # noqa: E402
ok("2.75 หน้า \"ตรวจซ้ำด้วย CalculiX\" เรียก ccx ด้วยตัวแปรชุดนี้", "env=calculix.run_env()" in _insp75.getsource(_svc75.fea_ccx))
if ccx:
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "j.inp").write_text(_cinp, encoding="ascii")
        subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600, env=_ccx1)
        _dc = calculix.read_dat(Path(tmp, "j.dat").read_text())
    _uc = _dc["u"][_ns[-1]]
    near("CalculiX แรงตามแนวที่ปลาย (เยื้อง z −51.5): ระยะโก่ง uz ทิศและขนาดเท่า RRS", _uc[2], float(_ur[2]), 1.0)
    near("CalculiX แรงตามแนวที่ปลาย (เยื้อง y +30): ระยะโก่ง uy ทิศและขนาดเท่า RRS", _uc[1], float(_ur[1]), 1.0)
    # แผ่นวางอิสระสี่ด้าน: ความเค้นกลางแผ่นที่อ่านจากไฟล์ .dat ของ CalculiX = RRS = ตำรา (0.0479 qa² → 115 MPa)
    _pm = Model()
    _xs = np.linspace(0, 1000.0, 9)
    for i in range(8):
        for j in range(8):
            _pm.shell(_pm.node(_xs[i], _xs[j], 0), _pm.node(_xs[i + 1], _xs[j], 0), _pm.node(_xs[i + 1], _xs[j + 1], 0),
                      _pm.node(_xs[i], _xs[j + 1], 0), 5.0, ST, "floor")
    for i in range(9):
        for j in range(9):
            if i in (0, 8) or j in (0, 8):
                _pm.fix(_pm.node(_xs[i], _xs[j], 0), "z")
    _pm.fix(_pm.node(0, 0, 0), "x y")
    _pm.fix(_pm.node(1000.0, 0, 0), "y")
    _pm.case("q").shell_traction = [(i, (0, 0, -0.01)) for i in range(len(_pm.shells))]
    _pr = solver.solve(_pm)["q"]
    _ids = {}
    _pinp = calculix.to_inp(_pm, "q", "plate", shell_print=("floor",), shell_ids=_ids)
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "j.inp").write_text(_pinp, encoding="ascii")
        subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600, env=_ccx1)
        _S = calculix.read_stress(Path(tmp, "j.dat").read_text())
    _X = _pm.coords
    _cen = {e: _X[list(_pm.shells[k].nodes)].mean(axis=0) for e, k in _ids.items()}
    _ec = min(_cen, key=lambda e: np.linalg.norm(_cen[e][:2] - 500.0))
    near("CalculiX: อ่านความเค้นผิวแผ่นกลางแผ่นจากไฟล์ .dat ได้ตรงตำรา", calculix.shell_surface_vm(_S[_ec]),
         0.0479 * 6 * 0.01 * 1e6 / 25, 2.0)
    near("CalculiX เทียบ RRS: ความเค้นผิวแผ่นกลางแผ่นตรงกัน", calculix.shell_surface_vm(_S[_ec]),
         float(_pr["shell_vm"][_ids[_ec]]), 1.0)
    from rrs_cae import service as _svc
    _lc = next(c for c in m.cases if c.name == "lift")
    _sid = {}
    _finp = calculix.to_inp(m, "lift", "fl", shell_print=("floor",), shell_ids=_sid)
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "j.inp").write_text(_finp, encoding="ascii")
        subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600, env=calculix.run_env())   # 2.75: เรียกแบบเดียวกับโปรแกรม
        _FS = calculix.read_stress(Path(tmp, "j.dat").read_text())
    _fr = {x["key"]: x for x in _svc._ccx_floor_rows(m, meta, _lc, r, _FS, _sid, _lc.info["gf"])}
    ok("ตรวจซ้ำด้วย CalculiX (ดั้มพ์ยกเท): เทียบความเค้นแผ่นพื้นนอกจุดต่อ ต่างกันไม่เกิน 20 % · ยอดที่จุดต่อเป็นข้อมูล",
       "floor_vm" in _fr and abs(_fr["floor_vm"]["ccx"] / _fr["floor_vm"]["rrs"] - 1) < 0.2
       and _fr.get("floor_vm_hot", {}).get("info") is True,
       f'RRS {_fr["floor_vm"]["rrs"]:.1f} ccx {_fr["floor_vm"]["ccx"]:.1f} MPa' if "floor_vm" in _fr else str(_fr))
else:
    print("  ข้าม  ไม่มี ccx ในเครื่องนี้ (ตรวจเครื่องหมายระยะเยื้อง และความเค้นแผ่นด้วย CalculiX)")

print("\n[2.12-3] หน้าตัดมุมโค้ง · ผลคูณความเฉื่อย Iyz · ความเค้นมีเครื่องหมายที่มุมของชิ้น")


# A10: คุณสมบัติหน้าตัดเทียบรูปจริง — รูปหลายเหลี่ยมที่มีส่วนโค้งละเอียด คิดแยกจาก sections.py ทั้งหมด
def _poly(P):
    """A, Iy (∫z²), Iz (∫y²), Iyz (∫yz) รอบศูนย์ถ่วงของรูปหลายเหลี่ยม P (n×2: y, z)"""
    y, z = P[:, 0], P[:, 1]
    y1, z1 = np.roll(y, -1), np.roll(z, -1)
    c = y * z1 - y1 * z
    A = c.sum() / 2
    cy, cz = ((y + y1) * c).sum() / (6 * A), ((z + z1) * c).sum() / (6 * A)
    Izz_o = ((y * y + y * y1 + y1 * y1) * c).sum() / 12
    Iyy_o = ((z * z + z * z1 + z1 * z1) * c).sum() / 12
    Iyz_o = ((y * z1 + 2 * y * z + 2 * y1 * z1 + y1 * z) * c).sum() / 24
    return A, Iyy_o - A * cz * cz, Izz_o - A * cy * cy, Iyz_o - A * cy * cz


def _arcs(pts, rc, n=60):
    """เส้นกึ่งกลางที่มุมพับโค้งรัศมี rc"""
    pts = [np.array(p, float) for p in pts]
    out = [pts[0]]
    for a, b, c_ in zip(pts, pts[1:], pts[2:]):
        u1, u2 = (a - b) / np.linalg.norm(a - b), (c_ - b) / np.linalg.norm(c_ - b)
        cen = b + (u1 + u2) * rc
        a1, a2 = np.arctan2(*(b + u1 * rc - cen)[::-1]), np.arctan2(*(b + u2 * rc - cen)[::-1])
        da = (a2 - a1 + np.pi) % (2 * np.pi) - np.pi
        out += [cen + rc * np.array([np.cos(a1 + da * k / n), np.sin(a1 + da * k / n)]) for k in range(n + 1)]
    return np.array(out + [pts[-1]])


def _strip(cl, t):
    d = np.gradient(cl, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    nrm = np.c_[-d[:, 1], d[:, 0]]
    return np.vstack([cl + nrm * t / 2, (cl - nrm * t / 2)[::-1]])


def _rrect(w, h, r, n=60):
    q = []
    for cy_, cz_, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180),
                         (w / 2 - r, -h / 2 + r, 270)):
        q += [(cy_ + r * np.cos(np.radians(a0 + 90 * k / n)), cz_ + r * np.sin(np.radians(a0 + 90 * k / n)))
              for k in range(n + 1)]
    return np.array(q)


def _box_exact(h, b, t, ro):
    o, i = _poly(_rrect(b, h, ro)), _poly(_rrect(b - 2 * t, h - 2 * t, ro - t))
    return tuple(x - y for x, y in zip(o, i))


def _open_exact(pts, t):
    A, Iy, Iz, Iyz = _poly(_strip(_arcs(pts, 1.5 * t), t))
    return (A, Iy, Iz, Iyz) if A > 0 else (-A, -Iy, -Iz, -Iyz)


_b23 = sx.parse("box 50x50x2.3")
near("A10 กล่อง 50×50×2.3 พื้นที่ = ตาราง JIS G3466 (4.252 ซม.²)", _b23.A, 425.2, 0.1)
near("A10 กล่อง 50×50×2.3 Iy = ตาราง JIS (15.86 ซม.⁴)", _b23.Iy, 15.86e4, 0.2)
near("A10 กล่อง 50×50×2.3 Zy = ตาราง JIS (6.34 ซม.³)", _b23.Zy, 6.34e3, 0.2)
near("A10 กล่อง 50×50×2.3 กก./ม. = ตาราง JIS (3.34)", _b23.mass_per_m(), 3.34, 0.3)
for _t, _ex in (("box 100x50x3", _box_exact(100, 50, 3, 6)), ("box 75x38x3", _box_exact(75, 38, 3, 6)),
                ("box 100x50x3 r4.5", _box_exact(100, 50, 3, 4.5)),
                ("hat 60x60x3", _open_exact([(1.5, 60), (1.5, 1.5), (58.5, 1.5), (58.5, 60)], 3)),
                ("channel 75x40x3", _open_exact([(40, 73.5), (1.5, 73.5), (1.5, 1.5), (40, 1.5)], 3)),
                ("c 180x70x20x3", _open_exact([(68.5, 160), (68.5, 178.5), (1.5, 178.5), (1.5, 1.5), (68.5, 1.5),
                                               (68.5, 20)], 3)),
                ("angle 102x92x2", _open_exact([(1, 102), (1, 1), (92, 1)], 2))):
    _s = sx.parse(_t)
    _e = [abs(g / w - 1) * 100 for g, w in zip((_s.A, _s.Iy, _s.Iz), _ex[:3])]
    ok(f"A10 {_t}: A, Iy, Iz ตรงรูปโค้งจริงภายใน 0.3 %", max(_e) < 0.3,
       "คลาด A/Iy/Iz " + " / ".join(f"{v:.3f}" for v in _e) + " %")
_an = sx.parse("angle 102x92x2")
near("A10 เหล็กฉาก 102×92×2: Iyz ตรงรูปโค้งจริง", _an.Iyz, _open_exact([(1, 102), (1, 1), (92, 1)], 2)[3], 0.3)
_sq = sx.parse("box 100x50x2.3 r0")
near("A10 r0 = มุมฉาก: Zy เท่าสูตรเดิม", _sq.Zy, 2 * (50 * 100 ** 3 - 45.4 * 95.4 ** 3) / 12 / 100, 0.01)
ok("A10 รัศมีมุม: Zy ของกล่องมุมโค้งน้อยกว่ามุมฉาก 3–9 % (r0 > ค่าตั้งต้น > r6 สำหรับหนา 2.3)",
   _sq.Zy > sx.parse("box 100x50x2.3").Zy > sx.parse("box 100x50x2.3 r6").Zy
   and 3 < 100 * (1 - sx.parse("box 100x50x2.3").Zy / _sq.Zy) < 9)
_rc = 2 * 3 - 1.5
_cl = _rrect(50 - 3, 100 - 3, _rc)
_Am = abs(_poly(_cl)[0])
_per = float(np.linalg.norm(np.diff(np.vstack([_cl, _cl[:1]]), axis=0), axis=1).sum())
near("A10 ค่าบิด Bredt ของกล่องมุมโค้ง = 4·Am²·t / เส้นรอบรูป (คิดจากเส้นกึ่งกลางโค้งจริง)",
     sx.parse("box 100x50x3").J, 4 * _Am ** 2 * 3 / _per, 0.2)
_bad = []
for _t in ("box 50x50x2.3 r1", "box 50x50x2.3 r30", "hat 60x60x3 r3"):
    try:
        sx.parse(_t)
        _bad.append(_t)
    except ValueError as _e:
        ok(f"A10 รัศมีที่เป็นไปไม่ได้ '{_t}' แจ้งเป็นภาษาไทย", "รัศมี" in str(_e), str(_e)[:70])
ok("A10 รัศมีที่เป็นไปไม่ได้ต้องไม่ผ่าน", not _bad, str(_bad))
ok("A10 คำเรียกและค่าแยกช่องของ r: 'box 100x50x3 r6'",
   sx.describe("box 100x50x3 r6")["pieces"][0]["dims"].get("r") == 6.0
   and "รัศมี 6" in sx.describe("box 100x50x3 r6")["label"] and sx.parse("box 100x50x3 r8@90").Iy < sx.parse("box 100x50x3 r0").Iz
   and abs(sx.parse("box 100x50x3 r6").A - sx.parse("box 100x50x3").A) < 1e-9)
ok("A10 ใบสั่งงาน/ผู้ช่วยอ่านรหัสที่มี r ได้", assist.compact("box 100x50x3 r6") and assist.family("box 100x50x3 r6") == "box")
ok("A10 รูปวาดเหล็กพับยังเป็นแผ่นตามเดิม (มุมฉาก) แม้ชิ้นคำนวณมีก้อนมุมโค้ง",
   len(sx.draw_rects(sx.parse("hat 60x60x3"))) == 3 and len(sx.parse("hat 60x60x3").parts) == 5)

# A3: Iyz ของหน้าตัดประกอบ = ทฤษฎีแกนขนาน (กล่องสองชิ้นสมมาตรในตัว)
_r = sx.parse("box 100x50x3 + box 75x38x3 ^62.5 >44")
_a1, _a2 = sx.box(100, 50, 3).A, sx.box(75, 38, 3).A
near("A3 หน้าตัดประกอบ: Iyz = A1·A2/(A1+A2)·dy·dz", _r.Iyz, _a1 * _a2 / (_a1 + _a2) * 44 * 62.5, 0.01)
ok("A3 กล่อง ตัวยู ราง: Iyz = 0 · วางนอนคง Iyz และความสูงรวม",
   all(sx.parse(t_).Iyz == 0 for t_ in ("box 100x50x3", "hat 77x95x1.5", "channel 99x68x2", "c 180x70x20x3"))
   and abs(sx.parse("angle 102x92x2@90").Iyz - _an.Iyz) < 1e-6
   and abs(sx.parse("angle 102x92x2@90").z_top + sx.parse("angle 102x92x2@90").z_bot - 92) < 1e-6)


def _cant(sec, restrain=False, Lc=3000.0, Pc=1000.0):
    m_ = Model()
    ns_ = [m_.node(x, 0, 0) for x in np.linspace(0, Lc, 31)]
    for a_, b_ in zip(ns_, ns_[1:]):
        m_.beam(a_, b_, sec, ST, "b")
    m_.fix(ns_[0], "x y z rx ry rz")
    if restrain:
        for k_ in ns_[1:]:
            m_.fix(k_, "y")
    m_.case("tip").force(ns_[-1], fz=-Pc)
    r_ = solver.solve(m_)["tip"]
    return r_, ns_[-1]


for _t in ("angle 102x92x2", "box 100x50x3 + box 75x38x3 ^62.5 >44"):
    _s = sx.parse(_t)
    _rr, _tip = _cant(_s)
    _Ie = (_s.Iy * _s.Iz - _s.Iyz ** 2) / _s.Iz            # ดัดไม่สมมาตร ปลายอิสระด้านข้าง (Mz = 0)
    _w = 1000.0 * 3000.0 ** 3 / (3 * E * _Ie)
    near(f"A3 คานยื่นอิสระด้านข้าง {_t}: ปลายตก = PL³/(3E·(IyIz−Iyz²)/Iz)", -_rr["u"][_tip, 2], _w, 0.5)
    near(f"A3 คานยื่นอิสระด้านข้าง {_t}: ปลายเบี่ยงข้าง = (Iyz/Iz)·ปลายตก", _rr["u"][_tip, 1], _s.Iyz / _s.Iz * _w, 0.5)
    _My = -1000.0 * 3000.0
    _det = _s.Iy * _s.Iz - _s.Iyz ** 2
    _a, _b = -_s.Iyz * _My / _det, _s.Iz * _My / _det
    _pt = [(cy + sy * w / 2, cz + sz * d / 2) for w, d, cy, cz in _s.parts for sy in (-1, 1) for sz in (-1, 1)]
    near(f"A3 คานยื่นอิสระด้านข้าง {_t}: ความเค้นที่โคน = สูตรดัดไม่สมมาตร (ไม่ใช่ M/Zy)",
         float(_rr["beam_stress"][0]), max(abs(_a * y + _b * z) for y, z in _pt), 0.1)
_s = sx.parse("box 100x50x3 + box 75x38x3 ^62.5 >44")
_rr, _tip = _cant(_s, restrain=True)
near("A3 หน้าตัดประกอบที่พื้นยึดไม่ให้เบี่ยงข้าง: ปลายตก = PL³/3EIy (+ เฉือน)", -_rr["u"][_tip, 2],
     1000.0 * 3000.0 ** 3 / (3 * E * _s.Iy) + 1000.0 * 3000.0 / (G * _s.Asz), 0.3)
near("A3 หน้าตัดประกอบยึดข้าง: ความเค้นที่โคน = M/Zy", float(_rr["beam_stress"][0]), 1000.0 * 3000.0 / _s.Zy, 1.0)


def _tbeam(Lt, Bt, tt, sec, h=75.0, q=0.01):
    """แผ่นพื้นกับคาน 1 เส้นใต้พื้น (เยื้องลงให้ผิวบนแนบพื้น) วางบนจุดรองรับธรรมดา รับแรงดันสม่ำเสมอ"""
    s_ = sx.parse(sec)
    nx_ = int(np.ceil(Lt / h)); nx_ += nx_ % 2
    ny_ = int(np.ceil(Bt / h)); ny_ += ny_ % 2
    m_ = Model()
    N_ = [[m_.node(x, y, 0) for y in np.linspace(-Bt / 2, Bt / 2, ny_ + 1)] for x in np.linspace(0, Lt, nx_ + 1)]
    for i in range(nx_):
        for j in range(ny_):
            m_.shell(N_[i][j], N_[i + 1][j], N_[i + 1][j + 1], N_[i][j + 1], tt, ST, "floor")
    jc_ = ny_ // 2
    for i in range(nx_):
        m_.beam(N_[i][jc_], N_[i + 1][jc_], s_, ST, "cross", off=(0, 0, -(tt / 2 + s_.z_top)))
    m_.fix(N_[0][jc_], "x y z rx")
    m_.fix(N_[-1][jc_], "y z")
    m_.case("q").shell_traction = [(e, (0, 0, -q)) for e in range(len(m_.shells))]
    r_ = solver.solve(m_)["q"]
    # ทฤษฎีคานรูปตัว T (พื้นเต็มความกว้าง + คาน): ผิวล่างของคาน
    off_ = tt / 2 + s_.z_top
    At = s_.A + Bt * tt
    zc_ = -off_ * s_.A / At
    It = s_.Iy + s_.A * (off_ + zc_) ** 2 + Bt * tt ** 3 / 12 + Bt * tt * zc_ ** 2
    Mt = q * Bt * Lt * Lt / 8
    det_ = s_.Iy * s_.Iz - s_.Iyz ** 2           # คานเปล่าดัดไม่สมมาตร ไม่มีอะไรยึดข้าง (ขอบบนของค่าที่เป็นไปได้)
    free_ = max(abs(-s_.Iyz * Mt / det_ * (cy + sy * w / 2) + s_.Iz * Mt / det_ * (cz + sz * d / 2))
                for w, d, cy, cz in s_.parts for sy in (-1, 1) for sz in (-1, 1))
    return float(r_["beam_stress"].max()), Mt * (off_ + s_.z_bot + zc_) / It, Mt * s_.z_bot / s_.Iy, free_


for _t, _L, _B, _tf, _tol in (("hat 77x95x1.5", 1180, 533, 1.2, 8.0), ("box 50x50x2.3", 1712, 600, 3.0, 3.0)):
    _got, _th, _bare, _ = _tbeam(_L, _B, _tf, _t)
    near(f"A3 พื้น + {_t}: ความเค้นคาน = ทฤษฎีคานรูปตัว T ({_th:.0f} MPa · สูตรเดิม/คานเปล่า {_bare:.0f})", _got, _th, _tol)
# เหล็กฉาก (Iyz ≠ 0) ใต้พื้นบาง 1.2 มม.: พื้นยึดข้างได้ที่ระดับพื้นเท่านั้น คานจึงบิดและเบี่ยงข้างได้บางส่วน
# ค่าต้องอยู่ระหว่างคานรูปตัว T ที่ยึดสนิท กับฉากเปล่าที่ไม่มีอะไรยึดข้าง (CalculiX ได้ 41.7 แต่ค่าบิดของ ccx แข็งเกินจริง)
_got, _th, _bare, _free = _tbeam(1180, 533, 1.2, "angle 102x92x2")
ok(f"A3 พื้น 1.2 + ฉาก 102×92×2: อยู่ระหว่างคานตัว T ยึดสนิท {_th:.0f} กับฉากเปล่าอิสระ {_free:.0f} MPa",
   _th <= _got <= _free, f"{_got:.1f} MPa")

# สูตรท่อกลมคงเดิม (ชิ้นสี่เหลี่ยมของท่อเป็นกล่องเทียบเท่า ไม่ใช่ผิวจริง)
_p = sx.parse("pipe 60.5x2.3")
_f = np.zeros(12)
_f[4], _f[10] = -1e6, 1e6
near("A3 ท่อกลม 60.5×2.3 ดัดล้วน 1 kN·m: σ = M/Z (169.6 MPa)", solver.beam_fibre_stress(_p, _f), 1e6 / _p.Zy, 0.01)
# แรงเฉือนคิดที่จุดเดียวกับความเค้นตั้งฉาก: เอวรับ Vz ปีกรับ Vy ไม่บวกยอดสองทิศที่จุดเดียว
_bx = sx.parse("box 100x50x3")
_f = np.zeros(12)
_f[1], _f[2], _f[7], _f[8] = 5000.0, 5000.0, -5000.0, -5000.0
near("A3 แรงเฉือนสองทิศในเหล็กกล่อง: √3·max(Vz/Asz, Vy/Asy) (เดิมบวกกัน)", solver.beam_fibre_stress(_bx, _f),
     np.sqrt(3) * max(5000 / _bx.Asz, 5000 / _bx.Asy), 0.01)
# เครื่องหมาย: แรงดึงจากการทำงานร่วมกับพื้น + โมเมนต์ที่ทำให้ผิวบนถูกกด → ผิวล่างรับ N/A + M·z_bot/Iy
_h = sx.parse("hat 77x95x1.5")
_f = np.zeros(12)
_f[0], _f[6] = -12000.0, 12000.0          # N = +12 kN (ดึง)
_f[4], _f[10] = 3.0e5, -3.0e5             # My = −0.3 kN·m ที่ปลาย 2 (ผิวบนถูกดึง/ล่างถูกกดตามเครื่องหมาย)
_want = max(abs(12000 / _h.A - 3.0e5 * _h.z_top / _h.Iy), abs(12000 / _h.A + 3.0e5 * _h.z_bot / _h.Iy))
near("A3 ความเค้นมีเครื่องหมาย: N/A กับ My·z/Iy รวมกันตามผิวจริง (ไม่ใช่ |N|/A + |M|/Zy)",
     solver.beam_fibre_stress(_h, _f), _want, 0.5)
ok("A3 ค่าเดิม |N|/A+|M|/Zy สูงกว่าค่ามีเครื่องหมายสำหรับกรณีนี้", 12000 / _h.A + 3.0e5 / _h.Zy > _want + 5)

# ค่าเริ่มต้นสามแบบ (ตรึงค่าใหม่ — ดูตารางก่อน/หลังในรายงาน 2.12 ขั้น 3)
# 2.12 ขั้น 5: พื้นเรียบและหางลากวางน้ำหนักส่วนที่ไม่อยู่ในโมเดลรอบขอบพื้น (เดิมแผ่ทั่วพื้น) — ก่อน → หลัง:
#   พื้นเรียบ ขณะวิ่ง คานขวาง 45.1 → 43.4 · คานยาว 91.4 → 102.4 · คานกลาง 24.3 → 23.3 MPa
#   หางลาก บรรทุกเต็ม คานแม่ 211.7 → 217.4 MPa · ท้ายตก 55.4 → 57.3 มม. (ประตูท้าย/ผนังหน้าอยู่ที่ปลายจริง)
#   แผ่ทั่วพื้นแบบเดิมยังได้ค่าเดิม (ตรวจด้านล่าง)
_fl = body.analyze({"kind": "flat"}, detail=False)
_flc = {c["key"]: c for c in _fl["cases"]}
# 2.73: คานยาวเหล็กฉากซ้าย–ขวาเป็นภาพสะท้อนกัน (เดิมหันทางเดียวกันทั้งสองข้าง โมเดลที่ควรสมมาตรจึงแอ่นซ้าย–ขวาไม่เท่ากัน)
#   คานขวาง 43.4 → 43.25 · คานยาว 102.4 → 102.0 · คานกลาง 23.3 → 24.7 MPa
#   (CalculiX ขยับทางเดียวกัน: ความเค้นตั้งฉากคานกลาง 21.0 → 22.0 — ดูข้อเทียบ CalculiX ด้านล่าง)
near("กระบะแบน ขณะวิ่ง: คานขวาง (ตัวยู 77×95×1.5) ความเค้นรวม", val(_flc["road"], "cross", "stress"), 43.25, 3.0)
# 2.77: คานขอบ (ราง 99×68×2 เชื่อมติดพื้น) เอวงอได้และคิดการบิดงอของปีกแล้ว ไม่หมุนตามพื้นทั้งก้อนอย่างเดิม
#   คานยาว 102.0 → 101.8 MPa (ตัวคานยาวเองเป็นฉากซ้อนใต้คานขวาง กติกาไม่เปลี่ยน) · ระหว่างพัฒนา ตอนที่ยังไม่มีกติการอยต่อ
#   ค่านี้เคยลงไป 94.9 เพราะคานขอบที่ปล่อยมุมหมุนไว้ทุกจุดไม่รับโมเมนต์จากชิ้นที่มาต่อ — กติการอยต่อ (body._joints: ตัวต่อแข็งจับหน้าตัด
#   ทั้งก้อน · ปลายคานขวางที่เชื่อมชนเอว) ทำให้คานขอบกลับมารับแรงร่วม ค่าของคานยาวจึงกลับมาใกล้ค่าเดิมของรุ่น 2.75
#   คานขวาง (ตัวยู) และคานกลาง (กล่อง) กติกาไม่เปลี่ยน ค่าแทบเท่าเดิม (ตรวจด้วยค่าตรึงเดิม)
near("กระบะแบน ขณะวิ่ง: คานยาว (ฉาก 102×92×2 คิด Iyz) ความเค้นรวม", val(_flc["road"], "rail", "stress"), 101.8, 3.0)
near("กระบะแบน ขณะวิ่ง: คานกลาง ความเค้นรวม", val(_flc["road"], "spine", "stress"), 24.7, 3.0)
_flf = body.analyze({"kind": "flat", "extra_at": "floor"}, detail=False)
near("กระบะแบน แผ่ทั่วพื้นแบบเดิม: คานยาวขณะวิ่งเท่าค่าเดิม", val({c["key"]: c for c in _flf["cases"]}["road"], "rail", "stress"), 91.4, 3.0)
_tr = body.analyze({"kind": "trailer"}, detail=False)
_trc = {c["key"]: c for c in _tr["cases"]}
near("หางลาก บรรทุกเต็ม: คานแม่ (มุมโค้ง + Iyz) ความเค้นรวม", val(_trc["uniform"], "rail", "stress"), 217.4, 2.0)
near("หางลาก บรรทุกเต็ม: ท้ายตก", max(k["value"] for k in _trc["uniform"]["checks"] if k.get("key") == "tail_drop"),
     57.3, 2.0)
_du = body.analyze({"kind": "dump"}, detail=False)
_duc = {c["key"]: c for c in _du["cases"]}
# 2.77: คานขอบของดั้มพ์ (ราง เชื่อมติดพื้น) เอวงอได้แล้ว จึงไม่ช่วยจับปลายคานขวางไม่ให้หมุนเท่าเดิม คานขวาง 25.8 → 28.6 MPa
near("ดั้มพ์ ขณะวิ่ง: คานขวาง (ตัวยู 60×60×3) ความเค้นรวม", val(_duc["road"], "cross", "stress"), 28.6, 3.0)
near("ดั้มพ์ ยกเท: คานรับกระบอก (กล่องมุมโค้ง) ความเค้นรวม", val(_duc["lift"], "cyl", "stress"), 145.7, 2.0)

if ccx:
    # CalculiX แบ่งหน้าตัดเป็นคานสี่เหลี่ยมหลายเส้นบนจุดต่อเดียวกัน — Iyz และการเยื้องติดมาเอง
    # อ่านความเค้นตามแนวที่จุดอินทิเกรต แล้ว fit เชิงเส้นตามหน้าตัด หาค่าสูงสุดที่มุมของชิ้น (วิธีเดียวกับการตรวจทาน)
    from rrs_cae.fea import elements as _el      # noqa: E402

    def _ccx_beam_fit(m_, case_):
        inp_ = calculix.to_inp(m_, case_, "s3")
        names = _re.findall(r"\*ELEMENT, TYPE=B3\w+, ELSET=(\w+)", inp_)
        eset = "*ELSET, ELSET=EBEAMS\n" + "\n".join(", ".join(names[k:k + 8]) for k in range(0, len(names), 8))
        inp_ = inp_.replace("*STEP", eset + "\n*STEP", 1).replace("*END STEP", "*EL PRINT, ELSET=EBEAMS\nS, COORD\n*END STEP")
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "j.inp").write_text(inp_, encoding="ascii")
            subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=900,
                           env=dict(__import__("os").environ, OMP_NUM_THREADS="1"))
            txt = Path(tmp, "j.dat").read_text()
        _ccx_beam_fit.u = calculix.read_dat(txt)["u"]
        S, C, mode = {}, {}, None
        for line in txt.splitlines():
            low = line.strip().lower()
            if low.startswith("stresses"):
                mode = "S"
                continue
            if low.startswith("coordinates") or "global coordinates" in low:
                mode = "C"
                continue
            p_ = line.split()
            if not (mode and p_):
                continue
            if "displacements" in low or "forces" in low:
                mode = None
                continue
            if mode == "S" and len(p_) == 9 and p_[-1][:1].isalpha():
                p_ = p_[:8]                      # ชื่อระบบแกน (ORIENTATION) ต่อท้ายบรรทัดความเค้น
            try:
                v_ = [float(x) for x in p_]
            except ValueError:
                continue
            if len(v_) >= 2 and v_[1] > 8:
                continue
            if mode == "S" and len(v_) == 8:
                S.setdefault(int(v_[0]), []).append(v_[2:])
            elif mode == "C" and len(v_) == 5:
                C.setdefault(int(v_[0]), []).append(v_[2:])
        key = {}
        for k_, b_ in enumerate(m_.beams):
            if not b_.rigid and b_.sec.parts:
                key.setdefault((b_.n1 + 1, b_.n2 + 1), k_)
        own, cur = {}, None
        for line in inp_.splitlines():
            if line.startswith("*ELEMENT"):
                cur = _re.search(r"ELSET=(\w+)", line).group(1)
                continue
            if line.startswith("*"):
                cur = None
                continue
            if cur and cur.startswith("B_"):
                p_ = [int(x) for x in line.split(",")]
                if (p_[1], p_[-1]) in key:
                    own.setdefault(key[(p_[1], p_[-1])], []).append(p_[0])
        X_ = m_.coords
        fit = {}
        for k_, eids in own.items():
            b_ = m_.beams[k_]
            R_, L_ = _el.beam_axes(X_[b_.n1] + np.asarray(b_.off), X_[b_.n2] + np.asarray(b_.off), b_.up)
            c0 = X_[b_.n1] + np.asarray(b_.off)
            rows_, vals_ = [], []
            for e in eids:
                for sv, cv in zip(S.get(e, []), C.get(e, [])):
                    d_ = np.asarray(cv) - c0
                    xs_, ys_, zs_ = d_ @ R_[0], d_ @ R_[1], d_ @ R_[2]
                    rows_.append([1.0, xs_, ys_, zs_, xs_ * ys_, xs_ * zs_])
                    vals_.append(sv[0])
            if len(rows_) < 6:
                continue
            co, *_ = np.linalg.lstsq(np.array(rows_), np.array(vals_), rcond=None)
            fit[k_] = max(abs(co[0] + co[1] * xs_ + (co[2] + co[4] * xs_) * (cy + sy * w / 2) + (co[3] + co[5] * xs_) * (cz + sz * d / 2))
                          for xs_ in (0.0, L_) for w, d, cy, cz in b_.sec.parts for sy in (-1, 1) for sz in (-1, 1))
        return fit

    def _rrs_normal(m_, r_, k_):
        f_ = np.array(r_["beam_force"][k_], float)
        f_[[1, 2, 3, 7, 8, 9]] = 0.0            # ความเค้นตั้งฉากอย่างเดียว เทียบกับ ccx
        return solver.beam_fibre_stress(m_.beams[k_].sec, f_)

    # 2.73: คานยาวเหล็กฉากซ้าย–ขวาสะท้อนกันแล้ว ยอดที่ปลายคานขวางฝั่งขวา (x=687: RRS 40.3 / ccx 39.6 ในรุ่น 2.72)
    #   หายไปทั้งสองโปรแกรม (29.7 / 30.2) ค่าสูงสุดของคานขวางจึงย้ายไปช่วงสั้นติดคานยาวที่ x=1939 ซึ่งสองโปรแกรม
    #   ต่างกัน 7.0 % (รุ่น 2.72 ที่คานตัวเดียวกันต่าง 7.5 % แต่ไม่ใช่ค่าสูงสุด จึงไม่ถูกเทียบ) — ยอมของคานขวางเป็น 8 %
    # 2.75: หาสาเหตุของผลต่างนี้ได้แล้ว — ไฟล์ที่ส่งให้ CalculiX ประกอบหน้าตัดจากคานสี่เหลี่ยมหลายตัวที่ผูกแข็งกันทุกจุดต่อ
    #   หน้าตัดจึงบิดงอ (warping) ไม่ได้ ความแข็งบิดของหน้าตัดเปิดสูงกว่าค่า St-Venant ราว 1,500–3,000 เท่า (ข้อวัดคานยื่นข้างล่าง)
    #   ส่วน RRS ใช้ค่า St-Venant ของหน้าตัดเปิด (อ่อน) และรุ่น 2.75 คิดศูนย์เฉือนของรางที่เชื่อมติดพื้นด้วย ซึ่งไฟล์ CalculiX ไม่มี
    #   ค่าของ RRS จึงสูงกว่า: คานขวาง +6.4 % คานกลาง +4.9 % (รุ่น 2.73: +7.0 % / +4.0 %) — ยอมของคานขวาง 10 % คานกลาง 8 %
    #   เมื่อให้ RRS ใช้สมมติฐานเดียวกับไฟล์ CalculiX (ข้อ "สมมติฐานเดียวกัน" ข้างล่าง) สองโปรแกรมต่างกัน
    #   คานขวาง +2.5 % คานยาว −0.5 % คานกลาง −0.5 % คานขอบ −4.7 % (ค่าจริงของคานขอบ: RRS 52.0 เทียบ CalculiX 22.6 MPa)
    for _kind, _case, _grp in (("flat", "road", (("cross", 10.0), ("rail", 6.0), ("spine", 8.0))), ("trailer", "uniform", (("rail", 3.0),))):
        # 2.77: ไฟล์ CalculiX ไม่มีองศาอิสระภายในของคาน (เอว/ขาตั้งงอได้ การบิดงอของปีก) จึงเทียบบนโมเดลแบบที่ไฟล์แทนได้
        #   (inner_dofs=False = โมเดลคานแบบรุ่น 2.75) — เป็นการตรวจตัวแก้สมการ ส่วนกติกาคานใหม่ตรวจกับสูตรปิดและโมเดลแผ่นในหัวข้อ 2.77
        _m3, _ = body.build({"kind": _kind}, inner_dofs=False)
        _r3 = solver.solve(_m3)[_case]
        _fit = _ccx_beam_fit(_m3, _case)
        for _g, _tol in _grp:
            _ks = [k for k, b_ in enumerate(_m3.beams) if b_.group == _g and not b_.rigid and k in _fit]
            near(f"CalculiX เทียบ RRS ({_kind} {_case}): ความเค้นตั้งฉากสูงสุด {_g}",
                 max(_rrs_normal(_m3, _r3, k) for k in _ks), max(_fit[k] for k in _ks), _tol)
        if _kind == "flat":
            import dataclasses as _dc3
            from rrs_cae.fea import elements as _el3
            _open3 = ("angle", "channel", "c", "hat")
            _mx3 = lambda m_, r_, g_, f_=None: max((f_[k] if f_ is not None else _rrs_normal(m_, r_, k))
                                                   for k, b_ in enumerate(m_.beams) if b_.group == g_ and not b_.rigid and k in _fit)
            _real3 = {g_: _mx3(_m3, _r3, g_) for g_ in ("cross", "rail", "spine", "edge")}
            _ccx3 = {g_: _mx3(_m3, None, g_, _fit) for g_ in _real3}
            _el3.SHEAR_CENTRE = False
            try:
                _m3s, _ = body.build({"kind": _kind}, inner_dofs=False)
                for b_ in _m3s.beams:
                    if not b_.rigid and b_.sec.kind in _open3:
                        b_.sec = _dc3.replace(b_.sec, J=b_.sec.J * 1000.0)
                _r3s = solver.solve(_m3s)[_case]
            finally:
                _el3.SHEAR_CENTRE = True
            _same3 = {g_: _mx3(_m3s, _r3s, g_) for g_ in _real3}
            for _g, _tol in (("cross", 4.0), ("rail", 2.0), ("spine", 3.0), ("edge", 8.0)):
                near(f"2.75 CalculiX เทียบ RRS สมมติฐานเดียวกัน (หน้าตัดเปิดแข็งบิด ×1000 ไม่คิดศูนย์เฉือน): ความเค้นตั้งฉากสูงสุด {_g}",
                     _same3[_g], _ccx3[_g], _tol)
            ok("2.75 ผลต่างกับ CalculiX มาจากการบิดของหน้าตัดเปิด: ค่าจริงของ RRS สูงกว่า CalculiX ทุกกลุ่มที่ต่าง (คานขวาง คานกลาง คานขอบ) "
               "และลดลงมาใกล้ CalculiX เมื่อใช้สมมติฐานเดียวกัน",
               all(_real3[g_] > _ccx3[g_] * 1.03 and abs(_same3[g_] - _ccx3[g_]) < abs(_real3[g_] - _ccx3[g_]) for g_ in ("cross", "spine", "edge")),
               " · ".join(f"{g_} จริง {_real3[g_]:.1f} / เดียวกัน {_same3[g_]:.1f} / ccx {_ccx3[g_]:.1f}" for g_ in _real3))
        # 2.73: ไฟล์ที่ส่งออกพาหน้าตัดที่กลับด้านไปด้วย — CalculiX ก็ได้การแอ่นซ้าย–ขวาเท่ากัน (รุ่น 2.72: พื้นเรียบต่างกัน 0.018 มม.)
        _uc3, _X3 = _ccx_beam_fit.u, _m3.coords
        _ur3 = np.asarray(_r3["u"], float).reshape(-1, 6)
        _pos3 = {(round(float(_X3[i][0]), 1), round(float(_X3[i][1]), 1), round(float(_X3[i][2]), 1)): i for i in _uc3}
        _pr3 = [(i, _pos3.get((round(float(_X3[i][0]), 1), round(float(-_X3[i][1]), 1), round(float(_X3[i][2]), 1)))) for i in _uc3 if _X3[i][1] > 1]
        _pr3 = [(a_, b_) for a_, b_ in _pr3 if b_ is not None]
        _dc3 = max(abs(_uc3[a_][2] - _uc3[b_][2]) for a_, b_ in _pr3)
        _dr3 = max(abs(_ur3[a_, 2] - _ur3[b_, 2]) for a_, b_ in _pr3)
        ok(f"2.73 CalculiX ({_kind} {_case}): การแอ่นซ้าย–ขวาเท่ากันทั้งสองโปรแกรม (ต่างไม่เกิน 0.002 มม.)",
           len(_pr3) > 100 and _dc3 < 2e-3 and _dr3 < 1e-3, f"จุดคู่ {len(_pr3)} · CalculiX {_dc3:.5f} · RRS {_dr3:.7f} มม.")

    # 2.75: วัดความแข็งบิดของคานในไฟล์ที่ส่งให้ CalculiX — คานยื่น 1 ม. ปลายมีแขนแข็งยื่นสองข้าง รับแรงคู่ (แรงบิด 10 นิวตัน·ม.)
    #   มุมบิด = ผลต่างระยะตั้งของปลายแขน / ระยะระหว่างปลายแขน · RRS ต้องตรงสูตร T·L/(G·J) · CalculiX บิดน้อยกว่าหลายร้อยเท่า
    #   สำหรับหน้าตัดเปิด (หน้าตัดประกอบจากคานสี่เหลี่ยมที่ผูกแข็งกันทุกจุดต่อ บิดงอไม่ได้) แต่ใกล้กันสำหรับกล่อง
    def _twist75(code_, n_=10):
        sec_, arm_ = sx.parse(code_), sx.parse("box 150x150x12")
        m_ = Model()
        ids_ = [m_.node(1000.0 * i / n_, 0, 0) for i in range(n_ + 1)]
        for i in range(n_):
            m_.beam(ids_[i], ids_[i + 1], sec_, ST, "cross")
        a1_, a2_ = m_.node(1000.0, 200.0, 0), m_.node(1000.0, -200.0, 0)
        for a_ in (a1_, a2_):
            m_.beam(ids_[-1], a_, arm_, ST, "rail", up=(1.0, 0.0, 0.0))
        m_.fix(ids_[0], "x y z rx ry rz")
        lc_ = m_.case("t")
        lc_.force(a1_, fz=25.0)
        lc_.force(a2_, fz=-25.0)
        ur_ = np.asarray(solver.solve(m_)["t"]["u"], float).reshape(-1, 6)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "j.inp").write_text(calculix.to_inp(m_, "t", "j"), encoding="ascii")
            subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=300, env=_ccx1)
            uc_ = calculix.read_dat(Path(tmp, "j.dat").read_text())["u"]
        return sec_, float(ur_[a1_, 2] - ur_[a2_, 2]) / 400.0, float(uc_[a1_][2] - uc_[a2_][2]) / 400.0

    _tw75 = {c_: _twist75(c_) for c_ in ("angle 102x92x2", "channel 99x68x2", "hat 77x95x1.5", "box 50x50x2.3")}
    for c_, (sec_, tr_, tc_) in _tw75.items():
        near(f"2.75 คานยื่นรับแรงบิด {c_}: มุมบิดของ RRS = T·L/(G·J)", tr_, 10000.0 * 1000.0 / (E / (2 * (1 + NU)) * sec_.J), 0.5)
    ok("2.75 ไฟล์ที่ส่งให้ CalculiX: หน้าตัดเปิด (ฉาก ราง ตัวยู) แข็งบิดกว่าค่า St-Venant เกิน 500 เท่า — สาเหตุของผลต่างความเค้นคานขวาง/คานกลาง/คานขอบ",
       all(_tw75[c_][1] / _tw75[c_][2] > 500 for c_ in ("angle 102x92x2", "channel 99x68x2", "hat 77x95x1.5")),
       " · ".join(f"{c_.split()[0]} {_tw75[c_][1] / _tw75[c_][2]:,.0f} เท่า" for c_ in _tw75))
    ok("2.75 ไฟล์ที่ส่งให้ CalculiX: หน้าตัดปิด (กล่อง) ความแข็งบิดใกล้กับ RRS (ต่างไม่เกิน 30 %)",
       0.7 < _tw75["box 50x50x2.3"][1] / _tw75["box 50x50x2.3"][2] < 1.3, f"{_tw75['box 50x50x2.3'][1] / _tw75['box 50x50x2.3'][2]:.2f} เท่า")

    # 2.13 ขั้น 2: หางลากมีผนังตู้ แบบแผ่นผนังช่วยรับ (แผ่นผนัง + เสา + ขอบบนเยื้องศูนย์) — ท้ายตกและคานยาวช่วงเพลา
    _bsk = body._box_as_skin(body.normalize({"kind": "trailer", "mesh": 100, "box": {}}))
    _m4, _mt4 = body.build(_bsk, inner_dofs=False)        # 2.77: เทียบกับ CalculiX บนโมเดลแบบที่ไฟล์แทนได้
    _r4 = solver.solve(_m4)["pallet"]
    _fit4 = _ccx_beam_fit(_m4, "pallet")
    _u4c = np.array([_ccx_beam_fit.u.get(i, [0.0, 0.0, 0.0]) for i in range(len(_m4.coords))])

    def _tail4(u_):
        X_, (i0, i1), jr_ = _m4.coords, _mt4["ir"], _mt4["jr"]
        rx_ = np.array([X_[_mt4["RN"][jr_[0]][i], 0] for i in range(i0, i1 + 1)])
        rw_ = np.mean([[u_[_mt4["RN"][j][i]][2] for i in range(i0, i1 + 1)] for j in jr_], axis=0)
        xa_, xc_ = float(_bsk["tow"]["axle_x"]), float(X_[_mt4["coupling"], 0])
        wa_, wc_ = float(np.interp(xa_, rx_, rw_)), float(u_[_mt4["coupling"]][2])
        return -float(rw_[-1] - (wc_ + (wa_ - wc_) * (rx_[-1] - xc_) / (xa_ - xc_)))
    near("CalculiX เทียบ RRS (หางลากมีผนังตู้ แผ่นผนังช่วยรับ): ท้ายตก (พาเลท)", _tail4(_r4["u"]), _tail4(_u4c), 3.0)
    _xa4 = float(_bsk["tow"]["axle_x"])
    _ks4 = [k for k, b_ in enumerate(_m4.beams) if b_.group == "rail" and not b_.rigid and k in _fit4
            and abs(_m4.coords[b_.n1][0] - _xa4) < 400]
    near("CalculiX เทียบ RRS (หางลากมีผนังตู้): ความเค้นตั้งฉากคานยาวช่วงเพลา",
         max(_rrs_normal(_m4, _r4, k) for k in _ks4), max(_fit4[k] for k in _ks4), 4.0)
else:
    print("  ข้าม  ไม่มี ccx ในเครื่องนี้ (เทียบความเค้นคานของโมเดลเต็มกับ CalculiX)")

print("\n[2.12-4] แผ่นพื้น: ไม่ตัดสินที่ยอดรอบจุดต่อคาน · แผ่นยุบมาก (แรงดึงในแผ่น) · Mesh")
from rrs_cae.fea import plate_nl   # noqa: E402
# A5 จุดต่อแข็งเกร็งบนแผ่นพื้น: ไม่ตัดสินในรัศมี 100 มม. (คงที่ ไม่ขึ้นกับ Mesh) · ยอดเฉพาะจุดแสดงเป็นรายการข้อมูล
_dm, _dmeta = body.build({"kind": "dump"})
_dX = np.array(_dm.xyz)
ok("ดั้มพ์: มีรายการจุดต่อคานยาว–คานขวางบนแผ่นพื้น (คานขวาง 7 ตัว × คานยาว 2 ตัว)",
   len(_dmeta["link_nodes"]) == 14 and all(abs(_dX[n, 2]) < 0.5 for n in _dmeta["link_nodes"]), str(len(_dmeta["link_nodes"])))
_z = body._link_zone(_dmeta, _dX)
_dd = np.sqrt(((_dX[:, None, :2] - _dX[_dmeta["link_nodes"]][None, :, :2]) ** 2).sum(axis=2)).min(axis=1)
_onf = np.abs(_dX[:, 2]) < 0.5                       # จุดต่อบนแผ่นพื้น
ok("รัศมีไม่ตัดสินรอบจุดต่อ = 100 มม. ตามระยะจริง", bool(_z[_onf & (_dd <= 99)].all()) and not _z[_onf & (_dd >= 101)].any()
   and int((_z & _onf).sum()) > 14)


def _fl(r_, case, key="vm"):
    return next((k for c in r_["cases"] if c["key"] == case for k in c["checks"]
                 if k["part"] == "floor" and k.get("key") == key), None)


# Mesh ตั้งต้นดั้มพ์ 35 (เดิม 50) เทียบ 25: ความเค้นแผ่นพื้นนอกรัศมีลู่เข้า · ยอดในรัศมีโตตาม Mesh (จึงไม่ตัดสิน)
#   วัด: ยก 35.5 / 38.9 / 42.9 MPa · ของกองท้าย 51.7 / 72.2 / 72.8 MPa ที่ Mesh 50 / 35 / 25 · ยอดรอบจุดต่อ 86 / 113 / 141 MPa
_d35 = res["dump"]
for _c in ("lift", "lift_rear"):
    near(f"ดั้มพ์ {_c}: ความเค้นแผ่นพื้นที่ตัดสิน Mesh 35 ≈ Mesh 25 (ไม่เกิน 10 %)", _fl(_d35, _c)["value"], _fl(fine, _c)["value"], 10.0)
_h35, _h25 = _fl(_d35, "lift", "vm_hot"), _fl(fine, "lift", "vm_hot")
ok("ยอดความเค้นรอบจุดต่อ: เป็นรายการข้อมูล (ไม่ตัดสิน) บอกให้วัดด้วย Strain gauge และโตเมื่อ Mesh ละเอียดขึ้น",
   _h35 is not None and _h35["status"] == "info" and "Strain gauge" in _h35.get("sub", "")
   and _h35["value"] > _fl(_d35, "lift")["value"] and _h25["value"] > _h35["value"] * 1.1,
   f'{_h35["value"]:.1f} → {_h25["value"]:.1f} MPa' if _h35 and _h25 else "")
_lk = dm["cases"]["lift"]["link"]
ok("ภาพ 3 มิติ: จุดรอบจุดต่อคานเป็นสีเทา (อยู่ในรายการไม่ตัดสิน)", len(_lk) > 0 and set(_lk) <= set(dm["cases"]["lift"]["hot"])
   and all(dm["cases"]["lift"]["nu"][n] == 0 for n in _lk))
ok("Mesh ตั้งต้น: ดั้มพ์ 35 มม. · พื้นเรียบ 50 มม. · หางลาก 75 มม. (ไม่เปลี่ยน)",
   [body.defaults(k)["mesh"] for k in ("dump", "flat", "trailer")] == [35, 50, 75])
ok("หางลาก Mesh 75: บอกว่าความเค้นแผ่นพื้นอาจต่ำกว่าจริง (75 เทียบ 40 ต่ำกว่า 12–16 %) · พื้นเรียบ Mesh 50 ไม่บอก",
   "floor_mesh_note" in res["trailer"] and "floor_mesh_note" not in res["flat"])

# A4 แผ่นยุบมาก: ช่องแผ่น 719 × 937 มม. หนา 1.2 มม. พื้นเรียบ (เชิงเส้น 70 มม.) — CalculiX แบบยุบมาก: ราว 5.3 (ขอบยึด) และ 11.5 (ขอบเลื่อน)
# ค่าเทียบ CalculiX คิดที่ภาระเดิม (น้ำหนักส่วนที่ไม่อยู่ในโมเดลแผ่ทั่วพื้น) — 2.12 ขั้น 5 ค่าตั้งต้นวางรอบขอบ: ช่องนี้ 62.5 → 5.14–11.31 มม.
_fst = _fl(res["flat"], "static", "floor_sag")
_b719 = next(q for q in _fl(_flf, "static", "floor_sag")["nl"]["bays"] if abs(q["span"] - 719) < 1)
_t = _fst["nl"]["t"]
_lin719 = _b719["b"] + _t * _b719["x"]
_hf = {mo: _b719["b"] + _t * _b719["x"] * plate_nl.sag_ratio(_b719["x"], _b719["ba"], mo) for mo in plate_nl.MODES}
ok("ช่อง 719 × 937 มม. หนา 1.2: ค่าเชิงเส้นราว 70 มม. · ค่าที่คาดว่าวัดได้ 5.3 (ขอบยึดแน่น) – 11.5 (ขอบเลื่อนเข้าได้)",
   65 < _lin719 < 75 and 5.0 <= _hf["held"] <= 5.7 and 11.0 <= _hf["free"] <= 12.5,
   f'เชิงเส้น {_lin719:.2f} → {_hf["held"]:.2f}–{_hf["free"]:.2f} มม.')
ok("พื้นเรียบ: พื้นยุบแสดงช่วงค่าที่คาดว่าวัดได้จริง ตัดสินที่ค่าบน และยังแสดงค่าเชิงเส้น (ปลอดภัยไว้ก่อน)",
   _fst.get("range") and abs(_fst["value"] - _fst["range"][1]) < 1e-6 and _fst["lin"] > _fst["range"][1] * 2
   and "ค่าเชิงเส้น (ปลอดภัยไว้ก่อน)" in _fst.get("sub", "") and "ค่าที่คาดว่าจะวัดได้จริง" in _fst["sub"],
   f'{_fst.get("range")} เชิงเส้น {_fst.get("lin")}')
# ก่อน 2.12 ขั้น 4: พื้นยุบ 70.14 มม. (14.6 เท่าเกณฑ์) ความเค้นขณะวิ่ง 838.8 MPa · หลัง: 8.4 มม. (ช่อง 502) 448 MPa
_fvm = _fl(res["flat"], "road")
ok("พื้นเรียบ: ความเค้นเชิงเส้นของแผ่นที่ยุบเกินความหนา บอกว่าไม่ใช่ค่าจริง · ค่าที่ตัดสินต่ำกว่าเชิงเส้น",
   "ไม่ใช่ค่าจริง" in _fvm.get("sub", "") and _fvm["value"] < 0.7 * _fvm["lin"], f'{_fvm["value"]:.1f} / {_fvm.get("lin", 0):.1f} MPa')
_held = body.analyze({"kind": "flat", "floor": {"t": 1.2, "inplane": "held"}}, detail=False)
_hs = _fl(_held, "static", "floor_sag")
ok("ผลวัดจริงบอกว่าขอบแผ่นยึดแน่น (floor.inplane = held): ตัดสินที่ค่าล่าง", abs(_hs["value"] - _hs["range"][0]) < 1e-6
   and _hs["value"] < _fst["value"], f'{_hs["value"]:.2f} มม.')
try:
    body.normalize({"kind": "flat", "floor": {"inplane": "loose"}})
    ok("ขอบแผ่นพื้นที่ไม่รู้จัก: แจ้งเป็นภาษาไทย", False)
except ValueError as _e:
    ok("ขอบแผ่นพื้นที่ไม่รู้จัก: แจ้งเป็นภาษาไทย", "ขอบแผ่นพื้น" in str(_e), str(_e))
_ds = _fl(_d35, "static", "floor_sag")
ok("ดั้มพ์ (แผ่น 3 มม. ยุบน้อย): ค่าเท่าเชิงเส้น ไม่มีช่วง", "range" not in _ds and "lin" not in _ds, f'{_ds["value"]:.3f} มม.')
_fmd = next(c for c in res["flat"]["cases"] if c["key"] == "static")
ok("พื้นเรียบ: ระยะยุบสูงสุดของกรณี = ค่าที่คาดว่าวัดได้ (ไม่ใช่ค่าเชิงเส้น 70 มม.)", 5 < _fmd["max_dz"] < 20, f'{_fmd["max_dz"]:.2f} มม.')
# ของหนักชิ้นเดียวบนพื้นเรียบ: ยืนยันที่น้ำหนักที่โปรแกรมบอก (คิดแรงดึงในแผ่นแบบเดียวกัน)
_sf = body.normalize({"kind": "flat"})
_sf["point"] = {**_sf["point"], "kg": fpt["allow_static_kg"]}
_rfp = next(c for c in body.analyze(_sf, detail=False)["cases"] if c["key"] == "point")
_uf = max(k["util"] for k in _rfp["checks"] if k["part"] == "floor" and k.get("key") == "floor_sag")
ok("ของหนักชิ้นเดียว (พื้นเรียบ): ที่น้ำหนักที่โปรแกรมบอก พื้นยุบถึงเกณฑ์พอดี (0.95–1.01)", 0.95 <= _uf <= 1.01,
   f'{fpt["allow_static_kg"]:.1f} กก. → {_uf:.3f}')
# แผ่นบางที่รับน้ำหนักส่วนที่ไม่อยู่ในโมเดลบนแผ่น (แผ่ทั่วพื้น) — วางรอบขอบแบบค่าตั้งต้นใหม่ แผ่น 0.8 ไม่มีของได้ 0.41 เท่าเกณฑ์
_r08 = body.analyze({"kind": "flat", "floor": {"t": 0.8}, "extra_at": "floor"}, detail=False)
_p08 = next(c for c in _r08["cases"] if c["key"] == "point")["point"]
_a08 = {a["key"]: a for a in assist.answers(_r08)}["point"]
ok("แผ่น 0.8 มม. (คิดแรงดึงในแผ่นแล้ว): ยังยุบเกินเกณฑ์แม้ไม่มีของ ต้องแจ้งแยก และคำตอบเตือน",
   _p08["dead_over"] and _p08["dead_util"]["defl"] > 1 and _a08["status"] == "marginal" and "แม้ยังไม่มีของ" in _a08["detail"],
   str(_p08["dead_util"]))
# น้ำหนักบรรทุกสูงสุด: เดิม 0 กก. (ค่าเชิงเส้น พื้นยุบเกินแม้ไม่มีของ) · ทุกช่องแผ่นคิดแยก (ช่องที่ใกล้เกณฑ์สุดเปลี่ยนตามน้ำหนัก)
_cf = assist.capacity({"kind": "flat"})
_cfo = body.analyze({"kind": "flat", "payload_kg": _cf["payload_max"] + 30}, detail=False)
# 2.12 ขั้น 5: วางรอบขอบ 80 → 330 กก. (แผ่ทั่วพื้นแบบเดิมยังได้ 80 กก.)
ok("บรรทุกสูงสุด พื้นเรียบ 1.2 มม.: มากกว่า 0 (เดิม 0) ยืนยันแล้วผ่าน เกินไป 30 กก. ไม่ผ่าน",
   250 <= _cf["payload_max"] <= 420 and _cf["status_at_max"] != "fail" and not _cf["confirm_fails"] and _cfo["status"] == "fail",
   f'{_cf["payload_max"]} กก. {_cf["status_at_max"]} · +30 กก. {_cfo["status"]}')

# ตาราง K2 และสัดส่วนความเค้น: คำนวณช่องแผ่นเดี่ยวซ้ำด้วย CalculiX แบบยุบมาก (Mesh 12 ช่อง ตารางใช้ 16)
if ccx:
    import os as _os
    _a, _ba, _tt = 719.0, 937 / 719, 1.2
    _qx = lambda x: plate_nl.k1(_ba) * x * plate_nl.BAY_E * _tt ** 4 / _a ** 4
    _env = dict(_os.environ, OMP_NUM_THREADS="1")
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "j.inp").write_text(plate_nl.bay_inp(_a, _ba, _tt, 12, "held", [0.001], nlgeom=False))
        subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600, env=_env)
        (_w0, _v0), = plate_nl.bay_read(Path(tmp, "j.dat").read_text())
        _Q0 = 0.001 * _a ** 4 / (plate_nl.BAY_E * _tt ** 4)
        near("CalculiX ช่องแผ่น: ความแข็งเชิงเส้น K1 ตรงตาราง", _Q0 / (_w0 / _tt), plate_nl.k1(_ba), 3.0)
        for _mo, _tol in (("held", 2.0), ("free", 5.0)):
            _xl = [4.0, 58.0]
            Path(tmp, "j.inp").write_text(plate_nl.bay_inp(_a, _ba, _tt, 12, _mo, [_qx(x) for x in _xl]))
            subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600, env=_env)
            _rr = plate_nl.bay_read(Path(tmp, "j.dat").read_text())
            ok(f"CalculiX ช่องแผ่น ({plate_nl.MODE_LABEL[_mo]}): ครบทุกขั้นน้ำหนัก", len(_rr) == len(_xl), str(len(_rr)))
            for _x, (_w, _v) in zip(_xl, _rr):
                near(f"CalculiX ช่องแผ่น ({plate_nl.MODE_LABEL[_mo]}) x เชิงเส้น {_x:g}: ระยะยุบตรงตาราง",
                     _w, plate_nl.x_nl(_x, _ba, _mo) * _tt, _tol)
                near(f"CalculiX ช่องแผ่น ({plate_nl.MODE_LABEL[_mo]}) x เชิงเส้น {_x:g}: สัดส่วนความเค้นตรงตาราง (Mesh 16 ปลอดภัยกว่า)",
                     _v / (_v0 / 0.001 * _qx(_x)), plate_nl.stress_ratio(_x, _ba, _mo), 8.0)
else:
    print("  ข้าม  ไม่มี ccx ในเครื่องนี้ (ช่องแผ่นยุบมาก)")

# ------------------------------------------------------------------ 2.12 ขั้น 5: นำเข้าแบบ และบัญชีน้ำหนัก
print("\n[2.12-5] นำเข้าแบบ: หน้าตัดคว่ำ @180 · ชิ้นหลายท่อน · คานหลายขนาด · คันลาก · แบบวางเอียง · น้ำหนักจากปริมาตรจริง")
# A8.1 '@180' = หน้าตัดคว่ำ (ปากลง) — สะท้อนรอบแกนนอน ไม่ใช่ประกอบจากแผ่นแบน
_h0, _h1 = sx.parse("hat 50x50x1.5"), sx.parse("hat 50x50x1.5@180")
near("ตัวยูคว่ำ: พื้นที่และ Iy เท่าเดิม", _h1.A * _h1.Iy, _h0.A * _h0.Iy, 0.001)
ok("ตัวยูคว่ำ: ระยะผิวบน/ล่างสลับกัน · Iyz กลับเครื่องหมาย · ชื่อบอกว่าคว่ำ",
   abs(_h1.z_top - _h0.z_bot) < 1e-9 and abs(_h1.z_bot - _h0.z_top) < 1e-9 and abs(_h1.Iyz + _h0.Iyz) < 1e-6
   and "คว่ำ" in _h1.name and _h1.dims.get("flip") == 1, f"{_h1.z_top:.2f}/{_h1.z_bot:.2f}")
near("ตัวยู 50x38x3 คว่ำ: Iy (ตรวจด้วย OCC 10.1e4)", sx.parse("hat 50x38x3@180").Iy, 9.85e4, 1.0)
ok("หมุน 90 และคว่ำ ใช้ร่วมกันได้ทั้งสองลำดับ", sx.parse("angle 50x50x5@180@90").A == sx.parse("angle 50x50x5@90@180").A
   and sx._orient("hat 50x50x1.5@180") == ("hat 50x50x1.5", False, True, False))
_dn = recognize.recognize(step.read(stepgen.flat_tray({"cross_down": True})))
ok("แบบมีคานขวางตัวยูคว่ำ (ท้องแนบพื้น) → อ่านเป็น @180", _dn["spec"]["cross"]["sec"] == "hat 60x50x2x20@180"
   and sp["cross"]["sec"] == "hat 60x50x2x20", _dn["spec"]["cross"]["sec"])
_rd = body.analyze({**sp, "cross": {**sp["cross"], "sec": "hat 60x50x2x20@180"}, "mesh": 100}, detail=False)
ok("หน้าตัดคว่ำคำนวณได้ และน้ำหนักโครงเท่าเดิม", abs(_rd["mass"]["body_kg"] - ri["mass"]["body_kg"]) < 0.01,
   f'{_rd["mass"]["body_kg"]:.1f} / {ri["mass"]["body_kg"]:.1f}')
# A8.2 ความลึกหน้าตัดวัดถึงขอบอิสระที่ยาวตลอดชิ้น (หูปลายชิ้นลึกกว่าไม่นับ) — กรอบชิ้น 75 → หน้าตัด 50
_pl = np.array([[0, 0, -1, 0, 3000, 500, 1.5, 50, 0, 0, 50, 1000, 3, 50],      # ขอบอิสระตลอดชิ้น ที่ระดับ 50
                [0, 0, -1, 0, 120, 20, 1.5, 75, 0, 0, 75, 40, 3, 75]], float)   # หูปลายชิ้น ลึกถึง 75
ok("ความลึกผนังตั้ง: ใช้ขอบอิสระตลอดชิ้น ไม่ใช่กรอบชิ้นที่รวมหูปลาย", recognize._free_edge(_pl, 0, 1, 2, {"pos": 0, "a": 0, "b": 75}, 3, 1000) == 50)
# A8.3 คานยาวที่วาดหลายท่อนต่อกัน → รวมเป็นชิ้นเดียว · ไม่มีคานยาว → ใช้คานขอบข้างพร้อมรายการให้ตรวจ
_sp2 = recognize.recognize(step.read(stepgen.flat_tray({"rail_pieces": 3})))
ok("คานยาว 3 ท่อนต่อกัน: อ่านได้เหมือนชิ้นเดียว และเตือน", _sp2["spec"]["rails"] == sp["rails"]
   and any("หลายท่อน" in w_ for w_ in _sp2["warnings"]), str(_sp2["spec"]["rails"]))
_nr = recognize.recognize(step.read(stepgen.flat_tray({"rail_pieces": 0})))
ok("ไม่มีคานยาวใต้พื้น: ใช้คานขอบข้างเป็นคานยาว และขึ้นช่องเหลืองให้ตรวจ", _nr["spec"]["rails"]["sec"] == "channel 60x40x3"
   and any("rails.sec" in a["p"] for a in _nr["spec"]["assumed"]), str(_nr["spec"]["rails"]))
# A8.5 คานขวางหลายขนาด → ใช้ตัวที่รับแรงได้น้อยสุด พร้อมบอก
_mx = recognize.recognize(step.read(stepgen.flat_tray({"cross_list": {1: (60, 50, 3, 20), 2: (60, 50, 3, 20)}})))
ok("คานขวาง 2 ขนาด: ใช้ขนาดที่อ่อนที่สุด และบอกในคำเตือน", _mx["spec"]["cross"]["sec"] == "hat 60x50x2x20"
   and any("2 ขนาด" in w_ and "น้อยที่สุด" in w_ for w_ in _mx["warnings"]))
# A8.4 คันลาก: คานกลางและคานรับปลายคันลากอ่านจากแบบ · A9.2 หางลากไม่มีตู้ → น้ำหนักตู้/ล้อเป็นค่าที่ต้องกรอก
_dbar = [("คันลาก", stepgen.box(100, 50, 3), 2200, (3000 - 700, -3 - 60 - 100 - 100, 25), (1, 0, 0), (0, 0, -1))]
_t6 = recognize.recognize(step.read(stepgen.flat_tray({"extra": _dbar, "front_h": 200, "mount_x": [300, 640, 1500, 2700]})))
_tw6 = _t6["spec"]["tow"]
ok("คันลาก: คานกลาง · คานรับปลายคันลาก (หน้าตัดและตำแหน่ง) อ่านจากแบบ",
   (_tw6.get("tongue_sec"), _tw6.get("cross"), _tw6.get("attach_x")) == ("box 100x50x3", "box 50x50x3", 640), str(_tw6))
ok("คานรับคันลากไม่นับซ้ำเป็นจุดยึดแชสซี", 640 not in (_t6["spec"].get("mounts") or {}).get("x", []))
ok("หางลากมีแต่โครง (ไม่มีตู้ในแบบ): น้ำหนักส่วนที่ไม่อยู่ในโมเดลและล้อเพลาเป็นช่องให้ตรวจ",
   any(set(a["p"]) >= {"extra_kg", "unsprung_kg"} for a in _t6["spec"]["assumed"]))
ok("คันลากในแบบไม่คิดซ้ำในน้ำหนักส่วนที่ไม่อยู่ในโมเดล", _t6["spec"]["extra_kg"] == sp["extra_kg"]
   and any(g["group"] == "drawbar" for g in _t6["info"]["mass"]["groups"]), f'{_t6["spec"]["extra_kg"]}')
ok("คานขวางพื้นยังไม่ถูกเลือกเป็นคานรับคันลาก (เลือกเฉพาะใกล้ปลายแขน)", t5.get("cross") == "box 100x50x3" and t5.get("attach_x") == 700)
# A8.7 แบบวางหมุน/เอียงเล็กน้อย → หมุนให้ตรงแกนก่อนอ่าน · เกิน 10° → บอกให้วางแบบใหม่
for _yt in ((2.0, 0.0), (0.0, 3.0), (1.5, 0.8)):
    _tr = recognize.recognize(step.read(stepgen.flat_tray({"turn": _yt})))
    ok(f"แบบหมุน {_yt[0]:g}° เอียง {_yt[1]:g}°: อ่านค่าได้เท่าแบบตรง และเตือน",
       all(_tr["spec"][k] == sp[k] for k in ("L", "W", "cross", "rails", "edge", "mounts")) and _tr["info"]["turned"] > 0
       and any("หมุนให้ตรงแกน" in w_ for w_ in _tr["warnings"]), f'{_tr["info"]["turned"]}° {_tr["spec"]["cross"]}')
try:
    recognize.recognize(step.read(stepgen.flat_tray({"turn": (20.0, 0.0)})))
    ok("แบบหมุน 20°: ต้องบอกให้วางแบบตรงแกน", False)
except recognize.RecognizeError as _e:
    ok("แบบหมุน 20°: บอกเป็นภาษาไทยให้วางพื้นขนานระนาบหลัก", "ไม่เกิน 10°" in str(_e) and "ZW3D" in str(_e), str(_e)[:60])
ok("แบบตรงแกนไม่ถูกหมุน", rc["info"]["turned"] == 0 and not any("หมุนให้ตรงแกน" in w_ for w_ in rc["warnings"]))
# 2.13 ขั้น 1: หางลากตู้ทึบ — ผิวผนังตู้ 0.7 มม. รวมกันกว้างกว่าพื้น หลังคาใหญ่กว่าแผ่นพื้น (รุ่น 2.12 ได้พื้นหนา 0.7 มม.)
_bx = recognize.recognize(step.read(stepgen.box_trailer(), faces=True), "trailer")
_b0 = recognize.recognize(step.read(stepgen.flat_tray({"front_h": 0})), "trailer")
_bs, _bb = _bx["spec"], _bx["spec"].get("box") or {}
ok("ตู้ทึบ: พื้นคือแผ่นพื้นจริง (หนา 3 มม. 3000 × 1800 แกนตั้ง +Y) ไม่ใช่ผิวตู้ 0.7 มม.",
   abs(_bs["floor"]["t"] - 3.0) < 1e-6 and (_bs["L"], _bs["W"]) == (3000, 1800) and _bx["info"]["up"] == "+Y",
   f'{_bs["floor"]} {_bs["L"]}x{_bs["W"]} {_bx["info"]["up"]}')
ok("ตู้ทึบ: โครงล่างอ่านได้เหมือนแบบที่ไม่มีตู้", all(_bs.get(k) == _b0["spec"].get(k) for k in ("cross", "rails", "edge", "spine", "inner")),
   str({k: _bs.get(k) for k in ("cross", "rails", "edge")}))
ok("ตู้ทึบ: ข้อมูลตู้จากแบบ (สูงภายใน ผิวผนัง หลังคา เสา ระยะเสา)",
   abs(_bb.get("h", 0) - 2000) <= 5 and abs((_bb.get("skin_t") or 0) - 0.7) < 0.05 and abs((_bb.get("roof_t") or 0) - 0.7) < 0.05
   and _bb.get("post") == "box 40x40x1.5" and _bb.get("pitch") == 600 and _bb.get("from_file") is True, str(_bb))
# ผิว 2·3000·2000·0.7 + 3020·1801.4·0.7 + 2·1800·2000·0.7 · เสา 12 ต้น และขอบบน 2 เส้น หน้าตัด 40²−37² ยาว 2000/3000
_bkg = (2 * 3000 * 2000 * 0.7 + 3020 * 1801.4 * 0.7 + 2 * 1800 * 2000 * 0.7 + (40 * 40 - 37 * 37) * (12 * 2000 + 2 * 3000)) * 7.85e-6
near("ตู้ทึบ: น้ำหนักตู้จากแบบ (กก.)", _bb.get("kg", 0), _bkg, 1.0)
_bi = _bs.get("extra_items") or []
ok("ตู้ทึบ: น้ำหนักตู้เป็นรายการแยก วางรอบขอบพื้นตลอดความยาว", len(_bi) == 1 and _bi[0].get("src") == "box" and _bi[0]["at"] == "ring"
   and _bi[0]["kg"] == _bb.get("kg") and (_bi[0]["x0"], _bi[0]["x1"]) == (0, 3000), str(_bi))
ok("ตู้ทึบ: น้ำหนักตู้ไม่นับซ้ำในน้ำหนักส่วนที่ไม่อยู่ในโมเดล และไม่หาย (ชิ้นในแบบ = แบบไม่มีตู้ + ตู้)",
   abs(_bs["extra_kg"] - _b0["spec"]["extra_kg"]) <= 1
   and abs(_bx["info"]["mass"]["cad_kg"] - _b0["info"]["mass"]["cad_kg"]) < 0.5 and abs(_bx["info"]["mass"]["box_kg"] - _bkg) < 0.02 * _bkg,
   f'{_bs["extra_kg"]}/{_b0["spec"]["extra_kg"]} · {_bx["info"]["mass"]}')
ok("ตู้ทึบ: ไม่เตือนว่าแบบมีแต่โครงล่าง (เตือนเฉพาะแบบไม่มีตู้)",
   not any("มีแต่โครงล่าง" in w_ for w_ in _bx["warnings"]) and any("มีแต่โครงล่าง" in w_ for w_ in _b0["warnings"])
   and not any("extra_kg" in a["p"] for a in _bs["assumed"]) and any("พบตู้ในแบบ" in w_ and "ขอบบน" in w_ for w_ in _bx["warnings"]))
ok("ตู้ทึบ: ผนังหน้าตู้ไม่ถูกอ่านเป็นฝาหน้า (ชิ้นของตู้ไม่ใช่โครงล่าง)", not _bs.get("front") and _bx["info"]["box_n"] == 19
   and _bx["info"]["structure_n"] == _b0["info"]["structure_n"])
ok("ตู้ทึบ: ภาพ 3 มิติมีชิ้นของตู้แยกกลุ่ม", sum(1 for x in _bx["mesh"]["solids"] if x["r"] == "box") == 19)
_ba = body.analyze({**_bs, "mesh": 100}, detail=False)
_b0a = body.analyze({**_b0["spec"], "mesh": 100}, detail=False)
near("ตู้ทึบ: น้ำหนักหางเปล่าเพิ่มเท่าน้ำหนักตู้พอดี (กก.)", _ba["mass"]["body_kg"] - _b0a["mass"]["body_kg"], _bb.get("kg", 0), 0.5)
ok("ตู้ทึบ: รายการน้ำหนักตู้อยู่ในผลพร้อมชื่อ", any(e["label"] == recognize.BOX_LABEL and e["at"] == "ring" for e in _ba["mass"]["extra"]))
# ฝาข้างสูง (ดั้มพ์ฝาสูง 1.1 ม.): สองข้างรวมกันกว้างกว่าพื้น — รุ่น 2.12 ได้ฝาข้างเป็นพื้น (กว้าง 1,100 มม.)
_tall = [("ฝาข้าง ซ้าย", stepgen.rect(3000, 1100), 3, (0, 0, 900 - 3), (0, 0, 1), (1, 0, 0)),
         ("ฝาข้าง ขวา", stepgen.rect(3000, 1100), 3, (0, 0, -900), (0, 0, 1), (1, 0, 0))]
_dt = recognize.recognize(step.read(stepgen.flat_tray({"extra": _tall})), "dump")
ok("ดั้มพ์ฝาข้างสูง: เลือกพื้นถูก (3000 × 1800 แกนตั้ง +Y) และอ่านฝาข้างสูง 1,100 มม.",
   (_dt["spec"]["L"], _dt["spec"]["W"], _dt["info"]["up"]) == (3000, 1800, "+Y") and _dt["spec"]["sides"]["h"] == 1100
   and not _dt["spec"].get("box"), f'{_dt["spec"]["L"]}x{_dt["spec"]["W"]} {_dt["info"]["up"]} {_dt["spec"].get("sides")}')
# แผ่นปิดหน้าโครง (แผ่นตั้งบาง 2 มม.) ไม่ใช่คานขอบหน้า · คานขอบยาวรวมเท่ากัน → ใช้ขนาดที่หนักกว่า (คานหลัก ไม่ใช่ขอบพับ)
_fa = recognize.recognize(step.read(stepgen.flat_tray({"extra": [
    ("แผ่นปิดหน้า", stepgen.rect(2, 150), 1810, (3000, -153, -905), (0, 0, 1), (1, 0, 0))]})), "trailer")
ok("แผ่นปิดหน้าโครง 150 × 2 มม. ไม่ถูกเลือกเป็นคานขอบหน้า (รุ่น 2.12: flat 150x2)", _fa["spec"]["edge"]["front"] == "channel 60x40x3",
   str(_fa["spec"]["edge"]))
_tm = recognize.recognize(step.read(stepgen.flat_tray({"extra": [
    ("ขอบพับ ซ้าย", stepgen.channel(60, 40, 1.5), 2940, (30, -63, 940), (1, 0, 0), (0, 0, -1)),
    ("ขอบพับ ขวา", stepgen.channel(60, 40, 1.5), 2940, (2970, -63, -940), (-1, 0, 0), (0, 0, 1))]})), "trailer")
ok("คานขอบข้าง 2 ขนาดยาวรวมเท่ากัน: ใช้ตัวที่หนักกว่า (รุ่น 2.12 ใช้ขอบพับ 1.5 มม. ตามลำดับที่พบ)",
   _tm["spec"]["edge"]["sec"] == "channel 60x40x3", str(_tm["spec"]["edge"]))
# A9.5 ปริมาตรชิ้นจากผิว (Divergence) — ตรงพอดีทั้งชิ้นตันและชิ้นกลวง (เดิม เส้นรอบรูป × 1.08)
_vol = {s_["name"]: s_["vol"] for s_ in cad["solids"]}
near("ปริมาตรกล่อง 50×50×3 ยาว 1100 (มม.³)", _vol["ฐานรองแชสซี"], (50 * 50 - 44 * 44) * 1100, 1e-6)
_shoe = lambda lps: sum(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(lp, lp[1:] + lp[:1]))) / 2 * (1 if k == 0 else -1)
                        for k, lp in enumerate(lps))
near("ปริมาตรตัวยู 60×50×2 ปีก 20 ยาว 1720 (มม.³)", _vol["คานขวางพื้น"], _shoe(stepgen.hat(60, 50, 2, 20)) * 1720, 1e-6)
near("ปริมาตรแผ่นพื้น 3000×1800×3 (มม.³)", _vol["พื้น"], 3000 * 1800 * 3, 1e-6)
_cf = step.read(stepgen.flat_tray(), faces=True)
ok("ปริมาตรจากผิวที่แสดงผล = ปริมาตรจากระนาบ", all(abs(s_["faces"]["vol"] - s_["vol"]) < 1e-3 * s_["vol"] for s_ in _cf["solids"]))
# A9.3 วางน้ำหนักส่วนที่ไม่อยู่ในโมเดลตามจริง: หางลาก/พื้นเรียบ ตั้งต้นรอบขอบ · ดั้มพ์ทั่วพื้น · รายการเฉพาะช่วง
ok("ค่าตั้งต้นที่วางน้ำหนักส่วนที่ไม่อยู่ในโมเดล: หางลาก/พื้นเรียบ = รอบขอบ · ดั้มพ์ = ทั่วพื้น",
   [body.defaults(k)["extra_at"] for k in ("trailer", "flat", "dump")] == ["ring", "ring", "floor"])
_cu = lambda r: max(k["util"] for c in r["cases"] for k in c["checks"] if k["part"] == "cross" and k["kind"] == "stress")
_eb = lambda r: next(c["trailer"]["ball_pct"] for c in r["cases"] if c["key"] == "empty")
_ta = {at: body.analyze({"kind": "trailer", "mesh": 100, "extra_at": at}, detail=False) for at in ("ring", "floor")}
ok("หางลาก: วางรอบขอบ คานขวางรับแรงน้อยกว่าแผ่ทั่วพื้น (182.5 → 167.2 % ที่ Mesh 100)", _cu(_ta["ring"]) < 0.95 * _cu(_ta["floor"]),
   f'{_cu(_ta["floor"]) * 100:.1f} → {_cu(_ta["ring"]) * 100:.1f} %')
near("หางลาก: วางรอบขอบ แรงกดลูกบอลตอนเปล่าเท่าเดิม (%)", _eb(_ta["ring"]), _eb(_ta["floor"]), 0.5)
_ti = body.analyze({"kind": "trailer", "mesh": 100, "extra_items": [{"kg": 150, "at": "rear", "x0": 4900, "x1": 5700}]}, detail=False)
ok("ประตูท้าย 150 กก. (รายการเฉพาะช่วง): แรงกดลูกบอลตอนเปล่า -2.7 → ราว -10.5 %", -11.5 < _eb(_ti) < -9.5 and _eb(_ta["ring"]) > -3.5,
   f'{_eb(_ta["ring"]):.2f} → {_eb(_ti):.2f} %')
ok("รายการเฉพาะช่วงวางในช่วงที่กำหนด และแสดงในผล", [(e["at"], e["x0"], e["x1"]) for e in _ti["mass"]["extra"]][1:] == [("rear", 4900, 5700)])
for _bad, _w in (({"extra_at": "roof"}, "ไม่รู้จัก"), ({"extra_at": "point"}, "จุดเดียว"),
                 ({"extra_items": [{"kg": 50, "x0": 3000, "x1": 1000}]}, "ต้องไม่น้อยกว่า"),
                 ({"extra_items": [{"kg": 50, "at": "point"}]}, "ยังไม่ได้กรอก")):
    try:
        body.normalize({"kind": "trailer", **_bad})
        ok(f"ค่าวางน้ำหนักผิด {_bad}: ต้องแจ้ง", False)
    except ValueError as _e:
        ok(f"ค่าวางน้ำหนักผิด: แจ้งเป็นภาษาไทย ({_w})", _w in str(_e), str(_e)[:70])
# A9.4 แยกน้ำหนัก: เหล็กที่คิดกำลัง · ส่วนที่ไม่อยู่ในโมเดล · ล้อเพลา · น้ำหนักที่ควรชั่งได้
_m = _ta["ring"]["mass"]
ok("แยกน้ำหนักในผล: เหล็ก + ส่วนที่ไม่อยู่ในโมเดล = น้ำหนักโครง · + ล้อเพลา = ที่ควรชั่งได้",
   abs(_m["steel_kg"] + _m["lump_kg"] - _m["body_kg"]) < 0.01 and abs(_m["lump_kg"] - 511.0) < 0.01 and _m["unsprung_kg"] == 250.0
   and abs(_m["expected_scale_kg"] - _m["body_kg"] - 250.0) < 0.01, f'{_m["steel_kg"]:.1f} + {_m["lump_kg"]:.1f} + {_m["unsprung_kg"]:.0f}')
ok("ดั้มพ์ไม่มีล้อเพลาในน้ำหนักที่ควรชั่ง", body.analyze({"kind": "dump", "mesh": 100}, detail=False)["mass"]["unsprung_kg"] == 0.0)
# แบบพื้นเรียบ/หางลากที่บันทึกก่อน 2.12: คงวางแผ่ทั่วพื้น ผลเท่าเดิม
_old_flat = {"kind": "flat", "v": 1, "extra_kg": 250}
_mf = specver.migrate_saved(_old_flat)
ok("แบบพื้นเรียบรุ่นก่อน 2.12: คงแผ่ทั่วพื้นตามที่เคยคำนวณ และขึ้นรายการให้ตรวจ", _mf["extra_at"] == "floor"
   and any(a["p"] == ["extra_at"] for a in _mf["assumed"]) and "extra_at" not in _old_flat and _mf["v"] == specver.SPEC_VERSION)
ok("แบบดั้มพ์รุ่นเก่าไม่ถูกแตะเรื่องที่วาง", "extra_at" not in specver.migrate_saved({"kind": "dump", "v": 1}))

print("\n[2.12-6] สมมติฐานที่ปรับเทียบได้: จุดยึดยุบได้/แชสซี (ช่วง) · การเชื่อมแผ่นพื้น · พาเลทพื้นเรียบ · ฐานรองดั้มพ์")
from rrs_cae.fea import report as _rep   # noqa: E402
# --- สปริงในตัวแก้: คานยื่นปลายมีสปริงต่อพื้นดิน w = P / (3EI/L³ + k) · แรงที่สปริง = k·w (นับเป็นแรงปฏิกิริยา)
_sb = sx.box(50, 50, 3)
_m6 = Model()
_a6, _c6 = _m6.node(0, 0, 0), _m6.node(1000, 0, 0)
_m6.beam(_a6, _m6.node(500, 0, 0), _sb, ST, "g")
_m6.beam(_m6.node(500, 0, 0), _c6, _sb, ST, "g")
_m6.fix(_a6, "x y z rx ry rz", "s")
_m6.spring(_c6, "z", 200.0, support="s")
_lc6 = _m6.case("c", "s")
_lc6.force(_c6, fz=-1000.0)
_r6 = solver.solve(_m6)["c"]
_kb = 3 * E * _sb.Iy / 1000.0 ** 3
_ws = 1000.0 / (_kb + 200.0)
near("สปริงต่อพื้นดินที่ปลายคานยื่น: ระยะยุบ = P/(3EI/L³ + k)", -_r6["u"][_c6, 2], _ws, 0.5)
near("แรงที่สปริง (แรงปฏิกิริยา) = k × ระยะยุบ", float(_r6["reactions"][_c6][2]), 200.0 * _ws, 0.5)
near("แรงที่ฐาน + แรงที่สปริง = แรงที่กด", float(_r6["reactions"][_a6][2] + _r6["reactions"][_c6][2]), 1000.0, 0.01)
_inp6 = calculix.to_inp(_m6, "c", "spr")
ok("ส่งออก CalculiX: สปริงเป็น SPRING1 ค่าคงที่มีจุดทศนิยม (ccx 2.21 อ่านค่าไม่มีจุดไม่ได้)",
   "TYPE=SPRING1" in _inp6 and "*SPRING, ELSET=" in _inp6 and "\n200.000000" in _inp6)

# --- A12 จุดยึดพื้นเรียบ: แข็ง (เดิม) · ยุบได้ k · ช่วงถึงแชสซีอ่อนตัว
_f0 = res["flat"]                               # ตั้งต้น (จุดยึดแข็ง) จาก [6]
_fb = {c["key"]: c for c in _f0["cases"]}


def _row(r_, case, part, key="beam"):
    c_ = next(c for c in r_["cases"] if c["key"] == case)
    return next(k for k in c_["checks"] if k["part"] == part and k["key"] == key)


_rr = _row(_f0, "road", "rail")
ok("พื้นเรียบ: คานยาวแสดงช่วง [จุดยึดแข็ง, แชสซีอ่อนตัว] ค่าล่าง = ค่าที่ตัดสิน (102 → 160 MPa)",
   _rr.get("range") and abs(_rr["range"][0] - _rr["value"]) < 1e-9 and _rr["range"][1] > 1.3 * _rr["value"]
   and "ค่าที่คาดว่าจะวัดได้จริง" in _rr.get("sub", ""), f'{_rr.get("range")}')
_f0n = body.analyze({"kind": "flat"}, detail=False, bounds=False)
ok("ช่วงแชสซีไม่เปลี่ยนผลตัดสิน (ทุกรายการ util และสถานะเท่าเดิม)",
   [(k["util"], k["status"]) for c in _f0n["cases"] for k in c["checks"]]
   == [(k["util"], k["status"]) for c in _f0["cases"] for k in c["checks"]] and _f0n["status"] == _f0["status"])
# แบบตั้งต้นเฉียดเกณฑ์พอดี: ค่าบนของคานยาวกรณีพาเลท 163.6 MPa ในรุ่น 2.73 (100.2 % ของเกณฑ์ 163.3 — ขึ้นคำเตือน) และ 162.9 MPa
# ในรุ่น 2.75 (99.7 % — ไม่ขึ้น) จึงทดสอบด้วยน้ำหนักบรรทุก 2,200 กก. ที่ค่าบนเกินเกณฑ์ชัดเจน (ราว 108 %)
_f0h = body.analyze({"kind": "flat", "payload_kg": 2200}, detail=False)
_rh0 = _row(_f0h, "pallet_road", "rail")
_cb0 = [k_ for c_ in _f0["cases"] for k_ in c_["checks"] if (k_.get("bound") or {}).get("kind") == "chassis"]
ok("ค่าบนเกินเกณฑ์ = ขึ้น \"ต้องมีข้อมูลแชสซี\" (บรรทุก 2,200 กก. พาเลท × 1.5: ค่าบนราว 108 %) · ค่าบนไม่เกินเกณฑ์ = ไม่ขึ้น",
   "ต้องมีข้อมูลแชสซี" in (_f0h.get("chassis_note") or "") and _rh0.get("needs") == "chassis" and _rh0["bound"]["util"] > body.FAIL_AT
   and len(_cb0) > 0 and all((k_.get("needs") == "chassis") == (k_["bound"]["util"] > body.FAIL_AT) for k_ in _cb0)
   and ("ต้องมีข้อมูลแชสซี" in (_f0.get("chassis_note") or "")) == any(k_.get("needs") == "chassis" for k_ in _cb0),
   (_f0h.get("chassis_note") or "")[:90])
_chb = body.chassis_bound(body.normalize({"kind": "flat"}))
ok("แชสซีสมมติ: ราง channel 150x60x4 ฐานล้อ 3,220 เพลาหลังที่ 0.55 L", _chb["sec"] == "channel 150x60x4"
   and _chb["wheelbase"] == 3220 and _chb["rear_axle_x"] == round(0.55 * 2670) and _chb["assumed"])
_chv = body.chassis_bound(body.normalize({"kind": "flat", "vehicle": {"wheelbase": 3270, "body_x0": 1900}}))
ok("มีข้อมูลรถ (ฐานล้อ ระยะเพลาหน้าถึงหน้ากระบะ): แชสซีใช้ตำแหน่งเพลาหลังจากข้อมูลรถ", _chv["rear_axle_x"] == 1370
   and _chv.get("src") == "vehicle")
_fc = body.analyze({"kind": "flat", "chassis": {k: _chb[k] for k in ("sec", "wheelbase", "rear_axle_x")}}, detail=False)
near("กรอกข้อมูลแชสซี = ตัดสินบนแชสซี: ค่าคานยาว = ค่าบนของช่วงเดิม", _row(_fc, "road", "rail")["value"], _rr["range"][1], 0.01)
ok("กรอกข้อมูลแชสซีแล้ว ไม่ขึ้น \"ต้องมีข้อมูลแชสซี\" และไม่มีช่วง", not _fc.get("chassis_note")
   and not _row(_fc, "road", "rail").get("range"))
near("แชสซีไม่มีน้ำหนักในโมเดล (น้ำหนักกระบะเท่าเดิม)", _fc["mass"]["body_kg"], _f0["mass"]["body_kg"], 1e-6)
_fcr = {c["key"]: c for c in _fc["cases"]}
near("บนแชสซี: ผลรวมแรงที่จุดยึด (แรงในสปริงจุดยึด) = น้ำหนักบนโครง",
     sum(x["kg"] for x in _fcr["road"]["reactions"]), _fcr["road"]["total_kg"], 0.01)
_fk = body.analyze({"kind": "flat", "mounts": {"k": 5000}}, detail=False, bounds=False)
_fkr = {c["key"]: c for c in _fk["cases"]}
near("จุดยึดยุบได้ k = 5,000 นิวตัน/มม.: ผลรวมแรงที่จุดยึด = น้ำหนักบนโครง",
     sum(x["kg"] for x in _fkr["road"]["reactions"]), _fkr["road"]["total_kg"], 0.01)
ok("จุดยึดยุบได้: คานยาวรับมากขึ้น (102 → 120 MPa) และแรงจุดยึดกระจายใหม่", _row(_fk, "road", "rail")["value"] > 1.1 * _rr["value"],
   f'{_rr["value"]:.1f} → {_row(_fk, "road", "rail")["value"]:.1f} MPa')
_f9 = body.analyze({"kind": "flat", "mounts": {"k": 1e9}}, detail=False, bounds=False)
near("จุดยึดแข็งมาก (k = 10⁹) = จุดยึดแข็งเดิม (คานยาว)", _row(_f9, "road", "rail")["value"], _rr["value"], 0.05)
ok("แรงที่จุดยึดเรียงจากหน้าไปท้ายเหมือนเดิม", [x["label"] for x in _fkr["road"]["reactions"]]
   == [x["label"] for x in _fb["road"]["reactions"]])
for _bad, _w in (({"mounts": {"k": -5}}, "ความแข็งจุดยึด"),
                 ({"chassis": {"sec": "channel 150x60x4", "wheelbase": 1500, "rear_axle_x": 3000}}, "เพลาหน้า"),
                 ({"chassis": {"sec": "channel 150x60x4", "wheelbase": 3220}}, "ตำแหน่งเพลาหลัง")):
    try:
        body.normalize({"kind": "flat", **_bad})
        ok(f"ค่าจุดยึด/แชสซีผิด {_bad}: ต้องแจ้ง", False)
    except ValueError as _e:
        ok(f"ค่าจุดยึด/แชสซีผิด: แจ้งเป็นภาษาไทย ({_w})", _w in str(_e), str(_e)[:80])
try:
    body.normalize({"kind": "trailer", "chassis": {"sec": "channel 150x60x4", "wheelbase": 3220, "rear_axle_x": 1500}})
    ok("ข้อมูลแชสซีบนหางลาก: ต้องแจ้ง", False)
except ValueError as _e:
    ok("ข้อมูลแชสซีใช้กับพื้นเรียบเท่านั้น: หางลากแจ้งเป็นภาษาไทย", "พื้นเรียบเท่านั้น" in str(_e))
ok("หางลาก/ดั้มพ์ไม่มีข้อมูลแชสซี: ค่าที่ใช้ไม่มีช่อง chassis (แบบที่บันทึกไว้เดิมเท่าเดิม)",
   "chassis" not in body.normalize({"kind": "trailer"}) and "chassis" not in body.normalize({"kind": "dump"}))
_sm, _smeta = body.build({"kind": "flat", "mesh": 100, "mounts": {"k": 5000}}, inner_dofs=False)   # 2.77: เทียบกับ CalculiX
_si = calculix.to_inp(_sm, "static", "flatk")
ok("พื้นเรียบจุดยึดยุบได้: ไฟล์ .inp มีสปริง SPRING1 ที่จุดยึด 8 จุด", _si.count("TYPE=SPRING1") == 1
   and len(_smeta["sup"]["rest"]["labels"]) == 8)
if ccx:
    _rs = solver.solve(_sm)["static"]
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "j.inp").write_text(_si, encoding="ascii")
        subprocess.run([ccx, "j"], cwd=tmp, capture_output=True, timeout=600,
                       env=dict(__import__("os").environ, OMP_NUM_THREADS="1"))
        _dk = calculix.read_dat(Path(tmp, "j.dat").read_text())
    _lab = _smeta["sup"]["rest"]["labels"]
    _nr = body._node_reac(_rs, _lab)
    for _x in (27, 2180):
        _ns = [n for n, l in _lab.items() if l == f"จุดยึด x={_x}"]
        near(f"CalculiX: แรงในสปริงจุดยึด x={_x} (−k·w ของ ccx) ตรงกับ RRS", sum(-5000 * _dk["u"][n][2] for n in _ns),
             sum(_nr[n] for n in _ns), 3.0)
else:
    print("  ข้าม  ไม่มี ccx ในเครื่องนี้")

# --- A13 การเชื่อมแผ่นพื้นกับคาน
_W6 = {"continuous": "continuous", "p10": {"pitch": 10}, "p200": {"pitch": 200}, "none": "none"}
_fw = {k: body.analyze({"kind": "flat", "floor": {"weld": w}}, detail=False, bounds=False) for k, w in _W6.items()}
_vals = lambda r_: [(c["key"], k["key"], k["part"], k["value"]) for c in r_["cases"] for k in c["checks"]]
ok("เชื่อมตลอดแนว (ระบุเอง) = ค่าตั้งต้น ทุกตัวเลขเท่าเดิม", _vals(_fw["continuous"]) == _vals(_f0n))
ok("เชื่อมทุก 10 มม. (ถี่กว่า Mesh = ทุกจุด) = เชื่อมตลอดแนว ทุกตัวเลขเท่าเดิม", _vals(_fw["p10"]) == _vals(_f0n))
_cw = [_row(_fw[w], "road", "cross")["value"] for w in _fw]
ok("คานขวาง: เชื่อมห่างขึ้น/ไม่เชื่อม รับแรงมากขึ้น (ตลอดแนว ≤ ทุก 200 ≤ ไม่เชื่อม) 43 → 60 → 113 MPa",
   _cw[0] <= _cw[2] <= _cw[3] and _cw[3] > 2 * _cw[0], " → ".join(f"{v:.1f}" for v in _cw))
# 2.77: ตอนเชื่อม คานขอบ (ราง เชื่อมติดพื้น) เอวงอได้แล้ว คานยาวจึงต่ำลงราว 7 % (102 → 95 MPa) ส่วนตอนไม่เชื่อม
#   คานอยู่บนจุดต่อของตัวเอง ไม่ได้เชื่อมติดพื้น กติกานี้ไม่ถูกใช้ (103 MPa เท่ารุ่นก่อน) — สองค่าจึงห่างกัน 8–9 % (เดิมไม่เกิน 3 %)
near("คานยาว (ใต้คานขวาง ยึดที่จุดต่อคาน) เปลี่ยนไม่เกิน 12 % เมื่อไม่เชื่อม", _row(_fw["none"], "road", "rail")["value"],
     _row(_f0n, "road", "rail")["value"], 12.0)
ok("คานยาวตอนไม่เชื่อมไม่ต่ำกว่าตอนเชื่อม (ไม่มีพื้นช่วย)", _row(_fw["none"], "road", "rail")["value"] >= 0.99 * _row(_f0n, "road", "rail")["value"],
   f'{_row(_fw["none"], "road", "rail")["value"]:.1f} / {_row(_f0n, "road", "rail")["value"]:.1f} MPa')
_wm, _wmeta = body.build({"kind": "flat", "mesh": 100, "floor": {"weld": "none"}})
_J0 = list(_wmeta["ys"]).index(0.0)
_wn = set(_wmeta["weld_nodes"]) | set(_wmeta["link_nodes"])
ok("ไม่เชื่อม: จุดที่คานขวางตัดคานกลาง และจุดต่อคานขวาง-คานยาว ยังเชื่อมเสมอ",
   all(int(_wmeta["N"][i, _J0]) in _wn for i in _wmeta["cm_i"])
   and all(int(_wmeta["N"][i, j]) in _wn for i in _wmeta["cm_i"] for j in _wmeta["jr"]), f'{_wmeta["shadow"]} จุดวางบนคาน')
ok("ไม่เชื่อม: คานมีจุดต่อของตัวเองใต้แผ่น ต่อด้วยสปริงแนวดิ่ง (SPRING2 ในไฟล์ CalculiX)", _wmeta["shadow"] > 0
   and "TYPE=SPRING2" in calculix.to_inp(_wm, "road", "weld"))
_twn = body.analyze({"kind": "trailer", "mesh": 100, "floor": {"weld": "none"}}, detail=False)
_tw0 = body.analyze({"kind": "trailer", "mesh": 100}, detail=False)
ok("หางลาก: ไม่เชื่อม (ยึดเฉพาะจุดคานตัดกันทุก 600 มม.) คานยาวขึ้นไม่เกิน 10 % ท้ายตกเพิ่มเล็กน้อย",
   1.0 <= _row(_twn, "road", "rail")["value"] / _row(_tw0, "road", "rail")["value"] < 1.10
   and _row(_twn, "uniform", "rail", "tail_drop")["value"] >= _row(_tw0, "uniform", "rail", "tail_drop")["value"],
   f'{_row(_tw0, "road", "rail")["value"]:.0f} → {_row(_twn, "road", "rail")["value"]:.0f} MPa')
ok("สมมติฐานการเชื่อมแผ่นพื้นอยู่ในผลทุกครั้ง", _f0["assumptions"][0]["k"] == "weld"
   and "เชื่อมติดคานใต้พื้นตลอดแนว" in _f0["assumptions"][0]["t"])
_h6 = _rep.html(_fw["p200"])
ok("รายงานพิมพ์การเชื่อมแผ่นพื้นกับคาน และรายการสมมติฐาน", "แผ่นพื้นกับคานใต้พื้น" in _h6 and "ทุก 200 มม." in _h6
   and "สมมติฐานในการคำนวณ" in _h6)
ok("เชื่อมเป็นช่วงที่ Mesh 50: เตือนให้คำนวณซ้ำด้วย Mesh ไม่เกิน 35", "Mesh ไม่เกิน 35" in (_fw["p200"].get("weld_mesh_note") or ""))
for _bad in ("spot", {"pitch": 0}):
    try:
        body.normalize({"kind": "flat", "floor": {"weld": _bad}})
        ok(f"การเชื่อมผิด {_bad}: ต้องแจ้ง", False)
    except ValueError as _e:
        ok(f"การเชื่อมผิด {_bad}: แจ้งเป็นภาษาไทย", "เชื่อม" in str(_e), str(_e)[:70])

# --- A15 พาเลทบนพื้นเรียบ (ตัดสิน) · วางผิดครึ่งท้าย/ข้างเดียว (ข้อมูล) · จุดยึดถูกดึงขึ้น
ok("พื้นเรียบ: มีกรณีพาเลทวิ่งบนถนน (ตัดสิน) · วางผิดครึ่งท้าย และข้างเดียว (ข้อมูล)",
   "pallet_road" in _fb and not _fb["pallet_road"]["advisory"] and _fb["rear"]["advisory"] and _fb["oneside"]["advisory"])
_pp = [p for p in body.build({"kind": "flat"})[1]["patches"] if p[0].startswith("pallet")]
ok("พาเลทตั้งต้น: ยาว 2,670 → 2 ใบ ขนาด 1.2 × 1.0 ม. ใบละ 1,000 กก.", len(_pp) == 2
   and all(abs(p[1] - 1000) < 1e-9 and abs(p[3] - p[2] - 1200) < 1e-6 and abs(p[5] - p[4] - 1000) < 1e-6 for p in _pp))
near("กรณีพาเลท: น้ำหนักบรรทุกครบ 2,000 กก.", _fb["pallet_road"]["payload_kg"], 2000, 1e-6)
ok("พาเลท: คานขวางรับมากกว่าแผ่เต็มพื้นเกิน 1.6 เท่า (43 → 82 MPa)",
   _row(_f0, "pallet_road", "cross")["value"] > 1.6 * _row(_f0, "road", "cross")["value"],
   f'{_row(_f0, "road", "cross")["value"]:.1f} → {_row(_f0, "pallet_road", "cross")["value"]:.1f} MPa')
_f3 = body.analyze({"kind": "flat", "floor": {"t": 3.0}}, detail=False, bounds=False)
# 2.12 ตรวจทาน: จุดตัดสินอยู่บนแนวคานขวาง x=1939 ระหว่างช่องใต้พาเลท (x 2.50) กับช่องข้าง (x 0.98)
# เดิมใช้ตัวคูณมากสุดของสองช่อง (0.981) ได้ 163.9 MPa 100 % → ไม่ผ่าน · ตอนนี้เฉลี่ยถ่วง x (0.891) ได้ 148.9 MPa 91 % → ก้ำกึ่ง
near("พื้น 3.0 มม.: แผ่นพื้นใต้พาเลท (ตัดสิน) 149 MPa ≈ 91 % ของเกณฑ์ (เดิม 164 MPa 100 %)",
     _row(_f3, "pallet_road", "floor", "vm")["value"], 148.9, 2.0)
ok("พื้น 3.0 มม. ที่ 2,000 กก.: ผลรวมก้ำกึ่งเพราะกรณีพาเลท (เดิมไม่ผ่าน)", _f3["status"] == "marginal"
   and _row(_f3, "road", "floor", "vm")["status"] == "pass" and _row(_f3, "pallet_road", "floor", "vm")["status"] == "marginal")
# ค่าอ้างอิง: แผ่น 3 มม. สองช่องต่อกัน (719 + 502) × 937 มม. ใน CalculiX S8R NLGEOM ขอบนอกยึดแน่น แนวคานยุบไม่ได้
# แรงแผ่ให้ x เชิงเส้น 2.50 / 0.98 → ความเค้นที่แนวคาน ÷ ค่าเชิงเส้น = 0.782 (ขอบยึดแน่น) 0.886 (ขอบเลื่อนได้)
_r3 = _row(_f3, "pallet_road", "floor", "vm")
ok("พื้น 3.0 มม. พาเลท: ตัวคูณที่แนวคาน ใกล้แผ่นสองช่องใน CalculiX ไม่เกิน 3 % (ค่าบน 0.886 · ช่วง 0.782–0.886)",
   abs(_r3["value"] / _r3["lin"] / 0.886 - 1) < 0.03 and abs(_r3["range"][0] / _r3["lin"] / 0.782 - 1) < 0.03
   and len(_r3["nl"].get("parts") or []) == 2, f'{_r3["range"][0] / _r3["lin"]:.3f}–{_r3["value"] / _r3["lin"]:.3f}')
_fp = body.analyze({"kind": "flat", "pallets": [{"kg": 2000, "x": 1335, "a": 1200, "b": 1000}]}, detail=False, bounds=False)
ok("กรอกพาเลทเอง: ใช้ตามที่กรอก (1 ใบ 2,000 กก.)", any(c["key"] == "pallet_road" and "ตามที่กำหนด 1 ใบ" in c["title"]
                                                    for c in _fp["cases"]) and not any(a["k"] == "pallets" for a in _fp["assumptions"]))
ok("วางผิด: ผลรวมแรงที่จุดยึด = น้ำหนักบนโครง (ครึ่งท้าย/ข้างเดียว)", all(
    abs(sum(x["kg"] for x in _fb[k]["reactions"]) - _fb[k]["total_kg"]) < 0.01 for k in ("rear", "oneside")))
_fu = body.analyze({"kind": "flat", "mesh": 100, "mounts": {"x": [27, 783, 1675]}}, detail=False, bounds=False)
_up = [k for c in _fu["cases"] for k in c["checks"] if k["key"] == "mount_uplift"]
ok("จุดยึดหน้าถูกดึงขึ้นเมื่อของอยู่ครึ่งท้ายและท้ายยื่นยาว: บอกเป็นข้อมูล (น็อตรับแรงดึง)",
   any(k["case"] == "rear" and "x=27" in k["what"] and k["status"] == "info" and k["value"] > 50 for k in _up),
   str([(k["case"], round(k["value"])) for k in _up]))

# --- A16 ฐานรองดั้มพ์เป็นจุด (ไม่บังคับ)
_dp = body.analyze({"kind": "dump", "mounts": {"x": [300, 1200, 2100]}}, detail=False)
_d0 = res["dump"]
ok("ดั้มพ์บนฐานรองเป็นจุด: คานยาวตอนวิ่งรับมากขึ้น (10 → 19 MPa)",
   _row(_dp, "road", "rail")["value"] > 1.5 * _row(_d0, "road", "rail")["value"],
   f'{_row(_d0, "road", "rail")["value"]:.1f} → {_row(_dp, "road", "rail")["value"]:.1f} MPa')
ok("ฐานรอง: แรงที่จุดรองรับชื่อ \"ฐานรอง x=…\" และรวมเท่าน้ำหนักบนโครง",
   abs(sum(x["kg"] for c in _dp["cases"] if c["key"] == "road" for x in c["reactions"]) -
       next(c["total_kg"] for c in _dp["cases"] if c["key"] == "road")) < 0.01
   and all(x["label"].startswith("ฐานรอง x=") for c in _dp["cases"] if c["key"] == "road" for x in c["reactions"]))
_dk6 = body.analyze({"kind": "dump", "mesh": 100, "mounts": {"x": [300, 1200, 2100], "k": 3000}}, detail=False)
_dk0 = body.analyze({"kind": "dump", "mesh": 100, "mounts": {"x": [300, 1200, 2100]}}, detail=False)
ok("สปริงฐานรองทำงานเฉพาะตอนนั่งบนเฟรม: กรณียกดั้มพ์ได้ผลเท่ากันทุกตัวเลข",
   [k["value"] for c in _dk6["cases"] if c["key"] == "lift" for k in c["checks"]]
   == [k["value"] for c in _dk0["cases"] if c["key"] == "lift" for k in c["checks"]])

print("\n[2.12-7] ผลวัดจริง: ใบชั่ง · กรณีทดสอบ · ตารางเทียบ · ปรับเทียบทีละเรื่อง · ของที่ผลิตจริง")
from rrs_cae.fea import measure as ms                          # noqa: E402
from rrs_cae.fea import report as rp                           # noqa: E402
_tb0 = {c["key"]: c for c in res["trailer"]["cases"]}         # tb/fb ถูกใช้ชื่อซ้ำในหัวข้ออื่น
_fixe = {c["key"]: c for c in body.analyze(_FIX, detail=False, bounds=False)["cases"]}["empty"]

# --- B6 ของที่ผลิตจริง: ความหนาที่วัดแทนค่าในแบบ (ทุกท่อนของหน้าตัดประกอบ) คงทิศ @180
ok("ความหนาวัดจริง: แทนความหนาผนังทุกท่อน คงตำแหน่ง/ทิศ",
   sx.with_t("box 100x50x3 + box 75x38x3 ^62.5 >44", 2.7, 4) == "box 100x50x2.7 r4 + box 75x38x2.7 r4 ^62.5 >44"
   and sx.with_t("c 180x70x20x3 @180", 2.9) == "c 180x70x20x2.9 @180")
_ab = body.analyze({"kind": "trailer", "asbuilt": {"members": {"rail": {"t": 2.7}}, "serial": "T-001"}}, detail=False)
ok("ความหนาวัดจริง: โมเดลใช้ค่าวัด แต่แบบที่แสดง/บันทึกยังเป็นค่าในแบบ และมีตารางแบบ → วัดจริง",
   _ab["spec"]["rails"]["sec"].startswith("box 100x50x3") and _ab["asbuilt"][0]["asbuilt"].startswith("box 100x50x2.7")
   and any(a["k"] == "asbuilt" for a in _ab["assumptions"]))
ok("ความหนาวัดจริงบางลง 10 %: เหล็กเบาลง และคานยาวรับความเค้นมากขึ้น",
   _ab["mass"]["steel_kg"] < res["trailer"]["mass"]["steel_kg"]
   and val({c["key"]: c for c in _ab["cases"]}["pallet"], "rail", "stress") > val(_tb0["pallet"], "rail", "stress"))
try:
    body.normalize({"kind": "flat", "asbuilt": {"members": {"wing": {"t": 2}}}})
    ok("ของที่ผลิตจริง: ชิ้นส่วนที่ไม่รู้จักถูกปฏิเสธ", False)
except ValueError as e:
    ok("ของที่ผลิตจริง: ชิ้นส่วนที่ไม่รู้จักถูกปฏิเสธ", "ไม่รู้จักชิ้นส่วน" in str(e))

# --- B2 น้ำหนัก: ค่าประมาณเกิน 95 % = ก้ำกึ่ง · ชั่งจริงแล้วบอกที่มา
_tr = {r["key"]: r for r in res["trailer"]["rules"]}
ok("ยังไม่ชั่ง: ทุกข้อกำหนดน้ำหนักบอกที่มา \"ประมาณ (ยังไม่ชั่ง)\"",
   all(r.get("basis") == "ประมาณ (ยังไม่ชั่ง)" for r in res["trailer"]["rules"]))
ok("ยังไม่ชั่ง: น้ำหนักหางเปล่า 99.3 % ของเกณฑ์ = ก้ำกึ่ง (เดิมผ่าน)", _tr["tare"]["status"] == "marginal"
   and 0.95 < _tr["tare"]["util"] <= 1.0, f'{_tr["tare"]["util"]:.3f}')
_truth = {"kind": "trailer", "extra_kg": 400, "extra_x": 2500}
_q = ms._quick(_truth)
_w = body.calibrate({"kind": "trailer"}, {"total": _q["model_kg"] + 250, "ball": _q["ball"], "date": "2026-12-02"})
near("ใบชั่งสังเคราะห์ (ส่วนเพิ่ม 400 กก. ที่ x=2,500): หาส่วนเพิ่มคืนได้", _w["extra_kg"], 400, 0.5)
near("ใบชั่งสังเคราะห์: หาศูนย์ถ่วงส่วนเพิ่มคืนได้จากแรงกดลูกบอล", _w["extra_x"], 2500, 0.5)
_wr = body.analyze(_w["spec"], detail=False)
ok("ชั่งแล้ว: ข้อกำหนดน้ำหนักบอก \"ชั่งจริง\" พร้อมค่าบนใบชั่ง และมีแถวชั่งจริงในตารางน้ำหนัก",
   all(r.get("basis") == "ชั่งจริง" for r in _wr["rules"]) and abs(_wr["mass"]["weigh"]["total"] - (_q["model_kg"] + 250)) < 0.5
   and abs(_wr["mass"]["expected_scale_kg"] - (_q["model_kg"] + 250)) < 0.5)
ok("ชั่งแล้ว: ปรับเทียบแล้วแสดงข้างค่าที่ขึ้นกับน้ำหนัก", any(c["k"] == "weigh" and c["done"] for c in _wr["calib"])
   and all("ปรับเทียบแล้ว" in r["calib"]["text"] for r in _wr["rules"] if r.get("calib")))
_wlo = body.calibrate({"kind": "trailer"}, {"total": 700, "ball": 60})
ok("ชั่งได้น้อยกว่าเหล็กในโมเดลเกิน 2 %: ไม่ปรับ แจ้งแบบกับของจริงไม่ตรงกัน",
   not _wlo["ok"] and "แบบกับของจริงไม่ตรงกัน" in _wlo["msg"])
_wf = body.calibrate({"kind": "flat"}, {"total": 420})
ok("พื้นเรียบ: ไม่มีแรงกดลูกบอล ปรับเฉพาะน้ำหนักส่วนเพิ่ม", _wf["ok"] and "extra_x" not in _wf["spec"]
   and abs(_wf["total_after"] - 420) < 0.5, f'{_wf["extra_kg"]:.1f} กก.')
_fixw = body.calibrate(_FIX, {"total": _fixe["trailer"]["gross_kg"], "date": "2026-12-02"})   # น้ำหนักหางเปล่ารวมล้อเพลาแล้ว
_fixr = body.analyze(_fixw["spec"], detail=False)
ok("แบบแก้ ชั่งแล้วตรงกับโมเดล: น้ำหนักรวม 96 % กลับเป็นผ่าน (ก้ำกึ่งเฉพาะตอนยังเป็นค่าประมาณ)",
   all(k["status"] == "pass" for k in _fixr["rules"] if not k["key"].startswith("buckle_")), str([(k["key"], k["status"]) for k in _fixr["rules"]]))

# --- B3/B4 กรณีทดสอบและตารางเทียบ: ผลวัดสังเคราะห์จากโมเดล ± ค่าคลาดที่รู้
_MX = {"x": [27, 783, 1675, 2180]}
_LD = [{"kg": 1000, "x": 800, "y": 0, "a": 1200, "b": 1000}, {"kg": 1000, "x": 1900, "y": 0, "a": 1200, "b": 1000}]


def _synth(spec, pts, mode="lin", err=0.0, typ="defl", steps=(100,)):
    rec = {"type": typ, "date": "2026-12-01", "serial_no": "F-001", "support": "rest", "loads": _LD, "steps": list(steps),
           "points": [dict(p, values=[1.0] * (len(steps) if p.get("type", typ) in ("defl", "strain") else 1)) for p in pts]}
    c = ms.compare(spec, rec)
    for p, r in zip(rec["points"], c["rows"]):
        if r["model"] is None:
            continue
        if r.get("steps"):
            p["values"] = [q["model"] * (1 + err) for q in r["steps"]]
        else:
            v = r["model"] if mode == "lin" or r.get("lo") is None else (r["lo"] if mode == "held" else r["hi"])
            p["values"] = [v * (1 + err)]
    return rec


_fs = {"kind": "flat", "mounts": _MX}
_pts = [{"name": "C1", "x": 1220, "y": 0, "member": "cross", "ref": "supports"},
        {"name": "G1", "type": "strain", "x": 1220, "y": 0, "member": "cross", "face": "bottom"},
        {"name": "G2", "type": "strain", "x": 1220, "y": 0, "member": "cross", "face": "top"},
        {"name": "B1", "x": 954, "y": -300, "ref": "bay"}]
_r10 = _synth(_fs, _pts, err=0.10, steps=(50, 100))
_c10 = ms.compare(_fs, _r10)
_rw = {r["name"]: r for r in _c10["rows"]}
# 2.12 ตรวจทาน: แถวที่มีช่วงที่คาด (B1 พื้นยุบมาก) คิดคลาดจากขอบช่วง — คลาดจากค่าเชิงเส้นเก็บแยก (เดิมทุกแถว −9.1 % จากค่าเชิงเส้น)
ok("ตารางเทียบ: ผลวัด = โมเดลเชิงเส้น +10 % → คลาด −9.1 % (จุดที่ไม่มีช่วง และคลาดจากค่าเชิงเส้นของพื้นยุบ) · คาน/เกจผ่านเกณฑ์ ±15 %",
   all(abs((r["err_pct"] if r.get("lo") is None else r["err_lin_pct"]) + 9.09) < 0.1 for r in _c10["rows"])
   and all(_rw[k]["status"] == "pass" for k in ("C1", "G1", "G2"))
   and abs(_rw["B1"]["err_pct"] - (_rw["B1"]["hi"] - _rw["B1"]["measured"]) / _rw["B1"]["measured"] * 100) < 1e-6,
   str([(r["name"], round(r["err_pct"], 2)) for r in _c10["rows"]]))
ok("ตารางเทียบ: ทีละขั้นการวางของ (50/100 %) และโปรแกรมเป็นเชิงเส้นตามน้ำหนัก",
   len(_rw["C1"]["steps"]) == 2 and abs(_rw["C1"]["steps"][0]["model"] * 2 - _rw["C1"]["steps"][1]["model"]) < 1e-6)
ok("ความเครียดคานขวาง: ผิวล่างดึง ผิวบนอัด (ไมโครสเตรน)", _rw["G1"]["model"] > 50 and _rw["G2"]["model"] < 0,
   f'{_rw["G1"]["model"]:.0f} / {_rw["G2"]["model"]:.0f} µε')
ok("พื้นยุบเทียบไม้บรรทัดพาดคานขวาง: แผ่นยุบมาก ตัดสินด้วยช่วงที่คาด — ค่าเชิงเส้น +10 % อยู่นอกช่วง = ไม่ผ่าน (ค่าเชิงเส้นยังแสดง)",
   _rw["B1"]["lo"] is not None and _rw["B1"]["hi"] < _rw["B1"]["model"] and _rw["B1"]["inside"] is False
   and _rw["B1"]["status"] == "fail", f'{_rw["B1"]["lo"]:.1f}–{_rw["B1"]["hi"]:.1f} / {_rw["B1"]["model"]:.1f} มม.')
_rb = ms.compare(_fs, _synth(_fs, _pts[3:], mode="free", err=0.05))["rows"][0]
ok("พื้นยุบ = ค่าบนของช่วง +5 %: ผ่าน (เทียบช่วงที่คาด)", _rb["status"] == "pass", f'{_rb["measured"]:.2f} มม.')
_r25 = _synth(_fs, _pts[:2], err=0.25)
ok("ผลวัด = โมเดล +25 %: ไม่ผ่านเกณฑ์ยอมรับ", ms.compare(_fs, _r25)["status"] == "fail")
_WR = {"type": "weigh_total", "date": "2026-12-01", "points": [{"name": "W", "values": [1000]}, {"name": "B", "type": "weigh_ball", "values": [0]}]}
_W0 = {r["name"]: r["model"] for r in ms.compare({"kind": "trailer"}, _WR)["rows"]}
_WR["points"][0]["values"], _WR["points"][1]["values"] = [round(_W0["W"] * 1.015, 1)], [round(_W0["B"] + 12, 1)]
_W = ms.compare({"kind": "trailer"}, _WR)
_Ww = {r["name"]: r for r in _W["rows"]}
ok("ชั่งหางลาก: น้ำหนักรวมคลาด 1.5 % ผ่าน (±2 %) · ลูกบอลคลาด 12 กก. ไม่ผ่าน (±10 กก.)",
   _Ww["W"]["status"] == "pass" and _Ww["B"]["status"] == "fail", f'{_Ww["W"]["err_pct"]:.2f} % · ลูกบอลโปรแกรม {_Ww["B"]["model"]:.1f} วัด {_Ww["B"]["measured"]:.1f} กก.')
try:
    ms.clean({"type": "defl", "date": "2026-12-01", "points": [{"name": "X", "x": 9000, "y": 0, "values": [1]}]}, _fs)
    ok("ผลวัด: ตำแหน่งนอกตัวรถถูกปฏิเสธเป็นภาษาไทย", False)
except ValueError as e:
    ok("ผลวัด: ตำแหน่งนอกตัวรถถูกปฏิเสธเป็นภาษาไทย", "นอกตัวรถ" in str(e))

# --- B5 ปรับเทียบทีละเรื่อง หาค่าที่ใส่ไว้คืน · เกินช่วง = ไม่ปรับ
_pm = [{"name": f"M{i}", "x": x, "y": y, "ref": "mount"} for i, (x, y) in enumerate([(27, -590), (783, -590), (1675, 590), (2180, 590)])]
_rk = _synth({"kind": "flat", "mounts": dict(_MX, k=12000)}, _pm)
_ck = ms.calibrate(_fs, _rk, "mounts_k", mid=7)
near("ความแข็งจุดยึด: เริ่มจากยึดแน่น หาค่า 12,000 นิวตัน/มม. คืนจากไดอัลเกจที่จุดยึด", _ck["spec"]["mounts"]["k"], 12000, 1.0)
ok("ปรับเทียบแล้ว: เก็บที่มา (เลขที่ผลวัด วันที่ หมายเลขคัน)", _ck["spec"]["calib"]["mounts_k"]["no"] == "RRS-M-0007"
   and _ck["spec"]["calib"]["mounts_k"]["serial"] == "F-001")
_pb = [{"name": "B1", "x": 954, "y": -300, "ref": "bay"}, {"name": "B2", "x": 1580, "y": 300, "ref": "bay"}]
_ci = {md: ms.calibrate(_fs, _synth(_fs, _pb, mode=md, err=0.05), "inplane", mid=8) for md in ("held", "free")}
ok("ขอบแผ่นพื้น: ผลวัดตามแบบยึดแน่น/เลื่อนได้ (+5 %) เลือกถูกทั้งสองแบบ",
   _ci["held"]["spec"]["floor"]["inplane"] == "held" and _ci["free"]["spec"]["floor"]["inplane"] == "free",
   str({k: v.get("candidates") for k, v in _ci.items()}))
_cx = ms.calibrate(_fs, _synth(_fs, _pb, mode="free", err=1.0), "inplane", mid=8)
ok("ขอบแผ่นพื้น: ยุบมากกว่าช่วงที่คาด 2 เท่า = ไม่ปรับ แจ้งแบบกับของจริงไม่ตรงกัน",
   not _cx["ok"] and "แบบกับของจริงไม่ตรงกัน" in _cx["msg"] and "spec" not in _cx)
_cw = ms.calibrate(_fs, _synth({"kind": "flat", "mounts": _MX, "floor": {"weld": "none"}}, _pts[:3], err=0.03), "weld", mid=9)
ok("การเชื่อมแผ่นพื้น: ผลวัดจากแผ่นไม่เชื่อม → เลือก \"ไม่เชื่อม\"", _cw["ok"] and _cw["spec"]["floor"]["weld"] == "none",
   str(_cw.get("candidates")))
_ra = {"type": "accel", "date": "2026-12-01", "points": [{"name": "A", "values": [0.85]}]}
_cd = ms.calibrate(_fs, _ra, "df", mid=10)
ok("ตัวคูณแรงกระแทกจากความเร่ง 99 % = 0.85 g → 1.85 (ค่าตั้งต้นไม่เปลี่ยน)", _cd["ok"] and _cd["spec"]["df"] == 1.85
   and body.normalize({"kind": "flat"})["df"] == res["flat"]["spec"]["df"])
ok("ความเร่ง 2.5 g → ตัวคูณ 3.5 นอกช่วง 1–3: ไม่ปรับ",
   not ms.calibrate(_fs, dict(_ra, points=[{"name": "A", "values": [2.5]}]), "df")["ok"])
_rt = {"type": "thickness", "date": "2026-12-01", "serial_no": "F-002",
       "points": [{"name": "T1", "member": "cross", "values": [1.4, 1.45, 1.42]}, {"name": "T2", "member": "floor", "values": [1.1]},
                  {"name": "T3", "member": "rail", "values": [9.0]}]}
_ct = ms.calibrate(_fs, _rt, "thickness", mid=11)
ok("ความหนาวัดจริง (แบบ 1.5/1.2 มม.): เฉลี่ยหลายจุดแล้วเก็บเป็นของที่ผลิตจริง + หมายเลขคัน · ต่างจากแบบเกินครึ่งไม่ใช้",
   _ct["ok"] and _ct["spec"]["asbuilt"]["members"]["cross"]["t"] == 1.42 and _ct["spec"]["asbuilt"]["members"]["floor"]["t"] == 1.1
   and "rail" not in _ct["spec"]["asbuilt"]["members"] and _ct["spec"]["asbuilt"]["serial"] == "F-002"
   and any("ไม่ใช้" in w for w in _ct["warn"]), str(_ct.get("warn") or _ct.get("msg")))
_ctr = body.analyze(_ct["spec"], detail=False, bounds=False)
ok("ความหนาวัดจริงเข้าโมเดลอัตโนมัติ: ค่าที่ขึ้นกับความหนาบอก \"ปรับเทียบแล้ว: ความหนาวัดจริง\"",
   any("ความหนาวัดจริง" in (k.get("calib") or {}).get("text", "") for c in _ctr["cases"] for k in c["checks"]))

# --- รายงาน: ตราเทียบกับการวัดจริง และตารางผลวัด
_c10.update(no="RRS-M-0003", date="2026-12-01", serial_no="F-001", type_label="ระยะยุบ (ไดอัลเกจ)")
_html = rp.html(_ctr, {"rev": 1, "latest": 1, "report_no": "T-1", "date": "2026-12-02", "measures": [_c10]})
ok("รายงาน: มีตรา \"ตรวจเทียบกับการวัดจริง เลขที่ … วันที่ …\" และตารางผลวัด",
   "ตรวจเทียบกับการวัดจริง เลขที่ RRS-M-0003" in _html and "ผลวัดจริงเทียบกับโมเดล" in _html and "ปรับเทียบ" in _html)

# ------------------------------------------------------------------ 2.12 แก้จากการตรวจทาน
print("\n[2.12-ตรวจทาน] ค่าที่วัดได้จริง: Strain gauge แผ่นพื้น กระบอกหลายตัว เกจบนหน้าตัดไม่สมมาตร ช่องแผ่นข้างเคียง")
import json as _js                                                # noqa: E402
_FX = body.defaults("flat")
_XC, _YC = (1220 + 1939) / 2, 937 / 2
_LDU = [{"kg": 2000, "x": 1335, "y": 0, "a": 2670, "b": 1874}]


def _rec(points, support="rest", loads=None, typ="strain"):
    return {"type": typ, "date": "2026-12-01", "support": support, "loads": loads or _LDU, "steps": [100], "points": points}


# (1) Strain gauge กลางช่องแผ่นพื้นที่ยุบมาก: เดิม = ความเครียดเชิงเส้น × สัดส่วนความเค้นสูงสุด (ผิวบนตามขวางผิดเครื่องหมาย)
# CalculiX S8R NLGEOM ช่องเดี่ยว 719 × 937 หนา 1.2 q = 0.00392 MPa: ผิวบน εx −69…+58 εy +50…+110 ผิวล่าง εx +80…+166 µε
_sg = ms.compare(_FX, _rec([
    {"name": "GxT", "member": "floor", "x": _XC, "y": _YC, "face": "top", "dir": 0, "values": [10]},
    {"name": "GyT", "member": "floor", "x": _XC, "y": _YC, "face": "top", "dir": 90, "values": [80]},
    {"name": "GxB", "member": "floor", "x": _XC, "y": _YC, "face": "bottom", "dir": 0, "values": [120]},
    {"name": "Gq", "member": "floor", "x": 1300, "y": 100, "face": "top", "dir": 0, "values": [10]}]))
_sgr = {r["name"]: r for r in _sg["rows"]}
ok("Strain gauge กลางช่องแผ่นยุบมาก: ผิวบนตามขวางเป็นบวก (แรงดึงในแผ่น) ทั้งช่วง — เดิม −215…−133 µε",
   _sgr["GyT"]["lo"] > 20 and _sgr["GyT"]["hi"] < 160, f'{_sgr["GyT"]["lo"]:.0f}…{_sgr["GyT"]["hi"]:.0f} µε')
ok("Strain gauge กลางช่อง: ผิวบนตามยาวคร่อมศูนย์ ผิวล่างตามยาว 50–200 µε (เดิม −448…−276 และ +276…+450)",
   _sgr["GxT"]["lo"] < 0 < _sgr["GxT"]["hi"] and 50 < _sgr["GxB"]["lo"] < _sgr["GxB"]["hi"] < 200,
   f'บน {_sgr["GxT"]["lo"]:.0f}…{_sgr["GxT"]["hi"]:.0f} · ล่าง {_sgr["GxB"]["lo"]:.0f}…{_sgr["GxB"]["hi"]:.0f} µε')
ok("Strain gauge กลางช่อง: ค่าที่ CalculiX ได้ (ล่าง 120 µε) ผ่านเกณฑ์ · คลาดคิดจากช่วง (0 %) ค่าเชิงเส้นเก็บแยก",
   _sgr["GxB"]["status"] == "pass" and _sgr["GxB"]["err_pct"] == 0.0 and _sgr["GxB"]["err_lin_pct"] > 300)
ok("Strain gauge ห่างกลางช่องแผ่นที่ยุบมาก: ไม่ตัดสิน (ข้อมูล) พร้อมเหตุผล", _sgr["Gq"]["status"] == "info"
   and "กลางช่อง" in _sgr["Gq"].get("note", ""))
try:
    _js.dumps(_sg)
    ok("ผลเทียบที่มี Strain gauge แผ่นพื้นบันทึกเป็น JSON ได้ (เดิม np.bool_ ทำให้ API ตอบ 400)", True)
except TypeError as _e:
    ok("ผลเทียบที่มี Strain gauge แผ่นพื้นบันทึกเป็น JSON ได้ (เดิม np.bool_ ทำให้ API ตอบ 400)", False, str(_e))
if ccx:
    _A, _BA, _T, _Q = 719.0, 937 / 719, 1.2, 0.00392
    _xl = _Q * _A ** 4 / (plate_nl.BAY_E * _T ** 4) / plate_nl.k1(_BA)
    _kk = _T * _T / _A / _A * 1e6
    for _md in plate_nl.MODES:
        with tempfile.TemporaryDirectory() as _d:
            Path(_d, "b.inp").write_text(plate_nl.bay_inp(_A, _BA, _T, 12, _md, [_Q]))
            subprocess.run([ccx, "b"], cwd=_d, capture_output=True, timeout=300,
                           env=calculix.run_env({**__import__("os").environ, "OMP_NUM_THREADS": "2"}))   # 2.75: ตัวแก้สมการเธรดเดียว
            _w, _top, _bot = plate_nl.bay_centre(Path(_d, "b.dat").read_text(), 12, _BA)[-1]
        _ms_, _ml_, _bs_, _bl_ = plate_nl.centre_strain(_xl, _BA, _md)
        _tab = [(_ms_ - _bs_) * _kk, (_ml_ - _bl_) * _kk, (_ms_ + _bs_) * _kk, (_ml_ + _bl_) * _kk]
        _cx = [v * 1e6 for v in (*_top, *_bot)]
        ok(f"[10] ตารางความเครียดกลางช่อง ({plate_nl.MODE_LABEL[_md]}) ตรง CalculiX NLGEOM ช่อง 719×937×1.2 (ไม่เกิน 10 µε หรือ 10 %)",
           all(abs(a - b) <= max(10.0, 0.10 * abs(b)) for a, b in zip(_tab, _cx)),
           f'ตาราง {[round(v) for v in _tab]} · ccx {[round(v) for v in _cx]} µε')

# (2) แรงดันกระบอก: กระบอกสองตัวต่อท่อเดียวกัน = แรงดันครึ่งหนึ่ง (เดิมคิดเหมือนกระบอกเดียว 2 เท่าของจริง)
_cyl = {}
for _cy in ([0], [-300, 300]):
    _sd = dict(body.defaults("dump"), mesh=50)
    _sd["lift"] = dict(_sd["lift"], cyl_y=_cy)
    _cyl[len(_cy)] = ms.compare(_sd, _rec([{"name": "P", "type": "cyl_pressure", "bore": 80, "values": [40]}], support="lift",
                                           loads=[{"kg": 1800, "x": 1200, "y": 0, "a": 2400, "b": 1750}], typ="cyl_pressure"))["rows"][0]["model"]
near("แรงดันกระบอกยก: กระบอก 2 ตัว = ครึ่งหนึ่งของกระบอกเดียว (แรงยกรวมเท่ากัน)", _cyl[2], _cyl[1] / 2, 1.0)

# (3) Strain gauge บนคานยาวเหล็กฉาก (Iyz ≠ 0): ค่าขึ้นกับตำแหน่งเกจตามขวางบนผิว (สูตรดัดไม่สมมาตรเต็ม)
_rg = {y: ms.compare(_FX, _rec([{"name": "R", "member": "rail", "x": 2300, "y": y, "face": "bottom", "values": [10]}]))["rows"][0]
       for y in (-620, -590, -520)}
ok("เกจคานยาวเหล็กฉาก: ค่าต่างกันตามตำแหน่ง y บนผิวล่าง และบอกช่วงค่าตลอดความกว้างผิว",
   abs(_rg[-620]["model"] - _rg[-520]["model"]) > 10 and _rg[-590].get("face_range")
   and min(_rg[-590]["face_range"]) - 1e-6 <= _rg[-620]["model"] <= max(_rg[-590]["face_range"]) + 1e-6
   and "y =" in _rg[-590].get("note", ""), str({k: round(v["model"], 1) for k, v in _rg.items()}))

# (4) ช่องแผ่นข้างเคียง: จุดบนแนวคานขวางใช้ตัวคูณเฉลี่ยถ่วง x ของสองช่อง (เดิมค่ามากสุดของสองช่อง → ไม่ปรับเลย)
_mf, _mtf = body.build(_FX)
_rf = solve(_mf)["rear"]
_Xf = _mf.coords
_fnl = body._floor_nl(_mtf, _rf["u"][_mtf["N"], 2], 1.0, None, nn=len(_Xf))
_nd = int((((_Xf[:, 0] - 1220) ** 2 + (_Xf[:, 1] - 450) ** 2 + _Xf[:, 2] ** 2)).argmin())
ok("พื้นเรียบ ของอยู่ครึ่งท้าย: จุด (1220, 450) บนแนวคานขวาง ตัวคูณตามช่องที่ยุบมาก (ราว 0.4 ไม่ใช่ 1.0)",
   0.3 < _fnl["S"]["judged"][_nd] < 0.45 and abs(_fnl["S"]["free"][_nd] - _fnl["S"]["judged"][_nd]) < 1e-9,
   f'{_fnl["S"]["judged"][_nd]:.3f}')

# (5) ระยะยุบสูงสุด: ช่วงที่คาดว่าจะวัดได้ ณ จุดเดียวกัน (เดิมแสดงเฉพาะค่าบน)
_fr = body.analyze(_FX, detail=False, bounds=False)
_st = next(c for c in _fr["cases"] if c["key"] == "static")
ok("ระยะยุบสูงสุด: มีช่วง [ยึดแน่น, เลื่อนได้] ที่จุดเดียวกัน ค่าบน = ค่าที่ใช้ตัดสิน",
   _st.get("max_dz_range") and min(_st["max_dz_range"]) < 0.8 * _st["max_dz"] and abs(max(_st["max_dz_range"]) - _st["max_dz"]) < 1e-6,
   str(_st.get("max_dz_range")))
ok("ผลมีเลขรุ่นโปรแกรม (รายงานของผลรุ่นเก่ารู้ได้)", _fr.get("program_version") == __import__("rrs_cae").__version__ and bool(_fr.get("program_version")))
_rh = rp.html(_fr, {"rev": 1, "latest": 1})
ok("รายงาน 2.12: ข้อจำกัดไม่บอกว่ามุมฉาก/จุดรองรับแข็งเกร็งแล้ว และบอกรัศมีมุมกับจุดรองรับที่ใช้จริง",
   "มุมฉากไม่มีรัศมีพับ" not in _rh and "รัศมีมุม" in _rh and "จุดรองรับ:" in _rh and "รุ่นก่อน 2.12" not in _rh)
_old = dict(_fr)
_old.pop("program_version")
_rho = rp.html(_old, {"rev": 1, "latest": 1})
ok("รายงานของผลที่บันทึกก่อน 2.12: มีแถบเตือนให้วิเคราะห์ใหม่ และข้อจำกัดตามวิธีเดิม",
   "ผลนี้คำนวณด้วยโปรแกรมรุ่นก่อน 2.12" in _rho and "วิธีของโปรแกรมรุ่นก่อน 2.12" in _rho)

# (6) ขอบแผ่นพื้นอยู่ระหว่างยึดแน่นกับเลื่อนได้: ตรงกับตารางเทียบ (อยู่ในช่วง) — เดิมปฏิเสธว่าแบบกับของจริงไม่ตรงกัน
_ri = _rec([{"name": "S", "type": "defl", "ref": "bay", "x": _XC, "y": _YC, "values": [6.0]}], typ="defl")
_rci = ms.compare(_FX, _ri)["rows"][0]
_cpi = ms.calibrate(_FX, _ri, "inplane")
ok("พื้นยุบ 6 มม. อยู่กลางช่วงที่คาด: ตารางเทียบผ่าน และปรับเทียบรับว่าขอบยึดบางส่วน (ไม่ใช่แบบไม่ตรงของจริง)",
   _rci["inside"] is True and _rci["status"] == "pass" and _cpi["ok"] and _cpi.get("partial")
   and "inplane" not in _cpi["spec"]["floor"], f'{_rci["lo"]:.2f}–{_rci["hi"]:.2f} มม. · {_cpi.get("value") or _cpi.get("msg")}')

# (7) ชั่งได้เท่าเกณฑ์พอดี: ไม่ตัดสินไม่ผ่านจากเศษทศนิยม (เดิม 1300.04 กก. "ไม่ผ่าน 101 %")
_wl = ms.weigh_calibrate({"kind": "trailer"}, {"total": 1300, "date": "2026-12-01"})
_wlr = {r["key"]: r for r in body.analyze(_wl["spec"], detail=False, bounds=False)["rules"]}
ok("ชั่งหางเปล่าได้ 1,300 กก. = เกณฑ์ 1,300 กก.: น้ำหนักหางเปล่าผ่าน", _wlr["tare"]["status"] == "pass"
   and abs(_wlr["tare"]["value"] - 1300) < 0.01, f'{_wlr["tare"]["value"]:.3f} กก. {_wlr["tare"]["status"]}')

# (8) กระบะดั้มพ์ที่บันทึกด้วย Mesh 50 (ทุกแบบจากรุ่น 2.11): ความเค้นแผ่นพื้นตอนยกต่ำกว่าจริงราว 29 % ต้องเตือน
_dm = body.analyze({"kind": "dump", "floor": {"t": 2.0}, "payload_kg": 2500, "mesh": 50}, detail=False, bounds=False)
ok("ดั้มพ์ พื้น 2 มม. บรรทุก 2,500 กก. Mesh 50: มีคำเตือน Mesh แผ่นพื้น (ให้คำนวณซ้ำที่ 35)",
   "floor_mesh_note" in _dm and "35" in _dm["floor_mesh_note"])

# (9) ผลวัดผิดรูป: ข้อความไทย ไม่ล่ม · วันที่เก็บรูปแบบเดียว
try:
    ms.clean("abc", _FX)
    ok("ผลวัดที่ไม่ใช่ชุดข้อมูล: แจ้งเป็นภาษาไทย", False)
except ValueError as _e:
    ok("ผลวัดที่ไม่ใช่ชุดข้อมูล: แจ้งเป็นภาษาไทย", "ผลวัด" in str(_e))
ok("วันที่ 20261201 เก็บเป็น 2026-12-01", ms.clean({"date": 20261201, "type": "weigh_total",
                                                   "points": [{"name": "W", "values": [400]}]}, _FX)["date"] == "2026-12-01")

# ------------------------------------------------------------------ 2.12 แก้จากการตรวจรับ (ขั้น 10)
print("\n[2.12-ตรวจรับ] ใบชั่ง การเชื่อม ตัวเลขมีจุลภาค ไดอัลเกจตั้งศูนย์ตอนเปล่า เกจบนคาน แบบรุ่นก่อน")
# (1) ใบชั่ง: ลูกบอล "ก่อนปรับ" ต้องมาจากแบบปัจจุบันชุดเดียวกับน้ำหนักรวม "ก่อนปรับ" (เดิมคิดจากโมเดลที่ไม่มีส่วนเพิ่ม)
_wb = ms.weigh_calibrate({"kind": "trailer"}, {"total": 1350, "ball": 60})
ok("ใบชั่งหางลาก: ลูกบอลก่อนปรับ = ค่าของแบบปัจจุบัน (−35.4 กก. เท่าตารางเทียบ) น้ำหนักรวมก่อนปรับ 1,290.5 กก.",
   abs(_wb["ball_before"] - _W0["B"]) < 0.06 and abs(_wb["ball_before"] + 35.4) < 0.06 and abs(_wb["total_before"] - 1290.5) < 0.06,
   f'{_wb["ball_before"]} / {_W0["B"]:.2f} กก. · {_wb["total_before"]} กก.')
ok("ตารางเทียบ: คลาดของลูกบอลเป็นกก. (โปรแกรม − วัดได้) ไม่ใช่ %", _Ww["B"]["err_in_unit"] is True
   and abs(_Ww["B"]["err_abs"] - (_Ww["B"]["model"] - _Ww["B"]["measured"])) < 1e-9 and _Ww["W"]["err_in_unit"] is False,
   f'{_Ww["B"]["err_abs"]:.1f} กก.')
# (2) การเชื่อม: ผลวัดที่เข้าเกณฑ์ได้หลายแบบ = แยกไม่ได้ (ไม่เปลี่ยนค่า) · จุดที่การเชื่อมไม่มีผลไม่เสนอปรับ
_cwc = ms.calibrate(_fs, _synth(_fs, _pts[:3], err=0.03), "weld", mid=9)
ok("การเชื่อมแผ่นพื้น: ผลวัดจากแผ่นเชื่อมตลอดแนว (เข้าเกณฑ์ได้หลายแบบ) → \"แยกไม่ได้\" ไม่เปลี่ยนค่า",
   not _cwc["ok"] and _cwc.get("tie") and "แยกไม่ได้" in _cwc["msg"] and "spec" not in _cwc, _cwc.get("msg", "")[:80])
ok("ผลวัดท้ายตกเทียบเส้นหัวลาก–เพลา/เทียบพื้น: ไม่เสนอปรับเทียบการเชื่อม",
   "weld" not in ms.params_for({"kind": "trailer"}, {"points": [{"type": "level", "ref": "tow_line", "x": 5700, "y": 0},
                                                                 {"type": "defl", "ref": "ground", "x": 3000, "y": 0}]}))
# (3) ตัวเลขที่คัดลอกจากตารางผล (มีจุลภาคหลักพัน) กรอกได้ · ข้อความผิดมีช่องว่างหลังชื่อช่อง
_cc = ms.clean({"type": "defl", "date": "2026-12-01", "points": [{"name": "X", "x": "1,594", "y": "-450", "values": ["4.5"]}]}, _FX)
ok("ผลวัด: x = '1,594' รับได้ = 1594", _cc["points"][0]["x"] == 1594 and _cc["points"][0]["y"] == -450)
try:
    ms.clean({"type": "defl", "date": "2026-12-01", "points": [{"name": "X", "x": "abc", "y": 0, "values": [1]}]}, _FX)
    ok("ผลวัด: x ผิดบอกชื่อช่อง", False)
except ValueError as _e:
    ok("ผลวัด: x ผิดบอกชื่อช่อง (\"x ต้องเป็นตัวเลข\")", "x ต้องเป็นตัวเลข" in str(_e), str(_e))
# (4) ไดอัลเกจตั้งศูนย์ตอนเปล่า: ค่าบนจอ = ค่าโปรแกรมในตารางเทียบ (เฉพาะน้ำหนักบรรทุก)
_nf = body.normalize(_FX)
_cg = ms.compare(_FX, {"type": "defl", "date": "2026-12-01", "support": "rest", "steps": [100],
                       "loads": [{"kg": _nf["payload_kg"], "x": _nf["L"] / 2, "y": 0, "a": _nf["L"], "b": _nf["W"]}],
                       "points": [{"name": "D", "x": _st["max_dz_at"][0], "y": _st["max_dz_at"][1], "ref": "ground", "values": [5]}]})["rows"][0]
ok("พื้นเรียบ จอดนิ่ง: แถวไดอัลเกจ (ไม่รวมน้ำหนักตัวรถ) = ช่วงในตารางเทียบ · น้อยกว่าระยะยุบรวมน้ำหนักตัวรถ",
   abs(_st["max_dz_live_range"][0] - _cg["lo"]) < 0.01 and abs(_st["max_dz_live_range"][1] - _cg["hi"]) < 0.01
   and _st["max_dz_live"] < _st["max_dz"], f'{_st["max_dz_live_range"]} / {_cg["lo"]:.2f}–{_cg["hi"]:.2f} มม.')
_tu = next(c for c in res["trailer"]["cases"] if c["key"] == "uniform")
_nt = body.normalize({"kind": "trailer"})
_ct = {r["name"]: r for r in ms.compare({"kind": "trailer"}, {
    "type": "defl", "date": "2026-12-01", "support": "tow", "steps": [100],
    "loads": [{"kg": _nt["payload_kg"], "x": _nt["L"] / 2, "y": 0, "a": _nt["L"], "b": _nt["W"]}],
    "points": [{"name": "D", "x": _tu["max_dz_at"][0], "y": _tu["max_dz_at"][1], "ref": "ground", "values": [40]},
               {"name": "T", "type": "level", "x": _nt["L"], "y": 0, "ref": "tow_line", "values": [40]}]})["rows"]}
ok("หางลาก บรรทุกเต็ม: ไดอัลเกจ = ตารางเทียบ (ราว 42 มม.) · กล้องระดับท้ายตก = ตารางเทียบ (ราว 44 มม. ค่าในตาราง 57.3 รวมน้ำหนักหาง)",
   abs(_tu["max_dz_live"] - _ct["D"]["model"]) < 0.01 and abs(_tu["trailer"]["tail_drop_live"] - _ct["T"]["model"]) < 0.01
   and 40 < _tu["max_dz_live"] < 45 and 42 < _tu["trailer"]["tail_drop_live"] < 46 < _tu["trailer"]["tail_drop"],
   f'{_tu["max_dz_live"]:.2f}/{_ct["D"]["model"]:.2f} · {_tu["trailer"]["tail_drop_live"]:.2f}/{_ct["T"]["model"]:.2f} มม.')
ok("หางลาก ท้ายตก: บอกว่ากล้องระดับกลางท้ายพื้นควรอ่านได้เท่าไร",
   any(k.get("key") == "tail_drop" and "กล้องระดับ" in (k.get("sub") or "") for k in _tu["checks"]))
# (5) Strain gauge บนคาน: แนวที่ใช้บอกตำแหน่งข้ามผิว (คานขวาง = x) · ทิศเกจไม่ตามแนวคาน = ข้อมูล
_gx = ms.compare(_FX, _rec([{"name": "G", "member": "cross", "x": 1220, "y": 300, "face": "bottom", "values": [10]},
                            {"name": "R90", "member": "rail", "x": 2300, "y": -590, "face": "bottom", "dir": 90, "values": [10]},
                            {"name": "R5", "member": "rail", "x": 2300, "y": -590, "face": "bottom", "dir": 5, "values": [10]},
                            {"name": "C0", "member": "cross", "x": 1220, "y": 0, "face": "bottom", "dir": 0, "values": [10]},
                            {"name": "C0s", "member": "cross", "x": 1220, "y": 0, "face": "bottom", "dir": "0", "values": [10]},
                            {"name": "Cb", "member": "cross", "x": 1220, "y": 0, "face": "bottom", "dir": "", "values": [10]}]))
_gr = {r["name"]: r for r in _gx["rows"]}
ok("เกจคานขวางหน้าตัดไม่สมมาตร: ข้อความบอกให้กรอก x (ผิวกว้างตามแนว x) ไม่ใช่ y",
   "กรอก x ของเกจ" in _gr["G"].get("note", "") and "กรอก y" not in _gr["G"].get("note", ""), _gr["G"].get("note", "")[:90])
ok("เกจคานยาวติดขวางแนวคาน (90°): ไม่ตัดสิน (ข้อมูล) · 5° ยังตัดสิน",
   _gr["R90"]["status"] == "info" and _gr["R90"]["err_pct"] is None and "ไม่ตรงแนว" in _gr["R90"]["note"]
   and _gr["R5"]["status"] != "info")
ok("เกจคานขวางกรอกทิศ 0° (ตามแนวยาวรถ = ขวางคาน): ไม่ตัดสิน · เว้นว่าง = ตามแนวคาน ยังตัดสิน",
   _gr["C0"]["status"] == "info" and _gr["C0s"]["status"] == "info" and "ไม่ตรงแนว" in _gr["C0"]["note"]
   and _gr["Cb"]["status"] != "info", str([_gr[k]["status"] for k in ("C0", "C0s", "Cb")]))
# (6) ปรับเทียบขอบแผ่นพื้น: บอกแบบก่อน/หลัง
ok("ปรับเทียบขอบแผ่นพื้น: ก่อน/หลังบอกแบบขอบ", _ci["free"]["before"].get("mode") and _ci["free"]["after"].get("mode") == "free",
   f'{_ci["free"]["before"]} → {_ci["free"]["after"]}')
# (7) แบบรุ่นก่อน: ดั้มพ์ค่าตัวอย่างที่บันทึกจาก 2.11 ติดรายการค่าตัวอย่าง · ค่าตัวอย่างตรงกับปุ่ม "กระบะดั้มพ์"
_dd = body.defaults("dump")
ok("ค่าตัวอย่างดั้มพ์ใน specver ตรงกับค่าตั้งต้นของปุ่ม \"กระบะดั้มพ์\"", specver.is_dump_example(_dd)
   and specver.is_dump_example(body.normalize({"kind": "dump"})))
_dmig = specver.migrate_saved({"kind": "dump", "mesh": 50})
_dedit = specver.migrate_saved({"kind": "dump", "mesh": 50, "L": 3000})
ok("ดั้มพ์ค่าตัวอย่างที่บันทึกก่อน 2.12: มีรายการค่าตัวอย่าง (แถบแดง) · ที่แก้ขนาดแล้วไม่ติด",
   sum(a.get("k") == "example" for a in _dmig.get("assumed", [])) == len(specver.EXAMPLE_ASSUMED["dump"])
   and body.is_example(_dmig)
   and not any(a.get("k") == "example" for a in _dedit.get("assumed", [])))

# (8) แบบที่นำเข้า STEP ด้วย 2.11: ลายเซ็นรูปทรงที่เก็บไว้ (คิดด้วย 2.11 จาก git 462a76d) ไม่ถือว่าแบบถูกแก้หลังนำเข้า
from rrs_cae import service as _sv   # noqa: E402
_S211 = {"flat": "a555dac646a3", "trailer": "f002d020a7e3", "dump": "bd09fb23f49e"}
_sgm = {k: specver.migrate_saved({"kind": k}) for k in _S211}
ok("แบบนำเข้า STEP จาก 2.11 (ทุกชนิด): ไม่ขึ้น \"แบบเปลี่ยนหลังนำเข้า\" หลังเปิดด้วย 2.12 (ภาพจาก ZW3D ยังแสดง)",
   all(not _sv.cad_changed(_sgm[k], v) for k, v in _S211.items()), str({k: _sv.cad_sig(_sgm[k], legacy=True) for k in _S211}))
ok("แบบนำเข้าจาก 2.11 ที่แก้การเชื่อมแผ่นพื้นแล้ว: ขึ้นว่าแบบเปลี่ยน",
   all(_sv.cad_changed({**_sgm[k], "floor": {**(_sgm[k].get("floor") or {}), "weld": "none"}}, v) for k, v in _S211.items()))
ok("ผลที่บันทึกก่อน 2.12 = วิธีเดิม (ป้ายในรายการแบบ ประวัติ ตารางเทียบ) · 2.12 ไม่ใช่",
   _sv.fea_old_method({"status": "pass"}) and _sv.fea_old_method({"program_version": "2.11"})
   and not _sv.fea_old_method({"program_version": "2.12"}) and not _sv.fea_old_method(None))
# (9) ขั้นตอนวัดของจริงมากับโปรแกรม: สำเนาใน web ตรงกับ docs และแปลงเป็นหน้า HTML ได้
from rrs_cae import mdpage as _mdp   # noqa: E402
_mdd = Path(__file__).resolve().parents[2] / "docs" / "MEASURE_TH.md"
_mdw = Path(__file__).resolve().parents[1] / "web" / "measure_th.md"
ok("web/measure_th.md (ที่ติดไปกับไฟล์โปรแกรม) ตรงกับ docs/MEASURE_TH.md ทุกตัวอักษร",
   _mdw.read_bytes() == _mdd.read_bytes() if _mdd.exists() else _mdw.exists())
_mh = _mdp.page(_mdw.read_text(encoding="utf-8"), "ขั้นตอนวัด", "2.12")
ok("หน้าขั้นตอนวัด: มีหัวข้อ ตาราง และไม่มีลิงก์ไปไฟล์ .md ที่ไม่ได้ติดไปกับโปรแกรม",
   _mh.count("<h2>") >= 3 and "<table>" in _mh and ".md\"" not in _mh and _mh.count("<ul>") + _mh.count("<ol") ==
   _mh.count("</ul>") + _mh.count("</ol>"))
# 2.13: รายการเลขที่ต่อหลังย่อหน้าตัวหนาหรือตาราง (ข้อ 3ก) เริ่มที่เลขที่เขียน ไม่กลับไปเริ่ม 1
_mo = _mdp.to_html("1. ก\n\n**หัว**\n\n3. ข\n4. ค\n")
ok("หน้าขั้นตอนวัด: รายการเลขที่ต่อหลังหัวข้อย่อยเริ่มที่เลขเดิม (3. → start=3)",
   '<ol start="3">' in _mo and _mo.count("<ol") == _mo.count("</ol>") == 2, _mo)
ok("ขั้นตอนวัด 2.13: มีข้อ 3ก วัดท้ายตกหางลากตู้ทึบ และหัวข้อถ่ายรูปประกอบผลวัด",
   "ข้อ 3ก" in _mh and "ผนังตู้หางลาก (ความแข็งแผ่นผนัง จากท้ายตกที่วัด)" in _mh and "ถ่ายรูปประกอบผลวัด" in _mh and "<sub>" not in _mh)

# ------------------------------------------------------------------ 2.13 ขั้น 2: ผนังตู้หางลากเป็นโครงสร้าง
print("\n[2.13-2] ผนังตู้หางลาก: เสา + ขอบบน + แผ่นผนัง · ขอบเขต · ไม่นับน้ำหนักซ้ำ · ปรับเทียบจากท้ายตกที่วัด")


def _bxv(o, case, part="rail", key="beam"):
    c = next(c_ for c_ in o["cases"] if c_["key"] == case)
    if key == "tail_drop":
        return c["trailer"]["tail_drop"]
    return max(k["value"] for k in c["checks"] if k["part"] == part and k["key"] == key)


# (1) หางลากตั้งต้นไม่มีตู้: ค่าเท่ารุ่น 2.12 (ไม่มีผนังตู้ ไม่มีช่วง)
_T0 = body.analyze({"kind": "trailer"}, detail=False)
# 2.73: คานแม่ประกอบ (กล่องประกบข้าง) ซ้าย–ขวาเป็นภาพสะท้อนกัน — เดิมชิ้นประกบอยู่ฝั่งเดียวกันทั้งสองราง
#   โมเดลจึงแอ่นซ้าย–ขวาต่างกัน 1.7 มม. ใต้น้ำหนักสมมาตร · ค่าของรุ่น 2.12–2.72: 52.87 มม. / 434.8 MPa
near("หางลากไม่มีตู้: ท้ายตก (พาเลท) ค่าตรึงของโมเดลไม่มีตู้ (มม.)", _bxv(_T0, "pallet", key="tail_drop"), 52.966, 0.05)
near("หางลากไม่มีตู้: ความเค้นคานยาว (วิ่ง) ค่าตรึงของโมเดลไม่มีตู้ (MPa)", _bxv(_T0, "road"), 432.65, 0.05)
ok("หางลากไม่มีตู้: ไม่มีผลผนังตู้ ไม่มีช่วงขอบเขต", "box" not in _T0 and "box_note" not in _T0
   and not any(k.get("bound", {}).get("kind") == "box" for c in _T0["cases"] for k in c["checks"]))

# (2) ตู้ตั้งต้น (ยังไม่ปรับเทียบ): ตัดสินที่เสา + ขอบบน · ขอบเขตแผ่นผนังช่วยรับ แข็งกว่า · ป้ายบอกว่าเป็นขอบเขต
_BXS = {"kind": "trailer", "mesh": 100, "box": {}}
_bo = body.analyze(_BXS, detail=False)
_bf = body.analyze({**_BXS, "box": {"skin_shear": "frame"}}, detail=False, bounds=False)
_bk = body.analyze(body._box_as_skin(body.normalize(_BXS)), detail=False, bounds=False)
_bsm = _bo["box"]
ok("ผนังตู้: ขอบเขตเรียงถูก — แผ่นผนังช่วยรับ < เสา + ขอบบน (คานยาวและท้ายตก)",
   _bsm["rail"]["skin"] < _bsm["rail"]["judged"] and _bsm["tail_drop"]["skin"] < _bsm["tail_drop"]["judged"]
   and all(c["trailer"]["tail_drop_range"][0] <= c["trailer"]["tail_drop_range"][1] for c in _bo["cases"] if c["trailer"].get("tail_drop_range"))
   and all(k["range"][0] <= k["range"][1] for c in _bo["cases"] for k in c["checks"] if k.get("range")),
   f'คานยาว {_bsm["rail"]["skin"]:.0f}–{_bsm["rail"]["judged"]:.0f} MPa · ท้ายตก {_bsm["tail_drop"]["skin"]:.1f}–{_bsm["tail_drop"]["judged"]:.1f} มม.')
near("ผนังตู้: ค่าที่ตัดสิน = แบบเสา + ขอบบน (ท้ายตก พาเลท)", _bxv(_bo, "pallet", key="tail_drop"), _bxv(_bf, "pallet", key="tail_drop"), 0.01)
near("ผนังตู้: ค่าที่ตัดสิน = แบบเสา + ขอบบน (คานยาว วิ่ง)", _bxv(_bo, "road"), _bxv(_bf, "road"), 0.01)
near("ผนังตู้: ขอบเขต = แบบแผ่นผนังช่วยรับเต็มที่ (ท้ายตก พาเลท)", _bsm["tail_drop"]["skin"], _bxv(_bk, "pallet", key="tail_drop"), 0.01)
ok("ผนังตู้: ท้ายตกมีป้าย \"ขอบเขต\" (รวมน้ำหนักหางเอง) · ความเค้นเป็น \"ช่วงโดยประมาณ\" ไม่ใช่คำตัดสิน",
   all(("ขอบเขต" in k["sub"] and "รวมท้ายตกจากน้ำหนักหางเอง" in k["sub"]) if k["key"] == "tail_drop"
       else ("ช่วงโดยประมาณ" in k["sub"] and "ไม่ใช่ขอบเขตแน่นอน" in k["sub"])
       for c in _bo["cases"] for k in c["checks"] if k.get("bound", {}).get("kind") == "box")
   and "ขอบเขตที่คาดว่าจะวัดได้จริง" in _bo["box_note"]
   and any(k.get("bound", {}).get("kind") == "box" and k["part"] == "rail" for c in _bo["cases"] for k in c["checks"])
   and "ยังไม่ใช่คำตัดสิน" in _bo["box_note"] and not _bsm["calibrated"] and _bsm["judged"] == "frame")
ok("ผนังตู้: มีเสาและขอบบนในผลตรวจ · แผ่นผนัง 0.7 มม. ระยะเสา 600 เตือนว่าน่าจะโก่ง (ข้อมูล ไม่ตัดสิน)",
   any(k["part"] == "box_post" for k in _bo["cases"][0]["checks"]) and any(k["part"] == "box_top" for k in _bo["cases"][0]["checks"])
   and _bsm["skin"]["buckle"] and "โก่ง" in _bsm["skin"]["text"] and "โก่ง" in _bo["box_note"], str(_bsm.get("skin", {}).get("tau_cr")))

# 2.13 ตรวจทาน: "ค่าที่คาดว่าจะวัดได้จริง" ของท้ายตก = ส่วนจากของที่วาง (กล้องระดับตั้งศูนย์ตอนหางเปล่า) ไม่รวมน้ำหนักหางเอง
_bpl = next(c for c in _bo["cases"] if c["key"] == "pallet")
_lr = _bpl["trailer"]["tail_drop_live_range"]
_lrt = f"{_lr[0]:,.1f} ถึง {_lr[1]:,.1f} มม."
ok("ผนังตู้: กล่องผนังตู้บอกขอบเขตท้ายตกที่วัดได้จริง = ส่วนจากของที่วาง (tail_drop_live_range) ไม่ใช่ค่ารวมน้ำหนักหางเอง",
   _lrt in _bo["box_note"] and _lr[1] < _bpl["trailer"]["tail_drop"] - 1.0 and _bsm["tail_drop"]["live_range"] == _lr
   and abs(_lr[1] - _bpl["trailer"]["tail_drop_live"]) < 1e-9, f'{_lrt} · {_bo["box_note"][:200]}')
_btd = next(k for k in _bpl["checks"] if k["key"] == "tail_drop")
ok("ผนังตู้: แถวท้ายตก (พาเลท) บอกค่ากล้องระดับเป็นขอบเขตจากของที่วาง ไม่ใช่ค่าเดียวของแบบเสา + ขอบบน",
   f"ควรได้ราว {_lr[0]:.1f}–{_lr[1]:.1f} มม." in _btd["sub"] and "ขอบเขต" in _btd["sub"], _btd["sub"][-200:])

# (3) น้ำหนัก: ผนังในโมเดลหักออกจากส่วนที่ไม่อยู่ในโมเดล — น้ำหนักหางเท่ากันทุกแบบการคิดผนัง (ไม่นับซ้ำ)
_bm = {nm: body.analyze(sp_, detail=False, bounds=False)["mass"] for nm, sp_ in (
    ("ไม่มีตู้", {"kind": "trailer", "mesh": 100}), ("น้ำหนักอย่างเดียว", {**_BXS, "box": {"enabled": False}}),
    ("เสา + ขอบบน", {**_BXS, "box": {"skin_shear": "frame"}}), ("แผ่นผนังช่วยรับ", body._box_as_skin(body.normalize(_BXS))))}
_bk0 = body.box_kg(body.normalize(_BXS))
ok("ผนังตู้: น้ำหนักหางเปล่าเท่ากันทุกแบบ (ไม่มีตู้ · น้ำหนักอย่างเดียว · เสา + ขอบบน · แผ่นผนังช่วยรับ)",
   max(v["body_kg"] for v in _bm.values()) - min(v["body_kg"] for v in _bm.values()) < 0.01,
   " · ".join(f'{k} {v["body_kg"]:.2f}' for k, v in _bm.items()))
_bg = {g["group"]: g["kg"] for g in _bm["เสา + ขอบบน"]["groups"]}
_bg2 = {g["group"]: g["kg"] for g in _bm["แผ่นผนังช่วยรับ"]["groups"]}
ok("ผนังตู้: น้ำหนักแผ่นผนัง เสา ขอบบน ในผล = ค่าที่คิด (แบบเสา + ขอบบน วางแผ่นเป็นน้ำหนักที่ขอบพื้น)",
   all(abs(_bg.get(g, 0) - _bk0[k]) < 0.01 and abs(_bg2.get(g, 0) - _bk0[k]) < 0.01
       for g, k in (("box_skin", "skin"), ("box_post", "post"), ("box_top", "top")))
   and abs(_bk0["total"] - (_bk0["skin"] + _bk0["post"] + _bk0["top"])) < 1e-9, str(_bk0))
_bd = body.analyze({**_BXS, "extra_kg": 100, "extra_items": [{"kg": 400, "x0": 0, "x1": 5700, "at": "ring", "src": "box", "label": "ตู้"}]},
                   detail=False, bounds=False)
_bdi = {e["label"]: e for e in _bd["mass"]["extra"]}
ok("ผนังตู้: หักน้ำหนักผนังจากรายการน้ำหนักตู้ (จากแบบ) ก่อน ส่วนที่ไม่อยู่ในโมเดลคงเดิม",
   abs(_bdi["ตู้"]["kg"] - (400 - _bk0["total"])) < 0.01 and abs(_bdi["ตู้"]["box_deduct"] - _bk0["total"]) < 0.01
   and abs(sum(e["kg"] for e in _bd["mass"]["extra"]) - (500 - _bk0["total"])) < 0.01, str(_bdi))
_bd2 = body.analyze({**_BXS, "extra_kg": 300, "extra_items": [{"kg": 100, "x0": 0, "x1": 5700, "at": "ring", "src": "box"}]},
                    detail=False, bounds=False)
ok("ผนังตู้: รายการตู้เบากว่าผนัง — ส่วนที่ขาดหักจากน้ำหนักส่วนที่ไม่อยู่ในโมเดล (รวมเท่าเดิม)",
   abs(sum(e["kg"] for e in _bd2["mass"]["extra"]) - (400 - _bk0["total"])) < 0.01
   and abs(_bd2["mass"]["box"]["deduct"]["extra"] - (_bk0["total"] - 100)) < 0.01, str(_bd2["mass"]["box"]["deduct"]))

# (4) แบบที่บันทึกไว้ก่อน (ตู้จากแบบขั้น 1 ไม่มี enabled): ยังคิดเป็นน้ำหนักอย่างเดียว ผลเท่าเดิม
_old = {"kind": "trailer", "mesh": 100, "box": {"h": 2000, "skin_t": 0.7, "post": "box 40x40x1.5", "pitch": 600, "kg": 190, "n": 19,
                                                 "from_file": True},
        "extra_items": [{"kg": 190, "x0": 0, "x1": 5700, "at": "ring", "src": "box", "label": "ตู้จากแบบ"}]}
_oa = body.analyze(_old, detail=False)
_ob = body.analyze({k: v for k, v in _old.items() if k != "box"}, detail=False)
ok("ตู้จากแบบที่บันทึกก่อนขั้นนี้: ไม่คิดผนังเป็นโครงสร้าง ผลเท่ากับไม่มีข้อมูลตู้",
   body.box_model(body.normalize(_old)) is None and body.normalize(_old)["box"]["enabled"] is False and "box" not in _oa
   and abs(_bxv(_oa, "pallet", key="tail_drop") - _bxv(_ob, "pallet", key="tail_drop")) < 1e-6
   and abs(_oa["mass"]["body_kg"] - _ob["mass"]["body_kg"]) < 1e-6)
for _bad, _w in (({"h": 50}, "ความสูงผนังตู้"), ({"skin_t": 9}, "ความหนาแผ่นผนังตู้"), ({"skin_E_factor": 2}, "ตัวคูณความแข็งแผ่นผนังตู้"),
                 ({"skin_shear": "frame", "post": "", "top": ""}, "ต้องมีหน้าตัดเสา"), ({"post": "", "top": ""}, "แผ่นผนังบางยืนเองไม่ได้"),
                 ({"post": "", "top": "box 50x50x2.3"}, "ขอบบนแต่ไม่มีเสา"),
                 ({"skin_shear": "xyz"}, "ไม่รู้จัก")):
    try:
        body.normalize({"kind": "trailer", "box": _bad})
        ok(f"ผนังตู้ค่าผิด {_bad}: ต้องแจ้งเป็นภาษาไทย", False)
    except ValueError as _e:
        ok(f"ผนังตู้ค่าผิด {_bad}: ต้องแจ้งเป็นภาษาไทย", _w in str(_e), str(_e)[:70])

# (5) ปรับเทียบ "ผนังตู้" จากท้ายตกที่วัด: หาตัวคูณที่ใส่ไว้กลับมาได้ · นอกช่วง = แบบกับของจริงไม่ตรงกัน
_BREC = {"type": "level", "date": "2026-12-01", "support": "tow",
         "loads": [{"kg": 1600, "x": 1425, "a": 1200, "b": 1000}, {"kg": 1600, "x": 4275, "a": 1200, "b": 1000}],
         "points": [{"name": "T", "type": "level", "x": 5700, "y": 0, "ref": "tow_line", "values": [1.0]}]}
_bn = body.normalize(_BXS)
_brc = ms.clean(_BREC, _bn)


def _btail(over):
    return ms._Eval(ms._run(_bn, _brc, over), _bn).defl(_brc["points"][0], 1.0)["lin"]


_bt05 = _btail(ms._box_over(_bn, None, 0.05))
_BREC["points"][0]["values"] = [round(_bt05, 4)]
ok("ปรับเทียบผนังตู้: มีให้เลือกเมื่อมีจุดท้ายตกเทียบเส้นหัวลาก–เพลา", "box" in ms.params_for(_bn, ms.clean(_BREC, _bn)))
_bc = ms.calibrate(_BXS, _BREC, "box", mid=7)
ok("ปรับเทียบผนังตู้: หาตัวคูณที่ใส่ไว้ (0.05) กลับมาได้ภายใน 3 % ไม่เกิน 10 รอบคำนวณ (เดิม 12+)",
   _bc["ok"] and abs(_bc["ef"] / 0.05 - 1) < 0.03 and _bc["iterations"] <= 10
   and _bc["spec"]["box"]["skin_shear"] == "skin" and abs(_bc["spec"]["box"]["skin_E_factor"] - _bc["ef"]) < 1e-9
   and _bc["spec"]["calib"]["box"]["ef"] == _bc["ef"], str({k: v for k, v in _bc.items() if k != "spec"})[:300])
ok("ปรับเทียบผนังตู้: คำเตือนบอกตามผลที่คำนวณ — ท้ายตกต่ำกว่าเสา + ขอบบนมาก = อาศัยแผ่นผนังช่วยรับ (ไม่ใช่ \"ใกล้แบบเสา + ขอบบน\")",
   any("อาศัยแผ่นผนังช่วยรับ" in w_ for w_ in _bc["warn"]) and not any("ใกล้แบบเสา + ขอบบน" in w_ for w_ in _bc["warn"]), str(_bc["warn"]))
_bca = body.analyze(_bc["spec"], detail=False)
_bat = next(a["t"] for a in _bca["assumptions"] if a.get("k") == "box")
ok("ปรับเทียบผนังตู้แล้ว: สมมติฐานและกล่องผนังตู้ไม่ใช้คำของขอบเขต (ขอบเขตแข็ง · อยู่ระหว่างสองแบบ)",
   "ตัดสินที่แบบที่ปรับเทียบแล้ว" in _bat and "ขอบเขตแข็ง" not in _bat and "ตัดสินที่เสา + ขอบบน" not in _bat
   and "ขอบเขตแข็ง" not in _bca["box_note"] and "ระหว่างสองแบบ" not in (_bca["box"].get("skin") or {}).get("text", "")
, _bat[:160])
ok("ปรับเทียบผนังตู้แล้ว: ตัดสินที่แบบที่ปรับเทียบ ขึ้น \"ปรับเทียบแล้ว\" ไม่แสดงช่วงขอบเขตอีก",
   _bca["box"]["calibrated"] and "ปรับเทียบแล้ว" in _bca["box_note"] and _bca["box"]["judged"] == "skin"
   and not any(k.get("bound", {}).get("kind") == "box" for c in _bca["cases"] for k in c["checks"])
   and _bxv(_bca, "pallet", key="tail_drop") < _bsm["tail_drop"]["judged"]
   and any(c_["k"] == "box" and c_["done"] and "ปรับเทียบแล้ว" in c_["text"] for c_ in _bca["calib"]), _bca["box_note"][:120])
_bcc = ms.compare(_bc["spec"], _BREC)
ok("ปรับเทียบผนังตู้แล้ว: ตารางเทียบท้ายตกตรงผลวัด ไม่มีช่วงขอบเขต", abs(_bcc["rows"][0]["err_pct"]) < 1.0
   and "box_range" not in _bcc["rows"][0], str(_bcc["rows"][0].get("err_pct")))
_bcu = ms.compare(_BXS, _BREC)
ok("ยังไม่ปรับเทียบ: ตารางเทียบแสดงขอบเขต แผ่นผนังช่วยรับ – เสา + ขอบบน", "box_range" in _bcu["rows"][0]
   and _bcu["rows"][0]["box_range"]["skin"] < _bcu["rows"][0]["box_range"]["frame"] and "ขอบเขต" in _bcu["rows"][0]["note"])
ok("ยังไม่ปรับเทียบ: ค่าที่วัดในขอบเขต = \"อยู่ในขอบเขต\" (ข้อมูล) ไม่ใช่ผ่าน ไม่นับในผ่าน x จาก n · คลาดว่าง",
   _bcu["rows"][0]["status"] == "info" and _bcu["rows"][0]["verdict"] == "อยู่ในขอบเขต" and _bcu["rows"][0]["err_pct"] is None
   and _bcu["n"] == 0 and _bcu["n_fail"] == 0 and _bcu["n_box"] == 1 and _bcu["status"] == "info",
   str({k: _bcu[k] for k in ("status", "n", "n_fail", "n_box")}))
_brx = copy.deepcopy(_BREC)
_brx["points"][0]["values"] = [round(_bcu["rows"][0]["box_range"]["frame"] * 1.5, 3)]
_bcx = ms.compare(_BXS, _brx)
ok("ยังไม่ปรับเทียบ: นอกขอบเขตเกินเกณฑ์ = ไม่ผ่าน ป้าย \"นอกขอบเขต — แบบกับของจริงไม่ตรงกัน\"",
   _bcx["rows"][0]["status"] == "fail" and _bcx["rows"][0]["verdict"].startswith("นอกขอบเขต") and _bcx["n_fail"] == 1
   and _bcx["n_box"] == 0, str(_bcx["rows"][0].get("verdict")))
_rmh = __import__("rrs_cae.fea.report", fromlist=["x"])._measures([{**_bcu, "no": "RRS-M-0001"}])
ok("รายงาน: ข้อความยาวของจุดวัดพิมพ์เต็มความกว้างตาราง (แถวย่อย) ไม่บีบในช่อง \"วัดอะไร\" · ผลเป็น \"อยู่ในขอบเขต\"",
   '<tr class="sub"><td></td><td colspan="8"><span class="note">หางมีผนังตู้ยังไม่ได้ปรับเทียบ' in _rmh
   and "อยู่ในขอบเขต" in _rmh and "เทียบขอบเขตผนังตู้ที่ยังไม่ได้ปรับเทียบ 1 จุด" in _rmh, _rmh[:300])
for _mv, _w in ((_bt05 * 8, "มากกว่าโมเดลที่อ่อนที่สุด"), (_bt05 * 0.2, "น้อยกว่าโมเดลที่แผ่นผนังแข็งเต็มที่")):
    _BREC["points"][0]["values"] = [round(_mv, 3)]
    _bx_ = ms.calibrate(_BXS, _BREC, "box")
    ok(f"ปรับเทียบผนังตู้: ท้ายตก {_mv:.1f} มม. นอกช่วง = แบบกับของจริงไม่ตรงกัน ให้ตรวจ (ไม่ปรับ)",
       not _bx_["ok"] and _bx_.get("mismatch") and "แบบกับของจริงไม่ตรงกัน" in _bx_["msg"] and _w in _bx_["msg"], _bx_.get("msg", "")[:90])
_BREC["points"][0]["values"] = [round(_bx_["before"]["tail_mm"], 3)]
_bfr = ms.calibrate(_BXS, _BREC, "box")
ok("ปรับเทียบผนังตู้: ท้ายตกเท่าแบบเสา + ขอบบน = แผ่นผนังไม่ช่วยรับ (ตัดสินที่เสา + ขอบบน บันทึกที่มา)",
   _bfr["ok"] and _bfr["spec"]["box"]["skin_shear"] == "frame" and "box" in _bfr["spec"]["calib"]
   and "ปรับเทียบแล้ว" in body.analyze(_bfr["spec"], detail=False)["box_note"], str(_bfr.get("value")))

# 2.13 ตรวจทาน: ตัวคูณต่ำสุดต่อถึงแบบเสา + ขอบบน · ค่าที่วัดระหว่างตัวคูณ 0.001 กับเสา + ขอบบน ปรับเทียบได้ตรง ไม่ติดที่ 0.001
_btf = _btail({"box": {"skin_shear": "frame"}})
_btm = _btail(ms._box_over(_bn, None, body.BOX_EF_MIN))
near("ผนังตู้: แผ่นผนัง × ตัวคูณต่ำสุด ≈ แบบเสา + ขอบบน (ท้ายตก มม.)", _btm, _btf, 1.0)
_bt3 = _btail(ms._box_over(_bn, None, 0.001))
_BREC["points"][0]["values"] = [round((_bt3 + _btf) / 2, 3)]
_bmid = ms.calibrate(_BXS, _BREC, "box")
ok("ปรับเทียบผนังตู้: ท้ายตกระหว่างตัวคูณ 0.001 กับเสา + ขอบบน ได้ตัวคูณต่ำกว่า 0.001 ที่ท้ายตกตรงค่าที่วัด",
   _bmid["ok"] and _bmid["ef"] < 0.001 and abs(_bmid["after"]["tail_mm"] - _BREC["points"][0]["values"][0]) < 0.05
   and "1e-" not in _bmid["value"], str({k: _bmid.get(k) for k in ("ef", "after", "value", "warn")})[:300])

# (6) ใบชั่งกับผนังตู้: น้ำหนักหางเปล่าหลังปรับ = ที่ชั่งได้ (ผนังที่อยู่ในโมเดลไม่ถูกนับซ้ำ)
_bw = ms.weigh_calibrate({**_BXS, "extra_kg": 100}, {"total": 1400, "date": "2026-12-01"})
_bwa = body.analyze(_bw["spec"], detail=False, bounds=False)
near("ใบชั่ง + ผนังตู้: น้ำหนักหางเปล่าหลังปรับเท่าที่ชั่งได้ (กก.)",
     next(r for r in _bwa["rules"] if r["key"] == "tare")["value"], 1400, 0.01)

# (7) นำเข้าหางลากตู้ทึบ: ผนังข้างเป็นโครงสร้าง (เสา ขอบบนจากแบบ) · น้ำหนักรวมเท่าเดิม
ok("ตู้ทึบจากแบบ: ผนังข้างคิดเป็นโครงสร้าง เสาและขอบบนจากแบบ ตัดสินที่เสา + ขอบบน",
   _bb.get("enabled") is True and _bb.get("top") == "box 40x40x1.5" and _bb.get("skin_shear") == "skin"
   and body.box_model(body.normalize({**_bx["spec"], "mesh": 100})) is not None
   and any("ผนังข้างเป็นโครงสร้างในโมเดล" in w_ for w_ in _bx["warnings"]), str(_bb))
_rf = recognize.recognize(step.read(stepgen.box_trailer(), faces=True), "flat")
ok("ตู้บนกระบะพื้นเรียบ: ยังคิดเป็นน้ำหนักอย่างเดียว (ผนังเป็นโครงสร้างเฉพาะหางลาก)",
   (_rf["spec"].get("box") or {}).get("enabled") is False and body.box_model(body.normalize(_rf["spec"])) is None)

# ------------------------------------------------------------------ 2.14 เกณฑ์แรงกดลูกบอล 10–15 % · หน้าต่างผู้ช่วย
print("\n[2.14] เกณฑ์แรงกดลูกบอล 10–15 % (ไม่กรอก = มาตรฐาน) · ผลผู้ช่วยแยกรายการก่อน-หลังแก้")
_ru = lambda sp: {k: body.normalize(sp)["rules"][k] for k in ("ball_min", "ball_max")}
ok("หางลากไม่กรอกเกณฑ์แรงกดลูกบอล: ใช้มาตรฐาน ต่ำสุด 10 % สูงสุด 15 %",
   _ru({"kind": "trailer"}) == {"ball_min": 10.0, "ball_max": 15.0}
   and body.defaults("trailer")["rules"]["ball_min"] == 10.0 and body.defaults("trailer")["rules"]["ball_max"] == 15.0)
ok("ช่องว่าง/ลบค่าในฟอร์ม (None, \"\"): กลับเป็นมาตรฐาน 10 / 15 %",
   _ru({"kind": "trailer", "rules": {"ball_min": None, "ball_max": ""}}) == {"ball_min": 10.0, "ball_max": 15.0}
   and _ru({"kind": "trailer", "rules": {"ball_max": 14}}) == {"ball_min": 10.0, "ball_max": 14.0})
ok("ค่าที่ผู้ใช้กรอกเองไม่ถูกเปลี่ยน", _ru({"kind": "trailer", "rules": {"ball_min": 8, "ball_max": 12}}) == {"ball_min": 8.0, "ball_max": 12.0})
try:
    body.normalize({"kind": "trailer", "rules": {"ball_min": 15, "ball_max": 12}})
    _berr = ""
except ValueError as e:
    _berr = str(e)
ok("ต่ำสุดไม่น้อยกว่าสูงสุด: แจ้งเป็นภาษาไทยพร้อมค่ามาตรฐาน", "ต้องน้อยกว่าสูงสุด" in _berr and "10–15" in _berr, _berr)
_rb = []
for _v in (9.9, 10.0, 12.5, 15.0, 15.1):
    body._rule_row(_rb, "ทดสอบลูกบอล", _v, 15.0, "%", lower=10.0)
ok("ตัดสิน: 9.9 % ไม่ผ่าน · 10 / 12.5 / 15 % ผ่าน · 15.1 % ไม่ผ่าน",
   [r["status"] for r in _rb] == ["fail", "pass", "pass", "pass", "fail"], str([r["status"] for r in _rb]))
_rd = body.analyze({"kind": "trailer", "mesh": 120}, detail=False)
_brows = [k for k in _rd["rules"] if "ลูกบอล" in k["what"]]
ok("หางลากตั้งต้น: แถวแรงกดลูกบอลใช้ช่วง 10–15 %", len(_brows) == 3
   and all(k["lower"] == 10.0 and k["limit"] == 15.0 for k in _brows), str([(k["lower"], k["limit"]) for k in _brows]))
_m3 = specver.migrate_saved({"kind": "trailer", "v": 2, "rules": {"gross_max": 4500, "ball_min": 4.0, "ball_max": 10.0}})
ok("แบบที่บันทึกด้วยค่าตั้งต้นเดิม 4–10 %: เปลี่ยนเป็น 10–15 % และขึ้นรายการให้ตรวจ",
   _m3["rules"]["ball_min"] == 10.0 and _m3["rules"]["ball_max"] == 15.0 and _m3["v"] == specver.SPEC_VERSION >= 3
   and any(a["k"] == "migrated" and "10–15" in a["t"] and a["p"] == ["rules.ball_min", "rules.ball_max"] for a in _m3["assumed"]))
_m4 = specver.migrate_saved({"kind": "trailer", "v": 2, "rules": {"ball_min": 6.0, "ball_max": 10.0}})
ok("แบบที่ตั้งเกณฑ์เอง (6–10 %) หรือแบบรุ่นปัจจุบัน: ไม่ถูกแตะ",
   _m4["rules"] == {"ball_min": 6.0, "ball_max": 10.0} and not _m4.get("assumed")
   and specver.migrate_saved({"kind": "trailer", "v": 3, "rules": {"ball_min": 4.0, "ball_max": 10.0}})["rules"]["ball_min"] == 4.0)
ok("ดั้มพ์/พื้นเรียบไม่มีเกณฑ์ลูกบอล", "ball_min" not in (body.normalize({"kind": "dump"}).get("rules") or {}))

# ผลของผู้ช่วยสำหรับหน้าต่างสรุป: รายการตรวจก่อน → หลังแก้ และทางแก้แต่ละข้อช่วยรายการไหนจากกี่ % เหลือกี่ %
_it = adv["items"]
ok("ผู้ช่วย (ดั้มพ์โครงบาง): รายการตรวจที่ไม่ผ่านก่อนแก้ มีค่าหลังแก้ และไม่มีรายการไม่ผ่านเหลือ",
   any(x["before"] and x["before"]["status"] == "fail" for x in _it)
   and all(x["after"] and x["after"]["status"] != "fail" for x in _it if x["before"] and x["before"]["status"] == "fail"),
   str([(x["id"], (x["before"] or {}).get("status"), (x["after"] or {}).get("status")) for x in _it]))
ok("ผู้ช่วย: ทางแก้บอกรายการที่ช่วย และการใช้กำลังลดลงจริง",
   all(c["steps"] and all(st_["util"][1] < st_["util"][0] for st_ in c["steps"]) for c in adv["changes"] if c["kind"] == "fix")
   and any(x["fixed_by"] for x in _it), str([(c["part"], c["steps"]) for c in adv["changes"]])[:300])
ok("ผู้ช่วย: รายการตรวจโยงกับทางแก้ที่มีอยู่จริง และเรียงที่ยังไม่ผ่านก่อน",
   all(p in [c["part"] for c in adv["changes"]] for x in _it for p in x["fixed_by"])
   and _json.loads(_json.dumps(adv))["items"] == _it)
_tit = {x["id"]: x for x in tadv["items"]}
_tball = [x for x in tadv["items"] if x["part"] == "rule" and "ลูกบอล" in x["what"]]
ok("ผู้ช่วย (หางลาก): แรงกดลูกบอลก่อนแก้ไม่ผ่าน หลังย้ายเพลาผ่าน และโยงกับตำแหน่งชุดเพลา",
   _tball and all(x["before"]["status"] == "fail" and x["after"]["status"] == "pass" for x in _tball)
   and any("ตำแหน่งชุดเพลา" in x["fixed_by"] for x in _tball),
   str([(x["what"], x["before"]["value"], x["after"]["value"], x["fixed_by"]) for x in _tball]))
_tleft = [x for x in tadv["items"] if x["after"] and x["after"]["status"] == "fail"]
ok("ผู้ช่วย (หางลาก): รายการที่ยังไม่ผ่านขึ้นก่อน และบอกสาเหตุที่เหลือ",
   all(tadv["items"].index(x) < len(_tleft) for x in _tleft) and all(x["hint"] for x in _tleft),
   str([(x["label"], x["hint"][:40]) for x in _tleft]))

# ------------------------------------------------------------------ 2.15 คำแนะนำของผู้ช่วยละเอียด: ตำแหน่งที่วัดได้ เหตุผล วิธีตรวจ
print("\n[2.15] คำแนะนำละเอียดสำหรับผู้ใช้และผู้เขียนแบบ: ตำแหน่ง · เหตุผล · วิธีตรวจ · ช่วงตำแหน่งเพลา")
_tn = body.normalize({"kind": "trailer", "mesh": 120})
_ar = assist.axle_range(_tn, _rd)
ok("ช่วงตำแหน่งเพลาของหางลากตั้งต้น: มีช่วงที่ผ่านทุกกรณี อยู่ท้ายตำแหน่งเดิม",
   bool(_ar) and _ar["ok"] and _ar["a0"] < _ar["lo"] < _ar["hi"] and len(_ar["per"]) == 3, str({k: _ar.get(k) for k in ("lo", "hi", "a0")}))
_bp = lambda r: [c["trailer"]["ball_pct"] for c in r["cases"] if c["key"] in ("empty", "uniform", "pallet")]
_r_in = body.analyze({"kind": "trailer", "mesh": 120, "tow": {"axle_x": (_ar["lo"] + _ar["hi"]) / 2}}, detail=False, bounds=False)
_r_lo = body.analyze({"kind": "trailer", "mesh": 120, "tow": {"axle_x": _ar["lo"] - 80}}, detail=False, bounds=False)
ok("ย้ายเพลาไปกลางช่วงที่บอก: แรงกดลูกบอลผ่านทุกกรณีจริง · หน้าขอบล่าง 80 มม. มีกรณีต่ำกว่า 10 %",
   all(10.0 <= v <= 15.0 for v in _bp(_r_in)) and min(_bp(_r_lo)) < 10.0,
   f"{[round(v, 1) for v in _bp(_r_in)]} / {[round(v, 1) for v in _bp(_r_lo)]}")
_ah = assist._axle_hint(_ar, True)
ok("บันทึกเมื่อย้ายเพลาเองไม่ได้: บอกช่วงตำแหน่งจากขอบหน้าพื้น ทิศ และระยะที่ต้องย้าย",
   f'{_ar["lo"]:,.0f}–{_ar["hi"]:,.0f} มม. จากขอบหน้าพื้น' in _ah and "ไปทางท้ายอย่างน้อย" in _ah and "กึ่งกลางความยาวพื้น" in _ah, _ah)
_axd = axle["detail"]
_ax1 = tadv["spec"]["tow"]["axle_x"]
ok("ผู้ช่วย (หางลาก) ย้ายเพลา: บอกระยะจากขอบหน้าพื้น เทียบกึ่งกลางพื้น หูแหนบ และอยู่ในช่วงที่ผ่าน",
   f"ห่างขอบหน้าพื้น {_ax1:,.0f} มม." in _axd["where"][0] and "กึ่งกลางความยาวพื้น" in _axd["where"][1]
   and any("หูแหนบหน้า" in w for w in _axd["where"]) and "ไปทางท้าย" in _axd["what"]
   and _axd["draw"]["type"] == "axle" and _axd["draw"]["a1"] == _ax1 and _axd["draw"]["lo"] <= _ax1 <= _axd["draw"]["hi"],
   str(_axd["where"][:2]) + str({k: _axd["draw"].get(k) for k in ("a0", "a1", "lo", "hi")}))
_axr = assist.axle_range(tadv["spec"], body.analyze(tadv["spec"], detail=False, bounds=False))
ok("ย้ายเพลา: ตำแหน่งที่แนะนำอยู่ราวกลางช่วงที่ผ่านของแบบสุดท้าย (เผื่อระยะทั้งสองด้าน)",
   _axr["ok"] and _axr["lo"] + 0.2 * (_axr["hi"] - _axr["lo"]) <= _ax1 <= _axr["hi"] - 0.2 * (_axr["hi"] - _axr["lo"]),
   f'{_ax1:,.0f} ใน {_axr["lo"]:,.0f}–{_axr["hi"]:,.0f}')
ok("ย้ายเพลา: ผลบอกแรงกดลูกบอลครบ 3 กรณี ก่อน → หลัง ค่าหลังอยู่ในเกณฑ์",
   len(axle["steps"]) == 3 and all(q["value"][0] < 10.0 <= q["value"][1] <= 15.0 for q in axle["steps"]),
   str([(q["id"], q["value"]) for q in axle["steps"]]))
_tr = assist.advise({"kind": "trailer", "mesh": 120}, mode="retrofit", max_runs=10)
_bn = [n for n in _tr["notes"] + _tr["rule_notes"] if "ลูกบอล" in n]
_rax = next((c for c in _tr["changes"] if c["part"] == "ตำแหน่งชุดเพลา"), None)
_rr = assist.axle_range(_tr["spec"], body.analyze(_tr["spec"], detail=False, bounds=False))
ok("เสริมของที่ผลิตแล้ว (หางลาก) รุ่น 2.16: ย้ายเพลาได้ · ตำแหน่งใหม่อยู่ในช่วงที่แรงกดลูกบอลผ่านทุกกรณี ไม่เหลือบันทึกค้าง",
   _rax is not None and _tr["spec"]["tow"]["axle_x"] > _tn["tow"]["axle_x"] and not _bn
   and _rr["ok"] and _rr["lo"] <= _tr["spec"]["tow"]["axle_x"] <= _rr["hi"]
   and len(_rax["steps"]) == 3 and all(q["value"][0] < 10.0 <= q["value"][1] <= 15.0 for q in _rax["steps"]),
   str(_rax and [_tr["spec"]["tow"]["axle_x"], _rr["lo"], _rr["hi"], [q["value"] for q in _rax["steps"]]]) + str(_bn)[:120])
ok("เสริมของที่ผลิตแล้ว ย้ายเพลา: บอกว่าเป็นงานตัดย้ายหูแหนบ ตำแหน่งวัดได้ และวิธีตรวจรอยเชื่อม",
   _rax is not None and _rax["how"].startswith("ตัดย้ายหูแหนบ") and _rax["detail"]["what"].startswith("ตัดย้ายชุดเพลา")
   and any("ตัดรอยเชื่อมหูแหนบเดิม" in w for w in _rax["detail"]["where"])
   and f'ห่างขอบหน้าพื้น {_tr["spec"]["tow"]["axle_x"]:,.0f} มม.' in _rax["detail"]["where"][0]
   and "เชื่อม" in _rax["detail"]["check"] and "ชั่งแรงกดลูกบอล" in _rax["detail"]["check"],
   str(_rax and [_rax["how"], _rax["detail"]["check"]])[:300])
ok("เสริมของที่ผลิตแล้ว (หางลาก): ย้ายเพลาแล้วยังคงชิ้นเดิมไว้ (เสริมเพิ่มเท่านั้น) และจุดไม่ผ่านลดลง",
   _tr["after"]["fails"] < _tr["before"]["fails"] and float(_tr["spec"]["floor"]["t"]) == float(_tn["floor"]["t"])
   and all(assist._norm(_tr["spec"][a][k]).startswith(assist._norm(_tn[a][k]))
           for a, k in assist.PATH_LABEL if (_tn.get(a) or {}).get(k)),
   f'{_tr["before"]["fails"]} → {_tr["after"]["fails"]} · {[(c["part"], c["how"]) for c in _tr["changes"]]}'[:300])
ok("แบบใหม่ (หางลาก): ไม่ใช้คำว่าตัดย้าย (ยังไม่ได้ผลิต)",
   "ตัดย้าย" not in axle["how"] and "ตัดย้าย" not in axle["detail"]["what"]
   and not any("งานที่ผลิตแล้ว" in w for w in axle["detail"]["where"]), axle["how"])
ok("ย้ายเพลา: บอกเหตุผลเป็นภาษาคน และวิธีตรวจหลังทำ (วัดระยะ + ชั่งแรงกดลูกบอล)",
   any("หัวลากถูกยก" in w for w in _axd["why"]) and f"{_ax1:,.0f} มม." in _axd["check"] and "ชั่งแรงกดลูกบอล" in _axd["check"])
ok("ทุกทางแก้ (ดั้มพ์โครงบาง + หางลาก): มีสิ่งที่ต้องทำ ตำแหน่ง/ขนาด และวิธีตรวจ",
   all(c["detail"]["what"] and c["detail"]["where"] and c["detail"]["check"] for c in adv["changes"] + tadv["changes"]),
   str([(c["part"], bool(c["detail"]["where"]), bool(c["detail"]["check"])) for c in adv["changes"] + tadv["changes"]]))
_secs = [c for c in adv["changes"] + tadv["changes"] if (c["detail"]["draw"] or {}).get("type") == "section"]
ok("เปลี่ยนหน้าตัด: มีข้อมูลวาดหน้าตัดเดิม → ใหม่ ชิ้นใหม่ถูกทำเครื่องหมาย และมีรายการเหล็กของข้อนั้น",
   _secs and all(c["detail"]["draw"]["old"] and any(not q["kept"] for q in c["detail"]["draw"]["new"]) and c["detail"]["rows"]
                 and c["detail"]["kg"] > 0 for c in _secs), str([(c["part"], c["detail"]["kg"]) for c in _secs]))
_pl = next((c for c in adv["changes"] + fadv["changes"] if (c["detail"]["draw"] or {}).get("type") == "plan"), None)
ok("เพิ่ม/จัดคานขวาง: บอกตำแหน่งทุกเส้นจากขอบหน้าพื้น และมีผังตำแหน่ง",
   _pl is not None and "ศูนย์คานห่างขอบหน้าพื้น" in _pl["detail"]["where"][1] and len(_pl["detail"]["draw"]["cross"]) >= 2
   and set(_pl["detail"]["draw"]["new"]) <= set(_pl["detail"]["draw"]["cross"]), str(_pl and _pl["detail"]["where"][1])[:160])
ok("ข้อความสรุปส่งผู้เขียนแบบ: ครบทุกข้อ มีตำแหน่ง เหตุผล ผล และวิธีตรวจ",
   all(f'{i}. {c["part"]}:' in tadv["text"] for i, c in enumerate(tadv["changes"], 1)) and "วัดจากขอบหน้าของพื้น (ด้านหัวลาก)" in tadv["text"]
   and "ทำไม:" in tadv["text"] and "ตรวจ:" in tadv["text"] and "ผล:" in tadv["text"] and "ด้านหัวรถ" in adv["text"], tadv["text"][:160])
ok("คำอธิบายปัญหาเป็นภาษาคน: แรงกดลูกบอล ท้ายตก พื้นยุบ ความเค้น",
   "หัวลากถูกยก" in assist._why_plain({"id": "rule|ball_empty", "what": "x", "lower": 10.0, "limit": 15.0})
   and "ท้ายหางตก" in assist._why_plain({"id": "rail|tail_drop", "what": "คานยาว — ท้ายตก"})
   and "ยุบเป็นแอ่ง" in assist._why_plain({"id": "floor|floor_sag", "what": "แผ่นพื้น — พื้นยุบ"})
   and "จุดคราก" in assist._why_plain({"id": "cross|beam", "what": "คานขวาง — ความเค้นรวม", "unit": "MPa"}))

print("\n[2.15] หางลาก: น้ำหนักและแรงกดลูกบอล — สมดุลน้ำหนักทุกกรณี และวิธีแก้เป็นภาษาคน")
_bl = _rd["balance"]
_bc = {c["key"]: c for c in _bl["cases"]}
_tc = {c["key"]: c for c in _rd["cases"]}
ok("ผลวิเคราะห์หางลากมีสมดุลน้ำหนักครบ 3 กรณี ตรงกับแรงกดลูกบอลของแต่ละกรณี",
   set(_bc) == {"empty", "uniform", "pallet"}
   and all(abs(_bc[k]["ball_kg"] - _tc[k]["trailer"]["ball_kg"]) < 1e-6 and abs(_bc[k]["gross_kg"] - _tc[k]["trailer"]["gross_kg"]) < 1e-6
           for k in _bc), str(sorted(_bc)))
ok("สมดุลโมเมนต์: แรงกดลูกบอล = น้ำหนักบนโครง × ระยะจุดศูนย์ถ่วงหน้าเพลา ÷ ระยะลูกบอลถึงเพลา · ลงเพลา = น้ำหนักรวม − ลูกบอล",
   all(abs(c["sprung_kg"] * c["cg_ahead"] / (_bl["axle_x"] - _bl["xc"]) - c["ball_kg"]) < 0.5
       and abs(c["gross_kg"] - c["ball_kg"] - c["axle_kg"]) < 1e-6 and abs(c["cg_x"] + c["cg_ahead"] - _bl["axle_x"]) < 1e-6
       for c in _bl["cases"]), str([(c["key"], round(c["cg_x"]), round(c["cg_ahead"])) for c in _bl["cases"]]))
ok("หางลากตั้งต้น: บอกตรง ๆ ว่าหัวลากถูกยก (แรงกดติดลบ) และจุดศูนย์ถ่วงอยู่หลังเพลา",
   _bl["state"] == "low" and "หัวลากถูกยก" in _bl["title"] and all(c["state"] == "low" and c["cg_ahead"] < 0 for c in _bl["cases"])
   and "ท้ายของชุดเพลา" in _bl["text"], _bl["title"])
_fa = next(q for q in _bl["fixes"] if q["kind"] == "axle")
ok("วิธีแก้ข้อ 1: ย้ายชุดเพลาไปทางท้าย บอกตำแหน่งจากขอบหน้าพื้น ระยะที่ย้าย หูแหนบ ช่วงที่ผ่าน และผลที่จะได้",
   _bl["fixes"][0] is _fa and _fa["move"] > 0 and abs(_fa["to"] - _bl["axle_x"] - _fa["move"]) < 1e-6
   and _fa["lo"] <= _fa["to"] <= _fa["hi"] and "ไปทางท้าย" in _fa["title"]
   and f'ห่างขอบหน้าพื้น {_fa["to"]:,.0f} มม.' in _fa["lines"][0] and "กึ่งกลางความยาวพื้น" in _fa["lines"][0]
   and any("หูแหนบหน้า" in ln for ln in _fa["lines"]) and any("จะได้แรงกดลูกบอล" in ln for ln in _fa["lines"]),
   _fa["title"] + " | " + _fa["lines"][0])
_rf = body.analyze({"kind": "trailer", "mesh": 120, "tow": {"axle_x": _fa["to"]}}, detail=False, bounds=False)
_bf = _rf["balance"]
_pf = {c["key"]: c["ball_pct"] for c in _bf["cases"]}
ok("ย้ายเพลาตามที่แนะนำแล้ววิเคราะห์ใหม่: แรงกดลูกบอลผ่านทุกกรณี และตรงกับที่บอกล่วงหน้า (±0.3 จุด %)",
   _bf["state"] == "ok" and all(abs(q["ball_pct"] - _pf[q["key"]]) < 0.3 for q in _fa["after"])
   and _bf["fixes"][0]["kind"] == "room" and "ไม่ต้องแก้" in _bf["fixes"][0]["title"],
   str([(q["key"], round(q["ball_pct"], 1), round(_pf[q["key"]], 1)) for q in _fa["after"]]))
_fl = next((q for q in _bl["fixes"] if q["kind"] == "load"), None)
ok("วิธีแก้ข้อ 2: เลื่อนพาเลทมาทางหน้า — บอกระยะ และบอกตรง ๆ ว่าอย่างเดียวไม่พอ (ชนขอบหน้า · หางเปล่ายังไม่ผ่าน)",
   _fl is not None and _fl["move"] < 0 and not _fl["ok"] and "มาทางหน้า" in _fl["title"]
   and any("ชนขอบหน้าพื้น" in ln for ln in _fl["lines"]) and any("หางเปล่ายังไม่ผ่าน" in ln for ln in _fl["lines"]), str(_fl and _fl["lines"]))
# เลื่อนของอย่างเดียวพอ: หางเปล่าผ่านอยู่แล้ว พาเลทวางท้ายเกินไป
_sp = {"kind": "trailer", "mesh": 120, "tow": {"axle_x": _fa["to"]},
       "pallets": [{"kg": 1600, "x": 2600, "a": 1200, "b": 1000}, {"kg": 1600, "x": 4800, "a": 1200, "b": 1000}]}
_rp = body.analyze(_sp, detail=False, bounds=False)
_flp = next((q for q in _rp["balance"]["fixes"] if q["kind"] == "load"), None)
_pp = {c["key"]: c for c in _rp["balance"]["cases"]}
ok("พาเลทวางค่อนท้าย (หางเปล่าผ่าน): แนะนำเลื่อนของมาทางหน้า ทำได้จริง",
   _pp["empty"]["state"] == "ok" and _pp["pallet"]["state"] == "low" and _flp is not None and _flp["ok"] and _flp["move"] < 0,
   str(_flp and (_flp["move"], _flp["lines"])))
if _flp:
    _sp2 = copy.deepcopy(_sp)
    for _p in _sp2["pallets"]:
        _p["x"] += _flp["move"]
    _rp2 = body.analyze(_sp2, detail=False, bounds=False)
    _b2 = {c["key"]: c["ball_pct"] for c in _rp2["balance"]["cases"]}["pallet"]
    ok("เลื่อนพาเลทตามระยะที่แนะนำแล้ววิเคราะห์ใหม่: แรงกดลูกบอลกรณีพาเลทอยู่ราวกลางเกณฑ์ (12.5 ± 0.5 %)",
       abs(_b2 - 12.5) < 0.5, f"{_b2:.2f} %")
_rh = body.analyze({"kind": "trailer", "mesh": 120, "tow": {"axle_x": 4300}}, detail=False, bounds=False)["balance"]
ok("เพลาอยู่ท้ายเกินไป: บอกว่าแรงกดมากไป และแนะนำย้ายเพลามาทางหน้า",
   _rh["state"] == "high" and "มากกว่าเกณฑ์" in _rh["title"] and _rh["fixes"][0]["kind"] == "axle" and _rh["fixes"][0]["move"] < 0
   and "มาทางหน้า" in _rh["fixes"][0]["title"], _rh["title"])
ok("กระบะดั้มพ์/พื้นเรียบ ไม่มีข้อมูลแรงกดลูกบอล · assist.axle_range ใช้สูตรเดียวกับตัววิเคราะห์",
   "balance" not in body.analyze({"kind": "flat", "mesh": 150}, detail=False, bounds=False) and assist.axle_range is body.axle_range
   and _bl["range"]["lo"] == _ar["lo"] and _bl["range"]["hi"] == _ar["hi"])
from rrs_cae.fea import report as _rep215
_h215 = _rep215.html(_rd)
ok("รายงานคำนวณหางลาก: มีตารางน้ำหนักและแรงกดลูกบอล และวิธีแก้",
   "น้ำหนักและแรงกดลูกบอล" in _h215 and "หัวลากถูกยก" in _h215 and "ย้ายชุดเพลาทั้งชุดไปทางท้าย" in _h215)

print("\n[2.16] ความคืบหน้าเป็นร้อยละสำหรับหน้าต่างสถานะ")


def _steady(ev):
    return (all(b[0] >= a[0] - 1e-9 for a, b in zip(ev, ev[1:]))
            and all(0 <= p <= 100 and t and p - 1e-9 <= to <= 100 for p, t, to in ev))


_ev = []
_p0 = body.analyze({"kind": "trailer", "mesh": 120})
_p1 = body.analyze({"kind": "trailer", "mesh": 120}, progress=lambda p, t, to=None: _ev.append((p, t, p if to is None else to)))
ok("วิเคราะห์: แจ้งความคืบหน้าครบขั้น (สร้าง Mesh → แก้สมการ → ตรวจเกณฑ์ → สรุป) ร้อยละไม่ถอยหลัง",
   _steady(_ev) and _ev[0][0] <= 5 and _ev[-1][0] >= 95 and any("Mesh" in t for _p, t, _o in _ev)
   and any("แก้สมการ" in t for _p, t, _o in _ev)
   and sum("ตรวจเกณฑ์ กรณีที่" in t for _p, t, _o in _ev) == len(_p1["cases"]), str([(round(p), t[:14]) for p, t, _o in _ev][:4]))
ok("วิเคราะห์: การแจ้งความคืบหน้าไม่เปลี่ยนผล",
   _p0["status"] == _p1["status"] and abs(_p0["worst"]["util"] - _p1["worst"]["util"]) <= 1e-12 * max(1.0, _p0["worst"]["util"])
   and abs(_p0["mass"]["body_kg"] - _p1["mass"]["body_kg"]) <= 1e-9)
_ev2 = []
_c0 = assist.capacity({"kind": "flat", "mesh": 150})
_c1 = assist.capacity({"kind": "flat", "mesh": 150}, progress=lambda p, t, to=None: _ev2.append((p, t, p if to is None else to)))
ok("น้ำหนักบรรทุกสูงสุด: แจ้งรอบที่คำนวณและน้ำหนักที่ลอง ร้อยละไม่ถอยหลังและไม่เกิน 95 ก่อนจบ ผลเท่าเดิม",
   _steady(_ev2) and max(p for p, _t, _o in _ev2) <= 95.0 + 1e-9
   and all("รอบที่" in t and "กก." in t for _p, t, _o in _ev2)
   and abs(_c0["payload_max"] - _c1["payload_max"]) <= 1e-6 * max(1.0, _c0["payload_max"]),
   f'{len({t for _p, t, _o in _ev2})} รอบ · {len(_ev2)} ครั้ง')
_ev3 = []
with ms.reporting(lambda p, t, to=None: _ev3.append((p, t, p if to is None else to)), 2, "คำนวณโมเดลตามการทดสอบ"):
    _m1 = ms.compare(_BXS, _BREC)
ok("เทียบผลวัด: แจ้งความคืบหน้าทีละรอบคำนวณ ร้อยละไม่ถอยหลัง · จบแล้วไม่แจ้งต่อ ผลเท่าเดิม",
   _steady(_ev3) and _ev3 and all("รอบที่" in t for _p, t, _o in _ev3) and ms._PROG["fn"] is None
   and _m1["status"] == _bcu["status"] and len(_m1["rows"]) == len(_bcu["rows"]), str(sorted({t for _p, t, _o in _ev3})))

print("\n[2.17] ข้อเสนอทางเลือก: น้ำหนักบรรทุกที่แนะนำ และเกณฑ์ที่ต้องขอปรับ")
_pr = tadv.get("proposal")
ok("หางลาก (แก้แบบแล้วยังไม่ผ่านข้อกำหนดน้ำหนัก): ผู้ช่วยให้ข้อเสนอทางเลือก บอกพิกัดเดิมและข้อที่ยังไม่ผ่าน",
   bool(_pr) and abs(_pr["rated"] - 3200.0) < 1e-6 and _pr["now"]["struct_ok"] and len(_pr["now"]["asks"]) >= 1
   and _pr["design"] == "แบบที่ผู้ช่วยแก้แล้ว" and not _pr["weighed"], str(_pr and [a["key"] for a in _pr["now"]["asks"]]))
_po = _pr["options"]
ok("ทางเลือกเรียง ก ข … ใบแรกเป็นใบที่แนะนำ (ไม่ต้องเปลี่ยนรถ/อุปกรณ์ก่อน แล้วจึงขนาดการปรับรวมน้อยที่สุด) พร้อมเหตุผล",
   len(_po) >= 2 and [o["letter"] for o in _po] == list("กขคงจฉ")[:len(_po)] and [o["recommended"] for o in _po] == [True] + [False] * (len(_po) - 1)
   and bool(_po[0].get("why")) and all((a["hard_n"], round(a["dev"], 2)) <= (b["hard_n"], round(b["dev"], 2)) for a, b in zip(_po, _po[1:])),
   str([(o["id"], o["payload"], len(o["asks"])) for o in _po]))
ok("ทุกทางเลือก: ความแข็งแรงผ่าน (คำนวณยืนยันที่น้ำหนักบรรทุกนั้น) · ลดกี่ กก. และกี่ % ตรงกับพิกัดเดิม",
   all(o["struct_ok"] and o["struct_util"] <= 1.0 + 1e-9 and not o["struct_fails"]
       and abs(o["cut_kg"] - (_pr["rated"] - o["payload"])) < 1e-6 and abs(o["cut_pct"] - 100.0 * o["cut_kg"] / _pr["rated"]) < 1e-6 for o in _po))
_cut = next(o for o in _po if o["id"] == "cut")
_keep = next(o for o in _po if o["id"] == "keep")
ok("ทางเลือก \"ลดน้ำหนักบรรทุก\": ต่ำกว่าพิกัดเดิม ข้อที่ขึ้นกับน้ำหนักบรรทุก (น้ำหนักรวม) ผ่าน · เหลือขอปรับเฉพาะข้อที่ลดน้ำหนักบรรทุกช่วยไม่ได้ (น้ำหนักหางเปล่า)",
   0 < _cut["payload"] < _pr["rated"] and [a["key"] for a in _cut["asks"]] == ["tare"]
   and _cut["gross_kg"] <= 4500.0 + 1e-6 and abs(_cut["gross_kg"] - _cut["tare_kg"] - _cut["payload"]) < 1.0
   and bool(_cut.get("limited_by")), f'{_cut["payload"]:.0f} กก. · รวม {_cut["gross_kg"]:.0f}')
ok("ทางเลือก \"คงน้ำหนักบรรทุก\": พิกัดเท่าเดิม ขอปรับข้อกำหนดน้ำหนักที่เกินทั้งหมด",
   abs(_keep["payload"] - _pr["rated"]) < 1e-6 and _keep["cut_kg"] == 0 and {a["key"] for a in _keep["asks"]} == {a["key"] for a in _pr["now"]["asks"]}
   and "gross" in {a["key"] for a in _keep["asks"]})
ok("เกณฑ์ที่ต้องขอปรับ: ค่าต่ำสุดเป็น กก. เต็มที่ต่ำที่สุดที่ยังผ่าน > เกณฑ์เดิม · ค่าที่เสนอปัดขึ้นทีละ 10 กก. (เผื่อไม่ถึง 10 กก.)",
   all(a["side"] == "upper" and a["limit"] < a["need"] <= a["propose"] and -0.051 < a["need"] - a["value"] < 1.0
       and abs(a["propose"] % 10) < 1e-9 and a["propose"] - a["need"] < 10 and abs(a["over"] - (a["value"] - a["limit"])) < 1e-6
       for o in _po for a in o["asks"]), str([(a["key"], round(a["value"]), a["need"], a["propose"]) for a in _keep["asks"]]))
ok("ตารางเทียบ: แถวพิกัดเดิมและทุกทางเลือก เรียงจากมากไปน้อย ทุกแถวมาจากการคำนวณ · บอกน้ำหนักส่วนประกอบที่ต้องลดถ้าไม่ขอปรับน้ำหนักหางเปล่า",
   _pr["table"][0]["tag"].startswith("พิกัดเดิม") and all(a["payload"] > b["payload"] for a, b in zip(_pr["table"], _pr["table"][1:]))
   and {round(o["payload"]) for o in _po} <= {round(t["payload"]) for t in _pr["table"]}
   and all(t["struct_util"] > 0 for t in _pr["table"])
   and _pr["tare_cut"] == float(math.ceil(next(a for a in _pr["now"]["asks"] if a["key"] == "tare")["over"])), str(len(_pr["table"])))
ok("ข้อความสำหรับคัดลอก: มีทางเลือก น้ำหนักที่แนะนำ เกณฑ์ที่ขอปรับ และหมายเหตุว่าเกณฑ์ความแข็งแรงไม่เสนอให้ผ่อน",
   "ทางเลือก ก (แนะนำ)" in _pr["text"] and f'{_cut["payload"]:,.0f} กก.' in _pr["text"] and "ขอปรับเป็นอย่างน้อย" in _pr["text"]
   and "หมายเหตุ" in _pr["text"] and _pr["text"] == assist.proposal_text(_pr))
_trp = _tr.get("proposal")
_tro = _trp["options"] if _trp else []
ok("เสริมของที่ผลิตแล้ว (ความแข็งแรงยังไม่ผ่านที่พิกัดเดิม): ไม่เสนอให้คงพิกัด · น้ำหนักบรรทุกที่แนะนำต่ำกว่าพิกัดและความแข็งแรงผ่าน บอกตัวจำกัด",
   bool(_trp) and not _trp["now"]["struct_ok"] and len(_trp["now"]["struct_fails"]) >= 1 and len(_tro) >= 1
   and all(o["id"] != "keep" and o["struct_ok"] and o["payload"] < _trp["rated"] for o in _tro)
   and bool(_tro[0].get("limited_by")) and _trp["table"][0]["struct_ok"] is False,
   str(_trp and [(o["id"], o["payload"]) for o in _tro]))
ok("แบบที่ผ่านทุกข้ออยู่แล้ว: ไม่มีข้อเสนอทางเลือก", fadv.get("proposal") is None and assist.proposal(fadv["spec"]) is None)
_fp = assist.proposal({"kind": "flat", "mesh": 150})
ok("แบบที่ยังไม่แก้ (พื้นเรียบตามแบบ ความแข็งแรงไม่ผ่าน): เสนอได้เฉพาะลดน้ำหนักบรรทุก ไม่ต้องขอปรับเกณฑ์ข้อใด · ระบุว่าเป็นแบบปัจจุบัน",
   bool(_fp) and _fp["design"] == "แบบปัจจุบัน" and not _fp["now"]["struct_ok"] and [o["id"] for o in _fp["options"]] == ["cut"]
   and _fp["options"][0]["asks"] == [] and 0 < _fp["options"][0]["payload"] < _fp["rated"] and "ไม่ต้องขอปรับ" in _fp["options"][0]["why"]
   and _fp["tare_cut"] is None, str(_fp and [(o["id"], o["payload"]) for o in _fp["options"]]))
_sh = {}
_ca = assist.capacity({"kind": "trailer", "mesh": 150}, ignore_fixed=True, cache=_sh)
_n1 = len(_sh)
_cb = assist.capacity({"kind": "trailer", "mesh": 150}, ignore_fixed=True, cache=_sh)
_cs = assist.capacity({"kind": "trailer", "mesh": 150}, ignore_fixed=True, cache=_sh, only=lambda k: k["part"] != "rule")
ok("น้ำหนักบรรทุกสูงสุด: ใช้ผลคำนวณร่วมกันได้ (รอบซ้ำไม่คำนวณใหม่ ผลเท่าเดิม) · คิดเฉพาะความแข็งแรงได้ค่าไม่น้อยกว่าคิดทุกข้อ",
   _n1 >= 2 and _cb["runs"] == 0 and abs(_ca["payload_max"] - _cb["payload_max"]) < 1e-9
   and _cs["payload_max"] >= _ca["payload_max"] - 1e-9, f'{_ca["payload_max"]:.0f} / {_cs["payload_max"]:.0f} · {_n1} รอบ')
_ak = assist._ask({"key": "ball_uniform", "what": "แรงกดลูกบอล", "value": 8.34, "limit": 15.0, "lower": 10.0, "unit": "%"})
_ac = assist._ask({"key": "cyl_lift", "what": "พิกัดกระบอก", "value": 5210.0, "limit": 5000.0, "unit": "กก."})
ok("เกณฑ์ที่มีขีดล่าง (แรงกดลูกบอล): ขอปรับขีดล่างลง ปัดทีละ 0.1 % ไปทางที่ผ่าน · พิกัดกระบอกจัดเป็นอุปกรณ์ที่ต้องเปลี่ยน ไม่ใช่เกณฑ์ที่ขอปรับ",
   _ak["side"] == "lower" and abs(_ak["limit"] - 10.0) < 1e-9 and abs(_ak["need"] - 8.3) < 1e-9 and abs(_ak["propose"] - 8.3) < 1e-9 and not _ak["equip"]
   and _ac["equip"] and _ac["side"] == "upper" and abs(_ac["propose"] - 5210.0) < 1e-9 and abs(_ac["need"] - 5210.0) < 1e-9 and "เปลี่ยนเป็นกระบอก" in assist._ask_txt(_ac))

print("\n[2.18] ปุ่มข้อเสนอทางเลือก: คิดจากแบบบนจอ แจ้งความคืบหน้า และไม่เสนอให้ขอปรับแรงกดลูกบอลติดลบ")
_ev4 = []
_tp = assist.proposal({"kind": "trailer", "mesh": 150}, progress=lambda p, t, to=None: _ev4.append((p, t, p if to is None else to)))
ok("ข้อเสนอทางเลือก: แจ้งรอบคำนวณและน้ำหนักบรรทุกที่ลอง ร้อยละไม่ถอยหลังและไม่เกิน 95 ก่อนจบ",
   _steady(_ev4) and len(_ev4) >= 3 and max(p for p, _t, _o in _ev4) <= 95.0 + 1e-9
   and all("รอบที่" in t and "กก." in t for _p, t, _o in _ev4), f'{len({t for _p, t, _o in _ev4})} รอบ')
_ups = [a for a in _tp["now"]["asks"] if a.get("uplift")]
ok("หางลากตามแบบ (ยังไม่ย้ายเพลา แรงกดลูกบอลติดลบ): จัดเป็นข้อที่ขอปรับเกณฑ์ไม่ได้ — ไม่มีทางเลือกใดให้ยอมรับหัวลากถูกยก",
   bool(_tp) and len(_ups) >= 1 and all(a["value"] <= 0 and a["side"] == "lower" and a["ball"] for a in _ups)
   and all(not a.get("uplift") for o in _tp["options"] for a in o["asks"])
   and (len(_tp["options"]) > 0 or len(_tp["blocked"]) >= 1), f'{len(_tp["options"])} ทาง · ติด {len(_tp["blocked"])} จุด')
ok("ติดแรงกดลูกบอล: จุดน้ำหนักบรรทุกที่ความแข็งแรงผ่านแต่ขอปรับไม่ได้อยู่ในตารางเทียบ · ข้อความบอกให้แก้ที่แบบก่อน",
   all(any(abs(t["payload"] - b["payload"]) < 1e-6 for t in _tp["table"]) for b in _tp["blocked"])
   and (len(_tp["options"]) > 0 or ("ขอปรับเกณฑ์ไม่ได้" in _tp["text"] and "แก้ที่แบบก่อน" in _tp["text"]))
   and "ขอปรับเป็นไม่เกิน -" not in _tp["text"], _tp["text"].splitlines()[-4][:60] if _tp["text"] else "")
ok("แบบที่ผู้ช่วยแก้แล้ว (แรงกดลูกบอลผ่าน): ไม่มีข้อที่ติด ทางเลือกเดิมยังอยู่ครบ",
   _pr["blocked"] == [] and all(not a.get("uplift") for a in _pr["now"]["asks"]) and len(_pr["options"]) >= 2)
_au = assist._ask({"key": "ball_empty", "what": "แรงกดลูกบอล — หางเปล่า", "value": -2.7, "limit": 15.0, "lower": 10.0, "unit": "%"})
ok("แรงกดลูกบอลติดลบ = หัวลากถูกยก: ข้อความไม่เสนอค่าที่ขอปรับ · ค่าบวกที่ต่ำกว่าขีดล่างยังขอปรับได้",
   _au["uplift"] and "ขอปรับเกณฑ์ไม่ได้" in assist._ask_txt(_au) and "เสนอ" not in assist._ask_txt(_au) and not _ak["uplift"] and _ak["ball"] and not _ac["ball"])

_a3 = assist._ask({"key": "ball_uniform", "what": "แรงกดลูกบอล — บรรทุกเต็ม", "value": 0.3, "limit": 15.0, "lower": 10.0, "unit": "%"})
_a6 = assist._ask({"key": "ball_uniform", "what": "แรงกดลูกบอล — บรรทุกเต็ม", "value": 0.6, "limit": 15.0, "lower": 10.0, "unit": "%"})
ok("แรงกดลูกบอลบวกแต่ต่ำกว่า 0.5 % (แทบไม่มีแรงกด): จัดเป็นขอปรับไม่ได้เช่นกัน · 0.6 % ยังขอปรับได้ (ขีดล่างใหม่ 0.6 %)",
   _a3["uplift"] and "เสนอ" not in assist._ask_txt(_a3) and not _a6["uplift"] and abs(_a6["propose"] - 0.6) < 1e-9
   and abs(assist.UPLIFT_PCT - 0.5) < 1e-9)
ok("ข้อเสนอจากแบบบนจอ: ระบุว่ายังไม่ผ่านผู้ช่วย มีข้อควรระวังในข้อความ · ไม่มีทางเลือก = ไม่บอกทางลดน้ำหนักหางเปล่า · ไม่อ้างว่าเหล็กโครงลดต่อไม่ได้",
   not _tp["advised"] and not _tp["fixed_design"] and "ข้อควรระวัง: ข้อเสนอนี้คิดจากแบบที่ยังไม่ได้ให้ผู้ช่วยแก้" in _tp["text"]
   and (len(_tp["options"]) > 0 or _tp["tare_cut"] is None) and "เหล็กโครงลดต่อไม่ได้" not in _tp["text"]
   and "ข้อควรระวัง" in _fp["text"] and not _fp["advised"])
ok("ข้อเสนอจากผู้ช่วย: ระบุว่าผู้ช่วยแก้แล้ว ไม่มีข้อควรระวังเรื่องยังไม่ได้แก้ · บอกว่าเหล็กโครงลดต่อไม่ได้เฉพาะแบบที่ผู้ช่วยแก้",
   _pr["advised"] and _pr["fixed_design"] and "ข้อควรระวัง" not in _pr["text"] and "เหล็กโครงลดต่อไม่ได้แล้ว" in _pr["text"]
   and _trp["advised"] and "ข้อควรระวัง" not in _trp["text"])

print("\n[2.20] ข้อเสนอที่ปรับน้อยที่สุด: ค่าต่ำสุดจริง · ขนาดการปรับเป็นร้อยละ · บันไดทางเลือก")
_rr = []
body._rule_row(_rr, "น้ำหนักหางเปล่า", 823.04, 750, "กก.", key="tare", src="empty")
body._rule_row(_rr, "แรงกดลูกบอล — หางเปล่า", 8.34, 15, "%", lower=10, key="ball_empty", src="empty")
body._rule_row(_rr, "แรงกดลูกบอล — บรรทุกเต็มแผ่เต็มพื้น", 9.2, 15, "%", lower=10, key="ball_uniform", src="uniform")
body._rule_row(_rr, "แรงกดลูกบอล — พาเลทตามที่กำหนด", 16.26, 15, "%", lower=10, key="ball_pallet", src="pallet")
body._rule_row(_rr, "น้ำหนักรวมรถ (GVM)", 3301.5, 3270, "กก.", key="gvm")
_as = {a["key"]: a for a in assist._asks(_rr)}
ok("ค่าต่ำสุดที่ขอปรับ: 823.04 กก. ขอ 823 กก. (เศษไม่เกิน 0.05 กก. ถือว่าเท่าเกณฑ์) เสนอ 830 กก. · ขนาดการปรับ = ร้อยละของเกณฑ์เดิม",
   abs(_as["tare"]["need"] - 823.0) < 1e-9 and abs(_as["tare"]["propose"] - 830.0) < 1e-9
   and abs(_as["tare"]["rel"] - 100.0 * 73 / 750) < 1e-6 and abs(_as["ball_min"]["rel"] - 17.0) < 1e-6, f'{_as["tare"]["rel"]:.2f} %')
ok("แรงกดลูกบอลหลายกรณีใช้เกณฑ์ข้อเดียวกัน: รวมเป็นขีดล่างหนึ่งข้อ (ค่าที่แย่สุดครอบทุกกรณี) และขีดบนหนึ่งข้อ บอกค่าทุกกรณี",
   sorted(_as) == ["ball_max", "ball_min", "gvm", "tare"] and abs(_as["ball_min"]["need"] - 8.3) < 1e-9 and len(_as["ball_min"]["cases"]) == 2
   and _as["ball_min"]["ball"] and _as["ball_max"]["side"] == "upper" and abs(_as["ball_max"]["need"] - 16.3) < 1e-9
   and "หางเปล่า 8.3 %" in assist._ask_txt(_as["ball_min"]), str(sorted(_as)))
ok("พิกัดของผู้ผลิตรถ (GVM พิกัดเพลา): ไม่ใช่เกณฑ์ที่ขอปรับเอง — ข้อความบอกให้ใช้รถพิกัดสูงกว่า",
   _as["gvm"]["vehicle"] and not _as["tare"]["vehicle"] and "ปรับเองไม่ได้" in assist._ask_txt(_as["gvm"]) and abs(_as["gvm"]["need"] - 3302.0) < 1e-9)
ok("ทุกทางเลือกบอกขนาดการปรับรวม = ร้อยละที่ลดน้ำหนักบรรทุก + ร้อยละที่ขอปรับของแต่ละเกณฑ์ และข้อที่ปรับมากสุด",
   all(abs(o["dev"] - (o["cut_pct"] + sum(a["rel"] for a in o["asks"]))) < 1e-6
       and abs(o["dev_max"] - max([o["cut_pct"]] + [a["rel"] for a in o["asks"]])) < 1e-6 for o in _po)
   and "ปรับรวมน้อยที่สุด" in _po[0]["best"] and "ปรับรวมน้อยที่สุด" in _po[0]["why"], str([(o["id"], round(o["dev"], 1)) for o in _po]))
ok("ไม่มีทางเลือกที่ถูกครอบ: ทางที่ลดน้ำหนักบรรทุกมากกว่าต้องขอปรับน้อยข้อกว่าหรือน้อยกว่าอย่างน้อยหนึ่งข้อ",
   all(a["payload"] <= b["payload"] or len(a["asks"]) > len(b["asks"]) or any(
       x["rel"] > next((y["rel"] for y in b["asks"] if y["key"] == x["key"]), -1.0) + 1e-9 for x in a["asks"])
       for a in _po for b in _po if a is not b))
ok("ข้อที่ไม่ขึ้นกับน้ำหนักบรรทุก (น้ำหนักหางเปล่า) ถูกระบุ · บอกผลของการลดน้ำหนักบรรทุกทุก 10 กก. ต่อข้อที่ไม่ผ่าน (น้ำหนักรวมลด 10 กก.)",
   all(a["always"] == (a["key"] == "tare") for o in _po for a in o["asks"]) and "น้ำหนักหางเปล่า" in _pr["always"]
   and abs(next(q["per10"] for q in _pr["rates"] if q["key"] == "gross") + 10.0) < 0.01
   and abs(next(q["per10"] for q in _pr["rates"] if q["key"] == "tare")) < 0.01 and "ลดน้ำหนักบรรทุกทุก 10 กก." in _pr["text"], str(_pr["always"]))
ok("น้ำหนักบรรทุกของทางเลือก \"ลด\" มากที่สุดเท่าที่ผ่านจริง: เพิ่มอีก 10 กก. น้ำหนักรวมเกินเกณฑ์",
   _cut["gross_kg"] + 10.0 > 4500.0 + body.RULE_TOL_KG, f'{_cut["gross_kg"]:.1f}')
ok("ข้อความ: มีสรุปเทียบทางเลือกพร้อมขนาดการปรับ และหมายเหตุว่าค่าที่ขอคือค่าต่ำสุด",
   "สรุปเทียบทางเลือก" in _pr["text"] and "% ของเกณฑ์เดิม" in _pr["text"] and "ค่าต่ำสุดที่ทำให้ผ่าน" in _pr["text"])
_rc = []
body._rule_row(_rc, "แรงกระบอกที่ต้องใช้ — เริ่มยกดั้มพ์ บรรทุกเต็มพิกัด (× 1.2)", 2614.2, 1200, "กก.", key="cyl_lift")
body._rule_row(_rc, "แรงกระบอกที่ต้องใช้ — เริ่มยก ของกองค่อนท้าย (× 1.2)", 1361.0, 1200, "กก.", key="cyl_lift_rear")
_cy = assist._asks(_rc)
ok("แรงกระบอกสองกรณีเทียบกับกระบอกตัวเดียวกัน: รวมเป็นข้อเดียวที่ค่าครอบทุกกรณี (ไม่นับเป็นขอปรับสองข้อ) บอกค่าทั้งสองกรณี",
   len(_cy) == 1 and _cy[0]["key"] == "cyl" and _cy[0]["equip"] and abs(_cy[0]["need"] - 2615.0) < 1e-9 and len(_cy[0]["cases"]) == 2
   and "1,361 กก." in assist._ask_txt(_cy[0]) and "ไม่ใช่เกณฑ์ที่ขอปรับ" in assist._ask_txt(_cy[0]), str([a["key"] for a in _cy]))
_ds = body.normalize({"kind": "dump", "mesh": 150})
_ds["lift"]["cyl_cap_kg"] = 2000
_dp = assist.proposal(_ds)
_dk = {o["id"]: o for o in _dp["options"]}
ok("ดั้มพ์กระบอกเล็กเกิน: มีทั้งทางลดน้ำหนักบรรทุก (ไม่ต้องเปลี่ยนกระบอก) และทางคงพิกัดแล้วเปลี่ยนกระบอก — เทียบด้วยขนาดการปรับ",
   {"cut", "keep"} <= set(_dk) and _dk["cut"]["asks"] == [] and [a["key"] for a in _dk["keep"]["asks"]] == ["cyl"]
   and all(o["hard_n"] == 0 for o in _dp["options"]) and _dp["now"]["struct_ok"]
   and all(round(a["dev"], 2) <= round(b["dev"], 2) for a, b in zip(_dp["options"], _dp["options"][1:])),
   str([(o["id"], o["payload"], round(o["dev"], 1)) for o in _dp["options"]]))
ok("ทางเลือกที่ผ่านพอดีเกณฑ์: บอกข้อที่ผ่านแบบเฉียดและเผื่อที่เหลือ (ค่าประมาณจากโมเดล ของจริงอาจเกิน)",
   len(_dk["cut"]["tight"]) >= 1 and all(0 <= q["left"] < 0.05 * q["limit"] + 1e-6 and q["est"] for q in _dk["cut"]["tight"])
   and "ผ่านแบบเฉียดเกณฑ์" in _dp["text"] and _dk["keep"]["tight"] == [], str([(q["key"], round(q["left"])) for q in _dk["cut"]["tight"]]))
_vr = []
body._rule_row(_vr, "น้ำหนักรวมรถ (GVM)", 3301.5, 3270, "กก.", key="gvm")
body._rule_row(_vr, "แรงกระบอกที่ต้องใช้ — เริ่มยกดั้มพ์", 2100.0, 2000, "กก.", key="cyl_lift")
_vq = {a["key"]: a for a in assist._asks(_vr)}
ok("ข้อที่ตกลงกันเองไม่ได้นับเฉพาะพิกัดของผู้ผลิตรถ (กระบอกยกเป็นอุปกรณ์ที่โรงงานเลือกเอง)",
   _vq["gvm"]["vehicle"] and not _vq["cyl"]["vehicle"] and _vq["cyl"]["equip"]
   and sum(1 for a in _vq.values() if a.get("vehicle")) == 1)
ok("ตารางเทียบมีเฉพาะจุดที่มีความหมาย (พิกัดเดิม · ทางเลือก · จุดที่ติด) — ไม่เติมค่ากลางที่ไม่ใช่ทางเลือก",
   all(t["tag"] for t in _pr["table"]) and all(t["tag"] for t in _tp["table"]) and all(t["tag"] for t in _dp["table"])
   and len(_pr["table"]) <= 1 + len(_po) and {o["payload"] for o in _po} <= {t["payload"] for t in _pr["table"]},
   str([t["tag"] for t in _pr["table"]]))
ok("หางลากที่แรงกดลูกบอลติดลบ: ข้อเสนอบอกตำแหน่งชุดเพลาที่ทำให้ผ่าน (ช่วงและระยะที่ต้องย้าย) แทนคำว่า \"ย้ายเพลา\" เฉย ๆ",
   "ศูนย์ชุดเพลาต้องอยู่ที่" in _tp["axle_hint"] and _tp["axle_hint"] in _tp["text"] and _pr["axle_hint"] == "" and _dp["axle_hint"] == "",
   _tp["axle_hint"][:60])
_c4 = assist.capacity(_ds, ignore_fixed=True)
ok("น้ำหนักบรรทุกสูงสุด: สถานะที่รายงานเป็นของน้ำหนักบรรทุกที่คำนวณยืนยันจริง · เพิ่มอีก 10 กก. ไม่ผ่าน",
   _c4["status_at_max"] != "fail" and abs(_c4["payload_max"] - _dk["cut"]["payload"]) < 1e-6
   and any(k["status"] == "fail" for k in body.analyze(assist._scaled(_ds, _c4["payload_max"] + 10, _ds["payload_kg"]),
                                                      detail=False, bounds=False)["rules"]), f'{_c4["payload_max"]:.0f} กก.')

print("\n[2.20-2] ผู้ช่วยแก้แบบ: ถอดเหล็กที่ใส่เกิน · กู้กรณีที่เคยยอมแพ้ · บอกเหตุที่ทำไม่ได้")
ok("คานกระบอกยกเต็มขนาดแล้วยังไม่ผ่าน: ผู้ช่วยรู้ว่าต้องไปแก้ที่คานยาว", assist.HELPERS.get("cyl") == ["rail"])
ok("นับชั้นของหน้าตัดประกอบ: ชิ้นเดียว = 1 · มีแผ่นเสริม = 2", assist._layers("box 100x50x3.2") == 1
   and assist._layers("box 100x50x3.2 + flat 50x6") == 2, str(assist._layers("box 100x50x3.2 + flat 50x6")))
_t3 = assist.advise({"kind": "trailer", "mesh": 120, "rules": {"gross_max": 5500, "tare_max": 1600}}, mode="retrofit")
ok("หางลาก งานเสริม (เดิมเพิ่มเหล็กแล้วยังต้องลดน้ำหนักบรรทุก): ผ่านที่พิกัดเดิม ไม่ต้องลดน้ำหนักบรรทุก",
   _t3["after"]["fails"] == 0 and not _t3.get("fallback") and abs(_t3["spec"]["payload_kg"] - 3200) < 1e-6,
   f'{_t3["before"]["fails"]}→{_t3["after"]["fails"]} · +{_t3["after"]["body_kg"] - _t3["before"]["body_kg"]:.1f} กก. · {_t3["runs"]} รอบ')
ok("หลังแก้ผ่านแล้ว ผู้ช่วยลองถอดเหล็กที่ใส่เกินออก และรายงานว่าลองกี่ครั้ง ถอดได้กี่รายการ กี่กิโลกรัม",
   set(_t3["polish"]) == {"n", "kg", "tries"} and _t3["polish"]["tries"] >= _t3["polish"]["n"] >= 1 and _t3["polish"]["kg"] > 0,
   str(_t3["polish"]))
ok("ใบสั่งงานบอกจำนวนชิ้นและความยาวแนวเชื่อมรวม (ให้ช่างและผู้จัดการเห็นปริมาณงานจริง)",
   _t3["work"]["pieces"] >= 1 and _t3["work"]["weld_m"] > 0 and f'{_t3["work"]["pieces"]} ชิ้น' in assist.designer_text(_t3["spec"], _t3),
   str((_t3["work"]["pieces"], _t3["work"]["weld_m"])))
ok("ทางแก้ทุกข้อบอกชิ้นส่วนที่ต้องแก้ (path) ให้หน้าจอชี้บนโมเดล 3 มิติได้ (2.22)",
   bool(_t3["changes"]) and all("." in str(c.get("path") or "") for c in _t3["changes"]), str([c.get("path") for c in _t3["changes"]]))
_d3 = assist.advise({"kind": "dump", "mesh": 100, "payload_kg": 4000, "lift": {"cyl_cap_kg": 6000}})
ok("ดั้มพ์ 4,000 กก. (เดิมติดที่คานรับกระบอกแล้วยอมแพ้): แก้จนโครงสร้างผ่านทุกข้อ",
   _d3["after"]["fails"] == 0 and _d3["before"]["fails"] > 0, f'{_d3["before"]["fails"]}→{_d3["after"]["fails"]} · {_d3["runs"]} รอบ')
_f2 = assist.advise({"kind": "flat", "mesh": 100, "payload_kg": 3000}, mode="retrofit")
ok("งานเสริมที่ทำไม่ได้จริง: บอกเหตุที่ติด (แผ่นพื้นเปลี่ยนไม่ได้ในงานที่ผลิตแล้ว) ไม่ใช่ \"ลองครบทุกทางแล้ว\" และบอกน้ำหนักที่บรรทุกได้",
   _f2["after"]["fails"] == 0 or (any("งานที่ผลิตแล้วเปลี่ยนความหนาแผ่นไม่ได้" in n_ for n_ in _f2["notes"]) and (_f2.get("fallback") or {}).get("payload_max", 0) > 0),
   str([n_[:60] for n_ in _f2["notes"]][:2]))

print("\n[2.26] ผู้ช่วยแก้ความแข็งแรงก่อน · ข้อกำหนดน้ำหนักเป็นข้อเสนอแนะแยก")
ok("ผลของผู้ช่วยตัดสินความแข็งแรงแยกจากข้อกำหนดน้ำหนัก: หางลากตามแบบ ความแข็งแรงหลังแก้ไม่มีข้อไม่ผ่านเพิ่ม · น้ำหนักหางเปล่าที่เกินไปอยู่ในบันทึกน้ำหนัก ไม่ปนกับบันทึกโครง",
   tadv["after"]["struct_fails"] <= 1 and tadv["after"]["rule_fails"] >= 1 and tadv["before"]["struct_status"] == "fail"
   and not any("หางเปล่า" in n_ for n_ in tadv["notes"]) and any(r_["key"] == "tare" and r_["status"] == "fail" and r_["before"] for r_ in tadv["rules"])
   and "ข้อกำหนดน้ำหนักที่ยังไม่ผ่าน (ข้อเสนอแนะแยก" in tadv["text"], str(tadv["after"]))
# น้ำหนักเกินเกณฑ์ต้องไม่ทำให้ผู้ช่วยเสริมเหล็กน้อยลง: เกณฑ์น้ำหนักหางเปล่าที่เข้มมาก ได้ทางแก้ความแข็งแรงชุดเดียวกับตอนไม่มีเกณฑ์นั้น
_w0 = assist.advise({"kind": "trailer", "mesh": 120, "rules": {"tare_max": 1080}})
ok("เกณฑ์น้ำหนักเข้ม (หางเปล่าไม่เกิน 1,080 กก.): ผู้ช่วยยังเสริมจนความแข็งแรงผ่านเท่ากับตอนไม่มีเกณฑ์นี้ — น้ำหนักโครงหลังแก้เท่ากัน",
   _w0["after"]["struct_fails"] == tadv["after"]["struct_fails"] and abs(_w0["after"]["body_kg"] - tadv["after"]["body_kg"]) < 0.5
   and [c_["to"] for c_ in _w0["changes"]] == [c_["to"] for c_ in tadv["changes"]],
   f'{_w0["after"]["body_kg"]:.1f} / {tadv["after"]["body_kg"]:.1f} กก.')
ok("ลดขนาดชิ้นไม่ได้อีก: ไม่มีแบบข้อเสนอแนะน้ำหนัก บอกว่าไม่มีทาง · ยังมีข้อเสนอทางเลือก (ลดพิกัด/ขอปรับเกณฑ์)",
   _w0["weight"]["plan"] is None and _w0["weight"]["note"] == "none" and _w0["weight"]["fails"] >= 1 and bool(_w0.get("proposal") or _w0.get("fallback")))
# แบบที่แข็งแรงเกินจำเป็นและน้ำหนักเกินเกณฑ์เล็กน้อย: ทางแก้ความแข็งแรงไม่มีอะไรต้องทำ · ข้อเสนอแนะน้ำหนักเสนอลดขนาดชิ้นที่เหลือกำลัง
_ws = copy.deepcopy(tadv["spec"])
_ws["cross"]["sec"] = "box 100x50x3"
_wt = next(q["value"] for q in body.analyze(_ws, detail=False, bounds=False)["rules"] if q["key"] == "tare")
_ws["rules"] = {**(_ws.get("rules") or {}), "tare_max": round(_wt - 12)}
_w1 = assist.advise(_ws)
_wp = _w1["weight"]["plan"]
ok("แบบแข็งแรงเกินจำเป็น น้ำหนักหางเปล่าเกิน 12 กก.: ขั้นความแข็งแรงไม่เปลี่ยนแบบ (ไม่ลดเหล็กเอง) · ข้อเสนอแนะน้ำหนักเป็นแบบแยกให้เลือก",
   not _w1["changes"] and _w1["spec"] is None and _w1["after"]["struct_status"] != "fail" and _wp is not None, str(_w1["weight"]["note"]))
ok("แบบข้อเสนอแนะน้ำหนัก: ลดขนาดชิ้นที่เหลือกำลัง ติดป้ายเป็นข้อที่ทำเพิ่ม · คำนวณยืนยันแล้วความแข็งแรงยังไม่มีข้อไม่ผ่าน · น้ำหนักหางเปล่าผ่าน · โครงเบาลง",
   bool(_wp) and _wp["extra_n"] >= 1 and all(c_["extra"] and c_["kind"] == "trim" for c_ in _wp["changes"]) and _wp["after"]["struct_fails"] == 0
   and not any(r_["key"] == "tare" and r_["status"] == "fail" for r_ in _wp["rules"]) and _wp["after"]["body_kg"] < _w1["after"]["body_kg"] - 5
   and _wp["spec"]["cross"]["sec"] != _ws["cross"]["sec"] and bool(_wp["work"]) and "ลดน้ำหนัก" in _wp["text"],
   str(_wp and [(c_["part"], c_["to"]) for c_ in _wp["changes"]]))
ok("ข้อความส่งผู้เขียนแบบของแบบแก้ความแข็งแรง: บอกข้อกำหนดน้ำหนักเป็นหัวข้อแยก พร้อมสรุปข้อเสนอแนะ",
   "ข้อเสนอแนะแยก" in _w1["text"] and "ข้อเสนอแนะ: ทำเพิ่ม" in _w1["text"])

print("\n[2.27] ผู้ช่วยความแข็งแรง: ระบบแยก น้ำหนักโครงและน้ำหนักบรรทุกไม่มีเกณฑ์ตัดสิน")
_s0 = assist.advise({"kind": "trailer", "mesh": 120, "rules": {"tare_max": 1080}}, focus="strength")
ok("ผู้ช่วยความแข็งแรง (หางลาก เกณฑ์หางเปล่าเข้มมาก): ผลตัดสินจากความแข็งแรงอย่างเดียว — ไม่มีข้อกำหนดน้ำหนักในรายการ ไม่มีบันทึกเรื่องน้ำหนัก ไม่มีแบบข้อเสนอแนะน้ำหนัก",
   _s0["focus"] == "strength" and _s0["after"]["status"] != "fail" and _s0["after"]["fails"] == 0 and _s0["after"]["rule_fails"] == 0
   and not any(r_["key"] in ("tare", "gross") for r_ in _s0["rules"]) and not any(x_["part"] == "rule" and "น้ำหนัก" in x_["what"] for x_ in _s0["items"])
   and _s0["weight"] is None and not _s0["rule_notes"] and not _s0.get("proposal"), str(_s0["after"]))
ok("ผู้ช่วยความแข็งแรง: ได้ทางแก้ชุดเดียวกับผู้ช่วยแก้แบบขั้นความแข็งแรง (เกณฑ์น้ำหนักไม่มีผลกับเหล็กที่เสริม)",
   [(c_["part"], c_["to"]) for c_ in _s0["changes"]] == [(c_["part"], c_["to"]) for c_ in _w0["changes"]],
   str([c_["to"] for c_ in _s0["changes"]]))
_wi = _s0["weight_info"]
ok("น้ำหนักแสดงเป็นข้อมูลต่างหาก: โครง ก่อน → หลังแก้ · น้ำหนักบรรทุกที่ใช้คำนวณ (ไม่เปลี่ยน) · หางเปล่า/น้ำหนักรวม · บอกเกณฑ์ที่ไม่ถูกตรวจ",
   len(_wi["rows"]) == 4 and abs(_wi["rows"][0]["after"] - _s0["after"]["body_kg"]) < 0.01 and _wi["rows"][1]["before"] == _wi["rows"][1]["after"] == 3200.0
   and abs((_wi["rows"][2]["after"] - _wi["rows"][2]["before"]) - (_wi["rows"][0]["after"] - _wi["rows"][0]["before"])) < 0.5
   and _wi["skipped"] == ["น้ำหนักหางเปล่า", "น้ำหนักรวมบรรทุกเต็มพิกัด"], str(_wi["skipped"]))
ok("แบบที่ส่งกลับยังมีเกณฑ์น้ำหนักเดิมครบ (พักไว้เฉพาะตอนคำนวณ) — วิเคราะห์ใหม่ตามปกติแล้วข้อกำหนดน้ำหนักถูกตรวจและแสดงแยก",
   _s0["spec"]["rules"]["tare_max"] == 1080 and _s0["spec"]["rules"]["gross_max"] == 4500
   and any(q["key"] == "tare" and q["status"] == "fail" for q in body.analyze(_s0["spec"], detail=False, bounds=False)["rules"]))
ok("ข้อความส่งผู้เขียนแบบบอกว่าเป็นผลเฉพาะความแข็งแรง ไม่ได้ตรวจข้อกำหนดน้ำหนัก",
   "เฉพาะความแข็งแรง ไม่ได้ตรวจข้อกำหนดน้ำหนัก" in _s0["text"].splitlines()[0] and "ข้อกำหนดน้ำหนักที่ยังไม่ผ่าน" not in _s0["text"])
ok("ผู้ช่วยแก้แบบเดิม (focus ปกติ) ไม่เปลี่ยน: ยังตรวจข้อกำหนดน้ำหนักและไม่มีตารางน้ำหนักแบบข้อมูล",
   _w0["focus"] == "all" and "weight_info" not in _w0 and _w0["after"]["rule_fails"] >= 1)

print("\n[2.28] ผู้ช่วยความแข็งแรงสองแบบ: ย้ายชุดเพลาได้ / คงชุดเพลา (แรงกดลูกบอลเป็นข้อมูล)")
_b0 = assist.advise({"kind": "trailer", "mesh": 120}, focus="strength", ball="info")
_bw = _b0["weight_info"]
_bb = [r_ for r_ in _bw["rows"] if r_.get("unit") == "%"]
ok("แบบคงชุดเพลา: ไม่ย้ายชุดเพลา และแรงกดลูกบอลไม่อยู่ในรายการตัดสิน (ไม่มีแถวลูกบอลในรายการตรวจ ไม่นับเป็นข้อไม่ผ่าน)",
   _b0["ball"] == "info" and not any("เพลา" in c_["part"] for c_ in _b0["changes"]) and _b0["after"]["rule_fails"] == 0
   and not any("ลูกบอล" in x_["what"] for x_ in _b0["items"]) and not any(str(r_["key"]).startswith("ball_") for r_ in _b0["rules"])
   and (_b0["spec"] is None or _b0["spec"]["tow"]["axle_x"] == body.defaults("trailer")["tow"]["axle_x"]),
   str([c_["part"] for c_ in _b0["changes"]]))
ok("แบบคงชุดเพลา: แรงกดลูกบอลทุกกรณีแสดงเป็นข้อมูล (ก่อน → หลังแก้ เป็น %) บอกว่าอยู่นอกช่วงและหัวลากถูกยก · ระบุช่วงที่ไม่ถูกตรวจ",
   len(_bb) == 3 and all(r_["out"] and r_["uplift"] and r_["after"] < 0 for r_ in _bb) and any("แรงกดลูกบอล 10–15 %" in x_ for x_ in _bw["skipped"])
   and all(r_.get("unit") == "กก." for r_ in _bw["rows"] if r_ not in _bb), str([(r_["what"], round(r_["after"], 1)) for r_ in _bb]))
ok("แบบคงชุดเพลาแล้วความแข็งแรงยังไม่ผ่าน: บอกตรง ๆ ว่าคงชุดเพลาไว้ และแนะนำแบบที่ย้ายชุดเพลาได้ · ข้อความส่งผู้เขียนแบบบอกขอบเขต",
   _b0["after"]["struct_fails"] >= 1 and any("คงตำแหน่งชุดเพลา" in x_ and "ย้ายชุดเพลาได้" in x_ for x_ in _b0["notes"])
   and "คงตำแหน่งชุดเพลา" in _b0["text"].splitlines()[0] and not _b0.get("proposal"), str(_b0["after"]))
ok("แบบย้ายชุดเพลาได้ (ค่าเริ่มต้น) ไม่เปลี่ยน: ยังย้ายชุดเพลาและตรวจแรงกดลูกบอล · รถที่ไม่ใช่หางลากไม่มีแบบคงชุดเพลา",
   _s0["ball"] == "fix" and any("เพลา" in c_["part"] for c_ in _s0["changes"])
   and assist.advise({"kind": "flat", "mesh": 150}, focus="strength", ball="info", max_runs=3)["ball"] == "fix")
_br = body.analyze({"kind": "trailer", "mesh": 150}, detail=False, bounds=False)["rules"]
ok("ป้ายของแถวแรงกดลูกบอลคือ \"ข้อกำหนดการลาก\" ไม่ใช่ \"ข้อกำหนดน้ำหนัก\" · แถวน้ำหนัก (กก.) ยังเป็น \"ข้อกำหนดน้ำหนัก\"",
   all(q["label"] == ("ข้อกำหนดการลาก" if str(q["key"]).startswith("ball_") else "ข้อกำหนดน้ำหนัก") for q in _br if q["status"] != "info")
   and sum(1 for q in _br if q["label"] == "ข้อกำหนดการลาก") == 3)

print("\n[2.30] จุดต่อคันลาก: แขนหักมุมแนบใต้คานยาว และคานยาวที่ชิดขอบพื้น")


def _tr30(**kw):
    s_ = body.defaults("trailer")
    s_["mesh"] = 150
    for k_, v_ in kw.items():
        a_, b_ = k_.split("__")
        s_[a_] = {**s_[a_], b_: v_}
    return s_


def _u30(r_, part, case=None):
    return max((k_["util"] for c_ in r_["cases"] if case in (None, c_["key"]) for k_ in c_["checks"] if k_["part"] == part and k_["status"] != "info"), default=0.0)


_r30a = body.analyze(_tr30(), detail=False, bounds=False)
_r30b = body.analyze(_tr30(tow__lap_x=0), detail=False, bounds=False)
_b30 = lambda r_: [q["value"] for q in r_["rules"] if str(q["key"]).startswith("ball_")]
ok("แขนคันลากแบบแนบใต้คานยาว (tow.lap_x) คำนวณได้ และแรงกดลูกบอลแทบไม่เปลี่ยนจากแขนตรง (สมดุลทั้งคันเท่าเดิม ต่างแค่น้ำหนักแขนที่ยาวขึ้น)",
   len(_b30(_r30b)) == 3 and all(abs(a_ - b_) < 0.6 for a_, b_ in zip(_b30(_r30a), _b30(_r30b))) and _u30(_r30b, "drawbar") > 0,
   str([round(v_, 2) for v_ in _b30(_r30a) + _b30(_r30b)]))
ok("แขนแนบใต้คานยาว: แขนยาวกว่าแขนตรง น้ำหนักโครงในโมเดลจึงเพิ่มเล็กน้อย (มากกว่า 0 ไม่ถึง 25 กก.)",
   0.0 < _r30b["mass"]["body_kg"] - _r30a["mass"]["body_kg"] < 25,
   str(round(_r30b["mass"]["body_kg"] - _r30a["mass"]["body_kg"], 2)))
try:
    body.normalize(_tr30(tow__lap_x=900))
    _e30 = ""
except ValueError as e_:
    _e30 = str(e_)
ok("จุดเริ่มแนบต้องอยู่หน้าจุดยึดปลายคันลาก: ค่าที่เกินถูกปฏิเสธพร้อมบอกช่อง · ช่องว่าง = แขนตรงแบบเดิม",
   "แนบใต้คานยาว" in _e30 and "lap_x" not in body.normalize(_tr30(tow__lap_x=""))["tow"], _e30[:80])
ok("คานยาวห่างขอบพื้นไม่ถึง 25 มม. คิดว่าอยู่ใต้ขอบพื้น · ห่างมากกว่านั้นใช้ตามที่กรอก",
   abs(body.rail_y({"W": 1682, "rails": {"spacing": 1674}}) - 841.0) < 1e-9 and abs(body.rail_y({"W": 1682, "rails": {"spacing": 1600}}) - 800.0) < 1e-9
   and abs(body.rail_y({"W": 1800, "rails": {"spacing": 1800}}) - 900.0) < 1e-9)
_r30c = body.analyze(_tr30(rails__spacing=1800), detail=False, bounds=False)
_r30d = body.analyze(_tr30(rails__spacing=1792), detail=False, bounds=False)
ok("คานยาวห่างขอบพื้น 4 มม. ให้ผลแผ่นพื้นเท่ากับคานยาวใต้ขอบพื้นพอดี (ไม่มีแถบแผ่นพื้นแคบในตารางที่ทำให้ความเค้นสูงเกินจริง)",
   abs(_u30(_r30c, "floor") - _u30(_r30d, "floor")) < 0.02 * max(_u30(_r30c, "floor"), 0.01) and abs(_u30(_r30c, "cross") - _u30(_r30d, "cross")) < 0.02 * max(_u30(_r30c, "cross"), 0.01),
   f"{_u30(_r30c, 'floor'):.3f} {_u30(_r30d, 'floor'):.3f}")

print("\n[2.31] โครงคันลาก: ค้ำระหว่างแขน คานขวางหน้า คานกลางโครงบน และแผ่นประกบ")
import math as _m31                                   # noqa: E402


def _tr31(**tow):
    s_ = _tr30()
    s_["rails"] = {"sec": "box 100x50x3", "spacing": 1712, "stacked": True, "mat": "SS400"}
    s_["lower"] = {"sec": "box 100x50x2.3", "x": [0, 700, 1500, 2540, 3600, 4700, 5700], "mat": "SS400"}
    s_["tow"] = {**s_["tow"], "lap_x": -40, "axle_x": 3300, **tow}
    return s_


def _err31(spec):
    try:
        body.normalize(spec)
        return ""
    except ValueError as e_:
        return str(e_)


_dk31 = lambda r_: next(g_["kg"] for g_ in r_["mass"]["groups"] if g_["group"] == "drawbar")
_BR31 = {"brace_x": [-1000, -300], "brace_sec": "box 50x50x2.3"}
_r31a = body.analyze(_tr31(), detail=False, bounds=False)
_r31b = body.analyze(_tr31(**_BR31), detail=False, bounds=False)
_r31c = body.analyze(_tr31(**_BR31, cross_front="box 100x50x2.3"), detail=False, bounds=False)
_r31d = body.analyze(_tr31(**_BR31, cross_front="box 100x50x2.3", center="box 50x50x3"), detail=False, bounds=False)
_d31 = [_dk31(b_) - _dk31(a_) for a_, b_ in ((_r31a, _r31b), (_r31b, _r31c), (_r31c, _r31d))]
ok("ชิ้นใหม่ของโครงคันลากเข้าโมเดลเป็นคาน: น้ำหนักกลุ่มคันลากเพิ่มตามความยาวจริงของ ค้ำ 2 ตัว · คานขวางหน้า · คานกลางโครงบน",
   5.0 < _d31[0] < 9.0 and 7.5 < _d31[1] < 10.0 and 2.0 < _d31[2] < 4.0, str([round(v_, 2) for v_ in _d31]))
ok("ใส่ชิ้นใหม่แล้วโมเดลยังสมดุล และแรงกดลูกบอลเปลี่ยนตามน้ำหนักชิ้นที่เพิ่มเท่านั้น (ไม่ถึง 1 % ของน้ำหนักรวม)",
   max(c_["unbalance"] for c_ in _r31d["cases"]) < 0.02 and all(abs(a_ - b_) < 1.0 for a_, b_ in zip(_b30(_r31a), _b30(_r31d))),
   str([round(v_, 2) for v_ in _b30(_r31a) + _b30(_r31d)]))
ok("ไม่กรอกแผ่นประกบ = ยึดแข็งตลอดช่วงที่แนบ (เหมือนเชื่อมตลอดแนว) และบอกไว้ในสมมติฐาน · แขนตรงแบบเดิมไม่มีข้อนี้",
   _r31a["tow_joint"]["bolted"] is False and any(a_["k"] == "tow_joint" and "เชื่อมตลอดแนว" in a_["t"] for a_ in _r31a["assumptions"])
   and "tow_joint" not in _r30a)
_r31e = body.analyze(_tr31(**_BR31, cross_front="box 100x50x2.3", clamp_x=[300]), detail=False, bounds=False)
_j31 = _r31e["tow_joint"]
_e31 = []
for c_ in _r31e["cases"]:
    f_ = sum(q_["kg"] for q_ in c_["trailer"]["joint"]["rows"]) / c_["factor"]
    _e31.append(abs(f_ + c_["trailer"]["ball_kg"] - _dk31(_r31e)))
ok("แผ่นประกบ: แรงดิ่งที่จุดยึดทุกจุดรวมกัน = น้ำหนักโครงคันลาก − แรงที่ลูกบอลรับ ทุกกรณีโหลด (สมดุลของโครงคันลากทั้งชิ้น)",
   len(_e31) >= 5 and max(_e31) < 3.0, str([round(v_, 2) for v_ in _e31]))
_c31 = next(c_ for c_ in _r31e["cases"] if c_["key"] == "uniform")
_q31 = _c31["trailer"]["joint"]["rows"]
_cl31 = sum(q_["kg"] for q_ in _q31 if q_["kind"] == "clamp")
_lev31 = _c31["trailer"]["ball_kg"] * 1556 / 300
ok("แผ่นประกบ: หัวลากกดลูกบอล → แผ่นประกบถูกดึง ผิวสัมผัสหน้าแผ่นประกบถูกกด และแรงดึงรวมอยู่ในระดับค่าคานงัด (แรงลูกบอล × ระยะหัวลาก ÷ ระยะแผ่นประกบ)",
   _c31["trailer"]["ball_kg"] > 50 and all(q_["kg"] > 0 for q_ in _q31 if q_["kind"] == "clamp")
   and all(q_["kg"] <= 1e-6 for q_ in _q31 if q_["kind"] == "seat") and all(q_["kg"] < -1 for q_ in _q31 if q_["x"] == 0)
   and 0.75 * _lev31 < _cl31 < 1.6 * _lev31 and _j31["bolted"] and _j31["clamp_pull"]["x"] == 300 and _j31["bear_pull"] is None
   and "ไม่ได้ตรวจสลักเกลียว" in _j31["text"], f"{_cl31:.0f} {_lev31:.0f}")
_r31f = body.analyze(_tr31(**_BR31, cross_front="box 100x50x2.3", clamp_x=[300, 650]), detail=False, bounds=False)
ok("แผ่นประกบสองชุด: แรงดึงที่แผ่นประกบจุดที่มากที่สุดลดลงจากชุดเดียว (คานงัดยาวขึ้น)",
   _r31f["tow_joint"]["clamp_pull"]["kg"] < 0.8 * _j31["clamp_pull"]["kg"],
   f'{_r31f["tow_joint"]["clamp_pull"]["kg"]:.0f} {_j31["clamp_pull"]["kg"]:.0f}')
_r31g = body.analyze(_tr31(clamp_x=[300], axle_x=2540), detail=False, bounds=False)
_g31u = next(c_ for c_ in _r31g["cases"] if c_["key"] == "uniform")["trailer"]
ok("แผ่นประกบ: แรงกดลูกบอลติดลบ → ผิวสัมผัสหน้าแผ่นประกบแยกออก (ไม่ส่งแรง) แรงดึงไปลงที่แผ่นประกบ ผิวหลังแผ่นประกบรับแรงกดแทน",
   _g31u["ball_kg"] < 0 and all(q_["open"] and q_["kg"] == 0 for q_ in _g31u["joint"]["rows"] if q_["kind"] == "seat" and q_["x"] < 300)
   and all(q_["kg"] > 50 for q_ in _g31u["joint"]["rows"] if q_["kind"] == "clamp")
   and any(q_["kg"] < -50 for q_ in _g31u["joint"]["rows"] if q_["kind"] == "seat" and q_["x"] > 300)
   and _r31g["tow_joint"]["bear_pull"] is None and "แยกออก" in _r31g["tow_joint"]["text"], _r31g["tow_joint"]["text"][-150:])
_n31 = body.normalize(_tr31(brace_x=[-300, -1000], brace_secs=["box 50x50x2.3", "box 100x50x2.3"], cross_front="", center="", clamp_x=[]))["tow"]
ok("ค่าที่กรอก: ตำแหน่งค้ำเรียงจากหัวลาก (ขนาดรายตัวเรียงตาม) · ไม่กรอกหน้าตัดค้ำ = ใช้หน้าตัดคันลาก · ช่องว่างไม่ถูกเก็บ",
   _n31["brace_x"] == [-1000.0, -300.0] and _n31["brace_secs"] == ["box 100x50x2.3", "box 50x50x2.3"] and _n31["brace_sec"] == _n31["drawbar"]
   and not any(k_ in _n31 for k_ in ("cross_front", "center", "clamp_x")), str({k_: _n31.get(k_) for k_ in ("brace_x", "brace_secs", "brace_sec")}))
_s31 = _tr31()
_s31["tow"].pop("lap_x")
ok("ค่าที่เป็นไปไม่ได้ถูกปฏิเสธพร้อมบอกช่อง: ค้ำอยู่นอกช่วงแขนเฉียง · แผ่นประกบโดยไม่มีจุดเริ่มแนบ · แผ่นประกบชิดจุดเริ่มแนบ · คานกลางโครงบนโดยไม่มีคานกลางคันลาก",
   "ค้ำระหว่างแขน" in _err31(_tr31(brace_x=[200])) and "แผ่นประกบ" in _err31({**_s31, "tow": {**_s31["tow"], "clamp_x": [300]}})
   and "อย่างน้อย 50" in _err31(_tr31(clamp_x=[20])) and "คานกลางโครงบน" in _err31(_tr31(center="box 50x50x3", tongue=False)))
_t31 = _tr31(**_BR31, cross_front="box 100x50x2.3")
ok("ผู้ช่วยแก้แบบ: ค้ำและคานขวางหน้าของโครงคันลากเกินเกณฑ์ ไม่ถูกเอาไปแก้ที่แขนคันลากแทน · แขนคันลากยังแก้ได้ตามเดิม",
   assist._beam_path(_t31, "drawbar", "x=-1000 y=157") is None and assist._beam_path(_t31, "drawbar", "x=0 y=-428") is None
   and assist._beam_path(_t31, "drawbar", "x=-500 y=-560") == ("tow", "drawbar") and assist._beam_path(_t31, "drawbar", "x=700 y=100") == ("tow", "cross"))

# นำเข้าแบบ: หางลากสมมุติที่แขนคันลากหักมุมแนบใต้คานยาว มีค้ำ คานขวางหน้า คานกลางโครงบน และแผ่นประกบสองชุด (ชุดหลังเลยปลายแขน)
_L31, _RY31, _Y31 = 3000.0, 450.0, -3 - 60 - 100


def _arm31(sgn):
    c_, k_, e_ = (_L31 + 1500.0, 0.0), (_L31 + 40.0, sgn * _RY31), (_L31 - 700.0, sgn * _RY31)
    d_ = (k_[0] - c_[0], k_[1] - c_[1])
    n_ = _m31.hypot(*d_)
    nx_, nz_ = -d_[1] / n_ * 25, d_[0] / n_ * 25
    o_ = 25 * (1 if nz_ > 0 else -1)
    pts_ = [(c_[0] + nx_, c_[1] + nz_), (k_[0], k_[1] + o_), (e_[0], e_[1] + o_), (e_[0], e_[1] - o_), (k_[0], k_[1] - o_), (c_[0] - nx_, c_[1] - nz_)]
    lp_ = [(x_, -z_) for x_, z_ in pts_]
    ar_ = sum(a_[0] * b_[1] - b_[0] * a_[1] for a_, b_ in zip(lp_, lp_[1:] + lp_[:1]))
    return ("แขนคันลาก", [lp_ if ar_ > 0 else lp_[::-1]], 100.0, (0.0, _Y31 - 100.0, 0.0), (0, 1, 0), (1, 0, 0))


_AC31, _AL31 = ((0, 0, 1), (1, 0, 0)), ((1, 0, 0), (0, 0, -1))
_x31 = [_arm31(1), _arm31(-1),
        ("คานกลางคันลาก", stepgen.box(100, 50, 3), 2200, (_L31 - 700, _Y31 - 100, 25), *_AL31),
        ("ค้ำ", stepgen.box(50, 50, 3), 554.0, (_L31 + 600 - 25, _Y31 - 50, -277.0), *_AC31),
        ("คานกลางโครงบน", stepgen.box(50, 50, 3), 700, (_L31 - 700, _Y31, 25), *_AL31)]
for x_ in (295, 900):
    for sg_ in (-1, 1):
        z_ = sg_ * (_RY31 - 25) - (88 if sg_ > 0 else 0)
        _x31.append(("แผ่นประกบบน", stepgen.rect(150, 7), 88, (_L31 - x_ - 75, _Y31, z_), *_AC31))
        _x31.append(("แผ่นประกบล่าง", stepgen.rect(150, 7), 88, (_L31 - x_ - 75, _Y31 - 13, z_), *_AC31))
_i31 = recognize.recognize(step.read(stepgen.flat_tray({"extra": _x31, "front_h": 200, "mount_x": [0, 700, 1500, 2700]})))
_w31 = _i31["spec"]["tow"]
ok("นำเข้าแบบ: อ่านจุดหักมุมของแขน · คานขวางหน้า · ค้ำ · คานกลางโครงบน จากรูปและตำแหน่งชิ้น",
   _i31["info"]["kind"] == "trailer" and abs(_w31.get("lap_x", 999) + 40) <= 30 and _w31.get("cross_front") == "box 50x50x3"
   and _w31.get("brace_x") == [-600] and _w31.get("brace_sec") == "box 50x50x3" and _w31.get("center") == "box 50x50x3", str(_w31))
ok("นำเข้าแบบ: แผ่นประกบชุดที่อยู่บนแขนคันลากเป็นจุดยึด · ชุดที่เลยปลายแขนไม่นับ และเตือนให้ตรวจแบบ",
   _w31.get("clamp_x") == [295] and any("แผ่นประกบที่ 900" in w_ and "ไม่นับเป็นจุดยึด" in w_ for w_ in _i31["warnings"]), str(_w31.get("clamp_x")))
_a31 = body.analyze({**_i31["spec"], "mesh": 150}, detail=False, bounds=False)
ok("นำเข้าแบบแล้ววิเคราะห์ได้ทันที: รอยต่อคันลากเป็นแบบแผ่นประกบตามที่อ่านจากแบบ",
   _a31["tow_joint"]["bolted"] and _a31["tow_joint"]["clamp_x"] == [295.0] and _a31["tow_joint"]["seats"] >= 3
   and sum(1 for q_ in _a31["cases"][0]["trailer"]["joint"]["rows"] if q_["kind"] == "clamp") == 3, str(_a31["tow_joint"]["ties"]))
_k31 = recognize.recognize(step.read(stepgen.flat_tray({"extra": [q_ for q_ in _x31 if q_[0] not in ("ค้ำ", "คานกลางโครงบน")],
                                                        "front_h": 200, "mount_x": [0, 700, 1500, 2700]})))
_g31 = lambda r_: next(g_["cad_kg"] for g_ in r_["info"]["mass"]["groups"] if g_["group"] == "drawbar")
ok("นำเข้าแบบ: ค้ำและคานกลางโครงบนที่รับเข้าโมเดลนับเป็นน้ำหนักกลุ่มคันลาก ไม่ถูกนับซ้ำเป็นน้ำหนักส่วนที่ไม่อยู่ในโมเดล",
   abs(_i31["info"]["mass"]["loose_kg"] - _k31["info"]["mass"]["loose_kg"]) < 0.3 and 4.5 < _g31(_i31) - _g31(_k31) < 6.5
   and "brace_x" not in _k31["spec"]["tow"] and "center" not in _k31["spec"]["tow"],
   f'{_i31["info"]["mass"]["loose_kg"]} {_k31["info"]["mass"]["loose_kg"]} {_g31(_i31) - _g31(_k31):.2f}')

print("\n[2.32] รอยต่อคันลาก: ผิวสัมผัสแยกได้ และผู้ช่วยยืดช่วงยึด/เพิ่มแถวแผ่นประกบ")
import copy as _cp32                                   # noqa: E402
# --- ตัวแก้: คานต่อเนื่องวางบนฐานสามจุด (ผิวสัมผัส) กดกลางช่วงแรก — ฐานที่สามจะถูกดึงถ้ายึดไว้ ของจริงคานลอยขึ้น
#     เหลือคานช่วงเดียว: แรงที่ฐานสองจุดแรก = P/2 เท่ากัน ฐานที่สาม = 0
_sb32 = sx.box(50, 50, 3)
_m32 = Model()
_n32 = [_m32.node(x_, 0, 0) for x_ in (0, 500, 1000, 1500, 2000)]
for a_, b_ in zip(_n32, _n32[1:]):
    _m32.beam(a_, b_, _sb32, ST, "g")
_g32 = [_m32.node_new(x_, 0, 0) for x_ in (0, 1000, 2000)]
for g_, b_ in zip(_g32, (_n32[0], _n32[2], _n32[4])):
    _m32.fix(g_, "x y z rx ry rz", "s")
    _m32.contact(g_, "z", 1.0e6, b_)                   # ฐานดันคานขึ้นได้อย่างเดียว
_m32.fix(_n32[0], "x y rx", "s")
_m32.fix(_n32[4], "y", "s")
_lc32 = _m32.case("c", "s")
_lc32.force(_n32[1], fz=-1000.0)
_r32 = solver.solve(_m32)["c"]
_f32 = [q_["force"] for q_ in _r32["springs"]]
ok("ตัวแก้: ผิวสัมผัสที่ถูกดึงแยกออกไม่ส่งแรง — คานต่อเนื่องสามฐานกดกลางช่วงแรก เหลือรับสองฐานฐานละ P/2 ฐานที่สามลอย",
   abs(_f32[0] + 500.0) < 0.5 and abs(_f32[1] + 500.0) < 0.5 and _f32[2] == 0.0 and _r32["springs"][2].get("open")
   and _r32["springs"][2]["gap"] > 0 and _r32["contact"] == {"n": 3, "open": [2]}, str([round(v_, 2) for v_ in _f32]))
_m32b = Model()
_nb32 = [_m32b.node(x_, 0, 0) for x_ in (0, 500, 1000, 1500, 2000)]
for a_, b_ in zip(_nb32, _nb32[1:]):
    _m32b.beam(a_, b_, _sb32, ST, "g")
_m32b.fix(_nb32[0], "x y z rx", "s")
_m32b.fix(_nb32[2], "z", "s")
_m32b.fix(_nb32[4], "y", "s")
_lb32 = _m32b.case("c", "s")
_lb32.force(_nb32[1], fz=-1000.0)
_rb32 = solver.solve(_m32b)["c"]
ok("ตัวแก้: ระยะเคลื่อนตรงกับคานช่วงเดียวที่ไม่มีฐานที่สาม (คลาดไม่เกิน 0.1 %)",
   abs(_r32["u"][_n32[4], 2] - _rb32["u"][_nb32[4], 2]) < 1e-3 * abs(_rb32["u"][_nb32[4], 2])
   and abs(_r32["u"][_n32[1], 2] - _rb32["u"][_nb32[1], 2]) < 2e-3 * abs(_rb32["u"][_nb32[1], 2]),
   f'{_r32["u"][_n32[4], 2]:.4f} {_rb32["u"][_nb32[4], 2]:.4f}')
_m32c = _cp32.deepcopy(_m32)
_m32c.cases[0].force(_n32[3], fz=-3000.0)             # กดช่วงที่สองด้วย: ทุกฐานรับแรงกด = คำตอบเชิงเส้นเดิม
_r32c = solver.solve(_m32c)["c"]
ok("ตัวแก้: เมื่อทุกผิวถูกกด ผลเท่ากับการคำนวณเชิงเส้น (ไม่มีจุดใดแยก) และแรงรวมที่ฐาน = แรงที่กด",
   _r32c["contact"]["open"] == [] and all(q_["force"] < 0 for q_ in _r32c["springs"])
   and abs(sum(q_["force"] for q_ in _r32c["springs"]) + 4000.0) < 0.5, str([round(q_["force"], 1) for q_ in _r32c["springs"]]))
# --- โมเดลหางลาก: สถานะผิวสัมผัสที่หาได้ต้องตรงกับการแก้สมการตรง ๆ หลังถอดสปริงของผิวที่แยก
_s32 = _tr31(**_BR31, cross_front="box 100x50x2.3", clamp_x=[300])
_mm32, _me32 = body.build(body.normalize(_cp32.deepcopy(_s32)))
_rs32 = solver.solve(_mm32)
_d32, _cv32 = 0.0, True
for lc_ in _mm32.cases:
    r_ = _rs32[lc_.name]
    m2_ = _cp32.copy(_mm32)
    m2_.springs = [sp_ for i_, sp_ in enumerate(_mm32.springs) if i_ not in r_["contact"]["open"]]
    m2_.contacts, m2_.cases = set(), [lc_]
    u2_ = solver.solve(m2_)[lc_.name]["u"]
    _d32 = max(_d32, float(np.abs(r_["u"] - u2_).max() / np.abs(u2_).max()))
    _cv32 = _cv32 and all(q_["force"] <= 1e-6 for q_ in r_["springs"] if q_.get("contact")) and all(q_["gap"] >= 0 for q_ in r_["springs"] if q_.get("open"))
ok("หางลากยึดด้วยแผ่นประกบ: คำตอบของการวนหาผิวสัมผัสตรงกับการแก้สมการตรง ๆ ที่ถอดผิวที่แยกออก ทุกกรณีโหลด · ผิวที่ปิดรับแรงกด ผิวที่เปิดมีระยะแยก",
   len(_mm32.contacts) >= 6 and _d32 < 1e-6 and _cv32 and any(_rs32[lc_.name]["contact"]["open"] for lc_ in _mm32.cases), f"{_d32:.1e} {len(_mm32.contacts)}")
_r32e = body.analyze(_s32, detail=False, bounds=False)
ok("หางลากยึดด้วยแผ่นประกบ: ผิวสัมผัสมีตลอดช่วงที่แนบ (ไม่ใช่เฉพาะจุดเริ่มแนบ) · สมมติฐานบอกว่ารับแรงกดอย่างเดียวและไม่คิดแรงเสียดทาน · โมเดลยังสมดุล",
   _r32e["tow_joint"]["seats"] >= 6 and "รับแรงกดอย่างเดียว" in _r32e["tow_joint"]["text"] and "ไม่คิดแรงเสียดทาน" in _r32e["tow_joint"]["text"]
   and max(c_["unbalance"] for c_ in _r32e["cases"]) < 0.02, str(_r32e["tow_joint"]["seats"]))
def _nspr32(txt):
    n_, on_ = 0, False
    for ln_ in txt.split("\n"):
        if ln_.startswith("*"):
            on_ = ln_.startswith("*ELEMENT, TYPE=SPRING")
        elif on_ and ln_.strip():
            n_ += 1
    return n_


_all32 = sum(1 for sp_ in _mm32.springs if sp_[3] in (None, "tow"))
_op32 = len(_rs32["uniform"]["contact"]["open"])
ok("ส่งออก CalculiX: ผิวสัมผัสที่แยกออกในกรณีนั้นไม่ถูกเขียนเป็นสปริง (โมเดลที่ส่งออกเป็นเชิงเส้น ใช้สถานะที่ RRS FEA หาได้)",
   _op32 > 0 and _nspr32(calculix.to_inp(_mm32, "uniform", "ct")) == _all32 - _op32
   and _nspr32(calculix.to_inp(_mm32, "uniform", "ct", open_springs=set())) == _all32, f"{_all32} {_op32}")
# --- ผู้ช่วย: จุดวิกฤตอยู่ที่รอยต่อ → ยืดช่วงยึด/เพิ่มแถวแผ่นประกบ ก่อนเพิ่มขนาดเหล็ก
_sj32 = _tr31(**_BR31, cross_front="box 100x50x2.3", clamp_x=[300], attach_x=500)
_aj32 = assist.advise(_sj32, focus="strength", ball="info")
_cj32 = next((c_ for c_ in _aj32["changes"] if c_.get("path") == "tow.joint"), None)
_tj32 = _aj32["spec"]["tow"]
ok("ผู้ช่วย: คานยาวเกินตรงปลายรอยต่อคันลาก → เสนอยืดโครงคันลากและเพิ่มแผ่นประกบหนึ่งแถว พร้อมรายการเหล็กที่ต้องต่อและน้ำหนักแผ่นประกบ",
   _cj32 is not None and float(_tj32["attach_x"]) > 500 and len(_tj32["clamp_x"]) == 2 and _tj32["clamp_x"][1] + 75 <= float(_tj32["attach_x"]) + 0.5
   and any("แขนคันลาก" in r_["part"] and r_["qty"] == 2 and r_["len"] > 0 for r_ in _cj32["detail"]["rows"])
   and any("แผ่นประกบ" in r_["part"] and r_["kg"] > 0 for r_ in _cj32["detail"]["rows"])
   and float(_aj32["spec"]["extra_kg"]) > float(body.normalize(_cp32.deepcopy(_sj32))["extra_kg"])
   and "ยืดโครงคันลาก" in _cj32["detail"]["what"] and "ไม่ได้ตรวจ" in _cj32["detail"]["check"], str(_cj32 and (_cj32["from"], _cj32["to"])))
_u32 = lambda r_: _u30(r_, "rail")
_rj0, _rj1 = body.analyze(_sj32, detail=False, bounds=False), body.analyze({**_cp32.deepcopy(_sj32), "tow": {**_sj32["tow"], "attach_x": _tj32["attach_x"], "clamp_x": _tj32["clamp_x"]}}, detail=False, bounds=False)
ok("ยืดช่วงยึดและเพิ่มแถวแผ่นประกบอย่างเดียว (ไม่เปลี่ยนเหล็ก): ความเค้นคานยาวและแรงดึงสูงสุดที่แผ่นประกบลดลง",
   _u32(_rj1) < 0.9 * _u32(_rj0) and _rj1["tow_joint"]["clamp_pull"]["kg"] < 0.9 * _rj0["tow_joint"]["clamp_pull"]["kg"],
   f'{_u32(_rj0):.2f} {_u32(_rj1):.2f} {_rj0["tow_joint"]["clamp_pull"]["kg"]:.0f} {_rj1["tow_joint"]["clamp_pull"]["kg"]:.0f}')
_sp32 = _cp32.deepcopy(_sj32)
_sp32["tow"]["clamp_spare"] = [650]
_ap32 = assist.advise(_sp32, focus="strength", ball="info")
_cp32j = next((c_ for c_ in _ap32["changes"] if c_.get("path") == "tow.joint"), None)
ok("ผู้ช่วย: มีแผ่นประกบในแบบที่ยังไม่นับเป็นจุดยึด → ยืดคันลากให้ถึงแผ่นชุดนั้นก่อน (ไม่เพิ่มน้ำหนักแผ่นประกบซ้ำ และไม่เหลือค้างในรายการที่ยังไม่นับ)",
   _cp32j is not None and _ap32["spec"]["tow"]["clamp_x"] == [300.0, 650.0] and float(_ap32["spec"]["tow"]["attach_x"]) >= 725
   and not _ap32["spec"]["tow"].get("clamp_spare") and float(_ap32["spec"]["extra_kg"]) == float(body.normalize(_cp32.deepcopy(_sp32))["extra_kg"])
   and "ใช้แผ่นประกบที่มีในแบบอยู่แล้ว" in _cp32j["detail"]["what"], str(_ap32["spec"]["tow"].get("clamp_x")))
ok("นำเข้าแบบ: แผ่นประกบชุดที่ไม่ติดกับโครงคันลากถูกเก็บไว้ให้ผู้ช่วยใช้ (ไม่นับเป็นจุดยึดในโมเดล)",
   _i31["spec"]["tow"].get("clamp_spare") == [900] and body.normalize(_cp32.deepcopy(_i31["spec"]))["tow"].get("clamp_spare") == [900.0],
   str(_i31["spec"]["tow"].get("clamp_spare")))
_ak32 = assist.advise(_tr30(), focus="strength", ball="info")
ok("ผู้ช่วย: หางลากแขนตรงแบบเดิม (ไม่ได้กรอกจุดเริ่มแนบ) ไม่มีทางแก้เรื่องรอยต่อ", not any(c_.get("path") == "tow.joint" for c_ in _ak32["changes"]))

print("\n[2.20-3] การ์ดสถานะงาน: คำตอบเดียว ปุ่มไปต่อ ที่มาของเกณฑ์ และสิ่งที่โปรแกรมไม่ได้ตรวจ")
import copy as _cp20                                  # noqa: E402
from rrs_cae import fea_docs as _fd20                 # noqa: E402
from rrs_cae import service as _sv20                  # noqa: E402
from rrs_cae.fea import criteria as _cr               # noqa: E402
from rrs_cae.fea import report as _rp20               # noqa: E402


def _rdy(spec, offstock=()):
    r = body.analyze({**spec, "mesh": 150}, detail=False, bounds=False)
    r["answers"], r["pending"], r["example"], r["offstock"] = assist.answers(r), _sv20.fea_pending(r), body.is_example(r["spec"]), list(offstock)
    return r, _sv20.fea_ready(r)


_RS = _sv20.ready_state
ok("คำตัดสินคิดจากรายการเท่านั้น: ค่าตัวอย่าง → ยังตอบไม่ได้ · มีข้อขวาง → ไม่ผ่าน · มีข้อค้าง → ค้าง · นอกนั้น → ผ่าน (หมายเหตุไม่กันผ่าน)",
   _RS([{"sev": "nodata"}, {"sev": "block"}]) == "nodata" and _RS([{"sev": "open"}, {"sev": "block"}]) == "fail"
   and _RS([{"sev": "note"}, {"sev": "open"}]) == "open" and _RS([{"sev": "note"}]) == "pass" and _RS([]) == "pass")
_rd_r, _rd = _rdy({**body.defaults("dump"), "assumed": [dict(a_) for a_ in body.EXAMPLE_ASSUMED["dump"]]})
ok("แบบตัวอย่างดั้มพ์: การ์ดตอบ \"ยังตอบไม่ได้\" และพาไปกรอกค่าจริง", _rd["state"] == "nodata"
   and any(i["k"] == "example" and i["act"] == "edit" for i in _rd["items"]), _rd["state"])
_rf_r, _rf = _rdy(body.defaults("flat"))
_rfs = [i for i in _rf["items"] if i["k"] == "struct"]
ok("พื้นเรียบที่ไม่ผ่าน และยังไม่ตอบสถานะงาน: ยังเป็น \"ไม่ผ่าน\" (ไม่ใช่ยังตอบไม่ได้) · ข้อที่ขวางพาไปหาทางแก้และชี้กรณีบนภาพ · สถานะงานเป็นเรื่องค้าง",
   _rf["state"] == "fail" and _rf["stage"] is None and len(_rfs) >= 1 and all(i["sev"] == "block" and i["act"] == "fix" for i in _rfs)
   and _rfs[0]["case"] in {c["key"] for c in _rf_r["cases"]} and any(i["k"] == "stage" and i["sev"] == "open" for i in _rf["items"]),
   str([(i["k"], i["sev"]) for i in _rf["items"]]))
ok("ทุกคำสั่งบนการ์ดเป็นคำสั่งที่หน้าจอรู้จัก", all(i["act"] in ("", "fix", "prop", "edit", "editat", "stage", "meas", "see")
                                           for r_ in (_rd, _rf) for i in r_["items"]))
_rn = _rdy({**body.defaults("flat"), "stage": "new"})[1]
_rb = _rdy({**body.defaults("flat"), "stage": "built"})[1]
ok("ตอบสถานะงานแล้ว: เรื่องค้างข้อนั้นหายไป และการ์ดจำสถานะไว้", _rn["stage"] == "new" and _rb["stage"] == "built"
   and not any(i["k"] == "stage" for i in _rn["items"] + _rb["items"]))
_rt_r, _rt20 = _rdy({**body.defaults("trailer"), "rules": {"tare_max": 1200}})
_rtr = {i["rule"]: i for i in _rt20["items"] if i["k"] == "rule"}
ok("หางลาก: แรงกดลูกบอลไม่ผ่าน → พาไปแก้ที่แบบ (ย้ายเพลา) · น้ำหนักเกินข้อกำหนด → พาไปลดพิกัด/ขอปรับเกณฑ์",
   _rtr.get("ball", {}).get("act") == "fix" and "3 กรณี" in _rtr["ball"]["text"] and _rtr.get("tare", {}).get("act") == "prop"
   and all(v["sev"] == "block" for v in _rtr.values()) and len(_rtr) == 2, str({k: v["act"] for k, v in _rtr.items()}))
# ผลสังเคราะห์: ผ่านแบบเฉียดเกณฑ์ + เหล็กนอกสต็อก
_sy = {"kind": "flat", "spec": body.normalize({**body.defaults("flat"), "stage": "new"}), "pending": [], "example": False, "offstock": ["S700MC"],
       "cases": [{"key": "road", "title": "วิ่งบนถนน", "checks": [{"label": "คานยาว", "what": "ความเค้น", "util": 0.95, "status": "marginal",
                                                                 "case": "road", "part": "rail", "kind": "stress"}]}], "rules": []}
_sy.pop("materials", None)
_sr = _sv20.fea_ready(_sy)
ok("ผ่านแบบเฉียดเกณฑ์ และเหล็กนอกสต็อก เป็นเรื่องค้าง (ไม่ใช่ผ่าน) — เฉียดเกณฑ์ให้วิศวกรพิจารณาและชี้กรณีบนภาพ",
   _sr["state"] == "open" and {i["k"] for i in _sr["items"] if i["sev"] == "open"} == {"marginal", "offstock"}
   and next(i for i in _sr["items"] if i["k"] == "marginal")["case"] == "road")
_sy2 = _cp20.deepcopy(_sy)
_sy2["offstock"], _sy2["cases"][0]["checks"][0]["status"] = [], "pass"
_sy2["rules"] = [{"label": "ข้อกำหนดน้ำหนัก", "what": "น้ำหนักรวมรถ (GVM)", "value": 3000.0, "limit": 3270.0, "unit": "กก.", "util": 0.92,
                  "status": "pass", "case": "rules", "key": "gvm", "basis": "ประมาณ (ยังไม่ชั่ง)"}]
_sp = _sv20.fea_ready(_sy2)
_sy3 = _cp20.deepcopy(_sy2)
_sy3["spec"]["stage"] = "built"
_sb = _sv20.fea_ready(_sy3)
ok("งานใหม่ที่น้ำหนักยังเป็นค่าประมาณ: เป็นหมายเหตุ ไม่กันสถานะผ่าน (ยังไม่มีของให้ชั่ง) · คันที่ผลิตแล้ว: เป็นเรื่องค้าง ต้องชั่งคันจริง",
   _sp["state"] == "pass" and any(i["k"] == "est" and i["sev"] == "note" for i in _sp["items"])
   and _sb["state"] == "open" and any(i["k"] == "weigh" and i["act"] == "meas" for i in _sb["items"]), f'{_sp["state"]} / {_sb["state"]}')
_all_txt = " ".join(i["text"] for r_ in (_rd, _rf, _rn, _rb, _rt20, _sr, _sp, _sb) for i in r_["items"]) + _rd["basis"] + _rd["scope"] + _rd["unchecked"]
ok("การ์ดไม่พูดคำว่า \"พร้อมผลิต\" \"อนุมัติ\" \"ใช้งานได้\" · \"ตามมาตรฐาน\" มีได้เฉพาะในวลีปฏิเสธ",
   not any(w_ in _all_txt for w_ in ("พร้อมผลิต", "อนุมัติ", "ใช้งานได้"))
   and _all_txt.count("ตามมาตรฐาน") == _all_txt.count("ไม่ได้รับรองตามมาตรฐาน") + _all_txt.count("ไม่ใช่การรับรองตามมาตรฐาน"))
ok("การ์ดมีบรรทัดที่มาของเกณฑ์ และสิ่งที่โปรแกรมไม่ได้ตรวจ เสมอ", all(r_["basis"].startswith("ตัดสินด้วย: ") and "ยังไม่มีผู้รับรอง" in r_["basis"]
   and r_["unchecked"] == "โปรแกรมไม่ได้ตรวจ: รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะ" and "ไม่ใช่การรับรองตามมาตรฐาน" in r_["scope"]
   for r_ in (_rd, _rf, _rt20, _sr)))
# ที่มาของเกณฑ์
_c0 = {k_: _cr.rows(body.normalize(body.defaults(k_))) for k_ in ("dump", "flat", "trailer")}
ok("เกณฑ์ทุกข้อมีที่มาหนึ่งในสี่ชั้น และสถานะ \"ร่าง รอวิศวกรรับรอง\" · แบบตั้งต้นไม่มีข้อใดถูกนับว่าแก้เกณฑ์",
   all(c["origin"] in _cr.ORIGINS and c["status"] == _cr.DRAFT and not c["changed"] for v in _c0.values() for c in v)
   and len(_cr.ORIGINS) == 4 and all(len(v) >= 5 for v in _c0.values())
   and {c["key"] for c in _c0["dump"]} >= {"limits.sf", "limits.floor_ratio", "limits.beam_ratio", "limits.cantilever_ratio", "df", "df_lift"}
   and {c["key"] for c in _c0["trailer"]} >= {"rules.ball", "rules.tare_max", "rules.gross_max", "rules.tail_drop"})
ok("ตัวเลขในตารางเกณฑ์ตรงกับค่าที่โปรแกรมใช้คำนวณ (ไฟล์เกณฑ์ไม่เปลี่ยนตัวเลขใด)",
   next(c for c in _c0["dump"] if c["key"] == "limits.sf")["value"] == f'{body.LIMITS["sf"]:g}'
   and next(c for c in _c0["trailer"] if c["key"] == "rules.ball")["value"] == f"{body.BALL_MIN:g}–{body.BALL_MAX:g} %"
   and next(c for c in _c0["trailer"] if c["key"] == "df")["value"] == f'{body.defaults("trailer")["df"]:g}')
_cs = body.normalize({**body.defaults("trailer"), "limits": {"sf": 1.2}, "rules": {"ball_min": 8, "tare_max": None}})
_cd = _cr.deviations(_cs)
ok("แก้เกณฑ์ต่างจากค่าตั้งต้น (ค่าความปลอดภัย 1.2 · แรงกดลูกบอล 8–15 %): การ์ดแสดง \"เดิม → ใหม่\" ทุกข้อ",
   len(_cd) == 2 and any("1.5 → 1.2" in d_ for d_ in _cd) and any("10–15 % → 8–15 %" in d_ for d_ in _cd) and "แก้ต่างจากค่าตั้งต้น 2 ข้อ" in _cr.basis(_cs),
   str(_cd))
ok("ข้อกำหนดที่เว้นว่าง (น้ำหนักหางเปล่า): พิมพ์ว่า \"ไม่ได้ตรวจ\" ไม่ข้ามเงียบ ๆ", _cr.unchecked_rules(_cs) == ["น้ำหนักหางเปล่าสูงสุด"]
   and "ไม่ได้ตรวจ: น้ำหนักหางเปล่าสูงสุด" in _cr.basis(_cs)
   and next(c for c in _cr.rows(_cs) if c["key"] == "rules.tare_max")["value"] == "ไม่ได้ตรวจ", str(_cr.unchecked_rules(_cs)))
_cc = body.normalize({**body.defaults("trailer"), "df": 1.7, "calib": {"df": {"value": 1.7, "no": "RRS-M-0007"}}})
_ccr = next(c for c in _cr.rows(_cc) if c["key"] == "df")
ok("ตัวคูณแรงกระแทกที่ได้จากการปรับเทียบกับการวัด: ที่มา = ผลทดสอบของโรงงาน และไม่นับเป็นการแก้เกณฑ์",
   _ccr["origin"] == _cr.TESTED and not _ccr["changed"] and "RRS-M-0007" in _ccr["note"] and _cr.deviations(_cc) == []
   and len(_cr.deviations(body.normalize({**body.defaults("trailer"), "df": 1.7}))) == 1)
# สถานะงานเป็นส่วนหนึ่งของแบบ
ok("แบบตั้งต้นและ normalize ไม่เดาสถานะงานให้ · ค่าที่ไม่รู้จักถูกทิ้ง · ค่าที่ตอบแล้วอยู่ต่อ",
   all("stage" not in body.defaults(k_) and "stage" not in body.normalize(body.defaults(k_)) for k_ in ("dump", "flat", "trailer"))
   and "stage" not in body.normalize({**body.defaults("flat"), "stage": "maybe"})
   and body.normalize({**body.defaults("flat"), "stage": "built"})["stage"] == "built" and body.SPEC_VERSION >= 3)
_dfs = _fd20.spec_diff(body.defaults("flat"), {**body.defaults("flat"), "stage": "built"})
ok("หน้าเทียบสองฉบับเรียกว่า \"สถานะงาน\" และแสดงเป็นภาษาคน · ยกค่าไปแบบแก้ไขได้ · เป็นส่วนหนึ่งของฉบับ (ต้องบันทึกใหม่เมื่อเปลี่ยน)",
   [(d_["label"], d_["a"], d_["b"]) for d_ in _dfs] == [("สถานะงาน", "—", "คันที่ผลิตแล้ว")] and "stage" in _fd20.JOB_KEYS
   and _sv20._spec_sig(body.defaults("flat")) != _sv20._spec_sig({**body.defaults("flat"), "stage": "new"}), str(_dfs))
ok("การ์ดไม่อยู่ในลายเซ็นผล: งานเก่าที่บันทึกไว้ วิเคราะห์ซ้ำแล้วยังเป็น \"บันทึกแล้ว\"",
   _sv20._res_sig({**_rf_r, "ready": _rf}) == _sv20._res_sig(_rf_r))
_rfull = body.analyze({**body.defaults("flat"), "mesh": 150, "stage": "built"}, detail=False)
_rfull["pending"] = []
_rh20 = _rp20.html(_rfull, {"rev": 1, "latest": 1, "report_no": "T-20", "date": "2026-12-09"})
ok("รายงาน: ที่มาของเกณฑ์ และสิ่งที่ไม่ได้ตรวจ อยู่ติดกับคำตัดสิน · มีตารางเกณฑ์พร้อมที่มา · พิมพ์สถานะงาน",
   _rh20.index("ผลรวม:") < _rh20.index("ตัดสินด้วย: เกณฑ์ตั้งต้นของโปรแกรม") < _rh20.index("โปรแกรมไม่ได้ตรวจ: รอยเชื่อม") < _rh20.index("1. ข้อมูลแบบ")
   and "เกณฑ์ที่ใช้ตัดสิน" in _rh20 and "ร่าง รอวิศวกรรับรอง" in _rh20 and "คันที่ผลิตแล้ว" in _rh20 and "พร้อมผลิต" not in _rh20)

# ------------------------------------------------------------------ 2.36 นำเข้าแบบกระบะดั้มพ์จริง
print("\n[2.36] กระบะดั้มพ์จากแบบ: พื้นพับขอบ คานขวางเฉพาะตัว กระดูกพื้นตามยาว เฟรมล่าง บานพับ ชุดยกใต้พื้น")
from rrs_cae import fea_docs as _fd36, service as _sv36     # noqa: E402
from rrs_cae.fea import assist as _as36, report as _rp36   # noqa: E402
_D = stepgen.DUMP
_dm = step.read(stepgen.dump_body({"dup": True}), faces=True)
ok("ไฟล์ดั้มพ์สมมุติ: เดาชนิดงานจากชื่อชิ้นได้ว่าเป็นกระบะดั้มพ์", recognize.guess_kind(_dm) == "dump", str(recognize.guess_kind(_dm)))
_dr = recognize.recognize(_dm, "dump")
_dn = recognize.recognize(step.read(stepgen.dump_body({"dup": True}, names=False), faces=True), "dump")
_ds, _dw = _dr["spec"], " | ".join(_dr["warnings"])
_cl = lambda a, b, tol=3.0: abs(float(a) - float(b)) <= tol
ok("ดั้มพ์จากแบบ: ขนาดพื้นและความหนา (แผ่นพับขอบสองซีกรวมเป็นพื้นเดียว)",
   _cl(_ds["L"], _D["L"]) and _cl(_ds["W"], _D["W"]) and _cl(_ds["floor"]["t"], _D["floor_t"], 0.05), f'{_ds["L"]} x {_ds["W"]} t {_ds["floor"]["t"]}')
ok("ดั้มพ์จากแบบ: คานยาวแนบใต้พื้น (ไม่ได้ซ้อนใต้คานขวาง) ระยะห่างตามแบบ",
   _ds["rails"].get("stacked") is False and _cl(_ds["rails"]["spacing"], _D["rail_spacing"]) and _ds["rails"]["sec"].startswith("channel 100x50x4"),
   str(_ds["rails"]))
_dc = _ds["cross"]
ok("ดั้มพ์จากแบบ: คานขวางชุดหลักอยู่ระหว่างคานยาว ที่ตำแหน่งตามแบบ",
   _dc.get("between_rails") is True and len(_dc["x"]) == len(_D["cross_x"]) and all(_cl(a, b) for a, b in zip(_dc["x"], _D["cross_x"])), str(_dc.get("x")))
_dmore = _dc.get("more") or []
ok("ดั้มพ์จากแบบ: คานยื่นรับขอบพื้นเป็นคานขวางเฉพาะตัว ช่วงนอกคานยาว ครบทุกตำแหน่ง",
   len(_dmore) == len(_D["out_x"]) and all(m_["span"] == "out" and _cl(m_["x"], x_) and m_["sec"].startswith("channel 80x35x2.5")
                                           for m_, x_ in zip(_dmore, _D["out_x"])), str(_dmore))
ok("ดั้มพ์จากแบบ: ขอบแผ่นพื้นที่พับลงเป็นคานขอบข้างในตัว และบอกผู้ใช้",
   str(_ds["edge"].get("sec", "")).startswith("angle") and "พับขอบลง" in _dw, str(_ds["edge"]))
_drb = sorted(_ds.get("ribs") or [], key=lambda q: (q["y"], q["x0"]))
ok("ดั้มพ์จากแบบ: กระดูกพื้นตามยาว 3 แนว (กลาง · คานรับชุดยกช่วงหน้า · กระดูกเล็กช่วงท้าย) ต่อชิ้นและจับคู่ซ้าย-ขวาแล้ว",
   len(_drb) == 3 and [round(q["y"]) for q in _drb] == [0, round(_D["hoist_y"]), round(_D["rib_y"])]
   and _cl(_drb[0]["x0"], 1000) and _cl(_drb[0]["x1"], _D["L"]) and _cl(_drb[1]["x0"], 0) and _cl(_drb[1]["x1"], 1000)
   and _cl(_drb[2]["x0"], 1000) and _cl(_drb[2]["x1"], _D["L"]), str(_drb))
_side_kg = 2 * (_D["side_x"][1] - _D["side_x"][0]) * _D["side_h"] * _D["side_t"] * 7850e-9
ok("ดั้มพ์จากแบบ: ฝาข้างที่สั้นกว่าพื้น = ฝาเปิดได้ คิดแต่น้ำหนักจากแบบ",
   _ds["sides"].get("structural") is False and abs(_ds["sides"]["kg"] - _side_kg) < 1.0 and (_ds.get("tail") or {}).get("kg", 0) > 5,
   f'{_ds["sides"]} tail {_ds.get("tail")}')
ok("ดั้มพ์จากแบบ: ไม่มีแผ่นหน้าโปรยืนบนพื้น → โมเดลไม่ใส่หน้าโปร และบอกผู้ใช้",
   "front" in _ds and _ds["front"] is None and "front" not in body.normalize(_ds) and "ไม่พบแผ่นหน้าโปร" in _dw, str(_ds.get("front")))
ok("ดั้มพ์จากแบบ: เฟรมล่างรองรับถึงปลายเฟรม ไม่ใช่ตลอดพื้น · น้ำหนักเฟรมล่างไปอยู่ที่ชุดอุปกรณ์ของรถ ไม่ใช่น้ำหนักกระบะ",
   _cl(_ds["sub"]["x0"], 0) and _cl(_ds["sub"]["x1"], _D["sub_x1"]) and _ds["vehicle"]["kit_kg"] > 20 and "เฟรมล่าง" in _dw
   and "ยังไม่ตรวจกำลังของเฟรมล่าง" in _dw, f'{_ds.get("sub")} {_ds.get("vehicle")}')
_dl = _ds["lift"]
ok("ดั้มพ์จากแบบ: แนวบานพับจากรูสลักในแผ่นหูบานพับ (ไม่ใช่ค่าตั้งต้น)",
   _cl(_dl["hinge_x"], _D["hinge_x"], 2.0) and not any("lift.hinge_x" in a_["p"] for a_ in _ds["assumed"]), str(_dl))
ok("ดั้มพ์จากแบบ: จุดยกจากสลักใต้พื้นที่ไปถึงคานรับชุดยก (ไม่เลือกสลักตัวอื่นที่ใหญ่กว่า) · ชุดยกแบบกรรไกร ไม่มีคานรับหัวกระบอกสมมุติ",
   _dl.get("type") == "scissor" and _cl(_dl["cyl_x"], _D["pin_x"], 2.0) and [round(abs(v)) for v in _dl["cyl_y"]] == [round(_D["hoist_y"])] * 2
   and not _dl.get("cyl_sec") and "lift" in body.normalize(_ds) and "cyl_sec" not in body.normalize(_ds)["lift"], str(_dl))
ok("ดั้มพ์จากแบบ: พิกัดน้ำหนักบรรทุกของชุดยกอ่านจากแบบไม่ได้ ต้องอยู่ในรายการที่ต้องยืนยัน",
   any("lift.rated_kg" in a_["p"] for a_ in _ds["assumed"]) and any("payload_kg" in a_["p"] for a_ in _ds["assumed"]),
   str(sorted(p_ for a_ in _ds["assumed"] for p_ in a_["p"])))
ok("ดั้มพ์จากแบบ: ชิ้นคัดลอกซ้อนทับในแบบถูกนับครั้งเดียว และบอกผู้ใช้",
   "ซ้อนทับ" in _dw and abs(_dr["info"]["mass"]["cad_kg"]
                            - recognize.recognize(step.read(stepgen.dump_body(), faces=True), "dump")["info"]["mass"]["cad_kg"]) < 0.5,
   str(_dr["info"]["mass"]["cad_kg"]))
_key36 = lambda s_: (s_["L"], s_["W"], s_["cross"], s_["rails"], s_["edge"], s_.get("ribs"), s_.get("sub"), s_["lift"], s_["sides"], s_.get("front"))
ok("ดั้มพ์จากแบบ: ผลไม่ขึ้นกับชื่อชิ้น (ไฟล์เดียวกันที่ไม่มีชื่อ อ่านได้โครงเดียวกัน)", _key36(_ds) == _key36(_dn["spec"]))
_roles = {g_["role"] for g_ in _dr["groups"]}
ok("ดั้มพ์จากแบบ: หน้าตรวจรับแยกบทบาท เฟรมล่าง บานพับ คานยื่น กระดูกพื้นตามยาว", {"sub", "hinge", "out", "rib", "cross", "rail"} <= _roles, str(sorted(_roles)))
ok("ดั้มพ์จากแบบ: ชิ้นประกอบที่ไม่อยู่ในโมเดลวางน้ำหนักตามตำแหน่งที่ยึดจริง (หน้า · ข้าง · ท้าย)",
   {e_["at"] for e_ in _ds.get("extra_items") or []} >= {"front", "rear"} and all(e_.get("src") == "cad" and "x0" in e_ and "x1" in e_ for e_ in _ds["extra_items"]),
   str(_ds.get("extra_items")))
_da = body.analyze({**_ds, "mesh": 120}, detail=False)
_dg = {g_["group"]: g_["kg"] for g_ in _da["mass"]["groups"]}
near("ดั้มพ์จากแบบ: น้ำหนักกระบะในโมเดล = น้ำหนักชิ้นในแบบ (ไม่รวมเฟรมล่าง ซึ่งแยกไปเป็นน้ำหนักชุดอุปกรณ์ของรถ)", _da["mass"]["body_kg"],
     _dr["info"]["mass"]["cad_kg"], 1.0)
near("ดั้มพ์จากแบบ: น้ำหนักเฟรมล่างที่แยกออก = ค่าที่ใส่ให้ชุดอุปกรณ์ของรถ", _ds["vehicle"]["kit_kg"], _dr["info"]["mass"]["sub_kg"], 1.0)
ok("ดั้มพ์จากแบบ: ข้อความสรุปน้ำหนักบอกว่าไม่รวมเฟรมล่าง", "และเฟรมล่าง)" in _dw)
ok("ดั้มพ์จากแบบ: โมเดลมีกระดูกพื้นตามยาว ไม่มีหน้าโปร ขอบบนหน้าโปร และคานรับหัวกระบอกสมมุติ",
   _dg.get("rib", 0) > 5 and not ({"front", "cyl"} & set(_dg)), str({k_: round(v_, 1) for k_, v_ in _dg.items()}))
ok("ดั้มพ์จากแบบ: วิเคราะห์ได้ครบทุกกรณี และแบบสมมุติผ่านเกณฑ์", _da["status"] == "pass"
   and {c_["key"] for c_ in _da["cases"]} >= {"road", "static", "lift", "lift_rear"}, f'{_da["status"]} {_da["worst"].get("label")}')
_lc = next(c_ for c_ in _da["cases"] if c_["key"] == "lift")
_lr = {r_["label"]: r_["kg"] for r_ in _lc["reactions"]}
near("ดั้มพ์จากแบบ: ตอนเริ่มยก บานพับกับจุดยกรับน้ำหนักทั้งคัน (สมดุลแรงดิ่ง)", sum(_lr.values()), _lc["total_kg"], 0.5)
_hx, _cx = float(_dl["hinge_x"]), float(_dl["cyl_x"])
_xcg = _hx - _lr["หัวกระบอก"] * (_hx - _cx) / _lc["total_kg"]
ok("ดั้มพ์จากแบบ: แรงที่จุดยกสอดคล้องกับสมดุลโมเมนต์รอบบานพับ (ศูนย์ถ่วงรวมอยู่ในช่วงพื้น ใกล้กลางกระบะ)",
   0.35 * _ds["L"] < _xcg < 0.65 * _ds["L"], f"{_xcg:.0f}")
_rr = [k_ for k_ in _da["rules"] if str(k_.get("key", "")).startswith("cyl_")]
ok("ชุดยกแบบกรรไกรจากแบบ: ข้อกำหนดเทียบน้ำหนักบรรทุกกับพิกัดน้ำหนักบรรทุกของชุดยก (ไม่เทียบแรงที่จุดยกกับพิกัดนี้)",
   [k_["key"] for k_ in _rr] == ["cyl_rated_lift"] and abs(_rr[0]["value"] - float(_ds["payload_kg"])) < 0.5
   and abs(_rr[0]["limit"] - 3000) < 0.5, str([k_["what"] for k_ in _rr]))
_dcy = body.analyze({**_ds, "mesh": 120, "lift": {**_dl, "type": "cyl", "cyl_angle": 50, "cyl_cap_kg": 5000}}, detail=False)
_rc = next(k_ for k_ in _dcy["rules"] if k_.get("key") == "cyl_lift")
near("ชุดยกแบบกระบอกดันตรงที่จุดเดียวกัน: แรงกระบอก = แรงดิ่ง ÷ sin(มุมกระบอก)", _rc["value"],
     _lr["หัวกระบอก"] * _lc["factor"] / math.sin(math.radians(50)), 0.05)
ok("ชุดยกแบบกระบอกดันตรง: ข้อความข้อกำหนดเป็นแรงกระบอก", "แรงกระบอกที่ต้องใช้" in _rc["what"])
_rh36 = _rp36.html({**_da, "pending": []}, {"rev": 1, "latest": 1, "report_no": "T-36", "date": "2026-12-12"})
ok("รายงาน: บอกคานขวางเฉพาะตัว กระดูกพื้นตามยาว เฟรมล่าง ชุดยกแบบกรรไกร และสิ่งที่ยังไม่ได้ตรวจของชุดยก",
   all(w_ in _rh36 for w_ in ("คานขวางเฉพาะตัว", "กระดูกพื้นตามยาว", "เฟรมล่าง", "กรรไกร", "ไม่ได้ตรวจกลไกชุดยก")),
   str([w_ for w_ in ("คานขวางเฉพาะตัว", "กระดูกพื้นตามยาว", "เฟรมล่าง", "กรรไกร", "ไม่ได้ตรวจกลไกชุดยก") if w_ not in _rh36]))
ok("ลายเซ็นแบบจากไฟล์: ผ่านฟอร์มแล้วไม่ถือว่าแก้แบบ · แก้กระดูกพื้นหรือเฟรมล่างถือว่าแก้",
   _sv36.cad_sig(_ds) and _sv36.cad_sig(_ds) == _sv36.cad_sig({**_ds, "sides": {**_ds["sides"], "structural": False}})
   and _sv36.cad_sig(_ds) != _sv36.cad_sig({**_ds, "ribs": _ds["ribs"][:-1]})
   and _sv36.cad_sig(_ds) != _sv36.cad_sig({**_ds, "sub": {"x0": 0, "x1": 2000}}))

# ---- องค์ประกอบใหม่ของโมเดลเมื่อกรอกเอง (ไม่ผ่านไฟล์แบบ)
_b36 = {**body.defaults("dump"), "mesh": 150}
_n36 = body.normalize(_b36)
ok("แบบดั้มพ์ตั้งต้น: ชนิดชุดยกเป็นกระบอกดันตรง ไม่มีองค์ประกอบใหม่ติดมา", _n36["lift"]["type"] == "cyl"
   and not _n36.get("ribs") and not _n36.get("sub") and not _n36["cross"].get("more") and not _n36["cross"].get("between_rails"))
_r0 = body.analyze(_b36, detail=False)
_m0 = {g_["group"]: g_["kg"] for g_ in _r0["mass"]["groups"]}
_hr = float(_n36["rails"]["spacing"]) / 2
_rib_sec = "box 50x25x2.3"
_ribs36 = [{"sec": _rib_sec, "y": 0, "x0": 0, "x1": _n36["L"]}, {"sec": _rib_sec, "y": round(_hr / 2), "x0": 500, "x1": 1500}]
_r1 = body.analyze({**_b36, "ribs": _ribs36}, detail=False)
_m1 = {g_["group"]: g_["kg"] for g_ in _r1["mass"]["groups"]}
near("กระดูกพื้นตามยาว: น้ำหนักกลุ่ม = กก./ม. × ความยาวรวม (แนวกลาง 1 เส้น + แนวคู่ 2 เส้น)", _m1.get("rib", 0),
     sx.parse(_rib_sec).mass_per_m() * (_n36["L"] + 2 * 1000) / 1000, 0.5)
ok("กระดูกพื้นตามยาว: มีชื่อกลุ่มในผล และน้ำหนักกลุ่มอื่นไม่เปลี่ยน",
   next(g_["label"] for g_ in _r1["mass"]["groups"] if g_["group"] == "rib") == "กระดูกพื้นตามยาว"
   and all(abs(_m1[k_] - _m0[k_]) < 0.01 for k_ in _m0 if k_ not in ("rib",)), str({k_: round(_m1[k_] - _m0.get(k_, 0), 2) for k_ in _m1}))
_st = lambda r_, k_: next(c_ for c_ in r_["cases"] if c_["key"] == k_)
_sag = lambda r_: next(k_["value"] for k_ in _st(r_, "static")["checks"] if k_["what"].startswith("คานขวางแอ่นระหว่างคานยาว"))

def _sagx36(sp_):
    """ระยะแอ่นกลางช่วง (ระหว่างคานยาว) ของคานขวางแต่ละตัว กรณีจอดนิ่ง → {x: มม.}"""
    m_, mt_ = body.build(sp_)
    wz_ = np.asarray(solver.solve(m_)["static"]["u"], float).reshape(-1, 6)[np.asarray(mt_["N"]), 2]
    cm_, (a_, b_) = mt_.get("cm_mid", mt_["cm_i"]), mt_["jr"]
    rel_ = wz_[cm_][:, a_:b_ + 1] - (wz_[cm_][:, [a_]] + wz_[cm_][:, [b_]]) / 2
    return {round(float(mt_["xs"][i_])): float(np.abs(r_).max()) for i_, r_ in zip(cm_, rel_)}


# รุ่น 2.77: คานขอบหน้าแบบรางอ่อนลง (เอวงอได้) กระดูกพื้นแนวกลางซึ่งไปจบที่คานขอบหน้าจึงส่งแรงลงกลางคานขวางตัวแรกมากขึ้น
# (กลางคานตัวแรกเลื่อนลงราว 0.03 มม. จากเกณฑ์หลายมม.) ค่า "สูงสุดทั้งคัน" จึงไม่ลดลงเหมือนรุ่นก่อน ทั้งที่คานขวางตัวที่แอ่นมากสุด
# แอ่นลดลงครึ่งหนึ่ง — วัดที่คานขวางตัวนั้นโดยตรง และคุมไม่ให้ค่าสูงสุดทั้งคันเพิ่ม
_sx0, _sx1 = _sagx36(_b36), _sagx36({**_b36, "ribs": _ribs36})
_xw36 = max(_sx0, key=_sx0.get)
ok("กระดูกพื้นตามยาว: ช่วยรับพื้นระหว่างคานยาว (คานขวางตัวที่แอ่นมากสุดแอ่นน้อยลงกว่า 20 % · ค่าสูงสุดทั้งคันไม่เพิ่มเกิน 5 %) และมีผลตรวจของกระดูกพื้นเองในทุกกรณีที่ตัดสิน",
   _sx1[_xw36] < 0.8 * _sx0[_xw36] and _sag(_r1) < _sag(_r0) * 1.05
   and all(any(k_["part"] == "rib" for k_ in _st(_r1, c_)["checks"]) for c_ in ("road", "static", "lift", "lift_rear")),
   f"ที่ x={_xw36}: {_sx0[_xw36]:.4f} -> {_sx1[_xw36]:.4f} · สูงสุดทั้งคัน {_sag(_r0):.4f} -> {_sag(_r1):.4f}")
_xs36 = body._cross_positions(_n36)
_xm = round((_xs36[1] + _xs36[2]) / 2)
_more36 = [{"x": _xm, "sec": "channel 80x35x2.5", "span": "out"}, {"x": _xm, "sec": "box 50x25x2.3", "span": "in"}]
_r2 = body.analyze({**_b36, "cross": {**_b36["cross"], "more": _more36}}, detail=False)
_m2 = {g_["group"]: g_["kg"] for g_ in _r2["mass"]["groups"]}
near("คานขวางเฉพาะตัว: ช่วงนอกคานยาวสองข้าง + ช่วงในคานยาว ที่ตำแหน่งเดียวกัน — น้ำหนักเพิ่มตามความยาวจริงของแต่ละช่วง",
     _m2["cross"] - _m0["cross"], (sx.parse("channel 80x35x2.5").mass_per_m() * 2 * (_n36["W"] / 2 - _hr)
                                  + sx.parse("box 50x25x2.3").mass_per_m() * 2 * _hr) / 1000, 1.0)
_r3 = body.analyze({**_b36, "rails": {**_b36["rails"], "stacked": False}, "cross": {**_b36["cross"], "between_rails": True}}, detail=False)
_r3f = body.analyze({**_b36, "rails": {**_b36["rails"], "stacked": False}}, detail=False)
_m3 = {g_["group"]: g_["kg"] for g_ in _r3["mass"]["groups"]}
_m3f = {g_["group"]: g_["kg"] for g_ in _r3f["mass"]["groups"]}
near("คานขวางชุดหลักเฉพาะระหว่างคานยาว: น้ำหนักคานขวางลดตามสัดส่วนความยาว", _m3["cross"] / _m3f["cross"], 2 * _hr / _n36["W"], 3.0)
for _bad, _word in (({"cross": {**_b36["cross"], "more": [{"x": _xm, "sec": "box 50x25x2.3", "span": "diag"}]}}, "ไม่รู้จัก"),
                    ({"cross": {**_b36["cross"], "more": [{"x": _n36["L"] + 500, "sec": "box 50x25x2.3"}]}}, "ตำแหน่ง"),
                    ({"cross": {**_b36["cross"], "more": [{"x": _xs36[1], "sec": "box 50x25x2.3", "span": "full"}]}}, "ซ้ำกับคานขวางชุดหลัก"),
                    ({"cross": {**_b36["cross"], "more": [{"x": _xm, "span": "in"}]}}, "ยังไม่ได้ใส่หน้าตัด"),
                    ({"ribs": [{"sec": _rib_sec, "y": 100, "x0": 1500, "x1": 1500}]}, "จุดเริ่มต้องอยู่ก่อนจุดสิ้นสุด"),
                    ({"ribs": [{"sec": _rib_sec, "y": 100}, {"sec": _rib_sec, "y": 100, "x0": 200, "x1": 900}]}, "ซ้อนกับกระดูกพื้น"),
                    ({"ribs": [{"sec": _rib_sec, "y": _n36["W"]}]}, "ระยะจากกึ่งกลางพื้น"),
                    ({"sub": {"x0": 2000, "x1": 1000}}, "เฟรมล่างต้องรองรับ")):
    try:
        body.normalize({**_b36, **_bad})
        ok(f"ค่าที่กรอกผิดต้องถูกแจ้ง: {_word}", False)
    except ValueError as _e36:
        ok(f"ค่าที่กรอกผิดต้องถูกแจ้ง: {_word}", _word in str(_e36), str(_e36))
_s4 = {**_b36, "sides": {**_b36["sides"], "structural": False, "kg": 40}}
_r4a = body.analyze(_s4, detail=False)
_r4b = body.analyze({**_s4, "sides": {**_s4["sides"], "kg": 90}, "tail": {**(_b36.get("tail") or {}), "kg": 30}}, detail=False)
_tail0 = _n36["W"] * _n36["tail"]["h"] * _n36["tail"]["t"] * 7850e-9 * 1.3      # ค่าประมาณเดิมเมื่อไม่กรอกน้ำหนัก
ok("ฝาข้างเปิดได้และฝาท้ายที่กรอกน้ำหนักเอง: น้ำหนักกระบะเปลี่ยนตามค่าที่กรอก",
   abs((_r4b["mass"]["body_kg"] - _r4a["mass"]["body_kg"]) - (50 + 30 - _tail0)) < 0.5,
   f'{_r4b["mass"]["body_kg"] - _r4a["mass"]["body_kg"]:.2f} tail0 {_tail0:.2f}')
_r5a = body.analyze({**_b36, "sub": {"x0": 0, "x1": 1300}}, detail=False)
ok("เฟรมล่างรองรับไม่ตลอดคานยาว: ท้ายกระบะยื่นลอย ความเค้นกรณีวิ่งบนถนนสูงขึ้น · กรณียกไม่เปลี่ยน (ตอนยกกระบะลอยจากเฟรมล่างอยู่แล้ว)",
   _st(_r5a, "road")["worst"]["util"] > _st(_r0, "road")["worst"]["util"] * 1.05
   and abs(_st(_r5a, "lift")["worst"]["util"] / _st(_r0, "lift")["worst"]["util"] - 1) < 0.005,
   f'{_st(_r0, "road")["worst"]["util"]:.3f} -> {_st(_r5a, "road")["worst"]["util"]:.3f}')
ok("ผู้ช่วยไม่แก้หน้าตัดของคานขวางเฉพาะตัวและกระดูกพื้นตามยาว (ยังปรับเป็นรายตัวไม่ได้) แต่ยังแก้คานขวางชุดหลักได้",
   _as36._beam_path({**_n36, "cross": {**_n36["cross"], "more": _more36}}, "cross", f"x={_xm} y=700") is None
   and _as36._beam_path({**_n36, "cross": {**_n36["cross"], "more": _more36}}, "cross", f"x={_xs36[1]:.0f} y=0") == ("cross", "sec")
   and _as36._beam_path({**_n36, "ribs": _ribs36}, "rib", "x=900 y=0") is None)
_df36 = _fd36.spec_diff(_b36, {**_b36, "ribs": _ribs36, "sub": {"x0": 0, "x1": 2000}, "lift": {**_b36["lift"], "type": "scissor"},
                               "cross": {**_b36["cross"], "more": _more36, "between_rails": True}})
_dl36 = " | ".join(str(d_["label"]) for d_ in _df36)
ok("หน้าเทียบสองฉบับ: องค์ประกอบใหม่มีชื่อเป็นภาษาคน ไม่ใช่ชื่อคีย์", all(w_ in _dl36 for w_ in ("กระดูกพื้นตามยาว", "เฟรมล่าง"))
   and not any(k_ in _dl36 for k_ in ("ribs", "sub.", "between_rails", "more", "lift.type")), _dl36)

# ---- ส่วนที่ตัดออกจากค่าตั้งต้นต้องไม่กลับมาเองเมื่อตรวจค่าแบบซ้ำ (วิเคราะห์รอบสอง · ผู้ช่วย · ลายเซ็นแบบจากไฟล์)
ok("แบบตั้งต้นทุกชนิด: ตรวจค่าแบบซ้ำได้แบบเดิม และไม่มีรายการส่วนที่ตัดออก",
   all(body.normalize(body.normalize(body.defaults(k_))) == body.normalize(body.defaults(k_))
       and "off" not in body.normalize(body.defaults(k_)) for k_ in ("dump", "flat", "trailer")))
_o1 = body.normalize({"kind": "dump", "front": None, "lift": {"cyl_sec": None}, "edge": {"sec": None}})
ok("ตัดหน้าโปร คานรับหัวกระบอก คานขอบข้างออก: แบบจดไว้ และตรวจค่าแบบซ้ำแล้วไม่กลับมาเป็นค่าตั้งต้น",
   _o1.get("off") == ["edge.sec", "front", "lift.cyl_sec"] and body.normalize(_o1) == _o1
   and "front" not in body.normalize(_o1) and "cyl_sec" not in body.normalize(_o1)["lift"], str(_o1.get("off")))
_o2 = body.normalize({**_o1, "front": {"h": 300}})
ok("ใส่ส่วนที่เคยตัดกลับเข้ามา: ค่าที่ใส่ใหม่ชนะรายการที่จดไว้ ส่วนอื่นยังตัดอยู่",
   _o2["front"]["h"] == 300 and _o2["front"]["t"] == body.defaults("dump")["front"]["t"] and _o2.get("off") == ["edge.sec", "lift.cyl_sec"], str(_o2.get("off")))
_o3 = body.normalize({"kind": "trailer", "rules": {"tare_max": None}})
ok("ข้อกำหนดที่เว้นว่าง (ไม่ตรวจ): ตรวจค่าแบบซ้ำแล้วยังเว้นว่าง ไม่กลับเป็นเกณฑ์ตั้งต้นเอง",
   "tare_max" not in body.normalize(_o3)["rules"] and _o3.get("off") == ["rules.tare_max"], str(_o3.get("off")))
ok("รายการส่วนที่ตัดออก: ชื่อที่ไม่ใช่ส่วนของค่าตั้งต้นถูกข้าม ไม่ทำให้ค่าอื่นเสีย",
   body.normalize({"kind": "dump", "off": ["nosuch.key", 5, "L.x", "lift.zzz", "front.h.q", ""]}) == body.normalize({"kind": "dump"}))
_da2 = body.analyze(_da["spec"], detail=False)
ok("ดั้มพ์จากแบบ: วิเคราะห์ซ้ำจากค่าแบบในผล (รอบสองของหน้าจอ ผู้ช่วย) — หน้าโปรและคานรับหัวกระบอกสมมุติไม่กลับมา น้ำหนักเท่าเดิม",
   {g_["group"] for g_ in _da2["mass"]["groups"]} == set(_dg) and abs(_da2["mass"]["body_kg"] - _da["mass"]["body_kg"]) < 1e-6
   and _da["spec"].get("off") == ["front", "lift.cyl_sec", "lift.cyl_cap_kg"] and "cyl_cap_kg" not in _da2["spec"]["lift"]
   and not any(k_.get("key") == "cyl_lift" for k_ in _da2["rules"]), str(_da["spec"].get("off")))
ok("ดั้มพ์จากแบบ: ลายเซ็นแบบจากไฟล์ของค่าแบบในผลวิเคราะห์ = ของค่าที่นำเข้า (ไม่ขึ้นว่าแก้แบบหลังนำเข้าทั้งที่ยังไม่ได้แก้)",
   _sv36.cad_sig(_da["spec"]) == _sv36.cad_sig(_ds) and not _sv36.cad_changed(_da["spec"], _sv36.cad_sig(_ds)))
ok("หน้าเทียบสองฉบับ: ส่วนที่ตัดออกแสดงเป็นค่าของหมวดนั้น ไม่มีแถวรายการภายใน",
   _fd36.spec_diff(_o1, body.normalize(_o1)) == [] and not any(d_["path"].startswith("off") for d_ in _fd36.spec_diff(body.defaults("dump"), _o1))
   and any(d_["path"].startswith("front") for d_ in _fd36.spec_diff(body.defaults("dump"), _o1)))

# ---- ตัวอ่าน STEP: ผิวทรงกระบอกและขอบวงกลม (รูสลัก · สลักกลม)
_zc = stepgen.Writer()
_zm = step.read(stepgen._assembly(_zc, [("แผ่นมีรู", stepgen.rect(120, 90) + [stepgen.circle(26, 60, 45)], 8, (0, 0, 0), (0, 0, 1), (1, 0, 0)),
                                        ("สลัก", stepgen.pin(40), 300, (0, 200, 0), (0, 0, 1), (1, 0, 0))], "ทดสอบรูกลม", True), faces=True)
_zh = [recognize._holes(s_, 2) for s_ in _zm["solids"]]
_zi = next((i_ for i_, h_ in enumerate(_zh) if h_), 0)
ok("STEP: อ่านชิ้นที่มีรูกลมและสลักกลมได้ (ผิวทรงกระบอก + ขอบวงกลมเต็มวง)", len(_zm["solids"]) == 2, str(len(_zm["solids"])))
ok("STEP: รูกลมในแผ่นหูบานพับ — ได้ศูนย์กลาง (60, 45) และเส้นผ่านศูนย์กลาง Ø52 · สลักตันไม่ถูกนับเป็นรู",
   len(_zh[_zi]) == 1 and abs(_zh[_zi][0][1] - 52) < 1.5 and _zh[1 - _zi] == []
   and abs(float(_zh[_zi][0][0][0]) - 60) < 1.0 and abs(float(_zh[_zi][0][0][1]) - 45) < 1.0, str(_zh))

print("\n[2.37] กระบะดั้มพ์: ของหนักกดเป็นจุดตามตำแหน่งที่กำหนด (กรอกเหมือนพาเลท) · หูยกใต้พื้นจากแบบ")
_h0 = body.analyze({"kind": "dump"})
_hit = [{"kg": 600, "x": 900, "a": 1200, "b": 800}, {"kg": 300, "x": 2000, "a": 500, "b": 500, "y": 400}]
_h1 = body.analyze({"kind": "dump", "pallets": _hit})
_hc = {c_["key"]: c_ for c_ in _h1["cases"]}
_hs = _h1["spec"]
ok("ดั้มพ์ ไม่ได้กรอกของหนักตามตำแหน่ง: ไม่มีกรณีของหนักตามตำแหน่ง (กรณีเดิมครบ)",
   not any(c_["key"].startswith("pallet") for c_ in _h0["cases"]) and {"road", "static", "lift", "lift_rear"} <= {c_["key"] for c_ in _h0["cases"]})
ok("ดั้มพ์ มีของหนักตามตำแหน่ง: เพิ่มกรณีตัดสิน วิ่งบนถนน และ เริ่มยก (ไม่ใช่กรณีดูประกอบ)",
   "pallet_road" in _hc and "pallet_lift" in _hc and not _hc["pallet_road"].get("advisory") and not _hc["pallet_lift"].get("advisory")
   and _hc["pallet_road"]["support"] == "rest" and _hc["pallet_lift"]["support"] == "lift", str(sorted(_hc)))
ok("ดั้มพ์ ของหนักตามตำแหน่ง: ชื่อกรณีบอกจำนวนชิ้นและน้ำหนักรวม · น้ำหนักบรรทุกของกรณี = ผลรวมรายการ",
   "2 ชิ้น" in _hc["pallet_road"]["title"] and "900" in _hc["pallet_road"]["title"] and "พาเลท" not in _hc["pallet_road"]["title"]
   and abs(_hc["pallet_road"]["payload_kg"] - 900) < 1e-6 and abs(_hc["pallet_lift"]["payload_kg"] - 900) < 1e-6, _hc["pallet_road"]["title"])
ok("ดั้มพ์ ของหนักตามตำแหน่ง: กรณีเดิม (บรรทุกแผ่เต็มพื้น) ยังคิดที่พิกัดบรรทุกเหมือนเดิม",
   abs(_hc["road"]["payload_kg"] - _hs["payload_kg"]) < 1e-6 and abs(_hc["lift"]["payload_kg"] - _hs["payload_kg"]) < 1e-6)
_hp = {p_["name"]: p_ for p_ in _h1["mesh"]["patches"]}
ok("ดั้มพ์ ของหนักตามตำแหน่ง: รอยกดตามที่กรอก (ศูนย์ ยาว กว้าง และเยื้องจากกึ่งกลาง)",
   _cl(_hp["pallet0"]["x0"], 300, 0.5) and _cl(_hp["pallet0"]["x1"], 1500, 0.5) and _cl(_hp["pallet0"]["y0"], -400, 0.5) and _cl(_hp["pallet0"]["y1"], 400, 0.5)
   and _cl(_hp["pallet1"]["x0"], 1750, 0.5) and _cl(_hp["pallet1"]["x1"], 2250, 0.5) and _cl(_hp["pallet1"]["y0"], 150, 0.5) and _cl(_hp["pallet1"]["y1"], 650, 0.5),
   str({k_: v_ for k_, v_ in _hp.items() if k_.startswith("pallet")}))
for _k in ("pallet_road", "pallet_lift"):
    _rs = sum(r_["kg"] for r_ in _hc[_k]["reactions"])
    near(f"ดั้มพ์ ของหนักตามตำแหน่ง ({_k}): แรงที่จุดรองรับรวม = น้ำหนักโครง + ของหนักทั้งหมด", _rs, _hc[_k]["total_kg"], 0.5)
near("ดั้มพ์ ของหนักตามตำแหน่ง: น้ำหนักรวมของกรณี = กรณีจอดนิ่งเต็มพิกัด − พิกัดบรรทุก + ของหนักตามรายการ",
     _hc["pallet_road"]["total_kg"], _hc["static"]["total_kg"] - _hs["payload_kg"] + 900, 0.2)
# เริ่มยก: รับที่บานพับกับจุดยกสองแนว — แรงที่จุดยกต่างจากกรณีแผ่เต็มพื้นเท่ากับโมเมนต์ของของบรรทุกรอบบานพับที่ต่างกัน
_hl = _hs["lift"]
_hcyl = lambda c_: sum(r_["kg"] for r_ in c_["reactions"] if r_["label"] == "หัวกระบอก")
_harm = float(_hl["hinge_x"]) - float(_hl["cyl_x"])
_hdm = (sum(p_["kg"] * (_hl["hinge_x"] - p_["x"]) for p_ in _hit) - _hs["payload_kg"] * (_hl["hinge_x"] - _hs["L"] / 2)) / _harm
near("ดั้มพ์ ของหนักตามตำแหน่ง: แรงที่จุดยกตอนเริ่มยก ตรงกับสมดุลโมเมนต์รอบบานพับ (เทียบกรณีแผ่เต็มพื้น)",
     _hcyl(_hc["pallet_lift"]) - _hcyl(_hc["lift"]), _hdm, 1.0)
_hr = {k_.get("key"): k_ for k_ in _h1["rules"]}
ok("ดั้มพ์ ของหนักตามตำแหน่ง: มีแถวแรงกระบอกที่ต้องใช้ของกรณีเริ่มยกของหนัก และเทียบกับพิกัดกระบอก",
   "cyl_pallet_lift" in _hr and "cyl_lift" in _hr and _hr["cyl_pallet_lift"]["limit"] == _hr["cyl_lift"]["limit"]
   and "ของหนักตามตำแหน่ง" in _hr["cyl_pallet_lift"]["what"], str(sorted(k_ for k_ in _hr if k_)))
_ha = next((a_["t"] for a_ in _h1["assumptions"] if a_.get("k") == "pallets"), "")
ok("ดั้มพ์ ของหนักตามตำแหน่ง: ข้อสมมุติบอกจำนวนชิ้น น้ำหนักรวม และสิ่งที่ไม่ได้คิด (ของเลื่อน จุดผูกรัด)",
   "2 ชิ้น" in _ha and "900" in _ha and "ผูกรัด" in _ha and "มากกว่าพิกัดบรรทุก" not in _ha, _ha)
ok("ดั้มพ์ ไม่มีรายการ: ไม่มีข้อสมมุติของหนักตามตำแหน่ง", not any(a_.get("k") == "pallets" for a_ in _h0["assumptions"]))
_hn = body.normalize({"kind": "dump", "pallets": [{"kg": float(_hs["payload_kg"]) + 500, "x": 1200, "a": 1000, "b": 1000}]})
_hx = [a_["t"] for a_ in body._assumptions(_hn, body.build(_hn)[1], None) if a_.get("k") == "pallets"]
ok("ดั้มพ์ ของหนักรวมเกินพิกัดบรรทุก: ข้อสมมุติเตือนว่ามากกว่าพิกัดบรรทุกเท่าไร",
   len(_hx) == 1 and "มากกว่าพิกัดบรรทุก 500" in _hx[0], str(_hx))
ok("ดั้มพ์ ของหนักตามตำแหน่ง: ตรวจค่าแบบซ้ำได้ค่าเดิม และไม่ถือว่าแก้รูปทรงหลังนำเข้า",
   body.normalize(copy.deepcopy(_hs)) == _hs and _sv36.cad_sig(_hs) == _sv36.cad_sig({k_: v_ for k_, v_ in _hs.items() if k_ != "pallets"}))
for _nm, _bad, _want in (
        ("วางเกินท้ายพื้น", [{"kg": 500, "x": 900, "a": 600, "b": 600}, {"kg": 500, "x": float(_hs["L"]) - 100, "a": 600, "b": 600}], "ของหนักชิ้นที่ 2"),
        ("เยื้องเกินขอบข้าง", [{"kg": 500, "x": 900, "a": 600, "b": 600, "y": float(_hs["W"]) / 2 - 100}], "ของหนักชิ้นที่ 1"),
        ("ไม่ใส่น้ำหนัก", [{"x": 900, "a": 600, "b": 600}], "ของหนักชิ้นที่ 1"),
        ("รายการไม่ใช่ชุดค่า", [[500, 900, 600, 600]], "รายการของหนักตามตำแหน่ง")):
    try:
        body.normalize({"kind": "dump", "pallets": _bad})
        ok(f"ดั้มพ์ ของหนักตามตำแหน่ง — {_nm}: ต้องแจ้งผิดพลาด", False, "ไม่แจ้ง")
    except ValueError as e_:
        ok(f"ดั้มพ์ ของหนักตามตำแหน่ง — {_nm}: แจ้งผิดพลาดโดยเรียกว่าของหนัก ไม่เรียกว่าพาเลท", _want in str(e_) and "พาเลท" not in str(e_), str(e_))
try:
    body.normalize({"kind": "flat", "pallets": [{"kg": 500, "x": 99999, "a": 600, "b": 600}]})
    ok("พื้นเรียบ: พาเลทวางเกินพื้นยังแจ้งผิดพลาด", False, "ไม่แจ้ง")
except ValueError as e_:
    ok("พื้นเรียบ: ข้อความผิดพลาดของพาเลทยังเรียกว่าพาเลทเหมือนเดิม", "พาเลทใบที่ 1" in str(e_), str(e_))
_hsc = _as36._scaled(_hs, float(_hs["payload_kg"]) * 2, float(_hs["payload_kg"]))
ok("ดั้มพ์ ผู้ช่วยหาน้ำหนักบรรทุกสูงสุด: ของหนักตามตำแหน่งปรับตามสัดส่วนเดียวกับน้ำหนักบรรทุก (เหมือนพาเลท)",
   _cl(_hsc["pallets"][0]["kg"], 1200, 1e-6) and _cl(_hsc["pallets"][1]["kg"], 600, 1e-6) and _hsc["pallets"][1].get("y") == 400, str(_hsc["pallets"]))

# ---- หูยกใต้พื้นจากแบบ: ยืนยันเพลาจุดยก · ใช้แทนเมื่อแบบไม่มีชุดยก · ปลอกเพลาบนแขนชุดยกไม่ใช่หูยก
_lg1 = recognize.recognize(step.read(stepgen.dump_body({"lugs": True}, names=False), faces=True), "dump")
_lw1 = " | ".join(_lg1["warnings"])
ok("ดั้มพ์จากแบบ มีหูยกและชุดยก: จุดยกเดิม (เพลาตัวบน) และบอกว่าเพลาร้อยผ่านรูหูยกของกระบะ",
   _cl(_lg1["spec"]["lift"]["cyl_x"], _D["pin_x"]) and _lg1["spec"]["lift"]["type"] == "scissor"
   and [abs(v_) for v_ in _lg1["spec"]["lift"]["cyl_y"]] == [_D["hoist_y"], _D["hoist_y"]] and "ร้อยผ่านรูหูยกใต้พื้น 2 ชิ้น" in _lw1, _lw1[:400])
_lg2 = recognize.recognize(step.read(stepgen.dump_body({"lugs": True, "mech": False, "pin_x": 700.0}, names=False), faces=True), "dump")
_lw2 = " | ".join(_lg2["warnings"])
ok("ดั้มพ์จากแบบ ไม่มีชุดยก (ส่งมาเฉพาะตัวกระบะ): จุดยกอ่านจากรูหูยกใต้พื้น ที่แนวกระดูกพื้นที่หูเกาะ",
   _cl(_lg2["spec"]["lift"]["cyl_x"], 700) and _lg2["spec"]["lift"]["type"] == "scissor" and _lg2["spec"]["lift"].get("cyl_sec") is None
   and [abs(v_) for v_ in _lg2["spec"]["lift"]["cyl_y"]] == [_D["hoist_y"], _D["hoist_y"]]
   and "จุดยกอ่านจากรูหูยกใต้พื้น 2 ชิ้น" in _lw2 and "ไม่พบเพลาชุดยกในแบบ" in _lw2 and "อ่านจากแบบไม่ได้" not in _lw2, _lw2[:500])
ok("ดั้มพ์จากแบบ ไม่มีชุดยก: รูปลอกเพลาที่ไม่เกาะโครงกระบะไม่ถูกอ่านเป็นหูยก (ไม่มีคำเตือนหลายตำแหน่ง)",
   "พบหูยกใต้พื้น" not in _lw2 and "พบหูยกใต้พื้น" not in _lw1)
ok("ดั้มพ์จากแบบ: หูยกนับเป็นน้ำหนักของกระบะ (ไม่ถูกตัดไปกับชุดยก)",
   _lg1["info"]["mass"]["cad_kg"] > _dn["info"]["mass"]["cad_kg"] + 1.0 and abs(_lg1["spec"]["vehicle"]["kit_kg"] - _dn["spec"]["vehicle"]["kit_kg"]) < 0.6,
   str(_lg1["info"]["mass"]["cad_kg"]) + " / " + str(_dn["info"]["mass"]["cad_kg"]))
_lg3 = recognize.recognize(step.read(stepgen.dump_body({"mech": False}), faces=True), "dump")
ok("ดั้มพ์จากแบบ ไม่มีทั้งชุดยกและหูยก: แจ้งว่าอ่านจุดยกไม่ได้ ใส่ค่าประมาณไว้ให้แก้",
   "จุดยกอ่านจากแบบไม่ได้" in " | ".join(_lg3["warnings"]) and _lg3["spec"]["lift"].get("type") != "scissor"
   and any("lift.cyl_x" in a_["p"] for a_ in _lg3["spec"].get("assumed") or []), " | ".join(_lg3["warnings"])[:300])

print("\n[2.38] ชุดยกแบบกรรไกร: แรงกระบอก แรงในแขน และแรงลงเฟรมล่างตอนเริ่มยก จากตำแหน่งสลัก")
_km = {"top_d": 35, "hinge_d": 166, "base_x": 937, "base_d": 190, "knee_x": 188, "knee_d": 184, "rod_x": 350, "rod_d": 35}
_kl = {"type": "scissor", "hinge_x": 2111, "cyl_x": 775, "mech": dict(_km)}
_ku = body.hoist_unit(_kl)


def _kin38(lf_, dl_=1e-3):
    """ตรวจอิสระด้วยงานเสมือน: ยืดกระบอกเล็กน้อย แก้ตำแหน่งกลไก (แขนล่างหมุนรอบโคน · แขนบนแข็ง · หูยกอยู่บนวงรอบบานพับ)
    แล้วดูว่ากระบะหมุนเท่าไร — แรงกระบอกต่อแรงยกแนวดิ่ง 1 หน่วย = ระยะหูยกถึงบานพับตามแนวนอน × dθ/dℓ"""
    mc_ = lf_["mech"]
    C0 = np.array([lf_["cyl_x"], -mc_["top_d"]], float); H_ = np.array([lf_["hinge_x"], -mc_["hinge_d"]], float)
    D_ = np.array([mc_["base_x"], -mc_["base_d"]], float); A0 = np.array([mc_["knee_x"], -mc_["knee_d"]], float)
    B0 = np.array([mc_["rod_x"], -mc_["rod_d"]], float)
    rot = lambda a_: np.array([[math.cos(a_), -math.sin(a_)], [math.sin(a_), math.cos(a_)]])
    RC = np.linalg.norm(C0 - H_)

    def pose(phi):
        A_ = D_ + rot(phi) @ (A0 - D_)
        lo_, hi_ = -0.2, 0.2
        g_ = lambda psi: np.linalg.norm(A_ + rot(psi) @ (C0 - A0) - H_) - RC
        for _ in range(80):                      # แบ่งครึ่งหามุมแขนบนที่หูยกยังอยู่บนวงรอบบานพับ
            mid_ = (lo_ + hi_) / 2
            if (g_(lo_) > 0) == (g_(mid_) > 0):
                lo_ = mid_
            else:
                hi_ = mid_
        psi = (lo_ + hi_) / 2
        C_ = A_ + rot(psi) @ (C0 - A0)
        B_ = A_ + rot(psi) @ (B0 - A0)
        th_ = math.atan2(C_[1] - H_[1], -(C_[0] - H_[0])) - math.atan2(C0[1] - H_[1], -(C0[0] - H_[0]))
        return np.linalg.norm(B_ - D_), th_
    l0_, _ = pose(0.0)
    (la_, ta_), (lb_, tb_) = pose(-1e-4), pose(1e-4)
    return abs(C0[0] - H_[0]) * abs((tb_ - ta_) / (lb_ - la_))


near("กลไกชุดยก: แรงกระบอกต่อแรงยกแนวดิ่ง ตรงกับวิธีงานเสมือน (ยืดกระบอกเล็กน้อยแล้วดูมุมกระบะ)", _ku["thrust"], _kin38(_kl), 0.2)
_kl2 = {"type": "scissor", "hinge_x": 2250, "cyl_x": 800, "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160,
                                                                   "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42}}
near("กลไกชุดยก (รูปทรงที่สอง): แรงกระบอกต่อแรงยกแนวดิ่ง ตรงกับวิธีงานเสมือน", body.hoist_unit(_kl2)["thrust"], _kin38(_kl2), 0.2)
ok("กลไกชุดยก: กระบอกเอียงน้อยตอนเริ่มยก จึงต้องใช้แรงมากกว่าแรงยกหลายเท่า · แขนล่างรับแรงดึง · แรงที่หูยกมีแนวนอนไปทางหน้า",
   4.0 < _ku["thrust"] < 5.0 and _ku["arm"] < 0 and _ku["top_x"] < 0 and _ku["top_z"] > 1.0 and 10 < _ku["cyl_deg"] < 20,
   str({k_: round(v_, 3) for k_, v_ in _ku.items()}))
near("กลไกชุดยก: แรงที่หูยก = ผลรวมเวกเตอร์ของแรงกระบอกกับแรงแขนล่าง (สมดุลของแขนบน)",
     math.hypot(_ku["top_x"], _ku["top_z"]), _ku["top"], 1e-6)
ok("กลไกชุดยก: ไม่ใช่แบบกรรไกร หรือยังไม่ได้กรอกตำแหน่งสลักครบ = ไม่คิด",
   body.hoist_unit({**_kl, "type": "cyl"}) is None and body.hoist_unit({**_kl, "mech": {**_km, "rod_x": None}}) is None
   and body.hoist_unit({"type": "scissor", "hinge_x": 2111, "cyl_x": 775}) is None)
near("กลไกชุดยก: แรงที่กระบอกดันได้ Ø100 มม. ที่ 160 บาร์ = พื้นที่ลูกสูบ × ความดัน", body.hoist_cap({"bore": 100, "pressure": 160}),
     math.pi / 4 * 100 ** 2 * 16.0 / 9.81, 0.01)
ok("กลไกชุดยก: กระบอก 2 ตัวดันได้สองเท่า · ไม่กรอกขนาดหรือความดัน = ไม่มีค่าเทียบ",
   abs(body.hoist_cap({"bore": 100, "pressure": 160, "cyl_n": 2}) / body.hoist_cap({"bore": 100, "pressure": 160}) - 2) < 1e-9
   and body.hoist_cap({"bore": 100}) is None and body.hoist_cap({}) is None)
_ks = {"kind": "dump", "lift": {"type": "scissor", "cyl_sec": None, "cyl_x": 800, "cyl_y": [-220, 220], "hinge_x": 2250, "cyl_cap_kg": 3000,
                                "mech": dict(_kl2["mech"])}}
_k1 = body.analyze(_ks)
_kr = {k_["key"]: k_ for k_ in _k1["rules"]}
_kc = {c_["key"]: c_ for c_ in _k1["cases"]}
_ku2 = body.hoist_unit(_k1["spec"]["lift"])
_krz = sum(r_["kg"] for r_ in _kc["lift"]["reactions"] if r_["label"] == "หัวกระบอก") * _kc["lift"]["factor"]
ok("ดั้มพ์ มีกลไกชุดยก ยังไม่กรอกขนาดกระบอก: แรงกระบอกที่ต้องใช้แสดงเป็นข้อมูลทุกกรณีเริ่มยก (ไม่ตัดสิน)",
   all(_kr.get(f"cyl_thrust_{k_}", {}).get("status") == "info" for k_ in ("lift", "lift_rear")) and "cyl_thrust_pallet_lift" not in _kr,
   str(sorted(k_ for k_ in _kr if k_)))
near("ดั้มพ์ มีกลไกชุดยก: แรงกระบอกที่ต้องใช้ = แรงยกแนวดิ่งที่หูยกของโมเดล × อัตราของกลไก", _kr["cyl_thrust_lift"]["value"], _krz * _ku2["thrust"], 0.01)
ok("ดั้มพ์ มีกลไกชุดยก: มีแถวข้อมูลแรงในแขนล่าง แรงที่สลักหูยก และแรงลงจุดหมุนบนเฟรมล่าง",
   all(_kr.get(k_, {}).get("status") == "info" for k_ in ("hoist_arm", "hoist_top", "hoist_base")) and "ดึง" in _kr["hoist_arm"]["what"]
   and "คานยาวของเฟรมล่างและจุดยึดกับแชสซี" in _kr["hoist_base"]["where"])
near("ดั้มพ์ มีกลไกชุดยก: แรงดึงในแขนล่างของกรณีที่แรงกระบอกมากที่สุด", _kr["hoist_arm"]["value"], abs(_ku2["arm"]) * _krz, 0.01)
_k0 = body.analyze({**_ks, "lift": {k_: v_ for k_, v_ in _ks["lift"].items() if k_ != "mech"}})
_kj = lambda r_: sorted((k_["key"], k_["status"]) for k_ in r_["rules"] if k_.get("status") != "info")
ok("ดั้มพ์ มีกลไกชุดยก: แถวพิกัดชุดยกเดิม (แรงยกแนวดิ่งเทียบพิกัดที่กรอก) ยังอยู่ และผลรวมไม่เปลี่ยนเพราะแถวข้อมูล",
   _kr["cyl_lift"]["limit"] == 3000 and abs(_kr["cyl_lift"]["value"] - _krz) < 0.5 and _k1["status"] == _k0["status"] and _kj(_k1) == _kj(_k0),
   f'{_k1["status"]} / {_k0["status"]}')
ok("ดั้มพ์ มีกลไกชุดยก: ข้อสมมุติบอกว่าคิดเฉพาะตอนเริ่มยก และยังไม่ตรวจรอยเชื่อม เฟรมล่าง",
   any(a_.get("k") == "hoist" and "ตอนเริ่มยก" in a_["t"] and "เฟรมล่าง" in a_["t"] for a_ in _k1["assumptions"]))
_kb = copy.deepcopy(_ks)
_kb["lift"].update({"bore": 100, "pressure": 160})
_k2 = body.analyze(_kb)
_kr2 = {k_["key"]: k_ for k_ in _k2["rules"]}
ok("ดั้มพ์ กรอกขนาดลูกสูบและความดัน: แรงกระบอกที่ต้องใช้เทียบกับแรงที่กระบอกดันได้ (ตัดสินผ่าน/ไม่ผ่าน) และบอกความดันที่ต้องใช้",
   _kr2["cyl_thrust_lift"]["status"] in ("pass", "fail") and abs(_kr2["cyl_thrust_lift"]["limit"] - body.hoist_cap(_kb["lift"])) < 0.5
   and "ต้องใช้ความดัน" in _kr2["cyl_thrust_lift"]["where"] and abs(_kr2["cyl_thrust_lift"]["value"] - _kr["cyl_thrust_lift"]["value"]) < 0.5,
   _kr2["cyl_thrust_lift"]["where"])
_kb["lift"].update({"bore": 50, "pressure": 100})
_k3 = body.analyze(_kb)
_kr3 = {k_["key"]: k_ for k_ in _k3["rules"]}
ok("ดั้มพ์ กระบอกเล็กเกินไป: แรงกระบอกที่ต้องใช้เกินแรงที่กระบอกดันได้ = ไม่ผ่าน และผลรวมไม่ผ่าน",
   _kr3["cyl_thrust_lift"]["status"] == "fail" and _kr3["cyl_thrust_lift"]["util"] > 1 and _k3["status"] == "fail",
   f'{_kr3["cyl_thrust_lift"]["value"]:.0f} / {_kr3["cyl_thrust_lift"]["limit"]:.0f}')
_ka1, _ka0, _ka3 = ({q_["key"]: q_ for q_ in _as36.answers(r_)} for r_ in (_k1, _k0, _k3))
ok("สรุปภาษาคน: แถวข้อมูลของกลไกชุดยกไม่เปลี่ยนคำตอบ · กระบอกเล็กเกินไป = คำตอบเรื่องยกดั้มพ์ไม่ผ่าน และไม่ถูกอ่านเป็นน้ำหนักบรรทุกสูงสุดของรถ",
   _ka1["lift"]["detail"].split("คำเตือนชุดยก: ")[0].rstrip(" ·") == _ka0["lift"]["detail"]
   # รุ่น 2.70: ผลตรวจกำลัง/การชนของชุดยกที่เตือนอยู่ ทำให้คำตอบเป็นก้ำกึ่งพร้อมบอกเรื่อง (แถวเกณฑ์และผลรวมไม่เปลี่ยน)
   and _ka1["lift"]["status"] == ("marginal" if _k1.get("hoist_check") and _ka0["lift"]["status"] in ("pass", "info") else _ka0["lift"]["status"])
   and ("คำเตือนชุดยก: " in _ka1["lift"]["detail"]) == bool(_k1.get("hoist_check")) and _ka3["lift"]["status"] == "fail"
   and "กระบอก" in _ka3["lift"]["detail"] and "รถรับน้ำหนักบรรทุกได้สูงสุด" not in _ka1["weight"]["detail"], _ka3["lift"]["detail"])
_kq3 = {a_["key"]: a_ for a_ in _as36._asks(_k3["rules"])}
ok("ข้อเสนอ: แรงกระบอกจากกลไก (ขนาดลูกสูบ × ความดัน) เป็นข้อแยกจากพิกัดยกของชุดยก ไม่รวมเป็นข้อเดียวกัน",
   "cyl_thrust" in _kq3 and _kq3["cyl_thrust"]["equip"] and "ขนาดลูกสูบ" in _kq3["cyl_thrust"]["what"]
   and abs(_kq3["cyl_thrust"]["limit"] - body.hoist_cap(_kb["lift"])) < 0.5
   and ("cyl" in _kq3) == any(q_["status"] == "fail" and str(q_["key"]).startswith("cyl_") and not str(q_["key"]).startswith("cyl_thrust_") for q_ in _k3["rules"]),
   str(sorted(_kq3)))
ok("ดั้มพ์ มีกลไกชุดยก: ตรวจค่าแบบซ้ำได้ค่าเดิม · ไม่ถือว่าแก้รูปทรงหลังนำเข้า · ป้ายช่องกลไกมีชื่อไทย",
   body.normalize(copy.deepcopy(_k2["spec"])) == _k2["spec"]
   and _sv36.cad_sig(_k2["spec"]) == _sv36.cad_sig({**_k2["spec"], "lift": {k_: v_ for k_, v_ in _k2["spec"]["lift"].items() if k_ not in ("mech", "bore", "pressure")}})
   and any("กลไกชุดยก" in str(d_.get("label")) for d_ in _fd36.spec_diff(_k1["spec"], {**_k1["spec"], "lift": {**_k1["spec"]["lift"], "mech": {**_kl2["mech"], "knee_x": 210}}})))
ok("ดั้มพ์ กลไกชุดยกเว้นว่างทุกช่อง = ไม่คิดกลไก (ไม่ถือว่ากรอกผิด) · ชุดยกแบบกระบอกดันตรงไม่ใช้ตำแหน่งสลัก",
   "mech" not in body.normalize({"kind": "dump", "lift": {"type": "scissor", "cyl_sec": None, "mech": {k_: None for k_ in _km}}})["lift"]
   and body.hoist_unit(body.normalize({"kind": "dump", "lift": {"mech": dict(_kl2["mech"])}})["lift"]) is None)
for _nm, _bad, _want in (
        ("กรอกไม่ครบ", {**_kl2["mech"], "rod_d": None}, "ยังไม่ได้กรอกกลไกชุดยก"),
        ("สลักสองจุดอยู่ที่เดียวกัน", {**_kl2["mech"], "rod_x": 200, "rod_d": 150}, "อยู่ที่เดียวกัน"),
        ("ปลายก้านกระบอกอยู่ผิดด้าน (ดันแล้วกระบะไม่ขึ้น)", {**_kl2["mech"], "rod_x": 500, "rod_d": 300}, "ไม่ยกขึ้น"),
        ("ไม่ใช่ชุดค่า", [1, 2, 3], "กลไกชุดยกต้องเป็นชุดค่า")):
    try:
        body.normalize({"kind": "dump", "lift": {"type": "scissor", "cyl_sec": None, "cyl_x": 800, "hinge_x": 2250, "mech": _bad}})
        ok(f"ดั้มพ์ กลไกชุดยก — {_nm}: ต้องแจ้งผิดพลาด", False, "ไม่แจ้ง")
    except ValueError as e_:
        ok(f"ดั้มพ์ กลไกชุดยก — {_nm}: แจ้งผิดพลาดเป็นภาษาไทย", _want in str(e_), str(e_))
for _nm, _bad, _want in (("ขนาดลูกสูบติดลบ", {"bore": -5}, "ขนาดลูกสูบ"), ("ความดันเป็นศูนย์", {"pressure": 0}, "ความดัน"), ("จำนวนกระบอก 9", {"cyl_n": 9}, "จำนวนกระบอก")):
    try:
        body.normalize({"kind": "dump", "lift": _bad})
        ok(f"ดั้มพ์ กระบอก — {_nm}: ต้องแจ้งผิดพลาด", False, "ไม่แจ้ง")
    except ValueError as e_:
        ok(f"ดั้มพ์ กระบอก — {_nm}: แจ้งผิดพลาด", _want in str(e_), str(e_))
# แรงดันกระบอกที่วัดได้ตอนทดสอบยก: ชุดยกแบบกรรไกรที่กรอกกลไก ใช้แรงกระบอกจากกลไก
_kp = {}
for _tg, _lf in (("mech", _ks["lift"]), ("plain", {k_: v_ for k_, v_ in _ks["lift"].items() if k_ != "mech"})):
    _sd = dict(body.defaults("dump"), mesh=50)
    _sd["lift"] = dict(_sd["lift"], **_lf)
    _kp[_tg] = ms.compare(_sd, _rec([{"name": "P", "type": "cyl_pressure", "bore": 100, "values": [100]}], support="lift",
                                    loads=[{"kg": 1800, "x": 1200, "y": 0, "a": 2400, "b": 1750}], typ="cyl_pressure"))["rows"][0]["model"]
# แบบไม่กรอกกลไก: แรงยกแนวดิ่งรวม ÷ จำนวนจุดยก (2) ÷ sin มุมกระบอก (50°) · แบบกรอกกลไก: แรงยกแนวดิ่งรวม × อัตราของกลไก ÷ จำนวนกระบอก (1)
near("แรงดันกระบอกตอนทดสอบยก (มีกลไกชุดยก): ค่าตามโมเดล = แรงยกแนวดิ่งรวม × อัตราของกลไก ÷ พื้นที่ลูกสูบ",
     _kp["mech"] / _kp["plain"], _ku2["thrust"] * math.sin(math.radians(50)) * 2, 0.5)
_rh38 = _rp36.html({**_k2, "pending": []}, {"rev": 1, "latest": 1, "report_no": "T-38", "date": "2026-12-14"})
ok("รายงาน: บอกตำแหน่งสลักของกลไกชุดยก ขนาดกระบอก และสิ่งที่ยังไม่ได้ตรวจ",
   all(w_ in _rh38 for w_ in ("จุดหมุนบนเฟรมล่าง", "หัวเข่า", "ปลายก้านกระบอก", "Ø100", "ไม่ได้ตรวจรอยเชื่อม", "แรงกระบอกที่ต้องใช้ตอนเริ่มยก")),
   str([w_ for w_ in ("จุดหมุนบนเฟรมล่าง", "หัวเข่า", "ปลายก้านกระบอก", "Ø100", "ไม่ได้ตรวจรอยเชื่อม", "แรงกระบอกที่ต้องใช้ตอนเริ่มยก") if w_ not in _rh38]))

# ---- นำเข้าจากแบบ: อ่านตำแหน่งสลักของกลไกชุดยก
_ki = recognize.recognize(step.read(stepgen.dump_body({"lugs": True, "scissor": True}, names=False), faces=True), "dump")
_kim, _kiw = _ki["spec"]["lift"].get("mech") or {}, " | ".join(_ki["warnings"])
ok("ดั้มพ์จากแบบ มีกลไกชุดยก: อ่านจุดหมุนบนเฟรมล่าง หัวเข่า ปลายก้านกระบอก หูยก และบานพับ ได้ตามแบบ (ไม่ใช้ชื่อชิ้น)",
   bool(_kim) and _cl(_kim["base_x"], _D["base"][0]) and _cl(_kim["base_d"], _D["base"][1]) and _cl(_kim["knee_x"], _D["knee"][0])
   and _cl(_kim["knee_d"], _D["knee"][1]) and _cl(_kim["rod_x"], _D["rod"][0]) and _cl(_kim["rod_d"], _D["rod"][1])
   and _cl(_kim["top_d"], _D["top_d"]) and _cl(_kim["hinge_d"], 150) and _cl(_ki["spec"]["lift"]["cyl_x"], _D["pin_x"]), str(_kim))
ok("ดั้มพ์จากแบบ มีกลไกชุดยก: แจ้งตำแหน่งที่อ่านได้ ให้ตรวจกับของจริง และจดเป็นค่าที่ต้องยืนยัน · พิกัดชุดยกตั้งต้น 3 ตัน",
   "กลไกชุดยกอ่านจากรูสลักในแบบ" in _kiw and "ตรวจว่าแต่ละจุดตรงกับของจริง" in _kiw
   and any("lift.mech.base_x" in a_["p"] for a_ in _ki["spec"].get("assumed") or []) and _ki["spec"]["lift"].get("rated_kg") == 3000, _kiw[-400:])
ok("ดั้มพ์จากแบบ มีกลไกชุดยก: ค่าที่อ่านได้ใช้คำนวณได้ทันที (ตรวจค่าแบบผ่าน และได้อัตราแรงกระบอก)",
   body.hoist_unit(body.normalize({k_: v_ for k_, v_ in _ki["spec"].items()})["lift"])["thrust"] > 1.0)
ok("ดั้มพ์จากแบบ ชุดยกไม่มีแขนและกระบอกในแบบ: ไม่เดากลไก แจ้งให้กรอกในฟอร์ม",
   "mech" not in _lg1["spec"]["lift"] and "อ่านกลไกชุดยก" in _lw1 and "จากแบบไม่ครบ" in _lw1)

print("\n[2.39] ชุดยกแบบกรรไกร: อ่านขนาดลูกสูบจากแบบ และบอกความดันที่ต้องใช้เมื่อยังไม่กรอกความดัน")
import re as _re39
_tp39 = lambda r_, z_, n_=24: [(r_ * math.cos(2 * math.pi * i_ / n_), r_ * math.sin(2 * math.pi * i_ / n_), z_) for i_ in range(n_)]
_tb39 = recognize._turned(_tp39(57.5, 0.0) + _tp39(57.5, 400.0) + _tp39(50.0, 0.0) + _tp39(50.0, 400.0))
ok("ชิ้นกลึง: ท่อ Ø นอก 115 Ø ใน 100 ยาว 400 → อ่านได้ทั้งสองขนาด", bool(_tb39) and _cl(_tb39[0], 115, 0.6) and _cl(_tb39[1] or 0, 100, 0.6), str(_tb39))
_rd39 = recognize._turned(_tp39(45.0, 0.0) + _tp39(45.0, 400.0))
ok("ชิ้นกลึง: เพลาตัน Ø90 → ไม่มี Ø ใน (ไม่เดาขนาดลูกสูบ)", bool(_rd39) and _cl(_rd39[0], 90, 0.6) and _rd39[1] is None, str(_rd39))
_bx39 = [(x_, y_, z_) for z_ in (0.0, 800.0) for x_ in range(-50, 51, 10) for y_ in (-25.0, 25.0)] \
    + [(x_, y_, z_) for z_ in (0.0, 800.0) for x_ in (-50.0, 50.0) for y_ in range(-25, 26, 10)]
ok("ชิ้นกลึง: เหล็กกล่อง แผ่นสั้น หรือจุดน้อยเกินไป ไม่ถูกอ่านเป็นชิ้นกลึง",
   recognize._turned(_bx39) is None and recognize._turned(_tp39(57.5, 0.0) + _tp39(57.5, 60.0) + _tp39(50.0, 0.0) + _tp39(50.0, 60.0)) is None
   and recognize._turned(_tp39(57.5, 0.0, 8)) is None and recognize._turned(None) is None)
_bi39 = recognize.recognize(step.read(stepgen.dump_body({"lugs": True, "scissor": True, "bore": 100}, names=False), faces=True), "dump")
_bw39 = " | ".join(_bi39["warnings"])
ok("ดั้มพ์จากแบบ เสื้อกระบอกเป็นท่อ: อ่านขนาดลูกสูบจาก Ø ในของเสื้อกระบอก (ไม่ใช้ชื่อชิ้น) และจดเป็นค่าที่ต้องยืนยัน · กลไกยังอ่านได้เหมือนเดิม",
   _cl(_bi39["spec"]["lift"].get("bore") or 0, 100, 1.0) and "ขนาดลูกสูบ Ø100" in _bw39 and "ใส่ความดันใช้งาน" in _bw39
   and any("lift.bore" in a_["p"] for a_ in _bi39["spec"].get("assumed") or [])
   and _cl(_bi39["spec"]["lift"]["mech"]["base_x"], _D["base"][0]) and _cl(_bi39["spec"]["lift"]["mech"]["rod_x"], _D["rod"][0]), _bw39[-260:])
_bj39 = recognize.recognize(step.read(stepgen.dump_body({"lugs": True, "scissor": True, "bore": 80}, names=False), faces=True), "dump")
ok("ดั้มพ์จากแบบ ลูกสูบ Ø80: อ่านได้ตามแบบ (ไม่ได้ตรึงค่า 100)", _cl(_bj39["spec"]["lift"].get("bore") or 0, 80, 1.0), str(_bj39["spec"]["lift"].get("bore")))
ok("ดั้มพ์จากแบบ กระบอกเป็นแท่งตัน (ไม่มี Ø ใน): ไม่เดาขนาดลูกสูบ แจ้งให้กรอกเอง",
   "bore" not in _ki["spec"]["lift"] and "ใส่ขนาดลูกสูบและความดันใช้งาน" in _kiw)
ok("ดั้มพ์จากแบบ ขนาดลูกสูบที่อ่านได้: ตรวจค่าแบบผ่าน และไม่ถือว่าแก้รูปทรงหลังนำเข้า",
   body.normalize(copy.deepcopy(_bi39["spec"]))["lift"]["bore"] == _bi39["spec"]["lift"]["bore"]
   and _sv36.cad_sig(_bi39["spec"]) == _sv36.cad_sig({**_bi39["spec"], "lift": {**_bi39["spec"]["lift"], "bore": 90}}))
_b139 = body.analyze({**_ks, "lift": {**_ks["lift"], "bore": 100}})
_bk39 = next(q_ for q_ in _b139["rules"] if q_["key"] == "cyl_thrust_lift")
_bm39 = _re39.search(r"ต้องใช้ความดัน ([\d,]+) บาร์", _bk39["where"])
ok("ดั้มพ์ รู้ขนาดลูกสูบ ยังไม่กรอกความดัน: แถวแรงกระบอกเป็นข้อมูล (ไม่ตัดสิน) และบอกความดันที่ต้องใช้ = แรง ÷ พื้นที่ลูกสูบ",
   _bk39["status"] == "info" and bool(_bm39) and "Ø100" in _bk39["where"] and _b139["status"] == _k1["status"]
   and abs(float(_bm39.group(1).replace(",", "")) - _bk39["value"] * 9.81 / (math.pi / 4 * 100 ** 2) * 10) <= 1.0, _bk39["where"])
_rh39 = _rp36.html({**_b139, "pending": []}, {"rev": 1, "latest": 1, "report_no": "T-39", "date": "2026-12-14"})
ok("รายงาน: รู้ขนาดลูกสูบ ยังไม่กรอกความดัน = บอกขนาดกระบอกและว่ายังไม่ได้กรอกความดันใช้งาน", "Ø100" in _rh39 and "ยังไม่ได้กรอกความดันใช้งาน" in _rh39)
ok("ดั้มพ์ ไม่รู้ขนาดลูกสูบ: แถวข้อมูลไม่บอกความดัน (ขอให้ใส่ขนาดลูกสูบและความดัน)",
   "ต้องใช้ความดัน" not in _kr["cyl_thrust_lift"]["where"] and "ใส่ขนาดลูกสูบ" in _kr["cyl_thrust_lift"]["where"])

# ------------------------------------------------------------------ รุ่น 2.40: พิกัดของชุดยก = น้ำหนักบรรทุกที่ยกได้
print("\n[2.40] ชุดยก: พิกัดของชุดยกเป็นน้ำหนักบรรทุกที่ยกได้ เทียบกับน้ำหนักบรรทุกตรง ๆ")
from rrs_cae.fea import specver as _sv40
_q0 = {"kind": "dump", "mesh": 150, "payload_kg": 1800,
       "lift": {"type": "scissor", "cyl_sec": None, "cyl_x": 800, "cyl_y": [-220, 220], "hinge_x": 2250, "cyl_cap_kg": None, "rated_kg": 3000}}
_q1 = body.analyze(_q0, detail=False)
_qr = {k_["key"]: k_ for k_ in _q1["rules"]}
_qc = [k_ for k_ in _qr if str(k_).startswith("cyl_")]
ok("พิกัดน้ำหนักบรรทุกของชุดยก: เทียบน้ำหนักบรรทุก (ไม่คูณตัวคูณตอนยก) กับพิกัด — มีแถวเดียว ไม่ซ้ำกรณีของกองค่อนท้าย",
   _qc == ["cyl_rated_lift"] and abs(_qr["cyl_rated_lift"]["value"] - 1800) < 0.5 and abs(_qr["cyl_rated_lift"]["limit"] - 3000) < 0.5
   and _qr["cyl_rated_lift"]["status"] == "pass" and "พิกัดของชุดยก" in _qr["cyl_rated_lift"]["what"], str(_qc))
ok("ไม่ได้กรอกแรงยกแนวดิ่งที่ชุดยกรับได้: ไม่เติมค่าตั้งต้น 5,000 กก. กลับ และไม่มีแถวเทียบแรงที่จุดยก",
   "cyl_cap_kg" not in _q1["spec"]["lift"] and "cyl_lift" not in _qr and abs(float(_q1["spec"]["lift"]["rated_kg"]) - 3000) < 1e-6)
_q2 = body.analyze({**_q0, "payload_kg": 3200}, detail=False)
_qr2 = {k_["key"]: k_ for k_ in _q2["rules"]}
ok("น้ำหนักบรรทุกเกินพิกัดของชุดยก = ข้อนี้ไม่ผ่าน และผลรวมไม่ผ่าน",
   _qr2["cyl_rated_lift"]["status"] == "fail" and abs(_qr2["cyl_rated_lift"]["value"] - 3200) < 0.5 and _q2["status"] == "fail",
   f'{_qr2["cyl_rated_lift"]["status"]} {_q2["status"]}')
_qa1, _qa2 = ({q_["key"]: q_ for q_ in _as36.answers(r_)} for r_ in (_q1, _q2))
ok("สรุปภาษาคน: น้ำหนักบรรทุกเกินพิกัดของชุดยก = คำตอบเรื่องยกดั้มพ์ไม่ผ่าน (ไม่ไปอยู่ในคำตอบเรื่องน้ำหนักรถ)",
   _qa2["lift"]["status"] == "fail" and (_qa1["lift"]["status"] != "fail" or _q1["status"] == "fail")
   and "พิกัดของชุดยก" not in str((_qa2.get("weight") or {}).get("detail")), str(_qa2["lift"]))
_qk = {a_["key"]: a_ for a_ in _as36._asks(_q2["rules"])}
ok("ข้อเสนอ: พิกัดน้ำหนักบรรทุกของชุดยกเป็นข้อของอุปกรณ์ แยกจากพิกัดแรงยกและแรงที่กระบอกดันได้",
   "cyl_rated" in _qk and _qk["cyl_rated"]["equip"] and "น้ำหนักบรรทุกของชุดยก" in _qk["cyl_rated"]["what"]
   and abs(_qk["cyl_rated"]["limit"] - 3000) < 0.5 and "cyl" not in _qk and "cyl_thrust" not in _qk, str(sorted(_qk)))
_qm = _as36._rule_models(_q2, 3200.0, _q1, 1800.0)
_qd = _as36._rule_devs(_q2["rules"], _qm, 3300.0)
ok("ข้อเสนอ: ค่าของข้อนี้ขึ้นตรงกับน้ำหนักบรรทุก (3,300 กก. เกินพิกัด 10 %) และลดน้ำหนักถึงพิกัดแล้วไม่ต้องขอปรับ",
   abs(_qd.get("cyl_rated", 0) - 10.0) < 0.05 and "cyl_rated" not in _as36._rule_devs(_q2["rules"], _qm, 3000.0), str(_qd))
_q3 = body.analyze({**_q0, "pallets": [{"kg": 900, "x": 600, "a": 800, "b": 800}, {"kg": 700, "x": 1500, "a": 800, "b": 800}]}, detail=False)
_qr3 = {k_["key"]: k_ for k_ in _q3["rules"]}
ok("ของหนักตามตำแหน่ง: เทียบน้ำหนักรวมของของหนักกับพิกัดของชุดยกอีกแถว",
   "cyl_rated_pallet_lift" in _qr3 and abs(_qr3["cyl_rated_pallet_lift"]["value"] - 1600) < 0.5 and "cyl_rated_lift" in _qr3,
   str(sorted(k_ for k_ in _qr3 if str(k_).startswith("cyl_"))))
_q4 = body.analyze({"kind": "dump", "mesh": 150, "lift": {"rated_kg": 1500}}, detail=False)
_qr4 = {k_["key"]: k_ for k_ in _q4["rules"]}
ok("กระบอกดันตรง: กรอกพิกัดน้ำหนักบรรทุกของชุดยกได้เหมือนกัน และแถวแรงกระบอกเดิมยังอยู่",
   _qr4["cyl_rated_lift"]["status"] == "fail" and "cyl_lift" in _qr4 and "แรงกระบอกที่ต้องใช้" in _qr4["cyl_lift"]["what"])
try:
    body.normalize({"kind": "dump", "lift": {"rated_kg": -5}})
    _qe = ""
except ValueError as e_:
    _qe = str(e_)
ok("ตรวจค่าแบบ: พิกัดน้ำหนักบรรทุกของชุดยกติดลบถูกแจ้งเป็นภาษาไทย", "พิกัดน้ำหนักบรรทุกของชุดยก" in _qe, _qe)
_qh = _rp36.html({**_q1, "pending": []}, {"rev": 1, "latest": 1, "report_no": "T-40", "date": "2026-12-14"})
ok("รายงาน: แถวชุดยกบอกพิกัดน้ำหนักบรรทุกของชุดยก และไม่พิมพ์แรงยกแนวดิ่งที่ไม่ได้กรอก",
   "พิกัดน้ำหนักบรรทุกของชุดยก 3,000 กก." in _qh and "แรงยกแนวดิ่งที่ชุดยกรับได้" not in _qh)
ok("ป้ายชื่อช่อง: มีชื่อช่องพิกัดน้ำหนักบรรทุกของชุดยก",
   any("พิกัดน้ำหนักบรรทุกของชุดยก" in str(v_) for v_ in (_fd36.spec_diff(_q0, {**_q0, "lift": {**_q0["lift"], "rated_kg": 2500}}) or [])))
# แบบที่บันทึกจากรุ่นก่อน: พิกัดที่โปรแกรมตั้งต้นให้ตอนนำเข้า (ยังไม่ยืนยัน) ย้ายความหมาย · ค่าที่ยืนยันแล้วคงเดิม
_qo = {"kind": "dump", "v": 3, "lift": {"type": "scissor", "cyl_cap_kg": 3000},
       "assumed": [{"t": "ชุดยกดั้มพ์: จุดยกที่ 775 มม. และพิกัดยกของชุดยก 3,000 กก. เป็นค่าตั้งต้น", "p": ["lift.cyl_x", "lift.cyl_cap_kg"]}]}
_qn = _sv40.migrate_saved(_qo)
ok("แบบเก่าจากการนำเข้า: พิกัดตั้งต้นที่ยังไม่ยืนยันย้ายเป็นพิกัดน้ำหนักบรรทุกของชุดยก พร้อมบันทึกให้ตรวจ",
   _qn["lift"].get("rated_kg") == 3000 and _qn["lift"].get("cyl_cap_kg") is None and "cyl_cap_kg" not in body.normalize(_qn)["lift"]
   and any("lift.rated_kg" in a_["p"] and "พิกัดน้ำหนักบรรทุกของชุดยก" in a_["t"] for a_ in _qn["assumed"])
   and any(a_.get("k") == "migrated" for a_ in _qn["assumed"]) and not any("lift.cyl_cap_kg" in a_["p"] for a_ in _qn["assumed"])
   and _qo["lift"]["cyl_cap_kg"] == 3000 and _qn["v"] == _sv40.SPEC_VERSION, str(_qn["lift"]))
_qv = _sv40.migrate_saved({"kind": "dump", "v": 3, "lift": {"type": "scissor", "cyl_cap_kg": 2500}})
_qw = _sv40.migrate_saved({"kind": "dump", "v": 3, "lift": {"cyl_cap_kg": 5000},
                           "assumed": [{"t": "กระบอกรับได้ 5,000 กก. เป็นค่าตั้งต้น", "p": ["lift.cyl_cap_kg"]}]})
ok("แบบเก่า: ค่าที่ผู้ใช้ยืนยันหรือกรอกเอง และชุดยกแบบกระบอกดันตรง ไม่ถูกแตะ · แปลงซ้ำไม่เปลี่ยน",
   _qv["lift"] == {"type": "scissor", "cyl_cap_kg": 2500} and _qw["lift"] == {"cyl_cap_kg": 5000} and _sv40.migrate_saved(_qn) == _qn)
_qi = recognize.recognize(step.read(stepgen.dump_body({"lugs": True, "scissor": True}, names=False), faces=True), "dump")
ok("ดั้มพ์จากแบบ: ชุดยกใต้พื้นได้พิกัดน้ำหนักบรรทุกตั้งต้น 3,000 กก. (ต้องยืนยัน) ไม่ตั้งเป็นแรงยกแนวดิ่งที่จุดยก",
   _qi["spec"]["lift"].get("rated_kg") == 3000 and not _qi["spec"]["lift"].get("cyl_cap_kg")
   and any("lift.rated_kg" in a_["p"] and "พิกัดน้ำหนักบรรทุกของชุดยก 3,000 กก." in a_["t"] for a_ in _qi["spec"].get("assumed") or [])
   and not any("lift.cyl_cap_kg" in a_["p"] for a_ in _qi["spec"].get("assumed") or []), str(_qi["spec"]["lift"]))

# ------------------------------------------------------------------ รุ่น 2.41: ช่วงยกของชุดยกแบบกรรไกร
print("\n[2.41] ชุดยกแบบกรรไกร: มุมยกสุด ความยาวกระบอกหดสุด/ยืดสุด และขีดของชุดแขน")
_ta = {"type": "scissor", "hinge_x": 2111, "cyl_x": 775,
       "mech": {"top_d": 35, "hinge_d": 166, "base_x": 937, "base_d": 190, "knee_x": 188, "knee_d": 184, "rod_x": 350, "rod_d": 35}}
_tb = {"type": "scissor", "hinge_x": 2250, "cyl_x": 800,
       "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160, "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42}}
_t0 = body.hoist_travel(_ta)
ok("ช่วงยก: ไม่ได้กรอกความยาวกระบอก = บอกเฉพาะขีดของชุดแขน ไม่มีมุมยกสุดและไม่มีคำเตือน",
   _t0["tilt"] is None and not _t0["warn"] and _t0["lim_by"] in ("dead", "straight") and 45 < _t0["lim_deg"] < 65
   and abs(_t0["flat"] - body.hoist_unit(_ta)["cyl_len"]) < 1e-9, str({k_: v_ for k_, v_ in _t0.items() if k_ != "warn"}))
for _nm, _g in (("รูปทรงแรก", _ta), ("รูปทรงที่สอง", _tb)):
    # งานเสมือน: แรงกระบอก × ระยะยืด = แรงยกแนวดิ่งที่หูยก × ระยะจากบานพับ × มุมที่หมุน → ระยะยืดต่อมุม = ระยะจากบานพับ ÷ (แรงกระบอกต่อแรงยก)
    _s = body.hoist_travel({**_g, "tilt_stop": 0.1})
    near(f"ช่วงยก ({_nm}): ระยะยืดของกระบอกต่อมุมยกตอนเริ่มยก ตรงกับแรงกระบอกจากสมดุลแรง (งานเสมือน)",
         (_s["tilt_len"] - _s["flat"]) / math.radians(0.1), (_g["hinge_x"] - _g["cyl_x"]) / body.hoist_unit(_g)["thrust"], 1.0)
_t1 = body.hoist_travel({**_ta, "cyl_min": 602, "cyl_max": 900})
ok("ช่วงยก: กระบอกสุดระยะชักก่อนชุดแขนถึงขีด = มุมยกสุดมาจากระยะชัก กระบอกใส่ได้ตอนวางราบ ไม่มีคำเตือน",
   _t1["by"] == "stroke" and 35 < _t1["tilt"] < _t0["lim_deg"] - 5 and abs(_t1["tilt_len"] - 900) < 0.01 and 0 < _t1["spare"] < 20
   and not _t1["warn"], str({k_: v_ for k_, v_ in _t1.items() if k_ != "warn"}))
_t1b = body.hoist_travel({**_ta, "cyl_min": 602, "cyl_max": 850})
ok("ช่วงยก: กระบอกยืดได้น้อยลง มุมยกสุดน้อยลง", _t1b["by"] == "stroke" and _t1b["tilt"] < _t1["tilt"] - 3, f'{_t1b["tilt"]:.1f} < {_t1["tilt"]:.1f}')
_t2 = body.hoist_travel({**_ta, "cyl_min": 602, "cyl_max": _t0["lim_len"] + 12})
ok("ช่วงยก: กระบอกยืดได้ยาวกว่าที่ชุดแขนไปถึง = ชุดแขนถึงขีดก่อน ได้คำเตือน (มุมยกสุด = มุมที่ชุดแขนถึงขีด)",
   _t2["by"] == "linkage" and _t2["warn_k"] == ["linkage"] and abs(_t2["tilt"] - _t0["lim_deg"]) < 1e-9 and _t2["end_deg"] is None
   and "ชุดแขนถึงขีด" in _t2["warn"][0] and "ของจริง" in _t2["warn"][0], str(_t2["warn_k"]))
_t3 = body.hoist_travel({**_ta, "cyl_min": 602, "cyl_max": _t0["lim_len"] - 8})
ok("ช่วงยก: กระบอกสุดระยะชักในช่วงสุดท้ายก่อนชุดแขนถึงขีด = เตือนว่าใกล้ขีด (ตำแหน่งสลักคลาดเล็กน้อยกลับผลได้)",
   _t3["by"] == "stroke" and _t3["warn_k"] == ["near"] and _t3["tilt"] < _t0["lim_deg"], str(_t3["warn_k"]))
_t4 = body.hoist_travel({**_ta, "cyl_min": _t0["flat"] + 6, "cyl_max": 900})
ok("ช่วงยก: กระบอกหดสุดยาวกว่าระยะสลักตอนกระบะวางราบ = เตือนว่าใส่ไม่ได้ (กระบอกค้ำก่อนกระบะวางสนิท)",
   _t4["warn_k"] == ["fit"] and _t4["spare"] < 0 and "วางลงสนิท" in _t4["warn"][0], str(_t4["warn_k"]))
_t5, _t6 = body.hoist_travel({**_ta, "cyl_max": 1200, "tilt_stop": 40}), body.hoist_travel({**_ta, "cyl_max": 1200, "tilt_stop": _t0["lim_deg"] - 2})
ok("ช่วงยก: มีตัวหยุดมุมยกก่อนชุดแขนถึงขีด = มุมยกสุดคือมุมที่หยุด ไม่เตือน · ตัวหยุดชิดขีด = เตือนว่าใกล้ขีด · ตัวหยุดเลยขีด = ยังเตือน",
   _t5["by"] == "stop" and abs(_t5["tilt"] - 40) < 1e-9 and not _t5["warn"] and _t6["warn_k"] == ["near"]
   and body.hoist_travel({**_ta, "tilt_stop": 80})["warn_k"] == ["linkage"], f'{_t5["by"]} {_t6["warn_k"]}')
ok("ช่วงยก: ไม่ใช่แบบกรรไกร หรือยังไม่ได้กรอกตำแหน่งสลักครบ = ไม่คิด",
   body.hoist_travel({**_ta, "type": "cyl", "cyl_max": 900}) is None and body.hoist_travel({"type": "scissor", "hinge_x": 2111, "cyl_x": 775}) is None)
_tl = {"type": "scissor", "cyl_sec": None, "cyl_x": 800, "cyl_y": [-220, 220], "hinge_x": 2250, "cyl_cap_kg": None, "rated_kg": 3000,
       "mech": dict(_tb["mech"])}
_tlim = body.hoist_travel(_tb)
_u0 = body.analyze({"kind": "dump", "mesh": 150, "payload_kg": 600, "lift": dict(_tl)}, detail=False)
_u1 = body.analyze({"kind": "dump", "mesh": 150, "payload_kg": 600, "lift": {**_tl, "cyl_min": 602, "cyl_max": 900}}, detail=False)
_u2 = body.analyze({"kind": "dump", "mesh": 150, "payload_kg": 600, "lift": {**_tl, "cyl_min": 602, "cyl_max": 1100}}, detail=False)
_ur0, _ur1, _ur2 = ({k_["key"]: k_ for k_ in r_["rules"]} for r_ in (_u0, _u1, _u2))
ok("ผลคำนวณ: กรอกความยาวกระบอก = มีแถวข้อมูลระยะสลักตอนวางราบและมุมยกสุด (หน่วย มม. และองศา) ไม่เป็นข้อตัดสิน",
   _ur1["hoist_fit"]["status"] == "info" and _ur1["hoist_fit"]["unit"] == "มม." and "ใส่ได้" in _ur1["hoist_fit"]["where"]
   and _ur1["hoist_tilt"]["status"] == "info" and _ur1["hoist_tilt"]["unit"] == "°" and "มุมยกสุด" in _ur1["hoist_tilt"]["what"]
   and 35 < _ur1["hoist_tilt"]["value"] < _tlim["lim_deg"] and "กระบอกสุดระยะชัก" in _ur1["hoist_tilt"]["where"] and not _u1.get("hoist_warn"),
   str(_ur1["hoist_tilt"]["where"])[:120])
ok("ผลคำนวณ: ไม่ได้กรอกความยาวกระบอก = บอกมุมที่ชุดแขนถึงขีดเป็นข้อมูล ไม่มีคำเตือน และไม่มีแถวระยะสลักตอนวางราบ",
   "hoist_fit" not in _ur0 and _ur0["hoist_tilt"]["status"] == "info" and "ชุดแขนถึงขีด" in _ur0["hoist_tilt"]["what"]
   and abs(_ur0["hoist_tilt"]["value"] - _tlim["lim_deg"]) < 1e-6 and not _u0.get("hoist_warn"))
ok("ผลคำนวณ: ชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก = มีคำเตือนในผล แต่ผลตัดสินผ่าน/ไม่ผ่านของโครงไม่เปลี่ยน",
   [w_["k"] for w_ in _u2.get("hoist_warn") or []] == ["linkage"] and _u2["status"] == _u1["status"] == _u0["status"]
   and abs(_u2["worst"]["util"] - _u0["worst"]["util"]) < 1e-9 and "ดูคำเตือน" in _ur2["hoist_tilt"]["where"]
   and not [k_ for k_ in _u2["rules"] if str(k_.get("key")).startswith("hoist_") and k_["status"] != "info"], str(_u2.get("hoist_warn"))[:160])
_ua1, _ua2 = ({q_["key"]: q_ for q_ in _as36.answers(r_)} for r_ in (_u1, _u2))
ok("สรุปภาษาคน: มีคำเตือนช่วงยก = คำตอบเรื่องยกดั้มพ์ไม่ตอบว่ายกได้เฉย ๆ (ก้ำกึ่ง พร้อมบอกคำเตือน) · ไม่มีคำเตือน = เหมือนเดิม",
   _u1["status"] == "pass" and "คำเตือนช่วงยก" in _ua2["lift"]["detail"] and _ua2["lift"]["status"] == "marginal" and "คำเตือน" in _ua2["lift"]["a"]
   and "คำเตือนช่วงยก" not in _ua1["lift"]["detail"]
   and ((_ua1["lift"]["status"] == "pass" and "คำเตือน" not in _ua1["lift"]["a"]) if not _u1.get("hoist_check")
        else (_ua1["lift"]["status"] == "marginal" and "คำเตือนของชุดยก" in _ua1["lift"]["a"] and "คำเตือนชุดยก: " in _ua1["lift"]["detail"])),
   str(_ua2["lift"])[:200])
_ui1, _ui2 = (_sv36.fea_ready({**r_, "pending": []})["items"] for r_ in (_u1, _u2))
ok("การ์ดสถานะงาน: คำเตือนช่วงยกเป็นรายการค้าง (ตรวจกับของจริงก่อนส่งรับรอง) ชี้ไปที่ช่องความยาวกระบอก · ไม่มีคำเตือน = ไม่มีรายการนี้",
   [i_["sev"] for i_ in _ui2 if i_["k"] == "hoist"] == ["open"] and [i_["p"] for i_ in _ui2 if i_["k"] == "hoist"] == [["lift.cyl_max"]]
   and not [i_ for i_ in _ui1 if i_["k"] == "hoist"])
_uh1, _uh2 = (_rp36.html({**r_, "pending": []}, {"rev": 1, "latest": 1, "report_no": "T-41", "date": "2026-12-14"}) for r_ in (_u1, _u2))
ok("รายงาน: พิมพ์ความยาวกระบอกหดสุด/ยืดสุด แถวมุมยกสุด และคำเตือนช่วงยก (เฉพาะเมื่อมี)",
   "หดสุด 602" in _uh1 and "ยืดสุด 900" in _uh1 and "มุมยกสุดของกระบะ" in _uh1 and "ชุดแขนถึงขีดที่มุมยก" not in _uh1
   and "ชุดแขนถึงขีดที่มุมยก" in _uh2 and "ยืดสุด 1,100" in _uh2)
ok("สมมติฐาน: บอกว่ามุมยกสุดคิดจากตำแหน่งสลักที่กรอก เป็นคำเตือน ไม่รวมในผลตัดสิน (เฉพาะเมื่อกรอกความยาวกระบอก)",
   any(a_.get("k") == "hoist_travel" and "ไม่รวมในผลตัดสิน" in a_["t"] for a_ in _u1["assumptions"])
   and not any(a_.get("k") == "hoist_travel" for a_ in _u0["assumptions"]))
_ue = []
for _bad in ({"cyl_min": 900, "cyl_max": 900}, {"cyl_min": -5}, {"cyl_max": 0}, {"tilt_stop": 95}):
    try:
        body.normalize({"kind": "dump", "lift": {**_tl, **_bad}})
        _ue.append("")
    except ValueError as e_:
        _ue.append(str(e_))
ok("ตรวจค่าแบบ: ยืดสุดไม่มากกว่าหดสุด ความยาวไม่เป็นบวก และมุมตัวหยุดนอกช่วง ถูกแจ้งเป็นภาษาไทย",
   "ต้องมากกว่าความยาวหดสุด" in _ue[0] and "หดสุด" in _ue[1] and "ยืดสุด" in _ue[2] and "ตัวหยุด" in _ue[3], " | ".join(_ue)[:300])
_uq = {"kind": "dump", "lift": {**_tl, "cyl_min": 602, "cyl_max": 900}}
ok("ป้ายชื่อช่อง: มีชื่อช่องความยาวกระบอกหดสุด/ยืดสุด และมุมตัวหยุด",
   any("ยืดสุด" in str(v_) for v_ in (_fd36.spec_diff(_uq, {**_uq, "lift": {**_uq["lift"], "cyl_max": 950}}) or []))
   and any("ตัวหยุด" in str(v_) for v_ in (_fd36.spec_diff(_uq, {**_uq, "lift": {**_uq["lift"], "tilt_stop": 45}}) or [])))
_un = body.normalize({"kind": "dump", "lift": {**_tl, "cyl_min": 602, "cyl_max": 900, "tilt_stop": 45}})
_uc = body.normalize({**copy.deepcopy(_un), "lift": {**_un["lift"], "cyl_min": None, "cyl_max": None, "tilt_stop": None}})
ok("ล้างช่องความยาวกระบอกและมุมตัวหยุดได้: ค่าไม่ถูกเติมกลับ และตรวจซ้ำแล้วค่าที่กรอกยังอยู่",
   all(k_ not in _uc["lift"] for k_ in ("cyl_min", "cyl_max", "tilt_stop")) and body.normalize(copy.deepcopy(_un))["lift"]["cyl_max"] == 900
   and float(_un["lift"]["tilt_stop"]) == 45)
# ------------------------------------------------------------------ รุ่น 2.43: ตารางท่าของชุดยกสำหรับภาพจำลองการยกดั้มพ์
print("\n[2.43] ภาพจำลองการยกดั้มพ์: ตารางท่าของชุดยกแบบกรรไกร")
_vs = {"L": 2400, "W": 1750, "sides": {"h": 400}, "rails": {"spacing": 850}}
_vl = {**_tl, "cyl_min": 602, "cyl_max": 900, "bore": 100}
_v1 = body.hoist_sim({**_vs, "lift": _vl})
_vt = body.hoist_travel(_vl)
_vm = _tl["mech"]
_vp = _v1["poses"]
ok("ตารางท่า: ท่าแรกคือตำแหน่งสลักที่กรอกตอนวางราบ และตำแหน่งสลักที่ส่งให้ภาพตรงกับค่าที่กรอก",
   max(abs(a_ - b_) for a_, b_ in zip(_vp[0], [0, _vm["knee_x"], -_vm["knee_d"], _vm["rod_x"], -_vm["rod_d"], _vt["flat"]])) < 2e-3
   and _v1["hinge"] == [2250.0, -150.0] and _v1["lug"] == [800.0, -40.0] and _v1["base"] == [980.0, -160.0]
   and _v1["ys"] == [-220.0, 220.0] and _v1["L"] == 2400 and _v1["W"] == 1750 and _v1["side_h"] == 400 and _v1["rail_y"] == 425
   and abs(_v1["flat"] - _vt["flat"]) < 0.01 and _v1["cyl_min"] == 602 and _v1["cyl_max"] == 900 and _v1["bore"] == 100, str(_vp[0]))
ok("ตารางท่า: ท่าสุดท้ายอยู่ที่มุมยกสุดพอดี — กระบอกยาวเท่ายืดสุด และบอกว่าหยุดเพราะกระบอกสุดระยะชัก",
   _v1["by"] == "stroke" and abs(_v1["end_deg"] - _vt["tilt"]) < 1e-3 and abs(_vp[-1][0] - _vt["tilt"]) < 1e-3
   and abs(_vp[-1][5] - 900) < 0.05 and 20 < _v1["end_deg"] < 60, f"end {_v1['end_deg']} last {_vp[-1]}")
ok("ตารางท่า: มุมเรียงขึ้นทีละครึ่งองศา (ท่าสุดท้ายอาจสั้นกว่า) และกระบอกยาวขึ้นทุกท่า",
   all(abs(_vp[i_][0] - i_ * body.HOIST_SIM_STEP) < 1e-9 for i_ in range(len(_vp) - 1))
   and 0 < _vp[-1][0] - _vp[-2][0] <= body.HOIST_SIM_STEP + 1e-9 and all(b_[5] > a_[5] for a_, b_ in zip(_vp, _vp[1:])), f"n {len(_vp)}")
_vH, _vC0, _vD = (2250.0, -150.0), (800.0, -40.0), (980.0, -160.0)
_vdist = lambda a_, b_: math.hypot(a_[0] - b_[0], a_[1] - b_[1])


def _vrig(row_):
    t_ = -math.radians(row_[0])                                   # หูยกอยู่หน้าบานพับ: หน้ากระบะยกขึ้น = หมุนทวนเข็มในระนาบ x–z
    c_ = (_vH[0] + math.cos(t_) * (_vC0[0] - _vH[0]) - math.sin(t_) * (_vC0[1] - _vH[1]),
          _vH[1] + math.sin(t_) * (_vC0[0] - _vH[0]) + math.cos(t_) * (_vC0[1] - _vH[1]))
    a_, b_ = (row_[1], row_[2]), (row_[3], row_[4])
    return [_vdist(a_, _vD), _vdist(a_, c_), _vdist(b_, c_), _vdist(a_, b_), _vdist(b_, _vD) - row_[5], c_[1]]


_vr0 = _vrig(_vp[0])
_vdev = max(max(abs(u_ - v_) for u_, v_ in zip(_vrig(r_)[:4], _vr0[:4])) for r_ in _vp)
ok("ตารางท่า: ทุกท่า แขนล่างและแผ่นแขนบนยาวเท่าเดิม (ชิ้นแข็ง) และความยาวกระบอกในตาราง = ระยะจุดหมุนถึงปลายก้านจริง",
   _vdev < 0.02 and max(abs(_vrig(r_)[4]) for r_ in _vp) < 0.02 and _vrig(_vp[-1])[5] > _vrig(_vp[0])[5] + 300, f"dev {_vdev:.4f}")
_v2 = body.hoist_sim({**_vs, "lift": dict(_tl)})
_v3 = body.hoist_sim({**_vs, "lift": {**_tl, "tilt_stop": 40}})
ok("ตารางท่า: ไม่ได้กรอกความยาวกระบอก = จำลองถึงขีดของชุดแขน · มีตัวหยุดมุมยก = จำลองถึงมุมของตัวหยุดพอดี (ไม่มีท่าซ้ำ)",
   _v2["by"] == "linkage" and abs(_v2["end_deg"] - _tlim["lim_deg"]) < 1e-6 and _v2["cyl_max"] is None
   and _v3["by"] == "stop" and _v3["end_deg"] == 40 and len(_v3["poses"]) == 81 and _v3["poses"][-1][0] == 40,
   f"{_v2['by']} {_v2['end_deg']} · {_v3['by']} {_v3['end_deg']} n {len(_v3['poses'])}")
ok("ตารางท่า: ชุดยกที่ไม่ใช่แบบกรรไกร หรือยังไม่ได้กรอกตำแหน่งสลัก = ไม่มีภาพจำลอง",
   body.hoist_sim({**_vs, "lift": {"type": "direct", "hinge_x": 2250, "cyl_x": 800}}) is None
   and body.hoist_sim({**_vs, "lift": {**_tl, "mech": {**_vm, "rod_x": None}}}) is None and body.hoist_sim(_vs) is None)
ok("ตารางท่า: กระบอกยืดสุดสั้นกว่าระยะสลักตอนวางราบ (ใส่ไม่ถึง) = ยังจำลองได้ถึงขีดของชุดแขน ไม่ล้ม",
   (body.hoist_sim({**_vs, "lift": {**_tl, "cyl_min": 300, "cyl_max": 400}}) or {}).get("by") == "linkage")
_vq = body.normalize({"kind": "dump", "lift": dict(_vl)})
_vn = body.hoist_sim(_vq)
ok("ตารางท่า: ขนาดที่ใช้วาดกระบะ (ตำแหน่งคานขวาง ความลึกคาน ความสูงฝา ระยะเสา) มาจากค่าแบบ · อ่านไม่ได้ = เว้นว่างให้ภาพใช้ค่าทั่วไป ไม่ล้ม",
   len(_vn["cross_x"]) == len(body._cross_positions(_vq)) > 3 and abs(_vn["cross_x"][1] - body._cross_positions(_vq)[1]) < 0.06
   and _vn["cross_h"] == 60 and _vn["rail_h"] == 100 and _vn["rail_b"] == 50 and _vn["stacked"] is True and _vn["front_h"] == 400
   and _vn["tail_h"] == 400 and _vn["post_pitch"] == 800 and _v1["cross_x"] == [] and _v1["rail_h"] is None and _v1["cross_h"] is None,
   str({k_: v_ for k_, v_ in _vn.items() if k_ != "poses"})[:300])
ok("ผลวิเคราะห์: มีตารางท่า (hoist) เฉพาะเมื่อกรอกกลไกชุดยกครบ และส่งเป็น JSON ได้",
   _u1.get("hoist", {}).get("by") == "stroke" and len(_u1["hoist"]["poses"]) > 20 and _u0.get("hoist", {}).get("by") == "linkage"
   and "poses" in _json.loads(_json.dumps(_u1["hoist"]))
   and "hoist" not in body.analyze({"kind": "dump", "mesh": 150, "payload_kg": 600}, detail=False))

# ------------------------------------------------------------------ รุ่น 2.44: โครงใต้พื้นรายตัวสำหรับภาพจำลองการยก
print("\n[2.44] ภาพจำลองการยกดั้มพ์: โครงใต้พื้นรายตัว (คานขวางตามช่วง กระดูกพื้น คานขอบ ช่วงเฟรมล่าง คานรับหูยก)")
_wq = body.normalize({"kind": "dump", "rails": {"stacked": False},
                      "cross": {"sec": "channel 100x50x4", "x": [1000, 1700], "between_rails": True,
                                "more": [{"x": 500, "sec": "channel 85x35x2.5", "span": "out"}, {"x": 2000, "sec": "channel 85x35x2.5", "span": "out"}]},
                      "ribs": [{"sec": "channel 100x50x5", "y": 220, "x0": 0, "x1": 1000}, {"sec": "hat 32.5x45.5x2.5@180", "y": 0, "x0": 1000}],
                      "sub": {"x0": 0, "x1": 2300}, "lift": {**_vl, "cyl_y": [-220, 220], "cyl_sec": None}})
_wn = body.hoist_sim(_wq)
_wc = {c_["x"]: c_ for c_ in _wn["cross"]}
ok("โครงใต้พื้นในภาพ: คานขวางชุดหลักและตัวเพิ่มมาครบ เรียงตามตำแหน่ง พร้อมช่วง (ระหว่างคานยาว / ยื่นนอกคานยาว) และขนาดหน้าตัดของแต่ละตัว",
   [c_["x"] for c_ in _wn["cross"]] == [500.0, 1000.0, 1700.0, 2000.0] and _wc[1000.0]["span"] == "in" and _wc[500.0]["span"] == "out"
   and _wc[1000.0]["hb"] == [100.0, 50.0] and _wc[2000.0]["hb"] == [85.0, 35.0] and _wn["cross_x"] == [1000.0, 1700.0],
   str(_wn["cross"])[:300])
ok("โครงใต้พื้นในภาพ: กระดูกพื้นตามยาว (ระยะจากกึ่งกลาง ช่วง x ขนาดหน้าตัด) คานขอบ ช่วงเฟรมล่าง และฝาบน มาจากค่าแบบ · ไม่มีคานรับหูยก = ว่าง",
   len(_wn["ribs"]) == 2 and _wn["ribs"][0] == {"y": 220.0, "x0": 0.0, "x1": 1000.0, "hb": [100.0, 50.0]}
   and _wn["ribs"][1]["y"] == 0.0 and abs(_wn["ribs"][1]["x1"] - _wq["L"]) < 0.06 and _wn["ribs"][1]["hb"] == [32.5, 45.5]
   and _wn["sub_x0"] == 0.0 and _wn["sub_x1"] == 2300.0 and _wn["lug_beam"] is None and _wn["ys"] == [-220.0, 220.0]
   and all(isinstance(_wn["edge"][k_], list) and len(_wn["edge"][k_]) == 2 for k_ in ("front", "rear", "side")) and isinstance(_wn["side_top"], list),
   str({k_: _wn[k_] for k_ in ("ribs", "edge", "sub_x0", "sub_x1", "lug_beam", "side_top")})[:300])
_wb = body.hoist_sim(body.normalize({"kind": "dump", "lift": {**_vl, "cyl_sec": "box 100x50x3.2"}}))
ok("โครงใต้พื้นในภาพ: แบบตั้งต้น — คานขวางเต็มความกว้าง ไม่มีกระดูกพื้น ไม่ได้กำหนดช่วงเฟรมล่าง · คานรับหูยกมีเฉพาะเมื่อกรอกหน้าตัด",
   len(_vn["cross"]) == len(_vn["cross_x"]) and all(c_["span"] == "full" and c_["hb"] == [60.0, 60.0] for c_ in _vn["cross"])
   and _vn["ribs"] == [] and _vn["sub_x0"] is None and _vn["sub_x1"] is None and _vn["has_front"] is True
   and (_vn["lug_beam"] is None) == (not _vq["lift"].get("cyl_sec")) and _wb["lug_beam"] == [100.0, 50.0],
   str({k_: _vn[k_] for k_ in ("ribs", "sub_x0", "lug_beam", "has_front")}))
ok("โครงใต้พื้นในภาพ: ค่าแบบที่ไม่ครบ (ไม่มีหมวดคานขวาง/คานขอบ/กระดูกพื้น) = รายการว่างและค่าว่าง ไม่ล้ม และส่งเป็น JSON ได้",
   _v1["cross"] == [] and _v1["ribs"] == [] and _v1["edge"] == {"front": None, "rear": None, "side": None} and _v1["lug_beam"] is None
   and _v1["has_front"] is False and "cross" in _json.loads(_json.dumps(_wn)),
   str({k_: _v1[k_] for k_ in ("cross", "ribs", "edge", "lug_beam", "has_front")}))

# ---- รุ่น 2.46: ตรวจกำลังของชิ้นส่วนชุดยก (สูตรมือ) และตรวจการชนระหว่างยก — ช่องที่ไม่ได้กรอกใช้ค่าตั้งต้นและต้องถูกบอก
print("\n[2.46] ชุดยกแบบกรรไกร: กำลังของสลัก แผ่นแขน แขนล่าง หูยก และการชนระหว่างยก")
_xv0, _xd0 = body.hoist_parts(_vl)
_xv1, _xd1 = body.hoist_parts({**_vl, "parts": {"pin_d": 44, "plate_t": 12}})
ok("ขนาดชิ้นส่วนชุดยก: ไม่กรอก = ค่าตั้งต้นทุกช่องและบอกครบทุกช่องที่ต้องกรอก · กรอกบางช่อง = ช่องนั้นหายจากรายการ ช่องที่อิงกันปรับตาม",
   _xd0 == list(body.HOIST_PART_NEED) and "pin_d" not in _xd1 and "plate_t" not in _xd1 and "lug_t" in _xd1
   and abs(_xv1["pin_rod_d"] - 44) < 1e-9 and abs(_xv1["plate_e"] - 33) < 1e-9 and abs(_xv1["lug_w"] - 88) < 1e-9
   and abs(_xv0["cyl_od"] - 115) < 1e-9, str((_xd1, _xv1["plate_e"])))
_xu = body.hoist_unit(_vl)
_xh = body.hoist_strength(_vl, 1000.0, 1.5, 12000.0)
_xr = {r_["k"]: r_ for r_ in _xh["rows"]}
_xP = _xu["thrust"] * 1000.0 * 9.81
near("กำลังชุดยก: แรงเฉือนสลักปลายก้าน = แรงกระบอก ÷ (2 × พื้นที่หน้าตัดสลัก Ø40)", dict(
    (a_.rsplit(" ", 1)[0], float(a_.rsplit(" ", 1)[1].replace(",", ""))) for a_ in _xr["pin"]["note"].split(" MPa")[0].split(" · "))["สลักปลายก้านกระบอก"],
    _xP / (2 * math.pi / 4 * 40 ** 2), 2.0)
near("กำลังชุดยก: ค่าที่ยอมให้ของสลัก = 0.577 × จุดคราก ÷ ค่าความปลอดภัย", _xr["pin"]["allow"], 0.577 * 245 / 1.5, 0.01)
near("กำลังชุดยก: แรงกดรูสลักของหูยก = แรงที่หูยก ÷ (จำนวนแผ่น × หนา × Ø สลัก)", _xr["lug"]["value"],
     _xu["top"] * 1000.0 * 9.81 / (2 * 12 * 40), 0.01)
_xh2 = body.hoist_strength({**_vl, "parts": {"plate_t": 20}}, 2000.0, 1.5)
_xr2 = {r_["k"]: r_ for r_ in _xh2["rows"]}
near("กำลังชุดยก: แรงเป็นสองเท่า แผ่นแขนหนาเป็นสองเท่า → ความเค้นดัดของแผ่นแขนเท่าเดิม", _xr2["plate"]["value"], _xr["plate"]["value"], 0.01)
near("กำลังชุดยก: แรงเป็นสองเท่า → ความเค้นในแขนล่างเป็นสองเท่า", _xr2["arm"]["value"], 2 * _xr["arm"]["value"], 0.01)
ok("กำลังชุดยก: ครบ 5 รายการ อัตราใช้ = ค่า ÷ ค่าที่ยอมให้ · แขนล่างรับแรงอัดจึงจะเทียบแรงโก่ง · บอกอัตราเมื่อกระบอกดันเต็มแรง",
   sorted(_xr) == ["arm", "lug", "pin", "plate", "plate_brg"] and all(abs(r_["u"] - r_["value"] / r_["allow"]) < 1e-9 and r_["value"] > 0 for r_ in _xh["rows"])
   and (_xu["arm"] > 0) == ("โก่ง" in _xr["arm"]["note"]) and abs(_xh["cap_x"] - 12000.0 / (_xP / 9.81)) < 1e-6 and _xh2["cap_x"] is None
   and "plate_t" not in _xh2["defaults"], str(sorted(_xr)))
_xsq = [(0, 0), (10, 0), (10, 10), (0, 10)]
ok("ระยะห่างของรูปนูน: ห่างกัน = ระยะจริง · ทับกัน = ค่าลบเท่าระยะที่ต้องเลื่อนออก · เส้นตรงพาดผ่านรูป = ทับ",
   abs(body._poly_gap(_xsq, [(20, 0), (30, 0), (30, 10), (20, 10)]) - 10) < 1e-9 and abs(body._poly_gap(_xsq, [(7, 2), (17, 2), (17, 8), (7, 8)]) + 3) < 1e-9
   and abs(body._poly_gap([(13, 14)], _xsq) - 5) < 1e-9 and body._poly_gap([(-5, 5), (15, 5)], _xsq) < 0
   and abs(body._poly_gap([(-5, 14), (15, 14)], _xsq) - 4) < 1e-9)
_xc = body.hoist_clash(_wq)
_xnm = [h_["b"] for h_ in _xc["hits"] + _xc["near"]]
ok("ตรวจการชน: ได้ผลครบ (คู่ที่ทับ คู่ที่ชิด คู่ที่ชิดที่สุด ช่องที่ยังเป็นค่าตั้งต้น) · กระดูกพื้นแนวเดียวกับหูยกเป็นตัวรับหูยก ไม่นับ · คานยื่นนอกคานยาวไม่อยู่ในแนวชุดยก",
   _xc["min"] is not None and _xc["defaults"] == list(body.HOIST_PART_NEED) and not any("220" in b_ for b_ in _xnm)
   and not any("500 มม." in b_ or "2,000 มม." in b_ for b_ in _xnm) and _xc["sub_cross"] == 0
   and all(h_["gap"] <= -body.HOIST_CLASH_PEN + 0.06 and h_["deg0"] <= h_["deg1"] for h_ in _xc["hits"])
   and all(-body.HOIST_CLASH_PEN - 0.06 <= h_["gap"] <= body.HOIST_CLASH_NEAR for h_ in _xc["near"]), str(_xnm))
_xbx = (_vl["mech"]["base_x"] + _vl["mech"]["rod_x"]) / 2
_xq2 = copy.deepcopy(_wq)
_xq2["lift"]["parts"] = {"sub_cross_x": [_xbx], "sub_cross_d": max(0.0, (_vl["mech"]["base_d"] + _vl["mech"]["rod_d"]) / 2 - 20)}
_xc2 = body.hoist_clash(body.normalize(_xq2))
_xh3 = [h_ for h_ in _xc2["hits"] if "เฟรมล่าง" in h_["b"] and h_["part"] == "cyl"]
ok("ตรวจการชน: วางคานขวางของเฟรมล่างตรงแนวกระบอก → แจ้งว่ากระบอกทับคานนั้นตั้งแต่ตอนวางราบ",
   _xc2["sub_cross"] == 1 and len(_xh3) == 1 and _xh3[0]["deg0"] == 0 and _xh3[0]["gap"] < -20, str(_xc2["hits"])[:300])
_xq3 = copy.deepcopy(_wq)
_xq3["lift"]["parts"] = {"width": float(_wq["W"])}
ok("ตรวจการชน: ชุดยกกว้างขึ้นจนถึงคานยาวและคานยื่น → มีชิ้นใต้พื้นให้เทียบมากขึ้น",
   body.hoist_clash(body.normalize(_xq3))["n_obs"] > _xc["n_obs"])
def _xbad(parts_, word_):
    q_ = copy.deepcopy(_wq)
    q_["lift"]["parts"] = parts_
    try:
        body.normalize(q_)
    except ValueError as ex_:
        return word_ in str(ex_)
    return False
_xq4 = copy.deepcopy(_wq)
_xq4["lift"]["parts"] = {"pin_d": "", "mat": None}
ok("ขนาดชิ้นส่วนชุดยก: ค่าผิดถูกแจ้งเป็นภาษาไทยว่าช่องไหน · ไม่ได้กรอกสักช่อง = ไม่เก็บ",
   _xbad({"mat": "ไม้"}, "วัสดุ") and _xbad({"pin_d": 40, "lug_w": 30}, "ความกว้างหูยก") and _xbad({"arm_sec": "อะไร"}, "หน้าตัดแขนล่าง")
   and _xbad({"plate_t": -1}, "ความหนาแผ่นแขนบน") and _xbad({"sub_cross_x": ["ก"]}, "รายการตัวเลข") and "parts" not in body.normalize(_xq4)["lift"])
from rrs_cae import service as _sv46   # noqa: E402
_xs = {"kind": "dump", "mesh": 150, "lift": {**_vl, "pressure": 160, "parts": {"plate_t": 2.0}}}
_xa = body.analyze(_xs, detail=False)
_xs0 = copy.deepcopy(_xs)
_xs0["lift"].pop("parts")
_xa0 = body.analyze(_xs0, detail=False)
_xrr = [r_ for r_ in _xa["rules"] if str(r_.get("key")).startswith("hoist_s_")]
_xnj = lambda r_: sorted((k_["key"], k_["status"]) for k_ in r_["rules"] if k_.get("status") != "info")
ok("ผลวิเคราะห์: มีแถวข้อมูลกำลังชุดยก 5 แถว (ไม่ตัดสิน) · แผ่นแขนบางมาก → มีคำเตือนกำลัง · ผลตัดสินและสถานะไม่เปลี่ยนเพราะข้อมูลชุดยก",
   len(_xrr) == 5 and all(r_["status"] == "info" and r_["unit"] == "MPa" and r_["util"] == 0.0 and "ไม่รวมในผลตัดสิน" in r_["where"] for r_ in _xrr)
   and any(w_["k"] == "strength" and "แรงกดที่รูสลักของแผ่นแขนบน" in w_["t"] for w_ in _xa["hoist_check"])
   and not any(w_["k"] == "strength" and "แรงกดที่รูสลักของแผ่นแขนบน" in w_["t"] for w_ in _xa0.get("hoist_check") or [])
   and not any(w_["k"] in ("strength", "clash") for w_ in _xa.get("hoist_warn") or [])
   and [i_["p"] for i_ in _sv46.fea_ready({**_xa, "pending": []})["items"] if i_["k"] == "hoist_parts"][:1] == [["lift.parts.pin_d"]]
   and _xnj(_xa) == _xnj(_xa0) and _xa["status"] == _xa0["status"], str([(r_["key"], round(r_["u"], 2)) for r_ in _xrr]))
ok("ผลวิเคราะห์: บอกช่องที่ต้องกรอกเพิ่ม (ยังเป็นค่าตั้งต้น) พร้อมค่าที่ใช้ · ช่องที่กรอกแล้วไม่อยู่ในรายการ · ผลตรวจการชนแนบไปกับตารางท่าของภาพจำลอง",
   [q_["k"] for q_ in _xa0["hoist_todo"]] == list(body.HOIST_PART_NEED) and "plate_t" not in [q_["k"] for q_ in _xa["hoist_todo"]]
   and all(q_["label"] and q_["used"] not in (None, "") for q_ in _xa0["hoist_todo"]) and isinstance(_xa["hoist"]["clash"]["hits"], list)
   and any(a_.get("k") == "hoist_clash" for a_ in _xa["assumptions"]))
from rrs_cae.fea import report as _rp46   # noqa: E402
_xhtml = _rp46.html({**_xa0, "pending": []}, {"rev": 1, "latest": 1, "report_no": "T-46", "date": "2026-12-15"})
ok("รายงาน: บอกขนาดชิ้นส่วนของชุดยกที่ใช้คำนวณ และช่องที่ยังเป็นค่าตั้งต้นของโปรแกรม",
   "ขนาดที่ใช้: สลัก Ø40" in _xhtml and "ยังเป็นค่าตั้งต้นของโปรแกรม" in _xhtml and "ไม่ได้ตรวจรอยเชื่อม" in _xhtml)

# ---- รุ่น 2.47: นำเข้าแบบอ่านขนาดชิ้นส่วนของชุดยก · เพลาหัวเข่ายาวพาดข้ามแนวกระบอก = ขีดของชุดแขนเมื่อกระบอกแตะเพลา
print("\n[2.47] ชุดยกแบบกรรไกร: ขนาดชิ้นส่วนจากแบบที่นำเข้า และมุมที่กระบอกแตะเพลาหัวเข่า")
_yi = recognize.recognize(step.read(stepgen.dump_body({"lugs": True, "scissor": True, "bore": 100}, names=False), faces=True), "dump")
_yp = _yi["spec"]["lift"].get("parts") or {}
ok("นำเข้าแบบ: อ่านขนาดชิ้นส่วนของชุดยกจากรูปชิ้น (Ø สลักจากรู · ความหนาและขอบแผ่นแขน · แขนล่าง · หูยก · Ø นอกเสื้อกระบอก · ความกว้าง · เพลาหัวเข่ายาวพาดข้าม)",
   abs(_yp.get("pin_d", 0) - 42) <= 1 and abs(_yp.get("pin_rod_d", 0) - 52) <= 1 and abs(_yp.get("plate_t", 0) - 10) < 0.2 and _yp.get("plate_n") == 2
   and abs(_yp.get("plate_e", 0) - 35) <= 1 and _yp.get("arm_sec") == "flat 40x10" and _yp.get("arm_n") == 2 and abs(_yp.get("lug_t", 0) - 12) < 0.2
   and abs(_yp.get("lug_w", 0) - 120) <= 1 and _yp.get("lug_n") == 2 and abs(_yp.get("cyl_od", 0) - 115) <= 1 and 300 < _yp.get("width", 0) < 400
   and _yp.get("knee_through") == "yes", str(_yp))
_ya = [a_ for a_ in _yi["spec"].get("assumed") or [] if "lift.parts.pin_d" in a_.get("p", [])]
ok("นำเข้าแบบ: ขนาดชิ้นส่วนของชุดยกถูกบันทึกว่าอ่านจากแบบ (ให้ตรวจกับของจริง) และบอกว่าวัสดุยังต้องกรอกเอง",
   len(_ya) == 1 and "อ่านจากรูปชิ้นในแบบ" in _ya[0]["t"] and "วัสดุสลัก" in _ya[0]["t"] and "ตรวจกับของจริง" in _ya[0]["t"], str(_ya)[:200])
_yn = body.normalize(copy.deepcopy(_yi["spec"]))
ok("นำเข้าแบบ: ขนาดที่อ่านได้ผ่านการตรวจค่าแบบ และช่องที่ต้องกรอกเพิ่มเหลือเฉพาะวัสดุ กับขนาดบานพับ/หูจุดหมุน (รุ่น 2.60 — ยังไม่อ่านจากแบบ)",
   body.hoist_parts(_yn["lift"])[1] == ["pin_mat", "mat", "hinge_pin_d", "hinge_t", "hinge_w", "base_t"]
   and all(w_ in _ya[0]["t"] for w_ in ("Ø สลักบานพับท้าย", "ยังต้องกรอกเอง")), str(body.hoist_parts(_yn["lift"])[1]))
ok("นำเข้าแบบ: ไม่มีกลไกชุดยกแบบกรรไกรในแบบ = ไม่ใส่ขนาดชิ้นส่วน",
   "parts" not in recognize.recognize(step.read(stepgen.dump_body({"lugs": True}, names=False), faces=True), "dump")["spec"]["lift"])
_yl0 = {**_vl, "cyl_max": 2000}
_yt0 = body.hoist_travel(_yl0, table=True)
_yt1 = body.hoist_travel({**_yl0, "parts": {"knee_through": "yes"}}, table=True)
_yt2 = body.hoist_travel({**_yl0, "parts": {"knee_through": "no"}})
_yD = (_vl["mech"]["base_x"], -_vl["mech"]["base_d"])
def _ygap(row_):
    (ax_, az_), (bx_, bz_) = row_[1], row_[2]
    ex_, ez_ = bx_ - _yD[0], bz_ - _yD[1]
    l2_ = ex_ * ex_ + ez_ * ez_
    u_ = min(1.0, max(0.0, ((ax_ - _yD[0]) * ex_ + (az_ - _yD[1]) * ez_) / l2_))
    return math.hypot(ax_ - _yD[0] - u_ * ex_, az_ - _yD[1] - u_ * ez_), u_ * math.sqrt(l2_)
_yg, _yu = _ygap(_yt1["tab"][-1])
_yr = (115 / 2 if _yu < 0.8 * 602 else 0.26 * 115) + 20
ok("ช่วงยก: เพลาหัวเข่ายาวพาดข้ามแนวกระบอก → ชุดแขนถึงขีดเมื่อกระบอกแตะเพลา ก่อนถึงขีดเดิม · ท่าสุดท้ายกระบอกยังไม่ทับเพลา ห่างไม่เกิน 3 มม.",
   _yt1["lim_by"] == "contact" and _yt0["lim_by"] in ("dead", "straight") and _yt1["lim_deg"] < _yt0["lim_deg"] - 0.5
   and 0 <= _yg - _yr < 3.0 and _yt1["by"] == "linkage" and any("แตะเพลาหัวเข่า" in w_ for w_ in _yt1["warn"]),
   f"{_yt1['lim_deg']:.2f} / {_yt0['lim_deg']:.2f} gap {_yg - _yr:.2f}")
ok("ช่วงยก: ระบุว่าไม่ใช่เพลายาว หรือไม่ระบุ = ขีดของชุดแขนเหมือนเดิม",
   abs(_yt2["lim_deg"] - _yt0["lim_deg"]) < 1e-9 and _yt2["lim_by"] == _yt0["lim_by"])
_yq = copy.deepcopy(_wq)
_yq["lift"] = {**_yq["lift"], "cyl_max": 2000, "parts": {"knee_through": "yes"}}
_yc1 = body.hoist_clash(body.normalize(_yq))
_yq["lift"]["parts"] = {"knee_through": "no"}
_yc2 = body.hoist_clash(body.normalize(_yq))
_yq["lift"].pop("parts")
_yc0 = body.hoist_clash(body.normalize(_yq))
_ykn = lambda c_: [h_ for h_ in c_["hits"] + c_["near"] if "เพลาหัวเข่า" in h_["b"]]
ok("ตรวจการชน: เพลายาว = ภาพหยุดก่อนกระบอกทับเพลา (เหลือแค่ชิด) · ไม่ใช่เพลายาว = ไม่เทียบกับเพลาหัวเข่า · ไม่ระบุ = เทียบเผื่อไว้และบอกว่าเป็นเงื่อนไข",
   _ykn(_yc1) and all(h_["deg0"] is None and h_["b"] == "เพลาหัวเข่า" for h_ in _ykn(_yc1)) and not _ykn(_yc2)
   and any(h_["deg0"] is not None and "ถ้าเป็นเพลายาว" in h_["b"] for h_ in _ykn(_yc0)), str([(h_["b"], h_["gap"]) for h_ in _ykn(_yc1) + _ykn(_yc0)]))
_ysim = body.hoist_sim(body.normalize({"kind": "dump", "lift": {**_yl0, "parts": {"knee_through": "yes"}}}))
_ybad = ""
try:
    body.normalize({"kind": "dump", "lift": {**_vl, "parts": {"knee_through": "maybe"}}})
except ValueError as ex_:
    _ybad = str(ex_)
ok("ภาพจำลอง: ตารางท่าบอกว่าเพลาหัวเข่าเป็นเพลายาว และจบที่มุมที่กระบอกแตะเพลา · ค่าที่ไม่ใช่ yes/no ถูกแจ้ง",
   _ysim["knee_through"] == "yes" and _ysim["lim_by"] == "contact" and abs(_ysim["end_deg"] - _yt1["lim_deg"]) < 0.06 and "yes หรือ no" in _ybad, _ybad)

# ---- รุ่น 2.48: วิเคราะห์ระยะชักของกระบอก · ข้อมูลกระบอกของแต่ละคัน (ระยะชัก Ø ก้าน มุมยกที่ต้องการ อัตราไหลของปั๊ม)
print("\n[2.48] ชุดยกแบบกรรไกร: วิเคราะห์ระยะชักของกระบอก และข้อมูลกระบอกของแต่ละคัน")
_zt = body.hoist_travel(_vl)
_zk = body.hoist_stroke(_vl)
ok("ระยะชัก: ระยะชักที่ใช้ถึงมุมยกสุด = ความยาวกระบอกที่มุมยกสุด − ความยาวหดสุด · ที่เหลือ = ยืดสุด − ความยาวที่มุมยกสุด · รวมกันเท่าระยะชักของกระบอก",
   _zk is not None and abs(_zk["stroke"] - 298) < 1e-6 and abs(_zk["end"] - _zt["tilt"]) < 1e-9 and abs(_zk["used"] - (_zt["tilt_len"] - 602)) < 1e-6
   and abs(_zk["used"] + _zk["left"] - _zk["stroke"]) < 1e-6 and abs(_zk["pre"] - (_zt["flat"] - 602)) < 1e-6,
   f"{_zk['used']:.1f} + {_zk['left']:.1f} = {_zk['stroke']:.1f}")
_zr = _zk["tab"]
ok("ระยะชัก: ตารางมุมยกเริ่มที่วางราบ จบที่มุมยกสุด ความยาวกระบอกเพิ่มขึ้นตลอด และแถวแรกตรงกับระยะสลักตอนวางราบ",
   _zr[0]["deg"] == 0 and abs(_zr[0]["len"] - _zt["flat"]) < 1e-6 and _zr[-1]["end"] and abs(_zr[-1]["len"] - _zt["tilt_len"]) < 0.05
   and all(b_["len"] > a_["len"] for a_, b_ in zip(_zr, _zr[1:])) and all(r_["rate"] > 0 for r_ in _zr), str(len(_zr)))
_zw = body.hoist_stroke({**_vl, "tilt_want": _zt["tilt"] + 4})
_zw2 = body.hoist_stroke({**_vl, "cyl_max": 602 + _zw["want"]["stroke"] + 1, "tilt_want": _zt["tilt"] + 4}) if _zw["want"]["len"] else None
ok("ระยะชัก: มุมยกที่ต้องการเกินที่กระบอกยกถึง → บอกความยาวยืดสุดและระยะชักที่ต้องมี และจำนวนที่ขาด · ใส่กระบอกตามที่บอกแล้วยกถึง",
   _zw["want"]["ok"] is False and _zw["want"]["why"] == "stroke" and abs(_zw["want"]["short"] - (_zw["want"]["len"] - 900)) < 1e-6
   and _zw["warn_k"] == ["want"] and "ขาด" in _zw["warn"][0] and _zw2 is not None and _zw2["want"]["ok"] is True and not _zw2["warn"],
   _zw["warn"][0][:80] if _zw["warn"] else "")
_zl = body.hoist_stroke({**_vl, "cyl_max": 5000, "tilt_want": 88})
ok("ระยะชัก: มุมยกที่ต้องการเกินขีดของชุดแขน → บอกว่ากระบอกยาวขึ้นไม่ช่วย",
   _zl["want"]["why"] == "linkage" and _zl["want"]["len"] is None and "ไม่ช่วย" in _zl["warn"][0])
_zf = body.hoist_stroke({**_vl, "pressure": 160, "cyl_rod": 60, "pump_lpm": 12, "cyl_n": 1})
_za = math.pi / 4 * 100 ** 2
ok("ระยะชัก: แรงดัน = ความดัน × พื้นที่ลูกสูบ · แรงดึงกลับใช้พื้นที่วงแหวน · น้ำมัน = พื้นที่ × ระยะที่กระบอกยืดจากวางราบ · เวลายก = น้ำมัน ÷ อัตราไหล",
   abs(_zf["push_kg"] - _za * 16 / (body.G / 1000.0)) < 1 and abs(_zf["pull_kg"] / _zf["push_kg"] - (1 - 0.36)) < 1e-6
   and abs(_zf["vol_l"] - _za * _zf["travel"] / 1e6) < 1e-6 and abs(_zf["tank_l"] - 0.36 * _zf["vol_l"]) < 1e-6
   and abs(_zf["up_s"] - _zf["vol_l"] / 12 * 60) < 1e-6, f"{_zf['push_kg']:.0f} กก. {_zf['vol_l']:.2f} ล. {_zf['up_s']:.1f} วิ")
_zb = body.hoist_stroke({**_vl, "pressure": 160, "cyl_rod": 20})
ok("ระยะชัก: ก้านเล็กเกิน → เตือนการโก่งของก้าน (ออยเลอร์ ประมาณ) · ก้าน Ø60 ไม่เตือน",
   _zb["rod_chk"]["sf"] < body.HOIST_ROD_SF and _zb["warn_k"] == ["rod"] and _zf["rod_chk"]["sf"] > body.HOIST_ROD_SF and not _zf["warn"]
   and abs(_zf["rod_chk"]["sf"] / _zb["rod_chk"]["sf"] - 81) < 0.01, f"{_zb['rod_chk']['sf']:.2f} / {_zf['rod_chk']['sf']:.1f}")
_zq = copy.deepcopy(_wq)
_zq["lift"] = {**_zq["lift"], "cyl_max": None, "cyl_stroke": 413, "cyl_min": 600}
_zn = body.normalize(copy.deepcopy(_zq))
_zq2 = copy.deepcopy(_zq)
_zq2["lift"].update({"cyl_min": None, "cyl_max": 1013})
_zn2 = body.normalize(_zq2)
ok("ข้อมูลกระบอก: กรอกหดสุด + ระยะชัก → โปรแกรมคิดยืดสุดให้ · กรอกยืดสุด + ระยะชัก → คิดหดสุดให้",
   abs(_zn["lift"]["cyl_max"] - 1013) < 1e-6 and abs(_zn2["lift"]["cyl_min"] - 600) < 1e-6 and "cyl_stroke" not in _wq["lift"])
def _zbad(**kw):
    q_ = copy.deepcopy(_wq)
    q_["lift"] = {**q_["lift"], **kw}
    try:
        body.normalize(q_)
    except ValueError as ex_:
        return str(ex_)
    return ""
ok("ข้อมูลกระบอก: ระยะชักไม่ตรงกับยืดสุด − หดสุด / ก้านใหญ่กว่าลูกสูบ / มุมยกที่ต้องการเกินช่วง → แจ้งผิดพลาดเป็นข้อความ",
   "ไม่ตรงกัน" in _zbad(cyl_min=600, cyl_max=1013, cyl_stroke=400) and "ต้องเล็กกว่า" in _zbad(cyl_rod=120) and _zbad(tilt_want=95) != ""
   and _zbad(cyl_min=600, cyl_max=1013, cyl_stroke=413) == "" and _zbad(cyl_rod=60, tilt_want=45, pump_lpm=10) == "")
ok("ระยะชัก: ไม่มีกลไกชุดยก = ไม่วิเคราะห์", body.hoist_stroke({k_: v_ for k_, v_ in _vl.items() if k_ != "mech"}) is None)
_zo = body.hoist_stroke({k_: v_ for k_, v_ in _vl.items() if k_ not in ("cyl_min", "cyl_max")})
ok("ระยะชัก: ยังไม่ได้กรอกความยาวกระบอก → นับจากตอนวางราบ บอกความยาวที่ต้องมีถึงขีดของชุดแขน",
   _zo["stroke"] is None and _zo["from_min"] is False and abs(_zo["tab"][0]["ext"]) < 1e-9 and abs(_zo["used"] - (_zo["end_len"] - _zo["flat"])) < 1e-6
   and _zo["left"] is None)

# ---- รุ่น 2.55: บอกว่าอะไรจำกัดมุมยก และเปลี่ยนกระบอกแล้วอะไรเปลี่ยน
print("\n[2.55] ชุดยกแบบกรรไกร: ตัวจำกัดมุมยก — กระบอก ชุดแขน หรือหาไม่ได้")
_ua, _ub = body.hoist_stroke({**_vl, "cyl_max": 5000}), body.hoist_stroke({**_vl, "cyl_max": 6000})
ok("ตัวจำกัดมุมยก: กระบอกสั้นกว่าที่ชุดแขนใช้ = จำกัดโดยระยะชัก และบอกว่ากระบอกยาวขึ้นมุมยกจะเพิ่ม",
   _zk["limit"] == "stroke" and "ระยะชักของกระบอก" in _zk["verdict"] and "จะเพิ่ม" in _zk["verdict"], _zk["verdict"][:70])
ok("ตัวจำกัดมุมยก: กระบอกยาวกว่าที่ชุดแขนใช้ = จำกัดโดยชุดแขน เปลี่ยนกระบอกแล้วมุมยกสุดเท่าเดิม ต่างกันเฉพาะระยะชักที่เหลือ และบอกเหตุผลไว้",
   _ua["limit"] == "linkage" and _ub["limit"] == "linkage" and abs(_ua["end"] - _ub["end"]) < 1e-9 and abs(_ub["left"] - _ua["left"] - 1000) < 1e-6
   and "ไม่ใช่กระบอก" in _ua["verdict"] and "มุมยกสุดไม่เปลี่ยน" in _ua["verdict"], _ua["verdict"][:70])
ok("ตัวจำกัดมุมยก: ยังไม่ได้กรอกความยาวกระบอก = บอกให้กรอก ไม่ใช่คำเตือน", _zo["limit"] == "none" and "ยังไม่ได้กรอก" in _zo["verdict"] and not _zo["warn"])
_ul = {"type": "scissor", "hinge_x": 1700, "cyl_x": 800,     # บานพับใกล้หูยก: ชุดแขนไม่ถึงขีดในช่วงที่ไล่มุม
       "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160, "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42}}
_ut = body.hoist_travel(_ul)
_uc, _ud = body.hoist_stroke({**_ul, "cyl_max": 5000}), body.hoist_stroke({**_ul, "cyl_max": 6000})
ok("ตัวจำกัดมุมยก: กระบอกยาวกว่าที่ใช้ และชุดแขนไม่ถึงขีดในช่วงที่ไล่มุม = บอกตรง ๆ ว่าหามุมยกสุดไม่ได้ เป็นคำเตือนให้ตรวจตำแหน่งสลัก",
   _ut["lim_deg"] is None and _uc["limit"] == "nolimit" and _uc["tilt"] is None and _uc["warn_k"] == ["want"]
   and "หามุมยกสุดไม่ได้" in _uc["warn"][0] and "<b>" not in _uc["warn"][0] and _ud["limit"] == "nolimit", _uc["warn"][0][:60])
_ue = body.hoist_stroke({**_ul, "cyl_max": 5000, "tilt_stop": 45})
ok("ตัวจำกัดมุมยก: กรณีหามุมยกสุดไม่ได้ พอกรอกมุมของตัวหยุด = ได้มุมยกสุดตามตัวหยุด และคำเตือนหายไป",
   _ue["limit"] == "stop" and abs(_ue["end"] - 45) < 0.06 and not _ue["warn"], str(_ue["limit"]) + " " + str(_ue["end"]))

# ---- รุ่น 2.57: คลังชุดยก (ขนาดประจำตัวของชุดยก + ตำแหน่งติดตั้งของคัน) และคลังกระบอก
print("\n[2.57] คลังชุดยก และคลังกระบอก")
_k0 = body.hoist_kit_of(_ul)
ok("คลังชุดยก: ขนาดประจำตัวของชุดยกมาจากระยะระหว่างสลัก (แขนล่าง และสามจุดบนแผ่นแขนบน)",
   _k0 is not None and abs(_k0["low"] - math.hypot(780, 10)) < 0.01 and abs(_k0["ac"] - math.hypot(600, 110)) < 0.01
   and abs(_k0["ab"] - math.hypot(180, 108)) < 0.01 and abs(_k0["bc"] - math.hypot(420, 2)) < 0.01 and _k0["sa"] in (1, -1) and _k0["sb"] in (1, -1), str(_k0))
ok("คลังชุดยก: กระบอกดันตรง หรือสลักยังกรอกไม่ครบ = ไม่มีขนาดประจำตัว",
   body.hoist_kit_of({**_ul, "type": "cyl"}) is None and body.hoist_kit_of({**_ul, "mech": {"top_d": 40}}) is None)
_ka, _kb = body.hoist_kit_place(_k0, (800.0, -40.0), (980.0, -160.0))
ok("คลังชุดยก: ติดตั้งที่ตำแหน่งเดิม → ได้สลักหัวเข่าและสลักปลายก้านกระบอกตำแหน่งเดิม",
   abs(_ka[0] - 200) < 0.01 and abs(_ka[1] + 150) < 0.01 and abs(_kb[0] - 380) < 0.01 and abs(_kb[1] + 42) < 0.01, f"{_ka} {_kb}")
_kc, _kd = body.hoist_kit_place(_k0, (930.0, -55.0), (1110.0, -175.0))
ok("คลังชุดยก: ย้ายทั้งชุดไปติดตั้งที่อื่น (ถอยหลัง 130 ต่ำลง 15 มม.) → สลักทุกจุดย้ายตามเท่ากัน",
   abs(_kc[0] - 330) < 0.01 and abs(_kc[1] + 165) < 0.01 and abs(_kd[0] - 510) < 0.01 and abs(_kd[1] + 57) < 0.01, f"{_kc} {_kd}")
_kn = body.normalize({**body.defaults("dump"), "lift": {**body.defaults("dump")["lift"], "type": "scissor", "hinge_x": 1800, "cyl_x": 900,
                                                        "kit": {**_k0, "name": "  ชุดยกทดสอบ  "}, "cyl_name": "  กระบอกทดสอบ ",
                                                        "mech": {"top_d": 40, "hinge_d": 150, "base_x": 1080, "base_d": 160, "knee_x": 5, "rod_x": 7}}})
_km = _kn["lift"]["mech"]
ok("คลังชุดยก: แบบที่ใช้ชุดยกจากคลัง — โปรแกรมคิดสลักหัวเข่าและสลักปลายก้านจากตำแหน่งติดตั้งของคัน (ทับค่าที่กรอกค้างไว้)",
   abs(_km["knee_x"] - 300) < 0.02 and abs(_km["knee_d"] - 150) < 0.02 and abs(_km["rod_x"] - 480) < 0.02 and abs(_km["rod_d"] - 42) < 0.02
   and _kn["lift"]["kit"]["name"] == "ชุดยกทดสอบ" and _kn["lift"]["cyl_name"] == "กระบอกทดสอบ", str(_km))
_kn2 = body.normalize(_json.loads(_json.dumps(_kn)))
ok("คลังชุดยก: ตรวจค่าซ้ำแล้วได้ค่าเดิม (บันทึกแล้วเปิดใหม่ไม่เลื่อน)", _kn2["lift"]["mech"] == _km and _kn2["lift"]["kit"] == _kn["lift"]["kit"])
_kt1, _kt2 = body.hoist_travel(_kn["lift"]), body.hoist_travel({**_ul, "hinge_x": 1800, "cyl_x": 900, "mech": {**_ul["mech"], "base_x": 1080, "knee_x": 300, "rod_x": 480}})
ok("คลังชุดยก: ผลช่วงยกของแบบที่ใช้ชุดยกจากคลัง = ผลของแบบที่กรอกสลักเองที่ตำแหน่งเดียวกัน",
   abs(_kt1["flat"] - _kt2["flat"]) < 0.05 and (_kt1["lim_deg"] is None) == (_kt2["lim_deg"] is None)
   and (_kt1["lim_deg"] is None or abs(_kt1["lim_deg"] - _kt2["lim_deg"]) < 0.11), f'{_kt1["flat"]:.2f} {_kt2["flat"]:.2f}')
_khs = body.hoist_stroke({**_kn["lift"], "cyl_min": 500, "cyl_max": 900})
ok("คลังชุดยก/กระบอก: ผลวิเคราะห์ระยะชักบอกชื่อชุดยกและชื่อกระบอกที่ใช้คิด",
   _khs["kit_name"] == "ชุดยกทดสอบ" and _khs["cyl_name"] == "กระบอกทดสอบ" and "kit_name" not in body.hoist_stroke({**_ul, "cyl_max": 5000}))


def _kerr(fn, *a):
    try:
        fn(*a)
        return ""
    except ValueError as ex:
        return str(ex)


_kdef = body.defaults("dump")
_ke1 = _kerr(body.normalize, {**_kdef, "lift": {**_kdef["lift"], "type": "scissor", "cyl_x": 900, "kit": _k0, "mech": {"top_d": 40, "base_x": 3000, "base_d": 160}}})
_ke2 = _kerr(body.normalize, {**_kdef, "lift": {**_kdef["lift"], "type": "scissor", "cyl_x": 900, "kit": _k0, "mech": {"top_d": 40}}})
_ke3 = _kerr(body.normalize, {**_kdef, "lift": {**_kdef["lift"], "type": "cyl", "kit": _k0}})
_ke4 = _kerr(body.normalize, {**_kdef, "lift": {**_kdef["lift"], "type": "scissor", "kit": {"low": 700, "ac": 600, "ab": 100, "bc": 100}}})
ok("คลังชุดยก: ตำแหน่งติดตั้งที่แขนต่อกันไม่ถึง · ยังไม่กรอกตำแหน่งติดตั้ง · ใช้กับกระบอกดันตรง · ขนาดต่อเป็นสามเหลี่ยมไม่ได้ = แจ้งเป็นภาษาไทย",
   "ติดตั้งที่ตำแหน่งนี้ไม่ได้" in _ke1 and "ยังไม่ได้กรอกตำแหน่งติดตั้ง" in _ke2 and "จุดหมุนบนเฟรมล่าง" in _ke2 and "เท่านั้น" in _ke3
   and "สามเหลี่ยมไม่ได้" in _ke4, " | ".join(x[:40] for x in (_ke1, _ke2, _ke3, _ke4)))
_kx = body.normalize({**_kdef, "lift": {**_kdef["lift"], "kit": None, "cyl_name": "  "}})
ok("คลังชุดยก: ไม่ได้เลือกชุดยกจากคลัง และชื่อกระบอกว่าง = ไม่เก็บช่องนี้ในแบบ", "kit" not in _kx["lift"] and "cyl_name" not in _kx["lift"])
_ki = body.kit_item_from({**_ul, "parts": {"pin_d": 35, "plate_t": 12, "sub_cross_x": [900]}, "rated_kg": 3000}, " ชุดยก 3 ตัน ")
ok("คลังชุดยก: รายการที่เก็บเข้าคลัง = ชื่อ ขนาดประจำตัว ตำแหน่งติดตั้งอ้างอิง ชิ้นส่วนของชุดยก (ไม่เอาคานของเฟรมล่าง) และพิกัด",
   _ki["name"] == "ชุดยก 3 ตัน" and _ki["kit"]["name"] == "ชุดยก 3 ตัน" and abs(_ki["kit"]["ac"] - _k0["ac"]) < 1e-6
   and _ki["ref"] == {"top_d": 40.0, "base_dx": 180.0, "base_d": 160.0} and _ki["parts"] == {"pin_d": 35, "plate_t": 12} and _ki["rated_kg"] == 3000.0, str(_ki)[:120])
_ki2 = body.kit_item_from(_kn["lift"], "สำเนา")
ok("คลังชุดยก: บันทึกเข้าคลังจากคันที่ใช้ชุดยกจากคลังอยู่แล้วก็ได้ (ขนาดเดิม · ตำแหน่งอ้างอิงเป็นของคันนี้)",
   abs(_ki2["kit"]["low"] - _k0["low"]) < 0.01 and abs(_ki2["ref"]["base_dx"] - 180) < 1e-6 and _ki2["kit"]["name"] == "สำเนา")
ok("คลังชุดยก: ไม่ตั้งชื่อ · สลักไม่ครบ · ไม่ใช่ชุดยกแบบกรรไกร = ไม่ให้บันทึก บอกเหตุผล",
   "ตั้งชื่อ" in _kerr(body.kit_item_from, _ul, " ") and "ให้ครบ" in _kerr(body.kit_item_from, {**_ul, "mech": {"top_d": 40}}, "ก")
   and "เฉพาะ" in _kerr(body.kit_item_from, {**_ul, "type": "cyl"}, "ก"))
_kc1 = body.cyl_item_clean({"bore": 100, "rod": "60", "pressure": 160, "min": 600, "stroke": 413, "note": "ทดสอบ"}, " Ø100 ชัก 413 ")
_kc2 = body.cyl_item_clean({"name": "ข", "max": 1000, "stroke": 400})
ok("คลังกระบอก: กรอก 2 ใน 3 ของ หดสุด · ระยะชัก · ยืดสุด → คิดช่องที่เหลือให้ · ชื่อตัดช่องว่างหัวท้าย",
   _kc1["name"] == "Ø100 ชัก 413" and abs(_kc1["max"] - 1013) < 1e-9 and _kc1["rod"] == 60.0 and _kc1["note"] == "ทดสอบ" and abs(_kc2["min"] - 600) < 1e-9, str(_kc1))
ok("คลังกระบอก: ไม่ตั้งชื่อ · ก้านไม่เล็กกว่าลูกสูบ · ยืดสุดไม่มากกว่าหดสุด · สามช่องไม่ตรงกัน · ไม่มีข้อมูลสักช่อง = ไม่ให้บันทึก",
   "ตั้งชื่อ" in _kerr(body.cyl_item_clean, {"bore": 100}, "") and "เล็กกว่า" in _kerr(body.cyl_item_clean, {"bore": 50, "rod": 50}, "ก")
   and "มากกว่า" in _kerr(body.cyl_item_clean, {"min": 900, "max": 800}, "ก") and "ไม่ตรงกัน" in _kerr(body.cyl_item_clean, {"min": 600, "max": 1000, "stroke": 300}, "ก")
   and "สักช่อง" in _kerr(body.cyl_item_clean, {}, "ก") and "ตัวเลข" in _kerr(body.cyl_item_clean, {"bore": "ร้อย"}, "ก"))
ok("คลังกระบอก: ชื่อช่องของรายการกระบอกจับคู่กับช่องของชุดยกในแบบครบ 6 ช่อง",
   set(body.CYL_TO_LIFT) == {k_ for k_, _t in body.CYL_ITEM} and set(body.CYL_TO_LIFT.values()) == {"bore", "cyl_rod", "pressure", "cyl_min", "cyl_stroke", "cyl_max"})
from rrs_cae.fea import report as _rep57
_kh = _rep57._hoist_stroke_html(_khs)
ok("คลังชุดยก/กระบอก: รายงานคำนวณบอกชื่อกระบอกและชื่อชุดยกจากคลัง", "กระบอก: กระบอกทดสอบ" in _kh and "ชุดยกจากคลัง: ชุดยกทดสอบ" in _kh)
from rrs_cae import fea_docs as _fd57
ok("คลังชุดยก/กระบอก: ตารางเทียบฉบับมีชื่อไทยของช่องใหม่ (ไม่โชว์ชื่อช่องภาษาโปรแกรม)",
   "ชื่อ/รุ่นของกระบอก" in _fd57.label("lift.cyl_name") and "แขนล่าง" in _fd57.label("lift.kit.low") and "ชุดยกจากคลัง" in _fd57.label("lift.kit.name"))

# ---- รุ่น 2.58: ตัวช่วยจากมุมยกที่ต้องการ (โจทย์กลับด้านของการวิเคราะห์ระยะชัก) — ข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน
print("\n[2.58] ตัวช่วยจากมุมยกที่ต้องการ")
_fa = {"type": "scissor", "hinge_x": 2300, "cyl_x": 1400, "cyl_min": 600, "cyl_max": 800, "tilt_want": 50,
       "mech": {"top_d": 40, "hinge_d": 150, "base_x": 1580, "base_d": 160, "knee_x": 800, "knee_d": 150, "rod_x": 980, "rod_d": 42}}
ok("ตัวช่วยมุมยก: ไม่ได้กรอกมุมยกที่ต้องการ · ไม่ใช่ชุดยกแบบกรรไกร · สลักยังกรอกไม่ครบ = ไม่มีตัวช่วย",
   body.hoist_fit({k_: v_ for k_, v_ in _fa.items() if k_ != "tilt_want"}) is None and body.hoist_fit({**_fa, "type": "cyl"}) is None
   and body.hoist_fit({**_fa, "mech": {"top_d": 40}}) is None)
_f0 = body.hoist_fit(_fa)
_ft = body.hoist_travel({**_fa, "cyl_max": _f0["cyl"]["max"]})
ok("ตัวช่วยมุมยก: ทางเลือกคงตำแหน่งติดตั้ง — กระบอกที่ยืดสุดเท่าที่บอก สุดระยะชักที่มุมที่ต้องการพอดี และบอกว่ากระบอกที่กรอกสั้นไปเท่าไร",
   _f0["reach"] and not _f0["ok"] and _ft["by"] == "stroke" and abs(_ft["tilt"] - 50) < 0.1 and _f0["cyl"]["max"] > 800
   and abs(_f0["cyl"]["diff"] - (800 - _f0["cyl"]["max"])) < 1e-6 and abs(_f0["cyl"]["stroke"] - (_f0["cyl"]["max"] - 600)) < 1e-6
   and "สั้นไป" in _f0["lines"][0]["t"] and "act" not in _f0["lines"][0], f'{_f0["cyl"]["max"]:.2f} {_ft["tilt"]:.3f}')
_fm = _f0["move"]
_fs = body.hoist_shift(_fa, _fm["d"])
_fst = body.hoist_travel(_fs)
ok("ตัวช่วยมุมยก: ทางเลือกคงกระบอก — กระบอกสั้นไป ต้องเลื่อนชุดยกทั้งชุดเข้าหาบานพับ และเลื่อนตามนั้นแล้วกระบอกสุดระยะชักที่มุมที่ต้องการ",
   _fm["found"] and 0 < _fm["d"] < _fm["d_hi"] and _fst["by"] == "stroke" and abs(_fst["tilt"] - 50) < 0.3 and abs(_fm["tilt"] - _fst["tilt"]) < 1e-6
   and _fm["thrust"] > 1.0, f'd={_fm["d"]} tilt={_fst["tilt"]:.3f}')
ok("ตัวช่วยมุมยก: การเลื่อนชุดยก = สลักหูยก จุดหมุนล่าง หัวเข่า ปลายก้าน เลื่อนเท่ากัน บานพับและระดับของสลักอยู่ที่เดิม",
   _fs["hinge_x"] == 2300 and abs(_fs["cyl_x"] - 1400 - _fm["d"]) < 1e-9
   and all(abs(_fs["mech"][k_] - _fa["mech"][k_] - _fm["d"]) < 1e-9 for k_ in ("base_x", "knee_x", "rod_x"))
   and all(_fs["mech"][k_] == _fa["mech"][k_] for k_ in ("top_d", "hinge_d", "base_d", "knee_d", "rod_d")) and _fa["cyl_x"] == 1400)
_fl = _f0["lines"][-1]
ok("ตัวช่วยมุมยก: ทางเลือกเลื่อนชุดยกมีค่าให้ปุ่มเติมลงฟอร์ม (ชื่อช่องของฟอร์ม) ตรงกับตำแหน่งที่เลื่อนแล้ว",
   [x_["k"] for x_ in _f0["lines"]] == ["cyl", "move"] and _fl["btn"] and set(_fl["act"]) == {"lift.cyl_x", "lift.mech.base_x", "lift.mech.knee_x", "lift.mech.rod_x"}
   and abs(_fl["act"]["lift.cyl_x"] - _fs["cyl_x"]) < 1e-9 and abs(_fl["act"]["lift.mech.knee_x"] - _fs["mech"]["knee_x"]) < 1e-9
   and "เข้าหาบานพับ" in _fl["t"], str(_fl["act"]))
_f1 = body.hoist_fit(_fs)
ok("ตัวช่วยมุมยก: ตำแหน่งและกระบอกที่ได้มุมยกตรงกับที่ต้องการแล้ว = บอกว่าตรงแล้ว ไม่เสนอทางเลือก (ไม่ชวนขยับทีละมิลลิเมตร)",
   _f1["ok"] and [x_["k"] for x_ in _f1["lines"]] == ["ok"] and "ตรงกับที่ต้องการแล้ว" in _f1["lines"][0]["t"] and "act" not in _f1["lines"][0])
_fb = {**_fa, "cyl_max": 900}
_f2 = body.hoist_fit(_fb)
_f2t = body.hoist_travel(body.hoist_shift(_fb, _f2["move"]["d"]))
ok("ตัวช่วยมุมยก: กระบอกยาวเกิน → บอกว่ายาวเกินเท่าไร · เสนอตัวหยุดมุมยก (มีปุ่มเติม) · หรือเลื่อนชุดยกไปทางหน้า แล้วได้มุมที่ต้องการ",
   [x_["k"] for x_ in _f2["lines"]] == ["cyl", "stop", "move"] and "ยาวเกิน" in _f2["lines"][0]["t"] and _f2["lines"][1]["act"] == {"lift.tilt_stop": 50.0}
   and _f2["stop"]["else_by"] == "stroke" and _f2["stop"]["else_deg"] > 60 and _f2["move"]["d"] < 0 and "ออกห่างบานพับ" in _f2["lines"][2]["t"]
   and _f2t["by"] == "stroke" and abs(_f2t["tilt"] - 50) < 0.3 and _f2["move"]["thrust"] < 1.0, f'd={_f2["move"]["d"]} tilt={_f2t["tilt"]:.3f}')
_f3, _f4 = body.hoist_fit({**_fb, "tilt_stop": 50}), body.hoist_fit({**_fb, "tilt_stop": 40})
ok("ตัวช่วยมุมยก: มีตัวหยุดที่มุมที่ต้องการแล้ว = บอกว่าตรงแล้ว (ไม่เสนอตัวหยุดซ้ำ) · ตัวหยุดต่ำกว่ามุมที่ต้องการ = บอกให้ย้ายตัวหยุด",
   _f3["ok"] and [x_["k"] for x_ in _f3["lines"]] == ["ok", "cyl", "move"] and not _f4["ok"] and _f4["lines"][0]["k"] == "stoplow"
   and _f4["lines"][0]["act"] == {"lift.tilt_stop": 50.0})
_f5 = body.hoist_fit({**_fa, "tilt_want": 88})
ok("ตัวช่วยมุมยก: มุมที่ต้องการเกินช่วงที่โปรแกรมไล่มุม = บอกตรง ๆ ว่าช่วยไม่ได้ ไม่เสนอทางเลือกที่ไม่ได้คิดจริง",
   not _f5["reach"] and [x_["k"] for x_ in _f5["lines"]] == ["reach"] and "act" not in _f5["lines"][0] and _f5["cyl"] is None and _f5["move"] is None)
_f6 = body.hoist_fit({**_ul, "cyl_min": 600, "cyl_max": 1013, "tilt_want": 50})
_f7 = body.hoist_fit({**_fa, "cyl_max": 640, "tilt_want": 70})
ok("ตัวช่วยมุมยก: เลื่อนจนสุดพื้นแล้วยังไม่ได้มุม = บอกว่าขาดด้านไหน (กระบอกยาวเกิน/ระยะชักสั้นเกิน) ไม่มีปุ่มเติมตำแหน่ง",
   _f6["move"]["found"] is False and _f6["move"]["why"] == "over" and "act" not in _f6["lines"][-1] and "สั้นลง" in _f6["lines"][-1]["t"]
   and _f7["move"]["found"] is False and _f7["move"]["why"] == "under" and _f7["move"]["best"]["tilt"] < 70 and "act" not in _f7["lines"][-1]
   and "ระยะชักยาวขึ้น" in _f7["lines"][-1]["t"], f'{_f6["move"].get("why")} {_f7["move"].get("why")}')
_f8 = body.hoist_fit({k_: v_ for k_, v_ in _fa.items() if k_ not in ("cyl_min", "cyl_max")})
ok("ตัวช่วยมุมยก: ยังไม่ได้กรอกความยาวกระบอก = บอกความยาวกระบอกที่ต้องใช้ได้ แต่ไม่เสนอเลื่อนชุดยก (ไม่มีกระบอกให้คง)",
   [x_["k"] for x_ in _f8["lines"]] == ["cyl", "stop"] and _f8["move"] is None and _f8["cyl"]["have"] is None and abs(_f8["cyl"]["max"] - _f0["cyl"]["max"]) < 1e-6)
_fhs, _fhn = body.hoist_stroke(_fa), body.hoist_stroke({k_: v_ for k_, v_ in _fa.items() if k_ != "tilt_want"})
ok("ตัวช่วยมุมยก: ผลอยู่ในการวิเคราะห์ระยะชัก (ส่งเป็น JSON ได้) เฉพาะเมื่อกรอกมุมยกที่ต้องการ และคิดซ้ำค่าเดิมใช้ผลที่เก็บไว้",
   _fhs["fit"]["want"] == 50 and "fit" not in _fhn and len(_json.dumps(_fhs["fit"], allow_nan=False)) > 100 and body.hoist_fit(dict(_fa)) is _f0)
_fr, _fr1 = _rep._hoist_stroke_html(_fhs), _rep._hoist_stroke_html(body.hoist_stroke(_fs))
ok("ตัวช่วยมุมยก: รายงานคำนวณมีทางเลือกทุกข้อ พร้อมบอกว่ายังไม่ได้ตรวจการชน ที่ยึด และกำลังที่ตำแหน่งใหม่ (ตรงแล้ว = ไม่มีคำเตือนนั้น)",
   _fr.count("ตัวช่วยมุมยกที่ต้องการ 50°") == 2 and "ยังไม่ได้ตรวจการชน" in _fr and _fr1.count("ตัวช่วยมุมยกที่ต้องการ 50°") == 1
   and "ยังไม่ได้ตรวจการชน" not in _fr1)
ok("ตัวช่วยมุมยก: ข้อความของทางเลือกไม่ตัดสินผ่าน/ไม่ผ่าน และไม่อ้างว่าตำแหน่งใหม่ใช้ได้",
   not any(w_ in x_["t"] for x_ in _f0["lines"] + _f2["lines"] + _f6["lines"] for w_ in ("ผ่าน", "อนุมัติ", "พร้อมผลิต", "ปลอดภัย", "<b>")))

# ---- รุ่น 2.59: แรงของชุดยกตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท — ข้อมูลและคำเตือน ไม่ใช่แถวเกณฑ์
print("\n[2.59] แรงตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท")
import math as _m59   # noqa: E402
_ld = body.defaults("dump")
_ll = {**_ld["lift"], "type": "scissor", "hinge_x": 2300, "cyl_x": 1400, "cyl_min": 600, "cyl_max": 800, "bore": 100, "pressure": 160,
       "mech": dict(_fa["mech"])}
_lv = {"name": "รถทดสอบ", "wheelbase": 3000, "body_x0": 1300, "kerb_front": 1000, "kerb_rear": 700, "crew_kg": 150, "kit_kg": 120,
       "track": 1500, "floor_h": 950}


def _lrun(lift=None, veh=_lv, **kw):
    return body.analyze({**_ld, "mesh": 120, "lift": _ll if lift is None else lift, "vehicle": veh, **kw}, detail=False, bounds=False)


_l0 = _lrun()
_lt, _lf, _lx, _ls = _l0["lift_through"], _l0["lift_through"]["force"], _l0["lift_through"]["axle"], _l0["lift_through"]["side"]
_lrule = next(r_["value"] for r_ in _l0["rules"] if r_.get("key") == "cyl_thrust_lift")
ok("แรงตลอดช่วงยก: ค่าที่ 0° ตรงกับแถวเกณฑ์แรงกระบอกตอนเริ่มยก และไล่ถึงมุมยกสุดจากการวิเคราะห์ระยะชัก",
   abs(_lf["start"]["thrust"] / _lrule - 1) < 1e-3 and _lf["start"]["deg"] == 0 and _lt["end_by"] == "stroke"
   and abs(_lt["end"] - _l0["hoist_stroke"]["end"]) < 0.06 and _lt["key"] == "lift" and abs(_lt["factor"] - 1.2) < 1e-9,
   f'{_lf["start"]["thrust"]:.1f} {_lrule:.1f} end={_lt["end"]:.2f}')
# งานเสมือน: แรงกระบอก × ระยะที่กระบอกยืด = โมเมนต์ของน้ำหนัก × มุมที่หมุน (ตรวจอิสระจากสมการสมดุลของกลไก)
_ms = _l0["mass"]
_lm = body.lift_masses(_l0["spec"], next(c_ for c_ in _l0["cases"] if c_["key"] == "lift"), _ms["body_kg"], _ms["cg_x"], _ms["cg_z"])
_m0 = _lm["m0"] * 1.2
_mb = (_lm["body"]["kg"] * _lm["body"]["b"] + _lm["pay"]["kg"] * _lm["pay"]["b"]) * 1.2
_hf = body.hoist_force(_ll, _m0, _mb, (_lm["body"]["kg"] + _lm["pay"]["kg"]) * 1.2)
_vw = []
for _i in (100, 300, 600, 900):
    _a, _b = _hf["rows"][_i - 1], _hf["rows"][_i + 1]
    _vw.append(_hf["rows"][_i]["mom"] * _m59.radians(_b["deg"] - _a["deg"]) / (_b["len"] - _a["len"]) / _hf["rows"][_i]["thrust"])
ok("แรงตลอดช่วงยก: แรงกระบอกทุกมุมตรงกับหลักงานเสมือน (โมเมนต์ของน้ำหนัก × มุมที่หมุน = แรงกระบอก × ระยะที่ยืด) ภายใน 1 %",
   all(abs(x_ - 1) < 0.01 for x_ in _vw), " ".join(f"{x_:.4f}" for x_ in _vw))
_r30 = _hf["rows"][600]
ok("แรงตลอดช่วงยก: โมเมนต์ของน้ำหนักรอบบานพับ = M₀·cos θ − Σ(W·ความสูงเหนือบานพับ)·sin θ และสมดุลแรงของกระบะครบ (แรงที่หูยก + แรงที่บานพับ = น้ำหนัก)",
   abs(_r30["deg"] - 30) < 1e-6 and abs(_r30["mom"] - (_m0 * _m59.cos(_m59.radians(30)) - _mb * _m59.sin(_m59.radians(30)))) < 1e-6 * _m0
   and abs(_m59.hypot(_r30["hx"], _hf["w"] - _r30["hz"]) - _r30["top"]) < 1e-6 * _r30["top"] and abs(_m59.hypot(_r30["hx"], _r30["hz"]) - _r30["hinge"]) < 1e-9)
_area = _m59.pi / 4 * 100 ** 2
_lr = _lf["tab"]
ok("แรงตลอดช่วงยก: ตารางทุก 5° จบที่มุมยกสุด · ความดัน = แรง ÷ พื้นที่ลูกสูบ · % เทียบกับแรงที่กระบอกดันได้",
   [round(q_["deg"]) for q_ in _lr[:4]] == [0, 5, 10, 15] and _lr[-1].get("end") is True and abs(_lr[-1]["deg"] - _lf["curve"][-1][0]) < 0.06
   and abs(_lr[-1]["deg"] - _lt["end"]) < 0.06 and all(abs(q_["bar"] - q_["thrust"] * 9.81 / _area * 10) < 1e-6 * abs(q_["bar"]) for q_ in _lr)
   and all(abs(q_["pct"] - 100 * q_["thrust"] / _lf["cap"]) < 1e-9 for q_ in _lr) and abs(_lf["cap"] - body.hoist_cap(_ll)) < 1e-9
   and len(_lf["curve"]) > 20, f'{len(_lr)} แถว · {len(_lf["curve"])} จุดกราฟ')
_l1 = _lrun(lift={**_ll, "bore": 125, "pressure": 180})["lift_through"]
ok("แรงตลอดช่วงยก: แรงที่ต้องใช้เกินแรงที่กระบอกดันได้ = เตือนพร้อมช่วงมุม · กระบอกใหญ่พอ = ไม่เตือน",
   [w_["k"] for w_ in _lt["warn"]] == ["stall"] and _lf["stall"]["from"] == 0 and 5 < _lf["stall"]["to"] < 20 and "บาร์" in _lt["warn"][0]["t"]
   and _l1["warn"] == [] and _l1["force"]["stall"] is None and abs(_l1["force"]["start"]["thrust"] - _lf["start"]["thrust"]) < 1e-6,
   f'{_lf["stall"]}')
# ของบรรทุกสูง + กระบอกยาว: จุดศูนย์ถ่วงข้ามบานพับก่อนยกสุด → แรงกระบอกกลับทิศ (ต้องรั้ง) และเตือน
_l2r = _lrun(lift={**_ll, "load_cg_h": 1500, "cyl_max": 900, "bore": 125, "pressure": 180})
_l2 = _l2r["lift_through"]
_ov = _l2["force"]["over_deg"]
ok("แรงตลอดช่วงยก: กรอกความสูงจุดศูนย์ถ่วงของของบรรทุกแล้วใช้ค่านั้น · จุดศูนย์ถ่วงข้ามบานพับก่อนยกสุด = แรงกระบอกกลับทิศหลังมุมนั้นและเตือน",
   _l2["load"]["src"] == "given" and _l2["load"]["cg_h"] == 1500 and _lt["load"]["src"] == "sides" and abs(_lt["load"]["cg_h"] - 0.5 * _ld["sides"]["h"]) < 1e-9
   and _ov is not None and 30 < _ov < _l2["end"] and all((q_["thrust"] > 0) == (q_["deg"] < _ov) for q_ in _l2["force"]["tab"])
   and "over" in [w_["k"] for w_ in _l2["warn"]] and _lf["over_deg"] is None, f'over={_ov}')
ok("แรงตลอดช่วงยก: ความสูงของของบรรทุกไม่เปลี่ยนแถวเกณฑ์และผลตัดสิน (เป็นข้อมูลและคำเตือนเท่านั้น)",
   not any("lift_through" in str(r_.get("key")) for r_ in _l0["rules"])
   and [(r_.get("key"), r_.get("status")) for r_ in _lrun(lift={**_ll, "load_cg_h": 1500})["rules"]] == [(r_.get("key"), r_.get("status")) for r_ in _l0["rules"]])
# น้ำหนักลงเพลาระหว่างเท
_al = body.axle_loads(_lv, _ms["body_kg"], _ms["cg_x"], _lt["load"]["kg"], _lt["load"]["x"])
ok("น้ำหนักลงเพลาตอนเท: ที่ 0° ตรงกับน้ำหนักลงเพลาตอนวางราบ · ทุกมุมหน้า + หลัง = น้ำหนักรวม · เพลาหน้าเบาลงเรื่อย ๆ เมื่อยกสูงขึ้น",
   abs(_lx["tab"][0]["front"] - _al["front"]) < 0.01 and abs(_lx["tab"][0]["rear"] - _al["rear"]) < 0.01 and abs(_lx["total"] - _al["total"]) < 1e-6
   and all(abs(q_["front"] + q_["rear"] - _lx["total"]) < 1e-6 for q_ in _lx["tab"]) and all(a_["front"] > b_["front"] for a_, b_ in zip(_lx["tab"], _lx["tab"][1:]))
   and _lx["liftoff"] is None and abs(_lx["front_min"]["front"] - _lx["tab"][-1]["front"]) < 1e-9 and abs(_lx["tab"][-1]["deg"] - _lt["end"]) < 1e-9,
   f'{_lx["tab"][0]["front"]:.1f}/{_lx["tab"][0]["rear"]:.1f} → {_lx["tab"][-1]["front"]:.1f}')
# ตรวจด้วยมือ: บานพับอยู่เหนือเพลาหลังพอดี ของหนัก 1,000 กก. — ที่ 45° จุดศูนย์ถ่วง (หน้า 500 สูง 500) อยู่เหนือบานพับ = ลงเพลาหลังทั้งหมด
_hv = {"wheelbase": 3000, "body_x0": 1000, "kerb_front": 1000, "kerb_rear": 800}
_hm = {"hinge_x": 2000, "body": {"kg": 0.0, "a": 0.0, "b": 0.0}, "pay": {"kg": 1000.0, "a": 500.0, "b": 500.0}}
_ha = body.tip_axles(_hv, _hm, [0.0, 45.0])
_hb = body.tip_axles(_hv, {**_hm, "pay": {"kg": 1000.0, "a": 3000.0, "b": 0.0}}, [0.0])
ok("น้ำหนักลงเพลาตอนเท: ตรวจด้วยมือ — จุดศูนย์ถ่วงอยู่เหนือบานพับที่ตรงกับเพลาหลัง = ของลงเพลาหลังทั้งหมด · จุดศูนย์ถ่วงตรงเพลาหน้า = ลงเพลาหน้าทั้งหมด",
   abs(_ha["rows"][1]["rear"] - 1800) < 1e-6 and abs(_ha["rows"][1]["front"] - 1000) < 1e-6 and abs(_ha["rows"][0]["rear"] - (800 + 1000 * 2500 / 3000)) < 1e-6
   and abs(_hb["rows"][0]["front"] - 2000) < 1e-6 and abs(_hb["rows"][0]["rear"] - 800) < 1e-6)
_hk = body.tip_axles(_hv, {**_hm, "pay": {"kg": 1000.0, "a": _hm["hinge_x"] - _ha["back"]["x"], "b": 500.0}}, [45.0])
ok("น้ำหนักลงเพลาตอนเท: ตำแหน่งของของบรรทุกที่ทำให้หน้ารถลอย ณ มุมยกสุด — วางของตรงนั้นแล้วน้ำหนักลงเพลาหน้าเป็นศูนย์จริง",
   abs(_hk["rows"][0]["front"]) < 1e-6 and _ha["back"]["x"] > _ha["back"]["now_x"] and abs(_ha["back"]["now_x"] - 1500) < 1e-9, f'x={_ha["back"]["x"]:.1f}')
_l3 = _lrun(veh={**_lv, "body_x0": 2600, "kerb_front": 700, "gawr_r": 2000})["lift_through"]
_x3 = _l3["axle"]
ok("น้ำหนักลงเพลาตอนเท: กระบะยื่นท้ายมาก = หน้ารถลอยก่อนยกสุด → เตือนพร้อมมุม · ค่าสูงสุด/ต่ำสุดหยุดที่มุมนั้น (ไม่รายงานน้ำหนักติดลบ) · เตือนเกินพิกัดเพลาหลังที่กรอก",
   _x3["liftoff"] is not None and 5 < _x3["liftoff"] < _l3["end"] and _x3["front_min"]["front"] == 0 and abs(_x3["rear_max"]["rear"] - _x3["total"]) < 1e-9
   and abs(_x3["rear_max"]["deg"] - _x3["liftoff"]) < 1e-9 and {"liftoff", "rear"} <= {w_["k"] for w_ in _l3["warn"]} and _x3["tab"][-1]["front"] < 0
   and "back" not in {w_["k"] for w_ in _l3["warn"]}, f'liftoff={_x3["liftoff"]:.2f}')
# เสถียรภาพด้านข้าง (รถแข็ง)
_fx = 1000 + 700 + 150 + 120
_zh = 950 - 150
_h0 = (_fx * 0.7 * 950 + _lm["body"]["kg"] * (_zh + _lm["body"]["b"]) + _lm["pay"]["kg"] * (_zh + _lm["pay"]["b"])) / _lx["total"]
ok("เสถียรภาพตอนเท: ความสูงจุดศูนย์ถ่วงรวมตอนวางราบตรงกับคิดมือ · สูงขึ้นเมื่อยก · มุมเอียงข้างที่รถเริ่มล้ม = atan(ครึ่งระยะล้อ ÷ ความสูงจุดศูนย์ถ่วง)",
   abs(_ls["start"]["cg_h"] - _h0) < 1e-6 and _ls["end"]["cg_h"] > _ls["start"]["cg_h"] + 100 and _ls["end"]["tip_deg"] < _ls["start"]["tip_deg"]
   and all(abs(q_["tip_deg"] - _m59.degrees(_m59.atan2(750, q_["cg_h"]))) < 1e-9 for q_ in _ls["rows"]) and len(_ls["rows"]) == len(_lx["tab"]),
   f'{_ls["start"]["cg_h"]:.1f} → {_ls["end"]["cg_h"]:.1f} มม.')
_l4 = _lrun(veh={**_lv, "cg_h": 800})["lift_through"]["side"]
ok("เสถียรภาพตอนเท: ไม่กรอกความสูงจุดศูนย์ถ่วงของรถเปล่า = ใช้ค่าสมมติของโปรแกรมและบอกว่าเป็นค่าสมมติ · กรอกแล้วใช้ค่าที่กรอก",
   _ls["kerb_cg_src"] == "assumed" and abs(_ls["kerb_cg_h"] - body.KERB_CG_FRAC * 950) < 1e-9 and _l4["kerb_cg_src"] == "given" and _l4["kerb_cg_h"] == 800
   and _l4["start"]["cg_h"] > _ls["start"]["cg_h"])
_l5 = _lrun(veh={k_: v_ for k_, v_ in _lv.items() if k_ not in ("track", "floor_h")})["lift_through"]
_l6 = _lrun(veh=None)["lift_through"]
ok("แรงตลอดช่วงยก/เสถียรภาพ: ข้อมูลรถไม่ครบ = ไม่เดาค่า บอกว่าต้องกรอกอะไร (ไม่มีรถ = ไม่มีน้ำหนักลงเพลา · ไม่มีระยะล้อ/ความสูงพื้น = ไม่มีเสถียรภาพด้านข้าง)",
   _l5["side"] is None and _l5["axle"] is not None and [n_["k"] for n_ in _l5["need"] if n_["k"] != "sub"] == ["side"] and [n_["p"] for n_ in _l5["need"] if n_["k"] == "side"] == ["vehicle.track"]
   and _l6["axle"] is None and _l6["side"] is None and [n_["k"] for n_ in _l6["need"] if n_["k"] != "sub"] == ["vehicle"] and _l6["force"] is not None
   and [n_["k"] for n_ in _lt["need"]] == ["sub"])
_l7 = _lrun(lift=dict(_ld["lift"]))["lift_through"]
_l8 = _lrun(lift={**_ld["lift"], "tilt_stop": 40})["lift_through"]
ok("แรงตลอดช่วงยก: ชุดยกที่ไม่ได้กรอกกลไกแบบกรรไกร = ไม่มีแรงของชุดยกตามมุม แต่ยังมีน้ำหนักลงเพลา · ไม่รู้มุมยกสุด = ใช้มุมตัวอย่างและบอกว่าเป็นตัวอย่าง",
   _l7["force"] is None and _l7["axle"] is not None and _l7["end_by"] is None and _l7["end"] == body.TIP_END_DEF and _l8["end_by"] == "stop" and _l8["end"] == 40
   and body.lift_through({"kind": "flat"}, [], 0.0, 0.0, 0.0) is None)
_lj = _json.dumps(_l2, allow_nan=False)
ok("แรงตลอดช่วงยก/เสถียรภาพ: ผลส่งเป็น JSON ได้ ขนาดพอประมาณ และข้อความเตือนไม่ตัดสินผ่าน/ไม่ผ่าน ไม่อ้างว่าปลอดภัยหรือรับรอง",
   1000 < len(_lj) < 40000 and not any(w_ in x_["t"] for r_ in (_lt, _l2, _l3) for x_ in r_["warn"] for w_ in ("ผ่าน", "อนุมัติ", "พร้อมผลิต", "ปลอดภัย", "รับรอง")),
   f"{len(_lj)} ไบต์")
ok("แรงตลอดช่วงยก/เสถียรภาพ: สมมติฐานของผลบอกขอบเขต (สถิต พื้นราบ ของไม่ไหลออก รถแข็ง ไม่ใช่การรับรองว่าเทบนพื้นเอียงได้)",
   any(a_["k"] == "lift_through" and "พื้นราบ" in a_["t"] and "ไม่ไหลออก" in a_["t"] and "รถแข็ง" in a_["t"] and "ไม่ใช่การรับรอง" in a_["t"] for a_ in _l0["assumptions"]))
_lh, _lh3, _lh6 = _rep._lift_through_html(_lt), _rep._lift_through_html(_l3), _rep._lift_through_html(_l6)
ok("แรงตลอดช่วงยก/เสถียรภาพ: รายงานคำนวณมีตารางแรงและตารางน้ำหนักลงเพลา บอกว่าไม่รวมในผลตัดสิน · หน้ารถลอย = ไม่พิมพ์น้ำหนักติดลบ · ไม่มีรถ = บอกว่ายังไม่ได้คิด",
   _lh.count("<table>") == 2 and "ไม่รวมในผลตัดสิน" in _lh and "แรงที่บานพับ (กก.)" in _lh and "ค่าสมมติของโปรแกรม" in _lh and "คำเตือน:" in _lh
   and "หน้ารถลอยแล้ว" in _lh3 and "หน้ารถลอยแล้ว" not in _lh and "-" not in "".join(_lh3.split("<table>")[2].split("</td>")[1:4])
   and _lh6.count("<table>") == 1 and "ยังไม่ได้คิด:" in _lh6 and _rep._lift_through_html(None) == "" and "lift_through" not in _lh)
for _k, _bad, _word in (("lift", {"load_cg_h": 9000}, "ความสูงจุดศูนย์ถ่วงของของบรรทุก"), ("vehicle", {"track": 100}, "ระยะกึ่งกลางล้อ"),
                        ("vehicle", {"floor_h": 50}, "ความสูงท้องพื้นกระบะ"), ("vehicle", {"cg_h": 9000}, "ความสูงจุดศูนย์ถ่วงของรถเปล่า")):
    try:
        body.normalize({**_ld, "lift": {**_ll, **(_bad if _k == "lift" else {})}, "vehicle": {**_lv, **(_bad if _k == "vehicle" else {})}})
        _msg = ""
    except ValueError as _e:
        _msg = str(_e)
    ok(f"แรงตลอดช่วงยก/เสถียรภาพ: ค่าที่กรอกเกินช่วง ({list(_bad)[0]}) ถูกปฏิเสธพร้อมชื่อช่องภาษาไทย", _word in _msg, _msg[:60])
from rrs_cae import fea_docs as _fd59   # noqa: E402
ok("แรงตลอดช่วงยก/เสถียรภาพ: ตารางเทียบฉบับมีชื่อไทยของช่องใหม่ทั้งสี่",
   all("มม." in _fd59.label(k_) for k_ in ("lift.load_cg_h", "vehicle.track", "vehicle.floor_h", "vehicle.cg_h")))

# ---- รุ่น 2.60: กำลังของบานพับท้ายและจุดหมุนบนเฟรมล่าง · ข้อมูลรอยเชื่อม — ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน ----
print("\n[2.60] บานพับท้าย · จุดหมุนบนเฟรมล่าง · ข้อมูลรอยเชื่อม")
_g60 = body.G / 1000.0
_h0 = _lrun()
_hk = {r_["key"]: r_ for r_ in _h0["rules"] if str(r_.get("key") or "").startswith(("hinge_s_", "base_s_", "weld_"))}
_hf0 = _h0["lift_through"]["force"]
_hv = body.hoist_parts(_ll)[0]
_fy60, _fyp60 = body.MATERIALS[_hv["mat"]][3], body.MATERIALS[_hv["pin_mat"]][3]
_Fh = _hf0["hinge_peak"]["hinge"] * _g60 / _hv["hinge_n"]
ok("บานพับท้าย: สลักรับแรงเฉือนสองหน้าตัด = แรงต่อชุด ÷ (2 × พื้นที่สลัก) เทียบ 0.577·fy ÷ ค่าความปลอดภัย (คิดมือ)",
   sorted(_hk) == ["base_s_lug", "hinge_s_lug", "hinge_s_pin"]
   and abs(_hk["hinge_s_pin"]["value"] / (_Fh / (2 * _m59.pi / 4 * _hv["hinge_pin_d"] ** 2)) - 1) < 1e-9
   and abs(_hk["hinge_s_pin"]["allow"] / (0.577 * _fyp60 / body.LIMITS["sf"]) - 1) < 1e-9
   and abs(_hk["hinge_s_pin"]["u"] - _hk["hinge_s_pin"]["value"] / _hk["hinge_s_pin"]["allow"]) < 1e-9,
   f'{_hk["hinge_s_pin"]["value"]:.2f} MPa u={_hk["hinge_s_pin"]["u"]:.3f}' if "hinge_s_pin" in _hk else str(sorted(_hk)))
_brg, _net = _Fh / (_hv["hinge_t"] * _hv["hinge_pin_d"]), _Fh / (_hv["hinge_t"] * (_hv["hinge_w"] - _hv["hinge_pin_d"]))
ok("บานพับท้าย: หูบานพับ = ค่ามากกว่าของแรงกดที่รูสลักกับแรงดึงที่หน้าตัดผ่านรู เทียบ fy ÷ ค่าความปลอดภัย · ความกว้างหูตั้งต้น = 2 × Ø สลัก",
   abs(_hk["hinge_s_lug"]["value"] / max(_brg, _net) - 1) < 1e-9 and abs(_hk["hinge_s_lug"]["allow"] / (_fy60 / body.LIMITS["sf"]) - 1) < 1e-9
   and abs(_hv["hinge_w"] - 2 * _hv["hinge_pin_d"]) < 1e-9, f'{_brg:.2f} {_net:.2f}')
_nt60 = _hv["base_n"] * _hv["base_t"] * _hv["pin_d"]
ok("จุดหมุนบนเฟรมล่าง: แรงกดที่รูสลักของหู = ค่ามากกว่าของแรงกระบอกกับแรงแขนล่าง ÷ (Ø สลัก × ความหนารวม) จากแรงสูงสุดตลอดช่วงยก",
   abs(_hk["base_s_lug"]["value"] / (max(abs(_hf0["peak"]["thrust"]), abs(_hf0["arm_peak"]["arm"])) * _g60 / _nt60) - 1) < 1e-9
   and "ยังไม่ได้กรอกหน้าตัดคานที่รับจุดหมุน" in _hk["base_s_lug"]["where"] and "base_s_beam" not in _hk,
   f'{_hk["base_s_lug"]["value"]:.2f}')
ok("แถวของรุ่น 2.60 เป็นข้อมูล (info) ไม่มีเกณฑ์ ไม่เปลี่ยนผลตัดสิน และไม่ใช้ชื่อขึ้นต้น hoist_s_ (รายการตรวจกำลังตอนเริ่มยกยังครบ 5 แถวเท่าเดิม)",
   all(r_["status"] == "info" and not r_["limit"] and not r_["util"] and "ไม่รวมในผลตัดสิน" in r_["where"] for r_ in _hk.values())
   and sorted(r_["key"] for r_ in _h0["rules"] if str(r_.get("key") or "").startswith("hoist_s_"))
   == ["hoist_s_arm", "hoist_s_lug", "hoist_s_pin", "hoist_s_plate", "hoist_s_plate_brg"]
   and _h0["status"] == _l0["status"])
_ix = [r_.get("key") for r_ in _h0["rules"]]
ok("แถวของรุ่น 2.60 อยู่ต่อจากแถวตรวจกำลังของชุดยก และบอกกรณี มุมที่แรงสูงสุด และช่องที่ยังใช้ค่าตั้งต้น",
   _ix.index("hinge_s_pin") == max(i_ for i_, k_ in enumerate(_ix) if str(k_ or "").startswith("hoist_s_")) + 1
   and "แรงสูงสุดตลอดช่วงยก" in _hk["hinge_s_pin"]["where"] and "ที่มุมยก" in _hk["hinge_s_pin"]["where"]
   and "hinge_pin_d" in _hk["hinge_s_pin"]["defaults"] and "ยังใช้ค่าตั้งต้น" in _hk["hinge_s_pin"]["where"]
   and {"hinge_pin_d", "hinge_t", "hinge_w", "base_t"} <= {q_["k"] for q_ in _h0["hoist_todo"]})
# คานรับจุดหมุน: กรอกหน้าตัดแล้วจึงตรวจ — คานช่วงเดียว แรงสองจุด ดัดสองแกน
_lb = {**_ll, "parts": {"base_sec": "box 100x50x3.2", "base_span": 800, "width": 400, "hinge_pin_d": 32, "hinge_t": 16, "hinge_w": 70,
                        "base_t": 12, "hinge_n": 2}}
_h1 = _lrun(lift=_lb)
_h1k = {r_["key"]: r_ for r_ in _h1["rules"] if str(r_.get("key") or "").startswith(("hinge_s_", "base_s_", "weld_"))}
_tp = _h1["lift_through"]["force"]["top_peak"]
_sb = sx.parse("box 100x50x3.2")
_bm = (abs(_tp["fz"]) / _sb.Zy + abs(_tp["fx"]) / _sb.Zz) * _g60 / 2.0 * (800 - 400) / 2.0
ok("จุดหมุนบนเฟรมล่าง: กรอกหน้าตัดคานแล้วตรวจแรงดัด = (แรงดิ่ง ÷ 2 × ระยะถึงปลาย) ÷ Zy + (แรงนอน ÷ 2 × ระยะถึงปลาย) ÷ Zz (คิดมือ)",
   "base_s_beam" in _h1k and abs(_h1k["base_s_beam"]["value"] / _bm - 1) < 1e-9 and "ปลายคานหมุนได้" in _h1k["base_s_beam"]["where"]
   and abs(_m59.hypot(_tp["fx"], _tp["fz"]) / _tp["top"] - 1) < 1e-6 and "ยังไม่ได้กรอกหน้าตัดคาน" not in _h1k["base_s_lug"]["where"]
   and _h1k["hinge_s_pin"]["defaults"] == ["pin_mat"] and not {"hinge_pin_d", "hinge_t", "hinge_w", "base_t"} & {q_["k"] for q_ in _h1["hoist_todo"]},
   f'{_h1k["base_s_beam"]["value"]:.1f} vs {_bm:.1f}' if "base_s_beam" in _h1k else "ไม่มีแถว")
_h2 = _lrun(lift={**_ll, "parts": {"hinge_pin_d": 12, "hinge_t": 3, "hinge_w": 20}})
_h2w = [w_["t"] for w_ in _h2["hoist_check"] if w_["k"] == "strength"]
ok("บานพับท้าย: ใช้เกินค่าที่ยอมให้ = คำเตือนชุดยกบอกว่าคิดจากแรงสูงสุดตลอดช่วงยก (แถวเดิมยังบอกว่าตอนเริ่มยก) · ผลตัดสินไม่เปลี่ยน",
   any("บานพับ" in t_ and "จากแรงสูงสุดตลอดช่วงยก" in t_ for t_ in _h2w) and not any("บานพับ" in t_ and "จากแรงตอนเริ่มยก" in t_ for t_ in _h2w)
   and _h2["status"] == _l0["status"]
   and next(r_ for r_ in _h2["rules"] if r_.get("key") == "hinge_s_lug")["u"] > 1 and next(r_ for r_ in _h2["rules"] if r_.get("key") == "hinge_s_lug")["status"] == "info",
   " | ".join(t_[:60] for t_ in _h2w))
# รอยเชื่อม: ข้อมูลแรงต่อความยาว — ไม่มีค่าที่ยอมให้ตั้งต้น
ok("รอยเชื่อม: ไม่กรอกความยาวรอยเชื่อม = ไม่มีแถวรอยเชื่อม และไม่มีค่าที่ยอมให้ตั้งต้นในโปรแกรม",
   not any(k_.startswith("weld_") for k_ in _hk) and "weld_allow" not in body.HOIST_PART_DEF and _hv.get("weld_allow") is None
   and "weld_allow" not in body.HOIST_PART_NEED)
_lw = {**_ll, "parts": {"lug_weld": 600, "hinge_weld": 300, "base_weld": 500}}
_h3 = _lrun(lift=_lw)
_h3k = {r_["key"]: r_ for r_ in _h3["rules"] if str(r_.get("key") or "").startswith("weld_")}
_f3 = _h3["lift_through"]["force"]
ok("รอยเชื่อม: แรงต่อความยาว = แรง ÷ ความยาวรวมที่กรอก (หูยก/จุดหมุนล่างใช้แรงที่สลักหูยก · บานพับใช้แรงต่อชุด) หน่วยนิวตัน/มม.",
   sorted(_h3k) == ["weld_base", "weld_hinge", "weld_lug"] and all(r_["unit"] == "นิวตัน/มม." and r_["status"] == "info" for r_ in _h3k.values())
   and abs(_h3k["weld_lug"]["value"] / (_f3["top_peak"]["top"] * _g60 / 600) - 1) < 1e-9
   and abs(_h3k["weld_base"]["value"] / (_f3["top_peak"]["top"] * _g60 / 500) - 1) < 1e-9
   and abs(_h3k["weld_hinge"]["value"] / (_f3["hinge_peak"]["hinge"] / 2 * _g60 / 300) - 1) < 1e-9,
   " ".join(f'{k_}={r_["value"]:.1f}' for k_, r_ in sorted(_h3k.items())))
ok("รอยเชื่อม: ยังไม่กรอกค่าที่ยอมให้ = ไม่บอกขนาดรอยเชื่อม บอกให้วิศวกรกำหนด และบอกว่าไม่ใช่ผลตรวจรอยเชื่อม",
   all(r_["weld"]["throat"] is None and r_["weld"]["leg"] is None and r_["weld"]["allow"] is None
       and "ให้วิศวกรกำหนด" in r_["where"] and "ไม่ใช่ผลตรวจรอยเชื่อม" in r_["where"] and "ไม่คิดแรงเยื้องศูนย์" in r_["where"] for r_ in _h3k.values())
   and not any(w_ in r_["where"] for r_ in _h3k.values() for w_ in ("ผ่าน", "ปลอดภัย", "เพียงพอ")))
_h4 = _lrun(lift={**_ll, "parts": {**_lw["parts"], "weld_allow": 80}})
_h4k = {r_["key"]: r_ for r_ in _h4["rules"] if str(r_.get("key") or "").startswith("weld_")}
ok("รอยเชื่อม: วิศวกรกรอกค่าที่ยอมให้ = คอรอยเชื่อม = แรงต่อความยาว ÷ ค่าที่ยอมให้ · ขารอยเชื่อมฉาก = คอ ÷ 0.707 · ยังเป็นข้อมูล ไม่ตัดสิน",
   all(abs(r_["weld"]["throat"] - r_["value"] / 80) < 1e-9 and abs(r_["weld"]["leg"] * _m59.sqrt(0.5) - r_["weld"]["throat"]) < 1e-9
       and r_["status"] == "info" and not r_["limit"] and "ค่าที่กรอก" in r_["where"] and "ไม่ใช่ผลตรวจรอยเชื่อม" in r_["where"]
       and "ขนาดจริงมักต้องใหญ่กว่านี้" in r_["where"] for r_ in _h4k.values())
   and len(_h4k) == 3 and _h4["status"] == _l0["status"] and not any("รอยเชื่อม" in w_["t"] and w_["k"] == "strength" for w_ in _h4["hoist_check"]),
   " ".join(f'{k_}: คอ {r_["weld"]["throat"]:.2f} ขา {r_["weld"]["leg"]:.2f}' for k_, r_ in sorted(_h4k.items())))
for _bad, _word in (({"hinge_pin_d": 30, "hinge_w": 20}, "ต้องมากกว่า"), ({"weld_allow": 5}, "รอยเชื่อม"), ({"base_sec": "xx"}, "หน้าตัด"),
                    ({"hinge_n": 0}, "บานพับ"), ({"lug_weld": 5}, "รอยเชื่อม")):
    try:
        _lrun(lift={**_ll, "parts": _bad})
        _msg = ""
    except ValueError as _e:
        _msg = str(_e)
    ok(f"บานพับ/จุดหมุน/รอยเชื่อม: ค่าที่กรอกผิด ({list(_bad)[-1]}) ถูกปฏิเสธพร้อมบอกช่อง", _word in _msg, _msg[:90])
_asm = " ".join(str(a_.get("t") or a_.get("text") or "") if isinstance(a_, dict) else str(a_) for a_ in _h0.get("assumptions", []))
ok("ขอบเขต: ข้อสมมติยังบอกว่าไม่ได้ตรวจรอยเชื่อม (มีเฉพาะข้อมูลแรงต่อความยาว) ความล้า คานยาวของเฟรมล่าง และที่ยึดกับแชสซี",
   "ไม่ใช่ผลตรวจรอยเชื่อม" in _asm and "คานยาวของเฟรมล่าง" in _asm and "จุดยึดกับแชสซี" in _asm, _asm[:80])
ok("บานพับ/จุดหมุน/รอยเชื่อม: ตารางเทียบฉบับมีชื่อไทยของช่องใหม่ครบ 12 ช่อง",
   all(_fd59.label("lift.parts." + k_) != "lift.parts." + k_ and ("ชิ้นส่วนชุดยก" in _fd59.label("lift.parts." + k_) or "รอยเชื่อม" in _fd59.label("lift.parts." + k_))
       for k_ in ("hinge_pin_d", "hinge_n", "hinge_t", "hinge_w", "base_t", "base_n", "base_sec", "base_span", "weld_allow", "lug_weld", "hinge_weld", "base_weld")))
_ki60 = body.kit_item_from({**_ll, "parts": {"hinge_pin_d": 32, "base_t": 12, "lug_weld": 600, "weld_allow": 80, "base_span": 800}}, "ชุดทดสอบ 2.60")
ok("คลังชุดยก: เก็บขนาดบานพับ/หูจุดหมุนไปกับชุดยก แต่ไม่เก็บค่าของคัน (ความยาวรอยเชื่อม ค่าที่ยอมให้ของรอยเชื่อม ช่วงคาน)",
   _ki60["parts"] == {"hinge_pin_d": 32, "base_t": 12}, str(_ki60.get("parts")))
_ld60 = _lrun(lift={**_ld["lift"], "type": "cyl"}, veh=None)
ok("ชุดยกแบบกระบอกดันตรง (ไม่มีกลไกกรรไกร) = ไม่มีแถวบานพับ/จุดหมุน/รอยเชื่อม และคำนวณได้ตามเดิม",
   not any(str(r_.get("key") or "").startswith(("hinge_s_", "base_s_", "weld_")) for r_ in _ld60["rules"]))

# ---- รุ่น 2.61: รายการเหล็กโครงหลักของชุดเอกสารส่งฝ่ายผลิต · บันทึกผู้รับรองผูกกับฉบับ
print("\n[2.61] เอกสารส่งฝ่ายผลิต และบันทึกผู้รับรอง")
from rrs_cae.fea import pack as _pk    # noqa: E402
from rrs_cae import service as _sv61   # noqa: E402
for _k61 in ("flat", "dump", "trailer"):
    _sp61 = {**body.defaults(_k61), "mesh": 150}
    _st61 = _pk.steel_list(_sp61)
    _m61, _ = body.build(_sp61)
    ok(f"รายการเหล็ก ({_k61}): น้ำหนักเหล็กเส้น + แผ่นในรายการ = น้ำหนักเหล็กของโมเดล (ไม่มีชิ้นหายหรือนับซ้ำ)",
       _st61["bars"] and _st61["plates"] and abs(_st61["bar_kg"] + _st61["plate_kg"] - _st61["model_kg"]) < 0.02 * _st61["model_kg"] + 0.5,
       f'{_st61["bar_kg"]:.1f} + {_st61["plate_kg"]:.1f} เทียบ {_st61["model_kg"]:.1f} กก.')
    ok(f"รายการเหล็ก ({_k61}): ทุกแถวมีชื่อชิ้นส่วน หน้าตัด จำนวนท่อน ความยาว (มม.) และน้ำหนักเป็นบวก · ไม่มีตัวต่อแข็ง แชสซี หรือจุดยึด",
       all(r_["label"] and r_["sec"] and r_["qty"] >= 1 and r_["len"] > 0 and r_["kg"] > 0 and r_["group"] not in _pk.SKIP_GROUPS for r_ in _st61["bars"])
       and all(r_["t"] > 0 and r_["area_m2"] > 0 and r_["kg"] > 0 for r_ in _st61["plates"]), str(len(_st61["bars"])))
_spf = {**body.defaults("flat"), "mesh": 150}
_stf = _pk.steel_list(_spf)
_xm = [r_ for r_ in _stf["bars"] if r_["group"] == "cross"]
ok("รายการเหล็ก: คานขวางของพื้นเรียบนับเป็นท่อนเต็มความกว้าง ไม่ใช่ชิ้นย่อยของ Mesh",
   _xm and all(abs(r_["len"] - _xm[0]["len"]) < 2 for r_ in _xm) and _xm[0]["len"] > 0.8 * _spf["W"] and sum(r_["qty"] for r_ in _xm) < 40
   and all(r_["axis"] == "ตามขวาง" for r_ in _xm), f'{sum(r_["qty"] for r_ in _xm)} ท่อน ยาว {_xm[0]["len"] if _xm else 0:.0f} มม.')
_stf2 = _pk.steel_list({**_spf, "mesh": 90})
ok("รายการเหล็ก: ไม่ขึ้นกับความละเอียด Mesh (จำนวนท่อนและความยาวคานขวางเท่าเดิม)",
   sum(r_["qty"] for r_ in _stf2["bars"] if r_["group"] == "cross") == sum(r_["qty"] for r_ in _xm)
   and abs([r_ for r_ in _stf2["bars"] if r_["group"] == "cross"][0]["len"] - _xm[0]["len"]) < 2)
with tempfile.TemporaryDirectory() as _tmp61:
    from rrs_cae.db import repo as _repo61
    _c61 = _repo61.connect(Path(_tmp61, "t.db"))
    _repo61.init(_c61)
    _real = {**_spf, "assumed": [a_ for a_ in _spf.get("assumed") or [] if a_.get("k") != "example"], "name": "ทดสอบรับรอง 2.61", "stage": "new", "payload_kg": 250}
    _r1 = _sv61.fea_run(_c61, _real, save=True, detail=False)
    _mid61 = _r1["id"]
    _ev0 = _c61.execute("SELECT COUNT(*) FROM fea_event").fetchone()[0]

    def _err61(fn):
        try:
            fn()
            return ""
        except ValueError as ex_:
            return str(ex_)
    _today = _repo61.now()[:10]
    ok("บันทึกผู้รับรอง: ฐานข้อมูลมีตารางเหตุการณ์ (เพิ่มได้อย่างเดียว) และแบบใหม่ยังไม่มีการรับรอง",
       _ev0 == 0 and _r1["approval"] is None and _sv61.fea_approval(_c61, _mid61) is None and _r1["ready"]["state"] == "open", _r1["ready"]["state"])
    ok("รับรองทั้งที่ยังมีเรื่องค้าง: ต้องมีเหตุผล", "เรื่องค้าง" in _err61(lambda: _sv61.fea_approve(_c61, {"id": _mid61, "by": "วิศวกร ก", "date": _today})))
    _a1 = _sv61.fea_approve(_c61, {"id": _mid61, "by": "  วิศวกร   ก ", "date": _today, "note": "ตรวจเรื่องค้างแล้ว"})
    ok("รับรอง: เก็บชื่อ (ตัดช่องว่างซ้ำ) วันที่ ฉบับ และสถานะตอนรับรอง — ผลที่เก็บกับฉบับและลายเซ็นผลไม่เปลี่ยน",
       _a1["approval"]["by"] == "วิศวกร ก" and _a1["approval"]["rev"] == 1 and _a1["approval"]["state"] == "open"
       and "approval" not in (_repo61.fea_model_get(_c61, _mid61)["summary"] or {})
       and _sv61.fea_run(_c61, _r1["spec"], mid=_mid61, save=False, detail=False)["saved"] is True)
    ok("ลบแบบที่รับรองแล้ว: ถูกปฏิเสธ", "ถอนการรับรองก่อน" in _err61(lambda: _sv61.fea_model_delete(_c61, _mid61)))
    _sm1 = _repo61.fea_model_get(_c61, _mid61)["summary"]
    _meta = {"report_no": "RRS-FEA-0001-R1", "date": _today, "rev": 1, "latest": 1, "approval": _a1["approval"], "old_method": False}
    ok("เหตุขวางของเอกสาร: ฉบับที่ผ่านและมีเรื่องค้าง = มีแต่ \"ยังตรวจไม่ครบ\" (รับรองแล้วไม่ขึ้นแถบห้ามใช้ผลิต)",
       [b_.split(" ")[0] for b_ in _pk.blockers(_sm1, _meta)] == ["ยังตรวจไม่ครบ"] and 'class="band ok"' in _pk.html(_sm1, _meta, _stf)
       and 'class="band stop"' not in _pk.html(_sm1, _meta, _stf))
    ok("ฉบับเดียวกันถ้ายังไม่มีบันทึกผู้รับรอง: เรื่องค้างขึ้นแถบ \"ห้ามใช้ผลิต\" และไม่มีช่องลงชื่อ",
       'class="band stop"' in _pk.html(_sm1, {**_meta, "approval": None}, _stf) and 'class="sign"' not in _pk.html(_sm1, {**_meta, "approval": None}, _stf))
    _cln = {**_sm1, "ready": {**_sm1["ready"], "items": [i_ for i_ in _sm1["ready"]["items"] if i_["sev"] == "note"]}}
    _hw = _pk.html(_cln, {**_meta, "approval": None}, _stf)
    ok("ฉบับที่ผ่านครบไม่มีเรื่องค้างแต่ยังไม่มีบันทึกผู้รับรอง: แถบ \"ยังไม่ได้รับรอง\" (ไม่ใช่รับรองแล้ว) และมีช่องลงชื่อ",
       _pk.blockers(_cln, _meta) == [] and 'class="band wait"' in _hw and 'class="band ok"' not in _hw and 'class="sign"' in _hw and "พร้อมผลิต" not in _hw)
    _bad = {**_sm1, "status": "fail", "ready": {**_sm1["ready"], "items": _sm1["ready"]["items"] + [{"k": "x", "sev": "block", "text": "ทดสอบ"}]}}
    ok("ฉบับที่ไม่ผ่าน / ไม่ใช่ฉบับล่าสุด / รุ่นเก่า: ขึ้นแถบ \"ห้ามใช้ผลิต\" แม้มีบันทึกผู้รับรอง",
       "ไม่ผ่าน 1 เรื่อง" in _pk.blockers(_bad, _meta) and 'class="band stop"' in _pk.html(_bad, _meta, _stf)
       and any("ไม่ใช่ฉบับล่าสุด" in b_ for b_ in _pk.blockers(_sm1, {**_meta, "latest": 2}))
       and any("ก่อน 2.12" in b_ for b_ in _pk.blockers(_sm1, {**_meta, "old_method": True}))
       and 'class="band stop"' in _pk.html(_sm1, {**_meta, "latest": 2}, _stf))
    _h61 = _pk.html(_sm1, _meta, None, "ค่าแบบของฉบับนี้ใช้กับโปรแกรมรุ่นนี้ไม่ได้")
    ok("สร้างรายการเหล็กไม่ได้: เอกสารยังพิมพ์ได้และบอกเหตุ · ทุกหน้าบอกสิ่งที่ไม่ได้ตรวจ",
       "สร้างรายการเหล็กของฉบับนี้ไม่ได้" in _h61 and _h61.count("สิ่งที่โปรแกรมไม่ได้ตรวจ: รอยเชื่อม") == 2)
    _r2 = _sv61.fea_run(_c61, {**_r1["spec"], "payload_kg": 240}, mid=_mid61, save=True, detail=False)
    _ml = [m_ for m_ in _sv61.fea_models(_c61) if m_["id"] == _mid61][0]
    ok("บันทึกฉบับใหม่: การรับรองยังผูกกับ R1 ไม่ตามมาที่ R2", _r2["rev"] == 2 and _r2["approval"]["rev"] == 1 and _ml["approval"]["current"] is False)
    ok("ถอนการรับรอง: ต้องมีเหตุผล", "เหตุผลที่ถอนการรับรอง" in _err61(lambda: _sv61.fea_withdraw(_c61, {"id": _mid61, "by": "วิศวกร ก", "note": ""})))
    _w1 = _sv61.fea_withdraw(_c61, {"id": _mid61, "by": "วิศวกร ก", "note": "แบบเปลี่ยนแล้ว"})
    ok("ถอนการรับรอง = เพิ่มแถว ไม่ลบแถวเดิม · ถอนแล้วลบแบบได้ และเหตุการณ์ของแบบถูกลบตาม",
       _w1["approval"] is None and _c61.execute("SELECT COUNT(*) FROM fea_event").fetchone()[0] == 2
       and _sv61.fea_model_delete(_c61, _mid61)["ok"] and _c61.execute("SELECT COUNT(*) FROM fea_event").fetchone()[0] == 0)
    _c61.close()

# ---- รุ่น 2.62: ใบบันทึกทดสอบคันแรก · ชนิดการวัดของดั้มพ์ (มุมยกสุด) และกระบะบนรถ (น้ำหนักลงเพลา) · ตราผลวัดในรายงาน
print("\n[2.62] ใบบันทึกทดสอบคันแรก และผลวัดจริงของดั้มพ์ / กระบะบนรถ")
from rrs_cae.fea import testsheet as _ts   # noqa: E402
_l62 = {"type": "scissor", "hinge_x": 2300, "cyl_x": 1400, "bore": 125, "cyl_rod": 60, "pressure": 180, "cyl_min": 600, "cyl_max": 800,
        "mech": {"top_d": 40, "hinge_d": 150, "base_x": 1580, "base_d": 160, "knee_x": 800, "knee_d": 150, "rod_x": 980, "rod_d": 42}}
_d62 = body.defaults("dump")
_v62 = {"wheelbase": 3000, "body_x0": 1100, "kerb_front": 1050, "kerb_rear": 850, "kit_kg": 120}
_sp62 = {**_d62, "mesh": 150, "lift": {**_d62["lift"], **_l62}, "vehicle": _v62}
_tilt62 = float(body.hoist_travel(_sp62["lift"])["tilt"])


def _cmp62(sp_, pts_, loads_=None):
    c_ = ms.compare(sp_, {"date": "2026-12-01", "type": pts_[0]["type"], "points": pts_, "loads": loads_ or []})
    return c_, {r_["name"]: r_ for r_ in c_["rows"]}


_c62, _r62 = _cmp62(_sp62, [{"name": "T", "type": "tilt_max", "values": [round(_tilt62 - 1.5, 1)]}])
ok("มุมยกสุด: วัดได้ต่างจากกลไกในแบบ 1.5° = ผ่าน (±2° เกณฑ์ของโปรแกรมเอง) และหมายเหตุบอกว่าหยุดเพราะอะไร",
   _r62["T"]["status"] == "pass" and abs(_r62["T"]["model"] - _tilt62) < 0.01 and _r62["T"]["unit"] == "°"
   and "เกณฑ์ของโปรแกรมเอง" in _r62["T"]["note"] and "หยุดเพราะ" in _r62["T"]["note"], f'{_r62["T"]["model"]:.2f}')
_c62f, _r62f = _cmp62(_sp62, [{"name": "T", "type": "tilt_max", "values": [round(_tilt62 - 3.5, 1)]}])
ok("มุมยกสุด: ต่าง 3.5° = ไม่ผ่าน ทั้งชุดไม่ผ่าน และบอกให้ตรวจตำแหน่งสลัก ความยาวกระบอก ตัวหยุด",
   _r62f["T"]["status"] == "fail" and _c62f["status"] == "fail" and "ตรวจตำแหน่งสลัก" in _r62f["T"]["note"], _c62f["status"])
_c62d, _r62d = _cmp62({**_d62, "mesh": 150}, [{"name": "T", "type": "tilt_max", "values": [45]}])
ok("มุมยกสุด: ชุดยกที่ยังไม่มีมุมยกสุดให้เทียบ = แถวข้อมูลพร้อมเหตุผล ไม่ตัดสิน",
   _r62d["T"]["status"] == "info" and _r62d["T"]["model"] is None and len(_r62d["T"].get("note") or "") > 10, str(_r62d["T"].get("note"))[:80])


def _bad62(rec_):
    try:
        ms.clean({"date": "2026-12-01", **rec_}, _sp62)
        return ""
    except ValueError as ex_:
        return str(ex_)


ok("มุมยกสุด 120° และน้ำหนักชั่ง 0 กก. ถูกปฏิเสธเป็นภาษาไทย",
   "มุมยก" in _bad62({"type": "tilt_max", "points": [{"name": "T", "values": [120]}]})
   and _bad62({"type": "weigh_rear", "points": [{"name": "R", "values": [0]}]}) != "")
_pt62 = [{"name": "F", "type": "weigh_front", "values": [1100]}, {"name": "R", "type": "weigh_rear", "values": [1200]},
         {"name": "V", "type": "weigh_vehicle", "values": [2300]}]
_c62w, _r62w = _cmp62(_sp62, _pt62)
_an62 = body.analyze(_sp62, detail=False, bounds=False)
ok("ชั่งเพลาของรถ: แถวเป็นข้อมูล ไม่ตัดสิน (ทั้งชุดไม่ขึ้นว่าผ่าน/ไม่ผ่าน) แสดงส่วนต่างเป็นกิโลกรัม",
   all(_r62w[k_]["status"] == "info" and _r62w[k_]["tol"] == "ไม่ตัดสิน" and _r62w[k_]["err_in_unit"] and "ไม่ตัดสินผ่าน/ไม่ผ่าน" in _r62w[k_]["note"]
       for k_ in "FRV") and _c62w["status"] not in ("pass", "fail"), _c62w["status"])
ok("ชั่งเพลาของรถ: หน้า + หลัง = ทั้งคัน = รถเปล่าที่กรอก + เฟรมล่าง + กระบะตามโมเดล (ไม่มีคนบนรถ)",
   abs(_r62w["F"]["model"] + _r62w["R"]["model"] - _r62w["V"]["model"]) < 0.5
   and abs(_r62w["V"]["model"] - (1050 + 850 + 120 + _an62["mass"]["body_kg"])) < 0.02 * _an62["mass"]["body_kg"] + 1,
   f'{_r62w["F"]["model"]:.1f} + {_r62w["R"]["model"]:.1f} = {_r62w["V"]["model"]:.1f}')
_c62l, _r62l = _cmp62(_sp62, _pt62, [{"kg": 1000, "x": 1250, "y": 0, "a": 800, "b": 800}])
ok("ชั่งเพลาของรถพร้อมของทดสอบ 1,000 กก.: ทั้งคันเพิ่ม 1,000 กก. และเพลาหลังรับมากขึ้น",
   abs(_r62l["V"]["model"] - _r62w["V"]["model"] - 1000) < 1 and _r62l["R"]["model"] > _r62w["R"]["model"] + 400, f'{_r62l["R"]["model"]:.0f}')
_c62n, _r62n = _cmp62({**_sp62, "vehicle": None}, _pt62[:1])
_c62t, _r62t = _cmp62({**body.defaults("trailer"), "mesh": 150}, _pt62[:1])
ok("ชั่งเพลาของรถ: ยังไม่กรอกข้อมูลรถ / เป็นหางลาก = แถวข้อมูลบอกเหตุผล ไม่มีค่าของโปรแกรม",
   _r62n["F"]["status"] == "info" and _r62n["F"]["model"] is None and "ข้อมูลรถ" in (_r62n["F"].get("note") or "")
   and _r62t["F"]["status"] == "info" and _r62t["F"]["model"] is None and len(_r62t["F"].get("note") or "") > 5,
   str(_r62n["F"].get("note"))[:60] + " | " + str(_r62t["F"].get("note"))[:60])

# ใบบันทึกทดสอบคันแรก
_ex62 = _ts.expected(_an62)
ok("ใบทดสอบ (ดั้มพ์): ค่าที่คาดของมุมยกสุดและน้ำหนักลงเพลาตรงกับที่หน้าผลวัดจริงใช้เทียบ",
   _ex62["tilt"] and abs(_ex62["tilt"]["deg"] - _tilt62) < 0.01 and _ex62["axle"]
   and abs(_ex62["axle"]["total"] - _r62w["V"]["model"]) < 1 and abs(_ex62["axle"]["front"] - _r62w["F"]["model"]) < 1,
   f'{_ex62["axle"]["total"]:.1f} เทียบ {_r62w["V"]["model"]:.1f}' if _ex62["axle"] else "ไม่มี")
_an62d = body.analyze({**_d62, "mesh": 150}, detail=False, bounds=False)
_ex62d = _ts.expected(_an62d)
ok("ใบทดสอบ (ดั้มพ์ ยังไม่กรอกชุดยกแบบกรรไกรและข้อมูลรถ): ไม่มีค่าที่คาด มีเหตุผลแทน",
   _ex62d["tilt"] is None and _ex62d["tilt_why"] and _ex62d["axle"] is None and _ex62d["axle_why"])
_an62t = body.analyze({**body.defaults("trailer"), "mesh": 150}, detail=False, bounds=False)
_an62f = body.analyze({**body.defaults("flat"), "mesh": 150}, detail=False, bounds=False)
_ex62t = _ts.expected(_an62t)
ok("ใบทดสอบ (หางลาก): มีแรงกดลูกบอลหางเปล่าและน้ำหนักทั้งคัน ไม่มีมุมยก",
   _ex62t["kind"] == "trailer" and _ex62t["ball_kg"] is not None and _ex62t["scale_kg"] > 0 and _ex62t["tilt"] is None, str(_ex62t["ball_kg"]))
_m62 = {"report_no": "RRS-FEA-0062-R1", "date": "2026-12-18", "rev": 1, "latest": 1, "id": 62}
_h62 = {k_: _ts.html(a_, _m62) for k_, a_ in (("dump", _an62), ("dump0", _an62d), ("flat", _an62f), ("trailer", _an62t))}
ok("ใบทดสอบ: ทุกชนิดงานไม่มีคำว่า \"ผ่าน\" — ใช้ \"อ่านได้\" และ \"ตรวจแล้ว\" และบอกว่าไม่มีช่องตัดสิน",
   all("ผ่าน" not in h_ and "อ่านได้" in h_ and "ตรวจแล้ว" in h_ and "ไม่มีช่องตัดสิน" in h_ for h_ in _h62.values()))
ok("ใบทดสอบ: รุ่นที่ยังไม่เคยชั่งไม่มีช่วงยอมรับของน้ำหนัก — บอกว่าการชั่งครั้งแรกคือการปรับเทียบครั้งแรก",
   all("ยังไม่เคยชั่ง" in h_ and "การชั่งครั้งแรกคือการปรับเทียบน้ำหนักครั้งแรก" in h_ and "ปรับเทียบกับใบชั่งแล้ว" not in h_ for h_ in _h62.values()))
ok("ใบทดสอบ: ระยะยุบให้วิศวกรเลือกจุด มีช่องฐานรองและจุดอ้างอิงของเกจ และไม่พิมพ์ค่าที่คาดของระยะยุบ",
   all("วิศวกรเลือก" in h_ and "ฐานรองตอนวัด" in h_ and "จุดอ้างอิงของเกจ" in h_ and "ไม่มีค่าที่คาดของระยะยุบ" in h_ for h_ in _h62.values()))
ok("ใบทดสอบ (ดั้มพ์): มีหัวข้อชุดยก พร้อมมุมยกสุดที่คาดและช่วง ±2° · พื้นเรียบและหางลากไม่มีหัวข้อชุดยก",
   "ชุดยกดั้มพ์</h2>" in _h62["dump"] and f"{_tilt62:.1f}°" in _h62["dump"] and f"{_tilt62 - 2:.1f}–{_tilt62 + 2:.1f}°" in _h62["dump"]
   and "ชุดยกดั้มพ์</h2>" in _h62["dump0"] and "ชุดยกดั้มพ์</h2>" not in _h62["flat"] and "ชุดยกดั้มพ์</h2>" not in _h62["trailer"])
ok("ใบทดสอบ: บอกชนิดที่ต้องเลือกตอนกรอกกลับตรงกับชื่อชนิดในหน้าผลวัดจริง",
   all(ms.TYPES[k_]["label"] in _h62["dump"] for k_ in ("tilt_max", "weigh_front", "weigh_rear", "weigh_vehicle"))
   and ms.TYPES["weigh_ball"]["label"] in _h62["trailer"] and ms.TYPES["weigh_total"]["label"] in _h62["trailer"])
_h62o = _ts.html({**_an62f, "status": "fail", "example": True}, {**_m62, "rev": 1, "latest": 2})
ok("ใบทดสอบ: ค่าตัวอย่าง / ไม่ใช่ฉบับล่าสุด / ผลยังไม่อยู่ในเกณฑ์ = แถบเตือนหัวใบ (ไม่ใช้คำว่าผ่าน)",
   _h62o.count('class="band stop"') == 3 and "ไม่ใช่ฉบับล่าสุด (ล่าสุดคือ R2)" in _h62o and "ค่าตัวอย่างของโปรแกรม" in _h62o
   and "ยังไม่อยู่ในเกณฑ์" in _h62o and "ผ่าน" not in _h62o and _h62["flat"].count('class="band stop"') == (1 if _an62f["status"] == "fail" else 0))
_wl62 = ms.weigh_calibrate({**body.defaults("trailer"), "mesh": 150}, {"total": 1300, "date": "2026-12-01"})
_an62w = body.analyze(_wl62["spec"], detail=False, bounds=False)
_h62w = _ts.html(_an62w, _m62)
ok("ใบทดสอบ: รุ่นที่ปรับเทียบกับใบชั่งแล้วพิมพ์ช่วงที่คาดของน้ำหนัก ±2 % (ลูกบอล ±10 กก.)",
   _wl62["ok"] and _ts.expected(_an62w)["weighed"] and "ปรับเทียบกับใบชั่งแล้ว" in _h62w and "ช่วงที่คาด" in _h62w and "±10 กก." in _h62w
   and "ยังไม่เคยชั่ง" not in _h62w and "ผ่าน" not in _h62w)
ok("ใบทดสอบ: ท้ายใบบอกสิ่งที่โปรแกรมไม่ได้ตรวจ และไม่ใช่ใบรับรอง",
   all(_ts.NOT_CHECKED in h_ for h_ in _h62.values()) and "ไม่ใช่ใบรับรอง" in _ts.NOT_CHECKED)
ok("เอกสารส่งฝ่ายผลิต: มีลิงก์ไปใบบันทึกทดสอบคันแรกของฉบับเดียวกัน",
   "/api/fea/testsheet?id=62&rev=1" in _pk.html(_an62f, _m62, None) and "/api/fea/testsheet" not in _pk.html(_an62f, {**_m62, "id": None}, None))

# รายงาน: ตราผลวัดจริงไม่เขียวเมื่อผลวัดไม่ผ่าน
_st62 = {s_: rp.html(_ctr, {"rev": 1, "latest": 1, "report_no": "T-62", "date": "2026-12-02", "measures": [{**_c10, "status": s_}]}) for s_ in ("pass", "fail", "info")}
ok("รายงาน: ตราผลวัดจริง — ผ่าน = ปกติ · มีชุดที่ไม่ผ่าน = กรอบแดงขึ้นต้นว่ามีจุดที่ไม่ผ่านเกณฑ์ · ยังไม่มีชุดที่ตัดสินได้ = เทา",
   'data-stamp="pass"' in _st62["pass"] and "ผลวัดจริงมีจุดที่ไม่ผ่านเกณฑ์ยอมรับ" not in _st62["pass"]
   and 'data-stamp="fail"' in _st62["fail"] and "ผลวัดจริงมีจุดที่ไม่ผ่านเกณฑ์ยอมรับ — ตรวจเทียบกับการวัดจริง เลขที่" in _st62["fail"]
   and 'data-stamp="info"' in _st62["info"] and all("ตรวจเทียบกับการวัดจริง เลขที่ RRS-M-0003" in h_ for h_ in _st62.values()))
ok("รายงาน: หมายเหตุเกณฑ์ยอมรับบอกมุมยกสุด ±2° ว่าเป็นเกณฑ์ของโปรแกรมเอง และน้ำหนักลงเพลาของรถไม่ตัดสิน",
   "มุมยกสุดของดั้มพ์ ±2° (เกณฑ์ของโปรแกรมเอง)" in _st62["pass"] and "ข้อมูล ไม่ตัดสิน" in _st62["pass"])

# ---- รุ่น 2.63: ใบสั่งงานช่างของผู้ช่วยแก้แบบ เก็บกับฉบับ พิมพ์ซ้ำได้ อยู่ในเอกสารส่งฝ่ายผลิต
print("\n[2.63] ใบสั่งงานช่างที่เก็บกับฉบับ")
from rrs_cae.fea import workorder as _wo   # noqa: E402
_b63 = {**body.defaults("flat"), "mesh": 150}
_b63["assumed"] = [a_ for a_ in _b63.get("assumed") or [] if a_.get("k") != "example"]
_x63 = [float(v_) for v_ in body.normalize(_b63)["cross"]["x"]]
_xn63 = round((_x63[0] + _x63[1]) / 2)
_f63 = copy.deepcopy(_b63)
_f63["cross"] = {**_b63["cross"], "x": sorted(_x63 + [_xn63])}
_ch63 = [{"part": "คานขวาง", "from": f"{len(_x63)} เส้น", "to": f"{len(_x63) + 1} เส้น", "how": "เพิ่มคานขวาง",
          "detail": {"what": "เพิ่มคานขวาง 1 เส้น", "where": [f"ที่ระยะ {_xn63} มม. จากขอบหน้าพื้น"], "check": "วัดจากขอบหน้าพื้นถึงกึ่งกลางคาน",
                     "draw": {"type": "plan", "L": _b63["L"], "W": _b63["W"], "x0": 0, "x1": _b63["L"], "rails": 800,
                              "old": _x63, "cross": sorted(_x63 + [_xn63]), "new": [_xn63]}}},
         {"part": "คานยาว <b>", "from": "box 100x50x3", "to": "box 100x50x3 + box 100x50x3",
          "detail": {"what": "<script>alert(1)</script>เสริมคานยาว", "where": ["ซ้าย-ขวา"], "check": "",
                     "draw": {"type": "section", "old": [{"kind": "box", "dims": {"b": 50, "h": 100, "t": 3}, "dy": 0, "dz": 0}],
                              "new": [{"kind": "box", "dims": {"b": 50, "h": 100, "t": 3}, "dy": 0, "dz": 0, "kept": True},
                                      {"kind": "box\"><x", "dims": {"b": 50, "h": 100, "t": 3, "evil": "<i>"}, "dy": 0, "dz": -100}]}}},
         {"part": "ชุดเพลา", "from": "2540", "to": "3390", "detail": {"what": "ย้ายชุดเพลา", "draw": {"type": "axle", "L": 5700, "xc": -1500, "a0": 2540, "a1": 3390, "dx": 400, "attach": 300}}}]
_w63 = {"mode": "retrofit", "focus": "all", "ball": "fix", "changes": _ch63, "notes": ["ยังเหลือ <คันลาก>"], "rule_notes": [], "base": _b63, "fixed": _f63,
        "from_report": "RRS-FEA-0001-R1", "html": "<b>ไม่เก็บ</b>"}
_d63 = _wo.build(_w63, _f63)
_cr63 = [r_ for r_ in _d63["work"]["rows"] if "คานขวาง" in r_["part"]]
ok("ใบสั่งงานช่าง: รายการตัดเหล็กคิดใหม่ที่เครื่องแม่ข่ายจากแบบก่อนแก้เทียบกับแบบที่บันทึก (คานขวางที่เพิ่ม 1 เส้น บอกตำแหน่ง)",
   len(_cr63) == 1 and _cr63[0]["qty"] == 1 and f"{_xn63:,}" in _cr63[0]["where"] and _d63["work"]["plan"]["new"] == [_xn63]
   and _d63["edited"] is False and _d63["mode"] == "retrofit" and _d63["from_report"] == "RRS-FEA-0001-R1", str(_cr63[:1])[:120])
ok("ใบสั่งงานช่าง: เก็บเฉพาะข้อความและตัวเลข — ไม่เก็บค่าแบบก่อนแก้ HTML หรือคีย์ที่ไม่รู้จัก",
   set(_d63) == {"v", "mode", "focus", "ball", "rounds", "changes", "notes", "rule_notes", "from_report", "work", "edited"}
   and "evil" not in _d63["changes"][1]["draw"]["new"][1]["dims"] and _d63["changes"][1]["draw"]["new"][1]["kind"] == "boxx")
_f63b = copy.deepcopy(_f63)
_f63b["cross"] = {**_f63["cross"], "x": sorted(_f63["cross"]["x"] + [round((_x63[-2] + _x63[-1]) / 2)])}
_d63b = _wo.build(_w63, _f63b)
ok("ใบสั่งงานช่าง: ผู้ใช้แก้แบบต่อหลังใช้คำแนะนำ — รายการตัดเหล็กตามแบบที่บันทึกจริง (2 เส้น) และติดธงว่าแบบถูกแก้ต่อ",
   _d63b["edited"] is True and sum(r_["qty"] for r_ in _d63b["work"]["rows"] if "คานขวาง" in r_["part"]) == 2)


def _err63(fn):
    try:
        fn()
        return ""
    except ValueError as ex_:
        return str(ex_)


ok("ใบสั่งงานช่าง: ข้อมูลผิดรูป / ไม่มีรายการ / ไม่มีแบบก่อนแก้ / แบบที่บันทึกไม่ต่างจากเดิม / คนละชนิดงาน = ปฏิเสธเป็นภาษาไทย",
   "ไม่ถูกรูปแบบ" in _err63(lambda: _wo.build("x", _f63)) and "ไม่มีรายการ" in _err63(lambda: _wo.build({**_w63, "changes": []}, _f63))
   and "ไม่มีค่าแบบก่อนแก้" in _err63(lambda: _wo.build({**_w63, "base": None}, _f63)) and "ไม่มีงานให้สั่ง" in _err63(lambda: _wo.build(_w63, _b63))
   and "คนละชนิดงาน" in _err63(lambda: _wo.build({**_w63, "base": {**body.defaults("trailer"), "mesh": 150}}, _f63))
   and "เกิน" in _err63(lambda: _wo.build({**_w63, "changes": _ch63 * 20}, _f63)))
_hb63 = _wo.body_html(_d63, "flat")
ok("ใบสั่งงานช่าง (หน้าพิมพ์): ข้อความจากหน้าจอถูก escape ทั้งหมด — ไม่มีแท็กที่ส่งมาหลุดเข้าเอกสาร",
   "<script>" not in _hb63 and "&lt;script&gt;" in _hb63 and "คานยาว &lt;b&gt;" in _hb63 and "<x" not in _hb63 and "&lt;คันลาก&gt;" in _hb63)
ok("ใบสั่งงานช่าง (หน้าพิมพ์): มีสิ่งที่ต้องทำ รายการตัดเหล็ก ผังคานขวาง ข้อกำหนดงานเชื่อม ช่อง \"ตรวจแล้ว\" ช่องลงชื่อ และรูปประกอบสามแบบ",
   all(t_ in _hb63 for t_ in ("1. สิ่งที่ต้องทำ", "2. รายการตัดเหล็ก", "3. ผังตำแหน่งคานขวาง", "4. ข้อกำหนดงานเชื่อม", "ตรวจแล้ว", "ผู้สั่งงาน", "ช่างผู้ทำ",
                                 "โปรแกรมไม่ได้ตรวจกำลังของรอยเชื่อม", "จากแบบเดิม RRS-FEA-0001-R1", "แบบที่บันทึกของฉบับนี้"))
   and _hb63.count("<svg") == 4 and "หน้าตัดเดิมและหน้าตัดใหม่" in _hb63 and "ตำแหน่งชุดเพลาเดิมและใหม่" in _hb63 and "แบบถูกแก้ต่อ" not in _hb63,
   str(_hb63.count("<svg")))
ok("ใบสั่งงานช่าง (หน้าพิมพ์): แบบที่ถูกแก้ต่อ / ผู้ช่วยความแข็งแรง / หลายรอบ มีคำเตือนของตัวเอง · รูปที่ข้อมูลไม่ครบไม่ทำให้พิมพ์ไม่ได้",
   "แบบถูกแก้ต่อหลังใช้คำแนะนำ" in _wo.body_html(_d63b, "flat")
   and "ไม่ได้ตรวจข้อกำหนดน้ำหนัก" in _wo.body_html({**_d63, "focus": "strength"}, "flat") and "รวมคำแนะนำของผู้ช่วย 2 รอบ" in _wo.body_html({**_d63, "rounds": 2}, "flat")
   and _wo.sketch({"type": "axle", "L": 5}) == "" and _wo.sketch({"type": "section", "old": [], "new": []}) == "" and _wo.sketch(None) == ""
   and "1. สิ่งที่ต้องทำ" in _wo.body_html({**_d63, "changes": [{**_d63["changes"][0], "draw": {"type": "plan"}}]}, "flat"))
with tempfile.TemporaryDirectory() as _tmp63:
    from rrs_cae.db import repo as _repo63
    from rrs_cae import service as _sv63, fea_docs as _fd63
    _c63 = _repo63.connect(Path(_tmp63, "t.db"))
    _repo63.init(_c63)
    _r63 = _sv63.fea_run(_c63, {**_f63, "name": "ทดสอบใบสั่งงาน 2.63"}, save=True, detail=False, workorder=_w63)
    _mid63 = _r63["id"]
    _g63 = _repo63.fea_work_get(_c63, _mid63, 1)
    ok("บันทึกฉบับพร้อมใบสั่งงานช่าง: เก็บกับฉบับ R1 และผลตอบกลับบอกสรุป",
       _r63["rev"] == 1 and (_r63.get("workorder") or {}).get("n") == 3 and _g63 and _g63["work"]["plan"]["new"] == [_xn63]
       and "workorder" not in (_repo63.fea_rev_get(_c63, _mid63, 1)["summary"] or {}), str(_r63.get("workorder")))
    ok("ใบสั่งงานของฉบับเขียนครั้งเดียว: เขียนซ้ำไม่ทับของเดิม", _repo63.fea_work_add(_c63, _mid63, 1, {"v": 1, "changes": []}) is False
       and len(_repo63.fea_work_get(_c63, _mid63, 1)["changes"]) == 3)
    _r63b = _sv63.fea_run(_c63, {**_f63, "name": "ทดสอบใบสั่งงาน 2.63", "payload_kg": _f63["payload_kg"] - 10}, mid=_mid63, save=True, detail=False)
    _r63c = _sv63.fea_run(_c63, {**_f63, "name": "ทดสอบใบสั่งงาน 2.63"}, mid=_mid63, save=True, detail=False, workorder={**_w63, "base": _f63})
    _rv63 = {v_["rev"]: v_["work"] for v_ in _fd63.revs(_c63, _mid63)}
    ok("ฉบับถัดไปที่ไม่ได้มาจากผู้ช่วยไม่มีใบสั่งงานของตัวเอง · ใบที่ข้อมูลใช้ไม่ได้ไม่ทำให้การบันทึกฉบับล้ม แต่บอกเหตุ",
       _r63b["rev"] == 2 and "workorder" not in _r63b and _rv63 == {1: True, 2: False, 3: False} and _r63c["rev"] == 3 and _r63c["saved"]
       and "ไม่มีงานให้สั่ง" in (_r63c.get("workorder_err") or "") and _sv63.fea_workorder(_c63, _mid63) is None
       and _sv63.fea_workorder_last(_c63, _mid63, 3) == 1 and _sv63.fea_workorder_last(_c63, _mid63 + 99) is None, str(_rv63))
    _m63 = {"report_no": "RRS-FEA-0063-R1", "date": "2026-12-18", "rev": 1, "latest": 3, "id": _mid63, "approval": None}
    _s63 = _repo63.fea_rev_get(_c63, _mid63, 1)["summary"]
    _p63 = _pk.html(_s63, _m63, None, "", work=_g63, work_rev=1)
    ok("เอกสารส่งฝ่ายผลิตของฉบับที่มีใบสั่งงาน: มีหน้าใบสั่งงานช่างพร้อมเลขรายงานและแถบสถานะ และลิงก์ไปใบเดี่ยว",
       "ใบสั่งงานช่าง — เสริมของที่ผลิตแล้ว" in _p63 and "1. สิ่งที่ต้องทำ" in _p63 and _p63.count("RRS-FEA-0063-R1") >= 3
       and f"/api/fea/workorder?id={_mid63}&rev=1" in _p63 and _p63.count('class="band stop"') >= 3 and "data-nowork" not in _p63)
    _p63n = _pk.html(_s63, {**_m63, "rev": 3}, None, "", work=None, work_rev=1)
    ok("เอกสารส่งฝ่ายผลิตของฉบับที่ไม่มีใบสั่งงาน: บอกว่าไม่มี และชี้ว่าใบล่าสุดอยู่กับฉบับ R1 (เป็นงานของฉบับนั้น)",
       "data-nowork" in _p63n and "ใบสั่งงานช่างล่าสุดอยู่กับฉบับ R1" in _p63n and "ไม่ใช่ของฉบับนี้" in _p63n and "1. สิ่งที่ต้องทำ" not in _p63n
       and "ใบสั่งงานช่างล่าสุด" not in _pk.html(_s63, _m63, None, ""))
    _h63 = _wo.html(_s63, _m63, _g63, _pk.band_short(_s63, _m63))
    ok("ใบสั่งงานช่างหน้าเดี่ยว: หัวกระดาษมีเลขรายงาน แถบสถานะเดียวกับเอกสารส่งฝ่ายผลิต และท้ายใบบอกสิ่งที่ไม่ได้ตรวจ",
       "เลขรายงาน <b>RRS-FEA-0063-R1</b>" in _h63 and 'class="band stop"' in _h63 and "ไม่ใช่ฉบับล่าสุด" in _h63 and _wo.NOT_CHECKED in _h63
       and "พร้อมผลิต" not in _h63 and "อนุมัติ" not in _h63)
    ok("แถบสถานะสั้น: ฉบับที่รับรองแล้วขึ้น \"รับรองแล้ว\" จากบันทึก · ยังไม่รับรองขึ้น \"ยังไม่ได้รับรอง\"",
       'class="band ok"' in _pk.band_short({**_s63, "status": "pass", "ready": {"items": []}}, {**_m63, "rev": 3, "approval": {"rev": 3, "by": "ก", "date": "2026-12-18"}})
       and 'class="band wait"' in _pk.band_short({**_s63, "status": "pass", "ready": {"items": []}}, {**_m63, "rev": 3}))
    _sv63.fea_model_delete(_c63, _mid63)
    ok("ลบแบบ: ใบสั่งงานช่างของแบบนั้นถูกลบด้วย", _c63.execute("SELECT COUNT(*) FROM fea_work").fetchone()[0] == 0)
    _c63.close()

print("\n[2.64] เฟรมล่างตอนยก · เทบนพื้นเอียงข้าง · ผนังบางโก่งเฉพาะที่")
from rrs_cae.fea import tipping as _tp  # noqa: E402
from rrs_cae.fea import report as _rp64  # noqa: E402

# ---- คานต่อเนื่องบนจุดรองรับแข็ง เทียบค่าทฤษฎี
_b = _tp.beam_on_supports([0, 1000], [(500, -100, 0)])
near("คานช่วงเดียว แรงกลางช่วง: โมเมนต์ = PL/4", max(_b["m"]), 25000.0, 0.01)
near("คานช่วงเดียว แรงกลางช่วง: แรงที่จุดรองรับ = P/2", _b["r"][0.0], 50.0, 0.01)
_b = _tp.beam_on_supports([0, 1000], [(1500, -100, 0)])
near("คานยื่น: จุดรองรับด้านในถูกดึงขึ้น P·a/L", _b["r"][0.0], -50.0, 0.01)
near("คานยื่น: โมเมนต์ที่จุดรองรับ = P·a", max(_b["m"]), 50000.0, 0.01)
_b = _tp.beam_on_supports([0, 500, 1000], [(250, -100, 0)])
near("คานต่อเนื่องสองช่วง แรงกลางช่วงแรก: จุดรองรับปลาย = 13P/32", _b["r"][0.0], 40.625, 0.01)
near("คานต่อเนื่องสองช่วง: โมเมนต์ใต้แรง = 13PL/64", _b["m"][1], 10156.25, 0.01)
near("คานต่อเนื่องสองช่วง: ผลรวมแรงที่จุดรองรับ = แรงที่กด", sum(_b["r"].values()), 100.0, 0.01)
_b = _tp.beam_on_supports([0, 1000], [(500, 0, 1000)])
near("โมเมนต์เป็นจุดกลางช่วง: แรงคู่ที่จุดรองรับ = M/L", abs(_b["r"][0.0]), 1.0, 0.01)

# ---- ผนังบางโก่งเฉพาะที่ เทียบสูตรแผ่น
_base64 = math.pi ** 2 * 206000.0 / (12 * (1 - 0.09))
_w = _tp.wall_buckle("angle 100x100x2")
near("ขาฉาก (ขอบอิสระ): σcr = 0.43·π²E/(12(1−ν²))·(t/b)²", _w["sig_cr"], 0.43 * _base64 * (2 / 98) ** 2, 0.01)
_w = _tp.wall_buckle("box 100x100x2 r0")
near("ผนังเหล็กกล่อง (ขอบรองรับสองข้าง): k = 4", _w["sig_cr"], 4 * _base64 * (2 / 96) ** 2, 0.01)
ok("หน้าตัดประกอบ: ใช้ผนังที่โก่งเร็วที่สุดของทุกชิ้น",
   abs(_tp.wall_buckle("box 100x50x3 + angle 100x100x2 ^60")["sig_cr"] - _tp.wall_buckle("angle 100x100x2")["sig_cr"]) < 1e-6)
ok("เหล็กแบนและท่อกลม: ไม่ตรวจด้วยวิธีนี้ (ไม่มีผล)", _tp.wall_buckle("flat 50x6") is None and _tp.wall_buckle("pipe 60x3") is None)
ok("ผนังหนาพอ: ค่าที่เริ่มโก่งสูงกว่าจุดคราก", _tp.wall_buckle("box 50x50x2.3")["sig_cr"] > 245)

# ---- ดั้มพ์ชุดยกแบบกรรไกร (ค่าตัวอย่างสังเคราะห์)
_d64 = body.defaults("dump")
_d64["mesh"] = 60
_d64["lift"].update({"type": "scissor", "hinge_x": 2250, "cyl_x": 800,
                     "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160, "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42},
                     "tilt_stop": 45})
_r0 = body.analyze(copy.deepcopy(_d64), detail=False, bounds=False)
_lt0 = _r0["lift_through"]
ok("ยังไม่ได้กรอกเฟรมล่าง: ไม่มีผลเฟรมล่าง และบอกว่าต้องกรอกอะไร",
   _lt0["sub"] is None and any(q["k"] == "sub" and q["p"] == "lift.sub_sec" for q in _lt0["need"]))
ok("ยังไม่ได้กรอกมุมเอียงข้าง: ใช้มุมตัวอย่างและบอกว่าเป็นตัวอย่าง",
   _lt0["lateral"]["slope_src"] == "example" and abs(_lt0["lateral"]["slope"] - _tp.SLOPE_DEF) < 1e-9)
ok("มุมตัวอย่างของโปรแกรม: ไม่ขึ้นคำเตือนเรื่องบานพับ (เตือนเฉพาะเมื่อผู้ใช้กรอกมุมเอียงหรือระยะเยื้องเอง)",
   _lt0["lateral"]["entered"] is False and not any(w_["k"] in ("hinge_up", "side_hinge") for w_ in _lt0["warn"]))
ok("ผลตัดสินไม่เปลี่ยนเพราะการวิเคราะห์ใหม่ (แถวใหม่เป็นข้อมูลทั้งหมด)",
   all(q["status"] == "info" for q in _r0["rules"] if str(q.get("key")).startswith(("sub_", "side_s_", "buckle_"))))

_d64b = copy.deepcopy(_d64)
_d64b["lift"].update({"sub_sec": "channel 150x75x6", "sub_mounts": [1900, 300, 1100], "side_slope": 8, "load_off_y": 200, "hinge_span": 800})
_d64b["vehicle"] = {"wheelbase": 3200, "body_x0": 1400, "kerb_front": 1100, "kerb_rear": 900, "track": 1550, "floor_h": 950}
_r64 = body.analyze(copy.deepcopy(_d64b), detail=False, bounds=False)
_lt = _r64["lift_through"]
_sb, _la, _fo = _lt["sub"], _lt["lateral"], _lt["force"]
ok("เฟรมล่าง: มีผล จุดยึดเรียงตามระยะ", _sb is not None and [q["x"] for q in _sb["mounts"]] == [300.0, 1100.0, 1900.0])
# สมดุล: ที่มุมเริ่มยก ผลรวมแรงที่จุดยึด = น้ำหนักที่ยก (แรงแนวดิ่งที่หูยก + ที่บานพับ)
_row0 = _fo["tab"][0]
_bm = _tp.beam_on_supports(_d64b["lift"]["sub_mounts"], [(980, -_row0["fz"], 0.0), (2250, -_row0["hz"], 0.0)])
near("เฟรมล่าง: ผลรวมแรงที่จุดยึด = น้ำหนักที่ยก (สมดุลแนวดิ่ง)", sum(_bm["r"].values()), _row0["fz"] + _row0["hz"], 0.01)
ok("เฟรมล่าง: ความเค้น = ดัด + แรงตามแนว และเทียบค่าที่ยอมให้ fy/sf",
   abs(_sb["stress"]["value"] - _sb["stress"]["bend"] - _sb["stress"]["axial"]) < 1e-6 and abs(_sb["allow"] - 245 / 1.5) < 0.01
   and abs(_sb["u"] - _sb["stress"]["value"] / _sb["allow"]) < 1e-9)
_keys64 = {str(q.get("key")) for q in _r64["rules"]}
ok("เฟรมล่าง: มีแถวข้อมูลความเค้นและแรงที่จุดยึด", {"sub_s_rail", "sub_mount"} <= _keys64)
ok("เฟรมล่าง: จุดยึดที่ถูกดึงขึ้นมีแถวและคำเตือน (บอกว่าไม่ได้ตรวจยูโบลท์)",
   (_sb["up"]["up"] > 0.5) == ("sub_mount_up" in _keys64) == any(w["k"] == "sub_up" and "ไม่ได้ตรวจ" in w["t"] for w in _lt["warn"]))
# พื้นเอียงข้าง: เทียบสูตรมือที่มุมเริ่มยก
_q0 = _la["rows"][0]
_W = _lt["body"]["kg"] + _lt["load"]["kg"]
_h0 = (_lt["body"]["kg"] * (_lt["body"]["cg_h"] + 150) + _lt["load"]["kg"] * (_lt["load"]["cg_h"] + 150)) / _W
near("พื้นเอียง: ความสูงจุดศูนย์ถ่วงเหนือสลักบานพับตอนวางราบ", _q0["h"], _h0, 0.1)
_roll = _W * _lt["factor"] * (math.cos(math.radians(8)) * _lt["load"]["kg"] * 200 / _W + math.sin(math.radians(8)) * _h0)
near("พื้นเอียง: โมเมนต์เอียงข้าง = W·(cosβ·e + sinβ·h)", _q0["roll"], _roll, 0.1)
_hz = _row0["hz"] * math.cos(math.radians(8)) / 2
_hx = _row0["hx"] * math.cos(math.radians(8)) / 2
near("พื้นเอียง: บานพับข้างต่ำ = แบ่งเท่ากัน + โมเมนต์ ÷ ระยะห่างบานพับ", _q0["heavy"], math.hypot(_hx, abs(_hz) + _roll / 800), 0.1)
ok("พื้นเอียง: บานพับข้างต่ำรับมากกว่าตอนแบ่งเท่ากันทุกมุม", all(q["heavy"] >= q["each"] - 1e-6 for q in _la["rows"]))
_tot = 1100 + 900 + _W
_hv = (2000 * 0.7 * 950 + _W * (950 - 150 + _h0)) / _tot
near("พื้นเอียง: น้ำหนักลงล้อข้างต่ำ = 50 % + (เยื้อง + h·tanβ) ÷ ระยะล้อ",
     _q0["low_pct"], 100 * (0.5 + (_lt["load"]["kg"] * 200 / _tot + _hv * math.tan(math.radians(8))) / 1550), 0.1)
ok("พื้นเอียง: มีแถวข้อมูลบานพับข้างที่รับมากกว่า", {"side_s_pin", "side_s_lug"} <= _keys64)
_la0 = _tp.lateral({"body": {"kg": 500, "a": 1000, "b": 300}, "pay": {"kg": 1500, "a": 1100, "b": 350}}, 1.0, None, 2, 800, 0.0, 0.0,
                   {"track": 1500, "zh": 800, "fixed_kg": 2000, "fixed_h": 700}, [0.0, 30.0])
ok("พื้นราบ ของอยู่แนวกลาง: น้ำหนักลงล้อสองข้างเท่ากัน 50 %", all(abs(q["low_pct"] - 50.0) < 1e-9 for q in _la0["rows"]))
_la1 = _tp.lateral({"body": {"kg": 500, "a": 1000, "b": 300}, "pay": {"kg": 1500, "a": 1100, "b": 350}}, 1.0, None, 2, 800, 40.0, 0.0,
                   {"track": 1500, "zh": 800, "fixed_kg": 2000, "fixed_h": 700}, [0.0, 30.0])
ok("พื้นเอียงมากเกินมุมล้มของรถแข็ง: บอกมุมยกที่รถล้ม", _la1["over_deg"] is not None and _la1["rows"][-1]["tip_deg"] < 40.0)
# ค่าที่กรอกผิด: ข้อความไทยบอกช่อง
for _nm, _upd, _word in (("จุดยึดจุดเดียว", {"sub_sec": "box 100x50x3.2", "sub_mounts": [500]}, "อย่างน้อย 2 จุด"),
                         ("หน้าตัดเฟรมล่างผิด", {"sub_sec": "xyz 1x2"}, "หน้าตัดคานยาวของเฟรมล่าง"),
                         ("มุมเอียงข้างเกินช่วง", {"side_slope": 45}, "มุมเอียงข้าง")):
    _bad = copy.deepcopy(_d64)
    _bad["lift"].update(_upd)
    try:
        body.normalize(_bad)
        ok(f"ค่าผิด ({_nm}): ต้องแจ้ง", False)
    except ValueError as _ex:
        ok(f"ค่าผิด ({_nm}): แจ้งเป็นภาษาไทยว่าช่องไหน", _word in str(_ex), str(_ex))
# ผนังบางในผลวิเคราะห์: พื้นเรียบ (เหล็กฉากบาง) มีแถวข้อมูลและคำเตือน · ไม่เปลี่ยนผลตัดสิน
_f64 = body.defaults("flat")
_f64["rails"]["sec"] = "angle 100x90x2"
_rf = body.analyze(_f64, detail=False, bounds=False)
_bk = _rf.get("buckle") or {}
ok("ผนังบาง: เหล็กฉากขาบางมีแถวข้อมูล (สถานะข้อมูล)", any("ฉาก" in q["sec"] and q["slender"] > 40 for q in _bk.get("rows", []))
   and all(q["status"] == "info" for q in _rf["rules"] if str(q.get("key")).startswith("buckle_")))
ok("ผนังบาง: ความเค้นเกินค่าที่ผนังเริ่มโก่ง = คำเตือน ที่บอกว่าเป็นข้อมูลให้วิศวกรตรวจ",
   len(_bk.get("warn", [])) == sum(1 for q in _bk.get("rows", []) if q["u"] > 1.0) and all("วิศวกร" in w for w in _bk.get("warn", [])))
ok("ผนังบาง: ดั้มพ์ค่าตั้งต้น (ผนังหนาพอ) ไม่มีแถว", not _r0.get("buckle"))
_h64 = _rp64.html(_r64, {})
ok("รายงานพิมพ์: มีเฟรมล่างตอนยกและพื้นเอียงข้าง และไม่อ้างว่ารับรอง",
   "เฟรมล่างตอนยก" in _h64 and "พื้นเอียงข้าง 8°" in _h64 and "ไม่ใช่การรับรองว่าเทบนพื้นเอียงได้" in _h64)

# ---- รุ่น 2.66: ค่าที่ต้องวัดจริง · สีม่วง = ถึงจุดคราก
print("\n[2.66] ค่าที่ต้องวัดจริง · ถึงจุดคราก")
from rrs_cae.fea import tomeasure as _tm66   # noqa: E402
from rrs_cae import fea_docs as _fd66   # noqa: E402
_t0 = _tm66.build(_r0, _fd66.label)
_g0 = {g_["k"]: g_["rows"] for g_ in _t0["groups"]}
_row = lambda rows, k: next((q for q in rows if q["k"] == k), None)   # noqa: E731
ok("ค่าที่ต้องวัดจริง: ดั้มพ์มีสามกลุ่ม ฝ่ายผลิต/ช่าง · ข้อมูลรถ · ฝ่ายตรวจสอบ และส่งเป็น JSON ได้",
   list(_g0) == ["shop", "veh", "qc"] and len(_json.dumps(_t0, allow_nan=False)) > 500 and _t0["total"] == sum(len(v_) for v_ in _g0.values()))
ok("ค่าที่ต้องวัดจริง: ตำแหน่งสลักที่กรอกแล้ว = วัดยืนยัน · ขนาดชิ้นส่วนที่ไม่ได้กรอก = ค่าตั้งต้นของโปรแกรม พร้อมค่าที่ใช้อยู่และช่องในฟอร์ม",
   _row(_g0["shop"], "lift.mech.knee_x")["src"] == "given" and _row(_g0["shop"], "lift.mech.knee_x")["now"] == "200"
   and _row(_g0["shop"], "lift.parts.pin_d")["src"] == "default" and _row(_g0["shop"], "lift.parts.pin_d")["now"] == "40"
   and _row(_g0["shop"], "lift.parts.pin_d")["p"] == "lift.parts.pin_d" and _row(_g0["shop"], "lift.parts.pin_d")["unit"] == "มม.")
ok("ค่าที่ต้องวัดจริง: ช่องที่ยังไม่ได้กรอกบอกว่ายังไม่ได้กรอก (ความยาวกระบอก เฟรมล่าง ข้อมูลรถ) และไม่เดาค่า",
   all(_row(_g0["shop"], k_)["src"] == "missing" and _row(_g0["shop"], k_)["now"] == "" for k_ in ("lift.cyl_max", "lift.sub_sec", "lift.sub_mounts"))
   and all(q["src"] == "missing" for q in _g0["veh"]) and {"vehicle.wheelbase", "vehicle.track", "vehicle.floor_h"} <= {q["k"] for q in _g0["veh"]})
ok("ค่าที่ต้องวัดจริง: จำนวนที่ยังต้องการค่าจริง = ยังไม่ได้กรอก + ค่าตั้งต้น + ค่าสมมติ ไม่นับข้อที่ไม่บังคับ",
   _t0["need"] == sum(1 for v_ in _g0.values() for q in v_ if q["src"] in _tm66.NEED and "ไม่บังคับ" not in q["note"]) and 0 < _t0["need"] < _t0["total"]
   and "ไม่บังคับ" in _row(_g0["shop"], "lift.parts.lug_weld")["note"] and "ไม่บังคับ" in _row(_g0["veh"], "vehicle.cg_h")["note"])
_q0 = _g0["qc"]
ok("ค่าที่ต้องวัดจริง: ฝ่ายตรวจสอบ — มุมยกสุดมีค่าที่โปรแกรมคาดและบอกว่าช่วง ±2° เป็นเกณฑ์ของโปรแกรมเอง · รุ่นที่ยังไม่เคยชั่งไม่มีช่วงยอมรับของน้ำหนัก",
   _row(_q0, "tilt")["src"] == "expect" and "45.0" in _row(_q0, "tilt")["now"] and "เกณฑ์ของโปรแกรมเอง" in _row(_q0, "tilt")["note"]
   and _row(_q0, "tilt")["meas"] == "tilt_max" and "ยังไม่เคยชั่ง" in _row(_q0, "w_total")["now"] and "ช่วงที่คาด" not in _row(_q0, "w_total")["now"]
   and _row(_q0, "w_front")["src"] == "open" and _row(_q0, "w_front")["now"] == "" and _row(_q0, "defl")["src"] == "open")
_t1 = _tm66.build(_r64, _fd66.label, {"tilt_max": 2, "weigh_front": 1})
_g1 = {g_["k"]: g_["rows"] for g_ in _t1["groups"]}
ok("ค่าที่ต้องวัดจริง: กรอกเฟรมล่างและข้อมูลรถแล้ว = วัดยืนยัน จำนวนที่ยังต้องการลดลง · มีข้อมูลรถแล้วน้ำหนักลงเพลามีค่าที่คาด (ข้อมูล ไม่ตัดสิน) · นับผลวัดที่บันทึกแล้วตามชนิด",
   _row(_g1["shop"], "lift.sub_sec")["src"] == "given" and "1,900" in _row(_g1["shop"], "lift.sub_mounts")["now"] and _row(_g1["veh"], "vehicle.track")["src"] == "given"
   and _t1["need"] < _t0["need"] and _row(_g1["qc"], "w_front")["src"] == "expect" and "ไม่ตัดสิน" in _row(_g1["qc"], "w_front")["note"]
   and _row(_g1["qc"], "tilt")["done"] == 2 and _row(_g1["qc"], "w_front")["done"] == 1 and _row(_g1["qc"], "w_rear")["done"] == 0)
_tf, _tt = _tm66.build(_rf, _fd66.label), _tm66.build(body.analyze({"kind": "trailer", "mesh": 150}, detail=False, bounds=False), _fd66.label)
ok("ค่าที่ต้องวัดจริง: พื้นเรียบไม่มีรายการชุดยก · หางลากไม่มีกลุ่มข้อมูลรถ และฝ่ายตรวจสอบมีแรงกดลูกบอล",
   not any(q["k"].startswith("lift.") for g_ in _tf["groups"] for q in g_["rows"]) and [g_["k"] for g_ in _tt["groups"]] == ["shop", "qc"]
   and any(q["meas"] == "weigh_ball" for g_ in _tt["groups"] for q in g_["rows"]) and any(q["k"] == "tow.axle_x" for q in _tt["groups"][0]["rows"]))
_hall = _tm66.html(_t0, {"name": "แบบทดสอบ", "kind": "dump", "report_no": "RRS-FEA-0001-R1", "rev": 1, "latest": 2, "example": True})
_hqc = _tm66.html(_t0, {"name": "แบบทดสอบ", "kind": "dump"}, "qc")
ok("ใบค่าที่ต้องวัดจริง: มีช่องวัดได้/วัดแล้ว ไม่มีช่องตัดสิน บอกว่าไม่ใช่ใบตรวจรับ เตือนค่าตัวอย่างและฉบับที่ไม่ใช่ล่าสุด · แยกพิมพ์เฉพาะฝ่ายได้",
   "วัดได้" in _hall and "วัดแล้ว" in _hall and "ไม่ใช่ใบตรวจรับ" in _hall and "ค่าตัวอย่างของโปรแกรม" in _hall and "ไม่ใช่ฉบับล่าสุด" in _hall
   and not any(w_ in _hall for w_ in ("พร้อมผลิต", "อนุมัติ", ">ผ่าน<")) and _hall.count("<h2>") == 3 and _hqc.count("<h2>") == 1
   and "ฝ่ายตรวจสอบ" in _hqc and "สลักหัวเข่า" not in _hqc and "สลักหัวเข่า" in _hall)
ok("ตารางเทียบฉบับ: ช่องของรุ่น 2.64 มีชื่อไทย", all(_fd66.label("lift." + k_) != "ชุดยก · " + k_ for k_ in ("sub_sec", "sub_mounts", "sub_top_d", "side_slope", "load_off_y", "hinge_span")))

_mk = lambda part, v, fy, adv=False, kind="stress": {"title": "ทดสอบ " + part, "advisory": adv, "checks": [   # noqa: E731
    {"part": part, "label": part, "case": "c", "value": v, "fy": fy, "util": v / (fy / 1.5), "kind": kind}]}
_y = body.yield_warn([_mk("floor", 300.0, 245.0), _mk("cross", 244.0, 245.0), _mk("rail", 245.0, 245.0), _mk("floor", 400.0, 245.0),
                      _mk("edge", 900.0, 245.0, adv=True), _mk("box_skin", 900.0, 245.0), _mk("spine", 900.0, 245.0, kind="defl")])
ok("ถึงจุดคราก: นับชิ้นที่ความเค้น ÷ จุดครากของชิ้นนั้น ≥ 100 % ชิ้นละแถว (กรณีที่หนักสุด) — ต่ำกว่าจุดคราก กรณีข้อมูล แผ่นผนังตู้ และแถวที่ไม่ใช่ความเค้น ไม่นับ",
   [q["part"] for q in _y["rows"]] == ["floor", "rail"] and abs(_y["rows"][0]["ratio"] - 400 / 245) < 1e-9 and abs(_y["rows"][1]["ratio"] - 1.0) < 1e-9
   and "เชิงเส้น" in _y["note"] and "ไม่ใช่ค่าจริง" in _y["note"] and "2 ชิ้นส่วน" in _y["text"])
ok("ถึงจุดคราก: ไม่มีชิ้นไหนถึง = ไม่มีคำเตือน (เกินเกณฑ์ออกแบบแต่ยังไม่ถึงจุดคราก ไม่เตือน)",
   body.yield_warn([_mk("floor", 200.0, 245.0), _mk("cross", 244.9, 245.0)]) is None and body.yield_warn([]) is None)
_dy = body.defaults("flat")
_dy.update({"mesh": 150, "payload_kg": 9000})
_ry = body.analyze(_dy, detail=False, bounds=False)
_yy = _ry.get("yield") or {"rows": []}
ok("ถึงจุดคราก: แบบที่บรรทุกเกินมากมีคำเตือน และตรงกับแถวเกณฑ์ (ทุกชิ้นในคำเตือนมีค่า ÷ จุดคราก ≥ 1 และเทียบเกณฑ์ ≥ ค่าความปลอดภัย) · แบบที่ผ่านไม่มีคำเตือน",
   len(_yy["rows"]) >= 1 and all(q["ratio"] >= 1.0 and q["util"] >= _ry["spec"]["limits"]["sf"] - 1e-6 for q in _yy["rows"]) and "yield" not in _r0,
   str([(q["part"], round(q["ratio"], 2)) for q in _yy["rows"]]))
_hy = _rp64.html(_ry, {})
ok("รายงานคำนวณ: มีคำเตือนถึงจุดครากพร้อมบอกว่าคำนวณแบบเชิงเส้น เฉพาะเมื่อมีชิ้นที่ถึงจุดคราก",
   "ถึงหรือเกินจุดคราก" in _hy and "ไม่ใช่ค่าจริง" in _hy and "ถึงหรือเกินจุดคราก" not in _h64)

# ---- รุ่น 2.67: วิเคราะห์เชิงลึก 6 หัวข้อ (ความล้า · รอยเชื่อม · โก่งเดาะ · เฟรมล่าง · แรงพลวัต · ของบรรทุกเคลื่อนตัว)
print("\n[2.67] วิเคราะห์เชิงลึก")
from rrs_cae.fea import advanced as _av  # noqa: E402
from rrs_cae.fea import sections as _sx67m  # noqa: E402

ok("ความล้า: ช่วงความเค้นไม่เกินขีดจำกัด = ไม่จำกัดรอบ · ที่ชั้นรายละเอียดพอดี = 2 ล้านรอบ · ความเค้นสองเท่า = อายุเหลือ 1/8",
   _av.sn_life(0.7 * 71.0, 71.0) is None and abs(_av.sn_life(71.0, 71.0) / 2.0e6 - 1) < 1e-9
   and abs(_av.sn_life(142.0, 71.0) / (2.0e6 / 8) - 1) < 1e-9)
_c1 = _av.column(1000.0, 1.0e5, 2000.0, 206000.0, 245.0)        # ความชะลูด 200: ออยเลอร์
_c2 = _av.column(1000.0, 1.0e5, 300.0, 206000.0, 245.0)         # ความชะลูด 30: จอห์นสัน
ok("แรงโก่งของชิ้นส่วนรับแรงอัด: ชะลูดมากใช้ออยเลอร์ ชะลูดน้อยใช้จอห์นสันและไม่เกินจุดคราก",
   _c1["how"] == "ออยเลอร์" and abs(_c1["pcr"] / (math.pi ** 2 * 206000.0 * 1.0e5 / 2000.0 ** 2) - 1) < 1e-9
   and _c2["how"] == "จอห์นสัน" and 0.9 * 245.0 < _c2["sig_cr"] < 245.0, str((round(_c1["lam"]), round(_c2["sig_cr"], 1))))
ok("ของบรรทุกที่เหลือ: ครบก่อนมุมเริ่มไหล ลดเป็นเส้นตรง หมดที่มุมไหลหมด และไม่ต่ำกว่าส่วนที่ติดค้าง",
   _av.remain(20, 30, 45) == 1.0 and abs(_av.remain(37.5, 30, 45) - 0.5) < 1e-9 and _av.remain(50, 30, 45) == 0.0
   and abs(_av.remain(50, 30, 45, 0.2) - 0.2) < 1e-9)
for _nm, _a, _word in (("ค่านอกช่วง", {"brake_g": 5}, "0.1–1.5"), ("มุมไหลหมดไม่มากกว่ามุมเริ่มไหล", {"flow_start": 50, "flow_end": 40}, "ต้องมากกว่า"),
                       ("ไม่ใช่ตัวเลข", {"fat": "abc"}, "ต้องเป็นตัวเลข")):
    try:
        body.normalize({**copy.deepcopy(_d64), "adv": _a})
        ok(f"ช่องวิเคราะห์เชิงลึก: {_nm} ต้องแจ้งผิดพลาด", False)
    except ValueError as _e:
        ok(f"ช่องวิเคราะห์เชิงลึก: {_nm} แจ้งเป็นภาษาไทย", _word in str(_e), str(_e))
_n67 = body.normalize({**copy.deepcopy(_d64), "adv": {"fat": "", "brake_g": None, "zzz": 3}})
ok("ช่องวิเคราะห์เชิงลึก: ช่องว่างและช่องที่ไม่รู้จักถูกตัดทิ้ง", "adv" not in _n67, str(_n67.get("adv")))

_a0 = _r64["adv"]
_sec = lambda r_, k_: next(q for q in r_["adv"]["sections"] if q["k"] == k_)
_rw = lambda sc_, k_: next((q for q in sc_["rows"] if q.get("key") == k_), None)
ok("ผลวิเคราะห์มีหัวข้อเชิงลึกครบ ตามลำดับ (ดั้มพ์มีหัวข้อ 7 จำลองการไหล ตั้งแต่รุ่น 2.71) ไม่มีหัวข้อที่คำนวณล้ม และแปลงเป็น JSON ได้",
   [q["k"] for q in _a0["sections"]][:6] == ["fatigue", "weld", "buckling", "subframe", "dynamic", "payload"]
   and [q["k"] for q in _a0["sections"]][6:] in ([], ["flow"])
   and not any(q.get("error") for q in _a0["sections"]) and len(_json.dumps(_a0)) > 500)
_ft = _sec(_r64, "fatigue")
ok("ความล้า: ยังไม่ได้กรอกรอบการใช้งาน = ใช้ตัวอย่างของโปรแกรม บอกว่าเป็นตัวอย่าง และบอกว่าต้องกรอกอะไร",
   abs(_ft["n_req"] - 10 * 300 * 10) < 1e-6 and _ft["fat"] == _av.FAT_DEF and "ตัวอย่างของโปรแกรม" in _ft["intro"]
   and any(n_["p"] == "adv.trips_day" for n_ in _ft["need"]) and "ไม่ได้รับรองตามมาตรฐาน" in _ft["intro"])
ok("ความล้า: ตารางมีรอบบรรทุก–ขนถ่าย รอบยกเท และแรงกระแทกบนถนน (แรงกระแทกไม่ทราบจำนวนครั้ง)",
   all(len(q) == 6 for q in _ft["table"]["rows"]) and any("บรรทุก–ขนถ่าย" in q[1] for q in _ft["table"]["rows"])
   and any("ยกเท" in q[1] for q in _ft["table"]["rows"]) and all(q[4] == "ไม่ทราบ" for q in _ft["table"]["rows"] if "กระแทก" in q[1]))

_d67 = copy.deepcopy(_d64b)
_d67["lift"]["parts"] = {**(_d67["lift"].get("parts") or {}), "lug_weld": 300, "hinge_weld": 200, "base_weld": 300}
_d67["adv"] = {"trips_day": 40, "days_year": 250, "years": 8, "fat": 56, "weld_allow": 80, "lug_leg": 6, "cross_weld": 200, "cross_leg": 4,
               "sub_bolt_n": 2, "sub_bolt_d": 16, "brake_g": 0.6, "stick_pct": 20, "flow_start": 25, "flow_end": 40}
_r67 = body.analyze(copy.deepcopy(_d67), detail=False, bounds=False)
_f67 = _sec(_r67, "fatigue")
ok("ความล้า: ใช้รอบการใช้งานและชั้นรายละเอียดที่กรอก ไม่ขอให้กรอกซ้ำ",
   abs(_f67["n_req"] - 40 * 250 * 8) < 1e-6 and _f67["fat"] == 56 and not _f67["need"] and "ตัวอย่างของโปรแกรม" not in _f67["intro"])
_w67 = _sec(_r67, "weld")
_wl = next(q for q in _r67["rules"] if q.get("key") == "weld_lug")
_rl = _rw(_w67, "weld_lug")
ok("รอยเชื่อม: ความเค้นเฉือนที่คอ = แรงต่อความยาว ÷ (0.707 × ขา) และเทียบกับค่าที่ยอมให้ที่กรอก",
   abs(_rl["value"] - _wl["value"] / (6 / math.sqrt(2))) < 1e-6 * _rl["value"] and abs(_rl["u"] - _rl["value"] / 80.0) < 1e-9, str(round(_rl["value"], 2)))
ok("รอยเชื่อม: ชิ้นที่ยังไม่ได้กรอกขารอยเชื่อม แสดงเฉพาะแรงต่อความยาวและบอกว่าต้องกรอก · จุดต่อคานขวางกับคานยาวมีผล",
   _rw(_w67, "weld_hinge")["v"].endswith("นิวตัน/มม.") and any(n_["p"] == "adv.hinge_leg" for n_ in _w67["need"])
   and _rw(_w67, "weld_cross")["v"].endswith("MPa") and "ไม่ใช่ผลตรวจรอยเชื่อม" in _w67["limits"])
ok("รอยเชื่อม: ไม่มีค่าที่ยอมให้เป็นค่าตั้งต้น — ไม่กรอก = ไม่เทียบเปอร์เซ็นต์และบอกว่าต้องกรอก",
   any(n_["p"] == "adv.weld_allow" for n_ in _sec(_r64, "weld")["need"]) and all(q.get("u") is None for q in _sec(_r64, "weld")["rows"]))
_b67 = _sec(_r67, "buckling")
_bs = _rw(_b67, "bk_sub")
_sx67 = _sx67m.parse("channel 150x75x6")
_lt67 = _r67["lift_through"]
_nmax = max(abs(q["fx"]) for q in _lt67["force"]["tab"])
_col = _av.column(_sx67.A, min(_sx67.Iy, _sx67.Iz), 800.0, body.MATERIALS["SS400"][0], body.MATERIALS["SS400"][3])
ok("การโก่งเดาะ: คานยาวเฟรมล่างใช้ช่วงที่ยาวที่สุดระหว่างจุดหมุน จุดยึด และบานพับ เทียบแรงอัดสูงสุดตลอดช่วงยก",
   _bs is not None and abs(_bs["value"] - _col["pcr"] / (_nmax * 9.81 / 2)) < 1e-6 * _bs["value"], str(_bs and round(_bs["value"], 2)))
ok("การโก่งเดาะ: รวมก้านกระบอกและผนังบางไว้ในหัวข้อเดียว และบอกสิ่งที่ไม่ได้คิดกับที่มาของเกณฑ์",
   "การโก่งด้านข้างพร้อมบิด" in _b67["limits"] and "ไม่คิดกำลังหลังโก่ง" in _b67["limits"]
   and "ไม่ได้รับรองตามมาตรฐานใด" in _b67["limits"] and len(_b67["rows"]) >= 1)
_dy = _sec(_r67, "dynamic")
_tot = _r67["mass"]["body_kg"] + _d67["payload_kg"]
ok("แรงพลวัต: แรงเบรก = ความหน่วงที่กรอก × (กระบะ + น้ำหนักบรรทุก) · เข้าโค้งใช้ค่าอ้างอิง 0.5 g เมื่อไม่กรอก",
   abs(_rw(_dy, "dyn_brake")["value"] - 0.6 * _tot) < 1e-6 * _tot and abs(_rw(_dy, "dyn_corner")["value"] - 0.5 * _tot) < 1e-6 * _tot
   and abs(_rw(_dy, "dyn_head")["value"] - 0.6 * _d67["payload_kg"]) < 1e-6)
_rr = _rw(_dy, "dyn_roll")
ok("แรงพลวัต: มีข้อมูลรถ = บอกน้ำหนักถ่ายเพลาตอนเบรก และค่าที่รถแข็งเริ่มพลิกคว่ำ (ระยะล้อ ÷ 2 เท่าความสูงจุดศูนย์ถ่วง)",
   _rw(_dy, "dyn_axle") is not None and _rr is not None and 0.2 < _rr["ssf"] < 3.0
   and abs(_rr["value"] - 100 * (0.5 + 0.5 / (2 * _rr["ssf"]))) < 1e-6, str(_rr and round(_rr["ssf"], 3)))
ok("แรงพลวัต: ไม่มีข้อมูลรถ = บอกว่าต้องกรอก ไม่เดาค่า", any(n_["p"] == "vehicle.wheelbase" for n_ in _sec(_r0, "dynamic")["need"])
   and _rw(_sec(_r0, "dynamic"), "dyn_axle") is None)
_s67 = _sec(_r67, "subframe")
_as = _av.BOLT_AS * math.pi / 4 * 16 ** 2
ok("เฟรมล่าง: แรงเฉือนต่อจุดยึดตอนเบรกและความเค้นในสลักเกลียวตรงกับสูตร",
   abs(_rw(_s67, "sub_shear")["value"] - 0.6 * _tot / 6) < 1e-6 * _tot
   and abs(_rw(_s67, "sub_bolt_s")["value"] - 0.6 * _tot / 2 / (3 * 2) * 9.81 / _as) < 1e-6, str(round(_rw(_s67, "sub_bolt_s")["value"], 2)))
ok("เฟรมล่าง: ตารางแรงที่จุดยึดครบทุกจุด และบอกว่าไม่ใช่ผลตรวจสลักเกลียว",
   len(_s67["table"]["rows"]) == 3 and "ไม่ใช่ผลตรวจสลักเกลียว" in _rw(_s67, "sub_bolt_s")["note"])
ok("เฟรมล่าง: ยังไม่ได้กรอกเฟรมล่าง = บอกว่าต้องกรอกอะไร", any(n_["p"] == "lift.sub_sec" for n_ in _sec(_r0, "subframe")["need"]))
_p67 = _sec(_r67, "payload")
_t0 = _p67["table"]["rows"][0]
_num = lambda s_: float(str(s_).replace(",", "").replace("%", "").replace("°", "").strip())
ok("ของบรรทุกเคลื่อนตัว: ที่มุม 0° แรงกระบอกทุกกรณีเท่ากับแรงตอนเริ่มยกของผลวิเคราะห์หลัก",
   abs(_num(_t0[2]) - _lt67["force"]["start"]["thrust"]) <= 1.0 and _t0[2] == _t0[3] and _t0[1].startswith("100"), str(_t0))
_tl = _p67["table"]["rows"][-1]
_end = _lt67["end"]
ok("ของบรรทุกเคลื่อนตัว: ของที่เหลือตามมุมยกตรงกับมุมเริ่มไหล/ไหลหมด/ของติดค้างที่กรอก และแรงกระบอกเมื่อของไหลออกไม่มากกว่าของอยู่ครบ",
   abs(_num(_tl[1]) - 100 * _av.remain(_end, 25, 40, 0.2)) <= 0.51 and _num(_tl[3]) <= _num(_tl[2]) + 1.0, str(_tl))
_pt = _rw(_p67, "pay_tail")
_exp = max(_d67["payload_kg"] * max(0.0, math.sin(math.radians(q)) - math.tan(math.radians(25)) * math.cos(math.radians(q)))
           for q in [5.0 * i for i in range(int(_end / 5 + 1e-9) + 1)] + [_end])
ok("ของบรรทุกเคลื่อนตัว: แรงดันฝาท้ายเมื่อฝาไม่เปิด = น้ำหนักบรรทุก × (sin − tan มุมเริ่มไหล × cos) ที่มุมที่มากที่สุด",
   _pt is not None and abs(_pt["value"] - _exp) < 1e-6 * max(_exp, 1.0), str(_pt and round(_pt["value"], 1)))
ok("ของบรรทุกเคลื่อนตัว: มีข้อมูลรถ = บอกน้ำหนักลงเพลาหน้าเมื่อของไหลออกและเมื่อฝาท้ายไม่เปิด · ไม่ใช่การรับรองว่าเทได้",
   _rw(_p67, "pay_front_B") is not None and _rw(_p67, "pay_front_D") is not None and "ไม่ใช่การรับรองว่าเทได้ปลอดภัย" in _p67["limits"])
ok("ของบรรทุกเคลื่อนตัว: ระยะเยื้องตัวอย่างของโปรแกรมไม่ขึ้นเป็นคำเตือน (เตือนเฉพาะค่าที่ผู้ใช้กรอก)",
   not any("กองเยื้องข้าง" in w_ and "ตัวอย่างของโปรแกรม" in w_ for w_ in _sec(_r0, "payload")["warn"]))
_keep = lambda r_: (r_["status"], [(q.get("key"), q["status"]) for q in r_["rules"]], [(c_["key"], c_["status"]) for c_ in r_["cases"]])
_r67n = body.analyze({**copy.deepcopy(_d67), "adv": None}, detail=False, bounds=False)
ok("ผลตัดสินและแถวเกณฑ์ไม่เปลี่ยนเพราะวิเคราะห์เชิงลึก (เป็นข้อมูลและคำเตือนทั้งหมด)", _keep(_r67) == _keep(_r67n), _r67["status"])
ok("คำเตือนของวิเคราะห์เชิงลึกรวมไว้ที่เดียว และทุกข้อบอกหัวข้อ",
   all(w_["k"] in ("fatigue", "weld", "buckling", "subframe", "dynamic", "payload") and w_["t"] for w_ in _r67["adv"]["warn"])
   and len(_r67["adv"]["warn"]) == sum(len(q["warn"]) for q in _r67["adv"]["sections"]))
_h67 = _rp64.html(_r67, {})
ok("รายงานคำนวณ: มีหัวข้อวิเคราะห์เชิงลึกครบทุกหัวข้อ บอกว่าไม่รวมในผลตัดสิน",
   "วิเคราะห์เชิงลึก (ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน)" in _h67 and all(q["title"] in _h67 for q in _r67["adv"]["sections"]))
for _kd in ("flat", "trailer"):
    _dk = body.defaults(_kd)
    _dk["mesh"] = 100
    _rk = body.analyze(_dk, detail=False, bounds=False)
    ok(f"วิเคราะห์เชิงลึกกับงานชนิด {_kd}: ครบ 6 หัวข้อ ไม่มีหัวข้อล้ม หัวข้อของบรรทุกเคลื่อนตัวบอกว่าไม่มีการยกเท",
       len(_rk["adv"]["sections"]) == 6 and not any(q.get("error") for q in _rk["adv"]["sections"])
       and _rw(_sec(_rk, "payload"), "pay_none") is not None and _rw(_sec(_rk, "dynamic"), "dyn_brake") is not None)

# ---------------------------------------------------------------- รุ่น 2.68: แนะนำตำแหน่งติดตั้งชุดยก
print("\n[2.68] แนะนำตำแหน่งติดตั้งชุดยก")
from rrs_cae.fea import mountfit as _mf

_d68 = copy.deepcopy(_d64)
_d68["mesh"] = 100
_d68["lift"].pop("tilt_stop", None)
_d68["lift"].update({"cyl_y": [-200, 200], "bore": 100, "pressure": 160, "cyl_rod": 50, "cyl_min": 500, "cyl_stroke": 350})
_r68 = body.analyze(copy.deepcopy(_d68), detail=False, bounds=False)
_s68, _lt68 = _r68["spec"], _r68["lift_through"]
_o68 = _mf.clean_opts({"want": 45, "d_max": 320})
_cx68, _now68 = _mf._context(_s68, _r68, _o68)
_e68 = _mf.evaluate(_cx68, {k: _now68[k] for k in ("cx", "bx", "bd", "hx")}, _mf.FINE)
_ht68 = body.hoist_travel(_s68["lift"])
ok("ตัวประเมินตำแหน่ง: ระยะสลักตอนวางราบ มุมที่กระบอกสุดระยะชัก และแรงกระบอกตอนเริ่มยก ตรงกับการวิเคราะห์หลัก",
   abs(_e68["flat"] - _ht68["flat"]) < 0.01 and abs(_e68["tilt"] - _ht68["tilt"]) < 0.05
   and abs(_e68["start"] / _lt68["force"]["start"]["thrust"] - 1) < 1e-3, f"{_e68['flat']:.2f} {_e68['tilt']:.2f} {_e68['start']:.0f}")
ok("ตำแหน่งปัจจุบันยกไม่ถึงมุมที่ต้องการ: บอกเหตุว่ากระบอกสุดระยะชักก่อน", "reach" in _e68["fail"] and _e68["viol"] > 0, str(_e68["fail"]))
_m1 = _mf.run(copy.deepcopy(_d68), {"want": 45, "d_max": 320})
ok("ค่าตั้งต้น: บานพับตายตัว หูยกและจุดหมุนล่างขยับได้", _m1["fix"] == {"lug": False, "base": False, "hinge": True} and "บานพับท้าย" in _m1["fixed_txt"])
ok("ไม่มีตำแหน่งที่ผ่านทุกเงื่อนไข: ไม่เดาให้ บอกเหตุ และแสดงตำแหน่งที่ใกล้ใช้ได้ที่สุดพร้อมข้อที่ไม่ผ่าน (ไม่มีปุ่มเติม)",
   _m1["cands"] == [] and _m1.get("none") and _m1["near"] and _m1["near"]["fail_txt"] and "act" not in _m1["near"] and len(_m1["why"]) > 0,
   str(len(_m1["cands"])))
ok("ตำแหน่งปัจจุบันของแบบแสดงไว้เทียบ พร้อมข้อที่ไม่ผ่าน", _m1["now"] and _m1["now"]["pos"]["cyl_x"] == 800.0 and _m1["now"]["fail_txt"])
_m2 = _mf.run(copy.deepcopy(_d68), {"want": 45, "d_max": 320, "fix": {"hinge": False}})
_c2 = _m2["cands"]
ok("ปล่อยบานพับให้ขยับได้: ได้ตำแหน่งแนะนำ เรียงจากแรงกระบอกน้อยไปมาก ไม่เกิน 3 ตำแหน่ง",
   1 <= len(_c2) <= _mf.N_OUT and all(a["peak"] <= b["peak"] + 1e-6 for a, b in zip(_c2, _c2[1:])), str([round(c["peak"]) for c in _c2]))
ok("ทุกตำแหน่งที่แนะนำ: ผ่านทุกเงื่อนไข — กระบอกใส่ได้ตอนวางราบ ถึงมุมที่ต้องการ แรงไม่เกินแรงที่กระบอกดันได้ อยู่ในขอบเขต",
   all(not c["fail"] and c["spare"] >= -0.5 and c["tilt"] >= 45 - _mf.TILT_TOL and c["peak"] <= _m2["cyl"]["cap"]
       and c["pos"]["hinge_x"] - max(c["pos"]["cyl_x"], c["pos"]["base_x"]) >= _mf.GAP - 1e-6
       and max(c["pos"]["base_d"], c["pos"]["knee_d"], c["pos"]["rod_d"]) <= 320 + 1e-6 for c in _c2))
ok("ตำแหน่งที่แนะนำปัดเป็นขั้นของโปรแกรม และจุดที่ตายตัวไม่ถูกขยับ",
   all(abs(c["pos"][k] / _mf.ROUND - round(c["pos"][k] / _mf.ROUND)) < 1e-9 for c in _c2 for k in ("cyl_x", "base_x", "hinge_x"))
   and all(c["pos"]["base_d"] == 160.0 and c["pos"]["top_d"] == 40.0 for c in _c2))
ok("แรงกระบอกของตำแหน่งที่แนะนำต่ำกว่าตำแหน่งปัจจุบัน และบอกระยะที่ต้องขยับ",
   _c2[0]["peak_ratio"] < 1.0 and set(_c2[0]["move"]) == {"lug", "base", "base_d", "hinge"} and _c2[0]["move"]["hinge"] < 0, str(_c2[0].get("peak_ratio")))
# เติมตำแหน่งที่แนะนำลงแบบ แล้ววิเคราะห์จริง: ต้องได้ตัวเลขเดียวกัน
_d68b = copy.deepcopy(_d68)
for _k, _v in _c2[0]["act"].items():
    _o = _d68b
    _p = _k.split(".")
    for _q in _p[:-1]:
        _o = _o.setdefault(_q, {})
    _o[_p[-1]] = _v
_r68b = body.analyze(_d68b, detail=False, bounds=False)
_hs68 = _r68b["hoist_stroke"]
ok("เติมตำแหน่งที่แนะนำแล้ววิเคราะห์ใหม่: มุมยกสุด ระยะสลักตอนวางราบ และแรงกระบอก ตรงกับที่ตัวแนะนำบอก",
   abs(_hs68["tilt"] - _c2[0]["tilt"]) < 0.1 and _hs68["by"] == "stroke" and abs(_hs68["flat"] - _c2[0]["flat"]) < 0.5
   and abs(_r68b["lift_through"]["force"]["peak"]["thrust"] / _c2[0]["peak"] - 1) < 0.02,
   f"{_hs68['tilt']:.2f}/{_c2[0]['tilt']:.2f} {_r68b['lift_through']['force']['peak']['thrust']:.0f}/{_c2[0]['peak']:.0f}")
ok("ปุ่มเติมลงฟอร์ม: มีตำแหน่งหูยก บานพับ จุดหมุนล่าง สลักหัวเข่า สลักปลายก้าน และมุมยกที่ต้องการ",
   {"lift.cyl_x", "lift.hinge_x", "lift.mech.base_x", "lift.mech.base_d", "lift.mech.knee_x", "lift.mech.rod_d", "lift.tilt_want"} <= set(_c2[0]["act"]))
_m3 = _mf.run(copy.deepcopy(_d68), {"goal": "tilt", "d_max": 320})
ok("เน้นมุมยกสูงสุด: ไม่ต้องบอกมุมที่ต้องการ ได้มุมยกสุดมากกว่าตำแหน่งปัจจุบัน และแรงไม่เกินแรงที่กระบอกดันได้",
   _m3["cands"] and _m3["cands"][0]["tilt"] > _ht68["tilt"] + 1 and _m3["cands"][0]["peak"] <= _m3["cyl"]["cap"] and "lift.tilt_want" not in _m3["cands"][0]["act"],
   str(_m3["cands"] and round(_m3["cands"][0]["tilt"], 1)))
_m4 = _mf.run(copy.deepcopy(_d68), {"want": 45, "goal": "stroke", "d_max": 320, "fix": {"hinge": False}})
ok("เน้นใช้ระยะชักให้คุ้ม: เรียงจากสัดส่วนระยะชักที่ใช้มากไปน้อย",
   _m4["cands"] and all(a["used"] >= b["used"] - 1e-9 for a, b in zip(_m4["cands"], _m4["cands"][1:])) and 0 < _m4["cands"][0]["used"] <= 1.0 + 1e-6)
_m5 = _mf.run(copy.deepcopy(_d68), {"want": 45, "d_max": 320, "fix": {"hinge": False, "lug": True, "base": True}})
ok("ตายตัวหูยกและจุดหมุนล่าง ขยับเฉพาะบานพับ: หูยกและจุดหมุนล่างอยู่ที่เดิมทุกตำแหน่ง",
   all(c["pos"]["cyl_x"] == 800.0 and c["pos"]["base_x"] == 980.0 for c in _m5["cands"] + ([_m5["near"]] if _m5["near"] else [])) and (_m5["cands"] or _m5["near"]))
# ชุดยกจากคลังที่ยังไม่ได้กรอกตำแหน่งติดตั้ง
_d68k = copy.deepcopy(_d68)
_d68k["lift"]["kit"] = {**body.hoist_kit_of(_s68["lift"]), "name": "ชุดทดสอบ"}
_d68k["lift"]["mech"] = {}
try:
    _mf.run(copy.deepcopy(_d68k), {"want": 40})
    _er68 = ""
except ValueError as _e:
    _er68 = str(_e)
ok("ชุดยกจากคลังที่ยังไม่มีตำแหน่งติดตั้ง: ไม่รู้ระดับสลัก = บอกเป็นภาษาไทยว่าต้องกรอกอะไร", "ระดับของสลักหูยก" in _er68, _er68[:80])
_m6 = _mf.run(copy.deepcopy(_d68k), {"want": 40, "top_d": 40, "hinge_d": 150, "base_d_lo": 140, "base_d_hi": 200, "fix": {"hinge": False}})
ok("ชุดยกจากคลังที่ยังไม่มีตำแหน่งติดตั้ง: กรอกระดับสลักและช่วงระดับจุดหมุนล่างแล้วหาตำแหน่งให้ได้ตั้งแต่ศูนย์ (ไม่มีแถวตำแหน่งปัจจุบัน)",
   _m6["cands"] and _m6["now"] is None and _m6["kit"] == "ชุดทดสอบ" and all(140 - 1e-6 <= c["pos"]["base_d"] <= 200 + 1e-6 for c in _m6["cands"])
   and _m6["bounds"]["d_max"] > 0, str(len(_m6["cands"])))
# กระบอกดันตรง
_d68c = body.defaults("dump")
_d68c["mesh"] = 100
_d68c["lift"].update({"cyl_min": 700, "cyl_max": 1150, "bore": 90, "pressure": 160})
_m7 = _mf.run(copy.deepcopy(_d68c), {"want": 45, "top_d": 60, "hinge_d": 120, "base_d_lo": 300, "base_d_hi": 600, "d_max": 600})
ok("กระบอกดันตรง: ได้ตำแหน่งแนะนำ บอกมุมกระบอกและด้านของโคนกระบอก และเติมมุมกระบอกลงฟอร์มได้",
   _m7["type"] == "cyl" and _m7["cands"] and all(5 <= c["pos"]["cyl_angle"] <= 85 and c["pos"]["base_side"] in ("front", "rear")
                                                 and "lift.cyl_angle" in c["act"] and "lift.mech.base_x" not in c["act"] for c in _m7["cands"]),
   str(len(_m7["cands"])))
ok("กระบอกดันตรง: ระยะสลักตอนวางราบไม่สั้นกว่ากระบอกหดสุด และยืดถึงมุมที่ต้องการ",
   all(c["flat"] >= 700 - 0.5 and c["tilt"] >= 45 - _mf.TILT_TOL for c in _m7["cands"]))
for _bad, _txt in (({"goal": "x"}, "สิ่งที่เน้น"), ({"want": 200}, "มุมยกที่ต้องการ"), ({"x_lo": 900, "x_hi": 100}, "ขอบเขตติดตั้ง"), ({"d_max": "abc"}, "ต้องเป็นตัวเลข")):
    try:
        _mf.run(copy.deepcopy(_d68), _bad)
        _er68 = ""
    except ValueError as _e:
        _er68 = str(_e)
    ok(f"ตัวเลือกไม่ถูกต้อง {_bad}: แจ้งเป็นภาษาไทย", _txt in _er68, _er68[:80])
_d68n = copy.deepcopy(_d68)
for _k in ("cyl_min", "cyl_stroke", "cyl_max"):
    _d68n["lift"].pop(_k, None)
try:
    _mf.run(_d68n, {"want": 45})
    _er68 = ""
except ValueError as _e:
    _er68 = str(_e)
ok("ยังไม่ได้กรอกความยาวกระบอก: ไม่เดาค่า บอกว่าต้องกรอกอะไร", "ความยาวกระบอกหดสุดและยืดสุด" in _er68, _er68[:80])
try:
    _mf.run(body.defaults("flat"), {"want": 45})
    _er68 = ""
except ValueError as _e:
    _er68 = str(_e)
ok("งานที่ไม่ใช่กระบะดั้มพ์: บอกว่าใช้ไม่ได้", "กระบะดั้มพ์" in _er68, _er68[:60])
ok("ผลของตัวแนะนำ: แปลงเป็น JSON ได้ บอกข้อจำกัดว่าไม่ได้ตรวจการชนและเป็นข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน",
   len(_json.dumps(_m2)) > 100 and "ยังไม่ได้ตรวจการชน" in _m2["limits"] and "ไม่ใช่ผลตัดสิน" in _m2["limits"] and "ค่าของโปรแกรมเอง" in _m2["limits"])
ok("ตัวแนะนำไม่แก้แบบที่ส่งเข้ามา", _d68["lift"]["cyl_x"] == 800 and _d68["lift"]["mech"]["base_x"] == 980)

print("\n[2.70] ตรวจทั้งระบบ: ข้อที่แก้")
from rrs_cae.fea import mountfit as _mf70, sheet as _sh70, report as _rp70, pack as _pk70, tomeasure as _tm70, assist as _as70
from rrs_cae import fea_docs as _fd70

# --- กระบอกสั้นเกิน
_d70 = copy.deepcopy(_d64)
_d70["mesh"] = 100
_d70["lift"].pop("tilt_stop", None)
_d70["lift"].update({"cyl_y": [-200, 200], "bore": 100, "pressure": 160, "cyl_rod": 50, "cyl_min": 500, "cyl_stroke": 350})
_hs70 = body.hoist_stroke(body.normalize(copy.deepcopy(_d70))["lift"])
_d70s = copy.deepcopy(_d70)
_d70s["lift"].update({"cyl_min": 300, "cyl_stroke": 150})
_hs70s = body.hoist_stroke(body.normalize(copy.deepcopy(_d70s))["lift"])
ok("กระบอกที่ยืดสุดยังสั้นกว่าระยะสลักตอนวางราบ: บอกว่าสั้นเกินและขาดกี่ มม. (ไม่คิดเหมือนใส่ได้)",
   _hs70s["limit"] == "short" and _hs70s["short"] is True and _hs70s["flat"] > 450 + 1 and not _hs70.get("short") and _hs70.get("limit") != "short",
   f"{_hs70s.get('short')} {_hs70s.get('flat')}")
ok("กระบอกสั้นเกิน: คำตัดสินของระยะชักบอกเป็นภาษาไทย", "สั้น" in str(_hs70s.get("verdict")), str(_hs70s.get("verdict"))[:90])

# --- แรงตลอดช่วงยก: หยุดเมื่อคานงัดเหลือน้อย
_d70g = copy.deepcopy(_d70)
_d70g["lift"].update({"cyl_min": 500, "cyl_stroke": 700})
_r70g = body.analyze(copy.deepcopy(_d70g), detail=False, bounds=False)
_f70g = _r70g["lift_through"]["force"]
ok("แรงตลอดช่วงยก: กระบอกยาวกว่าที่ชุดแขนใช้ — หยุดไล่มุมเมื่อคานงัดเหลือน้อยกว่าเกณฑ์ของโปรแกรม และบอกในคำเตือน",
   _f70g.get("sing") is not None and any(w_["k"] == "sing" and "เกณฑ์ของโปรแกรมเอง" in w_["t"] for w_ in _r70g["lift_through"]["warn"])
   and _f70g["peak"]["thrust"] < 40 * _f70g["start"]["thrust"], f"{_f70g.get('sing')} {_f70g['peak']['thrust']:.0f}/{_f70g['start']['thrust']:.0f}")
ok("เกณฑ์คานงัด 20 % เป็นค่าคงที่ของโปรแกรม", abs(body.HOIST_SING - 0.20) < 1e-12 and abs(body.GRID_SNAP - 1.5) < 1e-12)

# --- Mesh นอกช่วง
_d70m = body.defaults("flat")
_d70m["mesh"] = 500
_r70m = body.analyze(_d70m, detail=False, bounds=False)
ok("Mesh 500: ปรับเป็น 200 และบอกในผลว่ากรอกนอกช่วง (ไม่เปลี่ยนเงียบ)",
   abs(_r70m["spec"]["mesh"] - 200) < 1e-9 and "500" in str(_r70m.get("mesh_clamp_note")) and "20–200" in str(_r70m.get("mesh_clamp_note")),
   str(_r70m.get("mesh_clamp_note"))[:80])
_r70n = body.analyze({**body.defaults("flat"), "mesh": 100}, detail=False, bounds=False)
ok("Mesh ในช่วง: ไม่มีหมายเหตุปรับค่า", not _r70n.get("mesh_clamp_note") and "mesh_asked" not in _r70n["spec"])
for _bad in (0, -3, 5000):
    try:
        body.normalize({**body.defaults("flat"), "mesh": _bad})
        _e70 = ""
    except ValueError as _e:
        _e70 = str(_e)
    ok(f"Mesh {_bad}: ข้อความผิดพลาดภาษาไทย", "Mesh" in _e70, _e70[:70])

# --- กระบอกดันตรง: ลูกสูบ × ความดัน
_d70c = body.defaults("dump")
_d70c["mesh"] = 100
_d70c["lift"].update({"cyl_cap_kg": None, "bore": 90, "pressure": 160})
_r70c = body.analyze(copy.deepcopy(_d70c), detail=False, bounds=False)
_q70c = [q for q in _r70c["rules"] if str(q.get("key")).startswith("cyl_")]
ok("กระบอกดันตรงที่กรอกลูกสูบและความดัน (ไม่กรอกแรงยก): มีแถวตรวจแรงกระบอกเทียบลูกสูบ × ความดัน",
   _q70c and all("Ø90" in str(q) and "160" in str(q) and q["status"] in ("pass", "marginal", "fail") for q in _q70c), str([(q["key"], q["status"]) for q in _q70c]))
_d70c2 = copy.deepcopy(_d70c)
_d70c2["lift"].update({"bore": 40, "pressure": 100})
_r70c2 = body.analyze(_d70c2, detail=False, bounds=False)
ok("กระบอกดันตรงลูกสูบเล็กเกิน: แถวแรงกระบอกไม่ผ่าน และผลรวมไม่ผ่าน",
   any(str(q.get("key")).startswith("cyl_") and q["status"] == "fail" for q in _r70c2["rules"]) and _r70c2["status"] == "fail")

# --- สรุปภาษาคน: คำเตือนของชุดยกต้องไม่เงียบ
_a70c = {q_["key"]: q_ for q_ in _as70.answers(_r70c)}
_r70w = copy.deepcopy(_r70c)
_r70w["hoist_check"] = [{"k": "strength", "t": "สลัก: 300 MPa เกินค่าที่ยอมให้ 200 MPa"}, {"k": "clash", "t": "ทับกัน 1 คู่"}, {"k": "strength", "t": "แขน"}]
_a70w = {q_["key"]: q_ for q_ in _as70.answers(_r70w)}
ok("สรุปภาษาคน: ไม่มีคำเตือนของชุดยก = ตอบตามแถวเกณฑ์เหมือนเดิม · มีคำเตือน (กำลังชิ้นส่วน/การชน) = ก้ำกึ่ง บอกเรื่องครั้งเดียวต่อชนิด",
   not _r70c.get("hoist_check") and _a70c["lift"]["status"] == "pass" and "คำเตือน" not in _a70c["lift"]["a"]
   and _a70w["lift"]["status"] == "marginal" and "คำเตือนของชุดยก" in _a70w["lift"]["a"]
   and _a70w["lift"]["detail"].count("ชิ้นส่วนชุดยกรับแรงเกินค่าที่ยอมให้") == 1 and "ทับกัน" in _a70w["lift"]["detail"]
   and _r70w["status"] == _r70c["status"], str(_a70w["lift"])[:160])

# --- ค่าความปลอดภัยปัดลง
ok("ค่าความปลอดภัยแสดงแบบปัดลง: 1.496 → 1.49 (ไม่ขึ้น 1.50 ข้างเกณฑ์ ≥ 1.5)",
   body.sf_txt(1.496) == "1.49" and body.sf_txt(1.5) == "1.50" and body.sf_txt(1.4999999) == "1.49" and body.sf_txt(2) == "2.00",
   f"{body.sf_txt(1.496)} {body.sf_txt(1.5)}")

# --- ตัวแนะนำตำแหน่ง
_m70 = _mf70.run(copy.deepcopy(_d70), {"want": 45, "d_max": 320, "fix": {"hinge": False}})
_c70 = _m70["cands"]
ok("ตัวแนะนำ: มุมยกสุดเป็นค่าที่กระบอกสุดระยะชักจริง ไม่เกินมุมที่ต้องการ + ค่าเผื่อของโปรแกรม และไม่ถึงมุมที่จุดศูนย์ถ่วงอยู่เหนือบานพับ",
   _c70 and all(45 - _mf70.TILT_TOL <= c["tilt"] <= 45 + _mf70.OVER_DEG + 1e-6 and c["tilt"] <= c["over_deg"] - _mf70.CG_MARGIN + 1e-6 and "over" not in c["fail"]
                for c in _c70), str([(round(c["tilt"], 1), round(c["over_deg"], 1)) for c in _c70]))
ok("ตัวแนะนำ: ตำแหน่งที่ติดคำเตือนใกล้ขีดชุดแขนอยู่หลังตำแหน่งที่ไม่ติด",
   [bool(c.get("near_len")) for c in _c70] == sorted(bool(c.get("near_len")) for c in _c70), str([bool(c.get("near_len")) for c in _c70]))
_m70t = _mf70.run(copy.deepcopy(_d70), {"goal": "tilt", "d_max": 320, "fix": {"hinge": False}})
ok("ตัวแนะนำ เน้นมุมยกสูงสุด: ไม่แนะนำเกินเพดานมุมของโปรแกรม",
   _m70t["cands"] and all(c["tilt"] <= _mf70.TILT_CAP + 1e-6 for c in _m70t["cands"]), str([round(c["tilt"], 1) for c in _m70t["cands"]]))
_d70k = copy.deepcopy(_d70)
_d70k["lift"]["cyl_cap_kg"] = 100.0
_m70k = _mf70.run(_d70k, {"want": 45, "d_max": 320, "fix": {"hinge": False}})
ok("ตัวแนะนำ ชุดยกแบบกรรไกร: แรงยกแนวดิ่งเกินช่องแรงยกของชุดยก = ไม่แนะนำ บอกเหตุ",
   _m70k["cands"] == [] and _m70k.get("none") and any(w_["k"] == "rate" and w_["n"] > 0 for w_ in _m70k["why"]), str([w_["k"] for w_ in _m70k["why"]]))
ok("ตัวแนะนำ: ค่าเผื่อใหม่บอกว่าเป็นค่าของโปรแกรมเอง", "ค่าของโปรแกรม" in _m70["limits"] and f"{_mf70.OVER_DEG:g}" in str(_m70["limits"]) + str(_m70.get("notes")))

# --- เอกสารพิมพ์
_r70 = body.analyze(copy.deepcopy(_d70), detail=False, bounds=False)
_r70["program_version"] = "9.99"
_h70 = _rp70.html(_r70, {"report_no": "RRS-FEA-0099-R1", "name": "แบบทดสอบ <b>"})
_th70 = _re.findall(r"<thead>(.*?)</thead>", _h70, _re.S)
ok("รายงาน: หัวตารางอยู่ใน thead (ซ้ำทุกหน้า) และไม่มีแถวข้อมูลหลุดเข้าไป", len(_th70) >= 5 and all("<td" not in t for t in _th70), str(len(_th70)))
ok("รายงาน: ท้ายหน้ามีเลขรายงาน ชื่อแบบ และเลขหน้า · บอกรุ่นโปรแกรมที่คำนวณ",
   "@bottom-right" in _h70 and "counter(pages)" in _h70 and "RRS-FEA-0099-R1" in _h70.split("@bottom-left")[1][:200]
   and "data-pv" in _h70 and "9.99" in _h70.split("data-pv")[1][:200])
ok("รายงาน: ชื่อแบบที่มีอักขระพิเศษไม่หลุดเป็นแท็กในส่วนท้ายหน้า", "<b>" not in _h70.split("@bottom-left")[1][:200] and "แบบทดสอบ <b></p>" not in _h70)
ok("ตัวจัดหน้ากลาง: หน้าที่ไม่มีตารางไม่พัง และไม่ใส่รุ่นเมื่อไม่ได้ส่งรุ่น",
   "data-pv" not in _sh70.finish("<html><head><style></style></head><body><p>x</p></body></html>", "A")
   and "<thead>" in _sh70.finish("<html><head><style></style></head><body><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table></body></html>", "A"))
_p70 = _pk70.html(_r70, {"report_no": "RRS-FEA-0099-R1", "name": "แบบทดสอบ", "measures": [{"no": "M-1", "date": "2026-12-01", "status": "fail", "n": 5, "n_fail": 2}]}, None)
_p70b = _pk70.html(_r70, {"report_no": "RRS-FEA-0099-R1", "name": "แบบทดสอบ"}, None)
ok("เอกสารส่งผลิต: มีผลวัดจริงที่มีจุดนอกเกณฑ์ = แถบเตือนให้ผู้รับรองทบทวน · ไม่มีผลวัด = ไม่มีแถบเตือนนี้",
   'data-meas' in _p70 and "band meas warn" in _p70 and "M-1" in _p70 and "band meas warn" not in _p70b, str(_p70.count("data-meas")))

# --- ค่าที่ต้องวัดจริง
_t70 = _tm70.build({**_r70c, "example": True})
_rows70 = [q for g in _t70["groups"] for q in g["rows"]] if "groups" in _t70 else _t70["rows"]
_by70 = {q.get("p"): q for q in _rows70 if q.get("p")}
ok("ค่าที่ต้องวัดจริง: กระบอกดันตรงมีแถวมุมกระบอก และชื่อแถวเป็นภาษาไทย (ไม่มีชื่อช่องดิบ)",
   "lift.cyl_angle" in _by70 and not any(_re.match(r"^(adv|lift|vehicle|tow) · ", str(q.get("what"))) for q in _rows70),
   str([q.get("what") for q in _rows70 if _re.match(r"^[a-z_]+ · ", str(q.get("what")))][:3]))
ok("ค่าที่ต้องวัดจริง: แบบที่ยังเป็นค่าตัวอย่าง ตำแหน่งชุดยกขึ้นเป็นค่าตัวอย่าง ไม่ใช่กรอกแล้ว",
   _by70["lift.hinge_x"]["src"] == "assumed" and _by70["lift.cyl_x"]["src"] == "assumed", str(_by70["lift.hinge_x"].get("src")))
ok("ค่าที่ต้องวัดจริง: มีแถวค่าหน้างานของวิเคราะห์เชิงลึก", any(str(q.get("p")).startswith("adv.") for q in _rows70),
   str(sorted(str(q.get("p")) for q in _rows70 if str(q.get("p")).startswith("adv."))[:4]))

# --- เทียบฉบับ: ไม่พิมพ์ก้อนข้อมูลดิบ
ok("เทียบฉบับ: ก้อนค่าตำแหน่งสลักแสดงเป็นข้อความ ไม่ใช่รูปข้อมูลดิบ",
   "{" not in _fd70._show({"base_x": 980, "base_d": 160}) and "980" in _fd70._show({"base_x": 980, "base_d": 160}) and _fd70._show({}) == "—",
   _fd70._show({"base_x": 980, "base_d": 160}))
ok("ชื่อช่องของวิเคราะห์เชิงลึกมีชื่อกลุ่มภาษาไทย", _fd70.label("adv.cross_weld").startswith("วิเคราะห์เชิงลึก"), _fd70.label("adv.cross_weld"))

# --- วิเคราะห์เชิงลึก พื้นเรียบ
_d70f = body.defaults("flat")
_d70f["mesh"] = 100
_d70f["adv"] = {"sub_bolt_n": 2, "sub_bolt_d": 12}
_r70f = body.analyze(_d70f, detail=False, bounds=False)
_rw70 = {q.get("key"): q for sc in _r70f["adv"]["sections"] for q in sc.get("rows", []) if q.get("key")}
_n70 = len([q for q in next(c for c in _r70f["cases"] if c["key"] == "road")["reactions"] if q.get("n")]) if any(c["key"] == "road" for c in _r70f["cases"]) else 0
ok("วิเคราะห์เชิงลึก พื้นเรียบไม่มีฝาข้าง: แถวเข้าโค้งไม่พูดถึงฝาข้าง", "ฝาข้าง (ขอบบน)" not in _rw70["dyn_side"]["what"] and "ไม่มีฝาข้าง" in _rw70["dyn_side"]["note"],
   _rw70["dyn_side"]["what"][:60])
ok("วิเคราะห์เชิงลึก พื้นเรียบ: แรงต่อสลักเกลียวนับสองข้างของแต่ละตำแหน่ง (ตรงกับชื่อช่อง ต่อจุดยึด ต่อข้าง)",
   "sub_bolt_s" in _rw70 and "× 2 ข้าง" in str([q["note"] for sc in _r70f["adv"]["sections"] for q in sc.get("rows", [])]), str(_rw70.get("sub_bolt_s", {}).get("value")))

# ---------------------------------------------------------------- รุ่น 2.71: เบรก/เข้าโค้งในโมเดล · การโก่งด้านข้างของคาน · การโก่งของแผ่นทั้งแผง
#                                                                  ความล้าของรอยเชื่อม · จำลองการไหลของวัสดุ · ช่วงคานยาว
print("\n[2.71] เบรก/เข้าโค้งในโมเดล · การโก่ง · ความล้าของรอยเชื่อม · จำลองการไหล")
from rrs_cae.fea import advanced as _ad71, flow as _fl71, tipping as _tp71, tomeasure as _tm71   # noqa: E402
from rrs_cae.fea.solver import solve as _solve71                                                # noqa: E402
from rrs_cae import fea_docs as _fd71                                                           # noqa: E402

_r71 = {}
for _kd in ("flat", "trailer", "dump"):
    _d71 = body.defaults(_kd)
    _d71["mesh"] = 100
    _r71[_kd] = body.analyze(_d71, detail=False, bounds=False)
    _c71 = {c_["key"]: c_ for c_ in _r71[_kd]["cases"]}
    ok(f"2.71 {_kd}: มีกรณีเบรกและเข้าโค้งในโมเดล เป็นข้อมูล ไม่รวมในผลตัดสิน",
       all(k_ in _c71 and _c71[k_].get("advisory") and _c71[k_]["status"] == "info" for k_ in ("brake", "corner"))
       and _r71[_kd]["min_sf"]["case"] not in ("brake", "corner") and _r71[_kd]["worst"]["case"] not in ("brake", "corner"),
       str([(k_, c_["status"]) for k_, c_ in _c71.items()]))
    ok(f"2.71 {_kd}: กรณีเบรก/เข้าโค้งสมดุล (แรงไม่สมดุลน้อยมาก) และการเคลื่อนตัวอยู่ในระดับเดียวกับกรณีอื่น",
       all(_c71[k_]["unbalance"] <= 2 * max(c_["unbalance"] for k2_, c_ in _c71.items() if k2_ not in ("brake", "corner")) + 1e-6
           and 0 < _c71[k_]["max_disp"] < 500 for k_ in ("brake", "corner")),
       str([(k_, _c71[k_]["unbalance"], _c71[k_]["max_disp"]) for k_ in ("brake", "corner")]))
    _m71, _mt71 = body.build(_d71)
    _s71 = _solve71(_m71)
    _R71 = {k_: np.array([np.asarray(v_)[:3] for v_ in _s71[k_]["reactions"].values()]) for k_ in ("brake", "corner")}
    _W71 = float(_R71["brake"][:, 2].sum())
    if _kd == "trailer":
        _bg71 = float(_ad71.BRAKE_G)
        ok("2.71 หางลาก เบรก: หัวลากรับแรงตามยาว = ความหน่วง × น้ำหนักรวม (แรงเฉื่อยของทุกชิ้นถูกใส่ครบ)",
           abs(abs(float(_R71["brake"][:, 0].sum())) - _bg71 * _W71) < 0.01 * _W71 and _mt71["grip"]["mode"] == "tow",
           str([round(float(_R71["brake"][:, 0].sum())), round(_W71)]))
        ok("2.71 หางลาก เข้าโค้ง: แรงด้านข้างที่หัวลากน้อยกว่าแรงเฉื่อยรวม (ล้อรับส่วนใหญ่ตามตำแหน่งจุดศูนย์ถ่วง)",
           abs(float(_R71["corner"][:, 1].sum())) < float(_ad71.CORNER_G) * _W71, str(round(float(_R71["corner"][:, 1].sum()))))
    else:
        ok(f"2.71 {_kd}: แรงเฉื่อยแนวนอนสมดุลกับแรงที่จุดรับแรง — ไม่มีแรงแนวนอนเหลือที่จุดรองรับ",
           all(float(np.abs(_R71[k_][:, :2]).sum()) < 1e-3 * _W71 and float(np.abs(np.asarray(_s71[k_]["applied"])[:2]).sum()) < 1e-3 * _W71 for k_ in ("brake", "corner"))
           and _mt71["grip"]["mode"] == ("hinge" if _kd == "dump" else "mounts"), str(_mt71["grip"]["mode"]))
    _dy71 = {q_["key"]: q_ for q_ in _sec(_r71[_kd], "dynamic")["rows"]}
    ok(f"2.71 {_kd}: หัวข้อแรงพลวัตมีแถวความเค้นของโครงตอนเบรกและเข้าโค้งจากโมเดล เทียบกรณีอยู่นิ่ง",
       all(k_ in _dy71 and "MPa" in _dy71[k_]["v"] and "% ของเกณฑ์" in _dy71[k_]["v"] and "ไม่รวมในผลตัดสิน" in _dy71[k_]["note"] for k_ in ("dyn_fe_brake", "dyn_fe_corner")),
       str({k_: _dy71.get(k_, {}).get("v") for k_ in ("dyn_fe_brake", "dyn_fe_corner")}))

# --- กรณีเบรก/เข้าโค้งสร้างไม่ได้: ผลวิเคราะห์หลักต้องไม่ล้ม
_ew71 = body.ecc_weights
try:
    def _boom71(*a_, **k_):
        raise RuntimeError("ทดสอบ")
    body.ecc_weights = _boom71
    _d71x = body.defaults("flat")
    _d71x["mesh"] = 120
    _r71x = body.analyze(_d71x, detail=False, bounds=False)
finally:
    body.ecc_weights = _ew71
_dy71x = {q_["key"]: q_ for q_ in _sec(_r71x, "dynamic")["rows"]}
ok("2.71 กรณีเบรก/เข้าโค้งสร้างไม่ได้: ผลวิเคราะห์หลักยังได้ครบ ไม่มีกรณีค้างครึ่ง ๆ และหัวข้อแรงพลวัตบอกเหตุ",
   _r71x["status"] in ("pass", "marginal", "fail") and not any(c_["key"] in ("brake", "corner") for c_ in _r71x["cases"])
   and "dyn_fe_error" in _dy71x and "ทดสอบ" in _dy71x["dyn_fe_error"]["note"] and "dyn_fe_brake" not in _dy71x, str(sorted(_dy71x)))

# --- ตัวคูณแรงกดเมื่อแรงลัพธ์เยื้องศูนย์ (ไม่มีแรงดึง)
_c71e, _w71e = np.linspace(5.0, 995.0, 100), np.full(100, 10.0)
for _de in (0.0, 100.0, -150.0, 300.0, -400.0):
    _f71 = body.ecc_weights(_c71e, _w71e, 0.0, 1000.0, _de)
    _cg71 = float((_f71 * _w71e * _c71e).sum() / (_f71 * _w71e).sum())
    ok(f"2.71 แรงกดเยื้องศูนย์ {_de:g} มม.: ผลรวมเท่าเดิม ไม่มีค่าติดลบ จุดศูนย์กลางแรงเลื่อนตามที่กำหนด",
       abs(float((_f71 * _w71e).sum()) - float(_w71e.sum())) < 1e-6 and float(_f71.min()) >= 0.0 and abs(_cg71 - (500.0 + _de)) < 4.0
       and (float(_f71.min()) > 0.0) == (abs(_de) <= 1000.0 / 6 + 1e-9), str(round(_cg71, 2)))

# --- สูตรโมเมนต์วิกฤตของการโก่งด้านข้าง และความเค้นเริ่มโก่งของแผ่น
_E71, _nu71 = 200000.0, 0.3
_G71 = _E71 / (2 * (1 + _nu71))
_bx71, _ib71 = sx.box(100, 50, 3), sx.ibeam(200, 100, 5.5, 8)
near("2.71 โมเมนต์วิกฤตของกล่อง (ไม่มีการต้านการบิดงอ) = (π/L)·√(E·Iz·G·J)", _tp71.ltb_mcr(_bx71, 2000.0, _E71, _nu71)["mcr"],
     math.pi / 2000.0 * math.sqrt(_E71 * _bx71.Iz * _G71 * _bx71.J), 0.01)
near("2.71 ค่าคงที่การบิดงอของไอบีม = Iz·(h − tf)²/4", _tp71.warping(_ib71), _ib71.Iz * (200 - 8) ** 2 / 4, 1.0)
near("2.71 โมเมนต์วิกฤตของไอบีม = (π/L)·√(E·Iz·G·J)·√(1 + π²·E·Cw/(G·J·L²))", _tp71.ltb_mcr(_ib71, 3000.0, _E71, _nu71)["mcr"],
     math.pi / 3000.0 * math.sqrt(_E71 * _ib71.Iz * _G71 * _ib71.J) * math.sqrt(1 + math.pi ** 2 * _E71 * _tp71.warping(_ib71) / (_G71 * _ib71.J * 3000.0 ** 2)), 0.01)
ok("2.71 โมเมนต์วิกฤต: ช่วงไม่ยึดยาวขึ้น ค่าลดลง · กล่องไม่มีค่าคงที่การบิดงอ",
   _tp71.ltb_mcr(_ib71, 1500.0, _E71, _nu71)["mcr"] > 2 * _tp71.ltb_mcr(_ib71, 3000.0, _E71, _nu71)["mcr"] and _tp71.warping(_bx71) == 0
   and _tp71.ltb_mcr(_bx71, 2000.0, _E71, _nu71)["cw"] == 0)
_pc71 = _tp71.plate_cr(500.0, 500.0, 3.0, _E71, _nu71)
_D71 = math.pi ** 2 * _E71 / (12 * (1 - _nu71 ** 2)) * (3.0 / 500.0) ** 2
near("2.71 แผ่นสี่เหลี่ยมจัตุรัส ขอบบานพับ: เริ่มโก่งจากแรงอัดที่ k = 4", _pc71["s1"], 4 * _D71, 0.01)
near("2.71 แผ่นสี่เหลี่ยมจัตุรัส ขอบบานพับ: เริ่มโก่งจากแรงเฉือนที่ k = 9.34", _pc71["tau"], 9.34 * _D71, 0.01)
_pc71b = _tp71.plate_cr(1500.0, 500.0, 3.0, _E71, _nu71)
ok("2.71 แผ่นยาว 3 เท่าของกว้าง: อัดตามยาวยังเริ่มโก่งที่ k = 4 (โก่งเป็น 3 ลอน) · อัดตามขวางโก่งเป็นลอนเดียว k = (1/3 + 3)² เทียบด้านยาว",
   abs(_pc71b["s1"] - 4 * _D71) < 0.01 * 4 * _D71 and abs(_pc71b["s2"] - (1 / 3 + 3) ** 2 / 9 * _D71) < 0.01 * _D71 and _pc71b["tau"] < _pc71["tau"], str(_pc71b))

# --- ผลการโก่งด้านข้างและการโก่งของแผ่นจากโมเดล
_lt71 = _r71["flat"]["ltb"]
ok("2.71 พื้นเรียบ: มีผลการโก่งด้านข้างของคานยาว (อัตราส่วน = โมเมนต์วิกฤต ÷ โมเมนต์ดัดสูงสุดในช่วงที่ไม่มีการยึด)",
   len(_lt71["rows"]) >= 1 and all(abs(q_["n"] - q_["mcr"] / q_["m"]) < 1e-6 * q_["n"] and q_["L"] > 0 and q_["n"] > 0 for q_ in _lt71["rows"])
   and _lt71["rows"] == sorted(_lt71["rows"], key=lambda q_: q_["n"]) and any(q_["group"] == "rail" for q_ in _lt71["rows"]), str(_lt71["rows"][:1]))
_bk71 = {q_["key"]: q_ for q_ in _sec(_r71["flat"], "buckling")["rows"]}
ok("2.71 พื้นเรียบ: หัวข้อการโก่งเดาะมีแถวการโก่งด้านข้างของคาน บอกเกณฑ์ 3 เท่าว่าเป็นของโปรแกรมเอง",
   "ltb_rail" in _bk71 and "เกณฑ์ของโปรแกรมเอง" in _bk71["ltb_rail"]["note"] and "ไม่รวมในผลตัดสิน" in _bk71["ltb_rail"]["note"]
   and (_bk71["ltb_rail"]["lvl"] == "warn") == (_lt71["rows"][0]["n"] < _ad71.LT_SF), _bk71.get("ltb_rail", {}).get("v", ""))
_sc71 = _ad71._sec("buckling", "ทดสอบ", "", "")
_ad71._ltb_rows(_sc71, {"ltb": {"rows": [{**_lt71["rows"][0], "n": 2.0}], "tied": 0, "segments": 1}})
ok("2.71 การโก่งด้านข้าง: โมเมนต์วิกฤตต่ำกว่า 3 เท่าของโมเมนต์ใช้งาน = คำเตือน (ไม่ใช่แถวตัดสิน)",
   _sc71["rows"][0]["lvl"] == "warn" and len(_sc71["warn"]) == 1 and "เกณฑ์ของโปรแกรมเอง" in _sc71["warn"][0], str(_sc71["warn"]))
_sc71b = _ad71._sec("buckling", "ทดสอบ", "", "")
_ad71._ltb_rows(_sc71b, {"ltb": {"rows": [], "tied": 5, "segments": 0}})
_ad71._panel_rows(_sc71b, {"panel": {"error": "ทดสอบ"}})
ok("2.71 การโก่ง: ไม่มีช่วงคานที่ต้องตรวจก็บอกไว้ · ส่วนที่คำนวณไม่ได้บอกเหตุผล ไม่ทำให้หัวข้อล้ม",
   [q_["key"] for q_ in _sc71b["rows"]] == ["ltb_none", "panel_error"] and not _sc71b["warn"], str([q_["key"] for q_ in _sc71b["rows"]]))
for _kd in ("flat", "dump"):
    _pn71 = _r71[_kd]["panel"]["rows"]
    ok(f"2.71 {_kd}: การโก่งของแผ่นทั้งแผง — รวมผล = อัด/ค่าเริ่มโก่ง สองทิศ + (เฉือน/ค่าเริ่มโก่ง)²",
       len(_pn71) >= 1 and all(abs(q_["u"] - (max(0.0, -q_["s1"]) / q_["cr1"] + max(0.0, -q_["s2"]) / q_["cr2"] + (q_["tau"] / q_["crt"]) ** 2)) < 0.01 * max(q_["u"], 0.01)
                               and q_["count"] >= q_["over"] >= 0 and q_["a"] > 0 and q_["b"] > 0 for q_ in _pn71), str([(q_["group"], round(q_["u"], 3)) for q_ in _pn71]))
    _pk71 = {q_["key"]: q_ for q_ in _sec(_r71[_kd], "buckling")["rows"] if str(q_["key"]).startswith("panel_")}
    ok(f"2.71 {_kd}: แถวการโก่งของแผ่นเป็นคำเตือนเฉพาะช่องที่ใช้เกิน 100 % และมีคำเตือนตรงกัน",
       all((_pk71["panel_" + q_["group"]]["lvl"] == "warn") == (q_["u"] > 1.0) for q_ in _pn71)
       and sum(1 for w_ in _sec(_r71[_kd], "buckling")["warn"] if "ทั้งแผง" in w_ or "ช่อง " in w_) >= sum(1 for q_ in _pn71 if q_["u"] > 1.0),
       str({k_: v_["lvl"] for k_, v_ in _pk71.items()}))
ok("2.71 ดั้มพ์ตัวอย่าง: แผ่นพื้น ฝาข้าง และหน้าโปรมีผลการโก่งของแผ่น", {q_["group"] for q_ in _r71["dump"]["panel"]["rows"]} >= {"floor", "side", "front"},
   str([q_["group"] for q_ in _r71["dump"]["panel"]["rows"]]))

# --- ความล้าของรอยเชื่อม
_ks71 = {"kind": "dump", "mesh": 100,
         "lift": {"type": "scissor", "cyl_sec": None, "cyl_x": 800, "cyl_y": [-220, 220], "hinge_x": 2250, "cyl_cap_kg": 3000,
                  "mech": {"top_d": 40, "hinge_d": 150, "base_x": 980, "base_d": 160, "knee_x": 200, "knee_d": 150, "rod_x": 380, "rod_d": 42},
                  "parts": {"lug_weld": 600, "hinge_weld": 300, "base_weld": 500}},
         "vehicle": {"wheelbase": 3270, "body_x0": 1300, "kerb_front": 1300, "kerb_rear": 1000},
         "adv": {"lug_leg": 6, "hinge_leg": 6, "base_leg": 6, "cross_weld": 200, "cross_leg": 4}}
_rk71 = body.analyze(_ks71, detail=False, bounds=False)
_wl71 = {q_["key"]: q_ for q_ in _sec(_rk71, "weld")["rows"]}
_fc71 = float(_rk71["lift_through"]["factor"]) if "lift_through" in _rk71 else 0.0
ok("2.71 ความล้าของรอยเชื่อม: มีแถวของรอยเชื่อมทุกจุดที่กรอกขารอยเชื่อม และบอกว่าไม่ใช่การตรวจรอยเชื่อมตามมาตรฐาน",
   all(k_ in _wl71 and "ไม่ใช่การตรวจรอยเชื่อมตามมาตรฐาน" in _wl71[k_]["note"] and "ไม่ได้รับรองตามมาตรฐาน" in _wl71[k_]["note"]
       for k_ in ("fat_weld_lug", "fat_weld_hinge", "fat_weld_base", "fat_weld_cross")), str(sorted(_wl71)))
ok("2.71 ความล้าของรอยเชื่อมหูยก: ช่วงความเค้นต่อรอบยกเท = ความเค้นสูงสุดตลอดช่วงยก ÷ ตัวคูณตอนยก",
   _fc71 >= 1.0 and abs(_wl71["fat_weld_lug"]["ds"] * _fc71 - _wl71["weld_lug"]["value"]) < 1e-6 * _wl71["weld_lug"]["value"],
   str([_wl71["fat_weld_lug"].get("ds"), _wl71["weld_lug"]["value"], _fc71]))
ok("2.71 ความล้าของรอยเชื่อม: ช่วงความเค้นต่ำกว่าขีดจำกัดความล้า = ไม่จำกัดรอบ เป็นข้อมูล ไม่มีคำเตือน",
   all(_wl71[k_]["life"] is None and _wl71[k_]["lvl"] == "info" and _wl71[k_]["ds"] < _ad71.FAT_CAFL * _ad71.FAT_WELD for k_ in _wl71 if k_.startswith("fat_weld_"))
   and not any("ความล้าของรอยเชื่อม" in w_ for w_ in _sec(_rk71, "weld")["warn"]), str({k_: _wl71[k_].get("ds") for k_ in _wl71 if k_.startswith("fat_weld_")}))
_rk71b = body.analyze({**_ks71, "adv": {**_ks71["adv"], "lug_leg": 1.2, "trips_day": 100, "years": 20}}, detail=False, bounds=False)
_wl71b = {q_["key"]: q_ for q_ in _sec(_rk71b, "weld")["rows"]}
_nq71 = 100 * 300 * 20
near("2.71 ความล้าของรอยเชื่อม: จำนวนรอบที่รับได้ตามเส้น S–N ของชั้นรายละเอียด 36 MPa (ความชัน 3)", _wl71b["fat_weld_lug"]["life"],
     2.0e6 * (_ad71.FAT_WELD / _wl71b["fat_weld_lug"]["ds"]) ** 3, 0.5)
ok("2.71 ความล้าของรอยเชื่อม: รอยเชื่อมเล็ก รับรอบได้น้อยกว่าที่ต้องการ = คำเตือน (แถวเป็นคำเตือน ไม่ใช่แถวตัดสิน)",
   _wl71b["fat_weld_lug"]["life"] < _nq71 and _wl71b["fat_weld_lug"]["lvl"] == "warn" and any("ความล้าของรอยเชื่อมหูยก" in w_ for w_ in _sec(_rk71b, "weld")["warn"])
   and _rk71b["status"] == _rk71["status"], str([_wl71b["fat_weld_lug"]["v"], _wl71b["fat_weld_lug"]["life"]]))
_rk71c = body.analyze({**_ks71, "adv": {**_ks71["adv"], "lug_leg": 1.2, "trips_day": 100, "years": 20, "fat_weld": 80}}, detail=False, bounds=False)
_wl71c = {q_["key"]: q_ for q_ in _sec(_rk71c, "weld")["rows"]}
ok("2.71 ความล้าของรอยเชื่อม: กรอกชั้นรายละเอียดเอง ผลใช้ค่าที่กรอกและบอกว่าเป็นค่าที่กรอก",
   "ค่าที่กรอก" in _wl71c["fat_weld_lug"]["note"] and "80 MPa" in _wl71c["fat_weld_lug"]["note"]
   and (_wl71c["fat_weld_lug"]["life"] is None or _wl71c["fat_weld_lug"]["life"] > 5 * _wl71b["fat_weld_lug"]["life"]), _wl71c["fat_weld_lug"]["v"])
ok("2.71 ความล้าของรอยเชื่อม: ไม่กรอกขารอยเชื่อม = ไม่มีแถวความล้าของรอยเชื่อม (ไม่เดาขนาดรอยเชื่อมให้)",
   not any(str(q_["key"]).startswith("fat_weld_") for q_ in _sec(_r71["dump"], "weld")["rows"]))

# --- ตัวจำลองการไหล
_f71a = _fl71.simulate(2400, 400, 0, 2400, 30, 45, 20, 10.0, 40, [i_ * 5.0 for i_ in range(10)])
ok("2.71 จำลองการไหล: มวลคงที่ (ที่เหลือ + ที่ไหลออก = ตอนเริ่ม) และของที่เหลือไม่เพิ่มขึ้นตามมุมยก",
   _f71a["mass_err"] < 1e-9 and len(_f71a["rows"]) == 10 and abs(_f71a["rows"][0]["remain"] - 1.0) < 1e-9
   and all(b_["remain"] <= a_["remain"] + 1e-9 for a_, b_ in zip(_f71a["rows"], _f71a["rows"][1:])), str([round(q_["remain"], 3) for q_ in _f71a["rows"]]))
ok("2.71 จำลองการไหล: มุมยกสุดสูงกว่ามุมเสียดทานพอสมควร วัสดุไหลหมดหลังมุมเสียดทาน ก่อนถึงมุมยกสุด",
   _f71a["t_empty"] is not None and 30.0 < _f71a["deg_empty"] < 45.0 and _f71a["end"]["remain"] < 0.01, str(_f71a["deg_empty"]))
_f71s, _f71q = _fl71.simulate(2400, 400, 0, 2400, 30, 45, 200, 10.0), _fl71.simulate(2400, 400, 0, 2400, 30, 45, 5, 10.0)
ok("2.71 จำลองการไหล: ยกช้ามาก ไหลหมดใกล้มุมเสียดทาน (กึ่งสถิต) · ยกเร็ว ไหลหมดช้ากว่าในแง่มุมยก",
   30.0 < _f71s["deg_empty"] < 34.0 and _f71s["deg_empty"] < _f71a["deg_empty"] and (_f71q["deg_empty"] is None or _f71q["deg_empty"] >= _f71a["deg_empty"]),
   str([_f71s["deg_empty"], _f71a["deg_empty"], _f71q["deg_empty"]]))
_f71b = _fl71.simulate(2400, 400, 0, 2400, 40, 30, 20, 60.0)
_an71 = 1 - 400 / (2 * 2400 * math.tan(math.radians(40 - 30)))
ok("2.71 จำลองการไหล: มุมยกสุดต่ำกว่ามุมเสียดทาน เหลือค้างเป็นลิ่มที่ผิวทำมุมเท่ามุมเสียดทานกับแนวราบ (มุมกองตามธรรมชาติ)",
   abs(_f71b["hold"]["remain"] - _an71) < 0.06 and _f71b["t_empty"] is None and _f71b["hold"]["remain"] <= _f71b["end"]["remain"] + 1e-9,
   str([round(_f71b["hold"]["remain"], 4), round(_an71, 4)]))
_f71c = _fl71.simulate(2400, 400, 0, 2400, 30, 10, 20, 60.0)
ok("2.71 จำลองการไหล: มุมยกน้อย ลิ่มที่ทรุดออกตรงกับคำตอบกึ่งสถิต",
   abs(_f71c["hold"]["remain"] - (1 - 400 / (2 * 2400 * math.tan(math.radians(20))))) < 0.03, str(round(_f71c["hold"]["remain"], 4)))
_f71d = _fl71.simulate(2400, 300, 0, 1000, 40, 20, 20, 30.0)
ok("2.71 จำลองการไหล: กองอยู่ครึ่งหน้า มุมยกต่ำกว่ามุมเสียดทาน — กองทรุดแต่ไม่มีวัสดุออกจากกระบะ",
   abs(_f71d["hold"]["remain"] - 1.0) < 1e-9 and _f71d["hold"]["x"] > 500.0 and _f71d["mass_err"] < 1e-9, str([_f71d["hold"]["remain"], _f71d["hold"]["x"]]))
_f71e = _fl71.simulate(2400, 400, 0, 2400, 40, 30, 20, 60.0, 80)
ok("2.71 จำลองการไหล: ผลไม่ขึ้นกับความละเอียดของตาราง (40 กับ 80 ช่อง ต่างกันไม่เกิน 3 จุดร้อยละ)",
   abs(_f71e["hold"]["remain"] - _f71b["hold"]["remain"]) < 0.03 and abs(_f71e["end"]["remain"] - _f71b["end"]["remain"]) < 0.03,
   str([_f71e["hold"]["remain"], _f71b["hold"]["remain"]]))
_bad71 = 0
for _a71 in ((0, 400, 0, 2400, 30, 45, 20), (2400, 400, 500, 500, 30, 45, 20), (2400, 400, 0, 2400, 30, 45, 0), (2400, 400, 0, 2400, 0, 45, 20)):
    try:
        _fl71.simulate(*_a71)
    except ValueError:
        _bad71 += 1
ok("2.71 จำลองการไหล: ค่าที่ใช้จำลองไม่ครบหรือไม่ถูกต้อง บอกเป็นข้อผิดพลาด ไม่คำนวณต่อ", _bad71 == 4, str(_bad71))

# --- หัวข้อ 7 ในผลวิเคราะห์
_a71 = _r71["dump"]["adv"]
_fs71 = _sec(_r71["dump"], "flow")
_fk71 = {q_["key"]: q_ for q_ in _fs71["rows"]}
ok("2.71 ดั้มพ์: วิเคราะห์เชิงลึกมี 7 หัวข้อ หัวข้อ 7 คือจำลองการไหล ไม่มีหัวข้อล้ม · งานชนิดอื่นไม่มีหัวข้อนี้",
   [q_["k"] for q_ in _a71["sections"]] == ["fatigue", "weld", "buckling", "subframe", "dynamic", "payload", "flow"] and not any(q_.get("error") for q_ in _a71["sections"])
   and all(len(_r71[k_]["adv"]["sections"]) == 6 for k_ in ("flat", "trailer")) and len(_json.dumps(_a71)) > 500, str([q_["k"] for q_ in _a71["sections"]]))
ok("2.71 จำลองการไหล ดั้มพ์ตัวอย่าง: มีตารางทุก 5° ถึงมุมยกสุด บอกว่ามุมเสียดทานและเวลายกเป็นตัวอย่าง ไม่ขึ้นคำเตือนเอง",
   len(_fs71["table"]["rows"]) == len(_sec(_r71["dump"], "payload")["table"]["rows"]) and "ตัวอย่างของโปรแกรม" in _fs71["intro"] and not _fs71["warn"]
   and {n_["p"] for n_ in _fs71["need"]} >= {"adv.flow_start", "adv.lift_s"} and "flow_end" in _fk71 and _fs71["sim"]["mass_err"] < 1e-9,
   str([n_["p"] for n_ in _fs71["need"]]))
ok("2.71 จำลองการไหล: ข้อจำกัดบอกว่าไม่ใช่การจำลองแบบเม็ดต่อเม็ด ไม่รวมในผลตัดสิน และไม่ใช่การรับรองว่าเทได้หมด",
   all(t_ in _fs71["limits"] for t_ in ("ไม่ใช่การจำลองแบบเม็ดต่อเม็ด", "ไม่รวมในผลตัดสิน", "ไม่ใช่การรับรองว่าเทได้หมด", "ฝาท้ายเปิดอิสระ"))
   and "หัวข้อ 7" in _sec(_r71["dump"], "payload")["limits"])
_fk71k = {q_["key"]: q_ for q_ in _sec(_rk71, "flow")["rows"]}
_ft71 = _sec(_rk71, "flow")["table"]["rows"]
_pt71 = _sec(_rk71, "payload")["table"]["rows"]
ok("2.71 จำลองการไหล มีชุดยกและข้อมูลรถ: มีแถวแรงกระบอกสูงสุดและน้ำหนักลงเพลาหน้าต่ำสุด · ที่ 0° เท่ากรณีของอยู่ครบ",
   "flow_thrust" in _fk71k and "flow_front" in _fk71k and _ft71[0][5] == _pt71[0][2] and _ft71[0][6] == _pt71[0][4] and _ft71[0][2].startswith("100"),
   str([_ft71[0], _pt71[0]]))
ok("2.71 จำลองการไหล: แรงกระบอกสูงสุดระหว่างวัสดุไหลไม่เกินกรณีของอยู่ครบ (ผลวิเคราะห์หลักใช้กรณีของอยู่ครบ)",
   _fk71k["flow_thrust"]["value"] <= max(float(r_[2].replace(",", "")) for r_ in _pt71) + 1.0, str(_fk71k["flow_thrust"]["v"]))
_rk71d = body.analyze({**_ks71, "adv": {**_ks71["adv"], "flow_start": 50, "flow_end": 60, "lift_s": 12, "stick_pct": 10}}, detail=False, bounds=False)
_fs71d = _sec(_rk71d, "flow")
_fk71d = {q_["key"]: q_ for q_ in _fs71d["rows"]}
ok("2.71 จำลองการไหล: มุมเสียดทานที่กรอกสูงกว่ามุมยกสุด = วัสดุค้าง เป็นคำเตือน · ของติดค้างที่กรอกนับเป็นส่วนที่ไม่ไหล",
   "flow_left" in _fk71d and _fk71d["flow_left"]["lvl"] == "warn" and _fk71d["flow_left"]["value"] > 0.10 + 0.05 and any("จำลองการไหล" in w_ for w_ in _fs71d["warn"])
   and _fs71d["sim"]["lift_s"] == 12 and not any(n_["p"] in ("adv.flow_start", "adv.lift_s") for n_ in _fs71d["need"]) and _rk71d["status"] == _rk71["status"],
   str([_fk71d.get("flow_left", {}).get("v"), _fs71d["warn"]]))
_e71 = ""
try:
    body.analyze({"kind": "dump", "mesh": 100, "adv": {"lift_s": 1}}, detail=False, bounds=False)
except ValueError as ex_:
    _e71 = str(ex_)
ok("2.71 ช่องเวลายก: ค่านอกช่วง 2–300 วินาที บอกเป็นภาษาไทย", "เวลายก" in _e71 and "2–300" in _e71, _e71)
_h71 = _rp64.html(_rk71, {})
ok("2.71 รายงานคำนวณ: มีหัวข้อ 7 จำลองการไหล แถวความล้าของรอยเชื่อม และแถวจากโมเดลของหัวข้อการโก่ง/แรงพลวัต",
   _fs71["title"] in _h71 and "ความล้าของรอยเชื่อม" in _h71 and "การโก่งด้านข้างของ" in _h71 and "ทั้งแผง" in _h71 and "โมเดลไฟไนต์เอลิเมนต์" in _h71)

# --- ช่วงคานยาว: เว้นว่าง = ตลอดความยาวพื้น
_n71 = body.normalize({"kind": "flat", "L": 3000, "rails": {"x0": "", "x1": ""}})
ok("2.71 ช่วงคานยาว: ช่องว่าง (ข้อความเปล่า) = ไม่กำหนด — คานยาวตลอดความยาวพื้น ไม่ทำให้คำนวณล้ม",
   "x0" not in _n71["rails"] and "x1" not in _n71["rails"] and body.normalize({"kind": "flat"})["rails"].get("x1") is not None, str(_n71["rails"]))
_d71r = body.defaults("flat")
_d71r["mesh"] = 120
_d71r["rails"] = {**_d71r["rails"], "x0": None, "x1": ""}
_r71r = body.analyze(_d71r, detail=False, bounds=False)
ok("2.71 พื้นเรียบ: เว้นช่วงคานยาวว่าง วิเคราะห์ได้ และคานยาวยาวกว่าแบบตัวอย่างที่สั้นกว่าพื้น", _r71r["status"] in ("pass", "marginal", "fail")
   and "x1" not in _r71r["spec"]["rails"], str(_r71r["spec"]["rails"]))
_e71r = ""
try:
    body.normalize({**body.defaults("flat"), "rails": {**body.defaults("flat")["rails"], "x0": 2000, "x1": 500}})
except ValueError as ex_:
    _e71r = str(ex_)
ok("2.71 ช่วงคานยาว: จุดเริ่มอยู่หลังจุดสิ้นสุด บอกข้อผิดพลาดเป็นภาษาไทย", "คานยาว" in _e71r, _e71r)

# --- ช่องกรอกใหม่: ชื่อช่องและรายการค่าที่ต้องวัดจริง
ok("2.71 ชื่อช่องใหม่ของวิเคราะห์เชิงลึกมีชื่อกลุ่มภาษาไทย",
   all(_fd71.label(p_).startswith("วิเคราะห์เชิงลึก") for p_ in ("adv.lift_s", "adv.fat_weld")), _fd71.label("adv.lift_s"))
_tm71r = _tm71.build({**_r71["dump"], "example": True})
_tr71 = [q_ for g_ in _tm71r["groups"] for q_ in g_["rows"]] if "groups" in _tm71r else _tm71r["rows"]
ok("2.71 ค่าที่ต้องวัดจริง ดั้มพ์: มีแถวจับเวลายกกระบะ", any(str(q_.get("p")) == "adv.lift_s" for q_ in _tr71),
   str(sorted(str(q_.get("p")) for q_ in _tr71 if str(q_.get("p")).startswith("adv."))))


# ---------------------------------------------------------------- รุ่น 2.73
print("\n[2.73] คานคู่ซ้าย–ขวาเป็นภาพสะท้อนกัน · ยกเลิกงานคำนวณ")
from rrs_cae.fea import cancel as _cn73                # noqa: E402
from rrs_cae.fea import calculix as _cx73              # noqa: E402
from rrs_cae.fea import elements as _el73              # noqa: E402

# --- หน้าตัดกลับด้าน (@m)
_a73, _am73 = sx.parse("angle 50x50x5"), sx.parse("angle 50x50x5@m")
ok("2.73 หน้าตัดกลับด้าน (@m): พื้นที่ Iy Iz เท่าเดิม · Iyz กลับเครื่องหมาย · ชิ้นย้ายไปอีกข้าง · ชื่อบอกว่ากลับด้าน",
   abs(_am73.A - _a73.A) < 1e-9 and abs(_am73.Iy - _a73.Iy) < 1e-6 and abs(_am73.Iz - _a73.Iz) < 1e-6
   and abs(_am73.Iyz + _a73.Iyz) < 1e-6 and abs(_a73.Iyz) > 1.0
   and max(abs(q_ - r_) for q_, r_ in zip(sorted(p_[2] for p_ in _a73.parts), sorted((-p_[2] for p_ in _am73.parts)))) < 1e-9
   and max(abs(p_[2]) for p_ in _a73.parts) > 1.0
   and "กลับด้าน" in _am73.name and bool(_am73.dims.get("mirror")), _am73.name)
_b73 = sx.parse("box 100x50x3@m")
ok("2.73 หน้าตัดสมมาตรซ้าย–ขวา (กล่อง) ใส่ @m แล้วไม่เปลี่ยน ชื่อไม่ติดคำว่ากลับด้าน",
   _b73.name == sx.parse("box 100x50x3").name and not _b73.dims.get("mirror") and sx.symmetric(_b73, "y") and sx.symmetric(_b73, "z")
   and not sx.symmetric(_a73, "y"), _b73.name)
ok("2.73 @m ใช้ร่วมกับ @90 และ @180 ได้ทุกลำดับ",
   sx._orient("angle 50x50x5@180@m@90") == ("angle 50x50x5", True, True, True)
   and sx._orient("angle 50x50x5@m") == ("angle 50x50x5", False, False, True)
   and abs(sx.parse("channel 100x50x3@m@180").Iyz - sx.parse("channel 100x50x3@180@m").Iyz) < 1e-6
   and abs(sx.parse("angle 50x50x5@m@180").Iyz - _a73.Iyz) < 1e-6, str(sx._orient("angle 50x50x5@180@m@90")))
_mm73 = sx.mirrored(sx.mirrored(_a73))
ok("2.73 กลับด้านสองครั้ง = หน้าตัดเดิม (ชื่อกลับเป็นชื่อเดิมด้วย)", abs(_mm73.Iyz - _a73.Iyz) < 1e-9 and not _mm73.dims.get("mirror") and _mm73.name == _a73.name
   and max(abs(q_[2] - r_[2]) for q_, r_ in zip(_mm73.parts, _a73.parts)) < 1e-9, _mm73.name)
_wt73 = sx.with_t("channel 100x50x3@m", 4)
ok("2.73 เปลี่ยนความหนา (ผู้ช่วย) คงการกลับด้านไว้", "@m" in _wt73 and bool(sx.parse(_wt73).dims.get("mirror"))
   and abs(sx.parse(_wt73).t - 4) < 1e-9, _wt73)
_ds73 = sx.describe("angle 50x50x5@m")
ok("2.73 คำอธิบายหน้าตัดบอกว่ากลับด้าน และแผงเลือกหน้าตัดอ่านค่ากลับได้",
   "กลับด้าน" in _ds73["label"] and _ds73["pieces"][0]["mir"] is True and sx.describe("angle 50x50x5")["pieces"][0]["mir"] is False
   and "mirror" not in _ds73["pieces"][0]["dims"], _ds73["label"])
ok("2.73 กรอกหน้าตัดแบบรายการ: mirror = True เท่ากับพิมพ์ @m",
   abs(sx.parse({"kind": "angle", "h": 50, "b": 50, "t": 5, "mirror": True}).Iyz - _am73.Iyz) < 1e-9)
_ap73 = sx.as_pair(_a73, True, False)
ok("2.73 หน้าตัดของชิ้นคู่ (โมเดลกลับให้เอง): ชื่อคงเดิม รายการเหล็กไม่แตกเป็นสองรายการ",
   _ap73.name == _a73.name and abs(_ap73.Iyz + _a73.Iyz) < 1e-6 and sx.as_pair(_b73, True, True) is _b73, _ap73.name)


def _pairs73(spec):
    """(จำนวนคู่ซ้าย–ขวา · คู่ที่หน้าตัดไม่เป็นภาพสะท้อนกัน · ชิ้นข้างขวาที่ไม่มีคู่ · ชิ้นที่โมเดลกลับด้านให้ · เอวหันเข้าใน)

    เทียบตำแหน่งชิ้นสี่เหลี่ยมของหน้าตัดในพิกัดรวม — ไม่ขึ้นกับแกนของคานหรือทิศที่โมเดลไล่สร้าง"""
    m_, meta_ = body.build(spec)
    X_ = m_.coords
    mir_ = np.array([1.0, -1.0, 1.0])
    ks_ = [k for k, b_ in enumerate(m_.beams) if not b_.rigid and b_.sec.parts]
    e1_ = np.array([X_[m_.beams[k].n1] + np.asarray(m_.beams[k].off, float) for k in ks_])
    e2_ = np.array([X_[m_.beams[k].n2] + np.asarray(m_.beams[k].off, float) for k in ks_])

    def rects(k):
        b_ = m_.beams[k]
        o_ = np.asarray(b_.off, float)
        p1, p2 = X_[b_.n1] + o_, X_[b_.n2] + o_
        r_, _l = _el73.beam_axes(p1, p2, b_.up)
        return np.array([np.concatenate([(p1 + p2) / 2 + cy * r_[1] + cz * r_[2], np.abs(w / 2 * r_[1]) + np.abs(d / 2 * r_[2])])
                         for w, d, cy, cz in b_.sec.parts]), r_
    n = bad = lone = inward = 0
    for i_, k in enumerate(ks_):
        if e1_[i_][1] + e2_[i_][1] <= 1.0:
            continue
        t1, t2 = e1_[i_] * mir_, e2_[i_] * mir_
        d_ = np.minimum(np.maximum(np.abs(e1_ - t1).max(1), np.abs(e2_ - t2).max(1)), np.maximum(np.abs(e1_ - t2).max(1), np.abs(e2_ - t1).max(1)))
        j_ = int(d_.argmin())
        if d_[j_] > 0.05:
            lone += 1
            continue
        n += 1
        ra, r_ = rects(k)
        rb = rects(ks_[j_])[0] * np.array([1.0, -1.0, 1.0, 1.0, 1.0, 1.0])
        if len(ra) != len(rb) or max(np.abs(rb - q_).max(1).min() for q_ in ra) > 0.05:
            bad += 1
        b_ = m_.beams[k]
        if b_.sec.kind in ("channel", "c", "angle") and b_.group in ("edge", "rail", "post", "top", "drawbar"):
            lat = [(cy * r_[1][1] + cz * r_[2][1], abs(w * r_[1][1]) + abs(d * r_[2][1])) for w, d, cy, cz in b_.sec.parts]
            if max(abs(q_[0]) for q_ in lat) > 1e-6 and min(lat, key=lambda q_: q_[1])[0] < 0:      # ชิ้นที่บางสุดทางขวาง = เอว/ขาตั้ง
                inward += 1
    return n, bad, lone, int(meta_.get("mirrored") or 0), inward


for _k73 in ("dump", "flat", "trailer"):
    _p73 = _pairs73({"kind": _k73, "mesh": 120})
    ok(f"2.73 {_k73}: ชิ้นซ้าย–ขวาทุกคู่วางหน้าตัดเป็นภาพสะท้อนกัน ไม่มีชิ้นไร้คู่ · เอวของรางและฉากหันออกนอกทั้งสองข้าง",
       _p73[0] > 50 and _p73[1] == 0 and _p73[2] == 0 and _p73[3] > 0 and _p73[4] == 0,
       f"คู่ {_p73[0]} · ไม่สะท้อน {_p73[1]} · ไร้คู่ {_p73[2]} · โมเดลกลับด้านให้ {_p73[3]} ชิ้น · เอวเข้าใน {_p73[4]}")
_pm73 = _pairs73({"kind": "flat", "mesh": 120, "rails": {"sec": "angle 102x92x2@m"}})
ok("2.73 พื้นเรียบ คานยาวฉากใส่ @m: ยังสะท้อนกันทุกคู่ แต่ขาตั้งของคานยาวหันเข้าในทั้งสองข้าง",
   _pm73[1] == 0 and _pm73[2] == 0 and _pm73[4] > 0, f"ไม่สะท้อน {_pm73[1]} · เอวเข้าใน {_pm73[4]}")
_keep73 = body._face_out
body._face_out = lambda m_, l_: 0                       # โมเดลแบบรุ่น 2.72: ทุกชิ้นหันตามที่พิมพ์
try:
    _po73 = _pairs73({"kind": "flat", "mesh": 120})
    _do75 = body.analyze({"kind": "dump", "mesh": 150}, detail=False, bounds=False)
    _fo73 = body.build({"kind": "flat"})[0]
    _so73 = solver.solve(_fo73)["road"]
    body.ATTACH_LINE = False                            # โมเดลแบบรุ่น 2.73: ศูนย์ถ่วงอยู่ตรงแนวที่กรอก ไม่คิดศูนย์เฉือน
    try:
        _do73 = body.analyze({"kind": "dump", "mesh": 150}, detail=False, bounds=False)
    finally:
        body.ATTACH_LINE = True
finally:
    body._face_out = _keep73
# รุ่น 2.75: ชิ้นใต้พื้นแบบราง/ฉากวางแนวเอว/ขาตั้งตรงแนวที่กรอก — เมื่อไม่กลับด้าน ชิ้นซ้ายกับขวาเลื่อนไปทางเดียวกัน
# แนวศูนย์ถ่วงจึงไม่สมมาตร ข้อทดสอบนับเป็น "ชิ้นไร้คู่" (เดิมนับเป็นคู่ที่หน้าตัดไม่สะท้อนกัน)
ok("2.73 ข้อทดสอบจับได้จริง: ปิดการกลับด้าน (แบบรุ่น 2.72) แล้วพบคู่ที่ไม่สะท้อนกันหรือชิ้นไร้คู่", _po73[1] + _po73[2] > 20 and _po73[3] == 0,
   f"ไม่สะท้อน {_po73[1]} · ไร้คู่ {_po73[2]}")
_cv73 = lambda o_: {(c_["key"], k_["part"], k_["key"]): k_["value"] for c_ in o_["cases"] for k_ in c_["checks"]}      # noqa: E731
body.ATTACH_LINE = False
try:
    _dn73 = body.analyze({"kind": "dump", "mesh": 150}, detail=False, bounds=False)
finally:
    body.ATTACH_LINE = True
_va73, _vb73 = _cv73(_dn73), _cv73(_do73)
ok("2.73 กระบะดั้มพ์ตั้งต้น (กล่อง + รางขอบ — Iyz = 0) เมื่อศูนย์ถ่วงอยู่ตรงแนวที่กรอก (โมเดลแบบรุ่น 2.73): ผลตรวจทุกข้อเท่ากับตอนไม่กลับด้าน",
   set(_va73) == set(_vb73) and len(_va73) > 30
   and all(abs(_va73[q_] - _vb73[q_]) <= 1e-6 * max(1.0, abs(_vb73[q_])) for q_ in _va73) and _dn73["status"] == _do73["status"],
   f"ข้อ {len(_va73)} · ต่างสูงสุด {max([abs(_va73[q_] - _vb73[q_]) for q_ in _va73 if q_ in _vb73] or [0.0]):.2e}")
_dn73 = body.analyze({"kind": "dump", "mesh": 150}, detail=False, bounds=False)
_vc75, _vd75 = _cv73(_dn73), _cv73(_do75)
_df75 = max([abs(_vc75[q_] - _vd75[q_]) / max(1e-9, abs(_vc75[q_])) for q_ in _vc75 if q_ in _vd75] or [0.0])
ok("2.75 รางขอบวางแนวเอวตรงขอบพื้น: ทิศหันของรางมีผลต่อผลแล้ว (หันเอวออกนอกทั้งสองข้าง ต่างจากหันทางเดียวกัน) — เดิมหน้าตัดที่ Iyz = 0 หันทางไหนผลก็เท่ากัน",
   _df75 > 0.01, f"ข้อตรวจที่ต่างมากสุด {_df75 * 100:.0f} %")
ok("2.73 ผลบอกข้อสมมุติเรื่องทิศหันของหน้าตัด และวิธีกลับ (@m)",
   any(a_.get("k") == "facing" and "@m" in a_["t"] and "สะท้อน" in a_["t"] for a_ in _dn73["assumptions"]))


def _lr73(m_, r_):
    """ส่วนต่างสูงสุดของการแอ่น (uz) ระหว่างจุดคู่ซ้าย–ขวา (มม.)"""
    X_ = m_.coords
    u_ = np.asarray(r_["u"], float).reshape(-1, 6)
    pos = {(round(float(q_[0]), 1), round(float(q_[1]), 1), round(float(q_[2]), 1)): i for i, q_ in enumerate(X_)}
    pr = [(i, pos.get((round(float(q_[0]), 1), round(float(-q_[1]), 1), round(float(q_[2]), 1)))) for i, q_ in enumerate(X_) if q_[1] > 1]
    pr = [(a_, b_) for a_, b_ in pr if b_ is not None]
    return max(abs(u_[a_, 2] - u_[b_, 2]) for a_, b_ in pr), len(pr)


_fn73 = body.build({"kind": "flat"})[0]
_lf73 = _lr73(_fn73, solver.solve(_fn73)["road"])
_lo73 = _lr73(_fo73, _so73)
ok("2.73 พื้นเรียบ (คานยาวเหล็กฉาก) น้ำหนักสมมาตร: แอ่นซ้าย–ขวาเท่ากัน (รุ่น 2.72 ต่างกัน 0.027 มม.)",
   _lf73[1] > 200 and _lf73[0] < 1e-3 and _lo73[0] > 0.01, f"จุดคู่ {_lf73[1]} · ใหม่ {_lf73[0]:.7f} · แบบเดิม {_lo73[0]:.4f} มม.")
_tn73 = body.build({"kind": "trailer"})[0]
_lt73 = _lr73(_tn73, solver.solve(_tn73)["uniform"])
ok("2.73 หางลาก (คานแม่ประกอบ ชิ้นประกบข้าง) น้ำหนักแผ่สม่ำเสมอ: แอ่นซ้าย–ขวาเท่ากัน (รุ่น 2.72 ต่างกัน 0.8 มม.)",
   _lt73[1] > 200 and _lt73[0] < 1e-3, f"จุดคู่ {_lt73[1]} · {_lt73[0]:.7f} มม.")

# --- ส่งออก CalculiX: หน้าตัดที่กลับด้านเป็นคนละชุดคานกับตัวที่ไม่กลับ (ชื่อหน้าตัดเดียวกัน)
_ib73 = _re.findall(r"\*ELEMENT, TYPE=B3\w+, ELSET=(\w+)", _cx73.to_inp(_fn73, "road", "s73"))
_io73 = _re.findall(r"\*ELEMENT, TYPE=B3\w+, ELSET=(\w+)", _cx73.to_inp(_fo73, "road", "s73"))
ok("2.73 ส่งออก CalculiX: คานที่กลับด้านแยกเป็นชุดคานของตัวเอง (ชุดคานมากกว่าตอนไม่กลับ)", len(_ib73) > len(_io73) > 0,
   f"{len(_io73)} → {len(_ib73)} ชุด")

# --- ยกเลิกงานคำนวณ: จุดพักในตัวแก้และตัววิเคราะห์
ok("2.73 ยกเลิก: ไม่ได้เฝ้างาน = ไม่มีผล (เรียกตรงจากโปรแกรมอื่นทำงานตามปกติ)", _cn73.check() is None)
_n73 = {"n": 0}


def _ask73():
    _n73["n"] += 1
    return _n73["n"] > 3


_cn73.watch(_ask73)
_e73 = ""
try:
    body.analyze({"kind": "trailer", "mesh": 150}, detail=False, bounds=False)
    _e73 = "จบโดยไม่ถูกยกเลิก"
except _cn73.Cancelled:
    _e73 = "cancelled"
except Exception as ex_:                                 # noqa: BLE001
    _e73 = f"ข้อผิดพลาดอื่น: {ex_}"
finally:
    _cn73.watch(None)
ok("2.73 ยกเลิก: สั่งหยุดกลางงานวิเคราะห์ งานหยุดที่จุดพักถัดไป (ไม่ถูกจับเป็นข้อผิดพลาดของแบบ)",
   _e73 == "cancelled" and _n73["n"] >= 4 and not issubclass(_cn73.Cancelled, Exception), f"{_e73} · ถามไป {_n73['n']} ครั้ง")
_cn73.watch(lambda: True)
_e73 = ""
try:
    solver.solve(_tn73)
except _cn73.Cancelled:
    _e73 = "cancelled"
finally:
    _cn73.watch(None)
ok("2.73 ยกเลิก: ตัวแก้สมการหยุดที่จุดพักแรก", _e73 == "cancelled")
_ok73 = body.analyze({"kind": "trailer", "mesh": 150}, detail=False, bounds=False)
ok("2.73 ยกเลิก: เลิกเฝ้าแล้วงานถัดไปคำนวณได้ตามปกติ", _ok73["status"] in ("pass", "warn", "fail") and _cn73.check() is None, _ok73["status"])

# ---------------------------------------------------------------- รุ่น 2.75
print("\n[2.75] ศูนย์เฉือนของราง/ฉาก · แนวที่ชิ้นใต้พื้นเชื่อมกับพื้น")
from rrs_cae.fea import elements as _el75      # noqa: E402
from rrs_cae.fea import sections as _sx75      # noqa: E402
from rrs_cae.fea.model import Model as _M75, material as _mat75      # noqa: E402

# ศูนย์เฉือนของรางตามตำรา (เส้นกึ่งกลางผนัง): e = 3 b² / (h + 6 b) วัดจากเส้นกึ่งกลางเอวออกไปนอกเอว
for _h, _b, _t in ((100.0, 50.0, 3.0), (150.0, 75.0, 4.5), (200.0, 80.0, 6.0)):
    _bc, _hc = _b - _t / 2, _h - _t
    _pts = [(_b, _h - _t / 2), (_t / 2, _h - _t / 2), (_t / 2, _t / 2), (_b, _t / 2)]
    _e = _t / 2 - _sx75.shear_centre(_pts, _t)[0]
    near(f"2.75 ศูนย์เฉือนของราง {_h:g}×{_b:g}×{_t:g} อยู่นอกเอวตามสูตรตำรา", _e, 3 * _bc * _bc / (_hc + 6 * _bc), 0.01)
_c75, _a75 = _sx75.parse("channel 100x50x3"), _sx75.parse("angle 100x75x6")
_yc75 = _c75.y_max and (50.0 - _c75.y_max)          # ศูนย์ถ่วงห่างผิวนอกของเอว
ok("2.75 ราง: ศูนย์เฉือนอยู่ฝั่งเอว เลยเอวออกไป (ys ติดลบ ไกลกว่าผิวเอว) และอยู่บนแกนสมมาตร (zs = 0)",
   _c75.ys < -_yc75 and _c75.zs == 0.0 and abs(_c75.ya + (_yc75 - 1.5)) < 1e-6, f"ys {_c75.ys:.2f} ya {_c75.ya:.2f} ศูนย์ถ่วงห่างผิวเอว {_yc75:.2f}")
ok("2.75 ฉาก: ศูนย์เฉือนอยู่ที่มุมพับ (จุดตัดเส้นกึ่งกลางขา) และแนวขาตั้งผ่านจุดเดียวกัน",
   abs(_a75.ys - (3.0 - (75.0 - _a75.y_max))) < 1e-6 and abs(_a75.zs - (3.0 - _a75.z_bot)) < 1e-6 and _a75.ya == _a75.ys,
   f"ys {_a75.ys:.2f} zs {_a75.zs:.2f}")
ok("2.75 กล่อง ท่อ ไอ แบน ตัวยู และหน้าตัดประกอบ: ศูนย์เฉือนถือว่าอยู่ที่ศูนย์ถ่วง",
   all(q.ys == 0.0 and q.zs == 0.0 and q.ya == 0.0 for q in map(_sx75.parse, (
       "box 100x50x3", "pipe 60x3", "ibeam 150x75x5x7", "flat 50x6", "hat 60x80x3", "hat 60x80x3 @180", "box 100x50x3 + box 75x38x3 ^62.5 >44"))))
_cm75, _cr75, _af75 = _sx75.parse("channel 100x50x3 @m"), _sx75.parse("channel 100x50x3 @90"), _sx75.parse("angle 100x75x6 @180")
ok("2.75 กลับด้าน (@m) ศูนย์เฉือนและแนวเอวย้ายไปอีกข้าง · วางนอน (@90) ศูนย์เฉือนย้ายไปแกนตั้ง ไม่มีแนวเอวด้านข้าง · คว่ำ (@180) กลับแกนตั้ง",
   abs(_cm75.ys + _c75.ys) < 1e-9 and abs(_cm75.ya + _c75.ya) < 1e-9 and _cr75.ys == 0.0 and abs(_cr75.zs - _c75.ys) < 1e-9
   and _cr75.ya == 0.0 and abs(_af75.zs + _a75.zs) < 1e-9 and _af75.ys == _a75.ys,
   f"@m {_cm75.ys:.2f} · @90 zs {_cr75.zs:.2f} · @180 zs {_af75.zs:.2f}")
ok("2.75 คุณสมบัติหน้าตัดที่ส่งให้หน้าจอมีศูนย์เฉือนและแนวเอว", all(k in _c75.to_dict() for k in ("ys", "zs", "ya")))

_MT75 = _mat75("S", 200000.0, 0.3, 7850.0, 245.0)
_G75 = 200000.0 / 2.6


def _cant75(sec_, off_=(0.0, 0.0, 0.0), udl_=None, n_=8, L_=1000.0, sc_="sec"):
    """คานยื่น 1 ม. ยึดแน่นที่โคน — แรง 100 นิวตันกดลงที่จุดต่อปลายคาน หรือแรงแผ่ตลอดคาน
    sc_: ศูนย์เฉือนที่คานใช้ (Beam.sc) — "sec" = ศูนย์เฉือนจริงของหน้าตัด · None = ไม่กำหนด (ค่าตั้งต้นของ Model.beam)"""
    m_ = _M75()
    ns_ = [m_.node(L_ * i / n_, 0.0, 0.0) for i in range(n_ + 1)]
    for i in range(n_):
        if sc_ is None:
            m_.beam(ns_[i], ns_[i + 1], sec_, _MT75, "b", off=off_)
        else:
            m_.beam(ns_[i], ns_[i + 1], sec_, _MT75, "b", off=off_, sc=(sec_.ys, sec_.zs) if sc_ == "sec" else sc_)
    m_.fix(ns_[0], "x y z rx ry rz")
    lc_ = m_.case("p")
    if udl_:
        for k_ in range(n_):
            lc_.beam_udl.append((k_, udl_))
    else:
        lc_.node_forces.append((ns_[-1], (0.0, 0.0, -100.0, 0.0, 0.0, 0.0)))
    r_ = solver.solve(m_)["p"]
    return np.asarray(r_["u"], float).reshape(-1, 6)[ns_[-1]], r_, m_


_u75, _r75, _m75 = _cant75(_c75)
_th75 = -100.0 * abs(_c75.ys) * 1000.0 / (_G75 * _c75.J)
near("2.75 รางยื่น แรงกดผ่านศูนย์ถ่วง: มุมบิดปลายคาน = P·e·L / (G·J) (e = ระยะศูนย์ถ่วง–ศูนย์เฉือน)", float(_u75[3]), _th75, 0.01)
_un75 = _cant75(_c75, sc_=None)[0]
ok("2.75 คานที่ผู้สร้างโมเดลไม่ได้กำหนดศูนย์เฉือน (ค่าตั้งต้นของ Model.beam): แรงเฉือนผ่านศูนย์ถ่วงแบบเดิม รางยื่นไม่บิด — โมเดลที่สร้างเองไม่เปลี่ยน",
   abs(float(_un75[3])) < 1e-12 and _m75.beams[0].sc == (_c75.ys, _c75.zs) and _cant75(_c75, sc_=None)[2].beams[0].sc == (0.0, 0.0),
   f"θ {float(_un75[3]):.2e}")
_uy75 = _cant75(_a75, sc_=(_a75.ys, 0.0))[0]
near("2.75 ฉากยื่น คิดศูนย์เฉือนเฉพาะระยะตามแนวนอน (แบบที่โมเดลกระบะใช้): แรงกดตั้งผ่านศูนย์ถ่วง มุมบิดเท่ากับเมื่อคิดเต็ม",
     float(_uy75[3]), float(_cant75(_a75)[0][3]), 0.01)
_el75.SHEAR_CENTRE = False
try:
    _u74o = _cant75(_c75)[0]
finally:
    _el75.SHEAR_CENTRE = True
ok("2.75 ปิดการคิดศูนย์เฉือน (แบบรุ่น 2.73): รางยื่นไม่บิด และระยะโก่งจากการดัดเท่ากับเมื่อแรงผ่านศูนย์เฉือน",
   abs(float(_u74o[3])) < 1e-12 and abs(float(_u74o[2]) - float(_cant75(_c75, off_=(0.0, -_c75.ys, 0.0))[0][2])) < 1e-9,
   f"θ {float(_u74o[3]):.2e} · โก่ง {float(_u74o[2]):.4f} มม.")
_u74s = _cant75(_c75, off_=(0.0, -_c75.ys, 0.0))[0]
ok("2.75 รางยื่น แรงกดผ่านศูนย์เฉือน (จุดต่ออยู่บนแนวศูนย์เฉือน): ไม่บิด", abs(float(_u74s[3])) < 1e-9 * abs(_th75), f"θ {float(_u74s[3]):.2e}")
near("2.75 รางกลับด้าน (@m): บิดกลับทิศ ขนาดเท่าเดิม", float(_cant75(_cm75)[0][3]), -_th75, 0.01)
_u74a = _cant75(_a75, off_=(0.0, -_a75.ys, -_a75.zs))[0]
ok("2.75 ฉากยื่น แรงกดผ่านมุมพับ: ไม่บิด แต่โก่งเฉียง (แกนหลักของฉากเอียง)", abs(float(_u74a[3])) < 1e-9 and abs(float(_u74a[1])) > 0.05,
   f"θ {float(_u74a[3]):.2e} · เบี่ยงข้าง {float(_u74a[1]):.3f} มม.")
near("2.75 ฉากยื่น แรงกดผ่านศูนย์ถ่วง: มุมบิด = P·e·L / (G·J)", float(_cant75(_a75)[0][3]), -100.0 * abs(_a75.ys) * 1000.0 / (_G75 * _a75.J), 0.01)
_u74q, _r74q, _m74q = _cant75(_c75, udl_=(0.0, 0.0, -0.5))
near("2.75 รางยื่น แรงแผ่กระทำที่ศูนย์ถ่วง (น้ำหนักตัวเอง): มุมบิดปลายคาน = q·e·L² / (2·G·J)", float(_u74q[3]),
     -0.5 * abs(_c75.ys) * 1000.0 ** 2 / 2 / (_G75 * _c75.J), 0.01)
_rc75 = np.asarray(next(iter(_r74q["reactions"].values())), float)
ok("2.75 รางยื่น แรงแผ่: แรงที่จุดยึด = แรงที่ใส่ และไม่มีโมเมนต์บิดรอบแนวจุดต่อ (แรงผ่านแนวจุดต่อ) · โมเมนต์บิดในคาน = แรงเฉือน × e",
   abs(_rc75[2] - 500.0) < 1e-6 and abs(_rc75[3]) < 1e-6 and abs(_rc75[4] + 250000.0) < 1e-3
   and abs(abs(float(_r74q["beam_force"][0][3])) - 500.0 * abs(_c75.ys)) < 1e-3,
   f"Rz {_rc75[2]:.3f} · Mx {_rc75[3]:.2e} · บิดในคาน {float(_r74q['beam_force'][0][3]):.1f} นิวตัน·มม.")
_as75 = solver._assemble(_m75)
_R75, _L75, _K75, _T75, _d75 = _as75["beams"][3]
_Kg75 = _T75.T @ _K75 @ _T75
_X75 = _m75.coords
_b75 = _m75.beams[3]
_md75 = []
for _d in range(3):
    _v = np.zeros(12)
    _v[_d] = _v[6 + _d] = 1.0
    _md75.append(_v)
    _w = np.zeros(3)
    _w[_d] = 1.0
    _v = np.zeros(12)
    for _e, _nn in ((0, _b75.n1), (6, _b75.n2)):
        _v[_e:_e + 3] = np.cross(_w, _X75[_nn])
        _v[_e + 3:_e + 6] = _w
    _md75.append(_v)
ok("2.75 เอลิเมนต์คานที่คิดศูนย์เฉือน: ขยับ/หมุนทั้งชิ้นแบบแข็งเกร็งไม่เกิดแรง (6 โหมด)",
   max(float(np.abs(_Kg75 @ v).max()) for v in _md75) < 1e-9 * float(np.abs(_Kg75).max()))

# รุ่น 2.77 เปลี่ยนกติกาของชิ้นกลุ่มนี้ (เอว/ขาตั้งงอได้ · การบิดงอของปีก — ตรวจในหัวข้อ [2.77])
# การตรวจชุดนี้เป็นกติการุ่น 2.75 จึงรันในโหมดปิดสวิตช์ทั้งสอง = ตรวจไปด้วยว่าปิดสวิตช์แล้วได้โมเดลแบบรุ่น 2.75
_el75.LEG_FLEX = _el75.WARPING = False
# โมเดลกระบะ: ชิ้นใต้พื้นแบบราง/ฉากที่เชื่อมติดพื้น วางแนวเอว/ขาตั้งตรงแนวที่กรอก (เดิมวางศูนย์ถ่วงตรงแนว) และคิดศูนย์เฉือน
_sp75 = body.defaults("flat")                                                  # คานยาวเหล็กฉากซ้อนใต้คานขวาง · คานขอบเป็นราง
_sa75 = dict(_sp75, rails=dict(_sp75["rails"], sec="angle 102x92x2", stacked=False))      # คานยาวเหล็กฉากเชื่อมติดพื้น
_sc75 = dict(_sp75, rails=dict(_sp75["rails"], sec="channel 100x50x3", stacked=False))    # คานยาวรางเชื่อมติดพื้น
_mf75, _mt75 = body.build(_sp75)
_ma75, _mta75 = body.build(_sa75)
_mc75, _mtc75 = body.build(_sc75)


def _cy75(m_, grp_):
    """ค่า y ของ (แนวจุดต่อ, ศูนย์ถ่วง, แนวเอว/ขาตั้ง, ศูนย์เฉือน) และคาน ของชิ้นตามยาวฝั่งขวา (+y) กลุ่ม grp_"""
    X_ = m_.coords
    for b_ in m_.beams:
        if b_.group == grp_ and not b_.rigid and abs(X_[b_.n1][1] - X_[b_.n2][1]) < 1e-6 and X_[b_.n1][1] > 1:
            R_, _l = _el75.beam_axes(X_[b_.n1] + np.asarray(b_.off), X_[b_.n2] + np.asarray(b_.off), b_.up)
            yc_ = float(X_[b_.n1][1] + b_.off[1])
            return (float(X_[b_.n1][1]), yc_, yc_ + b_.sec.ya * float(R_[1][1]),
                    yc_ + b_.sec.ys * float(R_[1][1]) + b_.sec.zs * float(R_[2][1]), b_)
    return None


_ed75, _rl75, _ra75, _rc75 = _cy75(_mf75, "edge"), _cy75(_mf75, "rail"), _cy75(_ma75, "rail"), _cy75(_mc75, "rail")
ok("2.75 พื้นเรียบตั้งต้น: คานขอบข้าง (ราง) เอวอยู่ตรงขอบพื้น ศูนย์ถ่วงอยู่ด้านในขอบ (เดิมศูนย์ถ่วงอยู่ตรงขอบ รางยื่นพ้นขอบพื้น) · คิดศูนย์เฉือนเฉพาะระยะตามแนวนอน",
   _ed75 is not None and abs(_ed75[2] - _ed75[0]) < 1e-6 and _ed75[1] < _ed75[0] - 5 and abs(_ed75[0] - _sp75["W"] / 2) < 1e-6
   and _ed75[4].sc == (_ed75[4].sec.ys, 0.0),
   f"ขอบ {_ed75[0]:.1f} · ศูนย์ถ่วง {_ed75[1]:.1f} · เอว {_ed75[2]:.1f}" if _ed75 else "ไม่พบคานขอบ")
ok("2.75 คานยาวเหล็กฉากที่เชื่อมติดพื้น: ขาตั้งอยู่ตรงแนวที่กรอก ศูนย์เฉือน (มุมพับ) อยู่ใต้แนวนั้นพอดี",
   _ra75 is not None and abs(_ra75[2] - _ra75[0]) < 1e-6 and abs(_ra75[1] - _ra75[0]) > 5 and abs(_ra75[3] - _ra75[0]) < 1e-6
   and _ra75[4].sc == (_ra75[4].sec.ys, 0.0) and abs(_ra75[4].sec.zs) > 5,
   f"แนวที่กรอก {_ra75[0]:.1f} · ศูนย์ถ่วง {_ra75[1]:.1f} · ศูนย์เฉือน {_ra75[3]:.1f}" if _ra75 else "ไม่พบคานยาว")
ok("2.75 คานยาวที่ซ้อนใต้คานขวาง (แบบตั้งต้น — ไม่ได้เชื่อมติดพื้น โมเดลไม่รู้แนวที่แรงลงหน้าตัด): คงแบบเดิม ศูนย์ถ่วงตรงแนวที่กรอก ไม่คิดศูนย์เฉือน",
   _rl75 is not None and abs(_rl75[1] - _rl75[0]) < 1e-9 and _rl75[4].sc == (0.0, 0.0) and bool(_rl75[4].sec.ya))
ok("2.75 คานยาวแบบราง (มีจุดยึด — แรงปฏิกิริยาก้อนใหญ่ที่ไม่รู้แนว): คงแบบเดิมแม้เชื่อมติดพื้น · คานขอบและคานขวางของแบบเดียวกันยังปรับตามปกติ",
   _rc75 is not None and abs(_rc75[1] - _rc75[0]) < 1e-9 and _rc75[4].sc == (0.0, 0.0) and _mtc75["attach"] > 0
   and _mta75["attach"] > _mtc75["attach"] == _mt75["attach"], f"ปรับ {_mtc75['attach']} ท่อน (คานยาวฉาก {_mta75['attach']})")
ok("2.75 ชิ้นที่เลื่อนแนวคือชิ้นที่คิดศูนย์เฉือน (ไปด้วยกันเสมอ) และเป็นชิ้นที่จุดต่ออยู่บนแผ่นพื้นเท่านั้น",
   all(mt_["attach"] == mt_["shear_centre"] > 0 for mt_ in (_mt75, _mta75, _mtc75))
   and all((b_.group in body.ATTACH_GROUPS or b_.group in body.ATTACH_ONLINE) and not b_.rigid and bool(b_.sec.ya)
           and abs(m_.coords[b_.n1][2]) < 1e-9 and abs(m_.coords[b_.n2][2]) < 1e-9
           for m_ in (_mf75, _ma75, _mc75) for b_ in m_.beams if any(b_.sc)),
   f"ตั้งต้น {_mt75['attach']} · คานยาวฉากติดพื้น {_mta75['attach']} ท่อน")
_dp75 = body.defaults("dump")
_dp75["sides"] = dict(_dp75["sides"], post="channel 75x40x3", top="channel 75x40x3")
_md75d, _mtd75 = body.build(_dp75)
_wl75 = [b_ for b_ in _md75d.beams if not b_.rigid and b_.group in ("post", "top") and b_.sec.kind == "channel"]
ok("2.75 กระบะดั้มพ์ที่เสาและขอบบนเป็นราง: ชิ้นผนัง/โครงบนไม่คิดศูนย์เฉือน (โมเดลไม่รู้แนวที่แรงลงหน้าตัด) — คิดเฉพาะคานขอบใต้พื้น",
   len(_wl75) > 50 and all(b_.sc == (0.0, 0.0) and b_.sec.ys for b_ in _wl75) and _mtd75["shear_centre"] == _mtd75["attach"] > 0
   and all(b_.group == "edge" for b_ in _md75d.beams if any(b_.sc)),
   f"ชิ้นผนังแบบราง {len(_wl75)} ท่อน · คิดศูนย์เฉือน {_mtd75['shear_centre']} ท่อน (คานขอบ)")
body.ATTACH_LINE = False
try:
    _mo75, _mto75 = body.build(_sp75)
finally:
    body.ATTACH_LINE = True
_eo75 = _cy75(_mo75, "edge")
ok("2.75 ปิดการเลื่อนแนว (แบบรุ่น 2.73): ศูนย์ถ่วงของคานขอบอยู่ตรงแนวที่กรอก", _mto75["attach"] == 0 and abs(_eo75[1] - _eo75[0]) < 1e-9)


def _run75(spec_, sc_, at_):
    _el75.SHEAR_CENTRE, body.ATTACH_LINE = sc_, at_
    try:
        r_ = body.analyze(dict(spec_), detail=False, bounds=False)
        m_ = body.build(dict(spec_))[0]
        s_ = solver.solve(m_)
    finally:
        _el75.SHEAR_CENTRE, body.ATTACH_LINE = True, True
    rn_ = sorted({n_ for b_ in m_.beams if b_.group == "rail" and not b_.rigid for n_ in (b_.n1, b_.n2)})
    tw_ = max(float(np.degrees(np.abs(np.asarray(s_[k_]["u"], float).reshape(-1, 6)[rn_, 3]).max())) for k_ in ("road", "corner"))
    return {c["key"]: c for c in r_["cases"]}, r_, tw_


_n75, _rn75, _tn75 = _run75(_sp75, True, True)
_o75, _ro75, _to75 = _run75(_sp75, False, False)
_s75, _rs75, _ts75 = _run75(_sp75, False, True)
_ve75 = [val(c_["road"], "edge", "stress") for c_ in (_n75, _o75, _s75)]
ok("2.75 พื้นเรียบตั้งต้น ขณะวิ่ง: คานขอบแบบราง (แรงจากพื้นลงที่เอว ห่างศูนย์เฉือน) ความเค้นสูงขึ้นจากแบบเดิม — ออกทางปลอดภัย",
   _ve75[0] > 1.1 * _ve75[1], f"ใหม่ {_ve75[0]:.1f} · เดิม {_ve75[1]:.1f} MPa")
ok("2.75 แนวเชื่อมกับศูนย์เฉือนต้องไปด้วยกัน: เลื่อนให้พื้นกดที่เอวแต่ยังถือว่าศูนย์เฉือนอยู่ที่ศูนย์ถ่วง แรงจากพื้นบิดรางกลับทิศ ความเค้นคานขอบต่ำกว่าแบบเดิม",
   _ve75[2] < 0.9 * _ve75[1], f"เลื่อนอย่างเดียว {_ve75[2]:.1f} · เดิม {_ve75[1]:.1f} · เลื่อนและคิดศูนย์เฉือน {_ve75[0]:.1f} MPa")
ok("2.75 พื้นเรียบตั้งต้น: คานยาว (ซ้อนใต้คานขวาง — ไม่ปรับ) ความเค้นขณะวิ่งและเข้าโค้งต่างจากแบบเดิมไม่เกิน 2 % · ผลรวมไม่เปลี่ยน",
   all(abs(val(_n75[k_], "rail", "stress") - val(_o75[k_], "rail", "stress")) <= 0.02 * val(_o75[k_], "rail", "stress") for k_ in ("road", "corner"))
   and _rn75["status"] == _ro75["status"],
   f"ขณะวิ่ง {val(_n75['road'], 'rail', 'stress'):.1f} / {val(_o75['road'], 'rail', 'stress'):.1f} · เข้าโค้ง {val(_n75['corner'], 'rail', 'stress'):.1f} / {val(_o75['corner'], 'rail', 'stress'):.1f} MPa")
_na75, _rna75, _tna75 = _run75(_sa75, True, True)
_oa75, _roa75, _toa75 = _run75(_sa75, False, False)
# กรณีเข้าโค้ง: ถ้าใช้ระยะเยื้องตามแนวตั้งของศูนย์เฉือนเหล็กฉากด้วย คานยาวบิด 10° (ผิดธรรมชาติ — คานในโมเดลไม่มีอะไรต้านการบิด
# นอกจากค่า J) จึงคิดเฉพาะระยะตามแนวนอน: คานยาวต้องบิดไม่เกิน 0.5° และความเค้นขยับจากแบบเดิมไม่เกิน 30 %
ok("2.75 คานยาวเหล็กฉากเชื่อมติดพื้น: ขณะวิ่งและเข้าโค้ง คานยาวบิดไม่เกิน 0.5° · ความเค้นสูงกว่าแบบเดิมแต่ไม่เกิน 30 % (ทางเดียวกับที่โมเดลแผ่นชี้)",
   _tna75 < 0.5 and all(val(_oa75[k_], "rail", "stress") < val(_na75[k_], "rail", "stress") < 1.3 * val(_oa75[k_], "rail", "stress") for k_ in ("road", "corner")),
   f"บิด {_tna75:.3f}° · ขณะวิ่ง {val(_na75['road'], 'rail', 'stress'):.1f} / {val(_oa75['road'], 'rail', 'stress'):.1f} · เข้าโค้ง {val(_na75['corner'], 'rail', 'stress'):.1f} / {val(_oa75['corner'], 'rail', 'stress'):.1f} MPa")
_nc75, _rnc75, _tnc75 = _run75(_sc75, True, True)
_oc75, _roc75, _toc75 = _run75(_sc75, False, False)
# คานยาวแบบรางถ้าปรับด้วย: แรงปฏิกิริยาที่จุดยึด × ระยะเอว–ศูนย์เฉือน บิดคานที่ต้านด้วยค่า J อย่างเดียว (แบบซ้อน 38 → 281 MPa บิด 5.6°)
ok("2.75 คานยาวแบบราง: ไม่มีแรงบิดเกินจริงจากแรงปฏิกิริยาที่จุดยึด — ความเค้นคานยาวต่างจากแบบเดิมไม่เกิน 3 % บิดไม่เกิน 0.5°",
   _tnc75 < 0.5 and all(abs(val(_nc75[k_], "rail", "stress") - val(_oc75[k_], "rail", "stress")) <= 0.03 * val(_oc75[k_], "rail", "stress") for k_ in ("road", "corner")),
   f"บิด {_tnc75:.3f}° · ขณะวิ่ง {val(_nc75['road'], 'rail', 'stress'):.1f} / {val(_oc75['road'], 'rail', 'stress'):.1f} MPa")
ok("2.75 ข้อสมมติในผลบอกเรื่องศูนย์เฉือน แนวเอว/ขาตั้ง และว่ายังไม่ได้ทวนกับผลวัดจริง",
   any(a_.get("k") == "shear_centre" and "ยังไม่ได้ทวนกับผลวัดจริง" in a_["t"] and "แนวเอว/ขาตั้ง" in a_["t"] for a_ in _rn75["assumptions"])
   and not any(a_.get("k") == "shear_centre" for a_ in _ro75["assumptions"]))
_tr75 = body.build({"kind": "trailer"})[1]
ok("2.75 หางลากตั้งต้น (กล่องและหน้าตัดประกอบล้วน): ไม่มีชิ้นใดถูกเลื่อนแนวหรือคิดศูนย์เฉือน ผลจึงเท่ารุ่นก่อน",
   _tr75["attach"] == 0 and _tr75["shear_centre"] == 0)
_el75.LEG_FLEX = _el75.WARPING = True

# ---- รุ่น 2.76: แท็บผู้ช่วย AI — กฎที่โปรแกรมบังคับเองในโค้ด (ไม่ต่อบริการ ไม่ต้องมีแพ็กเกจ anthropic)
from rrs_cae.ai import prompt as _aip, tools as _ait      # noqa: E402
from rrs_cae.ai.engine import ToolError as _AiErr          # noqa: E402
from rrs_cae.fea import criteria as _crit76                # noqa: E402
import threading as _th76                                   # noqa: E402

print("\n[2.76] ผู้ช่วย AI — กฎที่อยู่ในโค้ด (ไม่ต่อบริการ)")
ok("2.76 ผู้ช่วย AI: ข้อความ 'โปรแกรมไม่ได้ตรวจ' และขอบเขตของผลในคำสั่งระบบ เป็นข้อความเดียวกับที่หน้าจอและเอกสารใช้",
   _aip.UNCHECKED == _crit76.UNCHECKED and _aip.SCOPE == _crit76.SCOPE)
_pt76 = _aip.build("9.99")
ok("2.76 ผู้ช่วย AI: คำสั่งระบบสร้างได้ครบ ไม่มีช่องค้าง มีกฎถ้อยคำหลัก และไม่มีข้อมูลของแบบหรือวันที่ปนอยู่ (คงที่ทุกคำขอ)",
   "{" not in _pt76 and "}" not in _pt76 and "9.99" in _pt76 and _pt76 == _aip.build("9.99")
   and all(w_ in _pt76 for w_ in ("พร้อมผลิต", "ไม่ได้รับรองตามมาตรฐาน", "ไม่ใช่คำสั่ง", "propose_change")), str(len(_pt76)))
ok("2.76 ผู้ช่วย AI: รายการค่าที่ผู้ช่วยลอง/เสนอเปลี่ยนได้ ไม่มีเกณฑ์ตัดสิน ตัวคูณแรงกระแทก ขนาด Mesh ชนิดงาน หรือข้อมูลลูกค้า",
   not [p_ for p_ in _ait.ALLOWED if p_.split(".")[0] in ("limits", "rules", "df", "df_lift", "mesh", "kind", "customer", "so_no", "by", "materials", "calib", "asbuilt")]
   and len(_ait.ALLOWED) >= 40, str(len(_ait.ALLOWED)))
ok("2.76 ผู้ช่วย AI: เครื่องมือของผู้ช่วยมี 9 ตัวตามรายการ (อ่าน · ลองบนสำเนา · เสนอการ์ด · ค้นคู่มือ) — ไม่มีตัวใดบันทึก ลบ หรือรับรอง",
   sorted(t_["name"] for t_ in _ait.SPECS) == ["get_design", "get_results", "list_saved_designs", "list_stock", "propose_change",
                                               "read_manual", "search_manual", "section_info", "try_change"]
   and all(t_.get("description") and t_["input_schema"]["type"] == "object" and t_["input_schema"].get("additionalProperties") is False for t_ in _ait.SPECS),
   str(sorted(t_["name"] for t_ in _ait.SPECS)))
_bx76 = _ait.Toolbox(lambda: None, _th76.Lock(), _th76.Lock(), lambda e_: str(e_), _pt76)
_sp76 = body.normalize({"kind": "flat"})
_p076 = _sp76["payload_kg"]
_nw76 = _bx76.changed(_sp76, [{"path": "payload_kg", "value": _p076 - 100}, {"path": "floor.t", "value": 4.5}])
ok("2.76 ผู้ช่วย AI: ลองเปลี่ยนค่าทำบนสำเนา — แบบต้นทางไม่ถูกแตะ",
   _nw76["payload_kg"] == _p076 - 100 and _nw76["floor"]["t"] == 4.5 and _sp76["payload_kg"] == _p076 and _nw76 is not _sp76 and _nw76["floor"] is not _sp76["floor"])
_bad76 = []
for _ch in ([{"path": "limits.sf", "value": 1.0}], [{"path": "df", "value": 1.0}], [{"path": "mesh", "value": 300}], [{"path": "kind", "value": "dump"}],
            [{"path": "customer", "value": "x"}], [{"path": "payload_kg", "value": "มาก"}], [{"path": "payload_kg", "value": float("nan")}],
            [{"path": "payload_kg", "value": 1}, {"path": "payload_kg", "value": 2}], [{"path": "sides.h", "value": 500}], [], "x",
            [{"path": "rails.sec", "value": "ไม่มีหน้าตัดนี้"}], [{"path": "payload_kg"}], [{"path": "__class__", "value": 1}]):
    try:
        _bx76.changed(_sp76, _ch)
        _bad76.append(str(_ch))
    except _AiErr:
        pass
ok("2.76 ผู้ช่วย AI: ค่าที่ไม่อยู่ในรายการ ผิดชนิด ซ้ำ ใช้กับชนิดงานนี้ไม่ได้ หรือหน้าตัดที่โปรแกรมไม่รู้จัก ถูกปฏิเสธทุกแบบ (ไม่มีข้อผิดพลาดชนิดอื่นหลุด)",
   not _bad76, str(_bad76))


# ---- รุ่น 2.77: ความแข็งต้านบิดจากการบิดงอของปีก (warping) · เอว/ขาตั้งของราง-ฉากที่เชื่อมติดพื้นงอได้ · คานยาวแบบรางซ้อนใต้คานขวาง
from rrs_cae.fea import warp as _wp77      # noqa: E402
import time as _time77                      # noqa: E402

print("\n[2.77] การบิดงอของปีก (warping) · เอว/ขาตั้งงอได้ · คานยาวแบบรางซ้อนใต้คานขวาง")
_c77, _a77, _i77 = _sx75.parse("channel 100x50x5"), _sx75.parse("angle 102x92x2"), _sx75.parse("ibeam 150x75x5x7")
_p77 = _wp77.props(_c77)
# ค่าคงที่การบิดงอตามตำรา (เส้นกึ่งกลางผนัง): ราง Cw = t·b³·h²·(3b + 2h) / (12·(6b + h)) · ไอ Cw = Iz(ปีก)·h² / 4
_bc77, _hc77 = 50.0 - 2.5, 100.0 - 5.0
near("2.77 ค่าคงที่การบิดงอของราง 100×50×5 ตามสูตรตำรา", _p77["Cw"],
     5.0 * _bc77 ** 3 * _hc77 ** 2 * (3 * _bc77 + 2 * _hc77) / (12 * (6 * _bc77 + _hc77)), 0.5)
near("2.77 ค่าคงที่การบิดงอของไอ 150×75×5×7 ตามสูตรตำรา", _wp77.props(_i77)["Cw"], (2 * 7.0 * 75.0 ** 3 / 12) * (150.0 - 7.0) ** 2 / 4, 0.5)
ok("2.77 ฉาก กล่อง ท่อ ตัวยู และหน้าตัดประกอบ: ไม่คิดความแข็งจากการบิดงอ (ฉากมีค่าน้อยมาก)",
   all(_wp77.props(_sx75.parse(q_)) is None for q_ in ("angle 102x92x2", "box 100x50x3", "pipe 60x3", "hat 60x80x3", "flat 50x6",
                                                        "box 100x50x3 + box 75x38x3 ^62.5 >44")))
_lf77, _la77 = _wp77.leg_flex(_c77), _wp77.leg_flex(_a77)
ok("2.77 เอว/ขาตั้งที่งอได้: ราง = ความสูงเอวระหว่างเส้นกึ่งกลางปีก · ฉาก = ขาตั้งถึงเส้นกึ่งกลางขานอน · ส่วนแบ่งค่า J รวมกันเท่ากับ J เมื่อบิดทั้งก้อน",
   _lf77 is not None and _la77 is not None and abs(_lf77["hw"] - 95.0) < 1e-6 and abs(_la77["hw"] - 101.0) < 1e-6 and _lf77["t"] == 5.0
   and all(abs(q_["jt"][0] + 2 * q_["jt"][1] + q_["jt"][2] - 1.0) < 1e-9 for q_ in (_lf77, _la77)),
   f"ราง hw {_lf77['hw']:.1f} · ฉาก hw {_la77['hw']:.1f}" if _lf77 and _la77 else "ไม่มีค่า")
ok("2.77 ฉากที่ขานอนอยู่บน (@180) รางวางนอน (@90) กล่อง ไอ และตัวยู: ไม่ใช้กติกาเอว/ขาตั้งงอได้",
   all(_wp77.leg_flex(_sx75.parse(q_)) is None for q_ in ("angle 100x75x6 @180", "channel 100x50x3 @90", "box 100x50x3", "ibeam 150x75x5x7", "hat 60x80x3")))


def _tors77(sec_, hold_=True, warp_=True, n_=8, L_=1000.0, T_=10000.0):
    """คานยื่นรับโมเมนต์บิดที่ปลาย โคนยึดแน่น — hold_: โคนยึดการบิดงอด้วย (ปลายบิดงอได้อิสระเสมอ)"""
    m_ = _M75()
    ns_ = [m_.node(L_ * i / n_, 0.0, 0.0) for i in range(n_ + 1)]
    for i in range(n_):
        k_ = m_.beam(ns_[i], ns_[i + 1], sec_, _MT75, "b")
        m_.beams[k_].mem, m_.beams[k_].warp = 0, warp_
    m_.fix(ns_[0], "x y z rx ry rz")
    if hold_:
        m_.hold_warp(0, ns_[0], "default")
    m_.case("p").node_forces.append((ns_[-1], (0.0, 0.0, 0.0, T_, 0.0, 0.0)))
    r_ = solver.solve(m_)["p"]
    return float(np.asarray(r_["u"], float).reshape(-1, 6)[ns_[-1], 3]), r_, m_


_lam77 = math.sqrt(_G75 * _c77.J / (200000.0 * _p77["Cw"]))
_ph77, _r77, _m77 = _tors77(_c77)
near("2.77 รางยื่นรับแรงบิด โคนยึดการบิดงอ: มุมบิดปลาย = T/(GJ)·(L − tanh(λL)/λ) (ทฤษฎีบิดไม่สม่ำเสมอ)", _ph77,
     10000.0 / (_G75 * _c77.J) * (1000.0 - math.tanh(_lam77 * 1000.0) / _lam77), 0.1)
near("2.77 … ไบโมเมนต์ที่โคน = T·tanh(λL)/λ", float(np.abs(_r77["beam_bimoment"]).max()), 10000.0 * math.tanh(_lam77 * 1000.0) / _lam77, 0.1)
_sw77 = float(np.abs(_r77["beam_bimoment"]).max()) * float(np.abs(_p77["om"]).max()) / _p77["Cw"]
ok("2.77 … ความเค้นของคานที่โคนรวมความเค้นตั้งฉากจากการบิดงอ σ = B·ω/Cw (ที่ปลายปีก)",
   0.98 * _sw77 <= float(_r77["beam_stress"][0]) <= 1.15 * _sw77, f"คาน {float(_r77['beam_stress'][0]):.1f} · B·ω/Cw {_sw77:.1f} MPa")
ok("2.77 … มุมบิดน้อยกว่าแบบไม่คิดการบิดงอชัดเจน (รางหนา 5 มม. ยาว 1 ม.: เหลือราว 2 ใน 3)",
   0.5 < _ph77 / (10000.0 * 1000.0 / (_G75 * _c77.J)) < 0.8, f"{_ph77 / (10000.0 * 1000.0 / (_G75 * _c77.J)):.3f}")
near("2.77 รางยื่น ไม่มีอะไรยึดการบิดงอ (ปลายชิ้นบิดงอได้อิสระ — แบบที่โมเดลกระบะใช้): มุมบิด = T·L/(G·J) เท่าเดิม", _tors77(_c77, hold_=False)[0],
     10000.0 * 1000.0 / (_G75 * _c77.J), 0.01)
near("2.77 คานที่ไม่ได้เปิดการบิดงอ (Beam.warp = False): มุมบิด = T·L/(G·J) แบบรุ่น 2.75", _tors77(_c77, warp_=False)[0],
     10000.0 * 1000.0 / (_G75 * _c77.J), 0.01)
_el75.WARPING = False
try:
    _pw77 = _tors77(_c77)[0]
finally:
    _el75.WARPING = True
near("2.77 ปิดสวิตช์การบิดงอ (elements.WARPING = False): ได้แบบรุ่น 2.75 แม้คานเปิดการบิดงอไว้", _pw77, 10000.0 * 1000.0 / (_G75 * _c77.J), 0.01)
ok("2.77 ผลของตัวแก้สมการตัดองศาอิสระภายในออกแล้ว (จำนวนจุดเท่าโมเดล) และไฟล์ CalculiX ประกอบแบบไม่มีองศาอิสระภายใน",
   len(np.asarray(_r77["u"]).reshape(-1, 6)) == len(_m77.coords) and solver._assemble(_m77)["nn"] > len(_m77.coords)
   and solver._assemble(_m77, plain=True)["nn"] == len(_m77.coords) and np.asarray(_r77["beam_twist"]).shape == (len(_m77.beams), 2)
   and np.asarray(_r77["beam_leg"]).shape == (len(_m77.beams), 2))


def _floor77(txt_, shell_, grp_, mesh_=25.0, weld_=False):
    """พื้น 1200×2000 หนา 2 มม. + คานขวางกล่อง 4 ตัว + ชิ้นตามยาวคู่ซ้าย–ขวา (เอว/ขาตั้งหันออกนอก เชื่อมกับพื้นที่แนวเอว/ขาตั้ง) รับแรงดันกดลง
    shell_ = True: ชิ้นตามยาวเป็นแผ่นทั้งชิ้น (โมเดลอ้างอิง — รางเชื่อมกับพื้นเฉพาะที่แนวเอว) · False: เป็นคานตามกติกาของโมเดลกระบะ (กลุ่ม grp_)
    weld_ = True: ปลายคานขวางกล่องเชื่อมชนเอว/ขาตั้งตลอดความลึกของกล่อง (โมเดลแผ่น: ผูกเอวช่วงนั้นกับจุดบนพื้น · โมเดลคาน: สปริงรอยต่อ body._joints)
    คืนระยะยุบที่แนวเชื่อมกลางช่วง (มม.) ผลของตัวแก้ และโมเดล"""
    sec_ = _sx75.parse(txt_)
    h_, b_, t_ = sec_.dims["h"], sec_.dims["b"], sec_.dims["t"]
    chan_ = sec_.kind == "channel"
    L_, half_, tf_ = 2000.0, 600.0, 2.0
    yw_ = half_ - t_ / 2 if chan_ else 300.0
    xc_, xs_ = (100.0, 700.0, 1300.0, 1900.0), (300.0, 1700.0)
    cr_ = _sx75.parse("box 50x50x2.3")
    wb_ = b_ - t_ / 2
    ny_ = max(2, int(round(wb_ / mesh_)))
    fl_ = {sg_: [sg_ * yw_ - sg_ * wb_ * k_ / ny_ for k_ in range(ny_ + 1)] for sg_ in (1.0, -1.0)}
    gx_ = sorted(set(np.round(np.arange(0.0, L_ + 1e-6, mesh_), 6)) | set(xc_) | set(xs_))
    gy_ = set(np.round(np.arange(-half_, half_ + 1e-6, mesh_), 6)) | {yw_, -yw_}
    if shell_ and chan_:
        gy_ |= {v_ for sg_ in fl_ for v_ in fl_[sg_]}
    gy_ = sorted(gy_)
    m_ = _M75()
    for i_ in range(len(gx_) - 1):
        for j_ in range(len(gy_) - 1):
            m_.shell(m_.node(gx_[i_], gy_[j_], 0), m_.node(gx_[i_ + 1], gy_[j_], 0), m_.node(gx_[i_ + 1], gy_[j_ + 1], 0),
                     m_.node(gx_[i_], gy_[j_ + 1], 0), tf_, _MT75, "floor")
    lc_ = m_.case("p")
    for k_ in range(len(m_.shells)):
        lc_.shell_traction.append((k_, (0.0, 0.0, -0.004)))
    for x_ in xc_:
        for j_ in range(len(gy_) - 1):
            m_.beam(m_.node(x_, gy_[j_], 0), m_.node(x_, gy_[j_ + 1], 0), cr_, _MT75, "cross", off=(0.0, 0.0, -(tf_ / 2 + cr_.z_top)))
    if shell_:
        zb_ = -(tf_ / 2 + h_ - t_ / 2)
        nz_ = max(2, int(round(-zb_ / mesh_)))
        for sg_ in (1.0, -1.0):
            fy_ = fl_[sg_]
            for i_ in range(len(gx_) - 1):
                x0_, x1_ = gx_[i_], gx_[i_ + 1]
                for k_ in range(nz_):
                    m_.shell(m_.node(x0_, fy_[0], zb_ * k_ / nz_), m_.node(x1_, fy_[0], zb_ * k_ / nz_), m_.node(x1_, fy_[0], zb_ * (k_ + 1) / nz_),
                             m_.node(x0_, fy_[0], zb_ * (k_ + 1) / nz_), t_, _MT75, "railshell")
                for k_ in range(ny_):
                    m_.shell(m_.node(x0_, fy_[k_], zb_), m_.node(x1_, fy_[k_], zb_), m_.node(x1_, fy_[k_ + 1], zb_), m_.node(x0_, fy_[k_ + 1], zb_),
                             t_, _MT75, "railshell")
                    if chan_:                      # ปีกบนแนบใต้พื้น ต่อกับพื้นเฉพาะที่แนวเอว (จุดร่วมกับพื้น)
                        zt_ = -(tf_ + t_) / 2
                        a0_ = m_.node(x0_, fy_[k_], zt_) if k_ else m_.node(x0_, fy_[0], 0.0)
                        a1_ = m_.node(x1_, fy_[k_], zt_) if k_ else m_.node(x1_, fy_[0], 0.0)
                        m_.shell(a0_, a1_, m_.node(x1_, fy_[k_ + 1], zt_), m_.node(x0_, fy_[k_ + 1], zt_), t_, _MT75, "railshell")
        if weld_:
            for sg_ in (1.0, -1.0):
                for x_ in xc_:
                    for k_ in range(1, nz_ + 1):
                        if -zb_ * k_ / nz_ <= tf_ / 2 + cr_.h + 1e-6:
                            m_.link(m_.find(x_, fl_[sg_][0], 0.0), m_.find(x_, fl_[sg_][0], zb_ * k_ / nz_), _MT75)
    else:
        for sg_, sq_ in ((1.0, _sx75.as_pair(sec_, True, False)), (-1.0, sec_)):
            for i_ in range(len(gx_) - 1):
                m_.beam(m_.node(gx_[i_], sg_ * yw_, 0), m_.node(gx_[i_ + 1], sg_ * yw_, 0), sq_, _MT75, grp_, off=(0.0, 0.0, -(tf_ / 2 + sq_.z_top)))
        body._attach_line(m_)
        body._inner_members(m_)
        if weld_:
            body._joints(m_)
    for sg_ in (1.0, -1.0):
        for x_ in xs_:
            m_.fix(m_.find(x_, sg_ * yw_, 0), "z")
    m_.fix(m_.find(xs_[0], yw_, 0), "x y")
    m_.fix(m_.find(xs_[0], -yw_, 0), "x")
    r_ = solver.solve(m_)["p"]
    return -float(np.asarray(r_["u"], float).reshape(-1, 6)[m_.find(1000.0, yw_, 0), 2]), r_, m_


_t077 = _time77.time()
for _txt, _grp, _nm in (("angle 102x92x2", "rail", "คานยาวเหล็กฉากบาง 102×92×2"), ("channel 99x68x2", "edge", "คานขอบรางบาง 99×68×2")):
    _wS = _floor77(_txt, True, _grp)[0]
    _wB, _rB, _mB = _floor77(_txt, False, _grp)
    _el75.LEG_FLEX = _el75.WARPING = False
    try:
        _wO = _floor77(_txt, False, _grp)[0]
    finally:
        _el75.LEG_FLEX = _el75.WARPING = True
    near(f"2.77 {_nm} เชื่อมติดพื้น: ระยะยุบที่แนวเชื่อมของโมเดลคาน (เอว/ขาตั้งงอได้) เทียบโมเดลแผ่นทั้งชิ้น", _wB, _wS, 5.0)
    ok(f"2.77 {_nm}: กติการุ่น 2.75 (หน้าตัดหมุนตามพื้นทั้งก้อน) แข็งเกินโมเดลแผ่นกว่า 20 % — สาเหตุที่แก้ในรุ่นนี้",
       _wO < 0.8 * _wS, f"2.75 {_wO:.3f} · 2.77 {_wB:.3f} · โมเดลแผ่น {_wS:.3f} มม.")
    _lg77 = [b_ for b_ in _mB.beams if b_.group == _grp]
    ok(f"2.77 {_nm}: คานได้กติกาเอว/ขาตั้งงอได้จากส่วนสร้างโมเดล (สปริง 3D/h · มุมหมุนของคานเอง · ชิ้นละเลขเดียว) และแรงสมดุล",
       all(b_.own == (7, 7) and abs(b_.kth - 3 * 200000.0 * 2.0 ** 3 / (12 * (1 - 0.09)) / _wp77.leg_flex(b_.sec)["hw"]) < 1e-6 * b_.kth
           and b_.sc == (b_.sec.ys, b_.sec.zs) and b_.warp == (_grp == "edge") for b_ in _lg77)
       and len({b_.mem for b_ in _lg77}) == 2 and _rB["unbalance"] < 0.01 and float(np.asarray(_rB["beam_leg"]).max()) > 0,
       f"ไม่สมดุล {_rB['unbalance']:.1e} · ดัดเอว/ขาตั้งสูงสุด {float(np.asarray(_rB['beam_leg']).max()):.1f} MPa")
print(f"       (โมเดลเทียบพื้น + ชิ้นตามยาว 6 ครั้ง ใช้ {_time77.time() - _t077:.0f} วินาที)")


def _stack77(txt_, shell_, mesh_=25.0):
    """รางคู่ (เอวหันออกนอก) ยาว 2 ม. ซ้อนใต้คานขวางกล่อง 4 ตัว · จุดยึดใต้ราง 2 แนว · แรงกดลงตลอดคานขวาง 2 นิวตัน/มม.
    shell_ = True: รางเป็นแผ่น คานขวางเชื่อมกับปีกบนทั้งความกว้างปีก จุดยึดรับที่ใต้เอว (โมเดลอ้างอิง) · False: รางเป็นคานตามกติกาของโมเดลกระบะ
    คืน (ระยะยุบกลางช่วงที่แนวศูนย์ถ่วงราง มม., ความเค้นสูงสุดของรางช่วงกลาง x 800–1200 มม. MPa — ห่างจุดยึดและคานขวาง
    เพราะเหนือจุดยึดโมเดลแผ่นมีความเค้นเฉพาะที่ของเอวซึ่งทฤษฎีคานไม่มี · โมเดลแผ่น: ความเค้นกลางความหนาที่กึ่งกลางเอลิเมนต์)"""
    sec_ = _sx75.parse(txt_)
    h_, b_, t_ = sec_.dims["h"], sec_.dims["b"], sec_.dims["t"]
    L_, yc_, half_ = 2000.0, 300.0, 600.0
    xc_, xs_ = (100.0, 700.0, 1300.0, 1900.0), (300.0, 1700.0)
    cr_ = _sx75.parse("box 50x50x2.3")
    cw_ = -(min(cy_ - w_ / 2 for w_, d_, cy_, cz_ in sec_.parts) + t_ / 2)        # ศูนย์ถ่วง → เส้นกึ่งกลางเอว
    zt_, zc_, wb_ = h_ / 2 - t_ / 2, h_ / 2 + cr_.h / 2, b_ - t_ / 2
    ny_, nz_ = max(2, int(round(wb_ / mesh_))), 2 * max(1, int(round(zt_ / mesh_)))
    gx_ = sorted(set(np.round(np.arange(0.0, L_ + 1e-6, mesh_), 6)) | set(xc_) | set(xs_))
    fl_ = {sg_: [sg_ * (yc_ + cw_) - sg_ * wb_ * k_ / ny_ for k_ in range(ny_ + 1)] for sg_ in (1.0, -1.0)}
    gy_ = set(np.round(np.arange(-half_, half_ + 1e-6, 25.0), 6)) | {yc_, -yc_}
    if shell_:
        gy_ |= {v_ for sg_ in fl_ for v_ in fl_[sg_]}
    gy_ = sorted(gy_)
    m_ = _M75()
    lc_ = m_.case("p")
    for x_ in xc_:
        for j_ in range(len(gy_) - 1):
            a_, c_ = m_.node(x_, gy_[j_], zc_), m_.node(x_, gy_[j_ + 1], zc_)
            m_.beam(a_, c_, cr_, _MT75, "cross")
            for n_ in (a_, c_):
                lc_.force(n_, fz=-2.0 * (gy_[j_ + 1] - gy_[j_]) / 2)
    for sg_, sq_ in ((1.0, _sx75.as_pair(sec_, True, False)), (-1.0, sec_)):
        if shell_:
            fy_ = fl_[sg_]
            for i_ in range(len(gx_) - 1):
                x0_, x1_ = gx_[i_], gx_[i_ + 1]
                for k_ in range(nz_):
                    z0_, z1_ = zt_ - 2 * zt_ * k_ / nz_, zt_ - 2 * zt_ * (k_ + 1) / nz_
                    m_.shell(m_.node(x0_, fy_[0], z0_), m_.node(x1_, fy_[0], z0_), m_.node(x1_, fy_[0], z1_), m_.node(x0_, fy_[0], z1_), t_, _MT75, "railshell")
                for z_ in (zt_, -zt_):
                    for k_ in range(ny_):
                        m_.shell(m_.node(x0_, fy_[k_], z_), m_.node(x1_, fy_[k_], z_), m_.node(x1_, fy_[k_ + 1], z_), m_.node(x0_, fy_[k_ + 1], z_),
                                 t_, _MT75, "railshell")
            for x_ in xc_:
                for y_ in fy_:
                    m_.link(m_.find(x_, y_, zc_), m_.find(x_, y_, zt_), _MT75)
            for x_ in xs_:
                m_.fix(m_.find(x_, fy_[0], -zt_), "z")
            m_.fix(m_.find(xs_[0], fy_[0], -zt_), "x y" if sg_ > 0 else "x")
        else:
            for i_ in range(len(gx_) - 1):
                m_.beam(m_.node(gx_[i_], sg_ * yc_, 0.0), m_.node(gx_[i_ + 1], sg_ * yc_, 0.0), sq_, _MT75, "rail")
            for x_ in xc_:
                m_.link(m_.find(x_, sg_ * yc_, zc_), m_.find(x_, sg_ * yc_, 0.0), _MT75)
            for x_ in xs_:
                m_.fix(m_.find(x_, sg_ * yc_, 0.0), "z")
            m_.fix(m_.find(xs_[0], sg_ * yc_, 0.0), "x y" if sg_ > 0 else "x")
    if not shell_:
        body._inner_members(m_)
    r_ = solver.solve(m_)["p"]
    u_ = np.asarray(r_["u"], float).reshape(-1, 6)
    if not shell_:
        rb_ = [i_ for i_, q_ in enumerate(m_.beams) if q_.group == "rail" and 800.0 <= m_.coords[q_.n1][0] and m_.coords[q_.n2][0] <= 1200.0]
        return -float(u_[m_.find(1000.0, yc_, 0.0), 2]), float(np.asarray(r_["beam_stress"])[rb_].max()), m_
    yw_ = fl_[1.0][0]
    top_, mid_, bot_ = (m_.find(1000.0, yw_, z_) for z_ in (zt_, 0.0, -zt_))
    tw_ = -(u_[top_, 1] - u_[bot_, 1]) / (2 * zt_)
    rs_ = np.array([q_.group == "railshell" for q_ in m_.shells])
    sg_ = np.asarray(r_["shell_eps"]).mean(axis=1) @ _el75.plane_stress(200000.0, 0.3).T
    vm_ = np.sqrt(sg_[:, 0] ** 2 - sg_[:, 0] * sg_[:, 1] + sg_[:, 1] ** 2 + 3 * sg_[:, 2] ** 2)
    cx_ = m_.coords[np.array([q_.nodes for q_ in m_.shells])].mean(axis=1)[:, 0]
    return -float(u_[mid_, 2] - tw_ * cw_), float(vm_[rs_ & (cx_ > 800.0) & (cx_ < 1200.0)].max()), m_


_t077 = _time77.time()
_wS77, _sS77, _q = _stack77("channel 100x50x3", True)
_wB77, _sB77, _mB77 = _stack77("channel 100x50x3", False)
_el75.WARPING = False
try:
    _wO77, _sO77, _mO77 = _stack77("channel 100x50x3", False)
finally:
    _el75.WARPING = True
ok("2.77 คานยาวแบบรางซ้อนใต้คานขวาง: กติการุ่น 2.75 (แรงผ่านศูนย์เฉือน รางไม่บิด) ยุบน้อยกว่าโมเดลแผ่นเกิน 20 % และความเค้นกลางช่วงต่ำกว่าเกิน 10 %",
   _wO77 < 0.8 * _wS77 and _sO77 < 0.9 * _sS77, f"ยุบ {_wO77:.3f} / {_wS77:.3f} มม. · ความเค้น {_sO77:.1f} / {_sS77:.1f} MPa")
ok("2.77 … กติกาใหม่ (ศูนย์เฉือน + การบิดงอ แรงลงที่แนวศูนย์ถ่วง): ยุบและความเค้นกลางช่วงไม่ต่ำกว่าโมเดลแผ่น และสูงกว่าไม่เกิน 35 % / 50 %",
   _wS77 <= _wB77 <= 1.35 * _wS77 and _sS77 <= _sB77 <= 1.5 * _sS77,
   f"ยุบ {_wB77:.3f} / {_wS77:.3f} มม. · ความเค้น {_sB77:.1f} / {_sS77:.1f} MPa ({_time77.time() - _t077:.0f} วินาที)")
_rb77 = [b_ for b_ in _mB77.beams if b_.group == "rail"]
ok("2.77 … รางที่ซ้อนใต้คานขวาง: คิดศูนย์เฉือนสองแกนและการบิดงอ มุมหมุนยังผูกกับจุดต่อ (ไม่ใช้กติกาเอวงอได้) · ปิดสวิตช์แล้วไม่คิดทั้งสองอย่าง",
   all(b_.sc == (b_.sec.ys, b_.sec.zs) and b_.warp and b_.own == (0, 0) and b_.mem >= 0 and b_.kth == 0 for b_ in _rb77)
   and len({b_.mem for b_ in _rb77}) == 2 and all(b_.sc == (0.0, 0.0) and not b_.warp for b_ in _mO77.beams if b_.group == "rail"))

# โมเดลกระบะ: กติกาใหม่จากส่วนสร้างโมเดล
def _own77(m_, bs_):
    """ชิ้นเอว/ขาตั้งงอได้: มุมบิดและมุมหมุนดัดเป็นของคานเอง (own = 7) ทุกปลายท่อน ยกเว้นปลายที่กติการอยต่อ (body._joints) ผูกไว้
    ซึ่งต้องเป็นจุดที่มีชิ้นอื่นหรือตัวต่อแข็งมาต่อจริง (ไม่มีการผูกกลางชิ้น)"""
    at_ = {}
    for b_ in m_.beams:
        for n_ in (b_.n1, b_.n2):
            at_.setdefault(n_, set()).add(-1 if b_.rigid else (b_.group, b_.mem))
    return (len(bs_) > 0 and any(b_.own == (7, 7) for b_ in bs_)
            and all(b_.own[e_] == 7 or len(at_[n_]) > 1 for b_ in bs_ for e_, n_ in enumerate((b_.n1, b_.n2))))


_mf77, _mt77 = body.build(_sp75)
_ed77 = [b_ for b_ in _mf77.beams if b_.group == "edge" and not b_.rigid]
_rl77 = [b_ for b_ in _mf77.beams if b_.group == "rail" and not b_.rigid]
ok("2.77 พื้นเรียบตั้งต้น: คานขอบแบบรางใช้กติกาเอวงอได้ + การบิดงอ · จุดที่เชื่อมกับพื้นเคลื่อนตามแนวแกนตามค่า ω ของจุดนั้น",
   len(_ed77) > 20 and all(b_.kth > 0 and b_.warp and b_.mem >= 0 and b_.om != 0.0 and len(b_.jt) == 3 and b_.leg > 0
                           and abs(b_.jt[0] + 2 * b_.jt[1] + b_.jt[2] - b_.sec.J) < 1e-9 * b_.sec.J for b_ in _ed77)
   and _own77(_mf77, _ed77) and sum(b_.own == (7, 7) for b_ in _ed77) > len(_ed77) // 2
   and _mt77["inner"]["leg"] >= len(_ed77), f"คานขอบ {len(_ed77)} ท่อน · {len({b_.mem for b_ in _ed77})} ชิ้น · inner {_mt77['inner']}")
ok("2.77 พื้นเรียบตั้งต้น: คานยาวเหล็กฉากที่ซ้อนใต้คานขวางคงแบบเดิม (แรงผ่านศูนย์เฉือน) และมีคำเตือนในข้อสมมติว่าผลอาจต่ำกว่าจริง ไม่ใช่เกณฑ์ตัดสิน",
   all(b_.own == (0, 0) and not b_.warp and b_.sc == (0.0, 0.0) and b_.mem < 0 for b_ in _rl77) and _mt77["stacked_angle"] is True
   and any(a_.get("k") == "stacked_angle" and "ไม่ใช่เกณฑ์ตัดสิน" in a_["t"] and "สูงกว่าที่โปรแกรมแสดง" in a_["t"] for a_ in res["flat"]["assumptions"])
   and not any(a_.get("k") == "stacked_angle" for a_ in res["dump"]["assumptions"] + res["trailer"]["assumptions"]))
ok("2.77 ข้อสมมติในผลบอกกติกาเอว/ขาตั้งงอได้ (k = 3D/h) การบิดงอ (ปลายชิ้นบิดงอได้อิสระ) และว่าเทียบกับโมเดลแผ่นของโปรแกรมเอง ยังไม่ได้ทวนกับผลวัดจริง",
   any(a_.get("k") == "shear_centre" and "3D/h" in a_["t"] and "ยังไม่ได้ทวนกับผลวัดจริง" in a_["t"] and "แนวเอว/ขาตั้ง" in a_["t"]
       for a_ in res["flat"]["assumptions"])
   and any(a_.get("k") == "warping" and "บิดงอได้อิสระ" in a_["t"] and "ยังไม่ได้ทวนกับผลวัดจริง" in a_["t"] for a_ in res["flat"]["assumptions"])
   and not any(a_.get("k") in ("warping", "shear_centre") for a_ in res["trailer"]["assumptions"]))
_lb77 = [c_ for cs_ in res["flat"]["cases"] for c_ in cs_["checks"] if c_["key"] == "leg_bend"]
ok("2.77 ความเค้นดัดเฉพาะที่ของเอว/ขาตั้งเป็นแถวข้อมูล ไม่นำมาตัดสิน (สถานะ info ทุกแถว มีคำอธิบาย) และไม่อยู่ในผลตัดสินของงาน",
   len(_lb77) > 0 and all(c_["status"] == "info" and "ไม่นำมาตัดสิน" in c_["what"] and "ไม่ใช้ตัดสิน" in c_.get("sub", "") and c_["value"] > 0 for c_ in _lb77)
   and res["flat"]["worst"].get("key") != "leg_bend", f"{len(_lb77)} แถว · สูงสุด {max(c_['value'] for c_ in _lb77):.0f} MPa" if _lb77 else "ไม่มีแถว")
_ss77 = dict(_sp75, rails=dict(_sp75["rails"], sec="channel 100x50x3"))               # คานยาวรางซ้อนใต้คานขวาง
_ms77, _mts77 = body.build(_ss77)
_mc77, _mtc77 = body.build(_sc75)                                                      # คานยาวรางเชื่อมติดพื้น
_ma77, _mta77 = body.build(_sa75)                                                      # คานยาวเหล็กฉากเชื่อมติดพื้น
_af77 = body.build(dict(_sp75, rails=dict(_sp75["rails"], sec="angle 100x75x6 @180", stacked=False)))[0]
_rr77 = lambda m_: [b_ for b_ in m_.beams if b_.group == "rail" and not b_.rigid]      # noqa: E731
ok("2.77 โมเดลกระบะ คานยาวรางซ้อนใต้คานขวาง: คิดศูนย์เฉือนและการบิดงอ ไม่มีคำเตือนเหล็กฉาก · คานยาวรางเชื่อมติดพื้น: เลื่อนให้เอวตรงแนวที่กรอก เอวงอได้",
   all(b_.sc == (b_.sec.ys, b_.sec.zs) and b_.warp and b_.own == (0, 0) for b_ in _rr77(_ms77)) and _mts77["inner"]["stacked_sc"] == len(_rr77(_ms77)) > 0
   and not _mts77["stacked_angle"] and all(b_.kth > 0 and b_.warp and b_.om != 0.0 for b_ in _rr77(_mc77)) and _own77(_mc77, _rr77(_mc77))
   and _mtc77["attach"] == _mta77["attach"] > _mt77["attach"] and abs(_cy75(_mc77, "rail")[2] - _cy75(_mc77, "rail")[0]) < 1e-6,
   f"ซ้อน {_mts77['inner']} · ติดพื้น {_mtc77['inner']}")
ok("2.77 โมเดลกระบะ คานยาวเหล็กฉากเชื่อมติดพื้น: ขาตั้งงอได้ คิดศูนย์เฉือนสองแกน ไม่มีการบิดงอ · ฉากที่ขานอนอยู่บน (@180): คงกติการุ่น 2.75",
   all(not b_.warp and b_.sc == (b_.sec.ys, b_.sec.zs) and b_.kth > 0 for b_ in _rr77(_ma77)) and _own77(_ma77, _rr77(_ma77))
   and all(b_.own == (0, 0) and b_.kth == 0 and b_.sc == (b_.sec.ys, 0.0) and not b_.jt for b_ in _rr77(_af77)) and len(_rr77(_af77)) > 0)
_trm77, _tr77 = body.build({"kind": "trailer"})
ok("2.77 หางลากตั้งต้น (กล่องและหน้าตัดประกอบล้วน): ไม่มีคานใดมีองศาอิสระภายใน ไม่มีสปริงรอยต่อหรือจุดยึดการบิดงอ ผลจึงเท่าเดิม",
   _tr77["inner"] == {"warp": 0, "leg": 0, "stacked_sc": 0, "joints": 0} and not _trm77.joints and not _trm77.inner_held
   and all(b_.own == (0, 0) for b_ in _trm77.beams), str(_tr77["inner"]))
_n77a, _rn77a, _tn77a = _run75(_sa75, True, True)
_n77s, _rn77s, _tn77s = _run75(_ss77, True, True)
_el75.LEG_FLEX = _el75.WARPING = False
try:
    _o77s = _run75(_ss77, True, True)[0]
finally:
    _el75.LEG_FLEX = _el75.WARPING = True
_n77f = {c_["key"]: c_ for c_ in res["flat"]["cases"]}
ok("2.77 คานยาวเหล็กฉากบางเชื่อมติดพื้น: ความเค้นคานยาวขณะวิ่งและเข้าโค้งสูงกว่ากติการุ่น 2.75 เกิน 10 % (เดิมออกทางต่ำ) และคานไม่บิดผิดธรรมชาติ",
   all(val(_n77a[k_], "rail", "stress") > 1.1 * val(_na75[k_], "rail", "stress") for k_ in ("road", "corner")) and _tn77a < 3.0,
   f"ขณะวิ่ง {val(_n77a['road'], 'rail', 'stress'):.1f} / {val(_na75['road'], 'rail', 'stress'):.1f} MPa · พื้นที่แนวคานหมุนสูงสุด {_tn77a:.2f}°")
ok("2.77 คานยาวรางซ้อนใต้คานขวาง: ความเค้นคานยาวขณะวิ่งสูงกว่ากติการุ่น 2.75 เกิน 1.5 เท่า (เดิมไม่มีแรงบิดในราง)",
   val(_n77s["road"], "rail", "stress") > 1.5 * val(_o77s["road"], "rail", "stress") and _tn77s < 3.0,
   f"{val(_n77s['road'], 'rail', 'stress'):.1f} / {val(_o77s['road'], 'rail', 'stress'):.1f} MPa · บิด {_tn77s:.2f}°")
ok("2.77 พื้นเรียบตั้งต้น (คานยาวเหล็กฉากซ้อน — ไม่ปรับ): ความเค้นคานยาวขณะวิ่งและเข้าโค้งต่างจากกติการุ่น 2.75 ไม่เกิน 10 % และผลตัดสินของงานเท่าเดิม",
   all(abs(val(_n77f[k_], "rail", "stress") - val(_n75[k_], "rail", "stress")) <= 0.10 * val(_n75[k_], "rail", "stress") for k_ in ("road", "corner"))
   and res["flat"]["status"] == _rn75["status"],
   f"ขณะวิ่ง {val(_n77f['road'], 'rail', 'stress'):.1f} / {val(_n75['road'], 'rail', 'stress'):.1f} MPa")


# ตัวแก้สมการ: เกณฑ์ "โมเดลไม่มั่นคง" เทียบ pivot กับค่าทแยงเดิมขององศาอิสระตัวเดียวกัน (เดิมเทียบกับค่าสูงสุดของทั้งเมทริกซ์
# ซึ่งปนหน่วยแรงกับโมเมนต์ — ความแข็งจากการบิดงอของท่อนสั้นใหญ่กว่าความแข็งตามแนวของจุดอ่อน ๆ ถึง 10¹³ เท่าโดยโมเดลไม่ได้ผิด)
def _stab77(fixes_):
    m_ = _M75()
    ns_ = [m_.node(100.0 * i_, 0.0, 0.0) for i_ in range(11)]
    for i_ in range(10):
        m_.beam(ns_[i_], ns_[i_ + 1], _sx75.parse("box 50x50x2.3"), _MT75, "b")
    for n_, d_ in fixes_:
        m_.fix(ns_[n_], d_)
    m_.case("p").node_forces.append((ns_[5], (0.0, 0.0, -100.0, 0.0, 0.0, 0.0)))
    try:
        solver.solve(m_)
        return True
    except solver.Unstable:
        return False


ok("2.77 ตัวแก้สมการ: คานที่ยึด x y z สองปลาย (ยังหมุนรอบแกนตัวเองได้) และคานที่ยึด x y z ปลายเดียว ต้องแจ้งว่าไม่มั่นคง · ยึดแน่นปลายเดียวแก้ได้",
   not _stab77([(0, "x y z"), (10, "x y z")]) and not _stab77([(0, "x y z")]) and _stab77([(0, "x y z rx ry rz")]))
_p177 = body.analyze({"kind": "flat", "mesh": 100, "pallets": [{"kg": 2000, "x": 1335, "a": 1200, "b": 1000}]}, detail=False, bounds=False)
ok("2.77 ตัวแก้สมการ: พื้นเรียบวางพาเลทใบเดียว (โมเดลที่มีความแข็งจากการบิดงอของท่อนสั้น) แก้ได้ ไม่แจ้งว่าไม่มั่นคงผิด ๆ",
   _p177["status"] in ("pass", "warn", "fail") and all(c_["unbalance"] < 0.01 for c_ in _p177["cases"] if "unbalance" in c_), _p177["status"])

# โมเดลแบบไม่มีองศาอิสระภายในของคาน — ใช้เทียบกับ CalculiX และส่งออกไฟล์ .inp (ไฟล์ CalculiX ไม่มีกติกาเหล่านี้)
_md77, _mtd77 = body.build({"kind": "dump", "mesh": 100})
_mp77, _mtp77 = body.build({"kind": "dump", "mesh": 100}, inner_dofs=False)
ok("2.77 body.build(inner_dofs=False): ไม่มีคานใดมีองศาอิสระภายใน (ดั้มพ์และพื้นเรียบ) จำนวนจุดของตัวแก้เท่าโมเดล · ค่าตั้งต้นมี",
   _mtd77["inner"]["leg"] > 0 and _mtp77["inner"] == {"warp": 0, "leg": 0, "stacked_sc": 0, "joints": 0}
   and not _mp77.joints and not _mp77.inner_held
   and all(b_.own == (0, 0) and not b_.warp and b_.kth == 0 for b_ in _mp77.beams)
   and solver._assemble(_mp77)["nn"] == len(_mp77.coords) and solver._assemble(_md77)["nn"] > len(_md77.coords)
   and _mtp77["attach"] == _mtd77["attach"] and body.build(_sp75, inner_dofs=False)[1]["inner"]["leg"] == 0,
   f"ตั้งต้น {_mtd77['inner']} · ไม่มีองศาอิสระภายใน {_mtp77['inner']}")
import inspect as _insp77                                                # noqa: E402
from rrs_cae import service as _svc77                                    # noqa: E402
ok("2.77 หน้า \"ตรวจซ้ำด้วย CalculiX\" และไฟล์ .inp ที่ส่งออก สร้างโมเดลแบบที่ CalculiX แทนได้ (inner_dofs=False) และบอกไว้ในผล",
   "inner_dofs=False" in _insp77.getsource(_svc77.fea_ccx) and "inner_dofs=False" in _insp77.getsource(_svc77.fea_inp)
   and '"note": note' in _insp77.getsource(_svc77.fea_ccx))
if ccx:
    from rrs_cae.db import repo as _repo77                               # noqa: E402
    _dd77 = _repo77.DATA_DIR
    with tempfile.TemporaryDirectory() as tmp:
        _repo77.DATA_DIR = Path(tmp)                  # งานของ CalculiX ลงโฟลเดอร์ชั่วคราว ไม่แตะข้อมูลของโปรแกรม
        _con77 = _repo77.connect(Path(tmp) / "t.db")
        try:
            _repo77.init(_con77)
            _cx77 = _svc77.fea_ccx(_con77, {"kind": "flat", "mesh": 100}, "road")
            _ct77 = _svc77.fea_ccx(_con77, {"kind": "trailer", "mesh": 100}, "uniform")
        finally:
            _con77.close()
            _repo77.DATA_DIR = _dd77
    _ir77 = [q_ for q_ in _cx77["rows"] if q_.get("info") and "โมเดลเต็ม" in q_["what"]]
    _mx77 = next(q_ for q_ in _cx77["rows"] if q_["what"] == "ระยะเคลื่อนตัวสูงสุดทั้งโมเดล")
    ok("2.77 ตรวจซ้ำด้วย CalculiX (พื้นเรียบ ขณะวิ่ง): เทียบบนโมเดลแบบเดียวกัน ระยะเคลื่อนตัวต่างไม่เกิน 12 % · มีแถวข้อมูลของโมเดลเต็ม "
       "(ไม่นำมาเทียบ) และหมายเหตุว่าไม่ได้ตรวจกติกาคานรุ่น 2.77",
       abs(_mx77["diff_pct"]) < 12.0 and len(_ir77) == 1 and _ir77[0]["rrs"] > 0 and "ไม่ได้ตรวจกติกาคานของรุ่น 2.77" in _cx77["note"],
       f"ต่าง {_mx77['diff_pct']:+.1f} % · โมเดลเต็ม {_ir77[0]['rrs']:.2f} มม." if _ir77 else "ไม่มีแถวข้อมูล")
    ok("2.77 ตรวจซ้ำด้วย CalculiX (หางลาก — ไม่มีคานที่ใช้กติกาใหม่): ไม่มีแถวข้อมูลเพิ่มและไม่มีหมายเหตุ",
       _ct77["note"] == "" and not any("โมเดลเต็ม" in q_["what"] for q_ in _ct77["rows"]))
else:
    print("  ข้าม  ไม่มี ccx ในเครื่องนี้ (ตรวจซ้ำด้วย CalculiX บนโมเดลแบบไม่มีองศาอิสระภายใน)")

# ---- รุ่น 2.77: รอยต่อที่ชิ้นหนึ่งเชื่อมชนเอว/ขาตั้งของชิ้นที่เอว/ขาตั้งงอได้ (body._joints · Model.joints)
print("\n[2.77] รอยต่อปลายคาน: ชิ้นที่เชื่อมชนเอว/ขาตั้งของราง-ฉากที่เชื่อมติดพื้น (คานยื่นข้าง · ปลายคานขวาง)")
# ตัวแก้: สปริงของรอยต่อระหว่างมุมหมุนของปลายคาน a (เป็นของคานเอง) กับมุมบิดของคาน b ที่ถูกจับไว้
#   = คานยื่นที่โคนเป็นสปริงหมุน k:  δ_ปลาย = P·L³/(3EI) + P·L/(G·As) + P·L²/k
_jsec = _sx75.parse("box 60x40x3")
_jL, _jP, _jk = 500.0, 1000.0, 4.0e7
_jm = _M75()
_jn0, _jn1, _jn2 = _jm.node(0, 0, 0), _jm.node(0, _jL, 0), _jm.node(200.0, 0, 0)
_ja = _jm.beam(_jn0, _jn1, _jsec, _MT75, "cross")
_jb = _jm.beam(_jn0, _jn2, _sx75.parse("channel 100x50x4"), _MT75, "rail")
_jm.beams[_ja].mem, _jm.beams[_ja].own = 0, (4, 0)
_jm.beams[_jb].mem, _jm.beams[_jb].own, _jm.beams[_jb].kth = 1, (1, 1), 1.0
_jm.joints.append((_jn0, _ja, _jb, _jk))
_jm.fix(_jn0, "x y z rx ry rz")
_jm.fix(_jn2, "x y z rx ry rz")
_jm.hold_twist(1, _jn0)
_jm.hold_twist(1, _jn2)
_jm.case("p").force(_jn1, fz=-_jP)
_jr = solver.solve(_jm)["p"]
_jE, _jG = _MT75["E"], _MT75["E"] / (2 * (1 + _MT75["nu"]))
_jref = _jP * _jL ** 3 / (3 * _jE * _jsec.Iy) + _jP * _jL / (_jG * _jsec.Asz) + _jP * _jL ** 2 / _jk
near("2.77 ตัวแก้: คานยื่นที่โคนต่อผ่านสปริงของรอยต่อ — ระยะตกที่ปลาย = PL³/3EI + PL/GAs + PL²/k", -float(np.asarray(_jr["u"], float).reshape(-1, 6)[_jn1, 2]), _jref, 0.2)
ok("2.77 ตัวแก้: ส่วนของสปริงรอยต่อมีนัยในข้อทดสอบข้างบน (เกิน 1 ใน 4 ของระยะตก) และโมเดลสมดุล",
   _jP * _jL ** 2 / _jk > 0.25 * _jref and _jr["unbalance"] < 1e-6 * _jP, f"ส่วนของสปริง {_jP * _jL ** 2 / _jk:.3f} จาก {_jref:.3f} มม. · ไม่สมดุล {_jr['unbalance']:.1e}")
_jm.joints.clear()
try:
    solver.solve(_jm)
    _jun = False
except solver.Unstable:
    _jun = True
ok("2.77 ตัวแก้: เอาสปริงรอยต่อออก คานยื่นข้างบนเป็นกลไก (โคนหมุนอิสระ) — ตัวแก้แจ้งว่าโมเดลไม่มั่นคง", _jun)


def _outr77(rail_, out_, mode_, mesh_=25.0):
    """พื้น 1400×1500 หนา 3 มม. + คานยาวคู่ (เอว/ขาตั้งหันออกนอก เชื่อมติดพื้นที่ y = ±350) + คานขวางกล่อง 3 ตัวระหว่างคานยาว
    + คานยื่นข้าง 2 แนว (x = 450, 1050) จากเอวคานยาวถึงขอบพื้น · แรงกดลง 0.004 MPa ทั่วพื้น · รองรับใต้แนวคานยาว 4 จุด
    mode_ = "shell": คานยาวและคานยื่นเป็นแผ่นทั้งชิ้น ปลายคานยื่นเชื่อมกับเอวคานยาว (จุดร่วม) ปลายคานขวางกล่องเชื่อมกับเอวตลอดความลึก
            "beam": โมเดลคานตามกติกาของโปรแกรม (_attach_line + _inner_members + _joints) · "nojoint": เหมือนกันแต่ไม่มีรอยต่อ
    คืน (ปลายคานยื่นตกเทียบแนวคานยาว มม., ระยะยุบที่แนวคานยาวกลางช่วง มม., จำนวนรอยต่อ)"""
    rs_, os_, bx_ = _sx75.parse(rail_), _sx75.parse(out_), _sx75.parse("box 50x50x2.3")
    hr_, br_, tr_ = rs_.dims["h"], rs_.dims["b"], rs_.dims["t"]
    ho_, bo_, to_ = os_.dims["h"], os_.dims["b"], os_.dims["t"]
    L_, half_, tf_, yw_ = 1500.0, 700.0, 3.0, 350.0
    xin_, xo_, xs_ = (150.0, 750.0, 1350.0), (450.0, 1050.0), (150.0, 1350.0)
    zbr_, zbo_ = -(tf_ / 2 + hr_ - tr_ / 2), -(tf_ / 2 + ho_ - to_ / 2)
    wbo_, wbr_ = bo_ - to_ / 2, br_ - tr_ / 2
    sh_ = mode_ == "shell"
    nxo_ = max(2, int(round(wbo_ / mesh_)))
    fx_ = {(x_, sg_): [x_ - sg_ * wbo_ * k_ / nxo_ for k_ in range(nxo_ + 1)] for x_ in xo_ for sg_ in (1.0, -1.0)}   # ปีกชี้ −x ฝั่ง +y (ตรงกับโมเดลคาน)
    nyr_ = max(2, int(round(wbr_ / mesh_)))
    fy_ = {sg_: [sg_ * yw_ - sg_ * wbr_ * k_ / nyr_ for k_ in range(nyr_ + 1)] for sg_ in (1.0, -1.0)}
    gx_ = set(np.round(np.arange(0.0, L_ + 1e-6, mesh_), 6)) | set(xin_) | set(xo_) | set(xs_)
    gy_ = set(np.round(np.arange(-half_, half_ + 1e-6, mesh_), 6)) | {yw_, -yw_}
    if sh_:
        gx_ |= {round(v_, 6) for f_ in fx_.values() for v_ in f_}
        gy_ |= {round(v_, 6) for f_ in fy_.values() for v_ in f_}
    gx_, gy_ = sorted(gx_), sorted(gy_)
    m_ = _M75()
    for i_ in range(len(gx_) - 1):
        for j_ in range(len(gy_) - 1):
            m_.shell(m_.node(gx_[i_], gy_[j_], 0), m_.node(gx_[i_ + 1], gy_[j_], 0), m_.node(gx_[i_ + 1], gy_[j_ + 1], 0),
                     m_.node(gx_[i_], gy_[j_ + 1], 0), tf_, _MT75, "floor")
    lc_ = m_.case("p")
    for k_ in range(len(m_.shells)):
        lc_.shell_traction.append((k_, (0.0, 0.0, -0.004)))
    for x_ in xin_:
        for j_ in range(len(gy_) - 1):
            if gy_[j_] >= -yw_ - 1e-6 and gy_[j_ + 1] <= yw_ + 1e-6:
                m_.beam(m_.node(x_, gy_[j_], 0), m_.node(x_, gy_[j_ + 1], 0), bx_, _MT75, "cross", off=(0.0, 0.0, -(tf_ / 2 + bx_.z_top)))
    nj_ = 0
    if sh_:
        zr_ = {0.0, zbr_, zbo_}
        k_ = 1
        while -k_ * mesh_ > zbr_ + 0.4 * mesh_:
            if all(abs(-k_ * mesh_ - z_) > 0.3 * mesh_ for z_ in zr_):
                zr_.add(-k_ * mesh_)
            k_ += 1
        zr_ = sorted(zr_, reverse=True)
        zo_ = [z_ for z_ in zr_ if z_ >= zbo_ - 1e-9]
        for sg_ in (1.0, -1.0):
            f_ = fy_[sg_]
            for i_ in range(len(gx_) - 1):
                x0_, x1_ = gx_[i_], gx_[i_ + 1]
                for k_ in range(len(zr_) - 1):
                    m_.shell(m_.node(x0_, f_[0], zr_[k_]), m_.node(x1_, f_[0], zr_[k_]), m_.node(x1_, f_[0], zr_[k_ + 1]), m_.node(x0_, f_[0], zr_[k_ + 1]),
                             tr_, _MT75, "railshell")
                for k_ in range(len(f_) - 1):
                    m_.shell(m_.node(x0_, f_[k_], zbr_), m_.node(x1_, f_[k_], zbr_), m_.node(x1_, f_[k_ + 1], zbr_), m_.node(x0_, f_[k_ + 1], zbr_),
                             tr_, _MT75, "railshell")
                    if rs_.kind == "channel":      # ปีกบนแนบใต้พื้น ต่อกับพื้นเฉพาะที่แนวเอว
                        zt_ = -(tf_ + tr_) / 2
                        a0_ = m_.node(x0_, f_[k_], zt_) if k_ else m_.node(x0_, f_[0], 0.0)
                        a1_ = m_.node(x1_, f_[k_], zt_) if k_ else m_.node(x1_, f_[0], 0.0)
                        m_.shell(a0_, a1_, m_.node(x1_, f_[k_ + 1], zt_), m_.node(x0_, f_[k_ + 1], zt_), tr_, _MT75, "railshell")
            for x_ in xin_:                        # ปลายคานขวางกล่องเชื่อมกับเอวตลอดความลึกของกล่อง
                for z_ in zr_[1:]:
                    if -z_ <= tf_ / 2 + bx_.h + 1e-6:
                        m_.link(m_.find(x_, f_[0], 0.0), m_.find(x_, f_[0], z_), _MT75)
            ys_ = sorted([y_ for y_ in gy_ if sg_ * y_ >= yw_ - 1e-6], key=lambda v_: sg_ * v_)
            for x_ in xo_:                         # คานยื่นแบบราง: เอวอยู่ที่ x ปีกล่างและปลายเอวใช้จุดร่วมกับเอวคานยาว (= เชื่อมชน)
                f2_ = fx_[(x_, sg_)]
                for j_ in range(len(ys_) - 1):
                    y0_, y1_ = ys_[j_], ys_[j_ + 1]
                    for k_ in range(len(zo_) - 1):
                        m_.shell(m_.node(x_, y0_, zo_[k_]), m_.node(x_, y1_, zo_[k_]), m_.node(x_, y1_, zo_[k_ + 1]), m_.node(x_, y0_, zo_[k_ + 1]),
                                 to_, _MT75, "outshell")
                    for k_ in range(len(f2_) - 1):
                        m_.shell(m_.node(f2_[k_], y0_, zbo_), m_.node(f2_[k_], y1_, zbo_), m_.node(f2_[k_ + 1], y1_, zbo_), m_.node(f2_[k_ + 1], y0_, zbo_),
                                 to_, _MT75, "outshell")
                        zt_ = -(tf_ + to_) / 2
                        a0_ = m_.node(f2_[k_], y0_, zt_) if k_ else m_.node(x_, y0_, 0.0)
                        a1_ = m_.node(f2_[k_], y1_, zt_) if k_ else m_.node(x_, y1_, 0.0)
                        m_.shell(a0_, a1_, m_.node(f2_[k_ + 1], y1_, zt_), m_.node(f2_[k_ + 1], y0_, zt_), to_, _MT75, "outshell")
    else:
        for sg_, sq_ in ((1.0, _sx75.as_pair(rs_, True, False)), (-1.0, rs_)):
            for i_ in range(len(gx_) - 1):
                m_.beam(m_.node(gx_[i_], sg_ * yw_, 0), m_.node(gx_[i_ + 1], sg_ * yw_, 0), sq_, _MT75, "rail", off=(0.0, 0.0, -(tf_ / 2 + sq_.z_top)))
            ys_ = sorted([y_ for y_ in gy_ if sg_ * y_ >= yw_ - 1e-6], key=lambda v_: sg_ * v_)
            for x_ in xo_:
                for j_ in range(len(ys_) - 1):
                    m_.beam(m_.node(x_, ys_[j_], 0), m_.node(x_, ys_[j_ + 1], 0), os_, _MT75, "cross", off=(0.0, 0.0, -(tf_ / 2 + os_.z_top)))
        body._attach_line(m_)
        body._inner_members(m_)
        nj_ = body._joints(m_)
        if mode_ == "nojoint":
            m_.joints = []
    for sg_ in (1.0, -1.0):
        for x_ in xs_:
            m_.fix(m_.find(x_, sg_ * yw_, 0), "z")
    m_.fix(m_.find(xs_[0], yw_, 0), "x y")
    m_.fix(m_.find(xs_[0], -yw_, 0), "x")
    u_ = np.asarray(solver.solve(m_)["p"]["u"], float).reshape(-1, 6)
    w_ = lambda x_, y_: -float(u_[m_.find(x_, y_, 0), 2])
    return w_(xo_[0], half_) - w_(xo_[0], yw_), w_(750.0, yw_), nj_, m_


_t077 = _time77.time()
for _rl, _ot, _nm in (("channel 100x50x4", "channel 80x35x2.5", "คานยาวราง 100×50×4 · คานยื่นราง 80×35×2.5"),
                      ("angle 102x92x2", "channel 80x35x2.5", "คานยาวเหล็กฉากบาง 102×92×2 · คานยื่นราง 80×35×2.5")):
    _tS, _wS = _outr77(_rl, _ot, "shell")[:2]
    _tB, _wB, _nJ, _mJ = _outr77(_rl, _ot, "beam")
    _tN = _outr77(_rl, _ot, "nojoint")[0]
    _el75.LEG_FLEX = _el75.WARPING = False
    try:
        _tO, _wO, _nO = _outr77(_rl, _ot, "beam")[:3]
    finally:
        _el75.LEG_FLEX = _el75.WARPING = True
    ok(f"2.77 คานยื่นข้างเชื่อมชนเอวคานยาว ({_nm}): ปลายตกของโมเดลคาน ไม่ต่ำกว่าโมเดลแผ่น และสูงกว่าไม่เกิน 35 %",
       0.99 * _tS <= _tB <= 1.35 * _tS, f"โมเดลแผ่น {_tS:.3f} · โมเดลคาน {_tB:.3f} มม. ({100 * (_tB / _tS - 1):+.1f} %) · รอยต่อ {_nJ}")
    ok(f"2.77 {_nm}: กติการุ่น 2.75 (ผูกแน่น) ปลายตกต่ำกว่าโมเดลแผ่นกว่า 40 % · ไม่มีรอยต่อเลย สูงกว่ากว่า 50 % — สาเหตุที่ต้องมีสปริงของรอยต่อ",
       _tO < 0.6 * _tS and _tN > 1.5 * _tS and _nO == 0, f"2.75 {_tO:.3f} ({100 * (_tO / _tS - 1):+.1f} %) · ไม่มีรอยต่อ {_tN:.3f} ({100 * (_tN / _tS - 1):+.1f} %) · โมเดลแผ่น {_tS:.3f} มม.")
    near(f"2.77 {_nm}: ระยะยุบที่แนวคานยาวกลางช่วง โมเดลคานเทียบโมเดลแผ่น", _wB, _wS, 15.0)
    _ks = sorted({round(k_) for _, _, _, k_ in _mJ.joints})
    ok(f"2.77 {_nm}: รอยต่ออยู่เฉพาะจุดที่ชิ้นไม่ขนานกันมาพบชิ้นที่เอว/ขาตั้งงอได้ (โคนคานยื่น 4 จุด × สองทิศ + ปลายคานขวางกล่อง 6 จุด)",
       _nJ == 14 and len(_mJ.joints) == 14 and all(k_ > 0 for k_ in _ks), f"รอยต่อ {_nJ} · ค่า k {[f'{k_:.3g}' for k_ in _ks]}")
print(f"       (โมเดลเทียบคานยื่นข้าง 8 ครั้ง ใช้ {_time77.time() - _t077:.0f} วินาที)")

# สูตรของสปริงรอยต่อ: k = k_เอว × ความกว้างของชิ้นที่ชน × (h/c)³ · c = ความสูงเอว − ความลึกของชิ้นที่ชน (ไม่น้อยกว่า JOINT_CMIN × h)
_jr77, _jo77 = _sx75.parse("channel 100x50x4"), _sx75.parse("channel 80x35x2.5")
_jlf = _wp77.leg_flex(_jr77)
_jD = 200000.0 * 4.0 ** 3 / (12 * (1 - 0.09))
_jc = max(_jlf["hw"] - 80.0, body.JOINT_CMIN * _jlf["hw"])
_jkx = 3 * _jD / _jlf["hw"] * 35.0 * (_jlf["hw"] / _jc) ** 3
_jmm = _outr77("channel 100x50x4", "channel 80x35x2.5", "beam", 50.0)[3]
_jrl = [(n_, a_, b_, k_) for n_, a_, b_, k_ in _jmm.joints if _jmm.beams[b_].group == "rail" and _jmm.beams[a_].sec is _jo77 or
        (_jmm.beams[b_].group == "rail" and _jmm.beams[a_].sec.kind == "channel" and _jmm.beams[a_].group == "cross")]
ok("2.77 รอยต่อ: ค่าสปริงตามสูตร k_เอว·b·(h/c)³ ของคานยื่นราง 80×35×2.5 ที่ชนเอวราง 100×50×4 (c ไม่น้อยกว่า 0.2 ของความสูงเอว — ค่าของโปรแกรมเอง)",
   len(_jrl) == 4 and all(abs(k_ - _jkx) < 1e-6 * _jkx for _, _, _, k_ in _jrl) and body.JOINT_CMIN == 0.2,
   f"k = {_jkx:.4g} N·มม./เรเดียน · c = {_jc:.1f} มม. · รอยต่อ {len(_jrl)}")
_el75.LEG_FLEX = False
try:
    _jn0_ = body._joints(_jmm)
finally:
    _el75.LEG_FLEX = True
ok("2.77 รอยต่อ: ปิดสวิตช์เอว/ขาตั้งงอได้ หรือสร้างโมเดลแบบ inner_dofs=False = ไม่มีรอยต่อ (โมเดลแบบรุ่น 2.75 ผูกแน่นอยู่แล้ว)",
   _jn0_ == 0 and _jmm.joints == [] and body.build({"kind": "flat", "mesh": 150}, inner_dofs=False)[1]["inner"]["joints"] == 0
   and body.build({"kind": "flat", "mesh": 150})[1]["inner"]["joints"] > 0,
   f'พื้นเรียบตั้งต้น: รอยต่อ {body.build({"kind": "flat", "mesh": 150})[1]["inner"]["joints"]}')

_ja77 = " ".join(a_["t"] for a_ in body.analyze({"kind": "flat", "mesh": 150}, detail=False, bounds=False)["assumptions"] if a_.get("k") == "shear_centre")
ok("2.77 รอยต่อ: รายการสมมติฐานของผลบอกสปริงหมุนของรอยต่อ ว่าค่ากำหนดเป็นค่าของโปรแกรมเอง และบอกผลเทียบกับโมเดลแผ่น (ไม่ใช่ผลวัดจริง)",
   all(w_ in _ja77 for w_ in ("สปริงหมุนของรอยต่อ", "ค่าของโปรแกรมเอง", "คานยื่นข้าง", "โมเดลแผ่นของโปรแกรมเอง", "ยังไม่ได้ทวนกับผลวัดจริง")),
   _ja77[:60])
# ปลายคานขวางกล่องเชื่อมชนเอว/ขาตั้งของชิ้นตามยาว (โมเดลแผ่นแบบเชื่อม) — ระยะยุบที่แนวเชื่อม
_t077 = _time77.time()
for _txt, _grp, _nm in (("angle 102x92x2", "rail", "คานยาวเหล็กฉากบาง 102×92×2"), ("channel 99x68x2", "edge", "คานขอบรางบาง 99×68×2")):
    _wS = _floor77(_txt, True, _grp, 25.0, True)[0]
    _wB, _rB, _mB = _floor77(_txt, False, _grp, 25.0, True)
    _wN = _floor77(_txt, False, _grp)[0]
    near(f"2.77 {_nm} + ปลายคานขวางกล่องเชื่อมชนเอว/ขาตั้ง: ระยะยุบที่แนวเชื่อมของโมเดลคาน (มีสปริงรอยต่อ) เทียบโมเดลแผ่นแบบเชื่อม", _wB, _wS, 6.0)
    ok(f"2.77 {_nm}: สปริงรอยต่อทำให้ยุบน้อยลงกว่าตอนไม่มีรอยต่อ และไม่ต่ำกว่าโมเดลแผ่นแบบเชื่อมเกิน 1 %",
       _wB < _wN and _wB >= 0.99 * _wS and len(_mB.joints) == 8, f"มีรอยต่อ {_wB:.4f} · ไม่มีรอยต่อ {_wN:.4f} · โมเดลแผ่นแบบเชื่อม {_wS:.4f} มม. · รอยต่อ {len(_mB.joints)}")
print(f"       (โมเดลเทียบปลายคานขวางเชื่อมชนเอว 6 ครั้ง ใช้ {_time77.time() - _t077:.0f} วินาที)")

# ---- รุ่น 2.77: มุมหมุนดัดของชิ้นที่เอว/ขาตั้งงอได้ ณ จุดต่อกับขายึด (ตัวต่อแข็ง) และกับชิ้นที่ต่อเป็นแนวเดียวกัน (body._joints ข้อ 1 และ 3)
print("\n[2.77] รอยต่อ: ขายึดที่ต่อด้วยตัวต่อแข็ง และชิ้นที่ต่อเป็นแนวเดียวกันคนละหน้าตัด")


def _strip77(secs_, mode_, load_, mesh_=25.0):
    """แถบพื้น 1200×400 หนา 3 มม. + ชิ้นตามยาวหนึ่งแนวที่ y = 0 เชื่อมติดพื้น (secs_ = หน้าตัดของครึ่งหน้าและครึ่งหลัง) รองรับที่ปลายสองข้าง
    load_ = "bracket": ขายึดเป็นตัวต่อแข็งยาว 200 มม. ห้อยจากกลางช่วง แรงตามยาว 5 kN ที่ปลายขา (= โมเมนต์ 1 kN·ม. เข้าชิ้นตามยาว)
            "p": แรงกดลง 0.004 MPa ทั่วพื้น
    mode_ = "beam": กติกาของโปรแกรม · "free": เหมือนกันแต่คืนมุมหมุนดัดให้เป็นของคานเองทุกจุด (ไม่มีกติกาข้อ 1 และ 3) · "old": ปิดสวิตช์ = รุ่น 2.75
            "shell": ชิ้นตามยาว (ราง) เป็นแผ่นทั้งชิ้น ขายึดเชื่อมกับเอวตลอดความสูง
    คืน (ระยะเคลื่อนตามยาวของปลายขายึด หรือระยะยุบกลางช่วง มม., โมเดล)"""
    L_, hw_, tf_ = 1200.0, 200.0, 3.0
    sq_ = [_sx75.parse(s_) for s_ in secs_]
    sh_ = mode_ == "shell"
    gx_ = [float(v_) for v_ in np.arange(0.0, L_ + 1e-6, mesh_)]
    gy_ = {round(float(v_), 6) for v_ in np.arange(-hw_, hw_ + 1e-6, mesh_)}
    if sh_:
        h_, b_ = sq_[0].dims["h"], sq_[0].dims["b"]
        tt_ = [s_.dims["t"] for s_ in sq_]
        zb_, wb_ = -(tf_ / 2 + h_ - tt_[0] / 2), b_ - tt_[0] / 2
        ny_ = max(2, int(round(wb_ / mesh_)))
        fy_ = [wb_ * k_ / ny_ for k_ in range(ny_ + 1)]                 # ปีกชี้ +y (ตรงกับโมเดลคานของหน้าตัดที่ไม่กลับด้าน)
        gy_ |= {round(v_, 6) for v_ in fy_}
        nz_ = max(3, int(round(-zb_ / mesh_)))
        zr_ = [zb_ * k_ / nz_ for k_ in range(nz_ + 1)]
    gy_ = sorted(gy_)
    m_ = _M75()
    for i_ in range(len(gx_) - 1):
        for j_ in range(len(gy_) - 1):
            m_.shell(m_.node(gx_[i_], gy_[j_], 0), m_.node(gx_[i_ + 1], gy_[j_], 0), m_.node(gx_[i_ + 1], gy_[j_ + 1], 0),
                     m_.node(gx_[i_], gy_[j_ + 1], 0), tf_, _MT75, "floor")
    for i_ in range(len(gx_) - 1):
        x0_, x1_ = gx_[i_], gx_[i_ + 1]
        k2_ = 0 if x0_ < L_ / 2 - 1e-6 else 1
        if not sh_:
            m_.beam(m_.node(x0_, 0, 0), m_.node(x1_, 0, 0), sq_[k2_], _MT75, "rail", off=(0.0, 0.0, -(tf_ / 2 + sq_[k2_].z_top)))
            continue
        t_ = tt_[k2_]
        for k_ in range(nz_):
            m_.shell(m_.node(x0_, 0, zr_[k_]), m_.node(x1_, 0, zr_[k_]), m_.node(x1_, 0, zr_[k_ + 1]), m_.node(x0_, 0, zr_[k_ + 1]), t_, _MT75, "railshell")
        zt_ = -(tf_ + t_) / 2
        for k_ in range(ny_):
            m_.shell(m_.node(x0_, fy_[k_], zb_), m_.node(x1_, fy_[k_], zb_), m_.node(x1_, fy_[k_ + 1], zb_), m_.node(x0_, fy_[k_ + 1], zb_), t_, _MT75, "railshell")
            a0_ = m_.node(x0_, fy_[k_], zt_) if k_ else m_.node(x0_, 0.0, 0.0)      # ปีกบนแนบใต้พื้น ต่อกับพื้นเฉพาะที่แนวเอว
            a1_ = m_.node(x1_, fy_[k_], zt_) if k_ else m_.node(x1_, 0.0, 0.0)
            m_.shell(a0_, a1_, m_.node(x1_, fy_[k_ + 1], zt_), m_.node(x0_, fy_[k_ + 1], zt_), t_, _MT75, "railshell")
    lc_ = m_.case("p")
    tip_ = -1
    if load_ == "bracket":
        tip_ = m_.node(L_ / 2, 0, -200.0)
        m_.link(m_.find(L_ / 2, 0, 0), tip_, _MT75)
        if sh_:
            for z_ in zr_[1:]:
                m_.link(tip_, m_.find(L_ / 2, 0, z_), _MT75)
        lc_.force(tip_, fx=5000.0)
    else:
        for k_ in range(len(m_.shells)):
            if m_.shells[k_].group == "floor":
                lc_.shell_traction.append((k_, (0.0, 0.0, -0.004)))
    sw_ = (_el75.LEG_FLEX, _el75.WARPING)
    if mode_ == "old":
        _el75.LEG_FLEX = _el75.WARPING = False
    try:
        if not sh_:
            body._attach_line(m_)
            body._inner_members(m_)
            body._joints(m_)
            if mode_ == "free":
                for b_ in m_.beams:
                    if not b_.rigid and b_.kth > 0:
                        b_.own = (7, 7)
        m_.fix(m_.find(0, 0, 0), "x y z")
        m_.fix(m_.find(L_, 0, 0), "y z")
        m_.fix(m_.find(0, hw_, 0), "z")
        m_.fix(m_.find(L_, hw_, 0), "z")
        u_ = np.asarray(solver.solve(m_)["p"]["u"], float).reshape(-1, 6)
    finally:
        _el75.LEG_FLEX, _el75.WARPING = sw_
    return (float(u_[tip_, 0]) if load_ == "bracket" else -float(u_[m_.find(L_ / 2, 0, 0), 2])), m_


# ตัวแก้: ยึดการบิดงอแบบ "ทุกชุดจุดรองรับ" (hold_warp(..., "*")) ให้ผลเท่ากับยึดในชุดจุดรองรับนั้นเอง
_mh77 = _M75()
_nh77 = [_mh77.node(125.0 * i_, 0.0, 0.0) for i_ in range(9)]
for i_ in range(8):
    _kh77 = _mh77.beam(_nh77[i_], _nh77[i_ + 1], _sx75.parse("channel 100x50x5"), _MT75, "b")
    _mh77.beams[_kh77].mem, _mh77.beams[_kh77].warp = 0, True
_mh77.fix(_nh77[0], "x y z rx ry rz")
_mh77.fix(_nh77[0], "x y z rx ry rz", "other")
_mh77.hold_warp(0, _nh77[0], "*")
_mh77.case("p").node_forces.append((_nh77[-1], (0.0, 0.0, 0.0, 10000.0, 0.0, 0.0)))
_mh77.case("q", support="other").node_forces.append((_nh77[-1], (0.0, 0.0, 0.0, 10000.0, 0.0, 0.0)))
_rh77 = solver.solve(_mh77)
_ph77 = [float(np.asarray(_rh77[c_]["u"], float).reshape(-1, 6)[_nh77[-1], 3]) for c_ in ("p", "q")]
_sh77 = _sx75.parse("channel 100x50x5")
_Gh77 = _MT75["E"] / (2 * (1 + _MT75["nu"]))
_lh77 = math.sqrt(_Gh77 * _sh77.J / (_MT75["E"] * _wp77.props(_sh77)["Cw"]))
near('2.77 ตัวแก้: ยึดการบิดงอแบบทุกชุดจุดรองรับ ("*") — มุมบิดปลายรางยื่น = T/(GJ)·(L − tanh(λL)/λ) ในชุดจุดรองรับแรก', _ph77[0],
     10000.0 / (_Gh77 * _sh77.J) * (1000.0 - math.tanh(_lh77 * 1000.0) / _lh77), 0.1)
near("2.77 … และในชุดจุดรองรับอื่นได้ค่าเดียวกัน", _ph77[1], _ph77[0], 1e-6)

_t077 = _time77.time()
for _nm, _sc in (("ราง 100×50×4", "channel 100x50x4"), ("รางบาง 99×68×2", "channel 99x68x2")):
    _bS = _strip77((_sc, _sc), "shell", "bracket")[0]
    _bB, _mB = _strip77((_sc, _sc), "beam", "bracket")
    _bF = _strip77((_sc, _sc), "free", "bracket")[0]
    _bO = _strip77((_sc, _sc), "old", "bracket")[0]
    _iB = _mB.find(600.0, 0, 0)
    _eB = [b_.own[0 if b_.n1 == _iB else 1] for b_ in _mB.beams if not b_.rigid and _iB in (b_.n1, b_.n2)]
    _oB = [b_.own[1 if b_.n1 == _iB else 0] for b_ in _mB.beams if not b_.rigid and _iB in (b_.n1, b_.n2)]
    _hB = {(b_.mem, _iB, 2) for b_ in _mB.beams if not b_.rigid and _iB in (b_.n1, b_.n2)}
    ok(f"2.77 ขายึด (ตัวต่อแข็ง) บน{_nm}: ที่จุดนั้นมุมบิด มุมหมุนดัด และการบิดงอของรางผูกกับขายึด (จุดอื่นของรางยังเป็นของคานเอง)",
       len(_eB) == 2 and all(o_ == 0 for o_ in _eB) and all(o_ == 7 for o_ in _oB) and _hB <= _mB.inner_held.get("*", set()) and not _mB.joints,
       f"own ที่ขายึด {_eB} ปลายอีกด้าน {_oB}")
    ok(f"2.77 … โมเมนต์ 1 kN·ม. จากขายึด: ระยะเคลื่อนของปลายขายึดต่างจากโมเดลแผ่น (ขายึดเชื่อมกับเอวตลอดความสูง) ไม่เกิน −20 … +5 %",
       0.80 * _bS <= _bB <= 1.05 * _bS, f"คาน {_bB:.4f} แผ่น {_bS:.4f} ({100 * (_bB / _bS - 1):+.1f} %)")
    ok("2.77 … กติกาแบบรุ่น 2.75 แข็งเกิน (ต่ำกว่าโมเดลแผ่นเกิน 25 %) · ถ้าไม่มีกติกาของขายึด โมเมนต์ไม่เข้าราง (เคลื่อนมากกว่าโมเดลแผ่นเกิน 50 เท่า)",
       _bO < 0.75 * _bS and _bF > 50 * _bS, f"2.75 {_bO:.4f} ({100 * (_bO / _bS - 1):+.1f} %) · ไม่มีกติกา {_bF:.2f} มม.")
_pr77 = ("channel 100x50x4", "channel 100x50x6")
_cS = _strip77(_pr77, "shell", "p")[0]
_cB, _mC = _strip77(_pr77, "beam", "p")
_cF = _strip77(_pr77, "free", "p")[0]
_c1 = _strip77((_pr77[0], _pr77[0]), "beam", "p")[0]
_c2 = _strip77((_pr77[1], _pr77[1]), "beam", "p")[0]
_iC = _mC.find(600.0, 0, 0)
_eC = [b_.own[0 if b_.n1 == _iC else 1] for b_ in _mC.beams if not b_.rigid and _iC in (b_.n1, b_.n2)]
ok("2.77 รางสองความหนาต่อเป็นแนวเดียวกัน (คนละชิ้น): ที่รอยต่อ มุมหมุนดัดทั้งสองแกนของทั้งสองชิ้นใช้มุมหมุนของจุดต่อ (ความลาดต่อเนื่อง) มุมบิดยังเป็นของคานเอง",
   len(_eC) == 2 and all(o_ == 1 for o_ in _eC) and len({b_.mem for b_ in _mC.beams if not b_.rigid}) == 2, f"own ที่รอยต่อ {_eC}")
ok("2.77 … ระยะยุบกลางช่วงอยู่ระหว่างรางบางทั้งเส้นกับรางหนาทั้งเส้น และสูงกว่าโมเดลแผ่นไม่เกิน 30 % (ไม่ต่ำกว่า)",
   _c2 < _cB < _c1 and _cS <= _cB <= 1.30 * _cS, f"คาน {_cB:.4f} · บางทั้งเส้น {_c1:.4f} · หนาทั้งเส้น {_c2:.4f} · แผ่น {_cS:.4f} ({100 * (_cB / _cS - 1):+.1f} %)")
ok("2.77 … ถ้าปล่อยมุมหมุนดัดไว้ รอยต่อเป็นข้อหมุน (ยุบมากกว่าเกิน 20 เท่า)", _cF > 20 * _cB, f"{_cF:.2f} มม. เทียบ {_cB:.4f}")
_cX, _mX = _strip77(("channel 100x50x4", "box 100x50x3.2"), "beam", "p")
_iX = _mX.find(600.0, 0, 0)
_eX = sorted(b_.own[0 if b_.n1 == _iX else 1] for b_ in _mX.beams if not b_.rigid and _iX in (b_.n1, b_.n2))
ok("2.77 รางต่อกับกล่องเป็นแนวเดียวกัน: ปลายรางที่รอยต่อใช้มุมหมุนดัดของจุดต่อ (กล่องเป็นชิ้นธรรมดา) และโมเดลไม่เป็นข้อหมุน",
   _eX == [0, 1] and _cX < 2.0 * _c1, f"own {_eX} · ยุบ {_cX:.4f} มม.")
print(f"       (โมเดลเทียบขายึดและรอยต่อแนวเดียวกัน ใช้ {_time77.time() - _t077:.0f} วินาที)")

# โมเดลของโปรแกรม: คันลากที่คานยาวเป็นรางเชื่อมติดพื้น — แขนลากต่อกับคานยาวด้วยตัวต่อแข็ง โมเมนต์ต้องเข้าคานยาว
_spT = {"kind": "trailer", "rails": {"sec": "channel 150x75x4.5"}, "mesh": 150}
_mT, _meT = body.build(_spT)
_lkT = {n_ for b_ in _mT.beams if b_.rigid for n_ in (b_.n1, b_.n2)}
_rlT = [b_ for b_ in _mT.beams if not b_.rigid and b_.group == "rail"]
_onT = [b_.own[e_] for b_ in _rlT for e_, n_ in enumerate((b_.n1, b_.n2)) if n_ in _lkT]
ok("2.77 คันลากคานยาวแบบราง: คานยาวเป็นชิ้นที่เอวงอได้ และทุกจุดที่มีตัวต่อแข็ง (แขนลาก ชุดช่วงล่าง) หน้าตัดผูกกับจุดต่อ + ยึดการบิดงอ",
   _meT["inner"]["leg"] >= len(_rlT) > 0 and len(_onT) > 0 and all(o_ == 0 for o_ in _onT) and any(b_.own == (7, 7) for b_ in _rlT)
   and len(_mT.inner_held.get("*", ())) > 0, f"ปลายท่อนที่จุดต่อแข็ง {len(_onT)} · ยึดการบิดงอ {len(_mT.inner_held.get('*', ()))} จุด")


def _grp77(sp_, free_=False):
    """ความเค้นคานสูงสุดรายกลุ่ม (ทุกกรณีโหลด) ของแบบ sp_ · free_: คืนมุมหมุนของคานเอวงอได้ให้เป็นของคานเองทุกจุด (ไม่มีกติกาที่จุดต่อ)"""
    m_, _ = body.build(sp_)
    if free_:
        for b_ in m_.beams:
            if not b_.rigid and b_.kth > 0:
                b_.own = (7, 7)
        m_.inner_held.pop("*", None)
    r_ = solver.solve(m_)
    o_ = {}
    for i_, b_ in enumerate(m_.beams):
        if not b_.rigid:
            o_[b_.group] = max(o_.get(b_.group, 0.0), max(float(c_["beam_stress"][i_]) for c_ in r_.values()))
    return o_


_gN = _grp77(_spT)
_gF = _grp77(_spT, True)
_el75.LEG_FLEX = _el75.WARPING = False
try:
    _gO = _grp77(_spT)
finally:
    _el75.LEG_FLEX = _el75.WARPING = True
ok("2.77 … ความเค้นของชิ้นที่ไม่ใช่ราง (คานขวาง คานขอบ คานกลาง แขนลาก) ต่างจากกติการุ่น 2.75 ไม่เกิน 20 % — โมเมนต์จากแขนลากเข้าคานยาวได้",
   all(abs(_gN[g_] / _gO[g_] - 1) <= 0.20 for g_ in ("cross", "edge", "spine", "drawbar")),
   " · ".join(f"{g_} {_gO[g_]:.0f}→{_gN[g_]:.0f}" for g_ in ("cross", "edge", "spine", "drawbar", "rail")))
ok("2.77 … ถ้าไม่มีกติกาที่จุดต่อ โมเมนต์จากแขนลากไม่เข้าคานยาว ไปลงคานขอบหน้าแทน (ความเค้นคานขอบเกิน 1.5 เท่า)",
   _gF["edge"] > 1.5 * _gN["edge"], f"คานขอบ {_gN['edge']:.0f} → {_gF['edge']:.0f} MPa")

print(f"\n{'=' * 72}\nผ่าน {len(PASS)} ข้อ ไม่ผ่าน {len(FAIL)} ข้อ")
for x in FAIL:
    print("  ไม่ผ่าน:", x)
sys.exit(1 if FAIL else 0)
