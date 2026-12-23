"""รุ่น 2.67: วิเคราะห์เชิงลึก 6 หัวข้อ — ต่อยอดจากผลวิเคราะห์หลัก (สูตรมืออย่างง่าย)

  1) fatigue  — ความล้าจากการบรรทุก–ขนถ่าย การยก และแรงกระแทกบนถนน (เส้น S–N)
  2) weld     — รอยเชื่อมที่หูยก บานพับ จุดหมุนบนเฟรมล่าง และคานขวางกับคานยาว (ความเค้นเฉือนเฉลี่ยที่คอรอยเชื่อม)
  3) buckling — การโก่งเดาะ: ก้านกระบอก แขนล่าง ผนังบางของหน้าตัด และคานยาวเฟรมล่างรับแรงอัด
  4) subframe — เฟรมล่างและจุดยึดกับแชสซี: แรงดัด แรงที่จุดยึด สลักเกลียวที่จุดยึด
  5) dynamic  — แรงจากการเบรก การเข้าโค้ง และแรงกระแทกจากถนน (กึ่งสถิต)
  6) payload  — ของบรรทุกเคลื่อนตัวตอนเท: ไหลออก ติดค้างท้าย ฝาท้ายไม่เปิด กองเยื้องข้าง

ทุกหัวข้อเป็น "ข้อมูลและคำเตือน" ไม่ใช่แถวเกณฑ์ผ่าน/ไม่ผ่าน ไม่รวมในผลตัดสิน และไม่ได้รับรองตามมาตรฐานใด
ค่าที่ยืมมา (ชั้นรายละเอียดความล้า สัมประสิทธิ์ความเร่ง) เป็นค่าอ้างอิงที่ผู้ใช้แก้ได้ — ให้วิศวกรเป็นผู้ตัดสิน

ผลลัพธ์พร้อมแสดง: {"sections": [{"k", "title", "intro", "rows": [{"what", "v", "value", "note", "lvl"}],
                                 "table": {"head": [...], "rows": [[...]]} | None, "warn": [...], "need": [{"t", "p"}], "limits"}], "warn": [...]}
"""
from __future__ import annotations

import math

from . import sections as sx
from . import tipping

# ---- ค่าอ้างอิง (ผู้ใช้แก้ได้ในหัวข้อ "วิเคราะห์เชิงลึก")
FAT_DEF = 71.0          # MPa: ชั้นรายละเอียดของรอยต่อเชื่อมทั่วไป — ค่าอ้างอิงยืมจาก EN 1993-1-9 (ไม่ได้รับรองตามมาตรฐาน)
FAT_M = 3.0             # ความชันของเส้น S–N
FAT_NC = 2.0e6          # รอบอ้างอิงของชั้นรายละเอียด
FAT_CAFL = 0.737        # ขีดจำกัดความล้าแอมพลิจูดคงที่ = 0.737 × ชั้นรายละเอียด (ที่ 5 ล้านรอบ)
CYC_DEF = {"trips_day": 10.0, "days_year": 300.0, "years": 10.0}     # ตัวอย่างของโปรแกรม ไม่ใช่เกณฑ์
BRAKE_G, CORNER_G = 0.8, 0.5    # ค่าอ้างอิงยืมจากแนวปฏิบัติการผูกรัดสินค้า EN 12195-1 (ไม่ได้รับรองตามมาตรฐาน)
FLOW_START, FLOW_END = 30.0, 45.0   # องศา: มุมที่วัสดุเริ่มไหล / ไหลหมด — ตัวอย่างของโปรแกรม ขึ้นกับวัสดุและความชื้นจริง
COL_SF = 3.0            # คานยาวเฟรมล่างรับแรงอัด: แรงโก่งต้องไม่น้อยกว่า 3 เท่าของแรงอัด — เกณฑ์ของโปรแกรมเอง
LOAD_H_DEF = 500.0      # มม.: ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น เมื่อไม่ได้กรอกและไม่มีฝาข้าง — ตัวอย่างของโปรแกรม
BOLT_AS = 0.75          # พื้นที่รับแรงดึงของสลักเกลียว ≈ 0.75 × พื้นที่หน้าตัดเต็ม (ประมาณ เกลียวหยาบ)
G_N = 9.81
KEYS = ("trips_day", "days_year", "years", "fat", "brake_g", "corner_g", "load_cg_h", "weld_allow", "lug_leg", "hinge_leg", "base_leg",
        "cross_weld", "cross_leg", "sub_bolt_n", "sub_bolt_d", "flow_start", "flow_end", "stick_pct")
TAIL = "สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน"


# ---------------------------------------------------------------- สูตรพื้นฐาน
def sn_life(dsig: float, fat: float) -> float | None:
    """จำนวนรอบที่รับได้ที่ช่วงความเค้น dsig (MPa) ของชั้นรายละเอียด fat — None = ต่ำกว่าขีดจำกัดความล้าแอมพลิจูดคงที่ (ไม่จำกัดรอบ)"""
    if dsig <= FAT_CAFL * fat:
        return None
    return FAT_NC * (fat / dsig) ** FAT_M


def column(A: float, i_min: float, L: float, E: float, fy: float) -> dict:
    """แรงโก่งของชิ้นส่วนรับแรงอัดปลายหมุนสองข้าง: ออยเลอร์เมื่อชะลูดมาก · พาราโบลาของจอห์นสันเมื่อชะลูดน้อย — คืนแรงโก่ง (นิวตัน)"""
    r = math.sqrt(i_min / A)
    lam = L / r
    lam_c = math.sqrt(2 * math.pi ** 2 * E / fy)
    if lam >= lam_c:
        sig, how = math.pi ** 2 * E / lam ** 2, "ออยเลอร์"
    else:
        sig, how = fy * (1 - lam ** 2 / (2 * lam_c ** 2)), "จอห์นสัน"
    return {"lam": lam, "sig_cr": sig, "pcr": sig * A, "how": how}


def remain(deg: float, start: float, end: float, stick: float = 0.0) -> float:
    """สัดส่วนของบรรทุกที่ยังอยู่ในกระบะที่มุมยก deg: เริ่มไหลที่ start ไหลหมดที่ end (เส้นตรง) · stick = สัดส่วนที่ติดค้างไม่ไหลออก"""
    if deg <= start:
        r = 1.0
    elif deg >= end:
        r = 0.0
    else:
        r = (end - deg) / (end - start)
    return max(r, stick)


def clean(s: dict) -> None:
    """ตรวจช่องของหัวข้อ "วิเคราะห์เชิงลึก" (s["adv"]) — ช่องว่างตัดทิ้ง ไม่บังคับทุกช่อง"""
    a = s.get("adv")
    if a is None:
        return
    if not isinstance(a, dict):
        raise ValueError("ข้อมูลหัวข้อวิเคราะห์เชิงลึกต้องเป็นชุดของช่องกรอก")
    lim = {"trips_day": (0.01, 500, "รอบบรรทุก–ขนถ่ายต่อวัน", "รอบ"), "days_year": (1, 366, "วันทำงานต่อปี", "วัน"), "years": (0.1, 50, "อายุใช้งานที่ต้องการ", "ปี"),
           "fat": (36, 160, "ชั้นรายละเอียดความล้า", "MPa"), "brake_g": (0.1, 1.5, "ความหน่วงตอนเบรก", "g"), "corner_g": (0.1, 1.2, "ความเร่งด้านข้างตอนเข้าโค้ง", "g"),
           "load_cg_h": (0, 3000, "ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น", "มม."), "weld_allow": (1, 400, "ความเค้นเฉือนที่ยอมให้ของรอยเชื่อม", "MPa"),
           "lug_leg": (1, 30, "ขารอยเชื่อมหูยก", "มม."), "hinge_leg": (1, 30, "ขารอยเชื่อมหูบานพับ", "มม."), "base_leg": (1, 30, "ขารอยเชื่อมหูจุดหมุนบนเฟรมล่าง", "มม."),
           "cross_weld": (5, 5000, "ความยาวรอยเชื่อมคานขวางกับคานยาว ต่อจุดต่อ", "มม."), "cross_leg": (1, 30, "ขารอยเชื่อมคานขวางกับคานยาว", "มม."),
           "sub_bolt_n": (1, 20, "จำนวนสลักเกลียวต่อจุดยึด ต่อข้าง", "ตัว"), "sub_bolt_d": (6, 40, "Ø สลักเกลียวที่จุดยึด", "มม."),
           "flow_start": (5, 80, "มุมยกที่วัสดุเริ่มไหล", "°"), "flow_end": (6, 85, "มุมยกที่วัสดุไหลหมด", "°"), "stick_pct": (0, 100, "ของติดค้างไม่ไหลออก", "%")}
    out = {}
    for k, v in a.items():
        if k not in lim or v is None or v == "":
            continue
        lo, hi, nm, u = lim[k]
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{nm}ต้องเป็นตัวเลข (กรอกไว้ '{v}')") from None
        if not math.isfinite(x) or x < lo or x > hi:
            raise ValueError(f"{nm}ต้องอยู่ในช่วง {lo:g}–{hi:g} {u} (กรอกไว้ {v})")
        out[k] = x
    if "flow_start" in out or "flow_end" in out:
        if out.get("flow_end", FLOW_END) <= out.get("flow_start", FLOW_START):
            raise ValueError("มุมยกที่วัสดุไหลหมดต้องมากกว่ามุมที่วัสดุเริ่มไหล")
    if out:
        s["adv"] = out
    else:
        s.pop("adv", None)


