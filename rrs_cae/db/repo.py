"""ชั้นอ่านเขียนฐานข้อมูล — ไม่มี logic ธุรกิจอยู่ในนี้"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import grades
from ..fea.specver import SPEC_VERSION, migrate_saved      # ไม่ใช้ numpy

ROOT = Path(__file__).resolve().parent.parent


def _exe_dir() -> Path:
    return Path(sys.executable).resolve().parent


def _data_dir() -> Path:
    """โฟลเดอร์ข้อมูล — ที่เดียวต่อผู้ใช้หนึ่งคนบนเครื่อง ไม่ผูกกับโฟลเดอร์ที่วางไฟล์โปรแกรม

    รุ่น 2.7 ลงไปเก็บไว้ในโฟลเดอร์ data ข้าง RRS_CAE.exe: ดาวน์โหลดรุ่นใหม่ไปแตกอีกโฟลเดอร์ก็ได้ทะเบียนว่าง
    แตก zip ทับโฟลเดอร์เดิมก็โดนข้อมูลตั้งต้นทับ ตั้งแต่ 2.8 จึงแยกข้อมูลออกจากตัวโปรแกรม
    (โค้ดใน .exe แตกไว้ในโฟลเดอร์ชั่วคราวที่ถูกลบทุกครั้งที่ปิด เก็บข้อมูลข้างโค้ดไม่ได้อยู่แล้ว)
    """
    if os.environ.get("RRS_CAE_DATA"):
        return Path(os.environ["RRS_CAE_DATA"]).expanduser().resolve()
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            # แอป .app ถูกเซ็นไว้และ Gatekeeper อาจย้ายไปรันในโฟลเดอร์อ่านอย่างเดียว เขียนข้างตัวแอปไม่ได้
            return Path.home() / "Library" / "Application Support" / "RRS CAE"
        if sys.platform == "win32":
            base = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
            return Path(base) / "RRS CAE"
        return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "RRS CAE"
    return ROOT / "data"


DATA_DIR = _data_dir()
DB_PATH = DATA_DIR / "rrs.db"
CERT_DIR = DATA_DIR / "certs"
# รูปถ่ายประกอบผลวัด (2.13): data/measure_photos/<เลขที่ผลวัด>/<ไฟล์> — ไปกับไฟล์สำรอง ไม่ติดไปกับตัวโปรแกรม
PHOTO_DIR = DATA_DIR / "measure_photos"
SCHEMA = Path(__file__).resolve().parent / "schema.sql"
# ข้อมูลตั้งต้นที่แพ็กมากับโปรแกรม (build_exe.bat / build_mac.sh) — คัดลอกไปโฟลเดอร์ข้อมูลเฉพาะครั้งแรก
SEED_DIR = ROOT / "starter_data"
# โฟลเดอร์ย่อยที่เป็นข้อมูลของผู้ใช้ (นอกจาก rrs.db) — ccx และ backups สร้างใหม่ได้ ไม่ต้องย้าย
DATA_SUBDIRS = ("certs", "cad", "exports", "measure_photos")
MOVED_NOTE = "ข้อมูลย้ายแล้ว_อ่านก่อน.txt"

JSON_FIELDS = ("specimens", "products")


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def legacy_dirs() -> list[Path]:
    """โฟลเดอร์ data ของรุ่น 2.7 ลงไป: ข้างไฟล์โปรแกรม และที่ตัวติดตั้งเคยวางไว้"""
    out = [Path(x) for x in os.environ.get("RRS_CAE_LEGACY", "").split(os.pathsep) if x]
    if getattr(sys, "frozen", False) and sys.platform != "darwin":
        out.append(_exe_dir() / "data")
        if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
            out.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "RRS CAE" / "data")
    seen, res = set(), []
    for d in out:
        try:
            d = d.expanduser().resolve()
        except OSError:
            continue
        if d != DATA_DIR and d not in seen:
            seen.add(d)
            res.append(d)
    return res


def copy_db(src: Path, dst: Path) -> None:
    """คัดลอกฐานข้อมูลแบบได้ภาพนิ่งที่ครบ แม้โปรแกรมรุ่นเก่ายังเปิดไฟล์นั้นอยู่ (มีข้อมูลค้างใน -wal)"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        s = sqlite3.connect(src.as_uri() + "?mode=ro", uri=True)
        try:
            d = sqlite3.connect(dst)
            try:
                s.backup(d)
            finally:
                d.close()
        finally:
            s.close()
    except sqlite3.Error:
        # โฟลเดอร์อ่านอย่างเดียว (แผ่น CD, ไดรฟ์ที่ล็อก) เปิดแบบ WAL ไม่ได้ — คัดลอกไฟล์ตรง ๆ
        for ext in ("", "-wal", "-shm"):
            f = Path(str(src) + ext)
            if f.is_file():
                shutil.copy2(f, str(dst) + ext)


