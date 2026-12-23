"""เอกสารและงานต่อเนื่องของ RRS FEA: ประวัติฉบับ · เทียบแบบ · นำเข้าแบบแก้ไขโดยคงค่าเดิม · ภาพในรายงาน"""
from __future__ import annotations

import copy
import re

from . import service
from .db import repo

ST = {"pass": "ผ่าน", "marginal": "ก้ำกึ่ง", "fail": "ไม่ผ่าน", None: "ยังไม่วิเคราะห์"}
KIND = {"dump": "กระบะดั้มพ์", "flat": "กระบะพื้นเรียบ", "trailer": "หางลาก"}
_AT = {"ring": "รอบขอบพื้น", "sides": "ขอบซ้าย-ขวา", "front": "ขอบหน้า", "rear": "ขอบท้าย", "rails": "ตามคานยาว",
       "floor": "แผ่ทั่วพื้น", "point": "จุดเดียว"}

# ---------------------------------------------------------------- ป้ายภาษาไทยของค่าทั้งแบบ
_GROUP = {"floor": "แผ่นพื้น", "cross": "คานขวาง", "rails": "คานยาว", "spine": "คานกลางใต้พื้น", "edge": "คานขอบพื้น",
          "inner": "คานยาวคู่ใน", "lower": "คานขวางล่าง", "sides": "ฝาข้าง", "front": "หน้าโปร", "tail": "ฝาท้าย",
          "lift": "ชุดยก", "sub": "เฟรมล่าง", "point": "ของหนักชิ้นเดียว", "bulk": "วัสดุเต็มขอบ", "mounts": "จุดยึดแชสซี", "chassis": "แชสซีรถ",
          "tow": "ชุดลากและเพลา", "rules": "ข้อกำหนดน้ำหนัก", "vehicle": "รถที่ติดตั้ง", "limits": "เกณฑ์ตัดสิน", "adv": "วิเคราะห์เชิงลึก"}
