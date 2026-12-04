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
              "long": "คานตามยาวอื่น", "other": "ชิ้นส่วนอื่น (คิดเป็นน้ำหนัก)"}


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


def _section(s: dict, axis: int, lat: int, up: int) -> dict:
    """รูปหน้าตัดของชิ้นยาว: กล่อง · ตัวยู (มี/ไม่มีปีก) · ราง · C · ฉาก · แบน — คืน {"sec", "note"}

    หน้าตัดที่ไม่สมมาตรบนล่าง (ตัว Z ปีกไม่เท่า มีบ่ารับพื้น) แทนด้วยรางปีกเท่าที่โมดูลัสหน้าตัดเท่าของจริง
    เพื่อให้ความเค้นที่คำนวณได้ตรง และค่าความแข็งอยู่ด้านปลอดภัย
    """
    lo, hi = s["lo"], s["hi"]
    h, b, length = float(hi[up] - lo[up]), float(hi[lat] - lo[lat]), float(hi[axis] - lo[axis])
    t = s["t"]
    if not t or t > min(h, b) / 2.05:                        # ไม่มีผนังบาง: เหล็กแบนหรือแท่งตัน
        t2 = min(h, b)
        return {"sec": f"flat {_r(h)}x{_r(t2)}" if h >= b else f"flat {_r(b)}x{_r(t2)}@90", "note": ""}
    tt = _r(t) if abs(t * 2 - round(t * 2)) < 0.11 else f"{t:g}"
    walls = _walls(s["planes"], axis, lat, up, t, length)
    vert = [w for w in walls if w["dir"] == "v" and w["b"] - w["a"] >= 0.5 * h]
    lips = [w for w in walls if w["dir"] == "v" and 2.5 * t <= w["b"] - w["a"] < 0.5 * h]
    hz = [w for w in walls if w["dir"] == "h" and w["b"] - w["a"] >= 2.5 * t]
    if len(vert) >= 2:
        p1, p2 = min(w["pos"] for w in vert), max(w["pos"] for w in vert)
        bw = p2 - p1 + t
        close = [w for w in hz if w["a"] <= p1 + 3 * t and w["b"] >= p2 - 3 * t]
        if len(close) >= 2 and max(w["pos"] for w in close) - min(w["pos"] for w in close) >= 0.5 * h:
            return {"sec": f"box {_r(h)}x{_r(bw)}x{tt}", "note": ""}
        fl = (b - bw) / 2
        outside = [w for w in hz if w["a"] < p1 - 1.5 * t or w["b"] > p2 + 1.5 * t]
        note = "" if close else "ไม่พบแผ่นปิดระหว่างเอวสองข้าง คิดเป็นตัวยู — ตรวจกับแบบ"
        if fl > 1.5 * t and outside:
            return {"sec": f"hat {_r(h)}x{_r(bw)}x{tt}x{_r(fl)}", "note": note}
        return {"sec": f"hat {_r(h)}x{_r(bw)}x{tt}", "note": note}
    if len(vert) == 1:
        pw = vert[0]["pos"]
        flanges = []
        for edge_pos in (lo[up], hi[up]):
            grp = [w for w in hz if abs(w["pos"] - edge_pos) <= 0.25 * h]
            if grp:
                right, left = max(w["b"] for w in grp) - pw, pw - min(w["a"] for w in grp)
                flanges.append((max(right, left) + t / 2, 1 if right >= left else -1))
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


def _mass(s: dict) -> float:
    """มวลโดยประมาณ (กก.): ชิ้นผนังบาง = ความหนา × พื้นที่ผิวระนาบ ÷ 2 (เผื่อมุมพับ 8 %) ไม่เกินปริมาตรกรอบ"""
    if s.get("kg") is not None:                              # แท่งตันที่ผู้ใช้บอกว่าของจริงเป็นเหล็กกล่อง
        return s["kg"]
    ext = s["hi"] - s["lo"]
    t = s["t"] or _thickness(s["planes"], 1e9) or float(ext.min())
    area = float(s["planes"][:, 4].sum()) if len(s["planes"]) else 0.0
    vol_box = float(np.prod(np.maximum(ext, 0.1)))
    return min(t * area / 2 * 1.08, vol_box) * RHO


