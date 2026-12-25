"""ค้นคู่มือของโปรแกรมแบบออฟไลน์ ให้ผู้ช่วย AI อ่านเฉพาะตอนที่เกี่ยวกับคำถาม

คู่มือทั้งเล่มยาวหลายแสนตัวอักษร — ไม่ส่งทั้งเล่มไปกับคำถาม ผู้ช่วยค้นด้วยคำ แล้วเปิดอ่านทีละตอน
ที่มา: docs/RRS_FEA.md (คู่มือ RRS FEA) · rrs_cae/README.md (ติดตั้ง สำรองข้อมูล ภาพรวม) · web/measure_th.md (วิธีวัดของจริง)
ในโปรแกรมที่แพ็กแล้วสองไฟล์แรกอยู่ที่ rrs_cae/manual/ (สคริปต์สร้างคัดลอกมาให้) ถ้าไม่พบไฟล์ใด ตอนนั้นก็แค่ไม่ถูกค้น
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent           # rrs_cae/

# (รหัสเล่ม, ชื่อเล่ม, ที่ตั้งที่เป็นไปได้ตามลำดับ)
BOOKS = (
    ("fea", "คู่มือ RRS FEA", (ROOT / "manual" / "RRS_FEA.md", ROOT.parent / "docs" / "RRS_FEA.md")),
    ("app", "คู่มือโปรแกรม RRS CAE (ติดตั้ง สำรองข้อมูล ภาพรวม)", (ROOT / "manual" / "README.md", ROOT / "README.md")),
    ("measure", "วิธีวัดของจริงเทียบกับโปรแกรม", (ROOT / "web" / "measure_th.md",)),
)
MAX_SECTION = 6000          # ตอนที่ยาวกว่านี้ถูกแบ่งเป็นช่วง ให้เปิดอ่านต่อได้
EXCERPT = 420
MAX_HITS = 8

_lock = threading.Lock()
_cache: list = []


def _split(book: str, name: str, text: str) -> list:
    """แบ่งเล่มเป็นตอนตามหัวข้อ (# ถึง ####) · ชื่อตอนรวมหัวข้อแม่ไว้ด้วยเพื่อให้รู้ว่าอยู่ส่วนไหนของเล่ม"""
    out, trail, cur, body = [], [], None, []

    def flush():
        if cur is None and not "".join(body).strip():
            return
        # ชื่อเล่ม (หัวข้อระดับ 1) ซ้ำกันทุกตอน จึงไม่ใส่ในชื่อตอน
        out.append({"title": " › ".join(cur[1:] or cur) if cur else name, "text": "\n".join(body).strip()})

    for line in text.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*\S)\s*$", line)
        if not m:
            body.append(line)
            continue
        flush()
        depth = len(m.group(1))
        trail = trail[:depth - 1] + [m.group(2).strip()]
        cur, body = list(trail), []
    flush()
    secs = []
    for i, s in enumerate(out):
        if s["text"] or s["title"]:
            secs.append({"id": "%s-%d" % (book, i + 1), "book": name, "title": s["title"], "text": s["text"],
                         "low": (s["title"] + "\n" + s["text"]).lower(), "tlow": s["title"].lower()})
    return secs


def sections() -> list:
    """ทุกตอนของทุกเล่มที่หาเจอ (อ่านไฟล์ครั้งแรกครั้งเดียว)"""
    with _lock:
        if not _cache:
            secs = []
            for book, name, places in BOOKS:
                for p in places:
                    try:
                        text = p.read_text(encoding="utf-8")
                    except OSError:
                        continue
                    secs += _split(book, name, text)
                    break
            _cache.append(secs)
        return _cache[0]


def _terms(query: str) -> list:
    words = [w for w in re.split(r"[\s,;/|]+", query.lower()) if len(w) >= 2]
    seen, out = set(), []
    for w in words[:12]:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out


def search(query: str, limit: int = 5) -> dict:
    """ค้นด้วยคำ (คั่นหลายคำด้วยช่องว่าง — ภาษาไทยเขียนติดกัน จึงควรแยกคำสำคัญเอง) คืนตอนที่ตรงที่สุดพร้อมข้อความรอบคำที่พบ"""
    secs = sections()
    terms = _terms(query)
    if not secs:
        return {"found": 0, "note": "ไม่พบไฟล์คู่มือในชุดติดตั้งนี้", "results": []}
    if not terms:
        return {"found": 0, "note": "คำค้นสั้นเกินไป", "results": []}
    scored = []
    for s in secs:
        score, hit = 0.0, 0
        for t in terms:
            n = s["low"].count(t)
            if n:
                hit += 1
                score += min(n, 8) + 6 * s["tlow"].count(t)
        if hit:
            scored.append((hit, score, s))
    # ตอนที่มีครบหลายคำมาก่อน แล้วจึงเรียงตามจำนวนครั้งที่พบ
    scored.sort(key=lambda x: (-x[0], -x[1]))
    limit = max(1, min(int(limit or 5), MAX_HITS))
    results = []
    for hit, _score, s in scored[:limit]:
        results.append({"section": s["id"], "book": s["book"], "title": s["title"], "chars": len(s["text"]),
                        "terms_found": "%d/%d" % (hit, len(terms)), "excerpt": _excerpt(s, terms)})
    return {"found": len(scored), "results": results,
            "note": "เปิดอ่านทั้งตอนด้วย read_manual(section)" if results else "ไม่พบคำนี้ในคู่มือ ลองคำอื่นหรือคำที่สั้นลง"}


def _excerpt(s: dict, terms: list) -> str:
    text = s["text"]
    low = text.lower()
    pos = min([low.find(t) for t in terms if low.find(t) >= 0] or [0])
    a = max(0, pos - EXCERPT // 3)
    b = min(len(text), a + EXCERPT)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def read(section: str, part: int = 1) -> dict:
    """ข้อความของตอนหนึ่ง (ตอนยาวแบ่งเป็นช่วง part = 1, 2, …)"""
    for s in sections():
        if s["id"] == section:
            parts = max(1, -(-len(s["text"]) // MAX_SECTION))
            part = max(1, min(int(part or 1), parts))
            a = (part - 1) * MAX_SECTION
            return {"section": s["id"], "book": s["book"], "title": s["title"], "part": part, "parts": parts,
                    "text": s["text"][a:a + MAX_SECTION]}
    return {"error": "ไม่มีตอนรหัส %s — ใช้รหัสที่ได้จาก search_manual" % str(section)[:40]}


def toc(book: str = "") -> dict:
    """สารบัญ (รหัสตอนและชื่อ) — ใช้เมื่อค้นด้วยคำแล้วไม่เจอ"""
    rows = [{"section": s["id"], "title": s["title"][:120]} for s in sections()
            if not book or s["id"].startswith(book + "-")]
    return {"books": [{"code": b, "name": n} for b, n, _ in BOOKS], "sections": rows[:400]}