_FIELD = {"more": "คานขวางเพิ่มเฉพาะตัว", "between_rails": "อยู่ระหว่างคานยาวเท่านั้น", "type": "แบบชุดยก", "sec": "หน้าตัด", "mat": "วัสดุ", "t": "หนา (มม.)", "h": "สูง (มม.)", "x": "ตำแหน่งจากหน้า (มม.)",
          "spacing": "ระยะห่าง (มม.)", "pitch": "ระยะห่างเท่ากัน (มม.)", "first": "ตัวแรกห่างจากหน้า (มม.)",
          "structural": "เชื่อมติดโครง (รับแรง)", "stacked": "คานขวางวางบนคานยาว", "x0": "เริ่มที่ (มม.)", "x1": "สิ้นสุดที่ (มม.)",
          "front": "คานปิดหัว", "rear": "คานปิดท้าย", "secs": "หน้าตัดรายตัว", "top": "ขอบบน", "post": "เสา",
          "post_pitch": "ระยะเสา (มม.)", "hinge_x": "บานพับท้าย ห่างจากหน้า (มม.)", "cyl_x": "หัวกระบอก ห่างจากหน้า (มม.)",
          "cyl_y": "ตำแหน่งกระบอกตามขวาง (มม.)", "cyl_sec": "คานรับหัวกระบอก", "cyl_angle": "มุมกระบอกตอนเริ่มยก (°)",
          "cyl_cap_kg": "กระบอกรับได้ / แรงยกแนวดิ่งที่ชุดยกรับได้ (กก.)", "rated_kg": "พิกัดน้ำหนักบรรทุกของชุดยก (กก.)", "bore": "ขนาดลูกสูบกระบอก (มม.)", "pressure": "ความดันใช้งาน (บาร์)",
          "cyl_n": "จำนวนกระบอก", "cyl_min": "ความยาวกระบอกหดสุด สลักถึงสลัก (มม.)", "cyl_max": "ความยาวกระบอกยืดสุด สลักถึงสลัก (มม.)", "tilt_stop": "มุมยกที่ตัวหยุดจำกัดไว้ (°)", "cyl_stroke": "ระยะชักของกระบอก (มม.)", "cyl_rod": "Ø ก้านกระบอก (มม.)", "tilt_want": "มุมยกที่ต้องการ (°)", "pump_lpm": "อัตราไหลของปั๊มไฮดรอลิก (ลิตร/นาที)", "mech": "กลไกชุดยก (ตำแหน่งสลัก)", "top_d": "สลักหูยก ต่ำกว่าท้องพื้น (มม.)",
          "hinge_d": "สลักบานพับ ต่ำกว่าท้องพื้น (มม.)", "base_x": "จุดหมุนบนเฟรมล่าง ห่างจากหน้า (มม.)",
          "base_d": "จุดหมุนบนเฟรมล่าง ต่ำกว่าท้องพื้น (มม.)", "knee_x": "สลักหัวเข่า ห่างจากหน้า (มม.)",
          "knee_d": "สลักหัวเข่า ต่ำกว่าท้องพื้น (มม.)", "rod_x": "ปลายก้านกระบอก ห่างจากหน้า (มม.)",
          "rod_d": "ปลายก้านกระบอก ต่ำกว่าท้องพื้น (มม.)", "kg": "น้ำหนัก (กก.)", "a": "รอยกด ยาว (มม.)", "b": "รอยกด กว้าง (มม.)",
          "rho": "ความหนาแน่น (กก./ลบ.ม.)", "k": "สัมประสิทธิ์ดันข้าง", "coupling_x": "หัวลาก (มม. ลบ = หน้าตู้)",
          "axle_x": "ศูนย์ชุดเพลา ห่างจากหน้า (มม.)", "hanger_dx": "หูแหนบห่างศูนย์ ± (มม.)", "equalizer": "มีโตงเตง",
          "drawbar": "คันลาก", "attach_x": "คันลากยึดคานยาวที่ (มม.)", "lap_x": "แขนคันลากเริ่มแนบใต้คานยาวที่ (มม.)", "cross_front": "คานขวางหน้าของโครงคันลาก",
          "center": "คานกลางโครงบน วางทับคานกลางคันลาก", "brace_sec": "ค้ำระหว่างแขนคันลาก", "brace_x": "ตำแหน่งค้ำระหว่างแขนคันลาก (มม.)",
          "brace_secs": "หน้าตัดค้ำรายตัว (จากแบบ)", "clamp_x": "ตำแหน่งแผ่นประกบคันลากกับโครงบน (มม.)", "clamp_spare": "แผ่นประกบในแบบที่ยังไม่นับเป็นจุดยึด (มม.)", "cross": "คานขวางรับคันลาก", "tongue": "มีคานกลางคันลาก",
          "gross_max": "น้ำหนักรวมสูงสุด (กก.)", "tare_max": "น้ำหนักเปล่าสูงสุด (กก.)", "ball_min": "แรงกดลูกบอลต่ำสุด (%)",
          "ball_max": "แรงกดลูกบอลสูงสุด (%)", "tail_drop": "ท้ายตกไม่เกิน (มม.)", "name": "รุ่น", "wheelbase": "ฐานล้อ (มม.)",
          "body_x0": "เพลาหน้า → หน้ากระบะ (มม.)", "kerb_front": "รถเปล่า ลงเพลาหน้า (กก.)",
          "kerb_rear": "รถเปล่า ลงเพลาหลัง (กก.)", "gvm": "GVM (กก.)", "gawr_f": "พิกัดเพลาหน้า (กก.)",
          "gawr_r": "พิกัดเพลาหลัง (กก.)", "crew_kg": "คนขับ+ผู้โดยสาร (กก.)", "kit_kg": "เฟรมล่าง+ไฮดรอลิก (กก.)",
          "sf": "ค่าความปลอดภัย", "floor_ratio": "แผ่นพื้นยุบ ช่วง/", "beam_ratio": "คานแอ่น ช่วง/",
          "cantilever_ratio": "ปลายยื่นตก ระยะยื่น/", "weld": "เชื่อมกับคานใต้พื้น", "inplane": "ขอบแผ่น (ผลวัดจริง)",
          "rear_axle_x": "เพลาหลัง ห่างจากหน้ากระบะ (มม.)"}
