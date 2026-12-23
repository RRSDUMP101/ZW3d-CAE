"""ใบบันทึกทดสอบคันแรก (รุ่น 2.62) — กระดาษหน้างานของฉบับที่บันทึกไว้ ใช้จดค่าที่อ่านได้จากคันจริงเพื่อกรอกกลับในหน้า "ผลวัดจริง"

หลักของใบนี้ (เอกสารทิศทาง ข้อ ง):
- ใช้คำว่า "อ่านได้" และ "ตรวจแล้ว" เท่านั้น ไม่มีช่องตัดสิน — การตัดสินทำในโปรแกรมเมื่อกรอกค่ากลับ
- รุ่นที่ยังไม่เคยชั่ง: ไม่มีช่วงยอมรับของน้ำหนัก เพราะค่าที่โปรแกรมคาดยังรวมค่าประมาณของผู้ใช้ — การชั่งครั้งแรกคือการปรับเทียบครั้งแรก
- จุดวัดระยะยุบให้วิศวกรเลือก และต้องจด "ฐานรอง" กับ "จุดอ้างอิงของเกจ"
- ค่าที่โปรแกรมคาดมาจากผลที่เก็บไว้กับฉบับ + เรขาคณิตของชุดยก ไม่ได้คำนวณโครงสร้างใหม่ · ค่าที่ไม่มีในผลที่เก็บไว้ = เว้นว่างและบอกเหตุ
"""
from __future__ import annotations

from html import escape as e

from . import body

KIND = {"dump": "กระบะดั้มพ์", "flat": "กระบะพื้นเรียบ", "trailer": "หางลาก"}
NOT_CHECKED = ("สิ่งที่โปรแกรมไม่ได้ตรวจ: รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะของแผ่นบาง · "
               "ใบนี้เป็นใบจดค่าที่อ่านได้ ไม่ใช่ใบรับรองความปลอดภัยหรือใบตรวจสภาพรถ")
W_TOL = 0.02          # ช่วงที่คาดของน้ำหนัก เมื่อรุ่นนี้ปรับเทียบกับใบชั่งแล้ว (เท่ากับเกณฑ์ยอมรับของหน้าผลวัดจริง)
TILT_TOL = 2.0        # องศา — เกณฑ์ของโปรแกรมเอง (เท่ากับหน้าผลวัดจริง)
BLANK = '<span class="bl"></span>'


def _n(v, d=0) -> str:
    return "—" if v is None else f"{float(v):,.{d}f}"


def expected(summary: dict) -> dict:
    """ค่าที่โปรแกรมคาดสำหรับใบทดสอบ จากผลที่เก็บไว้กับฉบับ — ไม่คำนวณโครงสร้างใหม่

    คืน {"weighed": ชั่งแล้วหรือยัง, "scale_kg", "ball_kg" (หางลาก หางเปล่า), "axle" (รถ + กระบะเปล่า ไม่มีคน) หรือ None + "axle_why",
         "tilt" {"deg","by"} หรือ None + "tilt_why", "lift" (ค่าที่กรอกในแบบ)}"""
    sp = summary.get("spec") or {}
    kind = summary.get("kind") or sp.get("kind")
    mass = summary.get("mass") or {}
    out = {"kind": kind, "weighed": bool(body.calib_info(sp).get("weigh")), "scale_kg": mass.get("expected_scale_kg") or mass.get("body_kg"),
           "ball_kg": None, "axle": None, "axle_why": "", "tilt": None, "tilt_why": "", "lift": None}
    if kind == "trailer":
        emp = next((c for c in summary.get("cases") or [] if c.get("key") == "empty" and c.get("trailer")), None)
        if emp:
            out["ball_kg"] = float(emp["trailer"]["ball_kg"])
        return out
    v = sp.get("vehicle")
    if body.vehicle_ready(v) and mass.get("body_kg") is not None and mass.get("cg_x") is not None:
        ax = body.axle_loads({**v, "crew_kg": 0}, float(mass["body_kg"]), float(mass["cg_x"]), 0.0, float(sp.get("L") or 0) / 2)
        if ax:
            out["axle"] = {"front": ax["front"], "rear": ax["rear"], "total": ax["total"], "kerb_front": float(v["kerb_front"]),
                           "kerb_rear": float(v["kerb_rear"]), "kit_kg": float(v.get("kit_kg") or 0)}
    if not out["axle"]:
        out["axle_why"] = "ยังไม่ได้กรอกข้อมูลรถในแบบ (ฐานล้อ · ระยะเพลาหน้าถึงหน้ากระบะ · น้ำหนักรถเปล่าลงเพลา)"
    lift = sp.get("lift") if kind == "dump" else None
    if isinstance(lift, dict):
        out["lift"] = {k: lift.get(k) for k in ("pressure", "bore", "cyl_min", "cyl_max", "tilt_stop", "cyl_n")}
        try:
            ht = body.hoist_travel(lift)
        except (KeyError, TypeError, ValueError):
            ht = None
        if ht and ht.get("tilt") is not None:
            out["tilt"] = {"deg": float(ht["tilt"]), "by": ht["by"]}
        else:
            out["tilt_why"] = "ชุดยกยังไม่ได้กรอกตำแหน่งสลักแบบกรรไกรและความยาวกระบอกยืดสุด โปรแกรมจึงยังไม่มีมุมยกสุดให้เทียบ"
    return out


