"""ผลวัดจริงเทียบกับโมเดล และการปรับเทียบค่าที่ยังไม่รู้ (รุ่น 2.12 B1–B5)

ทุกค่าที่โปรแกรมแสดงต้องตรวจกับของที่ผลิตจริงได้: บันทึกผลวัด (ชั่ง วัดระยะยุบ Strain gauge ความหนา แรงดันกระบอก
ความเร่งขณะวิ่ง) → โปรแกรมสร้างกรณี "ทดสอบจริง" ตามที่ทดสอบ (ไม่คูณตัวคูณ จุดรองรับและของที่วางตามจริง)
→ ค่าของโมเดลที่จุดวัดเดียวกัน ในปริมาณสัมพัทธ์เดียวกับที่เครื่องมืออ่าน → ตารางเทียบ ค่าคลาด และผ่าน/ไม่ผ่านเกณฑ์ยอมรับ

เกจตั้งศูนย์ตอนยังไม่วางของ: ค่าที่อ่านได้ = (วางของ) − (ก่อนวาง) · ชั่งน้ำหนัก/แรงดันกระบอก = ค่าเต็ม (รวมน้ำหนักโครง)

การปรับเทียบ (B5): ปรับทีละเรื่อง ในช่วงที่เป็นไปได้ทางกายภาพเท่านั้น — นอกช่วง = แบบกับของจริงไม่ตรงกัน ให้ตรวจ ไม่ปรับให้ตรง
"""
from __future__ import annotations

import contextlib
import copy
import datetime as _dt
import math
import re
import time

import numpy as np

from . import body, plate_nl
from . import elements as el
from . import sections as sx
from .solver import Unstable, solve

G = body.G

TYPES = {
    "weigh_total": {"label": "ชั่งน้ำหนักรวม", "unit": "กก."},
    "weigh_ball": {"label": "ชั่งแรงกดลูกบอล (หัวลาก)", "unit": "กก."},
    "weigh_axle": {"label": "ชั่งน้ำหนักลงชุดเพลา", "unit": "กก."},
    "defl": {"label": "ระยะยุบ (ไดอัลเกจ)", "unit": "มม."},
    "level": {"label": "ระดับ (กล้องระดับ/เลเซอร์)", "unit": "มม."},
    "strain": {"label": "ความเครียด (Strain gauge)", "unit": "µε"},
    "thickness": {"label": "ความหนาเหล็ก", "unit": "มม."},
    "cyl_pressure": {"label": "แรงดันกระบอกยก (ตอนเริ่มยก)", "unit": "บาร์"},
    # รุ่น 2.62: ผลวัดของกระบะดั้มพ์และกระบะบนรถ — มุมยกสุดจริง · น้ำหนักลงเพลาของรถทั้งคัน
    "tilt_max": {"label": "มุมยกสุดของกระบะดั้มพ์", "unit": "°"},
    "weigh_front": {"label": "ชั่งเพลาหน้าของรถ (รถ + กระบะ)", "unit": "กก."},
    "weigh_rear": {"label": "ชั่งเพลาหลังของรถ (รถ + กระบะ)", "unit": "กก."},
    "weigh_vehicle": {"label": "ชั่งรถทั้งคัน (รถ + กระบะ)", "unit": "กก."},
    "accel": {"label": "ความเร่งแนวดิ่งขณะวิ่ง (99 %)", "unit": "g"},
}
REFS = {
    "ground": "เทียบพื้น/โครงวัดที่ไม่ขยับ",
    "supports": "หักการยุบของจุดรองรับแล้ว (เทียบเส้นตรงระหว่างจุดรองรับ)",
    "bay": "พื้นยุบเทียบไม้บรรทัดพาดคานขวางสองตัว",
    "tow_line": "ท้ายตกเทียบเส้นหัวลาก–เพลา",
    "mount": "คานยาวเทียบแชสซีที่จุดยึด",
}
SUPPORTS = {"rest": "บนรถ/เฟรมจริง (ตามแบบ)", "stands": "ตั้งบนขาตั้งแข็งใต้จุดยึด",
            "lift": "ยกดั้มพ์ (บานพับท้าย + หัวกระบอก)", "tow": "บนล้อตัวเอง หัวลากวางบนขาตั้ง"}
FACES = {"top": "ผิวบน", "bottom": "ผิวล่าง"}
MEMBERS = {"floor": "แผ่นพื้น", "cross": "คานขวาง", "rail": "คานยาว", "edge": "คานขอบพื้น", "spine": "คานกลาง",
           "inner": "คานยาวคู่ใน", "lower": "คานขวางล่าง", "rib": "กระดูกพื้นตามยาว", "drawbar": "คันลาก", "cyl": "คานรับหัวกระบอก",
           "side": "ฝาข้าง", "front": "หน้าโปร", "top": "ขอบบนฝา", "post": "เสาฝา",
           "box_post": "เสาผนังตู้", "box_top": "ขอบบนผนังตู้"}
# เกณฑ์ยอมรับ (แผน D6): (สัดส่วน, ค่าต่ำสุดที่ยอมคลาด) — ค่าต่ำสุดกันค่าที่วัดได้น้อยมากจนร้อยละไม่มีความหมาย
TOL = {"defl": (0.15, 0.3), "level": (0.15, 0.5), "strain": (0.15, 20.0), "strain_plate": (0.20, 20.0),
       "weigh_total": (0.02, 2.0), "weigh_axle": (0.02, 2.0), "weigh_ball": (0.0, 10.0),
       "thickness": (0.05, 0.05), "cyl_pressure": (0.15, 2.0),
       "tilt_max": (0.0, 2.0)}          # มุมยกสุด ±2° — เกณฑ์ของโปรแกรมเอง (กลไกในแบบไม่คิดระยะคลอนของสลัก)
TRUCK_W = {"weigh_front": "front", "weigh_rear": "rear", "weigh_vehicle": "total"}   # ชั่งรถทั้งคัน: ข้อมูล ไม่ตัดสิน (น้ำหนักรถเปล่าเป็นค่าที่กรอก)
TILT_BY = {"stroke": "กระบอกสุดระยะชัก", "stop": "ตัวหยุดมุมยกที่กรอกไว้", "linkage": "ชุดแขนถึงขีดก่อน"}
NEED_XY = ("defl", "level", "strain")
K_BOUNDS = (200.0, 2.0e5)            # นิวตัน/มม. ต่อจุดยึด: ยาง/แผ่นรองนิ่มสุด – เหล็กขันแน่น (เกินนี้ = ยึดแน่น)
DF_BOUNDS = (1.0, 3.0)


def mno(mid) -> str:
    return f"RRS-M-{int(mid):04d}" if mid else "ยังไม่ได้บันทึก"


def _txt(v, n=200) -> str:
    return str(v or "").strip()[:n]


_THOUSANDS = re.compile(r"^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$")


def _thou(v):
    """'1,594' (จุลภาคหลักพันแบบที่ตารางผลแสดง) → '1594' · ค่าอื่นคืนตามเดิม ('1,5' ทศนิยมจุลภาคยังไม่รับ)"""
    if isinstance(v, str):
        t = v.strip().replace(" ", "")
        if _THOUSANDS.match(t):
            return t.replace(",", "")
    return v


def _numv(v, label, lo=None, hi=None, need=True):
    """ตัวเลขที่กรอก — รับจุลภาคหลักพันแบบที่ตารางผลแสดง"""
    v = _thou(v)
    return body._num({"v": v}, "v", label, lo=lo, hi=hi, unit="", need=need)


def clean(rec: dict, spec: dict) -> dict:
    """ตรวจและจัดรูปผลวัด 1 ชุด — ผิดแล้วบอกเป็นภาษาไทยว่าช่องไหน"""
    s = body.normalize(spec)
    kind, L, W = s["kind"], s["L"], s["W"]
    rec = rec or {}
    if not isinstance(rec, dict):
        raise ValueError("ข้อมูลผลวัดไม่ถูกต้อง — กรอกผ่านแบบฟอร์มผลวัด")
    typ = rec.get("type") or "defl"
    if typ not in TYPES:
        raise ValueError(f"ไม่รู้จักชนิดการวัด '{typ}' — เลือกจากรายการ")
    date = _txt(rec.get("date"), 10)
    if not date:
        raise ValueError("ยังไม่ได้กรอกวันที่วัด")
    try:
        date = _dt.date.fromisoformat(date).isoformat()      # เก็บรูปแบบเดียว ปปปป-ดด-วว (เรียงตามวันที่ได้ถูก)
    except ValueError:
        raise ValueError(f"วันที่วัด '{date}' ต้องเป็นรูปแบบ ปปปป-ดด-วว เช่น 2026-12-01") from None
    sup = rec.get("support") or ("tow" if kind == "trailer" else "rest")
    if sup not in SUPPORTS:
        raise ValueError(f"ไม่รู้จักการรองรับตอนทดสอบ '{sup}'")
    if kind == "trailer" and sup != "tow":
        raise ValueError("หางลากทดสอบบนล้อตัวเอง หัวลากวางบนขาตั้ง (tow) เท่านั้น")
    if kind != "trailer" and sup == "tow":
        raise ValueError("ทดสอบแบบบนล้อตัวเอง (tow) ใช้กับหางลากเท่านั้น")
    if sup == "lift" and not (kind == "dump" and s.get("lift")):
        raise ValueError("ทดสอบตอนยก (lift) ใช้กับกระบะดั้มพ์ที่มีกระบอกยกเท่านั้น")
    if sup == "stands" and not (s.get("mounts") or {}).get("x"):
        raise ValueError("ตั้งบนขาตั้งใต้จุดยึด: แบบนี้ยังไม่ได้กรอกตำแหน่งจุดยึด/ฐานรอง")
    loads = []
    for i, p in enumerate(rec.get("loads") or []):
        tag = f"ของทดสอบชิ้นที่ {i + 1}: "
        kg = body._num(p, "kg", tag + "น้ำหนัก", lo=0, lo_open=True, unit="กก.", need=True)
        x = body._num(p, "x", tag + "ศูนย์ห่างจากหน้า", need=True)
        y = body._num(p, "y", tag + "ตำแหน่งตามขวาง") or 0.0
        a = body._num(p, "a", tag + "ความยาวฐาน", lo=0, lo_open=True, need=True)
        b = body._num(p, "b", tag + "ความกว้างฐาน", lo=0, lo_open=True, need=True)
        if x - a / 2 < -0.5 or x + a / 2 > L + 0.5 or abs(y) + b / 2 > W / 2 + 0.5:
            raise ValueError(f"{tag}วางเกินพื้น (x {x - a / 2:,.0f}–{x + a / 2:,.0f} มม. บนพื้นยาว {L:,.0f} กว้าง {W:,.0f} มม.)")
        loads.append({"kg": kg, "x": x, "y": y, "a": a, "b": b})
    steps = rec.get("steps") or [100]
    try:
        steps = [float(v) for v in steps]
    except (TypeError, ValueError):
        raise ValueError("ขั้นการวางของต้องเป็นตัวเลขร้อยละ เช่น 25 50 75 100") from None
    if any(not (0 < v <= 100) for v in steps) or any(b <= a for a, b in zip(steps, steps[1:])):
        raise ValueError("ขั้นการวางของต้องเป็นร้อยละ มากกว่า 0 ไม่เกิน 100 และเรียงจากน้อยไปมาก เช่น 25 50 75 100")
    x_lo = min(0.0, float((s.get("tow") or {}).get("coupling_x") or 0)) - 200 if kind == "trailer" else -200.0
    pts = []
    for i, p in enumerate(rec.get("points") or []):
        if not isinstance(p, dict):
            raise ValueError(f"จุดวัดที่ {i + 1} ไม่ถูกต้อง")
        pt = p.get("type") or typ
        if pt not in TYPES:
            raise ValueError(f"จุดวัดที่ {i + 1}: ไม่รู้จักชนิดการวัด '{pt}'")
        name = _txt(p.get("name"), 30) or f"P{i + 1}"
        tag = f"จุดวัด {name}: "
        q = {"name": name, "type": pt, "desc": _txt(p.get("desc"))}
        for k in ("x", "y", "z"):
            v = p.get(k)
            q[k] = None if v in (None, "") else _numv(v, tag + k + " ")
        if pt in NEED_XY and (q["x"] is None or q["y"] is None):
            raise ValueError(f"{tag}ต้องกรอกตำแหน่ง x (จากหน้าพื้น) และ y (จากกึ่งกลาง) มม.")
        if q["x"] is not None and not (x_lo <= q["x"] <= L + 200):
            raise ValueError(f"{tag}x = {q['x']:,.0f} มม. อยู่นอกตัวรถ (ยาว {L:,.0f} มม.)")
        if q["y"] is not None and abs(q["y"]) > W / 2 + 200:
            raise ValueError(f"{tag}y = {q['y']:,.0f} มม. อยู่นอกตัวรถ (กว้าง {W:,.0f} มม.)")
        ref = p.get("ref") or ("ground" if pt in ("defl", "level") else "")
        if pt in ("defl", "level"):
            if ref not in REFS:
                raise ValueError(f"{tag}ไม่รู้จักการอ้างอิง '{ref}'")
            if ref == "tow_line" and kind != "trailer":
                raise ValueError(f"{tag}เทียบเส้นหัวลาก–เพลาใช้กับหางลากเท่านั้น")
            if ref == "mount" and not ((s.get("mounts") or {}).get("x") and kind in ("flat", "dump")):
                raise ValueError(f"{tag}เทียบแชสซีที่จุดยึด: แบบนี้ไม่มีจุดยึด")
        q["ref"] = ref
        mem = p.get("member") or ""
        if mem and mem not in MEMBERS:
            raise ValueError(f"{tag}ไม่รู้จักชิ้นส่วน '{mem}'")
        if pt == "thickness" and not mem:
            raise ValueError(f"{tag}วัดความหนาต้องเลือกชิ้นส่วนที่วัด")
        q["member"] = mem
        face = p.get("face") or ""
        if pt == "strain":
            face = face or ("top" if mem in ("", "floor") else "bottom")
            if face not in FACES:
                raise ValueError(f"{tag}ผิวที่ติดเกจต้องเป็น top (บน) หรือ bottom (ล่าง)")
        q["face"] = face
        q["dir"] = _numv(p.get("dir") or 0, tag + "ทิศเกจ (องศาจากแนวยาว)", lo=-180, hi=180)
        # เว้นว่าง ≠ กรอก 0° — เกจ 0° (ตามแนวยาวรถ) บนคานขวางต้องถูกทักว่าไม่ตรงแนวคาน
        q["dir_set"] = str(p.get("dir") if p.get("dir") is not None else "").strip() != ""
        if pt == "cyl_pressure":
            q["bore"] = _numv(p.get("bore"), tag + "ขนาดลูกสูบ (มม.)", lo=10, hi=500)
        vals = p.get("values")
        if isinstance(vals, (int, float, str)):
            vals = [vals]
        try:
            vals = [float(_thou(v)) for v in (vals or []) if v not in (None, "")]
        except (TypeError, ValueError):
            raise ValueError(f"{tag}ค่าที่วัดได้ต้องเป็นตัวเลข") from None
        if not vals or not all(math.isfinite(v) for v in vals):
            raise ValueError(f"{tag}ยังไม่ได้กรอกค่าที่วัดได้")
        if pt in NEED_XY + ("cyl_pressure",) and len(vals) not in (1, len(steps)):
            raise ValueError(f"{tag}กรอกค่าที่วัดได้ {len(vals)} ค่า แต่มี {len(steps)} ขั้นการวางของ "
                             "— ใส่ทีละขั้นให้ครบ หรือใส่ค่าเดียวที่วางของครบ")
        if pt == "thickness" and min(vals) <= 0:
            raise ValueError(f"{tag}ความหนาต้องมากกว่า 0")
        if pt == "tilt_max" and not all(0 < v <= 90 for v in vals):
            raise ValueError(f"{tag}มุมยกสุดต้องเป็นองศา มากกว่า 0 ไม่เกิน 90 (มุมของพื้นกระบะเทียบกับตอนวางราบ)")
        if pt in TRUCK_W and min(vals) <= 0:
            raise ValueError(f"{tag}น้ำหนักที่ชั่งได้ต้องมากกว่า 0 กก.")
        q["values"] = vals
        un = p.get("unload")
        q["unload"] = None if un in (None, "") else _numv(un, tag + "ค่าหลังเอาของออก")
        pts.append(q)
    if not pts:
        raise ValueError("ยังไม่มีจุดวัด — เพิ่มอย่างน้อย 1 จุด")
    return {"type": typ, "date": date, "serial_no": _txt(rec.get("serial_no"), 60),
            "instrument": _txt(rec.get("instrument")), "cal_cert": _txt(rec.get("cal_cert")),
            "operator": _txt(rec.get("operator"), 80), "load_desc": _txt(rec.get("load_desc"), 300),
            "support": sup, "loads": loads, "steps": steps, "points": pts, "note": _txt(rec.get("note"), 500)}