# ชื่อช่องที่ซ้ำกันแต่คนละความหมายในแต่ละกลุ่ม (เช่น k ของวัสดุเต็มขอบ กับ k ของจุดยึด)
_PATH = {"mounts.k": "ความแข็งต่อจุด (นิวตัน/มม.)",
         # รุ่น 2.64: เฟรมล่างตอนยก · เทบนพื้นเอียงข้าง
         "lift.sub_sec": "เฟรมล่าง — หน้าตัดคานยาวของเฟรมล่าง", "lift.sub_mat": "เฟรมล่าง — วัสดุคานยาวของเฟรมล่าง",
         "lift.sub_mounts": "เฟรมล่าง — ตำแหน่งจุดยึดกับแชสซี ห่างจากหน้า (มม.)",
         "lift.sub_top_d": "เฟรมล่าง — หลังคานยาวของเฟรมล่าง ต่ำกว่าท้องพื้น (มม.)",
         "lift.side_slope": "พื้นเอียงข้างตอนเท (องศา)", "lift.load_off_y": "ของบรรทุกเยื้องข้างจากแนวกลาง (มม.)",
         "lift.hinge_span": "ระยะห่างบานพับท้ายซ้าย–ขวา (มม.)",
         "adv.trips_day": "ความล้า: เที่ยวบรรทุก–ขนถ่ายต่อวัน", "adv.days_year": "ความล้า: วันทำงานต่อปี", "adv.years": "ความล้า: อายุใช้งานที่ต้องการ (ปี)",
         "adv.fat": "ความล้า: ชั้นรายละเอียดของรอยต่อ (MPa)", "adv.weld_allow": "รอยเชื่อม: ความเค้นเฉือนที่ยอมให้ (MPa)",
         "adv.lug_leg": "ขารอยเชื่อมหูยก (มม.)", "adv.hinge_leg": "ขารอยเชื่อมหูบานพับ (มม.)", "adv.base_leg": "ขารอยเชื่อมหูจุดหมุนบนเฟรมล่าง (มม.)",
         "adv.cross_weld": "ความยาวรอยเชื่อมคานขวางกับคานยาว ต่อจุดต่อ (มม.)", "adv.cross_leg": "ขารอยเชื่อมคานขวางกับคานยาว (มม.)",
         "adv.sub_bolt_n": "จำนวนสลักเกลียวต่อจุดยึดกับแชสซี", "adv.sub_bolt_d": "Ø สลักเกลียวที่จุดยึดกับแชสซี (มม.)",
         "adv.brake_g": "ความหน่วงตอนเบรก (g)", "adv.corner_g": "ความเร่งด้านข้างตอนเข้าโค้ง (g)", "adv.load_cg_h": "ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น (มม.)",
         "adv.fat_weld": "ชั้นรายละเอียดความล้าของคอรอยเชื่อม (MPa)", "adv.lift_s": "เวลายกกระบะจากวางราบถึงมุมยกสุด (วินาที)",
         "adv.flow_start": "มุมยกที่วัสดุเริ่มไหล (องศา)", "adv.flow_end": "มุมยกที่วัสดุไหลหมด (องศา)", "adv.stick_pct": "ของติดค้างไม่ไหลออก (%)",
         # รุ่น 2.57: ชุดยกจากคลัง (lift.kit) และชื่อกระบอก
         "lift.cyl_name": "ชื่อ/รุ่นของกระบอก",
         # รุ่น 2.59: ข้อมูลสำหรับแรงตลอดช่วงยกและเสถียรภาพตอนเท
         "lift.load_cg_h": "ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้นกระบะ (มม.)",
         "vehicle.track": "ระยะกึ่งกลางล้อซ้าย–ขวา (มม.)",
         "vehicle.floor_h": "ความสูงท้องพื้นกระบะจากพื้นดิน (มม.)",
         "vehicle.cg_h": "ความสูงจุดศูนย์ถ่วงของรถเปล่าจากพื้นดิน (มม.)",
         "lift.kit": "ชุดยกจากคลัง",
         "lift.kit.name": "ชุดยกจากคลัง — ชื่อ/รุ่น",
         "lift.kit.low": "ชุดยกจากคลัง — แขนล่าง: จุดหมุนบนเฟรมล่างถึงสลักหัวเข่า (มม.)",
         "lift.kit.ac": "ชุดยกจากคลัง — แผ่นแขนบน: สลักหัวเข่าถึงสลักหูยก (มม.)",
         "lift.kit.ab": "ชุดยกจากคลัง — แผ่นแขนบน: สลักหัวเข่าถึงสลักปลายก้านกระบอก (มม.)",
         "lift.kit.bc": "ชุดยกจากคลัง — แผ่นแขนบน: สลักปลายก้านกระบอกถึงสลักหูยก (มม.)",
         "lift.kit.sa": "ชุดยกจากคลัง — ด้านที่หัวเข่าพับ",
         "lift.kit.sb": "ชุดยกจากคลัง — ด้านของสลักปลายก้านบนแผ่นแขนบน",
         # รุ่น 2.46: ขนาดชิ้นส่วนของชุดยกแบบกรรไกร (lift.parts)
         "lift.parts.pin_d": "ชิ้นส่วนชุดยก — Ø สลักของชุดยก (หูยก หัวเข่า จุดหมุนบนเฟรมล่าง) (มม.)",
         "lift.parts.pin_rod_d": "ชิ้นส่วนชุดยก — Ø สลักปลายก้านกระบอก (มม.)",
         "lift.parts.pin_mat": "ชิ้นส่วนชุดยก — วัสดุสลัก",
         "lift.parts.plate_t": "ชิ้นส่วนชุดยก — ความหนาแผ่นแขนบน ต่อแผ่น (มม.)",
         "lift.parts.plate_n": "ชิ้นส่วนชุดยก — จำนวนแผ่นแขนบน (แผ่น)",
         "lift.parts.plate_e": "ชิ้นส่วนชุดยก — ระยะจากศูนย์รูสลักถึงขอบแผ่นแขนบน (มม.)",
         "lift.parts.arm_sec": "ชิ้นส่วนชุดยก — หน้าตัดแขนล่าง",
         "lift.parts.arm_n": "ชิ้นส่วนชุดยก — จำนวนแขนล่าง (ตัว)",
         "lift.parts.lug_t": "ชิ้นส่วนชุดยก — ความหนาหูยกของกระบะ ต่อแผ่น (มม.)",
         "lift.parts.lug_n": "ชิ้นส่วนชุดยก — จำนวนแผ่นหูยก (แผ่น)",
         "lift.parts.lug_w": "ชิ้นส่วนชุดยก — ความกว้างหูยกตรงรูสลัก (มม.)",
         "lift.parts.mat": "ชิ้นส่วนชุดยก — วัสดุแผ่นแขนบน แขนล่าง และหูยก",
         "lift.parts.cyl_od": "ชิ้นส่วนชุดยก — Ø นอกของเสื้อกระบอก (มม.)",
         "lift.parts.width": "ชิ้นส่วนชุดยก — ความกว้างรวมของชุดยก (นอกสุดถึงนอกสุด) (มม.)",
         "lift.parts.sub_cross_x": "ชิ้นส่วนชุดยก — คานขวางของเฟรมล่างใต้ชุดยก: ระยะจากหน้า (มม.)",
         "lift.parts.sub_cross_sec": "ชิ้นส่วนชุดยก — หน้าตัดคานขวางของเฟรมล่าง",
         # รุ่น 2.60: บานพับท้าย จุดหมุนบนเฟรมล่าง และข้อมูลรอยเชื่อม
         "lift.parts.hinge_pin_d": "ชิ้นส่วนชุดยก — Ø สลักบานพับท้าย (มม.)",
         "lift.parts.hinge_n": "ชิ้นส่วนชุดยก — จำนวนชุดบานพับท้าย (ชุด)",
         "lift.parts.hinge_t": "ชิ้นส่วนชุดยก — ความหนารวมของหูบานพับด้านที่บางกว่า ต่อชุด (มม.)",
         "lift.parts.hinge_w": "ชิ้นส่วนชุดยก — ความกว้างหูบานพับตรงรูสลัก (มม.)",
         "lift.parts.base_t": "ชิ้นส่วนชุดยก — ความหนาหูจุดหมุนบนเฟรมล่าง ต่อแผ่น (มม.)",
         "lift.parts.base_n": "ชิ้นส่วนชุดยก — จำนวนแผ่นหูจุดหมุนบนเฟรมล่าง (แผ่น)",
         "lift.parts.base_sec": "ชิ้นส่วนชุดยก — หน้าตัดคานที่รับจุดหมุนของชุดยกบนเฟรมล่าง",
         "lift.parts.base_span": "ชิ้นส่วนชุดยก — ช่วงคานที่รับจุดหมุน ระหว่างจุดรองรับ (มม.)",
         "lift.parts.weld_allow": "รอยเชื่อม (ข้อมูล) — ความเค้นเฉือนที่ยอมให้ของรอยเชื่อม วิศวกรกำหนด (MPa)",
         "lift.parts.lug_weld": "รอยเชื่อม (ข้อมูล) — ความยาวรวมรอยเชื่อมหูยกกับโครงพื้น (มม.)",
         "lift.parts.hinge_weld": "รอยเชื่อม (ข้อมูล) — ความยาวรวมรอยเชื่อมหูบานพับ ต่อชุด (มม.)",
         "lift.parts.base_weld": "รอยเชื่อม (ข้อมูล) — ความยาวรวมรอยเชื่อมหูจุดหมุนกับเฟรมล่าง (มม.)",
         "lift.parts.sub_cross_d": "ชิ้นส่วนชุดยก — หลังคานขวางของเฟรมล่าง ต่ำกว่าท้องพื้น (มม.)"}
