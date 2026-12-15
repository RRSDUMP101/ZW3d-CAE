"""แปลงชิ้นงานจากไฟล์แบบ 3 มิติ เป็นค่าของโมเดลโครงสร้าง (พื้น คานขวาง คานยาว คานขอบ คานกลาง ฝา)

หลักการ: โมเดล FEA ของโปรแกรมเป็นแผ่น + คาน ไม่ได้แบ่ง Mesh จากก้อนทึบโดยตรง จึงต้อง "อ่านแบบ" ให้ออกว่า
ชิ้นไหนเป็นอะไร หน้าตัดอะไร หนาเท่าไร อยู่ตรงไหน — งานเดียวกับที่คนกรอกฟอร์ม แต่โปรแกรมวัดจากแบบให้

ขั้นตอน
  1. หาแผ่นพื้น (แผ่นบางที่ใหญ่ที่สุด) → แกนตั้ง · ด้านยาว = แกนตามยาวของกระบะ
  2. ชิ้นใต้พื้นที่ยาวตามขวาง = คานขวาง · ยาวตามยาว = คานยาว/คานกลาง/คานขอบ (แยกด้วยตำแหน่ง)
  3. อ่านรูปหน้าตัดจากผนังของชิ้น (ผิวระนาบคู่ที่ห่างกันเท่าความหนา): กล่อง · ราง · ตัวยู · ฉาก · แบน
  4. ชิ้นที่ไม่เข้าพวก (ขายึด บานพับ ตะแกรง ฝาเปิดได้) รวมเป็นน้ำหนักอย่างเดียว
ผลที่ได้เป็นข้อเสนอให้ผู้ใช้ตรวจในฟอร์มก่อนวิเคราะห์ พร้อมรายการสิ่งที่โปรแกรมไม่แน่ใจ
"""
from __future__ import annotations

import math
import re

import numpy as np

RHO = 7.85e-6          # กก./มม.³
ROLE_LABEL = {"floor": "แผ่นพื้น", "cross": "คานขวาง", "rail": "คานยาว", "spine": "คานกลางใต้พื้น",
              "inner": "คานยาวคู่ในใต้พื้น", "lower": "คานขวางล่าง (ระดับคานยาว)",
              "edge": "คานขอบข้าง", "edge_front": "คานขอบหน้า", "edge_rear": "คานขอบท้าย",
              "front": "ฝาหน้า", "side": "ฝาข้าง", "tail": "ฝาท้าย", "mount": "ฐานรองบนแชสซี",
              "rib": "กระดูกพื้นตามยาว", "out": "คานยื่นรับขอบพื้น",
              "long": "คานตามยาวอื่น", "box": "ตู้ (ผนัง หลังคา ประตู เสา — คิดเป็นน้ำหนักรอบขอบพื้น)",
              "hinge": "หูบานพับท้าย (คิดเป็นน้ำหนัก)",
              "sub": "เฟรมล่าง ชุดยก และชิ้นใต้กระบะ (ไม่ยกไปกับกระบะ — ไม่นับเป็นน้ำหนักกระบะ)",
              "other": "ชิ้นส่วนอื่น (คิดเป็นน้ำหนัก)"}


class RecognizeError(ValueError):
    pass


def _thickness(pl: np.ndarray, limit: float = 26.0) -> float | None:
    """ความหนาผนัง = ระยะระหว่างผิวระนาบคู่ขนานที่ซ้อนทับกัน ซึ่งพบมากที่สุด (ถ่วงด้วยพื้นที่)

    ไม่ใช้ทิศของเวกเตอร์ตั้งฉาก เพราะ STEP ไม่รับประกันว่าชี้ออกจากเนื้อเหล็ก
    """
    if len(pl) < 2:
        return None
    if len(pl) > 260:
        pl = pl[np.argsort(-pl[:, 4])[:260]]
    n, d, a = pl[:, :3], pl[:, 3], pl[:, 4]
    dot = n @ n.T
    i, j = np.nonzero(np.abs(dot) > 0.999)
    keep = i < j
    i, j = i[keep], j[keep]
    gap = np.abs(d[i] - np.sign(dot[i, j]) * d[j])
    lo, hi = pl[:, 8:11], pl[:, 11:14]
    pad = gap[:, None] + 0.5
    over = ((lo[i] <= hi[j] + pad) & (lo[j] <= hi[i] + pad)).all(axis=1)
    ok = (gap > 0.35) & (gap < limit) & over
    if not ok.any():
        return None
    g, w = np.round(gap[ok] * 20) / 20, np.minimum(a[i[ok]], a[j[ok]])
    vals, inv = np.unique(g, return_inverse=True)
    score = np.bincount(inv, weights=w)
    return float(vals[int(score.argmax())]) if score.max() > 0 else None


def _walls(pl: np.ndarray, axis: int, lat: int, up: int, t: float, length: float) -> list[dict]:
    """ผนังของชิ้นยาว (ยาวตามแกน axis) = ผิวระนาบสองผิวที่ขนานกันห่างเท่าความหนา

    คืน [{"dir": "v" ผนังตั้ง | "h" ผนังนอน, "pos": ตำแหน่งกึ่งกลางความหนา, "a", "b": ช่วงของผนังตามแกนขวางอีกแกน}]
    """
    walls = []
    for k, o, tag in ((lat, up, "v"), (up, lat, "h")):
        sel = pl[np.abs(pl[:, k]) > 0.96]                    # ยอมผนังเอียงได้ราว 15° (ตัวยูปากบาน)
        if not len(sel):
            continue
        pos = np.round(sel[:, 5 + k] * 10) / 10              # ตำแหน่งผิว = กึ่งกลางกรอบของผิวตามแกนตั้งฉาก
        slant = bool((np.abs(sel[:, k]) < 0.995).any())
        strips = []
        for p in np.unique(pos):
            f = sel[pos == p]
            f = f[np.argsort(f[:, 8 + o])]
            cur = None
            for row in f:
                a, b, area = row[8 + o], row[11 + o], row[4]
                if cur is not None and a <= cur[2] + 1.0:
                    cur[2], cur[3] = max(cur[2], b), cur[3] + area
                else:
                    cur = [float(p), a, b, area]
                    strips.append(cur)
        strips = [q for q in strips if q[2] - q[1] >= 2.2 * t and q[3] >= 0.4 * (q[2] - q[1]) * length]
        tol = max(0.25, 0.12 * t) + (0.6 if slant else 0.0)
        used = set()
        for i, (p, a, b, _) in enumerate(strips):
            for j, (p2, a2, b2, _) in enumerate(strips):
                if j in used or i in used or i == j or abs((p2 - p) - t) > tol:
                    continue
                if min(b, b2) - max(a, a2) >= 0.6 * min(b - a, b2 - a2):
                    used.update((i, j))
                    walls.append({"dir": tag, "pos": (p + p2) / 2, "a": min(a, a2), "b": max(b, b2)})
                    break
    # ต่อปลายผนังให้ชนกันที่มุมพับ (รัศมีพับไม่มีผิวระนาบ จึงเหลือช่องว่างราว 2–4 เท่าความหนา)
    reach = 4.0 * t + 2.0
    ext = [dict(w) for w in walls]
    for w, e in zip(walls, ext):
        for end in ("a", "b"):
            for q in walls:
                if q["dir"] != w["dir"] and abs(q["pos"] - w[end]) <= reach and q["a"] - reach <= w["pos"] <= q["b"] + reach:
                    e[end] = q["pos"]
                    break
    return ext


def _props(walls: list[dict], t: float, lo_up: float, hi_up: float) -> tuple[float, float, float]:
    """พื้นที่ · โมเมนต์ความเฉื่อยดัดแนวตั้ง · โมดูลัสหน้าตัด ของหน้าตัดผนังบางตามที่วัดได้จริง"""
    parts = []                                               # (พื้นที่, ศูนย์ถ่วงแนวตั้ง, ความเฉื่อยของตัวเอง)
    for w in walls:
        ln = w["b"] - w["a"]
        if w["dir"] == "v":
            parts.append((t * ln, (w["a"] + w["b"]) / 2, t * ln ** 3 / 12))
        else:
            parts.append((t * ln, w["pos"], ln * t ** 3 / 12))
    area = sum(p[0] for p in parts)
    if area <= 0:
        return 0.0, 0.0, 0.0
    zc = sum(p[0] * p[1] for p in parts) / area
    iy = sum(p[2] + p[0] * (p[1] - zc) ** 2 for p in parts)
    return area, iy, iy / max(hi_up - zc, zc - lo_up, 1e-6)


def _r(v: float) -> str:
    return f"{round(v * 2) / 2:g}"


def _match(fmt, target: float, lo: float, hi: float) -> float:
    """หาขนาด b ที่ทำให้โมดูลัสหน้าตัดของหน้าตัดมาตรฐานเท่าค่าที่วัดได้ (แบ่งครึ่งช่วง)"""
    from ..fea import sections as sx
    z = lambda b: sx.parse(fmt(b)).Zy
    if z(lo) >= target:
        return lo
    if z(hi) <= target:
        return hi
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if z(mid) < target else (lo, mid)
    return (lo + hi) / 2


def _free_edge(pl: np.ndarray, axis: int, lat: int, up: int, w: dict, t: float, length: float) -> float | None:
    """ระดับขอบอิสระของผนังตั้ง = ผิวแคบ (กว้างราวความหนา) ที่ปลายผนัง ซึ่งยาวตามชิ้นมากที่สุด

    ผนังที่มีหูหรือแผ่นปิดปลายยื่นลึกกว่าตัวชิ้น (เช่น ตัวยูลึก 50 ที่ปลายมีหูลึก 75) ขอบอิสระของตัวชิ้นจะยาวเกือบตลอดชิ้น
    ส่วนขอบของหูสั้นแค่ช่วงปลาย — ความลึกหน้าตัดต้องวัดถึงขอบที่ยาวที่สุด ไม่ใช่กรอบนอกของชิ้น
    คืนระดับ (พิกัดแกนตั้ง) หรือ None ถ้าไม่พบขอบที่ยาวเกินครึ่งชิ้น
    """
    if not len(pl):
        return None
    sel = pl[(np.abs(pl[:, up]) > 0.99) & (pl[:, 11 + lat] - pl[:, 8 + lat] <= 1.6 * t + 0.3)
             & (np.abs(pl[:, 5 + lat] - w["pos"]) <= t) & (pl[:, 5 + up] >= w["a"] - 1.0) & (pl[:, 5 + up] <= w["b"] + 1.0)]
    if not len(sel):
        return None
    lev = np.round(sel[:, 5 + up] * 2) / 2
    best, cover = None, 0.0
    for v in np.unique(lev):
        f = sel[lev == v]
        c = float((f[:, 11 + axis] - f[:, 8 + axis]).sum())
        if c > cover:
            best, cover = float(v), c
    return best if cover >= 0.5 * length else None


def _section(s: dict, axis: int, lat: int, up: int, fs: float | None = None) -> dict:
    """รูปหน้าตัดของชิ้นยาว: กล่อง · ตัวยู (มี/ไม่มีปีก) · ราง · C · ฉาก · แบน — คืน {"sec", "note"}

    หน้าตัดที่ไม่สมมาตรบนล่าง (ตัว Z ปีกไม่เท่า มีบ่ารับพื้น) แทนด้วยรางปีกเท่าที่โมดูลัสหน้าตัดเท่าของจริง
    เพื่อให้ความเค้นที่คำนวณได้ตรง และค่าความแข็งอยู่ด้านปลอดภัย
    fs = ฝั่งที่พื้นอยู่ตามแกนตั้ง (+1 = ทางพิกัดมาก, −1 = ทางพิกัดน้อย) ใช้บอกว่าตัวยู/ฉากคว่ำหรือหงาย ('@180')
    ความลึกหน้าตัดวัดจากผนังจริง ไม่ใช่กรอบนอก (ปลายชิ้นที่มีหูยื่นลึกกว่าตัวชิ้นไม่นับ) — 2.12
    """
    lo, hi = np.array(s["lo"], float), np.array(s["hi"], float)
    h, b, length = float(hi[up] - lo[up]), float(hi[lat] - lo[lat]), float(hi[axis] - lo[axis])
    t = s["t"]
    raw = s.get("raw") or {}
    pl = s["planes"]
    if raw.get("ncurved") and abs(h - b) <= 0.08 * max(h, b) and (not len(pl) or bool((np.abs(pl[:, axis]) > 0.99).all())):
        # ชิ้นกลม (ผิวระนาบมีแค่ฝาปลาย): ท่อหรือเพลาตัน — ความหนาผนังจากปริมาตร A = V / ยาว (2.12)
        d = (h + b) / 2
        v = _volume(raw)
        if v and length > 0:
            a = min(v / length, math.pi * d * d / 4)
            tp = (d - math.sqrt(max(d * d - 4 * a / math.pi, 0.0))) / 2
            if tp >= 0.45 * d:
                return {"sec": f"pipe {_r(d)}x{_r(0.49 * d)}", "note": "เพลาหรือแท่งกลมตัน (คิดเป็นท่อผนังหนาเกือบเต็ม)"}
            return {"sec": f"pipe {_r(d)}x{round(tp, 1):g}", "note": ""}
    if not t or t > min(h, b) / 2.05:                        # ไม่มีผนังบาง: เหล็กแบนหรือแท่งตัน
        t2 = min(h, b)
        return {"sec": f"flat {_r(h)}x{_r(t2)}" if h >= b else f"flat {_r(b)}x{_r(t2)}@90", "note": ""}
    tt = _r(t) if abs(t * 2 - round(t * 2)) < 0.11 else f"{t:g}"
    walls = _walls(s["planes"], axis, lat, up, t, length)
    vert = [w for w in walls if w["dir"] == "v" and w["b"] - w["a"] >= 0.5 * h]
    lips = [w for w in walls if w["dir"] == "v" and 2.5 * t <= w["b"] - w["a"] < 0.5 * h]
    hz = [w for w in walls if w["dir"] == "h" and w["b"] - w["a"] >= 2.5 * t]
    deep = ""
    if len(vert) >= 2:
        # ความลึกตามผนัง: ขอบอิสระที่ยาวเกือบตลอดชิ้นอยู่ตื้นกว่ากรอบนอก = ปลายชิ้นมีหู/แผ่นยื่น
        cut = []
        for w in vert:
            ev = _free_edge(s["planes"], axis, lat, up, w, t, length)
            if ev is not None:
                cut.append((ev - lo[up], "lo") if ev - lo[up] < hi[up] - ev else (hi[up] - ev, "hi"))
        trim = [c for c in cut if c[0] > 2 * t]
        if trim and len(trim) == len(cut) and len({c[1] for c in trim}) == 1 \
                and max(c[0] for c in trim) - min(c[0] for c in trim) <= t:
            d_, side = min(c[0] for c in trim), trim[0][1]
            if h - d_ >= 4 * t:
                deep = f"ความลึกหน้าตัดตามผนัง {h - d_:.0f} มม. (กรอบชิ้น {h:.0f} มม. — ปลายชิ้นมีส่วนยื่น)"
                if side == "lo":
                    lo[up] += d_
                else:
                    hi[up] -= d_
                h -= d_
                for w in walls:
                    if w["dir"] == "v":
                        w["a"], w["b"] = max(w["a"], float(lo[up])), min(w["b"], float(hi[up]))
                hz = [w for w in hz if lo[up] - t <= w["pos"] <= hi[up] + t]
    if len(vert) >= 2:
        p1, p2 = min(w["pos"] for w in vert), max(w["pos"] for w in vert)
        bw = p2 - p1 + t
        close = [w for w in hz if w["a"] <= p1 + 3 * t and w["b"] >= p2 - 3 * t]
        if len(close) >= 2 and max(w["pos"] for w in close) - min(w["pos"] for w in close) >= 0.5 * h:
            return {"sec": f"box {_r(h)}x{_r(bw)}x{tt}", "note": deep}
        fl = (b - bw) / 2
        outside = [w for w in hz if w["a"] < p1 - 1.5 * t or w["b"] > p2 + 1.5 * t]
        note = "" if close else "ไม่พบแผ่นปิดระหว่างเอวสองข้าง คิดเป็นตัวยู — ตรวจกับแบบ"
        # ท้องตัวยูอยู่ฝั่งพื้น = คว่ำ (ปากลง) — หน้าตัดมาตรฐาน 'hat' ท้องอยู่ล่าง ปากหงายขึ้นแนบพื้น
        down = ""
        if close and fs:
            mid = (lo[up] + hi[up]) / 2
            cpos = max(close, key=lambda w: w["b"] - w["a"])["pos"]
            if (cpos - mid) * fs > 0.25 * h:
                down = "@180"
                note = " · ".join(q for q in (note, "ตัวยูคว่ำ (ท้องแนบพื้น ปากลง)") if q)
        note = " · ".join(q for q in (note, deep) if q)
        if fl > 1.5 * t and outside:
            return {"sec": f"hat {_r(h)}x{_r(bw)}x{tt}x{_r(fl)}{down}", "note": note}
        return {"sec": f"hat {_r(h)}x{_r(bw)}x{tt}{down}", "note": note}
    if len(vert) == 1:
        pw = vert[0]["pos"]
        flanges, at = [], []
        for side, edge_pos in ((-1, lo[up]), (1, hi[up])):
            grp = [w for w in hz if abs(w["pos"] - edge_pos) <= 0.25 * h]
            if grp:
                right, left = max(w["b"] for w in grp) - pw, pw - min(w["a"] for w in grp)
                flanges.append((max(right, left) + t / 2, 1 if right >= left else -1))
                at.append(side)
        if len(flanges) == 2:
            (f1, s1), (f2, s2) = flanges
            geo = (f1 + f2) / 2
            odd = s1 != s2 or abs(f1 - f2) > 0.15 * max(f1, f2) or len(hz) > 2
            if not odd:
                lip = float(np.mean([w["b"] - w["a"] for w in lips])) + t / 2 if len(lips) >= 2 else 0.0
                if lip > 3 * t:
                    return {"sec": f"c {_r(h)}x{_r(geo)}x{_r(lip)}x{tt}", "note": ""}
                return {"sec": f"channel {_r(h)}x{_r(geo)}x{tt}", "note": ""}
            _, _, zy = _props(walls, t, lo[up], hi[up])
            beq = _match(lambda v: f"channel {h:g}x{v:g}x{t:g}", zy, 2.5 * t, max(f1, f2))
            what = "ตัว Z" if s1 != s2 else "รางที่ปีกบนล่างไม่เท่ากัน" if len(hz) <= 2 else "รางพับหลายชั้น"
            return {"sec": f"channel {_r(h)}x{_r(beq)}x{tt}",
                    "note": f"หน้าตัดจริงเป็น{what} (ปีก {f1:.0f} และ {f2:.0f} มม.) แทนด้วยรางปีกเท่าที่รับแรงดัดได้เท่ากัน"}
        if len(flanges) == 1:
            # ฉากมาตรฐานขานอนอยู่ล่าง — ขานอนอยู่ฝั่งพื้น = คว่ำ
            if fs and at[0] == (1 if fs > 0 else -1):
                return {"sec": f"angle {_r(h)}x{_r(flanges[0][0])}x{tt}@180", "note": "ฉากคว่ำ (ขานอนอยู่บน)"}
            return {"sec": f"angle {_r(h)}x{_r(flanges[0][0])}x{tt}", "note": ""}
        return {"sec": f"flat {_r(h)}x{tt}", "note": ""}
    wide = [w for w in hz if w["b"] - w["a"] >= 0.5 * b]
    if len(wide) >= 2:
        return {"sec": f"channel {_r(b)}x{_r(h)}x{tt}@90", "note": "รางวางนอน (เอวขนานกับพื้น)"}
    if len(wide) == 1:
        return {"sec": f"flat {_r(b)}x{tt}@90", "note": ""}
    # อ่านผนังไม่ออก (ผนังเอียงหรือผิวโค้ง): ประมาณจากกรอบนอก
    return {"sec": f"hat {_r(h)}x{_r(b)}x{tt}",
            "note": "อ่านรูปหน้าตัดไม่ชัด (ผนังเอียงหรือโค้ง) ประมาณเป็นตัวยูจากขนาดกรอบนอก — ตรวจกับแบบ"}


def _volume(raw: dict) -> float | None:
    """ปริมาตรเนื้อเหล็ก (มม.³) จากผิวปิดของชิ้น ด้วยทฤษฎีไดเวอร์เจนซ์ — None ถ้าคิดไม่ได้

    ชิ้นที่ทุกผิวเป็นระนาบ: ค่าพอดี · ชิ้นที่มีผิวทรงกระบอก (มุมพับ ท่อ เพลา): คิดจากผิวที่อ่านพร้อมภาพ (แบ่งเป็นแถบ)
    """
    v = raw.get("vol")
    if v is None:
        v = (raw.get("faces") or {}).get("vol")
    if v is None or v <= 0:
        return None
    pts = raw.get("pts")
    if pts is not None and len(pts) >= 4:                    # ทิศผิวในไฟล์ไม่สม่ำเสมอ: ปริมาตรเกินกรอบชิ้น = เชื่อไม่ได้
        fc = raw.get("faces") or {}
        box = np.vstack([pts, fc["pts"]]) if len(fc.get("pts", [])) else pts
        if v > 1.01 * float(np.prod(np.maximum(np.ptp(box, axis=0), 1e-3))):
            return None
    return float(v)


