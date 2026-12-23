"""ค่าที่ต้องวัดจริง (รุ่น 2.66) — รายการค่าที่ต้องไปวัดจากชิ้นงาน/คันจริง แยกตามผู้วัด เพื่อส่งให้ฝ่ายผลิต ช่าง และฝ่ายตรวจสอบ

หลัก:
- รวบรวมจากค่าของแบบและผลที่มีอยู่แล้วเท่านั้น ไม่คำนวณโครงสร้างใหม่ และไม่ตัดสินผ่าน/ไม่ผ่าน
- สามกลุ่ม: shop = ฝ่ายผลิต/ช่าง (ขนาดและตำแหน่งจริงของชิ้นงาน) · veh = ข้อมูลรถที่ติดตั้ง · qc = ฝ่ายตรวจสอบ (วัดเทียบกับค่าที่โปรแกรมคาด)
- ที่มาของค่าที่ใช้อยู่ (src): missing = ยังไม่ได้กรอก · default = โปรแกรมใช้ค่าตั้งต้น · assumed = ค่าสมมติ/ค่าที่ยังไม่ได้มาจากแบบ
  · given = กรอกแล้ว (วัดยืนยันกับของจริง) · expect = ค่าที่โปรแกรมคาด (วัดเทียบ) · open = ไม่มีค่าคาด จดค่าที่อ่านได้
- ใบพิมพ์ใช้คำว่า "วัดได้" และ "วัดแล้ว" ไม่มีช่องตัดสิน — การเทียบทำในโปรแกรมเมื่อกรอกค่ากลับ
"""
from __future__ import annotations

from html import escape as e

from . import body, testsheet

WHO = {"shop": "ฝ่ายผลิต / ช่าง", "veh": "ข้อมูลรถที่ติดตั้ง", "qc": "ฝ่ายตรวจสอบ"}
WHO_NOTE = {
    "shop": "ขนาดและตำแหน่งจริงของชิ้นงาน — วัดจากชิ้นงานที่ประกอบแล้ว ส่งค่ากลับให้ผู้คำนวณกรอกในแบบ",
    "veh": "ข้อมูลของรถคันที่จะติดตั้ง — วัด/ชั่งจากรถจริง หรือดูจากเอกสารของรถ ส่งค่ากลับให้ผู้คำนวณกรอกในหัวข้อ รถที่ติดตั้ง",
    "qc": "วัดจากคันจริงเทียบกับค่าที่โปรแกรมคาด — กรอกค่าที่วัดได้กลับในหน้า ผลวัดจริง ของแบบนี้ โปรแกรมจะเทียบให้",
}
SRC = {"missing": "ยังไม่ได้กรอก", "default": "ค่าตั้งต้นของโปรแกรม", "assumed": "ค่าสมมติ", "given": "กรอกแล้ว — วัดยืนยัน",
       "expect": "โปรแกรมคาด", "open": "จดค่าที่วัดได้"}
NEED = ("missing", "default", "assumed")          # ที่มาที่ถือว่า "ยังต้องการค่าจริง"
NOT_CHECKED = ("ใบนี้เป็นรายการค่าที่ต้องวัด ไม่ใช่ใบตรวจรับและไม่ใช่ใบรับรองความปลอดภัย · โปรแกรมไม่ได้ตรวจรอยเชื่อม สลักเกลียว ยูโบลต์ "
               "ความล้า และแชสซีของรถ — ตรวจด้วยคนตามมาตรฐานของโรงงาน")

