"""ผู้ช่วยสำหรับผู้ใช้ที่ไม่ใช่วิศวกร — ตอบเป็นภาษาคน หาน้ำหนักบรรทุกสูงสุด และแก้แบบให้ผ่านด้วยเหล็กที่มีในสต็อก

แนวคิดจาก PrePoMax: ค่าความปลอดภัย (limit) · ผลรวมทุกขั้น (envelope) · พารามิเตอร์แล้วคำนวณซ้ำ (regenerate)
ต่างกันที่ที่นี่โปรแกรมเป็นฝ่ายลองเปลี่ยนค่าและอ่านผลให้เอง ผู้ใช้ไม่ต้องตั้งค่าหรือแปลผล

ผู้ช่วยแก้แบบ (advise) ทำงานแบบนี้
  1. หารายการที่เกินเกณฑ์มากที่สุด แล้วคำนวณว่าชิ้นนั้นต้องแข็งแรง/แข็งเกร็งขึ้นกี่เท่า
  2. สร้างทางเลือกจากเหล็กในสต็อกเท่านั้น: ท่อกล่องที่มี · ท่อซ้อน/ประกบ · ชิ้นพับจากเหล็กแผ่นที่มี ·
     เสริมท่อหรือเหล็กแบนใต้ชิ้นเดิม · เพิ่มคานขวาง · เพิ่มความหนาพื้น · ย้ายเพลา (หางลาก)
  3. เลือกทางที่เพิ่มน้ำหนักน้อยที่สุด คำนวณไฟไนต์เอลิเมนต์ซ้ำเพื่อยืนยัน ถ้าไม่ดีขึ้นจริงก็ถอยไปลองทางถัดไป
  4. ถ้าน้ำหนักเกินเกณฑ์ ลดขนาดชิ้นที่ยังเหลือกำลังมาก · ถ้ายังไม่ผ่าน บอกน้ำหนักบรรทุกสูงสุดที่ผ่านได้จริง
ไม่มีการเสนอเหล็กเกรดสูงที่ไม่มีในสต็อก

ทางแก้ต้องผลิตได้จริงในโรงงาน (รุ่น 2.11 — จากการใช้งานจริงที่แบบผ่านแต่ทำไม่ได้)
  · คงชนิดเหล็กเดิม: ท่อกล่องไม่ถูกเปลี่ยนเป็นรางพับ (รอยต่อและการรับบิดต่างกัน) · เปลี่ยนชนิดได้เมื่อชนิดเดิมไม่พอเท่านั้น
  · ความลึกเพิ่มได้ไม่เกิน 50 มม. ทุกชิ้น รวมคานยาวและคันลาก · คานรับหัวกระบอกลึกไม่เกินคานยาวที่ต่อ
  · ชิ้นพับต้องพับได้: หนาไม่เกินที่เครื่องพับรับได้ ขาแต่ละด้านยาวพอให้แม่พิมพ์จับ
  · เสริมได้ชั้นเดียว (ชิ้นเดิม + ชิ้นเสริม 1 ชิ้น) ไม่ซ้อนสามชั้น
  · คานขวางวางระยะเท่ากันทั้งพื้น ห่างไม่น้อยกว่า 250 มม. (เข้าเชื่อมได้) · งานเสริมแทรกในช่องเดิมได้ถึง 175 มม.
  · การเพิ่มคานคิดค่าแรงเป็นน้ำหนักเทียบ
"""
from __future__ import annotations

import copy
import math
import re
import time

from . import body
from . import plate_nl
from . import sections as sx

# เหล็กที่มีในสต็อก — ตั้งต้นจากใบเซอร์ (เหล็กแผ่น SS400 2.0–7.0 มม.) และขนาดที่พบในแบบจริงของโรงงาน
# ผู้ใช้แก้รายการนี้ได้ในโปรแกรม (ผู้ช่วย › สต็อกเหล็ก) ผู้ช่วยจะไม่เสนอขนาดหรือเกรดนอกรายการ
DEFAULT_STOCK = {
    "plates": [1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0],
    "tubes": ["box 25x25x1.5", "box 50x50x2.3", "box 50x50x3", "box 75x38x3", "box 100x50x2.3", "box 100x50x3"],
    "grades": ["SS400"],
    "brake_len": 3000,          # ความยาวชิ้นพับสูงสุดที่เครื่องพับของโรงงานทำได้ (มม.)
    "bend_t": 6.0,              # ความหนาสูงสุดที่เครื่องพับพับได้ (มม.)
}
MIN_PITCH = 250.0      # ระยะคานขวางที่แคบที่สุดของแบบใหม่ — ช่างเข้าเชื่อมใต้พื้นได้สะดวก (มม.)
RETRO_MIN_PITCH = 175.0  # งานเสริมของที่ผลิตแล้ว: แทรกคานในช่องเดิมได้ถึงระยะนี้ (ช่องว่างระหว่างปีกคานราว 115 มม. ยังเชื่อมเป็นช่วงได้)
ADD_BEAM_KG = 4.0      # ค่าแรงตัด-ประกอบ-เชื่อมคานขวางเพิ่มหนึ่งเส้น คิดเป็นน้ำหนักเทียบ (กก.) ใช้จัดอันดับทางเลือก
FAMILY_COST = 1.3      # เปลี่ยนชนิดเหล็ก (เช่น ตัวยู → ท่อกล่อง): ต้องแก้รอยต่อและแบบประกอบ จึงเลือกทีหลัง
PIECE_COST = 1.15      # เชื่อมเสริมตลอดแนว: งานเชื่อมยาว จึงเลือกทีหลังการเปลี่ยนชิ้นขนาดเดียวกันเมื่อหนักพอกัน
STOCK_T = DEFAULT_STOCK["plates"]
BENT = {"hat", "channel", "c", "angle"}       # หน้าตัดที่โรงงานพับเองจากเหล็กแผ่น
SHELL_PATH = {"floor": ("floor", "t"), "side": ("sides", "t"), "front": ("front", "t")}
# ชิ้นที่ช่วยรับแทนได้เมื่อแก้ที่ชิ้นนั้นเองแล้วไม่ดีขึ้น
HELPERS = {"floor": ["cross", "spine", "rail"], "cross": ["spine", "rail"], "spine": ["cross"], "edge": ["cross"],
           "side": ["top", "post"], "rail": ["drawbar"], "drawbar": ["rail"]}
TARGET = 0.90          # แก้ให้เหลือการใช้กำลังไม่เกินค่านี้ (ต่ำกว่า 0.90 = "ผ่าน" ไม่ใช่ "ก้ำกึ่ง")
RHO = 7.85e-6          # กก./มม.³


def stock_of(stock=None) -> dict:
    """จัดรูปรายการสต็อก: รับ None · รายการความหนาแผ่น (แบบเก่า) · หรือ dict {plates, tubes, grades}"""
    out = copy.deepcopy(DEFAULT_STOCK)
    if isinstance(stock, (list, tuple)):
        stock = {"plates": list(stock)}
    for k in ("plates", "tubes", "grades"):
        if stock and stock.get(k):
            out[k] = list(stock[k])
    out["plates"] = sorted({round(float(v), 2) for v in out["plates"] if 0.5 <= float(v) <= 25})
    tubes = []
    for t in out["tubes"]:
        try:
            sx.parse(str(t))
            tubes.append(" ".join(str(t).lower().replace("×", "x").split()))
        except (ValueError, IndexError, AttributeError):
            continue
    out["tubes"] = list(dict.fromkeys(tubes))
    try:
        out["brake_len"] = float((stock or {}).get("brake_len") or DEFAULT_STOCK["brake_len"]) if isinstance(stock, dict) \
            else float(DEFAULT_STOCK["brake_len"])
    except (TypeError, ValueError):
        out["brake_len"] = float(DEFAULT_STOCK["brake_len"])
    try:
        out["bend_t"] = float((stock or {}).get("bend_t") or DEFAULT_STOCK["bend_t"]) if isinstance(stock, dict) \
            else float(DEFAULT_STOCK["bend_t"])
    except (TypeError, ValueError):
        out["bend_t"] = float(DEFAULT_STOCK["bend_t"])
    out["grades"] = [g for g in dict.fromkeys(str(g).strip() for g in out["grades"]) if g in body.MATERIALS] or ["SS400"]
    return out


def _judged(res: dict) -> list:
    rows = [k for c in res["cases"] for k in c["checks"]] + list(res["rules"])
    return [k for k in rows if k["status"] != "info"]


def _fmt(kind: str, nums) -> str:
    return f"{kind} " + "x".join(f"{v:g}" for v in nums)


def _norm(text) -> str:
    return " ".join(str(text).strip().lower().replace("×", "x").split())


def _plain(text) -> str:
    """ตัดคำวาง '@90' (นอน) และ '@180' (คว่ำ) ออก เหลือแต่ขนาด"""
    return re.sub(r"@(?:180|90)", "", _norm(text))


def _nums(piece: str, kind: str) -> list:
    """ตัวเลขขนาดของชิ้นเดียว 'box 100x50x3 r6' → [100, 50, 3] (ไม่นับรัศมีมุม r)"""
    body_ = re.sub(r"\s+r\s*[0-9.]+\s*$", "", piece.strip())[len(kind):]
    return [float(v) for v in body_.replace(" ", "").split("x") if v]


def _sec(text):
    try:
        return sx.parse(text)
    except (ValueError, IndexError, AttributeError, ZeroDivisionError):
        return None


def compact(text) -> bool:
    """ผนังหน้าตัดไม่บางเกินไป (กันผนังย่นก่อนถึงกำลัง): ท่อ ≤ 50t · เอวชิ้นพับ ≤ 60t · ปีกยื่นอิสระ ≤ 16t"""
    try:
        pieces = sx._split(_plain(text))
    except AttributeError:
        return False
    for piece, _, _ in pieces:
        kind = piece.split()[0]
        n = _nums(piece, kind)
        if kind == "box" and max(n[0], n[1]) / n[2] > 50:
            return False
        if kind == "channel" and (n[0] / n[2] > 60 or (n[1] - n[2]) / n[2] > 16):
            return False
        if kind == "c" and (n[0] / n[3] > 60 or n[1] / n[3] > 40):
            return False
        if kind == "hat" and (n[0] / n[2] > 60 or n[1] / n[2] > 50):
            return False
        if kind == "angle" and max(n[0], n[1]) / n[2] > 16:
            return False
    return True


def bendable(text, bend_t: float = 6.0) -> bool:
    """ชิ้นพับทำได้บนเครื่องพับ: หนาไม่เกิน bend_t · ขาแต่ละด้านยาวพอให้แม่พิมพ์จับ (ราว 4–5 เท่าความหนา และไม่ต่ำกว่า 15 มม.)"""
    try:
        pieces = sx._split(_plain(text))
    except AttributeError:
        return False
    for piece, _, _ in pieces:
        kind = piece.split()[0]
        if kind not in BENT:
            continue
        n = _nums(piece, kind)
        t = n[2] if kind == "hat" else n[-1]                 # ตัวยูมีปีก: hat สูง×กว้าง×หนา×ปีก
        if t > bend_t + 1e-6:
            return False
        legs = {"hat": n[:2], "channel": [n[0], n[1] - t], "angle": n[:2], "c": [n[0], n[1], n[2]]}.get(kind, [])
        need = [max(15.0, 4.0 * t)] * len(legs)
        if kind == "hat":
            need = [max(15.0, 5.0 * t), max(25.0, 6.0 * t)]
        if kind == "c":
            need[2] = max(10.0, 3.0 * t)
        if any(a < b - 1e-6 for a, b in zip(legs, need)):
            return False
    return True


def family(text) -> str:
    """ชนิดเหล็กหลักของหน้าตัด (ชิ้นแรก): box · hat · channel …"""
    try:
        return sx._split(_plain(text))[0][0].split()[0]
    except (AttributeError, IndexError):
        return ""


def candidates(old: str, stock: dict, mode: str = "redesign", room: float = 50.0, length: float = 0.0) -> list:
    """ทางเลือกหน้าตัดจากสต็อกสำหรับแทนหรือเสริมชิ้นเดิม — คืน [(ข้อความหน้าตัด, วิธี)]

    วิธี: replace = เปลี่ยนชิ้นใหม่ · under = เชื่อมเสริมใต้ท้องชิ้นเดิม · beside = เชื่อมประกบข้างชิ้นเดิม
    โหมด retrofit (งานที่ผลิตแล้ว) ให้เฉพาะการเสริม ไม่เปลี่ยนชิ้นเดิม (ชุดเพลาของหางลากย้ายได้ด้วยการตัดย้ายหูแหนบ — 2.16)
    """
    old = _norm(old)
    base, rot, flip = sx._orient(old)
    tail = ("@90" if rot else "") + ("@180" if flip else "")          # ชิ้นคว่ำ/วางนอน: ชิ้นแทนวางแบบเดียวกัน
    cur = _sec(old)
    out: list = []
    if cur is None:
        return out
    tubes, plates = stock["tubes"], stock["plates"]
    pieces = sx._split(base)
    first = pieces[0][0]
    kind = first.split()[0]
    if not rot and not flip and len(pieces) == 1:
        # เสริมใต้ท้อง: ท่อในสต็อก หรือเหล็กแบนตัดจากแผ่น (วางนอน กว้างเท่าท้องชิ้นเดิม) — ชิ้นที่เสริมแล้วไม่เสริมซ้อนอีกชั้น
        for t in tubes:
            out.append((sx.add_piece(base, t, "under"), "under"))
        wide = max(25.0, min(round(cur.b / 5) * 5, 150.0))
        for t in plates:
            if t >= 3.0:
                out.append((sx.add_piece(base, f"flat {wide:g}x{t:g}@90", "under"), "under"))
        if kind == "box":
            out.append((sx.add_piece(base, first, "beside"), "beside"))
    if mode != "retrofit":
        def put(new_first):
            txt = sx.replace_first(base, new_first) if len(pieces) > 1 else new_first
            out.append((txt + tail, "replace"))
        for t in tubes:
            put(t)
            if not rot and not flip:               # ท่อสองเส้นซ้อนกัน เชื่อมตลอดแนว (แทนชิ้นเดิมทั้งชิ้น ได้สองชิ้นเสมอ)
                for t2 in tubes:
                    if sx.parse(t2).b <= sx.parse(t).b + 1e-6:
                        out.append((sx.add_piece(t, t2, "under"), "replace"))
        if kind in BENT:                           # ชิ้นพับ (โรงงานพับชิ้นนี้อยู่แล้ว): ชนิดเดิม ความหนาตามแผ่นที่มี ลึกขึ้นทีละ 10 มม.
            nums = _nums(first, kind)
            for dh in range(-40, int(room) + 1, 10):
                for t in plates:
                    if nums[0] + dh >= 40 and t >= 1.2:
                        if kind == "hat" and len(nums) == 4:     # ตัวยูมีปีก: คงความกว้างปีกเดิม
                            put(_fmt(kind, [nums[0] + dh, nums[1], t, nums[3]]))
                        else:
                            put(_fmt(kind, [nums[0] + dh, *nums[1:-1], t]))
        # ท่อกล่องไม่ถูกเปลี่ยนเป็นรางพับจากแผ่น: หน้าตัดเปิดรับบิดได้น้อยกว่ามาก และรอยต่อกับชิ้นข้างเคียงต้องออกแบบใหม่
    bend_t = float(stock.get("bend_t", DEFAULT_STOCK["bend_t"]))
    seen, uniq = {old}, []
    for txt, how in out:
        txt = _norm(txt)
        if txt not in seen and (how != "replace" or (compact(txt) and bendable(txt, bend_t))):
            seen.add(txt)
            uniq.append((txt, how))
    return uniq


def next_section(text, stock=None) -> str | None:
    """ขนาดถัดไปจากสต็อกที่แข็งแรงกว่าเดิมและเบาที่สุด"""
    cur = _sec(text)
    best = None
    for cand, _ in candidates(text, stock_of(stock), "redesign", room=80):
        c = _sec(cand)
        if c and c.Zy > cur.Zy * 1.05 and c.Iy > cur.Iy * 1.05 and (best is None or c.A < best[1]):
            best = (cand, c.A)
    return best[0] if best else None


