"""รูปทรงจริงจากไฟล์ CAD สำหรับวาดภาพ 3 มิติในหน้าโครงสร้าง FEA

รับผิวของทุกชิ้นจาก step.read(faces=True) แล้ว
  * ย้ายเป็นพิกัดเดียวกับโมเดลคำนวณ (x = หน้าไปท้าย เริ่มที่ขอบหน้าพื้น · y = ซ้ายขวา ศูนย์ที่กลางพื้น · z = ขึ้น ศูนย์ที่กลางความหนาพื้น)
  * ตัดผิวยาวเป็นท่อนสั้น — ตัววาดเรียงลำดับหน้าหลังด้วยจุดกลางของผิว ผิวยาวทั้งเส้นจะบังกันผิด
  * คุมจำนวนชิ้นไม่ให้เครื่องช้าหมุนภาพไม่ไหว โดยตัดของที่มองไม่เห็นออกก่อน (ขอบความหนาแผ่น ผิวจิ๋วของน็อต)
ผลเป็น dict ของลิสต์ตัวเลขล้วน ส่งเป็น JSON ให้หน้าเว็บวาด
"""
from __future__ import annotations

import math

import numpy as np

MAX_PIECE = 320.0        # มม. — ความยาวท่อนผิวสูงสุด
MIN_WIDTH = 12.0         # ผิวที่แคบกว่านี้ไม่ต้องตัด (บังผิดก็มองไม่ออก)


def _clip(ring: list, ef: list, axis: int, c: float, less: bool):
    """ตัดวงด้วยระนาบ แกน axis = c เก็บด้าน ≤ c (less) หรือ ≥ c · ef[i] = ขอบจากจุด i ไปจุดถัดไปเป็นขอบจริงของผิว"""
    out, oe = [], []
    n = len(ring)
    inside = [(p[axis] <= c + 1e-9) if less else (p[axis] >= c - 1e-9) for p in ring]
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        ia, ib = inside[i], inside[(i + 1) % n]
        if ia:
            out.append(a)
            oe.append(ef[i])
        if ia != ib:
            t = (c - a[axis]) / (b[axis] - a[axis])
            out.append(tuple(a[k] + t * (b[k] - a[k]) for k in range(3)))
            oe.append(ef[i] if ib else False)       # ออกจากด้านใน → ขอบถัดไปวิ่งตามรอยตัด
    return out, oe


def _pieces(rings: list, efs: list) -> list:
    """ตัดรูปหลายเหลี่ยม (วงนอก + รู) เป็นท่อนยาวไม่เกิน MAX_PIECE ตามแกนที่ยาวที่สุด ทำซ้ำได้อีกแกน"""
    out, stack = [], [(rings, efs, 0)]
    while stack:
        rg, ef, depth = stack.pop()
        outer = rg[0]
        lo = [min(p[k] for p in outer) for k in range(3)]
        hi = [max(p[k] for p in outer) for k in range(3)]
        ext = [hi[k] - lo[k] for k in range(3)]
        a = ext.index(max(ext))
        if ext[a] <= MAX_PIECE * 1.3 or sorted(ext)[1] < MIN_WIDTH or depth >= 3:
            out.append((rg, ef))
            continue
        n = int(math.ceil(ext[a] / MAX_PIECE))
        for k in range(n):
            c0, c1 = lo[a] + ext[a] * k / n, lo[a] + ext[a] * (k + 1) / n
            nr, ne = [], []
            for i, (r, e) in enumerate(zip(rg, ef)):
                if k > 0:
                    r, e = _clip(r, e, a, c0, False)
                if k < n - 1 and len(r) >= 3:
                    r, e = _clip(r, e, a, c1, True)
                if len(r) >= 3:
                    nr.append(r)
                    ne.append(e)
                elif i == 0:
                    break
            if nr and len(nr[0]) >= 3:
                stack.append((nr, ne, depth + 1))
    return out