def _mass(s: dict) -> float:
    """มวล (กก.) = ปริมาตรจากผิวปิดของชิ้น × ความหนาแน่น (2.12 — เดิมใช้ ความหนา × พื้นที่ผิวระนาบ ÷ 2 × 1.08
    ซึ่งเกินจริง 9–11 % กับชิ้นมุมฉาก) · คิดปริมาตรไม่ได้ (ผิวโค้งชนิดอื่น) จึงใช้วิธีเดิม ไม่เกินปริมาตรกรอบ"""
    if s.get("kg") is not None:                              # แท่งตันที่ผู้ใช้บอกว่าของจริงเป็นเหล็กกล่อง
        return s["kg"]
    v = _volume(s["raw"]) if s.get("raw") else None
    if v is not None and s.get("t") and len(s["raw"]["planes"]):
        est = s["t"] * float(s["raw"]["planes"][:, 4].sum()) / 2   # ผนังบาง: ปริมาตรต้องใกล้ ความหนา × ผิว ÷ 2
        if not 0.6 * est <= v <= 1.4 * est:
            v = None
    if v is not None:
        return v * RHO
    s = s.get("own") and {**s, **s["own"]} or s             # ชิ้นแรกของแนวที่รวมหลายท่อน: น้ำหนักเฉพาะท่อนตัวเอง
    ext = s["hi"] - s["lo"]
    t = s["t"] or _thickness(s["planes"], 1e9) or float(ext.min())
    area = float(s["planes"][:, 4].sum()) if len(s["planes"]) else 0.0
    vol_box = float(np.prod(np.maximum(ext, 0.1)))
    return min(t * area / 2 * 1.08, vol_box) * RHO


# บทบาทของชิ้นในแบบ → กลุ่มน้ำหนักในโมเดล (Model.mass_by_group) ใช้เทียบน้ำหนักทีละกลุ่ม
MASS_GROUP = {"floor": "floor", "cross": "cross", "rail": "rail", "spine": "spine", "inner": "inner", "lower": "lower",
              "rib": "rib", "out": "cross", "edge": "edge", "edge_front": "edge", "edge_rear": "edge", "front": "walls", "side": "walls", "tail": "tail"}


def _reconcile(spec: dict, solids: list, kind: str, warnings: list) -> tuple[float, dict]:
    """น้ำหนักส่วนที่ไม่อยู่ในโมเดล = ชิ้นที่ไม่ใช่โครงสร้าง + ส่วนต่างรายกลุ่ม (ในแบบ − ในโมเดล ไม่ติดลบ) — 2.12

    ไม่นับล้อ เพลา (อยู่ใต้แหนบ: unsprung_kg) และชิ้นคันลาก/คานรับคันลาก (โมเดลสร้างเป็นคานแล้ว) ซ้ำ
    ชิ้นของตู้ (บทบาท "box") แยกออก ไม่รวมในน้ำหนักส่วนที่ไม่อยู่ในโมเดล — วางเป็นรายการน้ำหนักตู้รอบขอบพื้นแยกต่างหาก (2.13)
    คืน (กก., ข้อมูลสำหรับหน้าตรวจ)
    """
    from ..fea import body
    cad: dict[str, float] = {}
    loose = wheel = boxed = sub = carried = 0.0
    L_, W_ = float(spec["L"]), float(spec["W"])
    zones: dict[str, list] = {}                              # ดั้มพ์ (2.36): ชิ้นที่ไม่ใช่โครงสร้าง แยกตามตำแหน่งที่ยึดกับกระบะ
    side_kg = (spec.get("sides") or {}).get("kg") if kind == "dump" and not (spec.get("sides") or {}).get("structural", True) else None
    for s in solids:
        if s["role"] in ("skip",):
            continue
        kg = _mass(s)
        if s.get("view") == "wheel":
            wheel += kg
            continue
        if s["role"] == "box":
            boxed += kg
            continue
        if s["role"] == "sub":                               # เฟรมล่าง ชุดยก: อยู่กับแชสซี ไม่ใช่น้ำหนักกระบะ
            sub += kg
            continue
        if s["role"] == "side" and side_kg is not None:      # ฝาข้างเปิดได้: โมเดลวางเป็นน้ำหนักที่ขอบพื้นแล้ว (sides.kg)
            carried += kg
            continue
        if s.get("edge_kg"):                                 # พื้นพับขอบ: เนื้อขอบพับนับเป็นคานขอบ
            cad["edge"] = cad.get("edge", 0.0) + min(kg, s["edge_kg"])
            kg -= min(kg, s["edge_kg"])
        g = "drawbar" if (s.get("view") == "drawbar" or s.get("tow")) else MASS_GROUP.get(s["role"])
        if g == "tail" and kind != "dump" or g == "walls" and not spec.get("front") and kind != "dump":
            g = None
        if g is None:
            loose += kg
            if kind == "dump" and "x" in s:
                xc_, x0_, x1_ = (s["x"][0] + s["x"][1]) / 2, max(0.0, s["x"][0]), min(L_, s["x"][1])
                z = ("front" if xc_ <= 0.08 * L_ else "rear" if xc_ >= 0.92 * L_
                     else "sides" if min(abs(s["y"][0]), abs(s["y"][1])) >= W_ / 2 - 200 and x1_ > x0_ else "mid")
                q = zones.setdefault(z, [0.0, L_, 0.0])
                q[0], q[1], q[2] = q[0] + kg, min(q[1], x0_), max(q[2], x1_)
        else:
            cad[g] = cad.get(g, 0.0) + kg
    model: dict[str, float] = {}
    try:
        m, meta = body.build({**spec, "extra_kg": 0, "extra_items": []})
        for g, kg in m.mass_by_group().items():
            g2 = "walls" if g in ("side", "front", "top", "post") else g
            if g != body.LUMP:
                model[g2] = model.get(g2, 0.0) + kg
        model["tail"] = float(meta.get("tail_kg") or 0.0)
    except (ValueError, KeyError, IndexError, TypeError, ZeroDivisionError):
        model = {}
    rows, add = [], 0.0
    for g in sorted(set(cad) | set(model)):
        c, mo = cad.get(g, 0.0), model.get(g, 0.0)
        d = max(0.0, c - mo) if model else 0.0
        add += d
        rows.append({"group": g, "cad_kg": round(c, 1), "model_kg": round(mo, 1), "add_kg": round(d, 1)})
    if not model:                                            # สร้างโมเดลไม่ได้ (ค่าไม่ครบ): ใช้น้ำหนักชิ้นที่ไม่ใช่โครงสร้างอย่างเดียว
        add = 0.0
    extra = loose + add
    cad_kg = loose + carried + sum(cad.values())
    steel = sum(model.values())
    big = [r for r in rows if r["add_kg"] >= 1.0]
    warnings.append(f"น้ำหนักชิ้นในแบบรวม {cad_kg + boxed:,.0f} กก. (ไม่รวมล้อ เพลา{' และเฟรมล่าง' if sub > 0.5 else ''})"
                    + (f" · ตู้ {boxed:,.0f} กก. (วางรอบขอบพื้น แยกรายการ)" if boxed else "")
                    + f" · เหล็กที่โมเดลคิดกำลัง {steel:,.0f} กก. "
                    f"· น้ำหนักส่วนที่ไม่อยู่ในโมเดล {extra:,.0f} กก. (ชิ้นที่ไม่ใช่โครงสร้าง {loose:,.0f}"
                    + (" · ส่วนต่างรายกลุ่ม " + " · ".join(f"{body.GROUP_LABEL.get(r['group'], r['group'])} +{r['add_kg']:,.1f}"
                                                         for r in big) if big else "") + " กก.)")
    return extra, {"cad_kg": round(cad_kg, 1), "model_kg": round(steel, 1), "loose_kg": round(loose, 1),
                   "add_kg": round(add, 1), "wheel_kg": round(wheel, 1), "box_kg": round(boxed, 1), "groups": rows,
                   "sub_kg": round(sub, 1), "carried_kg": round(carried, 1),
                   "zones": {k: [round(v[0], 1), round(v[1]), round(v[2])] for k, v in zones.items()}}


FRONT_WORDS = ("หน้า", "front", "หัว")
REAR_WORDS = ("ท้าย", "หลัง", "rear", "back", "tail")
WHEEL_WORDS = ("ล้อ", "ยาง", "wheel", "tyre", "tire")
def _tow_frame(spec: dict, solids: list, parts: list, arms: list, mid_bar: list, side_arms: list, axes: tuple,
               L: float, read: list, warnings: list) -> None:
    """ชิ้นของโครงคันลากที่โมเดลรับเป็นโครงสร้างตั้งแต่รุ่น 2.31: คานขวางหน้า · ค้ำระหว่างแขน · คานกลางโครงบน · แผ่นประกบ

    อ่านจากตำแหน่งและรูปชิ้นอย่างเดียว (ไม่อ่านชื่อชิ้น) — ชิ้นที่รับเข้าโมเดลถูกทำเครื่องหมาย จึงไม่นับน้ำหนักซ้ำ
    """
    ax_x, ax_y, up, up_sign = axes
    tw = spec["tow"]
    xc, xa, lp = float(tw["coupling_x"]), float(tw.get("attach_x", 0)), tw.get("lap_x")
    if xa <= 1:
        return
    ri = lambda v: int(round(float(v)))
    mid = lambda q, k: (q[k][0] + q[k][1]) / 2
    wid = lambda q, k: q[k][1] - q[k][0]
    ry = float((spec.get("rails") or {}).get("spacing") or 0) / 2
    shaped = lambda sec: sec.split(" ")[0] in ("box", "channel", "hat", "pipe", "c", "angle")
    # จุดยึดปลายคันลากห่างคานขวางล่างไม่กี่มิลลิเมตร = ตำแหน่งเดียวกัน (ไม่ให้เกิดแถบตารางแคบ)
    near = [float(v) for v in ((spec.get("lower") or {}).get("x") or []) if 0 < abs(float(v) - xa) <= 10]
    if near and (lp is None or near[0] > lp):
        xa = min(near, key=lambda v: abs(v - xa))
        tw["attach_x"] = ri(xa)
    end = float(lp) if lp is not None else xa
    x0 = max(float(lp), 0.0) if lp is not None else 0.0
    used = {id(q) for q in arms} | {id(q) for q in mid_bar}
    az = [min(q["z"][0] for q in side_arms), max(q["z"][1] for q in side_arms)] if side_arms else None

    # คานขวางหน้าของโครงคันลาก: คานขวางใต้คานยาวตรงจุดที่แขนมาถึงหน้าตู้/แนวคานยาว
    cf = [q for q in parts if q["role"] == "mount" and q["sec"] and not q.get("tow") and abs(mid(q, "x") - x0) <= 80]
    if cf:
        c1 = min(cf, key=lambda q: abs(mid(q, "x") - x0))
        c1["tow"] = True
        tw["cross_front"] = c1["sec"]
        read.append(f"คานขวางหน้าของโครงคันลาก {c1['sec']}")

    # ค้ำระหว่างแขน: ชิ้นกลวงวางขวาง อยู่หน้าตู้ ระดับเดียวกับแขน ระหว่างแขนซ้าย-ขวา
    groups: list[list] = []
    for q in sorted((q for q in solids if id(q) not in used and q["role"] in ("other", "long", "mount") and not q.get("tow")
                     and q.get("view") != "wheel" and "x" in q and q.get("t") and az and wid(q, "x") <= 130 and wid(q, "y") >= 150 and wid(q, "z") >= 25
                     and q["t"] * 2.05 < min(wid(q, "x"), wid(q, "z"))
                     and xc + 10 < mid(q, "x") < min(end, 0.0) - 10
                     and min(q["z"][1], az[1]) - max(q["z"][0], az[0]) >= 0.5 * wid(q, "z")
                     and max(abs(q["y"][0]), abs(q["y"][1])) <= ry * (mid(q, "x") - xc) / max(end - xc, 1.0) + 90),
                    key=lambda q: mid(q, "x")):
        if groups and mid(q, "x") - mid(groups[-1][-1], "x") <= 40:
            groups[-1].append(q)
        else:
            groups.append([q])
    bx, bsec = [], []
    for g in groups:
        sec = _section(max(g, key=lambda q: wid(q, "y")), ax_y, ax_x, up, up_sign)["sec"]
        if not shaped(sec):
            continue
        for q in g:
            q["view"] = "drawbar"
        bx.append(ri(sum(mid(q, "x") for q in g) / len(g)))
        bsec.append(sec)
    if bx:
        tw["brace_x"], tw["brace_sec"] = bx, max(set(bsec), key=bsec.count)
        if len(set(bsec)) > 1:
            tw["brace_secs"] = bsec
        read.append("ค้ำระหว่างแขนคันลาก " + " · ".join(f"{s_} ที่ {x:,} มม." for x, s_ in zip(bx, bsec)))

    rails = [q for q in parts if q["role"] == "rail"]
    stacked = bool((spec.get("rails") or {}).get("stacked", True))
    if not rails or not stacked:
        return
    zb, zt = min(q["z"][0] for q in rails), max(q["z"][1] for q in rails)

    # คานกลางโครงบน: ชิ้นกลวงตามยาวกลางความกว้าง ระดับคานยาว วางทับคานกลางคันลาก
    if tw.get("tongue"):
        cc = [q for q in solids if id(q) not in used and q["role"] in ("other", "long") and q.get("view") not in ("wheel", "drawbar")
              and "x" in q and q.get("t") and abs(q["y"][0] + q["y"][1]) < 120 and wid(q, "y") < 160 and wid(q, "x") >= 0.5 * xa
              and -200 <= q["x"][0] <= 150 and q["x"][1] <= xa + 200 and q["z"][0] >= zb - 15 and q["z"][1] <= zt + 15]
        if cc:
            c1 = max(cc, key=lambda q: wid(q, "x"))
            sec = _section(c1, ax_x, ax_y, up, up_sign)["sec"]
            if shaped(sec):
                c1["tow"] = True
                tw["center"] = sec
                read.append(f"คานกลางโครงบนรับคานกลางคันลาก {sec}")

    # แผ่นประกบ: แผ่นแบนคู่บน-ล่างที่ระนาบท้องคานยาว = จุดที่โครงคันลากยึดกับโครงบน
    if lp is None or not side_arms:
        return
    pl = [q for q in solids if q["role"] == "other" and "x" in q and q.get("view") not in ("wheel", "drawbar") and 4 <= wid(q, "z") <= 14
          and 60 <= wid(q, "x") <= 320 and 40 <= wid(q, "y") <= 260 and abs(mid(q, "z") - zb) <= 25
          and q["x"][0] > x0 - 5 and q["x"][1] < 0.45 * L]
    hi_, lo_ = [q for q in pl if mid(q, "z") >= zb], [q for q in pl if mid(q, "z") < zb]
    pairs = [(a, b) for a in hi_ for b in lo_ if abs(mid(a, "x") - mid(b, "x")) <= 30
             and min(a["y"][1], b["y"][1]) - max(a["y"][0], b["y"][0]) >= 0.5 * min(wid(a, "y"), wid(b, "y"))]
    arm_end = max(q["x"][1] for q in side_arms)
    st: list[list] = []
    for a, b in sorted(pairs, key=lambda ab: mid(ab[1], "x")):
        if st and mid(b, "x") - mid(st[-1][-1][1], "x") <= 40:
            st[-1].append((a, b))
        else:
            st.append([(a, b)])
    on, off = [], []
    for g in st:
        x = ri(sum(mid(b, "x") for _, b in g) / len(g))
        (on if min(b["x"][0] for _, b in g) + 20 <= arm_end else off).append((x, len(g)))
    if on:
        tw["clamp_x"] = [x for x, _ in on]
        read.append(f"แผ่นประกบคันลากกับโครงบน {sum(n for _, n in on)} คู่ ที่ {' · '.join(f'{x:,}' for x, _ in on)} มม. "
                    f"(โมเดลยึดคันลากกับโครงบนถึงแผ่นประกบตัวท้าย)")
    if off:
        tw["clamp_spare"] = [x for x, _ in off]          # ผู้ช่วยใช้เสนอ "ยืดคันลากให้ถึงแผ่นชุดนี้" (รุ่น 2.32)
        warnings.append(f"แผ่นประกบที่ {' · '.join(f'{x:,}' for x, _ in off)} มม. ({sum(n for _, n in off)} คู่): แผ่นล่างไม่ติดกับชิ้นใดของโครงคันลากในแบบ "
                        f"(แขนคันลากจบที่ {arm_end:,.0f} มม.) — ไม่นับเป็นจุดยึด คิดเป็นน้ำหนักอย่างเดียว "
                        f"ถ้าของจริงแขนคันลากยาวถึงแผ่นประกบชุดนี้ ให้แก้ \"คันลากยึดคานยาวที่\" และ \"ตำแหน่งแผ่นประกบ\" ในฟอร์ม")


# ดั้มพ์ก่อนหางลาก (รุ่น 2.36): ชุดยกดั้มพ์มีชิ้นชื่อ "เพลา" (สลักของชุดยก) — เดิมจึงเดาเป็นหางลาก
KIND_WORDS = {"dump": ("ดั้ม", "ดัมพ์", "ดัมป์", "dump", "กระบอก", "hoist", "tipper"),
              "trailer": ("หางลาก", "trailer", "เพลา", "axle", "คันลาก", "drawbar")}


ALIGN_MAX = 10.0       # องศา: แบบที่หมุน/เอียงจากแกนหลักเกินนี้ ให้ผู้ใช้วางแบบให้ตรงแกนใน ZW3D ก่อน


def _align(raws: list) -> tuple[list, float]:
    """หมุนแบบให้ตรงแกน: ผิวระนาบที่ใหญ่ที่สุด (พื้นหรือฝา) ตั้งฉากกับแกนหลัก และขอบยาวของผิวนั้นขนานแกนหลัก (2.12)

    แบบที่หมุนในแปลน 0.5–2° หรือเอียง 0.5° ขึ้นไป เดิมอ่านหน้าตัดผิดเงียบ ๆ หรือหาแผ่นพื้นไม่พบ
    คืน (ชิ้นที่หมุนแล้ว — สำเนา ไม่แก้ของเดิม, มุมที่หมุน องศา) · หมุนเกิน ALIGN_MAX = แจ้งให้ผู้ใช้แก้ในแบบ
    """
    def aligned(R=None) -> float:
        """สัดส่วนชิ้น (นับทีละชิ้น) ที่ผิวระนาบผืนใหญ่ทุกผืน (≥ 20 % ของผืนใหญ่สุดของชิ้น) ตั้งฉากกับแกนหลัก (คลาดไม่เกิน 0.05°)
        นับเป็นชิ้น ไม่ถ่วงพื้นที่: แผ่นพื้นที่วาดเอียงนิดเดียวในแบบที่คานตรงแกน ต้องไม่ลากทั้งแบบให้หมุนตาม"""
        tot = ok = 0
        for raw in raws:
            pl = raw.get("planes")
            if pl is None or len(pl) < 2:
                continue
            top = pl[pl[:, 4] >= 0.2 * pl[:, 4].max(), :3]
            n = top @ R.T if R is not None else top
            tot += 1
            ok += bool((np.abs(n).max(axis=1) > math.cos(math.radians(0.05))).all())
        return ok / tot if tot else 1.0
    if aligned() >= 0.5:                                     # แบบส่วนใหญ่ตรงแกนอยู่แล้ว (แผ่นเดียวเอียงเล็กน้อยไม่นับ)
        return raws, 0.0
    best = None
    for raw in raws:
        pl, rg = raw.get("planes"), raw.get("prings")
        if pl is None or not len(pl) or not rg or len(rg) != len(pl):
            continue
        k = int(np.argmax(pl[:, 4]))
        if best is None or pl[k, 4] > best[0]:
            best = (float(pl[k, 4]), pl[k, :3].copy(), np.asarray(rg[k], float))
    if best is None or len(best[2]) < 3:
        return raws, 0.0
    # แนวตั้งฉากจากจุดยอดจริงของขอบ (Newell) — ระนาบอ้างอิงในไฟล์บางไฟล์เอียงเล็กน้อยทั้งที่ผิวเรียบตรงแกน
    q_ = best[2]
    nv = np.cross(q_, np.roll(q_, -1, axis=0)).sum(axis=0)
    a = nv / np.linalg.norm(nv) if np.linalg.norm(nv) > 1e-9 else best[1] / np.linalg.norm(best[1])
    k1 = int(np.argmax(np.abs(a)))
    t1 = np.sign(a[k1]) * np.eye(3)[k1]

    def rot(axis, ang):                                     # หมุนรอบแกน (Rodrigues)
        ax_ = axis / max(np.linalg.norm(axis), 1e-12)
        K = np.array([[0, -ax_[2], ax_[1]], [ax_[2], 0, -ax_[0]], [-ax_[1], ax_[0], 0]])
        return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K
    c = float(np.clip(a @ t1, -1.0, 1.0))
    R1 = rot(np.cross(a, t1), math.acos(c)) if c < 1 - 1e-15 else np.eye(3)
    # มุมในแปลน: เฉลี่ยทิศขอบทุกเส้นของผิวนั้น (ถ่วงด้วยความยาว คิดแบบคาบ 90°) — ขอบเฉียงเส้นเดียวไม่ลากทั้งแบบ
    rest = [i for i in range(3) if i != k1]
    e = (np.roll(best[2], -1, axis=0) - best[2]) @ R1.T
    w = np.hypot(e[:, rest[0]], e[:, rest[1]])
    th = np.arctan2(e[:, rest[1]], e[:, rest[0]])
    phi = math.atan2(float((w * np.sin(4 * th)).sum()), float((w * np.cos(4 * th)).sum())) / 4
    R2 = rot(np.cross(np.eye(3)[rest[0]], np.eye(3)[rest[1]]), -phi)
    R = R2 @ R1
    deg = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2))))
    if deg < 0.02 or aligned(R) < 0.5:                       # หมุนแล้วก็ยังไม่ตรงแกน: ไม่ใช่แบบที่หมุนทั้งชุด — อ่านตามเดิม
        return raws, 0.0
    if deg > ALIGN_MAX:
        raise RecognizeError(f"แบบวางหมุนหรือเอียงจากแกนหลัก {deg:.1f}° — โปรแกรมหมุนให้เองได้ไม่เกิน {ALIGN_MAX:g}° "
                             "ใน ZW3D ให้วางพื้นกระบะขนานกับระนาบหลัก และด้านยาวตามแกน X หรือ Y แล้วส่งออก STEP ใหม่")
    out = []
    for raw in raws:
        q = dict(raw)
        q["pts"] = raw["pts"] @ R.T if len(raw["pts"]) else raw["pts"]
        pl = raw["planes"].copy() if raw["planes"] is not None else raw["planes"]
        if pl is not None and len(pl):
            pl[:, :3] = pl[:, :3] @ R.T
            pl[:, 5:8] = pl[:, 5:8] @ R.T
            rg = [r_ @ R.T for r_ in raw.get("prings") or []]
            q["prings"] = rg
            for k, r_ in enumerate(rg[:len(pl)]):
                if len(r_) >= 3:
                    pl[k, 8:11], pl[k, 11:14] = r_.min(axis=0), r_.max(axis=0)
                else:                                            # ไม่มีขอบ: หมุนมุมกรอบเดิม (หลวมขึ้นเล็กน้อย)
                    c8 = np.array([[pl[k, 8 + 3 * ((i >> j) & 1) + j] for j in range(3)] for i in range(8)]) @ R.T
                    pl[k, 8:11], pl[k, 11:14] = c8.min(axis=0), c8.max(axis=0)
        q["planes"] = pl
        fc = raw.get("faces")
        if fc is not None:
            q["faces"] = {**fc, "pts": fc["pts"] @ R.T if len(fc["pts"]) else fc["pts"],
                          "polys": [(n_, R @ np.asarray(v_, float), fl_, c_) for n_, v_, fl_, c_ in fc["polys"]]}
        out.append(q)
    return out, deg


