"""เครื่องมือที่ผู้ช่วย AI เรียกใช้ได้ — ทุกตัวอ่านอย่างเดียว ไม่มีตัวใดแก้แบบของผู้ใช้หรือบันทึกลงทะเบียน

* ผู้ช่วยเห็นเฉพาะสิ่งที่เครื่องมือเหล่านี้ส่งกลับ: ตัวเลขของแบบ ผลวิเคราะห์ที่ย่อแล้ว ข้อความจากคู่มือ รายการเหล็กในสต็อก
  ไฟล์ CAD ของลูกค้า ใบเซอร์ รูปถ่าย ชื่อลูกค้า เลขที่ใบสั่งขาย ชื่อผู้ออกแบบ/ผู้รับรอง ไม่ถูกส่ง
* "ลองเปลี่ยนค่า" คำนวณบนสำเนาของแบบ (ไม่บันทึก) ด้วยตัวคำนวณตัวเดียวกับหน้าวิเคราะห์ ทีละงานใต้ FEA_LOCK ยกเลิกได้
  เปลี่ยนได้เฉพาะค่าในรายการ ALLOWED · ไม่ให้เปลี่ยนเกณฑ์ตัดสิน (limits / rules) ตัวคูณแรงกระแทก (df / df_lift) และขนาด Mesh
* การเปลี่ยนแบบจริงทำได้ทางเดียว: ผู้ใช้กดปุ่มบนการ์ดที่ผู้ช่วยเสนอ แล้วยืนยันเอง (ดู apply)
* ค่าที่ผู้ช่วยส่งมาถูกตรวจซ้ำที่นี่ทุกครั้ง ไม่เชื่อว่าถูกรูปแบบ
"""
from __future__ import annotations

import copy
import json
import math
import threading
import zlib
from collections import OrderedDict

from .. import __version__, service
from ..db import repo
from . import manual
from .engine import ToolError

CACHE_SIZE = 6              # ผลวิเคราะห์ที่ผู้ช่วยคำนวณเอง เก็บไว้ใช้ซ้ำตามลายเซ็นของแบบ
MAX_VARIANTS = 8            # ผลลองเปลี่ยนค่าที่เก็บไว้ต่อบทสนทนา
MAX_CHANGES = 12
BAD_ROWS = 8
NUM, SEC, MAT, BOOL, NUMS, WELD, PALLETS = "number", "section", "material", "boolean", "numbers", "weld", "pallets"

# ค่าที่ลองเปลี่ยนได้: ทาง → (ชนิดค่า, ชนิดงานที่ใช้ได้ หรือ None = ทุกชนิด)
ALLOWED = {
    "payload_kg": (NUM, None), "extra_kg": (NUM, None), "L": (NUM, None), "W": (NUM, None),
    "floor.t": (NUM, None), "floor.mat": (MAT, None), "floor.weld": (WELD, None),
    "cross.sec": (SEC, None), "cross.mat": (MAT, None), "cross.pitch": (NUM, None), "cross.first": (NUM, None),
    "cross.x": (NUMS, None), "cross.between_rails": (BOOL, None),
    "rails.sec": (SEC, None), "rails.mat": (MAT, None), "rails.spacing": (NUM, None), "rails.stacked": (BOOL, None),
    "rails.x0": (NUM, None), "rails.x1": (NUM, None),
    "edge.sec": (SEC, None), "edge.front": (SEC, None), "edge.rear": (SEC, None), "edge.mat": (MAT, None),
    "spine.sec": (SEC, None), "spine.mat": (MAT, None),
    "inner.sec": (SEC, None), "inner.spacing": (NUM, None), "lower.sec": (SEC, None), "lower.x": (NUMS, None),
    "point.kg": (NUM, None), "point.a": (NUM, None), "point.b": (NUM, None),
    "front.h": (NUM, ("dump", "flat")), "front.t": (NUM, ("dump", "flat")), "front.top": (SEC, ("dump", "flat")),
    "mounts.x": (NUMS, ("flat",)), "mounts.k": (NUM, ("flat",)),
    "sides.h": (NUM, ("dump",)), "sides.t": (NUM, ("dump",)), "sides.top": (SEC, ("dump",)),
    "sides.post": (SEC, ("dump",)), "sides.post_pitch": (NUM, ("dump",)), "tail.h": (NUM, ("dump",)), "tail.t": (NUM, ("dump",)),
    "lift.hinge_x": (NUM, ("dump",)), "lift.cyl_x": (NUM, ("dump",)), "lift.cyl_y": (NUMS, ("dump",)),
    "lift.cyl_sec": (SEC, ("dump",)), "lift.cyl_angle": (NUM, ("dump",)), "lift.cyl_cap_kg": (NUM, ("dump",)),
    "bulk.rho": (NUM, ("dump",)), "bulk.k": (NUM, ("dump",)),
    "unsprung_kg": (NUM, ("trailer",)), "pallets": (PALLETS, ("trailer",)),
    "tow.coupling_x": (NUM, ("trailer",)), "tow.axle_x": (NUM, ("trailer",)), "tow.hanger_dx": (NUM, ("trailer",)),
    "tow.attach_x": (NUM, ("trailer",)), "tow.drawbar": (SEC, ("trailer",)), "tow.cross": (SEC, ("trailer",)),
}
KIND_TH = {"dump": "กระบะดั้มพ์", "flat": "กระบะพื้นเรียบ", "trailer": "หางลาก"}
# ไม่ส่งให้ผู้ช่วย: ที่มาของแบบ/ไฟล์ลูกค้า ข้อมูลบุคคล และก้อนข้อมูลที่ผู้ช่วยไม่ต้องใช้
HIDE = ("materials", "cad", "asbuilt", "calib", "customer", "so_no", "by", "off", "v")
FEA_ERRORS = (ValueError, KeyError, ZeroDivisionError, IndexError, TypeError, MemoryError, OverflowError)

