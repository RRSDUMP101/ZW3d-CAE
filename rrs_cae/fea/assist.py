"""ผู้ช่วยสำหรับผู้ใช้ที่ไม่ใช่วิศวกร — ตอบเป็นภาษาคน หาน้ำหนักบรรทุกสูงสุด และแนะนำการแก้แบบ

แนวคิดจาก PrePoMax: ค่าความปลอดภัย (limit) · ผลรวมทุกขั้น (envelope) · พารามิเตอร์แล้วคำนวณซ้ำ (regenerate)
ต่างกันที่ที่นี่โปรแกรมเป็นฝ่ายลองเปลี่ยนค่าและอ่านผลให้เอง ผู้ใช้ไม่ต้องตั้งค่าหรือแปลผล
"""
from __future__ import annotations

import copy
import math
import time

from . import body
from . import sections as sx

# ขนาดที่หาซื้อได้ทั่วไป เรียงจากเล็กไปใหญ่ — ผู้ช่วยขยับขึ้นทีละขั้น (แก้รายการนี้ให้ตรงของในสโตร์ได้)
LADDER = {
    "box": ["box 50x25x2.3", "box 50x50x2.3", "box 75x45x2.3", "box 75x45x3.2", "box 100x50x2.3",
            "box 100x50x3.2", "box 100x50x4.5", "box 125x75x3.2", "box 125x75x4.5", "box 150x75x4.5",
            "box 150x100x4.5", "box 200x100x4.5", "box 200x100x6"],
    "channel": ["channel 75x40x3", "channel 75x40x5", "channel 100x50x3.2", "channel 100x50x5",
                "channel 125x65x6", "channel 150x75x6.5", "channel 200x80x7.5"],
    "hat": ["hat 50x50x2.3", "hat 60x60x3", "hat 80x60x3", "hat 80x60x4", "hat 100x60x4", "hat 100x80x4.5",
            "hat 120x80x4.5"],
    "c": ["c 100x50x20x2.3", "c 100x50x20x3.2", "c 125x50x20x3.2", "c 150x65x20x3.2", "c 150x75x25x4.5",
          "c 180x70x20x3", "c 200x75x25x4.5"],
    "flat": ["flat 50x6", "flat 65x6", "flat 75x9", "flat 100x9", "flat 100x12"],
    "angle": ["angle 40x40x4", "angle 50x50x4", "angle 50x50x6", "angle 65x65x6", "angle 75x75x6"],
}
# ความหนาเหล็กแผ่นที่มีใบเซอร์ในทะเบียน (รีดร้อน SS400) — ชิ้นพับและแผ่นพื้นขยับตามรายการนี้
# ตอนใช้งานจริงโปรแกรมอ่านรายการจากทะเบียนใบเซอร์ในฐานข้อมูลมาแทน
STOCK_T = [2.0, 2.5, 3.0, 4.0, 5.0, 7.0]
BENT = {"hat", "channel", "c", "angle"}       # หน้าตัดที่โรงงานพับเองจากเหล็กแผ่น
PART_PATH = {"cross": ("cross", "sec"), "rail": ("rails", "sec"), "edge": ("edge", "sec"), "spine": ("spine", "sec"),
             "cyl": ("lift", "cyl_sec"), "drawbar": ("tow", "drawbar"), "top": ("sides", "top"),
             "post": ("sides", "post")}
SHELL_PATH = {"floor": ("floor", "t"), "side": ("sides", "t"), "front": ("front", "t")}
# เกรดเหล็กเรียงตามกำลังคราก — ใช้เมื่อน้ำหนักใกล้เกินเกณฑ์ เพิ่มกำลังได้โดยไม่เพิ่มน้ำหนัก
GRADES = ["SS400", "SM490A", "S355JR", "S500MC", "S700MC"]
# แผ่นพื้นและฝาไม่อยู่ในรายการ: เหล็กลายและเหล็กแผ่นทั่วไปหาเกรดสูงยาก จึงแก้ด้วยความหนาหรือระยะคานแทน
MAT_PATH = {"cross": "cross", "rail": "rails", "edge": "edge", "spine": "spine", "drawbar": "tow"}


def next_grade(name: str) -> str | None:
    return GRADES[GRADES.index(name) + 1] if name in GRADES[:-1] else None


def _judged(res: dict) -> list:
    rows = [k for c in res["cases"] for k in c["checks"]] + list(res["rules"])
    return [k for k in rows if k["status"] != "info"]


def _kind_of(text) -> str:
    return str(text).strip().lower().split()[0] if isinstance(text, str) else str(text.get("kind", "box"))


def _fmt(kind: str, nums) -> str:
    return f"{kind} " + "x".join(f"{v:g}" for v in nums)