_SPAN = {"full": "เต็มความกว้าง", "in": "ระหว่างคานยาว", "out": "คานยื่นถึงขอบพื้น"}
_WELD = {"continuous": "เชื่อมตลอดแนว", "none": "วางเฉย ๆ ไม่ได้เชื่อม"}
_STAGE = {"new": "งานใหม่ ยังไม่ผลิต", "built": "คันที่ผลิตแล้ว"}
_TOP = {"name": "ชื่อแบบ", "customer": "ลูกค้า", "so_no": "เลขที่งาน / SO", "by": "ผู้คำนวณ", "stage": "สถานะงาน", "kind": "ชนิดงาน",
        "L": "ความยาวพื้น (มม.)", "W": "ความกว้างพื้น (มม.)", "mesh": "ขนาด Mesh (มม.)",
        "payload_kg": "น้ำหนักบรรทุกพิกัด (กก.)", "df": "ตัวคูณแรงกระแทกขณะวิ่ง", "df_lift": "ตัวคูณตอนเริ่มยก",
        "extra_kg": "น้ำหนักส่วนที่ไม่อยู่ในโมเดล (กก.)", "extra_at": "วางน้ำหนักส่วนที่ไม่อยู่ในโมเดลที่",
        "extra_items": "น้ำหนักเพิ่มเฉพาะช่วง", "ribs": "กระดูกพื้นตามยาว", "unsprung_kg": "ล้อ เพลา แหนบ (กก.)", "pallets": "พาเลท / ของหนักตามตำแหน่ง"}