_PATHS = ", ".join(sorted(ALLOWED))
_OF = {
    "variant": {"type": "string", "maxLength": 8,
                "description": "รหัสผลลองเปลี่ยนค่าจาก try_change เช่น v1 (ไม่ใส่ = แบบบนหน้าจอ)"},
    "design_id": {"type": "integer", "minimum": 1, "maximum": 10 ** 9,
                  "description": "เลขแบบที่บันทึกไว้ในทะเบียน จาก list_saved_designs (ไม่ใส่ = แบบบนหน้าจอ)"},
}
SPECS = [
    {"name": "get_design",
     "description": ("อ่านค่าของแบบ: ขนาดพื้น น้ำหนักบรรทุก ความหนาแผ่น หน้าตัดและวัสดุของคาน ระยะคานขวาง จุดยึด ชุดยก ฯลฯ "
                     "หน่วย มม. กก. · x วัดจากหน้ากระบะไปท้าย y วัดจากกึ่งกลาง · เรียกก่อนตอบคำถามใดที่อ้างค่าของแบบ "
                     "ไม่ใส่อะไร = แบบที่เปิดอยู่บนหน้าจอของผู้ใช้ตอนนี้"),
     "input_schema": {"type": "object", "properties": dict(_OF), "additionalProperties": False}},
    {"name": "get_results",
     "description": ("อ่านผลวิเคราะห์โครงสร้างของแบบ (ถ้ายังไม่มีผล โปรแกรมจะคำนวณให้ ใช้เวลาไม่กี่วินาที ไม่บันทึกอะไร) "
                     "view: summary = สรุปผลตัดสิน รายการที่ไม่ผ่าน/ก้ำกึ่ง น้ำหนัก ข้อสังเกต (เริ่มจากตัวนี้) · "
                     "case = ทุกรายการตรวจของกรณีโหลดเดียว (ใส่ case เป็นรหัสกรณีจาก summary) · "
                     "checklist = สิ่งที่ยังค้างก่อนสั่งผลิต · assumptions = ค่าสมมติและสถานะปรับเทียบ · "
                     "deep = ข้อมูลและคำเตือนจากแท็บวิเคราะห์เชิงลึก (ใส่ topic เพื่อดูหัวข้อเดียว) · "
                     "mass = น้ำหนักแยกกลุ่ม · lift = ชุดยกและการยกเท (เฉพาะกระบะดั้มพ์)"),
     "input_schema": {"type": "object", "properties": dict(_OF, **{
         "view": {"type": "string", "enum": ["summary", "case", "checklist", "assumptions", "deep", "mass", "lift"]},
         "case": {"type": "string", "maxLength": 40, "description": "รหัสกรณีโหลด เช่น road (ใช้กับ view = case)"},
         "topic": {"type": "string", "enum": ["fatigue", "weld", "buckling", "subframe", "dynamic", "payload", "flow"],
                   "description": "หัวข้อของวิเคราะห์เชิงลึก (ใช้กับ view = deep)"}}),
         "additionalProperties": False}},
    {"name": "try_change",
     "description": ("ลองเปลี่ยนค่าของแบบบนหน้าจอแล้วคำนวณใหม่บนสำเนา เพื่อดูว่าผลเปลี่ยนอย่างไร — ไม่แก้แบบของผู้ใช้ ไม่บันทึก "
                     "ใช้ทุกครั้งก่อนแนะนำให้เปลี่ยนขนาดเหล็กหรือระยะ เพื่อให้คำแนะนำมีตัวเลขรองรับ "
                     "คืนรหัสผลลอง (v1, v2, …) สรุปก่อน–หลัง และรายการที่เปลี่ยนมาก · ดูรายละเอียดต่อด้วย get_results(variant) "
                     "ทางที่เปลี่ยนได้: " + _PATHS + " · หน้าตัดเขียนแบบ box 100x50x3.2, channel 100x50x5, c 180x70x20x3, "
                     "hat 60x80x3, angle 75x75x6, flat 50x6, pipe 60x3 (สูง×กว้าง×หนา มม.) · "
                     "ถ้าแบบมีรายการตำแหน่งคานขวาง (cross.x) การเปลี่ยน cross.pitch ไม่มีผล ต้องส่ง cross.x ชุดใหม่ · "
                     "เปลี่ยน L หรือ W ต้องปรับรายการตำแหน่งที่เกี่ยวข้องในครั้งเดียวกัน · "
                     "เปลี่ยนเกณฑ์ตัดสิน ตัวคูณแรงกระแทก และขนาด Mesh ไม่ได้ (เป็นการตัดสินใจของวิศวกรในฟอร์ม)"),
     "input_schema": {"type": "object", "properties": {
         "changes": {"type": "array", "minItems": 1, "maxItems": MAX_CHANGES, "items": {
             "type": "object", "properties": {
                 "path": {"type": "string", "enum": sorted(ALLOWED)},
                 "value": {"type": ["number", "string", "boolean", "array", "object"],
                           "description": "ค่าใหม่: ตัวเลข · ข้อความหน้าตัด/ชื่อวัสดุ · true/false · รายการตัวเลข (ตำแหน่ง มม.) · "
                                          "floor.weld = continuous | none | {\"pitch\": มม.} · "
                                          "pallets = [{\"kg\":…, \"x\":…, \"a\":…, \"b\":…}]"}},
             "required": ["path", "value"], "additionalProperties": False}}},
         "required": ["changes"], "additionalProperties": False}},
    {"name": "propose_change",
     "description": ("แสดงการ์ดข้อเสนอแก้แบบให้ผู้ใช้ พร้อมปุ่มให้ผู้ใช้กดนำค่าไปใส่ในแบบบนหน้าจอเอง — เสนอได้เฉพาะผลลองที่ "
                     "try_change คำนวณแล้ว (ใส่รหัส variant) · เรียกเมื่อผลลองดีพอจะแนะนำจริง ไม่เกินหนึ่งการ์ดต่อคำตอบ · "
                     "เครื่องมือนี้ไม่ได้เปลี่ยนแบบ ผู้ใช้เป็นคนตัดสินใจ"),
     "input_schema": {"type": "object", "properties": {
         "variant": {"type": "string", "maxLength": 8},
         "title": {"type": "string", "maxLength": 120, "description": "ชื่อสั้น ๆ ของข้อเสนอ เช่น เพิ่มความหนาแผ่นพื้นเป็น 2.3 มม."}},
         "required": ["variant", "title"], "additionalProperties": False}},
    {"name": "list_stock",
     "description": ("รายการเหล็กที่โรงงานมีในสต็อก (ความหนาแผ่น ขนาดเหล็กกล่อง/ท่อ) และวัสดุที่เลือกได้พร้อมกำลังคราก — "
                     "เรียกก่อนเสนอขนาดเหล็ก เพื่อเสนอของที่มีจริง"),
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "section_info",
     "description": "คุณสมบัติของหน้าตัดเหล็กจากข้อความหน้าตัด: พื้นที่ โมเมนต์ความเฉื่อย โมดูลัสหน้าตัด น้ำหนักต่อเมตร และมีในสต็อกหรือไม่",
     "input_schema": {"type": "object", "properties": {
         "section": {"type": "string", "maxLength": 120, "description": "เช่น box 100x50x3.2"}},
         "required": ["section"], "additionalProperties": False}},
    {"name": "search_manual",
     "description": ("ค้นคู่มือของโปรแกรม (วิธีใช้ วิธีคิดของตัวคำนวณ ข้อจำกัด สิ่งที่ไม่ได้ตรวจ วิธีวัดของจริง การติดตั้ง/สำรองข้อมูล) "
                     "ใส่คำสำคัญ 1–4 คำคั่นด้วยช่องว่าง (ภาษาไทยเขียนติดกัน จึงควรแยกคำสำคัญเอง) "
                     "คืนตอนที่ตรงที่สุดพร้อมข้อความย่อ · เปิดอ่านทั้งตอนด้วย read_manual · ค้นไม่เจอให้ลองคำอื่น"),
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string", "maxLength": 200},
         "limit": {"type": "integer", "minimum": 1, "maximum": manual.MAX_HITS}},
         "required": ["query"], "additionalProperties": False}},
    {"name": "read_manual",
     "description": "อ่านคู่มือทั้งตอน จากรหัสตอนที่ได้จาก search_manual (ตอนยาวแบ่งเป็นช่วง ใส่ part = 2, 3, … เพื่ออ่านต่อ)",
     "input_schema": {"type": "object", "properties": {
         "section": {"type": "string", "maxLength": 40},
         "part": {"type": "integer", "minimum": 1, "maximum": 50}},
         "required": ["section"], "additionalProperties": False}},
    {"name": "list_saved_designs",
     "description": "รายการแบบที่บันทึกไว้ในทะเบียนแบบของโปรแกรม (เลขแบบ ชื่อ ชนิด ผลตัดสิน) — ใช้เมื่อผู้ใช้ถามถึงแบบอื่นหรือขอเทียบกับแบบที่บันทึกไว้",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
]
for _s in SPECS:
    _s["eager_input_streaming"] = True
