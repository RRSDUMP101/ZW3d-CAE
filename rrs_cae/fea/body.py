"""สร้างโมเดลโครงสร้างกระบะจากค่าไม่กี่ตัว แล้ววิเคราะห์และตัดสินผล

ผู้ใช้กรอกขนาด หน้าตัด ความหนา และน้ำหนักบรรทุก — โปรแกรมแบ่ง Mesh ใส่จุดรองรับ ใส่โหลด
แก้สมการ และสรุปผ่าน/ไม่ผ่านเอง ไม่ต้องตั้ง Study ทีละขั้น

พิกัด: x ตามยาว (0 = หน้ากระบะ บวกไปท้าย) · y ตามขวาง (0 = กึ่งกลาง) · z ขึ้น (0 = กึ่งกลางความหนาพื้น)

ชนิดงาน (kind)
  dump     กระบะดั้มพ์: วิ่งบนถนน (นั่งบนเฟรมล่าง) และตอนเริ่มยก (บานพับท้าย + หัวกระบอก)
  flat     กระบะพื้นเรียบ: นั่งบนจุดยึดกับแชสซี
  trailer  หางลาก: หัวลาก (ลูกบอล) + ขาแขวนแหนบ
"""
from __future__ import annotations

import copy
import math
import time

import numpy as np

from . import advanced
from . import cancel
from . import plate_nl
from . import sections as sx
from . import tipping
from .model import Model, material
from .solver import Unstable, solve
from .specver import SPEC_VERSION, migrate_saved  # noqa: F401  (migrate_saved ใช้ที่ repo เมื่ออ่านแบบจากทะเบียน)

G = 9810.0          # มม./วินาที²

MATERIALS = {
    # name: E MPa, nu, kg/m³, fy MPa
    "SS400": (206000, 0.30, 7850, 245),
    "SS490": (206000, 0.30, 7850, 285),
    "SM490A": (206000, 0.30, 7850, 325),
    "S355JR": (210000, 0.30, 7850, 355),
    "S500MC": (210000, 0.30, 7850, 500),
    "S700MC": (210000, 0.30, 7850, 700),
    "AL5052_H32": (70000, 0.33, 2680, 160),      # ASTM B209 ค่าขั้นต่ำ
}

LIMITS = {"sf": 1.5, "floor_ratio": 150.0, "beam_ratio": 250.0, "cantilever_ratio": 125.0}
# แรงกดลูกบอลของหางลาก (% ของน้ำหนักรวม) ตามข้อกำหนดของโรงงาน (2.14): 10–15 % · ช่องที่ไม่กรอก = ค่ามาตรฐานนี้
BALL_MIN, BALL_MAX = 10.0, 15.0

GROUP_LABEL = {
    "floor": "แผ่นพื้น", "cross": "คานขวาง/กระดูกรองพื้น", "rail": "คานยาว", "edge": "คานขอบพื้น",
    "spine": "คานกลางใต้พื้น", "inner": "คานยาวคู่ในใต้พื้น", "lower": "คานขวางล่าง (ระดับคานยาว)",
    "rib": "กระดูกพื้นตามยาว",
    "side": "ฝาข้าง", "front": "หน้าโปร", "top": "ขอบบนฝา", "post": "เสาฝา",
    "cyl": "คานรับหัวกระบอก", "drawbar": "คันลาก", "link": "ตัวต่อ",
    "chassis": "แชสซีรถ (ไม่ตัดสิน)", "mount": "จุดยึด",
    "box_skin": "แผ่นผนังตู้", "box_post": "เสาผนังตู้", "box_top": "ขอบบนผนังตู้",
}
LUMP = "อุปกรณ์/สี/อื่น ๆ"            # กลุ่มน้ำหนักที่กรอกเพิ่ม (ไม่ได้คิดกำลัง) ใน Model.mass_by_group

# คานขวางเพิ่มเฉพาะตัว (cross.more — รุ่น 2.36): แต่ละตัวมีตำแหน่ง หน้าตัด และช่วงของตัวเอง (โครงพื้นกระบะดั้มพ์จริง:
# คานขวางระหว่างคานยาวไม่กี่ตัว + คานยื่นจากคานยาวออกไปรับขอบพื้น) · คานขวางชุดหลัก (cross.x / ระยะห่างเท่ากัน) ยังเป็นขนาดเดียวทุกตัว
CROSS_SPAN = {"full": "เต็มความกว้างพื้น", "in": "ระหว่างคานยาว", "out": "คานยื่นจากคานยาวถึงขอบพื้น (ซ้ายและขวา)"}
LIFT_TYPE = {"cyl": "กระบอกดันตรง", "scissor": "ชุดยกแบบกรรไกร/คานงัดใต้พื้น"}
# กลไกชุดยกแบบกรรไกร (2.38) — ตำแหน่งสลักตอนกระบะวางราบ: x = มม. จากขอบหน้าพื้น · d = มม. ต่ำกว่าท้องแผ่นพื้น
MECH_KEYS = (("top_d", "สลักหูยกของกระบะ: ระยะต่ำกว่าท้องพื้น"), ("hinge_d", "สลักบานพับท้าย: ระยะต่ำกว่าท้องพื้น"),
             ("base_x", "จุดหมุนบนเฟรมล่าง (โคนกระบอกและโคนแขนล่าง): ระยะจากหน้า"),
             ("base_d", "จุดหมุนบนเฟรมล่าง: ระยะต่ำกว่าท้องพื้น"),
             ("knee_x", "สลักหัวเข่า (แขนล่างต่อแขนบน): ระยะจากหน้า"), ("knee_d", "สลักหัวเข่า: ระยะต่ำกว่าท้องพื้น"),
             ("rod_x", "สลักปลายก้านกระบอกบนแขนบน: ระยะจากหน้า"), ("rod_d", "สลักปลายก้านกระบอก: ระยะต่ำกว่าท้องพื้น"))


def hoist_unit(lift: dict) -> dict | None:
    """กลไกชุดยกแบบกรรไกรตอนเริ่มยก (กระบะวางราบ) — แรงในชุดยกต่อแรงยกแนวดิ่ง 1 หน่วยที่โมเดลคำนวณได้ที่จุดยก

    ชิ้นส่วน (มองด้านข้าง ระนาบ x–z): แขนล่าง = ชิ้นรับแรงสองจุด โคนหมุนที่เฟรมล่าง (base) ปลายต่อแขนบนที่หัวเข่า (knee)
    แขนบน = แผ่นแข็ง มีสลักหัวเข่า สลักปลายก้านกระบอก (rod) และสลักหูยกของกระบะ (top) · กระบอก = ชิ้นรับแรงสองจุด
    โคนหมุนที่ base ปลายก้านดันที่ rod · กระบะหมุนรอบบานพับท้าย (hinge)
    สมดุลของแขนบน: F_top = N·u_arm + P·u_cyl และโมเมนต์รอบหัวเข่า → N = k·P · สมดุลโมเมนต์ของกระบะรอบบานพับ → P
    (โมเดลโครงกระบะรับจุดยกแนวดิ่งอย่างเดียว: โมเมนต์รอบบานพับที่ต้องใช้ = แรงยกแนวดิ่งของโมเดล × ระยะจุดยกถึงบานพับ)
    คืน None ถ้าไม่ใช่ชุดยกแบบกรรไกรหรือยังไม่ได้กรอกตำแหน่งสลัก · ตำแหน่งที่ยกไม่ขึ้น = ValueError
    """
    mc = lift.get("mech")
    if lift.get("type") != "scissor" or not isinstance(mc, dict) or any(mc.get(k) in (None, "") for k, _ in MECH_KEYS):
        return None
    C = (float(lift["cyl_x"]), -float(mc["top_d"]))
    H = (float(lift["hinge_x"]), -float(mc["hinge_d"]))
    D = (float(mc["base_x"]), -float(mc["base_d"]))
    A = (float(mc["knee_x"]), -float(mc["knee_d"]))
    B = (float(mc["rod_x"]), -float(mc["rod_d"]))
    sub = lambda a, b: (a[0] - b[0], a[1] - b[1])
    cr = lambda a, b: a[0] * b[1] - a[1] * b[0]
    ln = lambda a: math.hypot(a[0], a[1])
    for nm, a, b in (("จุดหมุนบนเฟรมล่างกับสลักหัวเข่า", D, A), ("จุดหมุนบนเฟรมล่างกับสลักปลายก้านกระบอก", D, B),
                     ("สลักหัวเข่ากับสลักหูยก", A, C), ("สลักหัวเข่ากับสลักปลายก้านกระบอก", A, B)):
        if ln(sub(a, b)) < 20.0:
            raise ValueError(f"กลไกชุดยก: {nm}อยู่ที่เดียวกัน (ห่างกัน {ln(sub(a, b)):,.0f} มม.) — ตรวจตำแหน่งสลักที่กรอก")
    ua = tuple(v / ln(sub(A, D)) for v in sub(A, D))            # แนวแขนล่าง (จากโคนไปหัวเข่า)
    ub = tuple(v / ln(sub(B, D)) for v in sub(B, D))            # แนวกระบอก (จากโคนไปปลายก้าน)
    den = cr(sub(C, A), ua)
    if abs(den) < 1e-3 * ln(sub(C, A)):
        raise ValueError("กลไกชุดยก: แขนล่างกับแนวหัวเข่า–หูยกเหยียดเป็นเส้นตรงเดียวกัน คำนวณแรงไม่ได้ — ตรวจตำแหน่งสลักที่กรอก")
    k = cr(sub(B, C), ub) / den                                  # แรงแขนล่างต่อแรงกระบอก (+ = อัด · − = ดึง)
    f = (k * ua[0] + ub[0], k * ua[1] + ub[1])                   # แรงที่แขนบนดันกระบะ ต่อแรงกระบอก 1 หน่วย
    r = sub(C, H)
    tau = cr(r, f)                                               # โมเมนต์รอบบานพับ ต่อแรงกระบอก 1 หน่วย
    if abs(tau) < 1e-9 or r[0] / tau <= 0:
        raise ValueError("กลไกชุดยก: ตามตำแหน่งสลักที่กรอก กระบอกดันแล้วกระบะไม่ยกขึ้นตอนเริ่มยก — ตรวจว่าจุดไหนเป็นโคนกระบอก "
                         "ปลายก้านกระบอก และหัวเข่า")
    pt = r[0] / tau                                              # แรงกระบอก ต่อแรงยกแนวดิ่งของโมเดล 1 หน่วย
    return {"thrust": pt, "arm": k * pt, "top_x": f[0] * pt, "top_z": f[1] * pt, "top": ln(f) * pt,
            "cyl_len": ln(sub(B, D)), "cyl_deg": math.degrees(math.atan2(abs(ub[1]), abs(ub[0]))),
            "arm_len": ln(sub(A, D)), "upper_len": ln(sub(C, A))}


# ---------------------------------------------------------------- รุ่น 2.57: คลังชุดยก และคลังกระบอก
# ชุดยกแบบกรรไกรชุดเดียวกันถูกติดตั้งบนกระบะหลายขนาด: สิ่งที่เป็นของ "ชุดยก" คือระยะระหว่างสลักของชิ้นแข็ง
# (แขนล่าง และแผ่นแขนบน) ส่วนสิ่งที่เป็นของ "คัน" คือตำแหน่งที่ติดตั้ง — สลักหูยกบนกระบะ และจุดหมุนบนเฟรมล่าง
# เก็บขนาดประจำตัวของชุดยกไว้ใน lift.kit แล้วให้ normalize คิดสลักหัวเข่าและสลักปลายก้านกระบอกจากตำแหน่งติดตั้ง
KIT_DIMS = (("low", "แขนล่าง: จุดหมุนบนเฟรมล่างถึงสลักหัวเข่า"), ("ac", "แผ่นแขนบน: สลักหัวเข่าถึงสลักหูยก"),
            ("ab", "แผ่นแขนบน: สลักหัวเข่าถึงสลักปลายก้านกระบอก"), ("bc", "แผ่นแขนบน: สลักปลายก้านกระบอกถึงสลักหูยก"))
KIT_PLACE = (("top_d", "สลักหูยกของกระบะ ต่ำกว่าท้องพื้น"), ("base_x", "จุดหมุนบนเฟรมล่าง ห่างจากหน้า"),
             ("base_d", "จุดหมุนบนเฟรมล่าง ต่ำกว่าท้องพื้น"))
CYL_ITEM = (("bore", "ขนาดลูกสูบ"), ("rod", "Ø ก้าน"), ("pressure", "ความดันใช้งาน"), ("min", "ความยาวหดสุด"),
            ("stroke", "ระยะชัก"), ("max", "ความยาวยืดสุด"))
CYL_TO_LIFT = {"bore": "bore", "rod": "cyl_rod", "pressure": "pressure", "min": "cyl_min", "stroke": "cyl_stroke", "max": "cyl_max"}


def hoist_kit_of(lift: dict) -> dict | None:
    """ขนาดประจำตัวของชุดยกแบบกรรไกร จากตำแหน่งสลักของคันที่กรอกครบ (ไม่ขึ้นกับว่าติดตั้งบนกระบะคันไหน)

    low = แขนล่าง (จุดหมุนบนเฟรมล่าง–หัวเข่า) · ac, ab, bc = ระยะสลักสามจุดบนแผ่นแขนบน (หัวเข่า A · ปลายก้าน B · หูยก C)
    sa = หัวเข่าอยู่ด้านไหนของเส้น จุดหมุนบนเฟรมล่าง→หูยก · sb = ปลายก้านอยู่ด้านไหนของเส้น หัวเข่า→หูยก (+1 = ซ้ายมือ)
    คืน None ถ้าไม่ใช่ชุดยกแบบกรรไกรหรือยังกรอกสลักไม่ครบ
    """
    mc = lift.get("mech")
    if lift.get("type") != "scissor" or not isinstance(mc, dict) or lift.get("cyl_x") in (None, "") \
            or any(mc.get(k) in (None, "") for k in ("top_d", "base_x", "base_d", "knee_x", "knee_d", "rod_x", "rod_d")):
        return None
    C = (float(lift["cyl_x"]), -float(mc["top_d"]))
    D = (float(mc["base_x"]), -float(mc["base_d"]))
    A = (float(mc["knee_x"]), -float(mc["knee_d"]))
    B = (float(mc["rod_x"]), -float(mc["rod_d"]))
    d = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    return {"low": round(d(D, A), 3), "ac": round(d(A, C), 3), "ab": round(d(A, B), 3), "bc": round(d(B, C), 3),
            "sa": 1 if cr(D, C, A) >= 0 else -1, "sb": 1 if cr(A, C, B) >= 0 else -1}


def hoist_kit_clean(kit) -> dict:
    """ตรวจและจัดรูปขนาดประจำตัวของชุดยก (lift.kit) — ผิด = ValueError ภาษาไทย"""
    if not isinstance(kit, dict):
        raise ValueError("ชุดยกจากคลัง: ข้อมูลไม่ถูกรูปแบบ — เลือกชุดยกจากคลังใหม่ หรือปลดชุดยกจากคลังแล้วกรอกสลักเอง")
    out = {}
    nm = str(kit.get("name") or "").strip()
    if nm:
        out["name"] = nm[:80]
    for k, t in KIT_DIMS:
        try:
            v = float(kit.get(k))
        except (TypeError, ValueError):
            raise ValueError(f"ชุดยกจากคลัง: ไม่มีขนาด \"{t}\" — บันทึกชุดยกเข้าคลังใหม่จากคันที่กรอกสลักครบ") from None
        if not (math.isfinite(v) and 20.0 <= v <= 5000.0):
            raise ValueError(f"ชุดยกจากคลัง: ขนาด \"{t}\" = {v:g} มม. อยู่นอกช่วงที่ใช้ได้ (20–5,000 มม.)")
        out[k] = v
    if out["ab"] + out["bc"] < out["ac"] - 1e-6 or abs(out["ab"] - out["bc"]) > out["ac"] + 1e-6:
        raise ValueError("ชุดยกจากคลัง: ระยะสลักสามจุดบนแผ่นแขนบน (หัวเข่า · ปลายก้าน · หูยก) ต่อกันเป็นรูปสามเหลี่ยมไม่ได้ "
                         f"({out['ab']:,.0f} · {out['bc']:,.0f} · {out['ac']:,.0f} มม.)")
    for k in ("sa", "sb"):
        out[k] = -1 if kit.get(k) in (-1, -1.0, "-1") else 1
    return out


def hoist_kit_place(kit: dict, C: tuple, D: tuple) -> tuple:
    """ตำแหน่งสลักหัวเข่า A และสลักปลายก้านกระบอก B ตอนกระบะวางราบ เมื่อติดตั้งชุดยก kit
    โดยสลักหูยกอยู่ที่ C และจุดหมุนบนเฟรมล่างอยู่ที่ D (ระนาบด้านข้าง x = จากหน้า · z = ลงล่างเป็นลบ)"""
    low, ac, ab, bc = (float(kit[k]) for k in ("low", "ac", "ab", "bc"))
    dx, dz = C[0] - D[0], C[1] - D[1]
    d = math.hypot(dx, dz)
    nm = f' "{kit["name"]}"' if kit.get("name") else ""
    if d > low + ac - 1e-6 or d < abs(low - ac) + 1e-6:
        raise ValueError(f"ชุดยกจากคลัง{nm}: ติดตั้งที่ตำแหน่งนี้ไม่ได้ — สลักหูยกกับจุดหมุนบนเฟรมล่างห่างกัน {d:,.0f} มม. "
                         f"แต่แขนของชุดยกนี้ต่อถึงกันได้เมื่อสองจุดนี้ห่างกัน {abs(low - ac):,.0f}–{low + ac:,.0f} มม. "
                         f"(แขนล่าง {low:,.0f} · แผ่นแขนบน {ac:,.0f} มม.) — ตรวจตำแหน่งหูยกและจุดหมุนบนเฟรมล่าง")
    a = (low * low - ac * ac + d * d) / (2 * d)
    h = math.sqrt(max(low * low - a * a, 0.0))
    A = (D[0] + a * dx / d - kit["sa"] * h * dz / d, D[1] + a * dz / d + kit["sa"] * h * dx / d)
    ex, ez = (C[0] - A[0]) / ac, (C[1] - A[1]) / ac
    a2 = (ab * ab - bc * bc + ac * ac) / (2 * ac)
    h2 = math.sqrt(max(ab * ab - a2 * a2, 0.0))
    B = (A[0] + a2 * ex - kit["sb"] * h2 * ez, A[1] + a2 * ez + kit["sb"] * h2 * ex)
    return A, B


def _hoist_kit_apply(s: dict) -> None:
    """lift.kit (ชุดยกจากคลัง): คิดสลักหัวเข่าและสลักปลายก้านกระบอกจากตำแหน่งติดตั้งของคันนี้ แล้วเขียนลง lift.mech"""
    lf = s["lift"]
    if lf.get("kit") in (None, "", {}):
        lf.pop("kit", None)
        return
    kit = lf["kit"] = hoist_kit_clean(lf["kit"])
    nm = f' "{kit["name"]}"' if kit.get("name") else ""
    if lf.get("type") != "scissor":
        raise ValueError(f"ชุดยกจากคลัง{nm} ใช้ได้กับแบบชุดยก \"{LIFT_TYPE['scissor']}\" เท่านั้น — เปลี่ยนแบบชุดยก หรือปลดชุดยกจากคลังออก")
    mc = lf.get("mech")
    if not isinstance(mc, dict):
        mc = lf["mech"] = {}
    miss = [t for k, t in KIT_PLACE if mc.get(k) in (None, "")]
    if miss:
        raise ValueError(f"ชุดยกจากคลัง{nm}: ยังไม่ได้กรอกตำแหน่งติดตั้งของคันนี้ — " + " · ".join(miss))
    try:
        C = (float(lf["cyl_x"]), -float(mc["top_d"]))
        D = (float(mc["base_x"]), -float(mc["base_d"]))
    except (TypeError, ValueError):
        raise ValueError(f"ชุดยกจากคลัง{nm}: ตำแหน่งติดตั้งต้องเป็นตัวเลข (มม.)") from None
    A, B = hoist_kit_place(kit, C, D)
    mc["knee_x"], mc["knee_d"], mc["rod_x"], mc["rod_d"] = round(A[0], 2), round(-A[1], 2), round(B[0], 2), round(-B[1], 2)


def cyl_item_clean(item, name=None) -> dict:
    """ตรวจรายการกระบอกสำหรับคลังกระบอก: ชื่อ + ลูกสูบ ก้าน ความดัน หดสุด ระยะชัก ยืดสุด (กรอก 2 ใน 3 ของความยาว)"""
    if not isinstance(item, dict):
        raise ValueError("คลังกระบอก: ข้อมูลไม่ถูกรูปแบบ")
    nm = str(name if name is not None else item.get("name") or "").strip()
    if not nm:
        raise ValueError("คลังกระบอก: ต้องตั้งชื่อ/รุ่นของกระบอกก่อนบันทึก (เช่น \"Ø100 ชัก 413\")")
    out = {"name": nm[:80]}
    for k, t in CYL_ITEM:
        v = item.get(k)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"คลังกระบอก: {t} ต้องเป็นตัวเลข (กรอกไว้ '{v}')") from None
        if not (math.isfinite(v) and v > 0):
            raise ValueError(f"คลังกระบอก: {t} ต้องมากกว่า 0")
        out[k] = v
    if len(out) == 1:
        raise ValueError("คลังกระบอก: ยังไม่ได้กรอกข้อมูลกระบอกสักช่อง — กรอกขนาดลูกสูบหรือความยาวกระบอกก่อนบันทึก")
    if "rod" in out and "bore" in out and out["rod"] >= out["bore"]:
        raise ValueError(f"คลังกระบอก: Ø ก้าน ({out['rod']:g} มม.) ต้องเล็กกว่าขนาดลูกสูบ ({out['bore']:g} มม.)")
    c0, ck, c1 = out.get("min"), out.get("stroke"), out.get("max")
    if c0 is not None and c1 is not None:
        if c1 <= c0:
            raise ValueError(f"คลังกระบอก: ความยาวยืดสุด ({c1:g} มม.) ต้องมากกว่าความยาวหดสุด ({c0:g} มม.)")
        if ck is not None and abs(c1 - c0 - ck) > 1.0:
            raise ValueError(f"คลังกระบอก: ข้อมูลไม่ตรงกัน — ยืดสุด {c1:g} − หดสุด {c0:g} = {c1 - c0:g} มม. แต่ระยะชักที่กรอก {ck:g} มม.")
        out["stroke"] = c1 - c0
    elif ck is not None and c0 is not None:
        out["max"] = c0 + ck
    elif ck is not None and c1 is not None:
        if c1 - ck <= 0:
            raise ValueError(f"คลังกระบอก: ระยะชัก ({ck:g} มม.) ต้องน้อยกว่าความยาวยืดสุด ({c1:g} มม.)")
        out["min"] = c1 - ck
    note = str(item.get("note") or "").strip()
    if note:
        out["note"] = note[:200]
    return out


# รุ่น 2.60: ค่าที่เป็นของคันนั้น ไม่ใช่ของชุดยก — ไม่เก็บลงคลังชุดยก (ความยาวรอยเชื่อม ค่าที่ยอมให้ของรอยเชื่อม ช่วงคานรับจุดหมุน)
KIT_PARTS_SKIP = ("weld_allow", "lug_weld", "hinge_weld", "base_weld", "base_span")


def kit_item_from(lift: dict, name: str) -> dict:
    """รายการชุดยกสำหรับคลัง จากค่าชุดยกของคันที่กรอกสลักครบ: ขนาดประจำตัว + ตำแหน่งติดตั้งอ้างอิง + ขนาดชิ้นส่วน + พิกัด"""
    nm = str(name or "").strip()
    if not nm:
        raise ValueError("คลังชุดยก: ต้องตั้งชื่อ/รุ่นของชุดยกก่อนบันทึก (เช่น \"ชุดยก 3 ตัน\")")
    if not isinstance(lift, dict) or lift.get("type") != "scissor":
        raise ValueError(f"คลังชุดยก: บันทึกได้เฉพาะแบบชุดยก \"{LIFT_TYPE['scissor']}\"")
    if lift.get("kit") not in (None, "", {}):            # คันที่ใช้ชุดยกจากคลังอยู่แล้ว: คิดสลักหัวเข่า/ปลายก้านจากตำแหน่งติดตั้งก่อน
        lift = {**lift, "mech": dict(lift.get("mech") or {})}
        _hoist_kit_apply({"lift": lift})
    try:
        kit = hoist_kit_of(lift)
    except (TypeError, ValueError):
        kit = None
    if not kit:
        raise ValueError("คลังชุดยก: กรอกตำแหน่งสลักของชุดยกให้ครบก่อนบันทึก — หัวกระบอก (หูยก) · สลักหูยกต่ำกว่าท้องพื้น · "
                         "จุดหมุนบนเฟรมล่าง · สลักหัวเข่า · สลักปลายก้านกระบอก")
    kit = hoist_kit_clean({**kit, "name": nm})
    mc = lift["mech"]
    out = {"name": kit["name"], "kit": kit,
           "ref": {"top_d": float(mc["top_d"]), "base_dx": float(mc["base_x"]) - float(lift["cyl_x"]), "base_d": float(mc["base_d"])}}
    pt = lift.get("parts")
    if isinstance(pt, dict):
        keep = {k: v for k, v in pt.items() if not k.startswith("sub_cross") and k not in KIT_PARTS_SKIP and v not in (None, "", [])}
        if keep:
            _hoist_parts_check({"L": 1e4, "W": 1e4, "lift": {"parts": dict(keep)}})      # ผิด = บอกช่องที่ผิดก่อนเก็บเข้าคลัง
            out["parts"] = keep
    try:
        rk = float(lift.get("rated_kg") or 0)
    except (TypeError, ValueError):
        rk = 0.0
    if rk > 0:
        out["rated_kg"] = rk
    return out


HOIST_STEP = 0.05       # องศา: ความละเอียดของการไล่มุมยก (กลไกชุดยก)
HOIST_SWEEP = 85.0      # องศา: ไล่มุมยกถึงเท่านี้ — ชุดแขนที่ยังไม่ถึงขีดก่อนมุมนี้ถือว่าไม่มีขีดในช่วงใช้งาน
HOIST_NEAR = 0.10       # กระบอกสุดระยะชัก/ตัวหยุด ในช่วงสุดท้าย 10 % ของระยะยืดที่ชุดแขนรับได้ = ใกล้ขีด (ตำแหน่งสลักคลาดเล็กน้อยอาจกลับผล)
HOIST_NEAR_DEG = 5.0    # องศา: ตัวหยุดมุมยกที่อยู่ห่างขีดของชุดแขนไม่ถึงเท่านี้ = ใกล้ขีด
HOIST_FIT_TOL = 0.5     # มม.: กระบอกหดสุดยาวกว่าระยะสลักตอนวางราบไม่เกินเท่านี้ ถือว่าเท่ากัน
HOIST_SIM_STEP = 0.5    # องศา: ระยะห่างของท่าในตารางภาพจำลองการยก (2.43)
HOIST_SIM_DEF = 50.0    # องศา: ไม่รู้มุมยกสุด (ไม่ได้กรอกความยาวกระบอก/ตัวหยุด และชุดแขนไม่ถึงขีด) → ภาพจำลองยกถึงมุมนี้


def hoist_travel(lift: dict, table: bool = False) -> dict | None:
    """ช่วงยกของชุดยกแบบกรรไกร (รุ่น 2.41): ไล่มุมยกของกระบะจากวางราบ หาความยาวกระบอก (ระยะสลักโคน–สลักปลายก้าน) ที่แต่ละมุม

    กระบะหมุนรอบบานพับท้าย → สลักหูยกเดินเป็นส่วนโค้ง · หัวเข่าอยู่บนวงกลมรัศมีแขนล่างรอบจุดหมุนบนเฟรมล่าง และห่างสลักหูยก
    เท่าเดิม (แผ่นแขนบนเป็นชิ้นแข็ง) · สลักปลายก้านกระบอกหมุนตามแผ่นแขนบน
    ขีดของชุดแขน = มุมแรกที่ (ก) แขนล่างกับแผ่นแขนบนเหยียดเป็นเส้นตรง (ยกต่อไม่ได้) หรือ (ข) ความยาวกระบอกเริ่มสั้นลง
    (กระบอกดันต่อแล้วกระบะไม่ยกขึ้นอีก — แรงยกของกระบอกเป็นศูนย์)
    กรอกความยาวกระบอกหดสุด/ยืดสุด (cyl_min · cyl_max ระยะสลักถึงสลัก) และมุมที่ตัวหยุดจำกัดไว้ (tilt_stop) ได้ — ไม่บังคับ
    คืน None ถ้าไม่ใช่ชุดยกแบบกรรไกรหรือยังไม่ได้กรอกตำแหน่งสลัก · warn = คำเตือน (ข้อความ) ไม่ใช่ผลตัดสินผ่าน/ไม่ผ่าน
    """
    hu = hoist_unit(lift)
    if not hu:
        return None
    mc = lift["mech"]
    C0 = (float(lift["cyl_x"]), -float(mc["top_d"]))
    H = (float(lift["hinge_x"]), -float(mc["hinge_d"]))
    D = (float(mc["base_x"]), -float(mc["base_d"]))
    A0 = (float(mc["knee_x"]), -float(mc["knee_d"]))
    B0 = (float(mc["rod_x"]), -float(mc["rod_d"]))
    la, ca = math.hypot(A0[0] - D[0], A0[1] - D[1]), math.hypot(A0[0] - C0[0], A0[1] - C0[1])
    sgn = -1.0 if C0[0] < H[0] else 1.0                    # ทิศหมุนที่ทำให้หน้ากระบะยกขึ้น
    a0 = math.atan2(A0[1] - C0[1], A0[0] - C0[0])
    bx, bz = B0[0] - C0[0], B0[1] - C0[1]

    def pose(deg, prev):
        th = sgn * math.radians(deg)
        cs, sn = math.cos(th), math.sin(th)
        C = (H[0] + cs * (C0[0] - H[0]) - sn * (C0[1] - H[1]), H[1] + sn * (C0[0] - H[0]) + cs * (C0[1] - H[1]))
        dx, dz = C[0] - D[0], C[1] - D[1]
        d = math.hypot(dx, dz)
        if d < 1e-6:
            return None
        a = (la * la - ca * ca + d * d) / (2 * d)
        h2 = la * la - a * a
        if h2 < 0:
            return None                                    # แขนล่างกับแผ่นแขนบนเหยียดตรงแล้ว — ไปต่อไม่ได้
        h = math.sqrt(h2)
        px, pz = D[0] + a * dx / d, D[1] + a * dz / d
        c1, c2 = (px - h * dz / d, pz + h * dx / d), (px + h * dz / d, pz - h * dx / d)
        A = min((c1, c2), key=lambda q: math.hypot(q[0] - prev[0], q[1] - prev[1]))   # กิ่งที่ต่อเนื่องจากท่าก่อนหน้า
        r = math.atan2(A[1] - C[1], A[0] - C[0]) - a0      # แผ่นแขนบนหมุนไปเท่านี้
        B = (C[0] + math.cos(r) * bx - math.sin(r) * bz, C[1] + math.sin(r) * bx + math.cos(r) * bz)
        return A, math.hypot(B[0] - D[0], B[1] - D[1]), B

    # รุ่น 2.47: เพลาหัวเข่าเป็นเพลายาวพาดข้ามแนวกระบอก (lift.parts.knee_through = yes) → ก้าน/เสื้อกระบอกแตะเพลา = ขีดของชุดแขน
    # (แกนกระบอกวิ่งเข้าหาหัวเข่าเมื่อใกล้จุดที่กระบอกดันแล้วไม่ยกขึ้นอีก จึงแตะเพลาก่อนถึงจุดนั้นเสมอ)
    pv = hoist_parts(lift)[0]
    thru = pv.get("knee_through") == "yes"
    cmin_ = float(lift["cyl_min"]) if lift.get("cyl_min") not in (None, "") else None
    lb_ = 0.8 * (cmin_ if cmin_ and cmin_ <= hu["cyl_len"] + HOIST_FIT_TOL else hu["cyl_len"])

    def touch(A, B):
        ex, ez = B[0] - D[0], B[1] - D[1]
        l2 = ex * ex + ez * ez
        u = min(1.0, max(0.0, ((A[0] - D[0]) * ex + (A[1] - D[1]) * ez) / l2))
        dist = math.hypot(A[0] - D[0] - u * ex, A[1] - D[1] - u * ez)
        return dist - (pv["cyl_od"] / 2.0 if u * math.sqrt(l2) < lb_ else 0.26 * pv["cyl_od"]) - pv["pin_d"] / 2.0 < 0

    degs, lens, prev, by = [0.0], [hu["cyl_len"]], A0, None
    tab = [(0.0, A0, B0, hu["cyl_len"])]                  # ท่าของกลไกทุกขั้นมุม (มุม · หัวเข่า · ปลายก้าน · ความยาวกระบอก)
    n = int(round(HOIST_SWEEP / HOIST_STEP))
    for i in range(1, n + 1):
        q = pose(i * HOIST_STEP, prev)
        if q is None:
            by = "straight"
            break
        if q[1] < lens[-1] - 1e-9:
            by = "dead"
            break
        if thru and touch(q[0], q[2]):
            by = "contact"
            break
        prev = q[0]
        degs.append(i * HOIST_STEP)
        lens.append(q[1])
        tab.append((i * HOIST_STEP, q[0], q[2], q[1]))
    flat, lim_deg, lim_len = lens[0], (degs[-1] if by else None), lens[-1]

    def at_len(v):                                         # มุมที่กระบอกยาว v (ก่อนถึงขีดของชุดแขน) — None = ไปไม่ถึง
        if v <= flat:
            return 0.0
        for j in range(1, len(lens)):
            if lens[j] >= v:
                return degs[j - 1] + (degs[j] - degs[j - 1]) * (v - lens[j - 1]) / max(lens[j] - lens[j - 1], 1e-12)
        return None

    def at_deg(v):                                         # ความยาวกระบอกที่มุม v
        j = min(int(v / HOIST_STEP), len(lens) - 2)
        return lens[j] + (lens[j + 1] - lens[j]) * (v - degs[j]) / HOIST_STEP if len(lens) > 1 else flat

    num = lambda k: float(lift[k]) if lift.get(k) not in (None, "") else None
    cmin, cmax, stop = num("cyl_min"), num("cyl_max"), num("tilt_stop")
    out = {"flat": flat, "lim_deg": lim_deg, "lim_len": lim_len, "lim_by": by, "min": cmin, "max": cmax, "stop": stop,
           "end_deg": None, "tilt": None, "tilt_len": None, "by": None, "warn": [], "warn_k": []}
    if table:
        out["tab"] = tab
    warn, wk = out["warn"], out["warn_k"]
    if cmin is not None:
        out["spare"] = flat - cmin
        if cmin > flat + HOIST_FIT_TOL:
            wk.append("fit")
            warn.append(f"กระบอกหดสุดยาว {cmin:,.0f} มม. แต่ระยะสลักโคนกระบอกถึงสลักปลายก้านตอนกระบะวางราบมีแค่ {flat:,.0f} มม. "
                        f"(ขาด {cmin - flat:,.0f} มม.) — ตามตำแหน่งสลักที่กรอก กระบอกจะค้ำก่อนกระบะวางลงสนิท "
                        "ตรวจตำแหน่งสลักกับของจริง หรือใช้กระบอกที่หดสุดสั้นกว่านี้")
    if cmax is not None and cmax < flat - HOIST_FIT_TOL:
        cmax = None                                        # กระบอกยืดสุดยังสั้นกว่าระยะสลักตอนวางราบ: ใส่ไม่ได้ จึงไม่คิดมุมยกสุดจากระยะชัก
        wk.append("fit")
        warn.append(f"กระบอกยืดสุดยาว {out['max']:,.0f} มม. สั้นกว่าระยะสลักโคนกระบอกถึงสลักปลายก้านตอนกระบะวางราบ ({flat:,.0f} มม.) "
                    "— ตามตำแหน่งสลักที่กรอก กระบอกนี้ใส่ไม่ถึง ตรวจตำแหน่งสลักและความยาวกระบอกที่กรอก")
    if cmax is not None:
        out["end_deg"] = at_len(cmax)
    ends = [(v, k) for v, k in ((out["end_deg"] if cmax is not None else None, "stroke"),
                                (stop if stop is not None and (lim_deg is None or stop < lim_deg) else None, "stop")) if v is not None]
    if ends:
        out["tilt"], out["by"] = min(ends)
    elif lim_deg is not None and (cmax is not None or stop is not None):
        out["tilt"], out["by"] = lim_deg, "linkage"
    if out["tilt"] is not None:
        out["tilt_len"] = at_deg(out["tilt"]) if out["by"] != "linkage" else lim_len
    lim_txt = ("แขนล่างกับแผ่นแขนบนเหยียดเป็นเส้นตรง" if by == "straight" else "กระบอกแตะเพลาหัวเข่าที่พาดข้ามแนวกระบอก" if by == "contact" else "กระบอกดันต่อแล้วกระบะไม่ยกขึ้นอีก")
    if out["by"] == "linkage":
        wk.append("linkage")
        warn.append(f"ชุดแขนถึงขีดที่มุมยก {lim_deg:.0f}° ({lim_txt} · กระบอกยาว {lim_len:,.0f} มม.) "
                    + (f"ก่อนกระบอกสุดระยะชักที่ {cmax:,.0f} มม. " if cmax is not None else f"ก่อนถึงตัวหยุดที่ {stop:g}° ")
                    + "— ตามตำแหน่งสลักที่กรอก ทุกครั้งที่ยกสุด กระบอกจะดันด้วยแรงเต็ม (ถึงความดันวาล์วระบาย) ลงที่แขน สลัก และหูยก "
                      "ในท่าที่ชุดแขนเกือบสุดทาง โดยไม่ได้หยุดที่ปลายระยะชักของกระบอกเอง · วัดมุมยกสุดและระยะก้านที่โผล่ของของจริงมาเทียบ "
                      "ถ้ามีตัวหยุดมุมยก (โซ่/สลิงจำกัดมุม หรือวาล์วตัดยก) ให้กรอกมุมที่หยุด · ตำแหน่งสลักคลาดราว 10 มม. เปลี่ยนผลข้อนี้ได้")
    elif out["tilt"] is not None and lim_deg is not None and (
            lim_len - out["tilt_len"] < HOIST_NEAR * (lim_len - flat) if out["by"] == "stroke" else lim_deg - out["tilt"] < HOIST_NEAR_DEG):
        wk.append("near")
        warn.append(f"{'กระบอกสุดระยะชัก' if out['by'] == 'stroke' else 'ตัวหยุดมุมยก'}ที่ {out['tilt']:.0f}° อยู่ใกล้ขีดของชุดแขน "
                    f"({lim_deg:.0f}° · เหลือระยะยืดของกระบอกอีก {lim_len - out['tilt_len']:,.0f} มม. ก่อนถึงขีด) — ตำแหน่งสลักคลาดราว 10 มม. "
                    "อาจทำให้ชุดแขนถึงขีดก่อน ตรวจมุมยกสุดและระยะก้านที่โผล่กับของจริง")
    return out


def hoist_sim(s: dict) -> dict | None:
    """ตารางท่าของชุดยกแบบกรรไกรสำหรับภาพจำลองการยก (รุ่น 2.43) — ใช้การไล่มุมชุดเดียวกับ hoist_travel

    คืนตำแหน่งสลัก (ระนาบด้านข้าง: x = มม. จากหน้ากระบะ · z = มม. จากท้องพื้น ลงล่างเป็นลบ) ตอนวางราบ
    และ poses = [มุมยก°, หัวเข่า x, z, ปลายก้านกระบอก x, z, ความยาวกระบอกสลักถึงสลัก] ทุก HOIST_SIM_STEP องศา
    จากวางราบถึงมุมยกสุด (end_deg: กระบอกสุดระยะชัก/ตัวหยุด/ขีดของชุดแขน — ไม่รู้ = จำลองถึง HOIST_SIM_DEF องศา · by = None)
    เป็นภาพแผนผังของการเคลื่อนที่เท่านั้น: ไม่ได้คิดแรงระหว่างยก · การชนกันของชิ้นส่วนตรวจแยกใน hoist_clash (2.46)
    คืน None ถ้าไม่ใช่ชุดยกแบบกรรไกร ยังไม่ได้กรอกตำแหน่งสลัก หรือยกได้ไม่ถึง 1 องศา
    """
    lift = s.get("lift") or {}
    ht = hoist_travel(lift, table=True)
    if not ht:
        return None
    tab = ht["tab"]
    if ht["tilt"] is not None:
        end, by = ht["tilt"], ht["by"]
    elif ht["lim_deg"] is not None:
        end, by = ht["lim_deg"], "linkage"
    else:
        end, by = HOIST_SIM_DEF, None
    end = min(float(end), tab[-1][0])
    if end < 1.0:
        return None

    def at(d):
        j = min(int(d / HOIST_STEP + 1e-9), len(tab) - 1)
        a = tab[j]
        if j + 1 >= len(tab):
            return [d, a[1][0], a[1][1], a[2][0], a[2][1], a[3]]
        b, f = tab[j + 1], min(1.0, max(0.0, (d - a[0]) / HOIST_STEP))
        m = lambda u, v: u + (v - u) * f
        return [d, m(a[1][0], b[1][0]), m(a[1][1], b[1][1]), m(a[2][0], b[2][0]), m(a[2][1], b[2][1]), m(a[3], b[3])]

    degs = [i * HOIST_SIM_STEP for i in range(int(end / HOIST_SIM_STEP + 1e-9) + 1)]
    if end - degs[-1] > 1e-6:
        degs.append(end)                                   # ท่าสุดท้ายตรงมุมยกสุดพอดี
    mc = lift["mech"]
    num = lambda v: float(v) if v not in (None, "") else None

    def dim(part, key, attr):                              # ขนาดหน้าตัดที่ใช้วาด (อ่านไม่ได้ = ให้ภาพใช้ค่าทั่วไป)
        try:
            return round(float(getattr(sx.parse((s.get(part) or {}).get(key)), attr)), 1)
        except Exception:
            return None

    try:
        cross_x = [round(float(v), 1) for v in _cross_positions(s)]
    except Exception:
        cross_x = []
    def hb(v):                                             # [สูง, กว้าง] ของหน้าตัด (อ่านไม่ได้ = None)
        try:
            p = sx.parse(v)
            return [round(float(p.h), 1), round(float(p.b), 1)]
        except Exception:
            return None

    def fnum(v, d=None):
        try:
            return round(float(v), 1)
        except (TypeError, ValueError):
            return d

    # รุ่น 2.44: โครงใต้พื้นรายตัวสำหรับภาพ — คานขวาง (ชุดหลัก + ตัวเพิ่ม พร้อมช่วง) กระดูกพื้นตามยาว คานขอบ ช่วงเฟรมล่าง คานรับหูยก
    cr = s.get("cross") or {}
    cross = [{"x": x, "span": "in" if cr.get("between_rails") else "full", "hb": hb(cr.get("sec"))} for x in cross_x]
    for it in cross_more(s):
        if fnum(it.get("x")) is not None:
            cross.append({"x": fnum(it.get("x")), "span": it.get("span") or "full", "hb": hb(it.get("sec"))})
    ribs = [{"y": fnum(it.get("y"), 0.0), "x0": fnum(it.get("x0"), 0.0), "x1": fnum(it.get("x1"), float(s["L"])), "hb": hb(it.get("sec"))}
            for it in floor_ribs(s)]
    eg, sub = s.get("edge") or {}, s.get("sub") if isinstance(s.get("sub"), dict) else {}
    frame = {"cross": sorted(cross, key=lambda c: c["x"]), "ribs": ribs,
             "edge": {"front": hb(eg.get("front") or eg.get("sec")), "rear": hb(eg.get("rear") or eg.get("sec")), "side": hb(eg.get("sec"))},
             "sub_x0": fnum(sub.get("x0")), "sub_x1": fnum(sub.get("x1")), "lug_beam": hb(lift.get("cyl_sec")),
             "side_top": hb((s.get("sides") or {}).get("top")), "has_front": bool(s.get("front"))}
    rl = s.get("rails") or {}
    look = {**frame, "cross_x": cross_x, "cross_h": dim("cross", "sec", "h"), "rail_h": dim("rails", "sec", "h"), "rail_b": dim("rails", "sec", "b"),
            "stacked": bool(rl.get("stacked", True)), "rail_x0": num(rl.get("x0")), "rail_x1": num(rl.get("x1")),
            "front_h": num((s.get("front") or {}).get("h")), "tail_h": num((s.get("tail") or {}).get("h")),
            "post_pitch": num((s.get("sides") or {}).get("post_pitch"))}
    return {**look, "L": float(s["L"]), "W": float(s["W"]), "side_h": float((s.get("sides") or {}).get("h") or 0),
            "rail_y": float(rl.get("spacing") or 0) / 2,
            "hinge": [float(lift["hinge_x"]), -float(mc["hinge_d"])], "base": [float(mc["base_x"]), -float(mc["base_d"])],
            "lug": [float(lift["cyl_x"]), -float(mc["top_d"])], "ys": [float(v) for v in lift.get("cyl_y", [0])],
            "cyl_n": max(1, int(float(lift.get("cyl_n") or 1))), "bore": num(lift.get("bore")),
            "knee_through": hoist_parts(lift)[0].get("knee_through"),
            "cyl_min": ht["min"], "cyl_max": ht["max"], "stop": ht["stop"], "flat": round(ht["flat"], 2),
            "lim_deg": ht["lim_deg"], "lim_by": ht["lim_by"], "step": HOIST_SIM_STEP, "end_deg": round(end, 3), "by": by,
            "poses": [[round(v, 3) for v in at(d)] for d in degs]}


def hoist_cap(lift: dict) -> float | None:
    """แรงดันของกระบอก (กก.) จากขนาดลูกสูบและความดันใช้งาน — ไม่ได้กรอกครบ = None"""
    try:
        bore, bar = float(lift.get("bore") or 0), float(lift.get("pressure") or 0)
    except (TypeError, ValueError):
        return None
    if bore <= 0 or bar <= 0:
        return None
    return max(1, int(float(lift.get("cyl_n") or 1))) * math.pi / 4 * bore ** 2 * bar * 0.1 / (G / 1000.0)


HOIST_ROD_SF = 3.0      # ก้านกระบอกรับแรงอัด: แรงโก่งออยเลอร์ (ปลายหมุนสองข้าง) ต้องไม่ต่ำกว่าแรงดันของกระบอกคูณค่านี้ — เกณฑ์ของโปรแกรมเอง
HOIST_STROKE_STEP = 5.0  # องศา: ระยะห่างของแถวในตารางระยะชักตามมุมยก


def hoist_stroke(lift: dict) -> dict | None:
    """วิเคราะห์ระยะชักของกระบอก (รุ่น 2.48) สำหรับชุดยกแบบกรรไกร — ใช้การไล่มุมชุดเดียวกับ hoist_travel

    ความยาวกระบอก = ระยะสลักโคนกระบอกถึงสลักปลายก้าน · ระยะชักที่ใช้ = ความยาวที่มุมนั้น − ความยาวหดสุด
    (ไม่ได้กรอกความยาวหดสุด = นับจากความยาวตอนกระบะวางราบ)
    คืนตารางมุมยก → ความยาวกระบอก/ระยะชัก · ระยะชักที่ใช้ถึงมุมยกสุด · ระยะชักที่เหลือ · กระบอกที่ต้องใช้สำหรับมุมยกที่ต้องการ
    (tilt_want) · แรงดัน/แรงดึง ปริมาตรน้ำมัน เวลายก (ถ้ากรอกอัตราไหลของปั๊ม) · การโก่งของก้านตอนยืดสุด (ประมาณ)
    warn = คำเตือน (ข้อความ) ไม่ใช่ผลตัดสิน · คืน None ถ้าไม่ใช่ชุดยกแบบกรรไกรหรือยังไม่ได้กรอกตำแหน่งสลัก
    """
    ht = hoist_travel(lift, table=True)
    if not ht:
        return None
    tab = ht["tab"]
    degs, lens = [r[0] for r in tab], [r[3] for r in tab]
    num = lambda k: float(lift[k]) if lift.get(k) not in (None, "") else None
    flat, cmin, cmax = ht["flat"], ht["min"], ht["max"]
    # รุ่น 2.70: กระบอกที่ยืดสุดยังสั้นกว่าระยะสลักตอนวางราบ = ใส่ไม่ถึง (hoist_travel ไม่นับเป็นตัวจำกัดมุมยกอยู่แล้ว)
    # เดิมที่นี่ยังใช้ค่านั้นต่อ ได้คำตัดสินกลับด้าน ("ยาวกว่าที่ชุดแขนใช้") และล้มเมื่อกรอกมุมยกที่ต้องการ
    short = cmax is not None and cmax < flat - HOIST_FIT_TOL
    cuse = None if short else cmax
    fits = cmin is not None and cmin <= flat + HOIST_FIT_TOL
    ref = cmin if fits else flat                        # จุดเริ่มนับระยะชัก
    top = degs[-1]                                      # มุมสุดท้ายที่ชุดแขนไปถึงในการไล่มุม

    def at_deg(v):
        if v >= top:
            return lens[-1]
        j = min(int(v / HOIST_STEP), len(lens) - 2)
        return lens[j] + (lens[j + 1] - lens[j]) * (v - degs[j]) / HOIST_STEP

    def at_len(v):
        if v <= flat:
            return 0.0
        for j in range(1, len(lens)):
            if lens[j] >= v:
                return degs[j - 1] + (degs[j] - degs[j - 1]) * (v - lens[j - 1]) / max(lens[j] - lens[j - 1], 1e-12)
        return None

    end = ht["tilt"] if ht["tilt"] is not None else (ht["lim_deg"] if ht["lim_deg"] is not None else top)
    end_len = ht["tilt_len"] if ht["tilt_len"] is not None else at_deg(end)
    out = {"flat": flat, "min": cmin, "max": cmax, "stroke": (cmax - cmin) if cmin is not None and cmax is not None else None,
           "from_min": fits, "lim_deg": ht["lim_deg"], "lim_len": ht["lim_len"], "lim_by": ht["lim_by"], "stop": ht["stop"],
           "tilt": ht["tilt"], "by": ht["by"], "end": end, "end_len": end_len,
           "pre": (flat - cmin) if cmin is not None else None,          # ก้านที่ยืดอยู่แล้วตอนกระบะวางราบ
           "travel": end_len - flat, "used": end_len - ref,
           "left": (cuse - end_len) if cuse is not None and cuse >= end_len - 1e-6 else None,
           "pct": (100.0 * (end_len - cmin) / (cuse - cmin)) if fits and cuse is not None and cuse > cmin else None,
           "short": short, "warn": [], "warn_k": []}
    rows, d = [], 0.0
    marks = sorted({round(i * HOIST_STROKE_STEP, 3) for i in range(int(end / HOIST_STROKE_STEP) + 1)} | {round(end, 2)})
    for d in marks:
        ln = at_deg(d)
        d2 = min(d + 1.0, top)
        rows.append({"deg": d, "len": ln, "ext": ln - ref, "rate": ((at_deg(d2) - at_deg(d2 - 1.0)) if top >= 1.0 else 0.0),
                     "end": abs(d - end) < 0.006})
    out["tab"] = rows
    want = num("tilt_want")
    if want is not None:
        w = {"deg": want, "ok": None, "len": None, "stroke": None, "short": None, "why": None}
        reach = ht["lim_deg"] is None or want <= ht["lim_deg"] + 1e-9
        if want > top + 1e-9 or not reach:
            w["ok"], w["why"] = False, "linkage"
        else:
            w["len"] = at_deg(want)
            w["stroke"] = w["len"] - ref                # ระยะชักที่ต้องมี เมื่อความยาวหดสุดเท่าที่กรอก (หรือเท่าระยะสลักตอนวางราบ)
            if short:
                w["ok"], w["why"], w["short"] = False, "short", w["len"] - cmax
            elif ht["stop"] is not None and ht["stop"] < want - 1e-9:
                w["ok"], w["why"] = False, "stop"
            elif cuse is not None and cuse < w["len"] - 0.5:
                w["ok"], w["why"], w["short"] = False, "stroke", w["len"] - cuse
            elif cuse is not None or ht["stop"] is not None:
                w["ok"] = True
        out["want"] = w
        lim_txt = {"straight": "แขนล่างกับแผ่นแขนบนเหยียดเป็นเส้นตรง", "contact": "กระบอกแตะเพลาหัวเข่า",
                   "dead": "กระบอกดันต่อแล้วกระบะไม่ยกขึ้นอีก"}.get(ht["lim_by"], "สุดช่วงที่โปรแกรมไล่มุม")
        if w["why"] == "linkage":
            out["warn_k"].append("want")
            out["warn"].append(
                f"ต้องการมุมยก {want:g}° แต่ชุดแขนไปได้ถึง {top:.0f}° ({lim_txt}) — เปลี่ยนกระบอกให้ยาวขึ้นไม่ช่วย "
                "ต้องย้ายตำแหน่งสลักของชุดแขน หรือลดมุมยกที่ต้องการ" if ht["lim_by"] else
                f"ต้องการมุมยก {want:g}° แต่โปรแกรมไล่มุมยกถึง {top:.0f}° เท่านั้น — มุมที่ต้องการอยู่นอกช่วงที่โปรแกรมคำนวณ "
                f"(ชุดแขนยังไม่ถึงขีดก่อน {top:.0f}°) ลดมุมยกที่ต้องการให้ไม่เกิน {top:.0f}°")
        elif w["why"] == "short":
            out["warn_k"].append("want")
            out["warn"].append(f"ต้องการมุมยก {want:g}° แต่กระบอกที่กรอก (ยืดสุด {cmax:,.0f} มม.) ใส่ไม่ถึงตั้งแต่ตอนกระบะวางราบ "
                               f"— ที่ {want:g}° ระยะสลักของกระบอกต้องยาว {w['len']:,.0f} มม. ต้องใช้กระบอกที่ยืดสุดอย่างน้อยเท่านี้ และหดสุดไม่เกิน {flat:,.0f} มม.")
        elif w["why"] == "stroke":
            out["warn_k"].append("want")
            out["warn"].append(f"ต้องการมุมยก {want:g}° แต่กระบอกสุดระยะชักที่ {ht['tilt']:.0f}° — ที่ {want:g}° ระยะสลักของกระบอกยาว {w['len']:,.0f} มม. "
                               f"กระบอกที่กรอกยืดสุด {cmax:,.0f} มม. ขาด {w['short']:,.0f} มม. · ต้องใช้กระบอกที่ยืดสุดอย่างน้อย {w['len']:,.0f} มม. "
                               f"(ระยะชักอย่างน้อย {w['stroke']:,.0f} มม. เมื่อหดสุด {ref:,.0f} มม.) และหดสุดไม่เกิน {flat:,.0f} มม.")
        elif w["why"] == "stop":
            out["warn_k"].append("want")
            out["warn"].append(f"ต้องการมุมยก {want:g}° แต่ตัวหยุดมุมยกที่กรอกไว้หยุดที่ {ht['stop']:g}°")
    ft = hoist_fit(lift)                                  # รุ่น 2.58: ทางเลือกให้ได้มุมยกที่ต้องการพอดี (ข้อมูลช่วยตัดสินใจ)
    if ft:
        out["fit"] = ft
    if lift.get("cyl_name"):                              # รุ่น 2.57: ชื่อกระบอก/ชุดยกจากคลัง (แสดงผลเท่านั้น)
        out["cyl_name"] = str(lift["cyl_name"])
    if isinstance(lift.get("kit"), dict) and lift["kit"].get("name"):
        out["kit_name"] = str(lift["kit"]["name"])
    # รุ่น 2.55: บอกตรง ๆ ว่าอะไรจำกัดมุมยก และเปลี่ยนกระบอกแล้วอะไรจะเปลี่ยน (ผู้ใช้เปลี่ยนกระบอกแล้วเห็นว่ามุมยกสุดไม่เปลี่ยน)
    lim_t = {"straight": "แขนล่างกับแผ่นแขนบนเหยียดเป็นเส้นตรง", "contact": "กระบอกแตะเพลาหัวเข่า",
             "dead": "กระบอกดันต่อแล้วกระบะไม่ยกขึ้นอีก"}.get(ht["lim_by"], "")
    if short:
        out["limit"], out["verdict"] = "short", (
            f"กระบอกที่กรอกยืดสุด {cmax:,.0f} มม. <b>สั้นกว่าระยะสลักโคนกระบอกถึงสลักปลายก้านตอนกระบะวางราบ ({flat:,.0f} มม.) — ใส่ไม่ถึง</b> "
            f"โปรแกรมจึงไม่ใช้ความยาวนี้หามุมยกสุด · ตรวจความยาวกระบอก (วัดสลักถึงสลัก) และตำแหน่งสลักกับของจริง · "
            f"ตามตำแหน่งสลักที่กรอก ต้องใช้กระบอกที่หดสุดไม่เกิน {flat:,.0f} มม. และยืดสุดอย่างน้อย {end_len:,.0f} มม. ถ้าจะยกถึง {end:.0f}°")
    elif cmax is None and ht["stop"] is None:
        out["limit"], out["verdict"] = "none", ("ยังไม่ได้กรอกความยาวกระบอก — กรอกความยาวหดสุดและระยะชัก (หรือยืดสุด) ของกระบอกที่ติดตั้ง "
                                              "เพื่อให้โปรแกรมบอกมุมยกสุดและระยะชักที่เหลือของกระบอกนั้น")
    elif ht["by"] == "stroke":
        out["limit"], out["verdict"] = "stroke", (
            f"มุมยกสุด {end:.1f}° ถูกจำกัดโดยระยะชักของกระบอก (ยืดสุด {cmax:,.0f} มม.) — เปลี่ยนเป็นกระบอกที่ยืดสุดยาวขึ้น มุมยกสุดจะเพิ่ม"
            + (f" จนถึงขีดของชุดแขนที่ {ht['lim_deg']:.1f}° (กระบอกยาว {ht['lim_len']:,.0f} มม.)" if ht["lim_deg"] is not None else ""))
    elif ht["by"] == "stop":
        out["limit"], out["verdict"] = "stop", (f"มุมยกสุด {end:.1f}° ถูกจำกัดโดยตัวหยุดมุมยกที่กรอกไว้ ไม่ใช่กระบอก — เปลี่ยนกระบอกแล้วมุมยกสุดไม่เปลี่ยน "
                                               "เปลี่ยนเฉพาะระยะชักที่ใช้และที่เหลือ")
    elif ht["by"] == "linkage":
        out["limit"], out["verdict"] = "linkage", (
            f"มุมยกสุด {end:.1f}° ถูกจำกัดโดยชุดแขน ({lim_t}) ไม่ใช่กระบอก — กระบอกที่กรอกยืดสุด {cmax:,.0f} มม. ยาวกว่าที่ชุดแขนใช้ ({end_len:,.0f} มม.) "
            f"จึงเปลี่ยนเป็นกระบอกที่ระยะชักยาวขึ้นแล้ว<b>มุมยกสุดไม่เปลี่ยน</b> เปลี่ยนเฉพาะระยะชักที่เหลือ · กระบอกจะเป็นตัวจำกัดก็ต่อเมื่อยืดสุดสั้นกว่า {end_len:,.0f} มม."
            if cmax is not None else f"มุมยกสุด {end:.1f}° ถูกจำกัดโดยชุดแขน ({lim_t})")
    else:                                               # กรอกยืดสุดแล้ว แต่ทั้งกระบอกและชุดแขนไม่หยุดกระบะในช่วงที่ไล่มุม
        out["limit"] = "nolimit"
        out["verdict"] = (f"กระบอกที่กรอกยืดสุด {cmax:,.0f} มม. ยาวกว่าที่ชุดแขนใช้ถึง {top:.0f}° ({lens[-1]:,.0f} มม.) และตามตำแหน่งสลักที่กรอก "
                          f"ชุดแขนก็ไม่ถึงขีดก่อน {top:.0f}° — <b>โปรแกรมจึงหามุมยกสุดไม่ได้ และเปลี่ยนกระบอกแล้วผลไม่เปลี่ยน</b> · ของจริงกระบะยกถึง {top:.0f}° ไม่ได้ "
                          "แปลว่าตำแหน่งสลักที่กรอกน่าจะคลาดจากของจริง หรือมีตัวหยุดมุมยก: ตรวจตำแหน่งสลักหัวเข่า สลักปลายก้าน และจุดหมุนบนเฟรมล่าง "
                          "ตอบช่อง \"เพลาหัวเข่าเป็นเพลายาวพาดข้ามแนวกระบอก\" หรือกรอกมุมของตัวหยุด/มุมยกสุดที่วัดจากของจริง") if cmax is not None else ""
        if out["verdict"]:
            out["warn_k"].append("want")
            out["warn"].append(out["verdict"].replace("<b>", "").replace("</b>", ""))
    try:
        bore, rod, bar = float(lift.get("bore") or 0), float(lift.get("cyl_rod") or 0), float(lift.get("pressure") or 0)
    except (TypeError, ValueError):
        bore = rod = bar = 0.0
    n_c = max(1, int(float(lift.get("cyl_n") or 1)))
    out["cyl_n"], out["bore"], out["rod"], out["bar"] = n_c, bore or None, rod or None, bar or None
    if bore > 0:
        a_b = math.pi / 4 * bore ** 2
        a_r = a_b - math.pi / 4 * rod ** 2 if 0 < rod < bore else None
        out["vol_l"] = n_c * a_b * max(out["travel"], 0.0) / 1e6           # น้ำมันที่ต้องจ่ายเข้าด้านลูกสูบ จากวางราบถึงมุมยกสุด
        out["vol_full_l"] = n_c * a_b * out["stroke"] / 1e6 if out["stroke"] else None
        if a_r:
            out["ret_l"] = n_c * a_r * max(out["travel"], 0.0) / 1e6
            out["tank_l"] = out["vol_l"] - out["ret_l"]                    # ระดับน้ำมันในถังที่ลดลงตอนยกสุด = ปริมาตรก้านที่ยืดออก
        if bar > 0:
            out["push_kg"] = n_c * a_b * bar * 0.1 / (G / 1000.0)
            if a_r:
                out["pull_kg"] = n_c * a_r * bar * 0.1 / (G / 1000.0)
            if rod > 0:
                # การโก่งของก้าน (ประมาณ): ออยเลอร์ปลายหมุนสองข้าง คิดทั้งความยาวสลักถึงสลักเป็นก้านเปล่า (เผื่อไว้ — เสื้อกระบอกแข็งกว่าก้าน)
                ll = max(end_len, 1.0)
                pcr = math.pi ** 2 * 205000.0 * (math.pi * rod ** 4 / 64) / ll ** 2
                one = a_b * bar * 0.1
                out["rod_chk"] = {"L": ll, "pcr_kg": pcr / (G / 1000.0), "push_kg": one / (G / 1000.0), "sf": pcr / one, "need": HOIST_ROD_SF}
                if pcr / one < HOIST_ROD_SF:
                    out["warn_k"].append("rod")
                    out["warn"].append(f"ก้านกระบอก Ø{rod:g} มม. ตอนยืดถึง {ll:,.0f} มม.: แรงโก่ง (ประมาณ) {pcr / (G / 1000.0):,.0f} กก. เป็น {pcr / one:.1f} เท่า"
                                       f"ของแรงดันกระบอกเต็มความดัน ({one / (G / 1000.0):,.0f} กก.) ต่ำกว่า {HOIST_ROD_SF:g} เท่าที่โปรแกรมใช้เป็นเกณฑ์ "
                                       "— ตรวจกับตารางการโก่งของผู้ผลิตกระบอก")
        lpm = num("pump_lpm")
        if lpm:
            out["pump_lpm"], out["up_s"] = lpm, out["vol_l"] / lpm * 60.0
    return out


# ---- รุ่น 2.46: ขนาดชิ้นส่วนของชุดยกแบบกรรไกร (lift.parts) — ใช้ตรวจกำลังของสลัก แผ่นแขน แขนล่าง หูยก และตรวจการชนระหว่างยก
# ช่องที่ไม่ได้กรอกใช้ค่าตั้งต้นของโปรแกรม (ค่าทั่วไป ไม่ใช่ของจริง) และผลจะบอกเสมอว่าช่องไหนยังเป็นค่าตั้งต้น
HOIST_PARTS = (("pin_d", "Ø สลักของชุดยก (หูยก หัวเข่า จุดหมุนบนเฟรมล่าง)", "มม."),
               ("pin_rod_d", "Ø สลักปลายก้านกระบอก", "มม."),
               ("pin_mat", "วัสดุสลัก", ""),
               ("plate_t", "ความหนาแผ่นแขนบน ต่อแผ่น", "มม."),
               ("plate_n", "จำนวนแผ่นแขนบน", "แผ่น"),
               ("plate_e", "ระยะจากศูนย์รูสลักถึงขอบแผ่นแขนบน", "มม."),
               ("arm_sec", "หน้าตัดแขนล่าง", ""),
               ("arm_n", "จำนวนแขนล่าง", "ตัว"),
               ("lug_t", "ความหนาหูยกของกระบะ ต่อแผ่น", "มม."),
               ("lug_n", "จำนวนแผ่นหูยก", "แผ่น"),
               ("lug_w", "ความกว้างหูยกตรงรูสลัก", "มม."),
               ("mat", "วัสดุแผ่นแขนบน แขนล่าง และหูยก", ""),
               ("cyl_od", "Ø นอกของเสื้อกระบอก", "มม."),
               ("width", "ความกว้างรวมของชุดยก (นอกสุดถึงนอกสุด)", "มม."),
               ("knee_through", "เพลาหัวเข่าเป็นเพลายาวพาดข้ามแนวกระบอก (yes / no)", ""),
               ("sub_cross_x", "คานขวางของเฟรมล่างใต้ชุดยก: ระยะจากหน้า", "มม."),
               ("sub_cross_sec", "หน้าตัดคานขวางของเฟรมล่าง", ""),
               ("sub_cross_d", "หลังคานขวางของเฟรมล่าง ต่ำกว่าท้องพื้น", "มม."),
               # รุ่น 2.60: บานพับท้าย · จุดหมุนบนเฟรมล่าง · รอยเชื่อม
               ("hinge_pin_d", "Ø สลักบานพับท้าย", "มม."),
               ("hinge_n", "จำนวนบานพับท้าย", "ชุด"),
               ("hinge_t", "ความหนารวมของหูบานพับด้านที่บางกว่า ต่อบานพับหนึ่งชุด", "มม."),
               ("hinge_w", "ความกว้างหูบานพับตรงรูสลัก", "มม."),
               ("base_t", "ความหนาหูจุดหมุนบนเฟรมล่าง ต่อแผ่น", "มม."),
               ("base_n", "จำนวนแผ่นหูจุดหมุนบนเฟรมล่าง", "แผ่น"),
               ("base_sec", "หน้าตัดคานที่รับจุดหมุนของชุดยกบนเฟรมล่าง", ""),
               ("base_span", "ช่วงของคานที่รับจุดหมุน (ระหว่างคานยาวของเฟรมล่าง)", "มม."),
               ("weld_allow", "ความเค้นเฉือนที่ยอมให้ของรอยเชื่อม (วิศวกรกำหนด)", "MPa"),
               ("lug_weld", "ความยาวรอยเชื่อมรวมของหูยกกับโครงพื้น", "มม."),
               ("hinge_weld", "ความยาวรอยเชื่อมรวมของหูบานพับ ต่อบานพับหนึ่งชุด (ด้านที่สั้นกว่า)", "มม."),
               ("base_weld", "ความยาวรอยเชื่อมรวมของหูจุดหมุนบนเฟรมล่าง", "มม."))
HOIST_PART_LABEL = {k: nm for k, nm, _ in HOIST_PARTS}
# ช่องที่ต้องกรอกจากของจริงจึงจะใช้ผลได้ (ไม่รวมจำนวนชิ้นและช่องที่ไม่บังคับ)
HOIST_PART_NEED = ("pin_d", "pin_mat", "plate_t", "plate_e", "arm_sec", "lug_t", "lug_w", "mat", "cyl_od", "width",
                   "hinge_pin_d", "hinge_t", "hinge_w", "base_t")
HOIST_PART_DEF = {"pin_d": 40.0, "pin_mat": "SS400", "plate_t": 10.0, "plate_n": 2, "arm_sec": "box 50x30x3.2", "arm_n": 2,
                  "lug_t": 12.0, "lug_n": 2, "mat": "SS400", "width": 400.0, "sub_cross_sec": "box 75x45x3.2",
                  "hinge_pin_d": 30.0, "hinge_n": 2, "hinge_t": 12.0, "base_t": 10.0, "base_n": 2}
HOIST_BUCKLE_SF = 3.0   # แขนล่างรับแรงอัด: แรงอัดต้องไม่เกินแรงโก่งออยเลอร์ (ปลายหมุนสองข้าง) หารค่านี้ — เกณฑ์ของโปรแกรมเอง
HOIST_CLASH_PEN = 5.0   # มม.: ภาพด้านข้างของชิ้นส่วนทับกันลึกเกินเท่านี้ = แจ้งว่าชน (รูปชิ้นส่วนเป็นรูปทั่วไป จึงเผื่อไว้)
HOIST_CLASH_NEAR = 10.0  # มม.: ห่างกันไม่ถึงเท่านี้ = แจ้งว่าชิด (ข้อมูล)


# ---------------------------------------------------------------- รุ่น 2.58: ตัวช่วยจากมุมยกที่ต้องการ
# โจทย์กลับด้านของการวิเคราะห์ระยะชัก: ผู้ใช้บอกมุมยกที่ต้องการ (lift.tilt_want) โปรแกรมบอกทางเลือกที่ทำให้ได้มุมนั้นพอดี
#   (ก) คงตำแหน่งติดตั้ง — กระบอกต้องยืดสุดเท่าไร  (ข) คงตำแหน่งและกระบอก — ต้องมีตัวหยุดมุมยก
#   (ค) คงกระบอก — เลื่อนชุดยกทั้งชุดไปข้างหน้า/ข้างหลังเท่าไร กระบอกจึงสุดระยะชักที่มุมนั้นพอดี
# เป็นข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน · ไม่ได้ตรวจว่าตำแหน่งใหม่ชนคานขวางหรือมีที่ยึดบนเฟรมล่างหรือไม่
HOIST_MOVE_STEP = 20.0      # มม.: ขั้นของการไล่หาตำแหน่งชุดยก
HOIST_MOVE_GAP = 150.0      # มม.: สลักตัวท้ายสุดของชุดยกต้องอยู่หน้าบานพับอย่างน้อยเท่านี้
HOIST_FIT_OK = 0.3          # องศา: มุมยกสุดห่างจากมุมที่ต้องการไม่เกินเท่านี้ = ตรงแล้ว ไม่ต้องเสนอทางเลือก
_HOIST_FIT_CACHE: dict = {}


def hoist_shift(lift: dict, d: float) -> dict:
    """ค่าชุดยกเมื่อเลื่อนชุดยกทั้งชุดตามยาว d มม. (บวก = ไปทางท้าย) — บานพับอยู่ที่เดิม ระดับของสลักทุกจุดเท่าเดิม"""
    mc = lift["mech"]
    return {**lift, "cyl_x": float(lift["cyl_x"]) + d,
            "mech": {**mc, **{k: float(mc[k]) + d for k in ("base_x", "knee_x", "rod_x")}}}


def hoist_fit(lift: dict) -> dict | None:
    """ตัวช่วยจากมุมยกที่ต้องการ (รุ่น 2.58) — คืน None ถ้าไม่ได้กรอกมุมยกที่ต้องการ หรือไม่ใช่ชุดยกแบบกรรไกรที่กรอกสลักครบ

    cyl  = คงตำแหน่งติดตั้ง: ความยาวยืดสุด/ระยะชักที่กระบอกต้องมีเพื่อสุดระยะชักที่มุมที่ต้องการพอดี
    stop = คงตำแหน่งและกระบอกที่กรอก: ต้องมีตัวหยุดมุมยก (กระบอกที่กรอกยกเลยมุมที่ต้องการ หรือยังไม่ได้กรอกความยาวกระบอก)
    move = คงกระบอกที่กรอก: ระยะเลื่อนชุดยกทั้งชุดที่ทำให้กระบอกสุดระยะชักที่มุมที่ต้องการพอดี (ต้องกรอกความยาวยืดสุด)
    """
    import json
    if lift.get("tilt_want") in (None, ""):
        return None
    key = json.dumps({k: lift.get(k) for k in ("type", "hinge_x", "cyl_x", "mech", "parts", "cyl_min", "cyl_max", "tilt_want", "tilt_stop", "bore")},
                     sort_keys=True, default=str)
    if key in _HOIST_FIT_CACHE:
        return _HOIST_FIT_CACHE[key]
    want = float(lift["tilt_want"])
    ht = hoist_travel(lift, table=True)
    if not ht:
        return None
    degs, lens = [r[0] for r in ht["tab"]], [r[3] for r in ht["tab"]]
    flat, cmin, cmax, top = ht["flat"], ht["min"], ht["max"], degs[-1]
    if cmax is not None and cmax < flat - HOIST_FIT_TOL:
        cmax = None                                        # กระบอกที่ใส่ไม่ถึง: ไม่ใช้เป็นฐานของทางเลือก (คำเตือนอยู่ที่การวิเคราะห์ระยะชักแล้ว)
    ref = cmin if cmin is not None and cmin <= flat + HOIST_FIT_TOL else flat
    out = {"want": want, "reach": want <= top + 1e-9, "top": top, "lim_by": ht["lim_by"], "cyl": None, "stop": None, "move": None,
           "now": {"deg": ht["tilt"], "by": ht["by"]} if ht["tilt"] is not None else None,
           "ok": bool(ht["tilt"] is not None and ht["by"] in ("stroke", "stop") and abs(ht["tilt"] - want) <= HOIST_FIT_OK)}
    if out["reach"]:
        j = min(int(want / HOIST_STEP), len(lens) - 2)
        need = lens[j] + (lens[j + 1] - lens[j]) * (want - degs[j]) / HOIST_STEP if len(lens) > 1 else flat
        out["cyl"] = {"max": need, "stroke": need - ref, "min": ref, "min_le": flat,
                      "have": cmax, "diff": (cmax - need) if cmax is not None else None}
        if ht["stop"] is None and (cmax is None or cmax > need + 0.5):
            out["stop"] = {"deg": want, "else_deg": ht["tilt"], "else_by": ht["by"]}
    if cmax is not None and want <= HOIST_SWEEP:
        mc = lift["mech"]
        xs = [float(lift["cyl_x"])] + [float(mc[k]) for k in ("base_x", "knee_x", "rod_x")]
        hx = float(lift["hinge_x"])
        d_lo, d_hi = -min(xs), hx - HOIST_MOVE_GAP - max(xs)
        base = {k: v for k, v in lift.items() if k != "tilt_stop"}

        def at(d):                                         # มุมที่กระบอกสุดระยะชักเมื่อเลื่อนชุดยก d · inf = กระบอกไม่ใช่ตัวจำกัด (ยกเลยมุมที่ต้องการแน่นอน)
            try:
                h = hoist_travel(hoist_shift(base, d))
            except ValueError:
                return None, None
            if not h:
                return None, None
            return (h["tilt"] if h["by"] == "stroke" else math.inf), h

        mv = {"d_lo": d_lo, "d_hi": d_hi, "found": False}
        if d_hi > d_lo:
            n = max(1, int(math.ceil((d_hi - d_lo) / HOIST_MOVE_STEP)))
            pts = [(d_lo + (d_hi - d_lo) * i / n) for i in range(n + 1)]
            if d_lo < 0.0 < d_hi:
                pts = sorted(set(pts + [0.0]))
            vals = [(d, at(d)[0]) for d in pts]
            vals = [(d, v) for d, v in vals if v is not None]
            cross = [(a, b) for a, b in zip(vals, vals[1:])
                     if (a[1] - want) * (b[1] - want) <= 0 and not (math.isinf(a[1]) and math.isinf(b[1]))]
            if cross:
                (a, va), (b, vb) = min(cross, key=lambda q: min(abs(q[0][0]), abs(q[1][0])))
                for _ in range(24):
                    if abs(b - a) < 0.25:
                        break
                    m = 0.5 * (a + b)
                    vm = at(m)[0]
                    if vm is None:
                        break
                    if (va - want) * (vm - want) <= 0:
                        b, vb = m, vm
                    else:
                        a, va = m, vm
                d = float(round(0.5 * (a + b)))
                v, h = at(d)
                if v is not None and not math.isinf(v):
                    sh = hoist_shift(lift, d)
                    hu0, hu1 = hoist_unit(lift), hoist_unit(sh)
                    r0, r1 = hx - float(lift["cyl_x"]), hx - float(sh["cyl_x"])
                    mv.update({"found": True, "d": d, "tilt": v, "cyl_x": sh["cyl_x"], "gap": r1,
                               "mech": {k: sh["mech"][k] for k in ("base_x", "knee_x", "rod_x")},
                               "lim_deg": h["lim_deg"], "near": "near" in h["warn_k"],
                               "thrust": (hu1["thrust"] / r1) / (hu0["thrust"] / r0) if hu0 and hu1 and r0 > 0 and r1 > 0 else None})
            if not mv["found"] and vals:
                # ไม่มีตำแหน่งที่พอดี: บอกว่าขาดด้านไหน และตำแหน่งที่ใกล้ที่สุดได้มุมเท่าไร
                fin = [(d, v) for d, v in vals if not math.isinf(v)]
                if all(v > want for _d, v in vals):
                    mv["why"] = "over"                     # เลื่อนไปหน้าสุดแล้วกระบอกยังยกเลยมุมที่ต้องการ (หรือกระบอกไม่ใช่ตัวจำกัด)
                    mv["best"] = {"d": vals[0][0], "tilt": None if math.isinf(vals[0][1]) else vals[0][1]}
                elif all(v < want for _d, v in vals):
                    mv["why"] = "under"                    # เลื่อนไปท้ายสุดแล้วกระบอกยังยกไม่ถึงมุมที่ต้องการ
                    mv["best"] = {"d": fin[-1][0], "tilt": fin[-1][1]} if fin else None
                else:
                    mv["why"] = "gap"
        else:
            mv["why"] = "room"                             # ไม่มีที่ให้เลื่อน (ชุดยกยาวเกือบเต็มช่วงหน้าพื้นถึงบานพับ)
        out["move"] = mv
    out["lines"] = _hoist_fit_lines(out, ht, cmax)
    if len(_HOIST_FIT_CACHE) > 32:
        _HOIST_FIT_CACHE.clear()
    _HOIST_FIT_CACHE[key] = out
    return out


def _hoist_fit_lines(ft: dict, ht: dict, cmax) -> list:
    """ข้อความของทางเลือกแต่ละข้อ (ใช้ทั้งหน้าจอและรายงาน) · act = ค่าที่ปุ่ม "เติมลงฟอร์ม" จะใส่ให้ (ชื่อช่องของฟอร์ม)"""
    want, L = ft["want"], []
    now = ft.get("now")
    if ft.get("ok"):
        if now["by"] == "stroke":                          # กระบอกสุดระยะชักที่มุมที่ต้องการอยู่แล้ว: ไม่มีอะไรต้องเสนอ
            return [{"k": "ok", "t": f"ตำแหน่งติดตั้งและกระบอกที่กรอกได้มุมยก {now['deg']:.1f}° ตรงกับที่ต้องการแล้ว (กระบอกสุดระยะชักที่มุมนี้)"}]
        L.append({"k": "ok", "t": f"ตัวหยุดมุมยกที่กรอกหยุดกระบะที่ {now['deg']:g}° ตรงกับที่ต้องการแล้ว — ทางเลือกข้อถัดไปใช้เมื่ออยากให้กระบอกสุดระยะชักที่มุมนี้เองโดยไม่พึ่งตัวหยุด"})
    elif now and now["by"] == "stop" and now["deg"] < want - HOIST_FIT_OK:
        L.append({"k": "stoplow", "t": f"ตัวหยุดมุมยกที่กรอกหยุดกระบะที่ {now['deg']:g}° ต่ำกว่ามุมที่ต้องการ {want:g}° — ต้องย้ายตัวหยุดไปที่ {want:g}° ด้วย",
                  "act": {"lift.tilt_stop": want}, "btn": f"เติมตัวหยุด {want:g}° ลงฟอร์ม"})
    lim_txt = {"straight": "แขนล่างกับแผ่นแขนบนเหยียดเป็นเส้นตรง", "contact": "กระบอกแตะเพลาหัวเข่า",
               "dead": "กระบอกดันต่อแล้วกระบะไม่ยกขึ้นอีก"}.get(ft["lim_by"], "สุดช่วงที่โปรแกรมไล่มุม")
    if not ft["reach"]:
        L.append({"k": "reach", "t": (f"ตำแหน่งติดตั้งนี้ยกถึง {want:g}° ไม่ได้ ไม่ว่าจะใช้กระบอกยาวเท่าไร — ชุดแขนไปได้ถึง {ft['top']:.0f}° ({lim_txt}) "
                                      "ต้องเลื่อนชุดยกเข้าใกล้บานพับ หรือลดมุมยกที่ต้องการ") if ft["lim_by"] in ("straight", "contact", "dead") else
                  f"โปรแกรมไล่มุมยกถึง {ft['top']:.0f}° เท่านั้น จึงหาทางเลือกสำหรับมุมยก {want:g}° ให้ไม่ได้"})
    c = ft["cyl"]
    if c:
        t = (f"คงตำแหน่งติดตั้งนี้ → ใช้กระบอกที่ยืดสุด {c['max']:,.0f} มม. (สลักถึงสลัก) = ระยะชัก {c['stroke']:,.0f} มม. "
             f"เมื่อหดสุด {c['min']:,.0f} มม. · หดสุดต้องไม่เกิน {c['min_le']:,.0f} มม. — กระบอกจะสุดระยะชักที่ {want:g}° พอดี")
        if c["have"] is not None:
            t += (" · กระบอกที่กรอกพอดีแล้ว" if abs(c["diff"]) <= 0.5 else
                  f" · กระบอกที่กรอก (ยืดสุด {c['have']:,.0f} มม.) สั้นไป {-c['diff']:,.0f} มม." if c["diff"] < 0 else
                  f" · กระบอกที่กรอก (ยืดสุด {c['have']:,.0f} มม.) ยาวเกิน {c['diff']:,.0f} มม.")
        L.append({"k": "cyl", "t": t})
    sp = ft["stop"]
    if sp:
        els = (f"กระบอกที่กรอกจะยกไปถึง {sp['else_deg']:.0f}°" if sp["else_by"] == "stroke" else
               f"ชุดแขนจะถึงขีดที่ {sp['else_deg']:.0f}° ด้วยแรงดันเต็มของกระบอก" if sp["else_by"] == "linkage" else
               "โปรแกรมหามุมยกสุดไม่ได้ (กระบอกยาวกว่าที่ชุดแขนใช้ในช่วงที่ไล่มุม)" if cmax is not None else "ยังไม่ได้กรอกความยาวกระบอก จึงไม่รู้ว่ากระบอกหยุดที่มุมไหน")
        L.append({"k": "stop", "t": f"คงตำแหน่งและกระบอก → ใส่ตัวหยุดมุมยก (โซ่/สลิงจำกัดมุม หรือวาล์วตัดยก) ที่ {want:g}° — ถ้าไม่มีตัวหยุด {els}",
                  "act": {"lift.tilt_stop": want}, "btn": f"เติมตัวหยุด {want:g}° ลงฟอร์ม"})
    mv = ft["move"]
    if mv:
        if mv.get("found"):
            d = mv["d"]
            if abs(d) < 1.0:
                t = f"คงกระบอกที่กรอก → ตำแหน่งชุดยกปัจจุบันพอดีแล้ว: กระบอกสุดระยะชักที่ {mv['tilt']:.1f}°"
                act = None
            else:
                t = (f"คงกระบอกที่กรอก (ยืดสุด {cmax:,.0f} มม.) → เลื่อนชุดยกทั้งชุดไปทาง{'ท้าย (เข้าหาบานพับ)' if d > 0 else 'หน้า (ออกห่างบานพับ)'} {abs(d):,.0f} มม. "
                     f"ให้หูยกห่างจากหน้า {mv['cyl_x']:,.0f} มม. (ห่างบานพับ {mv['gap']:,.0f} มม.) — กระบอกจะสุดระยะชักที่ {mv['tilt']:.1f}°")
                if mv.get("thrust"):
                    t += f" · แรงกระบอกตอนเริ่มยกประมาณ {mv['thrust']:.2f} เท่าของตำแหน่งเดิม"
                act = {"lift.cyl_x": mv["cyl_x"], "lift.mech.base_x": mv["mech"]["base_x"], "lift.mech.knee_x": mv["mech"]["knee_x"], "lift.mech.rod_x": mv["mech"]["rod_x"]}
            if mv.get("near"):
                t += f" · มุมนี้อยู่ใกล้ขีดของชุดแขน ({mv['lim_deg']:.0f}°) ตรวจกับของจริง"
            ln = {"k": "move", "t": t}
            if act:
                ln.update({"act": act, "btn": "เติมตำแหน่งนี้ลงฟอร์ม"})
            L.append(ln)
        elif mv.get("why") == "over":
            b = mv.get("best") or {}
            L.append({"k": "move", "t": f"คงกระบอกที่กรอก (ยืดสุด {cmax:,.0f} มม.) → เลื่อนชุดยกไปหน้าสุดเท่าที่พื้นมี ({abs(mv['d_lo']):,.0f} มม.) แล้วกระบอกนี้ยังยกเลย {want:g}° "
                                        + (f"(ได้ {b['tilt']:.0f}°) " if b.get("tilt") is not None else "") + "— ใช้กระบอกที่สั้นลง หรือใส่ตัวหยุดมุมยก"})
        elif mv.get("why") == "under":
            b = mv.get("best") or {}
            L.append({"k": "move", "t": f"คงกระบอกที่กรอก (ยืดสุด {cmax:,.0f} มม.) → เลื่อนชุดยกเข้าหาบานพับจนสุด ({mv['d_hi']:,.0f} มม.) แล้วกระบอกนี้ยังยกได้"
                                        + (f"แค่ {b['tilt']:.0f}° " if b.get("tilt") is not None else "ไม่ถึง ") + f"— ต้องใช้กระบอกที่ระยะชักยาวขึ้นจึงจะถึง {want:g}°"})
        elif mv.get("why") == "room":
            L.append({"k": "move", "t": "คงกระบอกที่กรอก → ไม่มีที่ให้เลื่อนชุดยก (ชุดยกยาวเกือบเต็มช่วงจากหน้าพื้นถึงบานพับ)"})
    return L

# ---------------------------------------------------------------- รุ่น 2.59: แรงของชุดยกตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท
# เดิมแรงของชุดยกคิดเฉพาะตอนเริ่มยก (กระบะวางราบ) — รุ่นนี้ไล่ทุกมุมจนยกสุด: สมดุลของกลไกที่ท่าจริงของแต่ละมุม
# (ตำแหน่งหัวเข่า/ปลายก้านจาก hoist_travel) กับโมเมนต์ของน้ำหนักรอบบานพับที่เปลี่ยนตามมุม
#   โมเมนต์ของน้ำหนักรอบบานพับ = Σ W·(a·cos θ − b·sin θ)   a = ระยะแนวนอนจากบานพับถึงจุดศูนย์ถ่วงตอนวางราบ · b = ความสูงเหนือบานพับ
# คิดแบบของบรรทุกยังอยู่ครบไม่ไหลออก (ค่าสูงสุดที่เป็นไปได้ของช่วงปลาย) · ไม่คิดแรงเสียดทานของสลักและน้ำหนักของชุดยกเอง
# เป็นข้อมูลและคำเตือน ไม่ใช่แถวเกณฑ์ผ่าน/ไม่ผ่าน
HOIST_FORCE_STEP = 5.0      # องศา: ระยะห่างของแถวในตารางแรงตลอดช่วงยก
HOIST_SING = 0.20           # เกณฑ์ของโปรแกรมเอง: คานงัดของชุดแขนเหลือไม่ถึง 20 % ของค่าสูงสุดก่อนหน้า = เข้าช่วงที่แรงพุ่งไม่จำกัด (ใกล้ขีดของชุดแขน)
HOIST_PEAK_TOL = 1.02       # แรงกระบอกสูงสุดมากกว่าตอนเริ่มยกเกินเท่านี้ = เตือนว่าจุดหนักสุดไม่ได้อยู่ตอนเริ่มยก
LOAD_CG_FRAC = 0.5          # ไม่ได้กรอกความสูงจุดศูนย์ถ่วงของของบรรทุก: ครึ่งหนึ่งของความสูงฝาข้าง (ของเต็มเสมอขอบ)
KERB_CG_FRAC = 0.7          # ไม่ได้กรอกความสูงจุดศูนย์ถ่วงของรถเปล่า: สมมติ 0.7 เท่าของความสูงท้องพื้นกระบะจากพื้นดิน


def hoist_force(lift: dict, m0: float, mb: float, w: float, end: float | None = None) -> dict | None:
    """แรงของชุดยกแบบกรรไกรตลอดช่วงยก (รุ่น 2.59)

    m0 = โมเมนต์ของน้ำหนักที่ยกรอบบานพับตอนวางราบ (กก.·มม. = แรงยกแนวดิ่งที่หูยก × ระยะหูยกถึงบานพับ)
    mb = Σ น้ำหนัก × ความสูงของจุดศูนย์ถ่วงเหนือสลักบานพับ (กก.·มม.) · w = น้ำหนักที่ยกรวม (กก.) — ทั้งสามคูณตัวคูณตอนยกมาแล้ว
    end = มุมยกสุดที่จะไล่ถึง (None = ถึงขีดของชุดแขน หรือสุดช่วงที่โปรแกรมไล่มุม)
    คืน rows ทุกขั้นมุมของ hoist_travel: thrust = แรงกระบอก · arm = แรงในแขนล่าง (+ อัด) · top = แรงที่สลักหูยก
    · hinge = แรงที่บานพับ (hx แนวนอน · hz แนวดิ่ง) หน่วย กก. รวมสองข้าง · None ถ้าไม่ใช่ชุดยกแบบกรรไกรที่กรอกสลักครบ
    """
    ht = hoist_travel(lift, table=True)
    if not ht or m0 <= 0:
        return None
    mc = lift["mech"]
    C0 = (float(lift["cyl_x"]), -float(mc["top_d"]))
    H = (float(lift["hinge_x"]), -float(mc["hinge_d"]))
    D = (float(mc["base_x"]), -float(mc["base_d"]))
    sgn = -1.0 if C0[0] < H[0] else 1.0
    cr = lambda a, b: a[0] * b[1] - a[1] * b[0]
    top_deg = ht["tab"][-1][0]
    end = top_deg if end is None else min(float(end), top_deg)
    rows, sing, tau_ref, den_ref, tau_sgn = [], None, 0.0, 0.0, 0.0
    for deg, A, B, ln_ in ht["tab"]:
        if deg > end + 1e-9:
            break
        th = sgn * math.radians(deg)
        cs, sn = math.cos(th), math.sin(th)
        C = (H[0] + cs * (C0[0] - H[0]) - sn * (C0[1] - H[1]), H[1] + sn * (C0[0] - H[0]) + cs * (C0[1] - H[1]))
        la, lb = math.hypot(A[0] - D[0], A[1] - D[1]), math.hypot(B[0] - D[0], B[1] - D[1])
        ua, ub = ((A[0] - D[0]) / la, (A[1] - D[1]) / la), ((B[0] - D[0]) / lb, (B[1] - D[1]) / lb)
        den = cr((C[0] - A[0], C[1] - A[1]), ua)
        if abs(den) < 1e-6:
            sing = deg
            break                                          # แขนล่างกับแผ่นแขนบนเหยียดตรง: แรงไม่จำกัด (ขีดของชุดแขน)
        k = cr((B[0] - C[0], B[1] - C[1]), ub) / den
        f = (k * ua[0] + ub[0], k * ua[1] + ub[1])
        tau = cr((C[0] - H[0], C[1] - H[1]), f)            # โมเมนต์รอบบานพับ ต่อแรงกระบอก 1 หน่วย (มม.)
        if abs(tau) < 1e-6:
            sing = deg
            break                                          # กระบอกดันแล้วไม่มีโมเมนต์ยก: แรงไม่จำกัด (ขีดของชุดแขน)
        # รุ่น 2.70: ใกล้ขีดของชุดแขน คานงัดลดลงเข้าหาศูนย์ แรงที่ "ต้องใช้" จึงพุ่งไม่จำกัดและกลับเครื่องหมายหลังจุดนั้น
        # ตัวเลขในช่วงนั้นขึ้นกับขั้นของการไล่มุมเท่านั้น (เคยรายงานเป็นแรงสูงสุดหลายแสน กก.) — หยุดก่อนเข้าช่วงนั้นและบอกเป็นข้อความ
        if not rows:
            tau_sgn = tau
        tau_ref, den_ref = max(tau_ref, abs(tau)), max(den_ref, abs(den))
        if rows and (tau * tau_sgn < 0 or abs(tau) < HOIST_SING * tau_ref or abs(den) < HOIST_SING * den_ref):
            sing = deg
            break
        a_deg = math.radians(deg)
        mom = m0 * math.cos(a_deg) - mb * math.sin(a_deg)  # โมเมนต์ของน้ำหนักรอบบานพับที่มุมนี้ (+ = ต้านการยก)
        P = sgn * mom / tau
        fx, fz = f[0] * P, f[1] * P
        rows.append({"deg": deg, "len": ln_, "mom": mom, "thrust": P, "arm": k * P, "top": math.hypot(fx, fz),
                     "hx": -fx, "hz": w - fz, "hinge": math.hypot(fx, w - fz), "fx": fx, "fz": fz})
    if not rows:
        return None
    over = math.degrees(math.atan2(m0, mb)) if mb > 0 else None     # มุมที่จุดศูนย์ถ่วงรวมอยู่เหนือบานพับพอดี
    pos = [r for r in rows if r["mom"] > 0] or rows[:1]
    return {"rows": rows, "end": rows[-1]["deg"], "start": rows[0], "peak": max(pos, key=lambda r: r["thrust"]),
            "hinge_peak": max(rows, key=lambda r: r["hinge"]), "top_peak": max(pos, key=lambda r: r["top"]),
            "arm_peak": max(rows, key=lambda r: abs(r["arm"])),
            "over_deg": over if over is not None and over <= rows[-1]["deg"] + 1e-9 else None, "over_at": over,
            "sing": sing, "top": top_deg, "m0": m0, "mb": mb, "w": w}


def lift_masses(s: dict, c: dict, body_kg: float, cg_x: float, cg_z: float) -> dict | None:
    """น้ำหนักที่หมุนไปกับกระบะตอนยก ของกรณีเริ่มยก c: กระบะ + ของบรรทุก — ตำแหน่งวัดจากสลักบานพับ (a ไปทางหน้า · b ขึ้นบน)

    ตำแหน่งตามยาวของของบรรทุกได้จากสมดุลโมเมนต์ของโมเดล (แรงยกแนวดิ่งที่หูยก × ระยะถึงบานพับ = โมเมนต์ของน้ำหนักทั้งหมด)
    ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น = ช่อง lift.load_cg_h · ไม่กรอก = ครึ่งความสูงฝาข้าง (ของเต็มเสมอขอบ)
    """
    lift = s.get("lift") or {}
    mc = lift.get("mech") or {}
    if lift.get("hinge_x") in (None, "") or lift.get("cyl_x") in (None, ""):
        return None
    hx, cx, hd = float(lift["hinge_x"]), float(lift["cyl_x"]), float(mc.get("hinge_d") or 0)     # ไม่มีกลไก: ถือว่าบานพับอยู่ระดับท้องพื้น
    rz = sum(r["kg"] for r in c["reactions"] if r["label"] == "หัวกระบอก")
    pay = float(c.get("payload_kg") or 0)
    if rz <= 0 or hx <= cx:
        return None
    m0 = rz * (hx - cx)                                    # กก.·มม. (ยังไม่คูณตัวคูณตอนยก)
    a_b = hx - cg_x
    a_p = (m0 - body_kg * a_b) / pay if pay > 0 else 0.0
    side_h = float((s.get("sides") or {}).get("h") or 0)
    if lift.get("load_cg_h") not in (None, ""):
        h_p, src = float(lift["load_cg_h"]), "given"
    else:
        h_p, src = LOAD_CG_FRAC * side_h, ("sides" if side_h > 0 else "floor")
    return {"m0": m0, "rz": rz, "factor": float(c.get("factor") or 1.0), "hinge_x": hx,
            "body": {"kg": body_kg, "a": a_b, "b": cg_z + hd}, "pay": {"kg": pay, "a": a_p, "b": h_p + hd},
            "load_cg_h": h_p, "load_cg_src": src, "case": c.get("title", ""), "key": c.get("key", "")}


def tip_axles(v: dict, lm: dict, degs: list) -> dict | None:
    """น้ำหนักลงเพลาหน้า/หลังของรถระหว่างเท (สถิต พื้นราบ) ที่มุมยกแต่ละค่า — กระบะและของบรรทุกหมุนรอบบานพับ ของไม่ไหลออก"""
    if not vehicle_ready(v) or not lm:
        return None
    wb, x0 = float(v["wheelbase"]), float(v["body_x0"])
    xh = x0 + lm["hinge_x"]                                # บานพับ วัดจากเพลาหน้า
    fixed = [(float(v.get("crew_kg") or 0), float(v.get("crew_x") or 0.35 * wb)),
             (float(v.get("kit_kg") or 0), float(v.get("kit_x") or xh - lm["body"]["a"]))]
    kf, kr = float(v["kerb_front"]), float(v["kerb_rear"])
    mov = [lm["body"], lm["pay"]]
    total = kf + kr + sum(k for k, _ in fixed) + sum(q["kg"] for q in mov)

    def at(deg, pay_a=None):
        t = math.radians(deg)
        rear = kr + sum(k * x / wb for k, x in fixed)
        for q in mov:
            a = pay_a if (pay_a is not None and q is lm["pay"]) else q["a"]
            rear += q["kg"] * (xh - (a * math.cos(t) - q["b"] * math.sin(t))) / wb
        return total - rear, rear

    rows = [{"deg": d, "front": at(d)[0], "rear": at(d)[1]} for d in degs]
    out = {"rows": rows, "total": total, "front0": rows[0]["front"], "front_min": min(rows, key=lambda r: r["front"]),
           "rear_max": max(rows, key=lambda r: r["rear"]), "liftoff": None, "back": None}
    for p, q in zip(rows, rows[1:]):                       # มุมแรกที่น้ำหนักลงเพลาหน้าเป็นศูนย์ (หน้ารถเริ่มลอย)
        if p["front"] > 0 >= q["front"]:
            out["liftoff"] = p["deg"] + (q["deg"] - p["deg"]) * p["front"] / (p["front"] - q["front"])
            break
    if rows[0]["front"] <= 0:
        out["liftoff"] = 0.0                               # หน้ารถลอยตั้งแต่กระบะยังวางราบ
    if out["liftoff"] is not None:                         # เลยมุมนี้รถไม่อยู่ในสมดุลแล้ว: ค่าสูงสุด/ต่ำสุดคือ ณ มุมที่หน้ารถลอย
        edge = {"deg": out["liftoff"], "front": 0.0, "rear": total}
        out["front_min"], out["rear_max"] = edge, edge
    # ที่มุมยกสุด: ของบรรทุกทั้งหมดต้องเลื่อนไปอยู่ตรงไหน (ตามยาวของพื้น) หน้ารถจึงเริ่มลอย — น้ำหนักลงเพลาหน้าเป็นเส้นตรงกับตำแหน่งนี้
    pay, end = lm["pay"], degs[-1]
    if pay["kg"] > 0:
        f1, f2 = at(end, pay["a"])[0], at(end, pay["a"] - 1000.0)[0]
        if abs(f1 - f2) > 1e-9:
            a_star = pay["a"] - 1000.0 * f1 / (f1 - f2)    # a ที่น้ำหนักลงเพลาหน้า = 0
            out["back"] = {"x": lm["hinge_x"] - a_star, "deg": end, "now_x": lm["hinge_x"] - pay["a"]}
    return out


def tip_side(v: dict, lm: dict, hinge_d: float, degs: list) -> dict | None:
    """ความสูงจุดศูนย์ถ่วงรวมของรถระหว่างเท และมุมเอียงข้างที่รถเริ่มล้มแบบรถแข็ง (ไม่คิดการยุบของแหนบและยาง)

    ต้องกรอกระยะกึ่งกลางล้อซ้าย–ขวา (vehicle.track) และความสูงท้องพื้นกระบะจากพื้นดิน (vehicle.floor_h)
    """
    if not vehicle_ready(v) or not lm or v.get("track") in (None, "") or v.get("floor_h") in (None, ""):
        return None
    track, fh = float(v["track"]), float(v["floor_h"])
    if v.get("cg_h") not in (None, ""):
        ch, src = float(v["cg_h"]), "given"
    else:
        ch, src = KERB_CG_FRAC * fh, "assumed"
    fixed_kg = float(v["kerb_front"]) + float(v["kerb_rear"]) + float(v.get("crew_kg") or 0) + float(v.get("kit_kg") or 0)
    zh = fh - hinge_d                                      # ความสูงสลักบานพับจากพื้นดิน
    mov = [lm["body"], lm["pay"]]
    total = fixed_kg + sum(q["kg"] for q in mov)
    rows = []
    for d in degs:
        t = math.radians(d)
        h = (fixed_kg * ch + sum(q["kg"] * (zh + q["a"] * math.sin(t) + q["b"] * math.cos(t)) for q in mov)) / total
        rows.append({"deg": d, "cg_h": h, "tip_deg": math.degrees(math.atan2(track / 2.0, h))})
    return {"rows": rows, "track": track, "floor_h": fh, "kerb_cg_h": ch, "kerb_cg_src": src, "start": rows[0], "end": rows[-1]}


def _sub_frame_check(s: dict) -> None:
    """ตรวจช่องของเฟรมล่างตอนยก (รุ่น 2.64): lift.sub_sec หน้าตัดคานยาวเฟรมล่าง · sub_mat วัสดุ · sub_mounts ตำแหน่งจุดยึดกับแชสซี"""
    lift, L = s["lift"], float(s["L"])
    for k in ("sub_sec", "sub_mat", "sub_mounts"):
        if lift.get(k) in (None, "", []):
            lift.pop(k, None)
    if "sub_sec" in lift:
        try:
            sx.parse(lift["sub_sec"])
        except Exception as ex:
            raise ValueError(f"หน้าตัดคานยาวของเฟรมล่าง: {ex}") from None
    if "sub_mat" in lift and lift["sub_mat"] not in MATERIALS:
        raise ValueError(f"วัสดุคานยาวของเฟรมล่าง '{lift['sub_mat']}' ไม่รู้จัก — ใช้ " + " · ".join(MATERIALS))
    if "sub_mounts" in lift:
        nm = "ตำแหน่งจุดยึดเฟรมล่างกับแชสซี"
        try:
            xs = sorted(float(x) for x in lift["sub_mounts"])
        except (TypeError, ValueError):
            raise ValueError(f"{nm}ต้องเป็นรายการตัวเลข (มม. จากหน้ากระบะ)") from None
        if any(not math.isfinite(x) or x < -3000 or x > L + 3000 for x in xs):
            raise ValueError(f"{nm}ต้องอยู่ในช่วง -3,000–{L + 3000:,.0f} มม. จากหน้ากระบะ")
        if len(xs) < 2:
            raise ValueError(f"{nm}ต้องมีอย่างน้อย 2 จุด (กรอกไว้ {len(xs)} จุด)")
        if any(b - a < 50 for a, b in zip(xs, xs[1:])):
            raise ValueError(f"{nm}ต้องห่างกันอย่างน้อย 50 มม.")
        lift["sub_mounts"] = xs


def _lift_sub(s: dict, lift: dict, hf: dict | None, out: dict) -> dict | None:
    """รุ่น 2.64: คานยาวของเฟรมล่างตอนยก และแรงที่จุดยึดกับแชสซี (tipping.sub_frame) — ข้อมูลและคำเตือน"""
    if not hf:
        return None
    if not lift.get("sub_sec") or len(lift.get("sub_mounts") or []) < 2:
        out["need"].append({"k": "sub", "p": "lift.sub_sec", "btn": "กรอกเฟรมล่าง ▶",
                            "t": "กรอกหน้าตัดคานยาวของเฟรมล่าง และตำแหน่งจุดยึดเฟรมล่างกับแชสซีอย่างน้อย 2 จุด "
                                 "(หัวข้อ \"เฟรมล่างตอนยก · เทบนพื้นเอียง\") เพื่อคิดแรงดัดของเฟรมล่างและแรงที่จุดยึดตอนยก"})
        return None
    mc, cr, rl = lift["mech"], s.get("cross") or {}, s.get("rails") or {}
    if lift.get("sub_top_d") not in (None, ""):
        top, src = float(lift["sub_top_d"]), "given"
    else:                                                  # ไม่กรอก: หลังเฟรมล่างชิดใต้คานยาวของกระบะ
        top = sx.parse(rl["sec"]).h + (sx.parse(cr["sec"]).h if rl.get("stacked", True) and cr.get("sec") else 0.0)
        src = "rails"
    sec = sx.parse(lift["sub_sec"])
    mat = lift.get("sub_mat") or "SS400"
    sf = float({**LIMITS, **(s.get("limits") or {})}["sf"])
    sb = tipping.sub_frame(hf["rows"], (float(mc["base_x"]), -float(mc["base_d"])), (float(lift["hinge_x"]), -float(mc["hinge_d"])),
                           lift["sub_sec"], lift["sub_mounts"], -top - sec.z_top, MATERIALS[mat][3], sf)
    sb.update({"top_d": top, "top_src": src, "mat": mat, "mat_src": "given" if lift.get("sub_mat") else "default"})
    st = sb["stress"]
    if sb["u"] > 1.0:
        out["warn"].append({"k": "sub", "t": f"คานยาวของเฟรมล่างตอนยก: {st['value']:,.0f} MPa เกินค่าที่ยอมให้ {sb['allow']:,.0f} MPa "
                                             f"(ใช้ไป {sb['u'] * 100:,.0f} %) ที่ {st['x']:,.0f} มม. จากหน้ากระบะ มุมยก {st['deg']:.0f}° — คิดแบบเฟรมล่างถ่ายแรงลงแชสซี"
                                             "ที่จุดยึดเท่านั้น (ขอบบน) สูตรมืออย่างง่าย ให้วิศวกรตรวจ"})
    if sb["up"]["up"] > 0.5:
        u_ = sb["up"]
        out["warn"].append({"k": "sub_up", "t": f"จุดยึดเฟรมล่างกับแชสซีที่ {u_['x']:,.0f} มม. จากหน้ากระบะ ถูกดึงขึ้นสูงสุด {u_['up']:,.0f} กก. "
                                                f"(รวมสองข้าง · ข้างละ {u_['up'] / 2:,.0f} กก.) ที่มุมยก {u_['up_deg']:.0f}° — ยูโบลท์/แผ่นยึดจุดนี้ต้องรับแรงดึง "
                                                "โปรแกรมไม่ได้ตรวจกำลังของสลักเกลียวและแผ่นยึด"})
    return sb


def _lift_lateral(s: dict, lift: dict, lm: dict, f: float, hf: dict | None, degs: list, out: dict) -> dict | None:
    """รุ่น 2.64: เทบนพื้นเอียงซ้าย–ขวา และของบรรทุกเยื้องข้าง (tipping.lateral) — ข้อมูลและคำเตือน"""
    num = lambda k: float(lift[k]) if lift.get(k) not in (None, "") else None
    slope, s_src = (num("side_slope"), "given") if num("side_slope") is not None else (tipping.SLOPE_DEF, "example")
    off = num("load_off_y") or 0.0
    span, p_src = (num("hinge_span"), "given") if num("hinge_span") else (float((s.get("rails") or {}).get("spacing") or 0), "rails")
    n = hoist_parts(lift)[0]["hinge_n"]
    v, veh = s.get("vehicle"), None
    if vehicle_ready(v) and v.get("track") not in (None, "") and v.get("floor_h") not in (None, ""):
        fh = float(v["floor_h"])
        veh = {"track": float(v["track"]), "zh": fh - float((lift.get("mech") or {}).get("hinge_d") or 0),
               "fixed_kg": float(v["kerb_front"]) + float(v["kerb_rear"]) + float(v.get("crew_kg") or 0) + float(v.get("kit_kg") or 0),
               "fixed_h": float(v["cg_h"]) if v.get("cg_h") not in (None, "") else KERB_CG_FRAC * fh}
    frows = hf["rows"] if hf and n >= 2 and span > 0 else None
    if not frows and not veh:
        return None
    la = tipping.lateral(lm, f, frows, n, span if span > 0 else 1.0, slope, off, veh, degs)
    la.update({"slope_src": s_src, "span_src": p_src})
    cond = f"พื้นเอียงข้าง {slope:g}°" + (" (มุมตัวอย่างของโปรแกรม)" if s_src == "example" else "") + (f" · ของเยื้องข้าง {off:,.0f} มม." if off else "")
    # มุมตัวอย่างของโปรแกรม (ผู้ใช้ไม่ได้กรอกมุมเอียง/ระยะเยื้อง): แสดงเป็นข้อมูลในตาราง ไม่ขึ้นเป็นคำเตือนเรื่องบานพับ
    la["entered"] = s_src == "given" or bool(off)
    if la["uplift_deg"] is not None and la["entered"]:
        hp = la["hinge"]
        out["warn"].append({"k": "hinge_up", "t": f"{cond}: ตั้งแต่มุมยก {la['uplift_deg']:.0f}° บานพับข้างสูงถูกดึงขึ้น (แรงกลับทิศ) "
                                                  f"บานพับข้างต่ำรับสูงสุด {hp['heavy']:,.0f} กก. ที่ {hp['deg']:.0f}° "
                                                  f"= {hp['ratio']:.1f} เท่าของตอนแบ่งแรงเท่ากัน — คิดแบบชุดยกไม่ช่วยต้านการเอียงข้าง (ขอบบน)"})
    if la["over_deg"] is not None:
        out["warn"].append({"k": "side_over", "t": f"{cond}: ที่มุมยก {la['over_deg']:.0f}° น้ำหนักทั้งคันลงล้อข้างต่ำหมดแล้ว แม้คิดแบบรถแข็ง = รถล้มข้าง "
                                                   "(รถจริงล้มก่อนนี้เพราะแหนบและยางยุบ) — ห้ามเทบนพื้นเอียงเท่านี้"})
    return la


YIELD_NOTE = ("โปรแกรมคำนวณแบบเชิงเส้น (ถือว่าเหล็กยืดหยุ่นตลอด) ตัวเลขที่เกินจุดครากจึงไม่ใช่ค่าจริง — ของจริงเหล็กจะครากและเสียรูปถาวร "
              "ก่อนถึงค่านี้ ใช้บอกได้เพียงว่าตำแหน่งนี้รับไม่ไหวและต้องแก้แบบ")


def yield_warn(cases: list) -> dict | None:
    """รุ่น 2.66: ชิ้นส่วนที่ความเค้นจากผลคำนวณ ÷ จุดครากของชิ้นนั้น ≥ 100 % (ไม่หารค่าความปลอดภัย) — ชิ้นละหนึ่งแถว เอากรณีที่หนักที่สุด

    คืน None ถ้าไม่มีชิ้นไหนถึงจุดคราก · นับเฉพาะกรณีโหลดที่ใช้ตัดสิน (ตรงกับภาพรวมทุกกรณี) — กรณีข้อมูลและแผ่นผนังตู้ที่ไม่ตัดสินไม่นับ
    (เปิดดูกรณีข้อมูลบนภาพ บริเวณที่ถึงจุดครากยังเป็นสีม่วงและแผงสีบอกไว้)"""
    best = {}
    for c in cases or []:
        if c.get("advisory"):
            continue
        for k in c.get("checks") or []:
            fy = k.get("fy")
            if not fy or k.get("kind") != "stress" or k.get("part") == "box_skin":
                continue
            y = float(k["value"]) / float(fy)
            if y >= 1.0 and (k["part"] not in best or y > best[k["part"]]["ratio"]):
                best[k["part"]] = {"part": k["part"], "label": k["label"], "case": k["case"], "title": c.get("title") or k["case"],
                                   "value": float(k["value"]), "fy": float(fy), "ratio": y, "util": float(k["util"])}
    if not best:
        return None
    rows = sorted(best.values(), key=lambda q: -q["ratio"])
    txt = " · ".join(f"{q['label']} {q['value']:,.0f} MPa = {q['ratio'] * 100:,.0f} % ของจุดคราก {q['fy']:,.0f} MPa (กรณี{q['title']})" for q in rows)
    return {"rows": rows, "text": f"ผลคำนวณถึงหรือเกินจุดคราก {len(rows)} ชิ้นส่วน: {txt}", "note": YIELD_NOTE}


TIP_END_DEF = 45.0          # องศา: ยังไม่รู้มุมยกสุด (ไม่มีกลไก/ความยาวกระบอก/ตัวหยุด/มุมที่ต้องการ) — ใช้มุมนี้เป็นตัวอย่าง


def lift_through(s: dict, cases: list, body_kg: float, cg_x: float, cg_z: float) -> dict | None:
    """รุ่น 2.59: แรงของชุดยกตลอดช่วงยก + น้ำหนักลงเพลาและเสถียรภาพตอนเท — ของกรณีเริ่มยกที่แรงยกที่หูยกมากที่สุด

    เป็นข้อมูลและคำเตือน (warn) ไม่ใช่แถวเกณฑ์ · force = None ถ้าไม่ใช่ชุดยกแบบกรรไกรที่กรอกสลักครบ
    · axle = None ถ้ายังไม่ได้กรอกข้อมูลรถ · side = None ถ้ายังไม่ได้กรอกระยะล้อซ้าย–ขวาและความสูงท้องพื้น (need บอกว่าต้องกรอกอะไร)
    """
    if s.get("kind") != "dump":
        return None
    lift = s.get("lift") or {}
    best = None
    for c in cases:
        if c.get("key") in ("lift", "lift_rear", "pallet_lift"):
            rz = sum(r["kg"] for r in c["reactions"] if r["label"] == "หัวกระบอก")
            if rz > 0 and (best is None or rz * c["factor"] > best[0]):
                best = (rz * c["factor"], c)
    if not best:
        return None
    lm = lift_masses(s, best[1], body_kg, cg_x, cg_z)
    if not lm:
        return None
    f, hd = lm["factor"], float((lift.get("mech") or {}).get("hinge_d") or 0)
    num = lambda k: float(lift[k]) if lift.get(k) not in (None, "") else None
    ht = hoist_travel(lift) if hoist_unit(lift) else None
    if ht and ht["tilt"] is not None:
        end, end_by = ht["tilt"], ht["by"]
    elif ht and ht["lim_deg"] is not None and (num("tilt_want") or TIP_END_DEF) >= ht["lim_deg"]:
        end, end_by = ht["lim_deg"], "linkage"
    elif num("tilt_stop"):
        end, end_by = num("tilt_stop"), "stop"
    elif num("tilt_want"):
        end, end_by = num("tilt_want"), "want"
    else:
        end, end_by = TIP_END_DEF, None
    end = min(float(end), HOIST_SWEEP)
    out = {"case": lm["case"], "key": lm["key"], "factor": f, "end": end, "end_by": end_by,
           "load": {"kg": lm["pay"]["kg"], "x": lm["hinge_x"] - lm["pay"]["a"], "cg_h": lm["load_cg_h"], "src": lm["load_cg_src"]},
           "body": {"kg": lm["body"]["kg"], "x": lm["hinge_x"] - lm["body"]["a"], "cg_h": lm["body"]["b"] - hd},
           "force": None, "axle": None, "side": None, "need": [], "warn": []}
    W = out["warn"].append
    step = HOIST_FORCE_STEP
    marks = lambda e: [i * step for i in range(int(e / step + 1e-9) + 1)] + ([e] if e - int(e / step + 1e-9) * step > 1e-6 else [])
    hf = None
    # ---- แรงของชุดยกตลอดช่วงยก (ชุดยกแบบกรรไกรที่กรอกสลักครบ)
    if ht:
        m0 = lm["m0"] * f
        mb = (lm["body"]["kg"] * lm["body"]["b"] + lm["pay"]["kg"] * lm["pay"]["b"]) * f
        hf = hoist_force(lift, m0, mb, (lm["body"]["kg"] + lm["pay"]["kg"]) * f, end)
        if hf:
            cap, bore = hoist_cap(lift), float(lift.get("bore") or 0)
            n_c = max(1, int(float(lift.get("cyl_n") or 1)))
            area = n_c * math.pi / 4 * bore ** 2 if bore > 0 else None

            def row(r, **kw):
                q = {k: r[k] for k in ("deg", "len", "thrust", "arm", "top", "hinge", "hx", "hz", "fx", "fz")}
                q["bar"] = r["thrust"] * (G / 1000.0) / area * 10.0 if area else None
                q["pct"] = 100.0 * r["thrust"] / cap if cap else None
                return {**q, **kw}

            rows, want = hf["rows"], marks(hf["end"])
            pick = lambda d: rows[min(int(round(d / HOIST_STEP)), len(rows) - 1)]
            tab = [row(pick(d), **({"end": True} if i == len(want) - 1 else {})) for i, d in enumerate(want)]
            fo = {"tab": tab, "start": row(hf["start"]), "peak": row(hf["peak"]), "hinge_peak": row(hf["hinge_peak"]),
                  "top_peak": row(hf["top_peak"]), "arm_peak": row(hf["arm_peak"]), "over_deg": hf["over_deg"], "over_at": hf["over_at"], "cap": cap,
                  "pressure": num("pressure"), "bore": bore or None, "cyl_n": n_c, "stall": None,
                  "curve": [[r["deg"], round(r["thrust"], 1)] for r in rows[::max(1, int(round(1.0 / HOIST_STEP)))] + [rows[-1]]]}
            st, pk = fo["start"], fo["peak"]
            fo["sing"] = hf["sing"]
            if hf["sing"] is not None:
                W({"k": "sing", "t": f"ชุดแขนเข้าใกล้ขีดที่มุมยกประมาณ {hf['top']:.0f}°: ตั้งแต่ราว {hf['sing']:.0f}° คานงัดของชุดแขนเหลือไม่ถึง "
                                     f"{HOIST_SING * 100:.0f} % ของช่วงต้น (เกณฑ์ของโปรแกรมเอง) แรงกระบอกและแรงในแขนที่ต้องใช้จะเพิ่มขึ้นไม่จำกัด — "
                                     f"ตารางแรงและการตรวจกำลังด้านล่างจึงคิดถึง {hf['end']:.0f}° เท่านั้น ของจริงต้องมีกระบอกสุดระยะชักหรือตัวหยุดมุมยก"
                                     "ก่อนถึงช่วงนี้ (กรอกความยาวกระบอกหรือมุมของตัวหยุด)"})
            # รุ่น 2.70: แรงที่บานพับของกรณีเริ่มยกอื่น (เช่น ของกองท้าย) อาจมากกว่ากรณีที่แรงกระบอกมากสุด — ใช้ค่ามากสุดของทุกกรณี
            for c2 in cases:
                if c2.get("key") in ("lift", "lift_rear", "pallet_lift") and c2 is not best[1]:
                    lm2 = lift_masses(s, c2, body_kg, cg_x, cg_z)
                    if not lm2:
                        continue
                    f2 = lm2["factor"]
                    h2 = hoist_force(lift, lm2["m0"] * f2, (lm2["body"]["kg"] * lm2["body"]["b"] + lm2["pay"]["kg"] * lm2["pay"]["b"]) * f2,
                                     (lm2["body"]["kg"] + lm2["pay"]["kg"]) * f2, hf["end"])
                    if h2 and h2["hinge_peak"]["hinge"] > fo["hinge_peak"]["hinge"] * 1.001:
                        fo["hinge_peak"] = row(h2["hinge_peak"], case=lm2["case"])
            if pk["deg"] > 1.0 and pk["thrust"] > HOIST_PEAK_TOL * st["thrust"]:
                W({"k": "peak", "t": f"แรงกระบอกสูงสุดไม่ได้อยู่ตอนเริ่มยก: สูงสุด {pk['thrust']:,.0f} กก. ที่มุมยก {pk['deg']:.0f}° "
                                     f"(มากกว่าตอนเริ่มยก {100 * (pk['thrust'] / st['thrust'] - 1):.0f} %) — แถวแรงกระบอกตอนเริ่มยกในตารางเกณฑ์ไม่ได้ครอบคลุมจุดนี้"})
            if cap:
                ov = [r["deg"] for r in rows if r["thrust"] > cap]
                if ov:
                    fo["stall"] = {"from": ov[0], "to": ov[-1]}
                    W({"k": "stall", "t": f"แรงที่ต้องใช้เกินแรงดันของกระบอกในช่วงมุมยก {ov[0]:.0f}°–{ov[-1]:.0f}° "
                                          f"(ต้องใช้สูงสุด {pk['thrust']:,.0f} กก." + (f" = {pk['bar']:,.0f} บาร์" if pk["bar"] else "")
                                          + f" ที่ {pk['deg']:.0f}° · กระบอกดันได้ {cap:,.0f} กก. ที่ {num('pressure'):g} บาร์) — คิดแบบของบรรทุกยังอยู่ครบไม่ไหลออก"})
            if hf["over_deg"] is not None:
                W({"k": "over", "t": f"ที่มุมยก {hf['over_deg']:.0f}° จุดศูนย์ถ่วงรวมของกระบะและของบรรทุกอยู่เหนือบานพับพอดี — เลยจากนี้ถ้าของยังไม่ไหลออก "
                                     "น้ำหนักจะพากระบะหงายต่อเอง กระบอกต้องรั้งไว้ (กระบอกทางเดียวรั้งไม่ได้) ตรวจตัวหยุดมุมยกหรือโซ่รั้ง"})
            out["force"] = fo
    if not out["force"]:
        hf = None
    degs = marks(end)
    out["sub"] = _lift_sub(s, lift, hf, out)                              # รุ่น 2.64: เฟรมล่างตอนยก · จุดยึดกับแชสซี
    out["lateral"] = _lift_lateral(s, lift, lm, f, hf, degs, out)         # รุ่น 2.64: พื้นเอียงข้าง · ของเยื้องข้าง
    # ---- น้ำหนักลงเพลาระหว่างเท และเสถียรภาพ (ต้องมีข้อมูลรถ)
    v = s.get("vehicle")
    if not vehicle_ready(v):
        out["need"].append({"k": "vehicle", "p": "vehicle.wheelbase",
                            "t": "กรอกข้อมูลรถ (ฐานล้อ · ระยะเพลาหน้าถึงหน้ากระบะ · น้ำหนักรถเปล่าลงเพลาหน้า/หลัง) เพื่อคิดน้ำหนักลงเพลาระหว่างเท"})
        return out
    ta = tip_axles(v, lm, degs)
    if ta:
        L = float(s["L"])
        gr = float(v["gawr_r"]) if v.get("gawr_r") else None
        ax = {"tab": [{**r, "front_pct": 100.0 * r["front"] / ta["total"]} for r in ta["rows"]], "total": ta["total"],
              "front0": ta["front0"], "front_min": ta["front_min"], "rear_max": ta["rear_max"], "liftoff": ta["liftoff"],
              "back": None, "gawr_r": gr, "L": L}
        if ta["back"]:
            bx = ta["back"]["x"]
            ax["back"] = {"x": bx, "in_bed": bool(ta["back"]["now_x"] < bx < L), "now_x": ta["back"]["now_x"]}
        if ta["liftoff"] is not None:
            W({"k": "liftoff", "t": f"หน้ารถเริ่มลอยที่มุมยก {ta['liftoff']:.0f}° (น้ำหนักลงเพลาหน้าเป็นศูนย์ คิดแบบสถิต ของบรรทุกยังอยู่ครบ) — "
                                    "ลดระยะยื่นท้ายของกระบะ เลื่อนกระบะ/บานพับไปข้างหน้า หรือจำกัดมุมยก"})
        elif ax["back"] and ax["back"]["in_bed"]:
            W({"k": "back", "t": f"ที่มุมยกสุด {end:.0f}° ถ้าของบรรทุกทั้งหมดไปกองอยู่หลังตำแหน่ง {ax['back']['x']:,.0f} มม. จากหน้ากระบะ "
                                 f"(ท้ายกระบะอยู่ที่ {L:,.0f} มม.) หน้ารถจะลอย — ระวังของติดค้างท้ายกระบะหรือฝาท้ายไม่เปิด"})
        if gr and ta["rear_max"]["rear"] > gr:
            W({"k": "rear", "t": f"น้ำหนักลงเพลาหลังระหว่างเทสูงสุด {ta['rear_max']['rear']:,.0f} กก. ที่มุมยก {ta['rear_max']['deg']:.0f}° "
                                 f"มากกว่าพิกัดเพลาหลังที่กรอก {gr:,.0f} กก. (พิกัดเพลาเป็นค่าสำหรับวิ่งบนถนน — ถามผู้ผลิตรถสำหรับตอนจอดเท)"})
        out["axle"] = ax
    ts = tip_side(v, lm, hd, degs)
    if ts:
        out["side"] = ts
    else:
        out["need"].append({"k": "side", "p": "vehicle.track",
                            "t": "กรอกระยะกึ่งกลางล้อซ้าย–ขวา และความสูงท้องพื้นกระบะจากพื้นดิน (หัวข้อรถที่ติดตั้ง) เพื่อคิดความสูงจุดศูนย์ถ่วงและมุมเอียงข้างตอนเท"})
    return out


# ---------------------------------------------------------------- รุ่น 2.60: บานพับท้าย · จุดหมุนบนเฟรมล่าง · ข้อมูลรอยเชื่อม
# ต่อจากการตรวจกำลังของชุดยก (2.46) ซึ่งหยุดที่สลักและแผ่นของชุดยกเอง: แรงทั้งหมดลงไปที่บานพับท้ายและจุดหมุนบนเฟรมล่าง
# ใช้แรงสูงสุดตลอดช่วงยก (lift_through รุ่น 2.59) ไม่ใช่เฉพาะตอนเริ่มยก · สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่ใช่แถวเกณฑ์
WELD_LEG = 1.0 / math.sqrt(2.0)     # คอรอยเชื่อมฉาก = ขา × 0.707


def hinge_strength(lift: dict, hinge_kg: float, sf: float) -> list:
    """สลักและหูของบานพับท้าย รับแรงลัพธ์ที่บานพับ hinge_kg (กก. รวมทุกบานพับ คูณตัวคูณตอนยกแล้ว)

    ถือว่าบานพับทุกชุดแบ่งแรงเท่ากัน · สลักรับแรงเฉือนสองหน้าตัด · หูด้านที่บางกว่ารับแรงกดที่รูและแรงดึงที่หน้าตัดผ่านรู
    """
    if hinge_kg <= 0:
        return []
    v, _ = hoist_parts(lift)
    g = G / 1000.0
    n, d, t, w = v["hinge_n"], v["hinge_pin_d"], v["hinge_t"], v["hinge_w"]
    F = hinge_kg * g / n                                   # นิวตัน ต่อบานพับหนึ่งชุด
    fy, fyp = MATERIALS[v["mat"]][3], MATERIALS[v["pin_mat"]][3]
    tag = f"บานพับ {n} ชุด แบ่งแรงเท่ากัน ชุดละ {F / g:,.0f} กก."
    rows = [{"k": "hinge_s_pin", "what": "แรงเฉือนในสลักบานพับท้าย", "value": F / (2 * math.pi / 4 * d * d), "allow": 0.577 * fyp / sf,
             "at": "สลักบานพับ", "note": f"{tag} · สลัก Ø{d:g} มม. {v['pin_mat']} รับแรงเฉือนสองหน้าตัด · ยอมให้ 0.577·fy/{sf:g}"}]
    parts = [("แรงกดที่รูสลัก", F / (t * d)), ("แรงดึงที่หน้าตัดผ่านรู", F / (t * (w - d)))]
    nm, val = max(parts, key=lambda q: q[1])
    rows.append({"k": "hinge_s_lug", "what": "หูบานพับท้าย", "value": val, "allow": fy / sf, "at": nm,
                 "note": " · ".join(f"{a} {b:,.0f}" for a, b in parts) + f" MPa · {tag} · หูด้านที่บางกว่า หนารวม {t:g} มม. กว้าง {w:g} มม. "
                         f"{v['mat']} · ยอมให้ fy/{sf:g} · ทิศของแรงเปลี่ยนตามมุมยก จึงคิดหน้าตัดผ่านรูรับแรงทั้งหมด"})
    for r in rows:
        r["u"] = r["value"] / r["allow"]
    return rows


def base_strength(s: dict, top_kg: float, fx_kg: float, fz_kg: float, thrust_kg: float, arm_kg: float, sf: float) -> list:
    """หูและคานที่รับจุดหมุนของชุดยกบนเฟรมล่าง (โคนกระบอก + โคนแขนล่าง)

    top_kg = แรงลัพธ์ที่ลงจุดหมุน (เท่ากับแรงที่สลักหูยก) · fx_kg, fz_kg = องค์ประกอบแนวนอน/แนวดิ่ง · thrust_kg, arm_kg = แรงกระบอก/แรงแขนล่าง
    คานรับจุดหมุน: คานช่วงเดียวพาดระหว่างคานยาวของเฟรมล่าง แรงลงสองจุดที่ขอบความกว้างของชุดยก รับแรงดัดสองแกน
    """
    lift = s.get("lift") or {}
    v, _ = hoist_parts(lift)
    if top_kg <= 0:
        return []
    g = G / 1000.0
    fy = MATERIALS[v["mat"]][3]
    d, nt = v["pin_d"], v["base_n"] * v["base_t"]
    P, N = abs(thrust_kg) * g, abs(arm_kg) * g
    parts = [("รูสลักโคนกระบอก", P / (nt * d)), ("รูสลักโคนแขนล่าง", N / (nt * d))]
    nm, val = max(parts, key=lambda q: q[1])
    rows = [{"k": "base_s_lug", "what": "แรงกดที่รูสลักของหูจุดหมุนบนเฟรมล่าง", "value": val, "allow": fy / sf, "at": nm,
             "note": " · ".join(f"{a} {b:,.0f}" for a, b in parts) + f" MPa · หู {v['base_n']} แผ่น หนา {v['base_t']:g} มม. {v['mat']} "
                     f"· แรง ÷ (Ø สลัก {d:g} × ความหนารวม) · ยอมให้ fy/{sf:g}"}]
    span = v.get("base_span") or float((s.get("rails") or {}).get("spacing") or 0)
    if not v.get("base_sec"):                              # หน้าตัดคานนี้ต่างกันมากในแต่ละแบบ: ไม่มีค่าตั้งต้น ไม่กรอก = ไม่ตรวจ และบอกไว้
        rows[0]["note"] += " · ยังไม่ได้กรอกหน้าตัดคานที่รับจุดหมุน จึงยังไม่ได้ตรวจแรงดัดของคานนั้น"
        span = 0.0
    sec = sx.parse(v["base_sec"]) if v.get("base_sec") else None
    wk = min(v["width"], span) if span > 0 else 0.0
    a = (span - wk) / 2.0
    if span > 0 and a > 1.0:
        mv, mh = abs(fz_kg) * g / 2.0 * a, abs(fx_kg) * g / 2.0 * a          # นิวตัน·มม. รอบแกนนอน / แกนตั้ง
        parts = [("ดัดจากแรงแนวดิ่ง", mv / sec.Zy), ("ดัดจากแรงแนวนอน", mh / sec.Zz)]
        rows.append({"k": "base_s_beam", "what": "แรงดัดในคานที่รับจุดหมุนของชุดยกบนเฟรมล่าง", "value": parts[0][1] + parts[1][1],
                     "allow": fy / sf, "at": "ใต้หูจุดหมุน",
                     "note": " + ".join(f"{p_} {q_:,.0f}" for p_, q_ in parts) + f" MPa · คาน {sec.name} ช่วง {span:,.0f} มม. (ระหว่างคานยาวของเฟรมล่าง) "
                             f"แรงลงสองจุดห่างปลาย {a:,.0f} มม. (ชุดยกกว้าง {wk:,.0f}) · กดลง {abs(fz_kg):,.0f} กก. แนวนอน {abs(fx_kg):,.0f} กก. "
                             f"· ถือว่าปลายคานหมุนได้ (เชื่อมแข็งจริงโมเมนต์กลางคานจะน้อยกว่านี้) ไม่คิดแรงบิดจากความสูงของหู · ยอมให้ fy/{sf:g}"})
    for r in rows:
        r["u"] = r["value"] / r["allow"]
    return rows


def weld_info(lift: dict, top_kg: float, hinge_kg: float) -> list:
    """ข้อมูลรอยเชื่อมของหูยก หูบานพับ และหูจุดหมุนบนเฟรมล่าง — แรงเฉือนเฉลี่ยต่อความยาวรอยเชื่อม (นิวตัน/มม.)

    และขนาดรอยเชื่อมที่ต้องใช้ ถ้าวิศวกรกรอกความเค้นเฉือนที่ยอมให้ของรอยเชื่อม (lift.parts.weld_allow) — โปรแกรมไม่มีค่าตั้งต้นให้
    เป็นข้อมูลให้วิศวกรพิจารณา ไม่ใช่ผลตรวจ: ไม่คิดแรงเยื้องศูนย์/โมเมนต์ในกลุ่มรอยเชื่อม คุณภาพรอยเชื่อม และความล้า
    """
    v, _ = hoist_parts(lift)
    g = G / 1000.0
    tau = v.get("weld_allow")
    out = []
    for k, nm, kg, each in (("lug_weld", "หูยกของกระบะกับโครงพื้น", top_kg, ""),
                            ("hinge_weld", "หูบานพับท้าย", hinge_kg / v["hinge_n"], f" ต่อบานพับหนึ่งชุด ({v['hinge_n']} ชุด แบ่งแรงเท่ากัน)"),
                            ("base_weld", "หูจุดหมุนของชุดยกบนเฟรมล่าง", top_kg, "")):
        ln = v.get(k)
        if not ln or kg <= 0:
            continue
        q = kg * g / ln                                    # นิวตัน/มม.
        row = {"k": "weld_" + k.split("_")[0], "what": f"รอยเชื่อม{nm}: แรงต่อความยาวรอยเชื่อม", "value": q, "len": ln, "kg": kg,
               "throat": None, "leg": None, "allow": tau}
        txt = f"แรง {kg:,.0f} กก.{each} ÷ รอยเชื่อมยาวรวม {ln:,.0f} มม."
        if tau:
            row["throat"] = q / tau
            row["leg"] = row["throat"] / WELD_LEG
            txt += (f" · ที่ค่าที่ยอมให้ {tau:g} MPa (ค่าที่กรอก) คอรอยเชื่อมต้องไม่น้อยกว่า {row['throat']:.1f} มม. "
                    f"= รอยเชื่อมฉากขา {row['leg']:.1f} มม. ตลอดความยาว (ค่าต่ำสุดจากแรงเฉือนเฉลี่ยเท่านั้น — ขนาดจริงมักต้องใหญ่กว่านี้)")
        else:
            txt += " · ยังไม่ได้กรอกความเค้นเฉือนที่ยอมให้ของรอยเชื่อม — ให้วิศวกรกำหนด (โปรแกรมไม่มีค่าตั้งต้น) จึงยังไม่บอกขนาดรอยเชื่อม"
        row["note"] = (txt + " · คิดแรงเฉือนเฉลี่ยทั้งแนว ไม่คิดแรงเยื้องศูนย์/โมเมนต์ในกลุ่มรอยเชื่อม คุณภาพรอยเชื่อม และความล้า "
                             "— ข้อมูลให้วิศวกรพิจารณา ไม่ใช่ผลตรวจรอยเชื่อม")
        out.append(row)
    return out


def hoist_extra_rows(s: dict, lt: dict | None, sf: float) -> list:
    """แถวข้อมูลของรุ่น 2.60 (บานพับ · จุดหมุนบนเฟรมล่าง · รอยเชื่อม) จากแรงสูงสุดตลอดช่วงยก — แทรกต่อจากแถวกำลังของชุดยก"""
    fo = (lt or {}).get("force")
    if not fo:
        return []
    lift = s.get("lift") or {}
    v, dfl = hoist_parts(lift)
    hp, tp, pk, ak = fo["hinge_peak"], fo["top_peak"], fo["peak"], fo["arm_peak"]
    tag = f"กรณี{lt['case']} · แรงสูงสุดตลอดช่วงยก (ถึง {lt['end']:.0f}°) รวมสองข้าง"
    rows = []
    mk = lambda q, unit, where, **kw: rows.append(
        {"case": "rules", "part": "rule", "label": RULE_LABEL, "what": q["what"], "value": float(q["value"]), "limit": 0.0, "unit": unit,
         "util": 0.0, "status": "info", "kind": "rule", "lower": None, "key": q["k"], "where": where, **kw})
    used = {"hinge_s_pin": ("hinge_pin_d", "pin_mat"), "hinge_s_lug": ("hinge_t", "hinge_w", "mat"),
            "base_s_lug": ("base_t", "pin_d", "mat"), "base_s_beam": ("width", "mat")}
    strength = ([(q, f"แรงที่บานพับ {hp['hinge']:,.0f} กก. ที่มุมยก {hp['deg']:.0f}°" + (f" (กรณี{hp['case']})" if hp.get("case") else ""))
                 for q in hinge_strength(lift, hp["hinge"], sf)]
                + [(q, f"แรงลงจุดหมุน {tp['top']:,.0f} กก. ที่มุมยก {tp['deg']:.0f}°")
                   for q in base_strength(s, tp["top"], tp["fx"], tp["fz"], pk["thrust"], ak["arm"], sf)])
    for q, frc in strength:
        mine = [HOIST_PART_LABEL[k] for k in used[q["k"]] if k in dfl]
        mk(q, "MPa", f"ใช้ไป {q['u'] * 100:,.0f} % ของค่าที่ยอมให้ {q['allow']:,.0f} MPa ({q['at']}) · {frc} · {tag} · {q['note']}"
                     + (" · ยังใช้ค่าตั้งต้น: " + " / ".join(mine) if mine else "")
                     + " — สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน",
           u=float(q["u"]), allow=float(q["allow"]), at=q["at"], defaults=[k for k in used[q["k"]] if k in dfl])
    for q in weld_info(lift, tp["top"], hp["hinge"]):
        mk(q, "นิวตัน/มม.", f"{q['note']} · {tag}", weld={"len": q["len"], "kg": q["kg"], "allow": q["allow"], "throat": q["throat"], "leg": q["leg"]})
    # ---- รุ่น 2.64: บานพับข้างที่รับมากกว่า (พื้นเอียงข้าง/ของเยื้องข้าง) · คานยาวของเฟรมล่างและจุดยึดกับแชสซี
    la = lt.get("lateral") or {}
    lh = la.get("hinge")
    if lh and (lh.get("ratio") or 0) > 1.0005:
        cond = (f"พื้นเอียงข้าง {la['slope']:g}°" + (" (มุมตัวอย่างของโปรแกรม ไม่ใช่เกณฑ์)" if la["slope_src"] == "example" else "")
                + (f" · ของเยื้องข้าง {la['off_y']:,.0f} มม." if la["off_y"] else ""))
        for q in hinge_strength(lift, lh["heavy"] * v["hinge_n"], sf):
            k0 = q["k"]
            q = {**q, "k": "side_s_" + k0.split("_")[-1], "what": q["what"] + " ข้างที่รับมากกว่า เมื่อเทบนพื้นเอียงข้าง/ของเยื้อง"}
            note = q["note"].replace(" แบ่งแรงเท่ากัน ชุดละ", " ข้างที่รับมากกว่ารับ")
            mine = [HOIST_PART_LABEL[k] for k in used[k0] if k in dfl]
            mk(q, "MPa", f"ใช้ไป {q['u'] * 100:,.0f} % ของค่าที่ยอมให้ {q['allow']:,.0f} MPa ({q['at']}) · {cond} · บานพับข้างต่ำรับ {lh['heavy']:,.0f} กก. "
                         f"ที่มุมยก {lh['deg']:.0f}° = {lh['ratio']:.2f} เท่าของตอนแบ่งแรงเท่ากัน (บานพับห่างกัน {la['span']:,.0f} มม."
                         + (" — ยังไม่ได้กรอก ใช้ระยะห่างคานยาว" if la["span_src"] == "rails" else "") + f") · {note}"
                         + (" · ยังใช้ค่าตั้งต้น: " + " / ".join(mine) if mine else "")
                         + " — คิดแบบชุดยกไม่ช่วยต้านการเอียงข้าง (ขอบบน) สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน",
               u=float(q["u"]), allow=float(q["allow"]), at=q["at"], defaults=[k for k in used[k0] if k in dfl])
            if q["u"] > 1.0 and la.get("entered"):
                lt["warn"].append({"k": "side_hinge", "t": f"{q['what']}: {q['value']:,.0f} MPa เกินค่าที่ยอมให้ {q['allow']:,.0f} MPa "
                                                           f"(ใช้ไป {q['u'] * 100:,.0f} % · {q['at']}) — {cond} · สูตรมืออย่างง่าย ขอบบน"})
    sb = lt.get("sub")
    if sb:
        st_, dn, up = sb["stress"], sb["down"], sb["up"]
        base = (f"เฟรมล่าง {sb['sec']} × {sb['n_rail']} ตัว {sb['mat']}" + (" (ไม่ได้เลือกวัสดุ ใช้ SS400)" if sb["mat_src"] == "default" else "")
                + f" · จุดยึดกับแชสซี {len(sb['mounts'])} จุด ที่ " + " / ".join(f"{q['x']:,.0f}" for q in sb["mounts"]) + " มม. จากหน้ากระบะ"
                + f" · หลังเฟรมล่างต่ำกว่าท้องพื้น {sb['top_d']:,.0f} มม." + (" (ไม่ได้กรอก ถือว่าชิดใต้คานยาวของกระบะ)" if sb["top_src"] == "rails" else ""))
        tail = (" — คิดแบบเฟรมล่างถ่ายแรงลงแชสซีที่จุดยึดเท่านั้น จุดยึดแข็ง (นั่งแนบตลอดแนวจริง แรงดัดจะน้อยกว่านี้ = ขอบบน) สองข้างแบ่งแรงเท่ากัน "
                "ไม่คิดแชสซีรถอ่อนตัว · สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน")
        mk({"k": "sub_s_rail", "what": "คานยาวของเฟรมล่างตอนยก: แรงดัด + แรงตามแนว", "value": st_["value"]}, "MPa",
           f"ใช้ไป {sb['u'] * 100:,.0f} % ของค่าที่ยอมให้ {sb['allow']:,.0f} MPa · ดัด {st_['bend']:,.0f} + แรงตามแนว {st_['axial']:,.0f} MPa "
           f"ที่ {st_['x']:,.0f} มม. จากหน้ากระบะ มุมยก {st_['deg']:.0f}° · {base} · {tag}{tail}",
           u=float(sb["u"]), allow=float(sb["allow"]), at=f"x={st_['x']:,.0f}")
        mk({"k": "sub_mount", "what": "แรงกดสูงสุดที่จุดยึดเฟรมล่างกับแชสซี", "value": dn["down"]}, "กก.",
           f"จุดยึดที่ {dn['x']:,.0f} มม. จากหน้ากระบะ มุมยก {dn['down_deg'] or 0:.0f}° · รวมสองข้าง (ข้างละ {dn['down'] / 2:,.0f} กก.) · "
           + " / ".join(f"{q['x']:,.0f}: กด {q['down']:,.0f}" + (f" ดึง {q['up']:,.0f}" if q["up"] > 0.5 else "") for q in sb["mounts"])
           + f" กก. · {tag}{tail}")
        if up["up"] > 0.5:
            mk({"k": "sub_mount_up", "what": "แรงดึงขึ้นสูงสุดที่จุดยึดเฟรมล่างกับแชสซี", "value": up["up"]}, "กก.",
               f"จุดยึดที่ {up['x']:,.0f} มม. จากหน้ากระบะ มุมยก {up['up_deg']:.0f}° · รวมสองข้าง (ข้างละ {up['up'] / 2:,.0f} กก.) "
               f"— ยูโบลท์/แผ่นยึดจุดนี้รับแรงดึง โปรแกรมไม่ได้ตรวจกำลังของสลักเกลียวและแผ่นยึด · {tag}{tail}")
    return rows


def hoist_parts(lift: dict) -> tuple[dict, list]:
    """ขนาดชิ้นส่วนของชุดยกที่ใช้คำนวณ (ค่าที่กรอกใน lift.parts ทับค่าตั้งต้น) และรายชื่อช่องที่ยังเป็นค่าตั้งต้น"""
    src = lift.get("parts") if isinstance(lift.get("parts"), dict) else {}
    has = lambda k: src.get(k) not in (None, "", [])
    v = dict(HOIST_PART_DEF)
    for k, _, _ in HOIST_PARTS:
        if has(k):
            v[k] = src[k] if k in ("pin_mat", "mat", "arm_sec", "sub_cross_sec", "knee_through", "base_sec") else (
                [float(x) for x in src[k]] if k == "sub_cross_x" else float(src[k]))
    for k in ("plate_n", "arm_n", "lug_n", "hinge_n", "base_n"):
        v[k] = max(1, int(round(float(v[k]))))
    v.setdefault("hinge_w", 2.0 * v["hinge_pin_d"])
    v.setdefault("pin_rod_d", v["pin_d"])
    v.setdefault("plate_e", 0.75 * max(v["pin_d"], v["pin_rod_d"]))
    v.setdefault("lug_w", 2.0 * v["pin_d"])
    try:
        bore = float(lift.get("bore") or 0)
    except (TypeError, ValueError):
        bore = 0.0
    v.setdefault("cyl_od", 1.15 * bore if bore > 0 else 115.0)
    v.setdefault("sub_cross_x", [])
    return v, [k for k in HOIST_PART_NEED if not has(k)]


def _hoist_parts_check(s: dict) -> None:
    """ตรวจค่า lift.parts — ผิดแล้วบอกเป็นภาษาไทยว่าช่องไหน · ไม่ได้กรอกสักช่อง = ตัดทิ้ง (ใช้ค่าตั้งต้นทั้งหมด)"""
    lift = s["lift"]
    pt = lift.get("parts")
    if pt is None:
        return
    if not isinstance(pt, dict):
        raise ValueError("ขนาดชิ้นส่วนของชุดยกต้องเป็นชุดค่า (pin_d · plate_t · arm_sec · lug_t ฯลฯ)")
    for k in [k for k, v in pt.items() if v in (None, "", [])]:
        pt.pop(k)
    if not pt:
        lift.pop("parts")
        return
    L = float(s["L"])
    for k, nm, unit in HOIST_PARTS:
        if k not in pt:
            continue
        if k in ("pin_mat", "mat"):
            if pt[k] not in MATERIALS:
                raise ValueError(f"{nm} '{pt[k]}' ไม่รู้จัก — ใช้ " + " · ".join(MATERIALS))
        elif k == "knee_through":
            if pt[k] not in ("yes", "no"):
                raise ValueError(f"{nm} ต้องเป็น yes หรือ no (กรอกไว้ '{pt[k]}')")
        elif k in ("arm_sec", "sub_cross_sec", "base_sec"):
            try:
                sx.parse(pt[k])
            except Exception as ex:
                raise ValueError(f"{nm}: {ex}") from None
        elif k == "sub_cross_x":
            try:
                xs = [float(x) for x in pt[k]]
            except (TypeError, ValueError):
                raise ValueError(f"{nm}ต้องเป็นรายการตัวเลข (มม.)") from None
            if any(not math.isfinite(x) or x < -500 or x > L + 500 for x in xs):
                raise ValueError(f"{nm}ต้องอยู่ในช่วง -500–{L + 500:,.0f} มม.")
            pt[k] = xs
        elif k in ("plate_n", "arm_n", "lug_n", "hinge_n", "base_n"):
            _num(s, f"lift.parts.{k}", nm, lo=1, hi=8, unit=unit)
        elif k in ("width", "base_span"):
            _num(s, f"lift.parts.{k}", nm, lo=50, hi=float(s["W"]), unit=unit)
        elif k == "weld_allow":
            _num(s, f"lift.parts.{k}", nm, lo=10, hi=400, unit=unit)
        elif k in ("lug_weld", "hinge_weld", "base_weld"):
            _num(s, f"lift.parts.{k}", nm, lo=10, hi=20000, unit=unit)
        elif k == "sub_cross_d":
            _num(s, f"lift.parts.{k}", nm, lo=0, hi=1500, unit=unit)
        else:
            _num(s, f"lift.parts.{k}", nm, lo=(10 if k == "cyl_od" else 2), hi=(600 if k in ("cyl_od", "lug_w", "plate_e", "hinge_w") else 200),
                 unit=unit)
    v, _ = hoist_parts(lift)
    if v["lug_w"] <= v["pin_d"]:
        raise ValueError(f"ความกว้างหูยกตรงรูสลัก ({v['lug_w']:g} มม.) ต้องมากกว่า Ø สลัก ({v['pin_d']:g} มม.)")
    if v["hinge_w"] <= v["hinge_pin_d"]:
        raise ValueError(f"ความกว้างหูบานพับตรงรูสลัก ({v['hinge_w']:g} มม.) ต้องมากกว่า Ø สลักบานพับ ({v['hinge_pin_d']:g} มม.)")
    if 2 * v["plate_e"] <= max(v["pin_d"], v["pin_rod_d"]):
        raise ValueError(f"ระยะจากศูนย์รูสลักถึงขอบแผ่นแขนบน ({v['plate_e']:g} มม.) ต้องมากกว่าครึ่งหนึ่งของ Ø สลัก "
                         f"({max(v['pin_d'], v['pin_rod_d']):g} มม.)")


def hoist_strength(lift: dict, lift_kg: float, sf: float, cap: float | None = None) -> dict | None:
    """ตรวจกำลังของชิ้นส่วนชุดยกแบบกรรไกรตอนเริ่มยก (รุ่น 2.46) — สูตรมือ ไม่ใช่ไฟไนต์เอลิเมนต์

    lift_kg = แรงยกแนวดิ่งที่หูยก (กก. รวมสองข้าง คูณตัวคูณตอนยกแล้ว) ของกรณีที่แรงกระบอกมากที่สุด · sf = ค่าความปลอดภัยเทียบจุดคราก
    ตรวจ: สลักรับแรงเฉือนสองหน้าตัด (ยอมให้ 0.577·fy/sf) · แรงกดที่รูสลักของแผ่นแขนบนและหูยก (ยอมให้ fy/sf) ·
    แรงดัดของแผ่นแขนบนที่หน้าตัดผ่านรูสลักปลายก้านกระบอก (หน้าตัดสุทธิหักรู) · แรงตามแนวของแขนล่าง (อัด = เทียบแรงโก่งออยเลอร์ด้วย) ·
    หูยกรับแรงดึงที่หน้าตัดสุทธิผ่านรู — เป็นเกณฑ์อย่างง่ายของโปรแกรมเอง ไม่ได้รับรองตามมาตรฐานใด และไม่ได้ตรวจรอยเชื่อม ความล้า
    คืน {"rows": [{k, what, value (MPa), allow, u, note}], "defaults": [ช่องที่ยังเป็นค่าตั้งต้น], "cap_x": cap/แรงกระบอก หรือ None}
    """
    hu = hoist_unit(lift)
    if not hu or lift_kg <= 0:
        return None
    v, dfl = hoist_parts(lift)
    g = G / 1000.0
    P, N, F = hu["thrust"] * lift_kg * g, abs(hu["arm"]) * lift_kg * g, hu["top"] * lift_kg * g      # นิวตัน รวมสองข้าง
    fy, fyp = MATERIALS[v["mat"]][3], MATERIALS[v["pin_mat"]][3]
    E = MATERIALS[v["mat"]][0]
    d, dr = v["pin_d"], v["pin_rod_d"]
    kgf = lambda f: f"{f / g:,.0f} กก."
    rows = []

    def add(k, what, parts, allow, note):
        nm, val = max(parts, key=lambda q: q[1])
        rows.append({"k": k, "what": what, "value": val, "allow": allow, "u": val / allow, "at": nm,
                     "note": " · ".join(f"{a} {b:,.0f}" for a, b in parts) + " MPa" + (" · " + note if note else "")})

    shear = lambda f, dd: f / (2 * math.pi / 4 * dd * dd)
    add("pin", "แรงเฉือนในสลักของชุดยก",
        [("สลักหูยก", shear(F, d)), ("สลักหัวเข่า", shear(N, d)), ("สลักปลายก้านกระบอก", shear(P, dr)),
         ("สลักโคนกระบอก", shear(P, d)), ("สลักโคนแขนล่าง", shear(N, d))], 0.577 * fyp / sf,
        f"สลัก Ø{d:g} มม. (ปลายก้าน Ø{dr:g}) {v['pin_mat']} รับแรงเฉือนสองหน้าตัด · ยอมให้ 0.577·fy/{sf:g}")
    nt = v["plate_n"] * v["plate_t"]
    add("plate_brg", "แรงกดที่รูสลักของแผ่นแขนบน",
        [("รูสลักหูยก", F / (nt * d)), ("รูสลักหัวเข่า", N / (nt * d)), ("รูสลักปลายก้านกระบอก", P / (nt * dr))], fy / sf,
        f"แผ่นแขนบน {v['plate_n']} แผ่น หนา {v['plate_t']:g} มม. {v['mat']} · แรง ÷ (Ø สลัก × ความหนารวม) · ยอมให้ fy/{sf:g}")
    # แผ่นแขนบน: ชิ้นรับแรงสามจุด — โมเมนต์ดัดที่หน้าตัดผ่านรูสลักปลายก้าน = แรงแขนล่าง × ระยะตั้งฉากจากสลักปลายก้านถึงแนวแขนล่าง
    mc = lift["mech"]
    C = (float(lift["cyl_x"]), -float(mc["top_d"]))
    D = (float(mc["base_x"]), -float(mc["base_d"]))
    A = (float(mc["knee_x"]), -float(mc["knee_d"]))
    B = (float(mc["rod_x"]), -float(mc["rod_d"]))
    la = math.hypot(A[0] - D[0], A[1] - D[1])
    ua = ((A[0] - D[0]) / la, (A[1] - D[1]) / la)
    arm_b = abs((B[0] - A[0]) * ua[1] - (B[1] - A[1]) * ua[0])
    ac = math.hypot(C[0] - A[0], C[1] - A[1])
    off = abs((B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0])) / ac
    depth = off + 2 * v["plate_e"]
    net = depth - dr
    add("plate", "แรงดัดในแผ่นแขนบน ที่หน้าตัดผ่านรูสลักปลายก้านกระบอก", [("ความเค้นดัด", N * arm_b / (nt * net * net / 6.0))], fy / sf,
        f"โมเมนต์ {N * arm_b / g / 1000.0:,.0f} กก.·ม. (แรงแขนล่าง {kgf(N)} × {arm_b:,.0f} มม.) · แผ่นลึก {depth:,.0f} มม. "
        f"(ระยะสลักปลายก้านถึงแนวหัวเข่า–หูยก {off:,.0f} + ขอบ 2 × {v['plate_e']:g}) หักรู Ø{dr:g} เหลือ {net:,.0f} มม. "
        f"· ถือว่าขอบแผ่นเป็นเส้นตรงระหว่างรูสลัก ไม่คิดรูเบา/รอยบาก · ยอมให้ fy/{sf:g}")
    sec = sx.parse(v["arm_sec"])
    comp = hu["arm"] > 0
    ax = N / (v["arm_n"] * sec.A)
    parts_arm = [("ความเค้นตามแนว", ax)]
    note = f"แขนล่าง {v['arm_n']} ตัว {sec.name} {v['mat']} ยาว {la:,.0f} มม. รับแรง{'อัด' if comp else 'ดึง'} {kgf(N)} รวม · ยอมให้ fy/{sf:g}"
    if comp:
        pcr = math.pi ** 2 * E * min(sec.Iy, sec.Iz) / (la * la)
        # เทียบแรงโก่ง: แปลงเป็นความเค้นเทียบเท่าบนเกณฑ์เดียวกัน (u เท่ากับ แรงอัด × ค่ากันโก่ง ÷ แรงโก่งออยเลอร์)
        parts_arm.append(("เทียบแรงโก่ง", (N / v["arm_n"]) * HOIST_BUCKLE_SF / pcr * (fy / sf)))
        note += (f" · แรงโก่งออยเลอร์ต่อตัว {pcr / g:,.0f} กก. (ปลายหมุนสองข้าง) ต้องไม่น้อยกว่า {HOIST_BUCKLE_SF:g} เท่าของแรงอัด "
                 "— เกณฑ์กันโก่งของโปรแกรมเอง")
    else:
        note += " · ไม่ได้หักรูสลัก/เกลียวที่ปลายแขน"
    add("arm", f"แรง{'อัด' if comp else 'ดึง'}ในแขนล่างของชุดยก", parts_arm, fy / sf, note)
    lt = v["lug_n"] * v["lug_t"]
    add("lug", "หูยกของกระบะ", [("แรงกดที่รูสลัก", F / (lt * d)), ("แรงดึงที่หน้าตัดผ่านรู", F / (lt * (v["lug_w"] - d)))], fy / sf,
        f"หูยก {v['lug_n']} แผ่น หนา {v['lug_t']:g} มม. กว้าง {v['lug_w']:g} มม. {v['mat']} รับแรง {kgf(F)} รวม · ยอมให้ fy/{sf:g} "
        "· ไม่ได้ตรวจรอยเชื่อมหูยกกับโครงพื้น")
    return {"rows": rows, "defaults": dfl, "cap_x": (cap / (P / g) if cap and P > 0 else None), "vals": v}


def _poly_gap(P: list, Q: list) -> float:
    """ระยะห่างของรูปหลายเหลี่ยมนูนสองรูปในระนาบ (จุดเดียว/เส้นตรง = รูปที่มี 1–2 จุด) · ทับกัน = ค่าลบ (ลึกเท่าระยะที่ต้องเลื่อนออก)"""
    def axes(R):
        out = []
        n = len(R)
        for i in range(n if n > 2 else n - 1):
            ex, ez = R[(i + 1) % n][0] - R[i][0], R[(i + 1) % n][1] - R[i][1]
            ln = math.hypot(ex, ez)
            if ln > 1e-9:
                out.append((-ez / ln, ex / ln))
                if n == 2:
                    out.append((ex / ln, ez / ln))
        return out

    pen = None
    for ux, uz in axes(P) + axes(Q):
        a = [p[0] * ux + p[1] * uz for p in P]
        b = [q[0] * ux + q[1] * uz for q in Q]
        o = min(max(a) - min(b), max(b) - min(a))         # ระยะที่ต้องเลื่อนออกตามแกนนี้ (รูปบางอย่างเส้นตรงก็คิดได้)
        if o < 0:
            pen = None
            break
        pen = o if pen is None else min(pen, o)
    else:
        if pen is not None:
            return -pen

    def pt_seg(p, a, b):
        ex, ez = b[0] - a[0], b[1] - a[1]
        l2 = ex * ex + ez * ez
        t = 0.0 if l2 < 1e-18 else min(1.0, max(0.0, ((p[0] - a[0]) * ex + (p[1] - a[1]) * ez) / l2))
        return math.hypot(p[0] - a[0] - t * ex, p[1] - a[1] - t * ez)

    def edges(R):
        n = len(R)
        return [(R[0], R[0])] if n == 1 else [(R[i], R[(i + 1) % n]) for i in range(n if n > 2 else 1)]

    return min(min(pt_seg(p, a, b) for p in P for a, b in edges(Q)), min(pt_seg(q, a, b) for q in Q for a, b in edges(P)))


def hoist_clash(s: dict, hs: dict | None = None) -> dict | None:
    """ตรวจการชนของชุดยกแบบกรรไกรระหว่างยก (รุ่น 2.46) — ไล่ทุกท่าในตารางภาพจำลอง (ทุก HOIST_SIM_STEP องศา) ในภาพด้านข้าง

    ชิ้นส่วนของชุดยกเป็นรูปทั่วไปจากตำแหน่งสลักและขนาดใน lift.parts (ไม่กรอก = ค่าตั้งต้น):
    กระบอก = เสื้อกระบอก Ø นอก ยาว 0.8 ของความยาวหดสุด ต่อด้วยก้าน · แผ่นแขนบน = รูปคลุมรูสลักสามรู เผื่อขอบ plate_e ·
    แขนล่าง = แท่งตรงลึกเท่าหน้าตัด · เทียบกับ (ก) โครงใต้พื้นของกระบะที่อยู่ในแนวความกว้างของชุดยก: ท้องแผ่นพื้น คานขวาง
    กระดูกพื้น คานยาว คานปิดหัว/ท้าย (หมุนไปกับกระบะ) (ข) คานขวางของเฟรมล่างที่กรอกไว้ (อยู่กับที่) (ค) เพลาหูยกและเพลาหัวเข่า
    ที่พาดข้ามแนวกระบอก · ไม่รู้ตำแหน่งตามขวางจริงของแต่ละชิ้น จึงถือว่าชุดยกกินความกว้าง width รอบแนวกลางของจุดยก
    คืน {"hits": [...ทับกันลึกเกิน HOIST_CLASH_PEN], "near": [...ห่างไม่ถึง HOIST_CLASH_NEAR], "min": คู่ที่ชิดที่สุด, "defaults", ...}
    เป็นคำเตือนให้ไปตรวจกับของจริง ไม่ใช่ผลตัดสิน
    """
    lift = s.get("lift") or {}
    hs = hs or hoist_sim(s)
    if not hs:
        return None
    v, dfl = hoist_parts(lift)
    H, D, C0 = hs["hinge"], hs["base"], hs["lug"]
    L, W = float(s["L"]), float(s["W"])
    sgn = -1.0 if C0[0] < H[0] else 1.0
    ys = [float(y) for y in (lift.get("cyl_y") or [0])] or [0.0]
    hw = v["width"] / 2.0
    centres = [sum(ys) / len(ys)] if max(ys) - min(ys) <= v["width"] + 150.0 else ys     # หูยกสองข้างของชุดยกตัวเดียว หรือชุดยกแยกข้าง
    band = lambda y0, y1: any(y1 > c - hw and y0 < c + hw for c in centres)
    rect = lambda x0, x1, z0, z1: [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]

    def hb(v_):
        try:
            p = sx.parse(v_)
            return float(p.h), float(p.b)
        except Exception:
            return None

    rl, cr, eg = s.get("rails") or {}, s.get("cross") or {}, s.get("edge") or {}
    ry = float(rl.get("spacing") or 0) / 2
    rhb, chb = hb(rl.get("sec")), hb(cr.get("sec"))
    stacked = bool(rl.get("stacked", True)) and bool(chb)
    ALLP, central = ("cyl", "plate", "arm"), len(centres) == 1 and len(ys) > 1
    obs = [("ท้องแผ่นพื้น", rect(0.0, L, 0.0, 60.0), ())]             # (ชื่อ · รูป · ชิ้นส่วนที่ไม่ต้องเทียบ เพราะชิ้นนี้เป็นตัวรับหูยก)
    for c in hs.get("cross") or []:
        q = c.get("hb")
        if not q:
            continue
        sp = c.get("span") or "full"
        lat = [(-W / 2, W / 2)] if sp == "full" or ry <= 0 else ([(-ry, ry)] if sp == "in" else [(-W / 2, -ry), (ry, W / 2)])
        if any(band(a, b) for a, b in lat):
            obs.append((f"คานขวางใต้พื้นที่ {c['x']:,.0f} มม.", rect(c["x"] - q[1] / 2, c["x"] + q[1] / 2, -q[0], 0.0),
                        ("plate",) if abs(c["x"] - C0[0]) <= q[1] / 2 + 1.0 else ()))
    for r in hs.get("ribs") or []:
        q = r.get("hb")
        if q and any(band(y - q[1] / 2, y + q[1] / 2) for y in ({r["y"], -r["y"]})):
            # กระดูกพื้นที่อยู่แนวเดียวกับหูยก = ตัวรับหูยก: ชุดยกตัวเดียวอยู่ระหว่างหูยกสองข้าง จึงไม่เทียบ · ชุดยกแยกข้าง เทียบเฉพาะกระบอกและแขนล่าง
            carry = r["x0"] <= C0[0] <= r["x1"] and any(abs(abs(y) - abs(r["y"])) <= q[1] / 2 + 5.0 for y in ys)
            obs.append((f"กระดูกพื้นตามยาวที่แนว {abs(r['y']):,.0f} มม. จากกลาง", rect(r["x0"], r["x1"], -q[0], 0.0),
                        (ALLP if central else ("plate",)) if carry else ()))
    if rhb and ry > 0 and any(band(y - rhb[1] / 2, y + rhb[1] / 2) for y in (ry, -ry)):
        zt = -chb[0] if stacked else 0.0
        x0 = float(rl["x0"]) if rl.get("x0") not in (None, "") else 0.0
        x1 = float(rl["x1"]) if rl.get("x1") not in (None, "") else L
        obs.append(("คานยาวของกระบะ", rect(x0, x1, zt - rhb[0], zt), ()))
    for nm, key, at_front in (("คานปิดหัว", "front", True), ("คานปิดท้าย", "rear", False)):
        q = hb(eg.get(key) or eg.get("sec"))
        if q:
            obs.append((nm, rect(0.0, q[1], -q[0], 0.0) if at_front else rect(L - q[1], L, -q[0], 0.0), ()))
    fixed = []                                             # คานขวางของเฟรมล่าง (อยู่กับที่ ไม่หมุนตามกระบะ)
    sq = hb(v.get("sub_cross_sec"))
    if sq and v["sub_cross_x"]:
        zt = -float(v["sub_cross_d"]) if v.get("sub_cross_d") is not None else -((rhb[0] if rhb else 0.0) + (chb[0] if stacked else 0.0))
        for x in v["sub_cross_x"]:
            fixed.append((f"คานขวางของเฟรมล่างที่ {x:,.0f} มม.", rect(x - sq[1] / 2, x + sq[1] / 2, zt - sq[0], zt), ()))

    ro, rr = v["cyl_od"] / 2.0, 0.26 * v["cyl_od"]
    lb = 0.8 * float(hs["cyl_min"] if hs.get("cyl_min") and hs["cyl_min"] <= hs["flat"] + HOIST_FIT_TOL else hs["flat"])
    try:
        ra = float(sx.parse(v["arm_sec"]).h) / 2.0
    except Exception:
        ra = 25.0
    rp, rs = v["plate_e"], v["pin_d"] / 2.0
    PART = {"cyl": "กระบอก", "plate": "แผ่นแขนบน", "arm": "แขนล่าง"}
    track: dict = {}

    def note(part, name, gap, deg):
        t = track.setdefault((part, name), {"part": part, "a": PART[part], "b": name, "gap": gap, "deg": deg, "deg0": None, "deg1": None})
        if gap < t["gap"]:
            t["gap"], t["deg"] = gap, deg
        if gap < -HOIST_CLASH_PEN:
            if t["deg0"] is None:
                t["deg0"] = deg
            t["deg1"] = deg

    for deg, axw, azw, bxw, bzw, ln in hs["poses"]:
        th = sgn * math.radians(deg)
        cs, sn = math.cos(th), math.sin(th)
        A, B = (axw, azw), (bxw, bzw)
        Cw = (H[0] + cs * (C0[0] - H[0]) - sn * (C0[1] - H[1]), H[1] + sn * (C0[0] - H[0]) + cs * (C0[1] - H[1]))
        f = min(1.0, lb / max(ln, 1e-6))
        M = (D[0] + (B[0] - D[0]) * f, D[1] + (B[1] - D[1]) * f)           # ปลายเสื้อกระบอก
        shapes = [("cyl", [tuple(D), M], ro), ("cyl", [M, B], rr), ("plate", [Cw, B, A], rp), ("arm", [tuple(D), A], ra)]
        # (ก) โครงใต้พื้น: ย้ายชิ้นส่วนเข้าพิกัดของกระบะ (หมุนกลับรอบบานพับ)
        back = lambda p: (H[0] + cs * (p[0] - H[0]) + sn * (p[1] - H[1]), H[1] - sn * (p[0] - H[0]) + cs * (p[1] - H[1]))
        for part, poly, rad in shapes:
            pb = [back(p) for p in poly]
            for name, rc, skip in obs:
                if part in skip:
                    continue                               # ชิ้นที่หูยกเชื่อมติดอยู่
                note(part, name, _poly_gap(pb, rc) - rad, deg)
            for name, rc, _ in fixed:
                note(part, name, _poly_gap(poly, rc) - rad, deg)
        # (ค) เพลาที่พาดข้ามแนวกระบอก
        kt = v.get("knee_through")
        for name, p in (("เพลาหูยก (ถ้าเป็นเพลายาวพาดข้ามแนวกระบอก)", Cw),
                        ("เพลาหัวเข่า" + ("" if kt == "yes" else " (ถ้าเป็นเพลายาวพาดข้ามแนวกระบอก)"), A)):
            if kt == "no" and p is A:
                continue
            note("cyl", name, min(_poly_gap([p], [tuple(D), M]) - ro, _poly_gap([p], [M, B]) - rr) - rs, deg)

    rnd = lambda t: {**t, "gap": round(t["gap"], 1)}
    hits = sorted((rnd(t) for t in track.values() if t["deg0"] is not None), key=lambda t: t["gap"])
    near = sorted((rnd(t) for t in track.values() if t["deg0"] is None and t["gap"] < HOIST_CLASH_NEAR), key=lambda t: t["gap"])
    best = min(track.values(), key=lambda t: t["gap"]) if track else None
    return {"hits": hits, "near": near, "min": rnd(best) if best else None, "defaults": dfl, "width": v["width"],
            "pen": HOIST_CLASH_PEN, "near_mm": HOIST_CLASH_NEAR, "n_obs": len(obs) + len(fixed), "sub_cross": len(fixed),
            "look": {"pin_d": v["pin_d"], "pin_rod_d": v["pin_rod_d"], "plate_t": v["plate_t"], "plate_e": v["plate_e"],
                     "cyl_od": v["cyl_od"], "width": v["width"]}}

# ตำแหน่งที่วางน้ำหนักส่วนที่ไม่อยู่ในโมเดล (extra_kg · extra_items) — 2.12
EXTRA_AT = {"ring": "รอบขอบพื้นทั้งสี่ด้าน (ผนัง/โครงตู้ ฝา บานพับ)", "sides": "ขอบพื้นซ้าย-ขวา",
            "front": "ขอบหน้า", "rear": "ขอบท้าย (ประตู ฝาท้าย)", "rails": "ตามแนวคานยาว",
            "floor": "แผ่ทั่วพื้น", "point": "จุดเดียว (ที่ x, y)"}


# ---- ผนังตู้หางลาก (2.13 A14/B5): ผนังข้างสองด้านเป็นโครงสร้าง — เสา + ขอบบน (ตัดสิน) และแผ่นผนัง (ขอบเขตแข็ง)
# ค่าตั้งต้นเมื่อติ๊ก "มีผนังตู้" ในฟอร์ม (ตัวอย่าง ไม่ใช่แบบจริง) · ตู้จากแบบที่นำเข้าใช้ค่าที่อ่านได้
BOX_DEFAULTS = {"h": 1800, "skin_t": 0.7, "post": "box 40x40x2", "pitch": 600, "top": "box 50x50x2.3",
                "skin_shear": "skin", "skin_E_factor": 1.0, "mat": "SS400"}
BOX_SHEAR = {"none": "ผนังไม่ช่วยรับแรง (คิดเป็นน้ำหนักวางรอบขอบพื้นอย่างเดียว)",
             "frame": "เสา + ขอบบนผนัง ช่วยรับแรง (ไม่คิดแผ่นผนัง)",
             "skin": "เสา + ขอบบน + แผ่นผนัง ช่วยรับแรง (ตัดสินที่เสา + ขอบบน · แผ่นผนังเป็นขอบเขตแข็ง)"}
# ตัวคูณความแข็งแผ่นผนังต่ำสุดที่ยอมให้: ที่ 0.00001 ท้ายตกห่างแบบเสา + ขอบบนไม่ถึง 1 % (หางตัวอย่าง 33.46 / 33.52 มม.)
# ช่วงปรับเทียบจึงต่อถึงแบบเสา + ขอบบนได้จริง (ที่ 0.001 แผ่นยังลดท้ายตกราว 13 % — แผ่น 0.7 มม. สูง 1.8 ม. ยังรับเฉือนได้มาก)
BOX_EF_MIN = 1e-5


def fmt_ef(ef: float) -> str:
    """ตัวคูณความแข็งแผ่นผนังแบบอ่านง่าย (ไม่ใช้ 1e-05) — 3 หลักนัยสำคัญ"""
    ef = float(ef)
    if ef >= 0.001:
        return f"{ef:.3g}"
    return np.format_float_positional(ef, precision=3, unique=False, fractional=False, trim="-")


# ---- สมมติฐานที่ปรับเทียบกับของจริงได้ภายหลัง (2.12 ขั้น 6) — แสดงเป็นช่วง/ข้อมูล ไม่ใช่คำตัดสิน
K_BEAR = 1.0e6          # นิวตัน/มม. — แผ่นพื้นวางบนคาน (ส่งแรงกดลงอย่างเดียว) ที่จุดที่ไม่ได้เชื่อม
K_TIGHT = 1.0e6         # นิวตัน/มม. — จุดยึดกับแชสซีแบบแน่น (ไม่ได้กรอกความแข็งจุดยึด)
# แชสซีรถกระบะทั่วไปที่ใช้หาค่าบนของคานยาว เมื่อยังไม่มีข้อมูลแชสซีจริง (สมมติ — ไม่ใช่ข้อมูลผู้ผลิต)
# รางตัวซี 150×60×4 (อ่อนกว่ากล่อง 160×60×4) ฐานล้อ 3,220 มม. · เพลาหลังที่ 0.55 ของความยาวกระบะ ถ้าไม่มีข้อมูลรถ
CHASSIS_ASSUMED = {"sec": "channel 150x60x4", "wheelbase": 3220.0, "rear_frac": 0.55}
PALLET_A, PALLET_B = 1200.0, 1000.0     # พาเลทมาตรฐาน 1.2 × 1.0 ม. (ยาวตามรถ × กว้าง)
WELD_LABEL = {"continuous": "แผ่นพื้นเชื่อมติดคานใต้พื้นตลอดแนว",
              "none": "แผ่นพื้นวางบนคานเฉย ๆ ไม่ได้เชื่อม (ยึดเฉพาะจุดที่คานตัดกันและจุดต่อคาน)"}


def weld_label(w) -> str:
    """ข้อความสมมติฐานการเชื่อมแผ่นพื้นกับคาน (พิมพ์ในรายงานและฟอร์มทุกครั้ง)"""
    if isinstance(w, dict):
        return (f"แผ่นพื้นเชื่อมเป็นช่วง ๆ ทุก {float(w['pitch']):,.0f} มม. ตามแนวคาน (และทุกจุดที่คานตัดกัน/จุดต่อคาน)"
                " — ระหว่างจุดเชื่อม แผ่นวางบนคาน ส่งแรงกดลงอย่างเดียว")
    return WELD_LABEL.get(w or "continuous", WELD_LABEL["continuous"])


def default_pallets(s: dict) -> list:
    """พาเลทตั้งต้นของกระบะพื้นเรียบ: n = ปัดลง(ยาว ÷ 1,200) ใบ ขนาด 1.2 × 1.0 ม. วางเรียงกลางพื้น แบ่งน้ำหนักบรรทุกเท่ากัน"""
    L, W, pay = float(s["L"]), float(s["W"]), float(s["payload_kg"])
    n = int(L // PALLET_A)
    if n < 1 or pay <= 0:
        return []
    return [{"kg": pay / n, "x": float(round(L * (k + 0.5) / n)), "a": PALLET_A, "b": min(PALLET_B, W)}
            for k in range(n)]


def chassis_bound(s: dict) -> dict:
    """แชสซีที่ใช้หาค่าบนของคานยาวกระบะพื้นเรียบ: ข้อมูลรถ (ฐานล้อ + เพลาหน้าถึงหน้ากระบะ) ถ้ามี ไม่อย่างนั้นแชสซีสมมติ"""
    v = s.get("vehicle") or {}
    c = {"sec": CHASSIS_ASSUMED["sec"], "assumed": True}
    try:
        wb, x0 = float(v.get("wheelbase") or 0), float(v.get("body_x0") or 0)
    except (TypeError, ValueError):
        wb = x0 = 0.0
    if wb > 0 and v.get("body_x0") not in (None, ""):
        c.update(wheelbase=wb, rear_axle_x=wb - x0, src="vehicle")
    else:
        c.update(wheelbase=CHASSIS_ASSUMED["wheelbase"], rear_axle_x=round(CHASSIS_ASSUMED["rear_frac"] * float(s["L"])))
    return c


# ------------------------------------------------------------------ ค่าตั้งต้น
def defaults(kind: str = "dump") -> dict:
    """ค่าตั้งต้นของแต่ละชนิดงาน — เป็นตัวอย่างให้แก้ตามแบบจริง ไม่ใช่ค่าของแบบใดแบบหนึ่ง"""
    if kind == "dump":
        return {
            # Mesh 35 (เดิม 50): ความเค้นแผ่นพื้นตอนยกดั้มพ์ลู่เข้าที่ 35 (ต่างจาก 25 ไม่เกิน 10 %) · ที่ 50 ต่ำกว่าจริงถึง 29 %
            # เวลาคำนวณราว 6 วินาที หน่วยความจำ 1.3 GB (เครื่อง 4 แกน) — พื้นเรียบลู่เข้าแล้วที่ 50 จึงคงไว้
            "kind": "dump", "name": "กระบะดั้มพ์ 2.40 × 1.75 ม.",
            "L": 2400, "W": 1750, "mesh": 35,
            "floor": {"t": 3.0, "mat": "SS400"},
            "cross": {"sec": "hat 60x60x3", "pitch": 400, "first": 100, "mat": "SS400"},
            "rails": {"sec": "box 100x50x3.2", "spacing": 850, "stacked": True, "mat": "SS400"},
            "edge": {"sec": "channel 75x40x3", "mat": "SS400"},
            "sides": {"h": 400, "t": 2.0, "mat": "SS400", "top": "box 50x50x2.3",
                      "post": "box 50x25x2.3", "post_pitch": 800, "structural": True},
            "front": {"h": 400, "t": 2.0, "top": "box 50x50x2.3"},
            "tail": {"h": 400, "t": 2.0},
            "extra_kg": 40, "extra_at": "floor",
            "payload_kg": 1800, "df": 1.5, "df_lift": 1.2,
            "lift": {"hinge_x": 2250, "cyl_x": 900, "cyl_y": [0], "cyl_sec": "box 100x50x3.2",
                     "cyl_angle": 50, "cyl_cap_kg": 5000},
            "point": {"kg": 300, "a": 200, "b": 200},
            "bulk": {"rho": 1600, "k": 0.4},
        }
    if kind == "flat":
        # ค่าจากแบบ 3 มิติ "พื้นเรียบ Ford.stp" (23 พ.ย. 2569): ขนาด ตำแหน่ง และความหนาวัดจากชิ้นงานในแบบ
        # วัสดุในแบบไม่ได้ระบุ ใช้ SS400 · ฝาข้างและฝาท้ายเปิดได้ จึงคิดเป็นน้ำหนักอย่างเดียว
        return {
            "kind": "flat", "name": "กระบะพื้นเรียบ Ford Ranger Super Duty 2.67 × 1.96 ม.",
            "L": 2670, "W": 1874, "mesh": 50,
            "floor": {"t": 1.2, "mat": "SS400"},
            "cross": {"sec": "hat 77x95x1.5", "x": [153, 687, 1220, 1939, 2441], "pitch": 533, "first": 153,
                      "mat": "SS400"},
            "spine": {"sec": "hat 76x86x1.5", "mat": "SS400"},
            "rails": {"sec": "angle 102x92x2", "spacing": 1180, "stacked": True, "x0": 0, "x1": 2633,
                      "mat": "SS400"},
            "edge": {"sec": "channel 99x68x2", "front": "channel 77x62x2", "rear": "channel 77x35x2",
                     "mat": "SS400"},
            "front": {"h": 310, "t": 2.0},
            # ฝาข้าง ฝาท้าย บังโคลน บานพับ ยึดอยู่ที่ขอบพื้น จึงวางน้ำหนักรอบขอบ (2.12 — เดิมแผ่ทั่วพื้น ทำให้แผ่นพื้นและคานขวางรับมากเกินจริง)
            "extra_kg": 250, "extra_at": "ring",
            "payload_kg": 2000, "df": 1.5,
            "mounts": {"x": [27, 783, 1675, 2180]},
            "point": {"kg": 1000, "a": 1200, "b": 1000},
        }
    if kind == "trailer":
        # ค่าจากแบบ 3 มิติ "รวมหางลาก ford.igs" (24 พ.ย. 2569): โครงล่างของหางลากตู้ทึบ 5.7 × 1.8 ม.
        # คานแม่กล่อง 100×50×3 เชื่อมคู่กับท่อขอบพื้น 75×38×3 · คานขวางพื้น 50×50×2.3 ทุก 600 มม. · คานกลาง 75×38×3
        # เพลาคู่ที่ 2,144 และ 3,124 มม. จากหน้าตู้ (ศูนย์ชุดเพลาอยู่หน้ากึ่งกลางตู้ 216 มม.) · วัสดุในแบบไม่ได้ระบุ ใช้ SS400
        # โครงตู้ ผนัง ประตู หลังคา ไม่อยู่ในโมเดล คิดเป็นน้ำหนักแผ่บนพื้น (extra_kg) ให้หางเปล่ารวม 1,300 กก.
        # หูแหนบ (แบบ 2 มิติจากผู้ออกแบบ 4 ธ.ค. 2569): เพลาคู่มีโตงเตง ศูนย์โตงเตง 2,540 มม. จากหน้าตู้ หูหน้า-หลังห่างศูนย์ ±870 มม.
        return {
            "kind": "trailer", "name": "หางลากตู้ทึบ Ford 5.70 × 1.80 ม.",
            "L": 5700, "W": 1800, "mesh": 75,
            "floor": {"t": 3.0, "mat": "SS400"},
            "cross": {"sec": "box 50x50x2.3", "pitch": 600, "first": 450, "mat": "SS400"},
            "spine": {"sec": "box 75x38x3", "mat": "SS400"},
            "rails": {"sec": "box 100x50x3 + box 75x38x3 ^62.5 >44", "spacing": 1712, "stacked": False,
                      "mat": "SS400"},
            "edge": {"front": "box 75x38x3", "rear": "box 75x38x3", "mat": "SS400"},
            "extra_kg": 511, "extra_at": "ring", "unsprung_kg": 250,
            "payload_kg": 3200, "df": 2.0,
            "tow": {"coupling_x": -1556, "axle_x": 2540, "hanger_dx": 870, "equalizer": True,
                    "drawbar": "box 100x50x3", "attach_x": 700, "tongue": True, "cross": "box 100x50x3"},
            "pallets": [{"kg": 1600, "x": 1425, "a": 1200, "b": 1000},
                        {"kg": 1600, "x": 4275, "a": 1200, "b": 1000}],
            "rules": {"gross_max": 4500, "tare_max": 1300, "ball_min": BALL_MIN, "ball_max": BALL_MAX,
                      "tail_drop": 20.0},
        }
    raise ValueError(f"ไม่รู้จักชนิดงาน '{kind}'")


# ค่าตั้งต้นที่เป็นตัวอย่างล้วน (ไม่ได้มาจากแบบจริง): ติดไปกับแบบใหม่ที่หน้าจอขอค่าตั้งต้น (main.api_fea_defaults เท่านั้น)
# อยู่ในรายการ "ยังตรวจไม่ครบ" และรายงานพิมพ์ "ค่าตัวอย่าง ห้ามใช้อ้างอิงการผลิต" จนกว่าผู้ใช้จะแก้ค่าหรือยืนยันทีละเรื่อง
# ห้ามใส่ใน defaults(): normalize เติมค่าตั้งต้นให้ทุกแบบ รายการจะกลับมาเองหลังผู้ใช้ยืนยันแล้ว และติดไปกับแบบเก่าทุกแบบ
from .specver import EXAMPLE_ASSUMED  # noqa: E402,F401  (ค่าตัวอย่าง: อยู่ใน specver ให้แปลงแบบดั้มพ์เก่าได้โดยไม่ใช้ numpy)
EXAMPLE_STAMP = "ค่าตัวอย่าง ไม่ใช่แบบจริง — ห้ามใช้อ้างอิงการผลิต"
COARSE_MESH = 75.0      # Mesh หยาบกว่านี้ ความเค้นคานต่ำกว่าค่าที่ลู่เข้าแล้วราว 14–22 % (ตรวจกับกระบะดั้มพ์ Mesh 100–150)
# Mesh หยาบกว่านี้ ความเค้นแผ่นพื้นต่ำกว่าค่าที่ลู่เข้าแล้วเกิน 10 % (หางลาก Mesh 75 เทียบ 40: ต่ำกว่า 12–16 % · 50 เทียบ 40: 7 %)
# ไม่ปรับ Mesh ให้เอง (หางลากใช้ 75 เพื่อให้คำนวณเร็ว) — บอกเมื่อแผ่นพื้นใกล้เกณฑ์ (ใช้ไป 70 % ขึ้นไป)
FLOOR_MESH = 50.0
# กระบะดั้มพ์: ความเค้นแผ่นพื้นตอนยกที่ Mesh 50 ต่ำกว่าค่าที่ลู่เข้าแล้วถึง 29 % (ลู่เข้าที่ 35) — แบบดั้มพ์ที่บันทึกด้วยรุ่น 2.11
# เก็บ Mesh 50 ไว้ทุกแบบ จึงต้องเตือนตั้งแต่แผ่นพื้นใช้ไปครึ่งหนึ่งของเกณฑ์ (0.5 × 1.4 ≈ 0.7)
DUMP_FLOOR_MESH = 35.0
WELD_MESH = 35.0        # แผ่นพื้นเชื่อมเป็นจุด/เป็นช่วง: ความเค้นแผ่นพื้นที่ 50 ต่ำกว่าที่ 25 ราว 15 % (ตรวจกับพื้นเรียบ หนา 1.2 และ 3 มม.)


def is_example(spec: dict) -> bool:
    return any(isinstance(a, dict) and a.get("k") == "example" for a in (spec or {}).get("assumed") or [])


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _off_apply(spec: dict, base: dict) -> dict:
    """ใส่ None ให้ส่วนที่แบบจดไว้ว่าตัดออก (spec["off"]) และผู้ส่งไม่ได้ใส่ค่ามาใหม่ — ค่าที่ใส่มาใหม่ชนะรายการที่จดไว้

    รับเฉพาะชื่อที่มีอยู่ในค่าตั้งต้นของชนิดงาน (รายการนี้สร้างจากค่าตั้งต้นเท่านั้น) ชื่ออื่นถูกข้าม
    """
    off = spec.get("off")
    if not isinstance(off, (list, tuple)) or not off:
        return spec
    out = copy.deepcopy(spec)
    for path in off:
        if not isinstance(path, str) or not path:
            continue
        d, b, keys = out, base, path.split(".")
        for k in keys[:-1]:
            b = b.get(k) if isinstance(b, dict) else None
            if not isinstance(b, dict):
                break
            if k not in d:
                d[k] = {}
            d = d[k]
            if not isinstance(d, dict):
                break
        else:
            if isinstance(b, dict) and b.get(keys[-1]) is not None:
                d.setdefault(keys[-1], None)
    return out


def _off_list(base: dict, s: dict, prefix: str = "") -> list:
    """ส่วนของค่าตั้งต้นที่ไม่อยู่ในแบบแล้ว (ชื่อแบบมีจุดคั่น เช่น front · lift.cyl_sec) — ส่วนที่ตัดทั้งหมวดไม่ไล่ลงข้างใน"""
    out: list = []
    for k, v in base.items():
        if v is None:
            continue
        if s.get(k) is None:
            out.append(prefix + k)
        elif isinstance(v, dict) and isinstance(s[k], dict):
            out += _off_list(v, s[k], f"{prefix}{k}.")
    return out


def _get(s: dict, path: str):
    v = s
    for k in path.split("."):
        if not isinstance(v, dict):
            return None
        v = v.get(k)
    return v


RAIL_EDGE_SNAP = 25.0    # คานยาวห่างขอบพื้นน้อยกว่านี้ (มม.) = คิดว่าอยู่ใต้ขอบพื้นพอดี (ค่าที่โปรแกรมเลือก)


def rail_y(s: dict) -> float:
    """ระยะแนวคานยาวจากกึ่งกลาง (มม.) ที่โมเดลใช้ — แนวคานยาวที่เกือบชิดขอบพื้นถูกเลื่อนไปที่ขอบพื้น (รุ่น 2.30)

    เดิมคานยาวห่างขอบพื้น 4 มม. ทำให้ตารางมีแถบแผ่นพื้นกว้าง 4 มม. ตลอดความยาว แรงที่ถ่ายระหว่างคานขอบกับคานยาวไปกองในแถบนั้น
    ได้ความเค้นแผ่นพื้นสูงเกินจริงหลายเท่า (หางเปล่ายังเกินเกณฑ์) — เป็นผลของตาราง ไม่ใช่ของโครงจริง"""
    ry, half = float(s["rails"]["spacing"]) / 2, float(s["W"]) / 2
    return half if 0 < half - ry < RAIL_EDGE_SNAP else ry


def tow_tie_end(tow: dict) -> float:
    """ปลายช่วงที่โครงคันลากยึดกับโครงบน (มม. จากหน้าตู้): ถึงแผ่นประกบตัวท้ายสุด — ไม่กรอกแผ่นประกบ = ยึดตลอดถึงจุดยึดปลาย"""
    xa = float(tow.get("attach_x", 0))
    cl = [float(v) for v in (tow.get("clamp_x") or [])]
    return min(max(cl), xa) if cl and tow.get("lap_x") is not None else xa


def tow_braces(tow: dict) -> list[tuple[float, str]]:
    """ค้ำระหว่างแขนคันลาก: (ตำแหน่ง, หน้าตัด) เรียงจากหัวลาก — brace_secs = ขนาดรายตัวจากแบบที่นำเข้า (ถ้าจำนวนตรงกัน)"""
    xs = [float(v) for v in (tow.get("brace_x") or [])]
    secs = tow.get("brace_secs") if len(tow.get("brace_secs") or []) == len(xs) else None
    return sorted((x, (secs[k] if secs else None) or tow.get("brace_sec") or tow["drawbar"]) for k, x in enumerate(xs))


def _tow_extras(s: dict, xa: float) -> None:
    """ตรวจชิ้นของโครงคันลากที่เพิ่มในรุ่น 2.31: ค้ำระหว่างแขน · คานขวางหน้า · คานกลางโครงบน · แผ่นประกบ"""
    tw = s["tow"]
    xc, lap = float(tw["coupling_x"]), tw.get("lap_x")
    for k in ("cross_front", "center", "brace_sec"):
        if tw.get(k) in (None, ""):
            tw.pop(k, None)
    for k in ("brace_x", "clamp_x", "brace_secs", "clamp_spare"):
        if not tw.get(k):
            tw.pop(k, None)
    if "clamp_spare" in tw:
        # แผ่นประกบที่อ่านเจอในแบบแต่ไม่ติดกับชิ้นของโครงคันลาก (รุ่น 2.32): ไม่อยู่ในโมเดล — ผู้ช่วยใช้เสนอ "ยืดคันลากให้ถึงแผ่นชุดนี้"
        try:
            tw["clamp_spare"] = sorted({float(v) for v in tw["clamp_spare"]} - {float(v) for v in (tw.get("clamp_x") or [])})
        except (TypeError, ValueError):
            tw["clamp_spare"] = []
        if not tw["clamp_spare"]:
            tw.pop("clamp_spare")
    end = float(lap) if lap is not None else xa                     # ปลายช่วงแขนเฉียง
    for key, label, lo, hi, hint in (
            ("brace_x", "ตำแหน่งค้ำระหว่างแขนคันลาก", xc + 10.0, end - 10.0, "ต้องอยู่ระหว่างหัวลากกับปลายช่วงแขนเฉียง"),
            ("clamp_x", "ตำแหน่งแผ่นประกบคันลาก", max(float(lap or 0.0), 0.0), float(s["L"]), "ต้องอยู่ในช่วงที่แขนคันลากแนบใต้คานยาว")):
        if key not in tw:
            continue
        try:
            xs = sorted({float(v) for v in tw[key]})
        except (TypeError, ValueError):
            raise ValueError(f"{label}ต้องเป็นตัวเลข (มม. จากหน้าตู้)") from None
        bad = [v for v in xs if v < lo - 0.5 or v > hi + 0.5]
        if bad:
            raise ValueError(f"{label} {', '.join(f'{v:,.0f}' for v in bad)} มม. {hint} ({lo:,.0f} ถึง {hi:,.0f} มม. จากหน้าตู้)")
        if key == "brace_x" and len(xs) != len(tw[key]):
            tw.pop("brace_secs", None)
        elif key == "brace_x" and "brace_secs" in tw:
            order = sorted(range(len(tw[key])), key=lambda k: float(tw[key][k]))
            tw["brace_secs"] = [tw["brace_secs"][k] for k in order] if len(tw["brace_secs"]) == len(order) else None
            if not tw["brace_secs"]:
                tw.pop("brace_secs")
        tw[key] = xs
    if "brace_x" in tw:
        tw.setdefault("brace_sec", tw["drawbar"])
    else:
        tw.pop("brace_secs", None)
    if "clamp_x" in tw and lap is not None and min(tw["clamp_x"]) < max(float(lap), 0.0) + 50.0:
        raise ValueError(f"แผ่นประกบคันลากต้องอยู่หลังจุดที่แขนเริ่มแนบใต้คานยาวอย่างน้อย 50 มม. (ตั้งแต่ {max(float(lap), 0.0) + 50:,.0f} มม. จากหน้าตู้)")
    if "clamp_x" in tw and lap is None:
        raise ValueError("ตำแหน่งแผ่นประกบคันลากใช้ได้เมื่อกรอก \"แขนคันลากเริ่มแนบใต้คานยาวที่\" — กรอกจุดเริ่มแนบ หรือลบตำแหน่งแผ่นประกบ")
    if "center" in tw:
        if not tw.get("tongue") or xa <= 1:
            raise ValueError("คานกลางโครงบนรับคันลากใช้ได้เมื่อมีคานกลางคันลากสอดใต้ตู้ — ติ๊ก \"มีคานกลางคันลาก\" หรือลบช่องนี้")
        if not bool((s.get("rails") or {}).get("stacked", True)):
            raise ValueError("คานกลางโครงบนรับคันลากใช้ได้เมื่อคานยาววางใต้คานขวาง — ลบช่องนี้")


def _num(s: dict, path: str, label: str, lo=None, hi=None, lo_open=False, hi_open=False,
         unit="มม.", hint="", need=False) -> float | None:
    """อ่านตัวเลขตามพาธ (เช่น 'lift.cyl_angle') แล้วตรวจช่วง — ผิดแล้วบอกเป็นภาษาไทยว่าช่องไหน กรอกไว้เท่าไร ต้องเป็นเท่าไร
    คืนค่า (float) หรือ None ถ้าไม่ได้กรอกและไม่บังคับ · ไม่เขียนค่ากลับ"""
    v = _get(s, path)
    if v is None or v == "":
        if need:
            raise ValueError(f"ยังไม่ได้กรอก{label}")
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{label}ต้องเป็นตัวเลข (กรอกไว้ '{v}')") from None
    if not math.isfinite(x):
        raise ValueError(f"{label}ต้องเป็นตัวเลข (กรอกไว้ '{v}')")
    u = f" {unit}" if unit else ""
    bad_lo = lo is not None and (x <= lo if lo_open else x < lo)
    bad_hi = hi is not None and (x >= hi if hi_open else x > hi)
    if bad_lo or bad_hi:
        # ค่าเล็กมาก (ตัวคูณ 0.00001) เขียนเป็นทศนิยม ไม่ใช่ 1e-05
        g = lambda v: (f"{v:,.0f}" if abs(v) >= 1e4 and float(v).is_integer() else f"{v:,.4g}") if v == 0 or abs(v) >= 1e-3 \
            else np.format_float_positional(v, precision=4, fractional=False, trim="-")
        if lo is not None and hi is not None:
            want = f"อยู่ในช่วง {g(lo)}–{g(hi)}{u}"
        elif lo is not None:
            want = f"{'มากกว่า' if lo_open else 'ไม่น้อยกว่า'} {g(lo)}{u}"
        else:
            want = f"{'น้อยกว่า' if hi_open else 'ไม่เกิน'} {g(hi)}{u}"
        sp = " " if label.endswith(")") else ""
        raise ValueError(f"{label}{sp}ต้อง{want} (กรอกไว้ {g(x)}{u})" + (f" — {hint}" if hint else ""))
    return x


MAT_GROUPS = (("floor", "แผ่นพื้น"), ("cross", "คานขวาง"), ("rails", "คานยาว"), ("edge", "คานขอบพื้น"),
              ("spine", "คานกลาง"), ("inner", "คานยาวคู่ใน"), ("lower", "คานขวางล่าง"), ("sides", "ฝาข้าง"),
              ("front", "หน้าโปร"), ("tow", "คันลาก"), ("box", "ผนังตู้"))


def normalize(spec: dict) -> dict:
    """เติมค่าที่ไม่ได้กรอกด้วยค่าตั้งต้นของชนิดงาน และตรวจค่าที่เป็นไปไม่ได้ (ข้อความบอกช่องที่ต้องแก้)

    ไม่แปลงแบบเก่า: ค่าแบบที่ไม่มี "v" ถือเป็นแบบของรุ่นนี้ — แบบที่อ่านจากทะเบียนแปลงแล้วที่ repo (specver.migrate_saved)
    """
    kind = (spec or {}).get("kind", "dump")
    base = defaults(kind)
    spec = _off_apply(spec or {}, base)
    s = _merge(base, spec)
    s.setdefault("v", SPEC_VERSION)
    for k, lab in (("L", "ความยาวพื้น"), ("W", "ความกว้างพื้น"), ("mesh", "ขนาด Mesh"),
                   ("payload_kg", "น้ำหนักบรรทุกพิกัด"), ("df", "ตัวคูณแรงกระแทก")):
        s[k] = _num(s, k, lab, unit="", need=True)
    if not (500 <= s["L"] <= 14000 and 500 <= s["W"] <= 3000):
        raise ValueError("ขนาดพื้นต้องอยู่ในช่วง ยาว 500–14,000 มม. กว้าง 500–3,000 มม.")
    if not (0.8 <= (_num(s, "floor.t", "ความหนาแผ่นพื้น", need=True)) <= 25):
        raise ValueError("ความหนาแผ่นพื้นต้องอยู่ในช่วง 0.8–25 มม.")
    inp = (s.get("floor") or {}).get("inplane")
    if inp not in (None, "", "held", "free"):
        raise ValueError("ขอบแผ่นพื้น (ผลวัดจริง) ต้องเป็น held (ยึดแน่น) หรือ free (เลื่อนเข้าได้) หรือเว้นว่าง")
    if inp == "":
        s["floor"]["inplane"] = None
    s["floor"]["weld"] = _weld(s)
    if s["payload_kg"] < 0 or s["df"] < 1:
        raise ValueError("น้ำหนักบรรทุกต้องไม่ติดลบ และตัวคูณแรงกระแทกต้องไม่น้อยกว่า 1")
    if not 1 <= s["mesh"] <= 2000:
        raise ValueError(f"ขนาด Mesh ต้องอยู่ในช่วง 20–200 มม. (กรอกไว้ {s['mesh']:g})")
    if not 20.0 <= s["mesh"] <= 200.0:                         # รุ่น 2.70: ปรับเข้าช่วงแล้วต้องบอกผู้ใช้ (เดิมปรับเงียบ ๆ)
        s["mesh_asked"] = s["mesh"]
    elif s.get("mesh_asked") is not None:                      # แบบที่ผ่าน normalize มาแล้วรอบหนึ่ง: คงไว้ถ้ายังเป็นค่าที่ปรับจากที่กรอก
        try:
            if min(max(float(s["mesh_asked"]), 20.0), 200.0) != s["mesh"] or 20.0 <= float(s["mesh_asked"]) <= 200.0:
                s.pop("mesh_asked")
        except (TypeError, ValueError):
            s.pop("mesh_asked")
    s["mesh"] = min(max(s["mesh"], 20.0), 200.0)
    if s["payload_kg"] > 200000 or s["df"] > 20:
        raise ValueError("น้ำหนักบรรทุกต้องไม่เกิน 200,000 กก. และตัวคูณแรงกระแทกต้องไม่เกิน 20 — ตรวจหน่วยของค่าที่กรอก")
    if not isinstance(s.get("limits") or {}, dict):
        raise ValueError("เกณฑ์ (limits) ไม่ถูกรูปแบบ")
    s["limits"] = _merge(LIMITS, {k: v for k, v in (s.get("limits") or {}).items() if v not in (None, "")})   # ว่าง = ใช้ค่าตั้งต้นของเกณฑ์
    if s.get("stage") not in ("new", "built"):                 # สถานะงาน (2.20): ไม่ตอบ = ไม่มีคีย์ โปรแกรมไม่เดาให้
        s.pop("stage", None)
    if kind == "trailer":
        # แรงกดลูกบอล: ไม่กรอก = มาตรฐาน 10 % (ต่ำสุด) และ 15 % (สูงสุด) — ไม่ใช่ปิดการตรวจ
        ru = s["rules"] = dict(s.get("rules") or {})
        for k, d in (("ball_min", BALL_MIN), ("ball_max", BALL_MAX)):
            if ru.get(k) is None or ru.get(k) == "":
                ru[k] = d
        b0 = _num(s, "rules.ball_min", "แรงกดลูกบอลต่ำสุด", lo=0, hi=100, unit="%")
        b1 = _num(s, "rules.ball_max", "แรงกดลูกบอลสูงสุด", lo=0, hi=100, lo_open=True, unit="%")
        if b0 >= b1:
            raise ValueError(f"แรงกดลูกบอลต่ำสุด ({b0:g} %) ต้องน้อยกว่าสูงสุด ({b1:g} %) — มาตรฐาน 10–15 %")
        ru["ball_min"], ru["ball_max"] = b0, b1
        # รุ่น 2.70: เกณฑ์น้ำหนักและท้ายตกต้องเป็นค่าบวก — ค่าติดลบเคยได้ผล "ผ่าน" และค่า 0 เคยปิดการตรวจเงียบ ๆ
        for k, lab in (("gross_max", "น้ำหนักรวมสูงสุดของหางลาก"), ("tare_max", "น้ำหนักหางเปล่าสูงสุด")):
            if ru.get(k) in (None, "", 0, 0.0):
                ru.pop(k, None)                              # ไม่กรอก = ไม่มีแถวเกณฑ์นี้ (ตามเดิม)
            else:
                ru[k] = _num(s, f"rules.{k}", lab, lo=0, lo_open=True, hi=100000, unit="กก.")
        if ru.get("tail_drop") in (None, ""):
            ru["tail_drop"] = 20.0
        ru["tail_drop"] = _num(s, "rules.tail_drop", "เกณฑ์ท้ายตกสูงสุด", lo=0, lo_open=True, hi=500, unit="มม.",
                               hint="เว้นว่าง = 20 มม.")
    L, W = s["L"], s["W"]
    s["limits"]["sf"] = _num(s, "limits.sf", "ค่าความปลอดภัยที่ต้องการ", lo=1.0, hi=20, unit="", need=True)
    for k, lab in (("floor_ratio", "เกณฑ์ระยะยุบแผ่นพื้น (ช่วง/…)"), ("beam_ratio", "เกณฑ์ระยะยุบคาน (ช่วง/…)"),
                   ("cantilever_ratio", "เกณฑ์ระยะยุบปลายยื่น (ระยะยื่น/…)")):
        s["limits"][k] = _num(s, f"limits.{k}", lab, lo=0, lo_open=True, hi=100000, unit="", need=True)
    # รุ่น 2.70: ข้อมูลรถที่ใช้คิดน้ำหนักลงเพลา — ค่าที่เป็นไปไม่ได้ (ฐานล้อ 0 · กรอกเป็นเมตร · น้ำหนักติดลบ) เคยผ่านเข้าไปคำนวณ
    if isinstance(s.get("vehicle"), dict):
        for k, lab, lo, hi, u in (("wheelbase", "ระยะฐานล้อของรถ", 1000, 8000, "มม."), ("kerb_front", "น้ำหนักรถเปล่าลงเพลาหน้า", 0, 50000, "กก."),
                                  ("kerb_rear", "น้ำหนักรถเปล่าลงเพลาหลัง", 0, 50000, "กก."), ("body_x0", "ระยะหน้ากระบะถึงเพลาหน้า", -2000, 10000, "มม."),
                                  ("crew_kg", "น้ำหนักคนนั่ง", 0, 2000, "กก."), ("kit_kg", "น้ำหนักอุปกรณ์บนรถ", 0, 20000, "กก.")):
            v_ = _num(s, f"vehicle.{k}", lab, lo=lo, hi=hi, unit=u)
            if v_ is not None:
                s["vehicle"][k] = v_
        for k, lab in (("gvm", "น้ำหนักรวมสูงสุดของรถ (GVM)"), ("gawr_f", "พิกัดเพลาหน้า"), ("gawr_r", "พิกัดเพลาหลัง"), ("gcm", "น้ำหนักรวมรถพ่วง (GCM)")):
            if s["vehicle"].get(k) in ("", 0, 0.0):
                s["vehicle"][k] = None                       # ไม่กรอก = ไม่มีแถวเกณฑ์นี้
            v_ = _num(s, f"vehicle.{k}", lab, lo=0, lo_open=True, hi=200000, unit="กก.")
            if v_ is not None:
                s["vehicle"][k] = v_
    _num(s, "extra_kg", "น้ำหนักส่วนที่ไม่ได้อยู่ในโมเดล", lo=0, unit="กก.")
    _num(s, "unsprung_kg", "น้ำหนักล้อ เพลา แหนบ", lo=0, unit="กก.")
    _extra_check(s)
    _num(s, "extra_x", "ศูนย์ถ่วงน้ำหนักส่วนที่ไม่อยู่ในโมเดล (จากใบชั่ง)", lo=0, hi=L,
         hint="วัดจากหน้าพื้น — ได้จากการปรับเทียบกับใบชั่ง")
    _asbuilt_check(s)
    if s.get("calib") is not None and not isinstance(s.get("calib"), dict):
        s["calib"] = {}
    if kind == "dump":
        _num(s, "df_lift", "ตัวคูณแรงตอนเริ่มยก", lo=1, unit="")
    # วัสดุ: ชื่อที่ไม่มีในตาราง (พิมพ์ผิด เช่น SS-400) ต้องบอกว่าช่องไหน ไม่ใช่ "ค่าที่กรอกไม่ครบ: 'SS-400'"
    known = set(MATERIALS) | set(s.get("materials") or {})
    for g, lab in MAT_GROUPS:
        m = (s.get(g) or {}).get("mat") if isinstance(s.get(g), dict) else None
        if m is not None and m not in known:
            raise ValueError(f"ไม่รู้จักวัสดุ '{m}' ของ{lab} — เลือกจากรายการวัสดุในฟอร์ม")
    # คานขวาง: ระยะห่างต้องเป็นบวก (0 หารด้วยศูนย์ · ติดลบได้คานขวางสองตัวโดยไม่มีใครรู้)
    if not (s.get("cross") or {}).get("x"):
        _num(s, "cross.pitch", "ระยะห่างคานขวาง", lo=20, hi=14000, need=True)
        _num(s, "cross.first", "ระยะคานขวางตัวแรกจากหน้า", lo=0, hi=L / 2, hi_open=True)
    rl = s.get("rails") or {}
    _num(s, "rails.spacing", "ระยะห่างคานยาว", lo=0, hi=W, lo_open=True, need=True,
         hint=f"วัดกึ่งกลางถึงกึ่งกลาง ไม่เกินความกว้างพื้น {W:,.0f} มม.")
    # ช่วงคานยาวตรวจหลังรายการตำแหน่ง (ย่อพื้นแล้ว ต้องบอกรายการตำแหน่งที่เกินพื้นก่อน)
    rx0 = _num(s, "rails.x0", "จุดเริ่มคานยาว")
    rx1 = _num(s, "rails.x1", "จุดสิ้นสุดคานยาว")
    for k_, v_ in (("x0", rx0), ("x1", rx1)):               # รุ่น 2.71: เว้นว่าง (ไม่กรอก หรือข้อความเปล่า) = คานยาวตลอดความยาวพื้น
        if v_ is None and isinstance(s.get("rails"), dict):
            s["rails"].pop(k_, None)
    rx0 = 0.0 if rx0 is None else rx0
    rx1 = L if rx1 is None else rx1
    ry = rail_y(s)
    on_rail = f"ต้องอยู่บนช่วงคานยาว {rx0:,.0f}–{rx1:,.0f} มม."
    inner = s.get("inner")
    if inner and inner.get("sec") and not (0 < float(inner.get("spacing") or 0) < s["W"]):
        raise ValueError("ระยะห่างคานยาวคู่ในต้องมากกว่า 0 และน้อยกว่าความกว้างพื้น")
    # ตำแหน่งที่กรอกเป็นรายการต้องอยู่บนพื้น — ย่อพื้นแล้วลืมแก้รายการจะได้โมเดลที่ไม่มีจริงโดยไม่มีใครรู้
    for key, label in (("cross", "ตำแหน่งคานขวาง"), ("mounts", "ตำแหน่งจุดยึด"), ("lower", "ตำแหน่งคานขวางล่าง")):
        xs = (s.get(key) or {}).get("x")
        if not xs:
            continue
        try:
            xs = [float(v) for v in xs]
        except (TypeError, ValueError):
            raise ValueError(f"{label}ต้องเป็นตัวเลข (มม. จากหน้ากระบะ)") from None
        bad = [v for v in xs if v < -0.5 or v > s["L"] + 0.5]
        if bad:
            raise ValueError(f"{label} {bad[0]:,.0f} มม. อยู่นอกพื้นยาว {s['L']:,.0f} มม. — แก้รายการตำแหน่งให้อยู่ในช่วง 0–{s['L']:,.0f}"
                             + (" หรือลบให้ว่างเพื่อใช้ระยะห่างเท่ากัน" if key == "cross" else ""))
        if key == "mounts" and kind in ("flat", "dump"):
            off = [v for v in xs if v < rx0 - 0.5 or v > rx1 + 0.5]
            if off:
                raise ValueError(f"{'ฐานรอง' if kind == 'dump' else 'จุดยึด'} x={off[0]:,.0f} มม. {on_rail}")
    _num(s, "rails.x0", "จุดเริ่มคานยาว", lo=0, hi=L)
    _num(s, "rails.x1", "จุดสิ้นสุดคานยาว", lo=0, hi=L)
    if rx1 - rx0 < 1:
        raise ValueError(f"คานยาวต้องเริ่มก่อนจุดสิ้นสุด (กรอกไว้ {rx0:,.0f}–{rx1:,.0f} มม.)")
    _mount_check(s, kind)
    advanced.clean(s)                             # รุ่น 2.67: ช่องของหัวข้อวิเคราะห์เชิงลึก (ไม่บังคับ)
    _frame_check(s, rx0, rx1)
    # ฝา: ความสูงติดลบเคยทำให้ฝาหายไปเงียบ ๆ
    for g, lab in (("sides", "ฝาข้าง"), ("front", "หน้าโปร"), ("tail", "ฝาท้าย")):
        if not isinstance(s.get(g), dict):
            continue
        h = _num(s, f"{g}.h", f"ความสูง{lab}", lo=0, hi=4000, hint="ใส่ 0 ถ้าไม่มี")
        if h and h > 0:
            _num(s, f"{g}.t", f"ความหนา{lab}", lo=0.5, hi=25, need=True)
        _num(s, f"{g}.kg", f"น้ำหนัก{lab}", lo=0, unit="กก.")
    if isinstance(s.get("sides"), dict):
        _num(s, "sides.post_pitch", "ระยะห่างเสาฝาข้าง", lo=0, hint="ใส่ 0 ถ้าไม่มีเสา")
    _box_check(s)
    pt = s.get("point")
    if isinstance(pt, dict):
        kg = _num(s, "point.kg", "น้ำหนักของหนักชิ้นเดียว", lo=0, unit="กก.", hint="ใส่ 0 ถ้าไม่ตรวจ")
        if kg and kg > 0:
            _num(s, "point.a", "ความยาวฐานของหนักชิ้นเดียว", lo=0, lo_open=True)
            _num(s, "point.b", "ความกว้างฐานของหนักชิ้นเดียว", lo=0, lo_open=True)
            _num(s, "point.x", "ตำแหน่งของหนักชิ้นเดียว (จากหน้า)", lo=0, hi=L)
            _num(s, "point.y", "ตำแหน่งของหนักชิ้นเดียว (จากกึ่งกลาง)", lo=-W / 2, hi=W / 2)
    if kind == "dump" and isinstance(s.get("lift"), dict):
        hx = _num(s, "lift.hinge_x", "ตำแหน่งบานพับท้าย", lo=rx0, hi=rx1, need=True, hint=on_rail)
        cx = _num(s, "lift.cyl_x", "ตำแหน่งหัวกระบอก", lo=rx0, hi=rx1, need=True, hint=on_rail)
        if cx >= hx:
            raise ValueError(f"หัวกระบอก (x={cx:,.0f}) ต้องอยู่หน้าบานพับท้าย (x={hx:,.0f} มม.)")
        _num(s, "lift.cyl_angle", "มุมกระบอกตอนเริ่มยก", lo=5, hi=85, unit="°", need=True,
             hint="วัดจากแนวนอน ตอนกระบะยังนั่งบนเฟรม")
        _num(s, "lift.cyl_cap_kg", "แรงยกของกระบอก", lo=0, unit="กก.")
        _num(s, "lift.rated_kg", "พิกัดน้ำหนักบรรทุกของชุดยก", lo=0, unit="กก.")
        if s["lift"].get("type") in (None, ""):
            s["lift"]["type"] = "cyl"
        if s["lift"]["type"] not in LIFT_TYPE:
            raise ValueError(f"ชนิดชุดยก '{s['lift']['type']}' ไม่รู้จัก — ใช้ " + " · ".join(f"{k} = {v}" for k, v in LIFT_TYPE.items()))
        _num(s, "lift.bore", "ขนาดลูกสูบกระบอก (เส้นผ่านศูนย์กลางใน)", lo=0, lo_open=True)
        _num(s, "lift.pressure", "ความดันใช้งานของชุดไฮดรอลิก", lo=0, lo_open=True, unit="บาร์")
        _num(s, "lift.cyl_n", "จำนวนกระบอก", lo=1, hi=4, unit="ตัว")
        # รุ่น 2.41: ความยาวกระบอก (ระยะสลักถึงสลัก) หดสุด/ยืดสุด และมุมที่ตัวหยุดจำกัดไว้ — ใช้หามุมยกสุดของชุดยกแบบกรรไกร
        c0 = _num(s, "lift.cyl_min", "ความยาวกระบอกหดสุด (สลักถึงสลัก)", lo=0, lo_open=True, unit="มม.")
        c1 = _num(s, "lift.cyl_max", "ความยาวกระบอกยืดสุด (สลักถึงสลัก)", lo=0, lo_open=True, unit="มม.")
        if c0 is not None and c1 is not None and c1 <= c0:
            raise ValueError(f"ความยาวกระบอกยืดสุด ({c1:g} มม.) ต้องมากกว่าความยาวหดสุด ({c0:g} มม.) — ดูค่า Min/Max ในแบบของกระบอก")
        _num(s, "lift.tilt_stop", "มุมยกที่ตัวหยุดจำกัดไว้", lo=1, hi=89, unit="°")
        # รุ่น 2.48: ข้อมูลกระบอกของคันนี้ — ระยะชัก (กรอกแทนความยาวหดสุดหรือยืดสุดตัวใดตัวหนึ่งได้) Ø ก้าน มุมยกที่ต้องการ อัตราไหลของปั๊ม
        ck = _num(s, "lift.cyl_stroke", "ระยะชักของกระบอก (Stroke)", lo=0, lo_open=True, unit="มม.")
        if ck is not None:
            if c0 is not None and c1 is not None:
                if abs(c1 - c0 - ck) > 1.0:
                    raise ValueError(f"ข้อมูลกระบอกไม่ตรงกัน: ยืดสุด {c1:g} − หดสุด {c0:g} = {c1 - c0:g} มม. แต่ระยะชักที่กรอก {ck:g} มม. "
                                     "— แก้ให้ตรงกับแบบของกระบอก หรือเว้นช่องใดช่องหนึ่งว่างให้โปรแกรมคิดให้")
            elif c0 is not None:
                c1 = s["lift"]["cyl_max"] = c0 + ck
            elif c1 is not None:
                if c1 - ck <= 0:
                    raise ValueError(f"ระยะชัก ({ck:g} มม.) ต้องน้อยกว่าความยาวกระบอกยืดสุด ({c1:g} มม.)")
                c0 = s["lift"]["cyl_min"] = c1 - ck
        rd_ = _num(s, "lift.cyl_rod", "Ø ก้านกระบอก", lo=0, lo_open=True, unit="มม.")
        if rd_ is not None and s["lift"].get("bore") not in (None, "") and rd_ >= float(s["lift"]["bore"]):
            raise ValueError(f"Ø ก้านกระบอก ({rd_:g} มม.) ต้องเล็กกว่าขนาดลูกสูบ ({float(s['lift']['bore']):g} มม.)")
        _num(s, "lift.tilt_want", "มุมยกที่ต้องการ", lo=1, hi=89, unit="°")
        _num(s, "lift.load_cg_h", "ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้นกระบะ", lo=0, hi=3000, unit="มม.")   # รุ่น 2.59
        # รุ่น 2.64: เทบนพื้นเอียงข้าง · ของเยื้องข้าง · เฟรมล่างตอนยก (ไม่บังคับ — เป็นข้อมูลและคำเตือน)
        _num(s, "lift.side_slope", "มุมเอียงข้างของพื้นที่จะตรวจตอนเท", lo=0, hi=20, unit="°")
        _num(s, "lift.load_off_y", "ระยะที่ของบรรทุกเยื้องจากแนวกลางกระบะ", lo=0, hi=float(s["W"]) / 2, unit="มม.")
        _num(s, "lift.hinge_span", "ระยะห่างของบานพับท้ายคู่นอก", lo=100, hi=float(s["W"]) + 400, unit="มม.")
        _num(s, "lift.sub_top_d", "หลังคานยาวของเฟรมล่าง ต่ำกว่าท้องพื้น", lo=0, hi=1500, unit="มม.")
        _sub_frame_check(s)
        if isinstance(s.get("vehicle"), dict):             # รุ่น 2.59: ข้อมูลรถสำหรับเสถียรภาพตอนเท (ไม่บังคับ)
            _num(s, "vehicle.track", "ระยะกึ่งกลางล้อซ้าย–ขวา", lo=800, hi=2600, unit="มม.")
            _num(s, "vehicle.floor_h", "ความสูงท้องพื้นกระบะจากพื้นดิน", lo=300, hi=2000, unit="มม.")
            _num(s, "vehicle.cg_h", "ความสูงจุดศูนย์ถ่วงของรถเปล่าจากพื้นดิน", lo=200, hi=2500, unit="มม.")
        _num(s, "lift.pump_lpm", "อัตราไหลของปั๊มไฮดรอลิก", lo=0, lo_open=True, unit="ลิตร/นาที")
        cn_ = s["lift"].get("cyl_name")                # รุ่น 2.57: ชื่อ/รุ่นของกระบอก (ข้อความ ไม่ใช้คำนวณ)
        if cn_ is None or str(cn_).strip() == "":
            s["lift"].pop("cyl_name", None)
        else:
            s["lift"]["cyl_name"] = str(cn_).strip()[:80]
        _hoist_kit_apply(s)                          # รุ่น 2.57: ชุดยกจากคลัง → คิดสลักหัวเข่าและปลายก้านจากตำแหน่งติดตั้ง
        mc = s["lift"].get("mech")
        if mc is not None:
            if not isinstance(mc, dict):
                raise ValueError("กลไกชุดยกต้องเป็นชุดค่าตำแหน่งสลัก (top_d · hinge_d · base_x · base_d · knee_x · knee_d · rod_x · rod_d)")
            if all(mc.get(k) in (None, "") for k, _ in MECH_KEYS):
                s["lift"].pop("mech")                # ไม่ได้กรอกสักช่อง = ไม่คิดกลไก
            elif s["lift"]["type"] == "scissor":
                for k, nm in MECH_KEYS:
                    _num(s, f"lift.mech.{k}", "กลไกชุดยก — " + nm, lo=(-300 if k.endswith("_d") else -500),
                         hi=(1500 if k.endswith("_d") else L + 500), need=True,
                         hint="กรอกตำแหน่งสลักให้ครบทุกจุด หรือเว้นว่างทั้งหมดถ้าไม่ต้องการคิดแรงในชุดยก")
                hoist_unit(s["lift"])                # ตำแหน่งที่คำนวณไม่ได้/ยกไม่ขึ้น = แจ้งผิดพลาดตั้งแต่ตรวจค่าแบบ
        _hoist_parts_check(s)                        # รุ่น 2.46: ขนาดชิ้นส่วนของชุดยก (ไม่บังคับ)
        lim_y = ry if s["lift"].get("cyl_sec") else W / 2
        try:
            cys = [float(v) for v in s["lift"].get("cyl_y", [0])]
        except (TypeError, ValueError):
            raise ValueError("ตำแหน่งกระบอกตามขวางต้องเป็นตัวเลข (มม. จากกึ่งกลาง)") from None
        for y in cys:
            if abs(y) > lim_y + 0.5:
                raise ValueError(f"ตำแหน่งกระบอกตามขวาง {y:,.0f} มม. ต้องอยู่ระหว่างคานยาว (±{lim_y:,.0f} มม.)")
    if kind == "dump" and isinstance(s.get("bulk"), dict) and isinstance(s.get("sides"), dict):
        _num(s, "bulk.rho", "ความหนาแน่นวัสดุที่บรรทุก", lo=0, lo_open=True, unit="กก./ลบ.ม.")
        _num(s, "bulk.k", "สัมประสิทธิ์แรงดันด้านข้าง", lo=0, hi=1, unit="")
    if kind == "trailer" and isinstance(s.get("tow"), dict):
        _num(s, "tow.coupling_x", "ตำแหน่งหัวลาก", hi=0, hi_open=True, need=True,
             hint="หัวลากอยู่หน้าตู้ จึงเป็นค่าติดลบ (มม. จากหน้าตู้)")
        ax = _num(s, "tow.axle_x", "ศูนย์ชุดเพลา", lo=rx0, hi=rx1, need=True, hint=on_rail)
        dx = _num(s, "tow.hanger_dx", "ระยะหูแหนบจากศูนย์เพลา", lo=0) or 0.0
        if ax - dx < rx0 - 0.5 or ax + dx > rx1 + 0.5:
            raise ValueError(f"หูแหนบที่ {ax - dx:,.0f} และ {ax + dx:,.0f} มม. {on_rail} — ลดระยะหูแหนบหรือย้ายศูนย์เพลา")
        xa_ = _num(s, "tow.attach_x", "จุดยึดปลายคันลาก", lo=0, hi=L)
        if s["tow"].get("lap_x") in (None, ""):
            s["tow"].pop("lap_x", None)
        else:
            # แขนคันลากหักมุมเข้าแนบใต้คานยาวที่ lap_x แล้ววิ่งแนบถึงจุดยึดปลาย (รุ่น 2.30) — ไม่กรอก = แขนตรงจากหัวลากถึงจุดยึดปลาย
            _num(s, "tow.lap_x", "จุดที่แขนคันลากเริ่มแนบใต้คานยาว", lo=float(s["tow"]["coupling_x"]), lo_open=True,
                 hi=xa_ or 0.0, hi_open=True, hint="ต้องอยู่หลังหัวลากและหน้าจุดยึดปลายคันลาก (มม. จากหน้าตู้)")
        _tow_extras(s, float(xa_ or 0.0))
    pal = s.get("pallets")
    if pal:
        # ดั้มพ์ (2.37): รายการเดียวกันคือ "ของหนักกดเป็นจุดตามตำแหน่งที่กำหนด" (เครื่องจักร ก้อนหิน ถังเหล็ก ฯลฯ)
        if not isinstance(pal, list) or not all(isinstance(p, dict) for p in pal):
            raise ValueError(("รายการของหนักตามตำแหน่ง" if kind == "dump" else "รายการพาเลท")
                             + "ต้องเป็นรายการ กก. · ศูนย์ห่างจากหน้า · ยาว · กว้าง")
        for i, p in enumerate(pal):
            tag = f"ของหนักชิ้นที่ {i + 1}: " if kind == "dump" else f"พาเลทใบที่ {i + 1}: "
            kg = _num(p, "kg", tag + "น้ำหนัก", lo=0, unit="กก.", need=True)
            x = _num(p, "x", tag + "ศูนย์ห่างจากหน้า", need=True)
            a = _num(p, "a", tag + "ความยาว", lo=0, lo_open=True, need=True)
            b = _num(p, "b", tag + "ความกว้าง", lo=0, lo_open=True, need=True)
            y = _num(p, "y", tag + "ตำแหน่งตามขวาง") or 0.0
            if x - a / 2 < -0.5 or x + a / 2 > L + 0.5 or abs(y) + b / 2 > W / 2 + 0.5:
                raise ValueError(f"{tag}วางเกินพื้น (ช่วง x {x - a / 2:,.0f}–{x + a / 2:,.0f} มม. บนพื้นยาว {L:,.0f} กว้าง {W:,.0f} มม.)"
                                 f" — น้ำหนัก {kg:,.0f} กก. ส่วนที่เกินพื้นจะไม่ลงโครง "
                                 + ("ย้ายให้อยู่บนพื้นทั้งชิ้น" if kind == "dump" else "ย้ายพาเลทให้อยู่บนพื้นทั้งใบ"))
    # ส่วนของค่าตั้งต้นที่ผู้ใช้ตัดออก (เช่น ไม่มีหน้าโปร ไม่มีคานรับหัวกระบอก): จดไว้ในแบบ เพื่อให้ตรวจค่าแบบซ้ำ
    # (วิเคราะห์รอบถัดไป ผู้ช่วย ลายเซ็นแบบ) แล้วส่วนนั้นไม่กลับมาเป็นค่าตั้งต้นเอง (รุ่น 2.36)
    gone = _off_list(base, s)
    if gone:
        s["off"] = gone
    else:
        s.pop("off", None)
    return s


def cross_more(s: dict) -> list:
    """คานขวางเพิ่มเฉพาะตัว [{x, sec, span, mat?}] (cross.more)"""
    return [it for it in ((s.get("cross") or {}).get("more") or []) if isinstance(it, dict)]


def floor_ribs(s: dict) -> list:
    """กระดูกพื้นตามยาว [{sec, y, x0, x1, mat?}] (ribs) — y = 0 แนวเดียวกลางพื้น · y > 0 คู่ซ้าย-ขวา"""
    return [it for it in (s.get("ribs") or []) if isinstance(it, dict)]


def _frame_check(s: dict, rx0: float, rx1: float) -> None:
    """ตรวจคานขวางเพิ่มเฉพาะตัว กระดูกพื้นตามยาว และช่วงที่เฟรมล่างรองรับ (รุ่น 2.36)"""
    L, W = float(s["L"]), float(s["W"])
    ry = rail_y(s)
    stacked = bool((s.get("rails") or {}).get("stacked", True))
    cr = s.get("cross") or {}
    more = cr.get("more")
    if more in (None, "", []):
        cr.pop("more", None)
    elif not isinstance(more, list):
        raise ValueError("รายการคานขวางเพิ่มเฉพาะตัวต้องเป็นรายการ ตำแหน่ง · หน้าตัด · ช่วง")
    else:
        main = "in" if cr.get("between_rails") else "full"
        main_x = _cross_positions(s)
        seen: list = []
        for i, it in enumerate(more):
            tag = f"คานขวางเพิ่มตัวที่ {i + 1}: "
            if not isinstance(it, dict):
                raise ValueError(tag + "ต้องมีตำแหน่ง หน้าตัด และช่วง")
            x = _num(it, "x", tag + "ตำแหน่ง", lo=0, hi=L, need=True)
            it["span"] = it.get("span") or "full"
            if it["span"] not in CROSS_SPAN:
                raise ValueError(f"{tag}ช่วง '{it['span']}' ไม่รู้จัก — ใช้ " + " · ".join(f"{k} = {v}" for k, v in CROSS_SPAN.items()))
            if not it.get("sec"):
                raise ValueError(tag + "ยังไม่ได้ใส่หน้าตัด")
            sx.parse(it["sec"])
            if it.get("mat") is not None and it["mat"] not in set(MATERIALS) | set(s.get("materials") or {}):
                raise ValueError(f"{tag}ไม่รู้จักวัสดุ '{it['mat']}'")
            if it["span"] != "full" and ry >= W / 2 - 1.0:
                raise ValueError(tag + "คานยาวอยู่ที่ขอบพื้น จึงไม่มีช่วงนอกคานยาว — ใช้ช่วงเต็มความกว้าง (full)")
            clash = lambda a, b: not ({a, b} == {"in", "out"})
            if any(abs(x - v) < 1.0 for v in main_x) and clash(main, it["span"]):
                raise ValueError(f"{tag}ที่ {x:,.0f} มม. ซ้ำกับคานขวางชุดหลักในช่วงเดียวกัน — ย้ายตำแหน่งหรือลบตัวใดตัวหนึ่ง")
            if any(abs(x - v) < 1.0 and clash(sp, it["span"]) for v, sp in seen):
                raise ValueError(f"{tag}ที่ {x:,.0f} มม. ซ้ำกับคานขวางเพิ่มอีกตัวในช่วงเดียวกัน")
            seen.append((x, it["span"]))
    rb = s.get("ribs")
    if rb in (None, "", []):
        s.pop("ribs", None)
    elif not isinstance(rb, list):
        raise ValueError("รายการกระดูกพื้นตามยาวต้องเป็นรายการ หน้าตัด · ระยะจากกึ่งกลาง · ช่วง x")
    else:
        yi = float((s.get("inner") or {}).get("spacing") or 0) / 2 if (s.get("inner") or {}).get("sec") else None
        used: list = []
        for i, it in enumerate(rb):
            tag = f"กระดูกพื้นตามยาวแนวที่ {i + 1}: "
            if not isinstance(it, dict):
                raise ValueError(tag + "ต้องมีหน้าตัด ระยะจากกึ่งกลาง และช่วง x")
            y = _num(it, "y", tag + "ระยะจากกึ่งกลางพื้น", lo=0, hi=W / 2, need=True)
            x0 = _num(it, "x0", tag + "จุดเริ่ม", lo=0, hi=L)
            x1 = _num(it, "x1", tag + "จุดสิ้นสุด", lo=0, hi=L)
            it["x0"], it["x1"] = (0.0 if x0 is None else x0), (L if x1 is None else x1)
            if it["x1"] - it["x0"] < 1:
                raise ValueError(f"{tag}จุดเริ่มต้องอยู่ก่อนจุดสิ้นสุด (กรอกไว้ {it['x0']:,.0f}–{it['x1']:,.0f} มม.)")
            if not it.get("sec"):
                raise ValueError(tag + "ยังไม่ได้ใส่หน้าตัด")
            sx.parse(it["sec"])
            if it.get("mat") is not None and it["mat"] not in set(MATERIALS) | set(s.get("materials") or {}):
                raise ValueError(f"{tag}ไม่รู้จักวัสดุ '{it['mat']}'")
            same = ("คานยาว" if abs(y - ry) < 1.0 and not stacked else "คานกลาง" if y < 1.0 and (s.get("spine") or {}).get("sec")
                    else "คานยาวคู่ใน" if yi is not None and abs(y - yi) < 1.0 else "ขอบพื้น" if y > W / 2 - 1.0 else "")
            if same:
                raise ValueError(f"{tag}อยู่แนวเดียวกับ{same} (ห่างกึ่งกลาง {y:,.0f} มม.) — ย้ายแนวหรือลบออก")
            if any(abs(y - v) < 1.0 and it["x0"] < b - 0.5 and a < it["x1"] - 0.5 for v, a, b in used):
                raise ValueError(f"{tag}ซ้อนกับกระดูกพื้นอีกแนวที่ระยะเดียวกัน")
            used.append((y, it["x0"], it["x1"]))
    sub = s.get("sub")
    if s.get("kind") != "dump" or not isinstance(sub, dict):
        s.pop("sub", None)
    else:
        a = _num(s, "sub.x0", "จุดเริ่มเฟรมล่าง", lo=0, hi=L)
        b = _num(s, "sub.x1", "จุดสิ้นสุดเฟรมล่าง", lo=0, hi=L)
        sub["x0"], sub["x1"] = max(rx0, 0.0 if a is None else a), min(rx1, L if b is None else b)
        if sub["x1"] - sub["x0"] < 1:
            raise ValueError(f"เฟรมล่างต้องรองรับคานยาวอย่างน้อยช่วงหนึ่ง (กรอกไว้ {sub['x0']:,.0f}–{sub['x1']:,.0f} มม. "
                             f"คานยาวอยู่ช่วง {rx0:,.0f}–{rx1:,.0f} มม.)")


def _bay_cells(xs, ys, xsup: list, ysup: list) -> list:
    """ช่องแผ่นพื้นเมื่อโครงพื้นไม่เป็นตารางเต็ม (คานขวางเฉพาะช่วง · กระดูกพื้นตามยาวไม่ตลอดความยาว) — คืน [(a, b, j0, j1)]

    xsup = [(i, [(y0, y1), ...])] แนวรองรับตามขวาง กับช่วง y ที่มีคานจริง · ysup = [(j, x0, x1)] แนวรองรับตามยาว กับช่วง x ที่มีคานจริง
    ช่องหนึ่ง = ระหว่างแนวตามยาวสองแนวที่ติดกัน × ระหว่างคานขวางสองตัวที่ติดกันซึ่งพาดช่วงนั้นจริง (ครอบคลุม ≥ 90 %)
    แนวตามยาวที่ไม่มีคานจริงตลอดช่อง (กระดูกพื้นไม่ถึง) ไม่นับเป็นขอบช่อง — รวมสองช่องเป็นช่องเดียว (ช่องใหญ่ขึ้น = ปลอดภัยไว้ก่อน)
    """
    def cover(segs, lo, hi):
        return sum(max(0.0, min(hi, b) - max(lo, a)) for a, b in segs) / max(hi - lo, 1e-9)
    ymap: dict = {}
    for j, x0, x1 in ysup:
        ymap.setdefault(int(j), []).append((float(x0), float(x1)))
    xmap: dict = {}
    for i, segs in xsup:
        xmap.setdefault(int(i), []).extend(segs)
    js = sorted(ymap)
    cells = []
    for j0, j1 in zip(js, js[1:]):
        sup = sorted(i for i, segs in xmap.items() if cover(segs, ys[j0], ys[j1]) >= 0.9)
        cells += [[a, b, j0, j1] for a, b in zip(sup, sup[1:])]
    merged = True
    while merged:
        merged = False
        for c in cells:
            d = next((d for d in cells if d is not c and d[0] == c[0] and d[1] == c[1] and d[2] == c[3]
                      and cover(ymap[c[3]], xs[c[0]], xs[c[1]]) < 0.9), None)
            if d is not None:
                c[3] = d[3]
                cells.remove(d)
                merged = True
                break
    return [tuple(c) for c in cells if c[1] - c[0] >= 2]


def _box_check(s: dict) -> None:
    """ผนังตู้หางลาก (2.13): เติมค่าที่ไม่ได้กรอก และตรวจค่าที่เป็นไปไม่ได้ — คิดเป็นโครงสร้างเฉพาะหางลาก

    enabled ที่ไม่ได้ระบุ: ตู้จากแบบที่นำเข้าก่อนมีขั้นนี้ (from_file) = ไม่คิด (เหมือนตอนนำเข้า) · ติ๊กในฟอร์ม = คิด"""
    b = s.get("box")
    if b in (None, ""):
        s.pop("box", None)
        return
    if not isinstance(b, dict):
        raise ValueError("ค่าผนังตู้ต้องเป็นรายการ สูง · หนา · เสา · ขอบบน")
    if b.get("enabled") is None:
        b["enabled"] = not b.get("from_file")
    b["enabled"] = bool(b["enabled"])
    for k, v in BOX_DEFAULTS.items():
        if k in ("post", "top"):                       # ว่าง = ไม่มีเสา/ขอบบน (ไม่ใช่ค่าตั้งต้น)
            if k not in b:
                b[k] = v
            elif b[k] in ("", None):
                b[k] = None
        elif b.get(k) in (None, ""):
            b[k] = v
    if s.get("kind") != "trailer" or not b["enabled"]:
        return
    if b["skin_shear"] not in BOX_SHEAR:
        raise ValueError(f"การคิดผนังตู้ '{b['skin_shear']}' ไม่รู้จัก — ใช้ none (คิดเป็นน้ำหนัก) · frame (เสา + ขอบบน) · skin (เสา + ขอบบน + แผ่นผนัง)")
    _num(s, "box.h", "ความสูงผนังตู้ (จากพื้นถึงขอบบน)", lo=300, hi=4000, need=True)
    _num(s, "box.skin_t", "ความหนาแผ่นผนังตู้", lo=0.3, hi=6, need=True)
    _num(s, "box.skin_E_factor", "ตัวคูณความแข็งแผ่นผนังตู้", lo=BOX_EF_MIN, hi=1, unit="",
         hint="1 = แผ่นผนังช่วยรับเต็มที่ (เชื่อมติดตลอด ไม่โก่ง) · ค่าน้อย = ยึดด้วยรีเวท/แผ่นโก่งได้ — ได้จากการปรับเทียบกับท้ายตกที่วัด")
    for k, lab in (("post", "เสาผนังตู้"), ("top", "ขอบบนผนังตู้")):
        if b.get(k):
            try:
                sx.parse(str(b[k]))
            except ValueError as e:
                raise ValueError(f"หน้าตัด{lab} '{b[k]}' อ่านไม่ได้ — {e}") from None
    if b.get("post"):
        _num(s, "box.pitch", "ระยะห่างเสาผนังตู้", lo=100, hi=float(s["L"]), need=True)
    if b["skin_shear"] != "none" and b.get("top") and not b.get("post"):
        raise ValueError("ผนังตู้มีขอบบนแต่ไม่มีเสา — ใส่หน้าตัดเสาและระยะห่าง (ขอบบนต้องมีเสารับ)")
    if b["skin_shear"] != "none" and not b.get("post"):     # แผ่นผนังบางไม่มีเสา = ผนังยืนเองไม่ได้ (โมเดลไม่มั่นคง)
        raise ValueError("คิดผนังตู้เป็นโครงสร้าง ต้องมีหน้าตัดเสาผนังตู้ (แผ่นผนังบางยืนเองไม่ได้) — หรือเลือกคิดเป็นน้ำหนักอย่างเดียว")


def box_model(s: dict) -> dict | None:
    """ผนังตู้ที่อยู่ในโมเดลนี้ (หางลากที่ติ๊กมีผนังตู้ และไม่ได้เลือกคิดเป็นน้ำหนักอย่างเดียว) หรือ None

    skin = มีแผ่นผนังในโมเดล: ปรับเทียบแล้ว หรือกำลังคำนวณขอบเขตแข็ง (_as = "skin" ใช้ภายใน ไม่บันทึก)
    bound = ต้องคำนวณขอบเขตแข็ง (แผ่นผนังช่วยรับ) แสดงคู่กับผลที่ตัดสิน (เสา + ขอบบน)"""
    b = s.get("box")
    if s.get("kind") != "trailer" or not isinstance(b, dict) or not b.get("enabled") or b.get("skin_shear") in (None, "none"):
        return None
    cal = "box" in ((s.get("calib") or {}) if isinstance(s.get("calib"), dict) else {})
    skin = b["skin_shear"] == "skin" and (cal or b.get("_as") == "skin")
    return {"skin": skin, "cal": cal, "ef": float(b["skin_E_factor"]),
            "bound": b["skin_shear"] == "skin" and not cal and b.get("_as") is None,
            "h": float(b["h"]), "t": float(b["skin_t"]), "post": b.get("post") or None,
            "pitch": float(b["pitch"]) if b.get("post") else None, "top": b.get("top") or None,
            "mat": b.get("mat") or "SS400", "shear": b["skin_shear"]}


def _box_post_x(L: float, pitch: float | None) -> list:
    if not pitch:
        return []
    n = max(1, round(L / pitch))
    return [L * k / n for k in range(n + 1)]


def box_kg(s: dict, bx: dict | None = None) -> dict:
    """น้ำหนักผนังตู้ส่วนที่อยู่ในโมเดล (สองข้าง) {skin, post, top, total} กก. — เท่ากับน้ำหนักชิ้นในโมเดลพอดี
    แบบเสา + ขอบบน: แผ่นผนังไม่อยู่ในโมเดลแต่น้ำหนักยังวางที่ขอบพื้น (นับเท่ากันทั้งสองแบบ ไม่นับซ้ำกับรายการน้ำหนัก)"""
    bx = bx or box_model(s)
    if not bx:
        return {"skin": 0.0, "post": 0.0, "top": 0.0, "total": 0.0}
    L = float(s["L"])
    rho = _mats(s)[bx["mat"]]["rho"] * 1000.0                 # กก./มม.³
    out = {"skin": 2 * L * bx["h"] * bx["t"] * rho, "post": 0.0, "top": 0.0}
    if bx["post"]:
        out["post"] = 2 * len(_box_post_x(L, bx["pitch"])) * bx["h"] * sx.parse(bx["post"]).A * rho
    if bx["top"]:
        out["top"] = 2 * L * sx.parse(bx["top"]).A * rho
    out["total"] = out["skin"] + out["post"] + out["top"]
    return out


def _box_deduct(s: dict, kg: float) -> tuple[dict, dict]:
    """หักน้ำหนักผนังที่อยู่ในโมเดลออกจากน้ำหนักตู้ที่กรอกไว้ (ไม่นับซ้ำ): รายการตู้จากแบบก่อน (src = box) แล้วจึง extra_kg
    คืน (แบบที่ใช้วางน้ำหนัก, {kg, items, extra, short})"""
    out = copy.deepcopy(s)
    rem = float(kg)
    got_items = 0.0
    for it in out.get("extra_items") or []:
        if it.get("src") == "box" and rem > 0:
            take = min(float(it.get("kg") or 0), rem)
            it["kg"] = float(it["kg"]) - take
            it["box_deduct"] = take
            got_items += take
            rem -= take
    take = min(float(out.get("extra_kg") or 0), rem)
    out["extra_kg"] = float(out.get("extra_kg") or 0) - take
    if take > 0:
        out["_box_deduct_extra"] = take
    rem -= take
    return out, {"kg": float(kg), "items": got_items, "extra": take, "short": max(rem, 0.0)}


def skin_buckle(t: float, pitch: float | None, h: float, E: float = 206000.0, nu: float = 0.3) -> dict:
    """แผ่นผนังบางระหว่างเสา เริ่มโก่ง (ย่น) ที่ความเค้นเท่าไร — แผ่นสี่เหลี่ยมขอบรองรับธรรมดา (ค่าโดยประมาณ)
    เฉือน τcr = ks·π²E/(12(1−ν²))·(t/b)² ks = 5.35 + 4(b/a)² · อัด σcr = 4·π²E/(12(1−ν²))·(t/b)² · b = ด้านสั้นของช่อง"""
    a_, b_ = (max(pitch, h), min(pitch, h)) if pitch else (h, h)
    base = math.pi ** 2 * E / (12 * (1 - nu * nu)) * (t / b_) ** 2
    return {"tau_cr": (5.35 + 4 * (b_ / a_) ** 2) * base, "sig_cr": 4.0 * base, "b": b_, "a": a_}


def _weld(s: dict):
    """การเชื่อมแผ่นพื้นกับคานใต้พื้น: 'continuous' (ตั้งต้น) · {'pitch': มม.} · 'none'"""
    w = (s.get("floor") or {}).get("weld")
    if w in (None, "", "continuous"):
        return "continuous"
    if w == "none":
        return "none"
    if isinstance(w, dict) and "pitch" in w:
        p = _num(w, "pitch", "ระยะห่างจุดเชื่อมแผ่นพื้น", lo=10, hi=float(s["L"]), need=True,
                 hint="วัดระยะศูนย์ถึงศูนย์ของรอยเชื่อมเป็นช่วง ๆ ตามแนวคาน")
        return {"pitch": p}
    raise ValueError("การเชื่อมแผ่นพื้นกับคานต้องเป็น continuous (เชื่อมตลอดแนว) · {'pitch': มม.} (เชื่อมเป็นช่วง) · none (วางเฉย ๆ)")


def _mount_check(s: dict, kind: str) -> None:
    """จุดยึดกับแชสซี (พื้นเรียบ) / ฐานรองกระบะ (ดั้มพ์): ความแข็งต่อจุด และข้อมูลแชสซี (ถ้ากรอก)"""
    mt = s.get("mounts")
    if isinstance(mt, dict):
        if mt.get("k") in ("", 0):
            mt["k"] = None
        what = "ฐานรอง" if kind == "dump" else "จุดยึด"
        _num(s, "mounts.k", f"ความแข็ง{what} (ต่อจุด ข้างละจุด)", lo=1, unit="นิวตัน/มม.",
             hint="เว้นว่าง = แข็ง (ไม่ยุบ)")
        if mt.get("k") is not None and not mt.get("x"):
            raise ValueError(f"กรอกความแข็ง{what}แล้ว แต่ยังไม่มีตำแหน่ง{what} — ใส่ตำแหน่ง หรือเว้นความแข็งให้ว่าง")
    else:
        mt = {}
    ch = s.get("chassis")
    if ch in (None, "", {}):
        if kind == "flat" or "chassis" in s:
            s["chassis"] = None
        return
    if kind != "flat":
        raise ValueError("ข้อมูลแชสซีใช้กับกระบะพื้นเรียบเท่านั้น")
    if not isinstance(ch, dict) or not ch.get("sec"):
        raise ValueError("ข้อมูลแชสซีต้องมีหน้าตัดรางแชสซี ฐานล้อ และตำแหน่งเพลาหลัง")
    if not mt.get("x"):
        raise ValueError("กรอกข้อมูลแชสซีแล้ว ต้องมีตำแหน่งจุดยึดกับแชสซีด้วย")
    sx.parse(ch["sec"])
    wb = _num(s, "chassis.wheelbase", "ฐานล้อรถ", lo=1500, hi=6500, need=True)
    xr = _num(s, "chassis.rear_axle_x", "ตำแหน่งเพลาหลัง (จากหน้ากระบะ)", lo=-500, hi=float(s["L"]) + 500, need=True)
    if xr - wb > min(float(v) for v in mt["x"]):
        raise ValueError(f"เพลาหน้า (x={xr - wb:,.0f}) ต้องอยู่หน้าจุดยึดตัวแรก — ตรวจฐานล้อและตำแหน่งเพลาหลัง")


def vehicle_ready(v: dict | None) -> bool:
    """ข้อมูลรถครบพอจะคำนวณน้ำหนักลงเพลาหรือยัง (ฐานล้อ ระยะหน้ากระบะ น้ำหนักรถเปล่าหน้า-หลัง)"""
    return bool(v) and not any(v.get(k) in (None, "") for k in ("wheelbase", "kerb_front", "kerb_rear", "body_x0"))


def _mats(s: dict) -> dict:
    table = dict(MATERIALS)
    for name, v in (s.get("materials") or {}).items():
        table[name] = (v["E"], v["nu"], v["density"], v["fy"])
    return {n: material(n, *v) for n, v in table.items()}


GRID_SNAP = 1.5     # มม.: ตำแหน่งที่ห่างจากเส้นกริดไม่เกินเท่านี้ ถือว่าอยู่บนเส้นนั้น (เส้นกริดที่ห่างกันไม่ถึง 1 มม. ถูกรวมเป็นเส้นเดียว)


def _lines(points, h: float) -> np.ndarray:
    """เส้นกริด: ผ่านทุกจุดบังคับ และแบ่งช่วงให้ไม่ยาวเกิน h"""
    pts = sorted({round(float(p), 3) for p in points})
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        if b - a < 1.0:
            continue
        n = max(1, math.ceil((b - a) / h - 1e-9))
        out.extend(a + (b - a) * k / n for k in range(1, n + 1))
    return np.array(out)


def _cross_positions(s: dict) -> list[float]:
    c = s["cross"]
    if c.get("x"):
        return sorted(float(v) for v in c["x"])
    first = float(c.get("first", 0))
    span = s["L"] - 2 * first
    n = max(1, round(span / float(c["pitch"])))
    return [first + span * k / n for k in range(n + 1)]


def extra_items(s: dict) -> list[dict]:
    """รายการน้ำหนักส่วนที่ไม่อยู่ในโมเดล: extra_kg (วางตาม extra_at) + extra_items ที่ผู้ใช้ระบุตำแหน่งเอง"""
    out = []
    kg = float(s.get("extra_kg") or 0)
    if kg > 0:
        out.append({"kg": kg, "at": s.get("extra_at") or "floor", "label": "น้ำหนักส่วนที่ไม่อยู่ในโมเดล",
                    "cx": s.get("extra_x"), "box_deduct": s.get("_box_deduct_extra")})
    for it in s.get("extra_items") or []:
        if float(it.get("kg") or 0) > 0:
            out.append({**it, "kg": float(it["kg"]), "at": it.get("at") or "floor"})
    return out


def _extra_check(s: dict) -> None:
    """ตรวจตำแหน่งน้ำหนักส่วนเพิ่ม — คำผิดต้องบอกเป็นภาษาไทย ไม่ใช่วางทั่วพื้นเงียบ ๆ"""
    L, W = float(s["L"]), float(s["W"])
    names = " · ".join(f"{k} = {v}" for k, v in EXTRA_AT.items())
    if s.get("extra_at") not in (None, "") and s["extra_at"] not in EXTRA_AT:
        raise ValueError(f"ตำแหน่งวางน้ำหนักส่วนที่ไม่อยู่ในโมเดล '{s['extra_at']}' ไม่รู้จัก — ใช้ {names}")
    if s.get("extra_at") == "point":
        raise ValueError("น้ำหนักส่วนที่ไม่อยู่ในโมเดลวางเป็นจุดเดียวไม่ได้ — ใช้รายการน้ำหนักเพิ่มเฉพาะจุด (ระบุ x, y)")
    items = s.get("extra_items")
    if items in (None, ""):
        s["extra_items"] = []
        return
    if not isinstance(items, list):
        raise ValueError("รายการน้ำหนักเพิ่มเฉพาะจุดต้องเป็นรายการ กก. · ตำแหน่ง · ช่วง x")
    for i, it in enumerate(items):
        tag = f"น้ำหนักเพิ่มรายการที่ {i + 1}: "
        if not isinstance(it, dict):
            raise ValueError(tag + "ต้องมี กก. และตำแหน่งวาง")
        _num(it, "kg", tag + "น้ำหนัก", lo=0, unit="กก.", need=True)
        if (it.get("at") or "floor") not in EXTRA_AT:
            raise ValueError(f"{tag}ตำแหน่งวาง '{it.get('at')}' ไม่รู้จัก — ใช้ {names}")
        x0 = _num(it, "x0", tag + "ระยะเริ่ม (x0)", lo=0, hi=L)
        x1 = _num(it, "x1", tag + "ระยะสิ้นสุด (x1)", lo=0, hi=L)
        if x0 is not None and x1 is not None and x1 < x0:
            raise ValueError(f"{tag}ระยะสิ้นสุด x1 ({x1:,.0f}) ต้องไม่น้อยกว่าระยะเริ่ม x0 ({x0:,.0f} มม.)")
        if it.get("at") == "point":
            _num(it, "x", tag + "ตำแหน่ง (x)", lo=0, hi=L, need=True)
            _num(it, "y", tag + "ตำแหน่ง (y)", lo=-W / 2, hi=W / 2)


def _place_extra(m: Model, s: dict, N, xs, ys, area_n, RN, jr) -> list[dict]:
    """วางน้ำหนักส่วนที่ไม่อยู่ในโมเดลลงจุดต่อตามตำแหน่งจริง (ring · sides · front · rear · rails · floor · point)

    ผนังตู้ ฝาข้าง บานพับ ยึดที่ขอบพื้น — แผ่ทั่วพื้นทำให้แผ่นพื้นและคานขวางรับมากเกินจริง 9–12 % (2.12)
    คืนรายการที่วางแล้ว [{kg, at, x0, x1, n จุด}] ใช้แสดงในตารางน้ำหนัก
    """
    nx, ny = len(xs), len(ys)
    L = float(xs[-1])
    tx = np.zeros(nx)                                         # ระยะรับน้ำหนักตามยาวของแต่ละแนว
    tx[:-1] += np.diff(xs) / 2
    tx[1:] += np.diff(xs) / 2
    ty = np.zeros(ny)
    ty[:-1] += np.diff(ys) / 2
    ty[1:] += np.diff(ys) / 2
    out = []
    for it in extra_items(s):
        kg, at = float(it["kg"]), it["at"]
        x0 = float(it["x0"]) if it.get("x0") not in (None, "") else 0.0
        x1 = float(it["x1"]) if it.get("x1") not in (None, "") else L
        inx = [i for i in range(nx) if x0 - 1e-6 <= xs[i] <= x1 + 1e-6]
        if not inx:                                           # ช่วงแคบกว่าช่อง Mesh: ใช้แนวที่ใกล้กลางช่วงที่สุด
            inx = [int(np.argmin(np.abs(np.asarray(xs) - (x0 + x1) / 2)))]
        w: dict[int, float] = {}

        def add(n, v):
            if v > 0:
                w[int(n)] = w.get(int(n), 0.0) + float(v)
        if at == "point":
            px = float(it.get("x", (x0 + x1) / 2))
            py = float(it.get("y") or 0.0)
            add(N[int(np.argmin(np.abs(np.asarray(xs) - px))), int(np.argmin(np.abs(np.asarray(ys) - py)))], 1.0)
        elif at == "floor":
            for i in inx:
                for j in range(ny):
                    add(N[i, j], area_n[N[i, j]])
        elif at == "rails":
            for j in jr:
                for i in inx:
                    if i in RN[j]:
                        add(RN[j][i], tx[i])
            if not w:
                for j in jr:
                    for i in inx:
                        add(N[i, j], tx[i])
        else:
            if at in ("ring", "sides"):
                for j in (0, ny - 1):
                    for i in inx:
                        add(N[i, j], tx[i])
            if at in ("ring", "front") and (at == "front" or 0 in inx):
                for j in range(ny):
                    add(N[0, j], ty[j])
            if at in ("ring", "rear") and (at == "rear" or nx - 1 in inx):
                for j in range(ny):
                    add(N[nx - 1, j], ty[j])
        tot = sum(w.values())
        if tot <= 0:
            continue
        cx, clamped = None, False
        if it.get("cx") not in (None, "") and len(w) > 1:
            # ศูนย์ถ่วงจากใบชั่ง (2.12 B2): เอียงน้ำหนักเป็นเส้นตรงตามแนวยาว รูปแบบการวาง (รอบขอบ ฯลฯ) คงเดิม
            # ศูนย์ถ่วงใหม่ = เดิม + c·ความแปรปรวน (ตรงพอดี) · น้ำหนักทุกจุดต้องไม่ติดลบ จึงเอียงได้จำกัด
            xn = np.array([m.xyz[n][0] for n in w])
            wv = np.array(list(w.values()))
            xb = float((wv * xn).sum() / wv.sum())
            var = float((wv * (xn - xb) ** 2).sum() / wv.sum())
            c = (float(it["cx"]) - xb) / var if var > 0 else 0.0
            cmax = 1.0 / max(float(np.abs(xn - xb).max()), 1e-9)
            if abs(c) > cmax:
                c, clamped = math.copysign(cmax, c), True
            w = {n: v * (1.0 + c * (x - xb)) for (n, v), x in zip(w.items(), xn)}
            tot = sum(w.values())
            cx = xb + c * var
        for n, v in w.items():
            m.extra_mass.append((n, kg / 1000 * v / tot))
        row = {"kg": kg, "at": at, "label": it.get("label") or EXTRA_AT[at], "x0": round(x0), "x1": round(x1), "nodes": len(w),
               "at_label": EXTRA_AT[at]}
        if it.get("box_deduct"):
            row["box_deduct"] = float(it["box_deduct"])
        if cx is not None:
            row.update(cx=round(cx, 1), clamped=clamped)
        out.append(row)
    return out


def _box_walls(m: Model, s: dict, bx: dict, N, xs, ys, I, h: float, mats: dict, post_x: list) -> dict:
    """ผนังข้างตู้หางลากสองด้าน ยืนบนขอบพื้น (y = ±W/2) สูง bx["h"] (2.13 A14)

    เสา: คานตั้งที่ระยะเสา (ด้านในผนัง) จากขอบพื้นถึงขอบบน · ขอบบน: คานตามยาวตลอดตู้ ผิวบนเสมอความสูงผนัง
    แผ่นผนัง (เฉพาะเมื่อ bx["skin"]): แผ่นบางเต็มผนัง ความแข็ง × skin_E_factor (แผ่นยึดรีเวท/โก่งได้) น้ำหนักเต็ม
    แบบเสา + ขอบบน: ไม่มีแผ่นในโมเดล น้ำหนักแผ่นวางที่ขอบพื้นตามระยะรับน้ำหนัก (น้ำหนักเท่ากันทุกแบบ)
    หลังคา ผนังหน้า ประตูท้าย ไม่อยู่ในโมเดล (คิดเป็นน้ำหนักรอบขอบพื้น) — ขอบเขตแข็งจึงยังไม่ใช่ค่าแข็งที่สุดที่เป็นไปได้"""
    nx, ny = N.shape
    mat = mats[bx["mat"]]
    zl = _lines([0, bx["h"]], h)
    ps = sx.parse(bx["post"]) if bx["post"] else None
    ts = sx.parse(bx["top"]) if bx["top"] else None
    pcol = sorted({I(x) for x in post_x}) if ps else []
    smat = dict(mat, E=mat["E"] * bx["ef"]) if bx["skin"] else None
    kg = box_kg(s, bx)
    tx = np.zeros(nx)
    tx[:-1] += np.diff(xs) / 2
    tx[1:] += np.diff(xs) / 2
    lines, lumped = [], 0.0
    for j, sgn in ((0, -1), (ny - 1, 1)):
        y = float(ys[j])
        base = [int(N[i, j]) for i in range(nx)]
        lines.append(base)
        cols: dict[int, list] = {}
        if bx["skin"]:
            for i in range(nx):
                cols[i] = [base[i]] + [m.node(float(xs[i]), y, float(z)) for z in zl[1:]]
            for a in range(nx - 1):
                for k in range(len(zl) - 1):
                    q = (cols[a][k], cols[a + 1][k], cols[a + 1][k + 1], cols[a][k + 1])
                    m.shell(*(q if sgn > 0 else q[::-1]), bx["t"], smat, "box_skin")
        else:
            for i in pcol:
                cols[i] = [base[i]] + [m.node(float(xs[i]), y, float(z)) for z in zl[1:]]
            if ts:
                for i in range(nx):
                    cols.setdefault(i, [base[i], m.node(float(xs[i]), y, float(zl[-1]))])
            side_kg = kg["skin"] / 2                           # แผ่นผนังไม่อยู่ในโมเดล: น้ำหนักลงขอบพื้นตามระยะรับน้ำหนัก
            for i in range(nx):
                m.extra_mass.append((base[i], float(side_kg / 1000 * tx[i] / tx.sum())))
            lumped += side_kg
        for i in pcol:
            col = cols[i]
            for k in range(len(col) - 1):
                m.beam(col[k], col[k + 1], ps, mat, "box_post", up=(0.0, 1.0, 0.0), off=(0.0, -sgn * ps.h / 2, 0.0))
        if ts:
            for i in range(nx - 1):
                m.beam(cols[i][-1], cols[i + 1][-1], ts, mat, "box_top", off=(0.0, -sgn * ts.b / 2, -ts.z_top))
    return {"kg": kg, "lumped": lumped, "lines": lines, "h": bx["h"], "n_post": len(pcol), "skin": bx["skin"],
            "ef": bx["ef"], "cal": bx["cal"], "bound": bx["bound"], "shear": bx["shear"],
            "buckle": skin_buckle(bx["t"], bx["pitch"], bx["h"], mat["E"], mat["nu"]), "t": bx["t"],
            "pitch": bx["pitch"], "post": bx["post"], "top": bx["top"]}


def _weld_nodes(s: dict, g: dict) -> set:
    """จุดกริด (i, j) ที่แผ่นพื้นเชื่อมกับคาน เมื่อไม่ได้เชื่อมตลอดแนว
    = จุดที่คานใต้พื้นสองแนวตัดกัน + จุดต่อคาน (ตัวต่อแข็งเกร็งลงแผ่น) + จุดเชื่อมตามระยะ pitch ของแต่ละแนวคาน (ถ้ามี)"""
    xs, ys, I, J = g["xs"], g["ys"], g["I"], g["J"]
    nx, ny = len(xs), len(ys)
    cm_i, jr, (ir0, ir1), ry, stacked = g["cm_i"], g["jr"], g["ir"], g["ry"], g["stacked"]
    lines: list[list] = []
    j0, j1 = (J(-ry), J(ry)) if s["cross"].get("between_rails") else (0, ny - 1)
    for i in cm_i:
        lines.append([(i, j) for j in range(j0, j1 + 1)])
    for it in g.get("more") or []:                                   # คานขวางเพิ่มเฉพาะตัว (รุ่น 2.36)
        i = I(it["x"])
        for a_, b_ in {"full": [(0, ny - 1)], "in": [(J(-ry), J(ry))], "out": [(0, J(-ry)), (J(ry), ny - 1)]}[it["span"]]:
            lines.append([(i, j) for j in range(a_, b_ + 1)])
    for it in g.get("ribs") or []:                                   # กระดูกพื้นตามยาว (รุ่น 2.36)
        for y in ([0.0] if float(it["y"]) < 0.5 else [-float(it["y"]), float(it["y"])]):
            lines.append([(i, J(y)) for i in range(I(it["x0"]), I(it["x1"]) + 1)])
    edge = s.get("edge")
    if edge and (edge.get("sec") or edge.get("front") or edge.get("rear")):
        if edge.get("sec"):
            for j in (0, ny - 1):
                if not (abs(abs(ys[j]) - ry) < 1 and not stacked):
                    lines.append([(i, j) for i in range(nx)])
        for i, key in ((0, "front"), (nx - 1, "rear")):
            if i not in cm_i and (edge.get(key) or edge.get("sec")):
                lines.append([(i, j) for j in range(ny)])
    if (s.get("spine") or {}).get("sec"):
        lines.append([(i, J(0)) for i in range(nx)])
    yi = g["inner_y"]
    if yi:
        for y in (-yi, yi):
            lines.append([(i, J(y)) for i in range(nx)])
    if not stacked:
        for j in jr:
            lines.append([(i, j) for i in range(ir0, ir1 + 1)])
        lift = g["lift"]
        if lift and lift.get("cyl_sec"):
            lines.append([(I(lift["cyl_x"]), j) for j in range(jr[0], jr[1] + 1)])
    seen: dict = {}
    for k, ln in enumerate(lines):
        for c in ln:
            seen.setdefault(c, set()).add(k)
    out = {c for c, ks in seen.items() if len(ks) > 1}               # คานตัดกัน
    if stacked:                                                      # คานขวางนั่งบนคานยาว
        out |= {(i, j) for i in cm_i if ir0 <= i <= ir1 for j in jr}
    if yi and g["low"] and stacked:                                  # คานยาวคู่ในนั่งบนคานขวางล่าง
        out |= {(I(x), J(y)) for x in g["low"] for y in (-yi, yi)}
    tow = g["tow"]
    if tow:                                                          # ปลายคันลาก คานกลางคันลาก
        xc, xa = float(tow["coupling_x"]), float(tow.get("attach_x", 0))
        pts = [(xa, -ry), (xa, ry)]
        if xa > 1:
            if tow.get("lap_x") is not None:
                x0_ = max(float(tow["lap_x"]), 0.0)
                pts += [(x, y) for x in xs if x0_ - 0.5 <= x <= xa + 0.5 for y in (-ry, ry)]      # แผ่นประกบและผิวสัมผัสตลอดช่วงที่แนบ
            else:
                pts += [(0.0, ry * (0 - xc) / (xa - xc)), (0.0, -ry * (0 - xc) / (xa - xc))]
            if tow.get("tongue"):
                pts += [(0.0, 0.0)] + ([] if tow.get("cross") else [(xa, 0.0)])
        for x, y in pts:
            try:
                out.add((I(x), J(y)))
            except KeyError:
                pass
    w = s["floor"]["weld"]
    if isinstance(w, dict):                                          # เชื่อมเป็นช่วง: จุดที่ใกล้ระยะ 0, p, 2p, ... ที่สุด และปลายแนว
        p = float(w["pitch"])
        for ln in lines:
            along = np.array([xs[i] if ln[0][1] == ln[-1][1] else ys[j] for i, j in ln], float)
            st = np.arange(along[0], along[-1] + 1e-6, p)
            for v in list(st) + [along[-1]]:
                out.add(ln[int(np.abs(along - v).argmin())])
    return out


def _chassis(m: Model, s: dict, ch: dict, nodes: list, RN: dict, jr: list, xs, ys, zr: float, rail_sec, mats: dict,
             h: float, k_mount: float | None) -> None:
    """รางแชสซีรถใต้คานยาวทั้งสองข้าง (คานไม่มีน้ำหนัก) รับที่เพลาหน้า (x, y, z) และเพลาหลัง (y, z) · บิดรอบแนวรางยึดที่เพลา
    จุดยึดแต่ละจุด: สปริงแนวดิ่งระหว่างคานยาวกับรางแชสซี (ความแข็งจุดยึด หรือแน่น K_TIGHT)"""
    cs = sx.parse(ch["sec"])
    cmat = dict(mats.get(ch.get("mat") or "SS400", mats["SS400"]), rho=0.0)
    xr = float(ch["rear_axle_x"])
    xf = xr - float(ch["wheelbase"])
    xm = sorted({round(float(m.xyz[n][0]), 3) for n in nodes})
    x_end = max(xm[-1], xr)
    zc = zr - rail_sec.z_bot - cs.z_top
    k = k_mount or K_TIGHT
    pts = _lines([xf, xr, x_end, *xm], 2 * h)
    for j in jr:
        y = float(ys[j])
        line = {round(float(x), 3): m.node_new(float(x), y, zc) for x in pts}
        ids = [line[round(float(x), 3)] for x in pts]
        for a, b in zip(ids, ids[1:]):
            m.beam(a, b, cs, cmat, "chassis")
        m.fix(line[round(xf, 3)], "x y z rx", "rest")
        m.fix(line[round(xr, 3)], "y z rx", "rest")
        for x in xm:
            rn = next(n for n in nodes if abs(m.xyz[n][0] - x) < 1e-3 and abs(m.xyz[n][1] - y) < 1e-3)
            m.spring(rn, "z", k, support="rest", other=line[round(x, 3)])


# ------------------------------------------------------------------ ของที่ผลิตจริง (2.12 B6)
# ชิ้นส่วน → ช่องในแบบที่ความหนาที่วัดได้ไปแทน (ชื่อกลุ่มเดียวกับผลตรวจ)
ASBUILT_PATHS = {
    "floor": ["floor.t"], "cross": ["cross.sec"], "rail": ["rails.sec"], "edge": ["edge.sec", "edge.front", "edge.rear"],
    "spine": ["spine.sec"], "inner": ["inner.sec"], "lower": ["lower.sec"], "side": ["sides.t"], "front": ["front.t"],
    "top": ["sides.top", "front.top"], "post": ["sides.post"], "cyl": ["lift.cyl_sec"], "drawbar": ["tow.drawbar"],
}


def _asbuilt_check(s: dict) -> None:
    ab = s.get("asbuilt")
    if ab in (None, ""):
        s.pop("asbuilt", None)
        return
    if not isinstance(ab, dict):
        raise ValueError("ค่าตามของที่ผลิตจริงต้องเป็นรายการชิ้นส่วน · ความหนาที่วัด")
    mem = ab.get("members") or {}
    if not isinstance(mem, dict):
        raise ValueError("ความหนาที่วัดจากของจริงต้องระบุเป็นรายชิ้นส่วน")
    for g, v in mem.items():
        lab = GROUP_LABEL.get(g, g)
        if g not in ASBUILT_PATHS:
            raise ValueError(f"ไม่รู้จักชิ้นส่วน '{g}' ในค่าตามของที่ผลิตจริง — ใช้ {', '.join(ASBUILT_PATHS)}")
        if not isinstance(v, dict):
            raise ValueError(f"ความหนาที่วัดของ{lab}ต้องเป็นตัวเลข มม.")
        _num(v, "t", f"ความหนาที่วัดได้ของ{lab}", lo=0.3, hi=30)
        _num(v, "r", f"รัศมีมุมนอกที่วัดได้ของ{lab}", lo=0, hi=100)
    if ab.get("weld") not in (None, ""):
        _weld({"L": s["L"], "floor": {"weld": ab["weld"]}})


def _set_path(s: dict, path: str, v) -> None:
    ks = path.split(".")
    d = s
    for k in ks[:-1]:
        d = d.get(k) if isinstance(d, dict) else None
        if not isinstance(d, dict):
            return
    if ks[-1] in d and d[ks[-1]] not in (None, ""):
        d[ks[-1]] = v


def apply_asbuilt(s: dict) -> dict:
    """แบบที่ใช้สร้างโมเดล: ความหนาผนัง/รัศมีมุมที่วัดจากของจริงแทนค่าในแบบ และการเชื่อมแผ่นพื้นที่ตรวจจริง"""
    ab = s.get("asbuilt") or {}
    mem = ab.get("members") or {}
    if not mem and ab.get("weld") in (None, ""):
        return s
    out = copy.deepcopy(s)
    for g, v in mem.items():
        t, r = v.get("t"), v.get("r")
        if t in (None, "") and r in (None, ""):
            continue
        for path in ASBUILT_PATHS.get(g, []):
            cur = _get(out, path)
            if cur in (None, "") or isinstance(cur, dict):
                continue
            if path.endswith(".t"):
                if t not in (None, ""):
                    _set_path(out, path, float(t))
            else:
                _set_path(out, path, sx.with_t(str(cur), None if t in (None, "") else float(t),
                                               None if r in (None, "") else float(r)))
    if ab.get("weld") not in (None, ""):
        out["floor"]["weld"] = _weld({"L": s["L"], "floor": {"weld": ab["weld"]}})
    return out


def asbuilt_rows(s: dict) -> list:
    """ตารางแบบ-วัดจริงของแต่ละชิ้น: [{g, label, nominal, t, r, sec, t}] (ข้อความ t สำหรับแสดง)"""
    out = []
    for g, v in ((s.get("asbuilt") or {}).get("members") or {}).items():
        paths = [p for p in ASBUILT_PATHS.get(g, []) if _get(s, p) not in (None, "")]
        if not paths:
            continue
        nom = _get(s, paths[0])
        try:
            got = apply_asbuilt({**s, "asbuilt": {"members": {g: v}}})
            new = _get(got, paths[0])
        except ValueError:
            new = nom
        lab = GROUP_LABEL.get(g, g)
        txt = f"{lab} {nom} → {new}" if str(nom) != str(new) else f"{lab} ตามแบบ {nom}"
        if paths[0].endswith(".t"):
            txt = f"{lab} หนา {float(nom):g} → {float(new):g} มม." if float(nom) != float(new) else f"{lab} หนาตามแบบ {float(nom):g} มม."
        out.append({"g": g, "label": lab, "nominal": nom, "asbuilt": new, "t_meas": v.get("t"), "r_meas": v.get("r"), "t": txt})
    return out


# ------------------------------------------------------------------ การปรับเทียบกับของจริง (2.12 B2/B5)
CALIB_LABEL = {"weigh": "น้ำหนักจากใบชั่ง", "inplane": "ขอบแผ่นพื้น (ยึดแน่น/เลื่อนได้)", "mounts_k": "ความแข็งจุดยึด",
               "weld": "การเชื่อมแผ่นพื้นกับคาน", "df": "ตัวคูณแรงกระแทก", "thickness": "ความหนาวัดจริง",
               "fy": "กำลังครากจากใบเซอร์", "box": "ผนังตู้ (ความแข็งแผ่นผนัง)"}


def calib_info(s: dict) -> dict:
    out = {k: v for k, v in ((s or {}).get("calib") or {}).items() if k in CALIB_LABEL and isinstance(v, dict)}
    ab = (s or {}).get("asbuilt") or {}
    if "thickness" not in out and ab.get("members"):     # กรอกความหนาวัดจริงเองใน "ของที่ผลิตจริง" (ไม่ผ่านผลวัด)
        out["thickness"] = {"value": "กรอกใน \"ของที่ผลิตจริง\"" + (f" คัน {ab['serial']}" if ab.get("serial") else "")}
    return out


def calib_list(s: dict) -> list:
    """เรื่องที่ปรับเทียบแล้ว/ยังไม่ปรับเทียบ ของแบบนี้ (แสดงคู่กับผล)"""
    have = calib_info(s)
    keys = ["weigh", "df", "thickness"]
    if s["kind"] in ("flat", "dump", "trailer") and s["floor"].get("structural", True):
        keys[1:1] = ["inplane", "weld"]
    if s["kind"] in ("flat", "dump") and (s.get("mounts") or {}).get("x"):
        keys.append("mounts_k")
    bx = box_model(s)
    if bx and (bx["shear"] == "skin" or bx["cal"]):
        keys.append("box")
    out = []
    for k in keys:
        c = have.get(k)
        out.append({"k": k, "label": CALIB_LABEL[k], "done": bool(c),
                    "text": (f"ปรับเทียบแล้ว {c.get('value', '')}".strip()
                             + (f" — ผลวัดเลขที่ {c['no']}" if c.get("no") else "")
                             + (f" วันที่ {c['date']}" if c.get("date") else "")) if c else "ยังไม่ปรับเทียบ"})
    return out


def _deps(s: dict, row: dict, factor: float) -> list:
    """เรื่องที่ค่านี้ขึ้นอยู่ (ถ้าปรับเทียบกับของจริงแล้ว ค่านี้เชื่อถือได้มากขึ้น)"""
    kind, key, part = s["kind"], row.get("key"), row.get("part")
    if row.get("kind") == "rule":
        return ["weigh"]
    out = []
    if part == "floor" and key in ("floor_sag", "vm") and row.get("range"):
        out.append("inplane")
    if part == "rail" and kind in ("flat", "dump") and (s.get("mounts") or {}).get("x") \
            and key in ("beam", "rail_span", "rail_tip_front", "rail_tip_rear"):
        out.append("mounts_k")
    if part in ("floor", "cross") and key in ("vm", "beam", "floor_sag", "cross_mid") and s["floor"].get("structural", True):
        out.append("weld")
    if (row.get("bound") or {}).get("kind") == "box" or (
            key in BOX_RANGE_KEYS and (part == "rail" or key == "tail_drop") and (box_model(s) or {}).get("cal")):
        out.append("box")
    if row.get("kind") == "stress" and factor > 1:
        out.append("df")
    if part and part in ((s.get("asbuilt") or {}).get("members") or {}):
        out.append("thickness")                 # แสดงเฉพาะชิ้นที่วัดความหนาแล้ว (ไม่เติม "ยังไม่ปรับเทียบ" ทุกแถว)
    return out


def _calib_tags(s: dict, cases: list, rules: list) -> None:
    have = calib_info(s)
    todo = [(r, 1.0) for r in rules] + [(r, c["factor"]) for c in cases for r in c["checks"]]
    for r, fac in todo:
        if r["status"] == "info":
            continue
        deps = _deps(s, r, fac)
        if not deps:
            continue
        done = [CALIB_LABEL[d] for d in deps if d in have]
        left = [CALIB_LABEL[d] for d in deps if d not in have]
        r["calib"] = {"done": done, "todo": left, "ok": not left,
                      "text": " · ".join(([f"ปรับเทียบแล้ว: {', '.join(done)}"] if done else [])
                                         + ([f"ยังไม่ปรับเทียบ: {', '.join(left)}"] if left else []))}


def calibrate(spec: dict, weighed: dict) -> dict:
    """ปรับเทียบน้ำหนักกับใบชั่ง (2.12 B2) — ดู measure.weigh_calibrate"""
    from . import measure
    return measure.weigh_calibrate(spec, weighed)


# ------------------------------------------------------------------ สร้างโมเดล
FACE_MIN = 0.2          # แกนหน้าตัดต้องชี้ออกนอกกระบะอย่างน้อยเท่านี้ (โคไซน์) จึงถือว่าชิ้นนั้นมีด้านนอก-ด้านใน
FACE_RING = ("edge", "top")     # ชิ้นรอบนอกที่วางตามขวาง (ขอบหน้า-ท้าย ขอบบนหน้าโปร): ด้านนอก = ทางหน้าหรือทางท้าย


ATTACH_LINE = True        # รุ่น 2.75: วางแนวเอว/ขาตั้งของฉาก-รางใต้พื้นตรงแนวที่กรอก (False = แบบเดิม ศูนย์ถ่วงตรงแนว — ใช้เทียบ/ทดสอบ)
ATTACH_GROUPS = ("cross", "edge", "spine", "inner", "rib")      # ชิ้นใต้พื้นที่รับแรงแผ่จากพื้นตลอดแนว
ATTACH_ONLINE = ("rail", "cyl")     # ชิ้นที่มีจุดยึด/บานพับ/กระบอก: ปรับเฉพาะเมื่อศูนย์เฉือนอยู่บนแนวเอว/ขาตั้ง (เหล็กฉาก)


def _face_out(m: Model, L: float) -> int:
    """วางหน้าตัดของชิ้นสองข้างคันให้เป็นภาพสะท้อนกัน (รุ่น 2.73) — คืนจำนวนคานที่กลับด้าน

    ของจริงชิ้นซ้าย-ขวาเป็นภาพสะท้อนกัน: รางของขอบข้างหันเอวออกนอกคันทั้งสองข้าง · เดิมโมเดลวางหน้าตัดทิศเดียวกัน
    ทั้งสองข้าง ข้างหนึ่งจึงหันปากออกนอก ผิดกับของจริงทั้งในภาพ และในความแข็งของหน้าตัดที่ Iyz ≠ 0
    (เหล็กฉาก หน้าตัดประกอบที่ชิ้นเยื้องข้าง) ซึ่งทำให้โมเดลที่ควรสมมาตรไม่สมมาตร

    หลัก: ด้านอ้างอิงของหน้าตัดตามที่กรอกหันออกนอกกระบะเสมอ — ด้าน −y ของหน้าตัด (เอวของราง ขาตั้งของฉาก) หรือ
    ด้าน −z (ท้องหน้าตัด) เมื่อแกน z เป็นแกนที่ชี้ออกนอก (เสาตู้) · ปาก/ขานอนจึงหันเข้าในกระบะ
    — ต้องการกลับ ให้เติม '@m' ที่หน้าตัด (sections.mirrored)
      · ชิ้นที่ไม่ได้วางตามขวาง (คานตามยาว ขอบบน เสาผนัง แขนคันลาก): ออกนอก = ห่างจากเส้นกลางคัน
      · ชิ้นรอบนอกที่วางตามขวาง (FACE_RING): ออกนอก = ทางหน้าเมื่ออยู่ครึ่งหน้าของพื้น ทางท้ายเมื่ออยู่ครึ่งท้าย
      · คานขวางและชิ้นตามขวางอื่น ไม่มีด้านนอก-ด้านใน คงตามที่กรอก (เอวหันไปทางท้าย) · คานบนเส้นกลางคันคงตามที่กรอก
      · หน้าตัดที่สมมาตรอยู่แล้ว (กล่อง ท่อ ตัวยูตั้ง) ไม่เปลี่ยน
    ไม่ขึ้นกับทิศที่โมเดลไล่สร้างคาน เพราะดูจากแกนของหน้าตัดเทียบกับทิศออกนอกโดยตรง
    """
    from . import elements as el
    X = m.coords
    done: dict = {}
    n = 0
    for b in m.beams:
        if b.rigid or not b.sec.parts:
            continue
        sym = done.get(("sym", id(b.sec)))
        if sym is None:
            sym = done[("sym", id(b.sec))] = (b.sec, sx.symmetric(b.sec, "y"), sx.symmetric(b.sec, "z"))
        if sym[1] and sym[2]:
            continue
        o = np.asarray(b.off, float)
        p1, p2 = X[b.n1] + o, X[b.n2] + o
        R, _L = el.beam_axes(p1, p2, b.up)
        ym = 0.5 * float(p1[1] + p2[1])
        g, h = float(R[1][1]), float(R[2][1])          # ส่วนตามขวางของแกน y และแกน z ของหน้าตัด
        if max(abs(g), abs(h)) >= FACE_MIN:
            if abs(ym) <= 0.5:
                continue                               # บนเส้นกลางคัน
            side = 1.0 if ym > 0 else -1.0
        elif b.group in FACE_RING:
            g, h = float(R[1][0]), float(R[2][0])      # ชิ้นรอบนอกตามขวาง: ดูส่วนตามยาวของแกนหน้าตัด
            if max(abs(g), abs(h)) < FACE_MIN:
                continue
            side = 1.0 if 0.5 * float(p1[0] + p2[0]) > 0.5 * L else -1.0
        else:
            continue                                   # คานขวาง — ไม่มีด้านนอก-ด้านใน
        my = abs(g) >= abs(h) and g * side > 0 and not sym[1]
        mz = abs(g) < abs(h) and h * side > 0 and not sym[2]
        if not (my or mz):
            continue
        ck = (id(b.sec), my, mz)
        if ck not in done:
            done[ck] = (b.sec, sx.as_pair(b.sec, my, mz))      # เก็บหน้าตัดเดิมไว้ด้วย: id ไม่ถูกนำไปใช้ซ้ำระหว่างรอบนี้
        b.sec = done[ck][1]
        n += 1
    return n


def _attach_line(m: Model, inner: bool = True) -> int:
    """วางแนวเอว/ขาตั้งของเหล็กฉาก-รางใต้พื้นให้ตรงแนวที่กรอก และให้คานเหล่านี้คิดศูนย์เฉือน (รุ่น 2.75) — คืนจำนวนคานที่ปรับ

    ของจริงเหล็กฉาก/รางเชื่อมกับพื้นที่แนวเอวหรือขาตั้ง ไม่ใช่ที่แนวศูนย์ถ่วงของหน้าตัด (ซึ่งอยู่ในอากาศห่างเอวออกไป
    10–25 มม.) แรงกดจากพื้นจึงลงที่แนวเอว ส่วนหน้าตัดจะบิดหรือไม่ขึ้นกับระยะตามแนวนอนจากแนวนั้นถึงศูนย์เฉือน
    (sections.Section.ys) — เดิมโมเดลวางศูนย์ถ่วงไว้ตรงแนวที่กรอก คานขอบแบบรางจึงยื่นพ้นขอบพื้นออกไปครึ่งปีก

    ชิ้นที่ปรับ ต้องครบทุกข้อ
      · หน้าตัดมีแนวเอว/ขาตั้ง (Section.ya ≠ 0: ราง C ฉาก ที่ไม่ได้วางนอน) และผู้ใช้ไม่ได้วางเยื้องข้างเอง
      · จุดต่อทั้งสองปลายอยู่บนแผ่นพื้น = ชิ้นที่เชื่อมติดพื้นตลอดแนว — คานยาวที่ซ้อนอยู่ใต้คานขวาง (stacked) ไม่นับ:
        แรงเข้าคานยาวจากคานขวางที่นั่งบนปีก และจากจุดยึดใต้ปีก โมเดลไม่รู้ว่าแรงเหล่านั้นลงตรงไหนของหน้าตัด
      · กลุ่ม ATTACH_GROUPS (คานขวาง ขอบ คานกลาง คานซอย: รับแรงแผ่จากพื้น และถูกชิ้นที่ตัดกันจับไว้ไม่ให้บิดที่ทุกจุดตัด)
        หรือกลุ่ม ATTACH_ONLINE (คานยาว คานรับกระบอก) เฉพาะเมื่อศูนย์เฉือนอยู่บนแนวเอว/ขาตั้งพอดี (เหล็กฉาก)
        — คานยาว/คานรับกระบอกแบบราง ไม่ปรับ: แรงปฏิกิริยาที่จุดยึด บานพับ และหัวกระบอกเป็นแรงก้อนใหญ่ที่โมเดลให้ลงตรง
        จุดต่อ ถ้าถือว่าลงที่แนวเอวห่างศูนย์เฉือน คานในโมเดล (ซึ่งต้านการบิดด้วยค่า J อย่างเดียว ไม่มีความแข็งจากการบิดงอ
        ของปีก) จะบิดเกินจริงมาก — ลองแล้ว: พื้นเรียบคานยาวราง 100×50×3 ความเค้น 38 → 281 MPa บิด 5.6° ซึ่งผิดธรรมชาติ
        ของจริงจุดยึดจับปีกคานไว้ไม่ให้บิด
    สองอย่างไปด้วยกันเสมอ: เลื่อนหน้าตัดให้แนวเอว/ขาตั้งอยู่ตรงแนวที่กรอก และตั้ง Beam.sc = (ys, 0)
    (เลื่อนอย่างเดียวโดยยังถือว่าศูนย์เฉือนอยู่ที่ศูนย์ถ่วง แรงจากพื้นจะบิดรางกลับทิศกับของจริง: คานขอบพื้นเรียบตั้งต้น
    ขณะวิ่ง 28.7 MPa · ไม่เลื่อนเลย (รุ่น 2.73) 39.0 · เลื่อนและคิดศูนย์เฉือน 52.5 MPa)
      · คิดเฉพาะระยะเยื้องตามแนวนอนของศูนย์เฉือน (ys) — เป็นตัวที่ทำให้แรงกดตั้งจากพื้นบิดหน้าตัด
        ระยะเยื้องตามแนวตั้ง (zs ของเหล็กฉาก) ไม่ใช้: แรงด้านข้าง (เข้าโค้ง) ถ่ายผ่านรอยเชื่อมกับคานขวางและจุดยึด
        ซึ่งโมเดลไม่รู้ระดับที่แท้จริง จึงถือว่าผ่านระดับศูนย์เฉือนเหมือนรุ่นก่อน (ลองใช้ zs ด้วย: กรณีเข้าโค้งของพื้นเรียบ
        คานยาวเหล็กฉากบิด 10° ความเค้น 110 → 255 MPa ซึ่งผิดธรรมชาติเช่นกัน)
      · หน้าตัดประกอบ ตัวยู กล่อง ท่อ และชิ้นผนัง/โครงบน: คงเดิม (ศูนย์ถ่วงตรงแนวที่กรอก แรงเฉือนผ่านศูนย์ถ่วง)
    เรียกหลัง _face_out เพราะด้านของเอวขึ้นกับการวางเป็นภาพสะท้อน · เป็นข้อสมมติของโปรแกรม ยังไม่ได้ทวนกับผลวัดจริง

    รุ่น 2.77 — เอว/ขาตั้งงอได้ (elements.LEG_FLEX) สำหรับหน้าตัดที่ warp.leg_flex รองรับ (ราง C และฉากที่ขานอนอยู่ล่าง):
    ของจริงพื้นหมุนที่แนวเชื่อม แต่ปีกล่าง/ขานอนถูกความแข็งดัดด้านข้างของตัวเองรั้งไว้ เอว/ขาตั้งจึงงอ หน้าตัดไม่ได้หมุนตาม
    พื้นทั้งก้อน (รุ่น 2.75 ผูกแน่น: ฉากบาง 2 มม. ยุบต่ำกว่าโมเดลแผ่น 39 % รางบาง 30 %) ชิ้นเหล่านี้จึง
      · มีมุมบิดและมุมหมุนดัดทั้งสองแกนเป็นของคานเอง (Beam.own = 7) การเคลื่อนที่ยังผูกกับพื้นทุกจุดตามเดิม
      · มีสปริงตลอดแนว k = 3D/h ระหว่างมุมหมุนของพื้นกับมุมบิดของคาน (เอวเป็นคานยื่นจากรอยเชื่อม) และแบ่งค่าบิด J ตามนั้น
      · คิดศูนย์เฉือนทั้งสองแกน (ys, zs) — ไม่ต้องตัด zs ทิ้งอย่างรุ่น 2.75 เพราะหน้าตัดไม่ถูกบังคับให้หมุนตามพื้นแล้ว
      · ราง/C: คิดความแข็งจากการบิดงอของปีก (Beam.warp) และให้จุดที่เชื่อมกับพื้นเคลื่อนตามแนวแกนตามค่า ω ของจุดนั้น (Beam.om)
      · คานยาว/คานรับกระบอกแบบราง (ATTACH_ONLINE) ใช้กติกานี้ได้แล้ว เพราะมีความแข็งจากการบิดงอมารับ
    ปิดสวิตช์ (LEG_FLEX = False) หรือ inner = False = รุ่น 2.75 ทุกประการ · เลขชิ้น (Beam.mem) ให้ใน _inner_members
    """
    if not ATTACH_LINE:
        return 0
    from . import elements as el, warp as wp
    X = m.coords
    onfloor = {q for sh in m.shells if sh.group == "floor" for q in sh.nodes}
    flex = bool(inner and el.LEG_FLEX and el.SHEAR_CENTRE)
    n = 0
    for b in m.beams:
        ya = getattr(b.sec, "ya", 0.0)
        if b.rigid or not ya or b.n1 not in onfloor or b.n2 not in onfloor:
            continue
        ys = float(getattr(b.sec, "ys", 0.0))
        heel = abs(ys - ya) < 1e-6 * max(1.0, abs(ya))           # ศูนย์เฉือนอยู่บนแนวเอว/ขาตั้ง (เหล็กฉาก)
        lf = wp.leg_flex(b.sec) if flex else None
        wprop = wp.props(b.sec) if (lf is not None and el.WARPING) else None
        if lf is not None and not heel and wprop is None:
            lf = None                                  # ราง/C ที่ไม่คิดการบิดงอ: เอวงอได้อย่างเดียวจะบิดเกินจริง — คิดแบบรุ่น 2.75
        if not (b.group in ATTACH_GROUPS or (b.group in ATTACH_ONLINE and (heel or lf is not None))):
            continue
        o = np.asarray(b.off, float)
        R, _L = el.beam_axes(X[b.n1] + o, X[b.n2] + o, b.up)
        if abs(float(o @ R[1])) > 1e-6:
            continue                                   # เยื้องข้างไว้แล้ว
        b.off = tuple(float(v) for v in o - ya * np.asarray(R[1], float))
        n += 1
        if lf is None:
            b.sc = (ys, 0.0)
            continue
        D = b.mat["E"] * lf["t"] ** 3 / (12.0 * (1.0 - b.mat["nu"] ** 2))
        b.sc = (ys, float(getattr(b.sec, "zs", 0.0)))
        b.own = (7, 7)
        b.kth = 3.0 * D / lf["hw"]
        b.jt = tuple(float(b.sec.J) * f for f in lf["jt"])
        b.leg = 6.0 / lf["t"] ** 2
        b.mem = -2                                     # รอให้เลขชิ้นใน _inner_members
        if wprop is not None:
            b.warp = True
            b.om = float(wprop["warp"].omega(ya, lf["za"]))
    return n


def _inner_members(m: Model, inner: bool = True) -> dict:
    """รุ่น 2.77: เปิดความแข็งจากการบิดงอของปีกให้คานหน้าตัดเปิด และให้เลขชิ้น (Beam.mem) แก่คานที่มีองศาอิสระภายใน

      · คานทุกกลุ่มที่หน้าตัดมีค่าคงที่การบิดงอ (warp.props: ราง C ไอ) คิดความแข็งจากการบิดงอ (Beam.warp)
        ค่าการบิดงอต่อเนื่องตลอดชิ้น และปลายชิ้นบิดงอได้อิสระ (ไม่นับว่ารอยเชื่อมที่ปลายยึดการบิดงอ — ออกทางอ่อน)
      · คานยาวแบบราง/C ที่ซ้อนใต้คานขวาง (ไม่ได้อยู่บนแผ่นพื้น): คิดศูนย์เฉือน (ys, zs) ด้วย — แรงจากคานขวางและจุดยึด
        ลงที่จุดต่อซึ่งอยู่ที่ศูนย์ถ่วงของหน้าตัด ห่างศูนย์เฉือนเท่าระยะ ys รางจึงบิดและมีความเค้นจากการบิดงอ
        (ของจริงแรงลงบนปีกซึ่งห่างศูนย์เฉือนมากกว่านี้อีก โมเดลไม่รู้ตำแหน่งจริง — เป็นข้อสมมติของโปรแกรม)
        เหล็กฉากที่ซ้อนใต้คานขวาง: คงแบบเดิม (แรงผ่านศูนย์เฉือน) เพราะฉากไม่มีความแข็งจากการบิดงอมารับ ดู meta["stacked_angle"]
      · ชิ้น = คานที่ต่อกันเป็นเส้นตรง ทิศเดียวกัน หน้าตัดเดียวกัน กลุ่มเดียวกัน ระยะเยื้องเท่ากัน
    คืน {"warp": จำนวนคานที่คิดการบิดงอ, "leg": จำนวนคานที่เอว/ขาตั้งงอได้, "stacked_sc": จำนวนคานยาวซ้อนที่คิดศูนย์เฉือน}
    """
    from . import elements as el, warp as wp
    X = m.coords
    onfloor = {q for sh in m.shells if sh.group == "floor" for q in sh.nodes}
    cand, n_sc = [], 0
    for i, b in enumerate(m.beams):
        if b.rigid:
            continue
        if b.mem == -2:
            cand.append(i)
            continue
        if not (inner and el.WARPING) or wp.props(b.sec) is None:
            continue
        b.warp = True
        if (el.SHEAR_CENTRE and b.group == "rail" and not any(b.sc) and b.n1 not in onfloor and b.n2 not in onfloor
                and (getattr(b.sec, "ys", 0.0) or getattr(b.sec, "zs", 0.0))):
            b.sc = (float(b.sec.ys), float(b.sec.zs))
            n_sc += 1
        cand.append(i)
    parent = {i: i for i in cand}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    at: dict = {}
    for i in cand:
        b = m.beams[i]
        d = X[b.n2] - X[b.n1]
        d = d / np.linalg.norm(d)
        for nd in (b.n1, b.n2):
            for j, dj in at.get(nd, ()):
                bj = m.beams[j]
                if (bj.sec is b.sec and bj.group == b.group and float(d @ dj) > 1.0 - 1e-9 and bj.up == b.up
                        and np.allclose(bj.off, b.off, atol=1e-6) and (bj.mem == -2) == (b.mem == -2)):
                    parent[root(i)] = root(j)
            at.setdefault(nd, []).append((i, d))
    ids: dict = {}
    for i in cand:
        m.beams[i].mem = ids.setdefault(root(i), len(ids))
    return {"warp": sum(1 for i in cand if m.beams[i].warp), "leg": sum(1 for i in cand if any(m.beams[i].own)), "stacked_sc": n_sc}


JOINT_CMIN = 0.2          # ส่วนของเอว/ขาตั้งที่เหลือใต้ชิ้นที่เชื่อมชน คิดอย่างน้อยเท่านี้ของความสูงเอว (ค่าของโปรแกรมเอง)


def _joints(m: Model, inner: bool = True) -> int:
    """รุ่น 2.77: รอยต่อของชิ้นที่เอว/ขาตั้งงอได้กับชิ้นอื่นที่มาพบกัน (เรียกหลัง _inner_members) — คืนจำนวนสปริงรอยต่อ

    ชิ้นที่เอว/ขาตั้งงอได้ (B) มีมุมบิดและมุมหมุนดัดเป็นของตัวเอง (Beam.own) ผูกกับพื้นด้วยการเคลื่อนที่และสปริงของเอวตลอดแนวเท่านั้น
    โมเมนต์จากชิ้นอื่นที่จุดต่อจึงเข้า B ไม่ได้เลยถ้าไม่กำหนดรอยต่อ: คานยื่นข้างกลายเป็นข้อหมุนที่โคน (เทียบโมเดลแผ่นของโปรแกรมเอง:
    ปลายคานยื่นตกมากเกิน 1.6–5 เท่า · ส่วนกติการุ่น 2.75 ที่ผูกแน่นทั้งก้อน ต่ำกว่าโมเดลแผ่น 57–95 %) และโมเมนต์จากขายึดที่ต่อด้วยตัวต่อแข็ง
    (แขนคันลาก หูยก บานพับ) ไม่เข้าความแข็งดัดของคาน ไปลงที่แผ่นพื้นแทน — กติกาที่จุดต่อ แยกตามชนิดของชิ้นที่มาพบ:

    1. ตัวต่อแข็ง (ขายึด หูยก บานพับ คานยาวที่ซ้อนใต้คานขวาง): ชิ้นส่วนนั้นจับหน้าตัดของ B ทั้งก้อน — ที่จุดต่อนั้นมุมบิดและมุมหมุนดัด
       ของ B ใช้มุมหมุนของจุดต่อ (เหมือนรุ่น 2.75 เฉพาะจุดนั้น) และยึดการบิดงอของ B ที่จุดนั้น (Model.hold_warp ทุกชุดจุดรองรับ)
       เทียบโมเดลแผ่นของโปรแกรมเอง (ขายึดเชื่อมกับเอวตลอดความสูง รับโมเมนต์ 1 kN·ม. ราง 3 ขนาด): ระยะเคลื่อนของปลายขายึดต่ำกว่าโมเดลแผ่น
       6–14 % · ถ้าไม่ยึดการบิดงอ สูงกว่า 36–282 % · ถ้าไม่มีกติกาข้อนี้เลย สูงกว่าร้อยเท่า · รุ่น 2.75 ต่ำกว่า 32–46 %
    2. ชิ้นที่ไม่ขนานกับ B (A: ปลายคานขวาง คานยื่นข้าง เสา ชิ้นที่ตัดผ่าน):
       · มุมบิดของ B — สปริงหมุนของรอยต่อ: ของจริงรอยเชื่อมบังคับเอวของ B ช่วงความลึกของ A ให้หมุนตามปลาย A ส่วนเอวที่เหลือใต้ A
         (สูง c = ความสูงเอว − ความลึกของ A) งอแบบคานยื่นจากขอบล่างของรอยเชื่อมลงไปถึงปีกล่าง/ขานอน:
             k = 3·D·b·h²/c³ = k_เอว·b·(h/c)³     (N·มม./เรเดียน ระหว่างมุมหมุนของปลาย A รอบแกน B กับมุมบิดของ B)
             b = ความกว้างของ A (ไม่คิดว่าแรงกระจายออกข้าง — ออกทางปลอดภัย) · c ไม่น้อยกว่า JOINT_CMIN × h (ค่าของโปรแกรมเอง)
         หนึ่งสปริงต่อ (จุดต่อ, ชิ้น B, ชิ้น A) ใช้ทั้งปลายชิ้นและชิ้นที่ตัดผ่าน (ของจริงชิ้นหนึ่งต้องถูกตัดแล้วเชื่อมสองข้าง)
       · มุมหมุนดัดในระนาบเอวของ B (รอบแกนดัดหลัก บิต 4) ใช้มุมหมุนของจุดต่อ เมื่อ A เป็นชิ้นธรรมดา (มุมหมุนตามจุดต่อ): เอวแข็งในระนาบตัวเอง
         การบิดของ A จึงต่อกับความลาดของ B ตรง ๆ · ถ้า A เป็นชิ้นเอวงอได้ด้วย สองทิศนี้ต่อกันด้วยสปริงของทั้งสองชิ้นอยู่แล้ว
       · มุมหมุนรอบแกนตั้งของ B (บิต 2) ปล่อยไว้: ลองผูกแล้วแข็งเกิน (ปลายคานขวางเชื่อมชนเอว ระยะยุบต่ำกว่าโมเดลแผ่น 16–23 %)
    3. ชิ้นที่ต่อเป็นแนวเดียวกับ B แต่เป็นคนละชิ้น (เปลี่ยนหน้าตัด ช่วงเสริม): มุมหมุนดัดทั้งสองแกนใช้มุมหมุนของจุดต่อ = ความลาดต่อเนื่อง
       (ถ้าปล่อยไว้ รอยต่อนั้นจะเป็นข้อหมุน)
    ปิดสวิตช์ LEG_FLEX หรือ inner = False = ไม่ทำอะไร (โมเดลแบบรุ่น 2.75 ผูกแน่นอยู่แล้ว) · ทั้งหมดเป็นข้อสมมติของโปรแกรม
    เทียบแล้วกับโมเดลแผ่นของโปรแกรมเอง (ข้อ 1 ขายึดบนราง · ข้อ 2 ปลายคานขวางและคานยื่นข้าง · ข้อ 3 รางสองความหนาต่อกัน) ยังไม่ได้ทวนกับผลวัดจริง
    """
    from . import elements as el, warp as wp
    m.joints = []
    if not (inner and el.LEG_FLEX):
        return 0
    X = m.coords
    at: dict = {}
    linked = set()
    for i, b in enumerate(m.beams):
        if b.rigid:
            linked.update((b.n1, b.n2))
            continue
        d = X[b.n2] - X[b.n1]
        d = d / np.linalg.norm(d)
        for e, nd in enumerate((b.n1, b.n2)):
            at.setdefault(nd, []).append((i, e, d))

    def release(i: int, e: int, bits: int) -> None:
        o = list(m.beams[i].own)
        o[e] &= ~bits
        m.beams[i].own = tuple(o)

    for nd in linked:                                # ข้อ 1
        for i, e, _d in at.get(nd, ()):
            b = m.beams[i]
            if b.own[e]:
                release(i, e, 7)
                if b.warp and b.mem >= 0:
                    m.hold_warp(b.mem, nd, "*")
    seen, held = set(), []
    for nd, lst in at.items():
        for ib, eb, db in lst:
            B = m.beams[ib]
            if not B.own[eb]:
                continue
            lf = wp.leg_flex(B.sec) if (B.own[eb] & 1 and B.kth > 0 and B.mem >= 0) else None
            hold = 0
            for ia, ea, da in lst:
                A = m.beams[ia]
                if ia == ib:
                    continue
                if abs(float(da @ db)) > 0.9:
                    # ข้อ 3: ต่อออกไปคนละทางจากจุดต่อ (ไม่ใช่สองชิ้นที่ทับแนวกัน) และเป็นคนละชิ้น
                    if (float(da @ db) > 0) == (ea != eb) and (A.mem < 0 or A.mem != B.mem):
                        hold |= 6
                    continue
                if not A.own[ea]:
                    hold |= 4                        # ข้อ 2: มุมหมุนดัดในระนาบเอว
                if lf is None:
                    continue
                key = (nd, B.mem, A.mem if A.mem >= 0 else ("s", id(A.sec)))
                if key in seen:
                    continue
                seen.add(key)
                hw = float(lf["hw"])
                c = max(hw - float(A.sec.h), JOINT_CMIN * hw)
                m.joints.append((int(nd), ia, ib, B.kth * float(A.sec.b) * (hw / c) ** 3))
            if hold:
                held.append((ib, eb, hold))
    for i, e, bits in held:
        release(i, e, bits)
    return len(m.joints)


def build(spec: dict, inner_dofs: bool = True):
    """สร้างโมเดลไฟไนต์เอลิเมนต์ของแบบ · inner_dofs = False: ไม่ใช้กติการุ่น 2.77 ของคาน (เอว/ขาตั้งงอได้ การบิดงอของปีก ศูนย์เฉือนของรางซ้อน)
    = โมเดลแบบรุ่น 2.75 ที่ไฟล์ CalculiX แทนได้ — ใช้ตอนเทียบกับ CalculiX และตอนส่งออกไฟล์ .inp เท่านั้น"""
    s_nom = normalize(spec)
    s = apply_asbuilt(s_nom)           # ความหนา/รัศมี/การเชื่อมที่วัดจากของจริง (2.12 B6) — แบบที่กรอกคงเดิม
    kind = s["kind"]
    mats = _mats(s)
    L, W, h = s["L"], s["W"], s["mesh"]
    tf = float(s["floor"]["t"])
    cm_sec = sx.parse(s["cross"]["sec"])
    cm_x = _cross_positions(s)
    rl = s["rails"]
    rail_sec = sx.parse(rl["sec"])
    if float(rl["spacing"]) / 2 > W / 2 + 1e-6:
        raise ValueError("ระยะห่างคานยาวมากกว่าความกว้างพื้น")
    ry = rail_y(s)
    rx0, rx1 = float(rl.get("x0", 0)), float(rl.get("x1", L))
    stacked = bool(rl.get("stacked", True))

    xpts = [0, L, rx0, rx1, *cm_x]
    # คานขวางล่าง: อยู่ระดับเดียวกับคานยาว ยึดระหว่างคานยาวสองเส้น และรับคานยาวคู่ในจากด้านล่าง (มีได้เมื่อคานขวางบนวางซ้อนบนคานยาว)
    lower = s.get("lower") if (s.get("lower") or {}).get("sec") and (s.get("lower") or {}).get("x") and stacked else None
    low = {}                                                 # ตำแหน่ง → หน้าตัด (secs = ขนาดรายตัวจากแบบที่นำเข้า ถ้าต่างกัน)
    if lower:
        secs = lower.get("secs") if len(lower.get("secs") or []) == len(lower["x"]) else None
        for k, v in enumerate(lower["x"]):
            low.setdefault(min(max(float(v), rx0), rx1), (secs[k] if secs else None) or lower["sec"])
    xpts += list(low)
    ypts = [-W / 2, W / 2, 0, -ry, ry]
    more = cross_more(s)                                     # คานขวางเพิ่มเฉพาะตัว (รุ่น 2.36)
    xpts += [float(it["x"]) for it in more]
    ribs = floor_ribs(s)                                     # กระดูกพื้นตามยาว (รุ่น 2.36)
    for it in ribs:
        xpts += [float(it["x0"]), float(it["x1"])]
        ypts += [0.0] if float(it["y"]) < 0.5 else [-float(it["y"]), float(it["y"])]
    sub = s.get("sub") if kind == "dump" and isinstance(s.get("sub"), dict) else None
    if sub:                                                  # ช่วงที่เฟรมล่างรองรับคานยาว (ดั้มพ์ — รุ่น 2.36)
        xpts += [float(sub["x0"]), float(sub["x1"])]
    inner = s.get("inner") if (s.get("inner") or {}).get("sec") else None
    if inner:
        yi = float(inner["spacing"]) / 2
        ypts += [-yi, yi]
    if kind in ("dump", "trailer"):
        xpts.append(L / 2)    # กรณี "ของอยู่ครึ่งท้าย" แผ่จาก L/2: ต้องมีเส้นกริดที่ L/2 น้ำหนักจึงลงครบพอดี
    patches = []            # (ชื่อ, กก., x0, x1, y0, y1)

    def patch(name, kg, xc, yc, a, b):
        x0, x1 = max(0, xc - a / 2), min(L, xc + a / 2)
        y0, y1 = max(-W / 2, yc - b / 2), min(W / 2, yc + b / 2)
        if x1 - x0 < 1 or y1 - y0 < 1:
            # วางนอกพื้นทั้งชิ้น: เดิมเส้นกริดยืดพื้นออกไปเกินจริง และน้ำหนักหายไปจากกรณีโหลดโดยไม่มีใครรู้
            what = ("ของหนักชิ้นเดียว" if name == "point" else f"ของทดสอบชิ้นที่ {int(name[4:]) + 1}"
                    if name.startswith("test") else f"ของหนักชิ้นที่ {int(name[6:]) + 1}" if kind == "dump"
                    else f"พาเลทใบที่ {int(name[6:]) + 1}")
            raise ValueError(f"{what} (ศูนย์ x={xc:,.0f} y={yc:,.0f} มม.) อยู่นอกพื้นยาว {L:,.0f} กว้าง {W:,.0f} มม."
                             " — ย้ายให้อยู่บนพื้น")
        xpts.extend([x0, x1]); ypts.extend([y0, y1])
        patches.append((name, float(kg), x0, x1, y0, y1))

    lift = s.get("lift") if kind == "dump" else None
    # จุดยึดกับแชสซี (พื้นเรียบ) · ฐานรองเป็นจุด (ดั้มพ์ ไม่บังคับ — ว่าง = นั่งบนเฟรมล่างตลอดแนว) (2.12 A16)
    mounts = s.get("mounts") if kind in ("flat", "dump") and (s.get("mounts") or {}).get("x") else None
    chassis = s.get("chassis") if kind == "flat" and mounts and s.get("chassis") else None
    tow = s.get("tow") if kind == "trailer" else None
    if lift:
        xpts += [float(lift["hinge_x"]), float(lift["cyl_x"])]
        ypts += [float(v) for v in lift.get("cyl_y", [0])]
    if mounts and mounts.get("x"):
        xpts += [float(v) for v in mounts["x"]]
    hang_x = []
    if tow:
        ax, dx = float(tow["axle_x"]), float(tow.get("hanger_dx", 0))
        hang_x = sorted({ax - dx, ax + dx})
        equalizer = bool(tow.get("equalizer")) and len(hang_x) == 2
        xpts += hang_x + [float(tow.get("attach_x", 0))] + ([ax] if equalizer else [])
        xc, xa = float(tow["coupling_x"]), float(tow.get("attach_x", 0))
        if xa > 1 and tow.get("lap_x") is not None:
            if float(tow["lap_x"]) > 1:
                xpts += [float(tow["lap_x"])]
            xpts += [float(v) for v in (tow.get("clamp_x") or []) if float(v) <= xa]      # แผ่นประกบ = จุดยึดกับโครงบน
        elif xa > 1:                  # คันลากลอดใต้คานขวางหน้า
            ypts += [ry * (0 - xc) / (xa - xc), -ry * (0 - xc) / (xa - xc)]
    pt = s.get("point")
    if pt and float(pt.get("kg", 0)) > 0:
        # วางกลางช่องระหว่างคานขวาง และกึ่งกลางระหว่างคานยาวกับขอบ — จุดที่พื้นอ่อนที่สุด
        mid = len(cm_x) // 2
        bay = (cm_x[mid - 1] + cm_x[mid]) / 2 if len(cm_x) > 1 else L / 2
        px = float(pt.get("x", bay))
        py = float(pt.get("y", 0.0))
        patch("point", pt["kg"], px, py, float(pt.get("a", 200)), float(pt.get("b", 200)))
    # พื้นเรียบ: ไม่ได้กรอกพาเลท = พาเลทมาตรฐาน 1.2 × 1.0 ม. วางเต็มความยาว (กรณีตัดสิน "พาเลท" 2.12 A15)
    pals = s.get("pallets") or (default_pallets(s) if kind == "flat" else [])
    for i, p in enumerate(pals):
        patch(f"pallet{i}", p["kg"], float(p["x"]), float(p.get("y", 0)), float(p["a"]), float(p["b"]))
    # ทดสอบบรรทุกจริง (2.12 B3): ของที่วางตอนทดสอบ ตามตำแหน่งและขนาดฐานจริง (ถุงทราย พาเลท แผ่นรองของชิ้นเดียว)
    test = s.get("test") if isinstance(s.get("test"), dict) else None
    for i, p in enumerate((test or {}).get("loads") or []):
        patch(f"test{i}", float(p["kg"]), float(p["x"]), float(p.get("y") or 0), float(p["a"]), float(p["b"]))
    sides = s.get("sides") if s.get("sides") and float(s["sides"].get("h", 0)) > 0 else None
    post_x = []
    if sides and sides.get("post") and float(sides.get("post_pitch", 0)) > 0:
        n = max(1, round(L / float(sides["post_pitch"])))
        post_x = [L * k / n for k in range(n + 1)]
        xpts += post_x
    bx = box_model(s)                     # ผนังตู้หางลาก (2.13): เสาต้องอยู่บนเส้นกริด
    box_px = _box_post_x(L, bx["pitch"]) if bx else []
    xpts += box_px

    xs, ys = _lines(xpts, h), _lines(ypts, h)
    nx, ny = len(xs), len(ys)
    if nx * ny > 12000:
        raise ValueError("Mesh ละเอียดเกินไปสำหรับขนาดนี้ — เพิ่มขนาด Mesh")
    ix = {round(float(v), 3): i for i, v in enumerate(xs)}
    iy = {round(float(v), 3): j for j, v in enumerate(ys)}

    def _at(tab, arr, v):
        # รุ่น 2.70: ตำแหน่งบังคับสองค่าที่ห่างกันไม่ถึง 1 มม. (เช่น คานขวางที่ 833.333 กับหูยกที่ 833) ใช้เส้นกริดเดียวกัน
        # เดิมค่าที่สองหาเส้นกริดไม่เจอ การวิเคราะห์ล้มพร้อมข้อความว่า "ตำแหน่งอาจอยู่นอกพื้น" ซึ่งไม่ใช่สาเหตุ
        k = tab.get(round(float(v), 3))
        if k is None:
            k = int(np.argmin(np.abs(arr - float(v))))
            if abs(float(arr[k]) - float(v)) > GRID_SNAP:
                raise KeyError(float(v))
        return k
    I = lambda x: _at(ix, xs, x)
    J = lambda y: _at(iy, ys, y)

    m = Model()
    fm = mats[s["floor"]["mat"]]
    floor_structural = bool(s["floor"].get("structural", True))
    if not floor_structural:          # พื้นไม่ได้เชื่อมติดโครง: ส่งน้ำหนักลงคานได้ แต่ไม่ช่วยรับแรงดัด
        fm = dict(fm, E=fm["E"] * 0.01)
    N = np.array([[m.node(x, y, 0.0) for y in ys] for x in xs])
    floor_ids = np.zeros((nx - 1, ny - 1), int)
    for i in range(nx - 1):
        for j in range(ny - 1):
            floor_ids[i, j] = m.shell(N[i, j], N[i + 1, j], N[i + 1, j + 1], N[i, j + 1], tf, fm, "floor")

    # แผ่นพื้นกับคานใต้พื้น (2.12 A13): เชื่อมตลอดแนว = คานใช้จุดต่อเดียวกับแผ่น (เหมือนเดิมทุกตัวเลข)
    # เชื่อมเป็นช่วง/ไม่เชื่อม = คานมีจุดต่อของตัวเองใต้แผ่น ต่อกับแผ่นด้วยสปริงแนวดิ่ง (แผ่นวางบนคาน) ยกเว้นจุดที่เชื่อม
    # จุดที่คานตัดกันและจุดต่อคาน (ตัวต่อแข็งเกร็ง) เชื่อมเสมอ — แผ่นจึงไม่ลอยไถลในระนาบ
    cm_i = [I(x) for x in cm_x]
    jr = [J(-ry), J(ry)]
    ir0, ir1 = I(rx0), I(rx1)
    weld = s["floor"]["weld"]
    welded = None if weld == "continuous" else _weld_nodes(s, {
        "xs": xs, "ys": ys, "I": I, "J": J, "cm_i": cm_i, "jr": jr, "ir": (ir0, ir1), "ry": ry, "stacked": stacked,
        "inner_y": (float(inner["spacing"]) / 2 if inner else None), "low": list(low), "lift": lift,
        "tow": s.get("tow") if kind == "trailer" else None, "more": more, "ribs": ribs})
    shadow: dict = {}

    def B(i, j) -> int:
        """จุดต่อของคานใต้แผ่นที่ตำแหน่งกริด (i, j): จุดเดียวกับแผ่นถ้าเชื่อม · จุดใต้แผ่นที่วางบนคานถ้าไม่เชื่อม"""
        if welded is None or (i, j) in welded:
            return int(N[i, j])
        n = shadow.get((i, j))
        if n is None:
            n = shadow[(i, j)] = m.node_new(*m.xyz[int(N[i, j])])
            m.spring(int(N[i, j]), "z", K_BEAR, other=n)
        return n

    # คานขวางใต้พื้น (เชื่อมติดพื้นตลอดแนว)
    cmat = mats[s["cross"].get("mat", "SS400")]
    cm_off = (0.0, 0.0, -(tf / 2 + cm_sec.z_top))
    j0, j1 = (J(-ry), J(ry)) if s["cross"].get("between_rails") else (0, ny - 1)
    for i in cm_i:
        for j in range(j0, j1):
            m.beam(B(i, j), B(i, j + 1), cm_sec, cmat, "cross", off=cm_off)
    # แนวรองรับแผ่นพื้นตามขวาง: (เส้นกริด i, ช่วง y ที่มีคานจริง) — ใช้หาช่องแผ่นพื้นเมื่อโครงไม่เป็นตารางเต็ม
    y_in, y_out, y_full = [(-ry, ry)], [(-W / 2, -ry), (ry, W / 2)], [(-W / 2, W / 2)]
    xsup = [(i, y_in if s["cross"].get("between_rails") else y_full) for i in cm_i]
    cm_mid = list(cm_i)                                      # คานขวางที่พาดระหว่างคานยาว (ตรวจแอ่นกลางช่วง)
    cm_tip = [] if s["cross"].get("between_rails") else list(cm_i)      # คานขวางที่ยื่นเลยคานยาว (ตรวจปลายตก)
    for it in more:
        ms_, mm_ = sx.parse(it["sec"]), mats[it.get("mat") or s["cross"].get("mat", "SS400")]
        i = I(it["x"])
        segs = {"full": [(0, ny - 1)], "in": [(J(-ry), J(ry))], "out": [(0, J(-ry)), (J(ry), ny - 1)]}[it["span"]]
        for a_, b_ in segs:
            for j in range(a_, b_):
                m.beam(B(i, j), B(i, j + 1), ms_, mm_, "cross", off=(0.0, 0.0, -(tf / 2 + ms_.z_top)))
        xsup.append((i, {"full": y_full, "in": y_in, "out": y_out}[it["span"]]))
        if it["span"] != "out" and i not in cm_mid:
            cm_mid.append(i)
        if it["span"] != "in" and i not in cm_tip:
            cm_tip.append(i)

    # คานขอบพื้น
    edge = s.get("edge")
    if edge and (edge.get("sec") or edge.get("front") or edge.get("rear")):
        em = mats[edge.get("mat", "SS400")]
        es = sx.parse(edge["sec"]) if edge.get("sec") else None
        for j in (0, ny - 1):
            if es is None or (abs(abs(ys[j]) - ry) < 1 and not stacked):
                continue                      # ไม่มีคานขอบข้าง หรือคานยาวอยู่ที่ขอบอยู่แล้ว
            for i in range(nx - 1):
                m.beam(B(i, j), B(i + 1, j), es, em, "edge", off=(0.0, 0.0, -(tf / 2 + es.z_top)))
        for i, key in ((0, "front"), (nx - 1, "rear")):
            if i in cm_i or not (edge.get(key) or es):
                continue
            ends = sx.parse(edge[key]) if edge.get(key) else es       # คานปิดหัว/ท้ายคนละหน้าตัดได้
            for j in range(ny - 1):
                m.beam(B(i, j), B(i, j + 1), ends, em, "edge", off=(0.0, 0.0, -(tf / 2 + ends.z_top)))

    # คานกลางใต้พื้น (ตามยาว กึ่งกลางความกว้าง) เชื่อมติดพื้นและคานขวาง
    spine = s.get("spine")
    if spine and spine.get("sec"):
        ss, sm = sx.parse(spine["sec"]), mats[spine.get("mat", "SS400")]
        jc = J(0)
        for i in range(nx - 1):
            m.beam(B(i, jc), B(i + 1, jc), ss, sm, "spine", off=(0.0, 0.0, -(tf / 2 + ss.z_top)))

    # คานยาวคู่ในใต้พื้น (ซ้าย-ขวาของคานกลาง) เชื่อมติดพื้นและคานขวางเหมือนคานกลาง
    if inner:
        ns, nm = sx.parse(inner["sec"]), mats[inner.get("mat", "SS400")]
        for y in (-yi, yi):
            jc = J(y)
            for i in range(nx - 1):
                m.beam(B(i, jc), B(i + 1, jc), ns, nm, "inner", off=(0.0, 0.0, -(tf / 2 + ns.z_top)))

    # กระดูกพื้นตามยาว (รุ่น 2.36): แนวเดียวกลางพื้นหรือคู่ซ้าย-ขวา ยาวเฉพาะช่วง x0–x1 เชื่อมติดพื้นเหมือนคานกลาง
    rib_lines: list = []                                     # (เส้นกริด j, i เริ่ม, i สิ้นสุด)
    for it in ribs:
        rs_, rm_ = sx.parse(it["sec"]), mats[it.get("mat", "SS400")]
        i0_, i1_ = I(it["x0"]), I(it["x1"])
        for y in ([0.0] if float(it["y"]) < 0.5 else [-float(it["y"]), float(it["y"])]):
            jc = J(y)
            for i in range(i0_, i1_):
                m.beam(B(i, jc), B(i + 1, jc), rs_, rm_, "rib", off=(0.0, 0.0, -(tf / 2 + rs_.z_top)))
            rib_lines.append((jc, i0_, i1_))

    # คานยาว
    rmat = mats[rl.get("mat", "SS400")]
    if stacked:
        zr = -(tf / 2 + cm_sec.h + rail_sec.z_top)
        RN = {j: {i: m.node(xs[i], ys[j], zr) for i in range(ir0, ir1 + 1)} for j in jr}
        for j in jr:
            for i in range(ir0, ir1):
                m.beam(RN[j][i], RN[j][i + 1], rail_sec, rmat, "rail")
            for i in cm_i:
                if ir0 <= i <= ir1:
                    m.link(N[i, j], RN[j][i], rmat)
        rail_off = (0.0, 0.0, 0.0)
    else:
        zr = -(tf / 2 + rail_sec.z_top)
        RN = {j: {i: B(i, j) for i in range(ir0, ir1 + 1)} for j in jr}
        rail_off = (0.0, 0.0, zr)
        for j in jr:
            for i in range(ir0, ir1):
                m.beam(RN[j][i], RN[j][i + 1], rail_sec, rmat, "rail", off=rail_off)
    rail_beams = [k for k, b in enumerate(m.beams) if b.group == "rail"]
    if lower:
        lm = mats[lower.get("mat", "SS400")]
        j0, j1 = jr
        hold = [J(-yi), J(yi)] if inner else []              # จุดที่คานยาวคู่ในนั่งอยู่
        for x, sec_ in sorted(low.items()):
            ls = sx.parse(sec_)
            zl = zr + rail_sec.z_top - ls.z_top              # ผิวบนเสมอผิวบนคานยาว
            i = I(x)
            line = [RN[j0][i]] + [m.node(xs[i], ys[j], zr) for j in range(j0 + 1, j1)] + [RN[j1][i]]
            for a, b in zip(line, line[1:]):
                m.beam(a, b, ls, lm, "lower", off=(0.0, 0.0, zl - zr))
            for j in hold:
                m.link(N[i, j], line[j - j0], rmat)

    # ฝาข้าง หน้าโปร (เชื่อมติดพื้น) — ฝาที่เปิดได้ไม่คิดเป็นโครงสร้าง ใส่เป็นน้ำหนักอย่างเดียว
    tail_mass = 0.0
    side_ids: dict[int, list] = {}
    zs = None

    def wall(nodes_line, hgt, t, mat, group, top, sign_normal):
        """สร้างผนังตั้งจากแนวจุดต่อขอบพื้น คืนตารางจุดต่อ [แนว][ชั้น z]"""
        nonlocal zs
        zl = _lines([0, hgt], h)
        rows = [[n] + [m.node(*(m.xyz[n][:2]), z) for z in zl[1:]] for n in nodes_line]
        ids = []
        for a in range(len(rows) - 1):
            for k in range(len(zl) - 1):
                q = (rows[a][k], rows[a + 1][k], rows[a + 1][k + 1], rows[a][k + 1])
                ids.append(m.shell(*(q if sign_normal > 0 else q[::-1]), t, mat, group))
        if top:
            ts = sx.parse(top)
            for a in range(len(rows) - 1):
                m.beam(rows[a][-1], rows[a + 1][-1], ts, mat, "top")
        return rows, ids, zl

    side_rows = {}
    if sides:
        smat = mats[sides.get("mat", "SS400")]
        if sides.get("structural", True):
            for j, sgn in ((0, -1), (ny - 1, 1)):
                rows, ids, zs = wall([N[i, j] for i in range(nx)], float(sides["h"]), float(sides["t"]),
                                     smat, "side", sides.get("top"), sgn)
                side_rows[j], side_ids[j] = rows, ids
                if post_x:
                    ps = sx.parse(sides["post"])
                    for x in post_x:
                        col = rows[I(x)]
                        for k in range(len(col) - 1):
                            m.beam(col[k], col[k + 1], ps, smat, "post", up=(1.0, 0.0, 0.0),
                                   off=(0.0, sgn * ps.b / 2, 0.0))
        else:
            # ฝาเปิดได้: น้ำหนักจากแบบ/ที่ชั่ง (sides.kg) ถ้ามี ไม่งั้นประมาณจากแผ่นฝา + โครงฝา 25 %
            kg = (float(sides["kg"]) if sides.get("kg") not in (None, "")
                  else 2 * L * float(sides["h"]) * float(sides["t"]) * smat["rho"] * 1000 * 1.25)
            for j in (0, ny - 1):
                for i in range(nx):
                    m.extra_mass.append((int(N[i, j]), kg / 1000 / (2 * nx)))
    front = s.get("front")
    if front and float(front.get("h", 0)) > 0:
        fmat = mats[front.get("mat", "SS400")]
        rows, _, _ = wall([N[0, j] for j in range(ny)], float(front["h"]), float(front["t"]),
                          fmat, "front", front.get("top"), -1)
    tail = s.get("tail")
    if tail and float(tail.get("h", 0)) > 0:
        tail_mass = (float(tail["kg"]) if tail.get("kg") not in (None, "")
                     else W * float(tail["h"]) * float(tail["t"]) * 7850e-9 * 1.3)
        for j in range(ny):
            m.extra_mass.append((int(N[nx - 1, j]), tail_mass / 1000 / ny))

    box_info = _box_walls(m, s, bx, N, xs, ys, I, h, mats, box_px) if bx else None

    # คันลากของหางลาก
    coupling = None
    hot_nodes: list[int] = []
    if tow:
        ds = sx.parse(tow["drawbar"])
        dm = mats[tow.get("mat", "SS400")]
        xc, xa = float(tow["coupling_x"]), float(tow.get("attach_x", 0))
        zd = -(tf / 2 + (rail_sec.h if not stacked else cm_sec.h + rail_sec.h) + ds.z_top)
        coupling = m.node(xc, 0.0, zd)
        lap = float(tow["lap_x"]) if tow.get("lap_x") is not None and xa > 1 else None
        if lap is not None and abs(lap) <= 1.0:                 # หักมุมตรงหน้าตู้พอดี
            lap = 0.0
        end = lap if lap is not None else xa                    # ปลายช่วงแขนเฉียง
        tie_end = tow_tie_end(tow) if lap is not None else xa   # ยึดกับโครงบนถึงแผ่นประกบตัวท้าย (ไม่กรอก = ตลอดช่วงที่แนบ)
        x0 = max(lap, 0.0) if lap is not None else 0.0          # จุดที่แขนมาถึงหน้าตู้/แนวคานยาว (ตำแหน่งคานขวางหน้าของโครงคันลาก)
        arm_y = (lambda x: ry * (x - xc) / (end - xc)) if end - xc > 1 else (lambda x: 0.0)
        braces = [(bx, sec_) for bx, sec_ in tow_braces(tow) if xc + 1 < bx < end - 1] if xa > 1 else []
        # จุดที่โครงคันลากยึดกับโครงบน ใช้รายงานแรงที่รอยต่อ: ("link", ตัวต่อ, x, y) หรือ ("bolt", จุดต่อฝั่งคันลาก, x, y)
        tie_links: list[tuple] = []
        # มีแผ่นประกบ = ยึดด้วยสลักเกลียว: รับแรงที่ผิวสัมผัสจุดเริ่มแนบและที่แผ่นประกบแต่ละชุด ส่งแรงสามทิศ ไม่ส่งโมเมนต์
        clamps = sorted({float(v) for v in (tow.get("clamp_x") or []) if float(v) <= xa + 0.5}) if lap is not None else []
        bolted = bool(clamps)
        is_clamp = lambda x: any(abs(x - v) < 0.5 for v in clamps)

        def seat(x, y):
            """จุดที่คันลากยึดกับโครง: คานยาววางใต้คานขวาง (stacked) = ยึดที่ระดับคานยาว (ใต้ท้องคานยาว/คานขวางล่าง) ไม่ใช่ที่แผ่นพื้น"""
            n_ = m.find(x, y, zr) if stacked else None
            return n_ if n_ is not None else m.find(x, y, 0.0)

        def tie(x, y, top=None):
            """ยึดคันลากกับโครงบนที่ (x, y) — ไม่มีแผ่นประกบ: ยึดแข็ง · มีแผ่นประกบ: ตรงแผ่นประกบยึดสามทิศ (ไม่ส่งโมเมนต์)
            จุดอื่นของช่วงที่แนบเป็นผิวสัมผัส รับแรงกดแนวดิ่งอย่างเดียว แยกออกได้ ไม่คิดแรงเสียดทาน (รุ่น 2.32)"""
            top = seat(x, y) if top is None else top
            if top is None:
                return
            hot_nodes.append(top)
            if not bolted:
                tie_links.append(("link", m.link(m.node(x, y, zd), top, dm), float(x), float(y)))
                return
            zi = zd + ds.z_top                                   # ผิวบนคันลาก = ระนาบรอยต่อ
            na, nb = m.node_new(x, y, zi), m.node_new(x, y, zi)
            m.link(m.node(x, y, zd), na, dm)
            m.link(top, nb, dm)
            if is_clamp(x):
                for dof in ("x", "y", "z"):
                    m.spring(na, dof, TIE_K, None, nb)
                tie_links.append(("bolt", na, float(x), float(y)))
            else:
                m.contact(na, "z", TIE_K, nb)
                tie_links.append(("seat", na, float(x), float(y)))

        def path(corners):
            """จุดต่อตามแนวชิ้น: ผ่านทุกมุม แบ่งช่วงยาวไม่เกิน 2 เท่าของ Mesh"""
            out_ = []
            for a, b in zip(corners, corners[1:]):
                n = max(1, math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / (2 * h)))
                out_ += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n)]
            return out_ + [corners[-1]]

        for sgn in (-1, 1):
            # แขนเฉียงจากหัวลาก ผ่านจุดค้ำ (และแนวหน้าตู้) ถึงปลายช่วงเฉียง
            mids = sorted({bx for bx, _ in braces} | ({0.0} if xc < 0.0 < end - 1 and xa > 1 else set()))
            st = [(xc, 0.0)] + [(x, sgn * arm_y(x)) for x in mids] + [(end, sgn * ry)]
            if lap is not None:
                # แขนหักมุม: วิ่งแนบใต้คานยาวถึงจุดยึดปลาย — ยึดกับคานยาวที่จุดตารางตั้งแต่จุดเริ่มแนบถึงแผ่นประกบตัวท้าย
                run = sorted({x0, xa} | {float(x) for x in xs if x0 < x < xa})
                st += [(x, sgn * ry) for x in run if x > lap + 1e-6]
                ties = [(x, sgn * ry) for x in run if bolted or x <= tie_end + 0.5]
            else:
                ties = ([(0.0, sgn * arm_y(0.0))] if xa > 1 else []) + [(xa, sgn * ry)]
            ids = [m.node(x, y, zd) for x, y in path(st)]
            for a, b in zip(ids, ids[1:]):
                if a != b:
                    m.beam(a, b, ds, dm, "drawbar")
            for x, y in ties:
                if lap is not None:
                    tie(x, y)
                else:                                        # แขนตรง (แบบเดิม): ยึดเข้าแผ่นพื้น
                    top = m.find(x, y, 0.0)
                    if top is not None:
                        m.link(m.node(x, y, zd), top, dm)
                        hot_nodes.append(top)
        if tow.get("cross") and xa > 1:      # คานขวางใต้คานยาว รับปลายคันลาก
            cs2 = sx.parse(tow["cross"])
            line = [m.node(xa, ys[j], zd) for j in range(jr[0], jr[1] + 1)]
            for a, b in zip(line, line[1:]):
                m.beam(a, b, cs2, dm, "drawbar")
        center = sx.parse(tow["center"]) if tow.get("center") and tow.get("tongue") and stacked and xa > 1 else None
        if center:                           # คานกลางโครงบน (ระดับคานยาว ท้องเสมอท้องคานยาว) วางทับคานกลางคันลาก ต่อกับคานขวางล่างที่พาดผ่าน
            cx_ = sorted({0.0, xa} | {float(x) for x in xs if 0.0 < x < xa})
            ids = [m.node(x, 0.0, zr) for x in cx_]
            for a, b in zip(ids, ids[1:]):
                m.beam(a, b, center, dm, "drawbar", off=(0.0, 0.0, center.z_bot - rail_sec.z_bot))
            for x in (cx_[0], cx_[-1]):          # ปลายที่ไม่มีคานขวางล่างรับ: ยึดขึ้นโครงพื้น (ไม่ให้ชิ้นลอยหมุนได้)
                if not any(abs(x - lx) < 0.5 for lx in low):
                    m.link(N[I(x), J(0.0)], m.node(x, 0.0, zr), dm)
        if tow.get("tongue") and xa > 1:     # คานกลางคันลาก จากหัวลากตรงเข้าใต้ตู้
            # หน้าตัดคานกลางแยกจากแขนได้ (tongue_sec เช่น เหล็กกล่องวางนอน) · ผิวบนเสมอผิวบนแขนคันลาก (2.12)
            ts = sx.parse(tow.get("tongue_sec") or tow["drawbar"])
            t_off = (0.0, 0.0, ds.z_top - ts.z_top)
            # คานขวางล่างที่พาดทับคานกลางคันลาก (ไม่มีคานกลางโครงบน): เป็นผิวสัมผัสเมื่อยึดด้วยแผ่นประกบ
            over = [float(lx) for lx in low if 0.5 < lx < xa - 0.5 and m.find(lx, 0.0, zr) is not None] if bolted and stacked and not center else []
            stations = sorted({xc, 0.0, xa, x0} | {bx for bx, _ in braces if bx < xa - 1} | set(over)
                              | ({float(x) for x in xs if 0.0 < x < xa} if center else set()))
            ids = [m.node(x, 0.0, zd) for x, _ in path([(x, 0.0) for x in stations])]
            for a, b in zip(ids, ids[1:]):
                if a != b:
                    m.beam(a, b, ts, dm, "drawbar", off=t_off)
            if center:                       # คานกลางคันลากแนบใต้คานกลางโครงบน: ยึดถึงแผ่นประกบตัวท้ายเหมือนแขน
                for x in stations:
                    if -0.5 <= x <= (xa if bolted else tie_end) + 0.5:
                        tie(x, 0.0)
            elif lap is not None:
                for x in [0.0] + over:
                    tie(x, 0.0)
            else:
                top = m.find(0.0, 0.0, 0.0)
                if top is not None:
                    m.link(m.node(0.0, 0.0, zd), top, dm)
                    hot_nodes.append(top)
            if not tow.get("cross"):
                top = m.find(xa, 0.0, 0.0)
                if top is not None:
                    m.link(m.node(xa, 0.0, zd), top, dm)
                    hot_nodes.append(top)

        def span(x, ya, sec_txt):
            """ชิ้นขวางของโครงคันลาก ระหว่างแขนซ้าย-ขวาที่ระยะ x (ผ่านคานกลางคันลากถ้ามี) · ผิวบนเสมอผิวบนแขน"""
            bs = sx.parse(sec_txt)
            mid = m.find(x, 0.0, zd) if tow.get("tongue") else None
            line = [m.node(x, -ya, zd)] + ([mid] if mid is not None else []) + [m.node(x, ya, zd)]
            for a, b in zip(line, line[1:]):
                if a != b:
                    m.beam(a, b, bs, dm, "drawbar", off=(0.0, 0.0, ds.z_top - bs.z_top))
        for bx, sec_ in braces:              # ค้ำระหว่างแขนคันลาก (รุ่น 2.31)
            span(bx, arm_y(bx), sec_)
        if tow.get("cross_front") and xa > 1:    # คานขวางหน้าของโครงคันลาก ที่จุดซึ่งแขนมาถึงหน้าตู้/แนวคานยาว (รุ่น 2.31)
            span(x0, ry if lap is not None else arm_y(0.0), tow["cross_front"])

    # มวลที่ไม่ใช่โครงสร้าง กระจายตามพื้นที่พื้น
    area_n = np.zeros(len(m.xyz))
    dxs, dys = np.diff(xs), np.diff(ys)
    cell = np.outer(dxs, dys) / 4
    for di in (0, 1):
        for dj in (0, 1):
            np.add.at(area_n, N[di:nx - 1 + di, dj:ny - 1 + dj].ravel(), cell.ravel())
    s_place = s
    if box_info:                          # ผนังที่อยู่ในโมเดลแล้ว หักออกจากน้ำหนักตู้ที่กรอกไว้ (ไม่นับซ้ำ)
        s_place, box_info["deduct"] = _box_deduct(s, box_info["kg"]["total"])
    extra = float(s_place.get("extra_kg", 0))
    placed = _place_extra(m, s_place, N, xs, ys, area_n, RN, jr)

    # จุดรองรับ
    sup_info = {}

    def pin_plane(name, nodes):
        """กันเลื่อนในระนาบ: ตรึง x,y ที่จุดแรก และ y ที่จุดไกลสุดตามยาว"""
        a = nodes[0]
        far = max(nodes, key=lambda n: abs(m.xyz[n][0] - m.xyz[a][0]))
        m.fix(a, "x y", name)
        m.fix(far, "y", name)
        if abs(m.xyz[far][0] - m.xyz[a][0]) < 1:           # จุดรองรับอยู่แนวขวางเดียวกัน
            side = max(nodes, key=lambda n: abs(m.xyz[n][1] - m.xyz[a][1]))
            m.fix(side, "x", name)

    mount_k = None
    grip = None                                              # รุ่น 2.71: จุดที่รับแรงแนวนอนตอนเบรก/เข้าโค้ง
    if kind in ("dump", "flat"):
        if mounts:
            word = "ฐานรอง" if kind == "dump" else "จุดยึด"
            nodes = [RN[j][I(x)] for x in mounts["x"] for j in jr]
            labels = {RN[j][I(x)]: f"{word} x={float(x):.0f}" for x in mounts["x"] for j in jr}
            mount_k = float(mounts["k"]) if mounts.get("k") else None
        else:
            # เฟรมล่างสั้นกว่าคานยาวของกระบะ (sub.x0–x1): รองรับเฉพาะช่วงที่เฟรมล่างมีจริง ส่วนที่เลยไปเป็นปลายยื่น
            is0, is1 = (I(sub["x0"]), I(sub["x1"])) if sub else (ir0, ir1)
            nodes = [RN[j][i] for j in jr for i in range(max(ir0, is0), min(ir1, is1) + 1)]
            labels = {n: "นั่งบนเฟรมล่าง" for n in nodes}
        if chassis:
            # วางบนแชสซีรถ (2.12 A12): รางแชสซีใต้คานยาว รับที่เพลาหน้า-หลัง · จุดยึดต่อคานยาวกับรางแชสซีด้วยสปริงแนวดิ่ง
            # แชสซีไม่มีน้ำหนัก (รับน้ำหนักตัวเองก่อนติดกระบะแล้ว) และไม่นำมาตัดสิน
            _chassis(m, s, chassis, nodes, RN, jr, xs, ys, zr, rail_sec, mats, h, mount_k)
        else:
            for n in nodes:
                if mount_k:                                  # จุดยึดยุบได้ (ยาง/แผ่นรอง/น็อต): สปริงแนวดิ่งต่อพื้นดิน
                    m.spring(n, "z", mount_k, support="rest")
                else:
                    m.fix(n, "z", "rest")
        pin_plane("rest", nodes)
        sup_info["rest"] = {"labels": labels, "discrete": bool(mounts)}
        grip = {"mode": "mounts", "nodes": list(nodes)}
    if lift:
        ih = I(lift["hinge_x"])
        ic = I(lift["cyl_x"])
        labels = {}
        hinge = [RN[j][ih] for j in jr]
        m.fix(hinge[0], "x y z", "lift")
        m.fix(hinge[1], "x z", "lift")
        labels[hinge[0]] = labels[hinge[1]] = "บานพับท้าย"
        if kind == "dump" and hinge[0] != hinge[1]:
            grip = {"mode": "hinge", "nodes": list(hinge)}
        cyl_y = [float(v) for v in lift.get("cyl_y", [0])]
        cs = sx.parse(lift["cyl_sec"]) if lift.get("cyl_sec") else None
        if cs:
            if stacked:
                zc = -(tf / 2 + cm_sec.h + cs.z_top)
                line = [m.node(xs[ic], ys[j], zc) if j not in jr or abs(zc - zr) > 0.01 else RN[j][ic]
                        for j in range(jr[0], jr[1] + 1)]
                for a, b in zip(line, line[1:]):
                    m.beam(a, b, cs, rmat, "cyl")
                for j, n in ((jr[0], line[0]), (jr[1], line[-1])):
                    if n != RN[j][ic]:
                        m.link(n, RN[j][ic], rmat)
                cyl_nodes = [line[J(y) - jr[0]] for y in cyl_y]
            else:
                for j in range(jr[0], jr[1]):
                    m.beam(B(ic, j), B(ic, j + 1), cs, rmat, "cyl", off=(0.0, 0.0, -(tf / 2 + cs.z_top)))
                cyl_nodes = [B(ic, J(y)) for y in cyl_y]
        else:
            # ไม่มีคานรับหัวกระบอก: ยกที่คานยาว หรือที่กระดูกพื้นตามยาว/คานขวางที่ผ่านจุดนั้น (ชุดยกแบบกรรไกรยึดกับคานรับชุดยก)
            on_beam = lambda j_: ic in cm_i or any(i_ == ic for i_, _ in xsup) or any(jl == j_ and a_ <= ic <= b_ for jl, a_, b_ in rib_lines)
            cyl_nodes = [RN[J(y)][ic] if J(y) in jr else (B(ic, J(y)) if on_beam(J(y)) else int(N[ic, J(y)])) for y in cyl_y]
        for n in cyl_nodes:
            m.fix(n, "z", "lift")
            labels[n] = "หัวกระบอก"
        sup_info["lift"] = {"labels": labels, "discrete": True}
    if tow:
        labels = {coupling: "หัวลาก (ลูกบอล)"}
        m.fix(coupling, "x y z", "tow")
        ax = float(tow["axle_x"])
        if equalizer:
            # เพลาคู่มีโตงเตง: หูแหนบต่อคานยาวสามจุด (หูหน้า · โตงเตงกลาง · หูหลัง) แหนบสองตับแบ่งแรงลงปลายเท่ากัน
            # และโตงเตงทำให้สองเพลารับเท่ากัน แรงเข้าคานยาวจึงเป็น 1 : 2 : 1 เสมอ — จำลองเป็นคานกระดกสองชั้น
            ze = zr - rail_sec.z_bot - 150.0
            h0, h1 = hang_x
            for j in jr:
                mids = []
                for k, (xa_, xb_) in enumerate(((h0, ax), (ax, h1))):      # คานกระดกแทนแหนบแต่ละตับ
                    zk = ze - 40.0 * k
                    e = [m.node(x, ys[j], zk) for x in (xa_, (xa_ + xb_) / 2, xb_)]
                    m.link(e[0], e[1], rmat)
                    m.link(e[1], e[2], rmat)
                    m.strut(RN[j][I(xa_)], e[0], rmat)
                    m.strut(RN[j][I(xb_)], e[2], rmat)
                    m.fix(e[1], "x y rx rz", "tow")
                    mids.append(e[1])
                t = [m.node(x, ys[j], ze - 220.0) for x in ((h0 + ax) / 2, ax, (ax + h1) / 2)]
                m.link(t[0], t[1], rmat)
                m.link(t[1], t[2], rmat)
                m.strut(mids[0], t[0], rmat)
                m.strut(mids[1], t[2], rmat)
                m.fix(t[1], "x y z rx rz", "tow")
                labels[t[1]] = "ชุดเพลา"
                hot_nodes += [RN[j][I(h0)], RN[j][I(ax)], RN[j][I(h1)]]
        elif len(hang_x) == 2:
            # แหนบ/คานถ่วงน้ำหนักเฉลี่ยแรงลงขาแขวนหน้า-หลังเท่ากัน: จำลองเป็นคานกระดกหมุนรอบศูนย์ชุดเพลา
            ze = zr - rail_sec.z_bot - 150.0
            for j in jr:
                e = [m.node(x, ys[j], ze) for x in (hang_x[0], ax, hang_x[1])]
                m.link(e[0], e[1], rmat)
                m.link(e[1], e[2], rmat)
                m.strut(RN[j][I(hang_x[0])], e[0], rmat)
                m.strut(RN[j][I(hang_x[1])], e[2], rmat)
                m.fix(e[1], "x y z rx rz", "tow")
                labels[e[1]] = "ชุดเพลา"
                hot_nodes += [RN[j][I(hang_x[0])], RN[j][I(hang_x[1])]]
        else:
            for j in jr:
                m.fix(RN[j][I(ax)], "z", "tow")
                labels[RN[j][I(ax)]] = "ชุดเพลา"
        m.fix(RN[jr[0]][I(hang_x[-1])], "y", "tow")
        sup_info["tow"] = {"labels": labels, "discrete": True}
        grip = {"mode": "tow", "nodes": [RN[j][I(x)] for j in jr for x in hang_x], "coupling": coupling}

    # จุดต่อแข็งเกร็งที่ลงแผ่นพื้นจุดเดียว (คานขวางนั่งบนคานยาว คานยาวคู่ในนั่งบนคานขวางล่าง ปลายคันลาก)
    # ความเค้นแผ่นรอบจุดนี้โตไม่หยุดเมื่อ Mesh ละเอียดขึ้น — ไม่นำมาตัดสิน (รัศมีคงที่ LINK_R) แต่รายงานแยกเป็นข้อมูล
    on_floor = set(int(n) for n in N.ravel())
    link_nodes = sorted({int(n) for b in m.beams if b.rigid and b.sec.name == "link"
                         for n in (b.n1, b.n2) if int(n) in on_floor})
    # เชื่อมเป็นจุด/เป็นช่วง: แผ่นต่อกับคานที่จุดเดียว ความเค้นแผ่นที่จุดเชื่อมโตไม่หยุดเมื่อ Mesh ละเอียดขึ้น
    # — ไม่นำมาตัดสินในรัศมี WELD_R (เล็กกว่า LINK_R: แผ่นที่วางบนคานระหว่างจุดเชื่อมยังรับโมเมนต์ข้ามคานจริง ต้องตัดสิน)
    # ไม่มีจุดใดที่แผ่นวางเฉย ๆ บนคาน (ระยะเชื่อมถี่กว่า Mesh) = เท่ากับเชื่อมตลอดแนว ไม่มีจุดเชื่อมเดี่ยวให้ซ่อนยอด
    weld_nodes = sorted({int(N[i, j]) for i, j in welded} - set(link_nodes)) if welded is not None and shadow else []
    # แนวที่รองรับแผ่นพื้นตามยาว (ขอบพื้น คานกลาง คานยาวคู่ใน คานยาวที่เชื่อมใต้พื้น): ขอบของช่องแผ่นตามขวาง
    ylines = {0, ny - 1}
    if spine and spine.get("sec"):
        ylines.add(J(0))
    if inner:
        ylines |= {J(-yi), J(yi)}
    if not stacked:
        ylines |= set(jr)
    cells = None
    if more or ribs:
        # โครงพื้นไม่เป็นตารางเต็ม: ช่องแผ่นพื้นหาจากคานที่มีจริงรอบช่อง (รวมคานปิดหัว-ท้ายและหน้าโปร)
        ysup = [(0, 0.0, L), (ny - 1, 0.0, L)]
        if spine and spine.get("sec"):
            ysup.append((J(0), 0.0, L))
        if inner:
            ysup += [(J(-yi), 0.0, L), (J(yi), 0.0, L)]
        if not stacked:
            ysup += [(j, rx0, rx1) for j in jr]
        ysup += [(j, float(xs[a_]), float(xs[b_])) for j, a_, b_ in rib_lines]
        ends = list(xsup)
        ed = edge or {}
        if 0 not in cm_i and (ed.get("front") or ed.get("sec") or (front and float(front.get("h", 0)) > 0)):
            ends.append((0, y_full))
        if nx - 1 not in cm_i and (ed.get("rear") or ed.get("sec")):
            ends.append((nx - 1, y_full))
        cells = _bay_cells(xs, ys, ends, ysup)
    meta = {"tow_ties": (tie_links if tow else []), "spec": s, "spec_nominal": s_nom, "test": test, "xs": xs, "ys": ys, "N": N, "floor_ids": floor_ids, "cm_i": cm_i,
            "jr": jr, "ir": (ir0, ir1), "RN": RN, "stacked": stacked, "patches": patches,
            "sup": sup_info, "side_ids": side_ids, "side_rows": side_rows, "zs": zs,
            "coupling": coupling, "hang_x": hang_x, "rail_beams": rail_beams,
            "hot": hot_nodes, "link_nodes": link_nodes, "weld_nodes": weld_nodes, "ylines": sorted(ylines), "tf": tf,
            "cells": cells, "cm_mid": sorted(cm_mid), "cm_tip": sorted(cm_tip), "rib_lines": rib_lines,
            "floor_structural": floor_structural, "weld": weld, "shadow": len(shadow),
            "mount_k": mount_k, "chassis": chassis, "pallets_default": bool(pals) and not s.get("pallets"),
            "extra_kg": extra, "tail_kg": tail_mass, "area_n": area_n, "extra_placed": placed,
            "sec": {"cross": cm_sec, "rail": rail_sec}, "mats": mats, "box": box_info, "grip": grip}
    meta["mirrored"] = _face_out(m, L)
    meta["attach"] = _attach_line(m, inner_dofs)
    meta["inner"] = _inner_members(m, inner_dofs)
    meta["inner"]["joints"] = _joints(m, inner_dofs)
    # คานยาวเหล็กฉากที่ซ้อนใต้คานขวาง: โมเดลไม่รู้ว่าแรงลงขาไหน — แจ้งเป็นข้อมูล (2.77)
    meta["stacked_angle"] = bool(stacked and getattr(rail_sec, "kind", "") == "angle")
    from . import elements as _el
    meta["shear_centre"] = sum(1 for b in m.beams if not b.rigid and any(b.sc)) if _el.SHEAR_CENTRE else 0
    _cases(m, meta)
    return m, meta


# ------------------------------------------------------------------ กรณีโหลด
def ecc_weights(c: np.ndarray, w: np.ndarray, lo: float, hi: float, d: float) -> np.ndarray:
    """ตัวคูณแรงกดของแต่ละแถบ เมื่อแรงลัพธ์เลื่อนจากกึ่งกลางช่วง [lo, hi] ไป d มม. (แรงกดดึงพื้นไม่ได้)

    |d| ≤ ยาว/6: กระจายเป็นเส้นตรง · มากกว่านั้น: สามเหลี่ยมจากขอบด้านที่เลื่อนไป ยาว 3 × (ยาว/2 − |d|)
    c = กึ่งกลางของแต่ละแถบ · w = ความกว้างของแถบ — ปรับให้ผลรวมถ่วงความกว้างเท่ากับความยาวช่วงพอดี"""
    Lc = hi - lo
    d = max(-0.45 * Lc, min(0.45 * Lc, float(d)))
    if abs(d) <= Lc / 6:
        f = 1.0 + 12.0 * d * (c - (lo + hi) / 2) / Lc ** 2
    else:
        Lt = 3.0 * (Lc / 2 - abs(d))
        dist = (hi - c) if d > 0 else (c - lo)
        f = np.maximum(0.0, 1.0 - dist / Lt)
    tot = float((f * w).sum())
    return f * (float(w.sum()) / tot) if tot > 0 else np.ones_like(c)


def _dyn_cases(m: Model, meta: dict, case) -> None:
    """รุ่น 2.71: เบรกและเข้าโค้งแบบกึ่งสถิต ในโมเดลไฟไนต์เอลิเมนต์ — เป็นข้อมูล ไม่ใช้ตัดสินแบบ

    น้ำหนักตัวเอง 1 g + ความเร่งแนวนอนคูณมวลทุกชิ้น · ของบรรทุกแผ่เต็มพื้น: แรงแนวนอนส่งลงพื้น (ผูกรัด/เสียดทาน)
    และแรงกดเลื่อนไปทางที่ของเอนตามความสูงจุดศูนย์ถ่วงของของบรรทุก
    แรงต้านแนวนอน: ใส่เป็นแรงที่จุดรับแรงโดยตรง กระจายแบบแผ่นแข็ง (เหมือนกลุ่มสลักเกลียว) —
    ดั้มพ์ = บานพับท้ายสองข้าง · พื้นเรียบ = จุดยึด/แนวนั่งทุกจุด · หางลาก: เบรก = หัวลาก เข้าโค้ง = หัวลากกับขาแขวนแหนบ"""
    gp, s = meta.get("grip"), meta["spec"]
    test = meta.get("test")
    if not gp or not gp.get("nodes") or (test and test.get("only")):
        return
    a = s.get("adv") or {}
    bg, cg_ = float(a.get("brake_g", advanced.BRAKE_G)), float(a.get("corner_g", advanced.CORNER_G))
    hp = advanced.load_h(s)[0]
    kind, L, W, pay = s["kind"], float(s["L"]), float(s["W"]), float(s["payload_kg"])
    xs, ys, fid = meta["xs"], meta["ys"], meta["floor_ids"]
    xc, yc, dxs, dys = (xs[:-1] + xs[1:]) / 2, (ys[:-1] + ys[1:]) / 2, np.diff(xs), np.diff(ys)
    sup = "tow" if kind == "trailer" else "rest"
    kg_s, cg_s = m.mass_cg()
    tot = kg_s + pay
    cx = (kg_s * float(cg_s[0]) + pay * L / 2) / tot if tot else L / 2
    cy = (kg_s * float(cg_s[1])) / tot if tot else 0.0
    P = np.array([m.xyz[n][:2] for n in gp["nodes"]], float)
    p0 = pay * G / 1000 / (L * W) if pay > 0 else 0.0
    how = {"hinge": "แรงแนวนอนรับที่บานพับท้ายสองข้าง (ถือว่าไม่มีตัวประคองข้างด้านหน้า และแรงเสียดทานที่ฐานรองไม่ช่วย — ขอบบนของบานพับ)",
           "mounts": "แรงแนวนอนกระจายลงจุดยึดทุกจุดแบบแผ่นแข็ง",
           "tow": ""}[gp["mode"]]
    for key, ax, ay, g_, title in (("brake", -bg, 0.0, bg, f"เบรก {bg:g} g บรรทุกเต็มพิกัด (กึ่งสถิต)"),
                                   ("corner", 0.0, cg_, cg_, f"เข้าโค้ง {cg_:g} g บรรทุกเต็มพิกัด (กึ่งสถิต)")):
        if gp["mode"] == "tow":
            hw = ("หางไม่มีเบรกของตัวเอง: แรงเบรกทั้งหมดส่งผ่านหัวลาก (ขอบบนของคันลาก)" if key == "brake"
                  else "แรงด้านข้างรับที่หัวลากกับขาแขวนแหนบ แบ่งตามระยะ")
        else:
            hw = how
        lc = case(key, sup, title, 1.0,
                  f"น้ำหนัก 1 g + ความเร่งแนวนอน {g_:g} g คูณมวลทุกชิ้น · ของบรรทุกแผ่เต็มพื้น จุดศูนย์ถ่วงสูง {hp:,.0f} มม. เหนือพื้น · {hw} · ไม่ใช้ตัดสินแบบ")
        lc.gravity = (ax * G, ay * G, -G)
        if pay > 0:
            fx = ecc_weights(xc, dxs, 0.0, L, ax * hp)
            fy = ecc_weights(yc, dys, -W / 2, W / 2, ay * hp)
            for i in range(len(xc)):
                for j in range(len(yc)):
                    lc.shell_traction.append((int(fid[i, j]), (ax * p0, ay * p0, -p0 * float(fx[i] * fy[j]))))
        lc.info.update(payload_kg=pay, advisory=True, dyn={"g": g_, "dir": key, "mode": gp["mode"], "h": hp})
        Fx, Fy = -ax * G * tot / 1000, -ay * G * tot / 1000          # แรงต้านรวมที่ต้องใส่ (นิวตัน) = ตรงข้ามแรงเฉื่อย
        if gp["mode"] == "tow":
            if key == "brake":
                continue                                             # หัวลากตรึงแนวยาวอยู่แล้ว
            xcp = float(m.xyz[gp["coupling"]][0])
            xh = float(P[:, 0].mean())
            R = Fy * (cx - xcp) / (xh - xcp) if abs(xh - xcp) > 1 else Fy
            for n in gp["nodes"]:
                lc.force(n, fy=R / len(P))
            continue
        c0 = P.mean(axis=0)
        Mz = -(cx - c0[0]) * Fy + (cy - c0[1]) * Fx                  # โมเมนต์ที่กลุ่มจุดรับแรงต้องต้าน (รอบแกนดิ่ง)
        Ip = float(((P - c0) ** 2).sum())
        for n, q in zip(gp["nodes"], P):
            rx, ry = q - c0
            lc.force(n, fx=Fx / len(P) + (Mz * ry / Ip if Ip > 0 else 0.0), fy=Fy / len(P) - (Mz * rx / Ip if Ip > 0 else 0.0))


def _cases(m: Model, meta: dict):
    s = meta["spec"]
    kind, L, W = s["kind"], s["L"], s["W"]
    xs, ys, fid = meta["xs"], meta["ys"], meta["floor_ids"]
    xc = (xs[:-1] + xs[1:]) / 2
    yc = (ys[:-1] + ys[1:]) / 2
    pay, df = s["payload_kg"], s["df"]

    dxs, dys = np.diff(xs), np.diff(ys)

    def floor_load(lc, kg, x0=0.0, x1=None, y0=None, y1=None) -> None:
        """แรงแผ่บนพื้นในกรอบที่กำหนด — ขอบกรอบอยู่บนเส้นกริดเสมอ น้ำหนักที่ลงพื้นจึงเท่าที่กรอกพอดี (ตรวจทุกครั้ง)"""
        x1 = L if x1 is None else x1
        y0 = -W / 2 if y0 is None else y0
        y1 = W / 2 if y1 is None else y1
        # รุ่น 2.70: ขอบกรอบที่ห่างจากเส้นกริดไม่ถึง 1.5 มม. (ตำแหน่งบังคับสองค่าเกือบทับกัน) ให้ใช้เส้นกริดนั้น
        snap = lambda arr, v: (lambda k: float(arr[k]) if abs(float(arr[k]) - float(v)) <= GRID_SNAP else float(v))(int(np.argmin(np.abs(arr - float(v)))))
        x0, x1, y0, y1 = snap(xs, x0), snap(xs, x1), snap(ys, y0), snap(ys, y1)
        area = (x1 - x0) * (y1 - y0)
        if kg <= 0:
            return
        mi = np.flatnonzero((xc > x0) & (xc < x1))
        mj = np.flatnonzero((yc > y0) & (yc < y1))
        got = float(dxs[mi].sum() * dys[mj].sum())
        # น้ำหนักที่ลงพื้นต้องเท่าที่กรอก: เดิมของที่วางเกินพื้นหายไปเงียบ ๆ แต่ยังแสดงน้ำหนักบรรทุกเต็ม
        if area <= 0 or abs(got - area) > 1e-3 * area:
            raise ValueError(f"น้ำหนัก {kg / lc.info['gf']:,.0f} กก. ลงพื้นได้ไม่ครบ (ลงได้ {100 * got / max(area, 1e-9):.0f} %) "
                             "— ตรวจตำแหน่งและขนาดของที่วางให้อยู่บนพื้น")
        p = kg * G / 1000 / area
        for i in mi:
            for j in mj:
                lc.shell_traction.append((int(fid[i, j]), (0.0, 0.0, -p)))

    def case(key, support, title, gf, note=""):
        lc = m.case(key, support, title)
        lc.gravity = (0.0, 0.0, -G * gf)
        lc.info = {"gf": gf, "note": note, "payload_kg": 0.0, "factor": gf}
        return lc

    def uniform(lc, kg, factor, **kw):
        floor_load(lc, kg * factor, **kw)              # ลงไม่ครบ = แจ้งผิดพลาด ไม่นับน้ำหนักที่ไม่ได้ลงพื้น
        lc.info["payload_kg"] += kg

    def patch_load(lc, name, factor, scale=1.0):
        for nm, kg, x0, x1, y0, y1 in meta["patches"]:
            if nm.startswith(name):
                floor_load(lc, kg * scale * factor, x0, x1, y0, y1)
                lc.info["payload_kg"] += kg * scale

    test = meta.get("test")
    if test:
        # ทดสอบบรรทุกจริง (2.12 B3): ไม่คูณตัวคูณ (gf = 1) · จุดรองรับตามที่ทดสอบ · ของตามที่วางจริง
        # test0 = ก่อนวางของ (เกจตั้งศูนย์ตอนนี้) · test = วางของครบ — ค่าที่เกจอ่านได้ = test − test0
        sup = "lift" if test.get("support") == "lift" else "tow" if kind == "trailer" else "rest"
        lc = case("test0", sup, "ทดสอบจริง: ก่อนวางของ", 1.0, "น้ำหนักโครงอย่างเดียว")
        lc.info.update(advisory=True, hidden=True)
        lc = case("test", sup, "ทดสอบจริง: วางของครบ", 1.0, "ของทดสอบตามตำแหน่งที่วางจริง")
        patch_load(lc, "test", 1.0)
        lc.info.update(advisory=True, hidden=True)
        if test.get("only"):                    # ใช้เทียบผลวัดอย่างเดียว ไม่ต้องคำนวณกรณีตัดสินแบบ
            return
    if kind in ("dump", "flat"):
        lc = case("road", "rest", f"วิ่งบนถนน บรรทุกเต็มพิกัด (× {df:g})", df,
                  "น้ำหนักบรรทุกแผ่เต็มพื้น คูณตัวคูณแรงกระแทก")
        uniform(lc, pay, df)
        lc = case("static", "rest", "จอดนิ่ง บรรทุกเต็มพิกัด", 1.0, "ใช้ดูระยะยุบและน้ำหนักลงจุดรองรับ")
        uniform(lc, pay, 1.0)
        if any(p[0] == "point" for p in meta["patches"]):
            kg = next(p[1] for p in meta["patches"] if p[0] == "point")
            lc = case("point", "rest", f"ของหนักกดเป็นจุด {kg:,.0f} กก. (× {df:g})", df,
                      "ของชิ้นเดียววางกลางช่องระหว่างคาน")
            patch_load(lc, "point", df)
            lc.info["advisory"] = True       # ใช้บอกน้ำหนักกดเป็นจุดที่พื้นรับได้ ไม่ใช้ตัดสินแบบ
            # น้ำหนักตัวเองอย่างเดียว (คูณตัวคูณเดียวกัน): ใช้แยกส่วนของชิ้นหนักออกจากน้ำหนักโครง (ซ้อนผลเชิงเส้น)
            lc = case("point0", "rest", "น้ำหนักโครงอย่างเดียว (ใช้คำนวณของหนักชิ้นเดียว)", df)
            lc.info["advisory"] = True
            lc.info["hidden"] = True         # ไม่แสดงเป็นกรณีโหลด ใช้ภายในเท่านั้น
    if kind == "flat":
        # ของบนพื้นเรียบจริงเป็นพาเลท ไม่ได้แผ่เต็มพื้น (2.12 A15): คานขวางใต้พาเลทรับมากกว่าแผ่เต็มพื้นเกือบเท่าตัว — ใช้ตัดสิน
        pal = [p for p in meta["patches"] if p[0].startswith("pallet")]
        if pal:
            n = len(pal)
            what = (f"พาเลท 1.2 × 1.0 ม. {n} ใบ ใบละ {pal[0][1]:,.0f} กก. (ตั้งต้น)" if meta.get("pallets_default")
                    else f"พาเลทตามที่กำหนด {n} ใบ")
            lc = case("pallet_road", "rest", f"วิ่งบนถนน {what} (× {df:g})", df,
                      "น้ำหนักบรรทุกลงเป็นรอยพาเลท ใช้ตัดสินความเค้น")
            patch_load(lc, "pallet", df)
        # วางผิด (ไม่ใช้ตัดสินแบบ เหมือนหางลาก): ให้เห็นแรงที่จุดยึด (น็อตถูกดึงขึ้นหรือไม่) และคานยาว
        xm = float(xs[int(np.abs(xs - L / 2).argmin())])
        lc = case("rear", "rest", "วางผิด: ของทั้งหมดอยู่ครึ่งท้าย (จอดนิ่ง)", 1.0,
                  f"น้ำหนักบรรทุกทั้งหมดอยู่หลัง x={xm:,.0f} มม. ไม่ใช้ตัดสินแบบ")
        uniform(lc, pay, 1.0, x0=xm)
        lc.info["advisory"] = True
        lc = case("oneside", "rest", "วางผิด: ของทั้งหมดอยู่ข้างเดียว (จอดนิ่ง)", 1.0,
                  "น้ำหนักบรรทุกทั้งหมดอยู่ครึ่งซ้าย (y ติดลบ) ไม่ใช้ตัดสินแบบ")
        uniform(lc, pay, 1.0, y1=0.0)
        lc.info["advisory"] = True
    if kind == "dump":
        dl = float(s.get("df_lift", 1.2))
        lc = case("lift", "lift", f"เริ่มยกดั้มพ์ บรรทุกเต็มพิกัด (× {dl:g})", dl,
                  "กระบะลอยจากเฟรมล่าง รับที่บานพับท้ายกับจุดยกของชุดยก (ชุดยกแบบกรรไกร/คานงัด: แรงยกแนวดิ่งที่จุดยก)"
                  if (s.get("lift") or {}).get("type") == "scissor" else "กระบะลอยจากเฟรมล่าง รับที่บานพับท้ายกับหัวกระบอก")
        uniform(lc, pay, dl)
        lc = case("lift_rear", "lift", f"เริ่มยก ของกองค่อนท้าย (× {dl:g})", dl,
                  "น้ำหนักบรรทุกทั้งหมดอยู่บนครึ่งท้ายของพื้น")
        uniform(lc, pay, dl, x0=L / 2)
        # ของหนักกดเป็นจุดตามตำแหน่งที่กำหนด (2.37 — กรอกเหมือนพาเลท): ลงเฉพาะรอยกดของแต่ละชิ้น ไม่รวมวัสดุแผ่เต็มพื้น
        # ใช้ตัดสินแบบทั้งตอนวิ่งและตอนเริ่มยก (คานขวาง/กระดูกพื้นใต้ของหนักรับมากกว่ากรณีแผ่เต็มพื้น)
        pal = [p for p in meta["patches"] if p[0].startswith("pallet")]
        if pal:
            what = f"ของหนักตามตำแหน่งที่กำหนด {len(pal)} ชิ้น รวม {sum(p[1] for p in pal):,.0f} กก."
            lc = case("pallet_road", "rest", f"วิ่งบนถนน {what} (× {df:g})", df,
                      "น้ำหนักลงเฉพาะรอยกดของแต่ละชิ้นตามที่กรอก ไม่รวมวัสดุแผ่เต็มพื้น")
            patch_load(lc, "pallet", df)
            lc = case("pallet_lift", "lift", f"เริ่มยก {what} (× {dl:g})", dl,
                      "ของหนักอยู่ตำแหน่งเดิมตอนเริ่มยก รับที่บานพับท้ายกับจุดยก")
            patch_load(lc, "pallet", dl)
        if meta["side_ids"] and s.get("bulk"):
            rho, k = float(s["bulk"]["rho"]), float(s["bulk"].get("k", 0.4))
            H = float(s["sides"]["h"])
            lc = case("side", "rest", f"แรงดันวัสดุดันฝาข้าง (× {df:g})", df,
                      f"วัสดุ {rho:,.0f} กก./ลบ.ม. เต็มขอบ สัมประสิทธิ์แรงดันด้านข้าง {k:g}")
            uniform(lc, min(pay, rho * L * W * H / 1e9), df)
            X = m.coords
            for j, ids in meta["side_ids"].items():
                sgn = -1.0 if j == 0 else 1.0
                for e in ids:
                    zc = X[list(m.shells[e].nodes), 2].mean()
                    p = k * rho * 1e-12 * G * max(0.0, H - zc) * df
                    lc.shell_traction.append((e, (0.0, sgn * p, 0.0)))
    if kind == "trailer":
        lc = case("uniform", "tow", "บรรทุกเต็มพิกัด แผ่เต็มพื้น (จอดนิ่ง)", 1.0,
                  "ใช้ดูแรงกดลูกบอล น้ำหนักลงเพลา และท้ายตก")
        uniform(lc, pay, 1.0)
        if any(p[0].startswith("pallet") for p in meta["patches"]):
            lc = case("pallet", "tow", "พาเลทตามที่กำหนด (จอดนิ่ง)", 1.0, "ตรงกับการทดสอบบรรทุกจริง")
            patch_load(lc, "pallet", 1.0)
        lc = case("road", "tow", f"วิ่งบนถนน บรรทุกเต็มพิกัด (× {df:g})", df,
                  "ใช้ตัดสินความเค้น")
        uniform(lc, pay, df)
        if any(p[0].startswith("pallet") for p in meta["patches"]):
            lc = case("pallet_road", "tow", f"วิ่งบนถนน พาเลทตามที่กำหนด (× {df:g})", df,
                      "ใช้ตัดสินความเค้น")
            patch_load(lc, "pallet", df)
        lc = case("empty", "tow", "หางเปล่า", 1.0, "ใช้ดูแรงกดลูกบอลตอนไม่บรรทุก")
        lc = case("rear", "tow", "วางผิด: ของทั้งหมดอยู่ครึ่งท้าย (จอดนิ่ง)", 1.0,
                  "ให้เห็นผลของการวางของผิดตำแหน่ง ไม่ใช้ตัดสินแบบ")
        uniform(lc, pay, 1.0, x0=L / 2)
        lc.info["advisory"] = True
    try:
        _dyn_cases(m, meta, case)
    except Exception as ex:                                  # กรณีเสริม (เป็นข้อมูล) สร้างไม่ได้ ไม่ให้กระทบผลวิเคราะห์หลัก — บอกไว้ในหัวข้อแรงพลวัต
        m.cases[:] = [lc for lc in m.cases if lc.name not in ("brake", "corner")]
        meta["dyn_error"] = str(ex)
    # น้ำหนักโครงอย่างเดียว ต่อการรองรับแต่ละแบบ (ไม่แสดง): โรงงานตั้งศูนย์ไดอัลเกจตอนตัวรถเปล่า เกจจึงอ่านได้ = กรณี − ค่านี้
    for sup in dict.fromkeys(lc.support for lc in m.cases if not lc.info.get("hidden")):
        lc = case(f"dead_{sup}", sup, "น้ำหนักโครงอย่างเดียว (ค่าที่เกจตั้งศูนย์ตอนเปล่าอ่านได้)", 1.0)
        lc.info.update(advisory=True, hidden=True)


# ------------------------------------------------------------------ วิเคราะห์และสรุปผล
FAIL_AT, MARGINAL_AT = 1.0, 0.9     # เกณฑ์เดียวกันทั้งผลตรวจ ข้อกำหนดน้ำหนัก สีบนภาพ และตัวเลขที่แสดง


def _status(util: float) -> str:
    return "fail" if util > FAIL_AT else "marginal" if util >= MARGINAL_AT else "pass"


def sf_txt(v, d: int = 2) -> str:
    """ค่าความปลอดภัยที่แสดง: ปัดลงเสมอ — ค่าที่เทียบกับเกณฑ์ขั้นต่ำต้องไม่ปัดขึ้น (รุ่น 2.70: เดิม 1.496 แสดงเป็น 1.50 ทั้งที่ไม่ผ่านเกณฑ์ 1.5)"""
    if v is None:
        return "—"
    k = 10 ** d
    return f"{math.floor(float(v) * k + 1e-9) / k:,.{d}f}"


def pct(util: float) -> int:
    """ร้อยละที่แสดงเทียบเกณฑ์: ผ่าน/ก้ำกึ่งปัดลง ไม่ผ่านปัดขึ้น
    (99.9 % ที่ผ่านต้องไม่แสดงเป็น 100 % และค่าที่เกินเกณฑ์ต้องไม่แสดงเป็น 100 %)"""
    u = float(util) * 100
    return int(math.ceil(u - 1e-9)) if util > FAIL_AT else int(math.floor(u + 1e-9))


STATUS_LABEL = {"pass": "ผ่าน", "marginal": "ก้ำกึ่ง", "fail": "ไม่ผ่าน", "info": "ข้อมูล"}


def _floor_sag(wz, xs, cm_i):
    """พื้นยุบระหว่างคานขวาง เทียบเส้นตรงระหว่างคานสองตัว: (ระยะยุบ/ช่วง, ระยะยุบ, ช่วง, (i, j)) ของช่องที่หนักสุด"""
    best = (0.0, 0.0, 0, 0)
    for a, b in zip(cm_i, cm_i[1:]):
        if b - a < 2:
            continue
        f = ((xs[a:b + 1] - xs[a]) / (xs[b] - xs[a]))[:, None]
        rel = wz[a:b + 1] - (wz[a] * (1 - f) + wz[b] * f)
        k = np.unravel_index(np.abs(rel).argmax(), rel.shape)
        span = xs[b] - xs[a]
        # ช่องระหว่างคานยาว/ขอบ ก็เป็นช่วงของแผ่นเช่นกัน ใช้ช่วงสั้นกว่าเป็นตัวหาร
        if abs(rel[k]) / span > best[0]:
            best = (abs(rel[k]) / span, abs(rel[k]), span, (a + k[0], k[1]))
    return best


LINK_R = 100.0      # มม. — รอบจุดต่อแข็งเกร็งที่ลงแผ่นพื้นจุดเดียว: ความเค้นแผ่นไม่นำมาตัดสิน (รัศมีคงที่ ไม่ขึ้นกับ Mesh)
WELD_R = 50.0       # มม. — รอบจุดเชื่อมเป็นจุด/เป็นช่วงของแผ่นพื้น (ยาวรอยเชื่อมราว 25–50 มม.) (2.12 A13)


def _link_zone(meta: dict, X: np.ndarray) -> np.ndarray:
    """จุดต่อที่อยู่ห่างจุดต่อแข็งเกร็งบนแผ่นพื้นไม่เกิน LINK_R (ยอดความเค้นเฉพาะจุด โตไม่หยุดเมื่อ Mesh ละเอียดขึ้น)"""
    zone = np.zeros(len(X), bool)
    for ln, rad in ((meta.get("link_nodes") or [], LINK_R), (meta.get("weld_nodes") or [], WELD_R)):
        if not ln:
            continue
        H = X[ln]
        r2 = (rad + 0.5) ** 2
        for a in range(0, len(H), 16):                   # ทีละชุด ไม่จองเมทริกซ์ระยะทั้งก้อน
            zone |= (((X[:, None, :] - H[None, a:a + 16, :]) ** 2).sum(axis=2) <= r2).any(axis=1)
    return zone


def has_bays(meta: dict) -> bool:
    """มีช่องแผ่นพื้นให้ตรวจ (ระหว่างคานขวางอย่างน้อยสองตัว หรือช่องที่หาจากคานจริงรอบช่อง)"""
    return bool(meta["cells"]) if meta.get("cells") is not None else len(meta["cm_i"]) > 1


def _floor_bays(meta: dict, wz: np.ndarray) -> list:
    """ช่องแผ่นพื้น = ระหว่างคานขวางคู่ถัดกัน × ระหว่างแนวรองรับตามยาว (ขอบพื้น คานกลาง คานยาวคู่ใน)

    rel = พื้นยุบเทียบเส้นตรงระหว่างคานขวางสองตัว (เหมือน _floor_sag) · base = ส่วนที่แนวรองรับตามยาวแอ่นเอง
    pl = rel − base = ส่วนที่แผ่นยุบเอง (ส่วนนี้เท่านั้นที่แรงดึงในระนาบแผ่นช่วยลด) · x = ยอดของ pl ÷ ความหนา"""
    xs, ys, cm_i, yl, t = meta["xs"], meta["ys"], meta["cm_i"], meta["ylines"], meta["tf"]
    out = []
    # โครงพื้นไม่เป็นตารางเต็ม (รุ่น 2.36): ช่องแผ่นหาไว้แล้วตอนสร้างโมเดลจากคานที่มีจริงรอบช่อง (meta["cells"])
    cells = meta.get("cells")
    if cells is None:
        cells = [(a, b, j0, j1) for a, b in zip(cm_i, cm_i[1:]) if b - a >= 2 for j0, j1 in zip(yl, yl[1:])]
    for a, b, j0, j1 in cells:
        f = ((xs[a:b + 1] - xs[a]) / (xs[b] - xs[a]))[:, None]
        rel = wz[a:b + 1] - (wz[a] * (1 - f) + wz[b] * f)
        if True:
            r = rel[:, j0:j1 + 1]
            g = (ys[j0:j1 + 1] - ys[j0]) / (ys[j1] - ys[j0])
            base = r[:, [0]] * (1 - g) + r[:, [-1]] * g
            pl = r - base
            k = np.unravel_index(np.abs(pl).argmax(), pl.shape)
            sx_, sy_ = float(xs[b] - xs[a]), float(ys[j1] - ys[j0])
            out.append({"i": (a, b), "j": (j0, j1), "span": sx_, "ba": max(sx_, sy_) / min(sx_, sy_),
                        "x": float(abs(pl[k])) / t, "rel": r, "base": base, "pl": pl})
    return out


def _floor_nl(meta: dict, wz: np.ndarray, gf: float = 1.0, mode: str | None = None, stress: bool = True,
              nn: int | None = None) -> dict:
    """ผลแผ่นพื้นยุบมาก (plate_nl) ของทุกช่องแผ่น จากระยะยุบเชิงเส้นที่น้ำหนักใช้งาน wz (nx, ny)

    คืน sag = ช่องที่ใกล้เกณฑ์มากสุดตามค่าที่ใช้ตัดสิน (ขอบที่ปรับเทียบแล้ว หรือค่าบน) พร้อมค่าเชิงเส้นและช่วง [ยึดแน่น, เลื่อนได้]
    dz = ส่วนที่ต้องบวกกับระยะ z ของจุดต่อพื้น (น้ำหนักใช้งาน) ให้เป็นค่าที่ใช้ตัดสิน — ศูนย์ที่แนวคานและแนวรองรับ
    S = ตัวคูณความเค้นแผ่นพื้นรายจุดต่อที่น้ำหนักของกรณี (× gf) {held, free, judged} · xs/ba = ช่องที่ให้ค่านั้น"""
    N, t = meta["N"], meta["tf"]
    nn = nn or int(N.max()) + 1                       # ความยาวของแถวผลรายจุดต่อ (ทั้งโมเดล)
    bays = _floor_bays(meta, wz)
    best, dz, per = None, np.zeros(nn), []
    dzm = {md: np.zeros(nn) for md in plate_nl.MODES}     # เหมือน dz แต่ของขอบแต่ละแบบ (ช่วงค่าที่จุดยุบมากสุด)
    S = {k: np.zeros(N.shape) for k in ("held", "free", "judged")}      # ผลรวม x × ตัวคูณ ของทุกช่องที่จุดต่ออยู่
    wS = np.zeros(N.shape)                                                # ผลรวม x (น้ำหนักถ่วง)
    xn, bn = np.zeros(N.shape), np.ones(N.shape)
    xown = np.full(N.shape, -1.0)                    # x ของช่องที่ยุบมากสุดที่จุดต่อนั้นอยู่ (จุดบนแนวคานอยู่สองช่อง)
    for bay in bays:
        (a, b), (j0, j1) = bay["i"], bay["j"]
        r, base, pl, x = bay["rel"], bay["base"], bay["pl"], bay["x"]
        lin = float(np.abs(r).max())
        on = x > plate_nl.ON
        vals = {}
        for md in plate_nl.MODES:
            q = plate_nl.sag_ratio(x, bay["ba"], md) if on else 1.0
            c = base + pl * q
            k = np.unravel_index(np.abs(c).argmax(), c.shape)
            vals[md] = (float(abs(c[k])), (a + k[0], j0 + k[1]), q)
        jm = mode if mode in vals else max(vals, key=lambda md: vals[md][0])
        if on:
            dz[N[a:b + 1, j0:j1 + 1].ravel()] += (pl * (vals[jm][2] - 1.0)).ravel()
            for md in plate_nl.MODES:
                dzm[md][N[a:b + 1, j0:j1 + 1].ravel()] += (pl * (vals[md][2] - 1.0)).ravel()
        # ส่วนที่ไม่ปรับ (คานรอบช่องแอ่น) ของทุกช่อง: ผู้ช่วยหาน้ำหนักบรรทุกสูงสุดคิดทุกช่อง (ช่องที่ใกล้เกณฑ์สุดเปลี่ยนได้)
        per.append({"id": [int(a), int(b), int(j0), int(j1)], "span": bay["span"], "x": x, "ba": bay["ba"],
                    "b": vals[jm][0] - t * x * vals[jm][2]})
        if best is None or vals[jm][0] / bay["span"] > best["value"] / best["span"]:
            v, at, q = vals[jm]
            best = {"value": v, "span": bay["span"], "at": at, "lin": lin, "x": x, "ba": bay["ba"], "on": on,
                    "held": vals["held"][0], "free": vals["free"][0], "mode": jm}
        if stress:
            xf = x * gf                                       # ความเค้นคิดที่น้ำหนักของกรณี (คูณตัวคูณแล้ว)
            on_f = xf > plate_nl.ON
            sb = plate_nl.stress_bounds(xf, bay["ba"]) if on_f else {"held": 1.0, "free": 1.0}
            sj = plate_nl.pick(sb, mode)
            sl = (slice(a, b + 1), slice(j0, j1 + 1))
            # จุดต่อบนแนวคานที่อยู่สองช่อง: ตัวคูณเฉลี่ยถ่วงด้วย x ของแต่ละช่อง (ช่องที่ยุบมากสร้างโมเมนต์ที่แนวคานมากกว่า)
            # ไม่ใช่ค่ามากสุดของสองช่อง — ช่องข้างที่แทบไม่มีของ (ตัวคูณ ≈ 1) ทำให้ยอดที่แนวคานไม่ถูกปรับเลย (ตรวจทาน 2.12)
            # เทียบแผ่นสองช่องต่อกันใน CalculiX (NLGEOM) 5 แบบ: คลาด −2 ถึง +7 % (ค่าบน) · ใช้ตัวคูณช่องเดียว คลาดถึง −9 %
            wx = max(float(x), 0.0)
            for k_, v_ in (("held", sb["held"]), ("free", sb["free"]), ("judged", sj)):
                S[k_][sl] += wx * v_
            wS[sl] += wx
            take = x > xown[sl]
            xown[sl] = np.where(take, x, xown[sl])
            xn[sl] = np.where(take, xf if on_f else 0.0, xn[sl])
            bn[sl] = np.where(take, bay["ba"], bn[sl])
    out = {"sag": best, "dz": dz, "dz_modes": dzm, "bays": bays, "per_bay": per}
    if stress:
        full = {}
        for k_, arr in S.items():
            v = np.ones(nn)
            v[N.ravel()] = np.where(wS.ravel() > 0, arr.ravel() / np.maximum(wS.ravel(), 1e-300), 1.0)
            full[k_] = v
        xf_, bf_ = np.zeros(nn), np.ones(nn)
        xf_[N.ravel()], bf_[N.ravel()] = xn.ravel(), bn.ravel()
        out.update(S=full, x=xf_, ba=bf_)
    return out


def _node_bays(meta: dict, bays: list, n: int, gf: float) -> list:
    """[[x ที่น้ำหนักของกรณี, b/a], ...] ของทุกช่องแผ่นที่จุดต่อ n อยู่ (จุดบนแนวคานอยู่สองช่อง มุมสี่ช่อง)"""
    ij = np.argwhere(meta["N"] == n)
    return [[float(b["x"]) * gf, float(b["ba"])] for b in bays
            if any(b["i"][0] <= i <= b["i"][1] and b["j"][0] <= j <= b["j"][1] for i, j in ij)]


def _solve_up(fn, target: float, hi: float) -> float:
    """น้ำหนัก m ≥ 0 ที่มากที่สุดที่ fn(m) ≤ target — fn เป็นค่าสูงสุดของฟังก์ชันเส้นตรง (นูน) จึงหาด้วยการแบ่งครึ่งได้"""
    if fn(0.0) > target:
        return 0.0
    hi = max(hi, 1.0)
    for _ in range(60):
        if fn(hi) > target:
            break
        hi *= 2
    else:
        return math.inf
    lo = 0.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fn(mid) <= target else (lo, mid)
    return lo


def _point_allow(meta: dict, m: Model, r: dict, r0: dict, hot, lim: dict, gf: float) -> dict | None:
    """ของหนักชิ้นเดียวที่พื้นรับได้ — ซ้อนผลเชิงเส้น: (น้ำหนักโครง) + m × (ผลของชิ้นหนักต่อกิโลกรัม)

    ระยะยุบตัดสินที่น้ำหนักใช้งาน (หาร gf) · ความเค้นตัดสินสองแบบ: ขณะวิ่ง (× gf) และจอดนิ่ง
    ถ้าน้ำหนักโครงอย่างเดียวก็เกินเกณฑ์แล้ว: คิดจากส่วนเพิ่มของชิ้นหนักอย่างเดียว และแจ้งแยก
    """
    p = next((q for q in meta["patches"] if q[0] == "point"), None)
    if p is None or not meta["floor_structural"] or p[1] <= 0:
        return None
    kg = float(p[1])
    N, cm_i = meta["N"], meta["cm_i"]
    mode = plate_nl.judged_mode(meta["spec"])
    w0, w1 = r0["u"][N, 2] / gf, r["u"][N, 2] / gf             # ระยะยุบที่น้ำหนักใช้งาน
    dw = (w1 - w0) / kg
    out = {"kg": kg, "a": p[3] - p[2], "b": p[5] - p[4]}
    allow, dead = {}, {}
    if has_bays(meta):
        # แผ่นยุบมาก: ระยะยุบไม่เป็นเส้นตรงกับน้ำหนัก — ซ้อนผลเชิงเส้นก่อน แล้วปรับด้วย plate_nl ทุกครั้งที่ลองน้ำหนัก
        def sag(w):
            b_ = _floor_nl(meta, w, mode=mode, stress=False)["sag"]
            return b_["value"] / b_["span"] * lim["floor_ratio"] if b_ else 0.0
        dead["defl"] = sag(w0)
        if dead["defl"] > 1.0:                                   # พื้นยุบเกินเกณฑ์แม้ไม่มีของ: ดูส่วนเพิ่มอย่างเดียว
            allow["defl"] = _solve_up(lambda x: sag(x * dw), 1.0, kg)
        else:
            allow["defl"] = _solve_up(lambda x: sag(w0 + x * dw), 1.0, kg)
    vg = r["group_node_vm"].get("floor")
    if vg is not None:
        fy = next(sh.mat["fy"] for sh in m.shells if sh.group == "floor")
        a = fy / lim["sf"]
        v0 = np.where(hot, 0.0, r0["group_node_vm"]["floor"]) / gf      # ความเค้นเชิงเส้นที่น้ำหนักใช้งาน
        dv = (np.where(hot, 0.0, vg) / gf - v0) / kg

        def util(x, vb, wb, f):
            """เทียบเกณฑ์ที่น้ำหนัก × f (f = gf ขณะวิ่ง · 1 จอดนิ่ง) — แผ่นยุบมาก: คูณสัดส่วนความเค้นของช่องแผ่น"""
            v = (vb + x * dv) * f
            if has_bays(meta):
                v = v * _floor_nl(meta, wb + x * dw, f, mode, nn=len(v))["S"]["judged"]
            return float(v.max()) / a
        dead["stress"] = util(0.0, v0, w0, 1.0)                 # จอดนิ่ง
        for key, f in (("stress_road", gf), ("stress", 1.0)):
            base = (v0, w0) if util(0.0, v0, w0, f) <= 1.0 else (np.zeros_like(v0), np.zeros_like(w0))
            allow[key] = _solve_up(lambda x: util(x, *base, f), 1.0, kg)
    if not allow:
        return None
    fin = lambda v: v if math.isfinite(v) else 1e9
    st = {k: fin(v) for k, v in allow.items() if k != "stress_road"}
    rd = {k: fin(allow[k]) for k in ("defl", "stress_road") if k in allow}
    gov = min(st, key=st.get)
    out.update(allow_static_kg=float(st[gov]), allow_kg=float(min(rd.values())),
               governs="defl" if gov == "defl" else "stress",
               governs_road="defl" if min(rd, key=rd.get) == "defl" else "stress",
               by={k: round(float(v), 1) for k, v in {**st, **rd}.items()},
               dead_util={k: round(float(v), 3) for k, v in dead.items()},
               dead_over=bool(any(v > 1.0 for v in dead.values())))
    return out


def _node_reac(r: dict, labels: dict) -> dict:
    """แรงที่จุดรองรับแต่ละจุด (นิวตัน แนวดิ่ง บวก = ดันขึ้น): จุดตรึง + สปริงต่อพื้นดิน (ใน reactions) + สปริงต่อแชสซี"""
    out: dict[int, float] = {}
    for node, f in r["reactions"].items():
        if node in labels:
            out[node] = out.get(node, 0.0) + float(f[2])
    for sp in r.get("springs") or []:
        if sp["other"] is not None and sp["dof"] == 2 and sp["node"] in labels:
            out[sp["node"]] = out.get(sp["node"], 0.0) + sp["force"]
    return out


BOUND_PARTS = ("rail",)      # ชิ้นที่แสดงช่วง จุดยึดแข็ง – แชสซีอ่อนตัว (คานยาวรับผลการแอ่นของแชสซีมากที่สุด)


def _flex_bound(s: dict) -> dict | None:
    """ค่าบนของความเค้นคานยาวกระบะพื้นเรียบ เมื่อยังไม่มีข้อมูลแชสซี: วางบนแชสซี (ข้อมูลรถ หรือแชสซีสมมติ) แทนจุดยึดแข็ง
    คืน {"chassis": ..., "cases": {ชื่อกรณี: {ชิ้น: (MPa, x, y)}}} — ใช้แสดงเป็นช่วง ไม่ใช้ตัดสิน"""
    if s["kind"] != "flat" or s.get("chassis") or not (s.get("mounts") or {}).get("x"):
        return None
    ch = chassis_bound(s)
    m, meta = build({**s, "chassis": {k: v for k, v in ch.items() if k in ("sec", "wheelbase", "rear_axle_x")}})
    m.cases = [lc for lc in m.cases if not lc.info.get("advisory")]
    res = solve(m)
    X = m.coords
    out = {}
    for lc in m.cases:
        r = res[lc.name]
        row = {}
        for g in BOUND_PARTS:
            sel = [k for k, b in enumerate(m.beams) if b.group == g and not b.rigid]
            if sel:
                k = max(sel, key=lambda i: r["beam_stress"][i])
                c = (X[m.beams[k].n1] + X[m.beams[k].n2]) / 2
                row[g] = (float(r["beam_stress"][k]), float(c[0]), float(c[1]))
        out[lc.name] = row
    return {"chassis": ch, "cases": out}


def chassis_text(ch: dict) -> str:
    src = ("ฐานล้อและระยะเพลาหน้าถึงหน้ากระบะจากข้อมูลรถ" if ch.get("src") == "vehicle"
           else "ฐานล้อและตำแหน่งเพลาหลังสมมติ")
    return (f"แชสซีรถกระบะทั่วไป (สมมติ ไม่ใช่ข้อมูลผู้ผลิต): ราง {ch['sec']} ฐานล้อ {float(ch['wheelbase']):,.0f} มม. "
            f"เพลาหลังที่ x={float(ch['rear_axle_x']):,.0f} มม. ({src})")


def mass_groups(m: Model, meta: dict) -> dict:
    """น้ำหนักแยกกลุ่มชิ้นส่วนของกระบะ (ไม่รวมแชสซีรถ) — แผ่นผนังตู้ที่วางเป็นน้ำหนักที่ขอบพื้น (แบบเสา + ขอบบน)
    นับเป็นแผ่นผนังตู้ ไม่ใช่ "อุปกรณ์/สี/อื่น ๆ" (น้ำหนักเหล็กเท่ากันทุกแบบการคิดผนัง)"""
    mass = m.mass_by_group()
    mass.pop("chassis", None)                        # แชสซีรถ ไม่ใช่ส่วนของกระบะ (ไม่มีน้ำหนักในโมเดล)
    b = meta.get("box")
    if b and b.get("lumped", 0) > 0:
        mass[LUMP] = mass.get(LUMP, 0.0) - b["lumped"]
        if abs(mass[LUMP]) < 1e-6:
            mass.pop(LUMP)
        mass["box_skin"] = mass.get("box_skin", 0.0) + b["lumped"]
    return mass


def _box_as_skin(spec: dict) -> dict:
    """แบบเดียวกันที่แผ่นผนังตู้ช่วยรับ (ขอบเขตแข็ง) — ใช้คำนวณช่วง ไม่ได้บันทึก"""
    sp = copy.deepcopy(spec)
    sp["box"] = {**(sp.get("box") or {}), "_as": "skin"}
    return sp


def _skin_text(bxi: dict, vm: float) -> str:
    """ข้อความแผ่นผนังตู้: ความเค้นในแผ่นเทียบค่าที่แผ่นบางเริ่มโก่ง (ข้อมูล ไม่ตัดสิน)"""
    bk = bxi["buckle"]
    tau = vm / math.sqrt(3.0)
    ef = f" (ความแข็งแผ่น × {fmt_ef(bxi['ef'])})" if bxi["ef"] < 0.999 else ""
    head = (f"แผ่นผนังหนา {bxi['t']:g} มม. ช่องระหว่างเสากว้าง {bk['b']:,.0f} มม. เริ่มโก่ง (ย่น) ที่แรงเฉือนราว "
            f"{bk['tau_cr']:.1f} MPa (ค่าโดยประมาณ แผ่นขอบรองรับธรรมดา)")
    if bxi.get("cal"):            # ปรับเทียบแล้ว: ความแข็งแผ่นมาจากท้ายตกที่วัด (รวมผลแผ่นย่นของหางที่วัดแล้ว) ไม่มีขอบเขตแข็งแล้ว
        return (head + f" — แบบที่ปรับเทียบแล้ว{ef}ให้แรงเฉือนในแผ่นราว {tau:,.1f} MPa"
                + (" เกินค่าที่เริ่มโก่ง: แผ่นอาจย่นเป็นคลื่นระหว่างเสา (ความแข็งที่ปรับเทียบรวมผลนี้ไว้แล้ว) ตรวจรอยย่นและรีเวทของหางจริง"
                   if tau > bk["tau_cr"] else " ยังต่ำกว่าค่าที่เริ่มโก่ง") + " — ข้อมูล ไม่ใช้ตัดสิน")
    if tau > bk["tau_cr"]:
        return (head + f" — แบบแผ่นผนังช่วยรับ{ef}ให้แรงเฉือนในแผ่นราว {tau:,.0f} MPa จึงน่าจะโก่ง: แผ่นยังช่วยรับแรงได้บางส่วน "
                "(ดึงตามแนวทแยงระหว่างเสา) แต่แข็งน้อยกว่าแบบนี้ ค่าจริงจึงอยู่ระหว่างสองแบบ — ข้อมูล ไม่ใช้ตัดสิน")
    return head + f" — แบบแผ่นผนังช่วยรับ{ef}ให้แรงเฉือนในแผ่นราว {tau:,.1f} MPa ยังต่ำกว่าค่าที่เริ่มโก่ง — ข้อมูล ไม่ใช้ตัดสิน"


def _skin_summary(cases: list, bxi: dict) -> dict | None:
    rows = [k for c in cases if not c.get("advisory") for k in c["checks"] if k["part"] == "box_skin" and k["key"] == "vm"]
    if not rows:
        return None
    w = max(rows, key=lambda k: k["value"])
    bk = bxi["buckle"]
    return {"vm": float(w["value"]), "case": w["case"], "where": w["where"], "tau_cr": float(bk["tau_cr"]),
            "sig_cr": float(bk["sig_cr"]), "b": float(bk["b"]), "t": float(bxi["t"]), "ef": float(bxi["ef"]),
            "buckle": bool(w["value"] / math.sqrt(3.0) > bk["tau_cr"]), "cal": bool(bxi.get("cal")),
            "text": _skin_text(bxi, float(w["value"]))}


def box_text(s: dict, bxi: dict) -> str:
    """สมมติฐานผนังตู้ (พิมพ์ในรายงานและหน้าผล)"""
    b = s["box"]
    how = BOX_SHEAR[bxi["shear"]]
    if bxi["cal"] and bxi["shear"] == "skin":        # ปรับเทียบแล้ว: ไม่มีขอบเขตแข็ง ตัดสินที่แบบที่ปรับเทียบ
        how = f"เสา + ขอบบน + แผ่นผนัง (ความแข็งแผ่น × {fmt_ef(bxi['ef'])} จากท้ายตกที่วัด) — ตัดสินที่แบบที่ปรับเทียบแล้ว"
    elif bxi["cal"]:
        how = "เสา + ขอบบนผนัง ช่วยรับแรง (ไม่คิดแผ่นผนัง) — ปรับเทียบแล้ว: ท้ายตกที่วัดใกล้แบบเสา + ขอบบน"
    parts = [f"ผนังตู้สองข้าง สูง {bxi['h']:,.0f} มม.: {how}"]
    if bxi["post"]:
        parts.append(f"เสา {bxi['post']} ทุก {bxi['pitch']:,.0f} มม. ({bxi['n_post']} ต้นต่อข้าง)")
    if bxi["top"]:
        parts.append(f"ขอบบน {bxi['top']}")
    parts.append(f"แผ่นผนังหนา {bxi['t']:g} มม.")
    if bxi["shear"] == "skin" and not bxi["cal"]:
        parts.append(f"ความแข็งแผ่นผนังของขอบเขตแข็ง × {fmt_ef(bxi['ef'])}" + (" (เต็มที่)" if bxi["ef"] >= 0.999 else ""))
    d = bxi.get("deduct") or {}
    src = [f"น้ำหนักตู้จากแบบ {d['items']:,.0f} กก." if d.get("items") else "",
           f"น้ำหนักส่วนที่ไม่อยู่ในโมเดล {d['extra']:,.0f} กก." if d.get("extra") else ""]
    src = " และ ".join(v for v in src if v)
    parts.append(f"น้ำหนักผนังที่อยู่ในโมเดล {bxi['kg']['total']:,.0f} กก. หักออกจาก{src}แล้ว (ไม่นับซ้ำ)" if src
                 else f"น้ำหนักผนังที่อยู่ในโมเดล {bxi['kg']['total']:,.0f} กก.")
    if d.get("short", 0) > 0.5:
        parts.append(f"น้ำหนักตู้ที่กรอกไว้น้อยกว่าผนังที่อยู่ในโมเดล {d['short']:,.0f} กก. — น้ำหนักรวมจึงเพิ่มขึ้นเท่านี้ ตรวจน้ำหนักตู้/ส่วนที่ไม่อยู่ในโมเดล")
    parts.append("หลังคา ผนังหน้า ประตูท้าย คิดเป็นน้ำหนักรอบขอบพื้นอย่างเดียว" + (" · ผนังเป็นประตูหรือแผ่นยึดรีเวท แผ่นช่วยรับได้น้อย" if b.get("from_file") else ""))
    return " · ".join(parts)


BOX_RANGE_KEYS = ("beam", "tail_drop")


def level_sub(x: float, val: str) -> str:
    """ข้อความใต้แถวท้ายตก: ค่าที่กล้องระดับกลางท้ายพื้นอ่านได้ (ตั้งศูนย์ตอนหางเปล่า = เฉพาะส่วนจากของที่วาง)"""
    return (f"กล้องระดับที่กลางท้ายพื้น (x {x:,.0f} y 0) อ่านก่อนและหลังวางของ (ตั้งศูนย์ตอนหางเปล่า) ควรได้ราว {val} "
            "— ค่าในแถวนี้คิดที่ปลายคานยาว และรวมท้ายตกจากน้ำหนักหางเอง")


def _box_ranges(s: dict, bxi: dict, cases: list, bbox: dict | None, tried: bool = True) -> dict:
    """ผนังตู้ (2.13): ขอบเขต [แผ่นผนังช่วยรับ, เสา + ขอบบน] ของความเค้นคานและท้ายตก — ตัดสินที่แบบเสา + ขอบบน
    จนกว่าจะปรับเทียบ (ข้อมูลเสริม ไม่เปลี่ยนผลตัดสิน) · คืนสรุปสำหรับหน้าผล รายงาน และผลวัด"""
    out = {"shear": bxi["shear"], "judged": "skin" if bxi["skin"] else "frame", "calibrated": bxi["cal"], "ef": bxi["ef"],
           "kg": bxi["kg"], "deduct": bxi.get("deduct"), "h": bxi["h"], "t": bxi["t"], "post": bxi["post"],
           "pitch": bxi["pitch"], "top": bxi["top"]}
    skin = _skin_summary(cases, bxi) if bxi["skin"] else ((bbox or {}).get("box") or {}).get("skin")
    out["skin"] = skin
    bc = {c["key"]: c for c in (bbox or {}).get("cases") or []}
    for c in cases:
        o = bc.get(c["key"])
        if not o:
            continue
        if "trailer" in c and "trailer" in o:
            for k in ("tail_drop", "tail_drop_live"):
                a, b = c["trailer"].get(k), o["trailer"].get(k)
                if a is not None and b is not None:
                    c["trailer"][k + "_range"] = [float(min(a, b)), float(max(a, b))]
                    c["trailer"][k + "_skin"] = float(b)
        other = {(k["part"], k["key"]): k for k in o["checks"]}
        for row in c["checks"]:
            if row["key"] not in BOX_RANGE_KEYS:
                continue
            ob = other.get((row["part"], row["key"]))
            if ob is None:
                continue
            fv, kv = float(row["value"]), float(ob["value"])
            if abs(fv - kv) <= 0.005 * max(abs(fv), abs(kv), 1e-9):
                continue
            lo, hi = sorted((fv, kv))
            row["range"] = [lo, hi]
            row["bound"] = {"kind": "box", "value": kv, "util": float(ob["util"]), "where": ob["where"]}
            d = 0 if row["unit"] == "MPa" else 1
            ef = "" if bxi["ef"] >= 0.999 else f" (× {fmt_ef(bxi['ef'])})"
            both = f"เสา + ขอบบน {fv:,.{d}f} · แผ่นผนังช่วยรับเต็มที่{ef} {kv:,.{d}f}"
            judge = " · ตัดสินที่เสา + ขอบบน จนกว่าจะวัดท้ายตกจริงแล้วปรับเทียบผนังตู้"
            if row["key"] == "tail_drop":
                # ค่าในแถวคิดที่ปลายคานยาวและรวมท้ายตกจากน้ำหนักหางเอง — กล้องระดับที่ตั้งศูนย์ตอนหางเปล่าอ่านได้เฉพาะส่วนจากของที่วาง
                lr, lx = (c.get("trailer") or {}).get("tail_drop_live_range"), (c.get("trailer") or {}).get("level_x")
                txt = f"ขอบเขตของค่าในแถวนี้ {lo:,.1f} ถึง {hi:,.1f} มม. (รวมท้ายตกจากน้ำหนักหางเอง): {both}{judge}"
                if lr and lx is not None:
                    row["sub"] = level_sub(lx, f"{lr[0]:.1f}–{lr[1]:.1f} มม. (ขอบเขต แผ่นผนังช่วยรับเต็มที่ – เสา + ขอบบน)")
            else:
                # ความเค้นไม่ได้ลดตามความแข็งแผ่นผนังเสมอ (ที่ตัวคูณ 0.2 ต่ำกว่าที่ 1 ได้ราว 4 %) — ปลายล่างเป็นค่าประมาณ
                txt = (f"ช่วงโดยประมาณ {lo:,.{d}f} ถึง {hi:,.{d}f} {row['unit']} (ค่าที่คาดว่าจะเกิดจริงอยู่ราวช่วงนี้ ปลายล่างไม่ใช่ขอบเขตแน่นอน): "
                       f"{both}{judge}")
            if kv > fv * 1.005 and ob["util"] > FAIL_AT and row["status"] != "info":
                txt += " · แบบแผ่นผนังช่วยรับให้ค่าสูงกว่าและเกินเกณฑ์ — ตรวจชิ้นนี้"
                out.setdefault("skin_over", []).append({"case": c["key"], "label": row["label"], "value": kv})
            row["sub"] = txt + (" · " + row["sub"] if row.get("sub") else "")

    def worst(cs, part, key):
        rows = [k for c in cs if not c.get("advisory") for k in c["checks"] if k["part"] == part and k["key"] == key]
        return max((float(k["value"]) for k in rows), default=None)
    by = {c["key"]: c for c in cases}
    tc = by.get("pallet") or by.get("uniform")
    tr_ = (tc or {}).get("trailer", {})
    td, tl = tr_.get("tail_drop"), tr_.get("tail_drop_live")
    out["tail_case"] = (tc or {}).get("key")
    # judged/skin รวมท้ายตกจากน้ำหนักหางเอง · live = ส่วนจากของที่วาง (ค่าที่กล้องระดับตั้งศูนย์ตอนหางเปล่าอ่านได้)
    out["tail_drop"] = {"judged": td, "live": tl, "live_range": tr_.get("tail_drop_live_range")}
    out["rail"] = {"judged": worst(cases, "rail", "beam")}
    if bbox:
        bb = {c["key"]: c for c in bbox["cases"]}
        out["tail_drop"]["skin"] = (bb.get(out["tail_case"]) or {}).get("trailer", {}).get("tail_drop")
        out["rail"]["skin"] = worst(bbox["cases"], "rail", "beam")
    f1 = lambda v: "—" if v is None else f"{v:,.1f}"
    f0 = lambda v: "—" if v is None else f"{v:,.0f}"
    if bxi["cal"]:
        cal = (s.get("calib") or {}).get("box") or {}
        what = (f"ความแข็งแผ่นผนัง × {fmt_ef(bxi['ef'])} จากท้ายตกที่วัด" if bxi["skin"]
                else "ท้ายตกที่วัดใกล้แบบเสา + ขอบบน (แผ่นผนังไม่ช่วยรับ)")
        tail = (f"ท้ายตกจากของที่วาง (กล้องระดับ ตั้งศูนย์ตอนหางเปล่า) {f1(tl)} มม. · รวมท้ายตกจากน้ำหนักหางเอง {f1(td)} มม."
                if tl is not None else f"ท้ายตก (รวมท้ายตกจากน้ำหนักหางเอง) {f1(td)} มม.")
        note = (f"ผนังตู้ปรับเทียบแล้ว: {what}"
                + (f" (ผลวัดเลขที่ {cal['no']})" if cal.get("no") else "") + (f" วันที่ {cal['date']}" if cal.get("date") else "")
                + f" — ตัดสินที่แบบที่ปรับเทียบแล้ว · คานยาว {f0(out['rail']['judged'])} MPa · {tail}")
    elif bbox:
        lr = out["tail_drop"]["live_range"]
        load = "พาเลท" if out["tail_case"] == "pallet" else "บรรทุกเต็ม"
        tail = (f"ท้ายตกตอนวาง{load} (กล้องระดับที่กลางท้ายพื้น ตั้งศูนย์ตอนหางเปล่า) {f1(lr[0])} ถึง {f1(lr[1])} มม. "
                f"(ค่าน้อย = แผ่นผนังช่วยรับเต็มที่ · ค่าในตารางตรวจรวมท้ายตกจากน้ำหนักหางเอง {f1(out['tail_drop'].get('skin'))} ถึง {f1(td)} มม.)"
                if lr else
                f"ท้ายตก ({load} รวมท้ายตกจากน้ำหนักหางเอง) {f1(out['tail_drop'].get('skin'))} ถึง {f1(td)} มม. (ค่าน้อย = แผ่นผนังช่วยรับเต็มที่)")
        note = (f"ผนังตู้ยังไม่ได้ปรับเทียบ: ตัดสินที่เสา + ขอบบน (ไม่คิดแผ่นผนัง ปลอดภัยไว้ก่อน) · ขอบเขตที่คาดว่าจะวัดได้จริง: "
                f"{tail} · คานยาวราว {f0(out['rail'].get('skin'))} ถึง {f0(out['rail']['judged'])} MPa (ประมาณ) — ช่วงนี้ยังไม่ใช่คำตัดสิน "
                "วัดท้ายตกของหางจริงตอนวางพาเลท แล้วกดปรับเทียบ \"ผนังตู้\" ในหน้าผลวัดจริง")
    elif bxi["bound"] and tried:
        note = "ผนังตู้: คำนวณขอบเขตแผ่นผนังช่วยรับไม่ได้ — ตัดสินที่เสา + ขอบบน (ปลอดภัยไว้ก่อน)"
    elif bxi["bound"]:
        note = "ผนังตู้ยังไม่ได้ปรับเทียบ: ตัดสินที่เสา + ขอบบน (ไม่คิดแผ่นผนัง ปลอดภัยไว้ก่อน) — รอบนี้ไม่ได้คำนวณขอบเขต"
    elif bxi["skin"]:
        note = "แบบแผ่นผนังช่วยรับ (ขอบเขต ไม่ใช่คำตัดสิน)"
    else:
        note = "ผนังตู้คิดเป็นเสา + ขอบบน ไม่คิดแผ่นผนัง (ปลอดภัยไว้ก่อน) — ของจริงที่แผ่นผนังยึดแน่นจะแข็งกว่านี้"
    if skin and skin.get("buckle") and bxi["cal"]:
        note += (f" · แผ่นผนังอาจย่นระหว่างเสา: แรงเฉือนในแผ่นราว {skin['vm'] / math.sqrt(3):,.0f} MPa เกินค่าที่แผ่นหนา "
                 f"{skin['t']:g} มม. เริ่มโก่ง (ราว {skin['tau_cr']:.1f} MPa) — ตรวจรอยย่นและรีเวทของหางจริง")
    elif skin and skin.get("buckle"):
        note += (f" · แผ่นผนังน่าจะโก่ง (ย่น) ในแบบแผ่นผนังช่วยรับ: แรงเฉือนในแผ่นราว {skin['vm'] / math.sqrt(3):,.0f} MPa "
                 f"เกินค่าที่แผ่นหนา {skin['t']:g} มม. เริ่มโก่ง (ราว {skin['tau_cr']:.1f} MPa) ของจริงจึงแข็งน้อยกว่าขอบเขตแข็ง")
    out["note"] = note
    return out


# สัดส่วนงานของแต่ละขั้น (ร้อยละสะสม) สำหรับหน้าต่างสถานะ — วัดจากเวลาจริงของแบบตั้งต้น
PROG = {"build": 2.0, "solve": 5.0, "bound": 72.0, "cases": 86.0, "rules": 95.0, "mesh": 96.0, "end": 98.0}


def analyze(spec: dict, detail: bool = True, bounds: bool = True, progress=None) -> dict:
    """สร้างโมเดล แก้ทุกกรณีโหลด และสรุปผลตรวจ — คืนค่าที่แปลงเป็น JSON ได้

    progress(ร้อยละ 0–100, ข้อความขั้นตอน, ร้อยละเมื่อจบขั้นนี้): เรียกเมื่อเข้าขั้นใหม่ ให้หน้าจอแสดงสถานะ
    ระหว่างคำนวณ (รุ่น 2.16) — ค่าที่สามให้หน้าจอขยับแถบระหว่างรอขั้นที่ใช้เวลานาน โดยไม่เกินขั้นถัดไป
    bounds=False: ไม่คำนวณช่วงค่าที่ยังไม่รู้ (แชสซี) — ผู้ช่วยหาน้ำหนักบรรทุกสูงสุดใช้ เพราะช่วงไม่ใช้ตัดสิน"""
    t0 = time.time()

    def say(pct, text, to=None):
        cancel.check()                 # ทุกขั้นเป็นจุดพักที่ยกเลิกงานได้ (2.73) แม้ผู้เรียกไม่ได้ขอความคืบหน้า
        if progress:
            progress(float(pct), text, float(to if to is not None else pct))

    say(PROG["build"], "ตรวจค่าแบบและสร้าง Mesh", PROG["solve"])
    m, meta = build(spec)
    s = meta["spec"]
    t1 = time.time()
    n_lc = sum(1 for lc in m.cases if not lc.info.get("hidden"))
    t_solve = f"แก้สมการ {6 * len(m.coords):,} องศาอิสระ · {n_lc} กรณีโหลด"
    span = PROG["bound"] - PROG["solve"]
    say(PROG["solve"], t_solve, PROG["solve"] + 0.06 * span)
    try:
        res = solve(m, (lambda q, q2: say(PROG["solve"] + span * q, t_solve, PROG["solve"] + span * q2)) if progress else None)
    except Unstable as e:
        raise ValueError(str(e)) from e
    t2 = time.time()
    lim = s["limits"]
    X = m.coords
    N, xs, ys = meta["N"], meta["xs"], meta["ys"]
    cm_i, jr = meta["cm_i"], meta["jr"]
    groups = sorted(({b.group for b in m.beams if not b.rigid} | {sh.group for sh in m.shells}) - {"chassis"})
    bgroup = np.array([("" if b.rigid else b.group) for b in m.beams])
    bfy = np.array([b.mat["fy"] for b in m.beams])
    # รุ่น 2.77: ปลายคานที่นับในความเค้นดัดเฉพาะที่ของเอว/ขาตั้ง — ไม่นับจุดที่คานชิ้นอื่น (ต่างทิศ) หรือตัวต่อแข็งมาต่อ
    leg_ok = None
    if any(b.leg > 0 and any(b.own) for b in m.beams):
        Xc = m.coords
        ends: dict = {}
        for i, b in enumerate(m.beams):
            d = Xc[b.n2] - Xc[b.n1]
            nrm = float(np.linalg.norm(d))
            d = d / nrm if nrm > 0 else d
            for nd in (b.n1, b.n2):
                ends.setdefault(nd, []).append((b.rigid, d))
        leg_ok = np.zeros((len(m.beams), 2))
        for i, b in enumerate(m.beams):
            if b.rigid or not (b.leg > 0 and any(b.own)):
                continue
            d = Xc[b.n2] - Xc[b.n1]
            d = d / np.linalg.norm(d)
            for e_, nd in enumerate((b.n1, b.n2)):
                leg_ok[i, e_] = 0.0 if any(rg or abs(float(d @ dj)) < 0.9 for rg, dj in ends[nd]) else 1.0
    mass = mass_groups(m, meta)
    body_kg = sum(mass.values())
    bound = None
    if bounds:
        say(PROG["bound"], "คำนวณช่วงของค่าที่ยังไม่รู้ (แชสซีรถ ผนังตู้)", PROG["cases"])
        try:
            bound = _flex_bound(s)
        except (ValueError, Unstable):                # ช่วงเป็นข้อมูลเสริม: คำนวณไม่ได้ = ไม่แสดงช่วง ไม่ทำให้ผลหลักล้ม
            bound = None
    bxi = meta.get("box")
    bbox = None                                      # ขอบเขตแข็งของผนังตู้: แบบเดียวกันที่แผ่นผนังช่วยรับ (ไม่ใช้ตัดสิน)
    if bounds and bxi and bxi["bound"]:
        try:
            bbox = analyze(_box_as_skin(spec), detail=False, bounds=False)
        except (ValueError, Unstable):
            bbox = None
    needs_chassis = []

    cases_out, checks = [], []
    hot_by: dict[str, np.ndarray] = {}
    nl_by: dict[str, dict] = {}
    zone = _link_zone(meta, X)                       # รอบจุดต่อแข็งเกร็งบนแผ่นพื้น (A5)
    meta["link_zone"] = zone
    mode = plate_nl.judged_mode(s)
    nl_on = has_bays(meta) and meta["floor_structural"]
    dead_nl: dict = {}

    def _dead(sup):
        """ผลน้ำหนักโครงอย่างเดียวของการรองรับนี้ + ส่วนแผ่นพื้นยุบมาก (เกจตั้งศูนย์ตอนตัวรถเปล่า)"""
        r_ = res.get(f"dead_{sup}")
        if r_ is None:
            return None, None
        if sup not in dead_nl:
            dead_nl[sup] = _floor_nl(meta, r_["u"][N, 2], 1.0, mode, stress=False, nn=len(X)) if nl_on else None
        return r_, dead_nl[sup]

    i_lc = 0
    for lc in m.cases:
        if not lc.info.get("hidden"):
            say(PROG["cases"] + (PROG["rules"] - PROG["cases"]) * i_lc / max(1, n_lc),
                f"ตรวจเกณฑ์ กรณีที่ {i_lc + 1}/{n_lc}: {lc.title}",
                PROG["cases"] + (PROG["rules"] - PROG["cases"]) * (i_lc + 1) / max(1, n_lc))
            i_lc += 1
        if lc.info.get("hidden"):                    # กรณีช่วยคำนวณ (น้ำหนักโครงอย่างเดียว) ไม่แสดง
            continue
        r = res[lc.name]
        u = r["u"]
        advisory = bool(lc.info.get("advisory"))
        sup = meta["sup"][lc.support]
        hot = np.zeros(len(X), bool)
        if sup["discrete"]:
            hot[[n for n in sup["labels"] if n < len(hot)]] = True
        hot[meta["hot"]] = True
        for node, _f in lc.node_forces:
            hot[node] = True
        mask = hot | zone                              # ไม่นำมาตัดสิน: จุดรองรับ และรอบจุดต่อแข็งเกร็ง
        hot_by[lc.name] = mask
        gf = lc.info["gf"]
        wz = u[N, 2]                                   # (nx, ny)
        # แผ่นพื้นยุบมาก (A4): ระยะยุบที่น้ำหนักใช้งาน · ตัวคูณความเค้นที่น้ำหนักของกรณีนี้
        fnl = _floor_nl(meta, wz / gf, gf, mode, nn=len(X)) if nl_on else None
        if fnl:
            nl_by[lc.name] = {"vm": fnl["S"]["judged"], "dz": fnl["dz"]}
        rows = []

        def add(part, what, value, limit, unit, where="", kind_="stress", key="", fy=None, info=False):
            if kind_ == "defl":           # ระยะยุบตัดสินที่น้ำหนักใช้งานจริง ไม่คูณตัวคูณแรงกระแทก
                value = value / lc.info["gf"]
            util = value / limit if limit else 0.0
            st = "info" if advisory or info else _status(util)
            # key: ชื่อรายการตรวจที่คงที่ (ไม่ขึ้นกับระยะช่วงในข้อความ) ใช้จับคู่ก่อน-หลังและหาน้ำหนักบรรทุกสูงสุด
            row = {"case": lc.name, "part": part, "label": GROUP_LABEL.get(part, part), "what": what,
                   "value": float(value), "limit": float(limit), "unit": unit, "util": float(util),
                   "status": st, "where": where, "kind": kind_, "key": key or kind_}
            if fy:                        # ความเค้นเทียบจุดคราก (ไม่หารค่าความปลอดภัย) ให้คนอ่านไม่สับสนกับ "เทียบเกณฑ์"
                row["fy"] = float(fy)
            rows.append(row)
            return row

        # ความเค้น
        for g in groups:
            if g == "floor" and not meta["floor_structural"]:
                continue
            if g in r["group_node_vm"]:
                lin_vm = r["group_node_vm"][g]
                sc = fnl["S"]["judged"] if (fnl and g == "floor") else None
                raw = lin_vm * sc if sc is not None else lin_vm
                vm = np.where(mask, 0.0, raw)
                n = int(vm.argmax())
                fy = next(sh.mat["fy"] for sh in m.shells if sh.group == g)
                row = add(g, "ความเค้นฟอนมิสเซส", vm[n], fy / lim["sf"], "MPa",
                          f"x={X[n, 0]:.0f} y={X[n, 1]:.0f} z={X[n, 2]:.0f}", key="vm", fy=fy, info=(g == "box_skin"))
                if g == "box_skin":                    # แผ่นผนังตู้: ไม่ตัดสิน (ความแข็งไม่แน่นอน) บอกว่าน่าจะโก่งหรือไม่
                    row["sub"] = _skin_text(bxi, float(vm[n]))
                xb = float(fnl["x"][n]) if sc is not None else 0.0
                if sc is not None:                     # ข้อมูลให้ผู้ช่วยหาน้ำหนักบรรทุกสูงสุด (ส่วนเชิงเส้นเป็นเส้นตรงกับน้ำหนัก)
                    row["nl"] = {"kind": "stress", "x": xb, "ba": float(fnl["ba"][n]), "lin": float(lin_vm[n]),
                                 "mode": mode}
                    parts = _node_bays(meta, fnl["bays"], n, gf)
                    if len(parts) > 1:                 # จุดบนแนวคาน: ตัวคูณเฉลี่ยถ่วง x ของทุกช่องที่จุดนี้อยู่
                        row["nl"]["parts"] = parts
                if xb > plate_nl.ON:                   # แผ่นยุบมาก: ค่าเชิงเส้นสูงเกินจริง แสดงช่วงที่คาดว่าจะเกิดจริง
                    lo_, hi_ = (float(lin_vm[n] * fnl["S"][k_][n]) for k_ in ("held", "free"))
                    row.update(lin=float(lin_vm[n]), range=[min(lo_, hi_), max(lo_, hi_)])
                    row["sub"] = (f"แผ่นยุบมาก มีแรงดึงในแผ่นช่วยรับ: ค่าที่คาดว่าจะเกิดจริง {min(lo_, hi_):,.0f}–{max(lo_, hi_):,.0f} MPa"
                                  f" ({'ตัดสินตามที่ปรับเทียบ' if mode else 'ตัดสินที่ค่าบน'})"
                                  + (f" · ค่าเชิงเส้น {lin_vm[n]:,.0f} MPa ไม่ใช่ค่าจริง (แผ่นยุบเกินความหนา)"
                                     if xb > plate_nl.NOT_PHYSICAL else f" · ค่าเชิงเส้น (ปลอดภัยไว้ก่อน) {lin_vm[n]:,.0f} MPa"))
                # ยอดความเค้นรอบจุดต่อแข็งเกร็ง (A5): ไม่นำมาตัดสิน แต่บอกให้รู้ว่าที่รอยต่อมีค่าเฉพาะจุดสูงกว่า
                hz = np.where(hot | ~zone, 0.0, raw)
                k_ = int(hz.argmax())
                if hz[k_] > vm[n] * 1.0001 and hz[k_] > 0:
                    hr = add(g, "ความเค้นเฉพาะจุดที่รอยต่อคาน (ไม่นำมาตัดสิน)", hz[k_], fy / lim["sf"], "MPa",
                             f"x={X[k_, 0]:.0f} y={X[k_, 1]:.0f} z={X[k_, 2]:.0f}", key="vm_hot", fy=fy, info=True)
                    hr["sub"] = (f"ห่างจุดต่อคานไม่เกิน {LINK_R:g} มม. — ค่าเฉพาะจุดนี้ขึ้นกับขนาด Mesh ไม่ใช่ค่าที่ใช้ตัดสิน"
                                 " ถ้าต้องการรู้ค่าจริงให้วัดด้วย Strain gauge ใกล้รอยเชื่อม")
            sel = np.flatnonzero(bgroup == g)
            if len(sel):
                k = sel[int(r["beam_stress"][sel].argmax())]
                b = m.beams[k]
                c = (X[b.n1] + X[b.n2]) / 2
                add(g, "ความเค้นรวม (ดัด+แรงตามแนว+เฉือน)", r["beam_stress"][k], bfy[k] / lim["sf"],
                    "MPa", f"x={c[0]:.0f} y={c[1]:.0f}", key="beam", fy=bfy[k])
                bl = r.get("beam_leg")
                if bl is not None and leg_ok is not None and float((bl[sel] * leg_ok[sel]).max()) > 0:
                    # รุ่น 2.77: เอว/ขาตั้งของราง-ฉากที่เชื่อมติดพื้นงอออกนอกระนาบเมื่อพื้นหมุนที่แนวเชื่อม — ความเค้นเฉพาะที่ ไม่นำมาตัดสิน
                    # ชนิดแถว "local" (ไม่ใช่ "stress") และไม่แนบจุดคราก: ส่วนที่รวบแถวความเค้น (คำเตือนถึงจุดคราก วิเคราะห์เชิงลึก ผู้ช่วย) จึงไม่นับแถวนี้
                    q = bl[sel] * leg_ok[sel]
                    k, e_ = divmod(int(q.argmax()), 2)
                    k = sel[k]
                    b = m.beams[k]
                    c = X[b.n2 if e_ else b.n1]
                    lr = add(g, "ความเค้นดัดเฉพาะที่ของเอว/ขาตั้งที่แนวเชื่อมกับพื้น (ไม่นำมาตัดสิน)", float(q.max()), bfy[k] / lim["sf"],
                             "MPa", f"x={c[0]:.0f} y={c[1]:.0f}", kind_="local", key="leg_bend", info=True)
                    lr["sub"] = ("พื้นหมุนที่แนวเชื่อมแต่ปีกล่าง/ขานอนถูกรั้งไว้ เอว/ขาตั้งจึงงอออกนอกระนาบ — ค่าประมาณจากสปริง k = 3D/h "
                                 "ของโมเดลคาน (ข้อสมมติของโปรแกรม) ไม่นับจุดที่ชิ้นอื่นตัดผ่าน (ตรงนั้นของจริงมีรอยเชื่อมกับชิ้นที่ตัดช่วยจับ) "
                                 "เป็นความเค้นเฉพาะที่จากการเสียรูป ไม่รวมในความเค้นรวมของคานและไม่ใช้ตัดสิน")

        # ช่วงค่าที่คาดว่าจะวัดได้จริง: จุดยึดแข็ง – วางบนแชสซีที่อ่อนตัว (2.12 A12) · ไม่เปลี่ยนผลตัดสิน
        bc = (bound or {}).get("cases", {}).get(lc.name) if not advisory else None
        if bc:
            for row in rows:
                hb = bc.get(row["part"]) if row["key"] == "beam" else None
                if not hb:
                    continue
                lo_, hi_ = sorted((row["value"], hb[0]))
                row["range"] = [lo_, hi_]
                row["bound"] = {"kind": "chassis", "value": hb[0], "util": hb[0] / row["limit"] if row["limit"] else 0.0,
                                "where": f"x={hb[1]:.0f} y={hb[2]:.0f}"}
                need = row["limit"] and hb[0] / row["limit"] > FAIL_AT
                lo_lab = f"จุดยึดยุบได้ {meta['mount_k']:,.0f} นิวตัน/มม." if meta.get("mount_k") else "จุดยึดแข็ง"
                row["sub"] = (f"ค่าที่คาดว่าจะวัดได้จริง {lo_:,.0f}–{hi_:,.0f} MPa ({lo_lab} – แชสซีรถอ่อนตัว)"
                              f" · ตัดสินที่{lo_lab}"
                              + (f" · ค่าบนเกินเกณฑ์ ({pct(hb[0] / row['limit'])} %) — ต้องมีข้อมูลแชสซี" if need else ""))
                if need:
                    row["needs"] = "chassis"
                    needs_chassis.append(row)
        elif meta.get("chassis") and not advisory:
            for row in rows:
                if row["part"] in BOUND_PARTS and row["key"] == "beam":
                    row["sub"] = "วางบนแชสซีตามข้อมูลที่กรอก (ฐานล้อ ตำแหน่งเพลา หน้าตัดราง)"

        # ระยะยุบ
        if fnl and fnl["sag"]:                         # พื้นยุบระหว่างคานขวาง (ช่องที่ใกล้เกณฑ์มากสุด)
            bs = fnl["sag"]
            i, j = bs["at"]
            row = add("floor", f"พื้นยุบระหว่างคานขวาง (ช่วง {bs['span']:.0f} มม.)", bs["value"] * gf,
                      bs["span"] / lim["floor_ratio"], "มม.", f"x={xs[i]:.0f} y={ys[j]:.0f}", "defl", "floor_sag")
            row["nl"] = {"kind": "sag", "t": meta["tf"], "mode": mode, "ratio": float(lim["floor_ratio"]),
                         "bays": fnl["per_bay"]}
            if bs["on"]:
                row.update(lin=bs["lin"], range=[bs["held"], bs["free"]])
                row["sub"] = (f"ค่าที่คาดว่าจะวัดได้จริง {bs['held']:.1f}–{bs['free']:.1f} มม."
                              f" ({plate_nl.MODE_LABEL['held']}–{plate_nl.MODE_LABEL['free']}"
                              f" · {f'ปรับเทียบแล้ว ตัดสินที่{plate_nl.MODE_LABEL[mode]} {bs[mode]:.1f} มม.' if mode in ('held', 'free') else 'ตัดสินที่ค่าบน'})"
                              f" · ค่าเชิงเส้น (ปลอดภัยไว้ก่อน) {bs['lin']:.1f} มม.")
        # คานขวาง: กลางช่วงระหว่างคานยาว (ตัวที่พาดระหว่างคานยาว) และปลายตก (ตัวที่ยื่นเลยคานยาว — รวมคานยื่น รุ่น 2.36)
        cmid, ctip = meta.get("cm_mid", cm_i), meta.get("cm_tip", cm_i)
        a, b = jr
        if cmid:
            mid_rel = wz[cmid][:, a:b + 1] - ((wz[cmid][:, [a]] + wz[cmid][:, [b]]) / 2)
            k = np.unravel_index(np.abs(mid_rel).argmax(), mid_rel.shape)
            span = ys[b] - ys[a]
            add("cross", f"คานขวางแอ่นระหว่างคานยาว (ช่วง {span:.0f} มม.)", abs(mid_rel[k]),
                span / lim["beam_ratio"], "มม.", f"x={xs[cmid[k[0]]]:.0f}", "defl", "cross_mid")
        over = ys[a] - ys[0]
        if ctip and over > 50:
            tip = np.abs(np.c_[wz[ctip][:, 0] - wz[ctip][:, a], wz[ctip][:, -1] - wz[ctip][:, b]])
            k = np.unravel_index(tip.argmax(), tip.shape)
            add("cross", f"ปลายคานขวางตก (ยื่น {over:.0f} มม.)", tip[k],
                over / lim["cantilever_ratio"], "มม.", f"x={xs[ctip[k[0]]]:.0f}", "defl", "cross_tip")
        # คานยาว: เทียบเส้นตรงระหว่างจุดรองรับ
        ref_x = sorted({round(X[n, 0], 1) for n in sup["labels"]}) if sup["discrete"] else []
        tail_drop = tail_live = level_x = None
        if len(ref_x) >= 2:
            ir0, ir1 = meta["ir"]
            rx = xs[ir0:ir1 + 1]
            rw = np.mean([[u[meta["RN"][j][i], 2] for i in range(ir0, ir1 + 1)] for j in jr], axis=0)
            if s["kind"] == "trailer":
                xa = float(s["tow"]["axle_x"])
                wa = float(np.interp(xa, rx, rw))
                xc_, wc = X[meta["coupling"], 0], 0.0
                chord = wc + (wa - wc) * (rx - xc_) / (xa - xc_)
                rel = rw - chord
                tail_drop = float(-rel[-1]) / lc.info["gf"]
                tr = add("rail", "ท้ายตก เทียบเส้นตรงหัวลาก–เพลา", abs(rel[-1]),
                         float((s.get("rules") or {}).get("tail_drop", 20.0)), "มม.", f"x={rx[-1]:.0f}", "defl", "tail_drop")
                # ที่กล้องระดับอ่านได้: กลางท้ายพื้น (x = ความยาวพื้น y = 0) อ่านก่อนและหลังวางของ (ตั้งศูนย์ตอนหางเปล่า)
                # ปริมาณเดียวกับตารางเทียบผลวัด "ท้ายตกเทียบเส้นหัวลาก–เพลา" — ค่าในแถวคิดที่ปลายคานยาว รวมน้ำหนักหางเอง
                r_dead, f0 = _dead(lc.support)
                if r_dead is not None and lc.info["payload_kg"] > 0 and gf == 1.0:
                    nt = int(N[-1, int(np.abs(ys).argmin())])

                    def _tail(uu, fz):
                        rw_ = np.mean([[uu[meta["RN"][j][i], 2] for i in range(ir0, ir1 + 1)] for j in jr], axis=0)
                        wa_, wc_ = float(np.interp(xa, rx, rw_)), float(uu[meta["coupling"], 2])
                        xt = float(X[nt, 0])
                        return -(float(uu[nt, 2]) + (float(fz["dz"][nt]) if fz else 0.0)
                                 - (wc_ + (wa_ - wc_) * (xt - xc_) / (xa - xc_)))
                    tdl = _tail(u, fnl) - _tail(r_dead["u"], f0)
                    tail_live, level_x = float(tdl), float(X[nt, 0])
                    tr["sub"] = level_sub(level_x, f"{tdl:.1f} มม.")
            else:
                x0_, x1_ = ref_x[0], ref_x[-1]
                w0, w1 = float(np.interp(x0_, rx, rw)), float(np.interp(x1_, rx, rw))
                rel = rw - (w0 + (w1 - w0) * (rx - x0_) / (x1_ - x0_))
                inside = (rx >= x0_) & (rx <= x1_)
                if inside.any():
                    k = int(np.abs(np.where(inside, rel, 0)).argmax())
                    add("rail", f"คานยาวแอ่นระหว่างจุดรองรับ (ช่วง {x1_ - x0_:.0f} มม.)", abs(rel[k]),
                        (x1_ - x0_) / lim["beam_ratio"], "มม.", f"x={rx[k]:.0f}", "defl", "rail_span")
                for end, ov in ((0, x0_ - rx[0]), (-1, rx[-1] - x1_)):
                    if ov > 50:
                        add("rail", f"ปลายคานยาวตก (ยื่น {ov:.0f} มม.)", abs(rel[end]),
                            ov / lim["cantilever_ratio"], "มม.", f"x={rx[end]:.0f}", "defl",
                            "rail_tip_front" if end == 0 else "rail_tip_rear")
        if meta["side_rows"] and lc.name == "side":
            H = float(s["sides"]["h"])
            topn = np.array([[row[-1] for row in rows_] for rows_ in meta["side_rows"].values()])
            base = np.array([[row[0] for row in rows_] for rows_ in meta["side_rows"].values()])
            d = np.abs(u[topn, 1] - u[base, 1])
            k = np.unravel_index(d.argmax(), d.shape)
            add("side", f"ขอบบนฝาข้างเบ่งออก (ฝาสูง {H:.0f} มม.)", d[k], H / lim["cantilever_ratio"] * 2,
                "มม.", f"x={X[topn[k], 0]:.0f}", "defl", "side_bulge")

        # แรงที่จุดรองรับ (จุดตรึง + สปริงของจุดยึด/แชสซี)
        reac: dict[str, float] = {}
        nreac = _node_reac(r, sup["labels"])
        for node, lab in sup["labels"].items():          # เรียงตามจุดรองรับ (หน้าไปท้าย) ไม่ใช่ตามชนิดการยึด
            if node in nreac:
                reac[lab] = reac.get(lab, 0.0) + nreac[node]
        if sup["discrete"] and lc.support == "rest" and nreac:
            # จุดยึดถูกดึงขึ้น (น็อตยึดรับแรงดึง) — บอกเป็นข้อมูล ไม่ใช้ตัดสิน (2.12 A15)
            n_up = min(nreac, key=nreac.get)
            kg_up = -nreac[n_up] / G * 1000 / gf
            if kg_up > 0.5:
                ur = add("mount", f"{sup['labels'][n_up]} ถูกดึงขึ้น (น็อตยึดรับแรงดึง)", kg_up, 0.0, "กก.",
                         f"x={X[n_up, 0]:.0f} y={X[n_up, 1]:.0f}", "reac", "mount_uplift", info=True)
                ur["sub"] = "จุดยึดนี้ไม่ได้กดลงบนแชสซี แต่ถูกดึงขึ้น — ตรวจขนาดน็อต/ขายึดให้รับแรงดึงได้"
        total_kg = float(-r["applied"][2]) / G * 1000
        ud = u[:, :3] / gf                             # น้ำหนักใช้งาน · แผ่นพื้นยุบมาก: ใช้ค่าที่คาดว่าจะวัดได้จริง (ค่าที่ใช้ตัดสิน)
        if fnl:
            ud = ud.copy()
            ud[:, 2] += fnl["dz"]
        n_dz = int(ud[:, 2].argmin())                  # จุดที่ยุบมากที่สุด: บอกตำแหน่งให้วัดของจริงที่จุดเดียวกัน
        # ค่าที่ไดอัลเกจอ่านได้ที่จุดเดียวกัน (2.12 ตรวจรับ): ตั้งศูนย์ตอนตัวรถเปล่า แล้ววางของ = ยุบเฉพาะส่วนที่ของทำให้เพิ่ม
        # เทียบพื้นที่ไม่ขยับ — ปริมาณเดียวกับค่าโปรแกรมในตารางเทียบผลวัด (measure: ค่าวางของ − ค่าก่อนวาง)
        live = live_rng = None
        r_dead, f0 = _dead(lc.support)
        if r_dead is not None and lc.info["payload_kg"] > 0:
            w0 = float(r_dead["u"][n_dz, 2]) + (float(f0["dz"][n_dz]) if f0 else 0.0)
            live = float(-(ud[n_dz, 2] - w0))
            if fnl and fnl["sag"] and any(abs(fnl["dz_modes"][md][n_dz]) > 1e-9 for md in plate_nl.MODES):
                live_rng = [float(-(u[n_dz, 2] / gf + fnl["dz_modes"][md][n_dz] - float(r_dead["u"][n_dz, 2])
                                   - (float(f0["dz_modes"][md][n_dz]) if f0 else 0.0))) for md in plate_nl.MODES]
        info = {"key": lc.name, "title": lc.title, "note": lc.info["note"], "support": lc.support,
                "factor": gf, "payload_kg": lc.info["payload_kg"], "advisory": advisory,
                "total_kg": total_kg / gf,
                "reactions": [{"label": k, "n": v, "kg": v / G * 1000 / gf} for k, v in reac.items()],
                "max_disp": float(np.abs(ud).max()),
                "max_dz": float(-ud[:, 2].min()),
                "max_dz_at": [round(float(X[n_dz, 0])), round(float(X[n_dz, 1]))],
                # ช่วงที่คาดว่าจะวัดได้จริง ณ จุดเดียวกัน [ขอบแผ่นยึดแน่น, เลื่อนได้] — มีเฉพาะเมื่อแผ่นพื้นยุบมาก
                "max_dz_range": ([float(-(u[n_dz, 2] / gf + fnl["dz_modes"][md][n_dz])) for md in plate_nl.MODES]
                                 if fnl and fnl["sag"] and any(abs(fnl["dz_modes"][md][n_dz]) > 1e-9 for md in plate_nl.MODES)
                                 else None),
                "max_dz_mode": mode if (fnl and fnl["sag"]) else None,       # ขอบแผ่นที่ปรับเทียบแล้ว (None = ตัดสินที่ค่าบน)
                "max_dz_live": live, "max_dz_live_range": live_rng,
                "unbalance": r["unbalance"], "checks": rows}
        if s["kind"] == "trailer":
            ball = reac.get("หัวลาก (ลูกบอล)", 0.0) / G * 1000 / gf
            info["reactions"].append({"label": "ล้อ เพลา แหนบ (ไม่อยู่บนโครง)", "n": 0.0,
                                      "kg": float(s.get("unsprung_kg", 0))})
            gross = info["total_kg"] + float(s.get("unsprung_kg", 0))
            info["trailer"] = {"ball_kg": ball, "gross_kg": gross,
                               "ball_pct": 100 * ball / gross if gross else 0.0,
                               "axle_kg": gross - ball, "tail_drop": tail_drop, "tail_drop_live": tail_live,
                               "level_x": level_x}
            if meta.get("tow_ties"):                         # แรงที่รอยต่อโครงคันลากกับโครงบน (รวมตัวคูณของกรณีนั้น)
                info["trailer"]["joint"] = _tow_joint(meta, r)
        worst = max((c for c in rows if c["status"] != "info"), key=lambda c: c["util"], default=None)
        if lc.name == "point" and "point0" in res:
            pa = _point_allow(meta, m, r, res["point0"], mask, lim, gf)
            if pa:
                info["point"] = pa
        info["status"] = "info" if advisory else (worst["status"] if worst else "pass")
        info["worst"] = worst
        cases_out.append(info)
        checks.extend(rows)

    say(PROG["rules"], "ตรวจข้อกำหนดและสรุปผล", PROG["mesh"])
    box_out = _box_ranges(s, bxi, cases_out, bbox, tried=bounds) if bxi else None

    _, cg = m.mass_cg()
    unsprung = float(s.get("unsprung_kg") or 0) if s["kind"] == "trailer" else 0.0
    out = {"spec": meta.get("spec_nominal") or s, "name": s.get("name", ""), "kind": s["kind"],
           "program_version": _program_version(),
           "mass": {"groups": [{"group": g, "label": GROUP_LABEL.get(g, g), "kg": kg}
                               for g, kg in sorted(mass.items(), key=lambda kv: -kv[1])],
                    "body_kg": body_kg, "cg_x": float(cg[0]), "cg_z": float(cg[2]),
                    # แยกให้เทียบกับใบชั่งได้ (2.12): เหล็กที่อยู่ในโมเดล · น้ำหนักที่กรอกเพิ่ม (ไม่ได้คิดกำลัง) · ล้อ เพลา แหนบ
                    "steel_kg": body_kg - mass.get(LUMP, 0.0), "lump_kg": mass.get(LUMP, 0.0),
                    "unsprung_kg": unsprung, "expected_scale_kg": body_kg + unsprung,
                    "extra": meta.get("extra_placed") or []},
           "cases": cases_out, "rules": _rules(s, cases_out, body_kg, float(cg[0])),
           "sections": {k: v.to_dict() for k, v in meta["sec"].items()},
           "model": {"nodes": len(X), "shells": len(m.shells), "beams": len(m.beams),
                     "dof": 6 * len(X), "mesh": s["mesh"]}}
    _calib_tags(s, cases_out, out["rules"])
    bal = balance(s, cases_out)
    if bal:
        out["balance"] = bal
    wc = calib_info(s).get("weigh")
    if wc and wc.get("steel_kg_at_weigh") is not None:
        # ชั่งแล้ว แก้แบบทีหลัง: น้ำหนักที่ควรชั่งได้ = ใบชั่ง + เหล็กที่เปลี่ยน (ส่วนที่ไม่อยู่ในโมเดลคงเดิม)
        dk = out["mass"]["steel_kg"] - float(wc["steel_kg_at_weigh"])
        out["mass"]["weigh"] = {"total": wc.get("total"), "ball": wc.get("ball"), "date": wc.get("date"),
                                "mid": wc.get("mid"), "no": wc.get("no"), "steel_delta": float(dk)}
    out["calib"] = calib_list(s)
    if box_out:
        out["box"] = box_out
        out["box_note"] = box_out["note"]
        out["mass"]["box"] = {"model_kg": bxi["kg"], "deduct": bxi.get("deduct")}
    if (s.get("asbuilt") or {}).get("members"):
        out["asbuilt"] = asbuilt_rows(meta.get("spec_nominal") or s)
    sn = meta.get("spec_nominal") or s
    out["asbuilt_avail"] = {g: str(_get(sn, ps[0])) for g, ps in ASBUILT_PATHS.items()
                            if ps and _get(sn, ps[0]) not in (None, "") and not isinstance(_get(sn, ps[0]), dict)}
    judged = [c for c in checks if c["status"] != "info"] + [r for r in out["rules"] if r["status"] != "info"]
    # รุ่น 2.70: ผลรวม = สถานะที่แย่ที่สุดของทุกแถวที่ตัดสิน (ไม่ผ่าน > ก้ำกึ่ง > ผ่าน) — เดิมใช้สถานะของแถวที่ใช้ไปมากสุด
    # แถวข้อกำหนดน้ำหนัก (ผ่านได้ถึง 95–100 %) ที่ใช้ไปมากกว่าแถวโครงสร้างที่ก้ำกึ่ง (90 % ขึ้นไป) จึงเคยทำให้ผลรวมขึ้นว่า "ผ่าน"
    sev = {"fail": 2, "marginal": 1}
    worst = max(judged, key=lambda c: (sev.get(c["status"], 0), c["util"]), default=None)
    out["status"] = worst["status"] if worst else "pass"
    out["worst"] = worst
    out["status_label"] = STATUS_LABEL[out["status"]]
    st = max((c for c in checks if c["kind"] == "stress" and c["status"] != "info"),
             key=lambda c: c["util"], default=None)
    if st and st["util"] > 0:
        out["min_sf"] = {"value": lim["sf"] / st["util"], "case": st["case"], "label": st["label"],
                         "title": next(c["title"] for c in cases_out if c["key"] == st["case"]),
                         "stress": st["value"], "required": lim["sf"]}
    out["materials"] = {n: {"E": v["E"], "nu": v["nu"], "fy": v["fy"], "density": v["rho"] * 1e12}
                        for n, v in meta["mats"].items()
                        if n in {b.mat["name"] for b in m.beams} | {sh.mat["name"] for sh in m.shells}}
    if detail:
        say(PROG["mesh"], "เตรียมภาพผลบนโมเดล 3 มิติ", PROG["end"])
        out["mesh"] = _mesh_out(m, meta, res, lim["sf"], hot_by, nl_by)
    say(PROG["end"], "รวบรวมผล")
    if s["mesh"] > COARSE_MESH:
        # รุ่น 2.70: ข้อความเดิมบอกว่าความเค้นคานต่ำกว่าจริง 15–20 % — ลองไล่ Mesh 150→35 กับแบบตัวอย่างทั้งสามชนิดแล้ว
        # ความเค้นคานเปลี่ยนไม่ถึง 2 % ส่วนที่ต่ำกว่าจริงมากคือความเค้นแผ่นพื้น (30–40 %)
        out["mesh_note"] = (f"Mesh {s['mesh']:g} มม. หยาบเกินไปสำหรับใช้ตัดสินแบบ — ความเค้นแผ่นพื้นอาจต่ำกว่าจริงราว 30–40 % "
                            "(ความเค้นคานและระยะยุบเปลี่ยนตาม Mesh น้อย ราว 2 % · ตัวเลขจากการลองกับแบบตัวอย่างของโปรแกรม) "
                            f"ใช้ Mesh ไม่เกิน {COARSE_MESH:g} มม. ก่อนใช้ผลนี้")
    if s.get("mesh_asked") is not None:
        out["mesh_clamp_note"] = (f"ขนาด Mesh ที่กรอก {s['mesh_asked']:g} มม. อยู่นอกช่วงที่โปรแกรมรับ (20–200 มม.) "
                                  f"— ผลนี้คำนวณด้วย Mesh {s['mesh']:g} มม.")
    yl = yield_warn(out["cases"])                # รุ่น 2.66: ชิ้นที่ผลคำนวณถึงหรือเกินจุดคราก (คำเตือน — ผลตัดสินมาจากแถวเกณฑ์เดิม)
    if yl:
        out["yield"] = yl
    bk = _wall_buckle(m, res, bgroup, bfy)       # รุ่น 2.64: ผนังบางโก่งเฉพาะที่ (ข้อมูลและคำเตือน ทุกชนิดงาน)
    if bk:
        out["buckle"] = bk
        out["rules"] += _wall_buckle_rows(bk)
    if meta.get("dyn_error"):
        out["dyn_error"] = meta["dyn_error"]
    for k_, fn_ in (("ltb", _ltb), ("panel", _panel_buckle)):   # รุ่น 2.71: โก่งด้านข้างของคาน · โก่งของแผ่นทั้งแผง (ข้อมูล)
        try:
            v_ = fn_(m, meta, res)
        except Exception as ex:                  # ข้อมูลเสริม: คำนวณไม่ได้ไม่ให้กระทบผลหลัก — บอกไว้ในหัวข้อวิเคราะห์เชิงลึก
            v_ = {"error": str(ex)}
        if v_:
            out[k_] = v_
    if s["kind"] == "dump":
        ht = hoist_travel(s.get("lift") or {}) or {}
        if ht.get("warn"):                       # คำเตือนของช่วงยก (2.41) — แสดงเป็นแถบเตือนและรายการค้างในการ์ดสถานะงาน
            out["hoist_warn"] = [{"k": k, "t": t} for k, t in zip(ht["warn_k"], ht["warn"])]
        hs = hoist_sim(s)                        # ตารางท่าของชุดยกสำหรับภาพจำลองการยก (2.43)
        if hs:
            out["hoist"] = hs
            hc = hoist_clash(s, hs)              # รุ่น 2.46: ตรวจการชนระหว่างยก (ภาพด้านข้าง รูปชิ้นส่วนทั่วไป) — คำเตือน
            if hc:
                hs["clash"] = hc
        hk = hoist_stroke(s.get("lift") or {})   # รุ่น 2.48: วิเคราะห์ระยะชักของกระบอก (ข้อมูลและคำเตือน)
        if hk:
            out["hoist_stroke"] = hk
        lt = lift_through(s, cases_out, body_kg, float(cg[0]), float(cg[2]))   # รุ่น 2.59: แรงตลอดช่วงยก · น้ำหนักลงเพลาตอนเท
        if lt:
            out["lift_through"] = lt
            ex = hoist_extra_rows(s, lt, float({**LIMITS, **(s.get("limits") or {})}["sf"]))   # รุ่น 2.60: บานพับ · จุดหมุนล่าง · รอยเชื่อม
            if ex:
                at = max((i for i, r in enumerate(out["rules"]) if str(r.get("key") or "").startswith("hoist_s_")), default=len(out["rules"]) - 1)
                out["rules"][at + 1:at + 1] = ex
        hw = []                                  # ผลตรวจกำลัง/การชนของชุดยก (2.46): แยกจากคำเตือนช่วงยก — ไม่เปลี่ยนคำตอบเรื่องยกดั้มพ์
        pv_all, dfl_all = hoist_parts(s.get("lift") or {})
        if dfl_all and hoist_unit(s.get("lift") or {}):   # ช่องที่ต้องกรอกเพิ่ม: ผลตรวจกำลัง/การชนของชุดยกยังใช้ค่าตั้งต้นของโปรแกรม
            out["hoist_todo"] = [{"k": k, "label": HOIST_PART_LABEL[k], "used": pv_all[k]} for k in dfl_all]
        dtx = (f" · ขนาดชิ้นส่วนของชุดยกยังเป็นค่าตั้งต้นของโปรแกรม {len(dfl_all)} ช่อง — กรอกค่าจริงในหัวข้อ \"ขนาดชิ้นส่วนของชุดยก\" "
               "แล้ววิเคราะห์ใหม่") if dfl_all else ""
        for r in out["rules"]:
            if str(r.get("key") or "").startswith(("hoist_s_", "hinge_s_", "base_s_")) and r.get("u", 0) > 1.0:
                frm = "แรงตอนเริ่มยก" if str(r["key"]).startswith("hoist_s_") else "แรงสูงสุดตลอดช่วงยก"
                hw.append({"k": "strength", "t": f"{r['what']}: {r['value']:,.0f} MPa เกินค่าที่ยอมให้ {r['allow']:,.0f} MPa "
                                                 f"(ใช้ไป {r['u'] * 100:,.0f} % · {r['at']}) — สูตรมืออย่างง่ายจาก{frm}" + dtx})
        hits = ((out.get("hoist") or {}).get("clash") or {}).get("hits", [])
        if hits:
            hw.append({"k": "clash", "t": f"ตรวจการชนระหว่างยก พบภาพด้านข้างของชิ้นส่วนทับกัน {len(hits)} คู่: "
                                          + " · ".join(f"{h['a']}ทับ{h['b']} ลึกสุด {-h['gap']:,.0f} มม. ที่ {h['deg']:g}° (ช่วง {h['deg0']:g}–{h['deg1']:g}°)"
                                                       for h in hits[:4]) + (f" · และอีก {len(hits) - 4} คู่" if len(hits) > 4 else "")
                                          + " — รูปชิ้นส่วนเป็นรูปทั่วไปจากตำแหน่งสลักและขนาดที่กรอก ตรวจระยะหลบกับของจริงหรือแบบ 3 มิติ "
                                            "(ดูชิ้นที่ทับเป็นสีแดงในภาพจำลองการยก)" + dtx})
        for k_, t_ in zip((hk or {}).get("warn_k", []), (hk or {}).get("warn", [])):
            hw.append({"k": "stroke" if k_ == "want" else "rod", "t": t_})
        if hw:
            out["hoist_check"] = hw
    fu = max((k["util"] for c in cases_out for k in c["checks"]
              if k["part"] == "floor" and k.get("key") == "vm" and k["status"] != "info"), default=0.0)
    if s["kind"] == "dump" and s["mesh"] > DUMP_FLOOR_MESH and fu >= 0.5:
        out["floor_mesh_note"] = (f"Mesh {s['mesh']:g} มม.: ความเค้นแผ่นพื้นกระบะดั้มพ์ (ตอนยก) อาจต่ำกว่าค่าจริงถึงราว 30 % "
                                  f"(แผ่นพื้นใช้ไป {fu * 100:.0f} % ของเกณฑ์) — ก่อนตัดสินแผ่นพื้น ให้คำนวณซ้ำด้วย Mesh {DUMP_FLOOR_MESH:g} มม.")
    elif s["kind"] != "dump" and s["mesh"] > FLOOR_MESH and fu >= 0.7:
        out["floor_mesh_note"] = (f"Mesh {s['mesh']:g} มม.: ความเค้นแผ่นพื้นอาจต่ำกว่าค่าจริงราว 15–40 % (ขึ้นกับความหนาแผ่นและระยะคานรองรับ) "
                                  f"(แผ่นพื้นใช้ไป {fu * 100:.0f} % ของเกณฑ์) — ก่อนตัดสินแผ่นพื้น ให้คำนวณซ้ำด้วย Mesh 40–{FLOOR_MESH:g} มม.")
    if meta["weld"] != "continuous" and meta["shadow"] and s["mesh"] > WELD_MESH:
        out["weld_mesh_note"] = (f"แผ่นพื้นไม่ได้เชื่อมตลอดแนว: ที่ Mesh {s['mesh']:g} มม. ความเค้นแผ่นพื้นอาจต่ำกว่าค่าที่ Mesh 25 มม. ราว 10–20 % "
                                 f"— ก่อนตัดสินแผ่นพื้น ให้คำนวณซ้ำด้วย Mesh ไม่เกิน {WELD_MESH:g} มม.")
    out["assumptions"] = _assumptions(s, meta, bound)
    tj = _tow_joint_summary(s, cases_out)
    if tj:
        out["tow_joint"] = tj
        out["assumptions"].append({"k": "tow_joint", "t": tj["text"]})
    if needs_chassis:
        w = max(needs_chassis, key=lambda c: c["bound"]["util"])
        out["chassis_note"] = (f"ต้องมีข้อมูลแชสซี: {w['label']} ตัดสินที่จุดยึดแข็งได้ {pct(w['util'])} % ของเกณฑ์ "
                               f"แต่ถ้าแชสซีรถอ่อนตัว อาจถึง {pct(w['bound']['util'])} % — กรอกข้อมูลแชสซี (หน้าตัดราง ฐานล้อ ตำแหน่งเพลาหลัง)"
                               " หรือวัดคานยาวเทียบแชสซีตอนทดสอบบรรทุก ก่อนใช้ผลคานยาวนี้")
    if bound:
        out["bound"] = {"chassis": bound["chassis"], "text": chassis_text(bound["chassis"])}
    # รุ่น 2.67: วิเคราะห์เชิงลึก 6 หัวข้อ (ความล้า · รอยเชื่อม · โก่งเดาะ · เฟรมล่าง · แรงพลวัต · ของบรรทุกเคลื่อนตัว) — ข้อมูลและคำเตือน
    out["adv"] = advanced.build(s, out, body_kg, float(cg[0]), float(cg[2]))
    out["seconds"] = round(time.time() - t0, 2)
    out["timing"] = {"build": round(t1 - t0, 2), "solve": round(t2 - t1, 2), "post": round(time.time() - t2, 2)}
    return out


def _judged(m: Model, res: dict) -> list:
    return [lc for lc in m.cases if not lc.info.get("hidden") and not lc.info.get("advisory") and lc.name in res]


def _ltb(m: Model, meta: dict, res: dict) -> dict | None:
    """รุ่น 2.71: การโก่งด้านข้างพร้อมบิดของคาน — โมเมนต์วิกฤตยืดหยุ่นของช่วงที่ไม่มีการยึดด้านข้าง เทียบโมเมนต์ดัดสูงสุดในช่วงนั้น

    จุดยึดด้านข้าง = จุดที่มีคานอื่นหรือตัวต่อมาต่อ จุดรองรับของกรณีโหลดนั้น และจุดที่คานเชื่อมกับแผ่น (แผ่นพื้นที่เชื่อมติดโครง ฝา)
    คานที่ต่อกันเป็นแนวเดียว (กลุ่มและหน้าตัดเดียวกัน) ระหว่างจุดยึดสองจุดนับเป็นช่วงเดียว
    คิดเฉพาะหน้าตัดที่ดัดรอบแกนแข็ง (Iy > Iz) · โมเมนต์สม่ำเสมอตลอดช่วง (เผื่อไว้) · เป็นข้อมูล ไม่รวมในผลตัดสิน"""
    lcs = _judged(m, res)
    nb = len(m.beams)
    if not lcs or not nb:
        return None
    X = m.coords
    plate = set()                                            # จุดบนแผ่นที่ช่วยยึดด้านข้าง
    for sh in m.shells:
        if sh.group != "floor" or meta.get("floor_structural", True):
            plate.update(int(n) for n in sh.nodes)
    at: dict[int, list] = {}
    for k, b in enumerate(m.beams):
        at.setdefault(int(b.n1), []).append(k)
        at.setdefault(int(b.n2), []).append(k)
    vec = X[[b.n2 for b in m.beams]] - X[[b.n1 for b in m.beams]]
    ln = np.linalg.norm(vec, axis=1)
    use = np.array([(not b.rigid) and b.group not in ("chassis", "link") and b.sec.Iy > 1.0001 * b.sec.Iz and ln[k] > 1e-6
                    for k, b in enumerate(m.beams)])
    tied = sum(1 for k in np.flatnonzero(use) if int(m.beams[k].n1) in plate and int(m.beams[k].n2) in plate)
    by_sup: dict[str, list] = {}
    for lc in lcs:
        by_sup.setdefault(lc.support, []).append(lc)
    best, n_seg = {}, 0
    for sup, cases in by_sup.items():
        hold = set(plate) | {int(n) for n in m.supports.get(sup, {})}
        for node, _dof, _k, sp_sup, other in m.springs:
            if sp_sup is None or sp_sup == sup:
                hold.add(int(node))
                if other is not None:
                    hold.add(int(other))
        par = list(range(nb))

        def find(i):
            while par[i] != i:
                par[i] = par[par[i]]
                i = par[i]
            return i

        for n, ks in at.items():
            if n in hold or len(ks) != 2:
                continue
            a_, b_ = ks
            ba, bb = m.beams[a_], m.beams[b_]
            if use[a_] and use[b_] and ba.group == bb.group and ba.sec.name == bb.sec.name \
                    and abs(float(vec[a_] @ vec[b_])) > 0.9995 * ln[a_] * ln[b_]:
                par[find(a_)] = find(b_)
        bf = np.array([res[lc.name]["beam_force"] for lc in cases])     # (กรณี, คาน, 12)
        my = np.maximum(np.abs(bf[:, :, 4]), np.abs(bf[:, :, 10]))      # โมเมนต์ดัดรอบแกนแข็ง
        seg: dict[int, list] = {}
        for k in np.flatnonzero(use):
            if not (int(m.beams[k].n1) in plate and int(m.beams[k].n2) in plate):   # เชื่อมกับแผ่นทั้งสองปลาย = ยึดตลอดแนว
                seg.setdefault(find(int(k)), []).append(int(k))
        n_seg = max(n_seg, len(seg))
        for ks in seg.values():
            b0 = m.beams[ks[0]]
            L = float(ln[ks].sum())
            mm = my[:, ks]
            ic, ik = np.unravel_index(int(mm.argmax()), mm.shape)
            M = float(mm[ic, ik])
            if M < 1e3:
                continue
            cr = tipping.ltb_mcr(b0.sec, L, b0.mat["E"], b0.mat["nu"])
            n_ = cr["mcr"] / M
            g = (b0.group, b0.sec.name)
            if g not in best or n_ < best[g]["n"]:
                c = (X[m.beams[ks[ik]].n1] + X[m.beams[ks[ik]].n2]) / 2
                best[g] = {"group": g[0], "label": GROUP_LABEL.get(g[0], g[0]), "sec": g[1], "L": L, "mcr": cr["mcr"], "m": M, "n": float(n_),
                           "cw": cr["cw"] > 0, "case": cases[ic].title, "x": float(c[0]), "y": float(c[1])}
    return {"rows": sorted(best.values(), key=lambda q: q["n"]), "tied": int(tied), "segments": int(n_seg)}


def _panel_buckle(m: Model, meta: dict, res: dict) -> dict | None:
    """รุ่น 2.71: การโก่งของแผ่นทั้งแผง — ความเค้นในระนาบของแผ่น (เฉลี่ยตามแถบ) เทียบค่าที่แผ่นระหว่างคาน/เสาเริ่มโก่ง

    แผ่นพื้น: ช่องระหว่างคานขวางกับแนวรองรับตามยาว · ฝาข้าง: ช่องระหว่างเสา (ไม่มีเสา = ทั้งความยาว) · หน้าโปร: ทั้งแผง
    แรงอัดแต่ละทิศ = ค่าเฉลี่ยของแถบที่อัดมากที่สุด (ถือเป็นแรงอัดสม่ำเสมอ — เผื่อไว้) · เฉือน = ค่าเฉลี่ยทั้งช่อง
    รวมผล u = R1 + R2 + Rs² · ขอบรองรับแบบบานพับสี่ด้าน ไม่คิดแรงกดตั้งฉากแผ่นและกำลังหลังโก่ง · เป็นข้อมูล ไม่รวมในผลตัดสิน"""
    lcs = _judged(m, res)
    if not lcs or not m.shells:
        return None
    s, X = meta["spec"], m.coords
    conn = np.array([sh.nodes for sh in m.shells])
    cen = X[conn].mean(axis=1)
    area = m._shell_areas(X)
    grp = np.array([sh.group for sh in m.shells])
    E = np.array([sh.mat["E"] for sh in m.shells])
    nu = np.array([sh.mat["nu"] for sh in m.shells])
    L, W = float(s["L"]), float(s["W"])
    panels = []                                              # (กลุ่ม, เอลิเมนต์, แกน 1, แกน 2, ยาวตามแกน 1, ยาวตามแกน 2, ตำแหน่ง)
    if meta.get("floor_structural", True):
        xs, ys, fid = meta["xs"], meta["ys"], meta["floor_ids"]
        cells = meta.get("cells")
        if cells is None:
            cm_i, yl = meta["cm_i"], meta["ylines"]
            cells = [(a, b, j0, j1) for a, b in zip(cm_i, cm_i[1:]) for j0, j1 in zip(yl, yl[1:])]
        for a, b, j0, j1 in cells:
            if b > a and j1 > j0:
                panels.append(("floor", np.asarray(fid[a:b, j0:j1]).ravel().astype(int), 0, 1, float(xs[b] - xs[a]), float(ys[j1] - ys[j0]),
                               f"x={xs[a]:,.0f}–{xs[b]:,.0f} y={ys[j0]:,.0f}–{ys[j1]:,.0f}"))
    sd = s.get("sides") if isinstance(s.get("sides"), dict) else None
    ids = np.flatnonzero(grp == "side")
    if len(ids) and sd:
        n_p = max(1, round(L / float(sd["post_pitch"]))) if sd.get("post") and float(sd.get("post_pitch") or 0) > 0 else 1
        cuts = [L * k / n_p for k in range(n_p + 1)]
        for sgn, nm in ((-1, "ฝาข้างซ้าย"), (1, "ฝาข้างขวา")):
            for x0, x1 in zip(cuts, cuts[1:]):
                q = ids[(np.sign(cen[ids, 1]) == sgn) & (cen[ids, 0] > x0) & (cen[ids, 0] < x1)]
                if len(q):
                    panels.append(("side", q, 0, 2, x1 - x0, float(sd["h"]), f"{nm} x={x0:,.0f}–{x1:,.0f}"))
    ids = np.flatnonzero(grp == "front")
    fr = s.get("front") if isinstance(s.get("front"), dict) else None
    if len(ids) and fr:
        panels.append(("front", ids, 1, 2, W, float(fr["h"]), "หน้าโปร"))
    if not panels:
        return None
    best: dict[str, dict] = {}
    over: dict[str, int] = {}
    crs = [tipping.plate_cr(a_, b_, float(m.shells[int(q[0])].t), float(E[q[0]]), float(nu[q[0]])) for _g, q, _1, _2, a_, b_, _w in panels]
    worst_u = np.zeros(len(panels))
    for lc in lcs:
        r = res[lc.name]
        em = r["shell_eps"].mean(axis=1)                     # ความเครียดในระนาบ (กลางความหนา) แกนเฉพาะที่ [εx, εy, γxy]
        c_ = E / (1.0 - nu * nu)
        sl = np.zeros((len(m.shells), 2, 2))
        sl[:, 0, 0] = c_ * (em[:, 0] + nu * em[:, 1])
        sl[:, 1, 1] = c_ * (em[:, 1] + nu * em[:, 0])
        sl[:, 0, 1] = sl[:, 1, 0] = E / (2.0 * (1.0 + nu)) * em[:, 2]
        R2 = r["shell_axes"][:, :2, :]
        sg = np.einsum("eia,eij,ejb->eab", R2, sl, R2)       # ความเค้นในระนาบ แกนรวม
        for ip, (g, q, a1, a2, a_, b_, where) in enumerate(panels):
            w = area[q]

            def strip(val, coord):
                _u, inv = np.unique(np.round(coord, 2), return_inverse=True)
                return np.bincount(inv, weights=val * w) / np.bincount(inv, weights=w)

            s1 = float(strip(sg[q, a1, a1], cen[q, a2]).min())           # แถบตามแนว 1 ที่อัดมากที่สุด
            s2 = float(strip(sg[q, a2, a2], cen[q, a1]).min())
            tau = abs(float((sg[q, a1, a2] * w).sum() / w.sum()))
            cr = crs[ip]
            u = max(0.0, -s1) / cr["s1"] + max(0.0, -s2) / cr["s2"] + (tau / cr["tau"]) ** 2
            worst_u[ip] = max(worst_u[ip], u)
            if g not in best or u > best[g]["u"]:
                best[g] = {"group": g, "label": GROUP_LABEL.get(g, g), "a": a_, "b": b_, "t": float(m.shells[int(q[0])].t), "s1": s1, "s2": s2, "tau": tau,
                           "cr1": cr["s1"], "cr2": cr["s2"], "crt": cr["tau"], "u": float(u), "case": lc.title, "where": where,
                           "dir": ("ตามยาว", "ตามขวาง") if g == "floor" else ("ตามยาวแผง", "แนวตั้ง")}
    for ip, (g, *_r) in enumerate(panels):
        if worst_u[ip] > 1.0:
            over[g] = over.get(g, 0) + 1
    for g, q in best.items():
        q["over"] = over.get(g, 0)
        q["count"] = sum(1 for p_ in panels if p_[0] == g)
    return {"rows": sorted(best.values(), key=lambda q: -q["u"])}


def _wall_buckle(m: Model, res: dict, bgroup, bfy) -> dict | None:
    """รุ่น 2.64: ผนังบางของหน้าตัดคานที่เริ่มโก่งเฉพาะที่ก่อนถึงจุดคราก — เทียบกับความเค้นสูงสุดของชิ้น (ทุกกรณีที่ใช้ตัดสิน)

    โปรแกรมคิดความเค้นแบบหน้าตัดเต็ม: ถ้าผนังบางโก่งก่อน ค่าของชิ้นนั้นไม่ตรงอีกต่อไป · เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน
    ถือว่าความเค้นสูงสุดของชิ้นเป็นแรงอัดสม่ำเสมอบนผนังที่บางที่สุด (เผื่อไว้ — โปรแกรมไม่ได้แยกว่าผนังไหนรับแรงอัด)
    """
    lcs = [lc for lc in m.cases if not lc.info.get("hidden") and not lc.info.get("advisory") and lc.name in res]
    if not lcs or not len(m.beams):
        return None
    st = np.array([res[lc.name]["beam_stress"] for lc in lcs])
    cache, best = {}, {}
    for k, b in enumerate(m.beams):
        if b.rigid or not bgroup[k]:
            continue
        if id(b.sec) not in cache:
            try:
                cache[id(b.sec)] = tipping.wall_buckle(b.sec, E=b.mat["E"], nu=b.mat["nu"])
            except Exception:
                cache[id(b.sec)] = None
        wb = cache[id(b.sec)]
        if not wb or wb["sig_cr"] >= bfy[k]:
            continue
        i = int(st[:, k].argmax())
        g = (str(bgroup[k]), b.sec.name)
        if g not in best or st[i, k] > best[g]["value"]:
            c = (m.coords[b.n1] + m.coords[b.n2]) / 2
            best[g] = {"group": g[0], "label": GROUP_LABEL.get(g[0], g[0]), "sec": g[1], "value": float(st[i, k]), "fy": float(bfy[k]),
                       "case": lcs[i].title, "x": float(c[0]), "y": float(c[1]), **wb, "u": float(st[i, k] / wb["sig_cr"])}
    if not best:
        return None
    rows = sorted(best.values(), key=lambda q: -q["u"])
    return {"rows": rows, "warn": [
        f"{q['label']} {q['sec']}: {q['wall']}กว้าง {q['b']:,.0f} หนา {q['t']:g} มม. (กว้าง/หนา = {q['slender']:.0f}) เริ่มโก่งเฉพาะที่ที่ราว {q['sig_cr']:,.0f} MPa "
        f"แต่ความเค้นสูงสุดของชิ้นนี้ {q['value']:,.0f} MPa ({q['u'] * 100:,.0f} %) — ผลของชิ้นนี้ที่คิดแบบหน้าตัดเต็มอาจต่ำกว่าจริง "
        "ให้วิศวกรตรวจการโก่งของผนังบาง (ผนังที่เชื่อมแนบกับแผ่นพื้นตลอดแนวไม่โก่งแบบนี้)" for q in rows if q["u"] > 1.0]}


def _wall_buckle_rows(bk: dict | None) -> list:
    return [{"case": "rules", "part": "rule", "label": RULE_LABEL, "what": f"{q['label']} {q['sec']}: ความเค้นสูงสุดเทียบกับค่าที่ผนังบางเริ่มโก่งเฉพาะที่",
             "value": q["value"], "limit": 0.0, "unit": "MPa", "util": 0.0, "status": "info", "kind": "rule", "lower": None,
             "key": "buckle_" + q["group"], "u": q["u"], "allow": q["sig_cr"], "at": q["wall"],
             "where": f"ใช้ไป {q['u'] * 100:,.0f} % ของค่าที่ผนังเริ่มโก่งราว {q['sig_cr']:,.0f} MPa (ต่ำกว่าจุดคราก {q['fy']:,.0f} MPa) · {q['wall']}กว้าง {q['b']:,.0f} "
                      f"หนา {q['t']:g} มม. กว้าง/หนา = {q['slender']:.0f} · ความเค้นสูงสุดในกรณี{q['case']} ที่ x={q['x']:,.0f} y={q['y']:,.0f} "
                      "— สูตรแผ่นบางยืดหยุ่นรับแรงอัดสม่ำเสมอ ถือว่าความเค้นสูงสุดของชิ้นเป็นแรงอัดบนผนังนี้ (เผื่อไว้) ไม่คิดกำลังหลังโก่ง "
                      "และรอยเชื่อมกับแผ่นพื้นที่ช่วยยึดผนัง · เกณฑ์ของโปรแกรมเอง เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน"}
            for q in (bk or {}).get("rows", [])]


TIE_K = 1.0e6     # ความแข็งของจุดยึดด้วยแผ่นประกบ (นิวตัน/มม. ต่อทิศ) — แข็งกว่าโครงมาก จึงเท่ากับยึดแน่นแต่ไม่ส่งโมเมนต์


def _tow_joint(meta: dict, r: dict) -> dict:
    """แรงแนวดิ่งที่จุดยึดโครงคันลากกับโครงบนในกรณีโหลดหนึ่ง (กก. รวมตัวคูณของกรณี) · บวก = ดึงแยก (สลักเกลียวรับ) ลบ = กดแนบ (ผิวสัมผัสรับ)

    ยึดด้วยแผ่นประกบ: แถว kind "clamp" = แผ่นประกบ (รับได้ทั้งดึงและกด) · "seat" = ผิวสัมผัส (รับแรงกดอย่างเดียว open = แยกออก ไม่ส่งแรง)
    ยึดแข็งตลอดแนว ("link"): ตัวต่อส่งโมเมนต์ด้วย ค่าแรงดิ่งจึงไม่ใช่แรงที่สลักเกลียว — ไม่รายงาน
    """
    spz = {sp["node"]: sp for sp in r.get("springs") or [] if sp["other"] is not None and sp["dof"] == 2}
    bolted = any(k == "bolt" for k, *_ in meta["tow_ties"])
    rows = []
    for k, ref, x, y in meta["tow_ties"]:
        if k == "link":
            continue
        sp = spz.get(ref) or {}
        rows.append({"x": round(x), "y": round(y), "kind": "clamp" if k == "bolt" else "seat",
                     "kg": float(sp.get("force", 0.0)) / G * 1000, "open": bool(sp.get("open"))})
    return {"n": len(meta["tow_ties"]), "bolted": bolted, "rows": rows}


def _tow_joint_summary(s: dict, cases: list) -> dict | None:
    """สรุปรอยต่อโครงคันลากกับโครงบน: วิธียึด และแรงที่แผ่นประกบ/ผิวสัมผัสสูงสุดในกรณีที่ใช้ตัดสิน — ข้อมูลให้ผู้ออกแบบตรวจสลักเกลียวเอง"""
    rows = [(c, c["trailer"]["joint"]) for c in cases if (c.get("trailer") or {}).get("joint") and not c.get("advisory")]
    if not rows:
        return None
    tw = s["tow"]
    x0, xa = max(float(tw.get("lap_x") or 0.0), 0.0), float(tw.get("attach_x", 0))
    n = rows[0][1]["n"]
    if not rows[0][1]["bolted"]:
        text = (f"รอยต่อคันลากกับโครงบน: ยึดแข็งที่จุดตารางตั้งแต่ {x0:,.0f} ถึง {xa:,.0f} มม. จากหน้าตู้ ({n} จุด) "
                f"ตลอดช่วงที่แขนแนบใต้คานยาว (เหมือนเชื่อมตลอดแนว) — โปรแกรมไม่ได้ตรวจรอยเชื่อม ผู้ออกแบบต้องตรวจเอง "
                f"· ถ้าของจริงยึดด้วยแผ่นประกบ ให้กรอกตำแหน่งแผ่นประกบในฟอร์ม")
        return {"x0": x0, "x1": xa, "clamp_x": [], "ties": n, "bolted": False, "text": text}
    clamps = [float(v) for v in (tw.get("clamp_x") or []) if float(v) <= xa + 0.5]
    best = {"clamp_pull": (0.0, None, None), "clamp_push": (0.0, None, None), "bear_push": (0.0, None, None), "clamp_sum": (0.0, None, None)}
    opened = (0, None)

    def keep(key, kg, q, c):
        if kg > best[key][0]:
            best[key] = (kg, q, c)
    for c, j in rows:
        keep("clamp_sum", sum(max(q["kg"], 0.0) for q in j["rows"] if q["kind"] == "clamp"), None, c)
        n_open = sum(1 for q in j["rows"] if q["open"])
        if n_open > opened[0]:
            opened = (n_open, c)
        for q in j["rows"]:
            if q["kind"] == "clamp":
                keep("clamp_pull", q["kg"], q, c)
                keep("clamp_push", -q["kg"], q, c)
            else:
                keep("bear_push", -q["kg"], q, c)
    n_seat = sum(1 for q in rows[0][1]["rows"] if q["kind"] == "seat")
    where = lambda q: f"x={q['x']:,} y={q['y']:,}"
    cp, cq, bp, cs = best["clamp_pull"], best["clamp_push"], best["bear_push"], best["clamp_sum"]
    text = (f"รอยต่อคันลากกับโครงบน: ยึดด้วยแผ่นประกบที่ {' · '.join(f'{v:,.0f}' for v in clamps)} มม. จากหน้าตู้ "
            f"(ส่งแรงสามทิศ ไม่ส่งโมเมนต์) · ผิวที่แนบกันตั้งแต่ {x0:,.0f} ถึง {xa:,.0f} มม. ({n_seat} จุด) รับแรงกดอย่างเดียว "
            f"ถูกดึงแล้วแยกออกไม่ส่งแรง และไม่คิดแรงเสียดทาน")
    if cp[1]:
        text += (f" · แรงดึงที่แผ่นประกบ: จุดที่มากที่สุด {cp[0]:,.0f} กก. ที่ {where(cp[1])} รวมทุกจุด {cs[0]:,.0f} กก. (กรณี {cp[2]['title']})")
    else:
        text += " · แผ่นประกบไม่ถูกดึงในกรณีที่ใช้ตัดสิน"
    if bp[1]:
        text += f" · แรงกดที่ผิวสัมผัส: จุดที่มากที่สุด {bp[0]:,.0f} กก. ที่ {where(bp[1])} (กรณี {bp[2]['title']})"
    if opened[0]:
        text += f" · ผิวสัมผัสแยกออกมากที่สุด {opened[0]} จาก {n_seat} จุด (กรณี {opened[1]['title']})"
    text += " — โปรแกรมไม่ได้ตรวจสลักเกลียว แผ่นประกบ และรอยเชื่อม ผู้ออกแบบต้องตรวจเอง"
    pick = lambda v: None if v[1] is None else {"kg": v[0], "x": v[1]["x"], "y": v[1]["y"], "case": v[2]["key"]}
    return {"x0": x0, "x1": xa, "clamp_x": clamps, "ties": n, "seats": n_seat, "bolted": True, "clamp_pull": pick(cp),
            "clamp_pull_sum_kg": cs[0], "clamp_push": pick(cq), "bear_push": pick(bp), "bear_pull": None,
            "seat_open": {"n": opened[0], "case": opened[1]["key"]} if opened[0] else None, "text": text}


# รุ่น 2.77: ข้อสมมติของราง/ฉากที่เชื่อมติดพื้น การบิดงอของปีก และคานยาวซ้อนใต้คานขวาง
SC_TEXT_277 = (
    "ราง/C/เหล็กฉากที่เชื่อมติดใต้พื้น (คานขวาง ขอบ คานกลาง คานซอย และคานยาว/คานรับกระบอกที่ไม่ได้ซ้อนใต้คานขวาง): "
    "ถือว่าเชื่อมกับพื้นที่แนวเอว/ขาตั้ง ตำแหน่งที่กรอกของชิ้นเหล่านี้จึงเป็นแนวเอว/ขาตั้ง และคิดศูนย์เฉือน "
    "(จุดที่แรงผ่านแล้วหน้าตัดไม่บิด — รางอยู่นอกเอว ฉากอยู่ที่มุมพับ) "
    "· ราง C และฉากที่ขานอนอยู่ล่าง: เอว/ขาตั้งงอออกนอกระนาบได้ — พื้นหมุนที่แนวเชื่อมแต่ปีกล่าง/ขานอนถูกรั้งไว้ "
    "หน้าตัดจึงไม่หมุนตามพื้นทั้งก้อน โมเดลใช้สปริงตลอดแนว k = 3D/h (เอวเป็นคานยื่นจากรอยเชื่อม) "
    "· ชิ้นอื่นที่เชื่อมชนเอว/ขาตั้งของชิ้นแบบนี้ (ปลายคานขวาง คานยื่นข้าง ชิ้นที่ตัดผ่าน) ต่อกันด้วยสปริงหมุนของรอยต่อ "
    "k = k_เอว·b·(h/c)³ — เอวส่วนที่เหลือใต้ชิ้นที่ชน (สูง c ไม่น้อยกว่า 0.2 ของความสูงเอว) งอได้ และไม่คิดว่าแรงกระจายออกข้าง "
    "(b = ความกว้างของชิ้นที่ชน) ทั้งสองค่าเป็นค่าของโปรแกรมเอง เลือกให้ออกทางปลอดภัย "
    "· ตรงจุดที่มีขายึด หูยก บานพับ หรือคานยาวที่ซ้อนใต้ (ต่อด้วยตัวต่อแข็ง) ถือว่าชิ้นส่วนนั้นจับหน้าตัดทั้งก้อน "
    "และยึดการบิดงอที่จุดนั้น ส่วนชิ้นที่ต่อเป็นแนวเดียวกันแต่คนละหน้าตัด ถือว่าความลาดต่อเนื่อง "
    "· ฉากที่ขานอนอยู่บน ชิ้นผนัง/โครงบน ตัวยู และหน้าตัดประกอบ คิดแบบเดิม "
    "· เป็นข้อสมมติของโปรแกรม เทียบแล้วกับโมเดลแผ่นของโปรแกรมเอง — ชิ้นตามยาวเชื่อมติดพื้น ฉาก 2 ขนาด ราง 3 ขนาด "
    "(คานขวางไม่เชื่อมกับเอว): ระยะยุบที่แนวเชื่อมต่างไม่เกิน 3 % (กติกาเดิมของรุ่น 2.75 ต่ำกว่าโมเดลแผ่น 18–41 %) "
    "· ปลายคานขวางกล่องเชื่อมชนเอว/ขาตั้ง 6 ชุด: ระยะยุบที่แนวเชื่อมต่างจากโมเดลแผ่นไม่เกิน 5 % (รุ่น 2.75 ต่ำกว่า 6–35 %) "
    "· คานยื่นข้างเชื่อมชนเอว/ขาตั้งของคานยาว 7 ชุด: ปลายคานยื่นตกสูงกว่าโมเดลแผ่น 11–76 % (รุ่น 2.75 ซึ่งผูกแน่น ต่ำกว่า 57–95 %) "
    "· ขายึดที่เชื่อมกับเอวของรางตลอดความสูง 3 ขนาด: ปลายขายึดเคลื่อนน้อยกว่าโมเดลแผ่น 6–14 % (ออกทางแข็งเล็กน้อย · รุ่น 2.75 น้อยกว่า 32–46 %) "
    "— ขายึด หูยก หรือบานพับที่ของจริงเชื่อมเฉพาะปีกหรือเชื่อมสั้น จะเคลื่อนมากกว่าที่แสดง โปรแกรมไม่รู้วิธีเชื่อมของแต่ละจุดและไม่ได้ตรวจรอยเชื่อม "
    "· ยังไม่ได้ทวนกับผลวัดจริง")
WARP_TEXT_277 = (
    "ราง/C/ไอ: คิดความแข็งต้านบิดจากการบิดงอของปีก (warping) — ค่าการบิดงอต่อเนื่องตลอดชิ้น ปลายชิ้นบิดงอได้อิสระ "
    "(ไม่นับว่ารอยเชื่อมที่ปลายยึดการบิดงอ) ความเค้นของคานรวมความเค้นตั้งฉากและความเค้นเฉือนจากการบิดงอแล้ว "
    "· เหล็กฉาก ตัวยู และหน้าตัดประกอบ ไม่มีค่านี้ (ฉากมีค่าน้อยมาก ตัวยู/หน้าตัดประกอบโปรแกรมยังไม่คิด) "
    "· เทียบแล้วกับสูตรปิดของคานบิด และโมเดลแผ่นของรางยื่น (ต่างไม่เกิน 3 %) ยังไม่ได้ทวนกับผลวัดจริง")
STACKED_SC_TEXT = (
    " · คานยาวแบบราง/C ที่ซ้อนใต้คานขวาง: คิดศูนย์เฉือนด้วย โดยถือว่าแรงจากคานขวางและจุดยึดลงที่แนวศูนย์ถ่วงของหน้าตัด "
    "(ห่างศูนย์เฉือนเท่าระยะเยื้องของศูนย์เฉือน) รางจึงบิดและมีความเค้นจากการบิดงอ — ของจริงแรงลงบนปีกซึ่งโมเดลไม่รู้ตำแหน่ง "
    "เป็นข้อสมมติของโปรแกรม · เทียบกับโมเดลแผ่นของโปรแกรมเอง 3 ขนาด: ระยะยุบกลางช่วงสูงกว่า 4–24 % ความเค้นกลางช่วงสูงกว่า 12–39 % "
    "(กติกาเดิมของรุ่น 2.75 ต่ำกว่า 21–39 % และ 11–36 %) · โมเดลคานไม่ได้คิดความเค้นเฉพาะที่ของเอวเหนือจุดยึด")
STACKED_ANGLE_TEXT = (
    "คานยาวเหล็กฉากที่ซ้อนใต้คานขวาง: โมเดลถือว่าแรงจากคานขวางและจุดยึดผ่านศูนย์เฉือนของฉาก (ฉากไม่บิด) "
    "เพราะไม่รู้ว่าของจริงคานขวางนั่ง/เชื่อมกับขาไหนและจุดยึดจับตรงไหน — ถ้าแรงลงบนขานอนห่างมุมพับ ฉากจะบิดและขาจะงอ "
    "ความเค้นและระยะยุบจริงของคานยาวจะสูงกว่าที่โปรแกรมแสดง โดยเฉพาะฉากบาง (เทียบกรณีฉากบาง 2 มม. ที่เชื่อมติดพื้น: "
    "ก่อนแก้ในรุ่น 2.77 โมเดลคานให้ระยะยุบต่ำกว่าโมเดลแผ่น 39 % และความเค้นต่ำกว่าราว 30 %) "
    "· โปรแกรมยังไม่มีโมเดลของกรณีนี้ จึงควรตรวจคานยาวด้วยการคำนวณมือหรือวัดจริง หรือใช้หน้าตัดปิด (กล่อง) "
    "· ข้อนี้เป็นคำเตือน ไม่ใช่เกณฑ์ตัดสิน")


def _assumptions(s: dict, meta: dict, bound: dict | None) -> list:
    """สมมติฐานที่ปรับเทียบกับของจริงได้ (พิมพ์ในรายงานและแสดงในหน้าผลทุกครั้ง)"""
    out = [{"k": "weld", "t": weld_label(meta["weld"])}]
    kind = s["kind"]
    bxi = meta.get("box")
    if bxi:
        out.append({"k": "box", "t": box_text(s, bxi)})
    elif kind == "trailer" and isinstance(s.get("box"), dict):
        b = s["box"]
        out.append({"k": "box", "t": "ผนังตู้ไม่ได้คิดเป็นโครงสร้าง (คิดเป็นน้ำหนักวางรอบขอบพื้นอย่างเดียว) — "
                    "ผลของโครงล่างจึงเป็นค่าขอบบน ของจริงที่ผนังตู้ช่วยรับจะแอ่นและเค้นน้อยกว่านี้"
                    + ("" if b.get("enabled") else " · ติ๊ก \"คิดผนังตู้เป็นโครงสร้าง\" ในฟอร์มเพื่อดูขอบเขต")})
    if kind in ("flat", "dump"):
        mt = s.get("mounts") if (s.get("mounts") or {}).get("x") else None
        word = "ฐานรองกระบะ" if kind == "dump" else "จุดยึดกับแชสซี"
        if not mt:
            out.append({"k": "mounts", "t": "กระบะนั่งบนเฟรมล่างตลอดแนวคานยาว" if kind == "dump"
                        else "คานยาวนั่งบนแชสซีตลอดแนว"})
        else:
            k = meta.get("mount_k")
            t = f"{word} {len(mt['x'])} ตำแหน่ง ข้างละจุด " + (f"ยุบได้ {k:,.0f} นิวตัน/มม. ต่อจุด" if k else "แข็ง (ไม่ยุบ)")
            ch = meta.get("chassis")
            if ch:
                t += (f" · วางบนแชสซีตามข้อมูลที่กรอก: ราง {ch['sec']} ฐานล้อ {float(ch['wheelbase']):,.0f} มม. "
                      f"เพลาหลังที่ x={float(ch['rear_axle_x']):,.0f} มม.")
            elif kind == "flat":
                t += " · ยังไม่มีข้อมูลแชสซี: คานยาวแสดงเป็นช่วง จุดยึดแข็ง – " + (chassis_text(bound["chassis"]) if bound else "แชสซีอ่อนตัว")
            out.append({"k": "mounts", "t": t})
    if meta.get("mirrored"):
        # รุ่น 2.73: ทิศหันของหน้าตัดที่ไม่สมมาตรซ้าย–ขวา (ราง ฉาก หน้าตัดประกอบที่มีชิ้นประกบข้าง)
        out.append({"k": "facing", "t": "หน้าตัดที่ไม่สมมาตรซ้าย–ขวา (ราง ฉาก หน้าตัดประกอบที่มีชิ้นประกบข้าง) ของชิ้นตามยาว เสา "
                                        "และชิ้นรอบขอบ วางให้ด้านเอว/ขาตั้งหันออกนอกตัวกระบะทั้งสองข้าง ซ้าย–ขวาจึงเป็นภาพสะท้อนกัน "
                                        "(คานขวางภายในวางตามที่พิมพ์) · ของจริงที่หันเข้าใน ให้ติ๊ก \"กลับด้าน\" ในแผงเลือกหน้าตัด "
                                        "หรือพิมพ์ @m ต่อท้ายรหัส"})
    if meta.get("shear_centre") or meta.get("attach"):
        # รุ่น 2.75: ศูนย์เฉือนของราง/ฉาก และแนวที่ชิ้นใต้พื้นเชื่อมกับพื้น
        out.append({"k": "shear_centre", "t": "ราง/C/เหล็กฉากที่เชื่อมติดใต้พื้น (คานขวาง ขอบ คานกลาง คานซอย และคานยาวเหล็กฉากที่ไม่ได้ซ้อนใต้คานขวาง): "
                                              "ถือว่าเชื่อมกับพื้นที่แนวเอว/ขาตั้ง ตำแหน่งที่กรอกของชิ้นเหล่านี้จึงเป็นแนวเอว/ขาตั้ง "
                                              "(เดิมเป็นแนวศูนย์ถ่วง) และคิดศูนย์เฉือน (จุดที่แรงผ่านแล้วหน้าตัดไม่บิด — รางอยู่นอกเอว ฉากอยู่ที่มุมพับ) "
                                              "เฉพาะระยะเยื้องตามแนวนอน ซึ่งเป็นตัวที่ทำให้แรงกดจากพื้นบิดหน้าตัด · แรงด้านข้างถือว่าผ่านระดับศูนย์เฉือน "
                                              "· คานยาวที่ซ้อนใต้คานขวาง คานยาว/คานรับกระบอกแบบราง ชิ้นผนัง/โครงบน ตัวยู และหน้าตัดประกอบ "
                                              "คิดแบบเดิม (ศูนย์ถ่วงตรงแนวที่กรอก แรงผ่านศูนย์ถ่วง) เพราะโมเดลไม่รู้แนวที่แรงลงหน้าตัดของชิ้นเหล่านั้น "
                                              "· โมเดลคานไม่คิดความแข็งต้านบิดจากการบิดงอของปีก (warping) ความเค้นจากการบิดของหน้าตัดเปิดจึงออกทางสูง "
                                              "· เป็นข้อสมมติของโปรแกรม ยังไม่ได้ทวนกับผลวัดจริง"}
                   if not (meta.get("inner") or {}).get("leg") and not (meta.get("inner") or {}).get("warp") else
                   {"k": "shear_centre", "t": SC_TEXT_277})
    inn = meta.get("inner") or {}
    if inn.get("warp"):
        out.append({"k": "warping", "t": WARP_TEXT_277 + (STACKED_SC_TEXT if inn.get("stacked_sc") else "")})
    if meta.get("stacked_angle"):
        out.append({"k": "stacked_angle", "t": STACKED_ANGLE_TEXT})
    ab = (s.get("asbuilt") or {})
    if ab.get("members") or ab.get("weld") or ab.get("serial"):
        t = "ค่าตามของที่ผลิตจริง" + (f" หมายเลข {ab['serial']}" if ab.get("serial") else "") + ": " + (
            " · ".join(r["t"] for r in asbuilt_rows(s)) or "ยังไม่ได้กรอกความหนาที่วัด")
        if ab.get("weld"):
            t += f" · การเชื่อมแผ่นพื้นที่ตรวจจริง: {weld_label(_weld({'L': s['L'], 'floor': {'weld': ab['weld']}}))}"
        out.append({"k": "asbuilt", "t": t})
    if kind == "dump" and hoist_unit(s.get("lift") or {}):
        out.append({"k": "hoist", "t": "แรงในชุดยกคิดตอนเริ่มยก (กระบะวางราบ) จากตำแหน่งสลักที่กรอก: แขนล่างและกระบอกเป็นชิ้นรับแรงสองจุด "
                                       "ไม่คิดแรงเสียดทานที่สลัก น้ำหนักของชุดยก และแรงกระตุกจากปั๊ม · แถวเกณฑ์และการตรวจกำลังของชิ้นส่วนคิดที่ตอนเริ่มยก "
                                       "(แรงที่มุมอื่นดูหัวข้อ \"แรงตลอดช่วงยก\" เป็นข้อมูล) · กำลังของสลัก แผ่นแขนบน แขนล่าง และหูยก ตรวจด้วยสูตรมืออย่างง่ายจากขนาดที่กรอก "
                                       "(ช่องที่ไม่ได้กรอกใช้ค่าตั้งต้นของโปรแกรม) เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน · ยังไม่ได้ตรวจรอยเชื่อม "
                                       "และความล้า · คานยาวของเฟรมล่างและแรงที่จุดยึดกับแชสซีตอนยก คิดอย่างง่ายเมื่อกรอกหน้าตัดและจุดยึดของเฟรมล่าง · สลัก/หูบานพับและหู/คานรับจุดหมุนบนเฟรมล่าง "
                                       "ตรวจด้วยสูตรมืออย่างง่ายจากแรงสูงสุดตลอดช่วงยก (ข้อมูลและคำเตือน) · รอยเชื่อมมีเฉพาะข้อมูลแรงต่อความยาว "
                                       "เมื่อกรอกความยาวรอยเชื่อม ไม่ใช่ผลตรวจรอยเชื่อม"})
        out.append({"k": "hoist_clash", "t": "การชนระหว่างยกตรวจในภาพด้านข้าง ทุก 0.5° จากวางราบถึงมุมยกสุด: กระบอก แผ่นแขนบน แขนล่าง เทียบกับท้องแผ่นพื้น "
                                             "คานขวาง กระดูกพื้น คานยาว คานปิดหัว/ท้ายที่อยู่ในแนวความกว้างของชุดยก และคานขวางของเฟรมล่างที่กรอกไว้ "
                                             "· รูปชิ้นส่วนเป็นรูปทั่วไปจากตำแหน่งสลักและขนาดที่กรอก ไม่ใช่รูปจริง และไม่รู้ตำแหน่งตามขวางของแต่ละชิ้น "
                                             "— เป็นคำเตือนให้ตรวจกับของจริง ไม่รวมในผลตัดสิน · ไม่ได้ตรวจสายไฮดรอลิก บังโคลน ถัง และชิ้นส่วนของรถ"})
        out.append({"k": "lift_through", "t": "แรงตลอดช่วงยกและน้ำหนักลงเพลาตอนเทคิดแบบสถิต รถจอดบนพื้นราบและแน่น ของบรรทุกยังอยู่ครบ"
                                              "ไม่ไหลออกตลอดช่วงยก (ค่าสูงสุดที่เป็นไปได้ของช่วงปลาย — เมื่อของเริ่มไหลแรงจะลดเร็วกว่านี้) "
                                              "· ไม่คิดแรงเสียดทานของสลัก น้ำหนักของชุดยกเอง แรงกระแทกตอนของหลุดจากกระบะ ลม "
                                              "ของหนักเยื้องซ้าย–ขวา และการยุบของแหนบ/ยาง · มุมเอียงข้างที่รถเริ่มล้มคิดแบบรถแข็ง "
                                              "รถจริงล้มที่มุมน้อยกว่านี้ — เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน "
                                              "และไม่ใช่การรับรองว่าเทบนพื้นเอียงได้"})
        if hoist_unit(s.get("lift") or {}):
            out.append({"k": "hoist_stroke", "t": "ระยะชักของกระบอกคิดจากระยะสลักโคนกระบอกถึงสลักปลายก้านที่แต่ละมุมยก ตามตำแหน่งสลักที่กรอก "
                                                  "(ชิ้นส่วนถือว่าแข็ง ไม่คิดระยะคลอนของสลัก) · ปริมาตรน้ำมันไม่รวมสายและวาล์ว · เวลายกคิดจากอัตราไหลของปั๊มที่กรอก "
                                                  "ไม่คิดการรั่วภายในและรอบเครื่องยนต์ · การโก่งของก้านเป็นค่าประมาณ (ออยเลอร์ ปลายหมุนสองข้าง "
                                                  "คิดทั้งความยาวเป็นก้านเปล่า) ไม่ใช่ค่าของผู้ผลิตกระบอก — เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน"})
        if any((s.get("lift") or {}).get(k) not in (None, "") for k in ("cyl_min", "cyl_max", "tilt_stop")):
            out.append({"k": "hoist_travel", "t": "มุมยกสุดและขีดของชุดแขนคิดจากตำแหน่งสลักที่กรอกและความยาวกระบอกสลักถึงสลัก (หดสุด/ยืดสุด) "
                                                  "ชิ้นส่วนถือว่าแข็ง ไม่คิดระยะคลอนของสลักและการแอ่นของแขน · ตำแหน่งสลักคลาดราว 10 มม. เปลี่ยนมุมยกสุดได้หลายองศา "
                                                  "— เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน"})
    if kind == "dump" and s.get("pallets"):
        pal = [p for p in meta["patches"] if p[0].startswith("pallet")]
        tot, pay = sum(p[1] for p in pal), float(s.get("payload_kg", 0))
        t = (f"ของหนักกดเป็นจุดตามตำแหน่งที่กำหนด {len(pal)} ชิ้น รวม {tot:,.0f} กก. (พิกัดบรรทุก {pay:,.0f} กก.) — "
             "คิดแยกจากกรณีบรรทุกแผ่เต็มพื้น: ลงเฉพาะรอยกดของแต่ละชิ้น ทั้งตอนวิ่งและตอนเริ่มยก · "
             "ไม่ได้คิดแรงจากของเลื่อนหรือกลิ้งตอนยก และไม่ได้ตรวจจุดผูกรัดของ")
        if tot > pay + 0.5:
            t += f" · รวมแล้วมากกว่าพิกัดบรรทุก {tot - pay:,.0f} กก. — น้ำหนักรวมรถและน้ำหนักลงเพลาในหน้านี้คิดที่พิกัดบรรทุก ไม่ได้คิดที่ของหนักชุดนี้"
        out.append({"k": "pallets", "t": t})
    if kind in ("flat", "trailer") and s.get("pallets"):
        # รุ่น 2.70: รายการพาเลทรวมไม่เท่าพิกัดบรรทุก — ผลหน้าเดียวกันมีน้ำหนักของสองค่า ต้องบอกผู้ใช้
        tot = sum(p[1] for p in meta["patches"] if p[0].startswith("pallet"))
        pay = float(s.get("payload_kg", 0))
        if tot > 0 and abs(tot - pay) > max(0.5, 0.01 * pay):
            out.append({"k": "pallets_mismatch",
                        "t": f"รายการพาเลทรวม {tot:,.0f} กก. แต่น้ำหนักบรรทุกพิกัดที่กรอก {pay:,.0f} กก. — กรณีพาเลทคิดที่ {tot:,.0f} กก. "
                             f"ส่วนข้อกำหนดน้ำหนัก (น้ำหนักรวม · น้ำหนักลงเพลา · แรงกดลูกบอล) และกรณีบรรทุกแผ่เต็มพื้นคิดที่ {pay:,.0f} กก. "
                             "แก้สองค่านี้ให้ตรงกันก่อนใช้ผล"})
    if kind == "flat" and meta.get("pallets_default"):
        n = sum(1 for p in meta["patches"] if p[0].startswith("pallet"))
        out.append({"k": "pallets", "t": f"น้ำหนักบรรทุกเป็นพาเลท 1.2 × 1.0 ม. {n} ใบ วางเรียงกลางพื้น (ตั้งต้น) — ถ้าของจริงวางต่างจากนี้ ให้กรอกพาเลทตามจริง"})
    return out


def _program_version() -> str:
    """รุ่นโปรแกรมที่คำนวณผลนี้ (เก็บในผลที่บันทึก — รายงานของผลจากรุ่นเก่าบอกผู้อ่านว่าวิธีคิดต่างกัน)"""
    try:
        from .. import __version__
        return str(__version__)
    except ImportError:
        return ""


RULE_TOL_KG = 0.05      # น้ำหนักเกินเกณฑ์ไม่เกินเท่านี้ (เศษจากการคำนวณ) ถือว่าเท่าเกณฑ์


def _axle_range(s: dict, cases: list, pmin: float, pmax: float) -> dict | None:
    """ช่วงตำแหน่งศูนย์ชุดเพลาของหางลากที่แรงกดลูกบอลอยู่ในช่วง pmin–pmax % ทุกกรณี (หางเปล่า บรรทุกแผ่เต็มพื้น พาเลท)

    สมดุลโมเมนต์รอบศูนย์ชุดเพลา: B·(a − xc) = Ws·(a − cg) · Ws = น้ำหนักบนโครง (ไม่รวมล้อเพลา) · เกณฑ์คิดเป็น % ของน้ำหนักรวม G
    → ตำแหน่งที่ได้สัดส่วน p: a = (Ws·cg − p·G·xc) / (Ws − p·G) · ชุดเพลาที่ไม่มีโตงเตง (หูแหนบสองจุดรับแยกกัน) เป็นค่าประมาณ"""
    tow = s.get("tow") or {}
    a0, xc, dx, L = float(tow["axle_x"]), float(tow["coupling_x"]), float(tow.get("hanger_dx", 0)), float(s["L"])
    per, lo, hi = [], -1e9, 1e9
    for c in cases:
        t = c.get("trailer")
        if c["key"] not in ("empty", "uniform", "pallet") or not t:
            continue
        ws, g, bl = float(c["total_kg"]), float(t["gross_kg"]), float(t["ball_kg"])
        if ws <= 0 or ws - pmax / 100 * g <= 0:
            return None
        cg = a0 - bl * (a0 - xc) / ws
        at = lambda p: (ws * cg - p / 100 * g * xc) / (ws - p / 100 * g)
        per.append({"case": c["key"], "title": c.get("title", c["key"]), "cg": round(cg), "lo": round(at(pmin)), "hi": round(at(pmax)),
                    "ball_pct": round(float(t["ball_pct"]), 1)})
        lo, hi = max(lo, at(pmin)), min(hi, at(pmax))
    if not per:
        return None
    x_min, x_max = dx + 100, L - dx - 100                       # หูแหนบต้องอยู่บนคานยาว
    ok = lo <= hi
    best = min(max((lo + hi) / 2, x_min), x_max)
    return {"lo": math.ceil(lo / 5) * 5, "hi": math.floor(hi / 5) * 5, "ok": ok and x_min <= hi and lo <= x_max, "best": best,
            "pmin": pmin, "pmax": pmax, "per": per, "a0": a0, "L": L, "x_min": x_min, "x_max": x_max,
            "approx": not bool(tow.get("equalizer")) and dx > 0}


def axle_range(spec: dict, res: dict) -> dict | None:
    """ช่วงตำแหน่งชุดเพลาที่ผ่านเกณฑ์แรงกดลูกบอลของแบบ (None = ไม่ใช่หางลาก หรือไม่ได้ตั้งเกณฑ์แรงกดลูกบอล)"""
    ru = spec.get("rules") or {}
    if spec.get("kind") != "trailer" or not ru.get("ball_max"):
        return None
    return _axle_range(spec, res["cases"], float(ru.get("ball_min", BALL_MIN)), float(ru["ball_max"]))


BAL_NAME = {"empty": "หางเปล่า", "uniform": "บรรทุกเต็ม (แผ่เต็มพื้น)", "pallet": "บรรทุกพาเลทตามที่กำหนด"}


def _mid_txt(x: float, L: float) -> str:
    off = x - L / 2
    return "ตรงกึ่งกลางความยาวพื้น" if abs(off) < 1 else f'{"หลัง" if off > 0 else "หน้า"}กึ่งกลางความยาวพื้น {abs(off):,.0f} มม.'


def balance(s: dict, cases: list) -> dict | None:
    """หางลาก: สมดุลน้ำหนักตามยาว (น้ำหนักรวม · จุดศูนย์ถ่วง · แรงกดลูกบอล · น้ำหนักลงชุดเพลา) ทุกกรณี พร้อมคำแนะนำวิธีแก้เป็นภาษาคน

    หลักคิดเดียวกับกระดานหก: ชุดเพลาเป็นจุดหมุน — น้ำหนักที่อยู่หน้าเพลากดลูกบอลลง น้ำหนักที่อยู่หลังเพลายกลูกบอลขึ้น
    แรงกดลูกบอล B = Ws·(a − cg)/(a − xc) · ระยะตามยาววัดจากขอบหน้าของพื้น"""
    if s.get("kind") != "trailer" or not any(c.get("trailer") for c in cases):
        return None
    tow, ru = s.get("tow") or {}, s.get("rules") or {}
    judged = bool(ru.get("ball_max"))
    pmin, pmax = float(ru.get("ball_min") or BALL_MIN), float(ru.get("ball_max") or BALL_MAX)
    a0, xc, L = float(tow["axle_x"]), float(tow["coupling_x"]), float(s["L"])
    dx = float(tow.get("hanger_dx", 0))
    rng = _axle_range(s, cases, pmin, pmax)
    rows = []
    for key in ("empty", "uniform", "pallet"):
        c = next((c for c in cases if c["key"] == key and c.get("trailer")), None)
        if not c:
            continue
        t = c["trailer"]
        ws, g, bl = float(c["total_kg"]), float(t["gross_kg"]), float(t["ball_kg"])
        cg = a0 - bl * (a0 - xc) / ws if ws > 0 else a0
        pct_ = float(t["ball_pct"])
        # จุดศูนย์ถ่วงต้องอยู่หน้าเพลาเท่าไรจึงได้ pmin–pmax: (a − cg) = p·G·(a − xc)/Ws
        need = [p / 100 * g * (a0 - xc) / ws if ws > 0 else 0.0 for p in (pmin, pmax)]
        rows.append({"key": key, "name": BAL_NAME[key], "title": c.get("title", key), "sprung_kg": ws, "gross_kg": g,
                     "payload_kg": float(c.get("payload_kg") or 0.0), "ball_kg": bl, "ball_pct": pct_, "axle_kg": float(t["axle_kg"]),
                     "cg_x": cg, "cg_ahead": a0 - cg, "cg_ahead_need": need,
                     "ball_need_kg": [pmin / 100 * g, pmax / 100 * g],
                     "state": "low" if pct_ < pmin - 1e-9 else "high" if pct_ > pmax + 1e-9 else "ok"})
    if not rows:
        return None
    low, high = [r for r in rows if r["state"] == "low"], [r for r in rows if r["state"] == "high"]
    state = "ok" if not (low or high) else "mixed" if (low and high) else "low" if low else "high"
    neg = [r for r in rows if r["ball_kg"] < 0]
    names = lambda rs: " · ".join(f'{r["name"]} {r["ball_pct"]:.1f} %' for r in rs)
    band = f"{pmin:g}–{pmax:g} %"
    if state == "ok":
        title = f"แรงกดลูกบอลอยู่ในเกณฑ์ {band} ทุกกรณี"
        text = "น้ำหนักกดหัวลากพอดี — ลากนิ่ง ไม่ส่าย และไม่กดท้ายรถลากมากเกิน"
    elif state == "low":
        title = (f"หัวลากถูกยกขึ้น (แรงกดลูกบอลติดลบ) — {names(neg)}" if neg
                 else f"แรงกดลูกบอลน้อยกว่าเกณฑ์ {band} — {names(low)}")
        text = ("น้ำหนักอยู่ค่อนไปทางท้ายของชุดเพลามากเกินไป: " + ("หัวลากดันลูกบอลขึ้นแทนที่จะกดลง " if neg else "หัวลากเบา ")
                + "หางจะส่ายเมื่อวิ่งเร็วและเสี่ยงหลุดจากลูกบอล — ต้องให้น้ำหนักมาอยู่หน้าเพลามากขึ้น (ย้ายชุดเพลาไปทางท้าย หรือเลื่อนของมาทางหน้า)")
    elif state == "high":
        title = f"แรงกดลูกบอลมากกว่าเกณฑ์ {band} — {names(high)}"
        text = ("น้ำหนักอยู่ค่อนไปทางหน้าของชุดเพลามากเกินไป: กดท้ายรถลากยุบ ล้อหน้ารถลากเบา พวงมาลัยและเบรกแย่ลง "
                "— ต้องให้น้ำหนักมาอยู่หน้าเพลาน้อยลง (ย้ายชุดเพลามาทางหน้า หรือเลื่อนของไปทางท้าย)")
    else:
        title = f"แรงกดลูกบอลไม่อยู่ในเกณฑ์ {band} — น้อยไป: {names(low)} · มากไป: {names(high)}"
        text = "ตอนเปล่ากับตอนบรรทุก จุดศูนย์ถ่วงอยู่ห่างกันมาก ตำแหน่งชุดเพลาเดียวจึงไม่พอดีทั้งสองกรณี — ต้องปรับตำแหน่งวางของร่วมด้วย"
    fixes = []
    # ---- ทางแก้ 1: ย้ายชุดเพลา (แก้ได้ทุกกรณีพร้อมกัน)
    if rng and rng["ok"]:
        best = round(rng["best"] / 5) * 5
        after = []
        for r in rows:
            b1 = r["sprung_kg"] * (best - r["cg_x"]) / (best - xc)
            after.append({"key": r["key"], "name": r["name"], "ball_kg": b1, "ball_pct": 100 * b1 / r["gross_kg"] if r["gross_kg"] else 0.0})
        if state != "ok":
            d = (rng["lo"] - a0) if a0 < rng["lo"] else (rng["hi"] - a0)
            way = "ไปทางท้าย" if best > a0 else "มาทางหน้า"
            fixes.append({"kind": "axle", "to": best, "move": best - a0, "after": after, "lo": rng["lo"], "hi": rng["hi"],
                          "title": f"ย้ายชุดเพลาทั้งชุด{way} {abs(best - a0):,.0f} มม.",
                          "lines": [f"ศูนย์ชุดเพลาใหม่ห่างขอบหน้าพื้น {best:,.0f} มม. (เดิม {a0:,.0f} มม.) = {_mid_txt(best, L)}",
                                    f"ช่วงที่ผ่านทุกกรณี: {rng['lo']:,.0f}–{rng['hi']:,.0f} มม. จากขอบหน้าพื้น (ต้องย้ายอย่างน้อย {abs(d):,.0f} มม.) — ตำแหน่งที่แนะนำคือกลางช่วง เผื่อระยะทั้งสองด้าน",
                                    (f"หูแหนบหน้าที่ {best - dx:,.0f} มม. · หูแหนบหลังที่ {best + dx:,.0f} มม. จากขอบหน้าพื้น" if dx > 0
                                     else "จุดยึดชุดเพลาย้ายตามศูนย์ชุดเพลา"),
                                    "จะได้แรงกดลูกบอล: " + " · ".join(f'{q["name"]} {q["ball_pct"]:.1f} %' for q in after)
                                    + (" (ค่าประมาณจากสมดุลโมเมนต์ — ชุดเพลาไม่มีโตงเตง)" if rng["approx"] else ""),
                                    "ย้ายเพลาแล้วแรงในคานยาวเปลี่ยน — ต้องวิเคราะห์ใหม่ทุกครั้ง (ปุ่มด้านล่างทำให้)"]})
        else:
            fixes.append({"kind": "room", "lo": rng["lo"], "hi": rng["hi"], "to": a0, "after": after,
                          "title": "ไม่ต้องแก้ — ตำแหน่งชุดเพลาใช้ได้",
                          "lines": [f"ศูนย์ชุดเพลาอยู่ที่ {a0:,.0f} มม. จากขอบหน้าพื้น ({_mid_txt(a0, L)})",
                                    f"ยังขยับได้โดยแรงกดลูกบอลยังผ่าน: มาทางหน้าได้อีก {max(0.0, a0 - rng['lo']):,.0f} มม. · ไปทางท้ายได้อีก {max(0.0, rng['hi'] - a0):,.0f} มม. "
                                    f"(ช่วงที่ผ่าน {rng['lo']:,.0f}–{rng['hi']:,.0f} มม.)"]})
    elif rng:
        fixes.append({"kind": "none", "title": "ไม่มีตำแหน่งชุดเพลาเดียวที่ผ่านทั้งตอนหางเปล่าและตอนบรรทุก",
                      "lines": [" · ".join(f'{BAL_NAME.get(q["case"], q["case"])}: ต้องอยู่ที่ {q["lo"]:,.0f}–{q["hi"]:,.0f} มม.' for q in rng["per"]),
                                "ต้องปรับตำแหน่งวางของ (พาเลท) ให้จุดศูนย์ถ่วงตอนบรรทุกเข้าใกล้ตอนหางเปล่า แล้ววิเคราะห์ใหม่"]})
    # ---- ทางแก้ 2: เลื่อนตำแหน่งวางของ (ช่วยเฉพาะตอนบรรทุกพาเลท ไม่ช่วยตอนหางเปล่า)
    pal = next((r for r in rows if r["key"] == "pallet"), None)
    emp = next((r for r in rows if r["key"] == "empty"), None)
    pals = s.get("pallets") or []
    if pal and pal["state"] != "ok" and pal["payload_kg"] > 0 and pals:
        tgt = (pmin + pmax) / 2 / 100 * pal["gross_kg"]
        edge = (pmin if pal["state"] == "low" else pmax) / 100 * pal["gross_kg"]
        d_min, d_mid = [(v - pal["ball_kg"]) * (a0 - xc) / pal["payload_kg"] for v in (edge, tgt)]   # + = เลื่อนมาทางหน้า
        fwd = d_mid > 0
        room = (min(float(p["x"]) - float(p["a"]) / 2 for p in pals) if fwd
                else L - max(float(p["x"]) + float(p["a"]) / 2 for p in pals))
        way = "มาทางหน้า" if fwd else "ไปทางท้าย"
        lines = [f"เลื่อนของทั้งหมด{way}อย่างน้อย {abs(d_min):,.0f} มม. (แนะนำ {abs(d_mid):,.0f} มม. ให้ได้ราว {(pmin + pmax) / 2:g} %)"]
        can = room + 1 >= abs(d_min)
        if not can:
            lines.append(f"แต่เลื่อนได้อีกเพียง {max(0.0, room):,.0f} มม. ก็ชนขอบ{'หน้า' if fwd else 'ท้าย'}พื้น — เลื่อนของอย่างเดียวไม่พอ")
        if emp and emp["state"] != "ok":
            lines.append(f"ช่วยได้เฉพาะตอนบรรทุก — ตอนหางเปล่ายังไม่ผ่าน ({emp['ball_pct']:.1f} %) จึงต้องย้ายชุดเพลาอยู่ดี")
        fixes.append({"kind": "load", "move": -d_mid, "move_min": -d_min, "ok": can and not (emp and emp["state"] != "ok"),
                      "title": f"เลื่อนตำแหน่งวางของ (พาเลท){way}", "lines": lines})
    return {"L": L, "xc": xc, "axle_x": a0, "hanger_dx": dx, "attach_x": float(tow.get("attach_x", 0)),
            "unsprung_kg": float(s.get("unsprung_kg") or 0), "pmin": pmin, "pmax": pmax, "judged": judged,
            "state": state, "title": title, "text": text, "cases": rows, "fixes": fixes,
            "range": ({"lo": rng["lo"], "hi": rng["hi"], "ok": rng["ok"], "best": round(rng["best"] / 5) * 5, "approx": rng["approx"]}
                      if rng else None)}


RULE_LABEL, BALL_LABEL = "ข้อกำหนดน้ำหนัก", "ข้อกำหนดการลาก"     # แรงกดลูกบอลไม่ใช่เกณฑ์น้ำหนัก (กก.) — ป้ายแยก (รุ่น 2.28)


def _rule_row(rows, what, value, limit, unit, lower=None, note="", key="", src=None, label=RULE_LABEL):
    if lower is not None and value < lower:
        util, st = 1.01 + (lower - value) / max(abs(lower), 1.0), "fail"
    else:
        util = value / limit if limit else 0.0
        st = "fail" if util > FAIL_AT else "pass"
        if st == "fail" and unit == "กก." and value - limit <= RULE_TOL_KG:
            util, st = FAIL_AT, "pass"            # ชั่งได้เท่าเกณฑ์พอดี: ไม่ตัดสินไม่ผ่านจากเศษทศนิยม
    row = {"case": "rules", "part": "rule", "label": label, "what": what,
           "value": float(value), "limit": float(limit), "unit": unit, "util": float(util),
           "status": st, "where": note, "kind": "rule", "lower": lower, "key": key or what}
    if src:                                     # กรณีโหลดที่ใช้คิดข้อนี้ (แรงกดลูกบอล) — ให้หาช่วงน้ำหนักบรรทุกที่ผ่านได้
        row["src"] = src
    rows.append(row)


def axle_loads(v: dict, body_kg: float, body_cg_x: float, payload_kg: float, payload_cg_x: float) -> dict | None:
    """น้ำหนักลงเพลาหน้า/หลังของรถเมื่อติดตั้งกระบะและบรรทุก — สมดุลโมเมนต์รอบเพลาหน้า

    ระยะในข้อมูลรถวัดจากเพลาหน้าไปทางท้าย · body_cg_x และ payload_cg_x วัดจากหน้ากระบะ
    """
    if not vehicle_ready(v):
        return None
    wb, x0 = float(v["wheelbase"]), float(v["body_x0"])
    items = [("กระบะ", body_kg, x0 + body_cg_x), ("น้ำหนักบรรทุก", payload_kg, x0 + payload_cg_x),
             ("คนขับและผู้โดยสาร", float(v.get("crew_kg") or 0), float(v.get("crew_x") or 0.35 * wb)),
             ("เฟรมล่าง/ชุดไฮดรอลิก/อุปกรณ์", float(v.get("kit_kg") or 0),
              float(v.get("kit_x") or x0 + body_cg_x))]
    rear = float(v["kerb_rear"]) + sum(kg * x / wb for _, kg, x in items)
    total = float(v["kerb_front"]) + float(v["kerb_rear"]) + sum(kg for _, kg, _ in items)
    front = total - rear
    out = {"front": front, "rear": rear, "total": total, "items": items,
           "front_pct": 100 * front / total if total else 0.0}
    # น้ำหนักบรรทุกสูงสุดที่ไม่เกินพิกัดใดเลย (ทุกพิกัดเป็นเส้นตรงกับน้ำหนักบรรทุก)
    lims = []
    px = (x0 + payload_cg_x) / wb
    if v.get("gvm"):
        lims.append(("น้ำหนักรวมรถ (GVM)", payload_kg + float(v["gvm"]) - total))
    if v.get("gawr_r") and px > 0:
        lims.append(("พิกัดเพลาหลัง", payload_kg + (float(v["gawr_r"]) - rear) / px))
    if v.get("gawr_f") and px < 1:
        lims.append(("พิกัดเพลาหน้า", payload_kg + (float(v["gawr_f"]) - front) / (1 - px)))
    if lims:
        name, kg = min(lims, key=lambda t: t[1])
        out["payload_max"] = max(0.0, kg)
        out["payload_limit_by"] = name
    return out


EST_MARGINAL = 0.95     # ข้อกำหนดน้ำหนักที่ยังไม่ได้ชั่ง: เกิน 95 % ของเกณฑ์ = ก้ำกึ่ง (น้ำหนักประมาณคลาดได้หลายเปอร์เซ็นต์)


def _rules(s: dict, cases: list, body_kg: float, cg_x: float) -> list:
    """ข้อกำหนดน้ำหนัก + ที่มาของน้ำหนัก (2.12 B2): ชั่งจริง หรือ ประมาณ (ยังไม่ชั่ง)"""
    rows = _rules_raw(s, cases, body_kg, cg_x)
    wc = calib_info(s).get("weigh")
    for r in rows:
        if r["status"] == "info":
            continue
        if wc:
            r["basis"] = "ชั่งจริง"
            r["basis_note"] = (f"ชั่งจริง {float(wc.get('total') or 0):,.0f} กก."
                               + (f" แรงกดลูกบอล {float(wc['ball']):,.0f} กก." if wc.get("ball") is not None else "")
                               + (f" ({wc['date']})" if wc.get("date") else ""))
        else:
            r["basis"] = "ประมาณ (ยังไม่ชั่ง)"
            r["basis_note"] = "น้ำหนักจากโมเดลและค่าที่กรอก ยังไม่ได้เทียบใบชั่ง"
            if r["status"] == "pass" and r["util"] > EST_MARGINAL:
                r["status"] = "marginal"
    return rows


def _rules_raw(s: dict, cases: list, body_kg: float, cg_x: float) -> list:
    """ข้อกำหนดน้ำหนัก: หางลาก (น้ำหนักรวม น้ำหนักเปล่า แรงกดลูกบอล) · รถ (GVM พิกัดเพลา) · กระบอกยก"""
    by = {c["key"]: c for c in cases}
    rows: list = []
    if s["kind"] == "trailer":
        ru = s.get("rules") or {}
        tare = by["empty"]["trailer"]["gross_kg"]
        full = by["uniform"]["trailer"]
        if ru.get("tare_max"):
            _rule_row(rows, "น้ำหนักหางเปล่า", tare, ru["tare_max"], "กก.", key="tare", src="empty")
        if ru.get("gross_max"):
            _rule_row(rows, "น้ำหนักรวมบรรทุกเต็มพิกัด", full["gross_kg"], ru["gross_max"], "กก.", key="gross",
                      src="uniform")
        if ru.get("ball_max"):
            for key, name in (("empty", "หางเปล่า"), ("uniform", "บรรทุกเต็มแผ่เต็มพื้น"),
                              ("pallet", "พาเลทตามที่กำหนด")):
                if key in by:
                    _rule_row(rows, f"แรงกดลูกบอล — {name}", by[key]["trailer"]["ball_pct"],
                              ru["ball_max"], "%", lower=ru.get("ball_min", BALL_MIN),
                              note=f"{by[key]['trailer']['ball_kg']:,.0f} กก.", key=f"ball_{key}", src=key, label=BALL_LABEL)
        return rows
    lift = s.get("lift") or {}
    hu = hoist_unit(lift) if s["kind"] == "dump" else None
    cap_dir = None if hu or lift.get("cyl_cap_kg") else hoist_cap(lift)     # รุ่น 2.70: กระบอกดันตรงที่กรอกลูกสูบ × ความดัน แทนช่องแรงยกของกระบอก
    if s["kind"] == "dump" and (lift.get("cyl_cap_kg") or lift.get("rated_kg") or hu or cap_dir) and "lift" in by:
        ang = math.radians(float(lift.get("cyl_angle", 90)))
        scissor = lift.get("type") == "scissor"
        cap, top = hoist_cap(lift), None
        # รุ่น 2.40: พิกัดของชุดยกที่ผู้ผลิตบอก (เช่น "3 ตัน") = น้ำหนักบรรทุกที่ชุดยกยกได้ — เทียบกับน้ำหนักบรรทุกตรง ๆ
        # (ไม่คูณตัวคูณตอนยก ไม่ใช่แรงที่จุดยก) · ของกองค่อนท้ายบรรทุกเท่ากรณีเต็มพิกัด จึงไม่ซ้ำแถว
        if lift.get("rated_kg"):
            for key in ("lift", "pallet_lift"):
                c = by.get(key)
                if c and float(c.get("payload_kg") or 0) > 0:
                    _rule_row(rows, f"น้ำหนักบรรทุกเทียบพิกัดของชุดยก — {c['title']}", float(c["payload_kg"]), float(lift["rated_kg"]),
                              "กก.", key=f"cyl_rated_{key}",
                              note="น้ำหนักบรรทุก (ไม่คูณตัวคูณตอนยก) เทียบกับพิกัดน้ำหนักบรรทุกของชุดยกที่กรอกไว้ · พิกัดของผู้ผลิตใช้ได้เมื่อ"
                                   "ติดตั้งชุดยกตามตำแหน่งที่ผู้ผลิตกำหนด — ไม่ได้ตรวจกำลังของชิ้นส่วนชุดยก")
        for key in ("lift", "lift_rear", "pallet_lift"):
            c = by.get(key)
            rz = sum(r["kg"] for r in c["reactions"] if r["label"] == "หัวกระบอก") if c else 0.0
            if rz > 0 and hu:
                # กลไกชุดยก (2.38): แรงกระบอกที่ต้องใช้ตอนเริ่มยก จากตำแหน่งสลัก — เทียบกับแรงดันของกระบอกถ้ากรอกขนาดและความดัน
                th = rz * c["factor"] * hu["thrust"]
                n_c = max(1, int(float(lift.get("cyl_n") or 1)))
                geo = f"กระบอกเอียง {hu['cyl_deg']:.0f}° จากแนวนอน · แรงกระบอก = {hu['thrust']:.2f} × แรงยกแนวดิ่งที่หูยก"
                bore_ = float(lift.get("bore") or 0)
                if cap:
                    bar = th * (G / 1000.0) / (n_c * math.pi / 4 * float(lift["bore"]) ** 2) * 10.0
                    _rule_row(rows, f"แรงกระบอกที่ต้องใช้ตอนเริ่มยก — {c['title']}", th, cap, "กก.", key=f"cyl_thrust_{key}",
                              note=f"{geo} · กระบอก Ø{float(lift['bore']):g} มม. {n_c} ตัว ที่ {float(lift['pressure']):g} บาร์ ดันได้ "
                                   f"{cap:,.0f} กก. · ต้องใช้ความดัน {bar:,.0f} บาร์")
                else:
                    rows.append({"case": "rules", "part": "rule", "label": RULE_LABEL,
                                 "what": f"แรงกระบอกที่ต้องใช้ตอนเริ่มยก — {c['title']}", "value": float(th), "limit": 0.0,
                                 "unit": "กก.", "util": 0.0, "status": "info", "kind": "rule", "lower": None, "key": f"cyl_thrust_{key}",
                                 "where": geo + (
                                     f" · กระบอก Ø{bore_:g} มม. {n_c} ตัว ต้องใช้ความดัน "
                                     f"{th * (G / 1000.0) / (n_c * math.pi / 4 * bore_ ** 2) * 10.0:,.0f} บาร์ "
                                     "· ใส่ความดันใช้งานของชุดไฮดรอลิก (ค่าตั้งวาล์วระบาย) เพื่อเทียบผ่าน/ไม่ผ่าน" if bore_ > 0 else
                                     " · ใส่ขนาดลูกสูบและความดันใช้งานของชุดไฮดรอลิกเพื่อเทียบกับแรงที่กระบอกดันได้")})
                if top is None or th > top[0]:
                    top = (th, c, rz * c["factor"])
            if rz > 0 and scissor and lift.get("cyl_cap_kg"):
                # ชุดยกแบบกรรไกร/คานงัด: เทียบแรงยกแนวดิ่งที่จุดยกกับพิกัดยกของชุดยก (ค่าจากผู้ผลิตชุดยก) — ไม่แปลงเป็นแรงกระบอก
                _rule_row(rows, f"แรงยกที่จุดยกของชุดยก — {c['title']}", rz * c["factor"], float(lift["cyl_cap_kg"]), "กก.",
                          note="เทียบกับแรงยกแนวดิ่งที่ชุดยกรับได้ที่กรอกไว้ (แรงแนวดิ่งที่จุดยกตอนเริ่มยก คูณตัวคูณตอนยกแล้ว)", key=f"cyl_{key}")
            elif rz > 0 and not scissor and lift.get("cyl_cap_kg"):
                _rule_row(rows, f"แรงกระบอกที่ต้องใช้ — {c['title']}", rz * c["factor"] / math.sin(ang),
                          float(lift["cyl_cap_kg"]), "กก.",
                          note=f"กระบอกเอียง {float(lift.get('cyl_angle', 90)):g}° จากแนวนอนตอนเริ่มยก", key=f"cyl_{key}")
            elif rz > 0 and not scissor and cap_dir:
                # เดิมกรอกลูกสูบและความดันแล้วไม่มีแถวตรวจเลย (กระบอกเล็กเกินก็ผ่าน) ทั้งที่ฟอร์มบอกว่าจะเทียบให้
                _rule_row(rows, f"แรงกระบอกที่ต้องใช้ — {c['title']}", rz * c["factor"] / math.sin(ang), cap_dir, "กก.",
                          note=f"กระบอกเอียง {float(lift.get('cyl_angle', 90)):g}° จากแนวนอนตอนเริ่มยก · แรงที่กระบอกดันได้คิดจากลูกสูบ "
                               f"Ø{float(lift['bore']):g} มม. {max(1, int(float(lift.get('cyl_n') or 1)))} ตัว ที่ {float(lift['pressure']):g} บาร์", key=f"cyl_{key}")
        if top:
            # แรงในชิ้นส่วนชุดยกและแรงที่ส่งลงเฟรมล่าง ของกรณีที่แรงกระบอกมากที่สุด — เป็นข้อมูล ไม่ตัดสิน (ยังไม่ตรวจกำลังของชิ้นส่วน)
            th, c, rzf = top
            info = lambda what, val, note, key: rows.append(
                {"case": "rules", "part": "rule", "label": RULE_LABEL, "what": what, "value": float(val), "limit": 0.0, "unit": "กก.",
                 "util": 0.0, "status": "info", "where": note, "kind": "rule", "lower": None, "key": key})
            arm = hu["arm"] * rzf
            fx, fz = hu["top_x"] * rzf, hu["top_z"] * rzf
            tag = f"กรณี{c['title']} · รวมสองข้าง"
            info(f"แรง{'ดึง' if arm < 0 else 'อัด'}ในแขนล่างของชุดยก", abs(arm), tag + f" · แขนล่างยาว {hu['arm_len']:,.0f} มม.", "hoist_arm")
            info("แรงที่สลักหูยกของกระบะ", hu["top"] * rzf,
                 tag + f" · แนวดิ่ง {fz:,.0f} กก. · แนวนอน {abs(fx):,.0f} กก. (ดัน{'ไปทางหน้า' if fx < 0 else 'ไปทางท้าย'}) "
                       "— โมเดลโครงกระบะคิดเฉพาะแรงแนวดิ่ง", "hoist_top")
            info("แรงลงจุดหมุนของชุดยกบนเฟรมล่าง", hu["top"] * rzf,
                 tag + f" · กดลง {fz:,.0f} กก. · แนวนอน {abs(fx):,.0f} กก. · สลักโคนกระบอกรับ {th:,.0f} กก. สลักโคนแขนล่างรับ {abs(arm):,.0f} กก. "
                       "— กำลังของหูและคานรับจุดหมุนดูแถวข้อมูลถัดไป (จากแรงสูงสุดตลอดช่วงยก) · คานยาวของเฟรมล่างและจุดยึดกับแชสซี คิดอย่างง่ายเมื่อกรอกหน้าตัดและจุดยึดของเฟรมล่าง", "hoist_base")
            # รุ่น 2.46: กำลังของสลัก แผ่นแขนบน แขนล่าง หูยก ตอนเริ่มยก — เป็นข้อมูล/คำเตือน ไม่รวมในผลตัดสิน (ขนาดชิ้นส่วนที่ไม่ได้กรอกเป็นค่าตั้งต้น)
            hsx = hoist_strength(lift, rzf, float({**LIMITS, **(s.get("limits") or {})}["sf"]), cap)
            for q in (hsx or {}).get("rows", []):
                dfl = [HOIST_PART_LABEL[k] for k in hsx["defaults"]]
                capx = hsx["cap_x"]
                rows.append({"case": "rules", "part": "rule", "label": RULE_LABEL, "what": q["what"] + " ตอนเริ่มยก", "value": float(q["value"]),
                             "limit": 0.0, "unit": "MPa", "util": 0.0, "status": "info", "kind": "rule", "lower": None,
                             "key": "hoist_s_" + q["k"], "u": float(q["u"]), "allow": float(q["allow"]), "at": q["at"],
                             "u_cap": (float(q["u"] * capx) if capx else None), "defaults": hsx["defaults"],
                             "where": f"ใช้ไป {q['u'] * 100:,.0f} % ของค่าที่ยอมให้ {q['allow']:,.0f} MPa ({q['at']}) · {tag} · {q['note']}"
                                      + (f" · ถ้ากระบอกดันเต็มแรง {cap:,.0f} กก. (วาล์วระบายเปิด) ใช้ไป {q['u'] * capx * 100:,.0f} %" if capx else "")
                                      + (" · ยังใช้ค่าตั้งต้น: " + " / ".join(dfl) if dfl else "")
                                      + " — สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน"})
    ht = hoist_travel(lift) if hu else None
    if ht:
        # รุ่น 2.41: ช่วงยกของชุดยก — เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน (ขึ้นกับตำแหน่งสลักที่กรอกและของจริง)
        geo = lambda what, val, unit, note, key: rows.append(
            {"case": "rules", "part": "rule", "label": RULE_LABEL, "what": what, "value": float(val), "limit": 0.0, "unit": unit,
             "util": 0.0, "status": "info", "where": note, "kind": "rule", "lower": None, "key": key})
        if ht["min"] is not None:
            geo("ระยะสลักของกระบอกตอนกระบะวางราบ", ht["flat"], "มม.",
                f"กระบอกหดสุด {ht['min']:,.0f} มม. — " + (f"ใส่ได้ เหลือระยะหดอีก {ht['spare']:,.0f} มม." if ht["min"] <= ht["flat"] + HOIST_FIT_TOL
                                                         else f"ใส่ไม่ได้ ขาด {-ht['spare']:,.0f} มม. (ดูคำเตือน)"), "hoist_fit")
        lim = (f"ชุดแขนถึงขีดที่ {ht['lim_deg']:.0f}° (กระบอกยาว {ht['lim_len']:,.0f} มม.)" if ht["lim_deg"] is not None
               else f"ชุดแขนไม่ถึงขีดในช่วงยก {HOIST_SWEEP:.0f}°")
        if ht["tilt"] is None:
            if ht["lim_deg"] is not None:
                geo("มุมยกที่ชุดแขนถึงขีด", ht["lim_deg"], "°",
                    f"กระบอกยาว {ht['lim_len']:,.0f} มม. ที่มุมนี้ · ใส่ความยาวกระบอกหดสุด/ยืดสุดเพื่อหามุมยกสุดและตรวจว่ากระบอกสุดระยะชักก่อนชุดแขนถึงขีด",
                    "hoist_tilt")
        else:
            why = {"stroke": f"กระบอกสุดระยะชักที่ {ht['max'] or 0:,.0f} มม.", "stop": "ตัวหยุดมุมยกที่กรอกไว้",
                   "linkage": "ชุดแขนถึงขีดก่อน (ดูคำเตือน)"}[ht["by"]]
            geo("มุมยกสุดของกระบะ", ht["tilt"], "°",
                f"หยุดเพราะ{why} · กระบอกยาว {ht['tilt_len']:,.0f} มม. (ยืดจากตอนวางราบ {ht['tilt_len'] - ht['flat']:,.0f} มม.)"
                + ("" if ht["by"] == "linkage" else " · " + lim) + " — คิดจากตำแหน่งสลักที่กรอก ไม่ได้คิดระยะคลอนของสลัก", "hoist_tilt")
    v = s.get("vehicle")
    ax = axle_loads(v, body_kg, cg_x, s["payload_kg"], s["L"] / 2)
    if ax:
        if v.get("gvm"):
            _rule_row(rows, "น้ำหนักรวมรถ (GVM)", ax["total"], float(v["gvm"]), "กก.", key="gvm")
        if v.get("gawr_f"):
            _rule_row(rows, "น้ำหนักลงเพลาหน้า", ax["front"], float(v["gawr_f"]), "กก.", key="gawr_f")
        if v.get("gawr_r"):
            _rule_row(rows, "น้ำหนักลงเพลาหลัง", ax["rear"], float(v["gawr_r"]), "กก.", key="gawr_r")
        if "payload_max" in ax:
            rows.append({"case": "rules", "part": "rule", "label": "ข้อกำหนดน้ำหนัก",
                         "what": f"น้ำหนักบรรทุกสูงสุดที่รถรับได้ (จำกัดโดย{ax['payload_limit_by']})",
                         "value": ax["payload_max"], "limit": 0.0, "unit": "กก.", "util": 0.0,
                         "status": "info", "where": "", "kind": "rule", "lower": None, "key": "vehicle_payload"})
    return rows


def _decor(meta: dict) -> list:
    """ชิ้นส่วนประกอบภาพ (ไม่อยู่ในการคำนวณ): ล้อ เพลา แหนบ หัวลาก ของหางลาก — ขนาดเป็นค่าประมาณเพื่อให้เห็นภาพ"""
    s = meta["spec"]
    out = []
    if s["kind"] != "trailer" or not s.get("tow"):
        return out
    tow, W = s["tow"], s["W"]
    ry = rail_y(s)
    rail = meta["sec"]["rail"]
    tf = float(s["floor"]["t"])
    z_rail = -(tf / 2 + rail.h) if not meta["stacked"] else -(tf / 2 + meta["sec"]["cross"].h + rail.h)
    r_tyre, w_tyre = 345.0, 215.0
    z_ax = z_rail - 150.0
    yw = max(W / 2 + w_tyre / 2 + 40.0, ry + w_tyre / 2 + 60.0)
    hx = meta["hang_x"]
    ax = float(tow["axle_x"])
    eq = len(hx) == 2 and bool(tow.get("equalizer"))
    if eq:                                               # มีโตงเตง: เพลาอยู่กลางแหนบแต่ละตับ
        axles = [(hx[0] + ax) / 2, (ax + hx[1]) / 2]
    else:                                                # หูหน้า-หลัง 2 จุด = เพลาเดี่ยวแหนบตับเดียว
        axles = [ax]
    wh = tow.get("wheels")
    wh = wh if isinstance(wh, dict) else {}
    meta["decor_cad"] = False
    try:                                                 # ล้อที่อ่านจากไฟล์แบบ: ใช้ตำแหน่งและขนาดจริง ถ้าศูนย์เพลายังตรงกับที่กรอก
        wx = [float(v) for v in wh.get("x") or []]
        if wx and abs((wx[0] + wx[-1]) / 2 - ax) <= 5 and float(wh["z"]) + 60 < z_rail and 150 <= float(wh["r"]) <= 700:
            axles, r_tyre, w_tyre = wx, float(wh["r"]), float(wh["w"])
            yw, z_ax = max(float(wh["y"]), ry + w_tyre / 2 + 20.0), float(wh["z"])
            meta["decor_cad"] = True
    except (KeyError, TypeError, ValueError):
        pass
    for x in axles:
        out.append({"t": "cyl", "p": [x, -yw + w_tyre / 2, z_ax], "q": [x, yw - w_tyre / 2, z_ax], "r": 38.0, "c": "axle"})
        for sgn in (-1, 1):
            y0 = sgn * (yw - w_tyre / 2)
            out.append({"t": "cyl", "p": [x, y0, z_ax], "q": [x, y0 + sgn * w_tyre, z_ax], "r": r_tyre, "c": "tyre"})
            out.append({"t": "cyl", "p": [x, y0 + sgn * (w_tyre - 30), z_ax], "q": [x, y0 + sgn * (w_tyre + 2), z_ax],
                        "r": r_tyre * 0.56, "c": "rim"})
    # แหนบแผ่นวางบนเพลา ปลายแหนบยกขึ้นเข้าหูแหนบที่ยึดใต้คานยาว · โตงเตงเป็นแผ่นกระดกที่ศูนย์ชุดเพลา
    z_s = z_ax + 58.0                                     # กลางแหนบ (บนท่อเพลา)
    z_e = min(z_s + 55.0, z_rail - 70.0)                  # ตาแหนบ
    pts = sorted(hx) if len(hx) == 2 else []
    if eq:
        pts = sorted(pts + [ax])
    if len(pts) >= 2 and len(axles) > len(pts) - 1:      # เพลามากกว่าช่วงแหนบ (เช่น ล้อในไฟล์ 2 เพลา แต่ไม่ได้ติ๊กโตงเตง): หูกลางระหว่างเพลา
        pts = sorted([pts[0]] + [(a + b) / 2 for a, b in zip(axles, axles[1:])] + [pts[-1]])
        eq = False
    eq_half = min(120.0, 0.25 * (pts[2] - pts[0])) if eq else 0.0
    for sgn in (-1, 1):
        y = sgn * ry
        hangers = []
        for x in axles:
            fr = [p for p in pts if p < x - 50.0]
            rr = [p for p in pts if p > x + 50.0]
            a = fr[-1] if fr else x - 380.0
            b = rr[0] if rr else x + 380.0
            if eq and abs(a - ax) < 1:
                a = ax + eq_half
            if eq and abs(b - ax) < 1:
                b = ax - eq_half
            for e0 in (a, b):
                if not (eq and abs(abs(e0 - ax) - eq_half) < 1):
                    hangers.append(e0)
            out.append({"t": "box", "p": [a, y, z_e], "q": [x, y, z_s], "w": 60.0, "h": 30.0, "c": "spring"})
            out.append({"t": "box", "p": [x, y, z_s], "q": [b, y, z_e], "w": 60.0, "h": 30.0, "c": "spring"})
            out.append({"t": "box", "p": [x, y, z_ax - 45.0], "q": [x, y, z_s + 20.0], "w": 76.0, "h": 70.0, "c": "hitch"})
        for xh in sorted(set(round(v, 1) for v in hangers)):  # หูแหนบ: แผ่นคู่จากใต้คานยาวลงถึงตาแหนบ
            out.append({"t": "box", "p": [xh, y, z_rail], "q": [xh, y, z_e - 28.0], "w": 76.0, "h": 70.0, "c": "hanger"})
        if eq:
            out.append({"t": "box", "p": [ax, y, z_rail], "q": [ax, y, z_e + 10.0], "w": 76.0, "h": 80.0, "c": "hanger"})
            out.append({"t": "box", "p": [ax - eq_half - 15.0, y, z_e], "q": [ax + eq_half + 15.0, y, z_e],
                        "w": 64.0, "h": 90.0, "c": "equalizer"})
    c = meta.get("coupling")
    if c is not None:
        zc = z_rail - meta_drawbar_h(s) / 2
        xc = float(tow["coupling_x"])
        out.append({"t": "box", "p": [xc - 170.0, 0.0, zc], "q": [xc + 40.0, 0.0, zc], "w": 90.0, "h": 70.0, "c": "hitch"})
        out.append({"t": "cyl", "p": [xc + 420.0, 0.0, zc - 60.0], "q": [xc + 420.0, 0.0, zc - 560.0], "r": 28.0, "c": "axle"})
    return out


def meta_drawbar_h(s: dict) -> float:
    try:
        return sx.parse(s["tow"]["drawbar"]).h
    except (KeyError, ValueError):
        return 100.0


def _mesh_out(m: Model, meta: dict, res: dict, sf: float, hot_by: dict, nl_by: dict | None = None) -> dict:
    """ข้อมูลวาดภาพ 3 มิติ: จุดต่อ แผ่น คาน และผลต่อกรณีโหลด"""
    X = m.coords
    gl = sorted({sh.group for sh in m.shells})
    bl = sorted({b.group for b in m.beams if not b.rigid})
    beams = [(k, b) for k, b in enumerate(m.beams) if not b.rigid]
    # รูปหน้าตัดจริงของคานแต่ละขนาด ใช้วาดเป็นแท่งเหล็ก 3 มิติ · ปลายที่ไม่มีคานขนาดเดียวกันต่อ = ปลายเปิดให้เห็นรูกลวง
    secs, sec_of, ends = [], {}, {}
    for _, b in beams:
        if id(b.sec) not in sec_of:
            sec_of[id(b.sec)] = len(secs)
            secs.append({"name": b.sec.name, "rects": [[round(float(v), 2) for v in r] for r in sx.draw_rects(b.sec)]})
        for n in (b.n1, b.n2):
            key = (n, sec_of[id(b.sec)], b.group)
            ends[key] = ends.get(key, 0) + 1
    rows = []
    for _, b in beams:
        si = sec_of[id(b.sec)]
        cap = (1 if ends[(b.n1, si, b.group)] == 1 else 0) | (2 if ends[(b.n2, si, b.group)] == 1 else 0)
        rows.append([int(b.n1), int(b.n2), bl.index(b.group), round(b.sec.h, 1), round(b.sec.b, 1),
                     *[round(float(v), 1) for v in b.off], si, *[round(float(v), 3) for v in b.up], cap])
    out = {
        "xyz": np.round(X, 2).ravel().tolist(),
        "quads": [list(map(int, sh.nodes)) + [gl.index(sh.group)] for sh in m.shells],
        "quad_groups": gl,
        "beams": rows,
        "beam_groups": bl,
        "secs": secs,
        "supports": {name: [[int(n), lab] for n, lab in info["labels"].items()]
                     for name, info in meta["sup"].items()},
        "patches": [{"name": nm, "kg": kg, "x0": x0, "x1": x1, "y0": y0, "y1": y1}
                    for nm, kg, x0, x1, y0, y1 in meta["patches"]],
        "decor": _decor(meta),
        "cases": {},
    }
    bxi = meta.get("box")
    if bxi and not bxi["skin"]:                            # แบบเสา + ขอบบน: วาดแผ่นผนังจาง ๆ ให้เห็นตู้ (ไม่อยู่ในการคำนวณ)
        out["box_ghost"] = {"h": float(bxi["h"]), "lines": bxi["lines"]}
    out["decor_cad"] = bool(meta.get("decor_cad"))        # ชุดเพลาวาดตรงล้อในไฟล์แบบ (ไม่ตรง = ภาพจากไฟล์ซ่อนล้อในไฟล์ ใช้ล้อตามฟอร์ม)
    out["sf"] = sf                                         # เทียบเกณฑ์ ÷ sf = เทียบจุดคราก
    kb = np.array([k for k, _ in beams], int)
    allow = {g: next(sh.mat["fy"] for sh in m.shells if sh.group == g) / sf for g in gl}
    env_n, env_b = np.zeros(len(X)), np.zeros(len(kb))
    env_vm, env_bs, env_raw = np.zeros(len(X)), np.zeros(len(kb)), np.zeros(len(X))
    env_hot = None
    zone = meta.get("link_zone")
    zone = np.zeros(len(X), bool) if zone is None else zone
    for lc in m.cases:
        if lc.info.get("hidden"):
            continue
        r = res[lc.name]
        gf = float(lc.info["gf"])
        hot = hot_by[lc.name]
        nl = (nl_by or {}).get(lc.name)
        # แผ่นพื้นยุบมาก: ความเค้นและระยะยุบของพื้นเป็นค่าที่ใช้ตัดสิน (ปรับแรงดึงในแผ่นแล้ว) ให้ตรงกับตารางผล
        gvm = {g: r["group_node_vm"][g] * (nl["vm"] if nl and g == "floor" else 1.0) for g in gl}
        node_vm = np.zeros(len(X))
        for g in gl:
            node_vm = np.maximum(node_vm, gvm[g])
        if not gl:
            node_vm = r["node_vm"]
        # สัดส่วนเทียบเกณฑ์ = ความเค้น ÷ ความเค้นที่ยอมให้ของวัสดุชิ้นนั้น (จุดรองรับไม่นำมาคิด)
        nu = np.zeros(len(X))
        for g in gl:
            nu = np.maximum(nu, gvm[g] / allow[g])
        nu[hot] = 0.0
        bu = r["beam_util"][kb] * sf if len(kb) else np.zeros(0)
        bs = r["beam_stress"][kb] if len(kb) else np.zeros(0)
        if not lc.info.get("advisory"):                    # ภาพรวม: ค่าสูงสุดรายจุด/รายชิ้นจากทุกกรณีที่ใช้ตัดสิน
            env_n, env_b = np.maximum(env_n, nu), np.maximum(env_b, bu)
            env_vm = np.maximum(env_vm, np.where(hot, 0.0, node_vm))
            env_raw = np.maximum(env_raw, node_vm)
            env_bs = np.maximum(env_bs, bs)
            env_hot = hot.copy() if env_hot is None else (env_hot & hot)
        uu = r["u"][:, :3] / gf
        if nl:
            uu = uu.copy()
            uu[:, 2] += nl["dz"]
        out["cases"][lc.name] = {
            # ระยะเคลื่อนตัวที่น้ำหนักใช้งาน (หารตัวคูณแรงกระแทกแล้ว) ให้ตรงกับตารางผล · ความเค้นยังคูณตัวคูณ (gf)
            "u": np.round(uu, 4).ravel().tolist(),
            "gf": gf,
            "vm": np.round(node_vm, 2).tolist(),
            "beam_stress": np.round(bs, 2).tolist(),
            "nu": np.round(nu, 3).tolist(), "bu": np.round(bu, 3).tolist(),
            "hot": np.flatnonzero(hot & (node_vm > 0)).tolist(),   # จุดรองรับ/รอบจุดต่อคาน ที่ไม่นำมาตัดสิน
            "link": np.flatnonzero(hot & zone & (node_vm > 0)).tolist(),   # ในนั้น: รอบจุดต่อคาน (ยอดขึ้นกับ Mesh)
        }
    if env_hot is None:
        env_hot = np.zeros(len(X), bool)
    env_vm = np.where(env_hot, env_raw, env_vm)
    out["env"] = {"nu": np.round(env_n, 3).tolist(), "bu": np.round(env_b, 3).tolist(),
                  "vm": np.round(env_vm, 2).tolist(), "beam_stress": np.round(env_bs, 2).tolist(),
                  "hot": np.flatnonzero(env_hot & (env_raw > 0)).tolist(),
                  "link": np.flatnonzero(env_hot & zone & (env_raw > 0)).tolist()}
    return out