FRONT_WORDS = ("หน้า", "front", "หัว")
REAR_WORDS = ("ท้าย", "หลัง", "rear", "back", "tail")
WHEEL_WORDS = ("ล้อ", "ยาง", "wheel", "tyre", "tire")
KIND_WORDS = {"trailer": ("หางลาก", "trailer", "เพลา", "axle", "คันลาก", "drawbar"),
              "dump": ("ดั้ม", "ดัมพ์", "ดัมป์", "dump", "กระบอก", "hoist", "tipper")}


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
    solids = []
    for raw in model["solids"]:
        pts = raw["pts"]
        if len(pts) < 4:
            continue
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        solids.append({"name": raw["name"], "path": raw["path"], "lo": lo, "hi": hi, "planes": raw["planes"],
                       "t": _thickness(raw["planes"]), "role": "other", "sec": None, "note": "", "raw": raw})
    if not solids:
        raise RecognizeError("ไม่พบชิ้นงานในไฟล์")
    warnings: list[str] = []
    assumed: list[dict] = []                                 # ค่าที่ไม่ได้มาจากแบบ — หน้าจอถือว่า "ยังตรวจไม่ครบ" จนกว่าผู้ใช้จะตรวจ

    def assume(text: str, *paths: str) -> None:
        assumed.append({"t": text, "p": list(paths)})

    # ---- 1. แผ่นพื้น: แผ่นบางที่ใหญ่ที่สุด และแผ่นอื่นที่อยู่ระดับเดียวกัน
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
    area_by: dict[int, float] = {}
    for _, k, a in big:
        area_by[k] = area_by.get(k, 0.0) + a
    # แกนตั้ง = แกนที่มีแผ่นใหญ่สุด แต่ถ้าแผ่นใหญ่สุดเป็นฝาข้าง (งานดั้มพ์) ให้เลือกแกนที่แผ่นรวมกันกว้างสุด
    up = max(area_by, key=area_by.get)
    main = max((q for q in big if q[1] == up), key=lambda q: q[2])[0]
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
    if abs(tall[-1] - tall[1]) > 100:
        score += -1.0 if tall[-1] > tall[1] else 1.0
    front_known = abs(score) >= 1.0
    front_low = (score <= 0) != bool(flip)                   # หน้ากระบะอยู่ทางค่าพิกัดน้อย

    def x_of(s):
        a = (s["lo"][ax_x] - flo[ax_x]) if front_low else (fhi[ax_x] - s["hi"][ax_x])
        return float(a), float(a + s["hi"][ax_x] - s["lo"][ax_x])

    # ---- 4. จำแนกชิ้นส่วน
    gap = tf / 2 + 8.0
    for s in solids:
        if s["role"] == "floor":
            continue
        ext = s["hi"] - s["lo"]
        s["z"], s["x"] = z_of(s), x_of(s)
        s["y"] = (float(s["lo"][ax_y] - y_mid), float(s["hi"][ax_y] - y_mid))
        s["dz"] = s["z"][1] - s["z"][0]
        s["tr"] = bool(ext[ax_y] >= 0.55 * W and ext[ax_x] <= 320 and s["dz"] <= 320)       # วางขวาง
        s["lg"] = bool(ext[ax_x] >= 0.5 * L and ext[ax_y] <= 320 and s["dz"] <= 450)        # วางตามยาว
        s["touch"] = bool(-gap <= s["z"][1] <= tf / 2 + 40 and s["z"][0] <= -15)            # หลังแนบใต้พื้น
        if float(ext.max()) < 1.0:
            s["role"] = "skip"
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
    if not rails:
        rails, stacked = pair([s for s in touching if s["role"] == "other"]), False
    if not rails:                                            # ไม่มีคานยาวด้านใน: คานขอบซ้ายขวาเป็นคานหลัก
        rails = pair([s for s in touching if s["role"] == "edge"])
        if rails:
            warnings.append("ไม่พบคานยาวด้านใน จึงใช้คานขอบข้างเป็นคานยาวหลัก")
    for s in rails:
        s["role"] = "rail"
    # คานยาวอีกคู่ที่แนบใต้พื้นด้านในคานยาวหลัก = คานยาวคู่ใน (โมเดลใส่เป็นโครงสร้างได้หนึ่งคู่)
    for s in pair([s for s in touching if s["role"] == "other"]):
        s["role"] = "inner"
    for s in touching + hung:
        if s["role"] == "other":
            s["role"] = "long"
    rbot = min(s["z"][0] for s in rails) if rails else None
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
        if s["role"] in ("cross", "edge_front", "edge_rear", "mount", "lower"):
            s.update(_section(s, ax_y, ax_x, up))
        elif s["role"] in ("rail", "spine", "edge", "long", "inner"):
            s.update(_section(s, ax_x, ax_y, up))
    # คานที่วาดเป็นแท่งตัน: มักเป็นรูปย่อของเหล็กกล่อง — ผู้ใช้บอกความหนาผนังจริงได้ (solid_t)
    from ..fea import sections as sx
    solid_bars = []
    for s in parts:
        cross_like = s["role"] in ("cross", "edge_front", "edge_rear", "mount", "lower")
        if not (cross_like or s["role"] in ("rail", "spine", "edge", "long", "inner")):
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

    # ---- 5. ประกอบเป็นสเปก
    from ..fea import body
    spec = body.defaults(kind)
    if base:
        spec = body._merge(spec, {k: v for k, v in base.items() if k in ("payload_kg", "df", "vehicle", "rules")})
    ri = lambda v: int(round(float(v)))
    spec.update({"L": ri(L), "W": ri(W), "mesh": 50 if L * W < 6.5e6 else 75 if L * W < 1.3e7 else 100})
    spec["floor"] = {**spec["floor"], "t": round(tf, 2)}

    def common(items, what):
        """หน้าตัดที่พบมากที่สุดในกลุ่ม (ถ่วงด้วยความยาว) · เตือนถ้ามีหลายขนาด"""
        count: dict[str, float] = {}
        for s in items:
            count[s["sec"]] = count.get(s["sec"], 0.0) + float((s["hi"] - s["lo"]).max())
        top = max(count, key=count.get)
        if len(count) > 1:
            warnings.append(f"{what}ในแบบมี {len(count)} ขนาด ({' · '.join(count)}) — โมเดลใช้ขนาดเดียว จึงใช้ {top}")
        return top

    role = lambda r: [s for s in parts if s["role"] == r]
    mat = "SS400"
    if cross:
        xs = sorted(ri((s["x"][0] + s["x"][1]) / 2) for s in cross)
        xs = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > 20]
        gaps = [b - a for a, b in zip(xs, xs[1:])] or [400]
        spec["cross"] = {"sec": common(cross, "คานขวาง"), "x": xs, "pitch": ri(np.median(gaps)), "first": xs[0], "mat": mat}
    else:
        warnings.append("ไม่พบคานขวางใต้พื้น — ใส่ค่าตั้งต้นไว้ ตรวจและแก้ในฟอร์ม")
        assume(f'คานขวาง: ไม่พบในแบบ — หน้าตัด {spec["cross"]["sec"]} ทุก {spec["cross"]["pitch"]:g} มม. เป็นค่าตั้งต้น',
               "cross.sec", "cross.pitch", "cross.first", "cross.x")
    edge: dict = {}
    for key, r, what in (("sec", "edge", "คานขอบข้าง"), ("front", "edge_front", "คานขอบหน้า"),
                         ("rear", "edge_rear", "คานขอบท้าย")):
        if role(r):
            edge[key] = common(role(r), what)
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
    modelled = 0.0                                           # มวลของฝาที่โมเดลคิดให้แล้ว

    def panel(items, width):
        nonlocal modelled
        top = max(items, key=lambda s: s["z"][1])
        h, t = ri(top["z"][1] - tf / 2), round(float(top["t"]), 2)
        modelled += h * width * t * RHO
        return {"h": h, "t": t}
    if role("front"):
        spec["front"] = {**(spec.get("front") or {}), **panel(role("front"), W)}
    elif kind != "dump":
        spec["front"] = None
    if kind == "dump":
        if role("side"):
            spec["sides"] = {**spec["sides"], **panel(role("side"), 2 * L)}
        if role("tail"):
            spec["tail"] = {**spec["tail"], **panel(role("tail"), W)}
        sd = spec["sides"]
        if not role("side"):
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
    loose = [s for s in parts if s["role"] in ("other", "long", "mount", "front", "side", "tail")]
    extra = max(0.0, sum(_mass(s) for s in loose) - modelled)
    spec["extra_kg"] = ri(extra)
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
        spec["lift"] = {**spec["lift"], "hinge_x": ri(L * 0.94), "cyl_x": ri(L * 0.375)}
        warnings.append("ตำแหน่งบานพับท้ายและหัวกระบอกอ่านจากแบบไม่ได้ — ใส่ค่าประมาณไว้ แก้ให้ตรงตำแหน่งจริง")
        lf = spec["lift"]
        assume(f'ชุดยกดั้มพ์: บานพับที่ {lf["hinge_x"]:,} หัวกระบอกที่ {lf["cyl_x"]:,} มม. คานรับหัวกระบอก {lf.get("cyl_sec") or "ไม่มี"} '
               f'กระบอกรับได้ {lf.get("cyl_cap_kg", 0):,.0f} กก. เป็นค่าตั้งต้น ไม่ได้อ่านจากแบบ',
               "lift.hinge_x", "lift.cyl_x", "lift.cyl_y", "lift.cyl_sec", "lift.cyl_angle", "lift.cyl_cap_kg")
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
            spec["tow"]["tongue"] = any(abs(s_["y"][0] + s_["y"][1]) < 120 and s_["y"][1] - s_["y"][0] < 160 and s_["x"][1] > 50
                                        for s_ in bars)
            warnings.append(f"หัวลากและคันลากอ่านจากแบบ: หัวลากอยู่หน้าตู้ {-spec['tow']['coupling_x']:,} มม. คันลากยึดถึง "
                            f"{spec['tow']['attach_x']:,} มม. — หน้าตัดคันลากยังเป็นค่าตั้งต้น ({spec['tow']['drawbar']}) ตรวจให้ตรงแบบ")
            assume(f'หน้าตัดคันลาก ({spec["tow"]["drawbar"]}) และคานรับปลายคันลาก ({spec["tow"].get("cross") or "ไม่มี"}) '
                   f'เป็นค่าตั้งต้น ไม่ได้อ่านจากแบบ', "tow.drawbar", "tow.cross")
        else:
            guess.append("หัวลากและคันลาก")
            assume("หัวลากและคันลาก: ไม่พบในแบบ — ตำแหน่งและหน้าตัดเป็นค่าประมาณ",
                   "tow.coupling_x", "tow.attach_x", "tow.drawbar", "tow.cross", "tow.tongue")
        if guess:
            warnings.append(f"ตำแหน่ง{' '.join(guess)}อ่านจากแบบไม่ได้ — ใส่ค่าประมาณไว้ แก้ให้ตรงตำแหน่งจริง")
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
    for k in [k for k, v in spec.items() if v is None]:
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
    structure = [g for g in summary if g["role"] not in ("other", "long")]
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
                     "kind_guess": guess_kind(model), "other_kg": ri(extra),
                     "other_n": sum(g["n"] for g in rest), "structure_n": sum(g["n"] for g in structure),
                     "solid": {"n": len(solid_bars), "t": float(solid_t) if solid_t else None,
                               "names": list(dict.fromkeys(s["name"] or "ไม่มีชื่อ" for s in solid_bars))[:4],
                               "size": " · ".join(dict.fromkeys(
                                   " × ".join(f"{v:g}" for v in sorted(np.round(np.sort(s["hi"] - s["lo"])[:2]), reverse=True))
                                   for s in solid_bars))} if solid_bars else None}}
