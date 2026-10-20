"""คำนวณโหลด — แรงดันบนพื้นกระบะจากขนาดและน้ำหนักบรรทุก"""
from __future__ import annotations

G = 9.81          # m/s^2
G_MM = 9810.0     # mm/s^2 สำหรับระบบหน่วย mm-N-MPa

# กรณีบรรทุก: rho = None หมายถึงใช้น้ำหนักพิกัดที่แจ้ง ไม่ขึ้นกับความหนาแน่น
CARGO_CASES = [
    {"key": "rated", "name": "พิกัดที่แจ้งลูกค้า", "rho": None,
     "note": "น้ำหนักตามที่ระบุ"},
    {"key": "soil", "name": "ดินร่วนเต็มขอบ", "rho": 1400,
     "note": "ตักเต็มกระบะ"},
    {"key": "sand", "name": "ทรายแห้งเต็มขอบ", "rho": 1500,
     "note": "กรณีออกแบบที่แนะนำ"},
    {"key": "rock", "name": "หินคลุกเต็มขอบ", "rho": 1600,
     "note": "ตักเต็มกระบะ"},
    {"key": "wet", "name": "ทรายชื้น/กรวดเต็มขอบ", "rho": 1800,
     "note": "กรณีหนักที่สุดที่พบได้จริง"},
]


def geometry(body: dict) -> dict:
    """พื้นที่พื้น (ตร.ม.) ความจุ (ลบ.ม.) และความหนาแน่นสูงสุดที่ไม่เกินพิกัด"""
    L, W, H = float(body["len_mm"]), float(body["wid_mm"]), float(body["ht_mm"])
    area = L * W / 1e6
    vol = L * W * H / 1e9
    payload = float(body["payload_kg"])
    return {"area_m2": area, "volume_m3": vol,
            "rho_max": payload / vol if vol else None,
            "len_mm": L, "wid_mm": W, "ht_mm": H, "payload_kg": payload}


def pressure(mass_kg: float, area_m2: float, df: float = 1.0) -> dict:
    """คืน Pressure เป็น MPa — แรงหารพื้นที่ แล้วคูณ Dynamic Factor"""
    force_n = mass_kg * G
    raw = force_n / (area_m2 * 1e6)          # N / mm^2 = MPa
    return {"force_n": force_n, "raw_mpa": raw, "design_mpa": raw * df}


def cases(body: dict) -> list[dict]:
    """คำนวณทุกกรณีบรรทุก เรียงตามรายการใน CARGO_CASES"""
    geo = geometry(body)
    df = float(body.get("df", 1.5))
    payload = geo["payload_kg"]
    out = []
    for c in CARGO_CASES:
        mass = payload if c["rho"] is None else c["rho"] * geo["volume_m3"]
        p = pressure(mass, geo["area_m2"], df)
        out.append({**c, "mass_kg": mass, "ratio": mass / payload if payload else None,
                    "force_n": p["force_n"], "p_raw": p["raw_mpa"],
                    "p_design": p["design_mpa"]})
    return out


def selected(body: dict) -> dict:
    """กรณีบรรทุกที่เลือกไว้ใน body_spec"""
    allc = cases(body)
    key = body.get("cargo_key", "sand")
    return next((c for c in allc if c["key"] == key), allc[0])


def summary(body: dict) -> dict:
    geo = geometry(body)
    allc = cases(body)
    sel = next((c for c in allc if c["key"] == body.get("cargo_key", "sand")),
               allc[0])
    heaviest = max(allc, key=lambda c: c["p_design"])
    return {"geometry": geo, "cases": allc, "selected": sel,
            "heaviest": heaviest,
            "overload_warning": geo["rho_max"] is not None and geo["rho_max"] < 1500}