# วิธีวัดของแต่ละช่อง (ช่องที่ไม่อยู่ในตารางใช้ข้อความทั่วไป)
HOW = {
    "L": "ตลับเมตร: ขอบหน้าพื้นถึงขอบท้ายพื้น", "W": "ตลับเมตร: ขอบซ้ายถึงขอบขวาของพื้น",
    "floor.t": "เวอร์เนียร์/ไมโครมิเตอร์ที่ขอบแผ่น หรือเครื่องวัดความหนา", "sides.t": "เวอร์เนียร์ที่ขอบแผ่นฝา", "front.t": "เวอร์เนียร์ที่ขอบแผ่นฝา",
    "tail.t": "เวอร์เนียร์ที่ขอบแผ่นฝา", "sides.h": "ตลับเมตร: ผิวพื้นถึงขอบบนฝา", "front.h": "ตลับเมตร: ผิวพื้นถึงขอบบนฝา", "tail.h": "ตลับเมตร: ผิวพื้นถึงขอบบนฝา",
    "cross.sec": "วัดหน้าตัดจริง: กว้าง × สูง × หนา", "rails.sec": "วัดหน้าตัดจริง: กว้าง × สูง × หนา", "edge.sec": "วัดหน้าตัดจริง: กว้าง × สูง × หนา",
    "spine.sec": "วัดหน้าตัดจริง: กว้าง × สูง × หนา", "cross.pitch": "ตลับเมตร: ศูนย์คานขวางถึงศูนย์คานขวางตัวถัดไป",
    "cross.first": "ตลับเมตร: ขอบหน้าพื้นถึงศูนย์คานขวางตัวแรก", "rails.spacing": "ตลับเมตร: ศูนย์คานยาวซ้ายถึงศูนย์คานยาวขวา",
    "lift.hinge_x": "ตลับเมตร: ขอบหน้าพื้นถึงศูนย์สลักบานพับท้าย (วัดตามแนวยาว กระบะวางราบ)",
    "lift.cyl_x": "ตลับเมตร: ขอบหน้าพื้นถึงศูนย์สลักหูยกของกระบะ (กระบะวางราบ)",
    "lift.mech.top_d": "ระยะดิ่งจากท้องพื้นลงถึงศูนย์สลักหูยก", "lift.mech.hinge_d": "ระยะดิ่งจากท้องพื้นลงถึงศูนย์สลักบานพับท้าย",
    "lift.mech.base_x": "ขอบหน้าพื้นถึงศูนย์สลักจุดหมุนบนเฟรมล่าง (กระบะวางราบ)", "lift.mech.base_d": "ระยะดิ่งจากท้องพื้นลงถึงศูนย์สลักจุดหมุนบนเฟรมล่าง",
    "lift.mech.knee_x": "ขอบหน้าพื้นถึงศูนย์สลักหัวเข่า (กระบะวางราบ)", "lift.mech.knee_d": "ระยะดิ่งจากท้องพื้นลงถึงศูนย์สลักหัวเข่า (กระบะวางราบ)",
    "lift.mech.rod_x": "ขอบหน้าพื้นถึงศูนย์สลักปลายก้านกระบอก (กระบะวางราบ)", "lift.mech.rod_d": "ระยะดิ่งจากท้องพื้นลงถึงศูนย์สลักปลายก้านกระบอก (กระบะวางราบ)",
    "lift.cyl_min": "ศูนย์สลักถึงศูนย์สลัก ตอนกระบอกหดสุด", "lift.cyl_max": "ศูนย์สลักถึงศูนย์สลัก ตอนกระบอกยืดสุด (ถอดจากชุดแขนหรือดูแบบกระบอก)",
    "lift.bore": "ดูป้าย/แบบของกระบอก (Ø ลูกสูบ ไม่ใช่ Ø นอกของเสื้อ)", "lift.cyl_rod": "เวอร์เนียร์วัด Ø ก้านกระบอก",
    "lift.pressure": "อ่านเกจตอนกระบอกสุดระยะ หรือค่าที่ตั้งวาล์วระบายจากป้ายชุดปั๊ม",
    "lift.hinge_span": "ตลับเมตร: ศูนย์บานพับท้ายซ้ายถึงศูนย์บานพับท้ายขวา",
    "lift.sub_sec": "วัดหน้าตัดคานยาวของเฟรมล่าง: กว้าง × สูง × หนา", "lift.sub_mounts": "ขอบหน้าพื้นถึงศูนย์จุดยึดเฟรมล่างกับแชสซี ทุกจุด (อย่างน้อย 2 จุด)",
    "lift.sub_top_d": "ระยะดิ่งจากท้องพื้นลงถึงหลังคานยาวของเฟรมล่าง (กระบะวางราบ)",
    "vehicle.wheelbase": "ตลับเมตร: ศูนย์เพลาหน้าถึงศูนย์เพลาหลัง หรือดูจากเอกสารของรถ", "vehicle.body_x0": "ตลับเมตร: ศูนย์เพลาหน้าถึงขอบหน้าพื้นกระบะ",
    "vehicle.kerb_front": "ชั่งเพลาหน้า รถเปล่าก่อนติดตั้งกระบะ ไม่มีคนบนรถ", "vehicle.kerb_rear": "ชั่งเพลาหลัง รถเปล่าก่อนติดตั้งกระบะ ไม่มีคนบนรถ",
    "vehicle.track": "ตลับเมตร: กึ่งกลางหน้ายางซ้ายถึงกึ่งกลางหน้ายางขวา (เพลาหลัง)", "vehicle.floor_h": "ตลับเมตร: พื้นดินถึงท้องพื้นกระบะ รถเปล่า จอดบนพื้นเรียบ",
    "vehicle.kit_kg": "ชั่งเฟรมล่าง ชุดยก ปั๊ม ถังน้ำมัน ก่อนประกอบ", "vehicle.cg_h": "ดูจากเอกสารของผู้ผลิตรถ (ไม่มี = เว้นว่าง โปรแกรมใช้ค่าสมมติและบอกไว้)",
    "tow.coupling_x": "ตลับเมตร: ขอบหน้าพื้นถึงศูนย์ลูกบอลหัวลาก", "tow.axle_x": "ตลับเมตร: ขอบหน้าพื้นถึงศูนย์ชุดเพลา",
    "tow.drawbar": "วัดหน้าตัดคันลาก: กว้าง × สูง × หนา", "unsprung_kg": "ชั่งชุดเพลา ล้อ แหนบ ก่อนประกอบ",
}
HOW_PART = {"pin_d": "เวอร์เนียร์วัด Ø สลัก", "pin_rod_d": "เวอร์เนียร์วัด Ø สลัก", "hinge_pin_d": "เวอร์เนียร์วัด Ø สลักบานพับ",
            "plate_t": "เวอร์เนียร์วัดความหนาแผ่น", "lug_t": "เวอร์เนียร์วัดความหนาแผ่น", "hinge_t": "เวอร์เนียร์วัดความหนาแผ่น", "base_t": "เวอร์เนียร์วัดความหนาแผ่น",
            "plate_e": "ศูนย์รูสลักถึงขอบแผ่นด้านที่ใกล้สุด", "lug_w": "ความกว้างแผ่นหูตรงแนวรูสลัก", "hinge_w": "ความกว้างแผ่นหูตรงแนวรูสลัก",
            "cyl_od": "เวอร์เนียร์/สายวัดรอบเสื้อกระบอก", "width": "ตลับเมตร: นอกสุดถึงนอกสุดของชุดยกตามขวาง",
            "pin_mat": "ดูใบรับรองวัสดุ/ใบสั่งซื้อของสลัก", "mat": "ดูใบรับรองวัสดุของแผ่น", "arm_sec": "วัดหน้าตัดแขนล่าง: กว้าง × สูง × หนา",
            "sub_cross_sec": "วัดหน้าตัดคานขวางของเฟรมล่าง", "base_sec": "วัดหน้าตัดคานรับจุดหมุน", "base_span": "ตลับเมตร: ช่วงของคานรับจุดหมุนระหว่างคานยาวของเฟรมล่าง",
            "lug_weld": "วัดความยาวแนวเชื่อมรวมและขนาดขา (ข้อมูลแรงต่อความยาว ไม่ใช่ผลตรวจรอยเชื่อม)",
            "hinge_weld": "วัดความยาวแนวเชื่อมรวมและขนาดขา (ข้อมูลแรงต่อความยาว ไม่ใช่ผลตรวจรอยเชื่อม)",
            "base_weld": "วัดความยาวแนวเชื่อมรวมและขนาดขา (ข้อมูลแรงต่อความยาว ไม่ใช่ผลตรวจรอยเชื่อม)"}