def copy_data(src: Path, dst: Path) -> list[str]:
    """คัดลอกข้อมูลผู้ใช้ทั้งชุดจากโฟลเดอร์ข้อมูลหนึ่งไปอีกโฟลเดอร์ ไม่ลบต้นทาง — คืนรายการที่คัดลอกไม่ได้

    รุ่น 2.70: ไฟล์แนบที่อ่านไม่ได้ไฟล์เดียวต้องไม่ทำให้โปรแกรมเปิดไม่ขึ้น (ข้ามแล้วรายงาน) และฐานข้อมูลถูกวางเป็นชื่อจริง
    เป็นขั้นสุดท้าย — ถ้าถูกขัดจังหวะกลางทาง ครั้งหน้าจะย้ายใหม่ ไม่เหลือ rrs.db ว่างเปล่าที่ทำให้ข้ามการย้าย"""
    dst.mkdir(parents=True, exist_ok=True)
    skipped = []
    for sub in DATA_SUBDIRS:
        if (src / sub).is_dir():
            try:
                shutil.copytree(src / sub, dst / sub, dirs_exist_ok=True)
            except (shutil.Error, OSError) as e:
                skipped.append(f"{sub}: {str(e)[:300]}")
    part = dst / "rrs.db.part"
    for ext in ("", "-wal", "-shm"):
        Path(str(part) + ext).unlink(missing_ok=True)
    copy_db(src / "rrs.db", part)
    for ext in ("-wal", "-shm"):
        if Path(str(part) + ext).is_file():
            os.replace(str(part) + ext, str(dst / "rrs.db") + ext)
    os.replace(part, dst / "rrs.db")
    return skipped


SEEDED: dict | None = None      # เปิดครั้งนี้เพิ่งสร้างโฟลเดอร์ข้อมูล: {"origin": "seed" | "migrated", "from": พาธ}


