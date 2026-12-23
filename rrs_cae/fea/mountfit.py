"""รุ่น 2.68: แนะนำตำแหน่งจุดติดตั้งชุดยกของกระบะดั้มพ์

โจทย์: ผู้ใช้บอกกระบะ (ความยาว น้ำหนักบรรทุก) กระบอก (หดสุด/ยืดสุด ลูกสูบ ความดัน) และมุมยกที่ต้องการ
โปรแกรมไล่หาตำแหน่ง สลักหูยกของกระบะ · จุดหมุนบนเฟรมล่าง (โคนกระบอก) · บานพับท้าย ที่
  (ก) กระบอกใส่ได้ตอนกระบะวางราบ  (ข) กระบอกยืดถึงมุมยกที่ต้องการก่อนชุดแขนถึงขีด
  (ค) แรงกระบอกตลอดช่วงยกไม่เกินแรงที่กระบอกดันได้  (ง) สลักทุกจุดอยู่ในขอบเขตที่ผู้ใช้บอกว่าติดตั้งได้
แล้วจัดอันดับตามสิ่งที่ผู้ใช้เน้น: แรงกระบอกต่ำสุด · มุมยกสูงสุด · ใช้ระยะชักให้คุ้ม

ใช้ได้ทั้งชุดยกแบบกรรไกร (ต้องรู้ขนาดประจำตัวของชุดยก: จากคลัง หรือจากสลักที่กรอกครบ) และกระบอกดันตรง
คิดในระนาบด้านข้างด้วยสมดุลสถิต — ไม่ได้ตรวจการชนกับคานขวาง/แชสซี ที่ยึดบนเฟรมล่าง และกำลังของชิ้นส่วนที่ตำแหน่งใหม่
เป็นข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน: ต้องเติมตำแหน่งลงฟอร์มแล้ววิเคราะห์ใหม่ทุกครั้ง
"""
from __future__ import annotations

import copy
import math
import time

GOALS = {"force": "แรงกระบอกต่ำสุด", "tilt": "มุมยกสูงสุด", "stroke": "ใช้ระยะชักให้คุ้ม"}
POINTS = {"lug": "สลักหูยกของกระบะ", "base": "จุดหมุนบนเฟรมล่าง", "hinge": "บานพับท้าย"}
ROUND = 5.0             # มม.: ตำแหน่งที่แนะนำปัดเป็นขั้นเท่านี้ (งานติดตั้งจริงวัดได้ละเอียดราวนี้)
GAP = 150.0             # มม.: สลักตัวท้ายสุดของชุดยกต้องอยู่หน้าบานพับอย่างน้อยเท่านี้ (เท่ากับตัวช่วยมุมยกของรุ่น 2.58)
MARGIN_DEG = 5.0        # องศา: มุมยกสุดต้องห่างขีดของชุดแขนอย่างน้อยเท่านี้ (เท่ากับเกณฑ์ "ใกล้ขีด" ของการวิเคราะห์ระยะชัก)
TILT_TOL = 0.3          # องศา: มุมยกสุดต่ำกว่ามุมที่ต้องการไม่เกินเท่านี้ ถือว่าถึง
BUDGET = 5000           # จำนวนตำแหน่งที่ไล่ในรอบหยาบ (จำกัดเวลาคำนวณ)
COARSE = 2.5            # องศา: ขั้นมุมของรอบหยาบ
FINE = 0.5              # องศา: ขั้นมุมของรอบละเอียด
OVER_DEG = 10.0         # องศา (เกณฑ์ของโปรแกรมเอง): กระบอกสุดระยะชักเลยมุมที่ต้องการได้ไม่เกินเท่านี้ — เกินนี้ต้องพึ่งตัวหยุดมุมยกทุกครั้งที่เท
TILT_CAP = 60.0         # องศา (เกณฑ์ของโปรแกรมเอง): เน้น "มุมยกสูงสุด" โปรแกรมไม่แนะนำตำแหน่งที่ยกเกินเท่านี้
CG_MARGIN = 5.0         # องศา: มุมยกสุดต้องต่ำกว่ามุมที่จุดศูนย์ถ่วงรวมอยู่เหนือบานพับอย่างน้อยเท่านี้ (เลยจุดนั้นกระบะหงายต่อเอง)
NEAR_LEN = 0.10         # เท่าเกณฑ์ของการวิเคราะห์หลัก: กระบอกสุดระยะชักในช่วง 10 % สุดท้ายของระยะยืดที่ชุดแขนรับได้ = ใกล้ขีด
CLEAR = 40.0            # มม. (เกณฑ์ของโปรแกรมเอง): ศูนย์สลักต้องห่างขอบเขตติดตั้งและท้องพื้นอย่างน้อยเท่านี้ (ที่ให้หูและแผ่นยึด)
DEEP_ADD = 100.0        # มม.: ไม่ได้กรอกความสูงที่มีให้ใต้ท้องพื้น = จุดที่ลึกสุดของแบบปัจจุบัน + เท่านี้
BAD = 100.0             # ค่าปรับของตำแหน่งที่ประกอบไม่ได้/ใส่กระบอกไม่ได้ — ต้องแย่กว่าตำแหน่งที่ประกอบได้เสมอ
TOP = 85.0              # องศา: ไล่มุมยกไม่เกินเท่านี้
N_OUT = 3               # จำนวนตำแหน่งที่แนะนำ
N_SEED = 10             # จำนวนตำแหน่งของรอบหยาบที่นำไปขัดเกลา
TIME_LIMIT = 20.0       # วินาที: เกินนี้หยุดขัดเกลาแล้วใช้ผลที่ดีที่สุดที่มี

_OPT_NUM = (("want", "มุมยกที่ต้องการ", 5.0, 80.0), ("x_lo", "ขอบเขตติดตั้ง: ระยะจากหน้า ต่ำสุด", 0.0, 20000.0),
            ("x_hi", "ขอบเขตติดตั้ง: ระยะจากหน้า สูงสุด", 0.0, 20000.0), ("d_max", "ความสูงที่มีให้ใต้ท้องพื้น", 20.0, 2000.0),
            ("top_d", "สลักหูยก ต่ำกว่าท้องพื้น", 0.0, 2000.0), ("hinge_d", "สลักบานพับ ต่ำกว่าท้องพื้น", 0.0, 2000.0),
            ("base_d_lo", "จุดหมุนบนเฟรมล่าง ต่ำกว่าท้องพื้น ต่ำสุด", 0.0, 2000.0),
            ("base_d_hi", "จุดหมุนบนเฟรมล่าง ต่ำกว่าท้องพื้น สูงสุด", 0.0, 2000.0),
            ("hinge_lo", "บานพับท้าย: ระยะจากหน้า ต่ำสุด", 0.0, 20000.0), ("hinge_hi", "บานพับท้าย: ระยะจากหน้า สูงสุด", 0.0, 20000.0))


