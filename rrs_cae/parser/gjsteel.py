"""อ่านใบเซอร์ของ G J Steel Public Company Limited

โครงสร้างแถวข้อมูลในใบเซอร์ มี 4 แบบ:

  1) แถวหลัก    901000 HB02180754 21,070 <16 ธาตุ> <CE_IIW CE_JIS PCM> HB02180754 328 424 38
  2) ม้วนเพิ่ม  HB02179880 14,290
  3) ชิ้นทดสอบเพิ่ม  HB02188585 299 410 40
  4) ทั้งสองอย่าง    HB02179879 13,900 HB02179879 309 416 37

ลำดับธาตุ 16 ตัว: C Si Mn P S Cr Mo Ni Al Al(s) B Cu N Nb Ti V
แถว Spec Max / Min ให้ขีดจำกัดสเปกมาด้วย จึงดึงมาเก็บไว้แทนการเดา
"""
from __future__ import annotations

import re

from .base import CertParser, ParseError, num

CHEM_ORDER = ("c si mn p s cr mo ni al als b cu n nb ti v").split()

NUMTOK = r"(?:<?[\d.,]+)"
RE_MAIN = re.compile(
    rf"^(?P<heat>\d{{6}})\s+(?P<prod>[A-Z]{{2}}\d+)\s+(?P<mass>[\d,]+)\s+"
    rf"(?P<rest>(?:{NUMTOK}\s+){{19}})"
    rf"(?P<sample>[A-Z]{{2}}\d+)\s+(?P<ys>\d+)\s+(?P<ts>\d+)\s+(?P<el>\d+)\s*$")
RE_PROD_TEST = re.compile(
    r"^(?P<prod>[A-Z]{2}\d+)\s+(?P<mass>[\d,]+)\s+"
    r"(?P<sample>[A-Z]{2}\d+)\s+(?P<ys>\d+)\s+(?P<ts>\d+)\s+(?P<el>\d+)\s*$")
RE_PROD = re.compile(r"^(?P<prod>[A-Z]{2}\d+)\s+(?P<mass>[\d,]+)\s*$")
RE_TEST = re.compile(
    r"^(?P<sample>[A-Z]{2}\d+)\s+(?P<ys>\d+)\s+(?P<ts>\d+)\s+(?P<el>\d+)\s*$")
RE_MIN = re.compile(r"^Min\s+[\d,]+\s+(?P<ys>\d+)\s+(?P<ts>\d+)\s+(?P<el>\d+)")
RE_MAX = re.compile(r"^Spec Max\b.*?(?P<ts>\d{3})\s*$")


def _first(pattern, text, group=1, cast=str):
    m = re.search(pattern, text)
    if not m:
        return None
    try:
        return cast(m.group(group))
    except (ValueError, TypeError):
        return None