def next_thickness(t: float, stock=None) -> float | None:
    return next((v for v in stock_of(stock)["plates"] if v > float(t) + 1e-6), None)


# ------------------------------------------------------------------ ตอบเป็นภาษาคน
def answers(res: dict) -> list:
    """สรุปผลเป็นคำถาม-คำตอบที่คนหน้างานใช้ตัดสินใจได้ทันที"""
    s = res["spec"]
    kind = res["kind"]
    # รายการข้อมูล (เช่น ยอดความเค้นรอบจุดต่อคาน) ไม่ใช่ข้อตัดสิน ต้องไม่เป็นคำตอบ "รับไม่ได้"
    judged = [k for c in res["cases"] if not c.get("advisory") for k in c["checks"] if k["status"] != "info"]
    by = {c["key"]: c for c in res["cases"]}
    out = []

    def worst(rows):
        return max(rows, key=lambda k: k["util"], default=None)

    def add(key, q, rows, ok, bad, none="ยังไม่มีข้อมูลพอจะตอบ"):
        w = worst(rows)
        if not w:
            out.append({"key": key, "q": q, "status": "info", "a": none, "detail": ""})
            return
        title = by[w["case"]]["title"] if w["case"] in by else "ข้อกำหนดน้ำหนัก"
        detail = f'{w["label"]}: {w["what"]} {body.pct(w["util"])} % ของเกณฑ์ออกแบบ (กรณี{title})'
        st = w["status"]
        text = ok if st == "pass" else (ok + " แต่เหลือเผื่อน้อย" if st == "marginal" else bad)
        out.append({"key": key, "q": q, "status": st, "a": text, "detail": detail, "part": w["part"],
                    "case": w["case"]})

    stress = [k for k in judged if k["kind"] == "stress" and not k["case"].startswith("lift")]
    add("load", f'โครงรับน้ำหนักบรรทุก {s["payload_kg"]:,.0f} กก. ได้ไหม', stress,
        "รับได้ ทุกชิ้นส่วนอยู่ในเกณฑ์", "รับไม่ได้ มีชิ้นส่วนที่เกินกำลัง ต้องแก้แบบ")
    defl = [k for k in judged if k["kind"] == "defl"]
    add("defl", "พื้นและคานยุบหรือโก่งเกินไปไหม", defl,
        "ไม่ยุบเกินเกณฑ์", "ยุบหรือโก่งเกินเกณฑ์ ต้องเพิ่มความแข็ง")
    if kind == "dump":
        lift = [k for k in judged if k["case"].startswith("lift") and k["kind"] == "stress"]
        lift += [k for k in res["rules"] if "กระบอก" in k["what"]]
        add("lift", "ยกดั้มพ์ตอนบรรทุกเต็มได้ปลอดภัยไหม", lift,
            "ยกได้ โครงและกระบอกอยู่ในเกณฑ์", "ไม่ปลอดภัย โครงหรือกระบอกเกินกำลังตอนเริ่มยก")
    rules = [k for k in res["rules"] if k["status"] != "info" and "กระบอก" not in k["what"]]
    if kind == "trailer":
        add("weight", "น้ำหนักและแรงกดลูกบอลอยู่ในข้อกำหนดไหม", rules,
            "อยู่ในข้อกำหนดทุกข้อ", "ไม่อยู่ในข้อกำหนด")
        w = worst(rules)
        if w and w.get("lower") is not None and w["value"] < w["lower"]:
            out[-1]["a"] = ("แรงกดลูกบอลน้อยเกินไปหรือติดลบ หัวลากจะถูกยก หางส่ายง่าย ต้องย้ายเพลาไปทางท้าย"
                            if w["value"] < w["lower"] else out[-1]["a"])
            out[-1]["detail"] = f'{w["what"]} {w["value"]:.1f} % (ต้องอยู่ระหว่าง {w["lower"]:g}–{w["limit"]:g} %)'
    else:
        add("weight", "ติดตั้งบนรถแล้วน้ำหนักเกินพิกัดรถไหม", rules,
            "ไม่เกินพิกัดรถ", "เกินพิกัดรถ ต้องลดน้ำหนักบรรทุกหรือน้ำหนักกระบะ",
            none="ยังตอบไม่ได้ — กรอกฐานล้อ ระยะหน้ากระบะ และน้ำหนักรถเปล่าในหัวข้อ \"รถที่ติดตั้ง\"")
        info = next((k for k in res["rules"] if k["status"] == "info"), None)
        if info and out[-1]["status"] != "info":
            out[-1]["detail"] += f' · รถรับน้ำหนักบรรทุกได้สูงสุด {info["value"]:,.0f} กก.'
    pt = by.get("point", {}).get("point")
    if pt:
        r10 = lambda v: math.floor(v / 10) * 10
        gl = {"defl": "พื้นยุบเกินเกณฑ์", "stress": "ความเค้นของแผ่นพื้น"}
        g1, g2 = gl.get(pt.get("governs"), ""), gl.get(pt.get("governs_road") or pt.get("governs"), "")
        gov = (f"{g1}" if g1 == g2 else f"{g1} (จอดนิ่ง) · {g2} (ขณะวิ่ง)") if g1 else ""
        detail = ("วางกลางช่องระหว่างคานซึ่งเป็นจุดที่พื้นอ่อนที่สุด หนักกว่านี้ต้องรองไม้หรือแผ่นเหล็กกระจายน้ำหนัก"
                  + (f" · ตัวจำกัดคือ{gov}" if gov else ""))
        st = "info"
        if pt.get("dead_over"):
            st = "marginal"
            detail = ("พื้นยุบหรือเค้นเกินเกณฑ์แม้ยังไม่มีของ (น้ำหนักพื้นและโครงเอง) — ตัวเลขนี้คิดเฉพาะส่วนที่ของชิ้นนี้เพิ่มขึ้น "
                      "ต้องแก้พื้นก่อน · " + detail)
        out.append({"key": "point", "q": "ของหนักชิ้นเดียววางบนพื้นได้หนักเท่าไร", "status": st,
                    "a": f'จอดนิ่งไม่เกิน {r10(pt["allow_static_kg"]):,.0f} กก. · ขณะวิ่งไม่เกิน {r10(pt["allow_kg"]):,.0f} กก. '
                         f'บนพื้นที่ {pt["a"]:.0f} × {pt["b"]:.0f} มม.',
                    "detail": detail, "case": "point"})
    return out


# ------------------------------------------------------------------ น้ำหนักบรรทุกสูงสุด
# ผลที่บันทึกจากรุ่นก่อน 2.12 ไม่มี key: เดาจากข้อความรายการ (ขึ้นต้นด้วย) ให้ตรงกับ key ของรุ่นใหม่
_OLD_KEYS = (("ความเค้นฟอนมิสเซส", "vm"), ("ความเค้นรวม", "beam"), ("พื้นยุบระหว่างคานขวาง", "floor_sag"),
             ("คานขวางแอ่นระหว่างคานยาว", "cross_mid"), ("ปลายคานขวางตก", "cross_tip"), ("ท้ายตก", "tail_drop"),
             ("คานยาวแอ่นระหว่างจุดรองรับ", "rail_span"), ("ขอบบนฝาข้างเบ่งออก", "side_bulge"),
             ("น้ำหนักหางเปล่า", "tare"), ("น้ำหนักรวมบรรทุกเต็มพิกัด", "gross"), ("แรงกดลูกบอล — หางเปล่า", "ball_empty"),
             ("แรงกดลูกบอล — บรรทุกเต็ม", "ball_uniform"), ("แรงกดลูกบอล — พาเลท", "ball_pallet"),
             ("แรงกระบอกที่ต้องใช้ — เริ่มยกดั้มพ์", "cyl_lift"), ("แรงกระบอกที่ต้องใช้ — เริ่มยก ของกอง", "cyl_lift_rear"),
             ("น้ำหนักรวมรถ (GVM)", "gvm"), ("น้ำหนักลงเพลาหน้า", "gawr_f"), ("น้ำหนักลงเพลาหลัง", "gawr_r"))


def check_key(k: dict) -> tuple:
    """กุญแจคงที่ของรายการตรวจ (กรณี, ชิ้นส่วน, ชนิดรายการ) — ข้อความ "what" มีระยะช่วงที่เปลี่ยนตามแบบ
    (เช่น "พื้นยุบระหว่างคานขวาง (ช่วง 719 มม.)" → 327 มม. เมื่อเพิ่มคานขวาง) จึงใช้จับคู่ก่อน-หลังไม่ได้"""
    key = k.get("key")
    if not key:
        what = str(k.get("what", ""))
        key = next((v for pre, v in _OLD_KEYS if what.startswith(pre)), None)
        if what.startswith("ปลายคานยาวตก"):
            key = "rail_tip_front" if _xy(k.get("where", ""))[0] < 500 else "rail_tip_rear"
        if key is None:
            key = re.sub(r"\s*\([^)]*\d[^)]*\)", "", what).strip()
    return (k.get("case"), k.get("part"), key)


def _band(ra: dict, pa: float, rb: dict, pb: float, only=None) -> tuple:
    """ช่วงน้ำหนักบรรทุกที่ข้อมีขีดล่าง (แรงกดลูกบอล %) ผ่าน — แรงลงลูกบอล (กก.) และน้ำหนักรวม (กก.) เป็นเส้นตรงกับ
    น้ำหนักบรรทุก แต่ร้อยละไม่เป็นเส้นตรง จึงหาจาก กก. ทั้งสองค่าแล้วแก้อสมการ ล่าง·รวม ≤ 100·ลูกบอล ≤ บน·รวม

    คืน (ต่ำสุด, สูงสุด, ข้อที่กำหนดค่าต่ำสุด, ข้อที่กำหนดค่าสูงสุด, [ข้อที่ไม่ผ่านไม่ว่าบรรทุกเท่าไร])"""
    lo, hi, glo, ghi, stuck = 0.0, math.inf, None, None, []
    ca, cb = {c["key"]: c for c in ra["cases"]}, {c["key"]: c for c in rb["cases"]}
    for k in ra["rules"]:
        src = k.get("src")
        if k.get("lower") is None or k["status"] == "info" or src not in ca or src not in cb \
                or "trailer" not in ca[src] or "trailer" not in cb[src] or (only is not None and not only(k)):
            continue
        ta, tb = ca[src]["trailer"], cb[src]["trailer"]
        b1 = (ta["ball_kg"] - tb["ball_kg"]) / (pa - pb)
        g1 = (ta["gross_kg"] - tb["gross_kg"]) / (pa - pb)
        b0, g0 = ta["ball_kg"] - b1 * pa, ta["gross_kg"] - g1 * pa
        for c, sgn in ((float(k["lower"]), 1.0), (float(k["limit"]), -1.0)):
            A, B = sgn * (100 * b1 - c * g1), sgn * (100 * b0 - c * g0)      # ต้องได้ A·p + B ≥ 0
            if abs(A) < 1e-9 * max(1.0, abs(B)):
                if B < -1e-6:
                    stuck.append(k)
                continue
            p = -B / A
            if A > 0 and p > lo:
                lo, glo = p, k
            elif A < 0 and p < hi:
                hi, ghi = p, k
    return lo, hi, glo, ghi, stuck


CAP_RUNS = 5      # จำนวนรอบคำนวณโดยประมาณของการหาน้ำหนักบรรทุกสูงสุด (2 รอบตั้งต้น + ปรับซ้ำ + ยืนยัน) — ใช้แบ่งร้อยละ


def capacity(spec: dict, ignore_fixed: bool = False, progress=None, only=None, cache: dict | None = None) -> dict:
    """น้ำหนักบรรทุกสูงสุดที่ทุกรายการตรวจยังผ่าน — ลองคำนวณ 2-3 รอบแล้วประมาณเชิงเส้น แล้วคำนวณยืนยันที่ค่าที่ได้

    แรงกดลูกบอลของหางลากมีทั้งขีดล่างและขีดบน: หาช่วงน้ำหนักบรรทุกที่ผ่าน (payload_min–payload_max)
    ignore_fixed: ข้ามรายการที่เกินเกณฑ์โดยไม่ขึ้นกับน้ำหนักบรรทุก (เช่น น้ำหนักเปล่า) แล้วรายงานแยกใน "fixed"
    status_at_max: ผลจากการคำนวณยืนยันที่ payload_max (ไม่นับรายการใน fixed)
    only(รายการตรวจ) -> bool: คิดเฉพาะรายการที่เลือก (เช่น เฉพาะความแข็งแรง ไม่นับข้อกำหนดน้ำหนัก) — รุ่น 2.17
    cache: {น้ำหนักบรรทุก: ผลคำนวณ} ใช้ร่วมกับการเรียกครั้งอื่นบนแบบเดียวกัน ไม่คำนวณซ้ำที่น้ำหนักเดิม
    """
    t0 = time.time()
    base = body.normalize(spec)
    p1 = float(base["payload_kg"]) or 1000.0
    state = {"runs": 0}

    def run(p):
        ck = round(float(p), 3)
        if cache is not None and ck in cache:
            rows_, r_ = cache[ck]
            return ({key: k for key, k in rows_.items() if only is None or only(k)}, r_)
        i = state["runs"]
        state["runs"] += 1
        sub = None
        if progress:
            lo, hi = 95.0 * min(i, CAP_RUNS - 1) / CAP_RUNS, 95.0 * min(i + 1, CAP_RUNS) / CAP_RUNS
            text = f"คำนวณรอบที่ {i + 1}: ลองน้ำหนักบรรทุก {p:,.0f} กก."

            def sub(pct, _t, to=None):
                progress(lo + (hi - lo) * pct / 100.0, text, lo + (hi - lo) * (to if to is not None else pct) / 100.0)
        r = body.analyze(_scaled(spec, p, p1), detail=False, bounds=False, progress=sub)     # ช่วงแชสซีไม่ใช้ตัดสิน
        rows_ = {(*check_key(k), k["kind"]): k for k in _judged(r)}
        if cache is not None:
            cache[ck] = (rows_, r)
        return ({key: k for key, k in rows_.items() if only is None or only(k)}, r)

    rows1, r1 = run(p1)
    rows2, r2 = run(p1 / 2)
    fixed: dict = {}
    titles = {c["key"]: c["title"] for c in r1["cases"]}

    def estimate(a_rows, pa, b_rows, pb):
        best, gov = math.inf, None
        for key, k in a_rows.items():
            if key not in b_rows or k.get("lower") is not None:      # ข้อที่มีขีดล่าง: คิดใน _band
                continue
            kb_ = b_rows[key]
            if k.get("nl") and kb_.get("nl") and k["nl"]["kind"] == kb_["nl"]["kind"] and abs(pa - pb) > 1e-9:
                # แผ่นพื้นยุบมาก: ระยะยุบ/ความเค้นไม่เป็นเส้นตรงกับน้ำหนัก — ส่วนเชิงเส้นเป็นเส้นตรง แล้วปรับด้วย plate_nl
                p = plate_nl.payload_at_limit(k, pa, kb_, pb)
                if p == 0.0:
                    if not ignore_fixed:
                        return 0.0, k                  # เกินเกณฑ์แม้ไม่บรรทุก (น้ำหนักพื้นและโครงเอง)
                    fixed[key[:3]] = k
                elif p < best:
                    best, gov = p, k
                continue
            ua, ub = k["util"], kb_["util"]
            slope = (ua - ub) / (pa - pb)
            if slope <= 1e-12:
                if ua > body.FAIL_AT:
                    if not ignore_fixed:
                        return 0.0, k           # เกินเกณฑ์โดยไม่ขึ้นกับน้ำหนักบรรทุก
                    fixed[key[:3]] = k
                continue
            p = pa + (1.0 - ua) / slope
            if p < best:
                best, gov = p, k
        return best, gov

    lo, hi, glo, ghi, stuck = _band(r1, p1, r2, p1 / 2, only)
    p_est, gov = estimate(rows1, p1, rows2, p1 / 2)
    if gov is not None and 0 < p_est < math.inf and abs(p_est - p1) > 0.02 * p1:
        rows3, _ = run(p_est)                    # ปรับซ้ำใกล้คำตอบ เพราะความเค้นรวมไม่เป็นเส้นตรงพอดี
        near, pn = (rows1, p1) if abs(p1 - p_est) < abs(p1 / 2 - p_est) else (rows2, p1 / 2)
        p_est, gov = estimate(rows3, p_est, near, pn)
    if p_est == 0.0 and gov is not None and gov["util"] > body.FAIL_AT and not ignore_fixed:
        p_max = 0.0                              # เกินเกณฑ์อยู่แล้วโดยไม่ขึ้นกับน้ำหนักบรรทุก
    else:
        p_max = max(0.0, p_est) if math.isfinite(p_est) else (0.0 if gov is None and not math.isfinite(hi) else math.inf)
        for k in stuck:                          # แรงกดลูกบอลไม่ผ่านไม่ว่าบรรทุกเท่าไร (เช่น หางเปล่า)
            if ignore_fixed:
                fixed[check_key(k)] = k
            else:
                p_max, gov = 0.0, k
        if p_max > 0 and hi < p_max:
            p_max, gov = max(0.0, hi), ghi
        if p_max > 0 and lo > p_max:             # ช่วงที่แรงกดลูกบอลผ่าน ไม่ทับกับช่วงที่โครงรับได้
            p_max, gov = 0.0, glo
        if not math.isfinite(p_max):
            p_max = 0.0
    p_max = math.floor(p_max / 10) * 10
    # คำนวณยืนยันที่น้ำหนักบรรทุกที่ได้ — บอกว่า "ทุกรายการยังผ่าน" ได้ก็ต่อเมื่อรอบยืนยันผ่านจริง
    status_at_max, confirm = "fail", []
    for _ in range(2):
        if p_max <= 0:
            break
        rows_c, rc = run(p_max)
        judged = [k for key, k in rows_c.items() if key[:3] not in fixed]
        bad = [k for k in judged if k["status"] == "fail"]
        status_at_max = "fail" if bad else ("marginal" if any(k["status"] == "marginal" for k in judged) else "pass")
        confirm = [{"label": k["label"], "what": k["what"], "case": titles.get(k["case"], "ข้อกำหนดน้ำหนัก"),
                    "util": k["util"]} for k in sorted(bad, key=lambda k: -k["util"])[:5]]
        if not bad:
            break
        near, pn = (rows1, p1) if abs(p1 - p_max) < abs(p1 / 2 - p_max) else (rows2, p1 / 2)
        p_new, g_new = estimate(rows_c, p_max, near, pn)
        p_new = math.floor(min(p_new, hi, p_max - 10) / 10) * 10 if math.isfinite(p_new) else p_max - 10
        if p_new < lo:
            break
        p_max, gov = max(0.0, p_new), g_new or gov
    title = titles.get(gov["case"], "ข้อกำหนดน้ำหนัก") if gov else ""
    # ชื่อกรณีมีน้ำหนักตามพิกัด (เช่น "ใบละ 1,000 กก.") — ข้างตัวเลขน้ำหนักที่หาได้ ผู้ใช้อ่านเป็นน้ำหนักของจริง: ตัดออก
    title = re.sub(r"\s*(ใบละ\s*)?[\d,]+(\.\d+)?\s*กก\.", "", title).replace("  ", " ").strip()
    worst = max(rows1.values(), key=lambda k: k["util"], default=None)
    return {"payload_max": p_max, "payload_min": math.ceil(lo / 10) * 10 if lo > 0 else 0, "rated": p1,
            "governed": ({"label": gov["label"], "what": gov["what"], "case": title} if gov else None),
            "rated_util": worst["util"] if worst else 0.0, "rated_status": r1["status"],
            "status_at_max": status_at_max if p_max > 0 else "fail", "confirm_fails": confirm,
            "fixed": [{"label": k["label"], "what": k["what"], "value": k["value"], "limit": k["limit"],
                       "unit": k["unit"]} for k in fixed.values()],
            "runs": state["runs"], "seconds": round(time.time() - t0, 1)}