def clean_opts(o) -> dict:
    """ตรวจตัวเลือกของผู้ใช้ — ผิด = ValueError ภาษาไทย · ช่องว่าง = ไม่มีคีย์นั้น (ใช้ค่าจากแบบ)"""
    o = o if isinstance(o, dict) else {}
    out = {"goal": o.get("goal") or "force"}
    if out["goal"] not in GOALS:
        raise ValueError("แนะนำตำแหน่งติดตั้ง: สิ่งที่เน้น ต้องเป็น " + " · ".join(GOALS.values()))
    for k, t, lo, hi in _OPT_NUM:
        v = o.get(k)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"แนะนำตำแหน่งติดตั้ง: {t} ต้องเป็นตัวเลข (กรอกไว้ '{o.get(k)}')") from None
        if not (math.isfinite(v) and lo <= v <= hi):
            raise ValueError(f"แนะนำตำแหน่งติดตั้ง: {t} = {v:g} อยู่นอกช่วงที่ใช้ได้ ({lo:g}–{hi:g})")
        out[k] = v
    for a, b, t in (("x_lo", "x_hi", "ขอบเขตติดตั้ง (ระยะจากหน้า)"), ("base_d_lo", "base_d_hi", "ระดับจุดหมุนบนเฟรมล่าง"),
                    ("hinge_lo", "hinge_hi", "ช่วงของบานพับท้าย")):
        if a in out and b in out and out[a] > out[b]:
            raise ValueError(f"แนะนำตำแหน่งติดตั้ง: {t} — ค่าต่ำสุด ({out[a]:g}) มากกว่าค่าสูงสุด ({out[b]:g})")
    fx = o.get("fix") if isinstance(o.get("fix"), dict) else {}
    out["fix"] = {k: bool(fx.get(k, k == "hinge")) for k in POINTS}      # ค่าตั้งต้น: บานพับท้ายตายตัว หูยกและจุดหมุนล่างขยับได้
    return out


# ---------------------------------------------------------------- กลไกในระนาบด้านข้าง (x = จากหน้า · z = ขึ้นบนเป็นบวก)
def _sweep(kit, C0, D, H, top: float, step: float, mass=None):
    """ไล่มุมยก 0..top: คืน (degs, lens, thrust, lim_by, pins0) · thrust = แรงกระบอกต่อมุม (กก.) ถ้าให้ mass=(m0, mb)
    kit = None คือกระบอกดันตรง (โคนที่ D ปลายก้านที่สลักหูยก C) · ไม่ใช่ None คือชุดยกแบบกรรไกร
    ตำแหน่งที่ประกอบไม่ได้หรือกระบอกดันแล้วกระบะไม่ยกขึ้นตอนเริ่มยก = คืน None"""
    hyp = math.hypot
    if C0[0] >= H[0]:
        return None
    if kit:
        low, ac, ab, bc, sa, sb = kit["low"], kit["ac"], kit["ab"], kit["bc"], kit["sa"], kit["sb"]
        dx, dz = C0[0] - D[0], C0[1] - D[1]
        d = hyp(dx, dz)
        if d > low + ac - 1e-6 or d < abs(low - ac) + 1e-6:
            return None
        a = (low * low - ac * ac + d * d) / (2 * d)
        h = math.sqrt(max(low * low - a * a, 0.0))
        A0 = (D[0] + a * dx / d - sa * h * dz / d, D[1] + a * dz / d + sa * h * dx / d)
        ex, ez = (C0[0] - A0[0]) / ac, (C0[1] - A0[1]) / ac
        a2 = (ab * ab - bc * bc + ac * ac) / (2 * ac)
        h2 = math.sqrt(max(ab * ab - a2 * a2, 0.0))
        B0 = (A0[0] + a2 * ex - sb * h2 * ez, A0[1] + a2 * ez + sb * h2 * ex)
        if hyp(B0[0] - D[0], B0[1] - D[1]) < 20.0:
            return None
        ang0 = math.atan2(A0[1] - C0[1], A0[0] - C0[0])
        bx, bz = B0[0] - C0[0], B0[1] - C0[1]
    else:
        A0 = B0 = None
        if hyp(C0[0] - D[0], C0[1] - D[1]) < 20.0:
            return None
    rx, rz = C0[0] - H[0], C0[1] - H[1]
    degs, lens, thr, by, prev = [], [], [], None, A0
    n = int(round(top / step))
    for i in range(n + 1):
        deg = i * step
        th = -math.radians(deg)                              # หูยกอยู่หน้าบานพับ: หน้ากระบะยกขึ้น = หมุนทิศนี้
        cs, sn = math.cos(th), math.sin(th)
        C = (H[0] + cs * rx - sn * rz, H[1] + sn * rx + cs * rz)
        if kit:
            dx, dz = C[0] - D[0], C[1] - D[1]
            d = hyp(dx, dz)
            if d < 1e-6:
                by = "straight"
                break
            a = (low * low - ac * ac + d * d) / (2 * d)
            hh = low * low - a * a
            if hh < 0:
                by = "straight"
                break
            h = math.sqrt(hh)
            px, pz = D[0] + a * dx / d, D[1] + a * dz / d
            c1, c2 = (px - h * dz / d, pz + h * dx / d), (px + h * dz / d, pz - h * dx / d)
            A = c1 if hyp(c1[0] - prev[0], c1[1] - prev[1]) <= hyp(c2[0] - prev[0], c2[1] - prev[1]) else c2
            r = math.atan2(A[1] - C[1], A[0] - C[0]) - ang0
            cr_, sr_ = math.cos(r), math.sin(r)
            B = (C[0] + cr_ * bx - sr_ * bz, C[1] + sr_ * bx + cr_ * bz)
            prev = A
        else:
            A, B = None, C
        ln = hyp(B[0] - D[0], B[1] - D[1])
        if lens and ln < lens[-1] - 1e-9:
            by = "dead"
            break
        P = None
        if mass:
            ubx, ubz = (B[0] - D[0]) / ln, (B[1] - D[1]) / ln
            if kit:
                la = hyp(A[0] - D[0], A[1] - D[1])
                uax, uaz = (A[0] - D[0]) / la, (A[1] - D[1]) / la
                den = (C[0] - A[0]) * uaz - (C[1] - A[1]) * uax
                if abs(den) < 1e-6:
                    by = "straight"
                    break
                k = ((B[0] - C[0]) * ubz - (B[1] - C[1]) * ubx) / den
                fx, fz = k * uax + ubx, k * uaz + ubz
            else:
                fx, fz = ubx, ubz
            tau = (C[0] - H[0]) * fz - (C[1] - H[1]) * fx
            if abs(tau) < 1e-6:
                by = "dead"
                break
            t = math.radians(deg)
            mom = mass[0] * math.cos(t) - mass[1] * math.sin(t)
            P = -mom / tau
            if i == 0 and P <= 0:
                return None                                  # กระบอกดันแล้วกระบะไม่ยกขึ้นตอนเริ่มยก
        degs.append(deg)
        lens.append(ln)
        thr.append(P)
    if not degs:
        return None
    return degs, lens, thr, by, (A0, B0)