# ------------------------------------------------------------------ แบบจำลองการทดสอบ
def _test_spec(spec: dict, rec: dict, over: dict | None = None) -> dict:
    s = copy.deepcopy(body.normalize(spec))
    if over:
        s = body._merge(s, over)
        if (over.get("floor") or {}).get("weld") is not None and isinstance(s.get("asbuilt"), dict):
            s["asbuilt"].pop("weld", None)          # ลองค่าการเชื่อมแบบอื่น: ไม่ให้ค่าตามของจริงเดิมทับ
    if rec["support"] == "stands":                  # ตั้งบนขาตั้งแข็งใต้จุดยึด: ไม่มีแชสซี จุดยึดไม่ยุบ
        s.pop("chassis", None)
        if isinstance(s.get("mounts"), dict):
            s["mounts"].pop("k", None)
    s["test"] = {"loads": rec["loads"], "support": rec["support"], "only": True}
    return s


# ความคืบหน้าสำหรับหน้าต่างสถานะ (รุ่น 2.16): งานเทียบ/ปรับเทียบคำนวณโมเดลตามการทดสอบหลายรอบ
# จำนวนรอบไม่รู้ล่วงหน้า จึงแบ่งร้อยละจากจำนวนรอบโดยประมาณ — งานคำนวณรันทีละงาน (FEA_LOCK) ตัวแปรร่วมจึงพอ
_PROG: dict = {"fn": None, "n": 0, "expect": 2, "at": 0.0, "what": ""}
CAL_RUNS = {"inplane": 4, "mounts_k": 10, "box": 12, "weld": 8}


@contextlib.contextmanager
def reporting(fn, expect: int = 2, what: str = "คำนวณโมเดลตามการทดสอบ"):
    """ระหว่างบล็อกนี้ ทุกครั้งที่คำนวณโมเดลตามการทดสอบจะเรียก fn(ร้อยละ, ข้อความ, ร้อยละเมื่อจบรอบ)"""
    old = dict(_PROG)
    _PROG.update(fn=fn, n=0, expect=max(1, int(expect)), at=0.0, what=what)
    try:
        yield
    finally:
        _PROG.clear()
        _PROG.update(old)


def _run(spec: dict, rec: dict, over: dict | None = None) -> dict:
    st = _test_spec(spec, rec, over)
    fn, sub = _PROG["fn"], None
    if fn:
        i, lo = _PROG["n"], _PROG["at"]
        left = _PROG["expect"] - i
        hi = lo + (95.0 - lo) * (1.0 / left if left >= 1 else 0.3)
        _PROG["n"], _PROG["at"] = i + 1, hi
        text = f'{_PROG["what"]} รอบที่ {i + 1}'
        fn(lo, text, lo + 0.1 * (hi - lo))

        def sub(q, q2):
            fn(lo + (hi - lo) * (0.1 + 0.9 * q), text, lo + (hi - lo) * (0.1 + 0.9 * q2))
    m, meta = body.build(st)
    try:
        res = solve(m, sub)
    except Unstable as e:
        raise ValueError(str(e)) from e
    return {"m": m, "meta": meta, "r0": res["test0"], "r1": res["test"], "X": m.coords,
            "sup": next(lc.support for lc in m.cases if lc.name == "test")}


def _bilin(xs, ys, Gd, x, y) -> float:
    i = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2))
    j = int(np.clip(np.searchsorted(ys, y) - 1, 0, len(ys) - 2))
    fx = float(np.clip((x - xs[i]) / (xs[i + 1] - xs[i]), 0, 1))
    fy = float(np.clip((y - ys[j]) / (ys[j + 1] - ys[j]), 0, 1))
    return float(Gd[i, j] * (1 - fx) * (1 - fy) + Gd[i + 1, j] * fx * (1 - fy)
                 + Gd[i, j + 1] * (1 - fx) * fy + Gd[i + 1, j + 1] * fx * fy)


def _fields(meta: dict, wz: np.ndarray, nn: int) -> dict:
    """สนามระยะยุบของพื้น (nx, ny): เชิงเส้น และแบบแผ่นยุบมาก ขอบยึดแน่น/เลื่อนได้ (เฉพาะส่วนที่แผ่นยุบเอง)"""
    out = {"rel": {k: np.zeros_like(wz) for k in ("lin", "held", "free")},
           "corr": {k: np.zeros_like(wz) for k in ("lin", "held", "free")}, "inbay": np.zeros(wz.shape, bool),
           "bays": [], "on": False}
    if not body.has_bays(meta) or not meta["floor_structural"]:
        return out
    out["bays"] = body._floor_bays(meta, wz)
    for bay in out["bays"]:
        (a, b), (j0, j1) = bay["i"], bay["j"]
        sl = (slice(a, b + 1), slice(j0, j1 + 1))
        on = bay["x"] > plate_nl.ON
        out["on"] |= on
        out["rel"]["lin"][sl] = bay["rel"]
        out["inbay"][sl] = True
        for md in plate_nl.MODES:
            q = plate_nl.sag_ratio(bay["x"], bay["ba"], md) if on else 1.0
            out["rel"][md][sl] = bay["base"] + bay["pl"] * q
            out["corr"][md][sl] = bay["pl"] * (q - 1.0)
    return out


MODES3 = ("lin", "held", "free")


