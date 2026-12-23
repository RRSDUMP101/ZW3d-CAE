"""ชุดเอกสารส่งฝ่ายผลิต (รุ่น 2.61) — พิมพ์จากฉบับที่บันทึกแล้ว

หน้า 1 ใบสรุปผลการคำนวณเทียบเกณฑ์ภายใน RRS (คำตัดสินและรายการเดียวกับการ์ดสถานะงาน · ผู้รับรอง ถ้ามีบันทึก)
หน้า 2 รายการเหล็กโครงหลัก (ยังไม่ครบทั้งคัน) — ไล่จากโมเดลของฉบับนั้น

โปรแกรมไม่พูดคำว่า "พร้อมผลิต"/"อนุมัติ" เอง: สถานะ "รับรองแล้ว" มาจากบันทึกผู้รับรอง (ชื่อที่พิมพ์) เท่านั้น
หลักฐานจริงคือกระดาษที่ลงลายมือชื่อ · ฉบับที่ยังมีเรื่องขวาง พิมพ์แถบ "ห้ามใช้ผลิต" และไม่มีช่องลงชื่อ
"""
from __future__ import annotations

import math
from html import escape as e

from . import body

# สิ่งที่รายการเหล็กยังไม่มี — พิมพ์ทุกครั้ง ห้ามเรียกรายการนี้ว่า "ใบเบิกเหล็ก" จนกว่าจะครบ
STEEL_MISSING = ("บานพับ หูยก หูและแผ่นเสริมทุกชนิด", "ชุดยก กระบอก และเฟรมล่าง (ซับเฟรม)", "ฝาท้ายและกลอน/บานพับฝา",
                 "แผ่นปิดหัว–ท้ายคาน แผ่นประกบ สลักเกลียว", "ชุดเพลา ล้อ แหนบ หัวลาก (หางลาก)", "อุปกรณ์ สี และงานไฟ")
STEEL_NOTE = "ความยาวเป็นแนวศูนย์กลางของโมเดล ยังไม่หักหรือเผื่อรอยต่อ มุมบาก และระยะเชื่อม — วัดจากงานจริงก่อนตัด"
NOT_CHECKED = ("สิ่งที่โปรแกรมไม่ได้ตรวจ: รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะของแผ่นบาง · "
               "คำว่า “ผ่านการคำนวณ” หมายถึงโครงเหล็กรับน้ำหนักตามเกณฑ์ภายในของโรงงานเท่านั้น")
SKIP_GROUPS = ("link", "chassis", "mount")
AXIS = ("ตามยาว", "ตามขวาง", "แนวตั้ง")
KIND = {"dump": "กระบะดั้มพ์", "flat": "กระบะพื้นเรียบ", "trailer": "หางลาก"}


def _axis(d) -> str:
    a = [abs(float(v)) for v in d]
    i = max(range(3), key=lambda k: a[k])
    return AXIS[i] if a[i] > 0.985 else "แนวเฉียง"


