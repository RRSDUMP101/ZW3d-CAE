"""รายงานคำนวณโครงสร้าง (HTML พิมพ์ได้) — แนบใบวิศวกร และอ้างอิงในสมุดรับประกัน"""
from __future__ import annotations

from html import escape as e

from . import criteria
from .body import EXAMPLE_STAMP, HOIST_PART_LABEL, hoist_parts, is_example, pct, sf_txt as sf_show, weld_label

KIND = {"dump": "กระบะดั้มพ์", "flat": "กระบะพื้นเรียบ", "trailer": "หางลาก"}
ST = {"pass": "ผ่าน", "marginal": "ก้ำกึ่ง", "fail": "ไม่ผ่าน", "info": "ข้อมูล"}
SUPPORT = {"rest": "นั่งบนเฟรมล่าง/จุดยึดกับแชสซี", "lift": "บานพับท้าย + หัวกระบอก",
           "tow": "หัวลาก (ลูกบอล) + ชุดเพลา"}


def _n(v, d=0):
    try:
        return f"{float(v):,.{d}f}"
    except (TypeError, ValueError):
        return "—"


def _tag(st):
    return f'<span class="t {st}">{ST.get(st, st)}</span>'


def _checks(rows):
    out = ['<table><tr><th>ชิ้นส่วน</th><th>รายการตรวจ</th><th class="r">ค่าที่ได้</th>'
           '<th class="r">เกณฑ์</th><th class="r">เทียบเกณฑ์ออกแบบ</th><th>ผล</th><th>ตำแหน่ง</th></tr>']
    for c in rows:
        d = 2 if c["unit"] == "มม." else 1
        lim = f'{_n(c["limit"], d)} {e(c["unit"])}' if c["limit"] else "—"
        if c.get("lower") is not None:
            lim = f'{_n(c["lower"], d)}–{lim}'
        util = f'{pct(c["util"])} %' if c["limit"] and c["status"] != "info" else "—"
        fy = (f'<br><span class="note">= {pct(c["value"] / c["fy"])} % ของจุดคราก</span>'
              if c.get("fy") and c.get("kind") == "stress" else "")
        sub = f'<br><span class="note">{e(c["sub"])}</span>' if c.get("sub") else ""
        if c.get("basis"):                     # ข้อกำหนดน้ำหนัก: ชั่งจริง / ประมาณ (2.12 B2)
            sub += f'<br><span class="note">ที่มาของน้ำหนัก: {e(c.get("basis_note") or c["basis"])}</span>'
        if (c.get("calib") or {}).get("text"):
            sub += f'<br><span class="note">{e(c["calib"]["text"])}</span>'
        out.append(f'<tr><td>{e(c["label"])}</td><td>{e(c["what"])}{sub}</td>'
                   f'<td class="r">{_n(c["value"], d)} {e(c["unit"])}{fy}</td><td class="r">{lim}</td>'
                   f'<td class="r">{util}</td><td>{_tag(c["status"])}</td><td>{e(c["where"])}</td></tr>')
    out.append("</table>")
    return "".join(out)


NEW_METHODS = (2, 12)     # รุ่นที่เริ่มคิดรัศมีมุม จุดยึดยุบได้ และแผ่นพื้นยุบมาก (ข้อความข้อจำกัดชุดใหม่)


def _ver(res: dict) -> tuple:
    """รุ่นโปรแกรมที่คำนวณผลนี้ — ผลที่บันทึกก่อน 2.12 ไม่มีเลขรุ่น = (0,)"""
    try:
        return tuple(int(x) for x in str(res.get("program_version") or "0").split(".")[:2])
    except ValueError:
        return (0,)


def _old_banner(res: dict) -> str:
    if _ver(res) >= NEW_METHODS:
        return ""
    return ('<div class="verdict marginal"><b>ผลนี้คำนวณด้วยโปรแกรมรุ่นก่อน 2.12</b> — วิธีคิดเปลี่ยนไปแล้ว '
            '(ความเค้นมีเครื่องหมาย รัศมีมุมหน้าตัด แผ่นพื้นยุบมาก จุดยึดยุบได้) ค่าในรายงานนี้อาจต่างจากที่คำนวณใหม่มาก '
            'ให้เปิดแบบนี้ กดวิเคราะห์ใหม่ และบันทึกก่อนใช้อ้างอิง</div>')


def _limits(res: dict) -> str:
    """ข้อจำกัดของการวิเคราะห์ — สร้างจากสิ่งที่โมเดลนี้คิดจริง (ไม่ใช่ข้อความตายตัว)"""
    if _ver(res) < NEW_METHODS:               # ผลเก่า: พิมพ์ข้อจำกัดตามวิธีของรุ่นที่คำนวณ
        return ('<p>ผลนี้เป็นการวิเคราะห์สถิตเชิงเส้นของโครงสร้างตามค่าที่กรอก ไม่ได้ตรวจรอยเชื่อม สลัก น็อต ความล้า '
                'การโก่งเดาะของแผ่นบาง และการชน · หน้าตัดคิดแบบมุมฉากไม่มีรัศมีพับ · จุดรองรับคิดเป็นจุดแข็งเกร็ง '
                '(วิธีของโปรแกรมรุ่นก่อน 2.12) · แบบใหม่หรือแบบที่ผลก้ำกึ่งควรยืนยันด้วยการทดสอบบรรทุกจริง</p>')
    kind = res.get("kind") or (res.get("spec") or {}).get("kind")
    asm = {a.get("k"): a.get("t", "") for a in res.get("assumptions") or []}
    if kind == "trailer":
        sup = "จุดรองรับคือหัวลาก (ลูกบอล) และชุดเพลา/หูแหนบตามที่กรอก"
    elif asm.get("mounts"):
        sup = "จุดรองรับ: " + asm["mounts"]
    else:
        sup = "จุดรองรับคิดเป็นจุดแข็ง (ไม่ยุบ)"
    has_nl = any((k.get("nl") or k.get("range")) for c in res.get("cases") or [] for k in c.get("checks") or [])
    out = ["ผลนี้เป็นการวิเคราะห์สถิตของโครงสร้างตามค่าที่กรอก ไม่ได้ตรวจรอยเชื่อม สลัก น็อต ความล้า "
           "การโก่งเดาะของแผ่นบาง และการชน",
           "หน้าตัดท่อและเหล็กพับคิดรัศมีมุม (ถ้าไม่ได้ระบุ r ใช้รัศมีนอก 2 เท่าความหนา ตามมาตรฐานท่อ JIS) "
           "— ท่อในตลาดที่บางกว่าหรือมุมต่างจากนี้ ให้วัดความหนาจริงแล้วกรอกเป็นค่าของที่ผลิตจริง",
           sup + (" (ปรับเทียบได้จากการวัดคานยาวเทียบแชสซีตอนทดสอบบรรทุก)" if kind in ("flat", "dump") else ""),
           "การเชื่อมแผ่นพื้นกับคาน: " + asm.get("weld", "ตลอดแนว"),
           "ความเค้นเฉพาะจุดที่จุดรองรับ และในรัศมี 100 มม. รอบจุดต่อคานบนแผ่นพื้น ไม่นำมาตัดสิน "
           "(ค่านี้ขึ้นกับ Mesh แสดงเป็นรายการข้อมูล ถ้าสงสัยให้วัดด้วย Strain gauge)"]
    if has_nl:
        out.append("แผ่นพื้นที่ยุบมากกว่าราว 0.3 เท่าความหนา คิดแรงดึงในแผ่นช่วยรับจากตารางที่ปรับเทียบกับ CalculiX แบบยุบมาก "
                   "(ช่องแผ่นเดี่ยว) แสดงช่วงค่าที่คาดว่าจะวัดได้จริง (ขอบแผ่นยึดแน่น–เลื่อนเข้าได้ ตัดสินที่ค่าบน) คู่กับค่าเชิงเส้น")
    out.append("แบบใหม่หรือแบบที่ผลก้ำกึ่งควรยืนยันด้วยการทดสอบบรรทุกจริง")
    return "<p>" + " · ".join(e(x) for x in out) + "</p>"


def _num_or(v, d=2):
    return "—" if v is None else _n(v, d)