class _Eval:
    """ค่าของโมเดลที่จุดวัด ในปริมาณเดียวกับที่เครื่องมืออ่าน ณ ขั้นการวางของ k (0–1)"""

    def __init__(self, ctx: dict, spec: dict):
        self.c = ctx
        self.s = body.normalize(spec)
        m, meta = ctx["m"], ctx["meta"]
        self.N, self.xs, self.ys = meta["N"], meta["xs"], meta["ys"]
        self.nn = len(ctx["X"])
        self.u0, self.u1 = ctx["r0"]["u"], ctx["r1"]["u"]
        self._f: dict = {}
        self.labels = meta["sup"][ctx["sup"]]["labels"]
        self.loads: list = []                       # ของทดสอบที่วางตอนวัด (compare ใส่ให้) — ใช้คิดน้ำหนักลงเพลาของรถ
        self.beams_by = {}
        for k, b in enumerate(m.beams):
            if not b.rigid:
                self.beams_by.setdefault(b.group, []).append(k)

    def u(self, k):
        return self.u0 + k * (self.u1 - self.u0)

    def fields(self, k):
        key = round(k, 6)
        if key not in self._f:
            self._f[key] = _fields(self.c["meta"], self.u(k)[self.N, 2], self.nn)
        return self._f[key]

    # ---- ระยะยุบ
    def _support_line(self, k, x, y):
        X, u = self.c["X"], self.u(k)
        nodes = [n for n in self.labels if n < len(X)]
        side = [n for n in nodes if y == 0 or X[n, 1] * y >= 0] or nodes
        pts: dict[float, list] = {}
        for n in side:
            pts.setdefault(round(float(X[n, 0]), 1), []).append(float(u[n, 2]))
        xs = sorted(pts)
        ws = [float(np.mean(pts[v])) for v in xs]
        if len(xs) == 1:
            return ws[0]
        i = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2))
        return ws[i] + (ws[i + 1] - ws[i]) * (x - xs[i]) / (xs[i + 1] - xs[i])

    def _tow_line(self, k, x):
        meta, X, u = self.c["meta"], self.c["X"], self.u(k)
        ir0, ir1 = meta["ir"]
        rx = self.xs[ir0:ir1 + 1]
        rw = np.mean([[u[meta["RN"][j][i], 2] for i in range(ir0, ir1 + 1)] for j in meta["jr"]], axis=0)
        xa = float(self.s["tow"]["axle_x"])
        wa = float(np.interp(xa, rx, rw))
        xc = float(X[meta["coupling"], 0])
        wc = float(u[meta["coupling"], 2])
        return wc + (wa - wc) * (x - xc) / (xa - xc)

    def _nearest_node(self, p):
        X = self.c["X"]
        g = p["member"]
        cand = sorted({n for k in self.beams_by.get(g, []) for n in (self.c["m"].beams[k].n1, self.c["m"].beams[k].n2)})
        if not cand:
            raise ValueError(f"จุดวัด {p['name']}: แบบนี้ไม่มี{MEMBERS.get(g, g)}")
        P = X[cand]
        d = (P[:, 0] - p["x"]) ** 2 + (P[:, 1] - p["y"]) ** 2 + ((P[:, 2] - p["z"]) ** 2 if p["z"] is not None else 0)
        return cand[int(np.argmin(d))]

    def _mount_spring(self, p):
        X = self.c["X"]
        sp = [q for q in self.c["r1"]["springs"] if q["dof"] == 2 and q["node"] in self.labels]
        if not sp:
            return None
        return min(range(len(sp)), key=lambda i: (X[sp[i]["node"], 0] - p["x"]) ** 2 + (X[sp[i]["node"], 1] - p["y"]) ** 2)

    def defl(self, p, k) -> dict:
        """ระยะยุบลง (บวก = ลง) ที่ขั้น k เทียบตอนตั้งศูนย์ — คืน {lin, held, free}"""
        if p["ref"] == "mount":
            i = self._mount_spring(p)
            if i is None:                               # จุดยึดแข็ง: คานยาวไม่ขยับเทียบแชสซี
                return {md: 0.0 for md in MODES3}
            f0, f1 = self.c["r0"]["springs"][i], self.c["r1"]["springs"][i]
            v = k * (f1["force"] - f0["force"]) / f1["k"]          # แรงกด ÷ ความแข็ง = ยุบเข้าหากัน
            return {md: v for md in MODES3}
        return {md: self._dz(p, k, md) - self._dz(p, 0.0, md) for md in MODES3}

    def _dz(self, p, k, md):
        u = self.u(k)
        if p["member"] and p["member"] != "floor":
            w = float(u[self._nearest_node(p), 2])
            if p["ref"] == "bay":
                raise ValueError(f"จุดวัด {p['name']}: เทียบคานขวางสองตัวใช้กับแผ่นพื้นเท่านั้น")
        else:
            F = self.fields(k)
            if p["ref"] == "bay":
                if not F["inbay"].any():
                    raise ValueError(f"จุดวัด {p['name']}: แบบนี้ไม่มีช่องแผ่นพื้นระหว่างคานขวาง")
                return -_bilin(self.xs, self.ys, F["rel"][md], p["x"], p["y"])
            w = _bilin(self.xs, self.ys, u[self.N, 2] + F["corr"][md], p["x"], p["y"])
        if p["ref"] == "supports":
            w -= self._support_line(k, p["x"], p["y"])
        elif p["ref"] == "tow_line":
            w -= self._tow_line(k, p["x"])
        return -w

    # ---- ความเครียด
    def _beam_at(self, p):
        m, X = self.c["m"], self.c["X"]
        best, bd, bxi = None, math.inf, 0.0
        for k in self.beams_by.get(p["member"], []):
            b = m.beams[k]
            a, c = X[b.n1] + np.asarray(b.off), X[b.n2] + np.asarray(b.off)
            q = np.array([p["x"], p["y"], p["z"] if p["z"] is not None else 0.0])
            dvec = c - a
            w = np.array([1.0, 1.0, 1.0 if p["z"] is not None else 0.0])
            L2 = float(((dvec * w) ** 2).sum())
            xi = float(np.clip((((q - a) * w) * dvec).sum() / L2, 0, 1)) if L2 > 0 else 0.0
            d = float((((a + xi * dvec - q) * w) ** 2).sum())
            if d < bd:
                best, bd, bxi = k, d, xi
        if best is None:
            raise ValueError(f"จุดวัด {p['name']}: แบบนี้ไม่มี{MEMBERS.get(p['member'], p['member'])}")
        return best, bxi

    def _face(self, p):
        """ตำแหน่งเกจบนหน้าตัดคาน: (ท่อนคาน, ตำแหน่งตามแนวคาน, z ผิว, y เกจจากศูนย์ถ่วง, (y ขอบผิวซ้าย, ขวา) หรือ None)"""
        k, xi = self._beam_at(p)
        b = self.c["m"].beams[k]
        s = b.sec
        X = self.c["X"]
        top = p["face"] == "top"
        zf = s.z_top if top else -s.z_bot
        ext = None
        if s.kind != "pipe" and s.parts:
            ys = [cy + sg * w / 2 for w, d, cy, cz in s.parts
                  if abs((cz + d / 2 if top else cz - d / 2) - zf) < 1e-6 for sg in (-1, 1)]
            ext = (min(ys), max(ys)) if ys else None
        a, c = X[b.n1] + np.asarray(b.off), X[b.n2] + np.asarray(b.off)
        R, _ = el.beam_axes(a, c, b.up)
        q = np.array([p["x"], p["y"], 0.0])
        cen = a + xi * (c - a)
        yr = float(((q - cen) * np.array([1.0, 1.0, 0.0])) @ R[1])     # y เกจเทียบศูนย์ถ่วง ในแกนหน้าตัด
        if ext:
            yr = min(max(yr, ext[0]), ext[1])
        self._last_axes = (R, cen)
        return k, xi, zf, yr, ext

    def beam_axis_deg(self, p) -> float:
        """ทิศแนวคานที่ติดเกจ องศาจากแนวยาวรถ (0–180)"""
        k, _ = self._beam_at(p)
        b = self.c["m"].beams[k]
        X = self.c["X"]
        a, c = X[b.n1] + np.asarray(b.off), X[b.n2] + np.asarray(b.off)
        return math.degrees(math.atan2(float(c[1] - a[1]), float(c[0] - a[0]))) % 180.0

    @staticmethod
    def _sig(s, F, y, z):
        """ความเค้นตั้งฉากที่จุด (y, z) ของหน้าตัด — สูตรดัดไม่สมมาตรเดียวกับ solver.beam_fibre_stress"""
        Iy, Iz, Iyz = s.Iy, s.Iz, getattr(s, "Iyz", 0.0)
        det = Iy * Iz - Iyz * Iyz
        a = -(Iy * F[5] + Iyz * F[4]) / det
        bb = (Iz * F[4] + Iyz * F[5]) / det
        return F[0] / s.A + a * y + bb * z

    def _beam_strain(self, p, r, y=None):
        k, xi, zf, yr, _ = self._face(p)
        b = self.c["m"].beams[k]
        f = r["beam_force"][k]
        F = -(1 - xi) * f[0:6] + xi * f[6:12]             # แรงภายในหน้าตัดที่ตำแหน่งเกจ (เส้นตรงระหว่างปลาย)
        return self._sig(b.sec, F, yr if y is None else y, zf) / b.mat["E"] * 1e6

    def beam_face_range(self, p, k) -> dict | None:
        """ค่าตลอดความกว้างผิวที่ติดเกจ (หน้าตัดไม่สมมาตร ค่าต่างกันมากตามตำแหน่งเกจ)

        คืน {lo, hi, ax, at, e0, e1}: ax = พิกัดของรถที่ความกว้างผิวนี้วางตาม ("x" เมื่อคานวางตามขวาง เช่น คานขวาง ·
        "y" เมื่อคานวางตามยาว) · at = พิกัดนั้นที่โปรแกรมคิดว่าเกจอยู่ · e0–e1 = ขอบผิวในพิกัดเดียวกัน (มม. ของรถ)"""
        _, _, _, yr, ext = self._face(p)
        if not ext:
            return None
        R, cen = self._last_axes
        r0, r1 = self.c["r0"], self.c["r1"]
        v = [k * (self._beam_strain(p, r1, y) - self._beam_strain(p, r0, y)) for y in ext]
        i = 0 if abs(float(R[1][0])) >= abs(float(R[1][1])) else 1        # แกนหน้าตัด y ตรงกับพิกัด x หรือ y ของรถ
        at = lambda yy: float(cen[i] + yy * R[1][i])
        e = sorted((at(ext[0]), at(ext[1])))
        return {"lo": min(v), "hi": max(v), "ax": "xy"[i], "at": at(yr), "e0": e[0], "e1": e[1]}

    def _shell_tensors(self, p, r):
        """ความเครียดผิวบน ผิวล่าง ของแผ่นพื้นที่ตำแหน่งเกจ เป็นเทนเซอร์ 2×2 ในแกน x (ตามยาว) y (ตามขวาง)"""
        xs, ys = self.xs, self.ys
        i = int(np.clip(np.searchsorted(xs, p["x"]) - 1, 0, len(xs) - 2))
        j = int(np.clip(np.searchsorted(ys, p["y"]) - 1, 0, len(ys) - 2))
        e = int(self.c["meta"]["floor_ids"][i, j])
        R = r["shell_axes"][e]
        Rp = np.asarray(R)[:2, :2]
        out = []
        for face in ((0, 1) if R[2, 2] >= 0 else (1, 0)):              # (บน, ล่าง)
            ex, ey, gxy = r["shell_eps"][e, face]
            El = np.array([[ex, gxy / 2], [gxy / 2, ey]])
            out.append(Rp.T @ El @ Rp)
        return out[0], out[1]

    def _bay_at(self, k, x, y):
        for bay in self.fields(k)["bays"]:
            (a, b), (j0, j1) = bay["i"], bay["j"]
            if self.xs[a] - 1e-6 <= x <= self.xs[b] + 1e-6 and self.ys[j0] - 1e-6 <= y <= self.ys[j1] + 1e-6:
                return bay
        return None

    def _plate(self, p, k):
        """ความเครียดผิวแผ่นพื้นในทิศเกจ ที่ขั้น k: {lin, held, free} หรือ (None, เหตุผล) เมื่อคาดค่าแผ่นยุบมากไม่ได้

        เชิงเส้น: จากโมเดลเต็ม · แผ่นยุบมาก (ช่องที่ x > 0.3): แยกเป็นเมมเบรน (เฉลี่ยสองผิว) กับดัด (ครึ่งผลต่าง)
        ดัด = ดัดเชิงเส้น + s·(ดัดแผ่นยุบมาก − ดัดเชิงเส้น ของช่องเดี่ยว) · เมมเบรน = เมมเบรนเชิงเส้น + เมมเบรนจากการยุบ
        จากตารางกลางช่อง plate_nl.CS (s = ดัดเชิงเส้นของโมเดลเต็มเทียบช่องเดี่ยวที่ยึดขอบ) — ใช้ได้เฉพาะเกจกลางช่อง"""
        Et0, Eb0 = self._shell_tensors(p, self.c["r0"])
        Et1, Eb1 = self._shell_tensors(p, self.c["r1"])
        Et, Eb = Et0 + k * (Et1 - Et0), Eb0 + k * (Eb1 - Eb0)
        th = math.radians(p["dir"])
        d = np.array([math.cos(th), math.sin(th)])
        top = p["face"] == "top"
        val = lambda T, B: float(d @ (T if top else B) @ d) * 1e6
        out = {"lin": val(Et, Eb)}
        bay = self._bay_at(k, p["x"], p["y"])
        if bay is None or bay["x"] <= plate_nl.ON:
            out.update(held=out["lin"], free=out["lin"])
            return out, ""
        (a, b), (j0, j1) = bay["i"], bay["j"]
        sx_, sy_ = float(self.xs[b] - self.xs[a]), float(self.ys[j1] - self.ys[j0])
        fx, fy = (p["x"] - self.xs[a]) / sx_, (p["y"] - self.ys[j0]) / sy_
        if max(abs(fx - 0.5), abs(fy - 0.5)) > plate_nl.CENTRE_ZONE:
            return None, (f"เกจอยู่ห่างกลางช่องแผ่น (x {self.xs[a]:,.0f}–{self.xs[b]:,.0f} y {self.ys[j0]:,.0f}–{self.ys[j1]:,.0f} มม.) "
                          "— แผ่นช่องนี้ยุบมาก โปรแกรมคาดความเครียดได้เฉพาะเกจที่ติดกลางช่อง "
                          f"(ไม่เกิน {plate_nl.CENTRE_ZONE * 100:.0f} % ของความยาวด้านจากกลางช่อง)")
        sh = 0 if sx_ <= sy_ else 1                                     # แกนด้านสั้นของช่อง (0 = x)
        a_s, t = min(sx_, sy_), float(self.c["meta"]["tf"])
        kk = t * t / (a_s * a_s)
        mem, bend = (Et + Eb) / 2, (Eb - Et) / 2
        lin_s = plate_nl.centre_lin(bay["ba"])
        x = bay["x"]
        sc = bend[sh, sh] / (x * lin_s[0] * kk)
        if not (0.4 <= sc <= 2.5):
            return None, ("แผ่นช่องที่ติดเกจแอ่นต่างจากช่องที่รับของวางทั่วช่อง (ของวางไม่เต็มช่อง หรือคานรอบช่องแอ่นมาก) "
                          "— โปรแกรมคาดความเครียดของแผ่นที่ยุบมากที่จุดนี้ไม่ได้ ใช้ระยะยุบเทียบแทน")
        for md in plate_nl.MODES:
            ms, ml, bs, bl = plate_nl.centre_strain(x, bay["ba"], md)
            dm, db = np.zeros((2, 2)), np.zeros((2, 2))
            dm[sh, sh], dm[1 - sh, 1 - sh] = ms * kk, ml * kk
            db[sh, sh], db[1 - sh, 1 - sh] = sc * (bs - x * lin_s[0]) * kk, sc * (bl - x * lin_s[1]) * kk
            bn = bend + db
            bn[0, 1] = bn[1, 0] = bend[0, 1] * (bs / (x * lin_s[0]))           # ดัดบิดลดลงตามส่วนดัดด้านสั้น
            mn = mem + dm
            out[md] = val(mn - bn, mn + bn)
        return out, ""

    def strain(self, p, k) -> tuple[dict | None, str]:
        r0, r1 = self.c["r0"], self.c["r1"]
        if p["member"] and p["member"] != "floor":
            e0, e1 = self._beam_strain(p, r0), self._beam_strain(p, r1)
            v = k * (e1 - e0)
            return {md: v for md in MODES3}, ""
        vk, why = self._plate(p, k)                  # เกจตั้งศูนย์ตอนยังไม่วางของ: ค่าที่อ่าน = (ขั้น k) − (ก่อนวาง)
        if vk is None:
            return None, why
        v0, why = self._plate(p, 0.0)
        if v0 is None:
            return None, why
        return {md: vk[md] - v0[md] for md in MODES3}, ""

    # ---- น้ำหนักและแรง (ค่าเต็ม รวมน้ำหนักโครง)
    def total_kg(self, k):
        t0 = -float(self.c["r0"]["applied"][2]) / G * 1000
        t1 = -float(self.c["r1"]["applied"][2]) / G * 1000
        un = float(self.s.get("unsprung_kg") or 0) if self.s["kind"] == "trailer" else 0.0
        return t0 + k * (t1 - t0) + un

    def truck_axles(self, k):
        """น้ำหนักลงเพลาหน้า/หลังของรถที่ติดตั้งกระบะ ณ ขั้นการวางของ k (รุ่น 2.62)

        = น้ำหนักรถเปล่าลงเพลาที่กรอกในข้อมูลรถ + กระบะตามโมเดล (น้ำหนักและศูนย์ถ่วง) + เฟรมล่าง/อุปกรณ์ที่กรอก + ของทดสอบ
        คิดว่าไม่มีคนบนรถตอนชั่ง · คืน (ผล, "") หรือ (None, เหตุผล)"""
        s = self.s
        if s["kind"] == "trailer":
            return None, 'ชั่งเพลาหน้า/หลังของรถใช้กับกระบะที่ติดตั้งบนรถ — หางลากใช้ "ชั่งแรงกดลูกบอล" กับ "ชั่งน้ำหนักลงชุดเพลา"'
        v = s.get("vehicle")
        if not body.vehicle_ready(v):
            return None, ('ยังไม่ได้กรอกข้อมูลรถ (ฐานล้อ · ระยะเพลาหน้าถึงหน้ากระบะ · น้ำหนักรถเปล่าลงเพลาหน้า/หลัง) '
                          'ในหัวข้อ "รถที่ติดตั้ง" จึงเทียบน้ำหนักลงเพลาไม่ได้')
        _, cg = self.c["m"].mass_cg()
        body_kg = self.total_kg(0.0)
        all_kg = sum(float(q["kg"]) for q in self.loads)
        lx = sum(float(q["kg"]) * float(q["x"]) for q in self.loads) / all_kg if all_kg > 0 else float(s["L"]) / 2
        ax = body.axle_loads({**v, "crew_kg": 0}, body_kg, float(cg[0]), all_kg * k, lx)
        if not ax:
            return None, "คำนวณน้ำหนักลงเพลาจากข้อมูลรถที่กรอกไม่ได้"
        return {**ax, "body_kg": body_kg, "cg_x": float(cg[0]), "load_kg": all_kg * k}, ""

    def reac_kg(self, label, k):
        out = []
        for r in (self.c["r0"], self.c["r1"]):
            nr = body._node_reac(r, self.labels)
            out.append(sum(v for n, v in nr.items() if self.labels.get(n) == label) / G * 1000)
        return out[0] + k * (out[1] - out[0])