def next_section(text, stock=None) -> str | None:
    """ขนาดถัดไปที่แข็งแรงกว่าและเบาที่สุด: เหล็กกล่องเลือกจากรายการ · ชิ้นพับเพิ่มความหนาตามแผ่นที่มี หรือเพิ่มความลึก"""
    txt = str(text).strip().lower().replace("×", "x")
    if "+" in txt:                              # หน้าตัดประกอบ: ขยับเฉพาะชิ้นหลัก (ชิ้นแรก)
        first, rest = txt.split("+", 1)
        n = next_section(first.strip(), stock)
        return f"{n} + {rest.strip()}" if n else None
    rot = txt.endswith("@90")
    base = txt[:-3].strip() if rot else txt
    kind = base.split()[0]
    cur = sx.parse(base)
    cands = list(LADDER.get(kind, []))
    if kind in BENT:
        nums = [float(v) for v in base[len(kind):].replace(" ", "").split("x") if v]
        for dh in (0, 20, 40, 60, 80):
            for t in sorted(stock or STOCK_T):
                if t >= nums[-1] - 1e-6:
                    cands.append(_fmt(kind, [nums[0] + dh, *nums[1:-1], t]))
    best = None
    for cand in cands:
        try:
            c = sx.parse(cand)
        except ValueError:
            continue
        if c.Zy > cur.Zy * 1.05 and c.Iy > cur.Iy * 1.05 and (best is None or c.A < best[1]):
            best = (cand, c.A)
    return (best[0] + ("@90" if rot else "")) if best else None


def next_thickness(t: float, stock=None) -> float | None:
    return next((v for v in sorted(stock or STOCK_T) if v > float(t) + 1e-6), None)


# ------------------------------------------------------------------ ตอบเป็นภาษาคน
def answers(res: dict) -> list:
    """สรุปผลเป็นคำถาม-คำตอบที่คนหน้างานใช้ตัดสินใจได้ทันที"""
    s = res["spec"]
    kind = res["kind"]
    judged = [k for c in res["cases"] if not c.get("advisory") for k in c["checks"]]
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
        pct = w["util"] * 100
        detail = f'{w["label"]}: {w["what"]} ใช้ไป {pct:.0f} % ของเกณฑ์ (กรณี{title})'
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
        out.append({"key": "point", "q": "ของหนักชิ้นเดียววางบนพื้นได้หนักเท่าไร", "status": "info",
                    "a": f'ไม่เกิน {math.floor(pt["allow_static_kg"] / 10) * 10:,.0f} กก. '
                         f'บนพื้นที่ {pt["a"]:.0f} × {pt["b"]:.0f} มม.',
                    "detail": "วางกลางช่องระหว่างคานซึ่งเป็นจุดที่พื้นอ่อนที่สุด หนักกว่านี้ต้องรองไม้หรือแผ่นเหล็กกระจายน้ำหนัก"})
    return out


# ------------------------------------------------------------------ น้ำหนักบรรทุกสูงสุด
def capacity(spec: dict) -> dict:
    """น้ำหนักบรรทุกสูงสุดที่ทุกรายการตรวจยังผ่าน — ลองคำนวณ 3 รอบแล้วประมาณเชิงเส้น"""
    t0 = time.time()
    base = body.normalize(spec)
    p1 = float(base["payload_kg"]) or 1000.0

    def run(p):
        r = body.analyze(_scaled(spec, p, p1), detail=False)
        return {(k["case"], k["part"], k["what"], k["kind"]): k for k in _judged(r)}, r

    rows1, r1 = run(p1)
    rows2, _ = run(p1 / 2)

    def estimate(a_rows, pa, b_rows, pb):
        best, gov = math.inf, None
        for key, k in a_rows.items():
            if key not in b_rows or k.get("lower") is not None:
                continue
            ua, ub = k["util"], b_rows[key]["util"]
            slope = (ua - ub) / (pa - pb)
            if slope <= 1e-12:
                if ua > 1.0005:
                    return 0.0, k               # เกินเกณฑ์โดยไม่ขึ้นกับน้ำหนักบรรทุก
                continue
            p = pa + (1.0 - ua) / slope
            if p < best:
                best, gov = p, k
        return best, gov

    p_est, gov = estimate(rows1, p1, rows2, p1 / 2)
    runs = 2
    if gov is not None and 0 < p_est < math.inf and abs(p_est - p1) > 0.02 * p1:
        rows3, _ = run(p_est)                    # ปรับซ้ำใกล้คำตอบ เพราะความเค้นรวมไม่เป็นเส้นตรงพอดี
        runs = 3
        near, pn = (rows1, p1) if abs(p1 - p_est) < abs(p1 / 2 - p_est) else (rows2, p1 / 2)
        p_est, gov = estimate(rows3, p_est, near, pn)
    p_max = 0.0 if not math.isfinite(p_est) and gov is None else max(0.0, p_est)
    if not math.isfinite(p_max):
        p_max = 0.0
    title = next((c["title"] for c in r1["cases"] if gov and c["key"] == gov["case"]), "ข้อกำหนดน้ำหนัก")
    worst = max(rows1.values(), key=lambda k: k["util"], default=None)
    return {"payload_max": math.floor(p_max / 10) * 10, "rated": p1,
            "governed": ({"label": gov["label"], "what": gov["what"], "case": title} if gov else None),
            "rated_util": worst["util"] if worst else 0.0, "rated_status": r1["status"],
            "runs": runs, "seconds": round(time.time() - t0, 1)}


