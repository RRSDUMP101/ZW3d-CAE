"""RRS CAE — เซิร์ฟเวอร์และ REST API

เซิร์ฟเวอร์ใช้ไลบรารีมาตรฐานของ Python ล้วน
dependency ภายนอกมีแค่ numpy (ตัวแก้ RRS FEA) และ pdfplumber (อ่านใบเซอร์ PDF)

รัน:  python -m rrs_cae.main
"""
from __future__ import annotations

import io
import json
import mimetypes
import re
import shutil
import socket
import subprocess
import sys
import time
import threading
import urllib.request
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import BUILD, __version__
from .calc import chemistry
from .db import repo
from .export import files as ex
from .export import zw3d as zx
from . import service
from . import system
from . import ai

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
HOST, PORT = "127.0.0.1", 8742


class Server(ThreadingHTTPServer):
    # บน Windows SO_REUSEADDR ยอมให้สองโปรแกรมจับพอร์ตเดียวกันได้ ต้องปิดไว้จึงรู้ว่าเปิดซ้ำ
    allow_reuse_address = sys.platform != "win32"


CON = None
SRV = None
LOCK = threading.Lock()
# งานคำนวณ FE (วิเคราะห์ บรรทุกสูงสุด ตรวจด้วย CalculiX) ทีละงาน — แยกจาก LOCK ของฐานข้อมูล
# ระหว่างคำนวณหน้าจออื่น (ทะเบียน ใบเซอร์ สถานะ) ยังใช้งานได้ และสองงานไม่แย่งหน่วยความจำกัน
FEA_LOCK = threading.Lock()


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


# รุ่น 2.70: ตรวจค่าที่จะเขียนลงทะเบียนก่อนเขียน — ค่าที่ผิดชนิดเคยถูกบันทึกแล้วทำให้หน้าหลักเปิดไม่ได้อีกเลย
MAX_JSON = 64 * 1024 * 1024      # เนื้อคำขอ JSON ทั่วไป (งานที่ส่งออกพร้อมภาพ ≈ ไม่กี่ MB)
MAX_TEXT = 4000                  # ความยาวข้อความหนึ่งช่องในทะเบียน
BIG = 1e12


def _finite(o) -> bool:
    """จริง = ไม่มีตัวเลขที่ไม่ใช่จำนวนจริงปกติ (NaN · Infinity · ใหญ่เกิน) อยู่ในข้อมูล"""
    stack = [o]
    while stack:
        v = stack.pop()
        if isinstance(v, bool):
            continue
        if isinstance(v, float):
            if v != v or abs(v) > 1e300:
                return False
        elif isinstance(v, int):
            if abs(v) > 10 ** 18:
                return False
        elif isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, (list, tuple)):
            stack.extend(v)
    return True


def _no_nan(o):
    """สำเนาที่แทน NaN/Infinity ด้วย None — เบราว์เซอร์อ่าน JSON ที่มีค่าพวกนี้ไม่ได้ทั้งก้อน"""
    if isinstance(o, float):
        return o if o == o and abs(o) != float("inf") else None
    if isinstance(o, dict):
        return {k: _no_nan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_no_nan(v) for v in o]
    return o


def _fields(body: dict, nums: dict, texts: tuple = (), free: tuple = ()) -> dict:
    """ตรวจค่าของช่องในทะเบียนก่อนเขียน คืนสำเนาที่แปลงตัวเลขแล้ว

    nums = {ช่อง: (ชื่อไทย, ต่ำสุด, สูงสุด, ยอมให้ว่าง)} — ต่ำสุดเป็น tuple (ค่า,) = ต้องมากกว่าค่านั้น
    texts = ช่องข้อความ · free = ช่องที่เก็บเป็นชุดข้อมูล ไม่ตรวจชนิด"""
    out = dict(body)
    for k, (th, lo, hi, blank) in nums.items():
        if k not in body:
            continue
        v = body[k]
        if v is None or (isinstance(v, str) and not v.strip()):
            if blank:
                out[k] = None
                continue
            raise ApiError(f"ยังไม่ได้กรอก{th}")
        try:
            if isinstance(v, bool):
                raise ValueError
            x = float(str(v).replace(",", "")) if isinstance(v, str) else float(v)
        except (TypeError, ValueError, OverflowError):
            raise ApiError(f"{th}ต้องเป็นตัวเลข (ได้ '{str(v)[:30]}')") from None
        strict = isinstance(lo, tuple)
        low = lo[0] if strict else lo
        if x != x or abs(x) > BIG or x > hi or (x <= low if strict else x < low):
            rng = (f"มากกว่า {low:g}" if strict else f"ไม่น้อยกว่า {low:g}") + f" และไม่เกิน {hi:g}"
            raise ApiError(f"{th}ต้อง{rng} (ได้ {str(v)[:30]})")
        out[k] = x
    for k in texts:
        v = body.get(k)
        if v is None:
            continue
        if isinstance(v, (dict, list)):
            raise ApiError(f"ค่าของช่อง {k} ต้องเป็นข้อความ")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = out[k] = str(v)
        if not isinstance(v, str) or len(v) > MAX_TEXT:
            raise ApiError(f"ข้อความในช่อง {k} ยาวเกิน {MAX_TEXT:,} ตัวอักษร หรือไม่ใช่ข้อความ")
    known = set(nums) | set(texts) | set(free)
    for k, v in body.items():
        if k not in known and isinstance(v, (dict, list)):
            raise ApiError(f"ค่าของช่อง {k} ต้องเป็นตัวเลขหรือข้อความ")
        if k not in known and isinstance(v, str) and len(v) > MAX_TEXT:
            raise ApiError(f"ข้อความในช่อง {k} ยาวเกิน {MAX_TEXT:,} ตัวอักษร")
    return out


def _qnum(q, key: str, default, th: str, lo: float, hi: float) -> float:
    """ตัวเลขจากที่อยู่คำขอ (?thk=…) — ผิดชนิดหรือนอกช่วงแจ้งเป็นภาษาไทย"""
    v = q.get(key, [default])[0]
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ApiError(f"{th}ต้องเป็นตัวเลข (ได้ '{str(v)[:30]}')") from None
    if x != x or not lo < x <= hi:
        raise ApiError(f"{th}ต้องมากกว่า {lo:g} และไม่เกิน {hi:g}")
    return x


# --------------------------------------------------------------- routes
def api_state(_q, _b):
    st = service.design_state(CON)
    hs = service.heats(CON)
    lo = min((h for h in hs if h.get("ys")), key=lambda h: h["ys"], default=None)
    return {
        "body": st["body"], "load": st["load"], "grade": st["grade"],
        "materials": st["materials"], "df_mat": st["df_mat"],
        "thk": st["thk"], "span": st["span"], "eval": st["eval"],
        "heat_count": len(hs),
        "lowest": {"heat_no": lo["heat_no"], "ys": lo["ys"]} if lo else None,
        "grades": [g["name"] for g in repo.grades_all(CON)],
        "zw3d_last": _zw3d_last(),
        "version": __version__,
        "build": BUILD,
        "page_age": _page_age(),
    }


# รุ่น 2.69: หน้าเว็บที่เปิดอยู่ส่งสัญญาณมาเป็นระยะ — เปิดโปรแกรมซ้ำขณะที่ยังมีหน้าเปิดอยู่ จะไม่เปิดแท็บใหม่ซ้อน
PAGES: dict = {}             # รหัสของแท็บ → เวลาที่ส่งสัญญาณล่าสุด
PAGES_LOCK = threading.Lock()   # หลายแท็บส่งสัญญาณพร้อมกันได้ (เคยเกิด dictionary changed size during iteration)
PAGE_LIVE = 75.0             # วินาที: แท็บที่เงียบเกินนี้ถือว่าปิดไปแล้ว (แท็บเบื้องหลังถูกเบราว์เซอร์หน่วงตัวจับเวลาได้ถึง 1 นาที)
RAISE = {"n": 0}             # นับครั้งที่มีการเปิดโปรแกรมซ้ำ ให้หน้าที่เปิดอยู่บอกผู้ใช้ว่าอยู่แท็บไหน


def _page_age() -> float | None:
    """วินาทีตั้งแต่หน้าเว็บส่งสัญญาณล่าสุด — None = ไม่มีหน้าเปิดอยู่"""
    now = time.time()
    with PAGES_LOCK:
        for k in [k for k, t in PAGES.items() if now - t > 10 * PAGE_LIVE]:
            PAGES.pop(k, None)
        return round(now - max(PAGES.values()), 1) if PAGES else None


def api_alive(q, _b):
    tab = (q.get("tab", [""])[0] or "")[:40]
    if tab:
        with PAGES_LOCK:
            if q.get("bye", [""])[0]:
                PAGES.pop(tab, None)
            elif tab in PAGES or len(PAGES) < 200:
                PAGES[tab] = time.time()
    return {"raise": RAISE["n"]}


def api_raise(_q, _b):
    RAISE["n"] += 1
    return {"raise": RAISE["n"], "page_age": _page_age()}


HEAT_NUM = ("mass_kg c si mn p s cr mo ni al als b cu n nb ti v ce_cert pcm_cert ys ts el").split()
CERT_NUM = ("thk width spec_ys_min spec_ts_min spec_ts_max spec_el_min").split()


def api_heats(_q, _b):
    return {"heats": service.heats(CON)}


def api_heat_save(_q, body):
    cert_in = body.get("cert") or {}
    heat_in = body.get("heat") or {}
    if not heat_in.get("heat_no"):
        raise ApiError("ต้องระบุ Heat No.")
    if not cert_in.get("cert_no"):
        raise ApiError("ต้องระบุเลขที่ใบเซอร์")
    if not isinstance(cert_in, dict) or not isinstance(heat_in, dict):
        raise ApiError("ข้อมูลใบเซอร์ไม่ถูกรูปแบบ")
    heat_in = _fields(heat_in, {k: (f"ค่า {k} ของ Heat ", 0, 1e7, True) for k in HEAT_NUM},
                      ("heat_no", "sample_no", "note"), repo.JSON_FIELDS)
    cert_in = _fields(cert_in, {k: (f"ค่า {k} ของใบเซอร์ ", 0, 1e7, True) for k in CERT_NUM},
                      ("cert_no", "cert_date", "standard", "grade_name", "order_no", "do_no", "seller", "mill"))
    if cert_in.get("grade_name") and not repo.grade_get(CON, cert_in["grade_name"]):
        raise ApiError(f"ยังไม่รู้จักเกรด {cert_in['grade_name']} ในตารางค่ามาตรฐาน")
    cert_in.setdefault("source", "manual")
    cid = repo.cert_upsert(CON, cert_in)
    hid, created = repo.heat_upsert(CON, cid, heat_in)
    CON.commit()
    return {"id": hid, "created": created}


def api_heat_delete(q, _b):
    repo.heat_delete(CON, _id(q.get("id", [""])[0], "Heat"))
    CON.commit()
    return {"ok": True}


BODY_NUM = {"len_mm": ("ความยาวกระบะ (มม.) ", (0,), 30000, False), "wid_mm": ("ความกว้างกระบะ (มม.) ", (0,), 6000, False),
            "ht_mm": ("ความสูงกระบะ (มม.) ", 0, 6000, False),
            "payload_kg": ("น้ำหนักบรรทุก (กก.) ", (0,), 200000, False),
            "df": ("ตัวคูณออกแบบ ", (0,), 20, False), "design_thk": ("ความหนาแผ่น (มม.) ", (0,), 100, False),
            "design_span": ("ระยะคาน (มม.) ", (0,), 5000, False)}