BALL = "หัวลาก (ลูกบอล)"
CYL = "หัวกระบอก"


def _model(ev: _Eval, p: dict, k: float) -> tuple[dict | None, str]:
    """ค่าของโมเดล {lin, held, free} ที่ขั้น k · หรือ None + เหตุผล"""
    typ = p["type"]
    s = ev.s
    if typ in ("defl", "level"):
        return ev.defl(p, k), ""
    if typ == "strain":
        return ev.strain(p, k)
    if typ == "weigh_total":
        v = ev.total_kg(k)
    elif typ in ("weigh_ball", "weigh_axle"):
        if s["kind"] != "trailer":
            return None, "ชั่งน้ำหนักลงเพลา/ลูกบอลเทียบได้กับหางลากเท่านั้น (กระบะต้องมีข้อมูลรถ)"
        ball = ev.reac_kg(BALL, k)
        v = ball if typ == "weigh_ball" else ev.total_kg(k) - ball
    elif typ == "cyl_pressure":
        if ev.c["sup"] != "lift":
            return None, "แรงดันกระบอกเทียบได้เมื่อทดสอบตอนยก (lift)"
        ang = math.radians(float(s["lift"].get("cyl_angle", 90)))
        n_cyl = max(1, sum(1 for v in ev.labels.values() if v == CYL))
        # กระบอกหลายตัวต่อท่อน้ำมันเดียวกัน: แรงดันเท่ากัน แรงแต่ละตัว = แรงรวม ÷ จำนวนกระบอก (เกจวัดตัวเดียว)
        kgf = ev.reac_kg(CYL, k) / n_cyl / math.sin(ang)
        hu = body.hoist_unit(s["lift"])
        if hu:        # ชุดยกแบบกรรไกรที่กรอกตำแหน่งสลัก (2.38): แรงกระบอกจากกลไก ไม่ใช่แรงยกแนวดิ่ง ÷ sin มุม
            kgf = ev.reac_kg(CYL, k) * hu["thrust"] / max(1, int(float(s["lift"].get("cyl_n") or 1)))
        v = kgf * G / 1000 / (math.pi / 4 * p["bore"] ** 2) * 10.0          # บาร์ (1 MPa = 10 บาร์)
    elif typ in TRUCK_W:
        ax, why = ev.truck_axles(k)
        if ax is None:
            return None, why
        v = float(ax[TRUCK_W[typ]])
    elif typ == "tilt_max":
        ht = body.hoist_travel(s["lift"]) if s["kind"] == "dump" and s.get("lift") else None
        if not ht or ht.get("tilt") is None:
            return None, ("มุมยกสุดเทียบได้เมื่อชุดยกเป็นแบบกรรไกรที่กรอกตำแหน่งสลักครบ และกรอกความยาวกระบอกยืดสุด "
                          "(หรือมุมที่ตัวหยุดจำกัดไว้) — กรอกในหัวข้อชุดยกดั้มพ์ก่อน")
        v = float(ht["tilt"])
    elif typ == "thickness":
        v = nominal_t(s, p["member"])
        if v is None:
            return None, f"หาความหนาตามแบบของ{MEMBERS.get(p['member'], p['member'])}ไม่ได้"
    elif typ == "accel":
        v = float(s["df"]) - 1.0
    else:
        return None, ""
    return {md: v for md in MODES3}, ""


def nominal_t(s: dict, member: str) -> float | None:
    paths = body.ASBUILT_PATHS.get(member, [])
    for path in paths:
        cur = body._get(s, path)
        if cur in (None, ""):
            continue
        if path.endswith(".t"):
            return float(cur)
        try:
            return float(sx.parse(str(cur).split("+")[0].strip()).t)
        except ValueError:
            return None
    return None


def _judge(typ: str, member: str, meas: float, lin: float, lo: float | None, hi: float | None, spec_df=None) -> dict:
    if typ == "accel":
        ok = lin >= meas - 1e-9
        return {"status": "pass" if ok else "fail", "tol": "ตัวคูณที่ใช้ ≥ 1 + ค่าที่วัด"}
    key = "strain_plate" if typ == "strain" and member in ("", "floor") else typ
    rel, ab = TOL.get(key, (0.15, 0.0))
    allowed = max(rel * abs(meas), ab)
    if lo is not None and hi is not None and hi - lo > 1e-9:
        dev = 0.0 if lo - 1e-9 <= meas <= hi + 1e-9 else min(abs(meas - lo), abs(meas - hi))
    else:
        dev = abs(lin - meas)
    unit = TYPES[typ]["unit"]
    tol = (f"±{rel * 100:g} %" if rel else "") + (f" (อย่างน้อย ±{ab:g} {unit})" if rel and ab else "") \
        + (f"±{ab:g} {unit}" if not rel else "")
    # เกณฑ์เป็นค่าคงที่ (แรงกดลูกบอล หรือค่าที่วัดได้น้อยจนค่าต่ำสุดคุม): บอกค่าคลาดเป็นหน่วยเดียวกับเกณฑ์ ไม่ใช่ร้อยละ
    return {"status": "pass" if dev <= allowed else "fail", "tol": tol.strip(), "dev": dev, "allowed": allowed,
            "abs": bool(ab and rel * abs(meas) < ab)}


def err_pct(meas: float, lin: float, lo: float | None, hi: float | None) -> float | None:
    """ค่าคลาด % ของโปรแกรมเทียบค่าที่วัด — ตัดสินด้วยอะไรก็คิดคลาดจากสิ่งนั้น:
    มีช่วงที่คาด (แผ่นยุบมาก ขอบยึดแน่น–เลื่อนได้) = ระยะจากขอบช่วงที่ใกล้ที่สุด (อยู่ในช่วง = 0) · ไม่มีช่วง = ค่าเดียว"""
    if abs(meas) <= 1e-12:
        return None
    if lo is not None and hi is not None:
        ref = lo if meas < lo else hi if meas > hi else meas
    else:
        ref = lin
    return float((ref - meas) / meas * 100)


def _box_over(s: dict, over: dict | None, ef: float | None = None) -> dict:
    """ค่าที่ต้องทับเพื่อคำนวณแบบแผ่นผนังตู้ช่วยรับ (ขอบเขตแข็ง หรือตัวคูณที่กำลังลอง)"""
    bx = {"_as": "skin", "skin_shear": "skin"}
    if ef is not None:
        bx["skin_E_factor"] = ef
    return body._merge(over or {}, {"box": bx})


def _box_range_on(s: dict) -> bool:
    """หางลากที่ผนังตู้ยังไม่ได้ปรับเทียบ: ค่าโปรแกรมเป็นขอบเขต [แผ่นผนังช่วยรับ, เสา + ขอบบน]"""
    bx = body.box_model(s)
    return bool(bx and bx["bound"])


