"""รุ่นของรูปแบบค่าแบบ (spec) ที่เก็บในทะเบียน และการแปลงแบบที่บันทึกจากโปรแกรมรุ่นเก่า

ทุกครั้งที่บันทึก ค่าแบบจะมี "v" = SPEC_VERSION ติดไปด้วย
แบบที่บันทึกก่อนมีเลขรุ่น (ไม่มี "v") อ่านจากทะเบียนแล้วต้องผ่าน migrate_saved() ก่อนใช้:
ค่าที่โปรแกรมรุ่นหลังเพิ่มเข้ามา ต้องเติมด้วยค่าที่ทำให้ได้โครงสร้างเดิมที่เคยคำนวณ ไม่ใช่ค่าตั้งต้นของรุ่นนี้
มิฉะนั้นเปิดแบบเก่าแล้วผลเปลี่ยนเองโดยที่แบบไม่ได้เปลี่ยน

ไฟล์นี้ไม่ใช้ numpy — ชั้นฐานข้อมูลเรียกได้เสมอ
ห้ามเรียกใน body.normalize(): ค่าแบบที่ส่งมาคำนวณโดยไม่มี "v" (ฟอร์ม ชุดทดสอบ ผู้ช่วยแก้แบบ) คือแบบของรุ่นนี้
"""
from __future__ import annotations

import copy

SPEC_VERSION = 3          # 2: มี extra_at (2.12) · 3: เกณฑ์แรงกดลูกบอลตั้งต้น 10–15 % (2.14)

# เรื่องที่เติมให้แบบเก่า — ข้อความขึ้นในรายการ "ยังตรวจไม่ครบ" จนกว่าผู้ใช้จะยืนยันหรือแก้ค่า
MIGRATED_EQUALIZER = ("แบบนี้บันทึกจากโปรแกรมรุ่นก่อน 2.7 ซึ่งยังไม่มีตัวเลือกโตงเตง — คิดเป็นไม่มีโตงเตง "
                      "(หูแหนบ 2 จุด) ให้ได้ผลเท่ากับตอนบันทึก ตรวจกับรถจริงว่ามีโตงเตงหรือไม่")
MIGRATED_EXTRA_AT = ("แบบนี้บันทึกจากโปรแกรมรุ่นก่อน 2.12 ซึ่งแผ่น้ำหนักส่วนที่ไม่อยู่ในโมเดลทั่วพื้น — คงไว้ให้ได้ผลเท่ากับตอนบันทึก "
                     "ถ้าน้ำหนักนี้เป็นผนัง ตู้ หรือฝา ให้เลือกวางรอบขอบพื้น")

MIGRATED_BALL = ("เกณฑ์แรงกดลูกบอลเปลี่ยนตามข้อกำหนดใหม่เป็น 10–15 % ของน้ำหนักรวม (เดิมตั้งไว้ 4–10 %) "
                 "— ผลตรวจแรงกดลูกบอลของแบบนี้อาจเปลี่ยน ถ้าลูกค้ากำหนดค่าอื่น ให้แก้ที่ข้อกำหนดน้ำหนัก")
OLD_BALL = (4.0, 10.0)     # ค่าตั้งต้นเดิมก่อน 2.14 — แบบที่ตั้งค่าเองเป็นอย่างอื่นคงไว้ตามเดิม


EXAMPLE_ASSUMED = {
    "dump": [
        {"t": "ค่าตัวอย่าง: ขนาดพื้นและความสูงฝาข้างไม่ใช่แบบจริง — แก้ให้ตรงแบบที่จะผลิต",
         "p": ["L", "W", "sides.h"], "k": "example"},
        {"t": "ค่าตัวอย่าง: ความหนาพื้นและหน้าตัดคานขวาง คานยาว คานขอบ ไม่ใช่แบบจริง",
         "p": ["floor.t", "cross.sec", "rails.sec", "edge.sec"], "k": "example"},
        {"t": "ค่าตัวอย่าง: ตำแหน่งบานพับท้าย หัวกระบอก และมุมกระบอก ไม่ใช่แบบจริง",
         "p": ["lift.hinge_x", "lift.cyl_x", "lift.cyl_angle"], "k": "example"},
        {"t": "ค่าตัวอย่าง: น้ำหนักบรรทุกพิกัดยังไม่ได้กำหนดตามงานจริง", "p": ["payload_kg"], "k": "example"},
    ],
}
# ค่าตัวอย่างของปุ่ม "กระบะดั้มพ์" (เหมือนกันในรุ่น 2.11 และ 2.12 — ชุดทดสอบตรวจว่าตรงกับ body.defaults("dump"))
# ดั้มพ์ที่บันทึกก่อน 2.12 ด้วยค่าเหล่านี้ทุกช่อง = แบบตัวอย่าง: ติดรายการ "ค่าตัวอย่าง" ให้เหมือนแบบใหม่จากหน้าจอ
DUMP_EXAMPLE = {"L": 2400, "W": 1750, "sides.h": 400, "floor.t": 3.0, "cross.sec": "hat 60x60x3",
                "rails.sec": "box 100x50x3.2", "edge.sec": "channel 75x40x3", "lift.hinge_x": 2250, "lift.cyl_x": 900,
                "lift.cyl_angle": 50, "payload_kg": 1800}


