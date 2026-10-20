"""ความเค้นและระยะยุบของแผ่นพื้น

คิดแผ่นเป็นคานกว้าง 1,000 มม. พาดระหว่างคานรองพื้น ให้ค่าเป็นช่วงเสมอ
เพราะแผ่นที่เชื่อมติดคานต่อเนื่องมีพฤติกรรมอยู่ระหว่างวางอิสระกับยึดแน่นสองปลาย

ค่าเหล่านี้เป็นขอบเขตไว้ตรวจว่าผล FEA สมเหตุสมผล ไม่ใช่ค่าที่ใช้แทน FEA
"""
from __future__ import annotations

THICKNESSES = [1.6, 2.0, 2.5, 3.0, 4.0, 5.0]
SPANS = [250, 300, 350, 400, 450, 500]

# สัมประสิทธิ์โมเมนต์: วางอิสระ wL^2/8, ยึดแน่นที่ฐานรองรับ wL^2/12
K_STRESS_HI = 0.75    # = 6/8   (sigma = M/Z, Z = t^2/6 ต่อความกว้าง 1 มม.)
K_STRESS_LO = 0.50    # = 6/12
K_DEFL_HI = 0.15625   # = 5/32  (วางอิสระ, I = t^3/12)
DEFL_RATIO = 5.0      # ยุบแบบวางอิสระ / ยุบแบบยึดแน่น


def stress(p_mpa: float, span_mm: float, thk_mm: float) -> dict:
    """ความเค้นดัดสูงสุด (MPa) — คืนช่วงต่ำถึงสูง"""
    f = p_mpa * span_mm ** 2 / thk_mm ** 2
    return {"lo": K_STRESS_LO * f, "hi": K_STRESS_HI * f}


def deflection(p_mpa: float, span_mm: float, thk_mm: float,
               e_mpa: float) -> dict:
    """ระยะยุบสูงสุด (มม.) — คืนช่วงต่ำถึงสูง"""
    hi = K_DEFL_HI * p_mpa * span_mm ** 4 / (e_mpa * thk_mm ** 3)
    return {"lo": hi / DEFL_RATIO, "hi": hi}


def allowable(ys_mpa: float, df: float) -> float:
    return ys_mpa / df


def evaluate(p_mpa: float, span_mm: float, thk_mm: float,
             grade: dict, df: float) -> dict:
    """ประเมินหนึ่งชุด ความหนา x ระยะคาน"""
    e = float(grade["e_mpa"])
    ys = float(grade["ys_min"])
    s = stress(p_mpa, span_mm, thk_mm)
    d = deflection(p_mpa, span_mm, thk_mm, e)
    allow = allowable(ys, df)
    fos_lo = ys / s["hi"] if s["hi"] else None      # FoS ต่ำสุดมาจากความเค้นสูงสุด
    fos_hi = ys / s["lo"] if s["lo"] else None
    if s["hi"] <= allow:
        verdict, label = "pass", "ผ่านเกณฑ์"
    elif s["lo"] <= allow:
        verdict, label = "marginal", "ก้ำกึ่ง — ต้องพิสูจน์ด้วย FEA"
    else:
        verdict, label = "fail", "เกินเกณฑ์ — ต้องแก้แบบ"
    return {
        "pressure": p_mpa, "span": span_mm, "thk": thk_mm,
        "stress_lo": s["lo"], "stress_hi": s["hi"],
        "defl_lo": d["lo"], "defl_hi": d["hi"],
        "allow": allow, "fos_lo": fos_lo, "fos_hi": fos_hi,
        "span_over_defl": span_mm / d["hi"] if d["hi"] else None,
        "verdict": verdict, "label": label,
        "large_displacement": d["hi"] > 2 * thk_mm,
    }


def matrix(p_mpa: float, grade: dict, df: float,
           thicknesses=None, spans=None) -> list[dict]:
    """ตารางความหนา x ระยะคาน ทุกช่อง"""
    out = []
    for S in (spans or SPANS):
        for t in (thicknesses or THICKNESSES):
            out.append(evaluate(p_mpa, S, t, grade, df))
    return out


def suggest(p_mpa: float, grade: dict, df: float,
            max_defl_ratio: float = 150.0) -> list[dict]:
    """ตัวเลือกที่ผ่านทั้งเกณฑ์ความเค้นและเกณฑ์ระยะยุบ เรียงจากเหล็กบางก่อน"""
    ok = [c for c in matrix(p_mpa, grade, df)
          if c["verdict"] == "pass"
          and c["span_over_defl"] is not None
          and c["span_over_defl"] >= max_defl_ratio]
    return sorted(ok, key=lambda c: (c["thk"], -c["span"]))