_SKIP = {"cad", "assumed", "materials", "id", "rev", "v", "off"}     # off = รายการส่วนที่ตัดออก (ค่าจริงแสดงเป็น "—" ในหมวดนั้นอยู่แล้ว)
_ORDER = list(_TOP) + list(_GROUP)


def label(path: str) -> str:
    g, _, k = path.partition(".")
    return _TOP.get(g, g) if not k else f"{_GROUP.get(g, g)} · {_PATH.get(path) or _FIELD.get(k) or _FIELD.get(k.rpartition('.')[2], k)}"


def _show(v) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, bool):
        return "ใช่" if v else "ไม่"
    if isinstance(v, (int, float)):
        return f"{float(v):,.10g}"
    if isinstance(v, dict):
        return " ".join(_AT.get(v[k], v[k]) if k == "at" else _SPAN.get(v[k], v[k]) if k == "span" else _show(v[k])
                        for k in ("kg", "at", "sec", "span", "y", "x0", "x1", "x", "a", "b") if k in v) or (
            # รุ่น 2.70: ก้อนค่าอื่น (ตำแหน่งสลัก · ขนาดชิ้นส่วน · ชุดยกจากคลัง) — เดิมพิมพ์เป็นรูปข้อมูลดิบ {'a': 1}
            " · ".join(f"{_FIELD.get(k, k)} {_show(x)}" for k, x in v.items() if x not in (None, "", {}, [])) or "—")
    if isinstance(v, (list, tuple)):
        return " · ".join(_show(x) for x in v) or "—"
    return str(v)


def _flat(spec: dict) -> dict:
    out = {}
    for g, v in (spec or {}).items():
        if g in _SKIP:
            continue
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "weld":                                  # การเชื่อมแผ่นพื้น: ตลอดแนว · ทุก p มม. · ไม่เชื่อม
                    out[f"{g}.{k}"] = (f'เชื่อมเป็นช่วง ทุก {float(x["pitch"]):,.0f} มม.' if isinstance(x, dict) and "pitch" in x
                                       else _WELD.get(x, _show(x)))
                    continue
                out[f"{g}.{k}"] = _show(x)
        else:
            out[g] = (KIND.get(v, v) if g == "kind" else _AT.get(v, v) if g == "extra_at"
                      else _STAGE.get(v, _show(v)) if g == "stage" else _show(v))
    return out


def _norm(spec: dict) -> dict:
    try:
        s = service._fea_body().normalize({k: v for k, v in (spec or {}).items() if k != "materials"})
        s.pop("materials", None)
        return s
    except (ValueError, KeyError, TypeError):
        return spec or {}


def spec_diff(a: dict, b: dict) -> list[dict]:
    """ค่าที่ต่างกันระหว่างสองแบบ — [{path, label, a, b}] เรียงตามลำดับในฟอร์ม"""
    fa, fb = _flat(_norm(a)), _flat(_norm(b))
    rank = lambda p: (_ORDER.index(p.split(".")[0]) if p.split(".")[0] in _ORDER else 99, p)
    return [{"path": p, "label": label(p), "a": fa.get(p, "—"), "b": fb.get(p, "—")}
            for p in sorted(set(fa) | set(fb), key=rank) if fa.get(p, "—") != fb.get(p, "—")]