BOX_LABEL = "ตู้จากแบบ (ผนัง หลังคา ประตู เสา)"
BOX_WALL_H = 1000.0    # มม.: ตู้ที่ไม่มีหลังคา (ผนังสองข้าง) ต้องสูงอย่างน้อยเท่านี้ — ฝาข้างกระบะเตี้ยไม่ใช่ตู้


def _box_find(solids: list, plate, up: int, ax_x: int, ax_y: int, L: float, W: float, tf: float, gap: float) -> dict | None:
    """หาตู้ในแบบ (2.13): ผิวผนังสองข้าง หลังคา ผนังหน้า-ท้าย ประตู เสา ขอบบน รางน้ำ ไฟ ที่ติดกับตู้ → บทบาท "box"

    ใช้พิกัดของพื้นที่ place() ใส่ไว้แล้ว: x ตามยาวจากหน้าพื้น · y ตามขวางจากแนวกลาง · z ขึ้นจากกึ่งกลางความหนาพื้น
    มีตู้ = ผิวหลังคากว้างอย่างน้อย 30 % ของพื้น หรือผิวผนังสูงตั้งแต่ BOX_WALL_H ครอบทั้งสองข้างอย่างน้อยครึ่งความยาว
    ชิ้นของตู้ = ชิ้นที่ยังไม่ได้จัดบทบาท อยู่เหนือพื้น (ไม่ห้อยใต้พื้น) ในกรอบของตู้ และอยู่ชิดผนังหรือใต้หลังคา
    — ของบนพื้นกลางตู้ ชิ้นหน้าตู้ (กล่องเครื่องมือ) บังโคลน ล้อ ยังเป็นชิ้นอื่นตามเดิม
    คืน {"h", "skin_t", "roof_t", "post", "pitch", "top", "kg" (ใส่ทีหลังใน recognize), "n", "from_file"} หรือ None ถ้าไม่มีตู้
    ผนังข้าง เสา ขอบบน เป็นโครงสร้างในโมเดลได้ (body.box_model) · น้ำหนักส่วนที่เหลือ (หลังคา ผนังหน้า-ท้าย ประตู) วางรอบขอบพื้น
    """
    roof, side, ends = [], {-1: [], 1: []}, []
    for s in solids:
        if s["role"] != "other" or "z" not in s:
            continue
        k, a = plate(s, 300.0)
        if k is None:
            continue
        (x0, x1), (y0, y1), (z0, z1) = s["x"], s["y"], s["z"]
        if k == up and z0 >= 300:
            roof.append((s, a))
        elif k == ax_y and z1 - z0 >= 300 and z0 >= -gap - 15 and min(abs(y0), abs(y1)) >= W / 2 - 200:
            side[1 if y0 + y1 > 0 else -1].append((s, a))
        elif k == ax_x and z1 - z0 >= 300 and z0 >= -gap - 15 and (x1 <= 0.1 * L + 150 or x0 >= 0.9 * L - 150):
            ends.append((s, a))

    def cover(items) -> float:                               # ความยาวตามพื้นที่ผิวผนังครอบ (รวมช่วงที่ซ้อนกัน)
        segs, tot, cur = sorted((q[0]["x"][0], q[0]["x"][1]) for q in items), 0.0, None
        for a, b in segs:
            if cur is None or a > cur[1]:
                tot += cur[1] - cur[0] if cur else 0.0
                cur = [a, b]
            else:
                cur[1] = max(cur[1], b)
        return tot + (cur[1] - cur[0] if cur else 0.0)
    walls = side[-1] + side[1]
    tall = walls and max(q[0]["z"][1] for q in walls) >= BOX_WALL_H
    if not (sum(a for _, a in roof) >= 0.3 * L * W or (tall and min(cover(side[-1]), cover(side[1])) >= 0.5 * L)):
        return None
    skins = roof + walls + ends
    ex0, ex1 = min(q[0]["x"][0] for q in skins), max(q[0]["x"][1] for q in skins)
    ey0, ey1 = min(q[0]["y"][0] for q in skins), max(q[0]["y"][1] for q in skins)
    ez1 = max(q[0]["z"][1] for q in skins)
    zroof = min(q[0]["z"][0] for q in roof) if roof else None
    members = []
    for s in solids:
        if s["role"] != "other" or "z" not in s:
            continue
        (x0, x1), (y0, y1), (z0, z1) = s["x"], s["y"], s["z"]
        if not (z0 >= -gap - 15 and z1 > tf / 2 + 40 and z1 <= ez1 + 150
                and x0 >= ex0 - 150 and x1 <= ex1 + 150 and y0 >= ey0 - 150 and y1 <= ey1 + 150):
            continue
        if (y0 <= ey0 + 250 or y1 >= ey1 - 250 or x0 <= ex0 + 250 or x1 >= ex1 - 250
                or (zroof is not None and z1 >= zroof - 300)):
            s["role"] = "box"
            members.append(s)
    top = tf / 2
    h = (zroof if zroof is not None else ez1) - top

    def thick(items):
        ts = [(_sheet_t(s, int(np.argmin(s["hi"] - s["lo"]))), a) for s, a in items]
        if not ts:
            return None
        ts.sort()
        half, acc = sum(a for _, a in ts) / 2, 0.0
        for t, a in ts:                                      # ค่ากลางถ่วงพื้นที่
            acc += a
            if acc >= half:
                return round(t, 2)
        return round(ts[-1][0], 2)
    # เสา: ชิ้นตั้งตามผนังข้าง สูงอย่างน้อย 60 % ของผนัง หน้าตัดไม่เกิน 150 มม. (เสามุม กรอบประตู เหล็กเสริมผนัง)
    wall_h = max((q[0]["z"][1] - q[0]["z"][0] for q in walls), default=h)
    posts = [s for s in members if s["t"] and s["dz"] >= 0.6 * wall_h
             and float(s["hi"][ax_x] - s["lo"][ax_x]) <= 150 and float(s["hi"][ax_y] - s["lo"][ax_y]) <= 150
             and (s["y"][0] <= ey0 + 200 or s["y"][1] >= ey1 - 200)]
    post, pitch = None, None
    if posts:
        count: dict[str, float] = {}
        for s in posts:
            try:
                sec = _section(s, up, ax_x, ax_y)["sec"]
            except (ValueError, IndexError, KeyError):
                continue
            count[sec] = count.get(sec, 0.0) + s["dz"]
        post = max(count, key=count.get) if count else None
        gaps = []
        for sg in (-1, 1):
            xs = sorted((s["x"][0] + s["x"][1]) / 2 for s in posts if (s["y"][0] + s["y"][1]) * sg > 0)
            xs = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > 30]
            gaps += [b - a for a, b in zip(xs, xs[1:])]
        pitch = int(round(float(np.median(gaps)))) if gaps else None
    # ขอบบนผนัง: ชิ้นยาวตามผนังข้างอย่างน้อย 60 % ของความยาว อยู่ช่วงบนของผนัง หน้าตัดไม่ใหญ่ (ไม่ใช่แผ่นผนัง/หลังคา)
    # หลายขนาด (ขอบบน ฉากยึดหลังคา คิ้ว) = เลือกขนาดที่ เนื้อเหล็ก × ความยาว มากที่สุด (ชิ้นหลักที่รับแรง)
    from ..fea import sections as sx
    tops: dict[str, float] = {}
    for s in members:
        ext = s["hi"] - s["lo"]
        if not (s["t"] and float(ext[ax_x]) >= 0.6 * L and float(ext[ax_y]) <= 200 and float(ext[up]) <= 300
                and s["z"][1] >= top + 0.7 * h and (s["y"][0] <= ey0 + 250 or s["y"][1] >= ey1 - 250)):
            continue
        try:
            sec = _section(s, ax_x, ax_y, up)["sec"]
        except (ValueError, IndexError, KeyError):
            continue
        try:
            area = sx.parse(sec).A
        except ValueError:
            continue
        tops[sec] = tops.get(sec, 0.0) + area * float(ext[ax_x])
    rail = max(tops, key=tops.get) if tops else None
    return {"h": int(round(h)), "skin_t": thick(walls) or thick(ends), "roof_t": thick(roof), "post": post, "pitch": pitch,
            "top": rail, "kg": 0, "n": len(members), "from_file": True}


def _box_struct(box: dict, kind: str, L: float, warnings: list) -> bool:
    """ตั้งค่าผนังตู้ให้เป็นโครงสร้างในโมเดล (2.13 ขั้น 2) เมื่อค่าที่อ่านจากแบบใช้ได้ — คืน True ถ้าคิดผนังเป็นโครงสร้าง

    หางลาก + มีเสา + สูง/หนาอยู่ในช่วงที่โปรแกรมรับได้ = คิด (ตัดสินที่เสา + ขอบบน แสดงขอบเขตแผ่นผนังช่วยรับ)
    ไม่ครบ = คิดเป็นน้ำหนักอย่างเดียวเหมือนเดิม และบอกเหตุผล (ติ๊กในฟอร์มได้หลังใส่ค่าให้ครบ)"""
    from ..fea import sections as sx
    box.update({"skin_shear": "skin", "skin_E_factor": 1.0, "mat": "SS400"})
    why = []
    if kind != "trailer":
        why.append("คิดผนังตู้เป็นโครงสร้างได้เฉพาะหางลาก")
    if not box.get("post") or not box.get("pitch") or not 100 <= float(box["pitch"]) <= L:
        why.append("ไม่พบเสาผนังตู้ที่ใช้ได้")
    if not 300 <= float(box.get("h") or 0) <= 4000:
        why.append(f"ความสูงผนัง {box.get('h')} มม. อยู่นอกช่วง 300–4,000")
    if not 0.3 <= float(box.get("skin_t") or 0) <= 6:
        why.append(f"ความหนาผิวผนัง {box.get('skin_t')} มม. อยู่นอกช่วง 0.3–6")
    for k in ("post", "top"):
        if box.get(k):
            try:
                sx.parse(str(box[k]))
            except ValueError:
                box[k] = None
                if k == "post":
                    why.append("หน้าตัดเสาผนังตู้อ่านไม่ได้")
    box["enabled"] = not why
    if why and kind == "trailer":
        warnings.append("ผนังตู้ยังคิดเป็นน้ำหนักอย่างเดียว: " + " · ".join(why)
                        + " — ใส่ค่าในหัวข้อ \"ผนังตู้\" ของฟอร์มแล้วติ๊ก \"คิดผนังตู้เป็นโครงสร้าง\"")
    return not why


def _fascia(sec: str | None) -> bool:
    """หน้าตัดแผ่นตั้งบาง (หนาไม่เกิน 3.2 มม. สูงอย่างน้อย 20 เท่าของความหนา) — แผ่นปิด/แผ่นบัง ไม่ใช่คาน"""
    m = re.fullmatch(r"flat (\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(@90)?", sec or "")
    return bool(m) and float(m.group(2)) <= 3.2 and float(m.group(1)) >= 20 * float(m.group(2))


def _pan(s: dict) -> dict | None:
    """แผ่นพับขอบ (รุ่น 2.36): แผ่นเรียบผืนใหญ่ที่พับขอบลงเป็นคานขอบในตัว เช่น พื้นกระบะดั้มพ์ — กรอบชิ้นจึงลึกเท่าขอบพับ ไม่ใช่ความหนาแผ่น
    คืน {"k" แกนตั้งฉากแผ่น, "t" ความหนาเนื้อแผ่น, "lo"/"hi" กรอบของเนื้อแผ่นเรียบ, "depth" ความลึกรวมขอบพับ} หรือ None

    เงื่อนไข: กรอบชิ้นลึก 12–160 มม. อีกสองด้านอย่างน้อย 300 มม. · ผิวระนาบคู่ใหญ่สุดขนานกัน ห่างกัน 0.8–12 มม. (= ความหนา)
    และแต่ละผิวกินพื้นที่อย่างน้อย 60 % ของกรอบ (รางหรือตัวยูกว้างไม่เข้า: เอวแคบกว่ากรอบมาก หรือด้านสั้นไม่ถึง 300 มม.)
    """
    ext = s["hi"] - s["lo"]
    k = int(ext.argmin())
    o = [i for i in range(3) if i != k]
    pl = s["planes"]
    if not (12.0 < ext[k] <= 160.0 and min(ext[o[0]], ext[o[1]]) >= 300.0 and len(pl) >= 2):
        return None
    P = pl[np.abs(pl[:, k]) > 0.999]
    if len(P) < 2:
        return None
    P = P[np.argsort(-P[:, 4])[:2]]
    th = abs(float(P[0, 5 + k] - P[1, 5 + k]))
    foot = float(ext[o[0]] * ext[o[1]])
    if not (0.8 <= th <= 12.0 and P[1, 4] >= 0.6 * foot and P[1, 4] >= 0.9 * P[0, 4]):
        return None
    lo, hi = s["lo"].copy(), s["hi"].copy()
    lo[k], hi[k] = float(min(P[0, 5 + k], P[1, 5 + k])), float(max(P[0, 5 + k], P[1, 5 + k]))
    return {"k": k, "t": th, "lo": lo, "hi": hi, "depth": float(ext[k])}


def _pan_edge(s: dict, ax_x: int, ax_y: int, up: int, up_sign: float, L: float) -> list:
    """ขอบพับของแผ่นพื้นพับขอบ → คานขอบข้างในตัว: คืน [(ฝั่ง −1/+1, หน้าตัด, กก.)] ของฝั่งที่มีขอบพับยาวเกือบตลอดพื้น

    อ่านหน้าตัดจากผิวของขอบพับอย่างเดียว (ผนังตั้ง + ปีกพับกลับ) ไม่รวมเนื้อแผ่นพื้น — แผ่นพื้นอยู่ในโมเดลเป็นแผ่นแล้ว"""
    from ..fea import sections as sx
    pl, pan = s["planes"], s["pan"]
    lo0, hi0 = s["box0"]
    th = pan["t"]
    out = []
    for side in (-1, 1):
        pos = float(lo0[ax_y] if side < 0 else hi0[ax_y])
        wall = ((np.abs(pl[:, ax_y]) > 0.999) & (np.abs(pl[:, 5 + ax_y] - pos) <= th + 1.0)
                & ((pl[:, 11 + ax_x] - pl[:, 8 + ax_x]) >= 0.6 * L) & ((pl[:, 11 + up] - pl[:, 8 + up]) >= 0.4 * pan["depth"]))
        if not wall.any():
            continue
        off = (pl[:, 11 + up] < pan["lo"][up] - 0.5) | (pl[:, 8 + up] > pan["hi"][up] + 0.5)
        sel = (np.abs(pl[:, 5 + ax_y] - pos) <= 90.0) & (off | wall) & ((pl[:, 11 + ax_x] - pl[:, 8 + ax_x]) >= 0.6 * L)
        if not sel.any():
            continue
        q = pl[sel].copy()
        # ผนังขอบพับที่วาดมุมฉาก (ไม่มีรัศมีพับ) ยาวขึ้นไปถึงเนื้อแผ่นพื้น: ตัดส่วนที่ซ้อนกับแผ่นพื้นออก
        below = float(pl[wall][:, 8 + up].min()) < pan["lo"][up] - 0.5
        if below:
            q[:, 11 + up] = np.minimum(q[:, 11 + up], pan["lo"][up])
        else:
            q[:, 8 + up] = np.maximum(q[:, 8 + up], pan["hi"][up])
        q[:, 5 + up] = (q[:, 8 + up] + q[:, 11 + up]) / 2
        ps = {"lo": q[:, 8:11].min(axis=0), "hi": q[:, 11:14].max(axis=0), "planes": q, "t": th, "raw": {}}
        sec = _section(ps, ax_x, ax_y, up, up_sign)["sec"]
        try:
            kg = sx.parse(sec).A * float(ps["hi"][ax_x] - ps["lo"][ax_x]) * RHO
        except ValueError:
            continue
        if sec.split(" ")[0] in ("angle", "channel", "c", "flat"):
            out.append((side, sec, kg))
    return out


def _turned(pts) -> tuple | None:
    """ชิ้นกลึงยาว (เสื้อกระบอก ก้าน เพลา): คืน (Ø นอก, Ø ใน หรือ None) จากจุดบนขอบของชิ้น — ไม่ใช่ชิ้นกลึง = None

    จุดบนขอบของชิ้นกลึงกองอยู่บนวงกลมไม่กี่ขนาดรอบแกนเดียวกัน (เหล็กกล่อง/แผ่นไม่เป็นแบบนี้) · Ø ใน = วงกลมเล็กสุด
    ที่ยังใหญ่กว่า 60 % ของ Ø นอก และผนังหนาอย่างน้อย 2 มม. (เสื้อกระบอก) — ใช้อ่านขนาดลูกสูบ (รุ่น 2.39)"""
    if pts is None or len(pts) < 24:
        return None
    p = np.asarray(pts, float)
    c = p.mean(axis=0)
    ax = np.linalg.svd(p - c, full_matrices=False)[2][0]
    t = (p - c) @ ax
    d = 2.0 * np.linalg.norm((p - c) - np.outer(t, ax), axis=1)
    cnt: dict = {}
    for v in d:
        cnt[int(round(float(v)))] = cnt.get(int(round(float(v))), 0) + 1
    kept = sorted(v for v, n in cnt.items() if n >= 6 and v >= 20)
    if not kept or len(kept) > 6 or sum(cnt[v] for v in kept) < 0.9 * len(p):
        return None
    od = kept[-1]
    if float(t.max() - t.min()) < 2.5 * od or float(d.max()) > od + 3:
        return None
    inner = [v for v in kept if 0.6 * od <= v <= od - 4]
    return float(od), (float(inner[0]) if inner else None)


def _holes(raw: dict, axis: int) -> list:
    """รูกลมทะลุตามแกน axis ของชิ้น (รูสลักบานพับ) จากผิวโค้งที่อ่านพร้อมภาพ: คืน [(ศูนย์กลาง xyz, เส้นผ่านศูนย์กลาง)]

    ผิวทรงกระบอกถูกแบ่งเป็นแถบ แนวตั้งฉากของแถบชี้ออกจากเนื้อเหล็ก = ชี้เข้าหาแกนรู — แถบสองแถบที่อยู่ตรงข้ามกันและชี้เข้าหากัน
    คือผนังรูสองฝั่ง จุดกึ่งกลางคือศูนย์กลางรู (ขอบมนด้านนอกชี้ออกจากกัน จึงไม่ถูกนับ)"""
    fc = raw.get("faces") or {}
    if not len(fc.get("pts", [])):
        return []
    P, R = fc["pts"], fc["rings"]
    o = [i for i in range(3) if i != axis]
    strips, ri, pi = [], 0, 0
    for nr, nrm, flag, *_ in fc["polys"]:
        cnt = int(sum(R[ri:ri + nr]))
        pts = P[pi:pi + cnt]
        ri, pi = ri + nr, pi + cnt
        if flag & 1 and cnt >= 3 and abs(float(nrm[axis])) < 0.05:
            strips.append((pts.mean(axis=0), np.asarray(nrm, float)))
    if len(strips) < 6 or len(strips) > 400:
        return []
    C = np.array([c for c, _ in strips])
    Nn = np.array([n for _, n in strips])
    found: list = []
    for a in range(len(strips)):
        d = C - C[a]
        dist = np.hypot(d[:, o[0]], d[:, o[1]])
        ok = (Nn @ Nn[a] < -0.985) & (dist >= 6.0) & (dist <= 400.0) & (np.abs(d[:, axis]) <= 0.5 * dist + 5.0)
        along = (d[:, o[0]] * Nn[a, o[0]] + d[:, o[1]] * Nn[a, o[1]]) / np.maximum(dist, 1e-9)
        for b in np.flatnonzero(ok & (along > 0.97)):
            if b > a:
                found.append(((C[a] + C[b]) / 2, float(dist[b])))
    holes: list = []
    for c, dia in found:                                     # รวมคู่แถบที่ให้ศูนย์กลางเดียวกัน
        for h in holes:
            if abs(c[o[0]] - h[0][o[0]]) <= 3.0 and abs(c[o[1]] - h[0][o[1]]) <= 3.0 and abs(dia - h[1]) <= 0.15 * h[1] + 2.0:
                h[2] += 1
                break
        else:
            holes.append([c, dia, 1])
    return [(h[0], h[1]) for h in holes if h[2] >= 3]


FLOOR_T_MIN = 0.8      # มม.: แผ่นพื้นบางที่สุดที่โมเดลรับได้ (body.normalize) — แผ่นที่บางกว่านี้คือผิวตู้ ผิวประตู ไม่ใช่พื้น


def _sheet_t(s: dict, k: int) -> float:
    """ความหนาเนื้อแผ่นของแผ่นบางที่หนาตามแกน k (แผ่นลาย: ระยะระหว่างผิวเรียบสองหน้า ไม่ใช่ความสูงรวมลาย)"""
    ext = float(s["hi"][k] - s["lo"][k])
    t = s.get("t")
    return float(t) if t and t <= ext + 0.05 else ext


