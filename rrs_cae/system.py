"""ตัวโปรแกรมและโฟลเดอร์ข้อมูล: รุ่น อัปเดต สำรอง กู้คืน และการหาข้อมูลของรุ่นเก่า

ไม่มีงานคำนวณอยู่ในนี้ ทุกฟังก์ชันที่แตะฐานข้อมูลที่เปิดอยู่ต้องถูกเรียกขณะถือ LOCK ของ main
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import BUILD, SHA, __version__
from . import photos as _photos
from .db import repo

RELEASES = "https://github.com/RRSDUMP101/ZW3d-CAE/releases/tag/rrs-cae-windows"
UPDATE_URL = "https://api.github.com/repos/RRSDUMP101/ZW3d-CAE/releases/tags/rrs-cae-windows"

BACKUPS = repo.DATA_DIR / "backups"
STAGE = BACKUPS / ".stage"
META = repo.DATA_DIR / "install.json"
KEEP = {"auto": 14, "update": 6, "before_restore": 6}
MAX_UNZIP = 4 * 1024 ** 3
# โฟลเดอร์ไฟล์ของผู้ใช้ที่ไปกับไฟล์สำรองฉบับเต็มและการกู้คืน: ใบเซอร์ · Mesh จากไฟล์แบบ · รูปถ่ายประกอบผลวัด (2.13)
FILE_SUBS = ("certs", "cad", "measure_photos")
REPLACED = ""                 # รุ่นของตัวที่ค้างรันอยู่และถูกปิดให้ตอนเปิดรุ่นนี้


class Refuse(ValueError):
    """เหตุผลที่บอกผู้ใช้ได้ตรง ๆ"""


# ------------------------------------------------------------------ รุ่น
def ver(s) -> tuple:
    t = tuple(int(x) for x in re.findall(r"\d+", str(s or ""))[:4])
    return t + (0,) * (4 - len(t))


def is_newer(a, b) -> bool:
    """a ใหม่กว่า b ไหม — แต่ละตัวคือ (เลขรุ่น, เวลาสร้าง) เลขรุ่นเท่ากันจึงดูเวลาสร้าง"""
    if ver(a[0]) != ver(b[0]):
        return ver(a[0]) > ver(b[0])
    return bool(a[1]) and bool(b[1]) and str(a[1]) > str(b[1])


# -------------------------------------------------------------- บันทึกการติดตั้ง
def meta() -> dict:
    try:
        m = json.loads(META.read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def meta_save(m: dict) -> None:
    META.parent.mkdir(parents=True, exist_ok=True)
    tmp = META.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, META)


# ------------------------------------------------------------------ สรุปข้อมูล
def summary_con(con) -> dict:
    """จำนวนรายการไว้แสดงให้ผู้ใช้ และ sig ไว้เทียบว่าข้อมูลสองชุดเหมือนกันหรือไม่

    sig รวมเนื้อหาของตารางเล็กที่แก้ได้โดยจำนวนแถวไม่เปลี่ยน (ขนาดกระบะ วัสดุ ค่าตั้ง รุ่นรถ)
    ไม่อย่างนั้นโฟลเดอร์รุ่นเก่าที่แก้แค่ค่าพวกนี้จะดูเหมือนโฟลเดอร์ที่ยังไม่เคยใช้งาน
    """
    def q(sql):
        try:
            return con.execute(sql).fetchone()[0]
        except sqlite3.Error:
            return None
    latest = max((q(f"SELECT MAX({c}) FROM {t}") or "" for t, c in (
        ("fea_model", "updated_at"), ("study", "created_at"), ("heat", "created_at"),
        ("vehicle", "created_at"), ("zw3d_report", "created_at"))), default="")
    out = {"heats": q("SELECT COUNT(*) FROM heat") or 0, "studies": q("SELECT COUNT(*) FROM study") or 0,
           "models": q("SELECT COUNT(*) FROM fea_model") or 0, "vehicles": q("SELECT COUNT(*) FROM vehicle") or 0,
           "latest": latest}
    h = hashlib.sha1(json.dumps(out, sort_keys=True).encode())
    for t in ("body_spec", "material_card", "setting", "vehicle"):
        try:
            rows = con.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
        except sqlite3.Error:
            rows = []
        h.update(repr([tuple(r) for r in rows]).encode("utf-8", "replace"))
    out["sig"] = h.hexdigest()[:16]
    return out


def _open_ro(db: Path):
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        con.close()                 # ต้องปิดเอง ไม่อย่างนั้น Windows ยังล็อกไฟล์ไว้ ลบโฟลเดอร์พักไม่ได้
    # โฟลเดอร์อ่านอย่างเดียว: ฐานข้อมูลแบบ WAL เปิดอ่านอย่างเดียวธรรมดาไม่ได้
    return sqlite3.connect(db.as_uri() + "?immutable=1", uri=True)


def _rm(path: Path) -> None:
    """ลบโฟลเดอร์พัก — บน Windows ไฟล์ที่เพิ่งปิดอาจยังถูกโปรแกรมสแกนไวรัสถืออยู่ชั่วครู่ จึงลองซ้ำ"""
    for _ in range(8):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.15)


def _sweep() -> None:
    """ของค้างในโฟลเดอร์พักที่ไม่มีชุดไหนใช้แล้ว (ลบไม่ออกในรอบก่อน หรือเลือกไฟล์แล้วไม่ได้ยืนยัน)"""
    live = {st["tmp"] for st in STAGED.values() if st["tmp"]}
    for f in (list(STAGE.iterdir()) if STAGE.is_dir() else []):
        if f not in live and time.time() - f.stat().st_mtime > 60:
            if f.is_dir():
                shutil.rmtree(f, ignore_errors=True)
            else:
                try:
                    f.unlink()
                except OSError:
                    pass


def check_db(db: Path) -> dict:
    """ตรวจว่าเป็นฐานข้อมูล RRS CAE ที่ไม่เสีย แล้วคืนสรุป — ไม่ผ่านจะ raise Refuse"""
    try:
        con = _open_ro(db)
    except sqlite3.Error:
        raise Refuse("เปิดไฟล์ rrs.db ไม่ได้ ไฟล์อาจเสียหรือไม่ใช่ฐานข้อมูลของ RRS CAE")
    try:
        try:
            good = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.Error:
            good, tables = False, set()
        if not good:
            raise Refuse("ไฟล์ rrs.db เสียหาย (ตรวจความถูกต้องไม่ผ่าน) ลองใช้ไฟล์สำรองชุดอื่น")
        if not {"heat", "study", "body_spec"} <= tables:
            raise Refuse("ไฟล์ rrs.db นี้ไม่ใช่ฐานข้อมูลของ RRS CAE")
        return summary_con(con)
    finally:
        con.close()


# ------------------------------------------------------------------ สำรอง
def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def backup_write(con, dest: Path, full: bool, kind: str, note: str = "") -> dict:
    """ภาพนิ่งของฐานข้อมูล (และใบเซอร์ ภาพ 3 มิติ รูปถ่ายผลวัด ถ้า full) ลงไฟล์ zip — เขียนไฟล์ชั่วคราวก่อนแล้วเปลี่ยนชื่อ"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmpdb = dest.with_name(dest.name + ".db")
    part = dest.with_name(dest.name + ".part")
    for f in (tmpdb, part):
        f.unlink(missing_ok=True)
    try:
        d = sqlite3.connect(tmpdb)
        try:
            con.commit()
            con.backup(d)
            d.execute("PRAGMA journal_mode=DELETE")      # ไฟล์เดียวจบ เปิดได้แม้อยู่ในที่อ่านอย่างเดียว
            info = {"app": "RRS CAE", "format": 1, "version": __version__, "build": BUILD, "kind": kind,
                    "full": bool(full), "note": note, "created_at": repo.now(), "summary": summary_con(d)}
        finally:
            d.close()
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("backup.json", json.dumps(info, ensure_ascii=False, indent=1))
            z.write(tmpdb, "rrs.db")
            if full:
                for sub in FILE_SUBS:
                    base = repo.DATA_DIR / sub
                    for f in (sorted(base.rglob("*")) if base.is_dir() else []):
                        if f.is_file():
                            z.write(f, f"{sub}/{f.relative_to(base).as_posix()}")
        os.replace(part, dest)
    finally:
        for f in (tmpdb, part):
            f.unlink(missing_ok=True)
    info.update(file=dest.name, size=dest.stat().st_size)
    return info