# ---------------------------------------------------------------- ประวัติฉบับ
def _brief(sm: dict | None) -> dict:
    from .fea.body import pct              # ปัดแบบเดียวกับหน้าผล: ผ่านปัดลง ไม่ผ่านปัดขึ้น
    sm = sm or {}
    w = sm.get("worst") or {}
    return {"min_sf": (sm.get("min_sf") or {}).get("value"), "body_kg": (sm.get("mass") or {}).get("body_kg"),
            "payload_kg": (sm.get("spec") or {}).get("payload_kg"), "pending": len(sm.get("pending") or []),
            "worst": f'{w.get("label", "")} — {w.get("what", "")} {pct(float(w.get("util") or 0))} %' if w else "",
            "old_method": service.fea_old_method(sm) if sm else False, "program_version": sm.get("program_version")}


def revs(con, mid: int | None = None, light: bool = False) -> list[dict]:
    wk = repo.fea_work_revs(con, mid)
    return [{"id": r["model_id"], "rev": r["rev"], "name": r["name"], "status": r["status"], "saved_at": r["saved_at"],
             "images": bool(r["has_images"]), "report_no": service.fea_report_no(r["model_id"], r["rev"]),
             "work": (r["model_id"], r["rev"]) in wk,
             **_brief(r["summary"])} for r in repo.fea_revs(con, mid, light)]


def rev_get(con, mid: int, rev: int | None = None) -> dict:
    row = repo.fea_model_get(con, mid)
    if not row:
        raise ValueError("ไม่พบแบบนี้ในทะเบียน")
    r = repo.fea_rev_get(con, mid, int(rev or row["rev"]))
    if not r:
        raise ValueError(f"ไม่พบฉบับ R{rev} ของแบบนี้")
    r.update(id=mid, kind=row["kind"], latest=row["rev"], report_no=service.fea_report_no(mid, r["rev"]))
    return r


def compare(con, a: dict, b: dict) -> dict:
    """เทียบสองฉบับ (แบบเดียวกันหรือคนละแบบ): ค่าที่ต่างกัน และผลที่ต่างกัน"""
    ra, rb = rev_get(con, int(a["id"]), a.get("rev")), rev_get(con, int(b["id"]), b.get("rev"))
    sa, sb = ra["summary"] or {}, rb["summary"] or {}
    head = lambda r: {"id": r["id"], "rev": r["rev"], "name": r["name"], "report_no": r["report_no"],
                      "saved_at": r["saved_at"], "status": r["status"],
                      "old_method": service.fea_old_method(r["summary"]),
                      "program_version": (r["summary"] or {}).get("program_version") or "ก่อน 2.12"}
    ba, bb = _brief(sa), _brief(sb)
    num = lambda v, d=0: "—" if v is None else f"{float(v):,.{d}f}"
    fails = lambda s: len({(k["case"], k["label"], k["what"]) for k in _judged(s) if k["status"] == "fail"})
    results = [{"label": "ผลรวม", "a": ST.get(ra["status"], "—"), "b": ST.get(rb["status"], "—")},
               {"label": "ค่าความปลอดภัยต่ำสุด", "a": num(ba["min_sf"], 2), "b": num(bb["min_sf"], 2),
                "d": _delta(ba["min_sf"], bb["min_sf"], 2)},
               {"label": "น้ำหนักโครงสร้าง (กก.)", "a": num(ba["body_kg"]), "b": num(bb["body_kg"]),
                "d": _delta(ba["body_kg"], bb["body_kg"], 0)},
               {"label": "น้ำหนักบรรทุกพิกัด (กก.)", "a": num(ba["payload_kg"]), "b": num(bb["payload_kg"]),
                "d": _delta(ba["payload_kg"], bb["payload_kg"], 0)},
               {"label": "รายการที่ไม่ผ่าน", "a": str(fails(sa)), "b": str(fails(sb))},
               {"label": "เรื่องที่ยังตรวจไม่ครบ", "a": str(ba["pending"]), "b": str(bb["pending"])},
               {"label": "รายการที่ใกล้เกณฑ์มากที่สุด", "a": ba["worst"] or "—", "b": bb["worst"] or "—"}]
    # จับคู่ด้วยกุญแจคงที่ (กรณี, ชิ้นส่วน, ชนิดรายการ) — ข้อความรายการมีระยะช่วงที่เปลี่ยนเมื่อแก้แบบ (เช่น เพิ่มคานขวาง)
    from .fea.assist import check_key
    ka = {check_key(k): k for k in _judged(sa)}
    kb = {check_key(k): k for k in _judged(sb)}
    title = {c["key"]: c["title"] for s in (sa, sb) for c in s.get("cases") or []}
    checks = []
    for key in set(ka) | set(kb):
        x, y = ka.get(key), kb.get(key)
        z = y or x
        what = z["what"] if not (x and y) or x["what"] == y["what"] else f'{x["what"]} → {y["what"]}'
        checks.append({"case": title.get(key[0], "ข้อกำหนดน้ำหนัก"), "label": z["label"], "what": what,
                       "a": x and x["util"], "b": y and y["util"], "sa": x and x["status"], "sb": y and y["status"]})
    checks.sort(key=lambda c: -max(c["a"] or 0, c["b"] or 0))
    ha, hb = head(ra), head(rb)
    results.append({"label": "คำนวณด้วยโปรแกรมรุ่น", "a": ha["program_version"], "b": hb["program_version"]})
    vnote = ""
    if ha["old_method"] or hb["old_method"]:
        old = " และ ".join(k for k, h in (("ก", ha), ("ข", hb)) if h["old_method"])
        vnote = (f"ฉบับ {old} คำนวณด้วยโปรแกรมรุ่นก่อน 2.12 (วิธีคิดเดิม) — ผลต่างกันได้แม้ค่าที่กรอกเหมือนกัน "
                 "เพราะวิธีคิดของโปรแกรมเปลี่ยน ไม่ใช่เพราะแบบเปลี่ยน · เปิดฉบับนั้น วิเคราะห์ใหม่ และบันทึก ก่อนใช้อ้างอิง")
    elif ha["program_version"] != hb["program_version"]:
        vnote = (f"ก และ ข คำนวณด้วยโปรแกรมต่างรุ่น ({ha['program_version']} → {hb['program_version']}) "
                 "— ผลที่ต่างกันอาจมาจากโปรแกรม ไม่ใช่จากแบบ")
    return {"a": ha, "b": hb, "spec": spec_diff(ra["spec"], rb["spec"]), "results": results,
            "checks": checks[:30], "more": max(0, len(checks) - 30), "version_note": vnote}


