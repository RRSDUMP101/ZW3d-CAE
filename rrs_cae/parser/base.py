"""โครงกลางของตัวอ่านใบเซอร์ — เพิ่มผู้ผลิตรายใหม่โดยสืบจาก CertParser"""
from __future__ import annotations

from pathlib import Path


class ParseError(Exception):
    pass


def num(tok: str | None):
    """แปลงตัวเลขในใบเซอร์เป็น float

    '<.02' หรือ '<.0008' คือต่ำกว่าขีดที่วัดได้ -> 0
    เพื่อให้ค่า CE ที่คำนวณตรงกับที่ผู้ผลิตคำนวณ
    '21,070' -> 21070.0
    """
    if tok is None:
        return None
    t = str(tok).strip().replace(",", "")
    if not t or t in {"-", "--"}:
        return None
    if t.startswith("<"):
        return 0.0
    try:
        return float(t)
    except ValueError:
        return None


class CertParser:
    """ตัวอ่านใบเซอร์หนึ่งรูปแบบ"""

    mill_name = "unknown"

    @classmethod
    def sniff(cls, text: str) -> bool:
        """ข้อความนี้เป็นใบเซอร์รูปแบบที่คลาสนี้อ่านได้หรือไม่"""
        raise NotImplementedError

    @classmethod
    def parse(cls, text: str, pdf_path: str | None = None) -> dict:
        """คืน {'cert': {...}, 'heats': [{...}], 'warnings': [...]}"""
        raise NotImplementedError


def read_text(path: str | Path) -> str:
    import pdfplumber
    parts = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    text = "\n".join(parts)
    if not text.strip():
        raise ParseError(
            "ไฟล์นี้ไม่มีชั้นข้อความ น่าจะเป็นใบเซอร์ที่สแกนมาเป็นรูป "
            "ต้องคีย์ด้วยมือหรือขอไฟล์ต้นฉบับจากผู้ขาย")
    return text


def parse_file(path: str | Path, parsers=None) -> dict:
    """อ่านไฟล์ PDF แล้วเลือกตัวอ่านที่ตรงรูปแบบ"""
    from . import gjsteel
    parsers = parsers or [gjsteel.GJSteelParser]
    text = read_text(path)
    for p in parsers:
        if p.sniff(text):
            out = p.parse(text, str(path))
            out["parser"] = p.__name__
            return out
    raise ParseError(
        "ยังไม่รู้จักรูปแบบใบเซอร์นี้ ตอนนี้อ่านได้เฉพาะใบเซอร์ของ "
        "G J Steel — ใบของผู้ผลิตรายอื่นต้องคีย์ด้วยมือไปก่อน")
