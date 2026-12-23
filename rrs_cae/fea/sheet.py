"""รุ่น 2.70: ส่วนที่เอกสารพิมพ์ทุกใบใช้ร่วมกัน (รายงานคำนวณ · เอกสารส่งฝ่ายผลิต · ใบสั่งงานช่าง · ใบบันทึกทดสอบ · ใบค่าที่ต้องวัดจริง)

เดิมแต่ละใบมี CSS ของตัวเอง จึงพิมพ์ต่างกัน: บางใบแถวตารางขาดข้ามหน้า หัวตารางไม่ซ้ำในหน้าถัดไป หน้าต่อไม่บอกว่าเป็นของรายงานเลขใด
หัวกระดาษล้นเมื่อชื่อลูกค้ายาว และมีใบเดียวที่บอกรุ่นโปรแกรม — finish() เติมสิ่งเหล่านี้ให้เหมือนกันทุกใบโดยไม่แตะเนื้อหา
"""
from __future__ import annotations

import html as _h
import re

CSS = """
@page{size:A4;margin:12mm 10mm 14mm}
thead{display:table-header-group}
table{page-break-inside:auto;break-inside:auto}
tr{page-break-inside:avoid;break-inside:avoid}
h2,h3{page-break-after:avoid;break-after:avoid}
.foot,.sign,.band,.verdict{page-break-inside:avoid;break-inside:avoid}
.head>div:first-child{flex:1 1 0;min-width:0}
.head>div:last-child{flex:0 0 auto;max-width:48%;text-align:right;white-space:normal;overflow-wrap:anywhere}
.head>div:last-child>b:first-of-type{white-space:nowrap}
.pv{font-size:10.5px;color:#55606c;margin:8px 0 0}
"""

_HEAD_ROW = re.compile(r"(<table\b[^>]*>)\s*(<tr\b[^>]*>(?:(?!</tr>|<td\b).)*?<th\b(?:(?!</tr>|<td\b).)*?</tr>)", re.S)


def _css_str(t: str) -> str:
    """ข้อความสำหรับ content:"…" ใน CSS — ตัดอักขระที่ปิดสตริงหรือปิดแท็ก style ได้"""
    t = re.sub(r"[\x00-\x1f\\\"<>]", " ", str(t or ""))
    return re.sub(r"\s+", " ", t).strip()[:120]


def finish(page: str, ident: str = "", version: str | None = None) -> str:
    """เติม CSS พิมพ์ร่วม หัวตารางซ้ำทุกหน้า ข้อความท้ายหน้า (เลขรายงาน · หน้า x / y) และรุ่นโปรแกรมที่คำนวณ"""
    page = _HEAD_ROW.sub(lambda m: f"{m.group(1)}<thead>{m.group(2)}</thead>", page)
    css = CSS
    idt = _css_str(ident)
    # ท้ายกระดาษของหน้าพิมพ์ (เบราว์เซอร์ที่รองรับ): หน้าต่อจึงบอกได้ว่าเป็นของรายงานเลขใด
    css += ('@page{@bottom-left{content:"' + idt + '";font-size:9px;color:#55606c}'
            '@bottom-right{content:counter(page) " / " counter(pages);font-size:9px;color:#55606c}}\n')
    page = page.replace("</style></head>", css + "</style></head>", 1)
    if version:
        page = page.replace("</body>", f'<p class="pv" data-pv>คำนวณด้วย RRS CAE รุ่น {_h.escape(str(version))}'
                                       + (f" · {_h.escape(str(ident))}" if ident else "") + "</p></body>", 1)
    return page