def seed() -> dict | None:
    """เปิดครั้งแรกบนเครื่องนี้: ย้ายข้อมูลจากรุ่นเก่าถ้ามี ไม่มีจึงใช้ข้อมูลตั้งต้นที่แพ็กมา ไม่ทับฐานข้อมูลที่มีอยู่"""
    global SEEDED
    if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        return None
    if DB_PATH.exists():                     # ไฟล์ว่างจากการย้ายที่ถูกขัดจังหวะในรุ่นก่อน 2.70 — ทำใหม่
        for ext in ("", "-wal", "-shm"):
            Path(str(DB_PATH) + ext).unlink(missing_ok=True)
    for d in legacy_dirs():
        if (d / "rrs.db").is_file():
            skipped = copy_data(d, DATA_DIR)
            try:
                (d / MOVED_NOTE).write_text(
                    "RRS CAE รุ่น 2.8 ขึ้นไปเก็บข้อมูลไว้ที่เดียวต่อเครื่อง ไม่อยู่ข้างไฟล์โปรแกรมแล้ว\n"
                    f"ข้อมูลในโฟลเดอร์นี้ถูกคัดลอกไปที่\n  {DATA_DIR}\nเมื่อ {now()}\n\n"
                    "โฟลเดอร์นี้เป็นสำเนาเก่า โปรแกรมไม่ใช้แล้ว เก็บไว้เป็นสำรองหรือลบได้\n"
                    "อย่าเปิด RRS_CAE.exe รุ่นเก่าอีก เพราะจะบันทึกลงสำเนาเก่านี้ ไม่ใช่ข้อมูลจริง\n",
                    encoding="utf-8")
            except OSError:
                pass
            SEEDED = {"origin": "migrated", "from": str(d), "skipped": skipped}
            for s in skipped:
                print("ย้ายข้อมูลรุ่นเก่า: คัดลอกไม่ได้ —", s)
            return SEEDED
    if (SEED_DIR / "rrs.db").is_file():
        shutil.copytree(SEED_DIR, DATA_DIR, dirs_exist_ok=True, ignore=shutil.ignore_patterns(
            "backups", "ccx", "cad", "exports", "measure_photos", "install.json", "ai_key.*", "*.log", "*.db-wal", "*.db-shm"))
        SEEDED = {"origin": "seed", "from": ""}
        return SEEDED
    return None


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    # ข้อมูลจากรุ่นก่อน 2.10 เก็บเฉพาะฉบับล่าสุด: ลงเป็นฉบับแรกในประวัติ
    con.execute("INSERT OR IGNORE INTO fea_rev (model_id,rev,name,spec,status,summary,saved_at) "
                "SELECT id,rev,name,spec,status,summary,updated_at FROM fea_model")
    for g in grades.as_dicts():
        cols = ",".join(g)
        marks = ",".join("?" * len(g))
        con.execute(
            f"INSERT INTO grade ({cols}) VALUES ({marks}) "
            f"ON CONFLICT(name) DO NOTHING", tuple(g.values()))
    if not con.execute("SELECT 1 FROM body_spec WHERE is_active=1").fetchone():
        con.execute(
            "INSERT INTO body_spec (name,len_mm,wid_mm,ht_mm,payload_kg,df,"
            "cargo_key,is_active,created_at) VALUES (?,?,?,?,?,?,?,1,?)",
            ("กระบะ champ", 2670, 1960, 300, 1800, 1.5, "sand", now()))
    if not con.execute("SELECT 1 FROM vehicle").fetchone():
        # พิกัดจาก Ford BEMM E455418 (03/2026) — ฐานล้อและน้ำหนักรถเปล่าต้องกรอกจากใบชั่งจริง
        con.execute(
            "INSERT INTO vehicle (name,gvm,gawr_f,gawr_r,gcm,crew_kg,note,created_at) VALUES (?,?,?,?,?,?,?,?)",
            ("Ford Ranger Super Duty Single Cab", 4500, 1900, 2800, 8000, 150,
             "พิกัดจาก Ford BEMM E455418 (03/2026) · ฐานล้อ น้ำหนักรถเปล่า และระยะหน้ากระบะ ต้องกรอกจากรถจริง",
             now()))
    con.commit()


