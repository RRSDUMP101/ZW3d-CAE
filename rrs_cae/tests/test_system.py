"""ติดตั้ง อัปเดต สำรอง กู้คืน — รัน: python -m rrs_cae.tests.test_system

ตั้ง RRS_CAE_EXE=พาธไฟล์โปรแกรมที่แพ็กแล้วเพื่อทดสอบตัวจริง ทุกรอบใช้โฟลเดอร์ข้อมูลชั่วคราว (RRS_CAE_DATA)
ไม่แตะข้อมูลของเครื่องที่รัน
"""
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
BASE = "http://127.0.0.1:8742"
EXE = os.environ.get("RRS_CAE_EXE")
CMD = ([EXE, "--no-browser"] if EXE else [sys.executable, "-m", "rrs_cae.main", "--no-browser"])
SEED = ROOT / "rrs_cae" / "data"
PASS, FAIL = [], []
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ok(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}{('  ' + str(extra)) if extra else ''}")


def call(path, method="GET", body=None, raw=None, ctype="application/json", want_raw=False):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": ctype})
    with OPEN.open(req, timeout=30) as r:
        b = r.read()
        return b if want_raw else json.loads(b)


def refused(path, method="POST", body=None, raw=None, ctype="application/json"):
    """คืน (รหัส HTTP, ข้อความ) เมื่อถูกปฏิเสธ — ไม่ถูกปฏิเสธคืน (200, '')"""
    try:
        call(path, method, body, raw, ctype)
        return 200, ""
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read()).get("error", "")
        except ValueError:
            return e.code, ""


def up():
    try:
        call("/api/state")
        return True
    except Exception:
        return False


def start(env, expect_up=True):
    p = subprocess.Popen(CMD, cwd=ROOT, env=dict(os.environ, **env), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)
    if not expect_up:
        return p
    for _ in range(240):
        if p.poll() is not None:
            sys.exit(f"เซิร์ฟเวอร์ปิดตัวเอง (exit {p.returncode}) {p.stdout.read().decode('utf-8', 'replace')[-800:]}")
        if up():
            return p
        time.sleep(0.25)
    stop(p)
    sys.exit("เซิร์ฟเวอร์ไม่ขึ้น")


def stop(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
    for _ in range(60):
        if not up():
            return
        time.sleep(0.25)


def make_data(folder: Path, payload: float, certs=True) -> Path:
    """โฟลเดอร์ data แบบรุ่น 2.7: สำเนาข้อมูลตั้งต้นที่แก้น้ำหนักบรรทุกไว้เป็นเครื่องหมาย"""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SEED / "rrs.db", folder / "rrs.db")
    if certs:
        (folder / "certs").mkdir(exist_ok=True)
        (folder / "certs" / "mark.pdf").write_bytes(b"%PDF-1.4 mark " + str(payload).encode())
    con = sqlite3.connect(folder / "rrs.db")
    con.execute("UPDATE body_spec SET payload_kg=? WHERE is_active=1", (payload,))
    con.commit()
    con.close()
    return folder


def add_measure(db: Path, mid: int, photos: list) -> None:
    """แถวผลวัดที่อ้างถึงรูปถ่าย (ฐานข้อมูลตั้งต้นยังไม่มีตาราง fea_measure — สร้างตามโครงสร้างของโปรแกรม)"""
    sql = (ROOT / "rrs_cae" / "db" / "schema.sql").read_text(encoding="utf-8")
    i = sql.index("CREATE TABLE IF NOT EXISTS fea_measure")
    c = sqlite3.connect(db)
    c.execute(sql[i:sql.index(");", i) + 1])
    c.execute("INSERT INTO fea_measure (id, model_id, date, type, points, photos, created_at, updated_at) "
              "VALUES (?, 1, '2026-12-05', 'defl', '[]', ?, '2026-12-05', '2026-12-05')",
              (mid, json.dumps([{"f": f, "caption": "จุด"} for f in photos])))
    c.commit()
    c.close()


