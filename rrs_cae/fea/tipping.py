"""รุ่น 2.64: การวิเคราะห์เพิ่มของกระบะดั้มพ์ตอนยก/เท และการโก่งเฉพาะที่ของผนังบาง — สูตรมืออย่างง่าย

สามเรื่อง (ทั้งหมดเป็น "ข้อมูลและคำเตือน" ไม่ใช่แถวเกณฑ์ผ่าน/ไม่ผ่าน และไม่ได้รับรองตามมาตรฐานใด):
  1) sub_frame  — คานยาวของเฟรมล่างตอนยก และแรงที่จุดยึดเฟรมล่างกับแชสซี
  2) lateral    — เทบนพื้นเอียงซ้าย–ขวา และของหนักเยื้องข้าง: บานพับข้างที่รับมากกว่า · น้ำหนักลงล้อข้างต่ำ
  3) wall_buckle — ความเค้นที่ผนังบางของหน้าตัดเริ่มโก่งเฉพาะที่ (แผ่นยืดหยุ่น)

ไม่ import body (body เป็นผู้เรียก) — ค่าที่ต้องใช้ส่งเข้ามาทางอาร์กิวเมนต์
"""
from __future__ import annotations

import math

import numpy as np

from . import sections as sx

G_N = 9.81                  # นิวตัน ต่อ กก.
SLOPE_DEF = 5.0             # องศา: ยังไม่ได้กรอกมุมเอียงข้างของพื้นที่จะตรวจ — ใช้มุมนี้เป็น "ตัวอย่าง" (ไม่ใช่เกณฑ์ และไม่ใช่มุมที่รับรองว่าเทได้)
K_INNER, K_OUTSTAND = 4.0, 0.43   # ค่าคงที่การโก่งของแผ่นยาวรับแรงอัดสม่ำเสมอ: ขอบรองรับสองข้าง / ขอบหนึ่งข้างอิสระ (ตำรากลศาสตร์แผ่นบาง)


# ---------------------------------------------------------------- 1) เฟรมล่างตอนยก
def beam_on_supports(sup: list, loads: list) -> dict:
    """คานตรง EI คงที่ วางบนจุดรองรับแข็งแนวดิ่ง (รับได้ทั้งกดและดึง) รับแรง/โมเมนต์เป็นจุด

    sup = ตำแหน่ง x ของจุดรองรับ (อย่างน้อย 2) · loads = [(x, แรงขึ้น, โมเมนต์ทวนเข็มในระนาบ x–z)]
    คืน {"x": จุดต่อ, "m": โมเมนต์ดัดสูงสุด (ค่าสัมบูรณ์) ที่แต่ละจุดต่อ, "r": {x จุดรองรับ: แรงที่จุดรองรับดันคานขึ้น}}
    แรงปฏิกิริยาของคานต่อเนื่อง EI คงที่ไม่ขึ้นกับค่า EI จึงคิดที่ EI = 1
    """
    sup = sorted({round(float(x), 3) for x in sup})
    if len(sup) < 2:
        raise ValueError("ต้องมีจุดรองรับอย่างน้อย 2 จุด")
    xs = sorted(set(sup) | {round(float(x), 3) for x, _, _ in loads})
    n = len(xs)
    idx = {x: i for i, x in enumerate(xs)}
    K = np.zeros((2 * n, 2 * n))
    F = np.zeros(2 * n)
    ke = []
    for i in range(n - 1):
        L = xs[i + 1] - xs[i]
        k = np.array([[12 / L ** 3, 6 / L ** 2, -12 / L ** 3, 6 / L ** 2],
                      [6 / L ** 2, 4 / L, -6 / L ** 2, 2 / L],
                      [-12 / L ** 3, -6 / L ** 2, 12 / L ** 3, -6 / L ** 2],
                      [6 / L ** 2, 2 / L, -6 / L ** 2, 4 / L]])
        d = [2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3]
        K[np.ix_(d, d)] += k
        ke.append((d, k))
    for x, fz, my in loads:
        i = idx[round(float(x), 3)]
        F[2 * i] += fz
        F[2 * i + 1] += my
    fix = [2 * idx[x] for x in sup]
    free = [d for d in range(2 * n) if d not in fix]
    u = np.zeros(2 * n)
    u[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])
    R = K @ u - F
    m = np.zeros(n)
    for i, (d, k) in enumerate(ke):
        f = k @ u[d]
        m[i] = max(m[i], abs(f[1]))
        m[i + 1] = max(m[i + 1], abs(f[3]))
    return {"x": xs, "m": [float(v) for v in m], "r": {x: float(R[2 * idx[x]]) for x in sup}}