def _scaled(spec: dict, payload: float, rated: float) -> dict:
    """สเปกเดิมที่เปลี่ยนน้ำหนักบรรทุก (พาเลทของหางลากปรับตามสัดส่วน — รวมพาเลทตั้งต้นที่ไม่ได้กรอกมา)"""
    s = body.normalize(copy.deepcopy(spec))
    s["payload_kg"] = payload
    if s.get("pallets") and rated > 0:
        for p in s["pallets"]:
            p["kg"] = float(p["kg"]) * payload / rated
    return s


# ------------------------------------------------------------------ ข้อเสนอทางเลือก (รุ่น 2.17)
def _ask(k: dict) -> dict:
    """เกณฑ์ที่ต้องขอปรับเพื่อให้ข้อกำหนดข้อนี้ผ่านที่ค่าปัจจุบัน: ค่าต่ำสุดที่ต้องได้ และค่าที่เสนอ (ปัดให้มีเผื่อ)

    น้ำหนัก (กก.): เสนอปัดขึ้นทีละ 50 กก. · ร้อยละ (แรงกดลูกบอล): ปัดทีละ 0.5 % ไปทางที่ผ่าน"""
    v, unit = float(k["value"]), k["unit"]
    low = k.get("lower") is not None and v < float(k["lower"])
    cur = float(k["lower"]) if low else float(k["limit"])
    if unit == "%":
        need = math.floor(v * 10 + 1e-9) / 10 if low else math.ceil(v * 10 - 1e-9) / 10
        prop = math.floor(v * 2 + 1e-9) / 2 if low else math.ceil(v * 2 - 1e-9) / 2
    else:
        need = float(math.ceil(v - 1e-9))
        prop = float(math.ceil((v - 1e-9) / 50.0) * 50)
    key = str(k.get("key") or "")
    return {"key": k.get("key") or k["what"], "what": k["what"], "unit": unit, "side": "lower" if low else "upper",
            "equip": key.startswith("cyl_"),
            # แรงกดลูกบอลเป็นศูนย์หรือติดลบ = หัวลากถูกยกขึ้น: ไม่ใช่เกณฑ์ที่ขอปรับได้ ต้องแก้ที่แบบ (ย้ายเพลา / จัดตำแหน่งของ)
            # (รวมค่าบวกที่น้อยจนค่าที่จะเสนอปัดลงเป็น 0 % — ไม่เสนอขีดล่าง 0 %)
            "uplift": key.startswith("ball_") and low and (v <= 0.0 or prop <= 0.0),
            "ball": key.startswith("ball_"),
            "value": v, "limit": cur, "need": need, "propose": prop, "over": abs(v - cur),
            "basis": k.get("basis", "")}


def _prop_row(r: dict, p: float, rated: float) -> dict:
    """สรุปผลคำนวณที่น้ำหนักบรรทุก p: ความแข็งแรง (ไม่ต่อรอง) แยกจากข้อกำหนดน้ำหนัก (ต่อรองได้)"""
    judged = _judged(r)
    titles = {c["key"]: c["title"] for c in r["cases"]}
    struct = [k for k in judged if k["part"] != "rule"]
    worst: dict = {}
    for k in struct:
        if k["status"] == "fail":
            key = (k["part"], check_key(k)[2])
            if key not in worst or k["util"] > worst[key]["util"]:
                worst[key] = k
    top = max(struct, key=lambda k: k["util"], default=None)
    rules = [k for k in judged if k["part"] == "rule"]
    by = {c["key"]: c for c in r["cases"]}
    tr = {}
    if r["kind"] == "trailer" and "trailer" in by.get("empty", {}) and "trailer" in by.get("uniform", {}):
        tr = {"tare_kg": float(by["empty"]["trailer"]["gross_kg"]), "gross_kg": float(by["uniform"]["trailer"]["gross_kg"]),
              "ball": {key: float(by[key]["trailer"]["ball_pct"]) for key in ("empty", "uniform", "pallet")
                       if "trailer" in by.get(key, {})}}
    return {"payload": float(p), "cut_kg": float(rated - p), "cut_pct": 100.0 * (rated - p) / rated if rated else 0.0,
            "struct_ok": not worst, "struct_util": float(top["util"]) if top else 0.0,
            "struct_top": ({"label": top["label"], "what": top["what"], "case": titles.get(top["case"], "")} if top else None),
            "struct_fails": [{"label": k["label"], "what": k["what"], "util": float(k["util"]),
                              "case": titles.get(k["case"], "")} for k in sorted(worst.values(), key=lambda q: -q["util"])[:4]],
            "asks": [_ask(k) for k in rules if k["status"] == "fail"],
            "rules": [{"key": k.get("key") or k["what"], "what": k["what"], "value": float(k["value"]), "limit": float(k["limit"]),
                       "lower": k.get("lower"), "unit": k["unit"], "status": k["status"]} for k in rules],
            **tr}


PROP_RUNS = 8        # จำนวนรอบคำนวณโดยประมาณของข้อเสนอทางเลือก — ใช้แบ่งร้อยละความคืบหน้า


def proposal(spec: dict, cap: dict | None = None, cache: dict | None = None, fixed_design: bool = False,
             budget_s: float = 25.0, progress=None, advised: bool = False) -> dict | None:
    """ข้อเสนอทางเลือกเมื่อแบบ (ที่แก้ดีที่สุดแล้ว) ยังผ่านไม่ครบ — สำหรับเสนอผู้บริหารและปรึกษาลูกค้า

    แยกเกณฑ์เป็นสองพวก: ความแข็งแรง (ความเค้น ระยะยุบ — ไม่เสนอให้ผ่อน) กับข้อกำหนดน้ำหนัก (น้ำหนักเปล่า น้ำหนักรวม
    แรงกดลูกบอล พิกัดรถ พิกัดกระบอก — ตกลงกับลูกค้า/ผู้ผลิตรถได้) แล้วเสนอ:
      ก. ลดน้ำหนักบรรทุกพิกัดจนทุกข้อที่ขึ้นกับน้ำหนักบรรทุกผ่าน (คงเกณฑ์เดิมให้มากที่สุด)
      ข. คงน้ำหนักบรรทุกพิกัด ขอปรับข้อกำหนดน้ำหนักที่เกิน (ทำได้เมื่อความแข็งแรงผ่านที่พิกัดเดิม)
      ค. ลดน้ำหนักบรรทุกเท่าที่ความแข็งแรงต้องการ แล้วขอปรับข้อกำหนดน้ำหนักส่วนที่เหลือ
    ทุกตัวเลือกคำนวณไฟไนต์เอลิเมนต์ยืนยันที่น้ำหนักบรรทุกนั้นจริง · คืน None ถ้าที่พิกัดเดิมไม่มีข้อไม่ผ่าน"""
    t0 = time.time()
    base = body.normalize(spec)
    p1 = float(base["payload_kg"]) or 1000.0
    cache = {} if cache is None else cache

    seen = {"n": 0, "at": None}                          # รอบที่นับแล้ว — ร้อยละไม่ถอยหลังแม้ผลบางรอบมาจากที่คำนวณไว้ก่อน

    def tell(p):
        if progress:
            if p != seen["at"]:
                seen["n"], seen["at"] = seen["n"] + 1, p
            n = seen["n"]
            progress(95.0 * min(n - 1, PROP_RUNS - 1) / PROP_RUNS, f"คำนวณรอบที่ {n}: ลองน้ำหนักบรรทุก {p:,.0f} กก.",
                     95.0 * min(n, PROP_RUNS) / PROP_RUNS)

    def at(p):
        key = round(float(p), 3)
        if key not in cache:
            tell(p)
            r = body.analyze(_scaled(spec, p, p1), detail=False, bounds=False)
            cache[key] = ({(*check_key(k), k["kind"]): k for k in _judged(r)}, r)
        return cache[key][1]

    now = _prop_row(at(p1), p1, p1)
    if now["struct_ok"] and not now["asks"]:
        return None
    def sub(_pct, text, _to=None):                       # รอบของการหาน้ำหนักบรรทุกสูงสุด: ข้อความมีน้ำหนักที่กำลังลอง
        m = re.search(r"([\d,]+(?:\.\d+)?) กก\.", text or "")
        if m:
            tell(float(m.group(1).replace(",", "")))
    cap = cap or capacity(spec, ignore_fixed=True, cache=cache, progress=sub if progress else None)
    p_all = float(cap["payload_max"]) if cap["payload_max"] > 0 and cap["status_at_max"] != "fail" else None
    p_struct, cap_s = p1, None
    if not now["struct_ok"]:
        cap_s = capacity(spec, ignore_fixed=True, cache=cache, only=lambda k: k["part"] != "rule",
                         progress=sub if progress else None)
        p_struct = float(cap_s["payload_max"]) if cap_s["payload_max"] > 0 and cap_s["status_at_max"] != "fail" else None
        if p_struct is not None and p_struct > p1:
            p_struct = p1
    opts, blocked = [], []

    def add(oid, title, p, how):
        row = _prop_row(at(p), p, p1)
        if not row["struct_ok"] or any(abs(o["payload"] - p) < 1e-6 for o in opts):
            return
        stop = [a for a in row["asks"] if a.get("uplift")]
        if stop:                                 # ทางเลือกที่ต้อง "ขอปรับ" ข้อที่ขอไม่ได้ ไม่นับเป็นทางเลือก
            if not any(abs(b["payload"] - p) < 1e-6 for b in blocked):
                blocked.append({"payload": float(p), "title": title, "asks": stop})
            return
        opts.append({"id": oid, "title": title, "how": how, **row})

    if p_all is not None and p_all < p1:
        add("cut", "ลดน้ำหนักบรรทุกพิกัด คงเกณฑ์เดิมให้มากที่สุด", p_all,
            "ลดน้ำหนักบรรทุกพิกัดจนทุกรายการที่ขึ้นกับน้ำหนักบรรทุกผ่าน")
        if opts and opts[-1]["id"] == "cut" and cap.get("governed"):
            opts[-1]["limited_by"] = cap["governed"]
    if now["struct_ok"]:
        add("keep", "คงน้ำหนักบรรทุกพิกัด ขอปรับข้อกำหนดน้ำหนัก", p1,
            "ความแข็งแรงผ่านที่น้ำหนักบรรทุกพิกัดเดิม — ไม่ผ่านเฉพาะข้อกำหนดน้ำหนัก จึงขอปรับเกณฑ์ข้อนั้นแทนการลดน้ำหนักบรรทุก")
    elif p_struct is not None and (p_all is None or p_struct > p_all + 10):
        add("mid", "ลดน้ำหนักบรรทุกเท่าที่ความแข็งแรงต้องการ ขอปรับข้อกำหนดน้ำหนักส่วนที่เหลือ", p_struct,
            "ลดน้ำหนักบรรทุกเฉพาะเท่าที่ทำให้ความแข็งแรงผ่านทุกรายการ แล้วขอปรับข้อกำหนดน้ำหนักที่ยังเกิน")
        if opts and opts[-1]["id"] == "mid" and cap_s and cap_s.get("governed"):
            opts[-1]["limited_by"] = cap_s["governed"]
    # ลำดับ: ขอปรับเกณฑ์น้อยข้อที่สุดก่อน แล้วจึงลดน้ำหนักบรรทุกน้อยที่สุด
    opts.sort(key=lambda o: (len(o["asks"]), o["cut_kg"]))
    for i, o in enumerate(opts):
        o["letter"] = "กขคง"[i]
        o["recommended"] = i == 0
    if opts:
        o = opts[0]
        o["why"] = ("ผ่านทุกเกณฑ์เดิมโดยไม่ต้องขอปรับข้อใด" if not o["asks"] else
                    f'ขอปรับเกณฑ์น้อยข้อที่สุด ({len(o["asks"])} ข้อ)'
                    + (f' และลดน้ำหนักบรรทุก {o["cut_kg"]:,.0f} กก. ({o["cut_pct"]:.1f} %)' if o["cut_kg"] > 0
                       else " โดยไม่ต้องลดน้ำหนักบรรทุก"))
    # ตารางเทียบ: พิกัดเดิม · ทุกตัวเลือก · ค่ากลางระหว่างทาง (ถ้าเวลาคำนวณพอ) — ทุกแถวมาจากการคำนวณจริง
    pts = {round(p1, 3): "พิกัดเดิม"}
    for o in opts:
        pts.setdefault(round(o["payload"], 3), f'ทางเลือก {o["letter"]}')
    for b in blocked:                                    # จุดที่ความแข็งแรงผ่านแต่ติดข้อที่ขอปรับไม่ได้ — ให้เห็นในตาราง
        pts.setdefault(round(b["payload"], 3), "ติดแรงกดลูกบอล")
    lo = min(pts)
    per_run = (time.time() - t0) / max(1, len(cache))
    if lo < p1 - 60 and len(pts) < 5:
        n = min(5 - len(pts), 2)
        if per_run * n <= max(0.0, budget_s - (time.time() - t0)):
            for i in range(1, n + 1):
                step = 50.0 if p1 - lo >= 150 else 10.0
                mid = round((lo + (p1 - lo) * i / (n + 1)) / step) * step
                if all(abs(mid - q) >= 20 for q in pts):
                    pts[round(mid, 3)] = ""
    table = [{"tag": tag, **_prop_row(at(p), p, p1)} for p, tag in sorted(pts.items(), reverse=True)]
    basis = next((k.get("basis") for k in at(p1)["rules"] if k.get("basis")), "")
    # ทางที่ไม่ต้องขอปรับเกณฑ์น้ำหนักเปล่า: ลดน้ำหนักส่วนประกอบบนโครง (เหล็กโครงลดต่อไม่ได้แล้วโดยที่ยังผ่าน)
    tare = next((a for a in now["asks"] if a["key"] == "tare"), None)
    out = {"rated": p1, "design": "แบบที่ผู้ช่วยแก้แล้ว" if fixed_design else "แบบปัจจุบัน", "now": now, "options": opts,
           "table": table, "payload_all": p_all, "payload_struct": p_struct if not now["struct_ok"] else None,
           "payload_min": cap.get("payload_min") or 0,
           "governed": cap.get("governed"), "struct_governed": (cap_s or {}).get("governed"),
           "basis": basis, "weighed": basis == "ชั่งจริง", "kind": base["kind"], "name": base.get("name", ""),
           "tare_cut": float(math.ceil(tare["over"])) if tare and opts else None, "blocked": blocked,
           # fixed_design = ผู้ช่วยแก้แบบแล้ว (มีรายการแก้) · advised = ผู้ช่วยลองแก้แล้ว (อาจแก้ไม่ได้เลย)
           "fixed_design": bool(fixed_design), "advised": bool(advised or fixed_design),
           "runs": len(cache), "seconds": round(time.time() - t0, 1)}
    out["text"] = proposal_text(out)
    return out