def row_to_dict(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for f in JSON_FIELDS:
        if f in d and isinstance(d[f], str) and d[f]:
            try:
                d[f] = json.loads(d[f])
            except json.JSONDecodeError:
                pass
    return d


def rows(con, sql, args=()) -> list[dict]:
    return [row_to_dict(r) for r in con.execute(sql, args).fetchall()]


def one(con, sql, args=()) -> dict | None:
    return row_to_dict(con.execute(sql, args).fetchone())


# ----------------------------------------------------------------- grade
def grades_all(con) -> list[dict]:
    return rows(con, "SELECT * FROM grade ORDER BY name")


def grade_get(con, name) -> dict | None:
    return one(con, "SELECT * FROM grade WHERE name=?", (name,))


# -------------------------------------------------------------- supplier
def supplier_id(con, name: str, role: str = "seller") -> int | None:
    if not name:
        return None
    name = name.strip()
    r = con.execute("SELECT id FROM supplier WHERE name=?", (name,)).fetchone()
    if r:
        return r["id"]
    cur = con.execute("INSERT INTO supplier (name, role) VALUES (?,?)",
                      (name, role))
    return cur.lastrowid


# ------------------------------------------------------------------ cert
CERT_FIELDS = ("cert_no cert_date standard grade_name order_no do_no thk width "
               "form spec_ys_min spec_ts_min spec_ts_max spec_el_min "
               "recv_date po_rrs pdf_path source").split()


def cert_by_no(con, cert_no) -> dict | None:
    return one(con, "SELECT * FROM cert WHERE cert_no=?", (cert_no,))


def cert_upsert(con, data: dict) -> int:
    """สร้างใบเซอร์ใหม่ หรืออัปเดตถ้า cert_no มีอยู่แล้ว"""
    seller = supplier_id(con, data.get("seller", ""), "seller")
    mill = supplier_id(con, data.get("mill", ""), "mill")
    vals = {k: data.get(k) for k in CERT_FIELDS}
    vals["seller_id"], vals["mill_id"] = seller, mill
    exist = cert_by_no(con, vals["cert_no"])
    if exist:
        sets = ",".join(f"{k}=COALESCE(?,{k})" for k in vals)
        con.execute(f"UPDATE cert SET {sets} WHERE id=?",
                    (*vals.values(), exist["id"]))
        return exist["id"]
    vals["created_at"] = now()
    cols = ",".join(vals)
    cur = con.execute(f"INSERT INTO cert ({cols}) VALUES "
                      f"({','.join('?' * len(vals))})", tuple(vals.values()))
    return cur.lastrowid


# ------------------------------------------------------------------ heat
HEAT_FIELDS = ("heat_no mass_kg c si mn p s cr mo ni al als b cu n nb ti v "
               "ce_cert pcm_cert ys ts el sample_no specimens products note"
               ).split()


def heat_by_no(con, heat_no) -> dict | None:
    return one(con, "SELECT * FROM heat WHERE heat_no=?", (heat_no,))


def _heat_vals(data: dict) -> dict:
    v = {}
    for k in HEAT_FIELDS:
        x = data.get(k)
        v[k] = json.dumps(x, ensure_ascii=False) if k in JSON_FIELDS and x is not None else x
    return v


def heat_upsert(con, cert_id: int, data: dict) -> tuple[int, bool]:
    """คืน (heat_id, created) — created=False แปลว่าอัปเดตของเดิม"""
    vals = _heat_vals(data)
    exist = heat_by_no(con, vals["heat_no"])
    if exist:
        sets = ",".join(f"{k}=?" for k in vals)
        con.execute(f"UPDATE heat SET {sets}, cert_id=? WHERE id=?",
                    (*vals.values(), cert_id, exist["id"]))
        return exist["id"], False
    vals["cert_id"] = cert_id
    vals["created_at"] = now()
    cols = ",".join(vals)
    cur = con.execute(f"INSERT INTO heat ({cols}) VALUES "
                      f"({','.join('?' * len(vals))})", tuple(vals.values()))
    return cur.lastrowid, True


HEAT_VIEW = """
SELECT h.*, c.cert_no, c.cert_date, c.standard, c.grade_name, c.thk, c.width,
       c.form, c.order_no, c.do_no, c.recv_date, c.po_rrs, c.pdf_path,
       c.source, c.spec_ys_min, c.spec_ts_min, c.spec_ts_max, c.spec_el_min,
       s.name AS seller, m.name AS mill
FROM heat h
JOIN cert c ON c.id = h.cert_id
LEFT JOIN supplier s ON s.id = c.seller_id
LEFT JOIN supplier m ON m.id = c.mill_id
"""


def heats_all(con) -> list[dict]:
    return rows(con, HEAT_VIEW + " ORDER BY c.thk, h.heat_no")


def heat_full(con, heat_id) -> dict | None:
    return one(con, HEAT_VIEW + " WHERE h.id=?", (heat_id,))


def heat_delete(con, heat_id) -> None:
    con.execute("DELETE FROM heat WHERE id=?", (heat_id,))


# --------------------------------------------------------- material card
def materials_all(con) -> list[dict]:
    return rows(con, """
        SELECT mc.*, h.heat_no, h.ys AS heat_ys, h.ts AS heat_ts
        FROM material_card mc LEFT JOIN heat h ON h.id = mc.heat_id
        ORDER BY mc.src DESC, mc.name""")


def material_upsert(con, data: dict) -> int:
    f = ("name", "grade_name", "src", "heat_id", "df_mat", "note")
    vals = {k: data.get(k) for k in f}
    vals.setdefault("df_mat", 1.5)
    r = con.execute("SELECT id FROM material_card WHERE name=?",
                    (vals["name"],)).fetchone()
    if r:
        sets = ",".join(f"{k}=?" for k in vals)
        con.execute(f"UPDATE material_card SET {sets} WHERE id=?",
                    (*vals.values(), r["id"]))
        return r["id"]
    vals["created_at"] = now()
    cols = ",".join(vals)
    cur = con.execute(f"INSERT INTO material_card ({cols}) VALUES "
                      f"({','.join('?' * len(vals))})", tuple(vals.values()))
    return cur.lastrowid


def material_delete(con, mid) -> None:
    con.execute("DELETE FROM material_card WHERE id=?", (mid,))


# ------------------------------------------------------------- body spec
def body_active(con) -> dict | None:
    return one(con, "SELECT * FROM body_spec WHERE is_active=1 "
                    "ORDER BY id DESC LIMIT 1")


def body_update(con, data: dict) -> dict:
    cur = body_active(con)
    f = ("name", "len_mm", "wid_mm", "ht_mm", "payload_kg", "df", "cargo_key",
         "design_thk", "design_span")
    vals = {k: data[k] for k in f if k in data}
    if cur and vals:
        sets = ",".join(f"{k}=?" for k in vals)
        con.execute(f"UPDATE body_spec SET {sets} WHERE id=?",
                    (*vals.values(), cur["id"]))
    return body_active(con)


# ----------------------------------------------------------------- study
STUDY_FIELDS = ("name part so_no customer material_id body_id thk span "
                "pressure cargo_name allow_mpa exp_lo exp_hi defl_lo defl_hi "
                "fos_actual stress_actual z3_file note").split()


def studies_all(con) -> list[dict]:
    out = rows(con, """
        SELECT s.*, mc.name AS material_name
        FROM study s LEFT JOIN material_card mc ON mc.id = s.material_id
        ORDER BY s.id DESC""")
    for s in out:
        s["heats"] = [r["heat_no"] for r in con.execute(
            "SELECT h.heat_no FROM study_heat sh JOIN heat h ON h.id=sh.heat_id"
            " WHERE sh.study_id=? ORDER BY h.heat_no", (s["id"],))]
    return out


def study_get(con, sid) -> dict | None:
    for s in studies_all(con):
        if s["id"] == sid:
            return s
    return None


def study_create(con, data: dict, heat_ids: list[int]) -> int:
    vals = {k: data.get(k) for k in STUDY_FIELDS}
    vals["created_at"] = now()
    cols = ",".join(vals)
    cur = con.execute(f"INSERT INTO study ({cols}) VALUES "
                      f"({','.join('?' * len(vals))})", tuple(vals.values()))
    sid = cur.lastrowid
    for hid in heat_ids:
        con.execute("INSERT OR IGNORE INTO study_heat (study_id, heat_id) "
                    "VALUES (?,?)", (sid, hid))
    return sid


def study_patch(con, sid: int, data: dict) -> None:
    vals = {k: v for k, v in data.items() if k in STUDY_FIELDS}
    if not vals:
        return
    sets = ",".join(f"{k}=?" for k in vals)
    con.execute(f"UPDATE study SET {sets} WHERE id=?", (*vals.values(), sid))


def study_delete(con, sid) -> None:
    con.execute("DELETE FROM study WHERE id=?", (sid,))


# ------------------------------------------------------------ zw3d report
def zw3d_report_add(con, result: dict, payload: str) -> int:
    cur = con.execute(
        "INSERT INTO zw3d_report (study_name, zw3d_file, ok, payload, result, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (result.get("study"), result.get("zw3d_file"), 1 if result.get("ok") else 0,
         payload, json.dumps(result, ensure_ascii=False), now()))
    return cur.lastrowid