def _html(summary: dict, meta: dict) -> str:
    """meta: report_no, date, so_no, customer, rev, latest, approval"""
    sp = summary.get("spec") or {}
    ex = expected(summary)
    kind = ex["kind"]
    warn = []
    if summary.get("example"):
        warn.append("ค่าในแบบยังเป็นค่าตัวอย่างของโปรแกรม — ช่อง “โปรแกรมคาด” ในใบนี้ยังใช้เทียบกับคันจริงไม่ได้")
    if meta.get("rev") and meta.get("latest") and meta["rev"] != meta["latest"]:
        warn.append(f"ใบนี้พิมพ์จากฉบับ R{meta['rev']} ซึ่งไม่ใช่ฉบับล่าสุด (ล่าสุดคือ R{meta['latest']})")
    if summary.get("status") == "fail":
        warn.append("ฉบับนี้ผลคำนวณยังไม่อยู่ในเกณฑ์ — ตรวจกับวิศวกรก่อนวางน้ำหนักทดสอบบนคันจริง")
    head = (f'<div class="head"><div><div class="k">RRS CAE · ใบบันทึกทดสอบคันแรก</div><h1>ใบบันทึกทดสอบคันแรก</h1>'
            f'<div>{e(summary.get("name") or "")} · {e(KIND.get(kind, str(kind or "")))}</div></div>'
            f'<div class="r">ค่าที่โปรแกรมคาดมาจากเลขรายงาน <b>{e(meta.get("report_no") or "—")}</b><br>บันทึกฉบับเมื่อ {e(meta.get("date") or "—")}'
            + "".join(f"<br>{k} <b>{e(str(meta[m]))}</b>" for m, k in (("customer", "ลูกค้า"), ("so_no", "เลขที่งาน / SO")) if meta.get(m))
            + "</div></div>")
    fill = ('<table class="fill"><tr><th>หมายเลขคัน / เลขตัวถัง</th><td></td><th>วันที่ทดสอบ</th><td></td></tr>'
            '<tr><th>ผู้ทดสอบ</th><td></td><th>สถานที่</th><td></td></tr>'
            '<tr><th>เครื่องชั่ง / เกจ ที่ใช้</th><td></td><th>เลขที่ใบสอบเทียบ</th><td></td></tr></table>')
    intro = ('<p class="note">ใบนี้ใช้จดค่าที่<b>อ่านได้</b>จากคันแรก แล้วกรอกกลับในโปรแกรม (หน้า “ผลวัดจริง” ของแบบนี้) — โปรแกรมจะเทียบกับโมเดลและบอกส่วนต่างให้ '
             'ใบนี้ไม่มีช่องตัดสิน · ช่อง “ตรวจแล้ว” หมายถึงได้อ่านค่าและจดแล้ว</p>')

    def row(name, how, exp, typ):
        return (f"<tr><td>{name}<br><span class='note'>{how}</span></td><td class='r'>{exp}</td><td class='rd'></td>"
                f"<td class='note'>{e(typ)}</td><td class='chk'></td></tr>")

    def kg(v):
        if v is None:
            return "—"
        if ex["weighed"]:
            return f"{_n(v)}<br><span class='note'>ช่วงที่คาด {_n(v * (1 - W_TOL))}–{_n(v * (1 + W_TOL))}</span>"
        return f"{_n(v)}<br><span class='note'>ประมาณ (ยังไม่เคยชั่ง)</span>"

    th = '<tr><th>รายการ</th><th class="r">โปรแกรมคาด</th><th>อ่านได้</th><th>กรอกในโปรแกรมเป็นชนิด</th><th>ตรวจแล้ว</th></tr>'
    w_note = ("รุ่นนี้ปรับเทียบกับใบชั่งแล้ว: ช่วงที่คาดของน้ำหนักคือ ±2 % — ถ้าอ่านได้นอกช่วง ให้แจ้งวิศวกรก่อนส่งมอบ" if ex["weighed"] else
              "รุ่นนี้ยังไม่เคยชั่ง: ค่าที่โปรแกรมคาดยังรวมค่าประมาณของผู้ใช้ (น้ำหนักส่วนที่ไม่อยู่ในโมเดล) จึงไม่มีช่วงยอมรับ "
              "— จดค่าที่อ่านได้อย่างเดียว การชั่งครั้งแรกคือการปรับเทียบน้ำหนักครั้งแรก")
    rows = ""
    if kind == "trailer":
        rows += row("น้ำหนักหางเปล่า ทั้งคัน", "ชั่งบนล้อตัวเอง ไม่มีของบรรทุก (กก.)", kg(ex["scale_kg"]), "ชั่งน้ำหนักรวม")
        rows += row("แรงกดลูกบอล หางเปล่า", "หัวลากวางบนตาชั่งที่ความสูงใช้งาน หางอยู่ในระดับ (กก.)",
                    (f"{_n(ex['ball_kg'])}<br><span class='note'>{'ช่วงที่คาด ±10 กก.' if ex['weighed'] else 'ประมาณ (ยังไม่เคยชั่ง)'}"
                     f"{' · ค่าติดลบ = หัวลากลอยขึ้นตอนหางเปล่า' if ex['ball_kg'] < 0 else ''}</span>"
                     if ex["ball_kg"] is not None else "—"), "ชั่งแรงกดลูกบอล (หัวลาก)")
        rows += row("น้ำหนักลงชุดเพลา หางเปล่า", "ถ้าตาชั่งแยกเพลาได้ (กก.)",
                    kg(ex["scale_kg"] - ex["ball_kg"]) if ex["scale_kg"] is not None and ex["ball_kg"] is not None else "—", "ชั่งน้ำหนักลงชุดเพลา")
    else:
        ax = ex["axle"]
        rows += row("น้ำหนักกระบะเปล่า ก่อนขึ้นรถ", "ชั่งเฉพาะกระบะ (กก.) — ถ้าชั่งไม่ได้ ให้ชั่งรถก่อนและหลังติดตั้งตามแถวถัดไป", kg(ex["scale_kg"]), "ชั่งน้ำหนักรวม")
        kerb = f"ที่กรอกในแบบ: หน้า {_n(ax['kerb_front'])} · หลัง {_n(ax['kerb_rear'])}" if ax else "—"
        rows += row("รถเปล่า ก่อนติดตั้งกระบะ", "เพลาหน้า / เพลาหลัง (กก.) ไม่มีคนบนรถ — ใช้แก้ข้อมูลรถในแบบถ้าต่างจากที่กรอก",
                    f"<span class='note'>{kerb}</span>", "(แก้ในหัวข้อ รถที่ติดตั้ง)")
        why = f"<span class='note'>{e(ex['axle_why'])}</span>"
        info = "<br><span class='note'>ข้อมูล ไม่ตัดสิน</span>"
        rows += row("หลังติดตั้งกระบะ: เพลาหน้า", "รถ + กระบะเปล่า ไม่มีคนบนรถ (กก.)", f"{_n(ax['front'])}{info}" if ax else why, "ชั่งเพลาหน้าของรถ (รถ + กระบะ)")
        rows += row("หลังติดตั้งกระบะ: เพลาหลัง", "รถ + กระบะเปล่า ไม่มีคนบนรถ (กก.)", f"{_n(ax['rear'])}{info}" if ax else why, "ชั่งเพลาหลังของรถ (รถ + กระบะ)")
        rows += row("หลังติดตั้งกระบะ: ทั้งคัน", "รถ + กระบะเปล่า ไม่มีคนบนรถ (กก.)", f"{_n(ax['total'])}{info}" if ax else why, "ชั่งรถทั้งคัน (รถ + กระบะ)")
    sec1 = f'<h2>1. ชั่งน้ำหนัก</h2><p class="warn2">{e(w_note)}</p><table>{th}{rows}</table>'
    sec2 = ""
    if kind == "dump":
        lf = ex["lift"] or {}
        t = ex["tilt"]
        by = {"stroke": "กระบอกสุดระยะชัก", "stop": "ตัวหยุดมุมยกที่กรอกไว้", "linkage": "ชุดแขนถึงขีดก่อน"}
        r2 = row("มุมยกสุดของกระบะ (ยกเปล่าจนสุด)", "มุมของพื้นกระบะเทียบกับตอนวางราบ (องศา) — รถจอดเอียงให้หักมุมตอนวางราบออก",
                 (f"{t['deg']:.1f}°<br><span class='note'>ช่วงที่คาด {t['deg'] - TILT_TOL:.1f}–{t['deg'] + TILT_TOL:.1f}° · หยุดเพราะ{by.get(t['by'], '')}</span>"
                  if t else f"<span class='note'>{e(ex['tilt_why'])}</span>"), "มุมยกสุดของกระบะดั้มพ์")
        r2 += row("แรงดันตอนเริ่มยก กระบะเปล่า", "อ่านเกจตอนหน้ากระบะเริ่มลอยจากเฟรม (บาร์)",
                  "<span class='note'>โปรแกรมเทียบให้เมื่อกรอกกลับ (เลือก “ตอนวัดตั้งอยู่บน: ยกดั้มพ์”)</span>", "แรงดันกระบอกยก (ตอนเริ่มยก)")
        r2 += row("แรงดันตอนเริ่มยก มีน้ำหนักทดสอบ", "จดน้ำหนักและตำแหน่งของที่วางในข้อ 3 ด้วย (บาร์)",
                  "<span class='note'>โปรแกรมเทียบให้เมื่อกรอกกลับ พร้อมน้ำหนักและตำแหน่งของที่วาง</span>", "แรงดันกระบอกยก (ตอนเริ่มยก)")
        r2 += row("แรงดันที่ตั้งวาล์วระบาย", "อ่านจากเกจตอนกระบอกสุดระยะ หรือจากป้ายชุดปั๊ม (บาร์)",
                  f"<span class='note'>ที่กรอกในแบบ: {_n(lf.get('pressure')) if lf.get('pressure') not in (None, '') else '—'} บาร์</span>", "(แก้ในหัวข้อ ชุดยกดั้มพ์)")
        r2 += row("ความยาวกระบอก หดสุด / ยืดสุด", "ระยะศูนย์สลักถึงศูนย์สลัก (มม.)",
                  "<span class='note'>ที่กรอกในแบบ: "
                  + f"{_n(lf.get('cyl_min')) if lf.get('cyl_min') not in (None, '') else '—'} / {_n(lf.get('cyl_max')) if lf.get('cyl_max') not in (None, '') else '—'}</span>",
                  "(แก้ในหัวข้อ ชุดยกดั้มพ์)")
        sec2 = ('<h2>2. ชุดยกดั้มพ์</h2><p class="note">ยกบนพื้นแข็งและได้ระดับ ไม่มีคนอยู่ใต้กระบะ ค้ำกระบะตามวิธีของโรงงานก่อนเข้าไปวัด · '
                'มุมยกสุดของโปรแกรมคิดจากตำแหน่งสลักและความยาวกระบอกที่กรอก ไม่คิดระยะคลอนของสลัก · ช่วง ±2° เป็นเกณฑ์ของโปรแกรมเอง</p>'
                f"<table>{th}{r2}</table>")
    n3 = 3 if kind == "dump" else 2
    box = "&#9744;"
    sec3 = (f'<h2>{n3}. ระยะยุบหนึ่งจุด (ทำเมื่อวางน้ำหนักทดสอบได้)</h2>'
            '<p class="warn2">จุดวัดให้<b>วิศวกรเลือก</b>ก่อนทดสอบ: จุดยุบมากสุดที่โปรแกรมรายงานเป็นของทั้งโมเดล (อาจเป็นปลายคานหรือกลางแผ่นพื้น) '
            'ไม่ใช่จุดที่ตั้งเกจได้เสมอไป · เกจที่ตั้งบนพื้นใต้รถจะอ่านการยุบของช่วงล่างและยางรวมมาด้วย จึงต้องจดฐานรองและจุดอ้างอิงของเกจทุกครั้ง</p>'
            '<table class="fill">'
            f'<tr><th>จุดวัด (วิศวกรเลือก)</th><td>x {BLANK} มม. จากขอบหน้าพื้น &nbsp; y {BLANK} มม. จากกึ่งกลาง (ซ้ายติดลบ) &nbsp; ชิ้นส่วน {BLANK}</td></tr>'
            f'<tr><th>ฐานรองตอนวัด</th><td>{box} บนรถ / บนล้อ จอดบนพื้นเรียบ &nbsp; {box} ตั้งบนขาตั้งแข็งใต้จุดยึด &nbsp; {box} อื่น ๆ {BLANK}</td></tr>'
            f'<tr><th>จุดอ้างอิงของเกจ</th><td>{box} พื้นโรงงาน / โครงวัดที่ไม่ขยับ &nbsp; {box} เส้นตรงระหว่างจุดรองรับ &nbsp; {box} แชสซีที่จุดยึด<br>'
            f'{box} ไม้บรรทัดพาดคานขวางสองตัว' + (f' &nbsp; {box} เส้นหัวลาก–เพลา' if kind == "trailer" else "") + '</td></tr>'
            f'<tr><th>น้ำหนักทดสอบ</th><td>{BLANK} กก. &nbsp; ศูนย์ของที่วาง x {BLANK} y {BLANK} มม. &nbsp; ขนาดฐาน {BLANK} × {BLANK} มม. &nbsp; วิธีรู้น้ำหนัก {BLANK}</td></tr>'
            f'<tr><th>ค่าที่อ่านได้จากเกจ (มม.)</th><td>ก่อนวาง (ตั้งศูนย์) {BLANK} &nbsp; วางครบ {BLANK} &nbsp; หลังเอาของออก {BLANK}</td></tr>'
            '</table><p class="note">ใบนี้ไม่มีค่าที่คาดของระยะยุบ: โปรแกรมคำนวณค่าที่จุดวัดเดียวกันให้เมื่อกรอกกลับ (ชนิด “ระยะยุบ (ไดอัลเกจ)” เลือก “เทียบกับ” ให้ตรงกับจุดอ้างอิงของเกจ)</p>')
    eye = {"dump": ["รอยเชื่อมหูยก บานพับท้าย และจุดหมุนของชุดยกบนเฟรมล่าง", "สลักและตัวล็อกสลักของชุดยกและบานพับ", "จุดยึดเฟรมล่างกับแชสซี"],
           "flat": ["รอยเชื่อมคานยาวกับคานขวาง", "จุดยึดกระบะกับแชสซี (น็อต แผ่นรอง ยูโบลต์)"],
           "trailer": ["รอยเชื่อมคันลากกับโครง และหูแหนบ", "หัวลาก สลักล็อก และโซ่นิรภัย", "น็อตล้อและชุดเพลา"]}.get(kind, [])
    sec4 = (f'<h2>{n3 + 1}. รายการที่โปรแกรมไม่ได้ตรวจ — ตรวจด้วยคนตามมาตรฐานของโรงงาน</h2>'
            '<table><tr><th>รายการ</th><th>ผู้ตรวจ</th><th>ตรวจแล้ว</th></tr>'
            + "".join(f"<tr><td>{e(t_)}</td><td class='rd'></td><td class='chk'></td></tr>" for t_ in eye)
            + '</table><p class="note">รายการนี้ไม่ครบและไม่ใช่เกณฑ์ตรวจรับ — ใช้ร่วมกับใบตรวจของโรงงาน</p>')
    back = ('<p class="note"><b>กรอกค่ากลับในโปรแกรม:</b> เปิดแบบนี้จากทะเบียนแบบ → “บันทึกผลวัดจริง” → “+ เพิ่มผลวัด” → เลือกชนิดการวัดตามคอลัมน์ '
            '“กรอกในโปรแกรมเป็นชนิด” · แนบรูปใบชั่งและหน้าปัดเกจได้ในผลวัด</p>')
    sign = '<div class="sign"><div>ผู้ทดสอบ</div><div>ผู้ตรวจ</div><div>วิศวกร</div></div>'
    warns = "".join(f'<div class="band stop">{e(w)}</div>' for w in warn)
    return f'''<!DOCTYPE html><html lang="th"><head><meta charset="utf-8">
<title>{e(meta.get("report_no") or "")} — ใบบันทึกทดสอบคันแรก — {e(summary.get("name") or "")}</title>
<style>
body{{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:12.5px;color:#16202a;max-width:190mm;margin:12mm auto;line-height:1.5}}
h1{{font-size:18px;margin:0}} h2{{font-size:14px;margin:16px 0 6px;border-bottom:1.5px solid #1e3a55;padding-bottom:2px}}
p{{margin:4px 0}} .note{{color:#55606c;font-size:11.5px}} .k{{font-size:11px;color:#55606c;letter-spacing:.04em}}
table{{border-collapse:collapse;width:100%;margin:5px 0;font-size:11.5px}} th,td{{border:1px solid #c3cad3;padding:4px 6px;text-align:left;vertical-align:top}}
th{{background:#eef1f5;font-weight:600}} .r{{text-align:right}} .chk{{width:54px}} .rd{{width:110px;height:30px}}
.fill th{{width:24%}} .fill td{{height:24px}} .bl{{display:inline-block;min-width:58px;border-bottom:1px solid #16202a;height:14px;vertical-align:bottom}}
.head{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px;gap:12px}}
.band{{font-size:13px;padding:6px 12px;margin:8px 0;border-left:6px solid}} .band.stop{{background:#f9e1df;border-color:#9c1f18;color:#7c1812}}
.warn2{{background:#fbefd9;border-left:5px solid #8a5505;padding:6px 10px}}
.sign{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:20px}} .sign div{{border-top:1px solid #16202a;padding-top:4px;text-align:center;margin-top:34px}}
.foot{{margin-top:16px;border:1px solid #c3cad3;padding:6px 10px;font-size:11px;color:#3b4652}}
h2{{page-break-after:avoid}} table{{page-break-inside:avoid}}
@media print{{body{{margin:0 auto}} .noprint{{display:none}}}}
</style></head><body>
<p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button></p>
{head}{warns}{fill}{intro}{sec1}{sec2}{sec3}{sec4}{back}{sign}<div class="foot">{e(NOT_CHECKED)}</div>
</body></html>'''


def html(summary: dict, meta: dict) -> str:
    """หน้าเอกสารพร้อมพิมพ์ — เนื้อหาจาก _html() แล้วเติมส่วนพิมพ์ร่วมของทุกใบ (sheet.finish)"""
    from . import sheet
    ident = " · ".join(str(x) for x in ((meta or {}).get("report_no"), summary.get("name")) if x)
    return sheet.finish(_html(summary, meta), ident, summary.get("program_version"))