def _prune() -> None:
    for kind, keep in KEEP.items():
        for f in sorted(BACKUPS.glob(f"{kind}_*.zip"), key=lambda p: p.name, reverse=True)[keep:]:
            f.unlink(missing_ok=True)


def backup_auto(con, kind: str = "auto", note: str = "") -> dict | None:
    """สำรองอัตโนมัติ (เฉพาะฐานข้อมูล) — แบบ auto ทำวันละครั้ง แบบอื่นทำทุกครั้งที่เรียก"""
    day = datetime.now().strftime("%Y%m%d")
    if kind == "auto" and any(BACKUPS.glob(f"auto_{day}_*.zip")):
        return None
    try:
        info = backup_write(con, BACKUPS / f"{kind}_{_stamp()}.zip", False, kind, note)
    except (OSError, sqlite3.Error):
        return None                       # ดิสก์เต็มหรือเขียนไม่ได้ ไม่ควรทำให้เปิดโปรแกรมไม่ขึ้น
    _prune()
    return info


def backups() -> list[dict]:
    out = []
    for f in sorted(BACKUPS.glob("*.zip") if BACKUPS.is_dir() else [], key=lambda p: p.name[-19:], reverse=True):
        try:
            with zipfile.ZipFile(f) as z:
                info = json.loads(z.read("backup.json"))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            continue
        out.append({"file": f.name, "kind": info.get("kind"), "created_at": info.get("created_at"),
                    "version": info.get("version"), "note": info.get("note") or "",
                    "summary": info.get("summary") or {}, "size": f.stat().st_size})
    return out


