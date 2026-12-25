"""ที่เก็บกุญแจ API และค่าที่เลือกของผู้ช่วย AI — ไฟล์เดียวในโฟลเดอร์ข้อมูลของเครื่องนี้ (ai_key.json)

ไม่เก็บในฐานข้อมูล rrs.db: ฐานข้อมูลถูกคัดลอกไปกับไฟล์สำรองทุกชุด ถูกกู้คืนข้ามเครื่อง เป็นข้อมูลตั้งต้นใน git
และถูกแพ็กไปกับตัวโปรแกรม · ไฟล์นี้ไม่อยู่ในไฟล์สำรอง ไม่ถูกส่งออก ไม่ถูกแพ็ก และถูกกันไว้ใน .gitignore
(ผู้ที่บีบอัดโฟลเดอร์ข้อมูลทั้งโฟลเดอร์ด้วยมือจะได้ไฟล์นี้ติดไปด้วย — คู่มือบอกไว้)

บน Windows กุญแจถูกเข้ารหัสด้วย DPAPI ของระบบ (ผูกกับบัญชีผู้ใช้ Windows บนเครื่องนี้ คัดลอกไฟล์ไปเครื่องอื่นจะอ่านไม่ได้)
ระบบอื่นเก็บเป็นข้อความในไฟล์ที่ตั้งสิทธิ์ให้อ่านได้เฉพาะเจ้าของ (600)
กุญแจไม่ถูกส่งกลับให้หน้าจอ ไม่ถูกพิมพ์ลง log และไม่อยู่ในข้อความผิดพลาดใด ๆ
"""
from __future__ import annotations

import base64
import json
import os
import sys
import threading
from pathlib import Path

from ..db import repo

NAME = "ai_key.json"
MAX_KEY = 400
_LOCK = threading.Lock()     # อ่าน–แก้–เขียนไฟล์ทีละคำขอ (เซิร์ฟเวอร์รับคำขอหลายเธรด)


def path() -> Path:
    # อ่าน DATA_DIR ทุกครั้ง (ชุดทดสอบเปลี่ยนโฟลเดอร์ข้อมูลระหว่างรัน)
    return repo.DATA_DIR / NAME


def _load() -> dict:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    # สร้างด้วยสิทธิ์ 600 ตั้งแต่แรก (ไม่มีช่วงที่คนอื่นในเครื่องอ่านได้) · Windows ไม่ใช้ค่าสิทธิ์นี้ (กุญแจเข้ารหัสอยู่แล้ว)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(d, ensure_ascii=False, indent=1))
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, p)


# ---------- DPAPI (Windows) ----------

def _dpapi(data: bytes, protect: bool) -> bytes:
    """เข้ารหัส/ถอดรหัสด้วย CryptProtectData / CryptUnprotectData ของ Windows (ไม่มีหน้าต่างถาม)"""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    ui_forbidden = 0x1
    if not fn(ctypes.byref(src), None, None, None, None, ui_forbidden, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "DPAPI")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


# ---------- กุญแจ ----------

def key_check(key) -> str:
    """ตรวจรูปแบบกุญแจที่ผู้ใช้วาง คืนกุญแจที่ตัดช่องว่างหัวท้ายแล้ว · ยก ValueError เป็นข้อความไทย (ไม่มีตัวกุญแจในข้อความ)"""
    if not isinstance(key, str):
        raise ValueError("กุญแจ API ต้องเป็นข้อความ")
    key = key.strip()
    if not key:
        raise ValueError("ยังไม่ได้ใส่กุญแจ API")
    if len(key) > MAX_KEY:
        raise ValueError("กุญแจ API ยาวผิดปกติ — ตรวจว่าวางมาเฉพาะตัวกุญแจ")
    if any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ValueError("กุญแจ API มีช่องว่าง ขึ้นบรรทัดใหม่ หรืออักขระที่ไม่ใช่ตัวอักษรอังกฤษ/ตัวเลข — วางใหม่อีกครั้ง")
    return key


def key_set(key: str) -> None:
    """บันทึกกุญแจ (เขียนทับของเดิม) · บน Windows เข้ารหัสไม่ได้ = ไม่บันทึก (ไม่ถอยไปเก็บเป็นข้อความเปล่า)"""
    key = key_check(key)
    sealed = base64.b64encode(_dpapi(key.encode("ascii"), True)).decode("ascii") if sys.platform == "win32" else None
    with _LOCK:
        d = _load()
        d.pop("key", None)
        d.pop("key_dpapi", None)
        if sealed is not None:
            d["key_dpapi"] = sealed
        else:
            d["key"] = key
        d["key_tail"] = key[-4:]
        d["key_at"] = repo.now()
        _save(d)


def key_clear() -> None:
    with _LOCK:
        d = _load()
        for k in ("key", "key_dpapi", "key_tail", "key_at"):
            d.pop(k, None)
        if d:
            _save(d)
        else:
            try:
                path().unlink()
            except OSError:
                pass


def key() -> str:
    """กุญแจที่บันทึกไว้ หรือ "" ถ้าไม่มี/อ่านไม่ได้ (เช่นไฟล์ถูกคัดลอกมาจากเครื่องหรือบัญชีอื่น)"""
    d = _load()
    try:
        if d.get("key_dpapi"):
            if sys.platform != "win32":
                return ""
            return _dpapi(base64.b64decode(d["key_dpapi"]), False).decode("ascii")
        k = d.get("key")
        return k if isinstance(k, str) else ""
    except (OSError, ValueError, UnicodeError):
        return ""


def key_info() -> dict:
    """สิ่งที่บอกหน้าจอได้เกี่ยวกับกุญแจที่บันทึกไว้: มีหรือไม่ · สี่ตัวท้าย · อ่านได้หรือไม่ (ไม่มีตัวกุญแจ)"""
    d = _load()
    stored = bool(d.get("key_dpapi") or d.get("key"))
    return {"stored": stored, "readable": bool(key()) if stored else False,
            "tail": str(d.get("key_tail") or "")[-4:] if stored else ""}


# ---------- ค่าที่เลือก (ไม่เป็นความลับ) ----------

def prefs() -> dict:
    d = _load()
    return {"model": d.get("model") if isinstance(d.get("model"), str) else "",
            "effort": d.get("effort") if isinstance(d.get("effort"), str) else ""}


def prefs_set(model=None, effort=None) -> None:
    with _LOCK:
        d = _load()
        if model is not None:
            d["model"] = model
        if effort is not None:
            d["effort"] = effort
        _save(d)