def zw3d_reports(con, limit: int = 20) -> list[dict]:
    out = []
    for r in con.execute("SELECT * FROM zw3d_report ORDER BY id DESC LIMIT ?", (limit,)):
        d = dict(r)
        d["result"] = json.loads(d["result"])
        d.pop("payload", None)
        out.append(d)
    return out


def zw3d_report_delete(con, rid: int) -> None:
    con.execute("DELETE FROM zw3d_report WHERE id=?", (rid,))


# ---------------------------------------------------------------- vehicle
VEHICLE_FIELDS = ("name wheelbase kerb_front kerb_rear gvm gawr_f gawr_r gcm body_x0 "
                  "crew_kg kit_kg note").split()


def vehicles_all(con) -> list[dict]:
    return rows(con, "SELECT * FROM vehicle ORDER BY name")


def vehicle_upsert(con, data: dict) -> int:
    vals = {k: data.get(k) for k in VEHICLE_FIELDS if k in data}
    if not vals.get("name"):
        raise ValueError("ต้องระบุชื่อรุ่นรถ")
    old = one(con, "SELECT id FROM vehicle WHERE name=?", (vals["name"],))
    if old:
        sets = ",".join(f"{k}=?" for k in vals)
        con.execute(f"UPDATE vehicle SET {sets} WHERE id=?", (*vals.values(), old["id"]))
        return old["id"]
    vals["created_at"] = now()
    cur = con.execute(f"INSERT INTO vehicle ({','.join(vals)}) VALUES ({','.join('?' * len(vals))})",
                      tuple(vals.values()))
    return cur.lastrowid