def _ask_txt(a: dict) -> str:
    d = 1 if a["unit"] == "%" else 0
    if a.get("equip"):                       # พิกัดกระบอกยก: ไม่ใช่เกณฑ์ที่ขอปรับ — ต้องเปลี่ยนอุปกรณ์
        return (f'{a["what"]}: ต้องใช้ {a["value"]:,.0f} กก. · พิกัดกระบอกเดิม {a["limit"]:,.0f} กก. → เปลี่ยนเป็นกระบอกพิกัดอย่างน้อย '
                f'{a["need"]:,.0f} กก.')
    if a.get("uplift"):                      # หัวลากถูกยกขึ้น: ขอปรับเกณฑ์ไม่ได้
        return (f'{a["what"]}: ได้ {a["value"]:,.{d}f} % (แทบไม่มีแรงกดหรือติดลบ = หัวลากถูกยกขึ้น) — ขอปรับเกณฑ์ไม่ได้ '
                f'ต้องย้ายเพลาหรือจัดตำแหน่งของบรรทุก')
    side = "ขีดล่าง" if a["side"] == "lower" else "เกณฑ์"
    way = "ไม่เกิน" if a["side"] == "lower" else "อย่างน้อย"
    return (f'{a["what"]}: ได้ {a["value"]:,.{d}f} {a["unit"]} · {side}เดิม {a["limit"]:,.{d}f} {a["unit"]} → ขอปรับเป็น{way} '
            f'{a["need"]:,.{d}f} {a["unit"]} (เสนอ {a["propose"]:,.{d}f} {a["unit"]})')


def proposal_text(pr: dict) -> str:
    """ข้อเสนอทางเลือกเป็นข้อความ — วางในไลน์/อีเมล หรือใช้ประกอบการประชุมกับผู้บริหารและลูกค้า"""
    now = pr["now"]
    L = [f'ข้อเสนอทางเลือกน้ำหนักบรรทุกและเกณฑ์ — {pr["name"] or "แบบนี้"} ({pr["design"]})',
         f'น้ำหนักบรรทุกพิกัดปัจจุบัน {pr["rated"]:,.0f} กก. — ยังไม่ผ่าน {len(now["struct_fails"]) + len(now["asks"])} ข้อ:']
    for k in now["struct_fails"]:
        L.append(f'  · ความแข็งแรง: {k["label"]} — {k["what"]} ใช้ไป {body.pct(k["util"])} % ของเกณฑ์ ({k["case"]})')
    for a in now["asks"]:
        d = 1 if a["unit"] == "%" else 0
        L.append(f'  · ข้อกำหนด: {a["what"]} {a["value"]:,.{d}f} {a["unit"]} ({"ต่ำกว่าขีดล่าง" if a["side"] == "lower" else "เกินเกณฑ์"} '
                 f'{a["limit"]:,.{d}f} {a["unit"]} อยู่ {a["over"]:,.{d}f} {a["unit"]})')
    if not pr["options"] and pr.get("blocked"):
        L.append("ยังเสนอทางเลือกไม่ได้ — แรงกดลูกบอลแทบไม่มีหรือติดลบ (หัวลากถูกยกขึ้น) ซึ่งขอปรับเกณฑ์ไม่ได้: "
                 + " · ".join(dict.fromkeys(a["what"] for b in pr["blocked"] for a in b["asks"]))
                 + " — ต้องแก้ที่แบบก่อน (ย้ายเพลา จัดตำแหน่งของบรรทุก หรือให้ผู้ช่วยแก้แบบ)")
    elif not pr["options"]:
        L.append("ลดน้ำหนักบรรทุกหรือปรับข้อกำหนดน้ำหนักอย่างเดียวไม่ทำให้ความแข็งแรงผ่าน — ต้องแก้โครงสร้าง "
                 "(เพิ่มขนาดเหล็กในสต็อก หรือเปลี่ยนแบบ) ก่อนเสนอทางเลือกได้")
    for o in pr["options"]:
        L.append("")
        L.append(f'ทางเลือก {o["letter"]}{" (แนะนำ)" if o["recommended"] else ""} — {o["title"]}')
        L.append(f'  น้ำหนักบรรทุกพิกัด {o["payload"]:,.0f} กก.'
                 + (f' (ลดจากเดิม {o["cut_kg"]:,.0f} กก. = {o["cut_pct"]:.1f} %)' if o["cut_kg"] > 0 else " (เท่าเดิม)"))
        if o.get("gross_kg"):
            L.append(f'  น้ำหนักหางเปล่า {o["tare_kg"]:,.0f} กก. · น้ำหนักรวมบรรทุกเต็ม {o["gross_kg"]:,.0f} กก.')
        if o.get("limited_by"):
            g = o["limited_by"]
            L.append(f'  ตัวจำกัดน้ำหนักบรรทุก: {g["label"]} — {g["what"]}' + (f' ({g["case"]})' if g.get("case") else ""))
        L.append(f'  ความแข็งแรง: ผ่านทุกรายการ (ใช้กำลังสูงสุด {body.pct(o["struct_util"])} % ของเกณฑ์) — คำนวณยืนยันแล้ว')
        if o["asks"]:
            L.append("  เกณฑ์ที่ต้องขอปรับ:")
            L += [f"    · {_ask_txt(a)}" for a in o["asks"]]
        else:
            L.append("  ไม่ต้องขอปรับเกณฑ์ข้อใด")
        if o.get("why"):
            L.append(f'  เหตุที่แนะนำ: {o["why"]}')
    if pr.get("tare_cut"):
        L.append("")
        L.append(f'ทางที่ไม่ต้องขอปรับเกณฑ์น้ำหนักหางเปล่า: ลดน้ำหนักส่วนประกอบบนโครง (ตู้ อุปกรณ์ ส่วนที่ไม่ใช่โครงรับแรง) ลงอย่างน้อย '
                 f'{pr["tare_cut"]:,.0f} กก.'
                 + (" — เหล็กโครงลดต่อไม่ได้แล้วโดยที่ความแข็งแรงยังผ่าน" if pr.get("fixed_design") else ""))
    if not pr.get("advised") and (not now["struct_ok"] or not pr["options"]):
        L.append("")
        L.append("ข้อควรระวัง: ข้อเสนอนี้คิดจากแบบที่ยังไม่ได้ให้ผู้ช่วยแก้ด้วยเหล็กในสต็อก — "
                 "เมื่อแก้แบบก่อน น้ำหนักบรรทุกที่เสนอได้อาจสูงขึ้น")
    L.append("")
    L.append("หมายเหตุ: " + ("น้ำหนักอ้างอิงใบชั่งจริง" if pr["weighed"] else
                             "น้ำหนักเป็นค่าประมาณจากโมเดล (ยังไม่ชั่ง) — ชั่งของจริงก่อนตกลงตัวเลขสุดท้าย")
             + " · เกณฑ์ความแข็งแรง (ความเค้น ระยะยุบ) ไม่เสนอให้ผ่อน · ตัวเลขที่เสนอปัดให้มีเผื่อ ค่าต่ำสุดที่ต้องได้อยู่หน้าวงเล็บ")
    return "\n".join(L)


# ------------------------------------------------------------------ แก้แบบให้ผ่านด้วยเหล็กในสต็อก
def _xy(where: str) -> tuple[float, float]:
    out = {}
    for tok in str(where).split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            try:
                out[k] = float(v)
            except ValueError:
                pass
    return out.get("x", math.nan), out.get("y", math.nan)


def _beam_path(spec: dict, part: str, where: str = ""):
    """ตำแหน่งในสเปกของหน้าตัดที่ตรงกับชิ้นส่วนในผลตรวจ (คานขอบและคันลากมีหลายหน้าตัดในกลุ่มเดียว)"""
    x, y = _xy(where)
    L, W = float(spec["L"]), float(spec["W"])
    if part == "cross":
        return ("cross", "sec")
    if part == "rail":
        return ("rails", "sec")
    if part == "spine":
        return ("spine", "sec") if (spec.get("spine") or {}).get("sec") else None
    if part == "edge":
        e = spec.get("edge") or {}
        if not (abs(y) >= W / 2 - 1) and not math.isnan(y):
            key = "front" if x < L / 2 else "rear"
            if e.get(key):
                return ("edge", key)
        return ("edge", "sec") if e.get("sec") else next((("edge", k) for k in ("front", "rear") if e.get(k)), None)
    if part == "cyl":
        return ("lift", "cyl_sec") if (spec.get("lift") or {}).get("cyl_sec") else None
    if part == "drawbar":
        t = spec.get("tow") or {}
        if t.get("cross") and abs(x - float(t.get("attach_x", -1))) < 1:
            return ("tow", "cross")
        return ("tow", "drawbar") if t.get("drawbar") else None
    if part == "top":
        if x < 1 and (spec.get("front") or {}).get("top"):
            return ("front", "top")
        return ("sides", "top") if (spec.get("sides") or {}).get("top") else None
    if part == "post":
        return ("sides", "post") if (spec.get("sides") or {}).get("post") else None
    return None


PATH_LABEL = {("cross", "sec"): "คานขวาง/กระดูกรองพื้น", ("rails", "sec"): "คานยาว", ("spine", "sec"): "คานกลางใต้พื้น",
              ("edge", "sec"): "คานขอบข้าง", ("edge", "front"): "คานขอบหน้า", ("edge", "rear"): "คานขอบท้าย",
              ("lift", "cyl_sec"): "คานรับหัวกระบอก", ("tow", "drawbar"): "คันลาก", ("tow", "cross"): "คานขวางรับคันลาก",
              ("sides", "top"): "ขอบบนฝาข้าง", ("front", "top"): "ขอบบนหน้าโปร", ("sides", "post"): "เสาฝาข้าง"}
PATH_GROUP = {("cross", "sec"): "cross", ("rails", "sec"): "rail", ("spine", "sec"): "spine", ("edge", "sec"): "edge",
              ("edge", "front"): "edge", ("edge", "rear"): "edge", ("lift", "cyl_sec"): "cyl", ("tow", "drawbar"): "drawbar",
              ("tow", "cross"): "drawbar", ("sides", "top"): "top", ("front", "top"): "top", ("sides", "post"): "post"}
HOW = {"replace": "เปลี่ยนเป็น", "under": "เชื่อมเสริมใต้ท้องตลอดแนว", "beside": "เชื่อมประกบข้างตลอดแนว"}


def _name(text) -> str:
    c = _sec(text)
    return c.name if c else str(text)


def _room(spec: dict, path: tuple, cur) -> float:
    """ความลึกสูงสุดที่ยอมให้ของชิ้นนั้น (มม.) — คานยาวและคันลากลึกได้มาก ชิ้นใต้พื้นลึกได้จำกัด"""
    rail = _sec(spec["rails"]["sec"])
    flush = not spec["rails"].get("stacked", True)
    if path in (("cross", "sec"), ("spine", "sec")) and flush and rail:
        return max(cur.h + 50.0, rail.h)
    if path == ("lift", "cyl_sec") and rail:             # ขวางระหว่างคานยาว: ลึกเกินคานยาวต่อชนไม่ได้
        return max(cur.h, min(cur.h + 50.0, rail.h))
    if path[0] in ("sides", "front"):
        return cur.h + 25.0
    return cur.h + 50.0


def _length(spec: dict, path: tuple) -> float:
    """ความยาวโดยประมาณของชิ้นนั้น (มม.) ใช้ตัดสินว่าพับเองได้ไหม"""
    L, W = float(spec["L"]), float(spec["W"])
    if path in (("cross", "sec"), ("edge", "front"), ("edge", "rear"), ("front", "top")):
        return W
    if path in (("lift", "cyl_sec"), ("tow", "cross")):
        return float(spec["rails"]["spacing"])
    if path == ("tow", "drawbar"):
        t = spec["tow"]
        return math.hypot(float(t.get("attach_x", 0)) - float(t["coupling_x"]), float(spec["rails"]["spacing"]) / 2)
    if path == ("sides", "post"):
        return float(spec["sides"]["h"])
    return L


def _part_util(res: dict, part: str) -> tuple[float, float]:
    us = max((k["util"] for k in _judged(res) if k["part"] == part and k["kind"] == "stress"), default=0.0)
    ud = max((k["util"] for k in _judged(res) if k["part"] == part and k["kind"] == "defl"), default=0.0)
    return us, ud


def _group_kg(res: dict, group: str) -> float:
    return next((g["kg"] for g in res["mass"]["groups"] if g["group"] == group), 0.0)


def _cross_x(spec: dict) -> list:
    return body._cross_positions(spec)