# ---------------------------------------------------------------- ตัวช่วยจัดรูปผล
def _row(what, v, value=None, note="", lvl="info", **kw):
    return {"what": what, "v": v, "value": value, "note": note, "lvl": lvl, **kw}


def _sec(k, title, intro, limits):
    return {"k": k, "title": title, "intro": intro, "rows": [], "table": None, "warn": [], "need": [], "limits": limits}


def _n(x, d=0):
    return f"{x:,.{d}f}"


def _cyc(n):
    if n is None:
        return "ไม่จำกัด"
    return f"{n / 1e6:,.2f} ล้าน" if n >= 1e6 else f"{n:,.0f}"


def _case(out, *keys):
    for k in keys:
        for c in out["cases"]:
            if c["key"] == k:
                return c
    return None


def _part_stress(c) -> dict:
    """ความเค้นสูงสุดของแต่ละชิ้นส่วนในกรณีโหลดหนึ่ง (เฉพาะแถวที่ใช้ตัดสิน ไม่รวมแผ่นผนังตู้)"""
    best = {}
    for k in (c or {}).get("checks") or []:
        if k.get("kind") != "stress" or k.get("status") == "info" or k.get("part") == "box_skin":
            continue
        if k["part"] not in best or k["value"] > best[k["part"]]["value"]:
            best[k["part"]] = {"part": k["part"], "label": k["label"], "value": float(k["value"])}
    return best


# ---------------------------------------------------------------- 1) ความล้า
def _fatigue(s, out, a):
    fat = a.get("fat", FAT_DEF)
    cyc = {k: a.get(k, CYC_DEF[k]) for k in CYC_DEF}
    ex = [k for k in CYC_DEF if k not in a]
    n_req = cyc["trips_day"] * cyc["days_year"] * cyc["years"]
    df = float(s.get("df") or 1.0)
    sc = _sec("fatigue", "1. ความล้า (Fatigue)",
              f"ประเมินอายุความล้าจากช่วงความเค้นของแต่ละรอบการใช้งาน เทียบเส้น S–N ชั้นรายละเอียด {fat:g} MPa ที่ 2 ล้านรอบ ความชัน 3 "
              "— ค่าอ้างอิงยืมจาก EN 1993-1-9 (ไม่ได้รับรองตามมาตรฐาน) · "
              f"รอบที่ต้องการ = {cyc['trips_day']:g} เที่ยว/วัน × {cyc['days_year']:g} วัน/ปี × {cyc['years']:g} ปี = {_n(n_req)} รอบ"
              + (" (ค่าที่ยังไม่ได้กรอกใช้ตัวอย่างของโปรแกรม ไม่ใช่เกณฑ์)" if ex else ""),
              "ใช้ความเค้นสูงสุดของชิ้นจากโมเดล (ความเค้นรวม/ความเค้นคาน) เป็นช่วงความเค้น ไม่ใช่ความเค้นเฉพาะจุดที่ปลายรอยเชื่อม "
              "· รอบบรรทุกและรอบยกคิดว่าตอนเปล่าความเค้นเป็นศูนย์ (เผื่อไว้) · ทุกชิ้นใช้ชั้นรายละเอียดเดียวกัน (รอยต่อจริงแต่ละแบบต่างกัน ให้วิศวกรเลือก) "
              "· ไม่คิดความเค้นเฉลี่ย ความเค้นตกค้าง คุณภาพรอยเชื่อม การกัดกร่อน และการสะสมความเสียหายข้ามชนิดรอบ · จำนวนครั้งของแรงกระแทกบนถนนไม่ทราบ "
              "จึงบอกได้เพียงว่าต่ำกว่าขีดจำกัดความล้าหรือไม่ · ไม่ใช่การรับรองอายุใช้งาน")
    if ex:
        sc["need"].append({"t": "กรอกจำนวนเที่ยวต่อวัน วันทำงานต่อปี และอายุใช้งานที่ต้องการ (หัวข้อ \"วิเคราะห์เชิงลึก\") เพื่อใช้รอบการใช้งานจริง", "p": "adv.trips_day"})
    base = _part_stress(_case(out, "static", "uniform"))
    items = []
    for p in base.values():
        items.append((p["label"], "บรรทุก–ขนถ่าย (เปล่า ↔ เต็มพิกัด)", p["value"], n_req))
        if df > 1.0:
            items.append((p["label"], f"กระแทกบนถนน (± {df - 1:.2g} g รอบค่าตอนจอดนิ่ง)", 2 * (df - 1) * p["value"], None))
    if s["kind"] == "dump":
        dl = float(s.get("df_lift", 1.2))
        for p in _part_stress(_case(out, "lift")).values():
            items.append((p["label"], "ยกเท (วางราบ ↔ เริ่มยกเต็มพิกัด)", p["value"] / dl, n_req))
        lt = out.get("lift_through") or {}
        if lt.get("sub"):
            items.append(("คานยาวของเฟรมล่าง", "ยกเท (ค่าสูงสุดตลอดช่วงยก)", lt["sub"]["stress"]["value"] / (lt.get("factor") or 1.0), n_req))
    rows, worst = [], None
    for label, cycle, ds, need in items:
        life = sn_life(ds, fat)
        dmg = (need / life) if (need and life) else (0.0 if need else None)
        rows.append([label, cycle, _n(ds), _cyc(life), _n(need) if need else "ไม่ทราบ",
                     (f"{dmg * 100:,.0f} %" if dmg is not None else ("ต่ำกว่าขีดจำกัดความล้า" if life is None else "เกินขีดจำกัดความล้า"))])
        if dmg is not None and (worst is None or dmg > worst[0]):
            worst = (dmg, label, cycle, ds, life)
        if dmg is not None and dmg > 1.0:
            sc["warn"].append(f"ความล้า: {label} รอบ{cycle} ช่วงความเค้น {_n(ds)} MPa รับได้ราว {_cyc(life)} รอบ น้อยกว่าที่ต้องการ {_n(need)} รอบ "
                              f"(ใช้ไป {dmg * 100:,.0f} %) ที่ชั้นรายละเอียด {fat:g} MPa — ลดความเค้นหรือปรับรายละเอียดรอยต่อ ให้วิศวกรตรวจ")
        if need is None and life is not None:
            sc["warn"].append(f"ความล้า: {label} จากแรงกระแทกบนถนน ช่วงความเค้น {_n(ds)} MPa สูงกว่าขีดจำกัดความล้า {_n(FAT_CAFL * fat)} MPa "
                              f"— ถ้ากระแทกแรงเท่านี้ซ้ำราว {_cyc(life)} ครั้งอาจเริ่มร้าว (จำนวนครั้งจริงไม่ทราบ)")
    sc["table"] = {"head": ["ชิ้นส่วน", "รอบการใช้งาน", "ช่วงความเค้น MPa", "รอบที่รับได้ (ประมาณ)", "รอบที่ต้องการ", "ใช้ไป"], "rows": rows}
    if worst:
        sc["rows"].append(_row("ชิ้นที่ใช้อายุความล้ามากที่สุด", f"{worst[1]} · {worst[0] * 100:,.0f} %", worst[0],
                               f"รอบ{worst[2]} · ช่วงความเค้น {_n(worst[3])} MPa · รับได้ราว {_cyc(worst[4])} รอบ จากที่ต้องการ {_n(n_req)} รอบ — {TAIL}",
                               "warn" if worst[0] > 1 else "info", key="fat_worst"))
    sc["rows"].append(_row("ขีดจำกัดความล้าแอมพลิจูดคงที่", f"{_n(FAT_CAFL * fat)} MPa", FAT_CAFL * fat,
                           f"ช่วงความเค้นไม่เกินค่านี้ถือว่าไม่จำกัดรอบ (0.737 × {fat:g} MPa) — ค่าอ้างอิงยืมจาก EN 1993-1-9 (ไม่ได้รับรองตามมาตรฐาน)", key="fat_cafl"))
    sc["n_req"], sc["fat"] = n_req, fat
    return sc