def vehicle_delete(con, vid: int) -> None:
    con.execute("DELETE FROM vehicle WHERE id=?", (vid,))


# -------------------------------------------------------------- fea model
def _fea_row(r) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    # แบบที่บันทึกจากโปรแกรมรุ่นเก่า: เติมค่าที่เพิ่มภายหลังให้ได้โครงสร้างเดิม (ไม่ใช่ค่าตั้งต้นของรุ่นนี้)
    d["spec"] = migrate_saved(json.loads(d["spec"]))
    d["summary"] = json.loads(d["summary"]) if d.get("summary") else None
    return d


def fea_models(con) -> list[dict]:
    return [_fea_row(r) for r in con.execute("SELECT * FROM fea_model ORDER BY updated_at DESC, id DESC")]


def fea_model_get(con, mid: int) -> dict | None:
    return _fea_row(con.execute("SELECT * FROM fea_model WHERE id=?", (mid,)).fetchone())


def fea_model_save(con, mid: int | None, name: str, kind: str, spec: dict,
                   status: str | None, summary: dict | None, so_no: str | None = None) -> int:
    js = json.dumps({**spec, "v": spec.get("v") or SPEC_VERSION}, ensure_ascii=False)     # รุ่นของรูปแบบค่าแบบ
    sm = json.dumps(summary, ensure_ascii=False) if summary is not None else None
    if mid and fea_model_get(con, mid):
        con.execute("UPDATE fea_model SET name=?, kind=?, spec=?, status=?, summary=?, so_no=?, "
                    "rev=rev+1, updated_at=? WHERE id=?",
                    (name, kind, js, status, sm, so_no, now(), mid))
    else:
        mid = con.execute("INSERT INTO fea_model (name,kind,spec,status,summary,rev,so_no,created_at,updated_at)"
                          " VALUES (?,?,?,?,?,1,?,?,?)", (name, kind, js, status, sm, so_no, now(), now())).lastrowid
    # ทุกครั้งที่บันทึก = ฉบับใหม่ในประวัติ ฉบับเก่าไม่ถูกเขียนทับ
    con.execute("INSERT OR REPLACE INTO fea_rev (model_id,rev,name,spec,status,summary,saved_at) "
                "SELECT id,rev,name,spec,status,summary,updated_at FROM fea_model WHERE id=?", (mid,))
    return mid