def _floor_level(solids: list, big: list) -> tuple[int, dict]:
    """เลือกแกนตั้งและแผ่นพื้นหลัก — คืน (แกนตั้ง, แผ่นพื้นที่ใหญ่ที่สุดของชั้นพื้น) · 2.13

    เดิม: แกนตั้ง = แกนที่มีแผ่นบางรวมกันกว้างที่สุด แล้วใช้แผ่นที่ใหญ่ที่สุดในแกนนั้น — หางลากตู้ทึบ ผิวผนังตู้ 0.7 มม.
    รวมกันกว้างกว่าพื้นกับหลังคา จึงได้แกนตั้งผิด และแผ่นหลังคา 0.7 มม. แต่ละแผ่นใหญ่กว่าแผ่นพื้นลายแต่ละแผ่น
    พื้นจึงออกมาหนา 0.7 มม. แล้ววิเคราะห์ไม่ได้ ("ความหนาแผ่นพื้นต้องอยู่ในช่วง 0.8–25 มม.")

    หลักใหม่ — พื้นคือแผ่นรับน้ำหนักที่มีคานรองอยู่ ไม่ใช่ผิวที่กว้างที่สุด:
      ก. แผ่นที่เนื้อแผ่นบางกว่า 0.8 มม. (ผิวผนัง หลังคา ประตูตู้) ไม่ใช่พื้น — ไม่นำมาเลือก (ไม่เหลือแผ่นเลยจึงใช้ทุกแผ่นตามเดิม)
      ข. จัดแผ่นเป็นชั้น = แกนตั้งฉากเดียวกันและระดับห่างกันไม่เกิน 6 มม. (พื้นที่ปูหลายแผ่นต่อกันเป็นชั้นเดียว)
      ค. คะแนนชั้น = Σ พื้นที่ × ความหนาเนื้อแผ่น (≈ น้ำหนักเหล็กของชั้น) × (1 + จำนวนคานที่แนบชั้นนั้น)
         คานที่แนบ = ชิ้นยาว (ยาวอย่างน้อย 3 เท่าของด้านกว้าง) วางขนานกับชั้น อยู่ห่างชั้นไม่เกิน 250 มม. และอยู่ในขอบเขตของชั้น
         — พื้นมีคานขวาง คานยาว คานขอบ รองอยู่หลายสิบตัว ส่วนฝาข้าง ฝาหน้า หลังคา มีแค่เสาและขอบไม่กี่ตัว
         ฝาข้างแต่ละข้างเป็นคนละชั้นกัน จึงไม่รวมพื้นที่สองข้างมาแข่งกับพื้น (กระบะดั้มพ์ฝาสูงเลือกพื้นถูก)
      ง. ชั้นที่คะแนนสูงสุดคือพื้น · แกนตั้ง = แกนตั้งฉากของชั้น · แผ่นหลัก = แผ่นที่ใหญ่ที่สุดในชั้น
    """
    cand = [q for q in big if _sheet_t(q[0], q[1]) >= FLOOR_T_MIN] or big
    levels: list[dict] = []
    for s, k, a in sorted(cand, key=lambda q: (q[1], float(q[0]["lo"][q[1]] + q[0]["hi"][q[1]]) / 2)):
        mid = float(s["lo"][k] + s["hi"][k]) / 2
        if levels and levels[-1]["k"] == k and mid - levels[-1]["last"] < 6.0:
            lv = levels[-1]
        else:
            lv = {"k": k, "items": [], "score": 0.0, "lo": s["lo"].copy(), "hi": s["hi"].copy()}
            levels.append(lv)
        lv["last"] = mid
        lv["items"].append((s, a))
        lv["score"] += a * _sheet_t(s, k)
        lv["lo"], lv["hi"] = np.minimum(lv["lo"], s["lo"]), np.maximum(lv["hi"], s["hi"])
    if len(levels) > 1:
        LO = np.array([s["lo"] for s in solids], float)
        HI = np.array([s["hi"] for s in solids], float)
        ext = HI - LO
        es = np.sort(ext, axis=1)
        longest = ext.argmax(axis=1)
        slim = (es[:, 2] >= 3.0 * es[:, 1]) & (es[:, 1] <= 320.0)
        for lv in levels:
            k = lv["k"]
            o = [i for i in range(3) if i != k]
            mids = [float(s["lo"][k] + s["hi"][k]) / 2 for s, _ in lv["items"]]
            lo_k, hi_k = min(mids) - 250.0, max(mids) + 250.0
            span = float(min(lv["hi"][o[0]] - lv["lo"][o[0]], lv["hi"][o[1]] - lv["lo"][o[1]]))
            ok = (slim & (longest != k) & (ext[:, k] <= 320.0) & (es[:, 2] >= 0.4 * span)
                  & (LO[:, k] >= lo_k) & (HI[:, k] <= hi_k))
            for i in o:
                ok &= (LO[:, i] <= lv["hi"][i] + 50.0) & (HI[:, i] >= lv["lo"][i] - 50.0)
            lv["beams"] = int(ok.sum())
            lv["score"] *= 1.0 + lv["beams"]
    best = max(levels, key=lambda lv: lv["score"])
    return best["k"], max(best["items"], key=lambda q: q[1])[0]


def guess_kind(model: dict) -> str:
    """เดาชนิดงานจากชื่อชิ้นงานในแบบ (ผู้ใช้เปลี่ยนได้ในหน้าตรวจ)"""
    names = " ".join({(s.get("path") or "") + " " + (s.get("name") or "") for s in model["solids"]}).lower()
    for kind, words in KIND_WORDS.items():
        if any(w in names for w in words):
            return kind
    return "flat"