def compare(spec: dict, rec: dict, ctx: dict | None = None, over: dict | None = None) -> dict:
    """ตารางผลวัดเทียบโมเดล (B4): ทุกจุด ทุกขั้น พร้อมค่าคลาด ช่วงที่คาด และผ่าน/ไม่ผ่านเกณฑ์ยอมรับ

    หางลากที่ผนังตู้ยังไม่ได้ปรับเทียบ (2.13): ระยะยุบและความเครียดเทียบกับขอบเขต แผ่นผนังช่วยรับเต็มที่ – เสา + ขอบบน
    (ค่าเดี่ยวในช่อง "โปรแกรม" = เสา + ขอบบน ที่ใช้ตัดสินแบบ)"""
    t0 = time.time()
    rec = clean(rec, spec)
    ctx = ctx or _run(spec, rec, over)
    ev = _Eval(ctx, spec)
    ev.loads = rec["loads"]
    s = ev.s
    ev2 = None
    if _box_range_on(s):
        try:
            ev2 = _Eval(_run(spec, rec, _box_over(s, over)), spec)
        except ValueError:
            ev2 = None
    rows = []
    steps = [v / 100 for v in rec["steps"]]
    for p in rec["points"]:
        typ = p["type"]
        row = {"name": p["name"], "type": typ, "type_label": TYPES[typ]["label"], "unit": TYPES[typ]["unit"],
               "ref": p["ref"], "ref_label": REFS.get(p["ref"], ""), "member": p["member"],
               "member_label": MEMBERS.get(p["member"], "") if p["member"] else ("แผ่นพื้น" if typ in NEED_XY else ""),
               "where": (f"x={p['x']:,.0f} y={p['y']:,.0f}" if p["x"] is not None and p["y"] is not None else ""),
               "desc": p["desc"], "face": FACES.get(p["face"], ""), "dir": p["dir"]}
        multi = typ in NEED_XY + ("cyl_pressure",) and len(p["values"]) == len(steps) and len(steps) > 1
        meas = float(np.mean(p["values"])) if typ == "thickness" else float(p["values"][-1])
        try:
            mv, why = _model(ev, p, 1.0)
        except ValueError as e:
            mv, why = None, str(e)
        if mv is None:
            row.update(measured=meas, model=None, status="info", note=why or "ไม่มีค่าจากโปรแกรม")
            rows.append(row)
            continue
        box_rng = None
        if ev2 is not None and typ in NEED_XY:
            mv, box_rng = _merge_box(mv, ev2, p, 1.0)
        lin = float(mv["lin"])
        lo, hi = float(min(mv["held"], mv["free"])), float(max(mv["held"], mv["free"]))
        has_rng = abs(hi - lo) > 1e-9 or abs(lo - lin) > 1e-9
        lo_, hi_ = (lo, hi) if has_rng else (None, None)
        j = _judge(typ, p["member"], meas, lin, lo_, hi_)
        # ค่าที่เก็บเป็นชนิดของ Python เท่านั้น (ค่าจาก numpy บันทึกเป็น JSON ไม่ได้)
        ref_ = (lo if meas < lo else hi if meas > hi else meas) if has_rng else lin
        row.update(measured=meas, model=lin, lo=lo_, hi=hi_,
                   err_pct=err_pct(meas, lin, lo_, hi_),
                   err_abs=float(ref_ - meas), err_in_unit=bool(j.get("abs")),
                   err_lin_pct=(float((lin - meas) / meas * 100) if has_rng and abs(meas) > 1e-12 else None),
                   inside=bool(lo - 1e-9 <= meas <= hi + 1e-9) if has_rng else None,
                   status=j["status"], tol=j["tol"])
        if box_rng:
            # ผนังตู้ยังไม่ได้ปรับเทียบ: ช่วงกว้างหลายเท่า (แผ่นผนังช่วยรับเต็มที่ – เสา + ขอบบน) — อยู่ในช่วงไม่ได้แปลว่าโมเดลถูก
            # จึงไม่ตัดสินผ่าน/ไม่ผ่าน (ข้อมูล "อยู่ในขอบเขต") · นอกช่วงเกินเกณฑ์ = แบบกับของจริงไม่ตรงกัน (ไม่ผ่าน)
            row["box_range"] = box_rng
            u = row["unit"]
            dd = 0 if u == "µε" else 2
            word = "ช่วงโดยประมาณ" if typ == "strain" else "ขอบเขต"
            row["note"] = (f"หางมีผนังตู้ยังไม่ได้ปรับเทียบ: ช่วงที่คาด = {word} แผ่นผนังช่วยรับเต็มที่ {box_rng['skin']:,.{dd}f} {u} – "
                           f"เสา + ขอบบน {box_rng['frame']:,.{dd}f} {u} (ค่าในช่องโปรแกรม = เสา + ขอบบน ที่ใช้ตัดสินแบบ) "
                           "— ยังไม่ตัดสินผ่าน/ไม่ผ่านจนกว่าจะปรับเทียบผนังตู้"
                           + (" · ใช้จุดนี้ปรับเทียบผนังตู้ได้" if p["ref"] == "tow_line" else ""))
            if j["status"] == "pass":
                ins = bool(lo - 1e-9 <= meas <= hi + 1e-9)
                row.update(status="info", err_pct=None, err_abs=None, err_in_unit=False, box_status="in" if ins else "near",
                           verdict="อยู่ในขอบเขต" if ins else "ใกล้ขอบเขต (ภายในเกณฑ์)")
            else:
                row.update(box_status="out", verdict="นอกขอบเขต — แบบกับของจริงไม่ตรงกัน")
        if typ == "strain" and p["member"] not in ("", "floor"):
            fr = ev.beam_face_range(p, 1.0)
            if fr and fr["hi"] - fr["lo"] > max(5.0, 0.1 * abs(lin)):
                ax = fr["ax"]
                row["face_range"] = [float(fr["lo"]), float(fr["hi"])]
                row["note"] = (f"หน้าตัดไม่สมมาตร: ค่าตลอดความกว้าง{FACES.get(p['face'], 'ผิว')} {fr['lo']:,.0f} ถึง {fr['hi']:,.0f} µε "
                               f"ตามตำแหน่งเกจ — ผิวนี้กว้างตามแนว {ax} ของรถ (จาก {ax} = {fr['e0']:,.0f} ถึง {fr['e1']:,.0f} มม.) "
                               f"โปรแกรมคิดว่าเกจอยู่ที่ {ax} = {fr['at']:,.0f} มม. กรอก {ax} ของเกจให้ตรงตำแหน่งจริงบนผิวคาน")
            # เกจบนคานเทียบความเครียดตามแนวคานเท่านั้น: ทิศที่กรอกต่างจากแนวคานมาก = ค่าที่อ่านไม่ใช่ปริมาณเดียวกัน
            ang = ev.beam_axis_deg(p)
            dd = abs((float(p["dir"]) - ang + 90.0) % 180.0 - 90.0)
            if p.get("dir_set", bool(p["dir"])) and dd > 15.0:
                row.update(status="info", err_pct=None)
                row["note"] = ((row.get("note", "") + " · ") if row.get("note") else "") + (
                    f"ทิศเกจ {p['dir']:g}° ไม่ตรงแนว{row['member_label'] or 'คาน'} (คานวางที่ {ang:.0f}° จากแนวยาวรถ) "
                    "— เกจบนคานโปรแกรมเทียบได้เฉพาะความเครียดตามแนวคาน จึงไม่ตัดสินจุดนี้ ให้ติดเกจตามแนวคาน "
                    f"แล้วกรอกทิศ {ang:.0f}° หรือเว้นว่าง")
        if typ in TRUCK_W:
            # ชั่งรถทั้งคัน: น้ำหนักรถเปล่าเป็นค่าที่ผู้ใช้กรอก (คู่มือรถ/ใบชั่งรถเปล่า) น้ำมันและอุปกรณ์บนรถต่างกันได้ — แสดงส่วนต่าง ไม่ตัดสิน
            ax, _why = ev.truck_axles(1.0)
            v_ = s["vehicle"]
            row.update(status="info", err_in_unit=True, tol="ไม่ตัดสิน")
            row["note"] = (f"โปรแกรมคิดจาก: รถเปล่าที่กรอก หน้า {float(v_['kerb_front']):,.0f} + หลัง {float(v_['kerb_rear']):,.0f} กก. "
                           f"+ กระบะตามโมเดล {ax['body_kg']:,.0f} กก. (ศูนย์ถ่วงห่างหน้ากระบะ {ax['cg_x']:,.0f} มม.)"
                           + (f" + เฟรมล่าง/อุปกรณ์ที่กรอก {float(v_.get('kit_kg') or 0):,.0f} กก." if float(v_.get("kit_kg") or 0) else "")
                           + (f" + ของทดสอบ {ax['load_kg']:,.0f} กก." if ax["load_kg"] else "")
                           + " · คิดว่าไม่มีคนบนรถตอนชั่ง — ไม่ตัดสินผ่าน/ไม่ผ่าน: น้ำหนักรถเปล่าเป็นค่าที่กรอก น้ำมันและอุปกรณ์บนรถต่างกันได้ "
                             "ถ้าต่างมาก ให้ตรวจข้อมูลรถ และน้ำหนักส่วนที่ไม่อยู่ในโมเดล")
        if typ == "tilt_max":
            ht_ = body.hoist_travel(s["lift"])
            row["note"] = (f"มุมยกสุดจากกลไกในแบบ {lin:.1f}° — หยุดเพราะ{TILT_BY.get(ht_['by'], '')} · คิดจากตำแหน่งสลักและความยาวกระบอกที่กรอก "
                           "ไม่คิดระยะคลอนของสลักและการยุบของช่วงล่าง · วัดมุมของพื้นกระบะเทียบกับตอนวางราบ (รถจอดเอียงให้หักมุมตอนวางราบออก) "
                           "· เกณฑ์ ±2° เป็นเกณฑ์ของโปรแกรมเอง"
                           + ("" if j["status"] == "pass" else " — ต่างเกินเกณฑ์: ตรวจตำแหน่งสลัก ความยาวกระบอก และตัวหยุดมุมยกกับของจริง"))
        if typ == "accel":
            row["note"] = (f"ตัวคูณแรงกระแทกจากการวัด 1 + {meas:g} = {1 + meas:.2f} · ที่ใช้คำนวณ {s['df']:g}"
                           + ("" if j["status"] == "pass" else " — ต่ำกว่าที่วัดได้ ให้ปรับเทียบ"))
        if p["ref"] == "mount":
            row["member_label"] = "คานยาว"
            if ev._mount_spring(p) is None:
                row["note"] = ("ในแบบจุดยึดเป็นแบบยึดแน่น (ไม่ยุบ) โปรแกรมจึงได้ 0 "
                               "— ถ้าวัดได้ว่ายุบ ให้กดปรับเทียบความแข็งจุดยึด")
        if typ == "thickness" and len(p["values"]) > 1:
            row["note"] = f"เฉลี่ย {len(p['values'])} จุด ({min(p['values']):g}–{max(p['values']):g} มม.)"
        if multi:
            row["steps"] = []
            for kk, v in zip(steps, p["values"]):
                mk, _ = _model(ev, p, kk)
                if mk is not None and box_rng:
                    mk, _ = _merge_box(mk, ev2, p, kk)
                if mk is None:
                    row["steps"].append({"pct": float(kk * 100), "measured": float(v), "model": None, "lo": None, "hi": None})
                    continue
                lo_k, hi_k = min(mk["held"], mk["free"]), max(mk["held"], mk["free"])
                row["steps"].append({"pct": float(kk * 100), "measured": float(v), "model": float(mk["lin"]),
                                     "lo": float(lo_k) if has_rng else None, "hi": float(hi_k) if has_rng else None})
        if p.get("unload") is not None and typ in NEED_XY:
            rel_, ab_ = TOL.get(typ, (0.15, 0.0))
            big = abs(p["unload"]) > max(0.10 * abs(meas), ab_)
            row["unload"] = {"measured": p["unload"], "flag": bool(big),
                             "text": (f"ค่าค้างหลังเอาของออก {p['unload']:g} {row['unit']}"
                                      + (" — มากเกิน 10 % ของค่าที่วางเต็ม: อาจเสียรูปถาวร จุดต่อเลื่อน หรือเกจขยับ ให้ตรวจ"
                                         if big else " (คืนรูป โมเดลคาดว่าเป็น 0)"))}
        rows.append(row)
    judged = [r for r in rows if r["status"] != "info"]
    nf = sum(r["status"] == "fail" for r in judged)
    status = "info" if not judged else ("fail" if nf else "pass")
    return {"rows": rows, "status": status, "n": len(judged), "n_fail": nf,
            "n_box": sum(1 for r in rows if r.get("box_status") in ("in", "near")),
            "support": rec["support"], "support_label": SUPPORTS[rec["support"]],
            "load_kg": sum(q["kg"] for q in rec["loads"]), "steps": rec["steps"],
            "kind": s["kind"], "name": s.get("name", ""), "seconds": round(time.time() - t0, 2),
            "stamp": None}


def _merge_box(mv: dict, ev2: "_Eval", p: dict, k: float) -> tuple[dict, dict | None]:
    """รวมค่าของแบบแผ่นผนังช่วยรับเข้าในช่วงที่คาด: lin = เสา + ขอบบน (ตัดสิน) · held/free = ขอบล่าง/บนของทุกแบบ"""
    try:
        m2, _ = _model(ev2, p, k)
    except ValueError:
        m2 = None
    if m2 is None:
        return mv, None
    vals = [float(v) for v in (mv["held"], mv["free"], m2["held"], m2["free"])]
    if abs(float(m2["lin"]) - float(mv["lin"])) <= 1e-9:
        return mv, None
    return ({"lin": float(mv["lin"]), "held": min(vals), "free": max(vals)},
            {"frame": float(mv["lin"]), "skin": float(m2["lin"])})


# ------------------------------------------------------------------ ปรับเทียบ (B2 / B5)
def _prov(rec: dict, value: str, mid=None, extra=None) -> dict:
    out = {"value": value, "date": rec.get("date"), "serial": rec.get("serial_no") or None,
           "mid": mid, "no": mno(mid) if mid else None}
    out.update(extra or {})
    return out


def _with_calib(spec: dict, param: str, prov: dict, patch: dict | None = None) -> dict:
    s = copy.deepcopy(body.normalize(spec))
    if patch:
        s = body._merge(s, patch)
    s.setdefault("calib", {})
    s["calib"] = dict(s.get("calib") or {})
    s["calib"][param] = prov
    return s


def _quick(spec: dict) -> dict:
    """หางเปล่า/กระบะเปล่า: น้ำหนักในโมเดล เหล็ก แรงกดลูกบอล — แก้เฉพาะกรณีทดสอบ (ไม่มีของ)"""
    rec = {"support": "tow" if body.normalize(spec)["kind"] == "trailer" else "rest", "loads": []}
    c = _run(spec, rec)
    ev = _Eval(c, spec)
    mass = body.mass_groups(c["m"], c["meta"])
    bxi = c["meta"].get("box") or {}
    out = {"model_kg": -float(c["r0"]["applied"][2]) / G * 1000, "steel_kg": sum(mass.values()) - mass.get(body.LUMP, 0.0),
           "ball": ev.reac_kg(BALL, 0.0) if ev.s["kind"] == "trailer" else None,
           "placed": c["meta"].get("extra_placed") or [],
           # ผนังตู้ในโมเดลที่ยังไม่ได้หักจาก extra_kg (extra_kg = 0 ตอนชั่ง) — ต้องบวกกลับตอนเก็บ (2.13)
           "box_short": float((bxi.get("deduct") or {}).get("short") or 0.0)}
    return out