# ---------------------------------------------------------------- 2) รอยเชื่อม
def _weld(s, out, a, body_kg):
    sc = _sec("weld", "2. รอยเชื่อม (Weld)",
              "ความเค้นเฉือนเฉลี่ยที่คอรอยเชื่อมฉาก = แรง ÷ (ความยาวรอยเชื่อม × 0.707 × ขารอยเชื่อม) ที่หูยก บานพับท้าย จุดหมุนบนเฟรมล่าง และจุดต่อคานขวางกับคานยาว",
              "คิดแรงเฉือนเฉลี่ยทั้งแนว ไม่คิดแรงเยื้องศูนย์/โมเมนต์ในกลุ่มรอยเชื่อม ทิศของแรงเทียบแนวเชื่อม การซึมลึก คุณภาพรอยเชื่อม และความล้าของรอยเชื่อม "
              "· โปรแกรมไม่มีค่าที่ยอมให้ของรอยเชื่อมเป็นค่าตั้งต้น — ให้วิศวกรกำหนด · ข้อมูลให้วิศวกรพิจารณา ไม่ใช่ผลตรวจรอยเชื่อม")
    lp = (s.get("lift") or {}).get("parts") or {}
    allow = a.get("weld_allow") or (float(lp["weld_allow"]) if lp.get("weld_allow") not in (None, "") else None)
    if not allow:
        sc["need"].append({"t": "กรอกความเค้นเฉือนที่ยอมให้ของรอยเชื่อม (วิศวกรกำหนด) เพื่อเทียบเป็นเปอร์เซ็นต์", "p": "adv.weld_allow"})

    def add(key, name, q, ln, kg, leg, leg_p, frm):
        note = f"แรง {_n(kg)} กก. ÷ รอยเชื่อมยาวรวม {_n(ln)} มม. = {_n(q, 1)} นิวตัน/มม. · {frm}"
        if not leg:
            sc["rows"].append(_row(f"รอยเชื่อม{name}", f"{_n(q, 1)} นิวตัน/มม.", q, note + " · ยังไม่ได้กรอกขารอยเชื่อม จึงยังไม่คิดความเค้นที่คอรอยเชื่อม", key=key))
            sc["need"].append({"t": f"กรอกขารอยเชื่อม{name}", "p": leg_p})
            return
        tau = q / (tipping_leg() * leg)
        u = tau / allow if allow else None
        note += f" · รอยเชื่อมฉากขา {leg:g} มม. คอ {tipping_leg() * leg:.1f} มม."
        if u is not None:
            note += f" · ใช้ไป {u * 100:,.0f} % ของค่าที่ยอมให้ {allow:g} MPa (ค่าที่กรอก)"
            if u > 1.0:
                sc["warn"].append(f"รอยเชื่อม{name}: ความเค้นเฉือนเฉลี่ยที่คอ {_n(tau)} MPa เกินค่าที่ยอมให้ที่กรอก {allow:g} MPa ({u * 100:,.0f} %) "
                                  "— เพิ่มความยาวหรือขนาดรอยเชื่อม ให้วิศวกรตรวจ (ค่าเฉลี่ยเท่านั้น ของจริงมีจุดที่สูงกว่านี้)")
        sc["rows"].append(_row(f"รอยเชื่อม{name}", f"{_n(tau)} MPa", tau, note + f" — {TAIL}", "warn" if (u or 0) > 1 else "info", key=key, u=u))

    seen = False
    for r in out.get("rules") or []:
        w = r.get("weld")
        if not w:
            continue
        seen = True
        k = str(r.get("key"))                              # weld_lug / weld_hinge / weld_base
        nm = {"weld_lug": "หูยกของกระบะ", "weld_hinge": "หูบานพับท้าย (ต่อชุด)", "weld_base": "หูจุดหมุนของชุดยกบนเฟรมล่าง"}.get(k, k)
        lk = k.split("_")[1] + "_leg"
        add(k, nm, float(r["value"]), w["len"], w["kg"], a.get(lk), "adv." + lk, "แรงสูงสุดตลอดช่วงยก")
    if s["kind"] == "dump" and not seen:
        sc["need"].append({"t": "กรอกความยาวรวมรอยเชื่อมของหูยก หูบานพับ และหูจุดหมุน (หัวข้อ \"ขนาดชิ้นส่วนของชุดยก\") — ต้องเป็นชุดยกแบบกรรไกรที่กรอกสลักครบ",
                           "p": "lift.parts.lug_weld"})
    # จุดต่อคานขวางกับคานยาว: น้ำหนักบรรทุก + น้ำหนักกระบะ แบ่งเท่ากันทุกคานขวาง ลงคานยาวสองจุด (ตอนวิ่ง คูณตัวคูณแรงกระแทก)
    try:
        from . import body as B
        n_c = len(B._cross_positions(s))
    except Exception:
        n_c = 0
    if n_c:
        df = float(s.get("df") or 1.0)
        kg = df * (float(s.get("payload_kg") or 0) + body_kg) / n_c / 2.0
        ln = a.get("cross_weld")
        if ln:
            add("weld_cross", "คานขวางกับคานยาว (ต่อจุดต่อ)", kg * G_N / ln, ln, kg, a.get("cross_leg"), "adv.cross_leg",
                f"(น้ำหนักบรรทุก + น้ำหนักกระบะ) × {df:g} แบ่งเท่ากัน {n_c} คานขวาง คานละสองจุดต่อ")
        else:
            sc["rows"].append(_row("แรงที่จุดต่อคานขวางกับคานยาว (ต่อจุดต่อ)", f"{_n(kg)} กก.", kg,
                                   f"(น้ำหนักบรรทุก + น้ำหนักกระบะ) × {df:g} แบ่งเท่ากัน {n_c} คานขวาง คานละสองจุดต่อ · ยังไม่ได้กรอกความยาวรอยเชื่อม", key="weld_cross"))
            sc["need"].append({"t": "กรอกความยาวและขารอยเชื่อมของจุดต่อคานขวางกับคานยาว", "p": "adv.cross_weld"})
    return sc


def tipping_leg() -> float:
    return 1.0 / math.sqrt(2.0)


# ---------------------------------------------------------------- 3) การโก่งเดาะ
def _sub_column(s, out):
    """คานยาวของเฟรมล่างรับแรงอัดตามแนวระหว่างจุดหมุนของชุดยกกับบานพับ — None ถ้ายังไม่มีข้อมูลเฟรมล่าง"""
    lt = out.get("lift_through") or {}
    sb, fo = lt.get("sub"), lt.get("force")
    if not sb or not fo:
        return None
    from . import body as B
    sec = sx.parse(sb["sec_txt"])
    E, fy = B.MATERIALS[sb["mat"]][0], B.MATERIALS[sb["mat"]][3]
    n_kg = max(abs(r["fx"]) for r in fo["tab"])
    lo, hi = min(sb["D"][0], sb["H"][0]), max(sb["D"][0], sb["H"][0])
    xs = sorted({lo, hi} | {q["x"] for q in sb["mounts"] if lo < q["x"] < hi})
    L = max(b - a_ for a_, b in zip(xs, xs[1:]))
    col = column(sec.A, min(sec.Iy, sec.Iz), L, E, fy)
    one = n_kg * G_N / sb["n_rail"]
    return {**col, "L": L, "n_kg": n_kg, "one_kg": n_kg / sb["n_rail"], "sf": col["pcr"] / one if one > 0 else None, "sec": sec.name, "mat": sb["mat"]}