ASBUILT = ("L", "W", "floor.t", "cross.sec", "cross.pitch", "cross.first", "rails.sec", "rails.spacing", "edge.sec", "spine.sec",
           "sides.h", "sides.t", "front.h", "front.t", "tail.h", "tail.t", "tow.coupling_x", "tow.axle_x", "tow.drawbar")
LIFT_PINS = ("hinge_x", "cyl_x", "mech.top_d", "mech.hinge_d", "mech.base_x", "mech.base_d", "mech.knee_x", "mech.knee_d", "mech.rod_x", "mech.rod_d")
LIFT_CYL = ("cyl_min", "cyl_max", "bore", "cyl_rod", "pressure")
VEH = (("wheelbase", True), ("body_x0", True), ("kerb_front", True), ("kerb_rear", True), ("track", True), ("floor_h", True), ("kit_kg", False), ("cg_h", False))
TXT = {"lift.sub_sec": "เฟรมล่าง · หน้าตัดคานยาวของเฟรมล่าง", "lift.sub_mounts": "เฟรมล่าง · ตำแหน่งจุดยึดกับแชสซี ห่างจากหน้า (มม.)",
       "lift.sub_top_d": "เฟรมล่าง · หลังคานยาวของเฟรมล่าง ต่ำกว่าท้องพื้น (มม.)", "lift.hinge_span": "ชุดยก · ระยะห่างบานพับท้ายซ้าย–ขวา (มม.)",
       "unsprung_kg": "น้ำหนักชุดเพลา ล้อ แหนบ (กก.)",
       "lift.cyl_n": "จำนวนกระบอก (ตัว)", "lift.cyl_angle": "มุมกระบอกจากแนวนอนตอนเริ่มยก (องศา)",
       "lift.cyl_cap_kg": "แรงยกที่กระบอก/ชุดยกรับได้ (กก.)", "lift.rated_kg": "พิกัดน้ำหนักบรรทุกของชุดยก (กก.)",
       "lift.tilt_stop": "มุมของตัวหยุดมุมยก (องศา)"}


def _gp(s, path: str):
    for k in path.split("."):
        s = s.get(k) if isinstance(s, dict) else None
    return s


def _show(v) -> str:
    if v is None or v == "" or v == []:
        return ""
    if isinstance(v, bool):
        return "ใช่" if v else "ไม่"
    if isinstance(v, (int, float)):
        return f"{float(v):,.10g}"
    if isinstance(v, (list, tuple)):
        return " · ".join(_show(x) for x in v)
    return str(v)


def _unit(lbl: str) -> tuple[str, str]:
    """แยกหน่วยท้ายชื่อช่อง "… (มม.)" → (ชื่อ, หน่วย)"""
    for u in ("มม.", "กก.", "บาร์", "องศา"):
        if lbl.endswith(f"({u})"):
            return lbl[: -len(u) - 2].rstrip(), u
    return lbl, ""