def weigh_calibrate(spec: dict, weighed: dict) -> dict:
    """ปรับเทียบน้ำหนักกับใบชั่ง (B2)

    extra_kg = น้ำหนักที่ชั่งได้ − น้ำหนักในโมเดล (ไม่รวมส่วนเพิ่มเดิม) − ล้อเพลาแหนบ
    extra_x  = ศูนย์ถ่วงของส่วนเพิ่ม จากแรงกดลูกบอลที่ชั่งได้ (สมดุลโมเมนต์รอบชุดเพลา) — เฉพาะหางลาก
    จำกัด extra_x ไว้ L/3–2L/3 · เตือนเมื่อ extra_kg ติดลบ หรือเกินครึ่งของเหล็ก · เก็บน้ำหนักเหล็กตอนชั่งไว้
    (แก้แบบทีหลัง: น้ำหนักที่ควรชั่งได้ = ใบชั่ง + เหล็กที่เปลี่ยน)"""
    s = body.normalize(spec)
    L = float(s["L"])
    total = _numv(weighed.get("total"), "น้ำหนักรวมที่ชั่งได้", lo=1)
    ball = weighed.get("ball")
    ball = None if ball in (None, "") else _numv(ball, "แรงกดลูกบอลที่ชั่งได้")
    if ball is not None and s["kind"] != "trailer":
        ball = None
    s0 = copy.deepcopy(s)
    s0["extra_kg"] = 0
    s0.pop("extra_x", None)
    q0 = _quick(s0)
    uns = float(s.get("unsprung_kg") or 0) if s["kind"] == "trailer" else 0.0
    extra = total - q0["model_kg"] - uns
    warn = []
    if extra < -0.02 * total:
        return {"ok": False, "mismatch": True, "param": "weigh",
                "msg": (f"แบบกับของจริงไม่ตรงกัน ให้ตรวจ: ชั่งได้ {total:,.0f} กก. น้อยกว่าน้ำหนักในโมเดล "
                        f"{q0['model_kg'] + uns:,.0f} กก. (เหล็ก {q0['steel_kg']:,.0f} กก.) เกิน 2 % "
                        "— ตรวจความหนาเหล็กจริง (อาจบางกว่าแบบ) ชิ้นส่วนที่ไม่ได้ติดตั้ง หรือใบชั่ง"),
                "before": {"model_kg": q0["model_kg"] + uns + float(s.get("extra_kg") or 0)}}
    if extra < 0:
        warn.append(f"ชั่งได้น้อยกว่าโมเดล {-extra:,.0f} กก. (ไม่เกิน 2 %) — ใช้ส่วนเพิ่ม 0 กก.")
        extra = 0.0
    if extra > 0.5 * q0["steel_kg"]:
        warn.append(f"ส่วนที่ไม่อยู่ในโมเดล {extra:,.0f} กก. เกินครึ่งของเหล็กในโมเดล ({q0['steel_kg']:,.0f} กก.) "
                    "— ตรวจว่าชิ้นส่วนหลักอยู่ในโมเดลครบ (ผนังตู้ โครงหลังคา ประตู ควรอยู่ในรายการน้ำหนักเพิ่มเฉพาะจุด)")
    cx = None
    # ผนังตู้ในโมเดล (2.13): โปรแกรมหักน้ำหนักผนังจาก extra_kg ตอนคำนวณ (extra_kg = รวมผนังตู้) — เก็บส่วนที่ไม่อยู่ในโมเดล
    # บวกผนังที่ยังไม่ได้หักตอนชั่ง จึงได้น้ำหนักรวมเท่าใบชั่งพอดี ไม่นับผนังซ้ำ
    store = extra + q0["box_short"]
    # ไม่ปัดเศษค่าที่เก็บ: เหล็ก + ส่วนเพิ่ม ต้องเท่าใบชั่งพอดี (ปัดแล้วชั่งได้เท่าเกณฑ์พอดีกลายเป็นเกิน 0.04 กก. "ไม่ผ่าน")
    out = {"ok": True, "param": "weigh", "extra_kg": round(store, 3), "warn": warn,
           "steel_kg_at_weigh": round(q0["steel_kg"], 3), "model_kg_without_extra": round(q0["model_kg"] + uns, 1)}
    if q0["box_short"] > 0:
        out["box_in_extra_kg"] = round(q0["box_short"], 1)
    patch = {"extra_kg": round(store, 3)}
    if ball is not None and extra > 1:
        ax, xc = float(s["tow"]["axle_x"]), float(s["tow"]["coupling_x"])
        cx = ax - (ball - q0["ball"]) * (ax - xc) / extra
        lo, hi = L / 3, 2 * L / 3
        if not (lo <= cx <= hi):
            warn.append(f"ศูนย์ถ่วงส่วนที่ไม่อยู่ในโมเดลจากใบชั่งได้ x={cx:,.0f} มม. อยู่นอกช่วงที่เป็นไปได้ "
                        f"{lo:,.0f}–{hi:,.0f} มม. — ใช้ค่าขอบ ตรวจตำแหน่งเพลา/หัวลากในแบบ และวิธีชั่งลูกบอล (หัวลากต้องอยู่ระดับลาก)")
            cx = min(max(cx, lo), hi)
        for _ in range(3):                               # ยืนยันด้วยโมเดล (เพลาไม่มีโตงเตง: สมดุลไม่ตรงพอดี)
            q1 = _quick({**s, "extra_kg": store, "extra_x": cx})
            err = q1["ball"] - ball
            if abs(err) <= 1.0 or any(p.get("clamped") for p in q1["placed"]):
                break
            cx = min(max(cx + err * (ax - xc) / extra, lo), hi)
        if any(p.get("clamped") for p in q1["placed"]):
            warn.append("วางส่วนที่ไม่อยู่ในโมเดลให้ศูนย์ถ่วงตามใบชั่งได้ไม่ถึง (น้ำหนักทุกจุดต้องไม่ติดลบ) "
                        "— ให้ระบุน้ำหนักชิ้นใหญ่ (ผนังหน้า ประตูท้าย) ในรายการน้ำหนักเพิ่มเฉพาะจุด")
        patch["extra_x"] = round(cx, 1)
        out.update(extra_x=round(cx, 1), ball_after=round(q1["ball"], 1))
    q2 = _quick({**s, **patch})
    qs = _quick(s)                                   # "ก่อนปรับ" = แบบปัจจุบัน (รวมส่วนเพิ่มเดิม) — ทั้งน้ำหนักรวมและลูกบอล
    out["total_after"] = round(q2["model_kg"] + uns, 1)
    out["total_before"] = round(qs["model_kg"] + uns, 1)
    if "ball_after" in out:
        out["ball_before"] = round(qs["ball"], 1)
    prov = _prov(weighed, f"{extra:,.0f} กก." + (f" ศูนย์ถ่วง x={cx:,.0f} มม." if cx is not None else ""),
                 weighed.get("mid"), {"total": total, "ball": ball, "steel_kg_at_weigh": round(q0["steel_kg"], 3)})
    out["spec"] = _with_calib(s, "weigh", prov, patch)
    if cx is None and "extra_x" in out["spec"]:
        out["spec"].pop("extra_x", None)
    out["value"] = prov["value"]
    return out


PARAMS = {"weigh": "น้ำหนักจากใบชั่ง (ส่วนที่ไม่อยู่ในโมเดล และศูนย์ถ่วง)", "inplane": "ขอบแผ่นพื้น (ยึดแน่น/เลื่อนได้)",
          "mounts_k": "ความแข็งจุดยึด", "weld": "การเชื่อมแผ่นพื้นกับคาน", "df": "ตัวคูณแรงกระแทก",
          "thickness": "ความหนาวัดจริง (ของที่ผลิต)", "box": "ผนังตู้หางลาก (ความแข็งแผ่นผนัง จากท้ายตกที่วัด)"}


def params_for(spec: dict, rec: dict) -> list:
    """เรื่องที่ผลวัดชุดนี้ใช้ปรับเทียบได้"""
    s = body.normalize(spec)
    ts = {p["type"] for p in rec.get("points") or []}
    refs = {p.get("ref") for p in rec.get("points") or []}
    out = []
    if "weigh_total" in ts and not rec.get("loads"):
        out.append("weigh")
    if refs & {"bay"} and s["floor"].get("structural", True):
        out.append("inplane")
    if "mount" in refs and rec.get("support") != "stands":
        out.append("mounts_k")
    if any(_weld_point(p) for p in rec.get("points") or []) and s["floor"].get("structural", True):
        out.append("weld")
    if "accel" in ts:
        out.append("df")
    if "thickness" in ts:
        out.append("thickness")
    bx = body.box_model(s)
    if bx and (bx["shear"] == "skin" or bx["cal"]) and rec.get("loads") and any(_box_point(p) for p in rec.get("points") or []):
        out.append("box")
    return out


def _box_point(p: dict) -> bool:
    """จุดวัดท้ายตกเทียบเส้นหัวลาก–เพลา (ระยะยุบ/ระดับ) — ใช้ปรับเทียบผนังตู้"""
    return p.get("type", "defl") in ("defl", "level") and p.get("ref") == "tow_line"


def _weld_point(p: dict) -> bool:
    """จุดวัดที่ไวต่อการเชื่อมแผ่นพื้นกับคาน: Strain gauge · ระยะยุบของคานขวาง · พื้นยุบเทียบไม้บรรทัดพาดคานขวาง
    ไม่ใช้ระยะยุบรวมของทั้งคัน (ท้ายตกเทียบเส้นหัวลาก–เพลา เทียบพื้น ที่ไม่ได้อยู่บนคานขวาง) และจุดยึด — การเชื่อมเปลี่ยนค่าเหล่านี้น้อยกว่าเกณฑ์"""
    t = p.get("type")
    if t == "strain":
        return True
    if t in ("defl", "level"):
        return p.get("ref") == "bay" or (p.get("member") == "cross" and p.get("ref") != "mount")
    return False


def _err_rms(rows: list) -> float | None:
    """ค่าคลาดรวม (RMS) — ใช้ค่าคลาดเดียวกับที่ตาราง (จากช่วงที่คาด เมื่อมีช่วง) ไม่ใช่จากค่าเชิงเส้น"""
    e = [r["err_pct"] for r in rows if r.get("err_pct") is not None and r["status"] != "info"]
    return float(math.sqrt(sum(v * v for v in e) / len(e))) if e else None


def _refuse(param: str, msg: str, **kw) -> dict:
    return {"ok": False, "param": param, "label": PARAMS.get(param, param), "mismatch": True,
            "msg": "แบบกับของจริงไม่ตรงกัน ให้ตรวจ: " + msg, **kw}


def calibrate(spec: dict, rec: dict, param: str, mid=None) -> dict:
    """ปรับเทียบทีละเรื่อง ในช่วงที่เป็นไปได้ (B5) — คืน {ok, value, spec ใหม่ (มีที่มา), before/after, msg, warn}"""
    t0 = time.time()
    rec = clean(rec, spec)
    s = body.normalize(spec)
    if param not in PARAMS:
        raise ValueError(f"ไม่รู้จักเรื่องที่จะปรับเทียบ '{param}'")
    if param not in params_for(s, rec):
        raise ValueError(f"ผลวัดชุดนี้ใช้ปรับเทียบ{PARAMS[param]}ไม่ได้ — ต้องมีจุดวัดชนิดที่เกี่ยวข้อง")
    lab = PARAMS[param]
    if param == "weigh":
        tot = next(p["values"][-1] for p in rec["points"] if p["type"] == "weigh_total")
        ball = next((p["values"][-1] for p in rec["points"] if p["type"] == "weigh_ball"), None)
        out = weigh_calibrate(s, {"total": tot, "ball": ball, "date": rec["date"], "serial_no": rec["serial_no"],
                                  "mid": mid})
    elif param == "df":
        g = max(p["values"][-1] for p in rec["points"] if p["type"] == "accel")
        df = round(1.0 + g, 2)
        if not (DF_BOUNDS[0] <= df <= DF_BOUNDS[1]):
            return _refuse(param, f"ความเร่งที่วัดได้ {g:g} g ให้ตัวคูณ {df:g} อยู่นอกช่วงที่เป็นไปได้ "
                                  f"{DF_BOUNDS[0]:g}–{DF_BOUNDS[1]:g} — ตรวจการติดตั้งเครื่องวัด หน่วย (g) และการกรองสัญญาณ")
        warn = []
        if df < float(s["df"]):
            warn.append(f"ตัวคูณลดจาก {s['df']:g} เป็น {df:g} ตามผลวัด — ใช้ได้เฉพาะเส้นทาง/สภาพถนนที่วัดเท่านั้น")
        out = {"ok": True, "param": param, "value": f"{df:g}", "warn": warn,
               "spec": _with_calib(s, "df", _prov(rec, f"{df:g} (ความเร่ง 99 % = {g:g} g)", mid), {"df": df}),
               "before": {"df": s["df"]}, "after": {"df": df}}
    elif param == "thickness":
        mem, warn, rows = {}, [], []
        for p in rec["points"]:
            if p["type"] != "thickness":
                continue
            nom = nominal_t(s, p["member"])
            t = float(np.mean(p["values"]))
            if nom is None:
                warn.append(f"{MEMBERS.get(p['member'])}: ไม่มีในแบบนี้")
                continue
            if not (0.5 * nom <= t <= 1.5 * nom):
                rows.append(f"{MEMBERS.get(p['member'])} วัดได้ {t:g} มม. แบบ {nom:g} มม.")
                continue
            mem[p["member"]] = {**((s.get("asbuilt") or {}).get("members") or {}).get(p["member"], {}), "t": round(t, 2)}
        if rows and not mem:
            return _refuse(param, "ความหนาที่วัดต่างจากแบบเกินครึ่ง — " + " · ".join(rows) + " ตรวจว่าวัดถูกชิ้น/ถูกหน่วย")
        warn += [f"ไม่ใช้: {r} (ต่างเกินครึ่ง)" for r in rows]
        ab = copy.deepcopy(s.get("asbuilt") or {})
        ab.setdefault("members", {}).update(mem)
        if rec.get("serial_no") and not ab.get("serial"):
            ab["serial"] = rec["serial_no"]
        txt = " · ".join(f"{MEMBERS[g]} {v['t']:g} มม." for g, v in mem.items())
        out = {"ok": True, "param": param, "value": txt, "warn": warn,
               "spec": _with_calib(s, "thickness", _prov(rec, txt, mid), {"asbuilt": ab})}
    elif param == "inplane":
        out = _cal_inplane(s, rec, mid)
    elif param == "mounts_k":
        out = _cal_mounts(s, rec, mid)
    elif param == "box":
        out = _cal_box(s, rec, mid)
    else:
        out = _cal_weld(s, rec, mid)
    out.setdefault("label", lab)
    out["seconds"] = round(time.time() - t0, 2)
    return out