def _measures(ms: list) -> str:
    """ผลวัดจริงเทียบกับโมเดล (2.12 B4) — ทุกจุด ค่าคลาด ช่วงที่คาด และผลตามเกณฑ์ยอมรับ"""
    out = []
    for m in ms:
        dd = lambda u: 0 if u in ("กก.", "µε", "บาร์") else 2
        head = " · ".join(x for x in (
            f'ผลวัดเลขที่ <b>{e(m.get("no", ""))}</b>', f'วันที่ {e(str(m.get("date") or ""))}',
            f'ของที่ผลิต {e(m["serial_no"])}' if m.get("serial_no") else "",
            f'{e(m.get("type_label") or "")}', f'การรองรับ: {e(m.get("support_label") or "")}',
            f'ของทดสอบ {_n(m.get("load_kg"))} กก.' if m.get("load_kg") else "",
            f'ขั้น {" / ".join(_n(v) for v in m.get("steps") or [])} %' if len(m.get("steps") or []) > 1 else "",
            f'เครื่องมือ {e(m["instrument"])}' if m.get("instrument") else "",
            f'ใบสอบเทียบ {e(m["cal_cert"])}' if m.get("cal_cert") else "",
            f'ผู้วัด {e(m["operator"])}' if m.get("operator") else "") if x)
        rows = []
        for r in m.get("rows") or []:
            d = dd(r.get("unit"))
            rng = f'{_num_or(r.get("lo"), d)}–{_num_or(r.get("hi"), d)}' if r.get("lo") is not None else "—"
            err = (f'{r["err_abs"]:+,.{d}f} {e(r.get("unit", ""))}'
                   if r.get("err_in_unit") and r.get("err_abs") is not None
                   else f'{r["err_pct"]:+.1f} %' if r.get("err_pct") is not None else "—")
            if r.get("err_lin_pct") is not None:      # มีช่วงที่คาด: คลาดคิดจากช่วง · คลาดจากค่าเชิงเส้นเป็นข้อมูล
                err += f'<br><span class="note">เทียบค่าเชิงเส้น {r["err_lin_pct"]:+.0f} %</span>'
            where = " ".join(x for x in (r.get("member_label"), r.get("where"), r.get("face"),
                                         (f'ทิศ {r["dir"]:g}°' if r.get("type") == "strain" and r.get("dir") else "")) if x)
            # ข้อความยาว (ขอบเขตผนังตู้ หน้าตัดไม่สมมาตร ค่าค้าง) พิมพ์เต็มความกว้างตารางในแถวย่อย ไม่บีบในช่อง "วัดอะไร"
            note = " · ".join(x for x in (r.get("note"), (r.get("unload") or {}).get("text")) if x)
            ref = f'<br><span class="note">{e(r["ref_label"])}</span>' if r.get("ref_label") else ""
            res_ = (f'<span class="t {"fail" if r["status"] == "fail" else "info"}" style="white-space:normal">{e(r["verdict"])}</span>' if r.get("verdict")
                    else _tag(r["status"]))
            rows.append(f'<tr><td>{e(r["name"])}</td><td>{e(r["type_label"])}{ref}</td>'
                        f'<td>{e(where)}</td><td class="r">{_num_or(r.get("measured"), d)} {e(r["unit"])}</td>'
                        f'<td class="r">{_num_or(r.get("model"), d)}</td><td class="r">{rng}</td><td class="r">{err}</td>'
                        f'<td>{e(r.get("tol") or "")}</td><td>{res_}</td></tr>'
                        + (f'<tr class="sub"><td></td><td colspan="8"><span class="note">{e(note)}</span></td></tr>' if note else ""))
        out.append(f'<p>{head}</p><table><tr><th>จุด</th><th>วัดอะไร</th><th>ตำแหน่ง</th><th class="r">วัดได้</th>'
                   f'<th class="r">โปรแกรม (เชิงเส้น)</th><th class="r">ช่วงที่คาด</th><th class="r">คลาด (โปรแกรม − วัดได้ จากช่วงที่คาด ถ้ามี)</th><th>เกณฑ์ยอมรับ</th>'
                   f'<th>ผล</th></tr>{"".join(rows)}</table>'
                   f'<p class="note">สรุป: {_tag(m.get("status", "info"))} ผ่านเกณฑ์ {m.get("n", 0) - m.get("n_fail", 0)} จาก {m.get("n", 0)} จุด'
                   + (f' · เทียบขอบเขตผนังตู้ที่ยังไม่ได้ปรับเทียบ {m["n_box"]} จุด (ข้อมูล ไม่นับผ่าน/ไม่ผ่าน)' if m.get("n_box") else "")
                   + '</p>'
                   + _mphotos(m))
    return "".join(out)


def _miss(p: dict) -> str:
    """เหตุที่ไม่มีภาพในรายงาน: ไฟล์ใหญ่เกินจะฝังในรายงาน (ยังอยู่ในโปรแกรม) · ไฟล์หาย · บันทึกเป็นข้อความ"""
    if not p.get("file"):
        return "บันทึกเป็นข้อความ"
    if p.get("why") == "big":
        return "รูปใหญ่เกินกว่าจะพิมพ์ในรายงาน — ดูรูปในโปรแกรม (หน้าผลวัดจริง ปุ่ม \"รูป\")"
    return "ไม่พบไฟล์รูป"


def _mphotos(m: dict) -> str:
    """รูปถ่ายประกอบผลวัด (2.13): ภาพย่อพร้อมคำอธิบาย — ไฟล์หายบอกว่าหาย ไม่ซ่อน"""
    ps = m.get("photos") or []
    if not ps:
        return ""
    no = e(m.get("no", ""))
    figs = "".join(
        f'<figure><img src="{e(p["src"])}" alt=""><figcaption>รูป {no}-{p["i"]}'
        f'{" · " + e(p["caption"]) if p.get("caption") else ""}</figcaption></figure>' if p.get("src") else
        f'<figure class="miss"><div>{_miss(p)}</div><figcaption>รูป {no}-{p["i"]}'
        f'{" · " + e(p["caption"]) if p.get("caption") else ""}</figcaption></figure>' for p in ps)
    return f'<p class="note"><b>รูปถ่ายประกอบผลวัด {no}</b> ({len(ps)} รูป)</p><div class="figs mphotos">{figs}</div>'



def _hoist_stroke_html(k) -> str:
    """ตารางวิเคราะห์ระยะชักของกระบอก (รุ่น 2.48) — ข้อมูล ไม่รวมในผลตัดสิน"""
    if not k:
        return ""
    ref = "จากหดสุด" if k.get("from_min") else "จากตอนวางราบ"
    li = [f'ระยะสลักของกระบอกตอนกระบะวางราบ {k["flat"]:,.0f} มม.'
          + (f' · กระบอกหดสุด {k["min"]:,.0f} มม.' if k.get("min") is not None else "")
          + (f' · ยืดสุด {k["max"]:,.0f} มม. · ระยะชัก {k["stroke"]:,.0f} มม.' if k.get("stroke") is not None else ""),
          f'มุมยกสุด {k["end"]:.1f}° · กระบอกยาว {k["end_len"]:,.0f} มม. · ระยะชักที่ใช้ {k["used"]:,.0f} มม. {ref}'
          + (f' · เหลือ {k["left"]:,.0f} มม.' if k.get("left") is not None else "")]
    if k.get("verdict"):
        li.insert(0, k["verdict"].replace("<b>", "").replace("</b>", ""))
    if k.get("cyl_name") or k.get("kit_name"):          # รุ่น 2.57: ชื่อกระบอก/ชุดยกจากคลังที่ใช้คิด
        li.insert(0, " · ".join(t for t in (f'กระบอก: {k["cyl_name"]}' if k.get("cyl_name") else "",
                                           f'ชุดยกจากคลัง: {k["kit_name"]} (สลักหัวเข่าและสลักปลายก้านกระบอกคิดจากตำแหน่งติดตั้งของคันนี้)'
                                           if k.get("kit_name") else "") if t))
    w = k.get("want")
    if w and w.get("len") is not None:
        li.append(f'มุมยกที่ต้องการ {w["deg"]:g}°: กระบอกต้องยืดถึง {w["len"]:,.0f} มม. (ระยะชัก {w["stroke"]:,.0f} มม. {ref})'
                  + (" — กระบอกนี้ยกถึง" if w.get("ok") else " — กระบอกนี้ยกไม่ถึง" if w.get("ok") is False else ""))
    if k.get("push_kg"):
        li.append(f'แรงดันของกระบอกที่ {k["bar"]:,.0f} บาร์ {k["push_kg"]:,.0f} กก.'
                  + (f' · แรงดึงกลับ {k["pull_kg"]:,.0f} กก.' if k.get("pull_kg") else ""))
    if k.get("vol_l") is not None:
        li.append(f'น้ำมันที่ใช้ยกถึงมุมยกสุด {k["vol_l"]:.1f} ลิตร (ไม่รวมสายและวาล์ว)'
                  + (f' · เวลายกประมาณ {k["up_s"]:.0f} วินาที ที่ปั๊ม {k["pump_lpm"]:g} ลิตร/นาที' if k.get("up_s") is not None else ""))
    if k.get("rod_chk"):
        li.append(f'การโก่งของก้านตอนยืดถึง {k["rod_chk"]["L"]:,.0f} มม. (ประมาณ): {k["rod_chk"]["sf"]:.1f} เท่าของแรงดันกระบอก')
    ft = k.get("fit")                                   # รุ่น 2.58: ทางเลือกให้ได้มุมยกที่ต้องการ (ข้อมูลช่วยตัดสินใจ)
    for i, ln in enumerate((ft or {}).get("lines") or []):
        li.append(f'ตัวช่วยมุมยกที่ต้องการ {ft["want"]:g}° ({i + 1}): {ln["t"]}')
    if ft and any(ln["k"] in ("cyl", "stop", "move", "stoplow") for ln in ft.get("lines") or []):
        li.append("ทางเลือกข้างต้นคิดจากตำแหน่งสลักในภาพด้านข้างเท่านั้น — ยังไม่ได้ตรวจการชน ที่ยึดบนเฟรมล่าง และกำลังของชิ้นส่วนที่ตำแหน่งใหม่")
    rows = "".join(f'<tr><td class="r">{q["deg"]:g}°{" (ยกสุด)" if q.get("end") else ""}</td><td class="r">{q["len"]:,.0f}</td>'
                   f'<td class="r">{q["ext"]:,.0f}</td><td class="r">{q["rate"]:.1f}</td></tr>' for q in k["tab"])
    return ('<div class="note"><b>วิเคราะห์ระยะชักของกระบอก (Stroke)</b> — ข้อมูลจากตำแหน่งสลักที่กรอก ไม่รวมในผลตัดสิน<ul>'
            + "".join(f"<li>{e(x)}</li>" for x in li) + '</ul><table><tr><th class="r">มุมยก</th><th class="r">ความยาวกระบอก สลักถึงสลัก (มม.)</th>'
            f'<th class="r">ระยะชักที่ใช้ {ref} (มม.)</th><th class="r">กระบอกยืด ต่อมุมยก 1° (มม.)</th></tr>{rows}</table></div>')