def _interp(xs, ys, x):
    """ค่า y ที่ x (เส้นตรงระหว่างจุด · xs เรียงขึ้น) — นอกช่วง = None"""
    if x < xs[0] - 1e-9 or x > xs[-1] + 1e-9:
        return None
    for j in range(1, len(xs)):
        if xs[j] >= x:
            return ys[j - 1] + (ys[j] - ys[j - 1]) * (x - xs[j - 1]) / max(xs[j] - xs[j - 1], 1e-12)
    return ys[-1]


def evaluate(ctx: dict, v: dict, step: float) -> dict:
    """ประเมินตำแหน่งหนึ่งชุด v = {cx, bx, bd, hx} — คืน dict มี fail = รายการข้อที่ไม่ผ่าน (ว่าง = ใช้ได้) และตัวเลขของตำแหน่งนั้น"""
    cyl, want, goal = ctx["cyl"], ctx["want"], ctx["goal"]
    C, D, H = (v["cx"], -ctx["top_d"]), (v["bx"], -v["bd"]), (v["hx"], -ctx["hinge_d"])
    m = ctx["mass"]
    mass = None
    if m:
        mass = (m["f"] * sum(q["kg"] * (v["hx"] - q["x"]) for q in m["items"]),
                m["f"] * sum(q["kg"] * (q["h"] + ctx["hinge_d"]) for q in m["items"]))
        if mass[0] <= 0:
            return {"fail": ["geom"], "viol": 100.0}
    # รุ่น 2.70: ไล่ถึง TOP เสมอ เพื่อรู้มุมที่กระบอกสุดระยะชักจริง — เดิมหยุดที่มุมที่ต้องการ + 10° แล้วรายงานมุมนั้นเป็นมุมยกสุด
    sw = _sweep(ctx["kit"], C, D, H, TOP, step, mass)
    if not sw:
        return {"fail": ["geom"], "viol": 100.0}
    degs, lens, thr, by, (A0, B0) = sw
    fail, viol = [], 0.0
    pins = [("lug", C), ("base", D)] + ([("knee", A0), ("rod", B0)] if ctx["kit"] else [])
    cx_, cd_ = ctx.get("clear_x", 0.0), ctx.get("clear_d", 0.0)          # ระยะเผื่อจากขอบเขตและจากท้องพื้น (2.70)
    over = sum(max(ctx["x_lo"] + cx_ - p[0], 0.0) + max(p[0] - (ctx["x_hi"] - cx_), 0.0) + max(-p[1] - ctx["d_max"], 0.0)
               + max(p[1] + (cd_ if nm_ != "lug" else 0.0), 0.0) for nm_, p in pins)
    if over > 1.0:                                           # ยอม 1 มม. (ตำแหน่งสลักของชุดยกคำนวณย้อนจากขนาดประจำตัว มีเศษทศนิยม)
        fail.append("room")
        viol += 0.2 + over / 100.0
    if mass and ctx.get("rate") and v["hx"] - v["cx"] > 1.0 and mass[0] / (v["hx"] - v["cx"]) > ctx["rate"] * (1 + 1e-9):
        fail.append("rate")                                  # แรงยกแนวดิ่งที่จุดยกตอนเริ่มยก เกินค่าที่ชุดยกรับได้ (แถวเกณฑ์ของการวิเคราะห์หลัก)
        viol += 0.2 + 5.0 * (mass[0] / (v["hx"] - v["cx"]) / ctx["rate"] - 1.0)
    og = max(p[0] for _n, p in pins) - (v["hx"] - GAP)
    if og > 1e-6:
        fail.append("gap")
        viol += 0.2 + og / 100.0
    flat = lens[0]
    if cyl["min"] > flat + 0.5:
        fail.append("fit")
        viol += BAD + (cyl["min"] - flat) / 50.0             # ใส่กระบอกไม่ได้: แย่กว่าทุกตำแหน่งที่ประกอบได้ (2.70)
    if cyl["max"] < flat - 0.5:
        fail.append("short")
        viol += BAD + (flat - cyl["max"]) / 50.0
    lim_deg = degs[-1] if by else None
    tilt = None                                              # มุมที่กระบอกสุดระยะชัก
    if cyl["max"] <= lens[-1] + 1e-9 and cyl["max"] >= flat:
        for j in range(1, len(lens)):
            if lens[j] >= cyl["max"]:
                tilt = degs[j - 1] + (degs[j] - degs[j - 1]) * (cyl["max"] - lens[j - 1]) / max(lens[j] - lens[j - 1], 1e-12)
                break
        if tilt is None:
            tilt = 0.0
    tilt_by = "stroke"
    if tilt is None and "short" not in fail:
        if by:
            tilt, tilt_by = lim_deg, "linkage"              # ชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก
            fail.append("linkage")
            viol += 1.0 + (cyl["max"] - lens[-1]) / 50.0
        else:
            tilt, tilt_by = degs[-1], "beyond"              # กระบอกยาวกว่าที่ชุดยกใช้ถึง 85° และชุดแขนไม่ถึงขีด: ไม่มีอะไรหยุดกระบะ
    end = None
    over_deg = math.degrees(math.atan2(mass[0], mass[1])) if mass and mass[1] > 0 else None    # จุดศูนย์ถ่วงรวมอยู่เหนือบานพับ
    if tilt is not None:
        le_want = _interp(degs, lens, want) if goal != "tilt" else None
        if goal != "tilt" and (tilt < want - TILT_TOL or (tilt < want and le_want is not None and cyl["max"] < le_want - 0.5)):
            fail.append("reach")                             # เกณฑ์เดียวกับการวิเคราะห์หลัก: ยืดสุดสั้นกว่าที่ต้องใช้เกิน 0.5 มม. = ไม่ถึง
            viol += 0.2 + max(want - tilt, 0.0) / 5.0
        end = tilt if goal == "tilt" else min(want, tilt)
        # รุ่น 2.70: มุมที่กระบอกสุดระยะชักต้องไม่เลยมุมที่ต้องการมากเกินไป และต้องต่ำกว่ามุมที่จุดศูนย์ถ่วงรวมอยู่เหนือบานพับ
        cap_deg = TILT_CAP if goal == "tilt" else want + OVER_DEG
        if over_deg is not None:
            cap_deg = min(cap_deg, over_deg - CG_MARGIN)
        if tilt_by == "beyond" or (tilt_by == "stroke" and tilt > cap_deg + 1e-9):
            fail.append("over")
            viol += 0.2 + max(tilt - cap_deg, 0.0) / 5.0
        if tilt_by != "linkage" and lim_deg is not None:
            room_deg = lim_deg - (tilt if (tilt_by == "stroke" and (goal == "tilt" or tilt < want)) else max(want, tilt if tilt_by == "stroke" else want))
            # เกณฑ์เตือนของการวิเคราะห์หลัก (10 % สุดท้ายของระยะยืด): ไม่ตัดตำแหน่งทิ้ง แต่ติดคำเตือนและจัดไว้หลังตำแหน่งที่ไม่ติด
            near_len = tilt_by == "stroke" and lens[-1] - cyl["max"] < NEAR_LEN * (lens[-1] - flat)
            if room_deg < MARGIN_DEG:
                fail.append("near")
                viol += 0.2 + max(MARGIN_DEG - room_deg, 0.0) / 5.0
    out = {"fail": fail, "viol": viol, "flat": flat, "spare": flat - cyl["min"], "tilt": tilt, "tilt_by": tilt_by, "lim_deg": lim_deg, "lim_by": by,
           "over_deg": over_deg, "near_len": bool(tilt is not None and tilt_by == "stroke" and lim_deg is not None
                                                   and lens[-1] - cyl["max"] < NEAR_LEN * (lens[-1] - flat)),
           "end": end, "peak": None, "peak_deg": None, "start": thr[0], "len_end": None, "used": None, "A0": A0, "B0": B0}
    if end is not None:
        le = _interp(degs, lens, end)
        out["len_end"] = le
        if le is not None:
            out["used"] = (le - min(cyl["min"], flat)) / max(cyl["max"] - cyl["min"], 1e-9)   # นับจากหดสุด เหมือนหน้าผลวิเคราะห์ (2.70)
        if mass:
            pk, pd = None, None
            for d_, p_ in zip(degs, thr):
                if d_ > end + step - 1e-9:
                    break
                if p_ is not None and (pk is None or p_ > pk):
                    pk, pd = p_, d_
            out["peak"], out["peak_deg"] = pk, pd
            if ctx["cap"] and pk is not None and pk > ctx["cap"] * (1 + 1e-9):
                fail.append("cap")
                out["viol"] = viol = viol + 0.2 + 5.0 * (pk / ctx["cap"] - 1.0)
    return out