def _buckling(s, out, a):
    sc = _sec("buckling", "3. การโก่งเดาะ (Buckling)",
              "รวมผลการโก่งเดาะของชิ้นส่วนรับแรงอัดและเหล็กบางไว้ที่เดียว: ก้านกระบอก แขนล่างของชุดยก ผนังบางของหน้าตัดคาน และคานยาวของเฟรมล่าง",
              "ปลายชิ้นส่วนถือว่าหมุนได้สองข้าง ไม่คิดความไม่ตรงเริ่มต้น แรงเยื้องศูนย์ และแรงดัดร่วม · ผนังบาง: สูตรแผ่นยืดหยุ่นรับแรงอัดสม่ำเสมอ ไม่คิดกำลังหลังโก่ง "
              "· ยังไม่ได้ตรวจการโก่งด้านข้างพร้อมบิดของคาน (lateral-torsional) และการโก่งของแผ่นพื้นทั้งแผง · ค่ากันโก่งเป็นเกณฑ์ของโปรแกรมเอง ไม่ได้รับรองตามมาตรฐานใด")
    rc = (out.get("hoist_stroke") or {}).get("rod_chk")
    if rc:
        bad = rc["sf"] < rc["need"]
        sc["rows"].append(_row("ก้านกระบอกไฮดรอลิก", f"แรงโก่ง = {rc['sf']:.1f} เท่าของแรงดัน", rc["sf"],
                               f"แรงโก่งออยเลอร์ (ประมาณ) {_n(rc['pcr_kg'])} กก. ที่ความยาวยืดสุด {_n(rc['L'])} มม. เทียบแรงดันเต็มความดัน {_n(rc['push_kg'])} กก. "
                               f"· ต้องไม่น้อยกว่า {rc['need']:g} เท่า (เกณฑ์ของโปรแกรมเอง) — ตรวจกับตารางการโก่งของผู้ผลิตกระบอก", "warn" if bad else "info", key="bk_rod"))
        if bad:
            sc["warn"].append(f"การโก่งเดาะ: ก้านกระบอกมีแรงโก่งเพียง {rc['sf']:.1f} เท่าของแรงดันเต็มความดัน ต่ำกว่า {rc['need']:g} เท่า")
    for r in out.get("rules") or []:
        if str(r.get("key")) == "hoist_s_arm" and "อัด" in str(r.get("what")):
            sc["rows"].append(_row("แขนล่างของชุดยก (รับแรงอัด)", f"ใช้ไป {r.get('u', 0) * 100:,.0f} %", r.get("u"),
                                   str(r.get("where") or ""), "warn" if (r.get("u") or 0) > 1 else "info", key="bk_arm"))
    col = _sub_column(s, out)
    if col:
        bad = col["sf"] is not None and col["sf"] < COL_SF
        sc["rows"].append(_row("คานยาวของเฟรมล่าง (รับแรงอัดตามแนวตอนยก)", f"แรงโก่ง = {col['sf']:.1f} เท่าของแรงอัด", col["sf"],
                               f"{col['sec']} {col['mat']} ช่วงที่ไม่มีจุดยึด {_n(col['L'])} มม. (ระหว่างจุดหมุนของชุดยก จุดยึด และบานพับ) ความชะลูด {col['lam']:.0f} "
                               f"· แรงโก่ง ({col['how']}) {_n(col['pcr'] / G_N)} กก. ต่อตัว เทียบแรงอัดสูงสุดตลอดช่วงยก {_n(col['one_kg'])} กก. ต่อตัว "
                               f"· ต้องไม่น้อยกว่า {COL_SF:g} เท่า (เกณฑ์ของโปรแกรมเอง) · ถือว่าโก่งรอบแกนอ่อน ไม่คิดว่าแชสซีช่วยประคอง (เผื่อไว้) — {TAIL}",
                               "warn" if bad else "info", key="bk_sub"))
        if bad:
            sc["warn"].append(f"การโก่งเดาะ: คานยาวของเฟรมล่าง {col['sec']} ช่วง {_n(col['L'])} มม. มีแรงโก่งเพียง {col['sf']:.1f} เท่าของแรงอัดตอนยก "
                              f"ต่ำกว่า {COL_SF:g} เท่า (เกณฑ์ของโปรแกรมเอง) — เพิ่มจุดยึด/คานขวางเฟรมล่าง หรือใช้หน้าตัดใหญ่ขึ้น")
    elif s["kind"] == "dump":
        sc["need"].append({"t": "กรอกหน้าตัดคานยาวของเฟรมล่างและจุดยึดกับแชสซี เพื่อตรวจการโก่งของเฟรมล่างตอนยก", "p": "lift.sub_sec"})
    for q in (out.get("buckle") or {}).get("rows") or []:
        sc["rows"].append(_row(f"ผนังบางของ{q['label']} {q['sec']}", f"ใช้ไป {q['u'] * 100:,.0f} %", q["u"],
                               f"{q['wall']}กว้าง {_n(q['b'])} หนา {q['t']:g} มม. (กว้าง/หนา {q['slender']:.0f}) เริ่มโก่งเฉพาะที่ที่ราว {_n(q['sig_cr'])} MPa "
                               f"· ความเค้นสูงสุดของชิ้น {_n(q['value'])} MPa (กรณี{q['case']}) — เกณฑ์ของโปรแกรมเอง", "warn" if q["u"] > 1 else "info", key="bk_wall"))
    if not sc["rows"]:
        sc["rows"].append(_row("ผนังบางของหน้าตัดคาน", "ไม่พบผนังที่โก่งก่อนถึงจุดคราก", None,
                               "ทุกหน้าตัดในโมเดลมีผนังหนาพอที่ค่าเริ่มโก่งเฉพาะที่สูงกว่าจุดคราก (สูตรแผ่นยืดหยุ่น)", key="bk_none"))
    return sc