def api_body_save(_q, body):
    body = _fields(body, BODY_NUM, ("name", "cargo_key"))
    b = repo.body_update(CON, body)
    try:                                     # คำนวณให้ผ่านก่อนจึงบันทึก — ค่าที่คำนวณไม่ได้ต้องไม่ค้างในทะเบียน
        load = service.design_state(CON)["load"]
    except (ValueError, KeyError, ZeroDivisionError, TypeError) as e:
        CON.rollback()
        raise ApiError("บันทึกไม่ได้ — ค่าขนาดกระบะหรือชนิดของบรรทุกคำนวณไม่ได้ ตรวจค่าที่กรอก") from e
    CON.commit()
    return {"body": b, "load": load}


def api_matrix(q, _b):
    st = service.design_state(CON)
    thk = _qnum(q, "thk", st["thk"], "ความหนาแผ่น (มม.) ", 0, 200)
    span = _qnum(q, "span", st["span"], "ระยะคาน (มม.) ", 0, 10000)
    return service.matrix_for(CON, thk, span)


def api_materials(_q, _b):
    st = service.design_state(CON)
    gname = st["grade"]["name"]
    return {"materials": service.ensure_materials(CON, gname, st["df_mat"]),
            "grades": repo.grades_all(CON)}


def api_material_save(_q, body):
    body = _fields(body, {"df_mat": ("ตัวคูณวัสดุ ", (0,), 20, True), "heat_id": ("เลขที่ Heat ", 0, 1e15, True)},
                   ("name", "grade_name", "src", "note"))
    if not body.get("name"):
        raise ApiError("ต้องระบุชื่อการ์ดวัสดุ")
    if body.get("df_mat") is None:
        body.pop("df_mat", None)
    if body.get("heat_id") is not None:
        body["heat_id"] = int(body["heat_id"])
    if not repo.grade_get(CON, body.get("grade_name")):
        raise ApiError(f"ยังไม่รู้จักเกรด {body.get('grade_name')} ในตารางค่ามาตรฐาน")
    mid = repo.material_upsert(CON, body)
    CON.commit()
    return {"id": mid}


def api_material_delete(q, _b):
    mid = _id(q.get("id", [""])[0], "การ์ดวัสดุ")
    if CON.execute("SELECT 1 FROM study WHERE material_id=? LIMIT 1", (mid,)).fetchone():
        raise ApiError("ลบไม่ได้ — การ์ดวัสดุนี้ยังถูกใช้ในงานวิเคราะห์ (Study) ลบหรือเปลี่ยนวัสดุของงานนั้นก่อน")
    repo.material_delete(CON, mid)
    CON.commit()
    return {"ok": True}


def api_studies(_q, _b):
    return {"studies": repo.studies_all(CON)}


def api_study_create(_q, body):
    st = service.design_state(CON)
    ev = st["eval"]
    sel = st["load"]["selected"]
    mats = st["materials"]
    primary = next((m for m in mats if m["src"] == "STD"), None)
    thk, span = st["thk"], st["span"]
    heat_ids = [h["id"] for h in repo.heats_all(CON)
                if h.get("thk") is not None and abs(h["thk"] - thk) < 0.01]
    sid = repo.study_create(CON, {
        "name": body.get("name") or ex.study_name(thk, span),
        "part": body.get("part") or "พื้นกระบะ",
        "so_no": body.get("so_no"), "customer": body.get("customer"),
        "material_id": primary["id"] if primary else None,
        "body_id": st["body"]["id"],
        "thk": thk, "span": span, "pressure": sel["p_design"],
        "cargo_name": sel["name"], "allow_mpa": ev["allow"],
        "exp_lo": ev["stress_lo"], "exp_hi": ev["stress_hi"],
        "defl_lo": ev["defl_lo"], "defl_hi": ev["defl_hi"],
        "z3_file": body.get("z3_file"), "note": body.get("note"),
    }, heat_ids)
    CON.commit()
    return {"id": sid}


STUDY_NUM = ("material_id body_id thk span pressure allow_mpa exp_lo exp_hi defl_lo defl_hi "
             "fos_actual stress_actual").split()


def api_study_patch(_q, body):
    sid = _id(body.pop("id", None), "งานวิเคราะห์")
    if not sid:
        raise ApiError("ไม่ได้ระบุเลขที่งานวิเคราะห์")
    body = _fields(body, {k: (f"ค่า {k} ", -BIG, BIG, True) for k in STUDY_NUM},
                   ("name", "part", "so_no", "customer", "cargo_name", "z3_file", "note"))
    repo.study_patch(CON, sid, body)
    CON.commit()
    return {"ok": True}


def api_study_delete(q, _b):
    repo.study_delete(CON, _id(q.get("id", [""])[0], "งานวิเคราะห์"))
    CON.commit()
    return {"ok": True}


def _export_payload(kind: str):
    st = service.design_state(CON)
    gm = service.grade_map(CON)
    mats = st["materials"]
    hs = repo.heats_all(CON)
    if kind == "material":
        return ex.material_csv(mats, gm)
    if kind == "certs":
        return ex.certs_csv(service.heats(CON))
    if kind == "trace":
        return ex.traceability_csv(repo.studies_all(CON))
    if kind == "loadcase":
        primary = next((m for m in mats if m["src"] == "STD"), mats[0])
        return ex.loadcase_json(st["body"], st["grade"], primary,
                                st["thk"], st["span"], st["df_mat"])
    if kind == "setup":
        return ex.setup_md(st["body"], st["grade"], mats,
                           st["thk"], st["span"], st["df_mat"], hs)
    if kind == "zw3d":
        try:
            return zx.INI_NAME, zx.ini_text(_zw3d_package())
        except ValueError as e:
            raise ApiError(f"สร้างแพ็กเกจ ZW3D ไม่ได้: {e}")
    raise ApiError(f"ไม่รู้จักชนิดไฟล์ {kind}", 404)


def api_export_all(_q, body):
    """เขียนไฟล์ทั้งชุดลงโฟลเดอร์ชื่อเดียวกับ Study"""
    st = service.design_state(CON)
    name = ex.study_name(st["thk"], st["span"])
    target = Path(body.get("dir") or (repo.DATA_DIR / "exports")) / name
    target.mkdir(parents=True, exist_ok=True)
    written = []
    warnings = []
    for kind in ("material", "setup", "loadcase", "trace", "certs", "zw3d"):
        try:
            fname, content = _export_payload(kind)
        except ApiError as e:
            warnings.append(e.msg)
            continue
        # INI ของ add-on ต้องเป็น ASCII ไม่มี BOM ส่วนไฟล์อื่นเป็น UTF-8
        (target / fname).write_text(content, encoding="ascii" if kind == "zw3d" else "utf-8",
                                    newline="")
        written.append(fname)
    return {"dir": str(target), "files": written, "warnings": warnings}


# ------------------------------------------------------- ZW3D WuKong 2027
ADDON_DIR = HERE / "zw3d_addon"


def _zw3d_package():
    return zx.package(service.design_state(CON), service.grade_map(CON))


def _zw3d_last():
    rows = repo.zw3d_reports(CON, 1)
    if not rows:
        return None
    r = rows[0]
    res = r["result"]
    return {"id": r["id"], "ok": bool(r["ok"]), "study": r["study_name"],
            "zw3d_file": r["zw3d_file"], "created_at": r["created_at"],
            "failed": [c["label"] for c in res.get("checks", []) if c.get("ok") is False]}


def api_zw3d_package(_q, _b):
    pkg = _zw3d_package()
    try:
        ini, err = zx.ini_text(pkg), None
    except ValueError as e:
        ini, err = None, str(e)
    return {"package": pkg, "ini": ini, "error": err, "ini_name": zx.INI_NAME,
            "report_name": zx.REPORT_NAME, "last": _zw3d_last()}


def api_zw3d_report(_q, body):
    text = body.get("text") or ""
    if not text.strip():
        raise ApiError("ไม่มีข้อความรายงาน")
    if len(text) > 1_000_000:
        raise ApiError("ไฟล์รายงานใหญ่เกินไป")
    try:
        result = zx.evaluate_report(text, _zw3d_package())
    except ValueError as e:
        raise ApiError(str(e))
    rid = repo.zw3d_report_add(CON, result, text)
    CON.commit()
    return {"id": rid, **result}


def api_zw3d_reports(_q, _b):
    return {"reports": repo.zw3d_reports(CON)}


def api_zw3d_report_delete(q, _b):
    repo.zw3d_report_delete(CON, _id(q.get("id", [""])[0], "รายงาน"))
    CON.commit()
    return {"ok": True}