def _rows_for(cmp_: dict, pred) -> list:
    return [r for r in cmp_["rows"] if pred(r) and r["status"] != "info"]


def _cal_inplane(s: dict, rec: dict, mid) -> dict:
    """ขอบแผ่นพื้นจากพื้นยุบที่วัดเทียบไม้บรรทัดพาดคานขวาง — ตัดสินแบบเดียวกับตารางเทียบ:
    อยู่ในช่วง [ยึดแน่น, เลื่อนได้] (หรือห่างขอบช่วงไม่เกินเกณฑ์ ±15 %) = ตรงกับโมเดล
    · ใกล้ขอบแบบใดแบบหนึ่ง (ไม่เกินเกณฑ์) และไกลอีกแบบ = ใช้แบบนั้น · อยู่กลางช่วง = ขอบยึดบางส่วน (ตัดสินที่ค่าบนต่อไป)
    · นอกช่วงเกินเกณฑ์ = แบบกับของจริงไม่ตรงกัน"""
    ctx = _run(s, rec)
    ev = _Eval(ctx, s)
    pts = [p for p in rec["points"] if p["type"] in ("defl", "level") and p["ref"] == "bay"]
    if not ev.fields(1.0)["on"]:
        return {"ok": False, "param": "inplane", "mismatch": False,
                "msg": "แผ่นพื้นยุบไม่ถึง 0.3 เท่าความหนาที่น้ำหนักทดสอบ — ขอบแผ่นยึดแน่นกับเลื่อนได้ให้ค่าเท่ากัน "
                       "ปรับเทียบเรื่องนี้ไม่ได้ (ไม่จำเป็น) · ถ้าต้องการ ให้ทดสอบด้วยน้ำหนักมากขึ้น"}
    rel, ab = TOL["defl"]
    rows, err = [], {md: [] for md in plate_nl.MODES}
    for p in pts:
        mv = _model(ev, p, 1.0)[0]
        m = float(p["values"][-1])
        lo, hi = min(mv["held"], mv["free"]), max(mv["held"], mv["free"])
        dev = 0.0 if lo <= m <= hi else min(abs(m - lo), abs(m - hi))
        rows.append({"name": p["name"], "m": m, "lin": mv["lin"], "held": mv["held"], "free": mv["free"],
                     "lo": lo, "hi": hi, "dev": dev, "allowed": max(rel * abs(m), ab)})
        for md in plate_nl.MODES:
            err[md].append(((mv[md] - m) / m) if abs(m) > 1e-9 else 0.0)
    cand = {plate_nl.MODE_LABEL[md]: round(100 * math.sqrt(sum(e * e for e in v) / len(v)), 1) for md, v in err.items()}
    # ก่อนปรับ = ค่าที่ใช้ตัดสินอยู่ตอนนี้ (ขอบที่ปรับเทียบไว้ หรือค่าบน = เลื่อนได้) ไม่ใช่ค่าเชิงเส้น
    cur = plate_nl.judged_mode(s) or "free"
    before = {"rms_pct": cand[plate_nl.MODE_LABEL[cur]], "mode": cur}
    bad = [f"{r['name']} วัด {r['m']:.2f} มม. ช่วงที่คาด {r['lo']:.2f}–{r['hi']:.2f} มม." for r in rows if r["dev"] > r["allowed"]]
    if bad:
        return _refuse("inplane", "พื้นยุบที่วัดได้อยู่นอกช่วงที่โปรแกรมคาด (ขอบแผ่นยึดแน่น–เลื่อนได้) เกินเกณฑ์ ±15 % — "
                       + " · ".join(bad) + " — ตรวจความหนาแผ่น การเชื่อมแผ่นกับคาน ตำแหน่งคานขวาง และวิธีวัด (ไม้บรรทัดพาดคานขวาง)",
                       before=before, candidates=cand)
    # ใกล้แบบไหน: ทุกจุดอยู่ในเกณฑ์ของแบบนั้น และบางจุดอยู่นอกเกณฑ์ของอีกแบบ
    fit = {md: all(abs(r[md] - r["m"]) <= r["allowed"] for r in rows) for md in plate_nl.MODES}
    if fit["held"] != fit["free"]:
        best = "held" if fit["held"] else "free"
        txt = plate_nl.MODE_LABEL[best]
        rms = math.sqrt(sum(e * e for e in err[best]) / len(err[best]))
        # ค่าคลาดก่อน/หลัง = เทียบค่าเดี่ยวของขอบแต่ละแบบ (ไม่ใช่ช่อง "คลาด" ของตารางเทียบ ที่คิดจากช่วงที่คาด)
        return {"ok": True, "param": "inplane", "value": txt, "warn": [], "same": best == cur,
                "before": before, "after": {"rms_pct": round(100 * rms, 1), "mode": best}, "candidates": cand,
                "spec": _with_calib(s, "inplane", _prov(rec, txt, mid), {"floor": {"inplane": best}})}
    # อยู่ระหว่างสองแบบ (หรือใกล้ทั้งสองแบบจนแยกไม่ได้): ขอบยึดบางส่วน — ตรงกับโมเดล ไม่เปลี่ยนแบบที่ใช้ตัดสิน
    fr = [(r["m"] - r["held"]) / (r["free"] - r["held"]) for r in rows if abs(r["free"] - r["held"]) > 1e-9]
    f = min(max(sum(fr) / len(fr), 0.0), 1.0) if fr else None
    txt = "ขอบแผ่นยึดบางส่วน (อยู่ระหว่างยึดแน่นกับเลื่อนได้)" + (f" ราว {f * 100:.0f} % ทางเลื่อนได้" if f is not None else "")
    warn = ["พื้นยุบที่วัดได้อยู่ในช่วงที่โปรแกรมคาด (ตรงกับตารางเทียบ) — ขอบแผ่นยึดไม่เต็มที่ ซึ่งเป็นปกติของของจริง "
            "โปรแกรมยังตัดสินพื้นที่ค่าบน (ขอบเลื่อนได้) ต่อไป ซึ่งปลอดภัยไว้ก่อน"]
    s2 = _with_calib(s, "inplane", _prov(rec, txt, mid, {"fraction": None if f is None else round(f, 2)}))
    if isinstance(s2.get("floor"), dict):
        s2["floor"].pop("inplane", None)                 # ไม่ล็อกเป็นแบบใดแบบหนึ่ง: ใช้ค่าบน (ปลอดภัยไว้ก่อน)
    return {"ok": True, "param": "inplane", "value": txt, "warn": warn, "partial": True,
            "candidates": cand, "spec": s2}


def _cal_mounts(s: dict, rec: dict, mid) -> dict:
    pts = [p for p in rec["points"] if p["type"] in ("defl", "level") and p["ref"] == "mount"]
    meas = np.array([p["values"][-1] for p in pts])
    if (meas <= 0).all():
        return _refuse("mounts_k", "จุดยึดไม่ยุบเลย (ค่าที่วัดเป็นศูนย์หรือติดลบ) — ตรวจทิศของไดอัลเกจ")
    k = float((s.get("mounts") or {}).get("k") or 5000.0)
    hist = []
    for _ in range(8):
        ctx = _run(s, rec, {"mounts": {"k": k}})
        ev = _Eval(ctx, s)
        R = []
        for p in pts:
            i = ev._mount_spring(p)
            f0, f1 = ctx["r0"]["springs"][i], ctx["r1"]["springs"][i]
            R.append(f1["force"] - f0["force"])
        R = np.array(R)
        den = float((R * meas).sum())
        if den <= 0:
            return _refuse("mounts_k", "ทิศการยุบที่วัดได้กลับกับแรงที่จุดยึด — ตรวจตำแหน่งจุดวัดและทิศไดอัลเกจ")
        k_new = float((R * R).sum()) / den             # กำลังสองน้อยที่สุดของ (R/k − δ) บน 1/k
        hist.append(round(k_new))
        if abs(k_new - k) <= 0.005 * k:
            k = k_new
            break
        k = min(max(k_new, K_BOUNDS[0] / 4), K_BOUNDS[1] * 4)
    if k < K_BOUNDS[0]:
        return _refuse("mounts_k", f"จุดยึดยุบมากเกินจริง (ความแข็งที่ได้ {k:,.0f} นิวตัน/มม. ต่ำกว่า {K_BOUNDS[0]:,.0f}) "
                                   "— ตรวจว่าน็อตยึดขันแน่น ไม่มีช่องว่างใต้จุดยึด และไดอัลเกจวัดคานยาวเทียบแชสซี")
    warn, patch = [], {"mounts": {"k": round(k)}}
    txt = f"{k:,.0f} นิวตัน/มม. ต่อจุด"
    if k > K_BOUNDS[1]:
        patch = {"mounts": {"k": None}}
        txt = "แข็ง (ยึดแน่น)"
        warn.append(f"ความแข็งที่ได้ {k:,.0f} นิวตัน/มม. เกิน {K_BOUNDS[1]:,.0f} — ใช้แบบยึดแน่น")
    ns = _with_calib(s, "mounts_k", _prov(rec, txt, mid), patch)
    after = compare(ns, rec)
    rows = _rows_for(after, lambda r: r["ref"] == "mount")
    if any(r["status"] == "fail" for r in rows):
        warn.append("ปรับแล้วบางจุดยังต่างเกินเกณฑ์ ±15 % — จุดยึดแต่ละจุดแข็งไม่เท่ากัน ให้ตรวจจุดที่ต่างมาก")
    return {"ok": True, "param": "mounts_k", "value": txt, "warn": warn, "iterations": hist,
            "after": {"rms_pct": round(_err_rms(rows) or 0, 1)}, "spec": ns}


BOX_ITER = 14          # รอบสูงสุดของการหาตัวคูณ (เส้นตัดแบบอิลลินอยส์บนสเกลลอการิทึม — ปกติ 4–7 รอบ)
BOX_STOP = 0.01        # หยุดเมื่อท้ายตกของโมเดลห่างค่าที่วัดไม่เกิน 1 % ของเกณฑ์ยอมรับ (±15 % → ราว 0.15 % ของค่าที่วัด)
BOX_NEAR_FRAME = 5.0   # ท้ายตกหลังปรับเทียบต่างจากแบบเสา + ขอบบนไม่เกินกี่ % จึงเรียกว่า "ใกล้แบบเสา + ขอบบน"