def _score(ctx: dict, e: dict) -> float:
    """ยิ่งน้อยยิ่งดี (เฉพาะตำแหน่งที่ fail ว่าง)"""
    g = ctx["goal"]
    w = 1e7 if e.get("near_len") else 0.0                    # ตำแหน่งที่หน้าผลวิเคราะห์จะเตือน "ใกล้ขีดของชุดแขน" อยู่หลังตำแหน่งที่ไม่เตือนเสมอ
    if g == "tilt":
        return w - (e["tilt"] or 0.0) + 1e-6 * (e["peak"] or 0.0)
    if g == "stroke":
        return w - (e["used"] or 0.0) + 1e-7 * (e["peak"] or 0.0)
    return w + (e["peak"] if e["peak"] is not None else -(e["used"] or 0.0)) + 0.01 * max((e["tilt"] or 0) - ctx["want"], 0.0)


_FAIL_TXT = {
    "geom": "ประกอบชุดยกที่ตำแหน่งนี้ไม่ได้ หรือกระบอกดันแล้วกระบะไม่ยกขึ้น",
    "room": "มีสลักอยู่นอกขอบเขตที่ติดตั้งได้ หรือชิดขอบ/ชิดท้องพื้นเกินไป (ระยะจากหน้า หรือความสูงใต้ท้องพื้น)",
    "gap": f"ชุดยกชิดบานพับเกินไป (สลักตัวท้ายสุดต้องอยู่หน้าบานพับอย่างน้อย {GAP:g} มม.)",
    "fit": "กระบอกหดสุดยาวกว่าระยะสลักตอนกระบะวางราบ (กระบอกจะค้ำ กระบะวางไม่ลง)",
    "short": "กระบอกยืดสุดยังสั้นกว่าระยะสลักตอนกระบะวางราบ (ใส่ไม่ถึง)",
    "reach": "กระบอกสุดระยะชักก่อนถึงมุมยกที่ต้องการ",
    "linkage": "ชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก",
    "near": f"มุมยกสุดอยู่ใกล้ขีดของชุดแขน (ห่างไม่ถึง {MARGIN_DEG:g}°)",
    "cap": "แรงกระบอกที่ต้องใช้เกินแรงที่กระบอกดันได้",
    "rate": "แรงยกแนวดิ่งที่จุดยกตอนเริ่มยก เกินแรงยกที่ชุดยกรับได้ที่กรอกไว้ (ช่องแรงยกของชุดยก)",
    "over": f"กระบอกยกเลยมุมที่ต้องการเกิน {OVER_DEG:g}° หรือเข้าใกล้มุมที่จุดศูนย์ถ่วงอยู่เหนือบานพับ (ต้องพึ่งตัวหยุดมุมยกทุกครั้ง)",
}


def _ranges(ctx: dict, o: dict, now: dict) -> dict:
    """ช่วงของตัวแปรแต่ละตัว (lo, hi) — ตัวที่ตายตัว lo = hi"""
    fx = o["fix"]
    rg = {}
    hx = now["hx"]
    if fx["hinge"]:
        rg["hx"] = (hx, hx)
    else:
        rg["hx"] = (o.get("hinge_lo", max(hx - 300.0, ctx["x_lo"] + GAP + 100.0)), o.get("hinge_hi", min(hx + 300.0, ctx["L"])))
    h_top = rg["hx"][1]
    for k, pt in (("cx", "lug"), ("bx", "base")):
        if fx[pt]:
            rg[k] = (now[k], now[k])
        else:
            rg[k] = (ctx["x_lo"], min(ctx["x_hi"], h_top - GAP))
    rg["bd"] = (o.get("base_d_lo", now["bd"]), o.get("base_d_hi", now["bd"])) if not fx["base"] else (now["bd"], now["bd"])
    for k, (a, b) in rg.items():
        if a is None or b is None:
            raise ValueError("แนะนำตำแหน่งติดตั้ง: ข้อมูลไม่พอ — " + {"cx": "ยังไม่ได้กรอกตำแหน่งหัวกระบอก (หูยก)", "bx": "ยังไม่ได้กรอกตำแหน่งจุดหมุนบนเฟรมล่าง "
                             "ให้ปล่อยจุดนี้ขยับได้", "bd": "ยังไม่รู้ระดับของจุดหมุนบนเฟรมล่าง กรอกช่วงระดับที่ติดตั้งได้ (ต่ำกว่าท้องพื้น)",
                             "hx": "ยังไม่ได้กรอกตำแหน่งบานพับท้าย"}[k])
        if b < a:
            raise ValueError("แนะนำตำแหน่งติดตั้ง: ขอบเขตที่กรอกไม่เหลือที่ให้ติดตั้ง — ตรวจช่วงระยะจากหน้า ตำแหน่งบานพับ และระยะห่างจากบานพับ")
    return rg