def sub_frame(rows: list, D: tuple, H: tuple, sec_txt: str, mounts: list, zc: float, fy: float, sf: float, n_rail: int = 2) -> dict:
    """คานยาวของเฟรมล่างตอนยก และแรงที่จุดยึดกับแชสซี — ไล่ทุกมุมยกของ rows (แถวของ body.hoist_force)

    แรงที่เฟรมล่างรับ = แรงตรงข้ามกับที่กระบะรับ: ที่จุดหมุนของชุดยก D (−fx, −fz) และที่บานพับท้าย H (−hx, −hz) หน่วย กก. รวมสองข้าง
    แรงแนวนอนสองจุดนี้เท่ากันและตรงข้ามกัน จึงเป็นแรงตามแนวในคานยาวช่วง D–H · แรงแนวนอนที่สลักสูง/ต่ำกว่าแกนคานให้โมเมนต์เป็นจุด
    จุดรองรับ = จุดยึดเฟรมล่างกับแชสซี (mounts) ถือว่าแข็ง รับได้ทั้งกดและดึง และ**เฟรมล่างถ่ายแรงลงแชสซีที่จุดยึดเท่านั้น**
    (ถ้าเฟรมล่างนั่งแนบบนแชสซีตลอดแนว แรงดัดของเฟรมล่างจริงน้อยกว่านี้ — ค่านี้เป็นขอบบน) · zc = ระดับแกนคานยาวเฟรมล่าง (ลบ = ใต้ท้องพื้น)
    """
    sec = sx.parse(sec_txt)
    mounts = sorted({round(float(x), 3) for x in mounts})
    lo, hi = min(D[0], H[0]), max(D[0], H[0])
    best, md = None, {x: {"x": x, "down": 0.0, "down_deg": None, "up": 0.0, "up_deg": None} for x in mounts}
    for r in rows:
        loads = [(D[0], -r["fz"], (D[1] - zc) * r["fx"]),          # แรงบนเฟรม (−fx, −fz) ที่สูง dz: โมเมนต์ทวนเข็ม = −dz·Fx = dz·fx
                 (H[0], -r["hz"], (H[1] - zc) * r["hx"])]
        b = beam_on_supports(mounts, loads)
        for x, m in zip(b["x"], b["m"]):
            bend = m * G_N / (n_rail * sec.Zy)
            axial = abs(r["fx"]) * G_N / (n_rail * sec.A) if lo - 0.5 <= x <= hi + 0.5 else 0.0
            if best is None or bend + axial > best["value"]:
                best = {"value": bend + axial, "bend": bend, "axial": axial, "x": x, "deg": r["deg"], "m_kgmm": m, "n_kg": abs(r["fx"])}
        for x, rv in b["r"].items():
            q = md[x]
            if rv > q["down"]:
                q["down"], q["down_deg"] = rv, r["deg"]
            if -rv > q["up"]:
                q["up"], q["up_deg"] = -rv, r["deg"]
    allow = fy / sf
    ml = list(md.values())
    return {"sec": sec.name, "sec_txt": sec_txt, "n_rail": n_rail, "zc": zc, "mounts": ml, "stress": best, "allow": allow,
            "u": best["value"] / allow, "down": max(ml, key=lambda q: q["down"]), "up": max(ml, key=lambda q: q["up"]),
            "D": [D[0], D[1]], "H": [H[0], H[1]]}


