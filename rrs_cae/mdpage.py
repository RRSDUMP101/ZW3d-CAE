"""หน้าเอกสารที่มากับโปรแกรม (2.12 ตรวจรับ): แปลง Markdown ชุดเล็กเป็นหน้า HTML พิมพ์ได้

ใช้กับขั้นตอนวัดของจริง (web/measure_th.md = สำเนาของ docs/MEASURE_TH.md ชุดทดสอบตรวจว่าตรงกัน) —
โฟลเดอร์ docs ไม่ได้ติดไปกับไฟล์โปรแกรม ผู้ใช้ที่ติดตั้งจึงต้องเปิดจากในโปรแกรมได้
รองรับเฉพาะที่เอกสารใช้: หัวข้อ ย่อหน้า รายการ (ซ้อนได้ รายการเลขเริ่มที่เลขที่เขียน) ตาราง เส้นคั่น ตัวหนา โค้ด และลิงก์
"""
from __future__ import annotations

import html
import re

_INLINE = [
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (re.compile(r"\*\*(.+?)\*\*"), r"<b>\1</b>"),
]
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def _inline(text: str) -> str:
    t = html.escape(text, quote=False)
    # ลิงก์ไปเอกสารอื่นใน docs (ไม่ได้ติดไปกับโปรแกรม) = ข้อความธรรมดา · ลิงก์เว็บ = ลิงก์
    t = _LINK.sub(lambda m: (f'<a href="{html.escape(m.group(2))}" target="_blank" rel="noopener">{m.group(1)}</a>'
                             if m.group(2).startswith(("http://", "https://")) else m.group(1)), t)
    for rx, rep in _INLINE:
        t = rx.sub(rep, t)
    return t


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def to_html(md: str) -> str:
    """เนื้อหา HTML (ไม่รวมหัวหน้า) ของ Markdown"""
    out: list[str] = []
    lines = md.splitlines()
    i = 0
    para: list[str] = []
    stack: list[tuple[int, str]] = []          # รายการที่เปิดอยู่: (ย่อหน้า, ul/ol)

    def flush_para():
        if para:
            out.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()

    def close_lists(to: int = -1):
        while stack and stack[-1][0] > to:
            out.append(f"</li></{stack.pop()[1]}>")

    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        m_li = re.match(r"^(\s*)([*-]|\d+\.)\s+(.*)$", raw)
        if not s:
            flush_para()
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            flush_para()
            close_lists()
            head = _cells(s)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            out.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
                       + "</tbody></table>")
            continue
        if re.match(r"^-{3,}$", s):
            flush_para()
            close_lists()
            out.append("<hr>")
            i += 1
            continue
        h = re.match(r"^(#{1,4})\s+(.*)$", s)
        if h:
            flush_para()
            close_lists()
            n = len(h.group(1))
            out.append(f"<h{n}>{_inline(h.group(2))}</h{n}>")
            i += 1
            continue
        if m_li:
            flush_para()
            ind = len(m_li.group(1).replace("\t", "    "))
            tag = "ol" if m_li.group(2)[0].isdigit() else "ul"
            close_lists(ind)                               # ปิดรายการที่ซ้อนลึกกว่า
            if stack and stack[-1][0] == ind and stack[-1][1] == tag:
                out.append("</li><li>")
            else:
                if stack and stack[-1][0] == ind:               # ระดับเดียวกันแต่เปลี่ยนชนิดรายการ
                    out.append(f"</li></{stack.pop()[1]}>")
                # รายการเลขที่ต่อจากหัวข้อย่อย/ตาราง (เช่น 3. หลังย่อหน้าตัวหนา) เริ่มที่เลขเดิม ไม่ใช่ 1
                n0 = int(m_li.group(2)[:-1]) if tag == "ol" else 1
                out.append(f'<{tag} start="{n0}"><li>' if n0 != 1 else f"<{tag}><li>")
                stack.append((ind, tag))
            out.append(_inline(m_li.group(3)))
            i += 1
            continue
        if stack and (raw.startswith(" ") or raw.startswith("\t")):     # บรรทัดต่อของรายการ
            out.append(" " + _inline(s))
            i += 1
            continue
        close_lists()
        para.append(s)
        i += 1
    flush_para()
    close_lists()
    return "\n".join(out)


def page(md: str, title: str, version: str = "") -> str:
    """หน้า HTML เต็ม พิมพ์ได้ (ปุ่มพิมพ์ไม่ติดไปในกระดาษ)"""
    return f"""<!DOCTYPE html><html lang="th"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
body{{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:14px;color:#16202a;background:#fff;
max-width:200mm;margin:10mm auto;padding:0 16px;line-height:1.6}}
h1{{font-size:21px;border-bottom:3px solid #1e3a55;padding-bottom:4px}} h2{{font-size:17px;margin-top:22px;
border-bottom:1.5px solid #1e3a55}} h3{{font-size:15px}} code{{background:#eef1f5;padding:0 4px;border-radius:2px}}
table{{border-collapse:collapse;width:100%;margin:6px 0;font-size:13px}} th,td{{border:1px solid #c3cad3;padding:3px 6px;
text-align:left;vertical-align:top}} th{{background:#eef1f5}} hr{{border:0;border-top:1px solid #c3cad3;margin:18px 0}}
.bar{{position:sticky;top:0;background:#fff;padding:6px 0;border-bottom:1px solid #c3cad3;display:flex;gap:10px;align-items:center}}
.bar button{{font:inherit;padding:4px 14px}} .bar small{{color:#55606c}}
@media print{{.bar{{display:none}} body{{margin:0 auto;font-size:12px}} h2{{break-after:avoid}} table{{break-inside:avoid}}}}
</style></head><body>
<div class="bar"><button onclick="print()">พิมพ์</button><small>RRS CAE {html.escape(version)} · เอกสารนี้มากับโปรแกรม เปิดได้โดยไม่ต่ออินเทอร์เน็ต</small></div>
{to_html(md)}
</body></html>"""