def _grid(rg: dict) -> tuple[dict, int]:
    """ค่าที่ไล่ของตัวแปรแต่ละตัวในรอบหยาบ ให้จำนวนรวมไม่เกิน BUDGET"""
    base = {"cx": 20.0, "bx": 20.0, "bd": 10.0, "hx": 25.0}
    k = 1.0
    while True:
        ax = {}
        n = 1
        for key, (a, b) in rg.items():
            st = base[key] * k
            m = max(1, int(math.ceil((b - a) / st))) if b > a else 0
            ax[key] = [a + (b - a) * i / m for i in range(m + 1)] if m else [a]
            n *= len(ax[key])
        if n <= BUDGET or k > 64:
            return ax, n
        k *= 1.25


def _context(s: dict, res: dict, o: dict) -> tuple[dict, dict]:
    """รวบรวมสิ่งที่ต้องใช้จากแบบและผลวิเคราะห์ — คืน (ctx, now) · now = ตำแหน่งปัจจุบันของแบบ (ค่าที่ไม่มี = None)"""
    from . import body as B
    lift = s.get("lift") if isinstance(s.get("lift"), dict) else None
    if s.get("kind") != "dump" or not lift:
        raise ValueError("แนะนำตำแหน่งติดตั้ง: ใช้ได้กับงานกระบะดั้มพ์เท่านั้น")
    num = lambda d, k: float(d[k]) if isinstance(d, dict) and d.get(k) not in (None, "") else None
    mc = lift.get("mech") if isinstance(lift.get("mech"), dict) else {}
    typ = lift.get("type") or "cyl"
    kit = None
    if typ == "scissor":
        if lift.get("kit") not in (None, "", {}):
            kit = B.hoist_kit_clean(lift["kit"])
        else:
            try:
                kit = B.hoist_kit_of(lift)
            except (TypeError, ValueError):
                kit = None
        if not kit:
            raise ValueError("แนะนำตำแหน่งติดตั้ง: ยังไม่รู้ขนาดของชุดยกแบบกรรไกร (ความยาวแขนล่างและระยะสลักบนแผ่นแขนบน) — "
                             "เลือกชุดยกจากคลัง หรือกรอกตำแหน่งสลักของชุดยกให้ครบหนึ่งครั้งก่อน โปรแกรมจึงจะย้ายชุดยกชุดนั้นไปหาตำแหน่งใหม่ได้")
    cmin, cmax = num(lift, "cyl_min"), num(lift, "cyl_max")
    if cmin is None or cmax is None:
        raise ValueError("แนะนำตำแหน่งติดตั้ง: ยังไม่ได้กรอกความยาวกระบอกหดสุดและยืดสุด (สลักถึงสลัก) — เลือกกระบอกจากคลัง "
                         "หรือกรอกในหัวข้อ \"กระบอกไฮดรอลิกของคันนี้\"")
    want = o.get("want", num(lift, "tilt_want"))
    if want is None and o["goal"] != "tilt":
        raise ValueError("แนะนำตำแหน่งติดตั้ง: ยังไม่ได้บอกมุมยกที่ต้องการ")
    L = float(s["L"])
    top_d = o.get("top_d", num(mc, "top_d"))
    hinge_d = o.get("hinge_d", num(mc, "hinge_d"))
    if top_d is None or hinge_d is None:
        raise ValueError("แนะนำตำแหน่งติดตั้ง: ยังไม่รู้ระดับของสลักหูยกและสลักบานพับ (ต่ำกว่าท้องพื้นกี่ มม.) — กรอกสองช่องนี้ก่อน")
    now = {"cx": num(lift, "cyl_x"), "hx": num(lift, "hinge_x"), "bx": num(mc, "base_x"), "bd": num(mc, "base_d")}
    if typ != "scissor" and now["bx"] is None and now["cx"] is not None:       # กระบอกดันตรง: โคนกระบอกจากมุมกระบอกและความยาวหดสุด
        ang = math.radians(float(lift.get("cyl_angle") or 50.0))
        now["bx"], now["bd"] = now["cx"] - cmin * math.cos(ang), top_d + cmin * math.sin(ang)
        now["guess"] = True
    lt = res.get("lift_through") if isinstance(res, dict) else None
    mass = None
    if lt and lt.get("load") and lt.get("body"):
        mass = {"f": float(lt.get("factor") or 1.0), "case": lt.get("case", ""),
                "items": [{"kg": float(q["kg"]), "x": float(q["x"]), "h": float(q["cg_h"])} for q in (lt["body"], lt["load"]) if q["kg"] > 0]}
    d_all = [v for v in (top_d, hinge_d, now["bd"], num(mc, "knee_d"), num(mc, "rod_d"), o.get("base_d_hi")) if v is not None]
    # รุ่น 2.70: แรงที่กระบอกดันได้ = ค่าที่การวิเคราะห์หลักใช้ตัดสิน — กรอกทั้ง "แรงยกที่กระบอกรับได้" และลูกสูบ×ความดัน ใช้ค่าน้อย
    # กระบอกดันตรง: ช่อง "แรงยกของกระบอก" คือแรงที่กระบอกดันได้ (กรอกไว้ใช้ค่านั้น ไม่กรอกใช้ลูกสูบ × ความดัน — เหมือนแถวเกณฑ์ของการวิเคราะห์หลัก)
    # ชุดยกแบบกรรไกร: ช่องเดียวกันคือแรงยกแนวดิ่งที่จุดยกที่ชุดยกรับได้ — ตรวจแยกเป็นข้อ "rate"
    cck = num(lift, "cyl_cap_kg")
    if typ != "scissor" and cck:
        cap, cap_src = cck, "ช่องแรงยกของกระบอกที่กรอก"
    else:
        cap, cap_src = B.hoist_cap(lift), "ลูกสูบ × ความดัน"
    rate = cck if typ == "scissor" and cck else None
    # ระยะเผื่อของศูนย์สลัก: 40 มม. หรือเท่าที่แบบปัจจุบันมีอยู่ถ้าน้อยกว่า (ตำแหน่งปัจจุบันต้องไม่ถูกตัดเพราะเกณฑ์นี้)
    d_pins = [v for v in (now["bd"], num(mc, "knee_d"), num(mc, "rod_d")) if v is not None and v > 0]
    x_lo_, x_hi_ = o.get("x_lo", 0.0), o.get("x_hi", L)
    x_pins = [v for v in (now["cx"], now["bx"], num(mc, "knee_x"), num(mc, "rod_x")) if v is not None]
    clear_d = max(0.0, min([CLEAR] + d_pins))
    clear_x = max(0.0, min([CLEAR] + [v - x_lo_ for v in x_pins] + [x_hi_ - v for v in x_pins]))
    ctx = {"type": typ, "kit": kit, "cyl": {"min": cmin, "max": cmax, "name": str(lift.get("cyl_name") or "")}, "cap": cap, "cap_src": cap_src, "rate": rate,
           "clear_x": clear_x, "clear_d": clear_d,
           "want": want if want is not None else 0.0, "goal": o["goal"], "top_d": top_d, "hinge_d": hinge_d, "L": L, "mass": mass,
           "x_lo": o.get("x_lo", 0.0), "x_hi": o.get("x_hi", L),
           "d_max": o.get("d_max", max(d_all + [0.0]) + DEEP_ADD),
           "d_max_given": "d_max" in o}
    return ctx, now