def _cal_box(s: dict, rec: dict, mid) -> dict:
    """ผนังตู้หางลาก (2.13 B5): หาตัวคูณความแข็งแผ่นผนัง (skin_E_factor) ที่ท้ายตกของโมเดลเท่ากับที่วัด

    ท้ายตกลดลงเมื่อแผ่นผนังแข็งขึ้นเสมอ (ทางเดียว) จึงหารากในช่วงได้ · ช่วงที่ยอมให้ BOX_EF_MIN–1
    (ที่ BOX_EF_MIN ท้ายตกห่างแบบเสา + ขอบบนไม่ถึง 1 % — ช่วงจึงต่อถึงแบบเสา + ขอบบนจริง)
    ค่าที่วัดอยู่นอกช่วง [แผ่นผนังแข็งเต็มที่, เสา + ขอบบน] เกินเกณฑ์ยอมรับ = แบบกับของจริงไม่ตรงกัน ไม่ปรับให้ตรง
    ค่าที่วัด = ค่าเฉลี่ยของทุกจุดท้ายตก (ค่าที่วางของครบ) · โมเดล = ค่าเฉลี่ยที่จุดเดียวกัน
    หาตัวคูณด้วยเส้นตัด (อิลลินอยส์) บน log ของตัวคูณ หยุดเมื่อห่างค่าที่วัดไม่เกิน BOX_STOP ของเกณฑ์ — ราว 6–9 รอบคำนวณ"""
    pts = [p for p in rec["points"] if _box_point(p)]
    meas = float(np.mean([p["values"][-1] for p in pts]))
    if meas <= 0:
        return _refuse("box", f"ท้ายตกที่วัดได้ {meas:g} มม. ไม่ได้ตกลง — ตรวจทิศของเกจ/กล้องระดับ และจุดอ้างอิง (เส้นหัวลาก–เพลา)")
    rel, ab = TOL["defl"]
    allowed = max(rel * abs(meas), ab)
    cache: dict = {}

    def tail(ef):
        key = round(math.log10(ef), 9)
        if key not in cache:
            ev = _Eval(_run(s, rec, _box_over(s, None, ef)), s)
            cache[key] = float(np.mean([ev.defl(p, 1.0)["lin"] for p in pts]))
        return cache[key]
    try:                                                   # เสา + ขอบบน (แผ่นผนังไม่ช่วยเลย) — ขอบอ่อนสุด
        ev_f = _Eval(_run(s, rec, {"box": {"skin_shear": "frame"}}), s)
        frame = float(np.mean([ev_f.defl(p, 1.0)["lin"] for p in pts]))
    except ValueError:                                     # ผนังไม่มีเสา: ไม่มีแบบเสา + ขอบบน
        frame = None
    lo_ef, hi_ef = body.BOX_EF_MIN, 1.0
    t_soft, t_stiff = tail(lo_ef), tail(hi_ef)
    lab_soft = f"แผ่นผนัง × {body.fmt_ef(lo_ef)}"
    rng = (f"แผ่นผนังแข็งเต็มที่ {t_stiff:.1f} มม. – {lab_soft} {t_soft:.1f} มม."
           + (f" · เสา + ขอบบน {frame:.1f} มม." if frame is not None else ""))
    before = {"tail_mm": round(frame if frame is not None else t_soft, 2), "stiff_mm": round(t_stiff, 2),
              "soft_mm": round(t_soft, 2), "soft_ef": lo_ef, "meas_mm": round(meas, 2)}
    if not t_stiff < t_soft:
        return _refuse("box", f"ท้ายตกของโมเดลไม่ลดลงเมื่อแผ่นผนังแข็งขึ้น ({rng}) — ตรวจความสูงผนัง เสา และตำแหน่งจุดวัด", before=before)
    soft = max(t_soft, frame) if frame is not None else t_soft
    if frame is not None and meas >= t_soft and meas <= frame + allowed:
        # ท้ายตกที่วัดเท่าหรือเกินแบบแผ่นผนังอ่อนสุด (ซึ่งห่างเสา + ขอบบนไม่ถึง 1 %): แผ่นผนังไม่ช่วยรับ — ตัดสินที่เสา + ขอบบน
        txt = f"แผ่นผนังไม่ช่วยรับ — ใช้เสา + ขอบบน (ท้ายตกที่วัด {meas:.1f} มม. · โมเดล {frame:.1f} มม.)"
        ns = _with_calib(s, "box", _prov(rec, txt, mid, {"ef": None, "meas_mm": round(meas, 2), "model_mm": round(frame, 2),
                                                         "range_mm": [round(t_stiff, 2), round(frame, 2)], "frame_mm": round(frame, 2)}),
                         {"box": {"skin_shear": "frame"}})
        return {"ok": True, "param": "box", "value": txt, "ef": None, "before": before, "after": {"tail_mm": round(frame, 2)},
                "warn": ["ท้ายตกที่วัดได้เท่าแบบที่แผ่นผนังไม่ช่วยรับ — ตัดสินที่เสา + ขอบบน ต่อไป (ไม่ได้แข็งขึ้นจากผนัง)"],
                "iterations": len(cache), "spec": ns}
    if meas > soft + allowed:
        return _refuse("box", f"ท้ายตกที่วัดได้ {meas:.1f} มม. มากกว่าโมเดลที่อ่อนที่สุด ({rng}) เกินเกณฑ์ ±15 % "
                              "— โครงล่างของจริงอ่อนกว่าแบบ: ตรวจหน้าตัดและความหนาคานยาว ตำแหน่งเพลา/หูแหนบ จุดเชื่อมผนังกับพื้น "
                              "และของที่วางตอนทดสอบ (น้ำหนัก ตำแหน่ง)", before=before)
    if meas < t_stiff - allowed:
        return _refuse("box", f"ท้ายตกที่วัดได้ {meas:.1f} มม. น้อยกว่าโมเดลที่แผ่นผนังแข็งเต็มที่ ({rng}) เกินเกณฑ์ ±15 % "
                              "— ของจริงแข็งกว่าที่ผนังข้างจะให้ได้: หลังคา ผนังหน้า ประตูท้ายช่วยรับ หรือแบบต่างจากของจริง "
                              "(ความสูงผนัง หน้าตัดคาน ตำแหน่งเพลา) · ตรวจวิธีวัด (ตั้งศูนย์ตอนหางเปล่า เทียบเส้นหัวลาก–เพลา)",
                       before=before)
    warn = []
    if meas >= t_soft:                                     # ไม่มีแบบเสา + ขอบบน (ผนังไม่มีเสา): ใช้ตัวคูณต่ำสุด
        ef = lo_ef
        warn.append(f"ท้ายตกที่วัดได้ {meas:.1f} มม. ใกล้แบบ{lab_soft} ({t_soft:.1f} มม.) — ใช้ตัวคูณต่ำสุด {body.fmt_ef(lo_ef)} "
                    "(แผ่นผนังแทบไม่ช่วยรับ เช่น ประตู แผ่นยึดรีเวทหลวม หรือแผ่นโก่ง)")
    elif meas <= t_stiff:
        ef = hi_ef
        warn.append(f"ท้ายตกที่วัดได้ {meas:.1f} มม. ใกล้แบบแผ่นผนังแข็งเต็มที่ ({t_stiff:.1f} มม.) — ใช้ตัวคูณ 1")
    else:
        # เส้นตัดแบบอิลลินอยส์บน x = log10(ตัวคูณ): f(x) = ท้ายตก − ค่าที่วัด · f(a) > 0 (อ่อน) · f(b) < 0 (แข็ง)
        a, b = math.log10(lo_ef), math.log10(hi_ef)
        fa, fb = t_soft - meas, t_stiff - meas
        stop = BOX_STOP * allowed
        side, c = 0, (a + b) / 2
        for _ in range(BOX_ITER):
            c = (a * fb - b * fa) / (fb - fa)
            w = b - a
            if not (a + 0.01 * w < c < b - 0.01 * w):       # จุดตัดชิดขอบเกินไป (ช่วงโค้งแบน): แบ่งครึ่งแทน
                c = (a + b) / 2
            fc = tail(10 ** c) - meas
            if abs(fc) <= stop:
                break
            if fc > 0:
                a, fa = c, fc
                if side > 0:
                    fb /= 2
                side = 1
            else:
                b, fb = c, fc
                if side < 0:
                    fa /= 2
                side = -1
        ef = 10 ** c
    got = tail(ef)
    txt = f"ความแข็งแผ่นผนัง × {body.fmt_ef(ef)} (ท้ายตกที่วัด {meas:.1f} มม. · โมเดล {got:.1f} มม.)"
    if frame is not None and frame > 0:
        # บอกตามผลที่คำนวณได้ ไม่ใช่ตามขนาดตัวคูณ: แผ่นบาง 0.7 มม. สูง 1.8 ม. ที่ตัวคูณ 0.001 ยังลดท้ายตกได้ราว 13 %
        pct = (frame - got) / frame * 100
        if pct <= BOX_NEAR_FRAME:
            warn.append(f"ท้ายตกหลังปรับเทียบ {got:.1f} มม. ใกล้แบบเสา + ขอบบน ({frame:.1f} มม. ต่างกัน {pct:.0f} %) "
                        "— แผ่นผนังของหางที่วัดช่วยรับน้อย ผลที่ตัดสินใกล้แบบเสา + ขอบบน")
        else:
            warn.append(f"ผลที่ตัดสินหลังปรับเทียบอาศัยแผ่นผนังช่วยรับ: ท้ายตกของโมเดล {got:.1f} มม. น้อยกว่าแบบเสา + ขอบบน "
                        f"({frame:.1f} มม.) {pct:.0f} % และความเค้นคานยาวที่ตัดสินก็ลดลงด้วย (ดูหน้าผลหลังใช้ค่านี้) "
                        "— ใช้ได้กับหางที่ผนังยึดแน่นเหมือนคันที่วัด (รีเวท/เชื่อมครบ แผ่นไม่ฉีกขาด)")
    ns = _with_calib(s, "box", _prov(rec, txt, mid, {"ef": round(ef, 7), "meas_mm": round(meas, 2), "model_mm": round(got, 2),
                                                     "range_mm": [round(t_stiff, 2), round(t_soft, 2)],
                                                     "frame_mm": round(frame, 2) if frame is not None else None}),
                     {"box": {"skin_E_factor": round(ef, 7), "skin_shear": "skin"}})
    return {"ok": True, "param": "box", "value": txt, "warn": warn, "ef": round(ef, 7),
            "before": before, "after": {"tail_mm": round(got, 2)}, "iterations": len(cache), "spec": ns}


WELD_TRY = ("continuous", {"pitch": 150.0}, {"pitch": 300.0}, "none")


def _weld_short(w) -> str:
    return "เชื่อมตลอดแนว" if w == "continuous" else "ไม่เชื่อม" if w == "none" else f"เชื่อมเป็นช่วงทุก {float(w['pitch']):g} มม."


def _cal_weld(s: dict, rec: dict, mid) -> dict:
    """การเชื่อมแผ่นพื้นจากจุดวัดที่ไวต่อการเชื่อม — เลือกได้เมื่อมีแบบเดียวที่ทุกจุดอยู่ในเกณฑ์ยอมรับ
    ถ้าหลายแบบอยู่ในเกณฑ์ทุกจุด ผลวัดแยกไม่ได้ภายในความคลาดเคลื่อนของการวัด = บอก "แยกไม่ได้" ไม่เปลี่ยนค่า"""
    names = {p["name"] for p in rec["points"] if _weld_point(p)}
    cands = list(WELD_TRY)
    cur = s["floor"].get("weld")
    if isinstance(cur, dict) and cur not in cands:
        cands.insert(1, cur)
    res = []
    for w in cands:
        try:
            c = compare(s, rec, over={"floor": {"weld": w}})
        except ValueError:
            continue
        rows = _rows_for(c, lambda r: r["name"] in names)
        if rows:
            res.append((w, _err_rms(rows) or 0.0, sum(r["status"] == "fail" for r in rows), len(rows)))
    if not res:
        return _refuse("weld", "ไม่มีจุดวัดที่ไวต่อการเชื่อม (Strain gauge · ระยะยุบคานขวาง · พื้นยุบเทียบไม้บรรทัด) ที่ใช้เทียบได้")
    tab = {_weld_short(w): round(e, 1) for w, e, _, _ in res}
    ok_ = sorted((t for t in res if t[2] == 0), key=lambda t: t[1])
    if not ok_:
        return _refuse("weld", "ไม่มีแบบการเชื่อมใด (ตลอดแนว เป็นช่วง ไม่เชื่อม) ที่ทำให้ทุกจุดอยู่ในเกณฑ์ — "
                       "ตรวจหน้าตัดคาน ความหนาแผ่น จุดรองรับ และของที่วางตอนทดสอบ", candidates=tab)
    if len(ok_) > 1:                      # หลายแบบอยู่ในเกณฑ์ยอมรับทุกจุด: ผลวัดชุดนี้บอกไม่ได้ว่าเป็นแบบไหน
        return {"ok": False, "param": "weld", "mismatch": False, "candidates": tab, "tie": True,
                "msg": ("แยกไม่ได้ — " + " · ".join(_weld_short(t[0]) for t in ok_)
                        + " ให้ผลอยู่ในเกณฑ์ยอมรับทุกจุด (ต่างกันน้อยกว่าความคลาดเคลื่อนที่ยอมให้ของการวัด) จึงไม่เปลี่ยนค่าเดิม "
                          "· ให้ติดเกจที่ผิวบนและล่างของคานขวางกลางช่วง หรือวัดคานขวางแอ่นเทียบจุดรองรับ ซึ่งต่างกันชัดตามแบบการเชื่อม")}
    best = ok_[0]
    txt = body.weld_label(best[0])
    warn = []
    if best[1] > 100 * TOL["defl"][0]:
        warn.append(f"ทุกจุดผ่านเกณฑ์ แต่ค่าคลาดรวมยังสูง ({best[1]:.0f} %) — ใช้ผลนี้อย่างระวัง ตรวจจุดที่คลาดมาก")
    return {"ok": True, "param": "weld", "value": txt, "warn": warn, "candidates": tab,
            "after": {"rms_pct": round(best[1], 1)},
            "spec": _with_calib(s, "weld", _prov(rec, txt, mid), {"floor": {"weld": best[0]}})}