# ---------------------------------------------------------------- ใบสั่งงานสำหรับช่าง
def _members(spec: dict, path: tuple) -> tuple[int, float, str]:
    """ชิ้นของตำแหน่งนั้นในแบบ: (จำนวนท่อน, ความยาวต่อท่อน มม., อยู่ตรงไหน)"""
    L, W = float(spec["L"]), float(spec["W"])
    xs = lambda v: " · ".join(f"{float(x):,.0f}" for x in v)
    if path == ("cross", "sec"):
        x = _cross_x(spec)
        return len(x), W, f"ขวางใต้พื้น ที่ระยะจากหน้า {xs(x)} มม."
    if path == ("rails", "sec"):
        r = spec["rails"]
        a, b = float(r.get("x0", 0)), float(r.get("x1", L))
        return 2, b - a, (f'ตามยาว ซ้าย-ขวา ห่างกัน {float(r["spacing"]):,.0f} มม. (กึ่งกลางถึงกึ่งกลาง)'
                          + (f" ช่วง {a:,.0f}–{b:,.0f} มม. จากหน้า" if a > 1 or b < L - 1 else ""))
    if path == ("spine", "sec"):
        return 1, L, "ตามยาว แนวกึ่งกลางใต้พื้น"
    if path == ("edge", "sec"):
        return 2, L, "ขอบพื้นซ้ายและขวา ตลอดความยาว"
    if path in (("edge", "front"), ("edge", "rear")):
        return 1, W, "ขอบพื้นด้านหน้า" if path[1] == "front" else "ขอบพื้นด้านท้าย"
    if path == ("sides", "top"):
        return 2, L, "ขอบบนฝาข้าง ซ้ายและขวา"
    if path == ("front", "top"):
        return 1, W, "ขอบบนหน้าโปร"
    if path == ("sides", "post"):
        sd = spec["sides"]
        n = max(1, round(L / float(sd.get("post_pitch") or L))) + 1
        return 2 * n, float(sd["h"]), f'เสาฝาข้าง ข้างละ {n} ต้น ห่างกันราว {L / (n - 1):,.0f} มม.'
    if path == ("lift", "cyl_sec"):
        return 1, _length(spec, path), f'ขวางระหว่างคานยาว ที่ระยะจากหน้า {float(spec["lift"]["cyl_x"]):,.0f} มม. (แนวหัวกระบอก)'
    if path == ("tow", "drawbar"):
        t = spec["tow"]
        return 2, _length(spec, path), (f'คันลากซ้าย-ขวา จากหัวลากถึงคานยาวที่ระยะ {float(t.get("attach_x", 0)):,.0f} มม. จากหน้าตู้'
                                         + (" (คานกลางคันลากใช้หน้าตัดเดียวกัน วัดความยาวจากงานจริง)" if t.get("tongue") else ""))
    if path == ("tow", "cross"):
        return 1, _length(spec, path), f'ขวางใต้คานยาว ที่ระยะจากหน้าตู้ {float(spec["tow"].get("attach_x", 0)):,.0f} มม.'
    return 1, _length(spec, path), ""


def _pieces(text) -> list[tuple[str, float, float]]:
    """ชิ้นของหน้าตัด [(ข้อความ, dy, dz)] — ตำแหน่งเยื้องเป็นส่วนหนึ่งของชิ้น (ชิ้นขนาดเดียวกันคนละตำแหน่ง = คนละชิ้น)"""
    t = str(text)
    if "+" not in t:
        return [(_norm(t), 0.0, 0.0)]
    return [(_norm(p), round(dy, 2), round(dz, 2)) for p, dy, dz in sx._split(t)]


def _pos(dy: float, dz: float) -> str:
    """ตำแหน่งของชิ้นในหน้าตัดประกอบ เทียบศูนย์ชิ้นหลัก (ชิ้นแรก) — ให้ช่างเชื่อมตรงที่โปรแกรมคำนวณ"""
    out = []
    if dz < -1e-6:
        out.append(f"ศูนย์ชิ้นต่ำกว่าศูนย์ชิ้นหลัก {-dz:g} มม.")
    elif dz > 1e-6:
        out.append(f"ศูนย์ชิ้นสูงกว่าศูนย์ชิ้นหลัก {dz:g} มม.")
    if abs(dy) > 1e-6:
        out.append(f"เยื้องข้างจากศูนย์ชิ้นหลัก {abs(dy):g} มม. (ดูรูปหน้าตัดในโปรแกรม)")
    return " · ".join(out) or "ชิ้นหลัก"


def worklist(before: dict, after: dict) -> dict:
    """รายการตัดเหล็กและตำแหน่งของสิ่งที่ผู้ช่วยเปลี่ยน — ให้ช่างทำงานได้โดยไม่ต้องเปิดโปรแกรม

    ความยาวเป็นความยาวในโมเดล (วัดถึงแนวกึ่งกลางชิ้นที่ต่อกัน) ยังไม่หักหรือเผื่อรอยต่อ ช่างต้องวัดจากงานจริงก่อนตัด
    """
    rows = []

    def add(part, action, sec, qty, length, where, kg_m=None, kg=None, note="", full=None):
        c = _sec(sec) if kg_m is None and sec else None
        kg_m = c.A * RHO * 1000 if c else kg_m
        total = qty * length / 1000
        row = {"part": part, "action": action, "sec": (sx.describe(sec)["label"] if c else sec) or "", "code": sec if c else "",
               "qty": qty, "len": round(length), "total_m": round(total, 2),
               "kg": round(kg if kg is not None else (kg_m or 0) * total, 1), "where": where, "note": note}
        if full and "+" in str(full):            # รหัสหน้าตัดประกอบทั้งชุดตามที่โปรแกรมคำนวณ
            row["full"] = str(full)
        rows.append(row)

    for path, label in PATH_LABEL.items():
        old = (before.get(path[0]) or {}).get(path[1])
        new = (after.get(path[0]) or {}).get(path[1])
        if not new or old == new:
            continue
        qty, length, where = _members(after, path)
        po, pn = _pieces(old) if old else [], _pieces(new)
        kept = bool(old) and all(q in pn for q in po) and len(pn) > len(po)
        if kept or len(pn) == 1 and len(po) <= 1:
            # เสริมชิ้นใหม่เข้ากับของเดิมที่คงไว้ทั้งหมด · หรือหน้าตัดชิ้นเดียวเปลี่ยนเป็นชิ้นเดียว
            rest = list(po)
            for q in pn:
                if q in rest:
                    rest.remove(q)
                    continue
                add(label, "เชื่อมเสริมเข้ากับชิ้นเดิม (ไม่รื้อของเดิม)" if kept else ("เปลี่ยนชิ้นเดิมเป็น" if old else "เพิ่มชิ้นใหม่"),
                    q[0], qty, length, where + (f" · {_pos(q[1], q[2])}" if len(pn) > 1 else ""),
                    note="เชื่อมตลอดแนว" if kept else "", full=new)
            continue
        # หน้าตัดประกอบที่เปลี่ยน: ทีละชิ้นพร้อมตำแหน่ง · ชิ้นเดิมที่อยู่ตำแหน่งเดิมไม่ต้องสั่งเหล็ก · ชิ้นเดิมที่ไม่ใช้แล้วบอกให้ถอด
        rest = list(po)
        for i, q in enumerate(pn, 1):
            pos = f"{where} · {_pos(q[1], q[2])}"
            if q in rest:
                rest.remove(q)
                add(label, f"คงชิ้นเดิม — ชิ้นที่ {i}/{len(pn)} ของหน้าตัดใหม่" if len(pn) > 1 else "คงชิ้นเดิม", q[0], qty, length, pos, kg=0.0,
                    note="ไม่ต้องสั่งเหล็กเพิ่ม", full=new)
            else:
                add(label, f"หน้าตัดใหม่ ชิ้นที่ {i}/{len(pn)}" if len(pn) > 1 else "เปลี่ยนชิ้นเดิมเป็น", q[0], qty, length, pos,
                    note="เชื่อมตลอดแนวกับชิ้นอื่นของหน้าตัด" if len(pn) > 1 else "", full=new)
        for q in rest:
            add(label, "ไม่ใช้แล้ว — ถอดออก", q[0], qty, length, f"{where} · ของเดิม: {_pos(q[1], q[2])}", kg=0.0,
                note="ไม่นับเป็นเหล็กที่ต้องสั่ง", full=new)
    x0, x1 = _cross_x(before), _cross_x(after)
    new_x = [x for x in x1 if all(abs(x - y) > 1 for y in x0)]
    moved = [x for x in x0 if all(abs(x - y) > 1 for y in x1)]
    if new_x and before["cross"]["sec"] == after["cross"]["sec"]:
        if moved:                                # แบบใหม่: คานขวางจัดใหม่ทั้งชุด ระยะเท่ากัน
            gaps = [b - a for a, b in zip(x1, x1[1:])]
            add("คานขวาง/กระดูกรองพื้น", f"วางคานขวางทั้งชุดใหม่ ห่างเท่ากันทุก {min(gaps):,.0f} มม.", after["cross"]["sec"], len(x1),
                float(after["W"]), "ที่ระยะจากหน้า " + " · ".join(f"{x:,.0f}" for x in x1) + " มม.",
                note=f"แทนชุดเดิม {len(x0)} เส้น — ทำจิ๊กระยะเดียว")
            new_x = list(x1)
        else:
            add("คานขวาง/กระดูกรองพื้น", "เพิ่มคานขวาง ขนาดเดียวกับของเดิม", after["cross"]["sec"], len(new_x), float(after["W"]),
                "แทรกที่ระยะจากหน้า " + " · ".join(f"{x:,.0f}" for x in new_x) + " มม.")
    L, W = float(after["L"]), float(after["W"])
    walls = [(("floor", "t"), "แผ่นพื้น", 1, L, W, "เต็มพื้น"),
             (("sides", "t"), "แผ่นฝาข้าง", 2, L, float((after.get("sides") or {}).get("h") or 0), "ซ้ายและขวา"),
             (("front", "t"), "แผ่นหน้าโปร", 1, W, float((after.get("front") or {}).get("h") or 0), "ด้านหน้า")]
    for (g, k), label, qty, a, b, where in walls:
        t0, t1 = (before.get(g) or {}).get(k), (after.get(g) or {}).get(k)
        if t1 and t0 and abs(float(t1) - float(t0)) > 1e-6:
            add(label, "เปลี่ยนแผ่นเป็น", f"เหล็กแผ่นหนา {float(t1):g} มม. ขนาด {a:,.0f} × {b:,.0f} มม.", qty, a, where,
                kg=qty * a * b * float(t1) * RHO, note=f"ของเดิมหนา {float(t0):g} มม.")
    moves = []
    if after.get("tow") and before.get("tow") and abs(float(after["tow"]["axle_x"]) - float(before["tow"]["axle_x"])) > 1:
        a, b = float(before["tow"]["axle_x"]), float(after["tow"]["axle_x"])
        moves.append(f'ย้ายศูนย์ชุดเพลาจาก {a:,.0f} เป็น {b:,.0f} มม. จากหน้าตู้ ({"ไปทางท้าย" if b > a else "ไปทางหน้า"} {abs(b - a):,.0f} มม.)')
    plan = {"L": L, "W": W, "cross": [round(x) for x in x1], "new": [round(x) for x in new_x],
            "rails": float(after["rails"]["spacing"]), "x0": float(after["rails"].get("x0", 0)),
            "x1": float(after["rails"].get("x1", L))}
    return {"rows": rows, "moves": moves, "plan": plan, "total_kg": round(sum(r["kg"] for r in rows), 1)}


# ---------------------------------------------------------------- คำอธิบายทางแก้สำหรับผู้ใช้และผู้เขียนแบบ (2.15)
def _why_plain(step: dict) -> str:
    """ปัญหาของรายการตรวจเป็นภาษาคน — ทำไมต้องแก้"""
    part, _, key = str(step.get("id", "")).partition("|")
    what = str(step.get("what", ""))
    label = what.split(" — ")[0]
    if key.startswith("ball"):
        lo, hi = step.get("lower"), step.get("limit")
        rng = f" (เกณฑ์ {lo:g}–{hi:g} % ของน้ำหนักรวม)" if lo is not None and hi is not None else ""
        return ("แรงกดลูกบอล = น้ำหนักที่หัวลากกดลงบนลูกบอลของรถลาก" + rng + " · น้อยไปหรือติดลบ = หัวลากถูกยก "
                "หางส่ายและหลุดจากลูกบอลได้ · มากไป = ท้ายรถลากยุบ พวงมาลัยเบา")
    if key == "tail_drop":
        return ("ท้ายหางตกเมื่อบรรทุก (ปลายท้ายยุบลงจากแนวหัวลาก–เพลา) มากเกินเกณฑ์ — ท้ายต่ำจนเสี่ยงครูดพื้น "
                "และบอกว่าคานยาวช่วงท้ายเพลาแข็งไม่พอ")
    if key == "floor_sag":
        return "แผ่นพื้นยุบเป็นแอ่งระหว่างคานขวางมากเกินเกณฑ์ — ช่องระหว่างคานกว้างไป หรือแผ่นพื้นบางไป"
    if key in ("tare", "gross") or part == "rule" and "น้ำหนัก" in what:
        return f"{what.split(' — ')[-1]} เกินเกณฑ์ที่ตั้งไว้ในข้อกำหนด"
    unit = step.get("unit", "")
    if unit == "MPa" or key in ("beam", "vm"):
        return (f"{label}: ความเค้นเกินค่าที่ยอมให้ (จุดคราก ÷ ค่าความปลอดภัย) — ชิ้นรับแรงดัดไม่พอ "
                "ใช้ไปนาน ๆ อาจโก่งค้างหรือร้าวที่รอยเชื่อม")
    if unit == "มม.":
        return f"{label}: แอ่น/ยุบมากเกินเกณฑ์ — ชิ้นแข็งไม่พอ"
    return f"{what} เกินเกณฑ์"


def _at(x: float, L: float) -> str:
    """ตำแหน่งตามยาวเทียบกึ่งกลางความยาวพื้น"""
    off = x - L / 2
    return "ตรงกึ่งกลางความยาวพื้น" if abs(off) < 1 else f'{"หลัง" if off > 0 else "หน้า"}กึ่งกลางความยาวพื้น {abs(off):,.0f} มม.'


def _piece_where(dy: float, dz: float) -> str:
    """ตำแหน่งชิ้นเสริมเทียบชิ้นหลัก เป็นคำที่ช่างและผู้เขียนแบบเข้าใจ"""
    if dz < -1e-6 and abs(dy) < 1e-6:
        return f"เชื่อมใต้ท้องชิ้นหลักตลอดแนว (ศูนย์ชิ้นเสริมต่ำกว่าศูนย์ชิ้นหลัก {-dz:g} มม.)"
    if dz > 1e-6 and abs(dy) < 1e-6:
        return f"เชื่อมบนชิ้นหลักตลอดแนว (ศูนย์ชิ้นเสริมสูงกว่าศูนย์ชิ้นหลัก {dz:g} มม.)"
    if abs(dz) < 1e-6 and abs(dy) > 1e-6:
        return f"ประกบข้างชิ้นหลักตลอดแนว (ศูนย์สองชิ้นห่างกันด้านข้าง {abs(dy):g} มม.)"
    return _pos(dy, dz)