def _detail(s: dict, ctx: dict, v: dict) -> dict:
    """ตัวเลขของตำแหน่งที่แนะนำ (รอบละเอียด) + ค่าที่จะเติมลงฟอร์ม + จุดสำหรับภาพด้านข้าง"""
    e = evaluate(ctx, v, FINE)
    C, D, H = (v["cx"], -ctx["top_d"]), (v["bx"], -v["bd"]), (v["hx"], -ctx["hinge_d"])
    pos = {"cyl_x": v["cx"], "top_d": ctx["top_d"], "base_x": v["bx"], "base_d": v["bd"], "hinge_x": v["hx"], "hinge_d": ctx["hinge_d"]}
    act = {"lift.cyl_x": v["cx"], "lift.hinge_x": v["hx"]}
    sk = {"C": C, "D": D, "H": H}
    if ctx["kit"] and e.get("A0"):
        A0, B0 = e["A0"], e["B0"]
        pos.update({"knee_x": round(A0[0], 1), "knee_d": round(-A0[1], 1), "rod_x": round(B0[0], 1), "rod_d": round(-B0[1], 1)})
        act.update({"lift.mech.top_d": ctx["top_d"], "lift.mech.hinge_d": ctx["hinge_d"], "lift.mech.base_x": v["bx"], "lift.mech.base_d": v["bd"],
                    "lift.mech.knee_x": pos["knee_x"], "lift.mech.knee_d": pos["knee_d"], "lift.mech.rod_x": pos["rod_x"], "lift.mech.rod_d": pos["rod_d"]})
        sk.update({"A": A0, "B": B0})
    else:
        ang = math.degrees(math.atan2(C[1] - D[1], abs(C[0] - D[0])))
        pos["cyl_angle"] = round(ang, 1)                     # มุมกับแนวนอน (ไม่บอกว่าเอนไปทางไหน — ดู base_x เทียบ cyl_x)
        pos["base_side"] = "rear" if D[0] > C[0] else "front"
        if 5.0 <= ang <= 85.0:
            act["lift.cyl_angle"] = pos["cyl_angle"]
    if ctx["goal"] != "tilt" and ctx["want"]:
        act["lift.tilt_want"] = ctx["want"]
    sp = e.get("spare")
    if sp is not None and -0.5 <= sp < 0:
        sp = 0.0                                             # ภายในค่าคลาดที่ยอม (0.5 มม.) — ไม่แสดงเป็นค่าติดลบ
    out = {"pos": pos, "act": act, "fail": e["fail"], "flat": e.get("flat"), "spare": sp, "tilt": e.get("tilt"),
           "tilt_by": e.get("tilt_by"), "lim_deg": e.get("lim_deg"), "end": e.get("end"), "len_end": e.get("len_end"), "over_deg": e.get("over_deg"),
           "near_len": bool(e.get("near_len")),
           "used": e.get("used"), "start": e.get("start"), "peak": e.get("peak"), "peak_deg": e.get("peak_deg"),
           "cap_pct": (100.0 * e["peak"] / ctx["cap"]) if ctx["cap"] and e.get("peak") is not None else None,
           "gap": v["hx"] - v["cx"], "sk": {k: [round(p[0], 1), round(p[1], 1)] for k, p in sk.items()}}
    end = e.get("end")
    if end:                                                  # ท่ายกสุดสำหรับภาพ: หูยกหมุนรอบบานพับ
        th = -math.radians(end)
        cs, sn = math.cos(th), math.sin(th)
        out["sk"]["C1"] = [round(H[0] + cs * (C[0] - H[0]) - sn * (C[1] - H[1]), 1), round(H[1] + sn * (C[0] - H[0]) + cs * (C[1] - H[1]), 1)]
        out["sk"]["F1"] = [round(H[0] + cs * (0 - H[0]) - sn * (0 - H[1]), 1), round(H[1] + sn * (0 - H[0]) + cs * (0 - H[1]), 1)]
        out["sk"]["deg"] = round(end, 1)
    return out


def _lines(ctx: dict, c: dict, now: dict | None) -> list:
    """ข้อความอธิบายตำแหน่งหนึ่งชุด (ใช้ทั้งหน้าจอและข้อทดสอบ)"""
    p, L = c["pos"], []
    f0 = lambda v: f"{v:,.0f}"
    L.append(f"สลักหูยก ห่างจากหน้า {f0(p['cyl_x'])} มม. (ห่างบานพับ {f0(c['gap'])} มม.) · จุดหมุนบนเฟรมล่าง ห่างจากหน้า {f0(p['base_x'])} มม. "
             f"ต่ำกว่าท้องพื้น {f0(p['base_d'])} มม. · บานพับท้าย ห่างจากหน้า {f0(p['hinge_x'])} มม.")
    if c.get("flat") is not None:
        t = f"ตอนวางราบ ระยะสลักของกระบอก {f0(c['flat'])} มม. (กระบอกหดสุด {f0(ctx['cyl']['min'])} มม. เหลือ {f0(max(c['spare'], 0.0))} มม.)"
        if c.get("tilt") is not None:
            t += (f" · กระบอกสุดระยะชักที่มุมยก {c['tilt']:.1f}°" if c["tilt_by"] == "stroke" else
                  f" · ชุดแขนถึงขีดที่ {c['tilt']:.0f}° ก่อนกระบอกสุดระยะชัก" if c["tilt_by"] == "linkage" else
                  f" · กระบอกยังไม่สุดระยะชักแม้ยกถึง {c['tilt']:.0f}° (ไม่มีอะไรหยุดกระบะ ต้องมีตัวหยุดมุมยก)")
        if c.get("used") is not None and ctx["goal"] != "tilt":
            t += f" · ถึง {c['end']:.0f}° ใช้ระยะชัก {100 * c['used']:.0f} %"
        L.append(t)
    if c.get("peak") is not None:
        t = f"แรงกระบอกสูงสุดในช่วงยก {f0(c['peak'])} กก. ที่ {c['peak_deg']:.0f}° (ตอนเริ่มยก {f0(c['start'])} กก.)"
        if c.get("cap_pct") is not None:
            t += f" = {c['cap_pct']:.0f} % ของแรงที่กระบอกดันได้ ({f0(ctx['cap'])} กก.)"
        L.append(t)
    if p.get("cyl_angle") is not None:
        L.append(f"กระบอกเอียง {p['cyl_angle']:.0f}° จากแนวนอนตอนเริ่มยก · โคนกระบอกอยู่{'หลัง' if p.get('base_side') == 'rear' else 'หน้า'}หูยก")
    if c.get("lim_deg") is not None:
        L.append(f"ชุดแขนถึงขีดที่ประมาณ {c['lim_deg']:.0f}°"
                 + (" — กระบอกสุดระยะชักในช่วง 10 % สุดท้ายของระยะยืดที่ชุดแขนรับได้ หน้าผลวิเคราะห์จะเตือนว่าใกล้ขีดของชุดแขน" if c.get("near_len") else ""))
    if ctx["goal"] != "tilt" and c.get("tilt") is not None and c["tilt_by"] != "linkage" and c["tilt"] > ctx["want"] + 1.0:
        L.append(f"กระบอกสุดระยะชักที่ {c['tilt']:.0f}° เลยมุมที่ต้องการ ({ctx['want']:g}°) — ถ้าไม่ต้องการให้ยกถึงมุมนั้นต้องมีตัวหยุดมุมยก"
                 + (f" · จุดศูนย์ถ่วงรวมอยู่เหนือบานพับที่ประมาณ {c['over_deg']:.0f}°" if c.get("over_deg") else ""))
    return L