def steel_list(spec: dict) -> dict:
    """รายการเหล็กโครงหลักจากโมเดลของแบบ: คานที่อยู่แนวเดียวกัน หน้าตัดเดียวกัน ต่อเนื่องกัน = หนึ่งท่อน

    คืน {"bars": [{group, label, sec, mat, qty, len, kg, axis, at}], "plates": [{group, label, t, mat, area_m2, kg}],
         "bar_kg", "plate_kg", "model_kg"} · ความยาวเป็นแนวศูนย์กลางของโมเดล ปัดเป็นมิลลิเมตร
    ชิ้นที่ต่อชนกันในแนวเดียวกันด้วยหน้าตัดเดียวกันนับเป็นท่อนเดียว · ไม่รวมตัวต่อแข็ง แชสซีรถ และจุดยึด
    """
    m, meta = body.build(spec)
    X = m.coords
    lines: dict = {}
    for b in m.beams:
        if b.rigid or b.group in SKIP_GROUPS:
            continue
        p, q = X[b.n1], X[b.n2]
        d = q - p
        ln = float(math.sqrt(float(d @ d)))
        if ln < 1e-6:
            continue
        u = d / ln
        for c in u:                                   # ทิศเดียวกันเสมอ: องค์ประกอบแรกที่ไม่เป็นศูนย์เป็นบวก
            if abs(c) > 1e-6:
                if c < 0:
                    u, p, q = -u, q, p
                break
        foot = p - float(p @ u) * u                    # จุดบนเส้นที่ใกล้จุดกำเนิดที่สุด = ตัวระบุเส้น
        key = (b.group, b.sec.name, b.mat["name"], tuple(round(float(c), 3) for c in u), tuple(round(float(c) / 2.0) * 2 for c in foot))
        lines.setdefault(key, {"u": u, "foot": foot, "iv": [], "kg_m": b.sec.A * b.mat["rho"] * 1e6})["iv"].append(
            (float(p @ u), float(q @ u)))
    bars: dict = {}
    for (grp, sec, mat, _u, _f), L in lines.items():
        iv = sorted(L["iv"])
        runs = [list(iv[0])]
        for a, b_ in iv[1:]:
            if a <= runs[-1][1] + 1.0:
                runs[-1][1] = max(runs[-1][1], b_)
            else:
                runs.append([a, b_])
        for a, b_ in runs:
            ln = round(b_ - a)
            if ln < 1:
                continue
            mid = L["foot"] + (a + b_) / 2.0 * L["u"]
            k = (grp, sec, mat, ln, _axis(L["u"]))
            r = bars.setdefault(k, {"group": grp, "label": body.GROUP_LABEL.get(grp, grp), "sec": sec, "mat": mat, "qty": 0, "len": float(ln),
                                    "axis": k[4], "kg_m": L["kg_m"], "pos": []})
            r["qty"] += 1
            r["pos"].append((float(mid[0]), float(mid[1]), float(mid[2])))
    order = list(body.GROUP_LABEL)
    out = []
    for r in bars.values():
        ax = r["axis"]
        if ax == "ตามขวาง":
            xs = sorted({round(p[0]) for p in r["pos"]})
            at = "ห่างจากหน้า " + _span(xs) + " มม."
        elif ax == "ตามยาว":
            ys = sorted({round(abs(p[1])) for p in r["pos"]})
            at = ("แนวกึ่งกลาง" if ys == [0] else "ห่างจากกึ่งกลาง " + _span(ys) + " มม." + (" (ซ้าย–ขวา)" if r["qty"] > len(ys) else ""))
        else:
            xs = sorted({round(p[0]) for p in r["pos"]})
            at = ("กึ่งกลางท่อนห่างจากหน้า " if ax == "แนวเฉียง" else "ห่างจากหน้า ") + _span(xs) + " มม."
        out.append({"group": r["group"], "label": r["label"], "sec": r["sec"], "mat": r["mat"], "qty": r["qty"], "len": r["len"],
                    "kg": r["qty"] * r["len"] / 1000.0 * r["kg_m"], "axis": ax, "at": at})
    out.sort(key=lambda r: (order.index(r["group"]) if r["group"] in order else 99, r["sec"], -r["len"]))
    plates: dict = {}
    areas = m._shell_areas(X)
    for s, a in zip(m.shells, areas):
        if s.group in SKIP_GROUPS:
            continue
        k = (s.group, round(float(s.t), 3), s.mat["name"])
        p = plates.setdefault(k, {"group": s.group, "label": body.GROUP_LABEL.get(s.group, s.group), "t": float(s.t), "mat": s.mat["name"],
                                  "area_m2": 0.0, "kg": 0.0})
        p["area_m2"] += float(a) / 1e6
        p["kg"] += float(a) * s.t * s.mat["rho"] * 1000.0
    pl = sorted(plates.values(), key=lambda r: (order.index(r["group"]) if r["group"] in order else 99, -r["t"]))
    return {"bars": out, "plates": pl, "bar_kg": sum(r["kg"] for r in out), "plate_kg": sum(r["kg"] for r in pl),
            "model_kg": float(sum(v for k, v in body.mass_groups(m, meta).items() if k != body.LUMP))}


