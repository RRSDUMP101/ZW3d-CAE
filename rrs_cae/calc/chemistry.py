"""เคมีและการตรวจรับวัสดุ"""
from __future__ import annotations

CE_TOLERANCE = 0.02   # ต่างจากใบเซอร์เกินนี้ถือว่าคีย์ผิด

CHEM_KEYS = ("c si mn p s cr mo ni al als b cu n nb ti v").split()


def _f(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def ce_iiw(h: dict) -> float:
    """CE IIW = C + Mn/6 + (Cr+Mo+V)/5 + (Ni+Cu)/15"""
    return (_f(h.get("c")) + _f(h.get("mn")) / 6
            + (_f(h.get("cr")) + _f(h.get("mo")) + _f(h.get("v"))) / 5
            + (_f(h.get("ni")) + _f(h.get("cu"))) / 15)


def pcm(h: dict) -> float:
    """Pcm = C + Si/30 + Mn/20 + Cu/20 + Ni/60 + Cr/20 + Mo/15 + V/10 + 5B"""
    return (_f(h.get("c")) + _f(h.get("si")) / 30 + _f(h.get("mn")) / 20
            + _f(h.get("cu")) / 20 + _f(h.get("ni")) / 60
            + _f(h.get("cr")) / 20 + _f(h.get("mo")) / 15
            + _f(h.get("v")) / 10 + 5 * _f(h.get("b")))


def ce_check(h: dict) -> dict:
    """เทียบ CE ที่คำนวณกับ CE ที่ผู้ผลิตให้มา — จับการคีย์ผิด"""
    calc = ce_iiw(h)
    cert = h.get("ce_cert")
    if cert in (None, ""):
        return {"ok": None, "calc": calc, "cert": None, "diff": None,
                "label": "ไม่มีค่าเทียบ"}
    diff = abs(calc - float(cert))
    ok = diff <= CE_TOLERANCE
    return {"ok": ok, "calc": calc, "cert": float(cert), "diff": diff,
            "label": "ตรงกัน" if ok else f"ต่าง {diff:.3f} — ตรวจการคีย์"}


def spec_check(h: dict, grade: dict | None) -> dict:
    """ตรวจรับเทียบสเปก — ใช้ค่าในใบเซอร์ก่อน ถ้าไม่มีจึงใช้ค่ามาตรฐานของเกรด"""
    g = grade or {}

    def lim(cert_key, grade_key):
        v = h.get(cert_key)
        return float(v) if v not in (None, "") else (
            float(g[grade_key]) if g.get(grade_key) not in (None, "") else None)

    ys_min = lim("spec_ys_min", "ys_min")
    ts_min = lim("spec_ts_min", "ts_min")
    ts_max = lim("spec_ts_max", "ts_max")
    el_min = lim("spec_el_min", "el_min")

    fails = []
    ys, ts, el = h.get("ys"), h.get("ts"), h.get("el")
    if ys_min is not None and ys not in (None, "") and float(ys) < ys_min:
        fails.append(f"YS {ys} ต่ำกว่าขั้นต่ำ {ys_min:g}")
    if ts_min is not None and ts not in (None, "") and float(ts) < ts_min:
        fails.append(f"TS {ts} ต่ำกว่าขั้นต่ำ {ts_min:g}")
    if ts_max is not None and ts not in (None, "") and float(ts) > ts_max:
        fails.append(f"TS {ts} เกินค่าสูงสุด {ts_max:g}")
    if el_min is not None and el not in (None, "") and float(el) < el_min:
        fails.append(f"%EL {el} ต่ำกว่าขั้นต่ำ {el_min:g}")

    if ys in (None, ""):
        return {"ok": None, "label": "ยังไม่มีผลทดสอบ", "fails": [],
                "limits": {"ys_min": ys_min, "ts_min": ts_min,
                           "ts_max": ts_max, "el_min": el_min}}
    return {"ok": not fails,
            "label": "ผ่าน" if not fails else "ตรวจซ้ำ — แจ้งจัดซื้อ",
            "fails": fails,
            "limits": {"ys_min": ys_min, "ts_min": ts_min,
                       "ts_max": ts_max, "el_min": el_min}}


def weldability(h: dict) -> dict:
    """ประเมินความยากในการเชื่อมจาก CE — เกณฑ์อ้างอิงทั่วไป ไม่ใช่ข้อกำหนด"""
    ce = ce_iiw(h)
    if ce <= 0.40:
        lv, note = "ง่าย", "เชื่อมได้โดยไม่ต้องอุ่นชิ้นงานก่อน"
    elif ce <= 0.45:
        lv, note = "ปานกลาง", "พิจารณาอุ่นชิ้นงานก่อนเชื่อมถ้าหนามาก"
    else:
        lv, note = "ต้องระวัง", "ควรอุ่นชิ้นงานก่อนเชื่อมและคุมความเร็วเย็นตัว"
    return {"ce": ce, "level": lv, "note": note}


def enrich(h: dict, grade: dict | None = None) -> dict:
    """เติมผลตรวจลงใน dict ของ heat"""
    out = dict(h)
    out["ce_calc"] = ce_iiw(h)
    out["pcm_calc"] = pcm(h)
    out["ce_check"] = ce_check(h)
    out["spec_check"] = spec_check(h, grade)
    out["weld"] = weldability(h)
    return out