def _lift_through_html(k) -> str:
    """แรงตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท (รุ่น 2.59) — ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน"""
    if not k:
        return ""
    fo, ax, sd = k.get("force"), k.get("axle"), k.get("side")
    end_txt = {"stroke": "กระบอกสุดระยะชัก", "stop": "ตัวหยุดมุมยก", "linkage": "ชุดแขนถึงขีด",
               "want": "มุมยกที่ต้องการ — ยังไม่รู้มุมยกสุดจริง"}.get(k.get("end_by"), "มุมตัวอย่างของโปรแกรม — ยังไม่รู้มุมยกสุดจริง")
    src = {"given": "ค่าที่กรอก", "sides": "ครึ่งความสูงฝาข้าง — ของเต็มเสมอขอบ", "floor": "ไม่มีฝาข้าง — ถือว่าอยู่ที่ระดับพื้น"}[k["load"]["src"]]
    li = [f'กรณี{k["case"]} · ไล่ถึงมุมยก {k["end"]:.1f}° ({end_txt}) · ของบรรทุก {k["load"]["kg"]:,.0f} กก. '
          f'จุดศูนย์ถ่วงห่างจากหน้ากระบะ {k["load"]["x"]:,.0f} มม. สูงเหนือพื้น {k["load"]["cg_h"]:,.0f} มม. ({src}) · คิดแบบของยังอยู่ครบไม่ไหลออก']
    out = ""
    if fo:
        st, pk, hp = fo["start"], fo["peak"], fo["hinge_peak"]
        bar = lambda q: f' = {q["bar"]:,.0f} บาร์' if q.get("bar") is not None else ""
        li.append(f'แรงกระบอกตอนเริ่มยก {st["thrust"]:,.0f} กก.{bar(st)} · สูงสุดตลอดช่วงยก {pk["thrust"]:,.0f} กก.{bar(pk)} ที่ {pk["deg"]:.0f}°'
                  + (f' · กระบอกดันได้ {fo["cap"]:,.0f} กก. ที่ {fo["pressure"]:g} บาร์' if fo.get("cap") else ""))
        li.append(f'แรงที่บานพับท้ายสูงสุด {hp["hinge"]:,.0f} กก. ที่ {hp["deg"]:.0f}° (แนวนอน {abs(hp["hx"]):,.0f} · แนวดิ่ง {abs(hp["hz"]):,.0f} กก. รวมสองข้าง) '
                  '— กำลังของสลัก/หูบานพับและจุดหมุนบนเฟรมล่างจากแรงนี้ ดูแถวข้อมูลในตารางข้อกำหนด (สูตรมืออย่างง่าย ไม่รวมในผลตัดสิน)')
        rows = "".join(
            f'<tr><td class="r">{q["deg"]:.1f}°{" (ยกสุด)" if q.get("end") else ""}</td><td class="r">{q["thrust"]:,.0f}</td>'
            f'<td class="r">{"" if q.get("bar") is None else format(q["bar"], ",.0f")}</td>'
            f'<td class="r">{"" if q.get("pct") is None else format(q["pct"], ",.0f")}</td>'
            f'<td class="r">{abs(q["arm"]):,.0f} {"อัด" if q["arm"] > 0 else "ดึง"}</td><td class="r">{q["top"]:,.0f}</td><td class="r">{q["hinge"]:,.0f}</td></tr>'
            for q in fo["tab"])
        out += ('<table><tr><th class="r">มุมยก</th><th class="r">แรงกระบอก (กก.)</th><th class="r">ความดัน (บาร์)</th>'
                '<th class="r">% ของแรงดันกระบอก</th><th class="r">แรงในแขนล่าง (กก.)</th><th class="r">แรงที่สลักหูยก (กก.)</th>'
                f'<th class="r">แรงที่บานพับ (กก.)</th></tr>{rows}</table>')
    if ax:
        fm, rm = ax["front_min"], ax["rear_max"]
        if ax.get("liftoff") is not None:
            li.append(f'น้ำหนักลงเพลาหน้า: วางราบ {ax["front0"]:,.0f} กก. → เป็นศูนย์ที่ {ax["liftoff"]:.0f}° (หน้ารถลอย) '
                      f'น้ำหนักทั้งคัน {ax["total"]:,.0f} กก. ลงเพลาหลัง — เลยมุมนี้รถไม่อยู่ในสมดุลแล้ว จึงไม่มีค่าในตาราง')
        else:
            li.append(f'น้ำหนักลงเพลาหน้า: วางราบ {ax["front0"]:,.0f} กก. → ต่ำสุด {fm["front"]:,.0f} กก. ที่ {fm["deg"]:.0f}° '
                      f'· เพลาหลังสูงสุด {rm["rear"]:,.0f} กก. ที่ {rm["deg"]:.0f}° (น้ำหนักรวม {ax["total"]:,.0f} กก.)')
        b = ax.get("back")
        if b and ax.get("liftoff") is None:
            li.append(f'ที่มุมยกสุด หน้ารถจะลอยเมื่อของบรรทุกทั้งหมดไปอยู่หลังตำแหน่ง {b["x"]:,.0f} มม. จากหน้ากระบะ (ท้ายกระบะอยู่ที่ {ax["L"]:,.0f} มม.)'
                      if b["in_bed"] else 'ที่มุมยกสุด ต่อให้ของบรรทุกทั้งหมดไปอยู่ท้ายสุดของกระบะ น้ำหนักลงเพลาหน้ายังไม่เป็นศูนย์ (คิดแบบสถิต)')
        rows = "".join(f'<tr><td class="r">{q["deg"]:.1f}°</td>'
                       + (f'<td class="r">{q["front"]:,.0f}</td><td class="r">{q["front_pct"]:.0f}</td><td class="r">{q["rear"]:,.0f}</td>'
                          if q["front"] > 0 else '<td class="r" colspan="3">หน้ารถลอยแล้ว</td>')
                       + (f'<td class="r">{s_["cg_h"]:,.0f}</td><td class="r">{s_["tip_deg"]:.0f}°</td>' if sd else "") + "</tr>"
                       for q, s_ in zip(ax["tab"], (sd["rows"] if sd else ax["tab"])))
        out += ('<table><tr><th class="r">มุมยก</th><th class="r">ลงเพลาหน้า (กก.)</th><th class="r">% ของน้ำหนักรวม</th><th class="r">ลงเพลาหลัง (กก.)</th>'
                + ('<th class="r">จุดศูนย์ถ่วงรวมสูงจากพื้นดิน (มม.)</th><th class="r">มุมเอียงข้างที่รถเริ่มล้ม (รถแข็ง)</th>' if sd else "")
                + f'</tr>{rows}</table>')
    if sd:
        li.append(f'ความสูงจุดศูนย์ถ่วงรวม {sd["start"]["cg_h"]:,.0f} → {sd["end"]["cg_h"]:,.0f} มม. · มุมเอียงข้างที่รถเริ่มล้มแบบรถแข็ง '
                  f'{sd["start"]["tip_deg"]:.0f}° → {sd["end"]["tip_deg"]:.0f}° (ล้อห่าง {sd["track"]:,.0f} มม. · จุดศูนย์ถ่วงรถเปล่าสูง {sd["kerb_cg_h"]:,.0f} มม. '
                  + ("ค่าที่กรอก" if sd["kerb_cg_src"] == "given" else "ค่าสมมติของโปรแกรม ไม่ใช่ข้อมูลผู้ผลิต") + ') — รถจริงล้มที่มุมน้อยกว่านี้ ใช้เทียบระหว่างแบบเท่านั้น')
    sb, la = k.get("sub"), k.get("lateral")                # รุ่น 2.64: เฟรมล่างตอนยก · พื้นเอียงข้าง/ของเยื้องข้าง
    if sb:
        st, dn, up = sb["stress"], sb["down"], sb["up"]
        li.append(f'เฟรมล่างตอนยก ({sb["sec"]} × {sb["n_rail"]} {sb["mat"]}): แรงดัด + แรงตามแนวสูงสุด {st["value"]:,.0f} MPa = {sb["u"] * 100:,.0f} % '
                  f'ของค่าที่ยอมให้ {sb["allow"]:,.0f} MPa ที่ {st["x"]:,.0f} มม. จากหน้ากระบะ มุมยก {st["deg"]:.0f}° · จุดยึดกับแชสซี '
                  + " / ".join(f'{q["x"]:,.0f} มม.: กด {q["down"]:,.0f}' + (f' ดึงขึ้น {q["up"]:,.0f}' if q["up"] > 0.5 else "") for q in sb["mounts"])
                  + ' กก. (รวมสองข้าง) — คิดแบบเฟรมล่างถ่ายแรงลงแชสซีที่จุดยึดเท่านั้น (ขอบบน) ไม่ได้ตรวจยูโบลท์/แผ่นยึดและแชสซีรถ')
    if la:
        cond = (f'พื้นเอียงข้าง {la["slope"]:g}°' + (" (มุมตัวอย่างของโปรแกรม ไม่ใช่เกณฑ์)" if la.get("slope_src") == "example" else "")
                + (f' · ของเยื้องข้าง {la["off_y"]:,.0f} มม.' if la.get("off_y") else ""))
        hg, lo = la.get("hinge"), la.get("low")
        li.append(cond + (f': บานพับข้างต่ำรับสูงสุด {hg["heavy"]:,.0f} กก. ที่ {hg["deg"]:.0f}° = {hg["ratio"]:.2f} เท่าของตอนแบ่งแรงเท่ากัน '
                          f'(บานพับห่างกัน {la["span"]:,.0f} มม.)' if hg else "")
                  + (f' · บานพับข้างสูงถูกดึงขึ้นตั้งแต่ {la["uplift_deg"]:.0f}°' if la.get("uplift_deg") is not None else "")
                  + (f' · น้ำหนักลงล้อข้างต่ำสูงสุด {lo["low_pct"]:,.0f} % ของทั้งคัน ที่ {lo["deg"]:.0f}° (รถแข็ง)' if lo else "")
                  + ' — คิดแบบชุดยกไม่ช่วยต้านการเอียงข้าง (ขอบบน) ไม่ใช่การรับรองว่าเทบนพื้นเอียงได้')
    li += [f'คำเตือน: {w["t"]}' for w in k.get("warn") or []]
    li += [f'ยังไม่ได้คิด: {n["t"]}' for n in k.get("need") or []]
    return ('<div class="note"><b>แรงตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท</b> — คิดแบบสถิต พื้นราบ ของบรรทุกยังอยู่ครบ '
            'เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน<ul>' + "".join(f"<li>{e(x)}</li>" for x in li) + "</ul>" + out + "</div>")