class GJSteelParser(CertParser):
    mill_name = "G J Steel Public Company Limited"

    @classmethod
    def sniff(cls, text: str) -> bool:
        return ("G J Steel" in text
                and "Heat No." in text
                and "Chemical Composition" in text)

    @classmethod
    def parse(cls, text: str, pdf_path: str | None = None) -> dict:
        warn: list[str] = []
        lines = [ln.strip() for ln in text.split("\n")]

        cert_no = _first(r"Cert no:\s*(\S+)", text)
        if not cert_no:
            raise ParseError("หาเลขที่ใบเซอร์ (Cert no) ไม่พบ")

        spec = _first(r"Specification:\s*(.+?)\s+D/O No\.", text) \
            or _first(r"Specification:\s*(\S+\s+\S+\s+\S+)", text) or ""
        parts = spec.split()
        standard = " ".join(parts[:-1]) if len(parts) > 1 else spec
        grade = parts[-1] if parts else None

        dim = re.search(r"([\d.]+)\s*x\s*([\d.]+)\s*x\s*C\s*mm", text)
        thk = float(dim.group(1)) if dim else None
        width = float(dim.group(2)) if dim else None

        cert_date = None
        d = re.search(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", text)
        if d:
            cert_date = f"{d.group(3)}-{d.group(2)}-{d.group(1)}"

        seller = _first(r"Consignee:\s*(.+?)\s+B0", text) \
            or _first(r"Consignee:\s*(.+)", text)

        cert = {
            "cert_no": cert_no,
            "cert_date": cert_date,
            "standard": standard or None,
            "grade_name": grade,
            "order_no": _first(r"Order No\.?:\s*(\S+)", text),
            "do_no": _first(r"D/O No\.?:\s*(\S+)", text),
            "thk": thk,
            "width": width,
            "form": "แผ่นรีดร้อน",
            "seller": (seller or "").strip() or None,
            "mill": cls.mill_name,
            "pdf_path": pdf_path,
            "source": "pdf",
        }

        for ln in lines:
            m = RE_MIN.match(ln)
            if m:
                cert["spec_ys_min"] = float(m.group("ys"))
                cert["spec_ts_min"] = float(m.group("ts"))
                cert["spec_el_min"] = float(m.group("el"))
            m = RE_MAX.match(ln)
            if m:
                cert["spec_ts_max"] = float(m.group("ts"))

        heats: list[dict] = []
        cur: dict | None = None

        def add_test(h, sample, ys, ts, el):
            h["specimens"].append({"sample_no": sample, "ys": float(ys),
                                   "ts": float(ts), "el": float(el)})

        for ln in lines:
            m = RE_MAIN.match(ln)
            if m:
                toks = m.group("rest").split()
                if len(toks) != 19:
                    warn.append(f"Heat {m.group('heat')}: จำนวนคอลัมน์ผิดปกติ")
                    continue
                cur = {"heat_no": m.group("heat"),
                       "products": [{"product_no": m.group("prod"),
                                     "mass_kg": num(m.group("mass"))}],
                       "specimens": []}
                for key, tok in zip(CHEM_ORDER, toks[:16]):
                    cur[key] = num(tok)
                cur["ce_cert"] = num(toks[16])
                cur["ce_jis_cert"] = num(toks[17])
                cur["pcm_cert"] = num(toks[18])
                add_test(cur, m.group("sample"), m.group("ys"),
                         m.group("ts"), m.group("el"))
                heats.append(cur)
                continue

            if cur is None:
                continue

            m = RE_PROD_TEST.match(ln)
            if m:
                cur["products"].append({"product_no": m.group("prod"),
                                        "mass_kg": num(m.group("mass"))})
                add_test(cur, m.group("sample"), m.group("ys"),
                         m.group("ts"), m.group("el"))
                continue
            m = RE_PROD.match(ln)
            if m:
                cur["products"].append({"product_no": m.group("prod"),
                                        "mass_kg": num(m.group("mass"))})
                continue
            m = RE_TEST.match(ln)
            if m:
                add_test(cur, m.group("sample"), m.group("ys"),
                         m.group("ts"), m.group("el"))
                continue
            if re.match(r"^(Subtotal|Grand Total)\b", ln):
                cur = None

        if not heats:
            raise ParseError("อ่านแถวข้อมูล Heat ไม่พบในใบเซอร์นี้")

        for h in heats:
            h["mass_kg"] = sum(p["mass_kg"] or 0 for p in h["products"])
            # ชิ้นทดสอบที่ YS ต่ำสุดเป็นตัวกำหนด รายงานค่าทั้งชุดจากชิ้นนั้น
            gov = min(h["specimens"], key=lambda s: s["ys"])
            h["ys"], h["ts"], h["el"] = gov["ys"], gov["ts"], gov["el"]
            h["sample_no"] = gov["sample_no"]
            bits = []
            if len(h["specimens"]) > 1:
                every = " / ".join(f"{s['ys']:.0f}" for s in h["specimens"])
                bits.append(f"ทดสอบ {len(h['specimens'])} ชิ้น YS {every} "
                            f"ใช้ชิ้นที่ต่ำสุด {gov['ys']:.0f}")
            if len(h["products"]) > 1:
                bits.append(f"{len(h['products'])} ม้วน รวม "
                            f"{h['mass_kg']:,.0f} กก.")
            if cert.get("order_no"):
                bits.append(f"Order {cert['order_no']}")
            h["note"] = " | ".join(bits)

        # ตรวจยอดรวมกับแถว Grand Total ในใบเซอร์
        gt = re.search(r"Grand Total\s+(\d+)\s+([\d,]+)", text)
        if gt:
            want_n, want_kg = int(gt.group(1)), num(gt.group(2))
            got_n = sum(len(h["products"]) for h in heats)
            got_kg = sum(h["mass_kg"] for h in heats)
            if got_n != want_n:
                warn.append(f"จำนวนม้วนที่อ่านได้ {got_n} ไม่ตรงกับ "
                            f"Grand Total {want_n}")
            if want_kg and abs(got_kg - want_kg) > 1:
                warn.append(f"น้ำหนักรวมที่อ่านได้ {got_kg:,.0f} กก. "
                            f"ไม่ตรงกับ Grand Total {want_kg:,.0f} กก.")

        return {"cert": cert, "heats": heats, "warnings": warn}