def payload():
    return call("/api/state")["body"]["payload_kg"]


def zip_bytes(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    return buf.getvalue()


class Fake(BaseHTTPRequestHandler):
    """ตัวแทน RRS CAE รุ่นอื่นที่ค้างรันอยู่บนพอร์ต 8742"""
    version = "2.6"
    build = None
    can_stop = True

    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        st = {"version": self.version, "heat_count": 0}
        if self.build:
            st["build"] = self.build
        self._send(st if self.path.startswith("/api/state") else {})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/api/shutdown" and self.can_stop:
            self._send({"ok": True})
            threading.Timer(0.2, self.server.shutdown).start()
        else:
            self._send({"error": "no"}, 404)


def fake(version, can_stop=True, build=None):
    h = type("H", (Fake,), {"version": version, "can_stop": can_stop, "build": build})
    ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
    srv = ThreadingHTTPServer(("127.0.0.1", 8742), h)
    t = threading.Thread(target=lambda: (srv.serve_forever(), srv.server_close()), daemon=True)
    t.start()
    return srv, t


class Upd(BaseHTTPRequestHandler):
    mode = "github"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/private":
            self.send_response(404)
            self.end_headers()
            return
        obj = ({"name": "RRS CAE 99.1", "html_url": "http://example.invalid/r",
                "body": 'x\n<!-- rrs-cae: {"version": "99.1", "build": "2099-01-01T00:00:00Z"} -->'}
               if self.path == "/github" else {"version": "0.1", "url": "http://example.invalid/old"})
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


print("ทดสอบ:", " ".join(CMD))
if up():
    sys.exit("พอร์ต 8742 มีโปรแกรมอื่นใช้อยู่ ปิดก่อนทดสอบ")
T = Path(tempfile.mkdtemp(prefix="rrs_sys_"))
upd = ThreadingHTTPServer(("127.0.0.1", 0), Upd)
threading.Thread(target=upd.serve_forever, daemon=True).start()
UPD = f"http://127.0.0.1:{upd.server_address[1]}"
p = None
try:
    # ---------------------------------------------------------------- ฟังก์ชันล้วน
    print("\n[1] เทียบรุ่น")
    os.environ["RRS_CAE_DATA"] = str(T / "unit")
    from rrs_cae import system
    ok("2.10 ใหม่กว่า 2.9", system.is_newer(("2.10", ""), ("2.9", "")))
    ok("2.8 ไม่ใหม่กว่า 2.8.0", not system.is_newer(("2.8", ""), ("2.8.0", "")))
    ok("เลขรุ่นเท่ากัน ดูเวลาสร้าง", system.is_newer(("2.8", "2026-12-05T00:00:00Z"), ("2.8", "2026-12-04T00:00:00Z"))
       and not system.is_newer(("2.8", "2026-12-04T00:00:00Z"), ("2.8", "")))
    ok("อ่านรุ่นจากข้อมูล Release", system.update_parse(
        {"name": "RRS CAE 3.1", "body": 'a <!-- rrs-cae: {"version": "3.2", "build": "B"} -->',
         "html_url": "u"}) == ("3.2", "B", "u"))
    ok("ไม่มีเครื่องหมาย ใช้ชื่อ Release", system.update_parse({"name": "RRS CAE 3.1 · Windows"})[0] == "3.1")
    from rrs_cae.db import repo as _repo
    _st = T / "unit_starter"
    for _f in ("cad/abc-flat.json", "exports/Study/traceability.csv", "certs/c.pdf", "ccx/j.inp",
               "measure_photos/3/20261205_000000_0123abcd.jpg"):
        (_st / _f).parent.mkdir(parents=True, exist_ok=True)
        (_st / _f).write_bytes(b"x")
    shutil.copy2(SEED / "rrs.db", _st / "rrs.db")
    _keep = (_repo.SEED_DIR, _repo.DATA_DIR, _repo.DB_PATH, _repo.legacy_dirs)
    _repo.SEED_DIR, _repo.DATA_DIR, _repo.DB_PATH = _st, T / "unit_seeded", T / "unit_seeded" / "rrs.db"
    _repo.legacy_dirs = lambda: []
    try:
        _repo.seed()
    finally:
        _repo.SEED_DIR, _repo.DATA_DIR, _repo.DB_PATH, _repo.legacy_dirs = _keep
        _repo.SEEDED = None
    _got = sorted(f.relative_to(T / "unit_seeded").as_posix() for f in (T / "unit_seeded").rglob("*") if f.is_file())
    ok("ข้อมูลตั้งต้นที่คัดลอกให้ผู้ใช้ใหม่: ไม่มี Mesh จากไฟล์แบบ (cad) ไฟล์ส่งออก (exports) ไฟล์ทำงาน ccx และรูปถ่ายผลวัด",
       _got == ["certs/c.pdf", "rrs.db"], str(_got))
    del os.environ["RRS_CAE_DATA"]

    # ---------------------------------------------------------------- เปิดครั้งแรก
    print("\n[2] เปิดครั้งแรกบนเครื่องที่ไม่มีข้อมูล")
    D0 = T / "fresh"
    p = start({"RRS_CAE_DATA": str(D0), "RRS_CAE_SCAN": "", "RRS_CAE_UPDATE_URL": UPD + "/private"})
    app = call("/api/app")
    st = call("/api/state")
    ok("ฐานข้อมูลถูกสร้างในโฟลเดอร์ข้อมูล", (D0 / "rrs.db").is_file() and app["data_dir"] == str(D0.resolve()),
       app["data_dir"])
    ok("บอกเลขรุ่นและเวลาสร้าง", st["version"] == app["version"] and "build" in st, f"{st['version']} {st.get('build')!r}")
    if EXE:
        ok("ไฟล์โปรแกรมมีข้อมูลตั้งต้นในตัว (ไม่ต้องมีโฟลเดอร์ data ข้างไฟล์)", st["heat_count"] >= 11
           and (app["notice"] or {}).get("kind") == "fresh", f"{st['heat_count']} Heat {app['notice']}")
    ok("ตรวจรุ่นใหม่ไม่ได้เมื่อที่เก็บเป็นส่วนตัว — บอกตรง ๆ ไม่เดา",
       call("/api/update?force=1").get("reason") == "private")
    stop(p)

    # ---------------------------------------------------------------- ย้ายข้อมูลรุ่นเก่า
    print("\n[3] ข้อมูลของรุ่น 2.7 ลงไป (โฟลเดอร์ data ข้างไฟล์โปรแกรม)")
    L = make_data(T / "old_program" / "data", 4321)
    PH = "measure_photos/5/20261205_000000_89abcdef.jpg"          # รูปถ่ายผลวัด (2.13) ต้องย้ายตามมาด้วย
    (L / PH).parent.mkdir(parents=True, exist_ok=True)
    (L / PH).write_bytes(b"\xff\xd8\xff photo")
    add_measure(L / "rrs.db", 5, [Path(PH).name])
    D = T / "data"
    env = {"RRS_CAE_DATA": str(D), "RRS_CAE_LEGACY": str(L), "RRS_CAE_SCAN": "",
           "RRS_CAE_UPDATE_URL": UPD + "/github"}
    p = start(env)
    app = call("/api/app")
    ok("ย้ายมาเองตอนเปิดครั้งแรก", abs(payload() - 4321) < 1e-6, payload())
    ok("ใบเซอร์ตามมาด้วย", (D / "certs" / "mark.pdf").is_file())
    ok("รูปถ่ายผลวัดตามมาด้วย", (D / PH).is_file() and (D / PH).read_bytes() == b"\xff\xd8\xff photo")
    ok("แจ้งว่าย้ายจากที่ไหน", (app["notice"] or {}).get("kind") == "migrated"
       and app["notice"].get("from") == str(L.resolve()), app["notice"])
    ok("ทิ้งโน้ตไว้ในโฟลเดอร์เก่า และไม่ลบของเดิม", any(f.suffix == ".txt" for f in L.iterdir())
       and (L / "rrs.db").is_file())
    ok("ข้อมูลเก่าที่ย้ายแล้วไม่ถูกถามซ้ำ", app["found"] == [], app["found"])
    call("/api/app/ack", "POST", {"id": app["notice"]["id"]})
    ok("กดรับทราบแล้วไม่ขึ้นอีก", call("/api/app")["notice"] is None)
    call("/api/body", "POST", {"payload_kg": 5000})
    stop(p)
    p = start(env)
    ok("เปิดใหม่: ใช้ข้อมูลที่ย้ายมา ไม่ย้ายทับซ้ำ", abs(payload() - 5000) < 1e-6, payload())
    ok("สำรองอัตโนมัติประจำวัน", any(b["kind"] == "auto" for b in call("/api/app")["backups"]),
       [b["file"] for b in call("/api/app")["backups"]])

    if EXE and sys.platform != "darwin" and not (Path(EXE).parent / "data").exists():
        # ทางจริงของรุ่น 2.7: โฟลเดอร์ data อยู่ข้าง RRS_CAE.exe ไม่ได้บอกผ่านตัวแปรแวดล้อม
        stop(p)
        adj = make_data(Path(EXE).parent / "data", 2468)
        try:
            p = start({"RRS_CAE_DATA": str(T / "adjacent"), "RRS_CAE_SCAN": "", "RRS_CAE_UPDATE_URL": UPD + "/private"})
            ok("วางไฟล์โปรแกรมใหม่ลงโฟลเดอร์เดิม: ย้ายข้อมูลจาก data ข้างไฟล์ให้เอง", abs(payload() - 2468) < 1e-6
               and (T / "adjacent" / "rrs.db").is_file(), payload())
            stop(p)
        finally:
            shutil.rmtree(adj, ignore_errors=True)
        p = start(env)

    # ---------------------------------------------------------------- สำรองและกู้คืน
    print("\n[4] สำรองและกู้คืน")
    # รุ่น 2.76: กุญแจ API ของผู้ช่วย AI อยู่ในไฟล์ของมันเองในโฟลเดอร์ข้อมูล — ต้องไม่ติดไปกับไฟล์สำรอง และการกู้คืนต้องไม่แตะ
    AIK = "test-key-sys-0001"
    ai_ = call("/api/ai/settings", "POST", {"key": AIK})
    kf = D / "ai_key.json"
    kraw = kf.read_bytes() if kf.is_file() else b""
    ok("ผู้ช่วย AI: กุญแจถูกเก็บในไฟล์ของมันเองในโฟลเดอร์ข้อมูล อ่านกลับได้ และไม่อยู่ในฐานข้อมูล",
       ai_["key_stored"] and ai_["key_readable"] and ai_["key_tail"] == "0001" and kf.is_file()
       and AIK.encode() not in (D / "rrs.db").read_bytes(), str((ai_.get("key_stored"), ai_.get("key_readable"), kf.is_file())))
    if os.name == "nt":
        ok("ผู้ช่วย AI: บน Windows ไฟล์กุญแจถูกเข้ารหัส (ไม่มีตัวกุญแจเป็นข้อความในไฟล์)",
           AIK.encode() not in kraw and b"key_dpapi" in kraw and b'"key":' not in kraw, str(len(kraw)))
    else:
        ok("ผู้ช่วย AI: ไฟล์กุญแจอ่านได้เฉพาะเจ้าของ (สิทธิ์ 600)", kf.is_file() and (kf.stat().st_mode & 0o077) == 0, oct(kf.stat().st_mode & 0o777) if kf.is_file() else "")
    blob = call("/api/backup", want_raw=True)
    z = zipfile.ZipFile(io.BytesIO(blob))
    ok("ผู้ช่วย AI: ไฟล์สำรองฉบับเต็มไม่มีไฟล์กุญแจและไม่มีตัวกุญแจ",
       not [n for n in z.namelist() if "ai_key" in n] and not any(AIK.encode() in z.read(n) for n in z.namelist()),
       str([n for n in z.namelist() if "ai" in n.lower()][:5]))
    man = json.loads(z.read("backup.json"))
    ok("ไฟล์สำรองมีฐานข้อมูล ใบเซอร์ รูปถ่ายผลวัด และสรุป", {"rrs.db", "backup.json", "certs/mark.pdf", PH} <= set(z.namelist())
       and man["summary"]["heats"] >= 11 and man["version"] == st["version"], z.namelist()[:6])
    call("/api/body", "POST", {"payload_kg": 6000})
    (D / "certs" / "mark.pdf").unlink()
    shutil.rmtree(D / "measure_photos")
    info = call("/api/backup/upload?name=my.zip", "POST", raw=blob, ctype="application/zip")
    ok("ส่งไฟล์สำรองแล้วเห็นสรุปก่อน ยังไม่แตะข้อมูล", info["summary"]["heats"] == man["summary"]["heats"]
       and info["version"] == man["version"] and abs(payload() - 6000) < 1e-6, info)
    ok("กู้คืนโดยไม่ยืนยันแบบ JSON ถูกปฏิเสธ (กันเว็บอื่นสั่ง)",
       refused("/api/backup/restore", raw=json.dumps({"token": info["token"]}).encode(), ctype="text/plain")[0] == 415
       and abs(payload() - 6000) < 1e-6)
    res = call("/api/backup/restore", "POST", {"token": info["token"]})
    ok("กู้คืนแล้วได้ค่าตอนสำรอง", abs(payload() - 5000) < 1e-6 and res["ok"], payload())
    ok("ใบเซอร์ที่หายไปกลับมา", (D / "certs" / "mark.pdf").is_file())
    ok("รูปถ่ายผลวัดที่หายไปกลับมา", (D / PH).is_file() and info["files"] >= 2, info.get("files"))
    ok("เก็บสำรองของข้อมูลก่อนกู้คืนไว้ให้", (D / "backups" / res["undo"]).is_file(), res["undo"])
    ok("ใช้ชุดเดิมซ้ำไม่ได้", refused("/api/backup/restore", body={"token": info["token"]})[0] == 400)
    undo = call("/api/backup/stage", "POST", {"file": res["undo"]})
    call("/api/backup/restore", "POST", {"token": undo["token"]})
    ok("ย้อนการกู้คืนได้จากรายการสำรอง", abs(payload() - 6000) < 1e-6, payload())
    ai_ = call("/api/ai/status")
    ok("ผู้ช่วย AI: กู้คืนและย้อนการกู้คืนแล้ว กุญแจของเครื่องนี้ยังอยู่และอ่านได้ (ไฟล์สำรองไม่เขียนทับ)",
       ai_["key_stored"] and ai_["key_readable"] and ai_["key_tail"] == "0001", str((ai_.get("key_stored"), ai_.get("key_readable"))))
    ai_ = call("/api/ai/settings", "POST", {"clear_key": True})
    ok("ผู้ช่วย AI: ลบกุญแจแล้วไม่เหลือตัวกุญแจในโฟลเดอร์ข้อมูล",
       not ai_["key_stored"] and not (kf.is_file() and (b"key_dpapi" in kf.read_bytes() or b'"key"' in kf.read_bytes()))
       and not (D / "ai_key.tmp").exists())
    ok("หน้าอื่นยังทำงานหลังกู้คืน", call("/api/heats")["heats"] and "eval" in call("/api/state"))
    # รูปที่ฐานข้อมูลที่กู้มาไม่ได้อ้างถึง (รูปเพิ่มหลังสำรอง · โฟลเดอร์ของผลวัดที่ไม่มีแล้ว): ย้ายไปโฟลเดอร์สำรอง ไม่ติดไปกับไฟล์สำรองชุดต่อไป
    ST1, ST2 = "measure_photos/5/20261205_000001_deadbeef.jpg", "measure_photos/77/20261205_000002_feedface.jpg"
    for _f in (ST1, ST2):
        (D / _f).parent.mkdir(parents=True, exist_ok=True)
        (D / _f).write_bytes(b"\xff\xd8\xff stray")
    i_ = call("/api/backup/upload?name=again.zip", "POST", raw=blob, ctype="application/zip")
    r_ = call("/api/backup/restore", "POST", {"token": i_["token"]})
    mv = Path((r_.get("photos_moved") or {}).get("dir") or T / "none")
    ok("กู้คืน: รูปที่ฐานข้อมูลที่กู้มาไม่ได้อ้างถึงย้ายไปโฟลเดอร์สำรอง (ไม่ลบ) รูปที่อ้างถึงอยู่ครบ",
       (D / PH).is_file() and not (D / ST1).exists() and not (D / ST2).exists() and not (D / ST2).parent.exists()
       and (r_.get("photos_moved") or {}).get("n") == 2 and (mv / "5" / Path(ST1).name).is_file()
       and (mv / "77" / Path(ST2).name).is_file()
       # Windows: โฟลเดอร์ชั่วคราวอาจเป็นชื่อย่อ 8.3 (RUNNER~1) ส่วนโปรแกรมรายงานชื่อเต็ม — เทียบที่ตั้งจริง
       and mv.parent.resolve() == (D / "backups").resolve(), r_.get("photos_moved"))
    z2 = zipfile.ZipFile(io.BytesIO(call("/api/backup", want_raw=True)))
    ok("ไฟล์สำรองชุดต่อไปไม่มีรูปที่ไม่มีผลวัดอ้างถึง", PH in z2.namelist()
       and not [n for n in z2.namelist() if n.startswith("measure_photos/") and n != PH and not n.endswith("/")],
       [n for n in z2.namelist() if n.startswith("measure_photos")])
    ok("รายการสำรองไม่นับโฟลเดอร์รูปที่ย้ายไว้", all(b["file"].endswith(".zip") for b in call("/api/app")["backups"]))
    u_ = call("/api/backup/stage", "POST", {"file": r_["undo"]})
    call("/api/backup/restore", "POST", {"token": u_["token"]})
    ok("ย้อนกลับเป็นข้อมูลก่อนกู้คืนรอบนี้ได้ รูปที่อ้างถึงยังอยู่", abs(payload() - 6000) < 1e-6 and (D / PH).is_file(), payload())

    print("\n[5] ไฟล์ที่กู้คืนไม่ได้ต้องถูกปฏิเสธพร้อมเหตุผล และข้อมูลเดิมอยู่ครบ")
    seed_db = (SEED / "rrs.db").read_bytes()
    bad = {
        "ไม่ใช่ zip": b"hello this is not a zip",
        "zip ไม่มี rrs.db": zip_bytes({"readme.txt": b"x"}),
        "rrs.db เสีย": zip_bytes({"rrs.db": b"SQLite format 3\x00" + b"\x07" * 5000}),
        "ฐานข้อมูลของโปรแกรมอื่น": None,
        "มาจากรุ่นใหม่กว่า": zip_bytes({"rrs.db": seed_db, "backup.json": json.dumps({"version": "99.0"}).encode()}),
    }
    other = T / "other.db"
    c = sqlite3.connect(other)
    c.execute("CREATE TABLE t (a)")
    c.commit()
    c.close()
    bad["ฐานข้อมูลของโปรแกรมอื่น"] = zip_bytes({"rrs.db": other.read_bytes()})
    for name, data in bad.items():
        code, msg = refused("/api/backup/upload?name=x.zip", raw=data, ctype="application/zip")
        ok(f"{name}", code == 400 and len(msg) > 10, f"{code} {msg[:70]}")
    ok("ข้อมูลเดิมไม่ถูกแตะ", abs(payload() - 6000) < 1e-6)
    evil = zip_bytes({"data/rrs.db": seed_db, "data/certs/../../evil.txt": b"x", "data/certs/ok.pdf": b"%PDF",
                      "/abs.txt": b"x", "data/../up.txt": b"x", "data/measure_photos/../../evil.txt": b"x",
                      "data/measure_photos/9/20261205_000000_00000001.jpg": b"\xff\xd8\xff"})
    info = call("/api/backup/upload?name=evil.zip", "POST", raw=evil, ctype="application/zip")
    call("/api/backup/restore", "POST", {"token": info["token"]})
    stray = [f for f in T.rglob("*") if f.name in ("evil.txt", "abs.txt", "up.txt")]
    # ฐานข้อมูลในชุดนี้ไม่มีผลวัดที่ 9: รูปของผลวัดนั้นไม่ค้างในโฟลเดอร์ข้อมูล (ย้ายไปโฟลเดอร์สำรอง)
    ok("zip ของโฟลเดอร์ data รุ่นเก่ากู้คืนได้ และไฟล์ที่ชี้ออกนอกโฟลเดอร์ถูกทิ้ง",
       (D / "certs" / "ok.pdf").is_file() and not (D / "measure_photos" / "9").exists()
       and any((D / "backups").glob("before_restore_photos_*/9/20261205_000000_00000001.jpg"))
       and not stray and abs(payload() - 1800) < 1e-6, f"{stray} {payload()}")
    left = [f.relative_to(D / "backups" / ".stage").as_posix() for f in (D / "backups" / ".stage").rglob("*")]
    ok("ไม่เหลือไฟล์พักหลังกู้คืน", not left, left[:8])

    print("\n[6] นำเข้าจากโฟลเดอร์โปรแกรมเก่าด้วยการวางที่อยู่")
    F = T / "Downloads" / "RRS_CAE เก่า"
    make_data(F / "data", 777)
    for text, label in ((str(F), "โฟลเดอร์โปรแกรม"), (f'"{F / "data"}"', "โฟลเดอร์ data ในเครื่องหมายคำพูด"),
                        (str(F / "data" / "rrs.db"), "ไฟล์ rrs.db")):
        i = call("/api/backup/stage", "POST", {"path": text})
        ok(f"รับ{label}", i["source"] == "folder" and i["summary"]["heats"] >= 11, i.get("label"))
    call("/api/backup/restore", "POST", {"token": i["token"]})
    ok("นำเข้าแล้วได้ข้อมูลของโฟลเดอร์นั้น", abs(payload() - 777) < 1e-6, payload())
    ok("โฟลเดอร์เก่าไม่ถูกแก้", sqlite3.connect(F / "data" / "rrs.db").execute(
        "SELECT payload_kg FROM body_spec WHERE is_active=1").fetchone()[0] == 777)
    ok("ชี้กลับมาที่ข้อมูลปัจจุบันถูกปฏิเสธ", refused("/api/backup/stage", body={"path": str(D)})[0] == 400)
    ok("โฟลเดอร์ที่ไม่มีข้อมูลถูกปฏิเสธ", refused("/api/backup/stage", body={"path": str(T / "unit")})[0] == 400)
    ok("ที่อยู่ว่างถูกปฏิเสธ", refused("/api/backup/stage", body={"path": "  "})[0] == 400)
    stop(p)

    print("\n[7] หาข้อมูลรุ่นเก่าที่ยังไม่ได้นำเข้า")
    make_data(T / "Desktop" / "งาน" / "RRS_CAE" / "data", 888)
    env2 = dict(env, RRS_CAE_SCAN=os.pathsep.join([str(T / "Desktop"), str(T / "Downloads"), str(T / "none")]))
    p = start(env2)
    found = call("/api/app")["found"]
    paths = [f["path"] for f in found]
    ok("เจอโฟลเดอร์ที่ยังไม่เคยนำเข้า", str((T / "Desktop" / "งาน" / "RRS_CAE" / "data").resolve()) in paths, paths)
    ok("ไม่ถามซ้ำโฟลเดอร์ที่นำเข้าแล้ว", str((F / "data").resolve()) not in paths, paths)
    call("/api/app/dismiss", "POST", {"path": found[0]["path"]})
    ok("กดไม่ต้องแล้วไม่ขึ้นอีก", found[0]["path"] not in [f["path"] for f in call("/api/app")["found"]])
    u = call("/api/update?force=1")
    ok("ตรวจรุ่นใหม่จากหน้า Releases", u.get("ok") and u.get("latest") == "99.1" and u.get("newer") is True, u)
    stop(p)
    p = start(dict(env2, RRS_CAE_UPDATE_URL=UPD + "/plain"))
    u = call("/api/update?force=1")
    ok("รุ่นล่าสุดเก่ากว่าที่ใช้อยู่ ไม่ชวนอัปเดต", u.get("ok") and u.get("newer") is False, u)
    stop(p)

    print("\n[8] เปิดด้วยรุ่นใหม่ครั้งแรก")
    m = json.loads((D / "install.json").read_text(encoding="utf-8"))
    m["last_version"], m["last_build"] = "2.0", ""
    (D / "install.json").write_text(json.dumps(m), encoding="utf-8")
    p = start(env)
    app = call("/api/app")
    ok("แจ้งว่าอัปเดตจากรุ่นไหน", (app["notice"] or {}).get("kind") == "updated" and app["notice"]["from"] == "2.0",
       app["notice"])
    ok("สำรองข้อมูลไว้ก่อนรุ่นใหม่เริ่มใช้", app["notice"].get("backup")
       and (D / "backups" / app["notice"]["backup"]).is_file(), app["notice"].get("backup"))
    ok("ข้อมูลยังอยู่หลังอัปเดต", abs(payload() - 777) < 1e-6)
    stop(p)
    p = None

    # ---------------------------------------------------------------- รุ่นเก่าค้างรัน
    print("\n[9] เปิดรุ่นนี้ขณะที่รุ่นอื่นยังค้างรัน")
    srv, th = fake("2.6")
    p = start(env, expect_up=False)
    st = {}
    for _ in range(240):                      # พอร์ตมีตัวปลอมตอบอยู่ ต้องรอจนเป็นรุ่นจริง
        try:
            st = call("/api/state")
        except Exception:
            st = {}
        if st.get("version") == app["version"] or p.poll() is not None:
            break
        time.sleep(0.25)
    th.join(timeout=5)
    ok("รุ่นเก่าที่ค้างอยู่ถูกปิด แล้วรุ่นนี้เปิดแทน", st["version"] == app["version"] and not th.is_alive(), st["version"])
    ok("บอกผู้ใช้ว่าปิดรุ่นเก่าให้", (call("/api/app")["notice"] or {}).get("replaced") == "2.6",
       call("/api/app")["notice"])
    stop(p)
    p = None

    srv, th = fake("99.0")
    q = subprocess.run(CMD, cwd=ROOT, env=dict(os.environ, **env), capture_output=True, timeout=90)
    alive = up() and call("/api/state")["version"] == "99.0"
    ok("เปิดไฟล์รุ่นเก่ากว่าตัวที่รันอยู่: ไม่ไปปิดรุ่นใหม่ และจบเอง", q.returncode == 0 and alive, q.returncode)
    srv.shutdown()
    th.join(timeout=5)

    srv, th = fake("2.6", can_stop=False)
    q = subprocess.run(CMD, cwd=ROOT, env=dict(os.environ, **env), capture_output=True, timeout=90)
    out = q.stdout.decode("utf-8", "replace")
    ok("รุ่นเก่าที่สั่งปิดไม่ได้: บอกวิธีปิดเอง ไม่ค้าง", q.returncode == 0 and "2.6" in out and up(), out[-200:])
    srv.shutdown()
    th.join(timeout=5)
finally:
    if p:
        stop(p)
    upd.shutdown()
    shutil.rmtree(T, ignore_errors=True)

print(f"\nผ่าน {len(PASS)}  ไม่ผ่าน {len(FAIL)}")
if FAIL:
    print("ไม่ผ่าน:", *FAIL, sep="\n  - ")
sys.exit(1 if FAIL else 0)