# ---------------------------------------------------------------- 2) เทบนพื้นเอียงข้าง · ของหนักเยื้องข้าง
def lateral(lm: dict, f: float, frows: list | None, hinge_n: int, span: float, slope: float, off_y: float,
            veh: dict | None, degs: list) -> dict:
    """ผลของพื้นเอียงซ้าย–ขวา slope (องศา) และของบรรทุกเยื้องจากแนวกลาง off_y (มม.) ระหว่างเท — สถิต รถและกระบะแข็ง

    lm = body.lift_masses (กระบะ/ของบรรทุก: กก. · a ระยะหน้าบานพับ · b ความสูงเหนือสลักบานพับ) · f = ตัวคูณตอนยก
    frows = แถวแรงของ body.hoist_force (None = ไม่มีแรงที่บานพับตามมุม) · span = ระยะห่างของบานพับคู่นอก
    veh = {"track", "zh" ความสูงสลักบานพับจากพื้นดิน, "fixed_kg", "fixed_h"} หรือ None (ยังไม่มีข้อมูลรถ)
    กระบะรับที่สามจุด: บานพับสองข้าง + ชุดยกที่แนวกลาง → โมเมนต์เอียงข้างทั้งหมดลงที่บานพับเป็นแรงคู่ ±โมเมนต์ ÷ ระยะห่างบานพับ
    (ไม่คิดว่าชุดยกช่วยต้านการเอียงข้าง — ชุดยกแบบกรรไกรจริงช่วยรับได้บ้าง ค่าที่บานพับจึงเป็นขอบบน)
    """
    b_ = math.radians(slope)
    mov = [lm["body"], lm["pay"]]
    W = sum(q["kg"] for q in mov)
    e = lm["pay"]["kg"] * off_y / W if W > 0 else 0.0
    pick = (lambda d: min(frows, key=lambda r: abs(r["deg"] - d))) if frows else None
    rows = []
    for d in degs:
        t = math.radians(d)
        h = sum(q["kg"] * (q["a"] * math.sin(t) + q["b"] * math.cos(t)) for q in mov) / W      # ความสูงจุดศูนย์ถ่วงเหนือสลักบานพับ
        roll = W * f * (math.cos(b_) * abs(e) + math.sin(b_) * max(h, 0.0))                     # กก.·มม. (เยื้องและเอียงไปข้างเดียวกัน)
        row = {"deg": d, "h": h, "roll": roll, "side_kg": W * f * math.sin(b_)}
        if pick:
            r = pick(d)
            hz, hx = r["hz"] * math.cos(b_) / hinge_n, r["hx"] * math.cos(b_) / hinge_n
            dF = roll / span
            za, zb = hz + dF, hz - dF
            if abs(zb) > abs(za):
                za, zb = zb, za
            row.update({"each": math.hypot(hx, hz), "heavy": math.hypot(hx, za), "light_z": zb if hz >= 0 else -zb,
                        "ratio": math.hypot(hx, za) / math.hypot(hx, hz) if math.hypot(hx, hz) > 1e-9 else None,
                        "uplift": bool(dF > abs(hz) + 1e-9)})
        if veh:
            total = veh["fixed_kg"] + W
            hv = (veh["fixed_kg"] * veh["fixed_h"] + W * (veh["zh"] + h)) / total
            y = lm["pay"]["kg"] * abs(off_y) / total
            row.update({"cg_h": hv, "cg_y": y, "low_pct": 100.0 * (0.5 + (y + hv * math.tan(b_)) / veh["track"]),
                        "tip_deg": math.degrees(math.atan2(veh["track"] / 2.0 - y, hv))})
        rows.append(row)
    out = {"slope": slope, "off_y": off_y, "span": span, "hinge_n": hinge_n, "rows": rows, "hinge": None, "uplift_deg": None,
           "low": None, "over_deg": None}
    hr = [r for r in rows if "heavy" in r]
    if hr:
        out["hinge"] = max(hr, key=lambda r: r["heavy"])
        up = [r["deg"] for r in hr if r["uplift"]]
        out["uplift_deg"] = up[0] if up else None
    vr = [r for r in rows if "low_pct" in r]
    if vr:
        out["low"] = max(vr, key=lambda r: r["low_pct"])
        ov = [r["deg"] for r in vr if r["low_pct"] >= 100.0]
        out["over_deg"] = ov[0] if ov else None
    return out


# ---------------------------------------------------------------- 3) ผนังบางโก่งเฉพาะที่
def _walls(kind: str, d: dict) -> list:
    """ผนังเรียบของหน้าตัดหนึ่งชิ้น: (ชื่อ, ความกว้างเรียบ มม., ความหนา มม., ค่าคงที่ k)"""
    t = d.get("t")
    if kind == "box":
        return [("ผนังด้านกว้าง", max(d["h"], d["b"]) - 2 * t, t, K_INNER)]
    if kind == "channel":
        return [("เอว", d["h"] - 2 * t, t, K_INNER), ("ปีก (ขอบอิสระ)", d["b"] - t, t, K_OUTSTAND)]
    if kind == "c":
        return [("เอว", d["h"] - 2 * t, t, K_INNER), ("ปีก (มีขอบพับ)", d["b"] - 2 * t, t, K_INNER), ("ขอบพับ", d["lip"] - t, t, K_OUTSTAND)]
    if kind == "hat":
        return [("ผนังข้าง", d["h"] - t, t, K_INNER), ("ท้องตัวยู", d["b"] - 2 * t, t, K_INNER)]
    if kind == "angle":
        return [("ขาฉาก (ขอบอิสระ)", max(d["h"], d["b"]) - t, t, K_OUTSTAND)]
    if kind == "ibeam":
        return [("เอว", d["h"] - 2 * d["tf"], d["tw"], K_INNER), ("ปีก (ขอบอิสระ)", (d["b"] - d["tw"]) / 2, d["tf"], K_OUTSTAND)]
    return []                                              # เหล็กแบน ท่อกลม: ไม่ได้ตรวจด้วยวิธีนี้