def _scaled(spec: dict, payload: float, rated: float) -> dict:
    """สเปกเดิมที่เปลี่ยนน้ำหนักบรรทุก (พาเลทของหางลากปรับตามสัดส่วน)"""
    s = copy.deepcopy(spec)
    s["payload_kg"] = payload
    if s.get("pallets") and rated > 0:
        for p in s["pallets"]:
            p["kg"] = float(p["kg"]) * payload / rated
    return s


# ------------------------------------------------------------------ แนะนำการแก้แบบ
def advise(spec: dict, max_steps: int = 22, stock=None) -> dict:
    """ลองขยับขนาดชิ้นส่วนที่ไม่ผ่านขึ้นทีละขั้นจนผ่าน แล้วบอกว่าต้องเปลี่ยนอะไร หนักขึ้นเท่าไร"""
    t0 = time.time()
    cur = copy.deepcopy(body.normalize(spec))
    cur.pop("materials", None)
    mats = spec.get("materials")
    work_mesh = max(float(cur["mesh"]), 60.0)

    def run(s, mesh=None):
        return body.analyze({**s, "mesh": mesh or work_mesh, **({"materials": mats} if mats else {})},
                            detail=False)

    first = run(cur)
    res, runs, changes, blocked = first, 1, [], []

    # หางลาก: แรงกดลูกบอลแก้ด้วยการย้ายเพลา ไม่ใช่เพิ่มเหล็ก
    if cur["kind"] == "trailer":
        ru = cur.get("rules") or {}
        ball = [k for k in res["rules"] if "ลูกบอล" in k["what"] and k["status"] == "fail"]
        if ball and ru.get("ball_max"):
            target = (float(ru.get("ball_min", 4)) + float(ru["ball_max"])) / 2
            a0 = float(cur["tow"]["axle_x"])

            def ball_pct(r):
                return next(c["trailer"]["ball_pct"] for c in r["cases"] if c["key"] == "uniform")

            b0 = ball_pct(res)
            trial = copy.deepcopy(cur)
            trial["tow"]["axle_x"] = a0 + 300
            b1 = ball_pct(run(trial))
            runs += 1
            if abs(b1 - b0) > 1e-6:
                a = a0 + (target - b0) * 300 / (b1 - b0)
                dx = float(cur["tow"].get("hanger_dx", 0))
                a = min(max(a, dx + 100), cur["L"] - dx - 100)
                a = round(a / 5) * 5
                changes.append({"part": "ชุดเพลา", "from": f"x = {a0:,.0f} มม.", "to": f"x = {a:,.0f} มม.",
                                "why": f"แรงกดลูกบอล {b0:.1f} % ให้เป็นราว {target:g} %",
                                "note": f'ย้ายศูนย์ชุดเพลา{"ไปทางท้าย" if a > a0 else "มาทางหน้า"} {abs(a - a0):,.0f} มม.'})
                cur["tow"]["axle_x"] = a
                res = run(cur)
                runs += 1

    def weight_tight(r) -> bool:
        """น้ำหนักใกล้หรือเกินเกณฑ์ — ต้องเลือกวิธีแก้ที่ไม่เพิ่มเหล็ก"""
        return any(k["part"] == "rule" and k.get("lower") is None and k["util"] > 0.93
                   and k["status"] != "info" and "กระบอก" not in k["what"] for k in r["rules"])

    def group_kg(r, part) -> float:
        return next((g["kg"] for g in r["mass"]["groups"] if g["group"] == part), 0.0)

    for _ in range(max_steps):
        fails = sorted((k for k in _judged(res) if k["status"] == "fail"
                        and (k["part"], k["what"]) not in blocked), key=lambda k: -k["util"])
        if not fails:
            break
        k = fails[0]
        part, done = k["part"], False
        why = f'{k["what"]} {k["util"] * 100:.0f} %'
        tight = weight_tight(res)

        def upgrade_grade() -> bool:
            sec = MAT_PATH.get(part)
            if not sec or not isinstance(cur.get(sec), dict):
                return False
            old = cur[sec].get("mat", "SS400")
            new = next_grade(old)
            if not new:
                return False
            cur[sec]["mat"] = new
            changes.append({"part": f'{k["label"]} (วัสดุ)', "from": old, "to": new, "why": why})
            return True

        # ความเค้นเกินและน้ำหนักตึง: เปลี่ยนเกรดเหล็กก่อน (ไม่เพิ่มน้ำหนัก) · ระยะยุบเกิน: ต้องเพิ่มความแข็ง
        if k["kind"] == "stress" and tight and k["util"] < 3.0:
            done = upgrade_grade()
        if not done and part in PART_PATH:
            a, b = PART_PATH[part]
            old = (cur.get(a) or {}).get(b)
            new = next_section(old, stock) if old else None
            if new:
                cur[a][b] = new
                changes.append({"part": k["label"], "from": str(old), "to": new, "why": why})
                done = True
        elif not done and part in SHELL_PATH:
            a, b = SHELL_PATH[part]
            old = float(cur[a][b])
            new = next_thickness(old, stock)
            pitch = float(cur["cross"].get("pitch", 0))
            # พื้น: เทียบน้ำหนักที่เพิ่มระหว่าง "หนาขึ้นหนึ่งขั้น" กับ "คานขวางถี่ขึ้น" แล้วเลือกทางที่เบากว่า
            closer = part == "floor" and pitch > 250 and not cur["cross"].get("x")
            add_t = (group_kg(res, "floor") * (new - old) / old) if new else math.inf
            add_c = group_kg(res, "cross") / 3 if closer else math.inf
            if closer and add_c < add_t:
                cur["cross"]["pitch"] = round(pitch * 0.75 / 10) * 10
                changes.append({"part": "ระยะคานขวาง", "from": f"ทุก {pitch:g} มม.",
                                "to": f'ทุก {cur["cross"]["pitch"]:g} มม.', "why": why})
                done = True
            elif new:
                cur[a][b] = new
                changes.append({"part": f'{k["label"]} (ความหนา)', "from": f"{old:g} มม.", "to": f"{new:g} มม.",
                                "why": why})
                done = True
        if not done and k["kind"] == "stress":
            done = upgrade_grade()
        if not done:
            blocked.append((k["part"], k["what"]))
            continue
        res = run(cur)
        runs += 1

    # รวมการเปลี่ยนซ้ำของชิ้นเดียวกันให้เหลือ จาก → ถึง
    merged: dict[str, dict] = {}
    for c in changes:
        if c["part"] in merged:
            merged[c["part"]]["to"] = c["to"]
        else:
            merged[c["part"]] = dict(c)
    for c in list(merged.values()):
        if c["from"] == c["to"]:
            del merged[c["part"]]
    final = run(cur, float(cur["mesh"])) if changes and work_mesh != float(cur["mesh"]) else res
    runs += 1 if final is not res else 0
    left = [k for k in _judged(final) if k["status"] == "fail"]
    notes = []
    seen = set()
    for k in sorted(left, key=lambda k: -k["util"]):
        if (k["part"], k["what"]) in seen:
            continue
        seen.add((k["part"], k["what"]))
        if k["part"] == "rule":
            if "เปล่า" in k["what"] or "รวม" in k["what"] or "GVM" in k["what"] or "เพลา" in k["what"]:
                notes.append(f'{k["what"]} เกินเกณฑ์ {k["value"] - k["limit"]:,.0f} {k["unit"]} — ต้องลดน้ำหนักโครง '
                             f'(เช่น พื้นอลูมิเนียม หรือเหล็กเกรดสูงเพื่อลดขนาด) หรือลดน้ำหนักบรรทุกพิกัด')
            elif "กระบอก" in k["what"]:
                notes.append(f'{k["what"]} เกินพิกัดกระบอก — ต้องใช้กระบอกใหญ่ขึ้นหรือเลื่อนหัวกระบอกไปทางหน้า')
            else:
                notes.append(f'{k["what"]} ยังไม่อยู่ในเกณฑ์')
        else:
            notes.append(f'{k["label"]}: {k["what"]} ยังเกิน ({k["util"] * 100:.0f} %) — ขนาดในรายการมาตรฐานไม่พอ '
                         f'ต้องเปลี่ยนวัสดุเป็นเกรดสูงขึ้นหรือเพิ่มชิ้นส่วนเสริม')
    return {"changes": list(merged.values()), "spec": cur if changes else None,
            "before": {"status": first["status"], "body_kg": float(first["mass"]["body_kg"])},
            "after": {"status": final["status"], "body_kg": float(final["mass"]["body_kg"]),
                      "min_sf": (final.get("min_sf") or {}).get("value")},
            "notes": notes, "stock": sorted(stock or STOCK_T), "runs": runs, "seconds": round(time.time() - t0, 1)}