# ------------------------------------------------------------------ เตรียมกู้คืน
STAGED: dict[str, dict] = {}


def _stage(root: Path, tmp: Path | None, source: str, label: str) -> dict:
    try:
        summ = check_db(root / "rrs.db")
        man = {}
        if (root / "backup.json").is_file():
            try:
                man = json.loads((root / "backup.json").read_text(encoding="utf-8"))
            except ValueError:
                man = {}
        if man.get("version") and ver(man["version"]) > ver(__version__):
            raise Refuse(f"ไฟล์สำรองนี้มาจากรุ่น {man['version']} ซึ่งใหม่กว่าโปรแกรมที่เปิดอยู่ (รุ่น {__version__}) "
                         "อัปเดตโปรแกรมก่อนแล้วจึงกู้คืน")
    except Exception:
        if tmp:
            _rm(tmp)
        raise
    _sweep()
    for tok in sorted(STAGED, key=lambda k: STAGED[k]["t0"])[:-3]:      # เก็บไว้แค่ชุดล่าสุด
        _unstage(tok)
    tok = secrets.token_hex(8)
    files = sum(1 for sub in FILE_SUBS if (root / sub).is_dir()
                for f in (root / sub).rglob("*") if f.is_file())
    info = {"token": tok, "source": source, "label": label, "summary": summ, "files": files,
            "version": man.get("version") or "", "created_at": man.get("created_at") or "",
            "modified": datetime.fromtimestamp((root / "rrs.db").stat().st_mtime).astimezone().isoformat(
                timespec="seconds") if not man else ""}
    STAGED[tok] = {"root": root, "tmp": tmp, "t0": time.time(), "info": info}
    return info


def _unstage(tok: str) -> None:
    st = STAGED.pop(tok, None)
    if st and st["tmp"]:
        _rm(st["tmp"])