def suggest(s: dict, res: dict, opts=None) -> dict:
    """หาตำแหน่งติดตั้งที่แนะนำ · s = แบบที่ผ่าน normalize แล้ว · res = ผลวิเคราะห์ของแบบนั้น (ใช้น้ำหนักและจุดศูนย์ถ่วง)"""
    t0 = time.time()
    o = clean_opts(opts)
    ctx, now = _context(s, res, o)
    rg = _ranges(ctx, o, now)
    ax, n = _grid(rg)
    keys = ("cx", "bx", "bd", "hx")
    why: dict = {}
    pool = []                                                # (ค่าที่ละเมิด, คะแนน, ตำแหน่ง) ของรอบหยาบ
    tried = feasible = 0
    for hx in ax["hx"]:
        for bd in ax["bd"]:
            for cx in ax["cx"]:
                if cx > hx - GAP:
                    continue
                for bx in ax["bx"]:
                    v = {"cx": cx, "bx": bx, "bd": bd, "hx": hx}
                    e = evaluate(ctx, v, COARSE)
                    tried += 1
                    if e["fail"]:
                        for k in set(e["fail"]):
                            why[k] = why.get(k, 0) + 1
                        if e["viol"] < 50.0:
                            pool.append((e["viol"], 0.0, v))
                        continue
                    feasible += 1
                    pool.append((0.0, _score(ctx, e), v))
    pool.sort(key=lambda q: (q[0], q[1]))
    dist = lambda p, q: sum(abs(p[k] - q[k]) for k in keys)

    def snap(v):
        w = {}
        for k in keys:
            a, b = rg[k]
            w[k] = v[k]
            if a != b:
                r = round(v[k] / ROUND) * ROUND
                if a - 1e-6 <= r <= b + 1e-6:
                    w[k] = r
        return w

    def key_of(v):
        e = evaluate(ctx, v, 1.0)
        return (e["viol"], _score(ctx, e) if not e["fail"] else 0.0)

    def polish(v):
        v = snap(v)
        cur = key_of(v)
        for st in (40.0, 20.0, 10.0, 5.0):
            moved = True
            while moved and time.time() - t0 < TIME_LIMIT:
                moved = False
                for k in keys:
                    a, b = rg[k]
                    if a == b:
                        continue
                    for sg in (-1.0, 1.0):
                        w = dict(v)
                        w[k] = v[k] + sg * st
                        if not (a - 1e-6 <= w[k] <= b + 1e-6):
                            continue
                        kw = key_of(w)
                        if kw < (cur[0] - 1e-9, cur[1]) or (abs(kw[0] - cur[0]) <= 1e-9 and kw[1] < cur[1] - 1e-9):
                            v, cur, moved = w, kw, True
        return v, cur

    seeds = []
    for q in pool:
        if len(seeds) >= N_SEED:
            break
        if all(dist(q[2], p) >= 100.0 for p in seeds):
            seeds.append(q[2])
    done = []
    for v in seeds:
        if time.time() - t0 > TIME_LIMIT:
            break
        w, kw = polish(v)
        done.append((kw, w))
    done.sort(key=lambda q: q[0])
    cands, best_bad = [], None
    for kw, w in done:
        c = _detail(s, ctx, w)
        if c["fail"]:
            if best_bad is None:
                best_bad = c
            continue
        if len(cands) >= N_OUT or any(dist(w, p["_v"]) < 60.0 for p in cands):
            continue
        c["_v"] = w
        c["lines"] = _lines(ctx, c, now)
        cands.append(c)
    for c in cands:
        c.pop("_v", None)
    cur = None
    if all(now.get(k) is not None for k in keys) and not now.get("guess"):
        cur = _detail(s, ctx, {k: now[k] for k in keys})
        cur["lines"] = _lines(ctx, cur, None)
        cur["fail_txt"] = [_FAIL_TXT[k] for k in dict.fromkeys(cur["fail"])]
        cur.pop("act", None)
    for c in cands:                                          # เทียบกับตำแหน่งปัจจุบัน
        if cur:
            c["move"] = {"lug": c["pos"]["cyl_x"] - cur["pos"]["cyl_x"], "base": c["pos"]["base_x"] - cur["pos"]["base_x"],
                         "base_d": c["pos"]["base_d"] - cur["pos"]["base_d"], "hinge": c["pos"]["hinge_x"] - cur["pos"]["hinge_x"]}
            if cur.get("peak") and c.get("peak"):
                c["peak_ratio"] = c["peak"] / cur["peak"]
    near = None
    if not cands and best_bad:
        near = best_bad
        near["lines"] = _lines(ctx, near, None)
        near["fail_txt"] = [_FAIL_TXT[k] for k in dict.fromkeys(near["fail"])]
        near.pop("act", None)
    m = ctx["mass"]
    notes = []
    if not m:
        notes.append("ยังไม่มีกรณียกในผลวิเคราะห์ จึงไม่ได้คิดแรงกระบอก — จัดอันดับจากระยะชักและมุมยกเท่านั้น")
    elif not ctx["cap"]:
        notes.append("ยังไม่ได้กรอกขนาดลูกสูบและความดันของกระบอก จึงไม่ได้ตัดตำแหน่งที่แรงกระบอกเกินแรงที่กระบอกดันได้")
    if not ctx["d_max_given"]:
        notes.append(f"ไม่ได้กรอกความสูงที่มีให้ใต้ท้องพื้น — โปรแกรมยอมให้สลักอยู่ต่ำสุด {ctx['d_max']:,.0f} มม. ใต้ท้องพื้น "
                     f"(จุดที่ลึกสุดของแบบปัจจุบัน + {DEEP_ADD:g} มม.) ควรกรอกค่าจริงของแชสซี")
    if ctx["cap"] and ctx.get("cap_src"):
        notes.append(f"แรงที่กระบอกดันได้ที่ใช้ตัดตำแหน่ง: {ctx['cap']:,.0f} กก. (จาก{ctx['cap_src']})"
                     + (f" · แรงยกแนวดิ่งที่จุดยกต้องไม่เกิน {ctx['rate']:,.0f} กก. (ช่องแรงยกของชุดยกที่กรอก)" if ctx.get("rate") else ""))
    if now.get("guess"):
        notes.append("กระบอกดันตรง: ไม่มีช่องตำแหน่งโคนกระบอกในแบบ โปรแกรมจึงเริ่มจากโคนกระบอกที่ได้จากมุมกระบอกและความยาวหดสุด และไม่แสดงแถว \"ตำแหน่งปัจจุบัน\"")
    if ctx["type"] != "scissor":
        notes.append("กระบอกดันตรง: ปุ่มเติมลงฟอร์มเติมตำแหน่งหัวกระบอก บานพับ และมุมกระบอกตอนเริ่มยก — ตำแหน่งโคนกระบอกให้จดจากตารางนี้ไปใช้ติดตั้ง")
    fixed = [POINTS[k] for k in POINTS if o["fix"][k]]
    out = {"type": ctx["type"], "goal": ctx["goal"], "goal_txt": GOALS[ctx["goal"]], "want": ctx["want"] if ctx["goal"] != "tilt" or ctx["want"] else None,
           "cyl": {**ctx["cyl"], "cap": ctx["cap"]}, "kit": (ctx["kit"] or {}).get("name") or ("ชุดยกจากสลักที่กรอก" if ctx["kit"] else None),
           "mass": {"case": m["case"], "factor": m["f"], "kg": sum(q["kg"] for q in m["items"])} if m else None,
           "fix": o["fix"], "fixed_txt": " · ".join(fixed) if fixed else "ไม่มี (ขยับได้ทุกจุด)",
           "bounds": {"x_lo": ctx["x_lo"], "x_hi": ctx["x_hi"], "d_max": ctx["d_max"], "base_d": list(rg["bd"]), "hinge": list(rg["hx"])},
           "L": ctx["L"], "tried": tried, "feasible": feasible, "why": [{"k": k, "t": _FAIL_TXT[k], "n": why[k]} for k in sorted(why, key=lambda q: -why[q])],
           "now": cur, "cands": cands, "near": near, "notes": notes, "seconds": round(time.time() - t0, 2),
           "limits": "คิดในระนาบด้านข้างด้วยสมดุลสถิต ของบรรทุกอยู่ครบไม่ไหลออก ไม่คิดแรงเสียดทานของสลักและน้ำหนักของชุดยกเอง · "
                     "ยังไม่ได้ตรวจการชนกับคานขวาง/แชสซี ที่ยึดบนเฟรมล่าง กำลังของสลัก แขน หูยก และรอยเชื่อมที่ตำแหน่งใหม่ · "
                     f"ตำแหน่งปัดเป็นขั้น {ROUND:g} มม. · ระยะเผื่อ {GAP:g} มม. หน้าบานพับ · {MARGIN_DEG:g}° ก่อนขีดของชุดแขน · ศูนย์สลักห่างขอบเขตและท้องพื้น "
                     f"{CLEAR:g} มม. (หรือเท่าที่แบบปัจจุบันมี) · กระบอกสุดระยะชักเลยมุมที่ต้องการได้ไม่เกิน {OVER_DEG:g}° และต่ำกว่ามุมที่จุดศูนย์ถ่วงอยู่เหนือบานพับ {CG_MARGIN:g}° "
                     f"(เน้นมุมยกสูงสุด: ไม่เกิน {TILT_CAP:g}°) — ทั้งหมดเป็นค่าของโปรแกรมเอง · "
                     "เป็นข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน — เติมตำแหน่งลงฟอร์มแล้วต้องวิเคราะห์ใหม่ และตรวจกับของจริงก่อนใช้"}
    if not cands:
        top = out["why"][0]["t"] if out["why"] else "ไม่มีตำแหน่งให้ไล่ในขอบเขตที่กรอก"
        out["none"] = ("ไม่พบตำแหน่งที่ผ่านทุกเงื่อนไขในขอบเขตที่กรอก — เหตุที่พบมากที่สุด: " + top
                       + " · ลองขยายขอบเขต ปล่อยจุดที่ตายตัวให้ขยับได้ ลดมุมยกที่ต้องการ หรือเปลี่ยนรุ่นกระบอก")
    return out