SPECS = sorted(SPECS, key=lambda s: s["name"])          # ลำดับคงที่ → แคชคำสั่งระบบ/เครื่องมือได้


def r(x, nd=3):
    """ตัวเลขสำหรับส่งให้ผู้ช่วย: เลขนัยสำคัญพอประมาณ ไม่ส่งทศนิยมสิบกว่าหลัก"""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return x
    if not math.isfinite(x):
        return None
    if x == 0:
        return 0
    digits = max(0, nd - 1 - int(math.floor(math.log10(abs(x)))))
    v = round(x, digits)
    return int(v) if digits == 0 or v == int(v) else v


def trim(v, max_list=24, max_str=700):
    """ย่อก้อนข้อมูลที่รูปร่างไม่แน่นอน: ปัดตัวเลข ตัดข้อความยาว ตัดรายการยาว (บอกจำนวนที่ตัด)"""
    if isinstance(v, dict):
        return {str(k): trim(x, max_list, max_str) for k, x in v.items() if x not in (None, "", [], {})}
    if isinstance(v, (list, tuple)):
        out = [trim(x, max_list, max_str) for x in v[:max_list]]
        if len(v) > max_list:
            out.append("… อีก %d รายการ" % (len(v) - max_list))
        return out
    if isinstance(v, str):
        return v if len(v) <= max_str else v[:max_str - 1] + "…"
    return r(v, 4)


def sig(spec) -> str:
    return service._spec_sig(spec or {})


# ---------- ย่อผลวิเคราะห์ ----------

def _row(k: dict, sub: bool = False) -> dict:
    out = {"case": k.get("case"), "part": k.get("label") or k.get("part"), "key": k.get("key"), "what": k.get("what"),
           "value": r(k.get("value")), "limit": r(k.get("limit")), "unit": k.get("unit"),
           "pct": round(float(k.get("util") or 0) * 100), "status": k.get("status")}
    if k.get("where"):
        out["where"] = str(k["where"])[:160]
    if k.get("range"):
        out["expected_range"] = [r(x) for x in k["range"]]
    b = k.get("bound")
    if isinstance(b, dict) and b.get("value") is not None:
        out["if_chassis_flexes"] = {"value": r(b.get("value")), "pct": round(float(b.get("util") or 0) * 100)}
    if sub and k.get("sub"):
        out["explain"] = str(k["sub"])[:400]
    return out


def _judged(res: dict) -> list:
    """รายการตรวจที่อยู่ในผลตัดสิน: กรณีที่ไม่ใช่กรณีข้อมูล และรายการที่ไม่ใช่แถวข้อมูล · เก็บค่าที่หนักสุดต่อ (ชิ้นส่วน, ชนิด)"""
    best = {}
    for c in res.get("cases") or []:
        if c.get("advisory"):
            continue
        for k in c.get("checks") or []:
            if k.get("status") == "info":
                continue
            kk = (k.get("part"), k.get("key"))
            if kk not in best or float(k.get("util") or 0) > float(best[kk].get("util") or 0):
                best[kk] = k
    return sorted(best.values(), key=lambda k: -float(k.get("util") or 0))


def _rules(res: dict) -> list:
    return sorted([k for k in res.get("rules") or [] if k.get("status") != "info"], key=lambda k: -float(k.get("util") or 0))


def brief(res: dict) -> dict:
    """ผลตัดสินแบบสั้น (ใช้เทียบก่อน–หลัง)"""
    rows, rules = _judged(res), _rules(res)
    bad = [k for k in rows + rules if k.get("status") in ("fail", "marginal")]
    ms = res.get("min_sf") or {}
    mass = res.get("mass") or {}
    return {"status": res.get("status"), "status_label": res.get("status_label"),
            "min_safety_factor": {"value": r(ms.get("value")), "required": ms.get("required"), "part": ms.get("label"),
                                  "case": ms.get("case")} if ms else None,
            "not_ok": [_row(k) for k in bad[:BAD_ROWS]], "not_ok_more": max(0, len(bad) - BAD_ROWS),
            "steel_kg": r(mass.get("steel_kg"), 4), "body_kg": r(mass.get("body_kg"), 4)}


def summary(res: dict) -> dict:
    spec = res.get("spec") or {}
    rows = _judged(res)
    ok = [k for k in rows if k.get("status") == "pass"]
    out = brief(res)
    mass = res.get("mass") or {}
    ready = res.get("ready") or {}
    adv = res.get("adv") or {}
    notes = [t for t in [(res.get("yield") or {}).get("text"), res.get("chassis_note"), (res.get("bound") or {}).get("text"),
                         res.get("mesh_note"), res.get("mesh_clamp_note"), res.get("floor_mesh_note"), res.get("weld_mesh_note"),
                         res.get("box_note"), (res.get("balance") or {}).get("title")] if t]
    notes += [w.get("t") for w in (res.get("hoist_warn") or []) + (res.get("hoist_check") or []) if isinstance(w, dict) and w.get("t")]
    out.update({
        "name": res.get("name"), "kind": res.get("kind"), "kind_th": KIND_TH.get(res.get("kind")),
        "computed_by_program_version": res.get("program_version"),
        "payload_kg": spec.get("payload_kg"), "shock_factor": spec.get("df"), "criteria": spec.get("limits"),
        "criteria_basis": ready.get("basis"), "mesh_mm": spec.get("mesh"),
        "mass": {"body_kg": r(mass.get("body_kg"), 4), "steel_kg": r(mass.get("steel_kg"), 4),
                 "not_in_model_kg": r(mass.get("lump_kg"), 4), "cg_x_mm": r(mass.get("cg_x"), 4)},
        "cases": [dict({"case": c.get("key"), "title": c.get("title"), "status": c.get("status"),
                        "information_only": bool(c.get("advisory")), "max_sag_mm": r(c.get("max_dz"))},
                       **({"ball_load_pct": r((c.get("trailer") or {}).get("ball_pct"))} if c.get("trailer") else {}))
                  for c in res.get("cases") or []],
        "highest_passing": [{"part": k.get("label"), "key": k.get("key"), "pct": round(float(k.get("util") or 0) * 100),
                             "case": k.get("case")} for k in ok[:5]],
        "weight_and_lift_rules": [_row(k) for k in _rules(res)[:8]],
        "sections": {g: (v or {}).get("name") for g, v in (res.get("sections") or {}).items()},
        "plain_answers": [{"q": a.get("q"), "a": a.get("a"), "status": a.get("status")} for a in res.get("answers") or []],
        "notes": [str(t)[:400] for t in notes[:8]],
        "open_items": len(ready.get("items") or []), "checklist_state": ready.get("state"),
        "deep_analysis_warnings": len(adv.get("warn") or []),
        "example_values": bool(res.get("example")),
        "not_checked_by_program": ready.get("unchecked"), "scope": ready.get("scope"),
    })
    if res.get("example"):
        out["example_note"] = "แบบนี้ใช้ค่าตัวอย่างของโปรแกรม ไม่ใช่แบบจริง — ห้ามใช้อ้างอิงการผลิต"
    return out