def stage_zip(zpath: Path, label: str) -> dict:
    """แตกเฉพาะไฟล์ข้อมูลออกจาก zip ไปพักไว้ รับทั้งไฟล์สำรองของโปรแกรมและ zip ของโฟลเดอร์ data รุ่นเก่า"""
    try:
        z = zipfile.ZipFile(zpath)
    except (zipfile.BadZipFile, OSError):
        raise Refuse("ไฟล์นี้เปิดแบบ .zip ไม่ได้ — เลือกไฟล์สำรองที่ได้จากเมนู ไฟล์ › สำรองข้อมูล")
    with z:
        items = {i.filename.replace("\\", "/"): i for i in z.infolist() if not i.is_dir()}
        dbs = sorted((n for n in items if PurePosixPath(n).name == "rrs.db"), key=lambda n: (n.count("/"), n))
        if not dbs:
            raise Refuse("ไม่พบ rrs.db ในไฟล์ zip นี้ — ต้องเป็นไฟล์สำรองของ RRS CAE หรือ zip ของโฟลเดอร์ data รุ่นเก่า")
        prefix = dbs[0][:-len("rrs.db")]
        want = {}
        for n, i in items.items():
            if not n.startswith(prefix):
                continue
            rel = n[len(prefix):]
            parts = PurePosixPath(rel).parts
            if not parts or any(p in ("..", ".") or ":" in p or p.startswith("/") for p in parts):
                continue
            if rel in ("rrs.db", "rrs.db-wal", "rrs.db-shm", "backup.json") or parts[0] in FILE_SUBS:
                want[rel] = i
        if sum(i.file_size for i in want.values()) > MAX_UNZIP:
            raise Refuse("ไฟล์สำรองใหญ่เกิน 4 GB เมื่อแตกออก")
        tmp = STAGE / secrets.token_hex(6)
        try:
            for rel, i in want.items():
                dest = tmp.joinpath(*PurePosixPath(rel).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
        except (OSError, zipfile.BadZipFile, RuntimeError):
            _rm(tmp)
            raise Refuse("แตกไฟล์ zip ไม่สำเร็จ ไฟล์อาจเสียหรือใส่รหัสผ่านไว้")
    return _stage(tmp, tmp, "zip", label)


def stage_path(text: str) -> dict:
    """ผู้ใช้วางที่อยู่ของโฟลเดอร์โปรแกรมเก่า โฟลเดอร์ data ไฟล์ rrs.db หรือไฟล์ .zip ที่อยู่ในเครื่อง"""
    raw = (text or "").strip().strip('"').strip("'").strip()
    if not raw:
        raise Refuse("ยังไม่ได้ใส่ที่อยู่โฟลเดอร์")
    p = Path(raw).expanduser()
    try:
        if p.is_file() and p.suffix.lower() == ".zip":
            return stage_zip(p, p.name)
        if p.is_file() and p.name == "rrs.db":
            p = p.parent
        elif p.is_file():
            p = p.parent                      # ชี้ที่ RRS_CAE.exe ก็ได้
        if not p.is_dir():
            raise Refuse(f"ไม่พบโฟลเดอร์ {raw} — เปิดโฟลเดอร์นั้นใน File Explorer แล้วคัดลอกที่อยู่จากแถบด้านบนมาวาง")
        root = next((d for d in (p, p / "data") if (d / "rrs.db").is_file()), None)
    except OSError:
        raise Refuse(f"เปิด {raw} ไม่ได้")
    if root is None:
        raise Refuse("ไม่พบ rrs.db ในโฟลเดอร์นี้หรือในโฟลเดอร์ data ข้างใน — ชี้ไปที่โฟลเดอร์ที่มีไฟล์ RRS_CAE.exe ของรุ่นเก่า")
    root = root.resolve()
    if root == repo.DATA_DIR.resolve():
        raise Refuse("โฟลเดอร์นี้คือข้อมูลที่โปรแกรมใช้อยู่ตอนนี้ ไม่ต้องนำเข้า")
    return _stage(root, None, "folder", str(root))


def stage_backup(name: str) -> dict:
    f = BACKUPS / Path(name or "").name
    if not name or f.suffix != ".zip" or not f.is_file():
        raise Refuse("ไม่พบไฟล์สำรองชุดนี้แล้ว")
    return stage_zip(f, f.name)


def restore(con, token: str) -> dict:
    """แทนข้อมูลปัจจุบันด้วยชุดที่พักไว้ — เก็บสำรองของปัจจุบันก่อนเสมอ กู้กลับได้จากรายการสำรอง"""
    st = STAGED.get(token or "")
    if not st:
        raise Refuse("ชุดข้อมูลที่เลือกไว้หมดอายุแล้ว เลือกไฟล์ใหม่อีกครั้ง")
    root = st["root"]
    undo = backup_auto(con, "before_restore", f"ก่อนกู้คืนจาก {st['info']['label']}")
    if undo is None:
        raise Refuse("สำรองข้อมูลปัจจุบันก่อนกู้คืนไม่สำเร็จ (ดิสก์เต็มหรือเขียนโฟลเดอร์ข้อมูลไม่ได้) จึงยังไม่กู้คืน")
    src = _open_ro(root / "rrs.db")
    try:
        con.commit()
        src.backup(con)
    finally:
        src.close()
    repo.init(con)                         # ตารางที่รุ่นของข้อมูลชุดนั้นยังไม่มี
    for sub in FILE_SUBS:
        if (root / sub).is_dir():
            shutil.copytree(root / sub, repo.DATA_DIR / sub, dirs_exist_ok=True)
    # รูปถ่ายผลวัดที่ฐานข้อมูลที่กู้มาไม่ได้อ้างถึง: ย้ายไปไว้ในโฟลเดอร์สำรอง (ไม่ลบ) ไม่ให้ค้างแบบลบจากหน้าจอไม่ได้
    ph_dir = BACKUPS / f"before_restore_photos_{_stamp()}"
    try:
        ph_back = _photos.recover(con, BACKUPS)        # รูปของชุดที่กู้มา ซึ่งการกู้คืนครั้งก่อนย้ายไปเก็บไว้
    except (OSError, ValueError):
        ph_back = 0
    try:
        ph_moved = _photos.prune(con, ph_dir)
    except OSError:
        ph_moved = 0
    m = meta()
    m["restored"] = {"at": repo.now(), "from": st["info"]["label"]}
    if st["info"]["source"] == "folder":
        m.setdefault("seen", {})[str(root)] = _sig(root)
    meta_save(m)
    _unstage(token)
    out = {"ok": True, "summary": summary_con(con), "undo": undo["file"], "from": st["info"]["label"]}
    if ph_moved:
        out["photos_moved"] = {"n": ph_moved, "dir": str(ph_dir)}
    if ph_back:
        out["photos_back"] = ph_back
    return out


# ------------------------------------------------------------------ ข้อมูลของรุ่นเก่า
def _sig(d: Path) -> str:
    out = []
    for ext in ("", "-wal"):
        f = Path(str(d / "rrs.db") + ext)
        if f.is_file():
            s = f.stat()
            out.append(f"{s.st_size}:{s.st_mtime_ns}")
    return "|".join(out)


def _scan_roots() -> list[Path]:
    if "RRS_CAE_SCAN" in os.environ:
        return [Path(x) for x in os.environ["RRS_CAE_SCAN"].split(os.pathsep) if x]
    if not getattr(sys, "frozen", False):
        return []                           # รันจากซอร์ส: ไม่ต้องไล่หาในเครื่องของนักพัฒนา
    home = Path.home()
    return [home / a / b if a else home / b for a in ("", "OneDrive")
            for b in ("Desktop", "Downloads", "Documents")]


def _scan(depth: int = 3, limit: int = 4000) -> list[Path]:
    """หาโฟลเดอร์โปรแกรมรุ่นเก่า (มี data/rrs.db) ในที่ที่คนมักแตก zip ไว้ — จำกัดความลึกและจำนวนโฟลเดอร์"""
    hits, seen, queue = [], 0, [(r, 0) for r in _scan_roots()]
    while queue and seen < limit:
        d, lv = queue.pop(0)
        seen += 1
        try:
            if (d / "data" / "rrs.db").is_file():
                hits.append((d / "data").resolve())
                continue
            if lv >= depth:
                continue
            for c in os.scandir(d):
                if c.is_dir(follow_symlinks=False) and not c.name.startswith((".", "$")):
                    queue.append((Path(c.path), lv + 1))
        except OSError:
            continue
    return hits


_FOUND: dict = {"list": None, "thread": None}


def scan_start() -> None:
    def work():
        try:
            _FOUND["list"] = _scan()
        except Exception:                                   # noqa: BLE001
            _FOUND["list"] = []
    t = threading.Thread(target=work, daemon=True)
    _FOUND["thread"] = t
    t.start()


def found(con) -> list[dict]:
    """ข้อมูลของรุ่นเก่าที่ยังไม่ได้นำเข้าและไม่เหมือนข้อมูลปัจจุบัน"""
    if _FOUND["thread"]:
        _FOUND["thread"].join(timeout=2.0)
    here = repo.DATA_DIR.resolve()
    dirs, out = [], []
    for d in repo.legacy_dirs() + (_FOUND["list"] or []):
        if d not in dirs and d != here and (d / "rrs.db").is_file():
            dirs.append(d)
    if not dirs:
        return out
    seen, cur = meta().get("seen") or {}, summary_con(con)
    seed = None
    if (repo.SEED_DIR / "rrs.db").is_file():
        try:
            seed = check_db(repo.SEED_DIR / "rrs.db")
        except Refuse:
            seed = None
    for d in dirs:
        if seen.get(str(d)) == _sig(d):
            continue
        try:
            s = check_db(d / "rrs.db")
        except (Refuse, OSError):
            continue
        if s == cur or s == seed:                  # สำเนาของข้อมูลปัจจุบัน หรือโฟลเดอร์ที่ยังไม่เคยใช้งาน
            continue
        out.append({"path": str(d), "summary": s,
                    "modified": datetime.fromtimestamp((d / "rrs.db").stat().st_mtime).astimezone().isoformat(
                        timespec="seconds")})
    return out


def dismiss(path: str) -> None:
    d = Path(path or "")
    if (d / "rrs.db").is_file():
        m = meta()
        m.setdefault("seen", {})[str(d)] = _sig(d)
        meta_save(m)


# ------------------------------------------------------------------ ตรวจรุ่นใหม่
_UPD: dict = {"at": 0.0, "res": None}
MARK = re.compile(r"rrs-cae:\s*(\{.*?\})")


def update_parse(obj: dict) -> tuple[str, str, str]:
    """รับได้ทั้งไฟล์ {"version","build","url"} ตรง ๆ และข้อมูล Release ของ GitHub"""
    if obj.get("version"):
        return str(obj["version"]), str(obj.get("build") or ""), str(obj.get("url") or "")
    m = MARK.search(obj.get("body") or "")
    if m:
        try:
            j = json.loads(m.group(1))
            return str(j.get("version") or ""), str(j.get("build") or ""), str(obj.get("html_url") or "")
        except ValueError:
            pass
    m = re.search(r"RRS CAE\s+(\d+(?:\.\d+)+)", obj.get("name") or "")
    return (m.group(1) if m else ""), "", str(obj.get("html_url") or "")


def update_check(force: bool = False) -> dict:
    """ถามหน้า Releases ว่ารุ่นล่าสุดคือรุ่นไหน — ที่เก็บแบบส่วนตัวตอบไม่ได้ จึงบอกตรง ๆ ว่าตรวจเองไม่ได้"""
    if _UPD["res"] is not None and not force and time.time() - _UPD["at"] < 6 * 3600:
        return _UPD["res"]
    url = os.environ.get("RRS_CAE_UPDATE_URL") or UPDATE_URL
    res = {"ok": False, "reason": "offline", "url": RELEASES, "checked_at": repo.now()}
    try:
        ctx = ssl.create_default_context()
        try:
            import certifi                                    # แอป macOS ที่แพ็กแล้วไม่มีใบรับรองของระบบ
            ctx.load_verify_locations(certifi.where())
        except Exception:                                     # noqa: BLE001
            pass
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "RRS-CAE"})
        with urllib.request.urlopen(req, timeout=6, context=ctx) as r:
            obj = json.loads(r.read(2_000_000))
        v, b, link = update_parse(obj if isinstance(obj, dict) else {})
        if v:
            res.update(ok=True, reason="", latest=v, latest_build=b, url=link or RELEASES,
                       newer=is_newer((v, b), (__version__, BUILD)))
        else:
            res["reason"] = "unknown"
    except urllib.error.HTTPError as e:
        res["reason"] = "private" if e.code in (401, 403, 404) else "offline"
    except Exception:                                         # noqa: BLE001
        pass
    _UPD.update(at=time.time(), res=res)
    return res