def fea_model_delete(con, mid: int) -> None:
    con.execute("DELETE FROM fea_measure WHERE model_id=?", (mid,))
    con.execute("DELETE FROM fea_event WHERE model_id=?", (mid,))
    con.execute("DELETE FROM fea_work WHERE model_id=?", (mid,))
    con.execute("DELETE FROM fea_rev WHERE model_id=?", (mid,))
    con.execute("DELETE FROM fea_model WHERE id=?", (mid,))


def fea_revs(con, mid: int | None = None, light: bool = False) -> list[dict]:
    """ประวัติฉบับ (ไม่รวมค่าทั้งแบบและภาพ) — เรียงแบบ แล้วฉบับใหม่ก่อน · light = ไม่อ่านผล (ใช้ทำรายการเลือก)"""
    q = ("SELECT model_id, rev, name, status, saved_at, images IS NOT NULL AS has_images, "
         + ("NULL AS summary" if light else "summary") + " FROM fea_rev"
         + (" WHERE model_id=?" if mid else "") + " ORDER BY model_id, rev DESC")
    out = []
    for r in con.execute(q, (mid,) if mid else ()):
        d = dict(r)
        d["summary"] = json.loads(d["summary"]) if d.get("summary") else None
        out.append(d)
    return out


def fea_rev_get(con, mid: int, rev: int) -> dict | None:
    d = _fea_row(con.execute("SELECT * FROM fea_rev WHERE model_id=? AND rev=?", (mid, rev)).fetchone())
    if d:
        d["images"] = json.loads(d["images"]) if d.get("images") else []
    return d


def fea_rev_images(con, mid: int, rev: int, images: list) -> bool:
    cur = con.execute("UPDATE fea_rev SET images=? WHERE model_id=? AND rev=?",
                      (json.dumps(images, ensure_ascii=False) if images else None, mid, rev))
    return cur.rowcount > 0


# ------------------------------------------- ใบสั่งงานช่างที่เก็บกับฉบับ (2.63)
def fea_work_add(con, mid: int, rev: int, data: dict) -> bool:
    """เขียนครั้งเดียวต่อฉบับ — ฉบับที่มีใบอยู่แล้วไม่ถูกเขียนทับ"""
    cur = con.execute("INSERT OR IGNORE INTO fea_work (model_id,rev,data,created_at) VALUES (?,?,?,?)",
                      (mid, rev, json.dumps(data, ensure_ascii=False), now()))
    return cur.rowcount > 0


def fea_work_get(con, mid: int, rev: int) -> dict | None:
    r = con.execute("SELECT data FROM fea_work WHERE model_id=? AND rev=?", (mid, rev)).fetchone()
    return json.loads(r[0]) if r else None


def fea_work_revs(con, mid: int | None = None) -> set:
    """(model_id, rev) ของฉบับที่มีใบสั่งงานช่าง"""
    q = "SELECT model_id, rev FROM fea_work" + (" WHERE model_id=?" if mid else "")
    return {(r[0], r[1]) for r in con.execute(q, (mid,) if mid else ())}


# ------------------------------------------- บันทึกเหตุการณ์ของแบบ (2.61)
def fea_event_add(con, mid: int, rev: int, typ: str, by: str, date: str, note: str | None = None, state: str | None = None) -> int:
    """เพิ่มแถวอย่างเดียว — ไม่มีฟังก์ชันแก้หรือลบทีละแถว"""
    return con.execute("INSERT INTO fea_event (model_id,rev,type,by_name,date,note,state,created_at) VALUES (?,?,?,?,?,?,?,?)",
                       (mid, rev, typ, by, date, note or None, state, now())).lastrowid