# ---------------------------------------------------------------- 5) แรงพลวัต (คิดก่อนเฟรมล่าง เพราะเฟรมล่างใช้แรงเบรก)
def _dynamic(s, out, a, body_kg, cg_x, cg_z):
    bg, cg_ = a.get("brake_g", BRAKE_G), a.get("corner_g", CORNER_G)
    pay, df = float(s.get("payload_kg") or 0), float(s.get("df") or 1.0)
    L = float(s["L"])
    sc = _sec("dynamic", "5. แรงพลวัต (Dynamic Load)",
              f"แรงกึ่งสถิตจากการเบรก {bg:g} g การเข้าโค้ง {cg_:g} g และแรงกระแทกแนวดิ่งจากถนน (ตัวคูณ {df:g}) "
              + ("— " if ("brake_g" in a and "corner_g" in a) else "— ค่าความเร่งที่ยังไม่ได้กรอกเป็น")
              + "ค่าอ้างอิงยืมจากแนวปฏิบัติการผูกรัดสินค้า EN 12195-1 (ไม่ได้รับรองตามมาตรฐาน)",
              "คิดแบบกึ่งสถิต (ความเร่งคงที่ × มวล) รถและกระบะแข็ง ไม่ใช่การจำลองพลวัตตามเวลา ไม่คิดการสั่นพ้อง แหนบ และยาง "
              "· แรงที่แผงหน้าและฝาข้างเป็นขอบบน (ของไม่ได้ผูกรัด ไม่คิดแรงเสียดทานกับพื้น) "
              "· ความเค้นของโครงจากแรงเบรกและแรงเข้าโค้งยังไม่ได้คำนวณด้วยโมเดล 3 มิติ — มีเฉพาะกรณีแรงกระแทกแนวดิ่งที่อยู่ในผลตัดสินเดิม")
    rd = _case(out, "road")
    if rd and rd.get("worst"):
        w = rd["worst"]
        sc["rows"].append(_row(f"แรงกระแทกแนวดิ่งจากถนน (× {df:g})", f"ใช้ไป {w['util'] * 100:,.0f} % ของเกณฑ์", w["util"],
                               f"กรณี{rd['title']} — ชิ้นที่หนักที่สุด: {w['label']} ({w.get('what', '')}) · กรณีนี้อยู่ในผลตัดสินเดิมแล้ว", key="dyn_road"))
    tot = body_kg + pay
    sc["rows"].append(_row(f"เบรก {bg:g} g: แรงที่ของบรรทุกดันแผงหน้า (ขอบบน)", f"{_n(bg * pay)} กก.", bg * pay,
                           f"{bg:g} × น้ำหนักบรรทุก {_n(pay)} กก. · ถ้าผูกรัดหรือมีแรงเสียดทานกับพื้น แผงหน้ารับน้อยกว่านี้ — แผงหน้า/เสาหน้าต้องรับแรงนี้ได้ ให้วิศวกรตรวจ", key="dyn_head"))
    sc["rows"].append(_row(f"เบรก {bg:g} g: แรงแนวนอนที่ส่งจากกระบะเข้าตัวรถ", f"{_n(bg * tot)} กก.", bg * tot,
                           f"{bg:g} × (กระบะ {_n(body_kg)} + น้ำหนักบรรทุก {_n(pay)} กก.) — จุดยึด/บานพับ/ตัวกันเลื่อนต้องรับแรงเฉือนรวมเท่านี้", key="dyn_brake"))
    has_side = bool(isinstance(s.get("sides"), dict) and float(s["sides"].get("h") or 0) > 0)
    if has_side:
        sc["rows"].append(_row(f"เข้าโค้ง {cg_:g} g: แรงที่ของบรรทุกดันฝาข้าง (ขอบบน)", f"{_n(cg_ * pay)} กก.", cg_ * pay,
                               f"{cg_:g} × น้ำหนักบรรทุก {_n(pay)} กก. กระจายตามยาวฝาข้าง = {_n(cg_ * pay / (L / 1000.0))} กก./ม.", key="dyn_side"))
    else:                                                   # รุ่น 2.70: ไม่มีฝาข้าง — แรงนี้ต้องรับด้วยสายรัดหรือตัวกั้นข้าง ไม่ใช่ฝาข้าง
        sc["rows"].append(_row(f"เข้าโค้ง {cg_:g} g: แรงด้านข้างที่สายรัดหรือตัวกั้นข้างต้องรั้งของบรรทุกไว้ (ขอบบน)", f"{_n(cg_ * pay)} กก.", cg_ * pay,
                               f"{cg_:g} × น้ำหนักบรรทุก {_n(pay)} กก. · แบบนี้ไม่มีฝาข้าง · ไม่คิดแรงเสียดทานกับพื้น", key="dyn_side"))
    sc["rows"].append(_row(f"เข้าโค้ง {cg_:g} g: แรงด้านข้างที่ส่งจากกระบะเข้าตัวรถ", f"{_n(cg_ * tot)} กก.", cg_ * tot,
                           f"{cg_:g} × (กระบะ + น้ำหนักบรรทุก) — จุดยึดและตัวกันเลื่อนด้านข้างต้องรับแรงนี้", key="dyn_corner"))
    # ---- ผลต่อรถ (ต้องมีข้อมูลรถ): น้ำหนักถ่ายไปเพลาหน้าตอนเบรก · น้ำหนักลงล้อด้านนอกโค้ง
    v = s.get("vehicle")
    try:
        from . import body as B
        ready = B.vehicle_ready(v)
    except Exception:
        ready = False
    side_h = float((s.get("sides") or {}).get("h") or 0)
    lh = (s.get("lift") or {}).get("load_cg_h")
    if "load_cg_h" in a:
        hp, hsrc = a["load_cg_h"], "ค่าที่กรอก"
    elif lh not in (None, ""):
        hp, hsrc = float(lh), "ค่าที่กรอกในหัวข้อชุดยก"
    elif side_h > 0:
        hp, hsrc = 0.5 * side_h, "ครึ่งความสูงฝาข้าง"
    else:
        hp, hsrc = LOAD_H_DEF, "ตัวอย่างของโปรแกรม ยังไม่ได้กรอก"
        sc["need"].append({"t": "กรอกความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น (หัวข้อ \"วิเคราะห์เชิงลึก\")", "p": "adv.load_cg_h"})
    if ready and v.get("floor_h") not in (None, ""):
        fh, wb = float(v["floor_h"]), float(v["wheelbase"])
        kerb = float(v["kerb_front"]) + float(v["kerb_rear"]) + float(v.get("crew_kg") or 0) + float(v.get("kit_kg") or 0)
        ch = float(v["cg_h"]) if v.get("cg_h") not in (None, "") else B.KERB_CG_FRAC * fh
        M = kerb + tot
        h = (kerb * ch + body_kg * (fh + cg_z) + pay * (fh + hp)) / M
        ax = B.axle_loads(v, body_kg, cg_x, pay, L / 2.0)
        d = bg * M * h / wb
        fr, rr = ax["front"] + d, ax["rear"] - d
        gf_ = float(v["gawr_f"]) if v.get("gawr_f") else None
        note = (f"น้ำหนักถ่ายไปเพลาหน้า {_n(d)} กก. = {bg:g} × น้ำหนักรวม {_n(M)} กก. × ความสูงจุดศูนย์ถ่วงรวม {_n(h)} มม. ÷ ฐานล้อ {_n(wb)} มม. "
                f"· เพลาหลังเหลือ {_n(rr)} กก. · ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น {_n(hp)} มม. ({hsrc})"
                + (f" · พิกัดเพลาหน้าที่กรอก {_n(gf_)} กก. (พิกัดสำหรับจอดนิ่ง/วิ่งปกติ — ใช้เทียบเป็นข้อมูล)" if gf_ else ""))
        sc["rows"].append(_row(f"เบรก {bg:g} g: น้ำหนักลงเพลาหน้า", f"{_n(fr)} กก.", fr, note, "warn" if rr <= 0 else "info", key="dyn_axle"))
        if rr <= 0:
            sc["warn"].append(f"แรงพลวัต: เบรก {bg:g} g น้ำหนักลงเพลาหลังเหลือศูนย์ (ท้ายรถลอย คิดแบบรถแข็ง) — ตรวจความสูงจุดศูนย์ถ่วงและการกระจายน้ำหนัก")
        if v.get("track") not in (None, ""):
            tr = float(v["track"])
            ssf = tr / (2.0 * h)
            low = 100.0 * (0.5 + cg_ * h / tr)
            bad = cg_ >= ssf
            sc["rows"].append(_row(f"เข้าโค้ง {cg_:g} g: น้ำหนักลงล้อด้านนอกโค้ง", f"{min(low, 100):,.0f} %", low,
                                   f"ระยะล้อ {_n(tr)} มม. ความสูงจุดศูนย์ถ่วงรวม {_n(h)} มม. · รถแข็งเริ่มพลิกคว่ำที่ความเร่งด้านข้าง {ssf:.2f} g "
                                   "(รถจริงพลิกก่อนนี้เพราะแหนบและยางยุบ และของบรรทุกเลื่อน) — ไม่ใช่การรับรองความเร็วเข้าโค้ง", "warn" if bad else "info", key="dyn_roll", ssf=ssf))
            if bad:
                sc["warn"].append(f"แรงพลวัต: ความเร่งด้านข้าง {cg_:g} g ถึงค่าที่รถแข็งเริ่มพลิกคว่ำ ({ssf:.2f} g) — จุดศูนย์ถ่วงรวมสูง {_n(h)} มม. เทียบระยะล้อ {_n(tr)} มม.")
        else:
            sc["need"].append({"t": "กรอกระยะกึ่งกลางล้อซ้าย–ขวา (หัวข้อรถที่ติดตั้ง) เพื่อคิดน้ำหนักลงล้อด้านนอกโค้งและค่าที่รถเริ่มพลิกคว่ำ", "p": "vehicle.track"})
    elif s["kind"] != "trailer":
        sc["need"].append({"t": "กรอกข้อมูลรถ (ฐานล้อ น้ำหนักรถเปล่าลงเพลา ความสูงท้องพื้นกระบะ ระยะล้อ) เพื่อคิดน้ำหนักถ่ายเพลาตอนเบรกและเสถียรภาพตอนเข้าโค้ง",
                           "p": "vehicle.wheelbase"})
    sc["brake_kg"], sc["corner_kg"] = bg * tot, cg_ * tot
    return sc