def _span(vs: list) -> str:
    """ตำแหน่งหลายค่า: ไม่เกิน 8 ค่าพิมพ์ครบ · มากกว่านั้นพิมพ์ช่วงและจำนวน · ค่าลบ = อยู่หน้าขอบหน้าพื้น (เช่น คันลาก)"""
    one = lambda v: f"{v:,.0f}" if v >= 0 else f"{-v:,.0f} หน้าขอบพื้น"
    if len(vs) <= 8:
        return " · ".join(one(v) for v in vs)
    return f"{one(vs[0])} ถึง {one(vs[-1])} ({len(vs)} ตำแหน่ง)"


def blockers(summary: dict, meta: dict) -> list:
    """เหตุที่ฉบับนี้ยังใช้ผลิตไม่ได้ (แถบแดงหน้าแรก) — คิดจากผลที่เก็บไว้กับฉบับ ไม่คำนวณใหม่"""
    rd = summary.get("ready") or {}
    items = rd.get("items") or []
    out = []
    if not rd:
        out.append("ฉบับนี้บันทึกด้วยโปรแกรมรุ่นก่อน 2.20 ไม่มีรายการสถานะงาน — วิเคราะห์และบันทึกใหม่")
    if summary.get("example") or any(i.get("sev") == "nodata" for i in items):
        out.append("เป็นค่าตัวอย่างของโปรแกรม")
    nb = sum(1 for i in items if i.get("sev") == "block")
    if nb or summary.get("status") == "fail":
        out.append(f"ไม่ผ่าน {nb} เรื่อง" if nb else "ไม่ผ่าน")
    no = sum(1 for i in items if i.get("sev") == "open")
    if no:
        out.append(f"ยังตรวจไม่ครบ {no} ข้อ")
    if summary.get("offstock"):
        out.append("เหล็กนอกสต็อก: " + ", ".join(str(x) for x in summary["offstock"]))
    if meta.get("rev") and meta.get("latest") and meta["rev"] != meta["latest"]:
        out.append(f"ไม่ใช่ฉบับล่าสุด (ล่าสุดคือ R{meta['latest']})")
    if meta.get("old_method"):
        out.append("คำนวณด้วยรุ่นก่อน 2.12")
    return out


SEV = {"nodata": "ค่าตัวอย่าง", "block": "ขวาง", "open": "ค้าง", "note": "หมายเหตุ"}
ST = {"pass": "ผ่านการคำนวณ", "marginal": "ผ่านแบบเฉียดเกณฑ์", "fail": "ไม่ผ่าน"}


def _n(v, d=0) -> str:
    return "—" if v is None else f"{float(v):,.{d}f}"


def band_short(summary: dict, meta: dict) -> str:
    """แถบสถานะบรรทัดเดียวสำหรับหน้าต่อของชุดเอกสาร (รายการเหล็ก ใบสั่งงานช่าง): ห้ามใช้ผลิต / ยังไม่ได้รับรอง / รับรองแล้ว"""
    blk = blockers(summary, meta)
    ap = meta.get("approval") or None
    ap_here = bool(ap and ap.get("rev") == meta.get("rev"))
    stopped = [b for b in blk if not b.startswith("ยังตรวจไม่ครบ")] or (blk if not ap_here else [])
    if stopped:
        return f'<div class="band stop"><b>ห้ามใช้ผลิต</b> — {e(" / ".join(stopped))}</div>'
    if ap_here:
        return f'<div class="band ok"><b>รับรองแล้ว · ฉบับ R{ap["rev"]}</b> · โดย {e(ap["by"])} · วันที่ {e(ap["date"])} (ชื่อที่พิมพ์ ไม่ใช่ลายมือชื่อ)</div>'
    return '<div class="band wait"><b>ยังไม่ได้รับรอง</b> — ยังไม่มีบันทึกผู้รับรองของฉบับนี้</div>'