def fea_events(con, mid: int | None = None) -> list[dict]:
    """เหตุการณ์เรียงตามลำดับที่บันทึก (เก่าก่อน) — ของแบบเดียว หรือทุกแบบ"""
    q = "SELECT * FROM fea_event" + (" WHERE model_id=?" if mid else "") + " ORDER BY id"
    return [dict(r) for r in con.execute(q, (mid,) if mid else ())]


# -------------------------------------------------------- measurements
MEASURE_JSON = ("loads", "steps", "points", "photos", "result")
MEASURE_COLS = ("rev", "date", "serial_no", "type", "instrument", "cal_cert", "operator", "load_desc", "support",
                "loads", "steps", "points", "photos", "note")


def _measure_row(r) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in MEASURE_JSON:
        d[k] = json.loads(d[k]) if d.get(k) else None
    return d


def fea_measures(con, mid: int) -> list[dict]:
    return [_measure_row(r) for r in con.execute(
        "SELECT * FROM fea_measure WHERE model_id=? ORDER BY date DESC, id DESC", (mid,))]


def fea_measure_get(con, meas_id: int) -> dict | None:
    return _measure_row(con.execute("SELECT * FROM fea_measure WHERE id=?", (meas_id,)).fetchone())


def fea_measure_save(con, model_id: int, data: dict, meas_id: int | None = None) -> int:
    """บันทึกผลวัด 1 ชุด (data ผ่าน measure.clean แล้ว) — แก้ผลวัดแล้ว ผลเทียบเดิมถูกล้าง"""
    vals = {k: (json.dumps(data.get(k), ensure_ascii=False, default=_jnum) if k in MEASURE_JSON and data.get(k) is not None
                else data.get(k)) for k in MEASURE_COLS}
    if meas_id and fea_measure_get(con, meas_id):
        con.execute("UPDATE fea_measure SET " + ", ".join(f"{k}=?" for k in MEASURE_COLS)
                    + ", result=NULL, result_rev=NULL, updated_at=? WHERE id=? AND model_id=?",
                    (*vals.values(), now(), meas_id, model_id))
        return meas_id
    return con.execute("INSERT INTO fea_measure (model_id, " + ", ".join(MEASURE_COLS) + ", created_at, updated_at) VALUES ("
                       + ",".join("?" * (len(MEASURE_COLS) + 3)) + ")",
                       (model_id, *vals.values(), now(), now())).lastrowid


def _jnum(o):
    """ค่าชนิด numpy (np.float64, np.bool_, อาร์เรย์) ที่หลุดเข้ามาในผล: แปลงเป็นชนิดของ Python ก่อนเก็บเป็น JSON"""
    if hasattr(o, "item") and getattr(o, "ndim", 0) == 0:
        return o.item()
    if hasattr(o, "tolist"):
        return o.tolist()
    raise TypeError(f"เก็บค่าชนิด {type(o).__name__} เป็น JSON ไม่ได้")


def fea_measure_result(con, meas_id: int, result: dict | None, rev: int | None) -> None:
    con.execute("UPDATE fea_measure SET result=?, result_rev=? WHERE id=?",
                (json.dumps(result, ensure_ascii=False, default=_jnum) if result is not None else None, rev, meas_id))


def fea_measure_photos_set(con, meas_id: int, photos: list | None) -> None:
    """เปลี่ยนเฉพาะรายการรูปถ่าย — ไม่ล้างผลเทียบ (รูปไม่เปลี่ยนค่าที่วัด)"""
    con.execute("UPDATE fea_measure SET photos=?, updated_at=? WHERE id=?",
                (json.dumps(photos, ensure_ascii=False) if photos else None, now(), meas_id))


def fea_measure_delete(con, meas_id: int) -> None:
    con.execute("DELETE FROM fea_measure WHERE id=?", (meas_id,))


# ---------------------------------------------------------------- setting
def setting_get(con, key: str, default=None):
    r = con.execute("SELECT value FROM setting WHERE key=?", (key,)).fetchone()
    return r["value"] if r and r["value"] is not None else default


def setting_set(con, key: str, value) -> None:
    con.execute("INSERT INTO setting (key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