def _hoist_parts_txt(lf: dict) -> str:
    """ขนาดชิ้นส่วนของชุดยกที่ใช้คำนวณ (2.46) และช่องที่ยังเป็นค่าตั้งต้นของโปรแกรม"""
    try:
        v, dfl = hoist_parts(lf)
    except Exception:
        return ""
    t = (f'· ขนาดที่ใช้: สลัก Ø{_n(v["pin_d"])} (ปลายก้าน Ø{_n(v["pin_rod_d"])}) {v["pin_mat"]} · แผ่นแขนบน {v["plate_n"]} แผ่น หนา {_n(v["plate_t"])} '
         f'ขอบ {_n(v["plate_e"])} · แขนล่าง {v["arm_n"]} ตัว {v["arm_sec"]} · หูยก {v["lug_n"]} แผ่น หนา {_n(v["lug_t"])} กว้าง {_n(v["lug_w"])} · {v["mat"]} '
         f'· เสื้อกระบอก Ø{_n(v["cyl_od"])} · ชุดยกกว้าง {_n(v["width"])} มม. '
         f'· บานพับท้าย {v["hinge_n"]} ชุด สลัก Ø{_n(v["hinge_pin_d"])} หูหนารวม {_n(v["hinge_t"])} กว้าง {_n(v["hinge_w"])} '
         f'· หูจุดหมุนบนเฟรมล่าง {v["base_n"]} แผ่น หนา {_n(v["base_t"])}'
         + (f' · คานรับจุดหมุน {v["base_sec"]}' if v.get("base_sec") else ' · คานรับจุดหมุน: ยังไม่ได้กรอกหน้าตัด (ไม่ได้ตรวจ)')
         + (f' · ความเค้นเฉือนที่ยอมให้ของรอยเชื่อมที่วิศวกรกรอก {_n(v["weld_allow"])} MPa' if v.get("weld_allow") else ''))
    if dfl:
        t += " · ยังเป็นค่าตั้งต้นของโปรแกรม (ไม่ใช่ค่าจริง): " + " / ".join(HOIST_PART_LABEL[k] for k in dfl)
    return t


def _advanced_html(ad: dict | None) -> str:
    """รุ่น 2.67: วิเคราะห์เชิงลึก 6 หัวข้อ — ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน"""
    if not ad or not ad.get("sections"):
        return ""
    h = f'<h2>วิเคราะห์เชิงลึก (ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน)</h2><p class="note">{e(ad.get("note") or "")}</p>'
    for sc in ad["sections"]:
        h += f'<h3>{e(sc["title"])}</h3>' + (f'<p class="note">{e(sc["intro"])}</p>' if sc.get("intro") else "")
        for w in sc.get("warn") or []:
            h += f'<div class="verdict marginal">{e(w)}</div>'
        if sc.get("rows"):
            h += ('<table><tr><th style="width:30%">รายการ</th><th style="width:18%">ผล</th><th>ที่มาและข้อสังเกต</th></tr>'
                  + "".join(f'<tr><td>{e(q["what"])}</td><td><b>{e(q["v"])}</b></td><td>{e(q.get("note") or "")}</td></tr>' for q in sc["rows"]) + "</table>")
        tb = sc.get("table")
        if tb:
            h += ("<table><tr>" + "".join(f"<th>{e(c)}</th>" for c in tb["head"]) + "</tr>"
                  + "".join("<tr>" + "".join(f'<td{" class=r" if str(c)[:1] in "-0123456789—" else ""}>{e(c)}</td>' for c in row) + "</tr>" for row in tb["rows"]) + "</table>")
        if sc.get("need"):
            h += '<p class="note">ยังต้องกรอกเพิ่ม: ' + " · ".join(e(n["t"]) for n in sc["need"]) + "</p>"
        if sc.get("limits"):
            h += f'<p class="note"><b>ข้อจำกัด:</b> {e(sc["limits"])}</p>'
    return h


