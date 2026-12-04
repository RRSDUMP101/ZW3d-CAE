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

SPEC_VERSION = 1

# เรื่องที่เติมให้แบบเก่า — ข้อความขึ้นในรายการ "ยังตรวจไม่ครบ" จนกว่าผู้ใช้จะยืนยันหรือแก้ค่า
MIGRATED_EQUALIZER = ("แบบนี้บันทึกจากโปรแกรมรุ่นก่อน 2.7 ซึ่งยังไม่มีตัวเลือกโตงเตง — คิดเป็นไม่มีโตงเตง "
                      "(หูแหนบ 2 จุด) ให้ได้ผลเท่ากับตอนบันทึก ตรวจกับรถจริงว่ามีโตงเตงหรือไม่")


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
    # รุ่น 0 (ก่อนมีเลขรุ่น): ตัวเลือกโตงเตงเพิ่มใน 2.7 พร้อมค่าตั้งต้น "มี" — หางลากที่บันทึกก่อนนั้นคำนวณแบบไม่มีโตงเตง
    tow = out.get("tow")
    if out.get("kind") == "trailer" and isinstance(tow, dict) and "equalizer" not in tow:
        tow["equalizer"] = False
        notes.append({"t": MIGRATED_EQUALIZER, "p": ["tow.equalizer"], "k": "migrated"})
    if notes:
        have = {a.get("t") for a in out.get("assumed") or [] if isinstance(a, dict)}
        out["assumed"] = list(out.get("assumed") or []) + [a for a in notes if a["t"] not in have]
    out["v"] = SPEC_VERSION
    return out