def update_start() -> None:
    threading.Thread(target=update_check, daemon=True).start()


# ------------------------------------------------------------------ เปิดโปรแกรม
def boot(con) -> None:
    """เรียกครั้งเดียวหลังเปิดฐานข้อมูล: จดว่ารุ่นไหนใช้ข้อมูลชุดนี้ และสำรองก่อนที่รุ่นใหม่จะเริ่มเขียน"""
    m = meta()
    notice = None
    if repo.SEEDED:
        m.update(origin=repo.SEEDED["origin"], source=repo.SEEDED["from"], created_at=repo.now())
        if repo.SEEDED["origin"] == "migrated":
            src = Path(repo.SEEDED["from"])
            m.setdefault("seen", {})[str(src)] = _sig(src)
            notice = {"kind": "migrated", "from": str(src)}
        else:
            notice = {"kind": "fresh"}
    else:
        prev = (m.get("last_version") or "", m.get("last_build") or "")
        if prev != (__version__, BUILD):
            b = backup_auto(con, "update", f"ก่อนเปิดด้วยรุ่น {__version__} (เดิม {prev[0] or 'ก่อน 2.8'})")
            if ver(prev[0]) != ver(__version__):
                notice = {"kind": "updated", "from": prev[0], "backup": b["file"] if b else ""}
        else:
            backup_auto(con)
    if REPLACED:
        notice = dict(notice or {"kind": "updated", "from": REPLACED, "backup": ""}, replaced=REPLACED)
    if notice:
        m["notice"] = dict(notice, id=secrets.token_hex(4), to=__version__)
    m.update(last_version=__version__, last_build=BUILD)
    try:
        meta_save(m)
    except OSError:
        pass
    shutil.rmtree(STAGE, ignore_errors=True)              # ของค้างจากการกู้คืนที่ไม่ได้ยืนยัน
    scan_start()
    update_start()


def ack(notice_id: str) -> None:
    m = meta()
    if (m.get("notice") or {}).get("id") == notice_id:
        m.pop("notice", None)
        meta_save(m)


def info(con) -> dict:
    backup_auto(con)
    m = meta()
    return {"version": __version__, "build": BUILD, "sha": SHA, "data_dir": str(repo.DATA_DIR),
            "backup_dir": str(BACKUPS), "summary": summary_con(con), "notice": m.get("notice"),
            "restored": m.get("restored"), "found": found(con), "backups": backups()[:12],
            "update": _UPD["res"] or {"pending": True, "url": RELEASES}, "releases": RELEASES,
            "platform": sys.platform, "packed": bool(getattr(sys, "frozen", False))}


def open_data_dir() -> None:
    p = str(repo.DATA_DIR)
    try:
        if sys.platform == "win32":
            os.startfile(p)                                   # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        raise Refuse(f"เปิดโฟลเดอร์ให้อัตโนมัติไม่ได้ เปิดเองได้ที่ {p}")