def build(res: dict, label=None, done: dict | None = None) -> dict:
    """res = ผลวิเคราะห์หรือผลที่เก็บกับฉบับ (ต้องมี spec) · label(path) = ชื่อไทยของช่อง · done = {ชนิดผลวัด: จำนวนที่บันทึกแล้ว}

    คืน {"kind", "groups": [{"k", "who", "note", "rows": [...]}], "count": {src: n}, "need": จำนวนแถวที่ยังต้องการค่าจริง, "total"}
    แถว: {"k", "who", "sec" หัวข้อย่อย, "what", "how", "unit", "now" ค่าที่ใช้อยู่/ค่าที่คาด, "src", "p" ช่องในฟอร์ม, "meas" ชนิดผลวัด, "note", "done"}"""
    sp = res.get("spec") or {}
    kind = res.get("kind") or sp.get("kind")
    label = label or (lambda p: p)
    done = done or {}
    rows = []

    def add(who, sec, k, what, how, now, src, unit="", p="", meas="", note=""):
        rows.append({"k": k, "who": who, "sec": sec, "what": what, "how": how, "unit": unit, "now": now, "src": src, "p": p, "meas": meas, "note": note,
                     "done": int(done.get(meas) or 0) if meas else 0})

    def field(who, sec, path, need=True, src=None, note=""):
        v = _gp(sp, path)
        txt = _show(v)
        what, unit = _unit(TXT.get(path) or label(path))
        s_ = src or ("given" if txt else "missing")
        if not txt and not need:
            note = (note + " · " if note else "") + "ไม่บังคับ"
        add(who, sec, path, what, HOW.get(path, "วัดจากชิ้นงานจริง"), txt, s_, unit, path, note=note)

    # ---------- ฝ่ายผลิต / ช่าง
    for i, a in enumerate(sp.get("assumed") or []):
        if isinstance(a, dict) and a.get("t") and a.get("k") != "example":
            ps = [p for p in (a.get("p") or []) if isinstance(p, str)]
            add("shop", "ค่าที่ยังไม่ได้มาจากแบบ", f"assumed{i}", str(a["t"]), "วัดจากชิ้นงานจริง หรือยืนยันกับแบบ แล้วแจ้งผู้คำนวณ",
                " · ".join(f"{_unit(label(p))[0]} {_show(_gp(sp, p))}".strip() for p in ps[:4]), "assumed", p=ps[0] if ps else "")
    lift = sp.get("lift") if kind == "dump" and isinstance(sp.get("lift"), dict) else None
    ex = bool(res.get("example")) or any(isinstance(a, dict) and a.get("k") == "example" for a in sp.get("assumed") or [])
    if lift:
        scissor = lift.get("type") == "scissor"
        sec = "ชุดยกดั้มพ์ — ตำแหน่งสลัก (กระบะวางราบ)"
        for k in (LIFT_PINS if scissor else LIFT_PINS[:2]):
            # แบบที่ยังเป็นค่าตัวอย่างของโปรแกรม: ตำแหน่งชุดยกก็เป็นค่าตัวอย่าง ไม่ใช่ "กรอกแล้ว" (2.70)
            has = bool(_show(_gp(sp, "lift." + k)))
            field("shop", sec, "lift." + k, src="assumed" if ex and has else None, note="ค่าตัวอย่างของโปรแกรม" if ex and has else "")
        if not scissor:
            add("shop", sec, "lift.type", "ชุดยกเป็นแบบกรรไกรหรือกระบอกดันตรง", "ดูของจริง — ถ้าเป็นแบบกรรไกร ต้องวัดตำแหน่งสลักทั้งห้าจุด",
                "กระบอกดันตรง (ตามค่าตัวอย่างของโปรแกรม)" if ex else "กระบอกดันตรง (ตามที่กรอก)", "assumed" if ex else "given", p="lift.type",
                note="ถ้าของจริงเป็นชุดยกแบบกรรไกร ให้แจ้งผู้คำนวณเพื่อกรอกตำแหน่งสลักหูยก หัวเข่า ปลายก้าน และจุดหมุนบนเฟรมล่าง")
        sec = "ชุดยกดั้มพ์ — กระบอกของคันนี้"
        for k in LIFT_CYL:
            field("shop", sec, "lift." + k)
        # รุ่น 2.70: ค่าที่ขับผลของชุดยกแต่เดิมไม่อยู่ในรายการ
        if lift.get("cyl_n") not in (None, ""):
            field("shop", sec, "lift.cyl_n")
        if not scissor:
            field("shop", sec, "lift.cyl_angle", note="กระบอกดันตรง: มุมนี้กำหนดแรงกระบอกที่ต้องใช้ตอนเริ่มยก")
            field("shop", sec, "lift.cyl_cap_kg", need=False, note="จากป้ายหรือเอกสารของกระบอก — ไม่กรอก โปรแกรมคิดจากลูกสูบ × ความดัน")
        for k, nt in (("rated_kg", "พิกัดจากผู้ผลิตชุดยก"), ("tilt_stop", "ถ้ามีตัวหยุดมุมยก"), ("load_cg_h", "ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น ตอนบรรทุกจริง")):
            if lift.get(k) not in (None, "") or k == "tilt_stop":
                field("shop", sec, "lift." + k, need=False, note=nt)
        if scissor:
            vals, dfl = body.hoist_parts(lift)
            sec = "ชุดยกดั้มพ์ — ขนาดชิ้นส่วน (สลัก แผ่นแขน หู)"
            for k in dfl:
                lb, unit = _unit(label("lift.parts." + k))
                add("shop", sec, "lift.parts." + k, lb if lb != "lift.parts." + k else body.HOIST_PART_LABEL.get(k, k),
                    HOW_PART.get(k, "วัดจากชิ้นงานจริง"), _show(vals.get(k)), "default", unit, "lift.parts." + k)
            pr = lift.get("parts") if isinstance(lift.get("parts"), dict) else {}
            for k in vals:                                 # ขนาดที่ผู้ใช้กรอกเอง: ยืนยันกับของจริงเหมือนตำแหน่งสลัก (เดิมแสดงเฉพาะค่าตั้งต้น)
                if k not in dfl and k not in ("lug_weld", "hinge_weld", "base_weld") and _show(vals.get(k)):
                    lb, unit = _unit(label("lift.parts." + k))
                    add("shop", sec, "lift.parts." + k, lb if lb != "lift.parts." + k else body.HOIST_PART_LABEL.get(k, k),
                        HOW_PART.get(k, "วัดจากชิ้นงานจริง"), _show(vals.get(k)), "given", unit, "lift.parts." + k)
            for k in ("lug_weld", "hinge_weld", "base_weld"):
                lb, unit = _unit(label("lift.parts." + k))
                if pr.get(k) in (None, ""):
                    add("shop", sec, "lift.parts." + k, lb, HOW_PART[k], "", "missing", unit, "lift.parts." + k, note="ไม่บังคับ")
                else:
                    add("shop", sec, "lift.parts." + k, lb, HOW_PART[k], _show(pr.get(k)), "given", unit, "lift.parts." + k)
            sec = "เฟรมล่างและบานพับท้าย"
            field("shop", sec, "lift.hinge_span", note="" if lift.get("hinge_span") not in (None, "") else "ยังไม่กรอก โปรแกรมใช้ระยะห่างคานยาวแทน")
            for k in ("sub_sec", "sub_mounts", "sub_top_d"):
                field("shop", sec, "lift." + k, need=k != "sub_top_d")
    for p in ASBUILT:
        if _show(_gp(sp, p)):
            field("shop", "ยืนยันขนาดหลักตามแบบ", p, src="assumed" if ex else "given",
                  note="ค่าตัวอย่างของโปรแกรม" if ex else "")
    if kind == "trailer" and sp.get("unsprung_kg") not in (None, ""):
        field("shop", "ยืนยันขนาดหลักตามแบบ", "unsprung_kg", src="assumed" if ex else "given")

    # ---------- วิเคราะห์เชิงลึก (รุ่น 2.70): ค่าหน้างานที่ขับผลของหัวข้อนั้น — ยังไม่กรอก = โปรแกรมใช้ค่าตัวอย่างหรือไม่คิดให้
    adv = sp.get("adv") if isinstance(sp.get("adv"), dict) else {}
    sec = "วิเคราะห์เชิงลึก — รอยเชื่อมและสลักเกลียว (ข้อมูลประกอบ ไม่ใช่การตรวจรอยเชื่อม/สลักเกลียว)"
    adv_shop = (("lug_leg", "hinge_leg", "base_leg") if lift and lift.get("type") == "scissor" else ()) + ("cross_weld", "cross_leg") \
        + (("sub_bolt_n", "sub_bolt_d") if kind != "trailer" else ())
    for k in adv_shop:
        lb, unit = _unit(label("adv." + k))
        v = _show(adv.get(k))
        add("shop", sec, "adv." + k, lb, {"sub_bolt_n": "นับที่จุดยึดจริง", "sub_bolt_d": "เวอร์เนียร์วัด Ø สลักเกลียว", "cross_weld": "ตลับเมตรวัดความยาวรอยเชื่อมจริงต่อจุดต่อ"}.get(
            k, "เกจวัดขารอยเชื่อม"), v, "given" if v else "missing", unit, "adv." + k, note="" if v else "ไม่บังคับ · ไม่กรอก โปรแกรมไม่คิดข้อนี้ให้")
    if kind == "dump":
        sec = "วิเคราะห์เชิงลึก — การไหลของวัสดุตอนเท (จากการเทจริง)"
        for k, hw in (("flow_start", "เทวัสดุจริง จดมุมยกตอนวัสดุเริ่มไหล"), ("flow_end", "จดมุมยกตอนวัสดุไหลหมด"), ("lift_s", "จับเวลายกกระบะจากวางราบถึงมุมยกสุด (บรรทุกเต็ม)"), ("stick_pct", "ประมาณส่วนของวัสดุที่ค้างในกระบะหลังเทสุด")):
            lb, unit = _unit(label("adv." + k))
            v = _show(adv.get(k))
            add("qc", sec, "adv." + k, lb, hw, v, "given" if v else "default", unit, "adv." + k, note="" if v else "ยังไม่กรอก โปรแกรมใช้ค่าตัวอย่างของโปรแกรม (ไม่ใช่เกณฑ์)")

    # ---------- ข้อมูลรถที่ติดตั้ง
    if kind != "trailer":
        v = sp.get("vehicle") if isinstance(sp.get("vehicle"), dict) else {}
        for k, need in VEH:
            if k in ("track", "floor_h", "cg_h") and kind != "dump" and v.get(k) in (None, ""):
                continue                                   # ดั้มพ์: ใช้กับเสถียรภาพตอนเท · พื้นเรียบ: แสดงเมื่อกรอกไว้ (วิเคราะห์เชิงลึกใช้)
            if k == "kit_kg" and kind != "dump":
                continue
            field("veh", "รถคันที่จะติดตั้ง", "vehicle." + k, need=need,
                  note="โปรแกรมใช้ค่าสมมติ (สัดส่วนของความสูงท้องพื้น) และบอกไว้ในผล" if k == "cg_h" and v.get(k) in (None, "") else "")

    # ---------- ฝ่ายตรวจสอบ: วัดเทียบกับค่าที่โปรแกรมคาด
    try:
        xp = testsheet.expected(res)
    except (KeyError, TypeError, ValueError):
        xp = None
    if xp:
        n0 = testsheet._n
        wt = (lambda v: f"{n0(v)} (ช่วงที่คาด {n0(v * (1 - testsheet.W_TOL))}–{n0(v * (1 + testsheet.W_TOL))})") if xp["weighed"] else (lambda v: f"{n0(v)} (ประมาณ ยังไม่เคยชั่ง)")
        wsrc = "expect"
        wnote = "" if xp["weighed"] else "รุ่นนี้ยังไม่เคยชั่ง: ไม่มีช่วงยอมรับ — การชั่งครั้งแรกคือการปรับเทียบน้ำหนักครั้งแรก"
        sec = "ชั่งน้ำหนัก"
        if kind == "trailer":
            if xp["scale_kg"] is not None:
                add("qc", sec, "w_total", "น้ำหนักหางเปล่า ทั้งคัน", "ชั่งบนล้อตัวเอง ไม่มีของบรรทุก", wt(xp["scale_kg"]), wsrc, "กก.", meas="weigh_total", note=wnote)
            if xp["ball_kg"] is not None:
                add("qc", sec, "w_ball", "แรงกดลูกบอล หางเปล่า", "หัวลากวางบนตาชั่งที่ความสูงใช้งาน หางอยู่ในระดับ",
                    f"{n0(xp['ball_kg'])}" + (" (ช่วงที่คาด ±10 กก.)" if xp["weighed"] else " (ประมาณ ยังไม่เคยชั่ง)"), wsrc, "กก.", meas="weigh_ball",
                    note="ค่าติดลบ = หัวลากลอยขึ้นตอนหางเปล่า" if xp["ball_kg"] < 0 else "")
                if xp["scale_kg"] is not None:
                    add("qc", sec, "w_axle", "น้ำหนักลงชุดเพลา หางเปล่า", "ถ้าตาชั่งแยกเพลาได้", wt(xp["scale_kg"] - xp["ball_kg"]), wsrc, "กก.", meas="weigh_axle")
        else:
            if xp["scale_kg"] is not None:
                add("qc", sec, "w_total", "น้ำหนักกระบะเปล่า ก่อนขึ้นรถ", "ชั่งเฉพาะกระบะ — ถ้าชั่งไม่ได้ ให้ชั่งรถก่อนและหลังติดตั้ง", wt(xp["scale_kg"]), wsrc, "กก.",
                    meas="weigh_total", note=wnote)
            ax = xp["axle"]
            for k, nm, mt in (("front", "เพลาหน้า", "weigh_front"), ("rear", "เพลาหลัง", "weigh_rear"), ("total", "ทั้งคัน", "weigh_vehicle")):
                add("qc", sec, "w_" + k, f"หลังติดตั้งกระบะ: {nm}", "รถ + กระบะเปล่า ไม่มีคนบนรถ", n0(ax[k]) if ax else "", "expect" if ax else "open", "กก.", meas=mt,
                    note="ข้อมูล ไม่ตัดสิน" if ax else xp["axle_why"])
        if kind == "dump":
            sec = "ชุดยกดั้มพ์"
            t = xp["tilt"]
            add("qc", sec, "tilt", "มุมยกสุดของกระบะ (ยกเปล่าจนสุด)", "มุมของพื้นกระบะเทียบกับตอนวางราบ — รถจอดเอียงให้หักมุมตอนวางราบออก",
                f"{t['deg']:.1f} (ช่วงที่คาด {t['deg'] - testsheet.TILT_TOL:.1f}–{t['deg'] + testsheet.TILT_TOL:.1f})" if t else "", "expect" if t else "open", "องศา",
                meas="tilt_max", note=("หยุดเพราะ" + {"stroke": "กระบอกสุดระยะชัก", "stop": "ตัวหยุดมุมยกที่กรอกไว้", "linkage": "ชุดแขนถึงขีดก่อน"}.get(t["by"], "")
                                       + " · ช่วง ±2° เป็นเกณฑ์ของโปรแกรมเอง") if t else xp["tilt_why"])
            add("qc", sec, "p_empty", "แรงดันตอนเริ่มยก กระบะเปล่า", "อ่านเกจตอนหน้ากระบะเริ่มลอยจากเฟรม", "", "open", "บาร์", meas="cyl_pressure",
                note="โปรแกรมเทียบให้เมื่อกรอกกลับ (เลือก ตอนวัดตั้งอยู่บน: ยกดั้มพ์)")
            add("qc", sec, "p_load", "แรงดันตอนเริ่มยก มีน้ำหนักทดสอบ", "จดน้ำหนักและตำแหน่งของที่วางด้วย", "", "open", "บาร์", meas="cyl_pressure",
                note="โปรแกรมเทียบให้เมื่อกรอกกลับ พร้อมน้ำหนักและตำแหน่งของที่วาง")
        add("qc", "ระยะยุบ (ทำเมื่อวางน้ำหนักทดสอบได้)", "defl", "ระยะยุบหนึ่งจุดที่วิศวกรเลือก",
            "ไดอัลเกจ: จดจุดวัด (x, y) ฐานรอง จุดอ้างอิงของเกจ น้ำหนักทดสอบและตำแหน่ง ค่าก่อนวาง/วางครบ/หลังเอาออก", "", "open", "มม.", meas="defl",
            note="ไม่มีค่าคาดล่วงหน้า: โปรแกรมคำนวณค่าที่จุดวัดเดียวกันให้เมื่อกรอกกลับ")
        add("qc", "ความหนาเหล็ก", "thk", "ความหนาเหล็กของแผ่นพื้นและคานหลัก", "เวอร์เนียร์/เครื่องวัดความหนา วัดอย่างน้อยชิ้นละ 3 จุด", "", "open", "มม.", meas="thickness",
            note="เทียบกับความหนาในแบบเมื่อกรอกกลับ")

    groups = [{"k": w, "who": WHO[w], "note": WHO_NOTE[w], "rows": [r for r in rows if r["who"] == w]} for w in WHO]
    groups = [g for g in groups if g["rows"]]
    count = {}
    for r in rows:
        count[r["src"]] = count.get(r["src"], 0) + 1
    return {"kind": kind, "groups": groups, "count": count, "need": sum(1 for r in rows if r["src"] in NEED and "ไม่บังคับ" not in r["note"]), "total": len(rows)}