def _judged(sm: dict) -> list:
    rows = [k for c in sm.get("cases") or [] if not c.get("advisory") for k in c.get("checks") or []]
    return [k for k in rows + list(sm.get("rules") or []) if k.get("limit") and k.get("status") != "info"]


def _delta(a, b, d) -> str:
    if a is None or b is None or abs(float(b) - float(a)) < 0.5 * 10 ** -d:
        return ""
    return f"{float(b) - float(a):+,.{d}f}"


# ---------------------------------------------------------------- นำเข้าแบบแก้ไข: คงค่าที่ไม่ได้มาจากไฟล์แบบ
JOB_KEYS = ("name", "customer", "so_no", "by", "stage", "payload_kg", "df", "df_lift", "vehicle", "limits", "rules", "point",
            "bulk", "unsprung_kg")
_POS = re.compile(r"(^|[._])(x|y)$|_x$|_y$|_dx$")


def _gp(s: dict, path: str):
    for k in path.split("."):
        s = s.get(k) if isinstance(s, dict) else None
    return s


def _sp(s: dict, path: str, v) -> None:
    ks = path.split(".")
    for k in ks[:-1]:
        s = s.setdefault(k, {})
    if v is None:
        s.pop(ks[-1], None)
    else:
        s[ks[-1]] = copy.deepcopy(v)