# ---------------------------------------------------------------- 4) เฟรมล่างและจุดยึดกับแชสซี
def _subframe(s, out, a, dyn):
    sc = _sec("subframe", "4. เฟรมล่างและจุดยึดกับแชสซี (Subframe)",
              "แรงดัดและแรงตามแนวของคานยาวเฟรมล่างตอนยก แรงกด/แรงดึงที่จุดยึดกับแชสซีตลอดช่วงยก แรงเฉือนที่จุดยึดจากการเบรก และแรงในสลักเกลียวของจุดยึด",
              "เฟรมล่างถือว่าถ่ายแรงลงแชสซีที่จุดยึดเท่านั้น จุดยึดแข็ง สองข้างแบ่งแรงเท่ากัน (แรงดัดเป็นขอบบน) ไม่คิดแชสซีรถอ่อนตัว "
              "· สลักเกลียว: ทุกตัวแบ่งแรงเท่ากัน ไม่คิดแรงขันล่วงหน้า แรงงัด แรงเสียดทานของแผ่นยึด และกำลังของแผ่นยึด/ยูโบลท์ "
              "· ไม่ได้ตรวจแชสซีของรถ — ให้เทียบกับข้อกำหนดการติดตั้งของผู้ผลิตรถ")
    nb, db = a.get("sub_bolt_n"), a.get("sub_bolt_d")
    As = BOLT_AS * math.pi / 4 * db * db if db else None

    def bolts(what, kg_side, n_mount, key, how):
        """แรงต่อสลักเกลียว และความเค้น (ถ้ากรอกจำนวนและขนาดสลัก)"""
        if not nb or not As:
            return
        one = kg_side / (n_mount * nb)
        sig = one * G_N / As
        sc["rows"].append(_row(what, f"{_n(sig)} MPa", sig,
                               f"{_n(one)} กก. ต่อตัว · {how} · สลัก Ø{db:g} มม. {nb:g} ตัวต่อจุดยึดต่อข้าง พื้นที่รับแรง (ประมาณ 0.75 × หน้าตัดเต็ม) {_n(As)} มม.² "
                               "· เทียบกับค่าที่ยอมให้ของเกรดสลักที่ใช้ (โปรแกรมไม่มีค่าตั้งต้น) — ข้อมูลให้วิศวกรพิจารณา ไม่ใช่ผลตรวจสลักเกลียว", key=key))

    lt = out.get("lift_through") or {}
    sb = lt.get("sub")
    if s["kind"] == "dump":
        if sb:
            st, dn, up = sb["stress"], sb["down"], sb["up"]
            sc["rows"].append(_row("คานยาวของเฟรมล่างตอนยก: แรงดัด + แรงตามแนว", f"{_n(st['value'])} MPa", st["value"],
                                   f"ใช้ไป {sb['u'] * 100:,.0f} % ของค่าที่ยอมให้ {_n(sb['allow'])} MPa · ดัด {_n(st['bend'])} + ตามแนว {_n(st['axial'])} MPa "
                                   f"ที่ {_n(st['x'])} มม. จากหน้ากระบะ มุมยก {st['deg']:.0f}° · {sb['sec']} × {sb['n_rail']} ตัว {sb['mat']} — {TAIL}",
                                   "warn" if sb["u"] > 1 else "info", key="sub_rail", u=sb["u"]))
            sc["table"] = {"head": ["จุดยึด (มม. จากหน้ากระบะ)", "แรงกดสูงสุด กก. (รวมสองข้าง)", "ที่มุมยก", "แรงดึงขึ้นสูงสุด กก. (รวมสองข้าง)", "ที่มุมยก"],
                           "rows": [[_n(q["x"]), _n(q["down"]), f"{q['down_deg'] or 0:.0f}°", _n(q["up"]) if q["up"] > 0.5 else "—",
                                     f"{q['up_deg']:.0f}°" if q["up"] > 0.5 and q["up_deg"] is not None else "—"] for q in sb["mounts"]]}
            nm = len(sb["mounts"])
            if up["up"] > 0.5:
                sc["warn"].append(f"เฟรมล่าง: จุดยึดที่ {_n(up['x'])} มม. ถูกดึงขึ้นสูงสุด {_n(up['up'])} กก. (รวมสองข้าง) ที่มุมยก {up['up_deg']:.0f}° — สลักเกลียว/ยูโบลท์จุดนี้รับแรงดึง")
                bolts("สลักเกลียวของจุดยึดที่ถูกดึงขึ้น: ความเค้นดึง", up["up"] / 2.0, 1, "sub_bolt_t", f"แรงดึงข้างละ {_n(up['up'] / 2)} กก. ที่จุดยึด {_n(up['x'])} มม.")
            if dyn:
                per = dyn["brake_kg"] / (2 * nm)
                sc["rows"].append(_row("แรงเฉือนต่อจุดยึดต่อข้างตอนเบรก", f"{_n(per)} กก.", per,
                                       f"แรงแนวนอนตอนเบรก {_n(dyn['brake_kg'])} กก. แบ่งเท่ากัน {nm} จุดยึด × 2 ข้าง (ถ้าไม่มีตัวกันเลื่อน/แรงเสียดทานช่วย = ขอบบน)", key="sub_shear"))
                bolts("สลักเกลียวของจุดยึดตอนเบรก: ความเค้นเฉือน", dyn["brake_kg"] / 2.0, nm, "sub_bolt_s", "แรงเฉือนตอนเบรกแบ่งเท่ากันทุกตัว")
            if not nb or not db:
                sc["need"].append({"t": "กรอกจำนวนและขนาดสลักเกลียวที่จุดยึดเฟรมล่างกับแชสซี เพื่อคิดความเค้นในสลัก", "p": "adv.sub_bolt_n"})
        else:
            sc["rows"].append(_row("เฟรมล่างตอนยก", "ยังไม่ได้วิเคราะห์", None,
                                   "ต้องเป็นชุดยกแบบกรรไกรที่กรอกตำแหน่งสลักครบ และกรอกหน้าตัดคานยาวของเฟรมล่างกับจุดยึดอย่างน้อย 2 จุด", key="sub_none"))
            sc["need"].append({"t": "กรอกหน้าตัดคานยาวของเฟรมล่าง และตำแหน่งจุดยึดเฟรมล่างกับแชสซี (หัวข้อ \"เฟรมล่างตอนยก · เทบนพื้นเอียง\")", "p": "lift.sub_sec"})
    else:
        c = _case(out, "road", "static", "uniform")
        rs = [r for r in (c or {}).get("reactions") or [] if r.get("n")]
        if rs:
            sc["table"] = {"head": ["จุดรองรับ", f"แรงลงจุดรองรับ กก. (กรณี{c['title']})"], "rows": [[r["label"], _n(r["kg"] * (c.get("factor") or 1.0))] for r in rs]}
            if dyn and s["kind"] == "flat":
                # รุ่น 2.70: จุดรองรับของพื้นเรียบ = ตำแหน่งตามยาว แต่ละตำแหน่งยึดกับแชสซีสองข้าง (ซ้าย–ขวา)
                # ช่อง "จำนวนสลักเกลียวต่อจุดยึด ต่อข้าง" จึงหารด้วย ตำแหน่ง × 2 ข้าง × จำนวนสลัก (เดิมหารด้วยตำแหน่ง × จำนวนสลัก ขัดกับข้อความ)
                n_pt = len(rs) * 2
                per = dyn["brake_kg"] / n_pt
                sc["rows"].append(_row("แรงเฉือนต่อจุดยึดต่อข้างตอนเบรก", f"{_n(per)} กก.", per,
                                       f"แรงแนวนอนตอนเบรก {_n(dyn['brake_kg'])} กก. แบ่งเท่ากัน {len(rs)} ตำแหน่ง × 2 ข้าง = {n_pt} จุดยึด (ขอบบน ไม่คิดตัวกันเลื่อน/แรงเสียดทาน)", key="sub_shear"))
                bolts("สลักเกลียวของจุดยึดตอนเบรก: ความเค้นเฉือน", dyn["brake_kg"], n_pt, "sub_bolt_s", "แรงเฉือนตอนเบรกแบ่งเท่ากันทุกตัว")
                if not nb or not db:
                    sc["need"].append({"t": "กรอกจำนวนและขนาดสลักเกลียวต่อจุดยึด เพื่อคิดความเค้นในสลัก", "p": "adv.sub_bolt_n"})
        if s["kind"] == "trailer":
            sc["rows"].append(_row("หางลาก", "ไม่มีเฟรมล่างแยก", None, "โครงของหางลากรับแรงเอง — แรงที่รอยต่อโครงคันลากกับโครงบน ดูในผลวิเคราะห์หลัก", key="sub_none"))
    return sc