def _same(v, ex) -> bool:
    if v is None or v == "":                           # ไม่ได้กรอก = ค่าตั้งต้น (ค่าตัวอย่าง)
        return True
    if isinstance(ex, str):
        return " ".join(str(v).lower().split()) == ex
    try:
        return abs(float(v) - float(ex)) < 1e-6
    except (TypeError, ValueError):
        return False


def is_dump_example(spec: dict) -> bool:
    """แบบดั้มพ์นี้ใช้ค่าตัวอย่างของโปรแกรมทุกช่องที่เป็นขนาด หน้าตัด ตำแหน่งยก และน้ำหนักบรรทุก"""
    if not isinstance(spec, dict) or spec.get("kind") != "dump":
        return False
    for path, ex in DUMP_EXAMPLE.items():
        v = spec
        for k in path.split("."):
            v = v.get(k) if isinstance(v, dict) else None
        if not _same(v, ex):
            return False
    return True


def version_of(spec: dict) -> int:
    try:
        return int((spec or {}).get("v") or 0)
    except (TypeError, ValueError):
        return 0


def migrate_saved(spec):
    """แบบที่อ่านจากทะเบียน → แบบรุ่นปัจจุบันที่ได้โครงสร้างเดิม (เติมเรื่องที่สมมติไว้ใน assumed)"""
    if not isinstance(spec, dict) or version_of(spec) >= SPEC_VERSION:
        return spec
    out = copy.deepcopy(spec)
    notes = []
    ver = version_of(spec)
    # รุ่น 0 (ก่อนมีเลขรุ่น): ตัวเลือกโตงเตงเพิ่มใน 2.7 พร้อมค่าตั้งต้น "มี" — หางลากที่บันทึกก่อนนั้นคำนวณแบบไม่มีโตงเตง
    tow = out.get("tow")
    if ver < 1 and out.get("kind") == "trailer" and isinstance(tow, dict) and "equalizer" not in tow:
        tow["equalizer"] = False
        notes.append({"t": MIGRATED_EQUALIZER, "p": ["tow.equalizer"], "k": "migrated"})
    # รุ่น 1 → 2: ค่าตั้งต้นที่วางน้ำหนักส่วนที่ไม่อยู่ในโมเดลของพื้นเรียบ/หางลากเปลี่ยนจากแผ่ทั่วพื้นเป็นรอบขอบ (2.12)
    if ver < 2 and out.get("kind") in ("flat", "trailer") and "extra_at" not in out:
        out["extra_at"] = "floor"
        try:
            heavy = "extra_kg" not in out or float(out.get("extra_kg") or 0) > 0   # ไม่มีค่า = ค่าตั้งต้น (มีน้ำหนัก)
        except (TypeError, ValueError):
            heavy = True
        if heavy:
            notes.append({"t": MIGRATED_EXTRA_AT, "p": ["extra_at"], "k": "migrated"})
    # ดั้มพ์ที่บันทึกก่อน 2.12 จากค่าตัวอย่างโดยไม่ได้แก้ (2.11 ยังไม่มีป้ายค่าตัวอย่าง): ติดรายการค่าตัวอย่าง
    # ให้จอและรายงานขึ้นแถบแดง "ห้ามใช้อ้างอิงการผลิต" จนกว่าผู้ใช้จะแก้หรือยืนยันทีละเรื่อง
    if ver < 2 and is_dump_example(out) and not any(isinstance(a, dict) and a.get("k") == "example"
                                                    for a in out.get("assumed") or []):
        notes.extend(dict(a) for a in EXAMPLE_ASSUMED["dump"])
    # รุ่น 2 → 3: ข้อกำหนดแรงกดลูกบอลของโรงงานเปลี่ยนเป็น 10–15 % — แบบที่ยังใช้ค่าตั้งต้นเดิม 4–10 % เปลี่ยนตาม
    ru = out.get("rules")
    if ver < 3 and out.get("kind") == "trailer" and isinstance(ru, dict):
        def _f(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        if (_f(ru.get("ball_min")), _f(ru.get("ball_max"))) == OLD_BALL:
            ru["ball_min"], ru["ball_max"] = 10.0, 15.0
            notes.append({"t": MIGRATED_BALL, "p": ["rules.ball_min", "rules.ball_max"], "k": "migrated"})
    if notes:
        have = {a.get("t") for a in out.get("assumed") or [] if isinstance(a, dict)}
        out["assumed"] = list(out.get("assumed") or []) + [a for a in notes if a["t"] not in have]
    out["v"] = SPEC_VERSION
    return out