def carry(con, new: dict, base: dict | None = None, base_id: int | None = None) -> dict:
    """แบบที่นำเข้าใหม่เป็นฉบับแก้ไขของแบบเดิม: รูปทรงใช้ตามไฟล์ใหม่ ส่วนน้ำหนักบรรทุก ข้อมูลรถ เกณฑ์ วัสดุ
    และค่าที่เคยยืนยันแล้ว (ที่ไฟล์แบบไม่มีให้อ่าน) ยกมาจากแบบเดิม"""
    ref = None
    if base_id:
        row = repo.fea_model_get(con, int(base_id))
        if not row:
            raise ValueError("ไม่พบแบบเดิมในทะเบียน — เลือกแบบอื่น หรือนำเข้าเป็นแบบใหม่")
        base, ref = row["spec"], {"id": row["id"], "rev": row["rev"], "name": row["name"]}
    if not isinstance(base, dict) or not isinstance(new, dict) or not new:
        raise ValueError("ไม่มีแบบเดิมให้ยกค่ามา")
    if base.get("kind") != new.get("kind"):
        raise ValueError(f'แบบเดิมเป็น{KIND.get(base.get("kind"), "ชนิดอื่น")} แต่ไฟล์ที่นำเข้าถูกจัดเป็น'
                         f'{KIND.get(new.get("kind"), "ชนิดอื่น")} — เลือกชนิดงานให้ตรงกันก่อน หรือนำเข้าเป็นแบบใหม่')
    old, out, review = _norm(base), copy.deepcopy(new), []
    for k in JOB_KEYS:
        if base.get(k) is not None:
            out[k] = copy.deepcopy(base[k])
    for g, v in out.items():                                   # ไฟล์แบบไม่มีวัสดุ: ใช้เกรดที่เลือกไว้เดิม
        if isinstance(v, dict) and isinstance(old.get(g), dict):
            if "mat" in v and old[g].get("mat"):
                v["mat"] = old[g]["mat"]
            if old[g].get("structural") is False and g in ("floor", "sides"):
                v["structural"] = False
    moved = abs(float(old.get("L", 0)) - float(new.get("L", 0))) > 2 or abs(float(old.get("W", 0)) - float(new.get("W", 0))) > 2
    old_open = {p for a in base.get("assumed") or [] for p in a.get("p") or []}
    keep = []
    for a in new.get("assumed") or []:
        paths = list(a.get("p") or [])
        if not paths or any(p in old_open for p in paths) or old.get(paths[0].split(".")[0]) is None:
            keep.append(a)                                     # แบบเดิมก็ยังไม่ได้ยืนยันเรื่องนี้ หรือไม่มีส่วนนี้
        elif moved and any(_POS.search(p) for p in paths):
            keep.append(a)
            review.append("ขนาดพื้นเปลี่ยนจากแบบเดิม ตำแหน่งที่เคยยืนยันจึงไม่ยกมา — " + str(a.get("t", "")))
        else:
            for p in paths:
                _sp(out, p, _gp(old, p))
    out["assumed"] = keep
    if not keep:
        out.pop("assumed")
    if out.get("kind") == "trailer":
        L = float(out["L"])
        pal = base.get("pallets") or []
        if pal and all(0 <= float(p["x"]) - float(p["a"]) / 2 and float(p["x"]) + float(p["a"]) / 2 <= L for p in pal):
            out["pallets"] = copy.deepcopy(pal)
        else:
            half = float(out["payload_kg"]) / 2
            out["pallets"] = [{"kg": half, "x": round(L * f), "a": 1200, "b": 1000} for f in (0.25, 0.75)]
            review.append("ตำแหน่งพาเลทเดิมไม่อยู่ในพื้นใหม่ — วางใหม่ 2 ใบที่ 1/4 และ 3/4 ของความยาว ตรวจในฟอร์ม")
    service._fea_body().normalize({k: v for k, v in out.items() if k != "materials"})      # ค่าที่ยกมาต้องใช้ได้กับรูปทรงใหม่
    if isinstance(out.get("cad"), dict):
        out["cad"]["sig"] = service.cad_sig(out)
    geo = [d for d in spec_diff(base, out) if d["path"] not in ("name",)]
    return {"spec": out, "base": ref, "carried": spec_diff(new, out), "changes": geo, "review": review}


# ---------------------------------------------------------------- ภาพในรายงาน
MAX_IMG = 1_500_000


def images_save(con, mid: int, rev: int, images: list) -> dict:
    """เก็บภาพผลบนจอ (ไม่เกิน 4 ภาพ) ไว้กับฉบับที่บันทึก — รายงานของฉบับนั้นใช้ภาพชุดนี้เสมอ"""
    ok = []
    for im in (images or [])[:4]:
        data = str((im or {}).get("data") or "")
        if not re.match(r"^data:image/(jpeg|png);base64,[A-Za-z0-9+/=]+$", data) or len(data) > MAX_IMG:
            raise ValueError("ภาพที่ส่งมาใช้ไม่ได้ (ต้องเป็น JPEG/PNG ขนาดไม่เกิน 1 MB)")
        ok.append({"title": str(im.get("title") or "")[:120], "data": data})
    if not repo.fea_rev_images(con, int(mid), int(rev), ok):
        raise ValueError("ไม่พบฉบับที่จะเก็บภาพ")
    con.commit()
    return {"ok": True, "n": len(ok)}