def case_view(res: dict, key: str) -> dict:
    cases = res.get("cases") or []
    c = next((c for c in cases if c.get("key") == key), None)
    if c is None:
        raise ToolError("ไม่มีกรณีโหลดรหัส %s — มี: %s" % (str(key)[:40], ", ".join(str(x.get("key")) for x in cases)))
    out = {"case": c.get("key"), "title": c.get("title"), "note": c.get("note"), "status": c.get("status"),
           "information_only": bool(c.get("advisory")), "load_factor": c.get("factor"), "payload_kg": r(c.get("payload_kg"), 4),
           "total_kg": r(c.get("total_kg"), 4), "max_sag_mm": r(c.get("max_dz")), "max_sag_at": trim(c.get("max_dz_at")),
           "reactions_kg": {str(x.get("label")): r(x.get("kg"), 4) for x in (c.get("reactions") or [])[:24]},
           "rows": [_row(k, sub=True) for k in c.get("checks") or []]}
    if c.get("max_dz_range"):
        out["max_sag_expected_range_mm"] = [r(x) for x in c["max_dz_range"]]
    if c.get("trailer"):
        out["trailer"] = trim({k: v for k, v in c["trailer"].items() if not isinstance(v, (dict, list))})
    if c.get("point"):
        out["point_load"] = trim({k: v for k, v in c["point"].items() if not isinstance(v, (dict, list))})
    return out


def checklist(res: dict) -> dict:
    ready = res.get("ready") or {}
    return {"state": ready.get("state"), "stage": ready.get("stage"),
            "items": [{"severity": i.get("sev"), "text": i.get("text")} for i in (ready.get("items") or [])[:40]],
            "severity_meaning": "block = ต้องแก้ก่อน · open = ยังค้าง ต้องทำ/ต้องกรอก · note = ข้อสังเกต",
            "pending": [p.get("text") for p in res.get("pending") or []][:20],
            "not_in_stock": (res.get("offstock") or [])[:20],
            "not_checked_by_program": ready.get("unchecked"), "scope": ready.get("scope"), "criteria_basis": ready.get("basis")}


def assumptions(res: dict) -> dict:
    spec = res.get("spec") or {}
    return {"model_assumptions": [a.get("t") for a in res.get("assumptions") or [] if isinstance(a, dict)][:20],
            "values_not_from_drawing": [a.get("t") for a in spec.get("assumed") or [] if isinstance(a, dict)][:20],
            "calibration": [{"item": c.get("label"), "done": bool(c.get("done")), "text": c.get("text")}
                            for c in res.get("calib") or [] if isinstance(c, dict)][:12],
            "chassis": trim(res.get("bound")), "chassis_note": res.get("chassis_note"),
            "yield_note": (res.get("yield") or {}).get("note")}


def deep(res: dict, topic: str | None) -> dict:
    adv = res.get("adv") or {}
    secs = adv.get("sections") or []
    if not topic:
        return {"note": adv.get("note"), "warnings": [w.get("t") for w in adv.get("warn") or []][:20],
                "inputs_needed": [n.get("t") for n in adv.get("need") or []][:20],
                "topics": [{"topic": s.get("k"), "title": s.get("title")} for s in secs]}
    s = next((s for s in secs if s.get("k") == topic), None)
    if s is None:
        raise ToolError("ผลของแบบนี้ไม่มีหัวข้อ %s — มี: %s" % (topic, ", ".join(str(x.get("k")) for x in secs)))
    table = s.get("table") or {}
    return {"note": adv.get("note"), "title": s.get("title"), "method": str(s.get("intro") or "")[:900],
            "rows": [{"what": x.get("what"), "value": x.get("v"), "note": str(x.get("note") or "")[:400], "level": x.get("lvl")}
                     for x in (s.get("rows") or [])[:16]],
            "table": {"head": table.get("head"), "rows": trim(table.get("rows") or [], 14)} if table else None,
            "warnings": [w.get("t") if isinstance(w, dict) else w for w in s.get("warn") or []][:10],
            "inputs_needed": [n.get("t") if isinstance(n, dict) else n for n in s.get("need") or []][:10],
            "limits_of_method": str(s.get("limits") or "")[:900]}


def mass_view(res: dict) -> dict:
    m = res.get("mass") or {}
    return {"body_kg": r(m.get("body_kg"), 4), "steel_kg": r(m.get("steel_kg"), 4), "not_in_model_kg": r(m.get("lump_kg"), 4),
            "unsprung_kg": r(m.get("unsprung_kg"), 4), "expected_scale_kg": r(m.get("expected_scale_kg"), 4),
            "cg_x_mm": r(m.get("cg_x"), 4), "cg_z_mm": r(m.get("cg_z"), 4),
            "groups": [{"part": g.get("label"), "kg": r(g.get("kg"), 4)} for g in (m.get("groups") or [])[:30]],
            "note": "น้ำหนักจากโมเดลและค่าที่กรอก เป็นค่าประมาณจนกว่าจะเทียบใบชั่ง"}


def lift_view(res: dict) -> dict:
    if res.get("kind") != "dump":
        raise ToolError("มุมมอง lift ใช้กับกระบะดั้มพ์เท่านั้น")
    keys = ("hoist", "hoist_warn", "hoist_check", "hoist_todo", "hoist_stroke", "lift_through")
    out = {k: trim(res.get(k), 10, 500) for k in keys if res.get(k)}
    out["rules"] = [_row(k) for k in _rules(res)[:8]]
    out["note"] = ("ข้อมูลชุดยกเป็นข้อมูลและคำเตือน ไม่ใช่แถวเกณฑ์ตัดสินและไม่ใช่การรับรองชิ้นส่วน · "
                   "ภาพจำลองการยกเป็นแผนภาพ การตรวจการชนใช้รูปทรงทั่วไป")
    return out