def recognize(model: dict, kind: str | None = None, flip: bool = False, base: dict | None = None,
              solid_t: float | None = None) -> dict:
    """คืน {"spec", "groups", "warnings", "info"} — spec ใช้กับ body.analyze ได้ทันทีหลังผู้ใช้ตรวจ

    solid_t = ความหนาผนังจริง (มม.) ของคานที่ในแบบวาดเป็นแท่งตัน (รูปย่อของเหล็กกล่อง) — ไม่ระบุ = ใช้ตามที่วาด
    """
    kind = kind or guess_kind(model)
    raws, turned = _align(model["solids"])
    solids = []
    for raw in raws:
        pts = raw["pts"]
        fc = raw.get("faces")
        if raw.get("ncurved") and fc is not None and len(fc["pts"]):
            # ชิ้นกลม (เพลา ท่อ) มีจุดยอดแค่ที่ตะเข็บ — กรอบจริงต้องวัดจากผิวที่แบ่งเป็นแถบด้วย (2.12)
            pts = np.vstack([pts, fc["pts"]]) if len(pts) else fc["pts"]
        if len(pts) < 4:
            continue
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        solids.append({"name": raw["name"], "path": raw["path"], "lo": lo, "hi": hi, "planes": raw["planes"],
                       "t": _thickness(raw["planes"]), "role": "other", "sec": None, "note": "", "raw": raw})
    if not solids:
        raise RecognizeError("ไม่พบชิ้นงานในไฟล์")
    warnings: list[str] = []
    if turned:
        warnings.append(f"แบบวางหมุนหรือเอียงจากแกนหลัก {turned:.2f}° — โปรแกรมหมุนให้ตรงแกนก่อนอ่านค่า ตรวจขนาดและหน้าตัดกับแบบ")
    assumed: list[dict] = []                                 # ค่าที่ไม่ได้มาจากแบบ — หน้าจอถือว่า "ยังตรวจไม่ครบ" จนกว่าผู้ใช้จะตรวจ
    # ชิ้นที่วางซ้อนทับกันสนิทในแบบ (คัดลอกหรือ Mirror ซ้ำ): นับครั้งเดียว ไม่งั้นน้ำหนักและความหนาเป็นสองเท่า (รุ่น 2.36)
    seen_at: set = set()
    dup = 0
    for s in solids:
        key = (tuple(np.round(s["lo"], 1)), tuple(np.round(s["hi"], 1)), len(s["planes"]), int(s["raw"].get("ncurved") or 0))
        if key in seen_at and float((s["hi"] - s["lo"]).max()) >= 30.0:
            s["role"] = "skip"
            dup += 1
        seen_at.add(key)
    if dup:
        solids = [s for s in solids if s["role"] != "skip"]
        warnings.append(f"ในแบบมีชิ้นวางซ้อนทับกันสนิท {dup} ชิ้น (คัดลอกหรือ Mirror ซ้ำ) — นับครั้งเดียว ตรวจและลบชิ้นซ้ำในแบบ")
    # แผ่นพับขอบ (พื้นกระบะดั้มพ์พับขอบลงเป็นคานขอบในตัว): ใช้กรอบของเนื้อแผ่นเรียบแทนกรอบชิ้นระหว่างหาพื้น (รุ่น 2.36)
    for s in solids:
        pn = _pan(s)
        if pn:
            s["pan"], s["box0"] = pn, (s["lo"], s["hi"])
            s["lo"], s["hi"] = pn["lo"], pn["hi"]

    def assume(text: str, *paths: str) -> None:
        assumed.append({"t": text, "p": list(paths)})

    # ---- 1. แผ่นพื้น: แผ่นรับน้ำหนักที่มีคานรองอยู่ใต้ และแผ่นอื่นที่อยู่ระดับเดียวกัน
    def plate(s, least):
        ext = s["hi"] - s["lo"]
        k = int(ext.argmin())
        o = [i for i in range(3) if i != k]
        return (k, float(ext[o[0]] * ext[o[1]])) if ext[k] <= 12.0 and min(ext[o[0]], ext[o[1]]) >= least else (None, 0.0)
    big = [(s, *plate(s, 300.0)) for s in solids]
    big = [q for q in big if q[1] is not None]
    if not big:
        raise RecognizeError("ไม่พบแผ่นพื้นในแบบ (ต้องมีแผ่นเรียบหนาไม่เกิน 12 มม. ขนาดอย่างน้อย 300 × 300 มม.) — "
                             "ตรวจว่าส่งออกทั้งชุดประกอบ และเป็น Solid")
    up, main = _floor_level(solids, big)
    level = float(main["lo"][up] + main["hi"][up]) / 2
    tf = float(main["hi"][up] - main["lo"][up])
    floor = [s for s in solids if plate(s, 100.0)[0] == up and abs((s["lo"][up] + s["hi"][up]) / 2 - level) < 6.0
             and abs((s["hi"][up] - s["lo"][up]) - tf) <= max(0.3, 0.25 * tf)]
    # แผ่นลาย (ตีนไก่/ปั๊มนูน): ความสูงรวมลายไม่ใช่ความหนา — ใช้ระยะระหว่างผิวเรียบสองหน้าของเนื้อแผ่น ไม่งั้นพื้นแข็งและหนักเกินจริง
    pl_m = main["planes"]
    t_sheet = _thickness(pl_m, 12.0) if len(pl_m) else None
    if t_sheet and t_sheet < tf - 0.25:
        flat = pl_m[np.abs(pl_m[:, up]) > 0.999]
        flat = flat[np.argsort(-flat[:, 4])[:2]]
        if len(flat) == 2 and abs(abs(flat[0, 5 + up] - flat[1, 5 + up]) - t_sheet) < 0.1:
            warnings.append(f"แผ่นพื้นเป็นแผ่นลาย: สูงรวมลาย {tf:.1f} มม. เนื้อแผ่นหนา {t_sheet:g} มม. — คำนวณด้วยความหนาเนื้อแผ่น")
            level, tf = float(flat[0, 5 + up] + flat[1, 5 + up]) / 2, float(t_sheet)
    flo, fhi = np.min([s["lo"] for s in floor], axis=0), np.max([s["hi"] for s in floor], axis=0)
    hor = [i for i in range(3) if i != up]
    ax_x, ax_y = (hor[0], hor[1]) if fhi[hor[0]] - flo[hor[0]] >= fhi[hor[1]] - flo[hor[1]] else (hor[1], hor[0])
    L, W = float(fhi[ax_x] - flo[ax_x]), float(fhi[ax_y] - flo[ax_y])
    for s in floor:
        s["role"] = "floor"
    for s in solids:                                         # แผ่นพับขอบที่ไม่ใช่พื้น (ฝา แผง): กลับไปใช้กรอบชิ้นตามเดิม
        if s.get("pan") and s["role"] != "floor":
            s["lo"], s["hi"] = s.pop("box0")
            s.pop("pan")
    if L < 800 or W < 500:
        raise RecognizeError(f"แผ่นพื้นที่พบมีขนาดเพียง {L:.0f} × {W:.0f} มม. — ไฟล์นี้อาจเป็นชิ้นส่วนย่อย ไม่ใช่กระบะทั้งชุด")

    # ---- 2. ด้านล่างของพื้น = ด้านที่มีคานแนบอยู่มากกว่า
    def beam_like(s):
        ext = s["hi"] - s["lo"]
        return (ext[ax_y] >= 0.55 * W and ext[ax_x] <= 320) or (ext[ax_x] >= 0.5 * L and ext[ax_y] <= 320)
    below = above = 0
    for s in solids:
        if s["role"] == "floor" or not beam_like(s) or s["hi"][up] - s["lo"][up] > 320:
            continue
        mid = (s["lo"][up] + s["hi"][up]) / 2
        if abs(mid - level) < 250:
            below, above = below + (mid < level), above + (mid > level)
    up_sign = 1.0 if below >= above else -1.0
    x_mid, y_mid = (flo[ax_x] + fhi[ax_x]) / 2, (flo[ax_y] + fhi[ax_y]) / 2

    def z_of(s):
        """(ล่าง, บน) ของชิ้น วัดจากกึ่งกลางความหนาพื้น บวก = ขึ้น"""
        a, b = (s["lo"][up] - level) * up_sign, (s["hi"][up] - level) * up_sign
        return float(min(a, b)), float(max(a, b))

    # ---- 3. ทิศหน้า: ชื่อชิ้นงาน (หน้า/ท้าย) · คันลากที่ยื่นเลยพื้น · โครงตั้งที่สูงกว่า (ฝาหน้า แผงกันห้องโดยสาร)
    score = 0.0                                              # ลบ = หน้าอยู่ทางพิกัดน้อย
    tall = {-1: 0.0, 1: 0.0}
    reach = {-1: 0.0, 1: 0.0}                                # ดั้มพ์: โครงเหนือพื้นที่ยื่นเลยปลายพื้น (แผงกันห้องโดยสารอยู่ด้านหน้า)
    for s in solids:
        if s["role"] == "floor":
            continue
        ext = s["hi"] - s["lo"]
        cx = (s["lo"][ax_x] + s["hi"][ax_x]) / 2
        end = -1 if cx < x_mid else 1
        far = abs(cx - x_mid) > 0.3 * L
        nm = (s["name"] or "").lower()
        if far and any(w in nm for w in FRONT_WORDS) and not any(w in nm for w in REAR_WORDS):
            score += end * 3.0
        elif far and any(w in nm for w in REAR_WORDS) and not any(w in nm for w in FRONT_WORDS):
            score -= end * 3.0
        zb, zt = z_of(s)
        if far and zb > -20 and ext[ax_y] >= 0.5 * W and ext[ax_x] <= 150:
            tall[end] = max(tall[end], zt)
        over = max(flo[ax_x] - s["lo"][ax_x], 0.0) - max(s["hi"][ax_x] - fhi[ax_x], 0.0)
        if abs(over) > 400 and zt < 100:                      # คันลาก
            score += -4.0 if over > 0 else 4.0
        if kind == "dump" and zb > 50 and abs(over) > 150:
            e_ = -1 if over > 0 else 1
            reach[e_] = max(reach[e_], abs(over))
    if abs(tall[-1] - tall[1]) > 100:
        score += -1.0 if tall[-1] > tall[1] else 1.0
    if abs(reach[-1] - reach[1]) > 150:
        score += -1.5 if reach[-1] > reach[1] else 1.5
    front_known = abs(score) >= 1.0
    front_low = (score <= 0) != bool(flip)                   # หน้ากระบะอยู่ทางค่าพิกัดน้อย

    def x_of(s):
        a = (s["lo"][ax_x] - flo[ax_x]) if front_low else (fhi[ax_x] - s["hi"][ax_x])
        return float(a), float(a + s["hi"][ax_x] - s["lo"][ax_x])

    # ---- 4. จำแนกชิ้นส่วน
    gap = tf / 2 + 8.0

    def place(s):
        ext = s["hi"] - s["lo"]
        s["z"], s["x"] = z_of(s), x_of(s)
        s["y"] = (float(s["lo"][ax_y] - y_mid), float(s["hi"][ax_y] - y_mid))
        s["dz"] = s["z"][1] - s["z"][0]
        s["tr"] = bool(ext[ax_y] >= 0.55 * W and ext[ax_x] <= 320 and s["dz"] <= 320)       # วางขวาง
        s["lg"] = bool(ext[ax_x] >= 0.5 * L and ext[ax_y] <= 320 and s["dz"] <= 450)        # วางตามยาว
        s["touch"] = bool(-gap <= s["z"][1] <= tf / 2 + 40 and s["z"][0] <= -15)            # หลังแนบใต้พื้น
        if float(ext.max()) < 1.0:
            s["role"] = "skip"
    for s in solids:
        if s["role"] != "floor":
            place(s)
    # ตู้ (หางลากตู้ทึบ กระบะตู้): จำแนกก่อนรวมชิ้นยาวและก่อนหาคาน — ชิ้นของตู้ไม่ใช่โครงล่าง (2.13)
    box = None if kind == "dump" else _box_find(solids, plate, up, ax_x, ax_y, L, W, tf, gap)
    # ชิ้นยาวที่วาดเป็นหลายท่อนต่อกันในแนวเดียว (คานยาวต่อสองท่อน คานขวางแยกซ้ายขวา): รวมเป็นชิ้นเดียวก่อนจำแนก
    # ไม่รวมแล้วแต่ละท่อนสั้นกว่าเกณฑ์ คานยาวหลักจะหายไปเงียบ ๆ และโปรแกรมไปใช้คานขอบแทน (2.12)
    chained = 0
    for k_ax, k_lat in ((ax_x, ax_y), (ax_y, ax_x)):
        pool = {}
        for s in solids:
            ext = s["hi"] - s["lo"]
            if s["role"] != "other" or ext[k_ax] < 100 or ext[k_ax] < 2 * max(ext[k_lat], ext[up]) or not s["t"]:
                continue
            key = (round(float(s["lo"][k_lat]) / 2), round(float(s["hi"][k_lat]) / 2),
                   round(float(s["lo"][up]) / 2), round(float(s["hi"][up]) / 2), round(float(s["t"]) * 10))
            pool.setdefault(key, []).append(s)
        for items in pool.values():
            items.sort(key=lambda s: float(s["lo"][k_ax]))
            runs, cur = [], [items[0]]
            for s in items[1:]:
                if -5.0 <= float(s["lo"][k_ax] - cur[-1]["hi"][k_ax]) <= 60.0:
                    cur.append(s)
                else:
                    runs.append(cur)
                    cur = [s]
            runs.append(cur)
            for run in (r for r in runs if len(r) >= 2):
                rep = run[0]
                rep["own"] = {"lo": rep["lo"], "hi": rep["hi"], "planes": rep["planes"]}
                rep["lo"] = np.min([s["lo"] for s in run], axis=0)
                rep["hi"] = np.max([s["hi"] for s in run], axis=0)
                rep["planes"] = np.vstack([s["planes"] for s in run if len(s["planes"])])
                rep["chain"] = run[1:]
                for s in run[1:]:
                    s["role"], s["of"] = "chained", rep
                place(rep)
                chained += 1
    if chained:
        warnings.append(f"พบชิ้นยาวที่วาดเป็นหลายท่อนต่อกันในแนวเดียว {chained} แนว — รวมเป็นชิ้นเดียวตามแนวที่ต่อ ตรวจว่าเป็นชิ้นเดียวกันจริง")
    parts = [s for s in solids if s["role"] == "other"]
    for s in parts:
        if s["tr"] and s["touch"]:
            s["role"] = "edge_front" if s["x"][0] < 25 else "edge_rear" if s["x"][1] > L - 25 else "cross"
    cross = sorted((s for s in parts if s["role"] == "cross"), key=lambda s: s["x"][0])
    ends = [s for s in parts if s["role"] in ("edge_front", "edge_rear")]
    cbot = float(np.median([s["z"][0] for s in cross or ends])) if cross or ends else None
    touching = [s for s in parts if s["role"] == "other" and s["lg"] and s["touch"]]
    hung = [s for s in parts if s["role"] == "other" and s["lg"] and not s["touch"]
            and cbot is not None and abs(s["z"][1] - cbot) <= 8.0]                           # ซ้อนใต้คานขวาง
    yc = lambda s: (s["y"][0] + s["y"][1]) / 2
    for s in touching:
        if abs(yc(s)) < 45:
            s["role"] = "spine"
        elif max(abs(s["y"][0]), abs(s["y"][1])) >= W / 2 - 15:
            s["role"] = "edge"

    def pair(items):
        """คู่ซ้ายขวาที่สมมาตรและลึกที่สุด"""
        best = None
        for a in items:
            for b in items:
                if yc(a) < -20 and yc(b) > 20 and abs(yc(a) + yc(b)) < 40:
                    depth = min(a["dz"], b["dz"]) + 0.01 * (yc(b) - yc(a))
                    if best is None or depth > best[0]:
                        best = (depth, a, b)
        return [best[1], best[2]] if best else []
    rails, stacked = pair(hung), True
    if kind == "dump" and pair([s for s in touching if s["role"] == "other"]):
        rails = []                                           # ดั้มพ์: คานยาวของกระบะแนบใต้พื้น ชิ้นยาวที่ซ้อนอยู่ใต้ลงไปคือเฟรมล่าง (รุ่น 2.36)
    if not rails:
        rails, stacked = pair([s for s in touching if s["role"] == "other"]), False
    if not rails:                                            # ไม่มีคานยาวด้านใน: คานขอบซ้ายขวาเป็นคานหลัก
        rails = pair([s for s in touching if s["role"] == "edge"])
        if rails:
            warnings.append("ไม่พบคานยาวด้านใน จึงใช้คานขอบข้างเป็นคานยาวหลัก")
            assume("คานยาว: ไม่พบคานยาวคู่ใต้พื้นในแบบ จึงใช้คานขอบข้างเป็นคานยาวหลัก — ตรวจหน้าตัดและระยะห่างคานยาวกับแบบจริง",
                   "rails.sec", "rails.spacing")
    for s in rails:
        s["role"] = "rail"
    # คานยาวอีกคู่ที่แนบใต้พื้นด้านในคานยาวหลัก = คานยาวคู่ใน (โมเดลใส่เป็นโครงสร้างได้หนึ่งคู่)
    for s in pair([s for s in touching if s["role"] == "other"]):
        s["role"] = "inner"
    for s in touching + hung:
        if s["role"] == "other":
            s["role"] = "long"
    rbot = min(s["z"][0] for s in rails) if rails else None
    # ---- กระบะดั้มพ์ (รุ่น 2.36): แยกเฟรมล่าง/ชุดยก (ไม่ยกไปกับกระบะ) หูบานพับ คานยื่นรับขอบพื้น และกระดูกพื้นตามยาว
    ry0 = hw = None
    dumpy = kind == "dump" and bool(rails) and not stacked
    if dumpy:
        ra_, rb_ = sorted(rails, key=yc)
        ry0 = (yc(rb_) - yc(ra_)) / 2
        hw = float(np.median([s["y"][1] - s["y"][0] for s in rails])) / 2
        for s in parts:
            if s["role"] not in ("other", "long"):
                continue
            ext = s["hi"] - s["lo"]
            if s["z"][1] <= rbot + 5.0:                      # อยู่ใต้ท้องคานยาวของกระบะทั้งชิ้น = เฟรมล่าง ฐานชุดยก ขายึดแชสซี บังโคลน
                s["role"] = "sub"
            elif s["z"][0] < rbot - 15.0 and s["z"][1] > rbot + 15.0 and s["z"][1] <= tf / 2 + 40:
                # คร่อมระดับกระบะกับเฟรมล่าง: หูบานพับ (แผ่นประกบข้างคานยาว ครึ่งท้าย) หรือชุดยก (อยู่ระหว่างคานยาว)
                if abs(abs(yc(s)) - ry0) <= hw + 40 and s["y"][1] - s["y"][0] <= 40 and (s["x"][0] + s["x"][1]) / 2 > 0.5 * L:
                    s["role"] = "hinge"
                elif max(abs(s["y"][0]), abs(s["y"][1])) < ry0:
                    s["role"] = "sub"
            elif (s["role"] == "other" and s["touch"] and s["t"] and ext[ax_y] >= 100 and ext[ax_x] <= 320 and s["dz"] <= 320
                  and ext[ax_y] >= 2 * ext[ax_x] and s["y"][0] * s["y"][1] > 0
                  and abs(min(abs(s["y"][0]), abs(s["y"][1])) - (ry0 + hw)) <= 60 and max(abs(s["y"][0]), abs(s["y"][1])) >= W / 2 - 80):
                s["role"] = "out"                            # คานยื่นจากคานยาวออกไปรับขอบพื้น
            elif (s["role"] == "other" and s["touch"] and s["t"] and ext[ax_x] <= 320 and s["dz"] <= 320 and ext[ax_y] >= 2 * ext[ax_x]
                  and max(abs(s["y"][0]), abs(s["y"][1])) <= ry0 + hw + 5 and ext[ax_y] >= 0.8 * 2 * (ry0 - hw) and 5 < s["x"][0] and s["x"][1] < L - 5):
                s["role"] = "cross"                          # คานขวางที่สอดระหว่างคานยาวสองเส้น (สั้นกว่าครึ่งความกว้างพื้นได้)
        for s in parts:                                      # กระดูกพื้นตามยาว: ชิ้นยาวแนบใต้พื้นที่ไม่ใช่คานยาว/คานขอบ และไม่ยาวตลอดพื้น
            ext = s["hi"] - s["lo"]
            partial = s["x"][1] - s["x"][0] < 0.9 * L
            if (s["role"] in ("spine", "inner") and partial) or s["role"] == "long" and s["touch"] or (
                    s["role"] == "other" and s["touch"] and s["t"] and ext[ax_x] >= 300 and ext[ax_x] >= 3 * max(ext[ax_y], s["dz"])
                    and ext[ax_y] <= 320 and s["dz"] <= 320 and max(abs(s["y"][0]), abs(s["y"][1])) < W / 2 - 15):
                s["role"] = "rib"
    # คานขวางล่าง: ชิ้นขวางที่อยู่ระดับเดียวกับคานยาว สอดระหว่างคานยาวสองเส้น (โครงสองชั้น เช่น หางลาก)
    if rails and stacked:
        ra, rb = sorted(rails, key=yc)
        z0r, z1r = min(s["z"][0] for s in rails), max(s["z"][1] for s in rails)
        for s in parts:
            ext = s["hi"] - s["lo"]
            if (s["role"] == "other" and ext[ax_x] <= 320 and ext[ax_y] >= 0.8 * (yc(rb) - yc(ra)) and s["dz"] <= 320
                    and s["z"][0] >= z0r - 5 and s["z"][1] <= z1r + 5 and s["dz"] >= 0.4 * (z1r - z0r) and s["y"][0] >= ra["y"][0] - 5 and s["y"][1] <= rb["y"][1] + 5):
                s["role"] = "lower"
    for s in parts:                                          # คานขวางใต้คานยาว = ฐานที่นั่งบนแชสซี
        if s["role"] == "other" and rbot is not None and abs(s["z"][1] - rbot) <= 8.0 and s["dz"] <= 320:
            ext = s["hi"] - s["lo"]
            if ext[ax_y] >= 0.5 * (yc(rails[1]) - yc(rails[0])) and ext[ax_x] <= 320:
                s["role"] = "mount"
    # คานกลางที่ต่อเป็นท่อนระหว่างคานขวาง
    segs = [s for s in parts if s["role"] == "other" and s["touch"] and abs(yc(s)) < 45
            and s["hi"][ax_x] - s["lo"][ax_x] >= 100 and s["y"][1] - s["y"][0] <= 320 and s["dz"] <= 320]
    if not any(s["role"] == "spine" for s in parts) and sum(s["x"][1] - s["x"][0] for s in segs) >= 0.5 * L:
        for s in segs:
            s["role"] = "spine"
    # ฝา: แผ่นตั้งทึบที่ยืนอยู่บนพื้น (โครงโปร่ง เช่น แผงกันห้องโดยสาร ไม่นับ)
    def sheet(s, normal, span):
        pl = s["planes"]
        area = float(pl[np.abs(pl[:, normal]) > 0.995][:, 4].sum()) if len(pl) else 0.0
        return area >= 0.5 * 2 * span * s["dz"]
    for s in parts:
        ext = s["hi"] - s["lo"]
        if s["role"] != "other" or not (-gap - 10 <= s["z"][0] <= 60 and s["dz"] >= 120 and s["t"] and s["t"] <= 8):
            continue
        if ext[ax_x] <= 120 and ext[ax_y] >= 0.6 * W and sheet(s, ax_x, ext[ax_y]):
            if s["x"][1] <= max(0.08 * L, 160):
                s["role"] = "front"
            elif kind == "dump" and s["x"][0] >= L - max(0.08 * L, 160):
                s["role"] = "tail"
        elif (kind == "dump" and ext[ax_y] <= 120 and ext[ax_x] >= 0.6 * L and sheet(s, ax_y, ext[ax_x])
              and max(abs(s["y"][0]), abs(s["y"][1])) >= W / 2 - 80):
            s["role"] = "side"
    for s in parts:
        if s["role"] in ("cross", "edge_front", "edge_rear", "mount", "lower", "out"):
            s.update(_section(s, ax_y, ax_x, up, up_sign))
        elif s["role"] in ("rail", "spine", "edge", "long", "inner", "rib"):
            s.update(_section(s, ax_x, ax_y, up, up_sign))
        if s["role"] == "out":
            s["view"] = "cross"                              # ภาพ 3 มิติ: ลงสีผลของกลุ่มคานขวาง
        # แผ่นปิดหน้า-ท้าย/แผ่นบังข้างของโครง (แผ่นตั้งบาง เช่น flat 154x2) ไม่ใช่คานขอบ — คิดเป็นน้ำหนัก (2.13)
        # ไม่งั้นแผ่นบางที่ยาวเท่าคานขอบจริงถูกเลือกเป็นหน้าตัดคานขอบ (แข็งเกินจริงทางตั้ง และไม่ใช่ชิ้นรับแรง)
        if s["role"] in ("edge", "edge_front", "edge_rear") and _fascia(s["sec"]):
            s.update({"role": "other", "sec": None, "note": ""})
    # คานที่วาดเป็นแท่งตัน: มักเป็นรูปย่อของเหล็กกล่อง — ผู้ใช้บอกความหนาผนังจริงได้ (solid_t)
    from ..fea import sections as sx
    solid_bars = []
    for s in parts:
        cross_like = s["role"] in ("cross", "edge_front", "edge_rear", "mount", "lower", "out")
        if not (cross_like or s["role"] in ("rail", "spine", "edge", "long", "inner", "rib")):
            continue
        ext = s["hi"] - s["lo"]
        h, b = float(ext[up]), float(ext[ax_x if cross_like else ax_y])
        if not (s["sec"] or "").startswith("flat") or min(h, b) < 20:
            continue
        solid_bars.append(s)
        if solid_t and solid_t * 2.05 < min(h, b):
            s["sec"] = f"box {_r(h)}x{_r(b)}x{solid_t:g}"
            s["t"] = float(solid_t)
            s["kg"] = sx.parse(s["sec"]).A * float(ext[ax_y if cross_like else ax_x]) * RHO
            if s.get("chain"):                               # น้ำหนักทั้งแนวคิดที่ชิ้นแรกแล้ว
                s["kg"] *= float(np.ptp([s["own"]["lo"], s["own"]["hi"]], axis=0)[ax_y if cross_like else ax_x]) \
                    / max(float(ext[ax_y if cross_like else ax_x]), 1e-9)
                for q in s["chain"]:
                    q["kg"] = sx.parse(s["sec"]).A * float(q["hi"][ax_y if cross_like else ax_x] - q["lo"][ax_y if cross_like else ax_x]) * RHO
    for s in solids:                                         # ท่อนที่รวมแนวแล้ว: บทบาทและหน้าตัดตามชิ้นแรกของแนว
        if s["role"] == "chained":
            rep = s["of"]
            s.update({"role": rep["role"], "sec": rep["sec"], "note": rep["note"], "x": rep["x"], "y": rep["y"],
                      "z": rep["z"], "dz": rep["dz"], "piece": True})

    # ---- 5. ประกอบเป็นสเปก
    from ..fea import body
    spec = body.defaults(kind)
    if base:
        spec = body._merge(spec, {k: v for k, v in base.items() if k in ("payload_kg", "df", "vehicle", "rules")})
    ri = lambda v: int(round(float(v)))
    spec.update({"L": ri(L), "W": ri(W), "mesh": 50 if L * W < 6.5e6 else 75 if L * W < 1.3e7 else 100})
    spec["floor"] = {**spec["floor"], "t": round(tf, 2)}

    def common(items, what, weakest=False):
        """หน้าตัดที่พบมากที่สุดในกลุ่ม (ถ่วงด้วยความยาว) · เตือนถ้ามีหลายขนาด

        weakest = ใช้ขนาดที่รับแรงดัดได้น้อยที่สุด (ลึกเท่ากัน) แทน — คานขวางคนละความหนา ถ้าใช้ตัวที่พบมากที่สุด
        ความเค้นในตัวที่บางกว่าจะต่ำกว่าจริงราว 26 % (2.12) · น้ำหนักส่วนต่างไปอยู่ในน้ำหนักส่วนที่ไม่อยู่ในโมเดล
        """
        count: dict[str, float] = {}
        mass: dict[str, float] = {}
        for s in items:
            count[s["sec"]] = count.get(s["sec"], 0.0) + float((s["hi"] - s["lo"]).max())
            mass[s["sec"]] = mass.get(s["sec"], 0.0) + _mass(s)
        # ยาวรวมเท่ากัน (ต่างไม่เกิน 2 %): ใช้ขนาดที่หนักกว่า = คานหลัก ไม่ใช่ขอบพับ/ชิ้นประกอบ (2.13 — เดิมเลือกตามลำดับที่พบ)
        cmax = max(count.values())
        top = max(count, key=lambda k: (count[k] >= 0.98 * cmax, mass[k] if count[k] >= 0.98 * cmax else count[k]))
        if len(count) > 1 and weakest:
            try:
                h0 = sx.parse(top).h
                same = [k for k in count if abs(sx.parse(k).h - h0) <= 0.5]
                low = min(same, key=lambda k: sx.parse(k).Zy)
            except ValueError:
                low = top
            if low != top:
                warnings.append(f"{what}ในแบบมี {len(count)} ขนาด ({' · '.join(count)}) — โมเดลใช้ขนาดเดียว จึงใช้ขนาดที่รับแรงได้น้อยที่สุด "
                                f"{low} กับทุกตัว (ผลอยู่ด้านปลอดภัย · น้ำหนักส่วนที่เกินคิดรวมในน้ำหนักส่วนที่ไม่อยู่ในโมเดล)")
                return low
            warnings.append(f"{what}ในแบบมี {len(count)} ขนาด ({' · '.join(count)}) — โมเดลใช้ขนาดเดียว จึงใช้ {top} "
                            f"ซึ่งเป็นขนาดที่รับแรงได้น้อยที่สุดอยู่แล้ว (ผลอยู่ด้านปลอดภัย)")
            return top
        if len(count) > 1:
            warnings.append(f"{what}ในแบบมี {len(count)} ขนาด ({' · '.join(count)}) — โมเดลใช้ขนาดเดียว จึงใช้ {top}")
        return top

    role = lambda r: [s for s in parts if s["role"] == r]
    mat = "SS400"
    more: list = []                                          # คานขวางเพิ่มเฉพาะตัว (ดั้มพ์ รุ่น 2.36)
    if dumpy:                                                # รวมคานขวางระหว่างคานยาวที่เพิ่งจำแนกในขั้นดั้มพ์
        cross = sorted(role("cross"), key=lambda s: s["x"][0])
    if cross:
        main = cross
        if dumpy:
            # คานขวางที่อยู่ระหว่างคานยาวเท่านั้น กับคานขวางเต็มความกว้าง: ชุดที่มากกว่าเป็นชุดหลัก อีกชุดใส่เป็นรายตัว
            inside = [s for s in cross if max(abs(s["y"][0]), abs(s["y"][1])) <= ry0 + hw + 30]
            in_ids = {id(s) for s in inside}
            full_w = [s for s in cross if id(s) not in in_ids]
            main = inside if len(inside) >= len(full_w) else full_w
            more = [{"x": ri((s["x"][0] + s["x"][1]) / 2), "sec": s["sec"], "span": "full" if main is inside else "in"}
                    for s in (full_w if main is inside else inside)]
        xs = sorted(ri((s["x"][0] + s["x"][1]) / 2) for s in main)
        xs = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > 20]
        gaps = [b - a for a, b in zip(xs, xs[1:])] or [400]
        spec["cross"] = {"sec": common(main, "คานขวาง", weakest=True), "x": xs, "pitch": ri(np.median(gaps)), "first": xs[0], "mat": mat}
        if dumpy and main is inside:
            spec["cross"]["between_rails"] = True
            warnings.append(f"คานขวาง {len(xs)} ตัวในแบบอยู่ระหว่างคานยาวเท่านั้น (ไม่ยื่นถึงขอบพื้น) — โมเดลใส่ตามแบบ")
    else:
        warnings.append("ไม่พบคานขวางใต้พื้น — ใส่ค่าตั้งต้นไว้ ตรวจและแก้ในฟอร์ม")
        assume(f'คานขวาง: ไม่พบในแบบ — หน้าตัด {spec["cross"]["sec"]} ทุก {spec["cross"]["pitch"]:g} มม. เป็นค่าตั้งต้น',
               "cross.sec", "cross.pitch", "cross.first", "cross.x")
    if dumpy:
        try:                                                 # ตำแหน่งคานขวางชุดหลัก (รายการ หรือระยะห่างเท่ากันของค่าตั้งต้น)
            xs_main = [float(v) for v in body._cross_positions({**spec, "L": L})]
        except (ValueError, KeyError, TypeError, ZeroDivisionError):
            xs_main = []
        outs = sorted(role("out"), key=lambda s: s["x"][0])
        used_o: set = set()
        for a in outs:
            if id(a) in used_o or yc(a) > 0:
                continue
            b = next((q for q in outs if id(q) not in used_o and yc(q) > 0 and abs(q["x"][0] - a["x"][0]) <= 20
                      and abs(yc(q) + yc(a)) <= 40), None)
            if b is None:
                continue
            used_o |= {id(a), id(b)}
            xo = ri((a["x"][0] + a["x"][1]) / 2)
            if any(abs(xo - v) < 1 for v in xs_main) and not spec["cross"].get("between_rails") or any(abs(xo - q["x"]) < 1 and q["span"] != "in" for q in more):
                used_o -= {id(a), id(b)}
                continue
            more.append({"x": xo, "sec": a["sec"], "span": "out"})
        lone = [s for s in outs if id(s) not in used_o]
        for s in lone:
            s.update({"role": "other", "sec": None, "note": ""})
            s.pop("view", None)
        n_out = sum(1 for q in more if q["span"] == "out")
        if n_out:
            at_o = " · ".join("{:,}".format(q["x"]) for q in more if q["span"] == "out")
            warnings.append(f"พบคานยื่นจากคานยาวออกไปรับขอบพื้น {n_out} คู่ (ซ้าย-ขวา) ที่ {at_o} มม. — โมเดลใส่เป็นคานยื่นตามแบบ")
        if lone:
            warnings.append(f"คานยื่นรับขอบพื้น {len(lone)} ชิ้นไม่มีคู่ฝั่งตรงข้ามที่ระยะเดียวกัน — คิดเป็นน้ำหนักอย่างเดียว")
        if more:
            spec["cross"]["more"] = sorted(more, key=lambda q: q["x"])
    edge: dict = {}
    for key, r, what in (("sec", "edge", "คานขอบข้าง"), ("front", "edge_front", "คานขอบหน้า"),
                         ("rear", "edge_rear", "คานขอบท้าย")):
        if role(r):
            edge[key] = common(role(r), what)
    if "sec" not in edge:
        # พื้นพับขอบ: ขอบที่พับลงทำหน้าที่คานขอบข้าง — อ่านหน้าตัดจากผิวขอบพับ และย้ายน้ำหนักส่วนนี้จากกลุ่มแผ่นพื้นไปกลุ่มคานขอบ (รุ่น 2.36)
        pe = [(s_, q) for s_ in solids if s_["role"] == "floor" and s_.get("pan") for q in _pan_edge(s_, ax_x, ax_y, up, up_sign, L)]
        sides_found = {q[0] for _, q in pe}
        if sides_found == {-1, 1}:
            pick = min(pe, key=lambda v: sx.parse(v[1][1]).Zy)[1][1]
            edge["sec"] = pick
            for s_, q in pe:
                s_["edge_kg"] = s_.get("edge_kg", 0.0) + q[2]
            depth = max(s_["pan"]["depth"] for s_, _ in pe)
            warnings.append(f"แผ่นพื้นพับขอบลง {depth:.0f} มม. เป็นคานขอบข้างในตัว — โมเดลใส่ขอบพับเป็นคานขอบ {pick} (อ่านจากผิวขอบพับ ไม่รวมเนื้อแผ่นพื้น)")
    spec["edge"] = {**edge, "mat": mat} if edge else None
    spec["spine"] = {"sec": common(role("spine"), "คานกลาง"), "mat": mat} if role("spine") else None
    if role("inner"):
        a, b = sorted(role("inner"), key=yc)
        spec["inner"] = {"sec": common(role("inner"), "คานยาวคู่ใน"), "spacing": ri(yc(b) - yc(a)), "mat": mat}
    else:
        spec["inner"] = None
    if role("lower"):
        low = sorted(role("lower"), key=lambda s: s["x"][0])
        count: dict = {}
        for s in low:
            count[s["sec"]] = count.get(s["sec"], 0) + 1
        lsec = max(count, key=count.get)
        spec["lower"] = {"sec": lsec, "x": [min(max(ri((s["x"][0] + s["x"][1]) / 2), 0), ri(L)) for s in low], "mat": mat}
        if len(count) > 1:                                   # หลายขนาด: เก็บขนาดรายตัวตามแบบ
            spec["lower"]["secs"] = [s["sec"] for s in low]
            warnings.append(f"คานขวางล่างในแบบมี {len(count)} ขนาด ({' · '.join(f'{k} ×{v}' for k, v in count.items())}) — โมเดลใช้ขนาดรายตัวตามแบบ "
                            f"ถ้าแก้หน้าตัดหรือตำแหน่งคานขวางล่างในฟอร์ม จะใช้ขนาดเดียวทุกตัว")
    else:
        spec["lower"] = None
    if dumpy and role("rib"):
        # กระดูกพื้นตามยาว: แนวกลางพื้น (y = 0) หรือคู่ซ้าย-ขวาที่สมมาตร ยาวเฉพาะช่วงที่มีในแบบ
        # ท่อนที่ต่อหรือเกยกันในแนวเดียวรวมเป็นช่วงเดียวก่อน (แบบจริงวาดเป็นท่อนระหว่างคานขวาง)
        runs: list = []
        for a in sorted((s for s in role("rib") if not s.get("piece")), key=lambda s: s["x"][0]):
            r = next((r for r in runs if abs(r["y"] - yc(a)) <= 25 and a["x"][0] <= r["x1"] + 30), None)
            if r is None:
                runs.append({"y": yc(a), "x0": a["x"][0], "x1": a["x"][1], "secs": {a["sec"]}, "of": [a]})
            else:
                r["x1"] = max(r["x1"], a["x"][1])
                r["secs"].add(a["sec"])
                r["of"].append(a)
        ribs_out, used_r, lone_r = [], set(), []
        weak = lambda secs: min(secs, key=lambda v: sx.parse(v).Zy)
        # ปลายกระดูกพื้นที่ชนหน้าคานขวาง/ปลายพื้น: เลื่อนไปที่แนวกลางคานขวาง (ในแบบปลายอยู่ที่ผิวคาน ห่างแนวกลางราวครึ่งปีก)
        snaps = [0.0, float(L)] + [float(v) for v in (spec["cross"].get("x") or [])] \
            + [float(q["x"]) for q in (spec["cross"].get("more") or []) if q["span"] != "out"]
        def snap(v):
            n_ = min(snaps, key=lambda c: abs(c - v))
            return n_ if abs(n_ - v) <= 45 else v
        for a in sorted(runs, key=lambda r: -(r["x1"] - r["x0"])):
            if id(a) in used_r:
                continue
            used_r.add(id(a))
            x0a, x1a = max(0.0, a["x0"]), min(L, a["x1"])
            if abs(a["y"]) <= 20:
                cand = {"sec": weak(a["secs"]), "y": 0, "x0": ri(x0a), "x1": ri(x1a), "mat": mat}
            else:
                b = next((q for q in runs if id(q) not in used_r and q["y"] * a["y"] < 0 and abs(q["y"] + a["y"]) <= 40
                          and min(q["x1"], a["x1"]) - max(q["x0"], a["x0"]) >= 0.8 * (a["x1"] - a["x0"])), None)
                if b is None:
                    lone_r.append(a)
                    continue
                used_r.add(id(b))
                cand = {"sec": weak(a["secs"] | b["secs"]), "y": ri((abs(a["y"]) + abs(b["y"])) / 2),
                        "x0": ri(max(x0a, b["x0"])), "x1": ri(min(x1a, b["x1"])), "mat": mat}
            for q in ribs_out:                               # แนวที่ชนปลายกัน: ตัดส่วนที่เกยออก
                if abs(cand["y"] - q["y"]) < 30 and cand["x0"] < q["x1"] and q["x0"] < cand["x1"]:
                    if cand["x0"] >= q["x0"]:
                        cand["x0"] = q["x1"]
                    else:
                        cand["x1"] = q["x0"]
            cand["x0"], cand["x1"] = ri(snap(cand["x0"])), ri(snap(cand["x1"]))
            if abs(cand["y"] - ry0) < 30 or cand["y"] > W / 2 - 30 or cand["x1"] - cand["x0"] < 100:
                lone_r.append(a)
                continue
            ribs_out.append(cand)
        for r in lone_r:
            for s in r["of"]:
                for q in [s] + list(s.get("chain") or []):
                    q.update({"role": "other", "sec": None, "note": ""})
        if ribs_out:
            spec["ribs"] = sorted(ribs_out, key=lambda q: (q["y"], q["x0"]))
            warnings.append("กระดูกพื้นตามยาวในแบบ: " + " · ".join(
                "{} {} ช่วง {:,}–{:,} มม.".format(q["sec"], "กลางพื้น" if q["y"] == 0 else "คู่ ±{:,} มม.".format(q["y"]), q["x0"], q["x1"])
                for q in spec["ribs"]) + " — โมเดลใส่ตามแบบ")
        if lone_r:
            warnings.append(f"กระดูกพื้นตามยาว {len(lone_r)} แนวไม่มีคู่สมมาตรหรือซ้อนกับแนวอื่น — คิดเป็นน้ำหนักอย่างเดียว")
    for s in ({s_["name"]: s_ for s_ in solid_bars if s_["role"] not in ("long", "mount") and (s_["sec"] or "").startswith("flat")}).values():
        key = {"rail": "rails.sec", "cross": "cross.sec", "edge_front": "edge.front", "edge_rear": "edge.rear"}.get(s["role"], s["role"] + ".sec")
        assume(f'{ROLE_LABEL[s["role"]]} "{s["name"] or "ไม่มีชื่อ"}" ในแบบวาดเป็นแท่งตัน — คำนวณเป็นเหล็กตัน {s["sec"]} '
               f'ถ้าของจริงเป็นเหล็กกล่อง ให้ใส่หน้าตัดจริง เช่น box 100x50x3', key)
    if rails:
        a, b = rails
        x0, x1 = max(0.0, min(a["x"][0], b["x"][0])), min(L, max(a["x"][1], b["x"][1]))
        spec["rails"] = {"sec": common(rails, "คานยาว"), "spacing": ri(yc(b) - yc(a)), "stacked": stacked, "mat": mat}
        if x0 > 5 or x1 < L - 5:
            spec["rails"].update({"x0": ri(x0), "x1": ri(x1)})
    else:
        warnings.append("ไม่พบคานยาวคู่ซ้ายขวาใต้พื้น — ใส่ค่าตั้งต้นไว้ ตรวจและแก้ในฟอร์ม")
        assume(f'คานยาว: ไม่พบในแบบ — หน้าตัด {spec["rails"]["sec"]} ห่างกัน {spec["rails"]["spacing"]:g} มม. เป็นค่าตั้งต้น',
               "rails.sec", "rails.spacing")
    if role("long"):
        warnings.append(f"มีคานตามยาวอีก {len(role('long'))} ชิ้นที่โมเดลไม่ได้ใส่เป็นโครงสร้าง คิดเป็นน้ำหนักอย่างเดียว "
                        f"ผลจึงอยู่ด้านปลอดภัย")
    def panel(items, width):
        top = max(items, key=lambda s: s["z"][1])
        h, t = ri(top["z"][1] - tf / 2), round(float(top["t"]), 2)
        return {"h": h, "t": t}
    if role("front"):
        spec["front"] = {**(spec.get("front") or {}), **panel(role("front"), W)}
    elif kind != "dump":
        spec["front"] = None
    if kind == "dump":
        drop = False
        if role("side"):
            spec["sides"] = {**spec["sides"], **panel(role("side"), 2 * L)}
            if max(s["x"][1] - s["x"][0] for s in role("side")) < 0.95 * L:
                # ฝาข้างสั้นกว่าพื้น = ฝาเปิดได้ที่แขวนระหว่างเสา: ไม่ช่วยรับแรง คิดเป็นน้ำหนักจากแบบวางที่ขอบพื้น (รุ่น 2.36)
                drop = True
                spec["sides"].update({"structural": False, "kg": round(sum(_mass(s) for s in role("side")), 1)})
                warnings.append(f'ฝาข้างในแบบสั้นกว่าพื้น (ฝาเปิดได้ระหว่างเสา) — ไม่คิดให้ช่วยรับแรง คิดเป็นน้ำหนัก {spec["sides"]["kg"]:,.0f} กก. ที่ขอบพื้นซ้าย-ขวา')
        if role("tail"):
            spec["tail"] = {**spec["tail"], **panel(role("tail"), W), "kg": round(sum(_mass(s) for s in role("tail")), 1)}
        if not role("front"):
            spec["front"] = None                             # ไม่ลบทิ้งตอนท้าย: None บอกโมเดลว่าไม่มีหน้าโปร (ไม่งั้นค่าตั้งต้นกลับมา)
            warnings.append("ไม่พบแผ่นหน้าโปรที่ยืนบนพื้นในแบบ — โมเดลไม่ใส่หน้าโปรเป็นโครงสร้าง (ชิ้นหน้ากระบะคิดเป็นน้ำหนัก) ถ้าของจริงมีแผ่นหน้าเชื่อมกับพื้น ใส่ความสูงและความหนาในฟอร์ม")
        sd = spec["sides"]
        if drop:
            pass
        elif not role("side"):
            warnings.append("ไม่พบฝาข้างในแบบ — ใส่ค่าตั้งต้นไว้ ตรวจความสูง ความหนา และเสาในฟอร์ม")
            assume(f'ฝาข้าง: ไม่พบในแบบ — สูง {sd["h"]:g} หนา {sd["t"]:g} มม. ขอบบน {sd.get("top")} เสา {sd.get("post")} เป็นค่าตั้งต้น',
                   "sides.h", "sides.t", "sides.top", "sides.post", "sides.post_pitch")
        elif sd.get("top") or sd.get("post"):
            # ขอบบนฝาและเสาฝาช่วยรับแรงมาก — ค่าตั้งต้นที่ไม่มีในแบบทำให้ผลดีเกินจริงได้ จึงต้องให้ผู้ใช้ยืนยัน
            assume(f'ขอบบนฝาข้าง ({sd.get("top") or "ไม่มี"}) และเสาฝา ({sd.get("post") or "ไม่มี"} ทุก {sd.get("post_pitch", 0):g} มม.) '
                   f'เป็นค่าตั้งต้น ไม่ได้อ่านจากแบบ', "sides.top", "sides.post", "sides.post_pitch")
        if (spec.get("front") or {}).get("top"):
            assume(f'ขอบบนหน้าโปร ({spec["front"]["top"]}) เป็นค่าตั้งต้น ไม่ได้อ่านจากแบบ', "front.top")
    else:
        spec["sides"] = None
    title = model.get("title") or next((s["path"].split("/")[0] for s in solids if s["path"]), "") or "แบบนำเข้า"
    spec["name"] = f"{title[:60]} {L / 1000:.2f} × {W / 1000:.2f} ม."

    # ค่าที่อ่านจากแบบไม่ได้: ปรับค่าตั้งต้นให้เข้ากับขนาด แล้วแจ้งให้ตรวจ
    if kind == "flat":
        rx0, rx1 = (spec.get("rails") or {}).get("x0", 0), (spec.get("rails") or {}).get("x1", L)
        if role("mount"):
            xs = sorted({ri(min(max((s["x"][0] + s["x"][1]) / 2, rx0), rx1)) for s in role("mount")})
            spec["mounts"] = {"x": xs}
        else:
            spec["mounts"] = {"x": [ri(rx0 + (rx1 - rx0) * f) for f in (0.02, 0.33, 0.66, 0.97)]}
            warnings.append("ไม่พบฐานรองบนแชสซีในแบบ — ใส่จุดยึดไว้ 4 จุดกระจายตามคานยาว แก้ให้ตรงตำแหน่งจริง")
            assume("จุดยึดกับแชสซี: ไม่พบฐานรองในแบบ — ตำแหน่ง 4 จุดเป็นค่าประมาณ", "mounts.x")
    elif kind == "dump":
        spec["lift"] = lf = {**spec["lift"], "hinge_x": ri(L * 0.94), "cyl_x": ri(L * 0.375)}
        rx0, rx1 = (spec.get("rails") or {}).get("x0", 0), (spec.get("rails") or {}).get("x1", L)
        xm_of = lambda c: x_of({"lo": c, "hi": c})[0]
        zm_of = lambda c: z_of({"lo": c, "hi": c})[0]
        # บานพับท้าย (รุ่น 2.36): รูสลักในแผ่นหูบานพับข้างคานยาว — ใช้รูใหญ่สุดของแต่ละแผ่น ต้องตรงกันอย่างน้อย 2 แผ่น
        hx = []
        for s in role("hinge"):
            hs = [h for h in _holes(s["raw"], ax_y) if h[1] >= 20]
            if hs:
                c, dia = max(hs, key=lambda h: h[1])
                hx.append((xm_of(c), dia, zm_of(c)))
        hx = [v for v in hx if sum(1 for q in hx if abs(q[0] - v[0]) <= 5) >= 2]
        got_h = got_p = False
        top_z = hinge_z = None
        if hx:
            xh = float(np.median([v[0] for v in hx]))
            if rx0 + 0.5 * (rx1 - rx0) < xh <= rx1:
                lf["hinge_x"], got_h = ri(xh), True
                hinge_z = float(np.median([v[2] for v in hx]))
                warnings.append(f"บานพับท้ายอ่านจากรูสลักในแผ่นหูบานพับ {len(hx)} แผ่น: รู Ø{np.median([v[1] for v in hx]):.0f} มม. "
                                f"ที่ {lf['hinge_x']:,} มม. จากหน้ากระบะ (ห่างท้ายพื้น {L - xh:,.0f} มม.)")
        # จุดยก: เพลากลมวางขวางที่ระดับคานยาวของกระบะ (เพลาตัวบนของชุดยกใต้พื้น) — แรงยกเข้าโครงที่แนวกระดูกพื้นซึ่งหูเพลายึดอยู่
        pins = []
        for s in solids if dumpy else ():
            fc = s["raw"].get("faces")
            if s["role"] in ("floor", "skip") or not s["raw"].get("ncurved") or fc is None or not len(fc["pts"]):
                continue
            bx_ = {"lo": fc["pts"].min(axis=0), "hi": fc["pts"].max(axis=0)}
            (x0_, x1_), (z0_, z1_) = x_of(bx_), z_of(bx_)
            y0_, y1_ = float(bx_["lo"][ax_y] - y_mid), float(bx_["hi"][ax_y] - y_mid)
            dia = x1_ - x0_
            if (16 <= dia <= 90 and abs(dia - (z1_ - z0_)) <= 0.08 * dia + 1 and y1_ - y0_ >= 3 * dia and abs(y0_ + y1_) <= 120
                    and max(abs(y0_), abs(y1_)) < ry0 and z0_ >= rbot - 5 and z1_ <= 0 and rx0 < (x0_ + x1_) / 2 < lf["hinge_x"] - 200):
                pins.append(((z0_ + z1_) / 2, (x0_ + x1_) / 2, y0_, y1_, dia, s))
        # หูยกใต้พื้น (รุ่น 2.37): ชิ้นเล็กที่มีรูกลมขวางรถ อยู่ระดับคานยาว และเกาะกับกระดูกพื้น/คานขวาง/คานยาวของกระบะ
        # (ปลอกเพลาบนแขนชุดยกไม่เกาะกับโครงกระบะ จึงไม่นับ) — ใช้ยืนยันเพลาจุดยก และใช้แทนเมื่อแบบไม่มีเพลาชุดยก
        frame_ = [q for q in solids if q["role"] in ("rib", "cross", "out", "rail", "inner", "long", "spine")]
        lugs = []
        for s in solids if dumpy else ():
            if s["role"] != "other" or s["x"][1] - s["x"][0] > 320 or s["y"][1] - s["y"][0] > 140 or s["z"][1] > 60:
                continue
            hs = [h for h in _holes(s["raw"], ax_y) if 20 <= h[1] <= 90]
            if not hs:
                continue
            c, dia = max(hs, key=lambda h: h[1])
            xl, zl = xm_of(c), z_of({"lo": c, "hi": c})[0]
            if not (rx0 < xl < lf["hinge_x"] - 200 and rbot - 5 <= zl <= -5 and abs(yc(s)) < ry0):
                continue
            if any(q["x"][0] - 5 <= s["x"][1] and s["x"][0] <= q["x"][1] + 5 and q["y"][0] - 5 <= s["y"][1] and s["y"][0] <= q["y"][1] + 5
                   and q["z"][0] - 5 <= s["z"][1] and s["z"][0] <= q["z"][1] + 5 for q in frame_):
                lugs.append((xl, yc(s), dia, s, zl))
        lug_x = []                                  # [(x, [ชิ้น]), ...] เฉพาะกลุ่มที่มีหูทั้งสองฝั่งของกึ่งกลาง (หรือคร่อมกึ่งกลาง)
        for v in sorted(lugs, key=lambda v: v[0]):
            if lug_x and abs(lug_x[-1][0] - v[0]) <= 6:
                lug_x[-1][1].append(v)
            else:
                lug_x.append((v[0], [v]))
        lug_x = [(float(np.median([v[0] for v in g])), g) for _, g in lug_x
                 if (min(v[1] for v in g) < -20 and max(v[1] for v in g) > 20) or all(abs(v[1]) <= 20 for v in g)]
        lug_at = lambda x: next((g for xg, g in lug_x if abs(xg - x) <= 8), None)

        def lug_line(x, g):
            """แนวที่แรงยกเข้าโครง: กระดูกพื้นที่หูยกเกาะ (ถ้ามี) ไม่อย่างนั้นใช้กึ่งกลางหูยก"""
            yl_ = float(np.median([abs(v[1]) for v in g]))
            ys = sorted((q["y"] for q in spec.get("ribs") or [] if q["y"] > 0 and q["x0"] - 1 <= x <= q["x1"] + 1
                         and abs(q["y"] - yl_) <= 60), key=lambda y: abs(y - yl_))
            return (ys[0], True) if ys else (ri(yl_), False)

        if pins:
            # หลายเพลา: ตัวที่ปลายเพลาไปถึงแนวกระดูกพื้น (หูเพลายึดกับกระดูกพื้น) คือจุดที่แรงยกเข้ากระบะ · ไม่มีกระดูกพื้น: ตัวที่ยาวที่สุด
            def reach_(v):
                ys = [q["y"] for q in spec.get("ribs") or [] if q["y"] > 0 and q["x0"] - 1 <= v[1] <= q["x1"] + 1]
                far = max(abs(v[2]), abs(v[3]))
                return (min((abs(y - far) for y in ys), default=1e9), -(v[3] - v[2]), -v[0])
            for v in pins:
                v[5]["role"] = "sub"                         # เพลาเป็นของชุดยก ไม่นับเป็นน้ำหนักกระบะ
            # เพลาที่ร้อยผ่านรูหูยกของกระบะมาก่อน (รุ่น 2.37) แล้วจึงดูปลายเพลาถึงแนวกระดูกพื้น
            _, xp, y0_, y1_, dia, ps = min(pins, key=lambda v: (0 if lug_at(v[1]) else 1, *reach_(v)))
            lg = lug_at(xp)
            ys_ = sorted({q["y"] for q in spec.get("ribs") or [] if q["y"] > 0 and q["x0"] - 1 <= xp <= q["x1"] + 1
                          and q["y"] <= max(abs(y0_), abs(y1_)) + 80})
            yl = ys_[0] if ys_ else ri(min(max(abs(y0_), abs(y1_)), ry0 - 40))
            if lg and lug_line(xp, lg)[1]:           # หูยกเกาะกระดูกพื้นเส้นไหน แรงยกเข้าโครงที่เส้นนั้น
                yl = lug_line(xp, lg)[0]
                ys_ = [yl]
            lf.update({"type": "scissor", "cyl_x": ri(xp), "cyl_y": [-yl, yl] if yl > 20 else [0], "cyl_sec": None,
                       "cyl_cap_kg": None, "rated_kg": 3000})              # ชุดยกใต้พื้นของกระบะดั้มพ์ปิกอัพ: ตั้งต้น 3 ตัน (ให้ตรวจกับข้อมูลผู้ผลิตชุดยก)
            got_p = True
            top_z = float(np.median([v[4] for v in lg])) if lg else float(next(v[0] for v in pins if v[5] is ps))
            if len(pins) > 1:
                warnings.append(f"พบเพลาวางขวางที่ระดับคานยาวของกระบะ {len(pins)} ตัว (ที่ "
                                + " · ".join("{:,}".format(ri(v[1])) for v in sorted(pins, key=lambda v: v[1]))
                                + " มม.) — เลือกตัวที่ปลายเพลาไปถึงแนวกระดูกพื้นเป็นจุดยก ตรวจว่าตรงกับของจริง")
            if lg:
                warnings.append(f"เพลาจุดยกร้อยผ่านรูหูยกใต้พื้น {len(lg)} ชิ้น (รู Ø{np.median([v[2] for v in lg]):.0f} มม. "
                                f"ที่ {ri(xp):,} มม. จากหน้ากระบะ) — ตำแหน่งจุดยกตรงกับหูยกของกระบะ")
            warnings.append(f"จุดยกอ่านจากเพลาตัวบนของชุดยกใต้พื้น: เพลา Ø{dia:.0f} มม. ที่ {lf['cyl_x']:,} มม. จากหน้ากระบะ "
                            + (f"แรงยกเข้าโครงที่แนวกระดูกพื้น ±{yl:,} มม." if ys_ else f"แรงยกเข้าโครงที่ ±{yl:,} มม. (ปลายเพลา)")
                            + " — โมเดลคิดเป็นชุดยกแบบกรรไกร/คานงัด: แรงยกแนวดิ่งที่จุดยกตอนเริ่มยก")
        elif lug_x:
            # แบบไม่มีชุดยก (ส่งมาเฉพาะตัวกระบะ): ใช้รูหูยกใต้พื้นเป็นจุดยก — กลุ่มที่มีชิ้นมากสุด เท่ากันเอาตัวที่ห่างบานพับกว่า
            xp, lg = max(lug_x, key=lambda v: (len(v[1]), -v[0]))
            yl, on_rib = lug_line(xp, lg)
            lf.update({"type": "scissor", "cyl_x": ri(xp), "cyl_y": [-yl, yl] if yl > 20 else [0], "cyl_sec": None,
                       "cyl_cap_kg": None, "rated_kg": 3000})              # ชุดยกใต้พื้นของกระบะดั้มพ์ปิกอัพ: ตั้งต้น 3 ตัน (ให้ตรวจกับข้อมูลผู้ผลิตชุดยก)
            got_p = True
            top_z = float(np.median([v[4] for v in lg]))
            if len(lug_x) > 1:
                warnings.append(f"พบหูยกใต้พื้น {len(lug_x)} ตำแหน่ง (ที่ " + " · ".join("{:,}".format(ri(v[0])) for v in lug_x)
                                + " มม.) — เลือกตำแหน่งที่มีหูมากที่สุดเป็นจุดยก ตรวจว่าตรงกับหูที่ชุดยกดันจริง")
            warnings.append(f"จุดยกอ่านจากรูหูยกใต้พื้น {len(lg)} ชิ้น: รู Ø{np.median([v[2] for v in lg]):.0f} มม. ที่ {lf['cyl_x']:,} มม. จากหน้ากระบะ "
                            + (f"แรงยกเข้าโครงที่แนวกระดูกพื้น ±{yl:,} มม." if on_rib and yl > 20 else f"แรงยกเข้าโครงที่ ±{yl:,} มม."
                               if yl > 20 else "แรงยกเข้าโครงที่กึ่งกลาง")
                            + " (ไม่พบเพลาชุดยกในแบบ) — โมเดลคิดเป็นแรงยกแนวดิ่งที่หูยกตอนเริ่มยก ถ้าเป็นกระบอกดันตรง"
                              "ให้เปลี่ยนชนิดชุดยกในฟอร์ม และใส่พิกัดยกจากผู้ผลิตชุดยก")
        # กลไกชุดยกแบบกรรไกร (รุ่น 2.38): อ่านตำแหน่งสลักจากรูกลมขวางรถของชิ้นชุดยก ตอนกระบะวางราบ
        #   แขนบน = ชิ้นที่มีรูตรงสลักหูยก และรูอื่นอีกสองตำแหน่ง (หัวเข่า กับปลายก้านกระบอก)
        #   จุดหมุนบนเฟรมล่าง = รูในหูชิ้นเล็กใต้คานยาว ที่ไม่ใช่รูของแขนบน · กระบอก = ชิ้นกลมยาววางเอียงแนวกึ่งกลาง ชี้จากจุดหมุนไปปลายก้าน
        mech_note = ""
        if got_p and got_h and lf.get("type") == "scissor" and top_z is not None and hinge_z is not None:
            xc_ = float(lf["cyl_x"])
            near_ = lambda a, b: abs(a[0] - b[0]) <= 8 and abs(a[1] - b[1]) <= 8
            hol = []                                 # (x, z, ชิ้น)
            for s in solids:
                if s["role"] not in ("sub", "other") or s["z"][1] > 60 or max(abs(s["y"][0]), abs(s["y"][1])) >= ry0:
                    continue
                for c, dia in _holes(s["raw"], ax_y):
                    if 18 <= dia <= 90 and rx0 - 200 < xm_of(c) < lf["hinge_x"] - 200:
                        hol.append((xm_of(c), zm_of(c), s, float(dia)))
            arms = [s for s in solids if any(q[2] is s and near_(q, (xc_, top_z)) for q in hol) and s["x"][1] - s["x"][0] > 320]
            cand = []                                # ตำแหน่งรูอื่นบนแขนบน ที่มีในแขนอย่างน้อยสองแผ่น
            for q in hol:
                if any(q[2] is s for s in arms) and not near_(q, (xc_, top_z)) and not any(near_(q, v) for v in cand):
                    if sum(1 for s in arms if any(w[2] is s and near_(w, q) for w in hol)) >= min(2, len(arms)):
                        cand.append((q[0], q[1]))
            base = []                                # รูในหูชิ้นเล็ก (ไม่ใช่แขน) ทั้งสองฝั่งของกึ่งกลาง ต่ำกว่าท้องคานยาว
            for q in hol:
                s = q[2]
                if s["x"][1] - s["x"][0] <= 320 and q[1] < rbot - 20 and not near_(q, (xc_, top_z)) and not any(near_(q, v) for v in cand + base):
                    side = {(-1 if yc(w[2]) < 0 else 1) for w in hol if near_(w, q) and w[2]["x"][1] - w[2]["x"][0] <= 320}
                    if len(side) == 2:
                        base.append((q[0], q[1]))
            cyl = None                               # กระบอก: ชิ้นกลม (กว้างตามขวาง ≈ เส้นผ่านศูนย์กลาง) ยาวตามรถ แนวกึ่งกลาง
            for s in solids:
                if s["role"] != "sub":
                    continue
                dy, dx_ = s["y"][1] - s["y"][0], s["x"][1] - s["x"][0]
                if (s["raw"].get("ncurved") and abs(yc(s)) <= 60 and 50 <= dy <= 220 and dx_ >= 250
                        and dx_ > 2.5 * dy and (cyl is None or dx_ > cyl["x"][1] - cyl["x"][0])):
                    cyl = s
            if len(cand) == 2 and base and cyl is not None:
                dy, Lx, Lz = cyl["y"][1] - cyl["y"][0], cyl["x"][1] - cyl["x"][0], cyl["z"][1] - cyl["z"][0]
                # มุมเอียงของแกนกระบอกจากกรอบของชิ้น: Lx = ℓ·cos + d·sin · Lz = ℓ·sin + d·cos
                th = min((abs((Lx - dy * math.sin(a)) * math.tan(a) + dy * math.cos(a) - Lz), a)
                         for a in (math.radians(v / 4) for v in range(0, 281)))[1]
                cx_, cz_ = (cyl["x"][0] + cyl["x"][1]) / 2, (cyl["z"][0] + cyl["z"][1]) / 2
                best = None
                for D_ in base:
                    for j, J in enumerate(cand):
                        vx, vz = J[0] - D_[0], J[1] - D_[1]
                        ln_ = math.hypot(vx, vz)
                        if ln_ < 100:
                            continue
                        dist = abs((cx_ - D_[0]) * vz - (cz_ - D_[1]) * vx) / ln_
                        ang = abs(math.degrees(math.atan2(abs(vz), abs(vx))) - math.degrees(th))
                        if dist <= 60 and ang <= 8 and (best is None or dist + 10 * ang < best[0]):
                            best = (dist + 10 * ang, D_, J, cand[1 - j])
                if best:
                    _, D_, B_, A_ = best
                    dep = lambda z: ri(-z - tf / 2)
                    mc = {"top_d": dep(top_z), "hinge_d": dep(hinge_z), "base_x": ri(D_[0]), "base_d": dep(D_[1]),
                          "knee_x": ri(A_[0]), "knee_d": dep(A_[1]), "rod_x": ri(B_[0]), "rod_d": dep(B_[1])}
                    try:
                        from ..fea import body as _body
                        hu = _body.hoist_unit({**lf, "mech": mc})
                    except ValueError:
                        hu = None
                    if hu:
                        lf["mech"] = mc
                        tube = None                  # เสื้อกระบอก = ชิ้นกลึงตัวใหญ่สุดบนแนวกระบอก · ขนาดลูกสูบ = Ø ในของเสื้อ (2.39)
                        for s in solids:
                            if s["role"] != "sub" or not s["raw"].get("ncurved"):
                                continue
                            dy2, dx2 = s["y"][1] - s["y"][0], s["x"][1] - s["x"][0]
                            if abs(yc(s)) > 60 or not 50 <= dy2 <= 220 or dx2 < 250 or dx2 <= 2.5 * dy2:
                                continue
                            tb = _turned((s["raw"].get("faces") or {}).get("pts"))
                            if tb and (tube is None or tb[0] > tube[0]):
                                tube = tb
                        if tube and tube[1]:
                            lf["bore"] = tube[1]
                        # รุ่น 2.47: ขนาดชิ้นส่วนของชุดยก (lift.parts) จากรูปชิ้นในแบบ — ใช้ตรวจกำลังและการชนระหว่างยก
                        # อ่านได้เท่าไรใส่เท่านั้น (ที่อ่านไม่ได้ปล่อยเป็นค่าตั้งต้น) · วัสดุไม่มีในแบบ ต้องกรอกเอง
                        pt_: dict = {}
                        at_ = lambda v: [q for q in hol if near_(q, v)]
                        dl = [q[3] for v in ((xc_, top_z), A_, D_) for q in at_(v)]
                        if dl:
                            pt_["pin_d"] = float(round(min(dl)))
                        dr = [q[3] for q in at_(B_)]
                        if dr and pt_.get("pin_d") and min(dr) <= 1.6 * pt_["pin_d"]:
                            pt_["pin_rod_d"] = float(round(min(dr)))
                        side_t = {}
                        for s in arms:
                            if s.get("t"):
                                side_t[yc(s) >= 0] = side_t.get(yc(s) >= 0, 0.0) + float(s["t"])
                        if side_t:
                            pt_["plate_t"] = round(min(side_t.values()), 1)
                            pt_["plate_n"] = len(side_t)
                        ed = [min(v[0] - s["x"][0], s["x"][1] - v[0], v[1] - s["z"][0], s["z"][1] - v[1])
                              for s in arms for v in ((xc_, top_z), A_, B_) if any(q[2] is s for q in at_(v))]
                        ed = [e_ for e_ in ed if e_ > 0.3 * (pt_.get("pin_d") or 20)]
                        if ed:
                            pt_["plate_e"] = float(round(min(ed)))
                        yp_ = max((max(abs(s["y"][0]), abs(s["y"][1])) for s in arms), default=0.0)
                        la_ = math.hypot(A_[0] - D_[0], A_[1] - D_[1])
                        ta_ = math.atan2(abs(A_[1] - D_[1]), abs(A_[0] - D_[0]))
                        low = [s for s in solids if s["role"] in ("sub", "other") and s.get("t") and not any(s is a_ for a_ in arms)
                               and abs(yc(s)) >= yp_ - 30 and s["y"][1] - s["y"][0] <= 90
                               and s["x"][1] - s["x"][0] >= 0.55 * la_ and s["x"][0] <= min(A_[0], D_[0]) + 0.3 * la_
                               and s["x"][1] >= max(A_[0], D_[0]) - 0.3 * la_ and s["x"][1] - s["x"][0] <= 1.2 * la_
                               and s["z"][1] <= max(A_[1], D_[1]) + 60 and s["z"][0] >= min(A_[1], D_[1]) - 60]
                        if low:
                            s = max(low, key=lambda q: q["x"][1] - q["x"][0])
                            dxs, dzs, dys = s["x"][1] - s["x"][0], s["z"][1] - s["z"][0], s["y"][1] - s["y"][0]
                            # ความลึกของหน้าตัด: กรอบของชิ้นที่เอียง = h·cos + ยาว·sin (เอียงไม่ถึง 3° ใช้ความสูงของกรอบตรง ๆ)
                            hh = dzs if ta_ < math.radians(3) else max(float(s["t"]), (dzs - dxs * math.tan(ta_)) * math.cos(ta_))
                            pt_["arm_sec"] = (f"flat {hh:.0f}x{float(s['t']):g}" if dys <= 1.5 * float(s["t"]) + 0.5
                                              else f"box {hh:.0f}x{dys:.0f}x{float(s['t']):g}")
                            pt_["arm_n"] = max(1, len({yc(q) >= 0 for q in low}))
                            yp_ = max(yp_, max(max(abs(q["y"][0]), abs(q["y"][1])) for q in low))
                        lugs_ = [q[2] for q in at_((xc_, top_z)) if not any(q[2] is a_ for a_ in arms) and q[2].get("t")
                                 and q[2]["x"][1] - q[2]["x"][0] <= 320 and q[2]["z"][1] > top_z]
                        if lugs_ and pt_.get("pin_d"):
                            s = max(lugs_, key=lambda q: q["x"][1] - q["x"][0])
                            wl = s["x"][1] - s["x"][0]
                            if wl > pt_["pin_d"] + 5:
                                pt_["lug_t"], pt_["lug_w"] = round(float(s["t"]), 1), float(round(wl))
                                pt_["lug_n"] = max(1, len({yc(q) >= 0 for q in lugs_}))
                        if tube and tube[0]:
                            pt_["cyl_od"] = float(round(tube[0]))
                        if yp_ > 30:
                            pt_["width"] = float(round(2 * yp_))
                        rp_ = (pt_.get("pin_d") or 40) / 2
                        if any(s["role"] in ("sub", "other") and s["y"][0] < -30 and s["y"][1] > 30
                               and abs((s["x"][0] + s["x"][1]) / 2 - A_[0]) <= 12 and abs((s["z"][0] + s["z"][1]) / 2 - A_[1]) <= 12
                               and s["x"][1] - s["x"][0] <= 4 * rp_ + 20 and s["z"][1] - s["z"][0] <= 4 * rp_ + 20 for s in solids):
                            pt_["knee_through"] = "yes"
                        if pt_:
                            lf["parts"] = pt_
                        mech_note = (f'กลไกชุดยกอ่านจากรูสลักในแบบ (ห่างจากหน้า / ต่ำกว่าท้องพื้น มม.): จุดหมุนบนเฟรมล่าง '
                                     f'{mc["base_x"]:,}/{mc["base_d"]:g} (โคนกระบอกและโคนแขนล่าง) · หัวเข่า {mc["knee_x"]:,}/{mc["knee_d"]:g} '
                                     f'· ปลายก้านกระบอก {mc["rod_x"]:,}/{mc["rod_d"]:g} · หูยก {lf["cyl_x"]:,}/{mc["top_d"]:g} '
                                     f'· บานพับ {lf["hinge_x"]:,}/{mc["hinge_d"]:g}')
                        warnings.append(mech_note + f' — กระบอกเอียง {hu["cyl_deg"]:.0f}° ตอนเริ่มยก แรงกระบอกที่ต้องใช้ = {hu["thrust"]:.2f} เท่าของ'
                                        'แรงยกแนวดิ่งที่หูยก · ตรวจว่าแต่ละจุดตรงกับของจริง '
                                        + (f'· ขนาดลูกสูบ Ø{lf["bore"]:g} มม. อ่านจาก Ø ในของเสื้อกระบอกในแบบ — ใส่ความดันใช้งานของชุดไฮดรอลิกในฟอร์ม'
                                           if lf.get("bore") else 'แล้วใส่ขนาดลูกสูบและความดันใช้งานในฟอร์ม'))
            if not mech_note:
                warnings.append("อ่านกลไกชุดยก (จุดหมุนบนเฟรมล่าง หัวเข่า ปลายก้านกระบอก) จากแบบไม่ครบ — ถ้าต้องการคิดแรงกระบอกและแรงในแขน "
                                "ให้กรอกตำแหน่งสลักในฟอร์ม หมวดกลไกชุดยก")
        if not (got_h and got_p):
            miss = " และ".join(n for n, g in (("บานพับท้าย", got_h), ("จุดยก", got_p)) if not g)
            warnings.append(f"ตำแหน่ง{miss}อ่านจากแบบไม่ได้ — ใส่ค่าประมาณไว้ แก้ให้ตรงตำแหน่งจริง")
        if got_p:
            assume(f'ชุดยกดั้มพ์: จุดยกที่ {lf["cyl_x"]:,} มม. อ่านจากตำแหน่งเพลา/หูยกในแบบตอนกระบะวางราบ (แบบชุดยกมักวางคร่าว ๆ) '
                   f'และพิกัดน้ำหนักบรรทุกของชุดยก {lf.get("rated_kg") or 0:,.0f} กก. เป็นค่าตั้งต้น — ตรวจกับของจริงและข้อมูลผู้ผลิตชุดยก',
                   "lift.cyl_x", "lift.cyl_y", "lift.rated_kg", *(() if got_h else ("lift.hinge_x",)))
            if mech_note:
                assume(mech_note + " — อ่านจากแบบตอนกระบะวางราบ ตรวจกับของจริง · "
                       + (f'ขนาดลูกสูบ Ø{lf["bore"]:g} มม. อ่านจาก Ø ในของเสื้อกระบอกในแบบ (ตรวจกับป้ายกระบอก) · ความดันใช้งานยังไม่ได้กรอก'
                          if lf.get("bore") else "ขนาดลูกสูบและความดันใช้งานยังไม่ได้กรอก"),
                       *(f"lift.mech.{k}" for k in lf["mech"]), *(("lift.bore",) if lf.get("bore") else ()))
                if lf.get("parts"):
                    from ..fea.body import HOIST_PART_LABEL as _hpl, HOIST_PART_NEED as _hpn
                    pp = lf["parts"]
                    miss_ = [_hpl[k] for k in _hpn if k not in pp]
                    assume("ขนาดชิ้นส่วนของชุดยกอ่านจากรูปชิ้นในแบบ: "
                           + " · ".join(f"{_hpl[k].split(' (yes')[0]} {'ใช่' if pp[k] == 'yes' else (f'{pp[k]:g}' if isinstance(pp[k], float) else pp[k])}" for k in pp)
                           + " — Ø สลักอ่านจากรูที่เล็กที่สุดตรงจุดนั้น ความหนาแผ่นแขนบนรวมแผ่นประกบที่ซ้อนกันข้างเดียวกัน ตรวจกับของจริง"
                           + (" · ยังต้องกรอกเอง (ไม่มีในแบบ): " + " / ".join(miss_) if miss_ else ""),
                           *(f"lift.parts.{k}" for k in pp))
        else:
            assume(f'ชุดยกดั้มพ์: {"" if got_h else f"""บานพับที่ {lf["hinge_x"]:,} """}หัวกระบอกที่ {lf["cyl_x"]:,} มม. คานรับหัวกระบอก {lf.get("cyl_sec") or "ไม่มี"} '
                   f'กระบอกรับได้ {lf.get("cyl_cap_kg", 0):,.0f} กก. เป็นค่าตั้งต้น ไม่ได้อ่านจากแบบ',
                   *(() if got_h else ("lift.hinge_x",)), "lift.cyl_x", "lift.cyl_y", "lift.cyl_sec", "lift.cyl_angle", "lift.cyl_cap_kg")
        # เฟรมล่าง: คานยาวคู่ที่อยู่ใต้คานยาวของกระบะ = ช่วงที่กระบะนั่งตอนวิ่ง
        subs = role("sub")
        if dumpy and subs:
            under = [s for s in subs if s["x"][1] - s["x"][0] >= 0.4 * L and abs(abs(yc(s)) - ry0) <= hw + 60
                     and s["y"][1] - s["y"][0] <= 320 and s["z"][1] >= rbot - 40]
            if len(under) >= 2:
                sx0, sx1 = max(rx0, min(s["x"][0] for s in under)), min(rx1, max(s["x"][1] for s in under))
                sx0, sx1 = (rx0 if sx0 - rx0 <= 10 else sx0), (rx1 if rx1 - sx1 <= 10 else sx1)
                if sx1 - sx0 >= 0.3 * L:
                    spec["sub"] = {"x0": ri(sx0), "x1": ri(sx1)}
            sub_kg = ri(sum(_mass(s) for s in subs))
            warnings.append(f"เฟรมล่าง ชุดยก และชิ้นใต้กระบะ {len(subs):,} ชิ้น หนัก {sub_kg:,} กก. ไม่ยกไปกับกระบะ — ไม่นับเป็นน้ำหนักกระบะ "
                            + (f"กระบะนั่งบนเฟรมล่างช่วง {spec['sub']['x0']:,}–{spec['sub']['x1']:,} มม. ตอนวิ่ง " if spec.get("sub") else "")
                            + "· รุ่นนี้ยังไม่ตรวจกำลังของเฟรมล่างและสลักบานพับ (ชิ้นส่วนชุดยกตรวจอย่างง่ายจากขนาดที่กรอก)")
            if sub_kg > 0 and not (spec.get("vehicle") or {}).get("kit_kg"):
                spec["vehicle"] = {**(spec.get("vehicle") or {}), "kit_kg": sub_kg}
                warnings.append(f"ใส่น้ำหนักเฟรมล่างและชุดยก {sub_kg:,} กก. ไว้ในข้อมูลรถ ช่อง \"เฟรมล่าง+ชุดไฮดรอลิก\" (ใช้ตอนตรวจน้ำหนักลงเพลา)")
    elif kind == "trailer":
        spec["tow"] = {**spec["tow"], "axle_x": ri(L * 0.52), "attach_x": ri(min(700, L * 0.15))}
        half = spec["payload_kg"] / 2
        spec["pallets"] = [{"kg": half, "x": ri(L * 0.25), "a": 1200, "b": 1000},
                           {"kg": half, "x": ri(L * 0.75), "a": 1200, "b": 1000}]
        guess = []
        # เพลา: อ่านจากล้อในแบบ (ชิ้นกลมตั้งอยู่ข้างหรือใต้ตู้) · แบบไม่มีหูแหนบ จึงคิดจุดรับแหนบที่แนวเพลา
        axles: list[float] = []
        wheels: list[tuple] = []                              # (x ศูนย์, ขนาดวง, หน้ากว้าง, ห่างแนวกลาง, z ศูนย์) ใช้วาดชุดเพลาให้ตรงล้อในแบบ
        for s_ in solids:
            fc = s_["raw"].get("faces")                       # ชิ้นกลมมีจุดยอดแค่ที่ตะเข็บ — กรอบจริงต้องวัดจากผิว
            if s_["role"] == "floor" or not s_["raw"].get("ncurved") or fc is None or not len(fc["pts"]):
                continue
            bx = {"lo": fc["pts"].min(axis=0), "hi": fc["pts"].max(axis=0)}
            (x0, x1), (z0, z1) = x_of(bx), z_of(bx)
            dia, wid = x1 - x0, float(bx["hi"][ax_y] - bx["lo"][ax_y])
            yc = float(bx["hi"][ax_y] + bx["lo"][ax_y]) / 2 - y_mid
            nm = (s_["name"] or "").lower()
            if (400 <= dia <= 1400 and abs(dia - (z1 - z0)) <= 0.06 * dia and wid <= 0.7 * dia and z1 < 150
                    and (any(w in nm for w in WHEEL_WORDS) or abs(yc) > 0.35 * W)):
                cx = (x0 + x1) / 2
                if 0 < cx < L:
                    s_["view"] = "wheel"                      # ภาพ 3 มิติ: วาดเป็นยางสีเข้ม อยู่กลุ่มเดียวกับเพลาและแหนบ
                    wheels.append((cx, dia, wid, abs(yc), (z0 + z1) / 2))
                    if not any(abs(cx - a_) < 80 for a_ in axles):
                        axles.append(cx)
        if axles:
            axles.sort()
            # เพลา (แท่งกลมตามขวางใต้ตู้ที่แนวล้อ): เป็นน้ำหนักใต้แหนบเหมือนล้อ ไม่นับเป็นน้ำหนักโครง (2.12)
            for s_ in solids:
                ext = s_["hi"] - s_["lo"]
                cx = (s_["x"][0] + s_["x"][1]) / 2 if "x" in s_ else None
                if (s_["role"] in ("other", "long") and s_["raw"].get("ncurved") and cx is not None
                        and ext[ax_y] >= 0.5 * W and ext[ax_x] <= 200 and any(abs(cx - a_) <= 150 for a_ in axles)):
                    s_["view"] = "wheel"
            spec["tow"]["axle_x"] = ri((axles[0] + axles[-1]) / 2)
            med = lambda k: float(np.median([w_[k] for w_ in wheels]))
            spec["tow"]["wheels"] = {"x": [ri(a_) for a_ in axles], "r": ri(med(1) / 2), "w": ri(med(2)),
                                     "y": ri(med(3)), "z": ri(med(4))}
            warnings.append(f"ตำแหน่งเพลาอ่านจากล้อในแบบ: {len(axles)} เพลาที่ {' · '.join(f'{ri(a_):,}' for a_ in axles)} มม. จากหน้าตู้")
            if len(axles) >= 2:
                # เพลาคู่แหนบแผ่น: หูหน้า · โตงเตงกลาง · หูหลัง — แบบไม่มีหูแหนบ จึงประมาณระยะหูจากระยะเพลา (แบบจริงของ RRS: หู ±870 เพลาห่างกัน 955)
                spec["tow"].update({"equalizer": True, "hanger_dx": ri((axles[-1] - axles[0]) * 0.9)})
                assume(f'หูแหนบ: ไม่พบในแบบ — คิดเป็นเพลาคู่มีโตงเตง ศูนย์โตงเตงที่ {spec["tow"]["axle_x"]:,} มม. หูหน้า-หลังห่างศูนย์ '
                       f'±{spec["tow"]["hanger_dx"]:,} มม. (ประมาณจากระยะเพลา) ใส่ระยะจริงจากแบบ', "tow.axle_x", "tow.hanger_dx", "tow.equalizer")
            else:
                spec["tow"].update({"equalizer": False, "hanger_dx": 0})
                assume(f'หูแหนบ: ไม่พบในแบบ — คิดจุดรับแหนบที่แนวเพลา {spec["tow"]["axle_x"]:,} มม. ใส่ระยะหูแหนบหน้า-หลังจริง',
                       "tow.hanger_dx")
        else:
            guess.append("ชุดเพลา")
            assume(f'ชุดเพลา: ไม่พบล้อในแบบ — ศูนย์เพลาที่ {spec["tow"]["axle_x"]:,} มม. เป็นค่าประมาณ', "tow.axle_x", "tow.hanger_dx")
        # คันลาก: ชิ้นใต้พื้นที่ยื่นเลยหน้าตู้ · หัวลาก = ปลายหน้าสุด · จุดยึด = ปลายที่สอดใต้ตู้
        bars = [s_ for s_ in solids if s_["role"] != "floor" and s_["x"][0] < -400 and s_["z"][1] < 100]
        if bars:
            arms = [s_ for s_ in bars if s_["x"][1] > 50]
            for s_ in bars:
                s_["view"] = "drawbar"                        # ภาพ 3 มิติ: ลงสีผลของคันลากบนชิ้นจริง
            spec["tow"]["coupling_x"] = ri(min(s_["x"][0] for s_ in bars))
            if arms:
                spec["tow"]["attach_x"] = ri(min(max(s_["x"][1] for s_ in arms), 0.4 * L))
            mid_bar = [s_ for s_ in bars if abs(s_["y"][0] + s_["y"][1]) < 120 and s_["y"][1] - s_["y"][0] < 160 and s_["x"][1] > 50]
            spec["tow"]["tongue"] = bool(mid_bar)
            read, todo = [], []
            # คานกลางคันลาก (ตรงตามยาว): อ่านหน้าตัดและการวาง (เช่น เหล็กกล่องวางนอน) จากผนังจริง (2.12)
            if mid_bar:
                tb = max(mid_bar, key=lambda q: q["x"][1] - q["x"][0])
                ts = _section(tb, ax_x, ax_y, up, up_sign)["sec"] if tb["t"] else ""
                if ts.split(" ")[0] in ("box", "channel", "hat", "pipe", "c", "angle"):
                    spec["tow"]["tongue_sec"] = ts
                    read.append(f"คานกลางคันลาก {ts}")
                else:
                    todo.append("tow.tongue_sec")
            # แขนคันลาก (วางเฉียง): อ่านได้ความสูงและความหนาผนัง ความกว้างยังเป็นค่าตั้งต้น
            side_arms = [q for q in arms if q not in mid_bar]
            # แขนที่หักมุมเข้าแนบใต้คานยาว (รุ่น 2.30): จุดยอดของแขนที่อยู่บนแนวคานยาวกินระยะตามยาวตั้งแต่จุดหักถึงปลายแขน
            ry_ = float((spec.get("rails") or {}).get("spacing") or 0) / 2
            laps = []
            for q in side_arms if ry_ > 0 else ():
                P_ = np.asarray(q["raw"].get("pts") if q["raw"].get("pts") is not None else [], float)
                if P_.ndim != 2 or len(P_) < 8:
                    continue
                xm = (P_[:, ax_x] - flo[ax_x]) if front_low else (fhi[ax_x] - P_[:, ax_x])
                on = np.sort(xm[np.abs(np.abs(P_[:, ax_y] - y_mid) - ry_) <= 45.0])
                if len(on) >= 8 and on[-1] - on[0] >= 250:
                    first = on[on <= on[0] + 250.0]
                    laps.append(float((first[0] + first[-1]) / 2))
            if len(laps) >= 2 and max(laps) - min(laps) <= 120:
                spec["tow"]["lap_x"] = ri(sum(laps) / len(laps))
            d0 = sx.parse(spec["tow"]["drawbar"])
            if side_arms and all(q["t"] for q in side_arms):
                ha = float(np.median([q["dz"] for q in side_arms]))
                ta = float(np.median([q["t"] for q in side_arms]))
                if ta * 2.05 < min(ha, d0.b):
                    tta = _r(ta) if abs(ta * 2 - round(ta * 2)) < 0.11 else f"{ta:g}"
                    spec["tow"]["drawbar"] = f"box {_r(ha)}x{d0.b:g}x{tta}"
                    read.append(f"แขนคันลากสูง {_r(ha)} หนา {tta} มม.")
                todo.append("tow.drawbar")
            else:
                todo.append("tow.drawbar")
            # คานรับปลายคันลาก: คานขวางใต้คานยาวที่อยู่ท้ายสุดในช่วงปลายแขน → หน้าตัดและตำแหน่งยึดจริง
            if arms:
                xe = max(q["x"][1] for q in arms)
                recv = [q for q in parts if q["role"] == "mount" and q["sec"] and xe - 150 <= (q["x"][0] + q["x"][1]) / 2 <= xe + 50]
                if recv:
                    rc = max(recv, key=lambda q: q["x"][0])
                    rc["tow"] = True
                    spec["tow"]["cross"] = rc["sec"]
                    spec["tow"]["attach_x"] = ri(min((rc["x"][0] + rc["x"][1]) / 2, 0.4 * L))
                    # คานรับปลายคันลากอยู่ใต้คานขวางล่างพอดี (ห่างกันไม่กี่มิลลิเมตร) = ตำแหน่งเดียวกัน ไม่ให้เกิดแถบตารางแคบ
                    near = [float(v) for v in ((spec.get("lower") or {}).get("x") or []) if 0 < abs(float(v) - spec["tow"]["attach_x"]) <= 10]
                    if near:
                        spec["tow"]["attach_x"] = ri(min(near, key=lambda v: abs(v - spec["tow"]["attach_x"])))
                    read.append(f"คานรับปลายคันลาก {rc['sec']} ที่ {spec['tow']['attach_x']:,} มม.")
                    more = [q for q in parts if q["role"] == "mount" and not q.get("tow") and xe - 150 <= (q["x"][0] + q["x"][1]) / 2 < xe + 50]
                    if more:
                        warnings.append(f"คานขวางรับคันลากในแบบมี {len(more) + 1} ตัว — โมเดลใส่ได้ตัวเดียว (ตัวท้ายที่ {spec['tow']['attach_x']:,} มม.) "
                                        f"ตัวอื่นคิดเป็นน้ำหนัก")
                else:
                    todo.append("tow.cross")
            lp = spec["tow"].get("lap_x")
            if lp is not None and not (spec["tow"]["coupling_x"] < lp < spec["tow"].get("attach_x", 0)):
                spec["tow"].pop("lap_x")
            elif lp is not None:
                read.append(f"แขนคันลากหักมุมเข้าแนบใต้คานยาวที่ {lp:,} มม. แล้วแนบถึงจุดยึดปลาย")
            _tow_frame(spec, solids, parts, arms, mid_bar, side_arms, (ax_x, ax_y, up, up_sign), L, read, warnings)
            warnings.append(f"หัวลากและคันลากอ่านจากแบบ: หัวลากอยู่หน้าตู้ {-spec['tow']['coupling_x']:,} มม. คันลากยึดถึง "
                            f"{spec['tow']['attach_x']:,} มม." + (f" · {' · '.join(read)}" if read else "")
                            + (" — ตรวจหน้าตัดคันลากให้ตรงแบบ" if todo else ""))
            if todo:
                assume(f'หน้าตัดคันลาก ({spec["tow"]["drawbar"]} — ความกว้างแขนเป็นค่าตั้งต้น เพราะแขนวางเฉียง) '
                       f'คานกลาง ({spec["tow"].get("tongue_sec") or spec["tow"]["drawbar"]}) และคานรับปลายคันลาก ({spec["tow"].get("cross") or "ไม่มี"}) '
                       f'ยังไม่ได้อ่านจากแบบครบ — ตรวจกับแบบ', *todo)
        else:
            guess.append("หัวลากและคันลาก")
            assume("หัวลากและคันลาก: ไม่พบในแบบ — ตำแหน่งและหน้าตัดเป็นค่าประมาณ",
                   "tow.coupling_x", "tow.attach_x", "tow.drawbar", "tow.cross", "tow.tongue")
        if guess:
            warnings.append(f"ตำแหน่ง{' '.join(guess)}อ่านจากแบบไม่ได้ — ใส่ค่าประมาณไว้ แก้ให้ตรงตำแหน่งจริง")

    # ---- น้ำหนักส่วนที่ไม่อยู่ในโมเดล (2.12): คิดหลังรู้ว่าชิ้นไหนเป็นคันลาก ล้อ เพลา จึงไม่นับซ้ำ
    # = ชิ้นที่ไม่ได้เป็นโครงสร้าง + ส่วนต่างของแต่ละกลุ่ม (ชิ้นในแบบหนักกว่าคานในโมเดล เช่น ชิ้นขนาดอื่นในกลุ่ม ลายพื้น) ไม่ติดลบ
    extra, mass_info = _reconcile(spec, solids, kind, warnings)
    spec["extra_kg"] = ri(extra)
    zn = mass_info.get("zones") or {}
    if kind == "dump" and any(k != "mid" for k in zn):
        # ดั้มพ์ (2.36): ชิ้นประกอบหน้า ท้าย และข้างกระบะ (แผงหน้า โครงตาข่าย เสา กล่องไฟ) วางเป็นน้ำหนักตรงขอบที่ยึดจริง
        # ไม่แผ่ทั่วพื้น — ตำแหน่งน้ำหนักเปลี่ยนแรงที่บานพับและจุดยกตอนยก
        items = []
        for k, lab in (("front", "ชิ้นประกอบหน้ากระบะในแบบ (แผงหน้า แผงกันห้องโดยสาร)"),
                       ("sides", "ชิ้นประกอบข้างกระบะในแบบ (เสา โครงเหนือฝา กันชนข้าง)"),
                       ("rear", "ชิ้นประกอบท้ายกระบะในแบบ (เสาท้าย กล่องไฟ)")):
            if zn.get(k) and zn[k][0] >= 0.5:
                it = {"kg": ri(zn[k][0]), "x0": 0, "x1": ri(L), "at": k, "label": lab, "src": "cad"}
                if k == "sides" and zn[k][2] - zn[k][1] >= 100:
                    it.update({"x0": ri(zn[k][1]), "x1": ri(zn[k][2])})
                items.append(it)
        if items:
            spec["extra_items"] = items
            spec["extra_kg"] = max(0, ri(extra - sum(it["kg"] for it in items)))
            spec["extra_at"] = "rails" if dumpy else spec.get("extra_at")
            warnings.append("น้ำหนักชิ้นประกอบในแบบวางตามตำแหน่งที่ยึดจริง: " + " · ".join(
                "{} {:,} กก.".format({"front": "ขอบหน้า", "sides": "ขอบซ้าย-ขวา", "rear": "ขอบท้าย"}[it["at"]], it["kg"]) for it in items)
                + f" · ที่เหลือ {spec['extra_kg']:,} กก. " + ("ตามแนวคานยาว" if dumpy else "แผ่ทั่วพื้น"))
    if box:
        # ตู้จากแบบ (2.13): น้ำหนักทั้งตู้เป็นรายการแยก วางรอบขอบพื้น (ผนังยืนบนขอบพื้น หลังคาถ่ายลงผนัง) — ไม่นับซ้ำกับ extra_kg
        # ขั้นนี้ตู้ยังไม่ช่วยรับแรง: โครงล่างรับน้ำหนักตู้ทั้งหมด ผลของโครงล่างจึงเป็นขอบบน (ของจริงผนังตู้ช่วยให้แข็งขึ้น)
        box["kg"] = ri(mass_info["box_kg"])
        box_struct = _box_struct(box, kind, L, warnings)
        spec["box"] = box
        spec["extra_items"] = [{"kg": box["kg"], "x0": 0, "x1": ri(L), "at": "ring", "label": BOX_LABEL, "src": "box"}]
        warnings.append(f"พบตู้ในแบบ {box['n']:,} ชิ้น หนัก {box['kg']:,} กก.: สูงภายใน {box['h']:,} มม. · ผิวผนังหนา {box['skin_t']} มม."
                        + (f" · หลังคาหนา {box['roof_t']} มม." if box.get("roof_t") else "")
                        + (f" · เสา/เหล็กเสริมผนัง {box['post']}" + (f" ห่างกันราว {box['pitch']:,} มม." if box.get("pitch") else "")
                           if box.get("post") else "")
                        + (f" · ขอบบนผนัง {box['top']}" if box.get("top") else "")
                        + (" — ผนังข้างเป็นโครงสร้างในโมเดล: ตัดสินที่เสา + ขอบบน (ไม่คิดแผ่นผนัง ปลอดภัยไว้ก่อน) "
                           "และแสดงขอบเขตเมื่อแผ่นผนังช่วยรับเต็มที่ ปรับเทียบได้จากท้ายตกที่วัด "
                           "· น้ำหนักส่วนที่เหลือ (หลังคา ผนังหน้า-ท้าย ประตู) วางรอบขอบพื้น" if box_struct
                           else " — ตอนนี้คิดตู้เป็นน้ำหนักวางรอบขอบพื้นอย่างเดียว ยังไม่คิดให้ผนังตู้ช่วยรับแรง "
                                "ผลของโครงล่างจึงเป็นค่าขอบบน (ของจริงแอ่นและเค้นน้อยกว่านี้)"))
    if kind == "trailer":
        walls = bool(box) or any(s["z"][1] > 300 for s in solids
                                 if s["role"] not in ("floor", "skip") and "z" in s and s.get("view") != "wheel")
        un = float(spec.get("unsprung_kg") or 0)
        if not walls:
            warnings.append(f"ในแบบไม่มีผนัง หลังคา ประตูตู้ (มีแต่โครงล่าง) — น้ำหนักหางเปล่าที่คำนวณจึงต่ำกว่าของจริง "
                            f"ต้องชั่งหางจริงแล้วใส่ \"น้ำหนักส่วนที่ไม่อยู่ในโมเดล\" ข้อกำหนดน้ำหนักรวมและน้ำหนักหางเปล่ายังเชื่อไม่ได้")
            assume(f"น้ำหนักตู้ ผนัง หลังคา ประตู ไฟ สี ไม่อยู่ในแบบ — ตอนนี้คิดแค่ชิ้นที่มีในแบบ {spec['extra_kg']:,} กก. "
                   f"และล้อ เพลา แหนบ {un:,.0f} กก. ตามค่าตั้งต้น ชั่งหางจริงแล้วใส่น้ำหนักให้ครบ", "extra_kg", "unsprung_kg")
        else:
            assume(f"ล้อ เพลา แหนบ คิด {un:,.0f} กก. ตามค่าตั้งต้น (ล้อในแบบเป็นรูปทรง ไม่ใช่น้ำหนักจริง) — ใส่ค่าที่ชั่งได้",
                   "unsprung_kg")
    if not front_known:
        warnings.append("ดูไม่ออกว่าด้านไหนเป็นหน้ากระบะ — ถ้าตำแหน่งกลับหน้าหลัง ให้กด \"สลับหน้า-ท้าย\"")
    used_sec = {v for grp in (spec.get("cross"), spec.get("rails"), spec.get("spine"), spec.get("inner"), spec.get("lower"), spec.get("edge")) if grp
                for k, v in grp.items() if k in ("sec", "front", "rear")}
    for sec in sorted(used_sec):                             # หมายเหตุของชิ้นที่ยาวที่สุดในแต่ละหน้าตัด
        rep = max((s for s in parts if s["sec"] == sec and s["role"] != "mount"),
                  key=lambda s: float((s["hi"] - s["lo"]).max()), default=None)
        if rep and rep["note"]:
            warnings.append(f'{ROLE_LABEL[rep["role"]]} {sec}: {rep["note"]}')
    if tf < 2.0:
        warnings.append(f"แผ่นพื้นในแบบหนา {tf:g} มม. — ถ้าของจริงใช้แผ่นหนากว่านี้ ให้แก้ความหนาในฟอร์ม")
    warnings.append("วัสดุไม่ได้ระบุในไฟล์แบบ จึงตั้งเป็น SS400 ทุกชิ้น")
    assume(f'น้ำหนักบรรทุกพิกัด {spec["payload_kg"]:,.0f} กก. เป็นค่าตั้งต้นของชนิดงาน — ใส่น้ำหนักที่จะใช้จริง', "payload_kg")
    spec["assumed"] = assumed
    for k in [k for k, v in spec.items() if v is None and not (kind == "dump" and k == "front")]:
        spec.pop(k)

    # ---- 6. ตารางสรุปให้ผู้ใช้ตรวจ
    order = {r: i for i, r in enumerate(ROLE_LABEL)}
    groups: dict = {}
    for s in solids:
        if s["role"] == "skip":
            continue
        key = (s["role"], s["sec"] or "", s["name"] if s["role"] == "other" else "")
        ext = np.sort(s["hi"] - s["lo"])[::-1]
        g = groups.setdefault(key, {"role": s["role"], "label": ROLE_LABEL[s["role"]], "sec": s["sec"], "n": 0,
                                    "kg": 0.0, "names": [], "x": [], "note": s["note"],
                                    "size": " × ".join(f"{v:,.0f}" if v >= 10 else f"{v:g}" for v in np.round(ext, 1))})
        g["n"] += 1
        g["kg"] += _mass(s)
        if s["name"] and s["name"] not in g["names"] and len(g["names"]) < 3:
            g["names"].append(s["name"])
        if s["role"] in ("cross", "mount", "lower"):
            g["x"].append(ri((s["x"][0] + s["x"][1]) / 2))
    summary = sorted(groups.values(), key=lambda g: (order.get(g["role"], 99), -g["kg"]))
    for g in summary:
        g["kg"], g["x"] = round(g["kg"], 1), sorted(g["x"])
    structure = [g for g in summary if g["role"] not in ("other", "long")]          # ตู้แสดงเป็นแถวหนึ่งในตาราง แต่ไม่นับเป็นโครงสร้าง
    rest = [g for g in summary if g["role"] in ("other", "long")]
    for g in rest:                                           # แท่งตันขนาดใหญ่มักเป็นรูปย่อของเหล็กรูปพรรณ — น้ำหนักตามแบบจะเกินจริง
        dims = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", g["sec"] or "")]
        if g["role"] == "long" and (g["sec"] or "").startswith("flat") and len(dims) >= 2 and min(dims) >= 20 and g["kg"] >= 60:
            warnings.append(f"ชิ้น \"{g['names'][0] if g['names'] else 'คานตามยาว'}\" ({g['n']} ชิ้น) ในแบบเป็นแท่งตัน "
                            f"{dims[0]:g} × {dims[1]:g} มม. จึงคิดน้ำหนัก {g['kg']:,.0f} กก. — ถ้าของจริงเป็นเหล็กกล่องหรือเหล็กรูปพรรณ "
                            f"น้ำหนักจริงจะน้อยกว่านี้ ให้ลดค่า \"น้ำหนักส่วนที่ไม่อยู่ในโมเดล\" ในฟอร์ม")
    sec_names = {}
    for g in structure:                                      # ชื่อหน้าตัดภาษาไทย ให้ผู้ใช้อ่านง่ายกว่ารหัส
        try:
            sec_names[g["sec"]] = sx.parse(g["sec"]).name if g["sec"] else ""
        except ValueError:
            pass
    # ---- 7. รูปทรงจริงสำหรับภาพ 3 มิติ (เมื่ออ่านไฟล์แบบพร้อมผิว)
    view = None
    if any("faces" in s["raw"] for s in solids):
        from . import mesh
        A, b = mesh.transform(ax_x, ax_y, up, front_low, up_sign, float(flo[ax_x]), float(fhi[ax_x]), float(y_mid), level)
        try:
            view = mesh.build(solids, A, b)
        except (KeyError, IndexError, ValueError, TypeError, ZeroDivisionError):
            view = None                         # ภาพเป็นของแถม — เตรียมไม่ได้ก็ยังใช้ค่าโครงสร้างได้
        if view:
            view.update({"L": round(L, 1), "W": round(W, 1), "tf": round(tf, 2)})
    return {"spec": spec, "groups": structure, "others": rest[:40], "warnings": warnings, "sec_names": sec_names,
            "mesh": view,
            "info": {"solids": len(solids), "L": round(L, 1), "W": round(W, 1), "floor_t": round(tf, 2),
                     "up": ("+" if up_sign > 0 else "-") + "XYZ"[up], "length_axis": "XYZ"[ax_x],
                     "front_known": bool(front_known), "flip": bool(flip), "kind": kind,
                     "kind_guess": guess_kind(model), "other_kg": ri(extra), "mass": mass_info, "turned": round(turned, 2),
                     "other_n": sum(g["n"] for g in rest), "structure_n": sum(g["n"] for g in structure if g["role"] != "box"),
                     "box_n": sum(g["n"] for g in structure if g["role"] == "box"),
                     "solid": {"n": len(solid_bars), "t": float(solid_t) if solid_t else None,
                               "names": list(dict.fromkeys(s["name"] or "ไม่มีชื่อ" for s in solid_bars))[:4],
                               "size": " · ".join(dict.fromkeys(
                                   " × ".join(f"{v:g}" for v in sorted(np.round(np.sort(s["hi"] - s["lo"])[:2]), reverse=True))
                                   for s in solid_bars))} if solid_bars else None}}