def explain(key, change: dict, start: dict, cur: dict, rows: list | None = None, rng: dict | None = None,
            retro: bool = False) -> dict:
    """รายละเอียดของทางแก้หนึ่งข้อ: ทำอะไร ที่ไหน (ระยะอ้างอิงที่วัดได้) ทำไม และตรวจอย่างไร

    ระยะตามยาว (x) วัดจากขอบหน้าของพื้น (ด้านหัวลาก/หัวรถ) ไปทางท้าย — ตรงกับระยะในฟอร์มและใบสั่งงาน"""
    L, W = float(cur["L"]), float(cur["W"])
    what, where, check, draw = "", [], "", None
    if key == ("tow", "axle_x"):
        t0, t1 = start["tow"], cur["tow"]
        a0, a1 = float(t0["axle_x"]), float(t1["axle_x"])
        xc, dx = float(t1.get("coupling_x", 0)), float(t1.get("hanger_dx", 0))
        what = (f'{"ตัดย้าย" if retro else "ย้าย"}ชุดเพลาทั้งชุด (เพลา ล้อ แหนบ หูแหนบ) {"ไปทางท้าย" if a1 > a0 else "มาทางหน้า"} {abs(a1 - a0):,.0f} มม.')
        where = [f"ศูนย์ชุดเพลาใหม่ห่างขอบหน้าพื้น {a1:,.0f} มม. (เดิม {a0:,.0f} มม.)",
                 f"= {_at(a1, L)} (พื้นยาว {L:,.0f} มม. กึ่งกลางอยู่ที่ {L / 2:,.0f} มม.) · เดิม {_at(a0, L)}",
                 f"ห่างขอบท้ายพื้น {L - a1:,.0f} มม. · ห่างลูกบอลหัวลาก {a1 - xc:,.0f} มม. (เดิม {a0 - xc:,.0f} มม.)"]
        if dx > 0:
            where.append(f"หูแหนบหน้าที่ {a1 - dx:,.0f} มม. · หูแหนบหลังที่ {a1 + dx:,.0f} มม. จากขอบหน้าพื้น "
                         f"(เดิม {a0 - dx:,.0f} / {a0 + dx:,.0f}) — ระยะหูแหนบจากศูนย์เพลา {dx:,.0f} มม. เท่าเดิม")
        draw = {"type": "axle", "L": L, "a0": a0, "a1": a1, "xc": xc, "dx": dx, "attach": float(t1.get("attach_x", 0))}
        if rng and rng["ok"]:
            draw.update(lo=rng["lo"], hi=rng["hi"])
            where.append(f'ช่วงที่แรงกดลูกบอลอยู่ในเกณฑ์ {rng["pmin"]:g}–{rng["pmax"]:g} % ทุกกรณี (หางเปล่า บรรทุกเต็ม พาเลท): ศูนย์ชุดเพลา '
                         f'{rng["lo"]:,.0f}–{rng["hi"]:,.0f} มม. จากขอบหน้าพื้น — ถ้าต้องขยับหลบโครงหรือล้อ ให้อยู่ในช่วงนี้แล้ววิเคราะห์ยืนยัน'
                         + (" (ค่าประมาณ: หูแหนบสองจุดรับแยกกัน)" if rng.get("approx") else ""))
        where.append("หัวลาก คันลาก และตำแหน่งวางของ (พาเลท) อยู่ที่เดิม · ถ้าเดิมมีคานรับหูแหนบ ต้องย้ายตามหรือเพิ่มคานรับที่ตำแหน่งใหม่")
        if retro:
            where.append("งานที่ผลิตแล้ว: ตัดรอยเชื่อมหูแหนบเดิมออก เจียรผิวคานยาวให้เรียบโดยไม่กินเนื้อคาน แล้วเชื่อมหูแหนบที่ตำแหน่งใหม่ "
                         "(ใช้หูแหนบเดิมได้ถ้าไม่เสียรูป) · ย้ายบังโคลน สายไฟ และสายเบรกตาม")
        ru = cur.get("rules") or {}
        check = (f'วัดจากขอบหน้าพื้นด้านหัวลากไปถึงกึ่งกลางชุดเพลาตามแนวยาว ให้ได้ {a1:,.0f} มม. · หลังประกอบ ชั่งแรงกดลูกบอลใต้หัวลาก '
                 f'ตอนหางเปล่าและตอนบรรทุก ต้องได้ {float(ru.get("ball_min", body.BALL_MIN)):g}–{float(ru.get("ball_max", body.BALL_MAX)):g} % '
                 f'ของน้ำหนักรวม · วัดเส้นทแยงจากลูกบอลถึงปลายเพลาซ้ายและขวาให้เท่ากัน (เพลาตั้งฉากแนวลาก)'
                 + (" · ตรวจรอยเชื่อมหูแหนบใหม่ให้เต็มตลอดแนว" if retro else ""))
    elif key in PATH_LABEL:
        old, new = start[key[0]][key[1]], cur[key[0]][key[1]]
        qty, length, loc = _members(cur, key)
        d0, d1 = sx.describe(old)["label"], sx.describe(new)["label"]
        po, pn = _pieces(old), _pieces(new)
        kept = all(q in pn for q in po) and len(pn) > len(po)
        what = (f"เชื่อมเหล็กเสริมเข้ากับ{PATH_LABEL[key]}เดิม (ไม่รื้อของเดิม)" if kept
                else f"เปลี่ยน{PATH_LABEL[key]}จาก {d0} เป็น {d1}")
        where = [f"{qty} ท่อน ยาวท่อนละราว {length:,.0f} มม. — {loc}"]
        if len(pn) > 1:
            rest = list(po)
            for i, q in enumerate(pn, 1):
                lab = sx.describe(q[0])["label"]
                if q in rest:
                    rest.remove(q)
                    where.append(f"ชิ้นที่ {i}: {lab} — {'ชิ้นหลัก ' if i == 1 else ''}คงชิ้นเดิม")
                else:
                    where.append(f"ชิ้นที่ {i}: {lab} — " + ("ชิ้นหลัก" if i == 1 and abs(q[1]) + abs(q[2]) < 1e-6
                                                             else _piece_where(q[1], q[2])))
            for q in rest:
                where.append(f"ชิ้นเดิม {sx.describe(q[0])['label']} ไม่ใช้แล้ว — ถอดออก")
        qo = [(q["kind"], tuple(sorted(q["dims"].items())), q["dy"], q["dz"]) for q in sx.describe(old)["pieces"]]
        pcs = []
        for q in sx.describe(new)["pieces"]:
            sig = (q["kind"], tuple(sorted(q["dims"].items())), q["dy"], q["dz"])
            pcs.append({**q, "kept": sig in qo})
            if sig in qo:
                qo.remove(sig)
        draw = {"type": "section", "old": sx.describe(old)["pieces"], "new": pcs}
        c0, c1 = _sec(old), _sec(new)
        if c0 and c1 and c1.h > c0.h + 1:
            where.append(f"ความลึกรวมเพิ่มจาก {c0.h:g} เป็น {c1.h:g} มม. (+{c1.h - c0.h:g}) — ตรวจระยะห่างกับแชสซี ล้อ และแหนบ")
        check = "ตรวจขนาดและความหนาเหล็กก่อนเชื่อม (วัดจริงหรือดูใบเซอร์) · เชื่อมตลอดแนวตามแบบ · ความยาวให้วัดจากงานจริงก่อนตัด"
    elif key == ("cross", "x"):
        x0, x1 = _cross_x(start), _cross_x(cur)
        new_x = [x for x in x1 if all(abs(x - y) > 1 for y in x0)]
        moved = [x for x in x0 if all(abs(x - y) > 1 for y in x1)]
        gaps = [b - a for a, b in zip(x1, x1[1:])]
        what = change.get("how") or f"คานขวาง {len(x0)} → {len(x1)} เส้น"
        resized = _norm(start["cross"]["sec"]) != _norm(cur["cross"]["sec"])      # ขนาดคานขวางถูกเปลี่ยนในอีกข้อหนึ่งด้วย
        size = sx.describe(cur["cross"]["sec"])["label"]
        if resized:
            what = what.replace("ขนาดเดิม", f"ขนาดใหม่ {size}")
        where = [f"คานขวาง {len(x1)} เส้น (เดิม {len(x0)}) ยาวเส้นละ {W:,.0f} มม. "
                 + (f"ทุกเส้นใช้ขนาดใหม่ {size} (ตามข้อ คานขวาง/กระดูกรองพื้น)" if resized else f"ขนาดเดิม {size}"),
                 "ศูนย์คานห่างขอบหน้าพื้น: " + " · ".join(f"{x:,.0f}" for x in x1) + " มม."]
        if new_x and not moved:
            where.append("เส้นที่เพิ่ม (แทรกในช่องเดิม): " + " · ".join(f"{x:,.0f}" for x in new_x) + " มม.")
        elif moved:
            where.append(f"จัดใหม่ทั้งชุด ระยะห่างเท่ากัน — เส้นเดิมที่ " + " · ".join(f"{x:,.0f}" for x in x0) + " มม. ไม่ใช้ตำแหน่งเดิม")
        if gaps:
            where.append(f"ระยะห่างศูนย์ถึงศูนย์ {min(gaps):,.0f}" + (f"–{max(gaps):,.0f}" if max(gaps) - min(gaps) > 1 else "")
                         + " มม. (เดิมช่องกว้างสุด " + f"{max(b - a for a, b in zip(x0, x0[1:])):,.0f} มม.)")
        draw = {"type": "plan", "L": L, "W": W, "old": [round(x) for x in x0], "cross": [round(x) for x in x1],
                "new": [round(x) for x in (x1 if moved else new_x)], "rails": float(cur["rails"]["spacing"]),
                "x0": float(cur["rails"].get("x0", 0)), "x1": float(cur["rails"].get("x1", L))}
        check = "วัดจากขอบหน้าพื้นถึงกึ่งกลางคานแต่ละเส้น · ใช้จิ๊กระยะเดียวกันทั้งชุด · เชื่อมแผ่นพื้นกับคานใหม่ตามแบบเดิม"
    elif key == ("floor", "t") or key in SHELL_PATH.values():
        g, k = key
        t0, t1 = float(start[g][k]), float(cur[g][k])
        name = {"floor": "แผ่นพื้น", "sides": "แผ่นฝาข้าง", "front": "แผ่นหน้าโปร"}.get(g, g)
        size = {"floor": f"เต็มพื้น {L:,.0f} × {W:,.0f} มม.",
                "sides": f"ซ้ายและขวา ยาว {L:,.0f} สูง {float((cur.get('sides') or {}).get('h') or 0):,.0f} มม.",
                "front": f"ด้านหน้า กว้าง {W:,.0f} สูง {float((cur.get('front') or {}).get('h') or 0):,.0f} มม."}.get(g, "")
        what = f"เปลี่ยน{name}จากหนา {t0:g} เป็น {t1:g} มม."
        where = [size + " (ต่อแผ่นตามขนาดแผ่นที่มี รอยต่อให้อยู่บนคาน)"]
        check = f"วัดความหนาแผ่นก่อนใช้ (ต้องได้ {t1:g} มม. ไม่บางกว่า) · เชื่อมกับคานตามแบบเดิม"
    elif key == ("sides", "post_pitch"):
        what = f'เพิ่มเสาฝาข้าง: ระยะเสา {change.get("from", "")} → {change.get("to", "")}'
        qty, length, loc = _members(cur, ("sides", "post"))
        where = [f"{loc} · เสาสูง {length:,.0f} มม."]
        check = "วัดระยะเสาจากขอบหน้าพื้น ให้ห่างเท่ากัน"
    else:
        what = f'{change.get("how", "")} {change.get("to", "")}'.strip()
    why = list(dict.fromkeys(_why_plain(st) for st in change.get("steps", []))) or \
        ([] if change.get("kind") != "trim" else [change.get("why", "")])
    kg = round(sum(r["kg"] for r in rows or []), 1)
    return {"what": what, "where": where, "why": why, "check": check, "rows": rows or [], "kg": kg, "draw": draw}


def _rows_for(key, work: dict | None) -> list:
    """แถวในรายการตัดเหล็กที่เป็นของทางแก้ข้อนี้"""
    if not work:
        return []
    if key == ("cross", "x"):
        return [r for r in work["rows"] if r["part"] == "คานขวาง/กระดูกรองพื้น" and "คานขวาง" in r["action"]]
    if key in PATH_LABEL:
        return [r for r in work["rows"] if r["part"] == PATH_LABEL[key] and not (key == ("cross", "sec") and "คานขวาง" in r["action"])]
    name = {("floor", "t"): "แผ่นพื้น", ("sides", "t"): "แผ่นฝาข้าง", ("front", "t"): "แผ่นหน้าโปร"}.get(key)
    return [r for r in work["rows"] if r["part"] == name] if name else []


def designer_text(spec: dict, res: dict) -> str:
    """ข้อความสรุปทางแก้สำหรับส่งผู้เขียนแบบ/ช่าง (คัดลอกไปวางในไลน์หรืออีเมลได้)"""
    out = [f'ผู้ช่วย RRS CAE — {"เสริมของที่ผลิตแล้ว" if res.get("mode") == "retrofit" else "แก้แบบให้ผ่าน"}'
           + (f' · {spec.get("name")}' if spec.get("name") else ""),
           f'ผล ก่อนแก้: ไม่ผ่าน {res["before"]["fails"]} รายการ → หลังแก้: ไม่ผ่าน {res["after"]["fails"]} รายการ · '
           f'น้ำหนักโครง {res["before"]["body_kg"]:,.0f} → {res["after"]["body_kg"]:,.0f} กก.',
           f'ระยะตามยาววัดจากขอบหน้าของพื้น (ด้าน{"หัวลาก" if spec.get("kind") == "trailer" else "หัวรถ"}) ไปทางท้าย', ""]
    final = {x["id"]: x for x in res.get("items", [])}
    for i, c in enumerate(res["changes"], 1):
        d = c.get("detail") or {}
        out.append(f'{i}. {c["part"]}: {d.get("what") or c.get("to", "")}')
        out += [f"   - {w}" for w in d.get("where", [])]
        out += [f"   - ทำไม: {w}" for w in d.get("why", []) if w]
        for st in c.get("steps", []):
            end = (final.get(st.get("id")) or {}).get("after")
            if st.get("lower") is not None and st.get("value") and st["value"][1] is not None:
                out.append(f'   - ผล: {st["what"]} {st["value"][0]:.1f} → {st["value"][1]:.1f} {st.get("unit", "")}')
            else:
                out.append(f'   - ผล: {st["what"]} {body.pct(st["util"][0])} % → {body.pct(st["util"][1])} % ของเกณฑ์'
                           + (f' (แก้ครบทุกข้อแล้วเหลือ {body.pct(end["util"])} %)' if end and end["util"] < st["util"][1] - 0.02 else ""))
        if d.get("check"):
            out.append(f'   - ตรวจ: {d["check"]}')
    left = [x for x in res.get("items", []) if x.get("after") and x["after"]["status"] == "fail"]
    if left:
        out += ["", "ยังไม่ผ่าน:"] + [f'- {x["hint"]}' if x.get("hint") else f'- {x["label"]} — {x["what"]}' for x in left]
    return "\n".join(out)


axle_range = body.axle_range


def _axle_hint(rng: dict | None, retro: bool) -> str:
    """บอกตำแหน่งชุดเพลาที่ทำให้แรงกดลูกบอลผ่าน — ใช้ในบันทึกเมื่อผู้ช่วยย้ายเพลาเองไม่ได้"""
    if not rng:
        return ""
    if not rng["ok"]:
        return ("ไม่มีตำแหน่งชุดเพลาเดียวที่ผ่านทั้งตอนหางเปล่าและตอนบรรทุก — ต้องจัดตำแหน่งวางของ (พาเลท) "
                "หรือย้ายน้ำหนักส่วนประกอบไปทางหน้า แล้ววิเคราะห์ใหม่")
    a0, L = rng["a0"], rng["L"]
    lo, hi, mid = rng["lo"], rng["hi"], L / 2
    if lo >= mid or hi <= mid:                                   # ทั้งช่วงอยู่ฝั่งเดียวของกึ่งกลางพื้น
        rel = (f'{"หลัง" if lo >= mid else "หน้า"}กึ่งกลางความยาวพื้น '
               f'{min(abs(lo - mid), abs(hi - mid)):,.0f}–{max(abs(lo - mid), abs(hi - mid)):,.0f} มม.')
    else:
        rel = f"{_at(lo, L)} ถึง {_at(hi, L)}"
    best = round(rng["best"] / 5) * 5
    if lo <= a0 <= hi:
        move = f"ตอนนี้อยู่ที่ {a0:,.0f} มม. (อยู่ในช่วงแล้ว)"
    else:
        d = (lo - a0) if a0 < lo else (hi - a0)
        way = "ไปทางท้าย" if d > 0 else "มาทางหน้า"
        move = (f"ตอนนี้อยู่ที่ {a0:,.0f} มม. ต้องย้าย{way}อย่างน้อย {abs(d):,.0f} มม. "
                f"(แนะนำกลางช่วง: ย้าย{way} {abs(best - a0):,.0f} มม. ไปที่ {best:,.0f} มม. = {_at(best, L)})")
    return (f"ศูนย์ชุดเพลาต้องอยู่ที่ {lo:,.0f}–{hi:,.0f} มม. จากขอบหน้าพื้น ({rel}) — {move}"
            + (" · งานที่ผลิตแล้ว: ตัดย้ายหูแหนบไปตำแหน่งใหม่" if retro else ""))


