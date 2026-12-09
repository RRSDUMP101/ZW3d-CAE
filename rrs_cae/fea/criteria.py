"""เกณฑ์ตัดสินของโปรแกรม พร้อมที่มา (รุ่น 2.20)

โรงงานยังไม่มีมาตรฐานของตัวเองสำหรับงานที่ลูกค้าไม่ได้ให้เกณฑ์ ตัวเลขที่โปรแกรมใช้ตัดสินจึงต้องบอกความจริงเสมอว่า
"มาจากไหน และใครรับรองแล้วหรือยัง" — ไฟล์นี้ไม่เปลี่ยนตัวเลขใด ๆ ของการคำนวณ ทำหน้าที่ติดป้ายอย่างเดียว

ที่มามีสี่ชั้นเท่านั้น:
  ข้อกำหนดลูกค้า · ค่าอ้างอิงยืมจากมาตรฐานอื่น (ไม่ได้รับรองตามมาตรฐาน) · ผลทดสอบของโรงงาน · ดุลยพินิจวิศวกร รอพิสูจน์
วันนี้ยังไม่มีข้อใดอยู่ในสองชั้นแรก เพราะยังไม่มีเลขที่เอกสารลูกค้าหรือตัวบทมาตรฐานให้อ้าง
"""
from __future__ import annotations

from . import body

CUSTOMER = "ข้อกำหนดลูกค้า"
BORROWED = "ค่าอ้างอิงยืมจากมาตรฐานอื่น (ไม่ได้รับรองตามมาตรฐาน)"
TESTED = "ผลทดสอบของโรงงาน"
JUDGMENT = "ดุลยพินิจวิศวกร รอพิสูจน์"
ORIGINS = (CUSTOMER, BORROWED, TESTED, JUDGMENT)

DRAFT = "ร่าง รอวิศวกรรับรอง"
SET_NAME = "เกณฑ์ตั้งต้นของโปรแกรม"
UNCHECKED = "โปรแกรมไม่ได้ตรวจ: รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะ"
SCOPE = ("ผลนี้เป็นการคำนวณเทียบเกณฑ์ภายในของโรงงาน ไม่ใช่การรับรองตามมาตรฐานหรือการรับรองแบบ "
         "— ต้องให้วิศวกรตรวจและรับรองก่อนสั่งผลิต")


def _g(v) -> str:
    return f"{float(v):,.10g}"