def warping(sec) -> float:
    """ค่าคงที่การบิดงอ Cw (มม.⁶) ของหน้าตัดเปิดที่ดัดรอบแกนสมมาตร: ราง (ไม่คิดขอบพับ) และไอ

    หน้าตัดอื่น หน้าตัดประกอบหลายชิ้น และหน้าตัดที่วางนอน คืน 0 = ไม่คิดการต้านการบิดงอ (เผื่อไว้)"""
    d = sec.dims or {}
    if d.get("pieces") or abs(sec.h - float(d.get("h", -1.0))) > 1e-6:
        return 0.0
    if sec.kind == "ibeam":
        return sec.Iz * (d["h"] - d["tf"]) ** 2 / 4.0
    if sec.kind == "channel":
        h, b, t = d["h"] - d["t"], d["b"] - d["t"] / 2.0, d["t"]
        return t * b ** 3 * h ** 2 / 12.0 * (3 * b * t + 2 * h * t) / (6 * b * t + h * t)
    return 0.0


def ltb_mcr(sec, L: float, E: float = 206000.0, nu: float = 0.3) -> dict:
    """โมเมนต์วิกฤตยืดหยุ่นของการโก่งด้านข้างพร้อมบิด (นิวตัน·มม.) ของคานดัดรอบแกนแข็ง ช่วงที่ไม่มีการยึดด้านข้าง L

    Mcr = (π/L)·√(E·Iz·G·J)·√(1 + π²·E·Cw / (G·J·L²)) — โมเมนต์สม่ำเสมอตลอดช่วง ปลายกันบิดสองข้าง (เผื่อไว้)"""
    G = E / (2.0 * (1.0 + nu))
    cw = warping(sec)
    mcr = math.pi / L * math.sqrt(E * sec.Iz * G * sec.J) * math.sqrt(1.0 + math.pi ** 2 * E * cw / (G * sec.J * L * L))
    return {"mcr": mcr, "cw": cw}


def plate_cr(a: float, b: float, t: float, E: float = 206000.0, nu: float = 0.3) -> dict:
    """ความเค้นที่แผ่นสี่เหลี่ยม a × b หนา t เริ่มโก่ง (ขอบรองรับแบบบานพับสี่ด้าน สูตรแผ่นบางยืดหยุ่น)

    s1 = แรงอัดตามแนว a · s2 = แรงอัดตามแนว b · tau = เฉือน
    แรงอัดแกนเดียว: k = ค่าต่ำสุดของ (m·กว้าง/ยาว + ยาว/(m·กว้าง))² เมื่อ m = จำนวนลอนตามแนวแรง"""
    base = math.pi ** 2 * E / (12.0 * (1.0 - nu * nu))

    def k_uni(length, width):
        phi = length / width
        return min((m_ / phi + phi / m_) ** 2 for m_ in range(1, 12))

    lo, hi = min(a, b), max(a, b)
    return {"s1": k_uni(a, b) * base * (t / b) ** 2, "s2": k_uni(b, a) * base * (t / a) ** 2,
            "tau": (5.34 + 4.0 * (lo / hi) ** 2) * base * (t / lo) ** 2}


def wall_buckle(sec, E: float = 206000.0, nu: float = 0.3) -> dict | None:
    """ผนังที่เริ่มโก่งเฉพาะที่เร็วที่สุดของหน้าตัด (Section หรือข้อความหน้าตัด รวมหน้าตัดประกอบ) — None ถ้าไม่มีผนังที่ตรวจได้

    σcr = k·π²E / (12(1−ν²)) · (t/b)²  แผ่นยาวรับแรงอัดสม่ำเสมอ ขอบรองรับแบบบานพับ: k = 4 ขอบรองรับสองข้าง · 0.43 ขอบหนึ่งข้างอิสระ
    ค่าโดยประมาณ: ไม่คิดการช่วยกันของผนังข้างเคียง ความเค้นที่ไม่สม่ำเสมอบนผนัง รอยเชื่อมกับแผ่นพื้น และกำลังหลังโก่ง
    """
    sec = sx.parse(sec)
    base = math.pi ** 2 * E / (12 * (1 - nu * nu))
    best = None
    for kind, name, d in sec.dims.get("pieces") or [(sec.kind, sec.name, sec.dims)]:
        if kind == "channel" and d.get("lip", 0) > d.get("t", 0):
            kind = "c"
        for nm, b, t, k in _walls(kind, d):
            if b <= 0 or t <= 0:
                continue
            q = {"wall": nm, "b": b, "t": t, "k": k, "slender": b / t, "sig_cr": k * base * (t / b) ** 2, "piece": name}
            if best is None or q["sig_cr"] < best["sig_cr"]:
                best = q
    return best