def _item_id(k: dict) -> str:
    """รหัสรายการตรวจที่ไม่ขึ้นกับกรณีโหลด (ชิ้นส่วน|ชนิดรายการ) — ใช้จับคู่ก่อน-หลังแก้ และโยงกับทางแก้"""
    _, part, key = check_key(k)
    return f"{part}|{key}"


def _item_group(i: str) -> str:
    """กลุ่มของรายการ: ชิ้นส่วนเดียวกัน (ทุกชนิดรายการ) · ข้อกำหนดแยกตามเรื่อง (แรงกดลูกบอลทุกกรณีเป็นกลุ่มเดียว)"""
    part, _, key = i.partition("|")
    return f"rule|{key.split('_')[0]}" if part == "rule" else part


def items(first: dict, final: dict, changes: list, hint: dict | None = None) -> list:
    """รายการตรวจที่ไม่ผ่านหรือก้ำกึ่ง (ก่อนหรือหลังแก้) เทียบก่อน-หลัง และบอกว่าทางแก้ไหนช่วยรายการนั้น

    แต่ละรายการเอากรณีโหลดที่หนักที่สุด · เรียงจากที่ยังไม่ผ่านหลังแก้ แล้วตามการใช้กำลังก่อนแก้"""
    titles = {c["key"]: c.get("title", c["key"]) for r in (first, final) for c in r["cases"]}
    titles["rules"] = "ข้อกำหนด"

    def worst(r):
        out = {}
        for k in _judged(r):
            i = _item_id(k)
            if i not in out or k["util"] > out[i]["util"]:
                out[i] = k
        return out

    def snap(k):
        if not k:
            return None
        return {"value": float(k["value"]), "limit": float(k["limit"]), "unit": k.get("unit", ""), "util": float(k["util"]),
                "status": k["status"], "lower": k.get("lower"), "case": k["case"], "case_title": titles.get(k["case"], k["case"]),
                "where": k.get("where", "")}
    a, b = worst(first), worst(final)
    rank = {"fail": 0, "marginal": 1, "pass": 2}
    out = []
    for i in dict.fromkeys(list(a) + list(b)):
        k0, k1 = a.get(i), b.get(i)
        if all((k or {}).get("status", "pass") == "pass" for k in (k0, k1)):
            continue
        k = k1 or k0
        grp = _item_group(i)
        by = [c["part"] for c in changes if any(_item_group(st.get("id", "")) == grp for st in c.get("steps", []))]
        out.append({"id": i, "part": k["part"], "label": k["label"], "what": k["what"], "kind": k.get("kind", ""),
                    "before": snap(k0), "after": snap(k1), "fixed_by": by, "hint": (hint or {}).get(i, "")})
    out.sort(key=lambda x: (rank.get((x["after"] or x["before"])["status"], 2), -(x["before"] or x["after"])["util"]))
    return out