def transform(ax_x: int, ax_y: int, up: int, front_low: bool, up_sign: float,
              x_lo: float, x_hi: float, y_mid: float, level: float):
    """เมทริกซ์และเวกเตอร์เลื่อน: พิกัด CAD → พิกัดโมเดลคำนวณ (หมุนล้วน ไม่กลับซ้ายขวา)"""
    A = np.zeros((3, 3))
    A[0, ax_x] = 1.0 if front_low else -1.0
    A[2, up] = up_sign
    A[1, ax_y] = 1.0
    if np.linalg.det(A) < 0:
        A[1, ax_y] = -1.0
    b = np.array([-x_lo if front_low else x_hi, -A[1, ax_y] * y_mid, -up_sign * level])
    return A, b


def build(solids: list, A: np.ndarray, b: np.ndarray, budget: int = 60000) -> dict | None:
    """solids = [{"name", "role", "raw": ชิ้นจาก step.read(faces=True)}] → ข้อมูลวาดภาพ หรือ None ถ้าไม่มีผิว

    "view" (ถ้ามี) = กลุ่มของโมเดลคำนวณที่ชิ้นนี้ตรงกับ ใช้แทน role ตอนลงสีผล เช่น คันลากของหางลาก
    """
    P = []                     # ท่อนผิว: [ชิ้น, ธง, แนวตั้งฉาก, สี, วง, ขอบจริง, เส้นทแยง, ความกว้างโดยประมาณ]
    info, cols, col_ix = [], [], {}
    for s in solids:
        fc = s["raw"].get("faces")
        if not fc or s["role"] == "skip" or not len(fc["pts"]):
            continue
        pts = fc["pts"] @ A.T + b
        si = len(info)
        info.append({"n": (s["name"] or "")[:40], "r": s.get("view") or s["role"],
                     "b": [round(float(v), 1) for v in (*pts.min(axis=0), *pts.max(axis=0))]})
        rl, o, ri = fc["rings"], 0, 0
        for nring, nrm, flag, col in fc["polys"]:
            rings = []
            for _ in range(nring):
                m = rl[ri]
                rings.append([tuple(p) for p in pts[o:o + m].tolist()])
                o, ri = o + m, ri + 1
            nv = A @ nrm
            ci = -1
            if col:
                key = tuple(int(round(max(0.0, min(1.0, c)) * 255)) for c in col)
                if key not in col_ix:
                    col_ix[key] = len(cols)
                    cols.append(list(key))
                ci = col_ix[key]
            for rg, ef in _pieces(rings, [[True] * len(r) for r in rings]):
                q = np.asarray(rg[0])
                diag = float(np.linalg.norm(np.ptp(q, axis=0)))
                if diag < 3.0:
                    continue
                area = float(np.linalg.norm(np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0))) / 2
                P.append((si, flag | (4 if len(rg) > 1 else 0), nv, ci, rg, ef, diag, area / diag))
    if not P:
        return None
    total, dropped = len(P), 0
    for test in (lambda p: p[7] < 4.0 and not p[1] & 1, lambda p: p[6] < 8, lambda p: p[6] < 15,
                 lambda p: p[6] < 25, lambda p: p[6] < 40, lambda p: p[6] < 70):
        if len(P) <= budget:
            break
        P = [p for p in P if not test(p)]
    dropped = total - len(P)
    vid: dict = {}
    v: list = []
    ps, pf, pn, pc, rn, rlen, rix, ref = [], [], [], [], [], [], [], []
    for si, flag, nv, ci, rg, ef, _d, _w in P:
        ps.append(si)
        pf.append(flag)
        pn.extend(int(round(float(c) * 100)) for c in nv)
        pc.append(ci)
        rn.append(len(rg))
        for r, e in zip(rg, ef):
            rlen.append(len(r))
            for p_, e_ in zip(r, e):
                key = (int(round(p_[0] * 10)), int(round(p_[1] * 10)), int(round(p_[2] * 10)))
                i = vid.get(key)
                if i is None:
                    i = vid[key] = len(vid)
                    v.extend((key[0] / 10, key[1] / 10, key[2] / 10))
                rix.append(i)
                ref.append(1 if e_ else 0)
    va = np.asarray(v).reshape(-1, 3)
    return {"v": v, "solids": info, "cols": cols, "ps": ps, "pf": pf, "pn": pn, "pc": pc, "rn": rn, "rl": rlen,
            "ri": rix, "re": ref, "box": [round(float(c), 1) for c in (*va.min(axis=0), *va.max(axis=0))],
            "pieces": len(P), "dropped": dropped}