# ---------------------------------------------------------------- 6) ของบรรทุกเคลื่อนตัว
def _payload(s, out, a, body_kg, cg_x, cg_z):
    if s["kind"] != "dump":
        sc = _sec("payload", "6. ของบรรทุกเคลื่อนตัว (Payload Movement)", "ใช้กับกระบะดั้มพ์ (ตอนยกเท)", "")
        sc["rows"].append(_row("งานชนิดนี้", "ไม่มีการยกเท", None, "ผลของการวางของผิดตำแหน่ง (อยู่ครึ่งท้าย/ข้างเดียว) ดูกรณีโหลด \"วางผิด\" ในผลวิเคราะห์หลัก", key="pay_none"))
        return sc
    from . import body as B
    t0, t1, stick = a.get("flow_start", FLOW_START), a.get("flow_end", FLOW_END), a.get("stick_pct", 0.0) / 100.0
    ex = [k for k in ("flow_start", "flow_end") if k not in a]
    sc = _sec("payload", "6. ของบรรทุกเคลื่อนตัว (Payload Movement)",
              f"จำลองแบบง่ายตลอดช่วงยก: วัสดุเริ่มไหลที่มุมยก {t0:g}° ไหลหมดที่ {t1:g}°" + (" (ตัวอย่างของโปรแกรม ขึ้นกับวัสดุและความชื้นจริง)" if ex else "")
              + (f" · ของติดค้างไม่ไหลออก {stick * 100:g} %" if stick else "") + " — เทียบกับกรณีของอยู่ครบ (ที่ผลวิเคราะห์หลักใช้) และกรณีฝาท้ายไม่เปิด",
              "ไม่ใช่การจำลองการไหลของวัสดุจริง: ปริมาณที่เหลือลดเป็นเส้นตรงตามมุมยก ของที่เหลือถือว่ากองชิดท้ายกระบะ คิดแบบสถิต ไม่คิดแรงกระชากตอนของหลุดเป็นก้อน "
              "· มุมเริ่มไหล/ไหลหมดขึ้นกับวัสดุ ความชื้น และผิวพื้นกระบะ — ให้ใช้ค่าจากการเทจริง · ไม่ใช่การรับรองว่าเทได้ปลอดภัย")
    if ex:
        sc["need"].append({"t": "กรอกมุมยกที่วัสดุเริ่มไหลและไหลหมด จากการเทวัสดุจริง (หัวข้อ \"วิเคราะห์เชิงลึก\")", "p": "adv.flow_start"})
    lt = out.get("lift_through")
    best = None
    for c in out["cases"]:
        if lt and c.get("key") == lt.get("key"):
            best = c
    lm = B.lift_masses(s, best, body_kg, cg_x, cg_z) if best else None
    if not lm or not lt:
        sc["rows"].append(_row("ของบรรทุกเคลื่อนตัวตอนเท", "ยังไม่ได้วิเคราะห์", None, "ต้องกรอกตำแหน่งบานพับและจุดยก และมีกรณีเริ่มยก", key="pay_none"))
        return sc
    lift = s.get("lift") or {}
    f, L, end = lm["factor"], float(s["L"]), float(lt["end"])
    pay, bod = lm["pay"], lm["body"]
    x0 = lm["hinge_x"] - pay["a"]                           # จุดศูนย์ถ่วงของของบรรทุกจากหน้ากระบะ (ตอนอยู่ครบ)
    half = max(min(x0, L - x0), 1.0)
    a_of = lambda r: lm["hinge_x"] - (L - half * r)         # ของที่เหลือ r กองชิดท้าย: จุดศูนย์ถ่วงห่างหน้าบานพับเท่านี้
    unit = B.hoist_force(lift, 1.0, 0.0, 1.0, end) if B.hoist_unit(lift) else None
    step = 5.0
    degs = [i * step for i in range(int(end / step + 1e-9) + 1)]
    if end - degs[-1] > 1e-6:
        degs.append(end)
    v = s.get("vehicle")
    veh = B.vehicle_ready(v)

    def state(deg, r, a_p):
        """แรงกระบอกและน้ำหนักลงเพลาหน้า เมื่อของบรรทุกเหลือสัดส่วน r และจุดศูนย์ถ่วงอยู่หน้าบานพับ a_p"""
        q = {"kg": pay["kg"] * r, "a": a_p, "b": pay["b"]}
        th = math.radians(deg)
        mom = f * ((bod["kg"] * bod["a"] + q["kg"] * q["a"]) * math.cos(th) - (bod["kg"] * bod["b"] + q["kg"] * q["b"]) * math.sin(th))
        P = None
        if unit:
            u = min(unit["rows"], key=lambda z: abs(z["deg"] - deg))
            if abs(u["deg"] - deg) < 0.2 and math.cos(th) > 1e-6:
                P = mom * u["thrust"] / math.cos(math.radians(u["deg"]))
        fr = None
        if veh:
            ta = B.tip_axles(v, {**lm, "pay": q}, [deg])
            fr = ta["rows"][0]["front"] if ta else None
        return P, fr

    rows, pk = [], {"A": None, "B": None}
    fmin = {"A": None, "B": None, "D": None}
    xD = max(x0, 2.0 * L / 3.0)                             # ฝาท้ายไม่เปิด: ของไถลไปกองท้ายเป็นลิ่ม จุดศูนย์ถ่วงที่ 2/3 ของความยาวพื้น
    aD = lm["hinge_x"] - xD
    mu = math.tan(math.radians(t0))
    tail_pk = None
    for d in degs:
        r = remain(d, t0, t1, stick)
        PA, fA = state(d, 1.0, pay["a"])
        PB, fB = state(d, r, pay["a"] if r >= 1.0 else a_of(r))
        slid = d > t0
        PD, fD = state(d, 1.0, aD if slid else pay["a"])
        th = math.radians(d)
        tail = pay["kg"] * max(0.0, math.sin(th) - mu * math.cos(th))
        if tail_pk is None or tail > tail_pk[0]:
            tail_pk = (tail, d)
        for k_, P_, f_ in (("A", PA, fA), ("B", PB, fB)):
            if P_ is not None and (pk[k_] is None or P_ > pk[k_][0]):
                pk[k_] = (P_, d)
        for k_, f_ in (("A", fA), ("B", fB), ("D", fD)):
            if f_ is not None and (fmin[k_] is None or f_ < fmin[k_][0]):
                fmin[k_] = (f_, d)
        rows.append([f"{d:.0f}°", f"{r * 100:,.0f} %", _n(PA) if PA is not None else "—", _n(PB) if PB is not None else "—",
                     _n(fA) if fA is not None else "—", _n(fB) if fB is not None else "—", _n(fD) if fD is not None else "—", _n(tail)])
    sc["table"] = {"head": ["มุมยก", "ของที่เหลือ (ไหลออก)", "แรงกระบอก ของอยู่ครบ กก.", "แรงกระบอก ของไหลออก กก.", "เพลาหน้า ของอยู่ครบ กก.",
                            "เพลาหน้า ของไหลออก กก.", "เพลาหน้า ฝาท้ายไม่เปิด กก.", "แรงดันฝาท้ายถ้าไม่เปิด กก."], "rows": rows}
    if pk["A"] and pk["B"]:
        sc["rows"].append(_row("แรงกระบอกสูงสุด: ของอยู่ครบ เทียบ ของไหลออกตามมุม", f"{_n(pk['A'][0])} → {_n(pk['B'][0])} กก.", pk["B"][0],
                               f"ของอยู่ครบ: สูงสุดที่ {pk['A'][1]:.0f}° · ของไหลออก: สูงสุดที่ {pk['B'][1]:.0f}° — ผลวิเคราะห์หลักใช้กรณีของอยู่ครบ (เผื่อไว้) "
                               "· รวมตัวคูณตอนยก รวมสองข้าง", key="pay_thrust"))
    elif not unit:
        sc["need"].append({"t": "กรอกตำแหน่งสลักของชุดยกแบบกรรไกรให้ครบ เพื่อคิดแรงกระบอกในแต่ละกรณี", "p": "lift.mech.base_x"})
    if tail_pk and tail_pk[0] > 0.5:
        sc["rows"].append(_row("ฝาท้ายไม่เปิด: แรงที่ของบรรทุกดันฝาท้ายสูงสุด", f"{_n(tail_pk[0])} กก.", tail_pk[0],
                               f"ที่มุมยก {tail_pk[1]:.0f}° = น้ำหนักบรรทุก × (sin มุมยก − tan {t0:g}° × cos มุมยก) · ถือว่ามุมเสียดทานของวัสดุกับพื้นเท่ากับมุมเริ่มไหล "
                               "— ฝาท้าย บานพับฝาท้าย และตัวล็อกต้องรับแรงนี้ได้ หรือมีวิธีป้องกันการยกโดยฝาท้ายล็อกอยู่", key="pay_tail"))
    if veh:
        for k_, nm in (("B", "ของไหลออกตามมุม"), ("D", "ฝาท้ายไม่เปิด ของไถลไปกองท้าย")):
            if fmin[k_] is None:
                continue
            fr, d = fmin[k_]
            bad = fr <= 0
            sc["rows"].append(_row(f"{nm}: น้ำหนักลงเพลาหน้าต่ำสุด", f"{_n(fr)} กก.", fr,
                                   f"ที่มุมยก {d:.0f}° (ของอยู่ครบไม่เลื่อน: ต่ำสุด {_n(fmin['A'][0])} กก.) · สถิต พื้นราบ"
                                   + (f" · จุดศูนย์ถ่วงของของบรรทุกเลื่อนไปที่ {_n(xD)} มม. จากหน้ากระบะ" if k_ == "D" else ""),
                                   "warn" if bad else "info", key="pay_front_" + k_))
            if bad:
                sc["warn"].append(f"ของบรรทุกเคลื่อนตัว: กรณี{nm} น้ำหนักลงเพลาหน้าเหลือศูนย์ที่มุมยกราว {d:.0f}° = หน้ารถลอย "
                                  "— ห้ามยกเมื่อฝาท้ายล็อกอยู่ ระวังของติดค้างท้ายกระบะ จำกัดมุมยกหรือลดระยะยื่นท้าย")
    else:
        sc["need"].append({"t": "กรอกข้อมูลรถ (ฐานล้อ ระยะเพลาหน้าถึงหน้ากระบะ น้ำหนักรถเปล่าลงเพลา) เพื่อคิดน้ำหนักลงเพลาหน้าเมื่อของเคลื่อนตัว", "p": "vehicle.wheelbase"})
    # ---- กองเยื้องข้าง: ถ้าผู้ใช้ไม่ได้กรอกระยะเยื้อง ใช้ตัวอย่าง "กองลาดไปข้างเดียว" = เยื้อง 1/6 ของความกว้าง
    la0 = lt.get("lateral") or {}
    off_in = float(lift.get("load_off_y") or 0)
    off = off_in or float(s["W"]) / 6.0
    try:
        fo = lt.get("force")
        hfr = B.hoist_force(lift, lm["m0"] * f, (bod["kg"] * bod["b"] + pay["kg"] * pay["b"]) * f, (bod["kg"] + pay["kg"]) * f, end) if fo else None
        n_h = B.hoist_parts(lift)[0]["hinge_n"]
        span = float(lift.get("hinge_span") or (s.get("rails") or {}).get("spacing") or 0)
        vv = None
        if veh and v.get("track") not in (None, "") and v.get("floor_h") not in (None, ""):
            fh = float(v["floor_h"])
            vv = {"track": float(v["track"]), "zh": fh - float((lift.get("mech") or {}).get("hinge_d") or 0),
                  "fixed_kg": float(v["kerb_front"]) + float(v["kerb_rear"]) + float(v.get("crew_kg") or 0) + float(v.get("kit_kg") or 0),
                  "fixed_h": float(v["cg_h"]) if v.get("cg_h") not in (None, "") else B.KERB_CG_FRAC * fh}
        frows = hfr["rows"] if hfr and n_h >= 2 and span > 0 else None
        la = tipping.lateral(lm, f, frows, n_h, span if span > 0 else 1.0, 0.0, off, vv, degs) if (frows or vv) else None
    except Exception:
        la = None
    if la:
        src = "ค่าที่กรอก" if off_in else "ตัวอย่างของโปรแกรม: กองลาดไปข้างเดียว = 1/6 ของความกว้างพื้น"
        if la["hinge"] and la["hinge"].get("ratio"):
            hp = la["hinge"]
            sc["rows"].append(_row("กองเยื้องข้าง (พื้นราบ): บานพับข้างที่รับมากกว่า", f"{hp['ratio']:.2f} เท่า", hp["ratio"],
                                   f"ของเยื้อง {_n(off)} มม. ({src}) · บานพับข้างหนักรับ {_n(hp['heavy'])} กก. ที่มุมยก {hp['deg']:.0f}° เทียบตอนแบ่งแรงเท่ากัน "
                                   "· คิดแบบชุดยกไม่ช่วยต้านการเอียงข้าง (ขอบบน)", "warn" if (la["uplift_deg"] is not None and off_in) else "info", key="pay_side_hinge"))
            if la["uplift_deg"] is not None and off_in:       # ตัวอย่างของโปรแกรมไม่ขึ้นเป็นคำเตือน (เตือนเฉพาะค่าที่ผู้ใช้กรอก)
                sc["warn"].append(f"ของบรรทุกเคลื่อนตัว: ของกองเยื้องข้าง {_n(off)} มม. ({src}) ตั้งแต่มุมยก {la['uplift_deg']:.0f}° บานพับอีกข้างถูกดึงขึ้น (แรงกลับทิศ)")
        if la["low"]:
            lw = la["low"]
            sc["rows"].append(_row("กองเยื้องข้าง (พื้นราบ): น้ำหนักลงล้อข้างที่ของเยื้องไป", f"{min(lw['low_pct'], 100):,.0f} %", lw["low_pct"],
                                   f"สูงสุดที่มุมยก {lw['deg']:.0f}° · ของเยื้อง {_n(off)} มม. ({src}) · รถแข็ง ไม่คิดแหนบและยางยุบ — ผลบนพื้นเอียงข้างดูในผลวิเคราะห์หลัก", key="pay_side_low"))
    if la0.get("entered"):
        sc["rows"].append(_row("พื้นเอียงข้าง/ของเยื้องตามที่กรอก", "ดูผลวิเคราะห์หลัก", None, "ตาราง \"เทบนพื้นเอียงข้าง\" ในหน้าผลวิเคราะห์ใช้ค่าที่กรอกไว้ในหัวข้อชุดยก", key="pay_side_ref"))
    return sc