def _same(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return a == b


def rows(spec: dict) -> list:
    """เกณฑ์ทุกข้อที่งานนี้ใช้ตัดสิน: ค่าของงาน · ค่าตั้งต้น · ที่มา · สถานะ · แก้ต่างจากค่าตั้งต้นหรือไม่"""
    s = spec or {}
    kind = s.get("kind") or "dump"
    lim = {**body.LIMITS, **{k: v for k, v in (s.get("limits") or {}).items() if v not in (None, "")}}
    out = []

    def add(key, name, value, default, origin=JUDGMENT, note="", changed=None, checked=True):
        out.append({"key": key, "name": name, "value": value, "default": default, "origin": origin, "note": note,
                    "status": DRAFT, "checked": bool(checked),
                    "changed": bool(default is not None and value != default) if changed is None else bool(changed)})

    def ratio(key, name, word, note=""):
        d = body.LIMITS[key]
        add(f"limits.{key}", name, f"{word}/{_g(lim[key])}", f"{word}/{_g(d)}", note=note,
            changed=not _same(lim[key], d))

    add("limits.sf", "ค่าความปลอดภัยเทียบกำลังคราก", _g(lim["sf"]), _g(body.LIMITS["sf"]),
        note="แนวปฏิบัติทั่วไป ไม่มีเอกสารอ้างอิง", changed=not _same(lim["sf"], body.LIMITS["sf"]))
    ratio("floor_ratio", "แผ่นพื้นยุบระหว่างคานขวาง", "ช่วง")
    ratio("beam_ratio", "คานแอ่นระหว่างจุดรองรับ", "ช่วง",
          "มีค่าใกล้เคียงในแนวปฏิบัติโครงสร้างเหล็กอาคาร แต่ยังไม่ได้เปิดตัวบท และไม่ใช่เกณฑ์ของยานยนต์")
    ratio("cantilever_ratio", "ปลายยื่นตก", "ระยะยื่น", "ครึ่งหนึ่งของเกณฑ์คาน")

    d0 = body.defaults(kind)
    cal = s.get("calib") if isinstance(s.get("calib"), dict) else {}
    df, df0 = s.get("df", d0["df"]), d0["df"]
    if isinstance(cal.get("df"), dict):
        # ตัวคูณที่ได้จากการปรับเทียบกับการวัดจริง = หลักฐาน ไม่ใช่การแก้เกณฑ์
        no = cal["df"].get("no")
        add("df", "ตัวคูณแรงกระแทกขณะวิ่ง", _g(df), _g(df0), origin=TESTED, changed=False,
            note="ปรับเทียบจากการวัดจริง" + (f" เลขที่ {no}" if no else ""))
    else:
        add("df", "ตัวคูณแรงกระแทกขณะวิ่ง", _g(df), _g(df0), note="ไม่ได้มาจากการวัด", changed=not _same(df, df0))
    if kind == "dump":
        dl, dl0 = s.get("df_lift", d0.get("df_lift", 1.2)), d0.get("df_lift", 1.2)
        add("df_lift", "ตัวคูณตอนเริ่มยก", _g(dl), _g(dl0), note="ไม่ได้มาจากการวัด", changed=not _same(dl, dl0))
    if kind == "trailer":
        ru = s.get("rules") or {}
        b0 = ru.get("ball_min") if ru.get("ball_min") not in (None, "") else body.BALL_MIN
        b1 = ru.get("ball_max") if ru.get("ball_max") not in (None, "") else body.BALL_MAX
        add("rules.ball", "แรงกดลูกบอล (ร้อยละของน้ำหนักรวม)", f"{_g(b0)}–{_g(b1)} %",
            f"{_g(body.BALL_MIN)}–{_g(body.BALL_MAX)} %", note="โรงงานกำหนด ยังไม่มีเอกสารที่มา",
            changed=not (_same(b0, body.BALL_MIN) and _same(b1, body.BALL_MAX)))
        job = "ค่าเฉพาะงาน ที่มายังไม่ยืนยัน — เป็นข้อกำหนดลูกค้าได้เมื่อมีเลขที่เอกสาร"
        for key, name, unit in (("tare_max", "น้ำหนักหางเปล่าสูงสุด", "กก."), ("gross_max", "น้ำหนักรวมสูงสุด", "กก.")):
            v = ru.get(key)
            if v in (None, "", 0, 0.0):
                add(f"rules.{key}", name, "ไม่ได้ตรวจ", None, note="ไม่ได้กรอกเกณฑ์ข้อนี้ โปรแกรมจึงไม่ได้ตรวจ",
                    changed=False, checked=False)
            else:
                add(f"rules.{key}", name, f"{_g(v)} {unit}", None, note=job, changed=False)
        add("rules.tail_drop", "ท้ายตกสูงสุด", f'{_g(ru.get("tail_drop", 20.0))} มม.', None, note=job, changed=False)
    return out


def deviations(spec: dict) -> list:
    """เกณฑ์ที่แก้ต่างจากค่าตั้งต้น เป็นข้อความ "ชื่อ: เดิม → ใหม่" (ไม่นับค่าที่มาจากการปรับเทียบกับการวัด)"""
    return [f'{r["name"]}: {r["default"]} → {r["value"]}' for r in rows(spec) if r["changed"]]


def unchecked_rules(spec: dict) -> list:
    """ข้อกำหนดที่เว้นว่าง — โปรแกรมข้ามการตรวจ จึงต้องพิมพ์ว่า "ไม่ได้ตรวจ" ไม่ใช่เงียบ"""
    return [r["name"] for r in rows(spec) if not r["checked"]]


def basis(spec: dict) -> str:
    """บรรทัดเดียวที่ต้องอยู่ข้างคำตัดสินเสมอ: ตัดสินด้วยเกณฑ์อะไร ที่มา และใครรับรองแล้วหรือยัง"""
    n = len(deviations(spec))
    t = f"ตัดสินด้วย: {SET_NAME} ({JUDGMENT} — ยังไม่มีผู้รับรอง)"
    if n:
        t += f" · แก้ต่างจากค่าตั้งต้น {n} ข้อ"
    skip = unchecked_rules(spec)
    if skip:
        t += " · ไม่ได้ตรวจ: " + ", ".join(skip)
    return t