def _html(summary: dict, meta: dict, steel: dict | None, steel_err: str = "", work: dict | None = None, work_rev: int | None = None) -> str:
    """ชุดเอกสารส่งฝ่ายผลิต — meta: report_no, date, so_no, customer, by, rev, latest, approval, old_method"""
    sp = summary.get("spec") or {}
    rd = summary.get("ready") or {}
    items = rd.get("items") or []
    blk = blockers(summary, meta)
    ap = meta.get("approval") or None
    ap_here = bool(ap and ap.get("rev") == meta.get("rev"))
    stopped = [b for b in blk if not b.startswith("ยังตรวจไม่ครบ")] or (blk if not ap_here else [])
    # แถบสถานะหน้าแรก: ขวาง = แดง ห้ามใช้ผลิต · ไม่ขวางแต่ยังไม่มีบันทึกผู้รับรอง = "ยังไม่ได้รับรอง" · มีบันทึก = รับรองแล้ว (ชื่อที่พิมพ์)
    if stopped:
        band = (f'<div class="band stop"><b>ห้ามใช้ผลิต</b> — {e(" / ".join(stopped))}'
                + (f'<br><span class="s">มีบันทึกผู้รับรองของฉบับนี้ (โดย {e(ap["by"])} วันที่ {e(ap["date"])}) แต่ยังใช้ผลิตไม่ได้ด้วยเหตุข้างต้น</span>' if ap_here
                   else f'<br><span class="s">ฉบับที่รับรองไว้คือ R{ap["rev"]} (โดย {e(ap["by"])}) — ฉบับนี้ยังไม่ได้รับรอง</span>' if ap else "")
                + "</div>")
    elif ap_here:
        band = (f'<div class="band ok"><b>รับรองแล้ว · ฉบับ R{ap["rev"]}</b> · โดย {e(ap["by"])} · วันที่ {e(ap["date"])}'
                + (f'<br><span class="s">เหตุผล/หมายเหตุของผู้รับรอง: {e(ap["note"])}</span>' if ap.get("note") else "")
                + (f'<br><span class="s">รับรองทั้งที่ยังมีเรื่องค้าง {sum(1 for i in items if i.get("sev") == "open")} เรื่อง (ดูรายการด้านล่าง)</span>'
                   if any(i.get("sev") == "open" for i in items) else "")
                + (f'<br><span class="s">รับรองโดยเทียบเกณฑ์: {e(str(rd.get("basis")))}</span>' if rd.get("basis") else "")
                + '<br><span class="s">มาจากบันทึกผู้รับรองในโปรแกรม (ชื่อที่พิมพ์ ไม่ใช่ลายมือชื่อ) — หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ</span></div>')
    else:
        band = ('<div class="band wait"><b>ยังไม่ได้รับรอง</b> — ผ่านการคำนวณ แต่ยังไม่มีบันทึกผู้รับรองของฉบับนี้'
                + (f' (ฉบับที่รับรองไว้คือ R{ap["rev"]} โดย {e(ap["by"])})' if ap else "") + "</div>")
    head = (f'<div class="head"><div><div class="k">RRS CAE · ชุดเอกสารส่งฝ่ายผลิต</div><h1>{{title}}</h1>'
            f'<div>{e(summary.get("name") or "")} · {e(KIND.get(summary.get("kind"), str(summary.get("kind") or "")))}</div></div>'
            f'<div class="r">เลขรายงาน <b>{e(meta.get("report_no") or "—")}</b><br>บันทึกฉบับเมื่อ {e(meta.get("date") or "—")}'
            + "".join(f"<br>{k} <b>{e(str(meta[m]))}</b>" for m, k in (("customer", "ลูกค้า"), ("so_no", "เลขที่งาน / SO")) if meta.get(m))
            + f'<br>สถานะ: <b>{"ห้ามใช้ผลิต" if stopped else "รับรองแล้ว" if ap_here else "ยังไม่ได้รับรอง"}</b></div></div>')
    foot = f'<div class="foot">{e(NOT_CHECKED)}</div>'
    li = "".join(f'<tr><td class="sv {e(i.get("sev", ""))}">{e(SEV.get(i.get("sev"), ""))}</td><td>{e(i.get("text") or "")}</td></tr>' for i in items)
    w = summary.get("worst") or {}
    sf = (summary.get("min_sf") or {}).get("value")
    kv = [("ผลการคำนวณ", ST.get(summary.get("status"), "—")),
          ("จุดที่ใช้กำลังมากที่สุด", f'{w.get("label", "")} — {w.get("what", "")} {body.pct(float(w.get("util") or 0))} % ของเกณฑ์' if w else "—"),
          ("ค่าความปลอดภัยต่ำสุด", body.sf_txt(sf)), ("น้ำหนักบรรทุกพิกัด", f'{_n(sp.get("payload_kg"))} กก.'),
          ("น้ำหนักกระบะตามโมเดล (รวมน้ำหนักที่กรอกเพิ่ม)", f'{_n((summary.get("mass") or {}).get("body_kg"))} กก.'),
          ("ชุดเกณฑ์ที่ใช้", rd.get("basis") or "—"), ("โปรแกรมรุ่น", summary.get("program_version") or "ก่อน 2.12")]
    sign = "" if stopped else ('<div class="sign"><div>ผู้คำนวณ' + (("<br>" + e(str(meta["by"]))) if meta.get("by") else "")
                               + '</div><div>ผู้ตรวจ</div><div>วิศวกรผู้รับรอง' + (("<br>" + e(ap["by"])) if ap_here else "") + "</div></div>")
    # รุ่น 2.70: ผลวัดจริงที่เทียบกับฉบับนี้ — เดิมชุดเอกสารขึ้น "รับรองแล้ว" โดยไม่บอกว่ามีผลวัดจริงนอกเกณฑ์ยอมรับ (รายละเอียดอยู่ในรายงานคำนวณ)
    ms = [m for m in meta.get("measures") or [] if m.get("n")]
    if ms:
        bad = [m for m in ms if m.get("status") == "fail" or m.get("n_fail")]
        band += ('<div class="band meas ' + ("warn" if bad else "fine") + '" data-meas><span class="s"><b>ผลวัดจริงที่เทียบกับฉบับนี้:</b> '
                 + " · ".join(f'{e(str(m.get("no") or "—"))} ({e(str(m.get("date") or ""))}) — '
                              + (f'มีจุดนอกเกณฑ์ยอมรับ {int(m.get("n_fail") or 0)} จาก {int(m.get("n") or 0)} จุด' if m in bad
                                 else f'อยู่ในเกณฑ์ยอมรับทั้ง {int(m.get("n") or 0)} จุด') for m in ms)
                 + (" — ให้ผู้รับรองทบทวนก่อนใช้ผลิต (ดูตารางในรายงานคำนวณ)" if bad else "") + "</span></div>")
    page1 = (head.format(title="ใบสรุปผลการคำนวณเทียบเกณฑ์ภายใน RRS") + band
             + '<table class="kv">' + "".join(f"<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>" for k, v in kv) + "</table>"
             + "<h2>รายการสถานะงาน (เดียวกับการ์ดบนจอของฉบับนี้)</h2>"
             + (f"<table>{li}</table>" if li else '<p class="note">ไม่มีเรื่องขวาง เรื่องค้าง หรือหมายเหตุ</p>')
             + (f'<p class="note">{e(rd.get("unchecked") or "")} · {e(rd.get("scope") or "")}</p>' if rd else "")
             + sign + foot)
    if steel:
        bars = "".join(f'<tr><td>{e(r["label"])}</td><td>{e(r["sec"])}<br><span class="note">{e(r["mat"])}</span></td><td class="r">{r["qty"]}</td>'
                       f'<td class="r">{_n(r["len"])}</td><td class="r">{_n(r["kg"], 1)}</td><td>{e(r["axis"])} · {e(r["at"])}</td><td class="chk"></td></tr>'
                       for r in steel["bars"])
        plates = "".join(f'<tr><td>{e(r["label"])}</td><td>แผ่นหนา {r["t"]:g} มม.<br><span class="note">{e(r["mat"])}</span></td>'
                         f'<td class="r">{_n(r["area_m2"], 2)}</td><td class="r">{_n(r["kg"], 1)}</td><td class="chk"></td></tr>' for r in steel["plates"])
        body2 = (f'<p class="warn2"><b>{e(STEEL_NOTE)}</b></p>'
                 '<table><tr><th>ชิ้นส่วน</th><th>เหล็กที่ใช้</th><th class="r">จำนวน (ท่อน)</th><th class="r">ยาวท่อนละ (มม.)</th>'
                 f'<th class="r">รวม (กก.)</th><th>แนว · ตำแหน่ง</th><th>ตรวจแล้ว</th></tr>{bars}</table>'
                 '<h3>แผ่นเหล็ก (พื้นที่รวมของโมเดล — ยังไม่ใช่ขนาดแผ่นที่ต้องตัด)</h3>'
                 '<table style="width:80%"><tr><th>ชิ้นส่วน</th><th>แผ่น</th><th class="r">พื้นที่รวม (ตร.ม.)</th><th class="r">รวม (กก.)</th>'
                 f'<th>ตรวจแล้ว</th></tr>{plates}</table>'
                 f'<p>เหล็กเส้นในรายการรวม {_n(steel["bar_kg"], 1)} กก. · แผ่น {_n(steel["plate_kg"], 1)} กก. '
                 f'(น้ำหนักเหล็กของโมเดล {_n(steel["model_kg"], 1)} กก.)</p>'
                 '<p class="note">ชิ้นที่ต่อชนกันในแนวเดียวกันด้วยหน้าตัดเดียวกัน นับเป็นท่อนเดียว · หน้าตัดประกอบ (มีเครื่องหมาย +) = เหล็กหลายเส้นซ้อนกัน ยาวเท่ากันอย่างละท่อน · ชิ้นส่วนที่พับจากแผ่น (เช่น ฝาข้างพับขอบ) '
                 'อยู่ในรายการแผ่นตามพื้นที่ ไม่ได้คลี่เป็นขนาดแผ่นก่อนพับ</p>'
                 '<p><b>กลุ่มชิ้นส่วนที่ยังไม่อยู่ในรายการนี้:</b> ' + e(" · ".join(STEEL_MISSING)) + "</p>")
    else:
        body2 = f'<p class="warn2">สร้างรายการเหล็กของฉบับนี้ไม่ได้ — {e(steel_err or "ไม่ทราบสาเหตุ")}</p>'
    page2 = ('<div class="pb"></div>' + head.format(title="รายการเหล็กโครงหลัก (ยังไม่ครบทั้งคัน)")
             + (f'<div class="band stop"><b>ห้ามใช้ผลิต</b> — {e(" / ".join(stopped))}</div>' if stopped else "") + body2 + foot)
    # ใบสั่งงานช่างของผู้ช่วยแก้แบบที่เก็บกับฉบับนี้ (รุ่น 2.63) — ไม่มี = บอกว่าไม่มี และชี้ไปฉบับก่อนหน้าที่มี
    page3 = ""
    wo_link = sk_css = ""
    if work:
        from . import workorder
        sk_css = workorder.SK_CSS
        page3 = ('<div class="pb"></div>' + head.format(title=workorder.title(work)) + band_short(summary, meta)
                 + workorder.body_html(work, summary.get("kind")) + f'<div class="foot">{e(workorder.NOT_CHECKED)}</div>')
        if meta.get("id"):
            wo_link = f' &nbsp; <a href="/api/fea/workorder?id={int(meta["id"])}&rev={int(meta.get("rev") or 0)}">ใบสั่งงานช่างอย่างเดียว ▶</a>'
    else:
        page3 = ('<p class="note" data-nowork>ฉบับนี้ไม่มีใบสั่งงานช่างจากผู้ช่วยแก้แบบ'
                 + (f' — ใบสั่งงานช่างล่าสุดอยู่กับฉบับ R{int(work_rev)}' + (
                     f' (<a href="/api/fea/pack?id={int(meta["id"])}&rev={int(work_rev)}">เปิดเอกสารของฉบับ R{int(work_rev)}</a>)' if meta.get("id") else "")
                    + " ซึ่งเป็นงานของแบบฉบับนั้น ไม่ใช่ของฉบับนี้" if work_rev else "") + "</p>")
    sheet = (f' &nbsp; <a href="/api/fea/testsheet?id={int(meta["id"])}&rev={int(meta.get("rev") or 0)}">ใบบันทึกทดสอบคันแรกของฉบับนี้ ▶</a>'
             if meta.get("id") else "")
    return f'''<!DOCTYPE html><html lang="th"><head><meta charset="utf-8">
<title>{e(meta.get("report_no") or "ชุดเอกสารส่งฝ่ายผลิต")} — ชุดเอกสารส่งฝ่ายผลิต — {e(summary.get("name") or "")}</title>
<style>
body{{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:12.5px;color:#16202a;max-width:190mm;margin:12mm auto;line-height:1.5}}
h1{{font-size:18px;margin:0}} h2{{font-size:14px;margin:16px 0 6px;border-bottom:1.5px solid #1e3a55;padding-bottom:2px}} h3{{font-size:13px;margin:14px 0 2px}}
p{{margin:4px 0}} .note{{color:#55606c;font-size:11.5px}} .k{{font-size:11px;color:#55606c;letter-spacing:.04em}}
table{{border-collapse:collapse;width:100%;margin:5px 0;font-size:11.5px}} th,td{{border:1px solid #c3cad3;padding:3px 6px;text-align:left;vertical-align:top}}
th{{background:#eef1f5;font-weight:600}} .r{{text-align:right;white-space:nowrap}} .kv th{{width:34%}} .chk{{width:54px}}
.head{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px;gap:12px}}
.band{{font-size:14px;padding:8px 12px;margin:10px 0;border-left:6px solid}} .band .s{{font-size:11.5px}}
.band.meas{{font-size:12px;padding:5px 12px;margin:-4px 0 10px}} .band.meas.warn{{background:#fdf1d6;border-color:#9a6b00;color:#6b4a00}}
.band.meas.fine{{background:#eef1f5;border-color:#55606c;color:#333}}
.band.stop{{background:#f9e1df;border-color:#9c1f18;color:#7c1812}} .band.ok{{background:#dff0e6;border-color:#1d5c3c;color:#174a31}}
.band.wait{{background:#fbefd9;border-color:#8a5505;color:#6d4304}}
.sv{{white-space:nowrap;font-weight:600;width:74px}} .sv.block,.sv.nodata{{color:#9c1f18}} .sv.open{{color:#8a5505}} .sv.note{{color:#55606c}}
.warn2{{background:#fbefd9;border-left:5px solid #8a5505;padding:6px 10px}}
.sign{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:26px}} .sign div{{border-top:1px solid #16202a;padding-top:4px;text-align:center;margin-top:34px}}
.foot{{margin-top:18px;border:1px solid #c3cad3;padding:6px 10px;font-size:11px;color:#3b4652}}
.pb{{page-break-before:always;height:1px}} ul{{margin:3px 0 0;padding-left:16px}} code{{font-size:11px;color:#55606c}}
{sk_css}
@media print{{body{{margin:0 auto}}}}
@media print{{.noprint{{display:none}}}}
</style></head><body>
<p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button>{sheet}{wo_link}</p>
{page1}
{page2}
{page3}
</body></html>'''


def html(summary: dict, meta: dict, steel: dict | None, steel_err: str = "", work: dict | None = None, work_rev: int | None = None) -> str:
    """หน้าเอกสารพร้อมพิมพ์ — เนื้อหาจาก _html() แล้วเติมส่วนพิมพ์ร่วมของทุกใบ (sheet.finish)"""
    from . import sheet
    ident = " · ".join(str(x) for x in ((meta or {}).get("report_no"), summary.get("name")) if x)
    return sheet.finish(_html(summary, meta, steel, steel_err, work, work_rev), ident, None)
