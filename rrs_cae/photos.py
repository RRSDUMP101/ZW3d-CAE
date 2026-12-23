"""รูปถ่ายประกอบผลวัด (รุ่น 2.13 ขั้น 3) — ตรวจชนิดไฟล์ เก็บ ส่งกลับ ลบ ด้วยไลบรารีมาตรฐานเท่านั้น

* เบราว์เซอร์ย่อรูปก่อนส่ง (ด้านยาว 1600 px JPEG) และทำภาพย่อ (480 px) ให้ด้วย — การย่อรูปฝั่งโปรแกรมต้องมีตัวถอดรหัส JPEG
  ซึ่งไลบรารีมาตรฐานของ Python ไม่มี จึงไม่ย่อซ้ำที่นี่ รูปที่เบราว์เซอร์ย่อไม่ได้ (เช่น HEIC บนเครื่องที่เปิดไม่ได้)
  ส่งไฟล์เดิมมา: รับเฉพาะ JPEG / PNG / WebP ไม่เกิน 15 MB
* เก็บที่ data/measure_photos/<เลขที่ผลวัด>/ ชื่อไฟล์สุ่มใหม่ทุกรูป (ไม่ใช้ชื่อจากเครื่องผู้ใช้) — ไฟล์ที่ส่งกลับต้องอยู่ในรายการของผลวัดนั้นเท่านั้น
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import secrets
import shutil
import struct
import time
from pathlib import Path

from .db import repo

MAX_MB = 15
MAX_BYTES = MAX_MB * 1024 * 1024
MAX_THUMB = 1024 * 1024
MAX_N = 40                    # รูปต่อผลวัด 1 ชุด
MAX_CAPTION = 200
# คำขอ JSON (base64 โตขึ้น 4/3) + ภาพย่อ + ช่องอื่น
MAX_REQUEST = MAX_BYTES * 4 // 3 + MAX_THUMB * 4 // 3 + 64 * 1024
KINDS = {"jpeg": ("jpg", "image/jpeg"), "png": ("png", "image/png"), "webp": ("webp", "image/webp")}
MIME = {ext: mime for ext, mime in KINDS.values()}
NAME_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{8}(?:_t)?\.(?:jpg|png|webp)$")


def folder(meas_id: int) -> Path:
    # อ่าน DATA_DIR ทุกครั้ง (ชุดทดสอบเปลี่ยนโฟลเดอร์ข้อมูลระหว่างรัน)
    return repo.DATA_DIR / "measure_photos" / str(int(meas_id))


def sniff(data: bytes) -> str:
    """ชนิดรูปจากไบต์แรกของไฟล์ (ไม่เชื่อนามสกุลหรือชนิดที่เบราว์เซอร์บอก) — ไม่รองรับแจ้งเป็นภาษาไทย"""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"avif"):
        raise ValueError("รูปแบบ HEIC/HEIF (รูปจาก iPhone) ยังไม่รองรับ และเบราว์เซอร์นี้แปลงให้ไม่ได้ — "
                         "ตั้งกล้อง iPhone เป็น \"เข้ากันได้มากที่สุด\" (การตั้งค่า › กล้อง › รูปแบบ) "
                         "หรือส่งรูปเป็น JPEG แล้วเพิ่มใหม่")
    if data[:2] == b"BM" or data[:4] in (b"II*\x00", b"MM\x00*") or data[:6] in (b"GIF87a", b"GIF89a"):
        raise ValueError("รับเฉพาะรูป JPEG, PNG หรือ WebP — บันทึกรูปเป็น JPEG แล้วเพิ่มใหม่")
    raise ValueError("ไฟล์นี้ไม่ใช่รูปภาพที่รองรับ — รับเฉพาะรูป JPEG, PNG หรือ WebP")


def size(data: bytes, kind: str) -> tuple[int, int] | None:
    """กว้าง × สูง (พิกเซล) จากส่วนหัวของไฟล์ — อ่านไม่ได้คืน None (ยังเก็บรูปได้)"""
    try:
        if kind == "png":
            return struct.unpack(">II", data[16:24])
        if kind == "webp":
            ch = data[12:16]
            if ch == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
            if ch == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if ch == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
            return None
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                return None
            m = data[i + 1]
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                i += 2
                continue
            ln = struct.unpack(">H", data[i + 2:i + 4])[0]
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + ln
    except (struct.error, IndexError):
        return None
    return None


def decode(v, what: str = "รูป") -> bytes:
    """data URL หรือ base64 → ไบต์"""
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"ไม่ได้ส่ง{what}มา — เลือกรูปใหม่อีกครั้ง")
    s = v.split(",", 1)[1] if v.startswith("data:") else v
    try:
        return base64.b64decode(s, validate=False)
    except (binascii.Error, ValueError):
        raise ValueError(f"{what}ที่ส่งมาเสีย (base64 ไม่ถูกต้อง) — เลือกรูปใหม่อีกครั้ง") from None


def norm(photos) -> list[dict]:
    """รายการรูปของผลวัด — แถวเก่าที่เป็นข้อความเฉย ๆ เก็บเป็นคำอธิบายที่ไม่มีไฟล์"""
    out = []
    for p in photos or []:
        if isinstance(p, dict) and p.get("f"):
            out.append(p)
        elif isinstance(p, dict) and p.get("caption"):
            out.append({"f": None, "caption": str(p["caption"])[:MAX_CAPTION]})
        elif isinstance(p, str) and p.strip():
            out.append({"f": None, "caption": p.strip()[:MAX_CAPTION]})
    return out


def caption(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:MAX_CAPTION]


def store(meas_id: int, data: bytes, thumb: bytes | None, name: str, cap: str) -> dict:
    """ตรวจและเขียนไฟล์ — คืนรายการรูป 1 รูป (ยังไม่ได้ลงฐานข้อมูล)"""
    if not data:
        raise ValueError("ไฟล์รูปว่างเปล่า — เลือกรูปใหม่อีกครั้ง")
    if len(data) > MAX_BYTES:
        raise ValueError(f"รูปใหญ่เกิน {MAX_MB} MB ({len(data) / 1048576:.1f} MB) — ลดขนาดรูปหรือถ่ายด้วยความละเอียดต่ำลง")
    kind = sniff(data)
    ext, _mime = KINDS[kind]
    tkind = None
    if thumb:
        if len(thumb) > MAX_THUMB:
            thumb = None                        # ภาพย่อผิดปกติ: ใช้รูปเต็มแทน ไม่ปฏิเสธทั้งรูป
        else:
            try:
                tkind = sniff(thumb)
            except ValueError:
                thumb = None
    stem = f"{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(4)}"
    d = folder(meas_id)
    d.mkdir(parents=True, exist_ok=True)
    f = f"{stem}.{ext}"
    (d / f).write_bytes(data)
    t = None
    if thumb and tkind:
        t = f"{stem}_t.{KINDS[tkind][0]}"
        (d / t).write_bytes(thumb)
    wh = size(data, kind)
    return {"f": f, "t": t, "caption": caption(cap), "name": str(name or "").replace("\\", "/").rsplit("/", 1)[-1][:120],
            "w": wh[0] if wh else None, "h": wh[1] if wh else None, "kb": round(len(data) / 1024),
            "at": repo.now()}


def remove(meas_id: int, p: dict) -> None:
    d = folder(meas_id)
    for k in ("f", "t"):
        n = p.get(k)
        if n and NAME_RE.match(n):
            (d / n).unlink(missing_ok=True)
    try:
        d.rmdir()                               # โฟลเดอร์ว่างแล้วลบทิ้ง
    except OSError:
        pass


def remove_all(meas_id: int) -> None:
    shutil.rmtree(folder(meas_id), ignore_errors=True)


def read(meas_id: int, name: str) -> tuple[bytes, str]:
    if not NAME_RE.match(name or ""):
        raise ValueError("ชื่อไฟล์รูปไม่ถูกต้อง")
    f = folder(meas_id) / name
    if not f.is_file():
        raise FileNotFoundError(name)
    return f.read_bytes(), MIME[name.rsplit(".", 1)[1]]


def embed(meas_id: int, p: dict, limit: int = 2 * 1024 * 1024) -> tuple[str | None, str | None]:
    """รูปสำหรับพิมพ์ในรายงาน (ฝังในหน้า เปิดไฟล์รายงานที่บันทึกไว้ได้โดยไม่ต้องมีโปรแกรม) — ใช้ภาพย่อถ้ามี
    คืน (data URL หรือ None, เหตุที่ไม่มีภาพ): "big" = มีไฟล์แต่ใหญ่เกินจะฝังในรายงาน · "missing" = หาไฟล์ไม่พบ"""
    why = "missing"
    for k in ("t", "f"):
        n = p.get(k)
        if not n:
            continue
        try:
            b, mime = read(meas_id, n)
        except (ValueError, OSError):
            continue
        if len(b) <= limit:
            return f"data:{mime};base64," + base64.b64encode(b).decode("ascii"), None
        why = "big"
    return None, why


def data_url(meas_id: int, p: dict, limit: int = 2 * 1024 * 1024) -> str | None:
    return embed(meas_id, p, limit)[0]


def recover(con, backups: Path) -> int:
    """หลังกู้คืน (2.70): รูปที่ฐานข้อมูลที่กู้มาอ้างถึงแต่ไม่มีไฟล์ — หาในโฟลเดอร์ที่การกู้คืนครั้งก่อนย้ายรูปไปเก็บ
    (backups/before_restore_photos_*) แล้วคัดลอกกลับ · ทำให้ "กู้คืนย้อนกลับ" ได้รูปคืนด้วย · คืนจำนวนไฟล์ที่ได้คืน"""
    base = repo.DATA_DIR / "measure_photos"
    back = 0
    try:
        olds = sorted((d for d in backups.glob("before_restore_photos_*") if d.is_dir()), reverse=True)
    except OSError:
        return 0
    if not olds:
        return 0
    for mid, raw in con.execute("SELECT id, photos FROM fea_measure"):
        try:
            ps = norm(json.loads(raw) if raw else [])
        except ValueError:
            continue
        for name in {p[k] for p in ps for k in ("f", "t") if p.get(k)}:
            if not NAME_RE.match(name) or (base / str(int(mid)) / name).is_file():
                continue
            for d in olds:
                f = d / str(int(mid)) / name
                if f.is_file():
                    try:
                        (base / str(int(mid))).mkdir(parents=True, exist_ok=True)
                        shutil.copy2(f, base / str(int(mid)) / name)
                        back += 1
                    except OSError:
                        pass
                    break
    return back


def prune(con, dest: Path) -> int:
    """หลังกู้คืน (2.13): ย้ายไฟล์รูปที่ฐานข้อมูลที่กู้มาไม่ได้อ้างถึง (และโฟลเดอร์ของผลวัดที่ไม่มีแล้ว) ไปไว้ที่ dest
    ไม่ลบทิ้ง — กู้คืนย้อนกลับได้ (สำรองก่อนกู้คืนเก็บเฉพาะฐานข้อมูล) · ไม่ให้ไฟล์ที่ไม่มีใครอ้างถึงติดไปกับไฟล์สำรองชุดต่อไป
    คืนจำนวนไฟล์ที่ย้าย"""
    base = repo.DATA_DIR / "measure_photos"
    if not base.is_dir():
        return 0
    keep: dict[str, set] = {}
    for mid, raw in con.execute("SELECT id, photos FROM fea_measure"):
        try:
            ps = norm(json.loads(raw) if raw else [])
        except ValueError:
            ps = []
        keep[str(int(mid))] = {p[k] for p in ps for k in ("f", "t") if p.get(k)}
    moved = 0
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        names = keep.get(d.name)
        for f in sorted(d.iterdir()):
            if f.is_file() and (names is None or f.name not in names):
                to = dest / d.name / f.name
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(to))
                moved += 1
        try:
            if names is None and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    return moved