def zw3d_addon_zip() -> bytes:
    """ซอร์สโค้ด add-on ทั้งโฟลเดอร์เป็น zip สำหรับดาวน์โหลด"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(ADDON_DIR.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, Path("RRSZW3D") / f.relative_to(ADDON_DIR))
    return buf.getvalue()


def api_import_pdf(_q, body):
    src = Path(body.get("path", "")).expanduser()
    if not src.is_file():
        raise ApiError(f"ไม่พบไฟล์ {src}", 404)
    try:
        with open(src, "rb") as f:
            head = f.read(5)
    except OSError as e:
        raise ApiError(f"เปิดไฟล์ {src} ไม่ได้ ({type(e).__name__})") from e
    if not head.startswith(b"%PDF"):
        raise ApiError("ไฟล์ที่เลือกไม่ใช่ PDF")
    repo.CERT_DIR.mkdir(parents=True, exist_ok=True)
    if src.resolve().parent == repo.CERT_DIR.resolve():
        return _pdf_read(src, False)
    dest = _pdf_dest(src.stem, src.read_bytes())
    new = not dest.exists()
    if new:
        shutil.copy2(src, dest)
    return _pdf_read(dest, new)


def _pdf_dest(stem: str, data: bytes) -> Path:
    """ที่เก็บไฟล์ใบเซอร์ — ชื่อซ้ำแต่เนื้อไฟล์ต่างกันได้ชื่อใหม่ (_2, _3 …) ไม่ทับไฟล์ต้นฉบับของใบเซอร์อื่น (รุ่น 2.70)"""
    stem = re.sub(r"[^\w.\-]", "_", stem, flags=re.UNICODE)[:120] or "upload"
    for i in range(1, 1000):
        dest = repo.CERT_DIR / (f"{stem}.pdf" if i == 1 else f"{stem}_{i}.pdf")
        if not dest.exists() or (dest.stat().st_size == len(data) and dest.read_bytes() == data):
            return dest
    raise ApiError("มีไฟล์ชื่อนี้มากเกินไป เปลี่ยนชื่อไฟล์แล้วลองใหม่")


def _pdf_read(dest: Path, new: bool) -> dict:
    """อ่านใบเซอร์จากไฟล์ที่เก็บแล้ว — อ่านไม่ออกให้ลบไฟล์ที่เพิ่งเก็บ และบอกเป็นภาษาไทย"""
    try:
        return service.import_pdf(CON, str(dest), store_as=str(dest))
    except ApiError:
        raise
    except Exception as e:                           # noqa: BLE001 — ตัวอ่าน PDF โยนความผิดพลาดได้หลายชนิด
        CON.rollback()
        if new:
            dest.unlink(missing_ok=True)
        raise ApiError("อ่านไฟล์ PDF นี้ไม่ได้ — ไฟล์อาจเสียหาย ถูกล็อกรหัส หรือไม่ใช่ใบเซอร์ที่โปรแกรมรู้จัก "
                       f"({type(e).__name__}) ลองเปิดไฟล์ดูก่อน หรือกรอกค่าด้วยมือ") from e


MAX_UPLOAD = 25 * 1024 * 1024


def api_upload_pdf(name: str, data: bytes):
    """รับไฟล์ PDF ที่ลากวางจากเบราว์เซอร์ — เก็บลง data/certs แล้วอ่านเหมือน import-pdf"""
    if not data.startswith(b"%PDF"):
        raise ApiError("ไฟล์ที่ส่งมาไม่ใช่ PDF")
    repo.CERT_DIR.mkdir(parents=True, exist_ok=True)
    dest = _pdf_dest(Path(str(name)).stem, data)
    new = not dest.exists()
    if new:
        dest.write_bytes(data)
    return _pdf_read(dest, new)


# ------------------------------------------------------------ RRS FEA
MEM_MSG = ("หน่วยความจำเครื่องไม่พอสำหรับ Mesh ขนาดนี้ — เพิ่มขนาด Mesh (เช่น 50 มม.) แล้วคำนวณใหม่ "
           "หรือปิดโปรแกรมอื่นที่ใช้หน่วยความจำมาก")


def _fea_msg(e: Exception) -> str | None:
    """ข้อความภาษาไทยที่บอกผู้ใช้ว่าต้องแก้อะไร — None = ไม่ใช่ความผิดพลาดจากค่าที่กรอก"""
    if isinstance(e, MemoryError):
        return MEM_MSG
    if isinstance(e, ValueError):
        s = str(e)
        if s.startswith("could not convert"):                 # float('abc') ที่ยังหลุดการตรวจในฟอร์ม
            return "ค่าที่กรอกต้องเป็นตัวเลข: " + s.split(":", 1)[-1].strip()
        if not any("\u0e00" <= c <= "\u0e7f" for c in s):     # ข้อความของ Python เอง (invalid literal … / cannot convert float NaN …)
            return f"ค่าที่กรอกไม่ถูกต้อง — ต้องเป็นตัวเลขปกติ ไม่ว่าง และไม่ใหญ่เกินจริง ({s[:80]})"
        return s
    if isinstance(e, OverflowError):
        return "ตัวเลขที่กรอกใหญ่เกินไป — ตรวจหน่วยของค่าที่กรอก (มม. · กก.)"
    if isinstance(e, KeyError):
        k = e.args[0] if e.args else ""
        if isinstance(k, str):
            return f"ค่าที่กรอกไม่ครบ: '{k}'"
        return "ค่าที่กรอกไม่ถูกต้อง — ตำแหน่งที่กรอกอาจอยู่นอกพื้นหรือนอกช่วงคานยาว ตรวจตำแหน่งในฟอร์ม"
    if isinstance(e, TypeError) and "serializable" in str(e):     # ผลมีค่าที่เก็บไม่ได้ — ไม่ใช่ความผิดของค่าที่กรอก
        return "คำนวณเสร็จแต่เก็บผลไม่ได้ (ข้อผิดพลาดภายในโปรแกรม ไม่ใช่ค่าที่กรอก) — แจ้งผู้ดูแลพร้อมแบบและผลวัดนี้"
    if isinstance(e, (ZeroDivisionError, IndexError, TypeError)):
        return ("ค่าที่กรอกไม่ถูกต้อง — ตรวจว่าระยะ ขนาด และน้ำหนักเป็นตัวเลขที่มากกว่าศูนย์ "
                "และตำแหน่งทั้งหมดอยู่บนพื้น")
    return None


def _fea_error(fn):
    try:
        return fn()
    except (ValueError, KeyError, ZeroDivisionError, IndexError, TypeError, MemoryError, OverflowError) as e:
        raise ApiError(_fea_msg(e), 507 if isinstance(e, MemoryError) else 400) from e


def _fea_job(fn):
    """งานคำนวณ FE: ทีละงาน (FEA_LOCK) และไม่ถือ LOCK ของฐานข้อมูลระหว่างคำนวณ — ส่วนที่อ่าน/เขียนฐานข้อมูลถือ LOCK เอง"""
    with FEA_LOCK:
        return _fea_error(fn)


def api_fea_defaults(q, _b):
    from .fea import sections as fs
    kind = q.get("kind", ["dump"])[0]
    stock = _fea_error(lambda: service.fea_stock(CON)["stock"])
    spec = _fea_error(lambda: service._fea_body().normalize({"kind": kind}))
    # แบบใหม่จากค่าตั้งต้นที่เป็นตัวอย่าง (ดั้มพ์): ติดรายการ "ค่าตัวอย่าง" จนกว่าผู้ใช้จะแก้หรือยืนยันแต่ละเรื่อง
    # ใส่ที่นี่เท่านั้น ไม่ใส่ใน body.defaults() — normalize เติมค่าตั้งต้นให้ทุกแบบ รายการจะกลับมาหลังผู้ใช้ยืนยันแล้ว
    ex = service._fea_body().EXAMPLE_ASSUMED.get(kind)
    if ex:
        spec["assumed"] = [dict(a) for a in ex]
    return {"spec": spec,
            "materials": _fea_error(lambda: service.fea_materials(CON)),
            "section_kinds": fs.KIND_LABEL, "vehicles": repo.vehicles_all(CON),
            "stock_grades": stock["grades"],
            "stock": {"plates": stock["plates"], "tubes": [{"sec": t, "label": fs.describe(t)["label"]} for t in stock["tubes"]]}}


JOBS: dict = {}              # งานคำนวณที่รันเบื้องหลัง: id → {done, progress, result, error, cancel, cancelled}


def _job_start(work, text: str = "เริ่มคำนวณ", once: bool = False) -> dict:
    """รันงานคำนวณเบื้องหลัง (ทีละงานใต้ FEA_LOCK) ให้หน้าจอถามความคืบหน้าได้ที่ /api/fea/job

    work(แจ้ง): ฟังก์ชันงาน รับฟังก์ชัน แจ้ง(dict ความคืบหน้า) · once = ลบงานทิ้งทันทีที่ส่งผลให้หน้าจอแล้ว
    (ผลวิเคราะห์มีข้อมูล Mesh หลาย MB ไม่เก็บค้างในหน่วยความจำ)

    ยกเลิกได้ (รุ่น 2.73): /api/fea/job/cancel ตั้ง job["cancel"] — ตัวคำนวณหยุดที่จุดพักถัดไป (fea.cancel.check)
    งานจบด้วย cancelled = True ไม่มีผล ไม่มีอะไรถูกบันทึก · งานที่รอคิวอยู่ถูกยกเลิกได้ทันที"""
    from .fea import cancel
    jid = f"{int(time.time() * 1000):x}{len(JOBS):x}"
    job = JOBS[jid] = {"done": False, "progress": {"text": text, "runs": 0, "pct": 0.0}, "result": None, "error": None,
                       "t0": time.time(), "once": once, "cancel": False, "cancelled": False}
    for old in [k for k, v in JOBS.items() if v["done"] and time.time() - v["t0"] > 3600]:
        JOBS.pop(old, None)

    def tell(p):
        cancel.check()                               # ทุกครั้งที่ตัวคำนวณแจ้งความคืบหน้า = จุดพักที่ยกเลิกได้
        job["progress"] = p

    def run():
        cancel.watch(lambda: job["cancel"])
        try:
            if not FEA_LOCK.acquire(blocking=False):
                job["progress"] = {"text": "รอคิว — มีงานคำนวณอื่นอยู่ (คำนวณทีละงาน)", "runs": 0, "pct": 0.0}
                while not FEA_LOCK.acquire(timeout=0.2):
                    cancel.check()
            try:
                cancel.check()
                job["result"] = work(tell)
            finally:
                FEA_LOCK.release()
        except cancel.Cancelled:
            job["cancelled"] = True
        except ApiError as e:
            job["error"] = str(e)
        except (ValueError, KeyError, ZeroDivisionError, IndexError, TypeError, MemoryError, OverflowError) as e:
            job["error"] = _fea_msg(e)
        except Exception as e:                       # noqa: BLE001 — งานเบื้องหลังต้องรายงานทุกความผิดพลาดกลับหน้าจอ
            job["error"] = f"คำนวณไม่สำเร็จ: {e}"
        job["done"] = True
    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def _pct(tell):
    """แปลง progress(ร้อยละ, ข้อความ, ร้อยละเมื่อจบขั้น) ของตัวคำนวณ เป็น dict ที่หน้าต่างสถานะอ่าน"""
    return lambda pct, text, to=None: tell({"pct": round(float(pct), 1), "text": text,
                                            "to": round(float(to if to is not None else pct), 1)})


def _fea_do(body, fn, text: str):
    """งานคำนวณของหน้าวิเคราะห์: body.job จริง = รันเบื้องหลังพร้อมความคืบหน้าเป็นร้อยละ (หน้าต่างสถานะ รุ่น 2.16)
    ไม่ส่ง job = คำนวณแล้วตอบทันทีเหมือนเดิม (ส่วนเสริม ZW3D และโปรแกรมอื่นที่เรียก API)"""
    if body.get("job"):
        return _job_start(lambda tell: fn(_pct(tell)), text, once=True)
    return _fea_job(lambda: fn(None))


def api_fea_run(_q, body):
    mid = body.get("id")
    return _fea_do(body, lambda pr: service.fea_run(CON, body.get("spec") or {}, int(mid) if mid else None,
                                                    bool(body.get("save")), body.get("detail", True), db=LOCK,
                                                    progress=pr, workorder=body.get("workorder")), "เตรียมข้อมูลแบบ")


def api_fea_capacity(_q, body):
    return _fea_do(body, lambda pr: service.fea_capacity(CON, body.get("spec") or {}, db=LOCK, progress=pr),
                   "เริ่มหาน้ำหนักบรรทุกสูงสุด")


def api_fea_mount(_q, body):
    return _fea_job(lambda: service.fea_mount(CON, body.get("spec") or {}, body.get("opts"), db=LOCK))


def api_fea_proposal(_q, body):
    return _fea_do(body, lambda pr: service.fea_proposal(CON, body.get("spec") or {}, db=LOCK, progress=pr),
                   "เริ่มคำนวณข้อเสนอทางเลือก")


def api_fea_advise(_q, body):
    """แก้แบบด้วยเหล็กในสต็อก — รันเบื้องหลัง (หลายสิบรอบคำนวณ) ให้หน้าจอถามความคืบหน้าได้ · wait = รอผลในคำขอเดียว"""
    with LOCK:                             # อ่านฐานข้อมูล (สต็อก วัสดุ) แล้วปล่อย — คำนวณนอก LOCK ทีละงานใต้ FEA_LOCK
        work = _fea_error(lambda: service.fea_advise_job(CON, body.get("spec") or {}, body.get("mode") or "redesign",
                                                          body.get("focus") or "all", body.get("ball") or "fix"))
    if body.get("wait"):
        return _fea_job(work)
    return _job_start(work)


def api_fea_job(q, _b):
    job = JOBS.get(q.get("id", [""])[0])
    if not job:
        raise ApiError("ไม่พบงานนี้ (อาจปิดโปรแกรมไปแล้ว) ลองสั่งใหม่", 404)
    out = {"done": job["done"], "progress": job["progress"], "seconds": round(time.time() - job["t0"], 1),
           "cancelling": bool(job.get("cancel")) and not job["done"]}
    if job["done"]:
        out["result"], out["error"], out["cancelled"] = job["result"], job["error"], bool(job.get("cancelled"))
        if job.get("once"):                      # ส่งผลแล้วไม่เก็บค้าง (ผลวิเคราะห์มี Mesh หลาย MB)
            JOBS.pop(q.get("id", [""])[0], None)
    return out


def api_fea_job_cancel(_q, body):
    """สั่งยกเลิกงานคำนวณที่กำลังรัน (รุ่น 2.73) — งานหยุดที่จุดพักถัดไปของตัวคำนวณ ไม่ใช่ทันทีที่สั่ง

    หน้าจอถาม /api/fea/job ต่อจนงานจบ: cancelled = True คืองานถูกยกเลิก (ไม่มีผล ไม่มีอะไรถูกบันทึก)
    งานที่จบไปก่อนคำสั่งมีผล (เช่น กำลังบันทึกอยู่พอดี) จบตามปกติพร้อมผล"""
    job = JOBS.get(str((body or {}).get("id") or ""))
    if not job:                 # งานจบและถูกเก็บไปแล้ว (หรือเลขงานผิด): ไม่มีอะไรให้ยกเลิก — ไม่ถือเป็นข้อผิดพลาด
        return {"ok": False, "done": True, "cancelling": False}
    if not job["done"] and "cancel" in job:
        job["cancel"] = True
    return {"ok": True, "done": job["done"], "cancelling": bool(job.get("cancel")) and not job["done"]}


# ---- นำเข้าไฟล์แบบจาก ZW3D (STEP)
MAX_CAD = 400 * 1024 * 1024
IMPORTS: dict = {}           # แบบที่อ่านแล้ว เก็บไว้ให้เปลี่ยนชนิดงาน/สลับหน้า-ท้ายได้โดยไม่ต้องส่งไฟล์ซ้ำ
Z3_EXT = (".z3", ".z3prt", ".z3asm", ".z3drw", ".z3sht", ".vx")
CAD_HELP = {
    "z3": "ไฟล์ {name} เป็นรูปแบบเฉพาะของ ZW3D โปรแกรมอื่นเปิดอ่านไม่ได้ — เปิดแบบใน ZW3D แล้วเลือก "
          "File › Export เลือกชนิด STEP (*.stp) กด Save แล้วนำไฟล์ .stp มาใส่แทน",
    "igs": "ยังไม่รองรับไฟล์ IGES ({name}) — ใน ZW3D ให้ส่งออกเป็น STEP (*.stp) แทน เพราะ STEP เก็บชิ้นงานเป็นก้อนทึบ"
           "พร้อมชื่อชิ้นส่วน จึงอ่านหน้าตัดและความหนาได้แม่นกว่า",
    "other": "ไฟล์ {name} ไม่ใช่ไฟล์ STEP — ใช้ไฟล์ .stp หรือ .step ที่ส่งออกจาก ZW3D (File › Export › STEP)",
}


def cad_reject(name: str, head: bytes) -> str | None:
    """ข้อความแนะนำถ้าไฟล์นี้อ่านไม่ได้ · None = เป็น STEP"""
    ext = Path(name).suffix.lower()
    if ext in Z3_EXT:
        return CAD_HELP["z3"].format(name=name)
    if ext in (".igs", ".iges"):
        return CAD_HELP["igs"].format(name=name)
    if b"ISO-10303-21" not in head[:2000]:
        return CAD_HELP["other"].format(name=name)
    return None


def _cad_store(out: dict, digest: str, name: str) -> dict:
    """เก็บรูปทรงจริงของแบบไว้ในโฟลเดอร์ข้อมูล (data/cad) แล้วผูกกับค่าที่อ่านได้ — หน้าจอใช้วาดภาพ 3 มิติให้เหมือนแบบ"""
    mesh = out.pop("mesh", None)
    if mesh:
        cid = f"{digest}{'f' if out['info']['flip'] else ''}-{out['info']['kind']}"
        folder = repo.DATA_DIR / "cad"
        mesh.update({"id": cid, "file": name})
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{cid}.json").write_text(json.dumps(mesh, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        except OSError:                         # เขียนโฟลเดอร์ข้อมูลไม่ได้ — ยังใช้ค่าโครงสร้างได้ แค่ไม่มีภาพจากไฟล์
            return out
        out["spec"]["cad"] = {"id": cid, "file": name, "sig": service.cad_sig(out["spec"]),
                              "pieces": mesh["pieces"], "solids": len(mesh["solids"])}
    return out


def cad_mesh_bytes(cid: str) -> bytes:
    if not re.fullmatch(r"[0-9a-f]{12}f?-(dump|flat|trailer)", cid or ""):
        raise ApiError("รหัสภาพแบบไม่ถูกต้อง", 400)
    path = repo.DATA_DIR / "cad" / f"{cid}.json"
    if not path.is_file():
        raise ApiError("ไม่พบภาพแบบจาก ZW3D ในเครื่องนี้ — นำไฟล์ .stp เข้ามาใหม่ถ้าต้องการดูรูปทรงจริง", 404)
    return path.read_bytes()


def api_fea_import(name: str, data: bytes):
    """รับไฟล์ STEP จากเบราว์เซอร์ อ่านชิ้นงานและจำแนกเป็นค่าโครงสร้างในงานเบื้องหลัง (ไฟล์หลายสิบ MB ใช้เวลาราว 10 วินาที)"""
    msg = cad_reject(name, data[:2000])
    if msg:
        raise ApiError(msg, 415)
    jid = f"{int(time.time() * 1000):x}i{len(JOBS):x}"
    job = JOBS[jid] = {"done": False, "progress": {"text": f"กำลังอ่านชิ้นงานจากไฟล์ {len(data) / 1e6:,.1f} MB",
                                                   "pct": 10.0, "to": 70.0},
                       "result": None, "error": None, "t0": time.time()}

    def run():
        try:
            from .cadimport import recognize, step
            import hashlib
            import traceback
            digest = hashlib.sha1(data).hexdigest()[:12]
            try:
                model = step.read(data, faces=True)
            except step.StepError:
                raise
            except Exception:                   # ผิวแปลกจนเตรียมภาพไม่ได้ — ยังนำเข้าค่าโครงสร้างได้ตามเดิม (ไม่มีภาพจากไฟล์)
                traceback.print_exc()
                model = step.read(data)
            model["title"] = Path(name).stem
            IMPORTS[jid] = {"model": model, "name": name, "t0": time.time(), "digest": digest}
            for old in sorted(IMPORTS, key=lambda k: IMPORTS[k]["t0"])[:-4]:
                IMPORTS.pop(old, None)
            job["progress"] = {"text": f"พบ {len(model['solids']):,} ชิ้น กำลังจำแนกพื้น คาน หน้าตัด และเตรียมภาพ 3 มิติ",
                               "pct": 70.0, "to": 98.0}
            job["result"] = {**_cad_store(recognize.recognize(model), digest, name), "token": jid, "file": name}
        except ImportError:
            job["error"] = "การนำเข้าไฟล์แบบต้องใช้ numpy — ติดตั้งด้วยคำสั่ง pip install numpy"
        except ValueError as e:
            job["error"] = str(e)
        except Exception as e:                       # noqa: BLE001 — งานเบื้องหลังต้องรายงานทุกความผิดพลาดกลับหน้าจอ
            job["error"] = f"อ่านไฟล์ไม่สำเร็จ: {e}"
        job["done"] = True
    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def api_fea_import_again(_q, body):
    """จำแนกแบบที่นำเข้าไว้แล้วใหม่ ด้วยชนิดงานหรือทิศหน้า-ท้ายที่ผู้ใช้เลือก"""
    imp = IMPORTS.get(body.get("token") or "")
    if not imp:
        raise ApiError("ไฟล์ที่นำเข้าไม่อยู่ในหน่วยความจำแล้ว (ปิดโปรแกรมไป หรือนำเข้าไฟล์อื่นต่อหลายไฟล์) — "
                       "นำไฟล์ .stp เข้ามาใหม่", 404)
    kind = body.get("kind") if body.get("kind") in ("dump", "flat", "trailer") else None
    from .cadimport import recognize
    try:
        solid_t = float(body.get("solid_t") or 0)
    except (TypeError, ValueError):
        raise ApiError("ความหนาผนังต้องเป็นตัวเลข (มม.)") from None
    if solid_t and not 0.8 <= solid_t <= 12:
        raise ApiError("ความหนาผนังเหล็กกล่องต้องอยู่ในช่วง 0.8–12 มม.")
    out = _fea_error(lambda: recognize.recognize(imp["model"], kind, bool(body.get("flip")), solid_t=solid_t or None))
    return {**_cad_store(out, imp.get("digest") or "0" * 12, imp["name"]), "token": body["token"], "file": imp["name"]}


def api_fea_stock(_q, _b):
    return _fea_error(lambda: service.fea_stock(CON))


def api_fea_stock_save(_q, body):
    return _fea_error(lambda: service.fea_stock_save(CON, body or {}))


def api_fea_lib(_q, _b):
    return _fea_error(lambda: service.fea_lib(CON))


def api_fea_lib_save(_q, body):
    return _fea_error(lambda: service.fea_lib_save(CON, body or {}))


def api_fea_lib_delete(q, _b):
    return _fea_error(lambda: service.fea_lib_delete(CON, q.get("kind", [""])[0], q.get("name", [""])[0]))


def api_fea_jobfile_export(_q, body):
    return _fea_error(lambda: service.fea_jobfile_export(CON, (body or {}).get("spec") or {}))


def api_fea_jobfile_import(_q, body):
    return _fea_error(lambda: service.fea_jobfile_import(CON, (body or {}).get("file")))


def api_fea_inp(_q, body):
    return _fea_error(lambda: service.fea_inp(CON, body.get("spec") or {}, body.get("case") or ""))


def api_fea_ccx(_q, body):
    return _fea_do(body, lambda pr: service.fea_ccx(CON, body.get("spec") or {}, body.get("case") or "", db=LOCK,
                                                    progress=pr), "เริ่มเทียบกับ CalculiX")


def api_fea_ccx_status(_q, _b):
    exe = service.ccx_find(CON)
    return {"found": bool(exe), "exe": exe, "setting": repo.setting_get(CON, "ccx_path", "")}


def api_fea_ccx_path(_q, body):
    repo.setting_set(CON, "ccx_path", (body.get("path") or "").strip() or None)
    CON.commit()
    return api_fea_ccx_status(_q, body)


def api_fea_models(_q, _b):
    return {"models": service.fea_models(CON)}


def api_fea_model(q, _b):
    """แบบในทะเบียน — ไม่ระบุ rev = ฉบับล่าสุด · ระบุ rev = ฉบับนั้นจากประวัติ"""
    from . import fea_docs
    row = repo.fea_model_get(CON, _id(q.get("id", [""])[0]))
    if not row:
        raise ApiError("ไม่พบแบบนี้", 404)
    rev = _id(q.get("rev", ["0"])[0], "ฉบับ")
    if rev and rev != row["rev"]:
        old = _fea_error(lambda: fea_docs.rev_get(CON, row["id"], rev))
        row.update(name=old["name"], spec=old["spec"], status=old["status"], summary=old["summary"], opened_rev=rev)
    row["report_no"] = service.fea_report_no(row["id"], rev or row["rev"])
    row["approval"] = service.fea_approval(CON, row["id"])
    return row


def api_fea_revs(q, _b):
    from . import fea_docs
    mid = _id(q.get("id", ["0"])[0])
    return {"revs": fea_docs.revs(CON, mid or None, light=not mid)}


def api_fea_compare(_q, body):
    from . import fea_docs
    return _fea_error(lambda: fea_docs.compare(CON, body.get("a") or {}, body.get("b") or {}))


def api_fea_carry(_q, body):
    from . import fea_docs
    return _fea_error(lambda: fea_docs.carry(CON, body.get("spec") or {}, body.get("base"), body.get("base_id")))


def api_fea_images(_q, body):
    from . import fea_docs
    return _fea_error(lambda: fea_docs.images_save(CON, _id(body.get("id")), _id(body.get("rev"), "ฉบับ"),
                                                   body.get("images") or []))


def api_fea_model_delete(q, _b):
    return _fea_error(lambda: service.fea_model_delete(CON, _id(q.get("id", ["0"])[0])))


def api_fea_events(q, _b):
    """บันทึกผู้รับรองของแบบ (รุ่น 2.61): เหตุการณ์ทั้งหมด ใหม่ก่อน และการรับรองที่มีผลอยู่"""
    return _fea_error(lambda: service.fea_events(CON, _id(q.get("id", ["0"])[0])))


def api_fea_approve(_q, body):
    return _fea_error(lambda: service.fea_approve(CON, body or {}))


def api_fea_withdraw(_q, body):
    return _fea_error(lambda: service.fea_withdraw(CON, body or {}))


def _id(v, what="แบบ") -> int:
    """เลขที่จากคำขอ — ไม่ใช่ตัวเลขแจ้งเป็นภาษาไทย (ไม่ใช่ข้อความ invalid literal for int())"""
    try:
        if isinstance(v, (dict, list, bool, float)):
            raise ValueError
        n = int(str(v if v not in (None, "") else 0).strip())
        if not 0 <= n < 10 ** 15:
            raise ValueError
        return n
    except ValueError:
        raise ApiError(f"เลขที่{what}ไม่ถูกต้อง ('{str(v)[:20]}') — ต้องเป็นตัวเลข") from None


def api_fea_measures(q, _b):
    mid = _id(q.get("id", ["0"])[0])
    return _fea_error(lambda: service.fea_measures(CON, mid))


def api_fea_measure_save(_q, body):
    return _fea_error(lambda: service.fea_measure_save(CON, body))


def api_fea_measure_delete(q, _b):
    mid = _id(q.get("id", ["0"])[0], "ผลวัด")
    return _fea_error(lambda: service.fea_measure_delete(CON, mid))


def api_fea_measure_photos(q, _b):
    return _fea_error(lambda: service.fea_measure_photos(CON, _id(q.get("model", ["0"])[0]),
                                                         _id(q.get("id", ["0"])[0], "ผลวัด")))


def api_fea_measure_photo_add(_q, body):
    return _fea_error(lambda: service.fea_measure_photo_add(CON, body))


def api_fea_measure_photo_caption(_q, body):
    return _fea_error(lambda: service.fea_measure_photo_caption(CON, body))


def api_fea_measure_photo_delete(q, _b):
    return _fea_error(lambda: service.fea_measure_photo_delete(
        CON, _id(q.get("model", ["0"])[0]), _id(q.get("id", ["0"])[0], "ผลวัด"), q.get("f", [""])[0]))


def api_fea_measure_compare(_q, body):
    mid = _id(body.get("id"), "ผลวัด")
    return _fea_do(body, lambda pr: service.fea_measure_compare(CON, mid, body.get("spec"), db=LOCK, progress=pr),
                   "เริ่มเทียบผลวัดกับโมเดล")


def api_fea_measure_calibrate(_q, body):
    mid = _id(body.get("id"), "ผลวัด")
    return _fea_do(body, lambda pr: service.fea_measure_calibrate(CON, mid, body.get("param") or "",
                                                                  body.get("spec"), db=LOCK, progress=pr),
                   "เริ่มปรับเทียบจากผลวัด")


def api_fea_fy(_q, body):
    return _fea_error(lambda: service.fea_fy_certs(CON, body.get("spec") or {}))


def api_fea_section(q, _b):
    return _fea_error(lambda: service.fea_section(q.get("spec", [""])[0], CON))


def fea_report_html(mid: int, rev: int = 0) -> str:
    """รายงานของฉบับล่าสุด หรือฉบับที่ระบุ — ใช้ผล ภาพ และชื่อลูกค้าที่เก็บไว้กับฉบับนั้น"""
    from . import fea_docs
    from .fea import report
    row = repo.fea_model_get(CON, mid)
    r = repo.fea_rev_get(CON, mid, rev or row["rev"]) if row else None
    if not r or not r.get("summary"):
        raise ApiError("ไม่พบผลวิเคราะห์ของแบบนี้ — กดวิเคราะห์และบันทึกก่อน", 404)
    sp = r["spec"] or {}
    # ผลวัดจริงที่เทียบกับฉบับนี้แล้ว (2.12 B4): พิมพ์ตารางและประทับ "ตรวจเทียบกับการวัดจริง"
    # รูปถ่ายประกอบผลวัด (2.13): ภาพย่อฝังในหน้า พร้อมคำอธิบาย
    meas = [dict(x["result"], photos=service.fea_measure_photos_report(CON, x))
            for x in repo.fea_measures(CON, mid) if x.get("result") and x.get("result_rev") == r["rev"]]
    return report.html(r["summary"], {"measures": meas,
        "report_no": service.fea_report_no(mid, r["rev"]), "date": (r["saved_at"] or "")[:10],
        "so_no": sp.get("so_no") or (row.get("so_no") if r["rev"] == row["rev"] else None),
        "customer": sp.get("customer"), "by": sp.get("by"), "images": r["images"],
        "rev": r["rev"], "latest": row["rev"], "history": fea_docs.revs(CON, mid),
        "approval": service.fea_approval(CON, mid)})


def fea_pack_html(mid: int, rev: int = 0) -> str:
    """ชุดเอกสารส่งฝ่ายผลิต (รุ่น 2.61) ของฉบับล่าสุด หรือฉบับที่ระบุ — พิมพ์จากผลที่เก็บไว้กับฉบับ ไม่คำนวณใหม่

    รายการเหล็กไล่จากโมเดลของค่าแบบฉบับนั้น (สร้างโมเดลอย่างเดียว ไม่ได้แก้สมการ) — สร้างไม่ได้ = พิมพ์เหตุไว้แทน"""
    from .fea import pack
    row = repo.fea_model_get(CON, mid)
    r = repo.fea_rev_get(CON, mid, rev or row["rev"]) if row else None
    if not r or not r.get("summary"):
        raise ApiError("ไม่พบผลวิเคราะห์ของแบบนี้ — กดวิเคราะห์และบันทึกก่อน", 404)
    sp = r["spec"] or {}
    steel, err = None, ""
    try:
        steel = pack.steel_list({**sp, "materials": service.fea_materials(CON)})
    except Exception as ex:                    # ฉบับเก่าที่ค่าแบบใช้ไม่ได้กับโปรแกรมรุ่นนี้: เอกสารยังพิมพ์ได้ บอกเหตุไว้
        err = _fea_msg(ex)
    meas = [{k: x["result"].get(k) for k in ("no", "date", "status", "n", "n_fail")}
            for x in repo.fea_measures(CON, mid) if x.get("result") and x.get("result_rev") == r["rev"]]
    return pack.html(r["summary"], {"measures": meas,
        "report_no": service.fea_report_no(mid, r["rev"]), "date": (r["saved_at"] or "")[:10],
        "so_no": sp.get("so_no") or (row.get("so_no") if r["rev"] == row["rev"] else None),
        "customer": sp.get("customer"), "by": sp.get("by"), "rev": r["rev"], "latest": row["rev"], "id": mid,
        "approval": service.fea_approval(CON, mid), "old_method": service.fea_old_method(r["summary"])}, steel, err,
        work=repo.fea_work_get(CON, mid, r["rev"]), work_rev=service.fea_workorder_last(CON, mid, r["rev"]))


def fea_workorder_html(mid: int, rev: int = 0) -> str:
    """ใบสั่งงานช่างที่เก็บกับฉบับ (รุ่น 2.63) — หน้าเดี่ยว พิมพ์ซ้ำได้ มีเลขรายงานและแถบสถานะเดียวกับเอกสารส่งฝ่ายผลิต"""
    from .fea import pack, workorder
    row = repo.fea_model_get(CON, mid)
    r = repo.fea_rev_get(CON, mid, rev or row["rev"]) if row else None
    data = repo.fea_work_get(CON, mid, r["rev"]) if r else None
    if not r or not r.get("summary") or not data:
        raise ApiError("ฉบับนี้ไม่มีใบสั่งงานช่าง — ใบสั่งงานเก็บเมื่อกดใช้แบบที่ผู้ช่วยแก้ แล้วบันทึกผล", 404)
    sp = r["spec"] or {}
    meta = {"report_no": service.fea_report_no(mid, r["rev"]), "date": (r["saved_at"] or "")[:10],
            "so_no": sp.get("so_no") or (row.get("so_no") if r["rev"] == row["rev"] else None),
            "customer": sp.get("customer"), "by": sp.get("by"), "rev": r["rev"], "latest": row["rev"], "id": mid,
            "approval": service.fea_approval(CON, mid), "old_method": service.fea_old_method(r["summary"])}
    return _fea_error(lambda: workorder.html(r["summary"], meta, data, pack.band_short(r["summary"], meta)))


def fea_testsheet_html(mid: int, rev: int = 0) -> str:
    """ใบบันทึกทดสอบคันแรกของฉบับที่บันทึกไว้ (รุ่น 2.62) — ค่าที่โปรแกรมคาดมาจากผลที่เก็บกับฉบับ ไม่คำนวณใหม่"""
    from .fea import testsheet
    row = repo.fea_model_get(CON, mid)
    r = repo.fea_rev_get(CON, mid, rev or row["rev"]) if row else None
    if not r or not r.get("summary"):
        raise ApiError("ไม่พบผลวิเคราะห์ของแบบนี้ — กดวิเคราะห์และบันทึกก่อน", 404)
    sp = r["spec"] or {}
    return _fea_error(lambda: testsheet.html(r["summary"], {
        "report_no": service.fea_report_no(mid, r["rev"]), "date": (r["saved_at"] or "")[:10],
        "so_no": sp.get("so_no") or (row.get("so_no") if r["rev"] == row["rev"] else None),
        "customer": sp.get("customer"), "rev": r["rev"], "latest": row["rev"]}))


def fea_tomeasure_html(mid: int, rev: int = 0, who: str = "") -> str:
    """ใบค่าที่ต้องวัดจริงของฉบับที่บันทึกไว้ (รุ่น 2.66) — who = shop / veh / qc หรือว่าง = ทุกกลุ่ม · ไม่คำนวณใหม่"""
    from .fea import tomeasure
    row = repo.fea_model_get(CON, mid)
    r = repo.fea_rev_get(CON, mid, rev or row["rev"]) if row else None
    if not r or not r.get("summary"):
        raise ApiError("ไม่พบผลวิเคราะห์ของแบบนี้ — กดวิเคราะห์และบันทึกก่อน", 404)
    if who not in ("", *tomeasure.WHO):
        raise ApiError("กลุ่มผู้วัดไม่ถูกต้อง — ใช้ shop, veh หรือ qc", 400)
    sp, sm = r["spec"] or {}, r["summary"]
    return _fea_error(lambda: tomeasure.html(service.fea_tomeasure(CON, sm, mid), {
        "name": sm.get("name"), "kind": sm.get("kind") or sp.get("kind"), "example": sm.get("example"),
        "report_no": service.fea_report_no(mid, r["rev"]), "date": (r["saved_at"] or "")[:10],
        "so_no": sp.get("so_no") or (row.get("so_no") if r["rev"] == row["rev"] else None),
        "customer": sp.get("customer"), "rev": r["rev"], "latest": row["rev"], "version": sm.get("program_version")}, who))


def api_vehicles(_q, _b):
    return {"vehicles": repo.vehicles_all(CON)}


VEH_NUM = {"wheelbase": ("ระยะฐานล้อ (มม.) ", 1000, 8000, True), "kerb_front": ("น้ำหนักรถเปล่าลงเพลาหน้า (กก.) ", 0, 50000, True),
           "kerb_rear": ("น้ำหนักรถเปล่าลงเพลาหลัง (กก.) ", 0, 50000, True), "gvm": ("น้ำหนักรวมสูงสุด GVM (กก.) ", (0,), 100000, True),
           "gawr_f": ("พิกัดเพลาหน้า (กก.) ", (0,), 100000, True), "gawr_r": ("พิกัดเพลาหลัง (กก.) ", (0,), 100000, True),
           "gcm": ("น้ำหนักรวมรถพ่วง GCM (กก.) ", (0,), 200000, True),
           "body_x0": ("ระยะหน้ากระบะถึงเพลาหน้า (มม.) ", -2000, 10000, True),
           "crew_kg": ("น้ำหนักคนนั่ง (กก.) ", 0, 2000, True), "kit_kg": ("น้ำหนักอุปกรณ์ (กก.) ", 0, 20000, True)}


def api_vehicle_save(_q, body):
    body = _fields(body, VEH_NUM, ("name", "note"))
    vid = _fea_error(lambda: repo.vehicle_upsert(CON, body))
    CON.commit()
    return {"id": vid}


def api_vehicle_delete(q, _b):
    repo.vehicle_delete(CON, _id(q.get("id", [""])[0], "รุ่นรถ"))
    CON.commit()
    return {"ok": True}


def api_shutdown(_q, _b):
    """ปิดโปรแกรมจากเมนูไฟล์ — แอป macOS รันเบื้องหลังไม่มีหน้าต่างให้ปิด"""
    if SRV:
        threading.Timer(0.3, SRV.shutdown).start()
    return {"ok": True}


# ------------------------------------------------- ตัวโปรแกรม สำรอง กู้คืน
def api_app(_q, _b):
    return system.info(CON)


def api_app_ack(_q, body):
    system.ack(str(body.get("id") or ""))
    return {"ok": True}


def api_app_dismiss(_q, body):
    system.dismiss(str(body.get("path") or ""))
    return {"ok": True}


def api_app_open_data(_q, _b):
    system.open_data_dir()
    return {"ok": True}


def api_backup_stage(_q, body):
    """เลือกชุดที่จะกู้คืนจากไฟล์สำรองในเครื่อง หรือจากที่อยู่โฟลเดอร์ที่ผู้ใช้วางมา — ยังไม่แตะข้อมูลปัจจุบัน"""
    if body.get("file"):
        return system.stage_backup(str(body["file"]))
    return system.stage_path(str(body.get("path") or ""))


def api_backup_restore(_q, body):
    out = system.restore(CON, str(body.get("token") or ""))
    IMPORTS.clear()
    return out


def backup_download() -> tuple[str, bytes]:
    name = f"RRS_CAE_backup_{time.strftime('%Y%m%d_%H%M')}.zip"
    tmp = system.STAGE / f"dl_{time.time_ns()}.zip"
    try:
        system.backup_write(CON, tmp, True, "manual")
        return name, tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def backup_upload(name: str, stream, n: int) -> dict:
    """รับไฟล์ zip ลงดิสก์เป็นช่วง ๆ (ไฟล์สำรองที่มีภาพ 3 มิติอาจใหญ่หลายร้อย MB) แล้วเตรียมไว้ให้ยืนยัน"""
    system.STAGE.mkdir(parents=True, exist_ok=True)
    tmp = system.STAGE / f"up_{time.time_ns()}.zip"
    try:
        with open(tmp, "wb") as out:
            left = n
            while left > 0:
                chunk = stream.read(min(left, 1 << 20))
                if not chunk:
                    break
                out.write(chunk)
                left -= len(chunk)
        if left:
            raise ApiError("รับไฟล์มาไม่ครบ ลองส่งใหม่")
        with LOCK:
            return system.stage_zip(tmp, Path(name).name or "backup.zip")
    finally:
        tmp.unlink(missing_ok=True)


# ---- ผู้ช่วย AI (รุ่น 2.76) — รายละเอียดใน rrs_cae/ai/ · ไม่ถือ LOCK ของฐานข้อมูลระหว่างรอบริการภายนอก (เครื่องมืออ่านฐานข้อมูลเองช่วงสั้น ๆ)
ai.setup(lambda: CON, LOCK, FEA_LOCK, _fea_msg)


def _ai(fn):
    try:
        return fn()
    except ai.AiError as e:
        raise ApiError(str(e), e.code) from e


def api_ai_status(_q, _b):
    """สถานะผู้ช่วย: ตั้งกุญแจแล้วหรือยัง รุ่นโมเดลที่เลือก กำลังตอบอยู่หรือไม่ — ไม่ต่อออกนอกเครื่อง ไม่มีตัวกุญแจในคำตอบ"""
    return _ai(ai.status)


def api_ai_settings(_q, body):
    return _ai(lambda: ai.settings_save(body))


def api_ai_test(_q, _b):
    return _ai(ai.test)


def api_ai_send(_q, body):
    """ส่งคำถาม — งานทำเบื้องหลัง หน้าจอถามความคืบหน้าที่ /api/ai/poll (แบบเดียวกับงานคำนวณ)"""
    return _ai(lambda: ai.send(body))


def api_ai_poll(q, _b):
    return _ai(lambda: ai.poll(q.get("id", [""])[0], q.get("since", ["0"])[0]))


def api_ai_stop(_q, body):
    return _ai(lambda: ai.stop(str((body or {}).get("id") or "")))


def api_ai_conversation(q, _b):
    return _ai(lambda: ai.conversation(q.get("id", [""])[0]))


def api_ai_new(_q, body):
    return _ai(lambda: ai.drop(str((body or {}).get("conversation") or "")))


def api_ai_apply(_q, body):
    """ผู้ใช้กดใช้ข้อเสนอของผู้ช่วย: คืนแบบที่ใส่ค่าใหม่แล้วให้หน้าจอ (หน้าจอเป็นผู้สั่งคำนวณ — ที่นี่ไม่บันทึกอะไร)"""
    return _ai(lambda: ai.apply(body))


ROUTES = {
    ("GET", "/api/state"): api_state,
    ("GET", "/api/alive"): api_alive,
    ("POST", "/api/alive"): api_alive,
    ("POST", "/api/raise"): api_raise,
    ("GET", "/api/heats"): api_heats,
    ("POST", "/api/heat"): api_heat_save,
    ("DELETE", "/api/heat"): api_heat_delete,
    ("POST", "/api/body"): api_body_save,
    ("GET", "/api/matrix"): api_matrix,
    ("GET", "/api/materials"): api_materials,
    ("POST", "/api/material"): api_material_save,
    ("DELETE", "/api/material"): api_material_delete,
    ("GET", "/api/studies"): api_studies,
    ("POST", "/api/study"): api_study_create,
    ("PATCH", "/api/study"): api_study_patch,
    ("DELETE", "/api/study"): api_study_delete,
    ("POST", "/api/export-all"): api_export_all,
    ("POST", "/api/import-pdf"): api_import_pdf,
    ("GET", "/api/zw3d/package"): api_zw3d_package,
    ("POST", "/api/zw3d/report"): api_zw3d_report,
    ("GET", "/api/zw3d/reports"): api_zw3d_reports,
    ("DELETE", "/api/zw3d/report"): api_zw3d_report_delete,
    ("GET", "/api/fea/defaults"): api_fea_defaults,
    ("POST", "/api/fea/run"): api_fea_run,
    ("POST", "/api/fea/capacity"): api_fea_capacity,
    ("POST", "/api/fea/proposal"): api_fea_proposal,
    ("POST", "/api/fea/mount"): api_fea_mount,
    ("POST", "/api/fea/advise"): api_fea_advise,
    ("GET", "/api/fea/job"): api_fea_job,
    ("POST", "/api/fea/job/cancel"): api_fea_job_cancel,
    ("POST", "/api/fea/import/again"): api_fea_import_again,
    ("GET", "/api/fea/stock"): api_fea_stock,
    ("POST", "/api/fea/stock"): api_fea_stock_save,
    ("GET", "/api/fea/lib"): api_fea_lib,
    ("POST", "/api/fea/lib"): api_fea_lib_save,
    ("DELETE", "/api/fea/lib"): api_fea_lib_delete,
    ("POST", "/api/fea/jobfile/export"): api_fea_jobfile_export,
    ("POST", "/api/fea/jobfile/import"): api_fea_jobfile_import,
    ("POST", "/api/fea/inp"): api_fea_inp,
    ("POST", "/api/fea/ccx"): api_fea_ccx,
    ("GET", "/api/fea/ccx"): api_fea_ccx_status,
    ("POST", "/api/fea/ccx-path"): api_fea_ccx_path,
    ("GET", "/api/fea/models"): api_fea_models,
    ("GET", "/api/fea/model"): api_fea_model,
    ("DELETE", "/api/fea/model"): api_fea_model_delete,
    ("GET", "/api/fea/revs"): api_fea_revs,
    ("GET", "/api/fea/events"): api_fea_events,
    ("POST", "/api/fea/approve"): api_fea_approve,
    ("POST", "/api/fea/withdraw"): api_fea_withdraw,
    ("POST", "/api/fea/compare"): api_fea_compare,
    ("POST", "/api/fea/import/carry"): api_fea_carry,
    ("POST", "/api/fea/images"): api_fea_images,
    ("GET", "/api/fea/section"): api_fea_section,
    ("GET", "/api/fea/measures"): api_fea_measures,
    ("POST", "/api/fea/measure"): api_fea_measure_save,
    ("DELETE", "/api/fea/measure"): api_fea_measure_delete,
    ("GET", "/api/fea/measure/photos"): api_fea_measure_photos,
    ("POST", "/api/fea/measure/photo"): api_fea_measure_photo_add,
    ("PATCH", "/api/fea/measure/photo"): api_fea_measure_photo_caption,
    ("DELETE", "/api/fea/measure/photo"): api_fea_measure_photo_delete,
    ("POST", "/api/fea/measure/compare"): api_fea_measure_compare,
    ("POST", "/api/fea/measure/calibrate"): api_fea_measure_calibrate,
    ("POST", "/api/fea/fy"): api_fea_fy,
    ("GET", "/api/vehicles"): api_vehicles,
    ("POST", "/api/vehicle"): api_vehicle_save,
    ("DELETE", "/api/vehicle"): api_vehicle_delete,
    ("POST", "/api/shutdown"): api_shutdown,
    ("GET", "/api/app"): api_app,
    ("POST", "/api/app/ack"): api_app_ack,
    ("POST", "/api/app/dismiss"): api_app_dismiss,
    ("POST", "/api/app/open-data"): api_app_open_data,
    ("POST", "/api/backup/stage"): api_backup_stage,
    ("POST", "/api/backup/restore"): api_backup_restore,
    ("GET", "/api/ai/status"): api_ai_status,
    ("POST", "/api/ai/settings"): api_ai_settings,
    ("POST", "/api/ai/test"): api_ai_test,
    ("POST", "/api/ai/send"): api_ai_send,
    ("GET", "/api/ai/poll"): api_ai_poll,
    ("POST", "/api/ai/stop"): api_ai_stop,
    ("GET", "/api/ai/conversation"): api_ai_conversation,
    ("POST", "/api/ai/new"): api_ai_new,
    ("POST", "/api/ai/apply"): api_ai_apply,
}
# คำสั่งที่เว็บอื่นต้องสั่งผ่านฟอร์มไม่ได้: ต้องเป็น JSON เบราว์เซอร์จึงถามก่อน (preflight) แล้วถูกปฏิเสธ
FEA_ROUTES = {api_fea_run, api_fea_capacity, api_fea_ccx, api_fea_measure_compare, api_fea_measure_calibrate,
              api_fea_advise, api_fea_proposal, api_fea_mount,
              api_alive, api_raise,       # สองตัวนี้ไม่แตะฐานข้อมูล: ไม่ต้องรอ LOCK
              # ผู้ช่วย AI: รอบริการภายนอกได้นาน และเครื่องมือของผู้ช่วยถือ LOCK เองเฉพาะตอนอ่านฐานข้อมูล
              api_ai_status, api_ai_settings, api_ai_test, api_ai_send, api_ai_poll, api_ai_stop,
              api_ai_conversation, api_ai_new, api_ai_apply}
JSON_ONLY = {api_shutdown, api_app_open_data, api_app_dismiss, api_backup_stage, api_backup_restore,
             api_fea_approve, api_fea_withdraw,
             api_fea_measure_photo_add, api_fea_measure_photo_caption,
             api_ai_settings, api_ai_test, api_ai_send, api_ai_stop, api_ai_new, api_ai_apply}
MAX_BACKUP = 2 * 1024 ** 3


class Handler(BaseHTTPRequestHandler):
    server_version = "RRS-CAE"

    def log_message(self, fmt, *args):
        if "--verbose" in sys.argv:
            super().log_message(fmt, *args)

    # -------------------------------------------------------- helpers
    def _send(self, code, body: bytes, ctype: str, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-RRS-Version", f"{__version__}+{BUILD}")   # หน้าเว็บใช้รู้ว่าโปรแกรมถูกเปลี่ยนรุ่นใต้เท้า
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code=200):
        try:
            s = json.dumps(obj, ensure_ascii=False, default=str, allow_nan=False)
        except ValueError:                           # มี NaN/Infinity ในผล — เบราว์เซอร์อ่านไม่ได้ทั้งก้อน ส่งเป็นค่าว่างแทน
            s = json.dumps(_no_nan(obj), ensure_ascii=False, default=str)
        self._send(code, s.encode("utf-8"), "application/json; charset=utf-8")

    def _clen(self) -> int:
        """ความยาวเนื้อคำขอ — ค่าที่ไม่ใช่จำนวนเต็ม ≥ 0 ตอบ 400 (ค่าติดลบเคยทำให้เธรดค้างรออ่านตลอดไป)"""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0:
            raise ApiError("คำขอไม่ถูกต้อง (Content-Length)")
        return n

    def _guard(self):
        """รับเฉพาะคำขอของหน้าโปรแกรมบนเครื่องนี้ (รุ่น 2.70)

        เว็บไซต์อื่นที่เปิดอยู่ในเบราว์เซอร์เดียวกันส่งคำขอมาที่ 127.0.0.1 ได้ — ถ้าไม่กัน หน้าเว็บภายนอกสั่งบันทึก/ลบข้อมูล
        หรือตั้งที่อยู่โปรแกรม CalculiX ให้รันไฟล์อื่นได้ จึงตรวจ Host (กัน DNS rebinding) และ Origin ของคำขอที่แก้ข้อมูล
        โปรแกรมอื่นบนเครื่อง (ส่วนเสริม ZW3D · สคริปต์) ไม่ส่ง Origin จึงยังใช้ได้ตามเดิม"""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        host = (self.headers.get("Host") or "").strip().lower()
        if host and host not in hosts:
            raise ApiError("คำขอนี้ไม่ได้มาจากหน้าโปรแกรมบนเครื่องนี้", 403)
        if self.command in ("GET", "HEAD"):
            return
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin and origin not in {"http://" + h for h in hosts}:
            raise ApiError("คำขอนี้ไม่ได้มาจากหน้าโปรแกรมบนเครื่องนี้", 403)
        if not origin and (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            raise ApiError("คำขอนี้ไม่ได้มาจากหน้าโปรแกรมบนเครื่องนี้", 403)

    def _locked(self, fn, *a):
        """เรียกงานที่แตะฐานข้อมูลใต้ LOCK — พลาดกลางทางให้ถอยรายการที่เขียนค้างไว้ ไม่ให้คำขอถัดไปบันทึกแทน"""
        with LOCK:
            try:
                return fn(*a)
            except BaseException:
                try:
                    CON.rollback()
                except Exception:                    # noqa: BLE001
                    pass
                raise

    def _read_body(self) -> dict:
        n = self._clen()
        if not n:
            return {}
        if n > MAX_JSON:
            raise ApiError("ข้อมูลที่ส่งมาใหญ่เกินไป", 413)
        try:
            raw = self.rfile.read(n).decode("utf-8")
            obj = json.loads(raw) if raw.strip() else {}
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError):
            raise ApiError("ข้อมูลที่ส่งมาไม่ใช่ JSON ที่ถูกต้อง") from None
        if not isinstance(obj, dict):
            raise ApiError("ข้อมูลที่ส่งมาต้องเป็นชุดข้อมูล JSON ({…})")
        if not _finite(obj):
            raise ApiError("มีตัวเลขที่ใหญ่เกินไปหรือไม่ใช่ตัวเลข (NaN/Infinity) ในข้อมูลที่ส่งมา — ตรวจค่าที่กรอก")
        return obj

    def _static(self, path: str):
        rel = (path.lstrip("/") or "index.html")
        f = (WEB / rel).resolve()
        if not str(f).startswith(str(WEB.resolve())) or not f.is_file():
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or "javascript" in ctype:
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype)

    def _dispatch(self):
        self._guard()
        u = urlparse(self.path)
        q = parse_qs(u.query)

        if self.command in ("GET", "HEAD") and u.path == "/api/zw3d/addon":
            if not ADDON_DIR.is_dir():
                raise ApiError("ไม่พบซอร์สโค้ด add-on ในโปรแกรมนี้", 404)
            self._send(200, zw3d_addon_zip(), "application/zip",
                       {"Content-Disposition": 'attachment; filename="RRSZW3D_addon.zip"'})
            return

        if self.command in ("GET", "HEAD") and u.path == "/help/measure":
            # ขั้นตอนวัดของจริงฉบับเต็ม + แบบฟอร์มจดผล — มากับโปรแกรม (web/measure_th.md) เปิดได้ทุกเครื่องที่ติดตั้ง
            from . import mdpage
            md = (WEB / "measure_th.md").read_text(encoding="utf-8")
            self._send(200, mdpage.page(md, "วิธีวัดของจริงเทียบกับโปรแกรม", __version__).encode("utf-8"),
                       "text/html; charset=utf-8")
            return

        if self.command == "GET" and u.path == "/api/backup":
            with LOCK:
                fname, data = backup_download()
            self._send(200, data, "application/zip", {"Content-Disposition": f'attachment; filename="{fname}"'})
            return

        if self.command == "POST" and u.path == "/api/backup/upload":
            n = self._clen()
            if n > MAX_BACKUP:
                raise ApiError("ไฟล์ใหญ่เกิน 2 GB", 413)
            self._json(backup_upload(q.get("name", ["backup.zip"])[0], self.rfile, n))
            return

        if self.command == "GET" and u.path == "/api/update":
            # ออกเน็ตนอก LOCK หน้าจออื่นยังใช้งานได้ระหว่างรอ
            self._json(system.update_check(force=q.get("force", [""])[0] == "1"))
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/report":
            with LOCK:
                page = fea_report_html(_id(q.get("id", ["0"])[0]), _id(q.get("rev", ["0"])[0], "ฉบับ"))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/pack":
            with LOCK:
                page = fea_pack_html(_id(q.get("id", ["0"])[0]), _id(q.get("rev", ["0"])[0], "ฉบับ"))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/workorder":
            with LOCK:
                page = fea_workorder_html(_id(q.get("id", ["0"])[0]), _id(q.get("rev", ["0"])[0], "ฉบับ"))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/testsheet":
            with LOCK:
                page = fea_testsheet_html(_id(q.get("id", ["0"])[0]), _id(q.get("rev", ["0"])[0], "ฉบับ"))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/tomeasure":
            with LOCK:
                page = fea_tomeasure_html(_id(q.get("id", ["0"])[0]), _id(q.get("rev", ["0"])[0], "ฉบับ"), q.get("who", [""])[0])
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/cad":
            self._send(200, cad_mesh_bytes(q.get("id", [""])[0]), "application/json; charset=utf-8")
            return

        if u.path.startswith("/api/export/"):
            kind = u.path.rsplit("/", 1)[-1]
            with LOCK:
                fname, content = _export_payload(kind)
            data = content.encode("utf-8")
            ctype = ("text/plain; charset=us-ascii" if fname.endswith(".ini")
                     else "application/json; charset=utf-8" if fname.endswith("json")
                     else "text/markdown; charset=utf-8" if fname.endswith("md")
                     else "text/csv; charset=utf-8")
            safe = re.sub(r'[^A-Za-z0-9._-]', '_', fname)
            self._send(200, data, ctype,
                       {"Content-Disposition":
                        f'attachment; filename="{safe}"'})
            return

        if self.command == "POST" and u.path == "/api/upload-pdf":
            n = self._clen()
            if n > MAX_UPLOAD:
                raise ApiError("ไฟล์ใหญ่เกิน 25 MB", 413)
            data = self.rfile.read(n)
            self._json(self._locked(api_upload_pdf, q.get("name", ["upload.pdf"])[0], data))
            return

        if self.command in ("GET", "HEAD") and u.path == "/api/fea/measure/photo":
            # รูปถ่ายประกอบผลวัด: ต้องเป็นรูปในรายการของผลวัดนี้ และผลวัดเป็นของแบบนี้
            with LOCK:
                try:
                    data, ctype = service.fea_measure_photo_file(
                        CON, _id(q.get("model", ["0"])[0]), _id(q.get("id", ["0"])[0], "ผลวัด"),
                        q.get("f", [""])[0], q.get("thumb", [""])[0] == "1")
                except ValueError as e:
                    raise ApiError(str(e), 404) from e
            self._send(200, data, ctype, {"X-Content-Type-Options": "nosniff"})
            return

        if self.command == "POST" and u.path == "/api/fea/measure/photo":
            from . import photos
            if self._clen() > photos.MAX_REQUEST:
                raise ApiError(f"รูปใหญ่เกิน {photos.MAX_MB} MB — ลดขนาดรูปหรือถ่ายด้วยความละเอียดต่ำลง", 413)

        if self.command == "POST" and u.path == "/api/fea/import":
            n = self._clen()
            if n > MAX_CAD:
                raise ApiError("ไฟล์ใหญ่เกิน 400 MB — ส่งออกเฉพาะชุดประกอบของกระบะ ไม่รวมตัวรถ", 413)
            data = self.rfile.read(n)                # อ่านและแปลงนอก LOCK หน้าจออื่นยังใช้งานได้ระหว่างรอ
            self._json(api_fea_import(q.get("name", ["model.stp"])[0], data))
            return

        fn = ROUTES.get((self.command, u.path))
        if not fn:
            if self.command in ("GET", "HEAD"):
                self._static(u.path)
            else:
                self._json({"error": "ไม่พบปลายทางนี้"}, 404)
            return

        if fn in JSON_ONLY and not (self.headers.get("Content-Type") or "").startswith(
                "application/json"):
            raise ApiError("ต้องส่งเป็น JSON", 415)
        body = self._read_body() if self.command in ("POST", "PATCH") else {}
        if fn in FEA_ROUTES:                     # ถือ LOCK เฉพาะตอนอ่าน/เขียนฐานข้อมูล ไม่ถือตลอดการคำนวณ
            self._json(fn(q, body))
            return
        self._json(self._locked(fn, q, body))

    def _run(self):
        try:
            self._dispatch()
        except ApiError as e:
            self._json({"error": e.msg}, e.code)
        except system.Refuse as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:                       # noqa: BLE001
            import sqlite3
            import traceback
            if "--verbose" in sys.argv:
                traceback.print_exc()
            det = f"{type(e).__name__}: {str(e)[:300]}"
            if isinstance(e, sqlite3.IntegrityError):
                self._json({"error": "บันทึกหรือลบไม่ได้ — ข้อมูลนี้ยังถูกใช้อยู่ที่อื่น หรือค่าที่จำเป็นยังไม่ครบ"}, 400)
            elif isinstance(e, (sqlite3.ProgrammingError, sqlite3.InterfaceError, OverflowError)):
                self._json({"error": "ค่าที่ส่งมาผิดชนิดหรือใหญ่เกินไป — ต้องเป็นตัวเลขหรือข้อความ"}, 400)
            elif isinstance(e, (ValueError, KeyError, TypeError, ZeroDivisionError, AttributeError)):
                self._json({"error": f"ค่าที่ส่งมาไม่ถูกต้องหรือไม่ครบ ({det})"}, 400)
            elif isinstance(e, (BrokenPipeError, ConnectionError)):
                return                               # หน้าจอปิดการเชื่อมต่อไปก่อน ไม่มีใครรอคำตอบ
            else:
                self._json({"error": f"ข้อผิดพลาดภายในโปรแกรม ({det}) — ลองใหม่ ถ้ายังเป็นให้แจ้งผู้ดูแลพร้อมข้อความนี้"}, 500)

    def _nope(self):
        try:
            self._json({"error": "โปรแกรมไม่รับคำขอชนิดนี้"}, 405)
        except Exception:                            # noqa: BLE001
            pass

    do_GET = do_HEAD = do_POST = do_PATCH = do_DELETE = _run
    do_PUT = do_OPTIONS = do_TRACE = do_CONNECT = _nope


def build():
    global CON
    repo.seed()
    CON = repo.connect()
    repo.init(CON)
    system.boot(CON)
    return CON


def _running() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=1):
            return True
    except OSError:
        return False


# คุยกับตัวที่รันอยู่บนเครื่องเดียวกัน — ต้องไม่ผ่านพร็อกซีที่ตั้งไว้ในเครื่อง
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _peer(url: str) -> dict | None:
    """รุ่นของ RRS CAE ที่ถือพอร์ตอยู่ — None = ไม่ตอบหรือไม่ใช่ RRS CAE"""
    try:
        with _LOCAL.open(url + "api/state", timeout=5) as r:
            j = json.loads(r.read())
        return {"version": str(j["version"]), "build": str(j.get("build") or ""), "page_age": j.get("page_age")} if j.get("version") else None
    except Exception:                                # noqa: BLE001
        return None


def _page_open(url: str) -> bool:
    """ตัวที่รันอยู่มีหน้าเว็บเปิดอยู่หรือไม่ (รุ่น 2.69) — มี = สั่งให้หน้านั้นบอกผู้ใช้ว่าอยู่แท็บไหน แทนการเปิดแท็บใหม่ซ้อน"""
    peer = _peer(url)
    age = peer.get("page_age") if peer else None
    if not isinstance(age, (int, float)) or age > PAGE_LIVE:
        return False
    try:
        req = urllib.request.Request(url + "api/raise", data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        _LOCAL.open(req, timeout=5).read()
    except Exception:                                # noqa: BLE001
        return False
    return True


def _open_again(url: str) -> None:
    """เปิดโปรแกรมซ้ำ: มีหน้าเปิดอยู่แล้ว = ไม่เปิดแท็บใหม่ บอกให้สลับไปแท็บเดิม · ไม่มี = เปิดหน้าเว็บ"""
    if _page_open(url):
        _alert("RRS CAE เปิดอยู่แล้วในเบราว์เซอร์ — สลับไปที่แท็บ RRS CAE ที่เปิดไว้ (ชื่อแท็บจะขึ้นเครื่องหมาย ● ชั่วครู่)\n\n"
               f"ถ้าหาแท็บไม่เจอ พิมพ์ {url} ในช่องที่อยู่ของเบราว์เซอร์")
        return
    webbrowser.open(_open_url(url))


def _stop_peer(url: str) -> bool:
    """สั่งตัวที่รันอยู่ให้ปิด แล้วรอจนพอร์ตว่าง"""
    try:
        req = urllib.request.Request(url + "api/shutdown", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        _LOCAL.open(req, timeout=5).read()
    except Exception:                                # noqa: BLE001
        return False
    for _ in range(80):
        if not _running():
            return True
        time.sleep(0.25)
    return False


def _alert(msg: str) -> None:
    print(msg)
    if sys.platform == "win32" and "--no-browser" not in sys.argv:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "RRS CAE", 0x30)
        except Exception:                            # noqa: BLE001
            pass


def _handover(url: str) -> str:
    """พอร์ตมีคนถืออยู่: รุ่นนี้ใหม่กว่าก็ปิดตัวเก่าแล้วเปิดแทน ไม่อย่างนั้นใช้ตัวที่รันอยู่ต่อ

    เดิมเปิดไฟล์รุ่นใหม่ขณะที่รุ่นเก่ายังค้างรัน จะได้หน้าเว็บของรุ่นเก่ากลับมาโดยไม่มีอะไรบอก
    คืน "free" = พอร์ตว่างแล้ว · "" = ใช้ตัวที่รันอยู่ (เปิดหน้าเว็บตาม URL ที่ได้จาก _peer_url)
    """
    peer = _peer(url)
    if peer and system.is_newer((__version__, BUILD), (peer["version"], peer["build"])):
        print(f"พบ RRS CAE รุ่น {peer['version']} ค้างรันอยู่ — ปิดเพื่อเปิดรุ่น {__version__} แทน")
        if _stop_peer(url):
            system.REPLACED = peer["version"]
            return "free"
        _alert(f"RRS CAE รุ่น {peer['version']} ยังเปิดค้างอยู่และสั่งปิดจากรุ่นใหม่ไม่ได้\n\n"
               "ปิดหน้าต่างสีดำของ RRS CAE ทุกหน้าต่าง (หรือเมนู ไฟล์ › ปิดโปรแกรม ในหน้าเว็บ) "
               f"แล้วเปิดรุ่น {__version__} อีกครั้ง")
        return "stuck"
    if peer is None:
        time.sleep(1.0)
        peer = _peer(url)                    # ตัวที่รันอยู่อาจกำลังยุ่ง — ถามอีกครั้งก่อนสรุปว่าไม่ใช่ RRS CAE
    if peer is None:
        # รุ่น 2.70: เดิมบอกว่า "RRS CAE เปิดอยู่แล้ว" แล้วเปิดเบราว์เซอร์ไปที่โปรแกรมอื่นที่ถือพอร์ตนี้
        _alert(f"เปิด RRS CAE ไม่ได้ — พอร์ต {PORT} ของเครื่องนี้มีโปรแกรมอื่นใช้อยู่ หรือ RRS CAE ที่เปิดค้างไว้ไม่ตอบ\n\n"
               "ปิดหน้าต่างสีดำของ RRS CAE ที่ค้างอยู่ (ถ้ามี) หรือปิดโปรแกรมที่ใช้พอร์ตนี้ "
               "หรือรีสตาร์ตเครื่อง แล้วเปิด RRS CAE ใหม่")
        return "stuck"
    return ""


def _open_url(url: str) -> str:
    """ถ้าไฟล์ที่ดับเบิลคลิกเก่ากว่าตัวที่รันอยู่ ให้หน้าเว็บบอกผู้ใช้ว่ากำลังใช้รุ่นไหน"""
    peer = _peer(url)
    if peer and system.is_newer((peer["version"], peer["build"]), (__version__, BUILD)):
        return f"{url}?older={__version__}"
    return url


def _launch(url: str) -> int:
    """แอป macOS: เปิดเซิร์ฟเวอร์เป็นโปรเซสเบื้องหลังแล้วเปิดเบราว์เซอร์ ตัวเรียกจบทันที

    ถ้าแอปค้างรันอยู่เอง macOS จะไม่เปิดซ้ำเมื่อคลิกไอคอนอีกครั้ง หน้าเว็บที่ปิดไปแล้วจะเปิดกลับไม่ได้
    แยกเซิร์ฟเวอร์ออกไปจึงคลิกไอคอนเมื่อไรก็ได้หน้าเว็บ ปิดโปรแกรมที่เมนูไฟล์ › ปิดโปรแกรม
    """
    target = url
    if _running():
        state = _handover(url)
        if state == "stuck":
            return 1
        if not state:
            if _page_open(url):
                print(f"RRS CAE เปิดอยู่แล้วที่ {url} — ใช้แท็บที่เปิดไว้")
                return 0
            target = _open_url(url)
    if not _running():
        cmd = [sys.executable] + ([] if getattr(sys, "frozen", False)
                                  else ["-m", "rrs_cae.main"]) + ["--serve"]
        if system.REPLACED:
            cmd.append(f"--replaced={system.REPLACED}")
        repo.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(repo.DATA_DIR / "rrs_cae.log", "ab") as log:
            subprocess.Popen(cmd, cwd=HERE.parent, stdin=subprocess.DEVNULL, stdout=log,
                             stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(120):
            if _running():
                break
            time.sleep(0.25)
        else:
            print("เซิร์ฟเวอร์ไม่ขึ้น ดู", repo.DATA_DIR / "rrs_cae.log")
            return 1
    webbrowser.open(target)
    return 0


def _bind():
    try:
        return Server((HOST, PORT), Handler)
    except OSError:
        return None


def main():
    global SRV
    # หน้าต่างคำสั่ง Windows หรือการส่งออกไปไฟล์อาจใช้ cp874/cp1252 ซึ่งพิมพ์ข้อความบางตัวไม่ได้
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass
    url = f"http://{HOST}:{PORT}/"
    background = "--serve" in sys.argv
    for a in sys.argv:
        if a.startswith("--replaced="):
            system.REPLACED = a.split("=", 1)[1]
    if "--detach" in sys.argv or (getattr(sys, "frozen", False) and sys.platform == "darwin"
                                  and not background and "--no-browser" not in sys.argv):
        sys.exit(_launch(url))
    browser = not background and "--no-browser" not in sys.argv
    SRV = _bind()
    if SRV is None:
        # เปิดโปรแกรมซ้ำ (เช่นดับเบิลคลิกไอคอนอีกครั้ง) หรือเปิดรุ่นใหม่ขณะที่รุ่นเก่ายังค้างรันอยู่
        state = _handover(url)
        if state == "free":
            for _ in range(40):
                SRV = _bind()
                if SRV:
                    break
                time.sleep(0.25)
        if SRV is None:
            if state != "stuck":
                print(f"RRS CAE เปิดอยู่แล้วที่ {url}")
                if browser:
                    _open_again(url)
            return
    try:
        build()
    except Exception as e:                           # noqa: BLE001 — เปิดไม่ขึ้นต้องบอกผู้ใช้ว่าทำอะไรต่อ ไม่ปิดเงียบ
        import sqlite3
        SRV.server_close()
        if isinstance(e, sqlite3.DatabaseError):
            _alert("เปิด RRS CAE ไม่ได้ — ไฟล์ฐานข้อมูลเสียหายหรืออ่านไม่ได้\n\n"
                   f"ไฟล์: {repo.DB_PATH}\n({type(e).__name__}: {str(e)[:200]})\n\n"
                   "วิธีแก้: 1) เปลี่ยนชื่อไฟล์ rrs.db นี้เป็น rrs_เสีย.db (อย่าลบ)  2) เปิด RRS CAE ใหม่ จะได้ข้อมูลตั้งต้น  "
                   f"3) เมนู ไฟล์ › กู้คืนข้อมูล แล้วเลือกไฟล์สำรองล่าสุดในโฟลเดอร์\n{repo.DATA_DIR / 'backups'}")
        else:
            _alert("เปิด RRS CAE ไม่ได้ — เตรียมโฟลเดอร์ข้อมูลไม่สำเร็จ\n\n"
                   f"โฟลเดอร์: {repo.DATA_DIR}\n({type(e).__name__}: {str(e)[:300]})\n\n"
                   "ตรวจว่าดิสก์ไม่เต็มและโฟลเดอร์นี้เขียนได้ แล้วเปิดใหม่")
        sys.exit(1)
    print(f"RRS CAE {__version__}  —  {url}")
    print("ข้อมูล:", repo.DATA_DIR)
    print("ปิดโปรแกรมด้วย Ctrl+C หรือเมนูไฟล์ › ปิดโปรแกรม")
    if browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        SRV.serve_forever()
    except KeyboardInterrupt:
        pass
    print("\nปิดเรียบร้อย")
    SRV.server_close()


if __name__ == "__main__":
    main()