def _html(res: dict, meta: dict | None = None) -> str:
    """res = ผลจาก body.analyze (ไม่ต้องมี mesh) · meta = {report_no, date, so_no, customer, by, images, rev, latest, history}"""
    meta = meta or {}
    s = res["spec"]
    lim = s["limits"]
    rows = [("ชนิดงาน", KIND.get(res["kind"], res["kind"])),
            ("ขนาดพื้น ยาว × กว้าง", f'{_n(s["L"])} × {_n(s["W"])} มม.'),
            ("แผ่นพื้น", f'หนา {s["floor"]["t"]:g} มม. {s["floor"]["mat"]}'
                         + ("" if s["floor"].get("structural", True) else " (ไม่คิดเป็นโครงสร้าง)")),
            # สมมติฐานการเชื่อมแผ่นพื้นกับคาน พิมพ์ทุกครั้ง (2.12 A13) — ยืนยันจากแบบ/ของจริง
            ("แผ่นพื้นกับคานใต้พื้น", weld_label(s["floor"].get("weld"))),
            ("คานขวาง/กระดูกรองพื้น", f'{s["cross"]["sec"]} {s["cross"].get("mat", "SS400")} '
                                      + (f'ทุก {s["cross"]["pitch"]:g} มม.' if not s["cross"].get("x") else
                                         f'{len(s["cross"]["x"])} ตัว ที่ {" · ".join(_n(v) for v in s["cross"]["x"])} มม. จากหน้า')),
            ("คานยาว", f'{s["rails"]["sec"]} {s["rails"].get("mat", "SS400")} ห่างกัน {s["rails"]["spacing"]:g} มม. '
                       + ("(คานขวางวางบนคานยาว)" if s["rails"].get("stacked", True) else "(ระดับเดียวกับคานขวาง)"))]
    more = s["cross"].get("more") or []
    if s["cross"].get("between_rails") or more:
        span_th = {"full": "เต็มความกว้าง", "in": "ระหว่างคานยาว", "out": "คานยื่นจากคานยาวถึงขอบพื้น ซ้าย-ขวา"}
        rows.append(("คานขวางเฉพาะตัว", ("คานขวางชุดหลักอยู่ระหว่างคานยาวเท่านั้น" if s["cross"].get("between_rails") else "")
                     + (" · " if s["cross"].get("between_rails") and more else "")
                     + " · ".join(f'{q["sec"]} ที่ {_n(q["x"])} มม. ({span_th.get(q.get("span") or "full", q.get("span"))})' for q in more)))
    if s.get("ribs"):
        rows.append(("กระดูกพื้นตามยาว", " · ".join(
            f'{q["sec"]} {"กลางพื้น" if float(q["y"]) < 1 else "คู่ ±" + _n(q["y"]) + " มม."} ช่วง {_n(q["x0"])}–{_n(q["x1"])} มม.'
            for q in s["ribs"])))
    if s.get("edge", {}).get("sec"):
        rows.append(("คานขอบพื้น", f'{s["edge"]["sec"]} {s["edge"].get("mat", "SS400")}'))
    if (s.get("spine") or {}).get("sec"):
        rows.append(("คานกลางใต้พื้น", f'{s["spine"]["sec"]} {s["spine"].get("mat", "SS400")}'))
    if (s.get("inner") or {}).get("sec"):
        rows.append(("คานยาวคู่ในใต้พื้น", f'{s["inner"]["sec"]} {s["inner"].get("mat", "SS400")} ห่างกัน {float(s["inner"]["spacing"]):g} มม.'))
    lw = s.get("lower") or {}
    if lw.get("sec") and lw.get("x"):
        secs = lw.get("secs") if len(lw.get("secs") or []) == len(lw["x"]) else None
        rows.append(("คานขวางล่าง (ระดับคานยาว)", (" · ".join(dict.fromkeys(secs)) if secs else lw["sec"]) + f' {lw.get("mat", "SS400")} '
                     f'{len(lw["x"])} ตัว ที่ {" · ".join(_n(v) for v in lw["x"])} มม. จากหน้า'))
    if s.get("sides") and float(s["sides"].get("h", 0)) > 0:
        sd = s["sides"]
        rows.append(("ฝาข้าง", f'สูง {sd["h"]:g} มม. หนา {sd["t"]:g} มม. '
                               + ("เชื่อมติดพื้น" if sd.get("structural", True) else "เปิดได้ ไม่คิดเป็นโครงสร้าง"
                                  + (f' (คิดเป็นน้ำหนัก {_n(sd["kg"])} กก.)' if sd.get("kg") not in (None, "") else ""))))
    if res["kind"] == "dump" and s.get("lift"):
        lf = s["lift"]
        if lf.get("type") == "scissor":
            rows.append(("ชุดยก", f'แบบกรรไกร/คานงัดใต้พื้น · บานพับท้ายที่ x = {_n(lf["hinge_x"])} มม. · จุดยกที่ x = {_n(lf["cyl_x"])} มม. '
                                  + (f'· พิกัดน้ำหนักบรรทุกของชุดยก {_n(lf.get("rated_kg"))} กก. ' if lf.get("rated_kg") else '')
                                  + (f'· แรงยกแนวดิ่งที่ชุดยกรับได้ {_n(lf.get("cyl_cap_kg"))} กก. (ที่จุดยก) ' if lf.get("cyl_cap_kg") else '')
                                  + ('· ไม่ได้ตรวจกลไกชุดยก กระบอก และสลักบานพับ' if not isinstance(lf.get("mech"), dict) else
                                     f'· กลไก (x จากหน้า / ต่ำกว่าท้องพื้น มม.): จุดหมุนบนเฟรมล่าง {_n(lf["mech"].get("base_x"))}/{_n(lf["mech"].get("base_d"))} '
                                     f'· หัวเข่า {_n(lf["mech"].get("knee_x"))}/{_n(lf["mech"].get("knee_d"))} '
                                     f'· ปลายก้านกระบอก {_n(lf["mech"].get("rod_x"))}/{_n(lf["mech"].get("rod_d"))} '
                                     f'· หูยก {_n(lf["cyl_x"])}/{_n(lf["mech"].get("top_d"))} · บานพับ {_n(lf["hinge_x"])}/{_n(lf["mech"].get("hinge_d"))} '
                                     + (f'· กระบอก Ø{_n(lf.get("bore"))} มม. {int(float(lf.get("cyl_n") or 1))} ตัว ที่ {_n(lf.get("pressure"))} บาร์ '
                                        if lf.get("bore") and lf.get("pressure") else
                                        f'· กระบอก Ø{_n(lf.get("bore"))} มม. {int(float(lf.get("cyl_n") or 1))} ตัว (ยังไม่ได้กรอกความดันใช้งาน) '
                                        if lf.get("bore") else '')
                                     + (f'· ความยาวกระบอกสลักถึงสลัก หดสุด {_n(lf.get("cyl_min")) if lf.get("cyl_min") else "—"} / '
                                        f'ยืดสุด {_n(lf.get("cyl_max")) if lf.get("cyl_max") else "—"} มม. '
                                        if lf.get("cyl_min") or lf.get("cyl_max") else '')
                                     + (f'· ตัวหยุดมุมยกที่ {_n(lf.get("tilt_stop"))}° ' if lf.get("tilt_stop") else '')
                                     + '· คิดแรงกระบอกและแรงในแขนตอนเริ่มยก · กำลังของสลัก แผ่นแขนบน แขนล่าง หูยก ตรวจด้วยสูตรมืออย่างง่าย (ข้อมูล/คำเตือน) '
                                     + _hoist_parts_txt(lf)
                                     + ' · สลัก/หูบานพับและหู/คานรับจุดหมุนบนเฟรมล่าง ตรวจด้วยสูตรมือจากแรงสูงสุดตลอดช่วงยก (ข้อมูลและคำเตือน)'
                                     + ' · ไม่ได้ตรวจรอยเชื่อม (มีเฉพาะข้อมูลแรงต่อความยาวเมื่อกรอกความยาวรอยเชื่อม) และความล้า · คานยาวของเฟรมล่างและแรงที่จุดยึดกับแชสซีตอนยก คิดอย่างง่ายเมื่อกรอกหน้าตัดและจุดยึดของเฟรมล่าง (ไม่ได้ตรวจยูโบลท์/แผ่นยึดและแชสซีรถ)')))
        else:
            rows.append(("ชุดยก", f'บานพับท้ายที่ x = {_n(lf["hinge_x"])} มม. · หัวกระบอกที่ x = {_n(lf["cyl_x"])} มม. '
                                  + (f'· กระบอกรับได้ {_n(lf.get("cyl_cap_kg"))} กก.' if lf.get("cyl_cap_kg") else '')
                                  + (f' · พิกัดน้ำหนักบรรทุกของชุดยก {_n(lf.get("rated_kg"))} กก.' if lf.get("rated_kg") else '')))
        if s.get("sub"):
            rows.append(("เฟรมล่าง", f'กระบะนั่งบนเฟรมล่างช่วง x = {_n(s["sub"]["x0"])}–{_n(s["sub"]["x1"])} มม. ตอนวิ่ง (ไม่ได้ตรวจกำลังของเฟรมล่าง)'))
    if res["kind"] == "trailer" and s.get("tow"):
        tw = s["tow"]
        dx = float(tw.get("hanger_dx") or 0)
        hang = ("จุดรับแหนบที่ศูนย์เพลา" if dx <= 0 else
                f'หูแหนบ 3 จุด (หูหน้า · โตงเตง · หูหลัง) ห่างศูนย์ ±{_n(dx)} มม. แรงเข้าคานยาว 1 : 2 : 1' if tw.get("equalizer") else
                f'หูแหนบหน้า-หลัง ห่างศูนย์ ±{_n(dx)} มม.')
        rows.append(("ชุดลาก", f'หัวลากอยู่หน้าตู้ {_n(-float(tw["coupling_x"]))} มม. · ศูนย์ชุดเพลาที่ x = '
                               f'{_n(tw["axle_x"])} มม. · {hang} · คันลาก {tw["drawbar"]}'))
    rows += [("น้ำหนักบรรทุกพิกัด", f'{_n(s["payload_kg"])} กก.'),
             ("น้ำหนักโครงสร้างในโมเดล", f'{_n(res["mass"]["body_kg"])} กก.'),
             ("ตัวคูณแรงกระแทกขณะวิ่ง", f'{s["df"]:g}')]
    stage = {"new": "งานใหม่ ยังไม่ผลิต", "built": "คันที่ผลิตแล้ว"}.get(s.get("stage"))
    rows.append(("สถานะงาน", stage or "ยังไม่ได้ระบุ (ผลิตแล้วหรือยัง)"))
    spec_tbl = "".join(f"<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>" for k, v in rows)
    # ที่มาของเกณฑ์ และสิ่งที่ไม่ได้ตรวจ ต้องอยู่ติดกับคำตัดสินเสมอ (2.20) — "ผ่าน" คือผ่านการคำนวณเทียบเกณฑ์ภายใน ไม่ใช่พร้อมผลิต
    basis = (f'<div class="basis">{e(criteria.basis(s))}<br>{e(criteria.UNCHECKED)}<br>{e(criteria.SCOPE)}</div>')
    crit_tbl = ('<table><tr><th>เกณฑ์ที่ใช้ตัดสิน</th><th class="r">ค่าของงานนี้</th><th class="r">ค่าตั้งต้น</th><th>ที่มา</th><th>สถานะ</th></tr>'
                + "".join(f'<tr><td>{e(c["name"])}</td><td class="r">{"<b>" if c["changed"] else ""}{e(c["value"])}{"</b>" if c["changed"] else ""}</td>'
                          f'<td class="r">{e(c["default"] or "—")}</td>'
                          f'<td>{e(c["origin"])}{(" · " + e(c["note"])) if c["note"] else ""}</td><td>{e(c["status"])}</td></tr>'
                          for c in criteria.rows(s))
                + '</table><p class="note">ที่มาของเกณฑ์มีสี่ชั้น: ' + " · ".join(e(o) for o in criteria.ORIGINS)
                + " — ค่าตัวหนา = แก้ต่างจากค่าตั้งต้น</p>")
    notes = ""
    example = bool(res.get("example")) or is_example(s)
    if example:
        notes += (f'<div class="verdict fail"><b>{e(EXAMPLE_STAMP)}</b><br>ค่าบางเรื่องในแบบนี้ยังเป็นค่าตัวอย่างของโปรแกรม '
                  'ไม่ได้มาจากแบบที่จะผลิต ผลข้างล่างจึงใช้อ้างอิงการผลิตหรือรับประกันไม่ได้ — แก้ค่าตามแบบจริงแล้ววิเคราะห์ใหม่</div>')
    if res.get("mesh_note"):
        notes += f'<div class="verdict marginal">{e(res["mesh_note"])}</div>'
    for w in (res.get("hoist_warn") or []) + (res.get("hoist_check") or []):
        notes += f'<div class="verdict marginal">ชุดยก: {e(w.get("t") or "")}</div>'
    notes += _hoist_stroke_html(res.get("hoist_stroke"))
    notes += _lift_through_html(res.get("lift_through"))
    if res.get("yield"):                                       # รุ่น 2.66: มีชิ้นที่ผลคำนวณถึงจุดคราก
        notes += f'<div class="verdict fail">{e(res["yield"]["text"])} — {e(res["yield"]["note"])}</div>'
    for w in (res.get("buckle") or {}).get("warn") or []:      # รุ่น 2.64: ผนังบางโก่งเฉพาะที่ (ข้อมูลและคำเตือน)
        notes += f'<div class="verdict marginal">ผนังบางโก่งเฉพาะที่: {e(w)} (ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน)</div>'
    if res.get("mesh_clamp_note"):
        notes += f'<div class="verdict marginal">{e(res["mesh_clamp_note"])}</div>'
    if res.get("floor_mesh_note"):
        notes += f'<div class="verdict marginal">{e(res["floor_mesh_note"])}</div>'
    if res.get("weld_mesh_note"):
        notes += f'<div class="verdict marginal">{e(res["weld_mesh_note"])}</div>'
    if res.get("chassis_note"):
        notes += f'<div class="verdict marginal"><b>{e(res["chassis_note"])}</b></div>'
    if res.get("box_note"):
        notes += (f'<div class="verdict {"pass" if (res.get("box") or {}).get("calibrated") else "marginal"}">'
                  f'<b>{e(res["box_note"])}</b></div>')
    if res.get("assumptions"):
        notes += ('<div class="note"><b>สมมติฐานในการคำนวณ</b> (ปรับให้ตรงของจริงได้เมื่อวัดหรือตรวจแบบแล้ว)<ul style="margin:4px 0 0 18px;padding:0">'
                  + "".join(f"<li>{e(a['t'])}</li>" for a in res["assumptions"]) + "</ul></div>")
    if res.get("offstock"):
        notes += (f'<div class="verdict marginal"><b>คำนวณด้วยเหล็ก {e(", ".join(res["offstock"]))} ซึ่งไม่มีในสต็อก</b><br>'
                  f'ผลนี้ใช้ไม่ได้ถ้าผลิตด้วยเหล็กเกรดอื่น</div>')
    if res.get("pending"):
        notes += ('<div class="verdict marginal"><b>ยังตรวจไม่ครบ — ผลนี้ยังไม่ใช่คำตอบสุดท้าย</b><ul style="margin:4px 0 0 18px;padding:0">'
                  + "".join(f"<li>{e(p['text'])}</li>" for p in res["pending"]) + "</ul></div>")

    mats = "".join(f'<tr><td>{e(n)}</td><td class="r">{_n(v["E"])}</td><td class="r">{v["nu"]:g}</td>'
                   f'<td class="r">{_n(v["density"])}</td><td class="r">{_n(v["fy"])}</td>'
                   f'<td class="r">{_n(v["fy"] / lim["sf"], 1)}</td></tr>'
                   for n, v in (res.get("materials") or {}).items())
    mass = "".join(f'<tr><td>{e(g["label"])}</td><td class="r">{_n(g["kg"], 1)}</td></tr>'
                   for g in res["mass"]["groups"])
    ms = res["mass"]
    mass_tail = ""                     # 2.12: แยกเหล็กที่คิดกำลัง · ส่วนที่ไม่อยู่ในโมเดล (วางที่ไหน) · ล้อเพลา · น้ำหนักที่ควรชั่งได้
    if ms.get("steel_kg") is not None:
        where = " · ".join(f'{_n(x["kg"])} กก. '
                           + (x.get("at_label") or "" if "ส่วนที่ไม่อยู่ในโมเดล" in str(x.get("label")) else str(x.get("label")))
                           + (f' x {_n(x["x0"])}–{_n(x["x1"])} มม.' if x.get("x0") is not None else "")
                           + (f' ศูนย์ถ่วง x={_n(x["cx"])} มม. (จากใบชั่ง)' if x.get("cx") is not None else "")
                           for x in ms.get("extra") or [])
        mass_tail += (f'<tr><td>— เหล็กที่คิดกำลัง</td><td class="r">{_n(ms["steel_kg"], 1)}</td></tr>'
                      f'<tr><td>— ส่วนที่ไม่อยู่ในโมเดล ({e(where or "ไม่มี")})</td><td class="r">{_n(ms["lump_kg"], 1)}</td></tr>')
    if ms.get("unsprung_kg"):
        mass_tail += (f'<tr><td>ล้อ เพลา แหนบ (ไม่ลงบนโครง)</td><td class="r">{_n(ms["unsprung_kg"], 1)}</td></tr>'
                      f'<tr><th>น้ำหนักเปล่าที่ควรชั่งได้</th><th class="r">{_n(ms["expected_scale_kg"], 1)}</th></tr>')

    wg = ms.get("weigh")
    if wg and wg.get("total") is not None:
        dk = float(wg.get("steel_delta") or 0)
        mass_tail += (f'<tr><td>ชั่งจริง{(" " + e(str(wg["date"]))) if wg.get("date") else ""}'
                      f'{(" ผลวัด " + e(str(wg["no"]))) if wg.get("no") else ""}'
                      + (f' + เหล็กที่เปลี่ยนหลังชั่ง {dk:+,.1f} กก.' if abs(dk) >= 0.5 else "")
                      + f'</td><td class="r">{_n(float(wg["total"]) + (dk if abs(dk) >= 0.5 else 0), 1)}</td></tr>')
    cases = []
    for i, c in enumerate(res["cases"], 1):
        reac = " · ".join(f'{e(r["label"])} {_n(r["kg"])} กก.' for r in c["reactions"])
        extra = ""
        if c.get("trailer"):
            t = c["trailer"]
            extra = (f'<p>น้ำหนักรวม {_n(t["gross_kg"])} กก. · แรงกดลูกบอล {_n(t["ball_kg"])} กก. '
                     f'({t["ball_pct"]:.1f} %) · ลงชุดเพลา {_n(t["axle_kg"])} กก.</p>')
        if c.get("point"):
            p = c["point"]
            gov = {"defl": "พื้นยุบ", "stress": "ความเค้นของแผ่นพื้น"}.get(p.get("governs"), "")
            extra += (f'<p>ของชิ้นเดียวบนพื้นที่ {_n(p["a"])} × {_n(p["b"])} มม. กลางช่องคาน: '
                      f'พื้นรับได้ไม่เกิน <b>{_n(p["allow_static_kg"])} กก.</b> (จอดนิ่ง) '
                      f'หรือ {_n(p["allow_kg"])} กก. เมื่อคิดแรงกระแทกขณะวิ่ง'
                      + (f' · ตัวจำกัดคือ{gov} (รวมน้ำหนักพื้นและโครงเองแล้ว)' if gov else "") + '</p>'
                      + ('<p class="note"><b>พื้นยุบหรือเค้นเกินเกณฑ์แม้ยังไม่มีของ</b> — ตัวเลขข้างบนคิดเฉพาะส่วนที่ของชิ้นนี้เพิ่มขึ้น '
                         'ต้องแก้พื้นก่อน</p>' if p.get("dead_over") else ""))
        at = c.get("max_dz_at")
        at_txt = f' ที่ x={_n(at[0])} y={_n(at[1])} มม.' if at else ""
        edge = {"held": "ขอบแผ่นยึดแน่น", "free": "ขอบแผ่นเลื่อนได้"}.get(c.get("max_dz_mode") or "")

        def _dz(rg, v):
            if not rg:
                return f'{_n(v, 2)} มม.'
            if edge:                            # ปรับเทียบขอบแผ่นแล้ว: ค่าของขอบที่ปรับเทียบ
                return f'{_n(v, 2)} มม. ({edge} ปรับเทียบแล้ว · ช่วงทั้งสองแบบ {_n(min(rg), 2)}–{_n(max(rg), 2)} มม.)'
            return f'{_n(min(rg), 2)}–{_n(max(rg), 2)} มม. (ขอบแผ่นยึดแน่น–เลื่อนได้)'
        rg = c.get("max_dz_range")
        if rg:                                  # แผ่นพื้นยุบมาก: ช่วงที่คาดว่าจะวัดได้จริง ณ จุดเดียวกัน
            at_txt += f' คาด {_dz(rg, c["max_dz"])}'
        if c.get("max_dz_live") is not None and at:
            at_txt += (f' · <b>ไดอัลเกจที่จุดนี้ (ตั้งศูนย์ตอนตัวรถเปล่า แล้ววางของ — เฉพาะส่วนที่ของทำให้ยุบเพิ่ม) '
                       f'ควรอ่านได้ {_dz(c.get("max_dz_live_range"), c["max_dz_live"])}</b>')
        cases.append(
            f'<h3>4.{i} {e(c["title"])} {_tag(c["status"])}</h3>'
            f'<p class="note">{e(c["note"])} · จุดรองรับ: {e(SUPPORT.get(c["support"], c["support"]))} · '
            f'น้ำหนักรวมบนโครง {_n(c["total_kg"])} กก. · ระยะยุบสูงสุดที่น้ำหนักใช้งาน รวมน้ำหนักตัวรถเอง (เทียบพื้นที่ไม่ขยับ) '
            f'{_n(c["max_dz"], 2)} มม.{at_txt}</p>'
            f'<p class="note">แรงที่จุดรองรับ (ไม่คูณตัวคูณ): {reac}</p>{extra}{_checks(c["checks"])}')

    rules = f'<h2>5. ข้อกำหนดน้ำหนัก</h2>{_checks(res["rules"])}' if res["rules"] else ""
    bal = res.get("balance")
    if bal:                                     # หางลาก (2.15): สมดุลน้ำหนักและแรงกดลูกบอล พร้อมวิธีแก้เป็นภาษาคน
        rows = "".join(
            f'<tr><td>{e(c["name"])}</td><td class="r">{_n(c["gross_kg"])}</td><td class="r">{_n(c["cg_x"])}</td>'
            f'<td class="r"><b>{_n(c["ball_kg"])} ({c["ball_pct"]:.1f} %)</b></td>'
            f'<td class="r">{_n(c["ball_need_kg"][0])}–{_n(c["ball_need_kg"][1])}</td><td class="r">{_n(c["axle_kg"])}</td>'
            f'<td>{"อยู่ในเกณฑ์" if c["state"] == "ok" else "หัวลากถูกยก" if c["ball_kg"] < 0 else "น้อยไป" if c["state"] == "low" else "มากไป"}</td></tr>'
            for c in bal["cases"])
        fixes = "".join(f'<li><b>{e(q["title"])}</b><ul>' + "".join(f"<li>{e(ln)}</li>" for ln in q["lines"]
                                                                       if "ปุ่มด้านล่าง" not in ln) + "</ul></li>"
                        for q in bal["fixes"])
        rules += (f'<h3>น้ำหนักและแรงกดลูกบอล</h3><p><b>{e(bal["title"])}</b> — {e(bal["text"])}</p>'
                  f'<table><tr><th>กรณี</th><th class="r">น้ำหนักรวม (กก.)</th><th class="r">จุดศูนย์ถ่วงจากขอบหน้าพื้น (มม.)</th>'
                  f'<th class="r">แรงกดลูกบอล (กก.)</th><th class="r">ต้องได้ (กก.)</th><th class="r">ลงชุดเพลา (กก.)</th><th>ผล</th></tr>{rows}</table>'
                  f'<p class="note">ศูนย์ชุดเพลาอยู่ที่ {_n(bal["axle_x"])} มม. จากขอบหน้าพื้น · ลูกบอลหัวลากที่ {_n(bal["xc"])} มม. · '
                  f'เกณฑ์ {bal["pmin"]:g}–{bal["pmax"]:g} % ของน้ำหนักรวม</p>'
                  + (f"<ol>{fixes}</ol>" if fixes else ""))
    sec_n = 6 if res["rules"] else 5
    meas = [m for m in meta.get("measures") or [] if m.get("rows")]
    measured = ""
    stamp = ""
    if meas:
        measured = (f'<h2>{sec_n}. ผลวัดจริงเทียบกับโมเดล</h2><p class="note">ค่าโปรแกรมคิดจากกรณี "ทดสอบจริง": ไม่คูณตัวคูณ '
                    'จุดรองรับและของที่วางตามที่ทดสอบ · เกจตั้งศูนย์ก่อนวางของ จึงเทียบเฉพาะส่วนที่เพิ่มจากของที่วาง · '
                    'เกณฑ์ยอมรับ: ระยะยุบ ±15 % · ความเครียด ±15 % (แผ่นพื้น ±20 %) · น้ำหนัก ±2 % · แรงกดลูกบอล ±10 กก. · '
                    'มุมยกสุดของดั้มพ์ ±2° (เกณฑ์ของโปรแกรมเอง) · น้ำหนักลงเพลาของรถที่ติดตั้งกระบะ = ข้อมูล ไม่ตัดสิน</p>'
                    + _measures(meas))
        sec_n += 1
        _stc = "fail" if any(m.get("status") == "fail" for m in meas) else "" if any(m.get("status") == "pass" for m in meas) else "info"
        stamp = (f'<div class="stamp {_stc}" data-stamp="{_stc or "pass"}">' + ("ผลวัดจริงมีจุดที่ไม่ผ่านเกณฑ์ยอมรับ — " if _stc == "fail" else "")
                 + 'ตรวจเทียบกับการวัดจริง ' + " · ".join(
            f'เลขที่ {e(m.get("no", ""))} วันที่ {e(str(m.get("date") or ""))} ({ST.get(m.get("status"), "")})' for m in meas) + '</div>')
    cal = [c for c in res.get("calib") or []]
    if cal or res.get("asbuilt"):
        notes += ('<div class="note"><b>การปรับเทียบกับของจริง</b><ul style="margin:4px 0 0 18px;padding:0">'
                  + "".join(f'<li>{e(c["label"])}: {e(c["text"])}</li>' for c in cal)
                  + "".join(f'<li>ความหนาวัดจริง: {e(a["t"])}</li>' for a in res.get("asbuilt") or [])
                  + "</ul></div>")
    sf = res.get("min_sf")
    sf_txt = (f'ค่าความปลอดภัยต่ำสุดเทียบกำลังคราก <b>{sf_show(sf["value"])}</b> ที่{e(sf["label"])} '
              f'ในกรณี "{e(sf["title"])}" (เกณฑ์ ≥ {sf["required"]:g})') if sf else ""
    w = res.get("worst")
    worst = (f'รายการที่ใกล้เกณฑ์มากที่สุด: {e(w["label"])} — {e(w["what"])} {pct(w["util"])} % ของเกณฑ์ออกแบบ'
             if w else "")
    mdl = res["model"]
    answers = ""
    if res.get("answers"):
        answers = "<h2>สรุปสำหรับผู้ใช้งาน</h2><table>" + "".join(
            f'<tr><th style="width:38%">{e(a["q"])}</th><td>{_tag(a["status"]) if a["status"] != "info" else ""} '
            f'{e(a["a"])}<br><span class="note">{e(a["detail"])}</span></td></tr>' for a in res["answers"]) + "</table>"
    imgs = [im for im in meta.get("images") or [] if str(im.get("data", "")).startswith("data:image/")]
    figures = ""
    if imgs:
        figures = ('<h2>ภาพโครงสร้างและผลวิเคราะห์</h2><div class="figs">' + "".join(
            f'<figure><img src="{e(im["data"])}" alt=""><figcaption>{e(im.get("title", ""))}</figcaption></figure>'
            for im in imgs) + '</div><p class="note">สีบนภาพ = สัดส่วนกำลังที่ใช้เทียบเกณฑ์ (ค่าสูงสุดจากทุกกรณีโหลด): '
            'เขียว = เหลือเผื่อมาก · เหลือง = ใกล้เกณฑ์ · แดง = เกินเกณฑ์ · รูปทรงเป็นโมเดลคำนวณ ไม่ใช่แบบผลิต</p>')
    hist = meta.get("history") or []
    history = ""
    if len(hist) > 1:
        history = ('<h2>ประวัติการแก้ไขของแบบนี้</h2><table style="width:80%"><tr><th>เลขรายงาน</th><th>วันที่บันทึก</th>'
                   '<th>ผล</th><th class="r">ค่าความปลอดภัยต่ำสุด</th><th class="r">โครง (กก.)</th></tr>' + "".join(
                       f'<tr><td>{e(h["report_no"])}{" (ฉบับนี้)" if h["rev"] == meta.get("rev") else ""}</td>'
                       f'<td>{e(str(h["saved_at"])[:16])}</td><td>{_tag(h["status"]) if h["status"] else "—"}</td>'
                       f'<td class="r">{sf_show(h["min_sf"])}</td><td class="r">{_n(h["body_kg"])}</td></tr>' for h in hist)
                   + "</table>")
    stale = ""
    if meta.get("rev") and meta.get("latest") and meta["rev"] != meta["latest"]:
        stale = (f'<div class="verdict marginal"><b>รายงานนี้เป็นฉบับเก่า (R{meta["rev"]})</b> — แบบนี้มีฉบับล่าสุดคือ '
                 f'R{meta["latest"]} ตรวจว่าใช้ฉบับที่ถูกต้องก่อนส่งผลิต</div>')
    who = "".join(f"<br>{k} <b>{e(str(meta[m]))}</b>" for m, k in (("customer", "ลูกค้า"), ("so_no", "เลขที่งาน / SO")) if meta.get(m))
    # รุ่น 2.61: การรับรองมาจากบันทึกผู้รับรอง (ชื่อที่พิมพ์) เท่านั้น — พิมพ์เทียบกับฉบับของรายงานนี้
    ap = meta.get("approval") or None
    ap_here = bool(ap and ap.get("rev") == meta.get("rev"))
    approved = ""
    if ap_here:
        approved = (f'<div class="verdict pass" data-approval><b>รับรองแล้ว · ฉบับ R{ap["rev"]} · โดย {e(ap["by"])} · วันที่ {e(ap["date"])}</b>'
                    + (f'<br>เหตุผล/หมายเหตุของผู้รับรอง: {e(ap["note"])}' if ap.get("note") else "")
                    + '<br><span class="note">มาจากบันทึกผู้รับรองในโปรแกรม (ชื่อที่พิมพ์ ไม่ใช่ลายมือชื่อ) — หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ</span></div>')
    elif ap:
        approved = (f'<div class="verdict marginal" data-approval><b>ฉบับที่รับรองคือ R{ap["rev"]}</b> (โดย {e(ap["by"])} วันที่ {e(ap["date"])}) '
                    f'— รายงานฉบับนี้ (R{meta.get("rev")}) ยังไม่ได้รับรอง</div>')
    signer = ("<br>" + e(ap["by"]) + "<br><span class=\"note\">ชื่อจากบันทึกผู้รับรอง " + e(ap["date"]) + "</span>") if ap_here else ""
    return f'''<!DOCTYPE html><html lang="th"><head><meta charset="utf-8">
<title>{e(meta.get("report_no", "รายงานคำนวณ"))} — {e(res["name"])}</title>
<style>
body{{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:12.5px;color:#16202a;
max-width:190mm;margin:12mm auto;line-height:1.5}}
h1{{font-size:19px;margin:0}} h2{{font-size:14.5px;margin:18px 0 6px;border-bottom:1.5px solid #1e3a55;padding-bottom:2px}}
h3{{font-size:13px;margin:14px 0 2px}} p{{margin:3px 0}} .note{{color:#55606c;font-size:11.5px}}
table{{border-collapse:collapse;width:100%;margin:5px 0;font-size:11.5px}}
th,td{{border:1px solid #c3cad3;padding:2px 6px;text-align:left;vertical-align:top}}
th{{background:#eef1f5;font-weight:600}} .r{{text-align:right;white-space:nowrap}}
.kv th{{width:34%}} .t{{padding:0 6px;border-radius:2px;font-size:11px;white-space:nowrap}}
.t.pass{{background:#dff0e6;color:#1d5c3c}} .t.fail{{background:#f9e1df;color:#9c1f18}}
.t.marginal{{background:#fbefd9;color:#8a5505}} .t.info{{background:#dceafb;color:#0f4f9c}}
.head{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px}}
.verdict{{font-size:15px;padding:8px 12px;margin:8px 0;border-left:5px solid}}
.verdict.pass{{background:#dff0e6;border-color:#24704a}} .verdict.fail{{background:#f9e1df;border-color:#b3261e}}
.verdict.marginal{{background:#fbefd9;border-color:#b06d06}}
.basis{{font-size:11.5px;padding:5px 12px;margin:-4px 0 8px;border-left:5px solid #6b7480;background:#f1f3f6}}
.stamp{{display:inline-block;margin:8px 0 0;padding:4px 10px;border:2px solid #1d5c3c;color:#1d5c3c;font-weight:600;border-radius:3px}}
.stamp.fail{{border-color:#a32020;color:#a32020}} .stamp.info{{border-color:#5b6470;color:#3d4550}}
.sign{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:26px}}
.sign div{{border-top:1px solid #16202a;padding-top:4px;text-align:center;margin-top:34px}}
.figs{{display:grid;grid-template-columns:1fr 1fr;gap:8px}} .figs figure{{margin:0;border:1px solid #c3cad3;break-inside:avoid}}
.figs img{{display:block;width:100%}} .figs figcaption{{font-size:11px;padding:2px 6px;background:#eef1f5}}
.figs.mphotos{{grid-template-columns:repeat(4,1fr);margin-bottom:8px}} .figs.mphotos img{{height:42mm;object-fit:contain;background:#f4f6f8}}
.figs.mphotos .miss div{{height:42mm;display:flex;align-items:center;justify-content:center;color:#6b7480;font-size:11px}}
@media print{{body{{margin:0}} h3{{break-after:avoid}} tr{{break-inside:avoid}} .noprint{{display:none}}}}
</style></head><body>
<p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button></p>
<div class="head"><div><h1>รายงานคำนวณโครงสร้าง{' <span class="t fail">ค่าตัวอย่าง</span>' if example else ""}</h1><div>{e(res["name"])}{who}</div></div>
<div style="text-align:right">เลขที่ <b>{e(meta.get("report_no", "—"))}</b><br>วันที่ {e(meta.get("date", "—"))}</div></div>
{stamp}{stale}{approved}{_old_banner(res)}
<div class="verdict {res["status"]}"><b>ผลรวม: {ST[res["status"]]}{" — ยังตรวจไม่ครบ" if res.get("pending") and res["status"] != "fail" else ""}</b><br>{sf_txt}<br>{worst}</div>
{basis}
{notes}

{answers}
{figures}
<h2>1. ข้อมูลแบบ</h2><table class="kv">{spec_tbl}</table>
<h2>2. วัสดุและเกณฑ์</h2>
<table><tr><th>วัสดุ</th><th class="r">E (MPa)</th><th class="r">ν</th><th class="r">กก./ลบ.ม.</th>
<th class="r">กำลังคราก (MPa)</th><th class="r">ความเค้นที่ยอมให้ (MPa)</th></tr>{mats}</table>
<p>ความเค้นที่ยอมให้ = กำลังครากขั้นต่ำ ÷ {lim["sf"]:g} · ระยะยุบที่ยอมให้: แผ่นพื้น ช่วง/{lim["floor_ratio"]:g} ·
คาน ช่วง/{lim["beam_ratio"]:g} · ปลายยื่น ระยะยื่น/{lim["cantilever_ratio"]:g} ·
ความเค้นตัดสินที่น้ำหนักคูณตัวคูณแรงกระแทก ระยะยุบตัดสินที่น้ำหนักใช้งานจริง (ไม่คูณ)</p>
{crit_tbl}
<h2>3. วิธีวิเคราะห์และน้ำหนักโครงสร้าง</h2>
<p>วิเคราะห์ด้วย RRS FEA (ไฟไนต์เอลิเมนต์สถิตเชิงเส้น): แผ่นพื้นและฝาเป็น Shell 4 จุดต่อ (MITC4 + QM6)
คานเป็นคาน 3 มิติแบบ Timoshenko ยึดกับแผ่นด้วยระยะเยื้องศูนย์จริง · ขนาด Mesh {mdl["mesh"]:g} มม. ·
{_n(mdl["nodes"])} จุดต่อ · {_n(mdl["shells"])} แผ่น · {_n(mdl["beams"])} คาน · {_n(mdl["dof"])} องศาอิสระ</p>
<table style="width:60%"><tr><th>กลุ่มชิ้นส่วน</th><th class="r">กก.</th></tr>{mass}
<tr><th>รวม</th><th class="r">{_n(res["mass"]["body_kg"], 1)}</th></tr>{mass_tail}</table>
<h2>4. กรณีโหลดและผลตรวจ</h2>{"".join(cases)}
{rules}
{measured}
{_advanced_html(res.get("adv"))}
<h2>{sec_n}. ข้อจำกัดของการวิเคราะห์</h2>
{_limits(res)}
{history}
<div class="sign"><div>ผู้คำนวณ{("<br>" + e(str(meta["by"]))) if meta.get("by") else ""}</div><div>ผู้ตรวจ</div><div>วิศวกรผู้รับรอง{signer}</div></div>
</body></html>'''


def html(res: dict, meta: dict | None = None) -> str:
    """หน้าเอกสารพร้อมพิมพ์ — เนื้อหาจาก _html() แล้วเติมส่วนพิมพ์ร่วมของทุกใบ (sheet.finish)"""
    from . import sheet
    ident = " · ".join(str(x) for x in ((meta or {}).get("report_no"), res.get("name")) if x)
    return sheet.finish(_html(res, meta), ident, res.get("program_version"))