def advise(spec: dict, stock=None, mode: str = "redesign", progress=None, max_runs: int = 44,
           max_steps: int | None = None) -> dict:
    """แก้แบบให้ผ่านทุกรายการตรวจด้วยเหล็กในสต็อก โดยเพิ่มน้ำหนักน้อยที่สุด

    mode: redesign = ยังไม่ผลิต เปลี่ยนขนาดชิ้นส่วนได้ · retrofit = ผลิตแล้ว เสริมได้อย่างเดียว (ไม่เปลี่ยนชิ้นเดิม)
    progress: ฟังก์ชันรับ dict {text, runs, fails, worst} เรียกทุกครั้งที่คำนวณเสร็จหนึ่งรอบ
    """
    t0 = time.time()
    stock = stock_of(stock)
    retro = mode == "retrofit"
    cur = copy.deepcopy(body.normalize(spec))
    cur.pop("materials", None)
    mats = spec.get("materials")
    real_mesh = float(cur["mesh"])
    state = {"runs": 0, "mesh": real_mesh}
    log: list = []

    def say(text, res=None):
        if progress:
            fails = [k for k in _judged(res) if k["status"] == "fail"] if res else None
            progress({"text": text, "runs": state["runs"],
                      "fails": len({(k["part"], k["what"]) for k in fails}) if fails is not None else None,
                      "worst": max((k["util"] for k in fails), default=0.0) if fails else None})

    def run(s, mesh=None):
        state["runs"] += 1
        return body.analyze({**s, "mesh": mesh or state["mesh"], **({"materials": mats} if mats else {})},
                            detail=False, bounds=False)

    say("คำนวณแบบตั้งต้น")
    first = run(cur, real_mesh)
    # เครื่องช้า: ค้นหาด้วย Mesh หยาบก่อน แล้วยืนยันด้วย Mesh จริงตอนท้าย
    if first["seconds"] > 1.5 and real_mesh < 100:
        state["mesh"] = 100.0
    res = first if state["mesh"] == real_mesh else run(cur)
    start = copy.deepcopy(cur)
    changes: dict = {}                 # path/คีย์ → รายการเปลี่ยน
    blocked: set = set()
    tried: set = set()

    def get(path):
        return (cur.get(path[0]) or {}).get(path[1])

    def tgt():
        """น้ำหนักตึง (ใกล้หรือเกินเกณฑ์) แก้ให้พอดีเกณฑ์ ไม่เผื่อเหล็กเกิน"""
        tight = any(k["util"] > 0.97 for k in res["rules"] if k["status"] != "info" and k.get("lower") is None
                    and "กระบอก" not in k["what"])
        return 0.97 if tight else TARGET

    def fails_of(r):
        return sorted((k for k in _judged(r) if k["status"] == "fail"), key=lambda k: -k["util"])

    def util_of(r, k):
        return max((q["util"] for q in _judged(r) if q["part"] == k["part"] and q["what"] == k["what"]
                    and q["case"] == k["case"]), default=0.0)

    def weight_fail(r):
        return [k for k in r["rules"] if k["status"] == "fail" and k.get("lower") is None
                and "กระบอก" not in k["what"]]

    def record(key, label, frm, to, why, how, kind="fix", step=None):
        if key in changes and step:
            old = next((q for q in changes[key].setdefault("steps", []) if q["id"] == step["id"]), None)
            if old:                                     # ชิ้นเดียวกันแก้รายการเดิมซ้ำ: คงค่าก่อนแก้ครั้งแรก ค่าหลังเป็นค่าล่าสุด
                old["util"][1], old["value"][1] = step["util"][1], step["value"][1]
            else:
                changes[key]["steps"].append(step)
        if key in changes:
            changes[key].update(to=to, how=how)
            if kind == "fix":
                changes[key]["why"] = changes[key]["why"] if why in changes[key]["why"] else changes[key]["why"] + " · " + why
        else:
            changes[key] = {"part": label, "from": frm, "to": to, "why": why, "how": how, "kind": kind,
                            "steps": [step] if step else []}

    # ---------- ทางแก้ของคาน: เลือกหน้าตัดเบาที่สุดจากสต็อกที่แข็งแรงพอ
    def beam_moves(path, need_z, need_i, why, limit=3):
        old = get(path)
        c0 = _sec(old) if old else None
        if not c0:
            return []
        room = _room(cur, path, c0)
        good, weak = [], []
        for txt, how in candidates(old, stock, mode, room=room - c0.h, length=_length(cur, path)):
            c = _sec(txt)
            if not c or c.h > room + 1e-6 or c.b > max(2.1 * c0.b, 110.0) + 1e-6:
                continue
            fz, fi = c.Zy / (c0.Zy * need_z), c.Iy / (c0.Iy * need_i)
            cost = c.A * (FAMILY_COST if family(txt) != family(old) else 1.0) * (PIECE_COST if how != "replace" else 1.0)
            if min(fz, fi) >= 1.0:
                good.append((cost, txt, how))
            elif (need_z > 1 and c.Zy > 1.08 * c0.Zy or need_z <= 1) and (need_i > 1 and c.Iy > 1.08 * c0.Iy or need_i <= 1) \
                    and c.A > c0.A * 0.999:
                weak.append((-min(fz, fi), txt, how))
        picks = sorted(good)[:limit] or sorted(weak)[:2]         # ไม่มีขนาดที่พอ: เอาตัวที่ใกล้ที่สุด
        grp = _group_kg(res, PATH_GROUP[path])
        out = []
        for _, txt, how in picks:
            c = _sec(txt)

            def apply(s, txt=txt):
                s[path[0]][path[1]] = txt
            out.append({"key": path, "label": PATH_LABEL.get(path, path[0]), "from": _name(start[path[0]][path[1]]),
                        "to": _name(txt), "how": HOW[how], "why": why, "apply": apply, "id": (path, txt),
                        "kg": grp * (c.A / c0.A - 1.0)})
        return out

    # ---------- ทางแก้ของแผ่นพื้น: หนาขึ้น (จากแผ่นที่มี) และ/หรือ เพิ่มคานขวางให้ช่องแคบลง
    def floor_moves(us, ud, why):
        t0_ = float(cur["floor"]["t"])
        xs = _cross_x(cur)
        gaps = [b - a for a, b in zip(xs, xs[1:])]
        gmax = max(gaps, default=0.0)
        fkg, ckg = _group_kg(res, "floor"), _group_kg(res, "cross")
        out = []
        for t in [t0_] + ([] if retro else [v for v in stock["plates"] if v > t0_ + 1e-6]):
            r = t0_ / t
            s_, d_ = us * r * r, ud * r ** 3                     # ความเค้น ∝ 1/t² · ระยะยุบ ∝ 1/t³
            T = tgt()
            f = min(math.sqrt(T / s_) if s_ > T else 1.0, (T / d_) ** 0.25 if d_ > T else 1.0)
            if f >= 0.999 and t == t0_:
                continue
            new_x = None
            if f < 0.999:                                        # ช่องระหว่างคานขวาง: ความเค้น ∝ s² · ระยะยุบ ∝ s⁴
                # ถี่ได้ไม่เกิน MIN_PITCH (ช่างต้องเข้าเชื่อมได้) — ถ้าต้องถี่กว่านั้น ใช้ระยะแคบสุดที่ทำได้ แล้วให้การคำนวณยืนยัน
                # ว่าดีขึ้นพอไหม ส่วนแผ่นหนาขึ้นถูกลองในรอบถัดไปของวงนี้และจัดอันดับเทียบกัน
                pmin = RETRO_MIN_PITCH if retro else MIN_PITCH
                gap_ok = max(pmin, f * gmax)
                fit = lambda span: max(1, min(math.ceil(span / gap_ok - 1e-6), math.floor(span / pmin + 1e-6)))
                if retro:                                        # ของที่ผลิตแล้ว: แทรกในช่องเดิม ไม่ย้ายคานที่เชื่อมแล้ว
                    new_x = [xs[0]]
                    for a, b in zip(xs, xs[1:]):
                        n = fit(b - a)
                        new_x += [round(a + (b - a) * k / n) for k in range(1, n + 1)]
                else:                                            # แบบใหม่: จัดใหม่ทั้งชุดให้ห่างเท่ากัน (ใช้จิ๊กระยะเดียว)
                    n = max(fit(xs[-1] - xs[0]), len(xs) - 1)
                    new_x = [round(xs[0] + (xs[-1] - xs[0]) * k / n) for k in range(n + 1)]
                if len(new_x) <= len(xs) and t == t0_:
                    new_x = None
            if new_x is None and t == t0_:
                continue
            extra = max(0, len(new_x) - len(xs)) if new_x else 0
            add = fkg * (t / t0_ - 1.0) + (ckg * (len(new_x) / len(xs) - 1.0) if new_x else 0.0)

            def apply(s, t=t, new_x=new_x):
                s["floor"]["t"] = t
                if new_x:
                    s["cross"]["x"] = list(new_x)
            out.append({"key": "floor", "t": t, "x": new_x, "why": why, "apply": apply, "kg": add,
                        "rank": add + ADD_BEAM_KG * extra, "id": ("floor", t, len(new_x) if new_x else 0)})
            if new_x is None:
                break                                            # หนากว่านี้ไม่จำเป็น
        return sorted(out, key=lambda m: m["rank"])[:3]

    def wall_moves(part, us, ud, why):
        a, b = SHELL_PATH[part]
        out = []
        t0_ = float(cur[a][b])
        if not retro:
            need = max(math.sqrt(us / tgt()), (ud / tgt()) ** (1 / 3), 1.0)
            t = next((v for v in stock["plates"] if v >= t0_ * need - 1e-6 and v > t0_), None) or \
                next_thickness(t0_, stock)
            if t:
                def apply(s, t=t):
                    s[a][b] = t
                out.append({"key": (a, b), "label": f"{body.GROUP_LABEL.get(part, part)} (ความหนา)", "from": f"{start[a][b]:g} มม.",
                            "to": f"{t:g} มม.", "how": "เปลี่ยนแผ่นเป็น", "why": why, "apply": apply,
                            "kg": _group_kg(res, part) * (t / t0_ - 1), "id": ((a, b), t)})
        if part == "side" and float((cur.get("sides") or {}).get("post_pitch", 0)) > 250:
            pp = float(cur["sides"]["post_pitch"])
            new = max(200.0, round(pp * 0.7 / 10) * 10)

            def apply2(s, new=new):
                s["sides"]["post_pitch"] = new
            out.append({"key": ("sides", "post_pitch"), "label": "ระยะเสาฝาข้าง", "from": f'ทุก {start["sides"]["post_pitch"]:g} มม.',
                        "to": f"ทุก {new:g} มม.", "how": "เพิ่มเสา", "why": why, "apply": apply2,
                        "kg": _group_kg(res, "post") * (pp / new - 1), "id": (("sides", "post_pitch"), new)})
        return sorted(out, key=lambda m: m["kg"])

    def axle_move(k):
        """หางลาก: แรงกดลูกบอลแก้ด้วยการย้ายชุดเพลา — ตำแหน่งจากสมดุลโมเมนต์ (กลางช่วงที่ทุกกรณีผ่าน) แล้วให้การคำนวณยืนยัน"""
        ru = cur.get("rules") or {}
        if cur["kind"] != "trailer" or not ru.get("ball_max"):
            return []
        rng = axle_range(cur, res)
        if not rng:
            return []
        a0 = float(cur["tow"]["axle_x"])
        a = round(rng["best"] / 5) * 5
        if abs(a - a0) < 5:
            return []

        def apply(s, a=a):
            s["tow"]["axle_x"] = a
        a_start = float(start["tow"]["axle_x"])
        return [{"key": ("tow", "axle_x"), "label": "ตำแหน่งชุดเพลา", "from": f"x = {a_start:,.0f} มม.", "to": f"x = {a:,.0f} มม.",
                 "how": f'{"ตัดย้ายหูแหนบ " if retro else ""}ย้ายศูนย์ชุดเพลา{"ไปทางท้าย" if a > a_start else "มาทางหน้า"} {abs(a - a_start):,.0f} มม.',
                 "why": f'แรงกดลูกบอล {k["value"]:.1f} % ให้อยู่ในช่วง {rng["pmin"]:g}–{rng["pmax"]:g} %', "apply": apply, "kg": 0.0,
                 "id": (("tow", "axle_x"), a)}]

    def moves_for(k):
        part = k["part"]
        why = f'{k["label"]}: {k["what"]} {k["util"] * 100:.0f} %'
        if part == "rule":
            return axle_move(k) if "ลูกบอล" in k["what"] else []
        us, ud = _part_util(res, part)
        out = []
        if part == "floor":
            out += floor_moves(us, ud, why)
        elif part in SHELL_PATH:
            out += wall_moves(part, us, ud, why)
        else:
            path = _beam_path(cur, part, k.get("where", ""))
            if path:
                out += beam_moves(path, max(us, 1e-3) / tgt(), max(ud, 1e-3) / tgt(), why)
        # ชิ้นข้างเคียงที่ช่วยรับแทน (ใช้เมื่อแก้ที่ชิ้นนั้นเองแล้วยังไม่พอ)
        need = k["util"] / tgt()
        for helper in HELPERS.get(part, []):
            path = _beam_path(cur, helper, "")
            if path:
                hz, hi = (need, 1.0) if k["kind"] == "stress" else (1.0, need)
                out += beam_moves(path, max(hz, 1.0), max(hi, 1.0), why, limit=1)
        return [m for m in out if m["id"] not in tried]

    def commit(m, step=None):
        if m["key"] == "floor":
            if abs(m["t"] - float(start["floor"]["t"])) > 1e-6:
                record(("floor", "t"), "แผ่นพื้น (ความหนา)", f'{float(start["floor"]["t"]):g} มม.', f'{m["t"]:g} มม.',
                       m["why"], "เปลี่ยนแผ่นพื้นเป็น", step=step)
            if m["x"]:
                n0_ = len(_cross_x(start))
                gaps = [b - a for a, b in zip(m["x"], m["x"][1:])]
                gap = max(gaps)
                how = (f'เพิ่มคานขวาง {len(m["x"]) - n0_} เส้น ขนาดเดิม แทรกในช่องที่กว้าง' if retro else
                       f'วางคานขวางใหม่ทั้งชุด {len(m["x"])} เส้น ขนาดเดิม ห่างเท่ากันทุก {min(gaps):,.0f} มม.')
                record(("cross", "x"), "จำนวนคานขวาง", f"{n0_} เส้น", f'{len(m["x"])} เส้น (ช่องกว้างสุด {gap:,.0f} มม.)',
                       m["why"], how, step=step)
        else:
            record(m["key"], m["label"], m["from"], m["to"], m["why"], m["how"], step=step)

    # ---------- วนแก้: รายการที่เกินมากสุดก่อน ทุกทางแก้ต้องผ่านการคำนวณยืนยัน
    def fix_loop(budget):
        nonlocal res, cur
        while state["runs"] < budget:
            fails = [k for k in fails_of(res) if (k["part"], k["what"]) not in blocked]
            if not fails:
                return
            # แรงกดลูกบอลก่อน: ย้ายชุดเพลาเปลี่ยนแรงในโครงทั้งคัน — เหล็กเสริมต้องคิดจากตำแหน่งเพลาที่ถูกแล้ว
            fails.sort(key=lambda q: 0 if q["part"] == "rule" and "ลูกบอล" in q["what"] else 1)
            k = fails[0]
            before = util_of(res, k)
            done = False
            for m in moves_for(k)[:4]:
                if state["runs"] >= budget:
                    break
                tried.add(m["id"])
                trial = copy.deepcopy(cur)
                m["apply"](trial)
                say(f'ลอง: {m.get("label", "แผ่นพื้น/คานขวาง")} → {m.get("to", "")}'.strip(" →"), res)
                try:
                    r2 = run(trial)
                except ValueError as e:
                    log.append({"move": str(m["id"]), "result": f"คำนวณไม่ได้: {e}"})
                    continue
                after = util_of(r2, k)
                worse = max((q["util"] for q in fails_of(r2)), default=0.0) > max((q["util"] for q in fails_of(res)), default=0.0) * 1.05 + 0.02
                if after < before * 0.97 and not worse:
                    cur, res = trial, r2
                    # ข้อความ "what" ของบางรายการมีระยะช่วงที่เปลี่ยนตามแบบ — ค่าหลังแก้จับคู่ด้วยรหัสรายการ
                    q2 = max((q for q in _judged(r2) if _item_id(q) == _item_id(k) and q["case"] == k["case"]),
                             key=lambda q: q["util"], default=None)
                    what = re.sub(r"\s*\([^)]*\d[^)]*\)", "", k["what"])
                    commit(m, {"id": _item_id(k), "what": f'{k["label"]} — {what}', "unit": k.get("unit", ""),
                               "lower": k.get("lower"), "limit": k.get("limit"),
                               "util": [round(before, 4), round(q2["util"] if q2 else after, 4)],
                               "value": [round(float(k["value"]), 2), round(float(q2["value"]), 2) if q2 else None]})
                    log.append({"move": str(m["id"]), "result": f"{before * 100:.0f} → {after * 100:.0f} %"})
                    done = True
                    break
                log.append({"move": str(m["id"]), "result": f"ไม่ดีขึ้นพอ ({before * 100:.0f} → {after * 100:.0f} %)"})
            if not done:
                blocked.add((k["part"], k["what"]))

    # ---------- ลดน้ำหนัก: ใช้เมื่อน้ำหนักเกินเกณฑ์ ลดขนาดชิ้นที่ยังเหลือกำลังมาก
    def trim_loop(budget):
        nonlocal res, cur
        skip: set = set()
        while state["runs"] < budget and weight_fail(res):
            best = None
            for path, grp in PATH_GROUP.items():
                if path not in (("cross", "sec"), ("spine", "sec"), ("rails", "sec"), ("tow", "drawbar")):
                    continue                      # ชิ้นขอบและชิ้นฝากำหนดด้วยรูปทรง ไม่ลดขนาด
                old = get(path)
                c0 = _sec(old) if old else None
                if not c0 or path in skip or path in changes and changes[path]["kind"] == "fix":
                    continue
                us, ud = _part_util(res, grp)
                if max(us, ud) > 0.62:
                    continue
                nz, ni = max(us, 0.05) / 0.85, max(ud, 0.05) / 0.85
                for txt, how in candidates(old, stock, "redesign", room=0, length=_length(cur, path)):
                    c = _sec(txt)
                    if how != "replace" or not c or c.h > c0.h + 1e-6 or c.A > 0.93 * c0.A or c.h < 0.6 * c0.h \
                            or len(sx._split(_plain(txt))) > len(sx._split(_plain(old))):
                        continue
                    if c.Zy >= c0.Zy * nz and c.Iy >= c0.Iy * ni:
                        save = _group_kg(res, grp) * (1 - c.A / c0.A)
                        if best is None or save > best[0]:
                            best = (save, path, txt)
            tf_ = float(cur["floor"]["t"])
            us, ud = _part_util(res, "floor")
            if "floor" not in skip and ("floor", "t") not in changes and max(us, ud) < 0.5:
                for t in reversed([v for v in stock["plates"] if 2.0 <= v < tf_ - 1e-6]):
                    if us * (tf_ / t) ** 2 <= 0.85 and ud * (tf_ / t) ** 3 <= 0.85:
                        save = _group_kg(res, "floor") * (1 - t / tf_)
                        if best is None or save > best[0]:
                            best = (save, "floor", t)
            if best is None or best[0] < 8.0:
                return
            _, path, new = best
            trial = copy.deepcopy(cur)
            if path == "floor":
                trial["floor"]["t"] = new
            else:
                trial[path[0]][path[1]] = new
            say(f'ลดน้ำหนัก: {PATH_LABEL.get(path, "แผ่นพื้น")}', res)
            try:
                r2 = run(trial)
            except ValueError:
                skip.add(path)
                continue
            old_f = {(q["part"], q["what"], q["case"]) for q in fails_of(res)}
            new_f = [q for q in fails_of(r2) if (q["part"], q["what"], q["case"]) not in old_f]
            if new_f:
                skip.add(path)
                continue
            why = f"ลดน้ำหนัก {best[0]:,.0f} กก. (ชิ้นนี้ยังเหลือกำลังมาก)"
            if path == "floor":
                record(("floor", "t"), "แผ่นพื้น (ความหนา)", f"{tf_:g} มม.", f"{new:g} มม.", why, "เปลี่ยนแผ่นพื้นเป็น", "trim")
            else:
                record(path, PATH_LABEL.get(path, path[0]), _name(start[path[0]][path[1]]), _name(new), why,
                       "เปลี่ยนเป็น", "trim")
            cur, res = trial, r2

    budget = max_runs if max_steps is None else min(max_runs, max_steps + 4)
    fix_loop(budget - 6)
    if not retro and weight_fail(res):
        trim_loop(budget - 3)
        blocked.clear()
        fix_loop(budget - 2)
    # ยืนยันด้วย Mesh จริง และแก้ส่วนที่ Mesh หยาบมองไม่เห็น
    final = res
    if state["mesh"] != real_mesh:
        state["mesh"] = real_mesh
        say("ยืนยันด้วย Mesh จริง", res)
        res = run(cur)
        blocked.clear()
        fix_loop(state["runs"] + 4)
        final = res
    # ---------- ชุดเพลา: หลังเสริมเหล็กครบ จุดศูนย์ถ่วงเปลี่ยน — จัดตำแหน่งให้อยู่กลางช่วงที่ผ่านของแบบสุดท้าย (เผื่อระยะทั้งสองด้าน)
    AX = ("tow", "axle_x")
    if AX in changes:
        rng = axle_range(cur, final)
        if rng and rng["ok"]:
            a_now, a_mid = float(cur["tow"]["axle_x"]), round(rng["best"] / 5) * 5
            if abs(a_mid - a_now) >= max(25.0, 0.15 * (rng["hi"] - rng["lo"])):
                trial = copy.deepcopy(cur)
                trial["tow"]["axle_x"] = a_mid
                say(f"จัดตำแหน่งชุดเพลาให้อยู่กลางช่วงที่ผ่าน → x = {a_mid:,.0f} มม.", final)
                try:
                    r2 = run(trial)
                except ValueError:
                    r2 = None
                f1, f2 = fails_of(final), fails_of(r2) if r2 else []
                if r2 and len(f2) <= len(f1) and max((q["util"] for q in f2), default=0.0) <= max((q["util"] for q in f1), default=0.0) * 1.02 + 0.01:
                    a_start = float(start["tow"]["axle_x"])
                    cur, res, final = trial, r2, r2
                    changes[AX].update(to=f"x = {a_mid:,.0f} มม.",
                                       how=f'{"ตัดย้ายหูแหนบ " if retro else ""}ย้ายศูนย์ชุดเพลา{"ไปทางท้าย" if a_mid > a_start else "มาทางหน้า"} {abs(a_mid - a_start):,.0f} มม.')
                    log.append({"move": str((AX, a_mid)), "result": "จัดให้อยู่กลางช่วงที่แรงกดลูกบอลผ่าน"})
        # ผลของการย้ายเพลา: บอกแรงกดลูกบอลครบทุกกรณี ก่อนแก้ → แบบสุดท้าย
        ball0 = {_item_id(q): q for q in _judged(first) if q["part"] == "rule" and "ลูกบอล" in q["what"]}
        steps = [{"id": _item_id(q), "what": f'{q["label"]} — {q["what"]}', "unit": q.get("unit", ""), "lower": q.get("lower"),
                  "limit": q.get("limit"), "util": [round(ball0[_item_id(q)]["util"], 4), round(q["util"], 4)],
                  "value": [round(float(ball0[_item_id(q)]["value"]), 2), round(float(q["value"]), 2)]}
                 for q in _judged(final) if q["part"] == "rule" and "ลูกบอล" in q["what"] and _item_id(q) in ball0]
        if steps:
            changes[AX]["steps"] = steps
    say("สรุปผล", final)

    out_changes = []
    work = worklist(start, cur) if any(c["from"] != c["to"] for c in changes.values()) else None
    for key, c in changes.items():
        if c["from"] == c["to"]:
            continue
        c = dict(c)
        if isinstance(key, tuple) and key in PATH_LABEL:
            c["sec"] = cur[key[0]][key[1]]
        c["detail"] = explain(key, c, start, cur, _rows_for(key, work),
                              axle_range(cur, final) if key == ("tow", "axle_x") else None, retro=retro)
        out_changes.append(c)
    left = fails_of(final)
    notes, seen, hint = [], set(), {}
    for k in left:
        if (k["part"], k["what"]) in seen:
            continue
        seen.add((k["part"], k["what"]))
        n_before = len(notes)
        if k["part"] == "rule":
            if "กระบอก" in k["what"]:
                notes.append(f'{k["what"]}: เกินพิกัดกระบอก {k["value"] - k["limit"]:,.0f} กก. — ต้องใช้กระบอกที่พิกัดสูงขึ้น '
                             f'หรือเลื่อนหัวกระบอกไปทางหน้า (เสริมเหล็กช่วยไม่ได้)')
            elif "ลูกบอล" in k["what"]:
                # ทุกกรณีของแรงกดลูกบอลแก้ด้วยเรื่องเดียวกัน (ตำแหน่งชุดเพลา) — รวมเป็นบันทึกเดียว ไม่พูดซ้ำ
                balls = [b for b in left if b["part"] == "rule" and "ลูกบอล" in b["what"]]
                for b in balls:
                    seen.add((b["part"], b["what"]))
                ah = _axle_hint(axle_range(cur, final), retro)
                each = " · ".join(f'{b["what"].split("—")[-1].strip()} {b["value"]:.1f} %' for b in balls)
                notes.append(f'แรงกดลูกบอลยังไม่อยู่ในช่วง {k["lower"]:g}–{k["limit"]:g} % ({each}) — '
                             + (ah or ("งานที่ผลิตแล้วต้องย้ายตำแหน่งชุดเพลาหรือจัดตำแหน่งวางของใหม่" if retro
                                       else "ต้องจัดตำแหน่งวางของหรือระยะหัวลากใหม่")))
                for b in balls:
                    hint.setdefault(_item_id(b), notes[-1])
            else:
                notes.append(f'{k["what"]} เกินเกณฑ์ {k["value"] - k["limit"]:,.0f} {k["unit"]} — เหล็กในสต็อกทำให้เบากว่านี้ไม่ได้ '
                             f'โดยที่โครงยังผ่าน ต้องลดน้ำหนักบรรทุกพิกัด หรือลดอุปกรณ์/ส่วนประกอบอื่นบนโครง')
        else:
            notes.append(f'{k["label"]}: {k["what"]} ยังเกิน ({body.pct(k["util"])} %) — ลองครบทุกทางเลือกจากเหล็กในสต็อกแล้ว '
                         f'ยังไม่พอภายในความลึกที่ยอมให้')
        if len(notes) > n_before:
            hint.setdefault(_item_id(k), notes[-1])
    fallback, prop = None, None
    if left:
        # ยังไม่ผ่าน: บอกน้ำหนักบรรทุกสูงสุดที่แบบที่ดีที่สุดนี้รับได้จริง
        say("หาน้ำหนักบรรทุกที่ผ่านได้จริง", final)
        full = {**cur, **({"materials": mats} if mats else {})}
        shared: dict = {}
        try:
            cap = capacity(full, ignore_fixed=True, cache=shared)
            fallback = {"payload_max": cap["payload_max"], "rated": cap["rated"], "governed": cap["governed"],
                        "fixed": cap["fixed"], "payload_min": cap["payload_min"],
                        "status_at_max": cap["status_at_max"], "confirm_fails": cap["confirm_fails"]}
        except ValueError:
            fallback = None
        else:
            # ข้อเสนอทางเลือกสำหรับผู้บริหาร/ลูกค้า: ลดน้ำหนักบรรทุกเท่าไร หรือต้องขอปรับเกณฑ์ข้อไหนเป็นเท่าไร (รุ่น 2.17)
            say("จัดทำข้อเสนอทางเลือก (น้ำหนักบรรทุกที่แนะนำ และเกณฑ์ที่ต้องขอปรับ)", final)
            try:
                prop = proposal(full, cap, shared, fixed_design=bool(out_changes), advised=True)
            except ValueError:
                prop = None
        state["runs"] += len(shared)

    def brief(r):
        w = r.get("worst")
        return {"status": r["status"], "body_kg": float(r["mass"]["body_kg"]),
                "fails": len({(k["part"], k["what"]) for k in fails_of(r)}),
                "worst": ({"label": w["label"], "what": w["what"], "util": w["util"]} if w else None),
                "min_sf": (r.get("min_sf") or {}).get("value")}
    out = {"changes": out_changes, "spec": cur if out_changes else None, "mode": mode,
            "items": items(first, final, out_changes, hint),
            "work": work if out_changes else None,
            "before": brief(first), "after": brief(final), "notes": notes, "fallback": fallback, "proposal": prop,
            "stock": stock, "log": log[-40:], "runs": state["runs"], "seconds": round(time.time() - t0, 1)}
    out["text"] = designer_text(cur, out)
    return out