# ---------------------------------------------------------------- รวม
def build(s: dict, out: dict, body_kg: float, cg_x: float, cg_z: float) -> dict:
    """วิเคราะห์เชิงลึกทั้ง 6 หัวข้อจากผลวิเคราะห์หลัก out — หัวข้อที่คำนวณไม่ได้บอกเหตุผลในหัวข้อนั้น ไม่ทำให้ผลหลักล้ม"""
    a = dict(s.get("adv") or {})
    secs = []
    dyn = None

    def run(fn, *args):
        try:
            return fn(*args)
        except Exception as ex:                             # หัวข้อเสริมล้ม ไม่ให้กระทบผลวิเคราะห์หลัก — บอกไว้ในหัวข้อนั้น
            nm = {"_fatigue": ("fatigue", "1. ความล้า (Fatigue)"), "_weld": ("weld", "2. รอยเชื่อม (Weld)"), "_buckling": ("buckling", "3. การโก่งเดาะ (Buckling)"),
                  "_subframe": ("subframe", "4. เฟรมล่างและจุดยึดกับแชสซี (Subframe)"), "_dynamic": ("dynamic", "5. แรงพลวัต (Dynamic Load)"),
                  "_payload": ("payload", "6. ของบรรทุกเคลื่อนตัว (Payload Movement)")}[fn.__name__]
            sc = _sec(nm[0], nm[1], "", "")
            sc["rows"].append(_row("หัวข้อนี้", "คำนวณไม่ได้", None, f"เกิดข้อผิดพลาดระหว่างคำนวณ: {ex}", "warn", key="error"))
            sc["error"] = str(ex)
            return sc

    fat = run(_fatigue, s, out, a)
    wel = run(_weld, s, out, a, body_kg)
    buc = run(_buckling, s, out, a)
    dyn = run(_dynamic, s, out, a, body_kg, cg_x, cg_z)
    sub = run(_subframe, s, out, a, dyn if "brake_kg" in dyn else None)
    pay = run(_payload, s, out, a, body_kg, cg_x, cg_z)
    secs = [fat, wel, buc, sub, dyn, pay]
    warn = [{"k": sc["k"], "t": w} for sc in secs for w in sc["warn"]]
    need = [{"k": sc["k"], **n} for sc in secs for n in sc["need"]]
    return {"sections": secs, "warn": warn, "need": need, "inputs": a,
            "note": "วิเคราะห์เชิงลึกเป็นข้อมูลและคำเตือนจากสูตรมืออย่างง่าย ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน และไม่ได้รับรองตามมาตรฐานใด — ให้วิศวกรเป็นผู้ตัดสิน"}