def design_view(spec: dict) -> dict:
    out = {k: v for k, v in spec.items() if k not in HIDE and k != "assumed"}
    return trim(out, 60, 300)


# ---------- ชุดเครื่องมือ ----------

class Toolbox:
    """ctx ของแต่ละรอบถาม: {"conv": รหัสบทสนทนา, "spec": แบบบนหน้าจอ, "id": เลขแบบ, "dirty": แก้แล้วยังไม่คำนวณ, "res": ผลบนหน้าจอ (ไม่มี mesh)}"""

    def __init__(self, con, db_lock, fea_lock, fea_msg, system_prompt):
        """con = ฟังก์ชันคืนการเชื่อมต่อฐานข้อมูล · db_lock / fea_lock = ตัวล็อกของเซิร์ฟเวอร์ · fea_msg = ตัวแปลข้อผิดพลาดเป็นข้อความไทย"""
        self._con, self.db, self.fea_lock, self.fea_msg = con, db_lock, fea_lock, fea_msg
        self._prompt = system_prompt
        self.lock = threading.Lock()
        self.cache = OrderedDict()          # ลายเซ็นของแบบ → ผลที่ผู้ช่วยคำนวณเอง
        self.mem = OrderedDict()            # รหัสบทสนทนา → {"n": ลำดับ, "variants": {รหัส: {...}}}

    @property
    def con(self):
        return self._con()                  # ฐานข้อมูลถูกเปิดตอนโปรแกรมเริ่ม หลังโมดูลนี้ถูกโหลด จึงถามทุกครั้ง

    # ----- ส่วนที่ตัวจัดการบทสนทนาเรียก -----
    def system_prompt(self):
        return self._prompt

    def specs(self):
        return SPECS

    def context_line(self, ctx):
        """สถานะหน้าจอตอนที่ผู้ใช้ส่งคำถาม (โปรแกรมเขียนให้ ไม่ใช่คำพูดของผู้ใช้)"""
        spec = (ctx or {}).get("spec")
        if not isinstance(spec, dict) or not spec.get("kind"):
            return "[สถานะหน้าจอ (โปรแกรมแจ้ง): ยังไม่มีแบบเปิดอยู่บนหน้าจอ]"
        res = ctx.get("res") if isinstance(ctx.get("res"), dict) else None
        state = ("แก้ค่าแล้วยังไม่ได้คำนวณใหม่" if ctx.get("dirty") or not res
                 else "มีผลวิเคราะห์บนหน้าจอ: %s" % (res.get("status_label") or res.get("status") or "—"))
        saved = ("บันทึกในทะเบียนเป็นแบบเลข %s" % ctx["id"]) if ctx.get("id") else "ยังไม่ได้บันทึกลงทะเบียน"
        code = "%08x" % zlib.crc32(sig(spec).encode("utf-8"))
        return ("[สถานะหน้าจอ (โปรแกรมแจ้ง ไม่ใช่คำพูดของผู้ใช้): แบบที่เปิดอยู่ชนิด%s · %s · %s · รหัสสถานะแบบ %s "
                "(รหัสเปลี่ยน = แบบถูกแก้ ผลเครื่องมือก่อนหน้าอาจไม่ตรงแล้ว)]"
                % (KIND_TH.get(spec.get("kind"), str(spec.get("kind"))[:20]), saved, state, code))

    def label(self, name, args):
        """ข้อความสั้นที่หน้าจอแสดงระหว่างเครื่องมือทำงาน"""
        a = args if isinstance(args, dict) else {}
        if name == "get_design":
            return "อ่านค่าของแบบ" + self._of_label(a)
        if name == "get_results":
            view = {"summary": "สรุปผลวิเคราะห์", "case": "รายการตรวจของกรณี %s" % str(a.get("case", ""))[:30],
                    "checklist": "สิ่งที่ยังค้างก่อนสั่งผลิต", "assumptions": "ค่าสมมติและการปรับเทียบ",
                    "deep": "วิเคราะห์เชิงลึก", "mass": "น้ำหนัก", "lift": "ชุดยก"}.get(a.get("view") or "summary", "ผลวิเคราะห์")
            return "อ่าน" + view + self._of_label(a)
        if name == "try_change":
            ch = a.get("changes") if isinstance(a.get("changes"), list) else []
            paths = [str(c.get("path"))[:30] for c in ch if isinstance(c, dict)][:4]
            return "ลองเปลี่ยนค่าแล้วคำนวณใหม่: " + ", ".join(paths) + (" …" if len(ch) > 4 else "")
        if name == "propose_change":
            return "เสนอการ์ดแก้แบบ"
        if name == "list_stock":
            return "ดูเหล็กในสต็อกและวัสดุ"
        if name == "section_info":
            return "ดูคุณสมบัติหน้าตัด %s" % str(a.get("section", ""))[:40]
        if name == "search_manual":
            return "ค้นคู่มือ: %s" % str(a.get("query", ""))[:60]
        if name == "read_manual":
            return "อ่านคู่มือตอน %s" % str(a.get("section", ""))[:20]
        if name == "list_saved_designs":
            return "ดูทะเบียนแบบที่บันทึกไว้"
        return str(name)[:40]

    @staticmethod
    def _of_label(a):
        if a.get("variant"):
            return " (ผลลอง %s)" % str(a["variant"])[:8]
        if a.get("design_id"):
            return " (แบบเลข %s)" % str(a["design_id"])[:12]
        return ""

    def run(self, name, args, ctx, ui):
        """รันเครื่องมือ คืน (ผล, ข้อความสั้นสำหรับหน้าจอ) · ui.note(ข้อความ) = ความคืบหน้า · ui.card(dict) = การ์ดข้อเสนอ"""
        fn = getattr(self, "t_" + name, None)
        if fn is None:
            raise ToolError("ไม่มีเครื่องมือชื่อ %s" % name)
        try:
            return fn(args, ctx or {}, ui)
        except ToolError:
            raise
        except FEA_ERRORS as e:
            raise ToolError(self.fea_msg(e) or "ค่าที่ส่งมาใช้คำนวณไม่ได้ — ตรวจค่าแล้วลองใหม่") from e

    def forget(self, conv_id):
        with self.lock:
            self.mem.pop(conv_id, None)

    # ----- ข้อมูลของแบบ -----
    def _spec(self, ctx):
        spec = ctx.get("spec")
        if not isinstance(spec, dict) or not spec.get("kind"):
            raise ToolError("ยังไม่มีแบบเปิดอยู่บนหน้าจอ — ให้ผู้ใช้เปิดหรือสร้างแบบที่แท็บ RRS FEA ก่อน")
        return spec

    def _saved(self, design_id):
        with self.db:
            row = repo.fea_model_get(self.con, int(design_id))
        if not row:
            raise ToolError("ไม่มีแบบเลข %s ในทะเบียน — ดูเลขแบบจาก list_saved_designs" % design_id)
        return row

    def _variant(self, ctx, vid):
        with self.lock:
            v = (self.mem.get(ctx.get("conv")) or {}).get("variants", {}).get(str(vid))
        if not v:
            raise ToolError("ไม่มีผลลองรหัส %s ในบทสนทนานี้ (เก็บไว้ %d ชุดล่าสุด) — เรียก try_change ใหม่" % (str(vid)[:8], MAX_VARIANTS))
        return v

    def _compute(self, spec, ui):
        """วิเคราะห์แบบ (ไม่บันทึก ไม่มี mesh) ทีละงานใต้ FEA_LOCK · ผู้ใช้กดหยุด = cancel.Cancelled ทะลุออกไปถึงตัวจัดการรอบ"""
        from ..fea import cancel
        key = sig(spec)
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
        if not self.fea_lock.acquire(blocking=False):
            ui.note("รอคิว — โปรแกรมกำลังคำนวณงานอื่นอยู่ (คำนวณทีละงาน)")
            while not self.fea_lock.acquire(timeout=0.2):
                cancel.check()
        try:
            cancel.check()
            ui.note("กำลังคำนวณโครงสร้าง")
            res = service.fea_run(self.con, spec, None, False, detail=False, db=self.db,
                                  progress=lambda pct, text, to=None: ui.note(str(text)))
        finally:
            self.fea_lock.release()
        res.pop("mesh", None)
        with self.lock:
            self.cache[key] = res
            while len(self.cache) > CACHE_SIZE:
                self.cache.popitem(last=False)
        return res

    def _screen(self, ctx, same_version=False):
        """ผลบนหน้าจอของผู้ใช้ ถ้าตรงกับแบบปัจจุบัน (ไม่ได้แก้ค่าหลังคำนวณ) · same_version = ต้องคำนวณด้วยโปรแกรมรุ่นนี้ด้วย"""
        res = ctx.get("res")
        if not isinstance(res, dict) or ctx.get("dirty") or not isinstance(res.get("cases"), list):
            return None
        if sig(res.get("spec")) != sig(ctx.get("spec")):
            return None
        if same_version and res.get("program_version") != __version__:
            return None
        return res

    def _results(self, args, ctx, ui):
        """ผลของสิ่งที่ถูกถาม → (ผล, ที่มาเป็นข้อความ)"""
        if args.get("variant"):
            return self._variant(ctx, args["variant"])["res"], "ผลลองเปลี่ยนค่า %s (ยังไม่ได้เปลี่ยนแบบของผู้ใช้)" % args["variant"]
        if args.get("design_id"):
            row = self._saved(args["design_id"])
            sm = row.get("summary") or {}
            if not isinstance(sm.get("cases"), list):
                raise ToolError("แบบเลข %s ยังไม่มีผลวิเคราะห์เก็บไว้" % args["design_id"])
            src = "ผลที่บันทึกไว้กับแบบเลข %s ฉบับที่ %s" % (row["id"], row.get("rev"))
            if service.fea_old_method(sm):
                src += " — คำนวณด้วยโปรแกรมรุ่นเก่าที่วิธีคิดต่างจากปัจจุบัน ต้องวิเคราะห์ใหม่ก่อนใช้"
            return sm, src
        spec = self._spec(ctx)
        res = self._screen(ctx)
        if res is not None:
            src = "ผลบนหน้าจอของผู้ใช้"
            if res.get("program_version") != __version__:
                src += " (คำนวณด้วยรุ่น %s — โปรแกรมปัจจุบันรุ่น %s กดวิเคราะห์ใหม่เพื่อให้ตรงรุ่น)" % (res.get("program_version"), __version__)
            return res, src
        return self._compute(spec, ui), "ผู้ช่วยสั่งคำนวณจากค่าบนหน้าจอ (หน้าจอของผู้ใช้ยังไม่ได้คำนวณค่าชุดนี้ และไม่มีการบันทึก)"

    # ----- เครื่องมือ -----
    def t_get_design(self, args, ctx, ui):
        if args.get("variant"):
            v = self._variant(ctx, args["variant"])
            return {"source": "สำเนาของแบบที่ลองเปลี่ยนค่า %s" % args["variant"], "design": design_view(v["res"].get("spec") or v["spec"])}, ""
        if args.get("design_id"):
            row = self._saved(args["design_id"])
            return {"source": "แบบเลข %s ในทะเบียน ฉบับที่ %s" % (row["id"], row.get("rev")), "name": row.get("name"),
                    "saved_status": row.get("status"), "design": design_view(row.get("spec") or {})}, ""
        spec = self._spec(ctx)
        body = service._fea_body()
        clean = {k: v for k, v in spec.items() if k != "materials"}
        try:
            norm = body.normalize(clean)
            problem = None
        except FEA_ERRORS as e:             # ค่าบนหน้าจอยังกรอกไม่ครบ/ผิดช่วง: ส่งค่าดิบพร้อมบอกปัญหา
            norm, problem = clean, self.fea_msg(e) or "ค่าบนหน้าจอยังใช้คำนวณไม่ได้"
        out = {"source": "แบบบนหน้าจอของผู้ใช้", "saved_id": ctx.get("id") or None, "edited_since_last_run": bool(ctx.get("dirty")),
               "example_values": bool(body.is_example(spec)), "design": design_view(norm)}
        if problem:
            out["problem"] = problem
        notes = [a.get("t") for a in spec.get("assumed") or [] if isinstance(a, dict) and a.get("t")]
        if notes:
            out["values_not_from_drawing"] = notes[:20]
        if isinstance(spec.get("cad"), dict):
            out["from_cad_import"] = True
        return out, ""

    def t_get_results(self, args, ctx, ui):
        res, src = self._results(args, ctx, ui)
        view = args.get("view") or "summary"
        if view == "case":
            if not args.get("case"):
                raise ToolError("view = case ต้องใส่ case เป็นรหัสกรณีโหลด (ดูรหัสจาก view = summary)")
            out = case_view(res, args["case"])
        elif view == "summary":
            out = summary(res)
        elif view == "checklist":
            out = checklist(res)
        elif view == "assumptions":
            out = assumptions(res)
        elif view == "deep":
            out = deep(res, args.get("topic"))
        elif view == "mass":
            out = mass_view(res)
        else:
            out = lift_view(res)
        out["source"] = src
        return out, (res.get("status_label") or "") if view == "summary" else ""

    def _materials(self):
        with self.db:
            return service.fea_materials(self.con)

    def changed(self, spec, changes):
        """สำเนาของแบบที่ใส่ค่าที่เปลี่ยนแล้ว — ตรวจทาง ชนิดค่า และชนิดงานทุกครั้ง (ใช้ทั้งตอนลองเปลี่ยนและตอนผู้ใช้กดใช้)"""
        from ..fea import sections
        if not isinstance(changes, list) or not changes:
            raise ToolError("ต้องมีรายการค่าที่เปลี่ยนอย่างน้อยหนึ่งรายการ")
        if len(changes) > MAX_CHANGES:
            raise ToolError("เปลี่ยนได้ไม่เกิน %d ค่าต่อครั้ง" % MAX_CHANGES)
        kind = spec.get("kind")
        mats = None
        new = copy.deepcopy({k: v for k, v in spec.items() if k != "materials"})
        seen = set()
        for c in changes:
            if not isinstance(c, dict) or not isinstance(c.get("path"), str) or "value" not in c:
                raise ToolError("แต่ละรายการต้องมี path และ value")
            path, value = c["path"], c["value"]
            if path not in ALLOWED:
                raise ToolError("เปลี่ยน %s ไม่ได้ — ทางที่เปลี่ยนได้: %s" % (path[:40], _PATHS))
            if path in seen:
                raise ToolError("มี %s ซ้ำในรายการเดียวกัน" % path)
            seen.add(path)
            typ, kinds = ALLOWED[path]
            if kinds and kind not in kinds:
                raise ToolError("%s ใช้กับ%sเท่านั้น (แบบนี้เป็น%s)" % (path, "/".join(KIND_TH[k] for k in kinds), KIND_TH.get(kind, str(kind))))
            if typ == NUM:
                value = _number(path, value)
            elif typ == BOOL:
                if not isinstance(value, bool):
                    raise ToolError("%s ต้องเป็น true หรือ false" % path)
            elif typ == SEC:
                if not isinstance(value, str) or not value.strip() or len(value) > 120:
                    raise ToolError("%s ต้องเป็นข้อความหน้าตัด เช่น box 100x50x3.2" % path)
                value = value.strip()
                try:
                    sections.parse(value)
                except ValueError as e:
                    raise ToolError("%s: %s" % (path, e)) from e
            elif typ == MAT:
                if mats is None:
                    mats = self._materials()
                if not isinstance(value, str) or value not in mats:
                    raise ToolError("%s: ไม่รู้จักวัสดุ %s — เลือกจาก: %s" % (path, str(value)[:40], ", ".join(sorted(mats))))
            elif typ == NUMS:
                if not isinstance(value, list) or not value or len(value) > 60:
                    raise ToolError("%s ต้องเป็นรายการตัวเลข 1–60 ค่า (มม.)" % path)
                value = [_number(path, x) for x in value]
            elif typ == WELD:
                if isinstance(value, dict):
                    if set(value) != {"pitch"}:
                        raise ToolError('floor.weld แบบเชื่อมเป็นช่วงต้องเป็น {"pitch": ระยะ มม.}')
                    value = {"pitch": _number(path, value["pitch"])}
                elif value not in ("continuous", "none"):
                    raise ToolError('floor.weld ต้องเป็น continuous, none หรือ {"pitch": ระยะ มม.}')
            elif typ == PALLETS:
                if not isinstance(value, list) or not value or len(value) > 12:
                    raise ToolError("pallets ต้องเป็นรายการ 1–12 ใบ")
                out = []
                for p in value:
                    if not isinstance(p, dict) or not {"kg", "x", "a", "b"} <= set(p) or set(p) - {"kg", "x", "a", "b", "y"}:
                        raise ToolError("พาเลทแต่ละใบต้องมี kg, x, a, b (และ y ถ้าไม่อยู่กึ่งกลาง)")
                    out.append({k: _number("pallets." + k, v) for k, v in p.items()})
                value = out
            group, _, field = path.partition(".")
            if not field:
                new[group] = value
            else:
                if not isinstance(new.get(group), dict):
                    new[group] = {}
                new[group][field] = value
        if "cross.pitch" in seen and "cross.x" not in seen and (spec.get("cross") or {}).get("x"):
            raise ToolError("แบบนี้กำหนดตำแหน่งคานขวางเป็นรายการ (cross.x) การเปลี่ยน cross.pitch จึงไม่มีผล — ส่ง cross.x ชุดใหม่แทน")
        if sig(new) == sig({k: v for k, v in spec.items() if k != "materials"}):
            raise ToolError("ค่าที่ส่งมาเท่ากับค่าเดิมของแบบ ไม่มีอะไรเปลี่ยน")
        return new

    def _gate(self, spec):
        """ตรวจค่าทั้งแบบด้วยตัวสร้างโมเดล (เร็ว ไม่แก้สมการ) — ค่าผิดช่วง/ตำแหน่ง/หน้าตัดได้ข้อความไทยบอกสิ่งที่ต้องแก้"""
        body = service._fea_body()
        body.build({**spec, "materials": self._materials()})

    def t_try_change(self, args, ctx, ui):
        from .. import fea_docs
        from ..fea import assist
        spec = self._spec(ctx)
        new = self.changed(spec, args.get("changes"))
        self._gate(new)
        before = self._screen(ctx, same_version=True) or self._compute(spec, ui)
        ui.note("คำนวณแบบที่ลองเปลี่ยนค่า")
        after = self._compute(new, ui)
        diff = [{"path": d["path"], "label": d["label"], "from": d["a"], "to": d["b"]} for d in fea_docs.spec_diff(spec, new)][:30]
        rows0 = {assist.check_key(k): k for c in before.get("cases") or [] if not c.get("advisory") for k in c.get("checks") or []
                 if k.get("status") != "info"}
        moved = []
        for c in after.get("cases") or []:
            if c.get("advisory"):
                continue
            for k in c.get("checks") or []:
                if k.get("status") == "info":
                    continue
                k0 = rows0.get(assist.check_key(k))
                if k0 is None:
                    continue
                p0, p1 = float(k0.get("util") or 0) * 100, float(k.get("util") or 0) * 100
                if abs(p1 - p0) >= 3 or k0.get("status") != k.get("status"):
                    moved.append((abs(p1 - p0), {"case": k.get("case"), "part": k.get("label"), "key": k.get("key"),
                                                 "pct_before": round(p0), "pct_after": round(p1),
                                                 "status_before": k0.get("status"), "status_after": k.get("status")}))
        moved.sort(key=lambda x: -x[0])
        with self.lock:
            m = self.mem.setdefault(ctx.get("conv"), {"n": 0, "variants": OrderedDict()})
            self.mem.move_to_end(ctx.get("conv"))
            while len(self.mem) > 8:
                self.mem.popitem(last=False)
            m["n"] += 1
            vid = "v%d" % m["n"]
            m["variants"][vid] = {"changes": [{"path": c["path"], "value": c["value"]} for c in args["changes"]], "diff": diff,
                                  "spec": new, "res": after, "before": brief(before), "after": brief(after)}
            while len(m["variants"]) > MAX_VARIANTS:
                m["variants"].popitem(last=False)
        b0, b1 = brief(before), brief(after)
        out = {"variant": vid, "changes": diff, "before": b0, "after": b1, "moved_rows": [x[1] for x in moved[:12]],
               "steel_kg_delta": r((b1["steel_kg"] or 0) - (b0["steel_kg"] or 0), 3),
               "note": ("ผลลองบนสำเนา — แบบของผู้ใช้ยังเหมือนเดิม · ก่อน/หลังคำนวณด้วย Mesh เดียวกัน · "
                        "น้ำหนักเป็นค่าจากโมเดล · ผลตัดสินยังอยู่ใต้ขอบเขตเดิม (not_checked_by_program ใน get_results)")}
        return out, "%s: %s → %s" % (vid, b0.get("status_label") or "—", b1.get("status_label") or "—")

    def t_propose_change(self, args, ctx, ui):
        v = self._variant(ctx, args["variant"])
        if sig(self._spec(ctx)) == sig(v["spec"]):
            raise ToolError("แบบบนหน้าจอมีค่าชุดนี้อยู่แล้ว")
        title = " ".join(str(args.get("title") or "").split())[:120] or "ข้อเสนอแก้แบบ"
        ui.card({"variant": str(args["variant"]), "title": title, "changes": v["changes"], "diff": v["diff"],
                 "before": {"status": v["before"]["status"], "label": v["before"]["status_label"],
                            "sf": (v["before"]["min_safety_factor"] or {}).get("value"), "steel_kg": v["before"]["steel_kg"]},
                 "after": {"status": v["after"]["status"], "label": v["after"]["status_label"],
                           "sf": (v["after"]["min_safety_factor"] or {}).get("value"), "steel_kg": v["after"]["steel_kg"]}})
        return {"shown": True, "note": ("แสดงการ์ดให้ผู้ใช้แล้ว แบบยังไม่ถูกเปลี่ยน — ผู้ใช้ต้องกดปุ่มบนการ์ดและยืนยันเอง "
                                        "อย่าบอกว่าแก้แบบให้แล้ว")}, "แสดงการ์ดข้อเสนอ"

    def t_list_stock(self, args, ctx, ui):
        from ..fea import sections
        with self.db:
            st = service.fea_stock(self.con)
            mats = service.fea_materials(self.con)
        stock = st["stock"]
        tubes = []
        for t in list(stock.get("tubes") or [])[:120]:
            try:
                tubes.append({"section": t, "name": sections.describe(t)["label"]})
            except ValueError:
                tubes.append({"section": t})
        return {"plate_thickness_mm": [r(float(p), 4) for p in stock.get("plates") or []][:60], "box_and_pipe": tubes,
                "list_is": "รายการที่ผู้ใช้บันทึกไว้" if st.get("saved") else "ค่าตั้งต้นของโปรแกรม รวมความหนาแผ่นจากทะเบียนใบเซอร์ (ผู้ใช้ยังไม่ได้บันทึกรายการสต็อกเอง)",
                "bent_sections_note": "หน้าตัดพับ (ราง ตัวยู ฉาก ซี) และเหล็กแบน ทำจากเหล็กแผ่น — ถือว่ามีเมื่อมีแผ่นหนาเท่านั้น",
                "materials_yield_mpa": {n: r(m.get("fy"), 4) for n, m in sorted(mats.items())}}, ""

    def t_section_info(self, args, ctx, ui):
        try:
            with self.db:
                s = service.fea_section(str(args["section"]).strip(), self.con)
        except ValueError as e:
            raise ToolError(str(e)) from e
        keep = ("name", "label", "kind", "h", "b", "t", "A", "Iy", "Iz", "J", "Zy", "Zz", "kg_m", "stock", "stock_note")
        out = {k: r(s.get(k), 4) for k in keep if s.get(k) not in (None, "")}
        out["units"] = "A มม.² · Iy Iz J มม.⁴ · Zy Zz มม.³ · kg_m กก./ม. · แกน y = แกนดัดหลัก (รับน้ำหนักแนวดิ่ง)"
        return out, ""

    def t_search_manual(self, args, ctx, ui):
        out = manual.search(str(args["query"]), args.get("limit") or 5)
        return out, "พบ %d ตอน" % out.get("found", 0)

    def t_read_manual(self, args, ctx, ui):
        out = manual.read(str(args["section"]), args.get("part") or 1)
        if out.get("error"):
            raise ToolError(out["error"])
        return out, ""

    def t_list_saved_designs(self, args, ctx, ui):
        with self.db:
            rows = service.fea_models(self.con)
        out = []
        for m in rows[:80]:
            ap = m.get("approval") or {}
            out.append({"design_id": m["id"], "name": m["name"], "kind": KIND_TH.get(m["kind"], m["kind"]), "status": m["status"],
                        "revision": m["rev"], "payload_kg": m.get("payload_kg"), "body_kg": r(m.get("body_kg"), 4),
                        "min_safety_factor": r(m.get("min_sf")), "checklist_state": m.get("ready"),
                        "computed_by_program_version": m.get("program_version"), "updated": m.get("updated_at"),
                        "needs_rerun_old_method": bool(m.get("old_method")),
                        "approval_record": ("มีบันทึกรับรองของฉบับปัจจุบัน" if ap.get("current") else "มีบันทึกรับรองของฉบับก่อน") if ap else "ไม่มีบันทึกรับรอง"})
        return {"designs": out, "more": max(0, len(rows) - 80),
                "note": "การรับรองมาจากบันทึกที่ผู้ใช้พิมพ์ไว้เท่านั้น หลักฐานจริงคือเอกสารที่ลงนาม"}, "%d แบบ" % len(rows)

    # ----- ผู้ใช้กดใช้ข้อเสนอ (เรียกจากหน้าจอ ไม่ใช่จากผู้ช่วย) -----
    def apply(self, spec, changes):
        """ใส่ค่าที่เสนอลงในแบบที่หน้าจอส่งมา ตรวจซ้ำทั้งหมด คืน (แบบใหม่, รายการที่เปลี่ยน) — ไม่คำนวณ ไม่บันทึก"""
        from .. import fea_docs
        if not isinstance(spec, dict) or not spec.get("kind"):
            raise ToolError("ไม่มีแบบบนหน้าจอให้ใส่ค่า")
        try:
            new = self.changed(spec, changes)
            self._gate(new)
        except FEA_ERRORS as e:
            raise ToolError(self.fea_msg(e) or "ค่าที่เสนอใช้กับแบบบนหน้าจอตอนนี้ไม่ได้") from e
        return new, [{"label": d["label"], "from": d["a"], "to": d["b"]} for d in fea_docs.spec_diff(spec, new)][:30]


def _number(path, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ToolError("%s ต้องเป็นตัวเลข" % path)
    return float(v)