def _html(data: dict, meta: dict, who: str = "") -> str:
    """ใบค่าที่ต้องวัดจริง พิมพ์ได้ — who = shop / veh / qc หรือว่าง = ทุกกลุ่ม · meta: name, kind, report_no, date, so_no, customer, rev, latest, example"""
    groups = [g for g in data["groups"] if not who or g["k"] == who]
    warn = []
    if meta.get("example"):
        warn.append("ค่าในแบบยังเป็นค่าตัวอย่างของโปรแกรม — ค่าในช่อง “ค่าในแบบ / โปรแกรมคาด” ยังใช้เทียบกับของจริงไม่ได้")
    if meta.get("rev") and meta.get("latest") and meta["rev"] != meta["latest"]:
        warn.append(f"ใบนี้พิมพ์จากฉบับ R{meta['rev']} ซึ่งไม่ใช่ฉบับล่าสุด (ล่าสุดคือ R{meta['latest']})")
    title = "ใบค่าที่ต้องวัดจริง" + (f" — {WHO[who]}" if who in WHO else "")
    head = (f'<div class="head"><div><div class="k">RRS CAE · ค่าที่ต้องวัดจริง</div><h1>{e(title)}</h1>'
            f'<div>{e(meta.get("name") or "")} · {e(testsheet.KIND.get(meta.get("kind"), str(meta.get("kind") or "")))}</div></div>'
            f'<div class="r">จากเลขรายงาน <b>{e(meta.get("report_no") or "—")}</b><br>บันทึกฉบับเมื่อ {e(meta.get("date") or "—")}'
            + "".join(f"<br>{k} <b>{e(str(meta[m]))}</b>" for m, k in (("customer", "ลูกค้า"), ("so_no", "เลขที่งาน / SO")) if meta.get(m))
            + "</div></div>")
    fill = ('<table class="fill"><tr><th>หมายเลขคัน / เลขตัวถัง</th><td></td><th>วันที่วัด</th><td></td></tr>'
            '<tr><th>ผู้วัด</th><td></td><th>เครื่องมือวัดที่ใช้</th><td></td></tr></table>')
    intro = ('<p class="note">จดค่าที่<b>วัดได้</b>จากชิ้นงาน/คันจริงลงในช่อง แล้วส่งใบนี้กลับผู้คำนวณเพื่อกรอกในโปรแกรม — ใบนี้ไม่มีช่องตัดสิน '
             'ช่อง “วัดแล้ว” หมายถึงได้วัดและจดค่าแล้ว · ระยะตามแนวยาววัดจากขอบหน้าพื้นกระบะ ระยะดิ่งวัดจากท้องพื้น ตอนกระบะวางราบ</p>')
    out = ""
    for i, g in enumerate(groups, 1):
        out += f'<h2>{i}. {e(g["who"])}</h2><p class="note">{e(g["note"])}</p>'
        secs = []
        for r in g["rows"]:
            if r["sec"] not in secs:
                secs.append(r["sec"])
        for s_ in secs:
            rr = [r for r in g["rows"] if r["sec"] == s_]
            out += (f'<h3>{e(s_)}</h3><table><tr><th style="width:26px">ที่</th><th>รายการ</th><th class="c2">ค่าในแบบ / โปรแกรมคาด</th><th>หน่วย</th>'
                    '<th>วัดได้</th><th>วัดแล้ว</th></tr>'
                    + "".join(f"<tr><td>{n}</td><td>{e(r['what'])}<br><span class='note'>{e(r['how'])}"
                              + (f" · {e(r['note'])}" if r["note"] else "") + "</span></td>"
                              f"<td>{e(r['now']) if r['now'] else '—'}<br><span class='tag {r['src']}'>{e(SRC[r['src']])}</span></td>"
                              f"<td>{e(r['unit'])}</td><td class='rd'></td><td class='chk'></td></tr>" for n, r in enumerate(rr, 1))
                    + "</table>")
    if not groups:
        out = '<p class="warn2">ไม่มีรายการในกลุ่มนี้</p>'
    sign = '<div class="sign"><div>ผู้วัด</div><div>ผู้ตรวจ</div><div>ผู้คำนวณ (รับค่ากลับ)</div></div>'
    warns = "".join(f'<div class="band stop">{e(w)}</div>' for w in warn)
    return f'''<!DOCTYPE html><html lang="th"><head><meta charset="utf-8">
<title>{e(meta.get("report_no") or "")} — {e(title)} — {e(meta.get("name") or "")}</title>
<style>
body{{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:12.5px;color:#16202a;max-width:190mm;margin:12mm auto;line-height:1.5}}
h1{{font-size:18px;margin:0}} h2{{font-size:14px;margin:16px 0 4px;border-bottom:1.5px solid #1e3a55;padding-bottom:2px}} h3{{font-size:12.5px;margin:10px 0 2px}}
p{{margin:4px 0}} .note{{color:#55606c;font-size:11px}} .k{{font-size:11px;color:#55606c;letter-spacing:.04em}}
table{{border-collapse:collapse;width:100%;margin:4px 0;font-size:11.5px}} th,td{{border:1px solid #c3cad3;padding:4px 6px;text-align:left;vertical-align:top}}
th{{background:#eef1f5;font-weight:600}} .r{{text-align:right}} .chk{{width:46px}} .rd{{width:96px;height:30px}} .c2{{width:150px}}
.fill th{{width:22%}} .fill td{{height:24px}}
.tag{{font-size:10.5px;padding:0 4px;border:1px solid #9aa5b1;border-radius:3px;color:#3b4652}} .tag.missing,.tag.default,.tag.assumed{{border-color:#8a5505;color:#8a5505;font-weight:600}}
.head{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px;gap:12px}}
.band{{font-size:13px;padding:6px 12px;margin:8px 0;border-left:6px solid}} .band.stop{{background:#f9e1df;border-color:#9c1f18;color:#7c1812}}
.warn2{{background:#fbefd9;border-left:5px solid #8a5505;padding:6px 10px}}
.sign{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:20px}} .sign div{{border-top:1px solid #16202a;padding-top:4px;text-align:center;margin-top:34px}}
.foot{{margin-top:16px;border:1px solid #c3cad3;padding:6px 10px;font-size:11px;color:#3b4652}}
h2,h3{{page-break-after:avoid}} tr{{page-break-inside:avoid}}
@media print{{body{{margin:0 auto}} .noprint{{display:none}}}}
</style></head><body>
<p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button></p>
{head}{warns}{fill}{intro}{out}{sign}<div class="foot">{e(NOT_CHECKED)}</div>
</body></html>'''


def html(data: dict, meta: dict, who: str = "") -> str:
    """หน้าเอกสารพร้อมพิมพ์ — เนื้อหาจาก _html() แล้วเติมส่วนพิมพ์ร่วมของทุกใบ (sheet.finish)"""
    from . import sheet
    ident = " · ".join(str(x) for x in ((meta or {}).get("report_no"), (meta or {}).get("name")) if x)
    return sheet.finish(_html(data, meta, who), ident, (meta or {}).get("version"))