def prepare(spec: dict) -> dict:
    """สำเนาของแบบสำหรับการวิเคราะห์หาน้ำหนัก: ชุดยกจากคลังที่ยังไม่ได้กรอกตำแหน่งติดตั้ง จะถูกถอดกลไกออกชั่วคราว
    (น้ำหนักและจุดศูนย์ถ่วงไม่ขึ้นกับกลไก) เพื่อให้หาตำแหน่งได้ตั้งแต่ยังไม่มีตำแหน่งสลัก"""
    sp = copy.deepcopy(spec)
    lf = sp.get("lift")
    if isinstance(lf, dict) and lf.get("kit") not in (None, "", {}):
        mc = lf.get("mech") if isinstance(lf.get("mech"), dict) else {}
        if any(mc.get(k) in (None, "") for k in ("top_d", "base_x", "base_d")):
            lf.pop("kit", None)
            lf.pop("mech", None)
            lf.pop("parts", None)
    return sp


def run(spec: dict, opts=None) -> dict:
    """วิเคราะห์แบบหนึ่งรอบ (หาน้ำหนักและจุดศูนย์ถ่วง) แล้วหาตำแหน่งติดตั้งที่แนะนำ"""
    from . import body as B
    o = clean_opts(opts)
    sp = prepare(spec)
    res = B.analyze(sp, detail=False, bounds=False)
    s = res["spec"]
    kit0 = (spec.get("lift") or {}).get("kit") if isinstance(spec.get("lift"), dict) else None
    if kit0 not in (None, "", {}) and isinstance(s.get("lift"), dict) and not s["lift"].get("kit"):
        s["lift"]["kit"] = kit0
    return suggest(s, res, o)
