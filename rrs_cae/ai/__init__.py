"""ผู้ช่วย AI ของ RRS CAE (รุ่น 2.76) — แท็บ "ผู้ช่วย AI"

ผู้ใช้ถามเป็นภาษาคน ผู้ช่วย (โมเดล Claude ของ Anthropic ผ่านแพ็กเกจ anthropic) อ่านแบบและผลวิเคราะห์ด้วยเครื่องมือของโปรแกรม
ลองเปลี่ยนค่าบนสำเนาแล้วคำนวณจริง ค้นคู่มือ แล้วตอบ · โปรแกรมบนเครื่องนี้เป็นตัววนเรียกเครื่องมือเอง (engine.py)

สิ่งที่ออกจากเครื่อง: คำถามของผู้ใช้ และสิ่งที่เครื่องมืออ่านให้ผู้ช่วย (ชื่อและตัวเลขของแบบ ผลวิเคราะห์ที่ย่อแล้ว ข้อความคู่มือ รายการสต็อก
รายชื่อแบบในทะเบียน) ส่งไปยังบริการ Claude เมื่อผู้ใช้กดส่งเท่านั้น · ไม่ส่งไฟล์ CAD ใบเซอร์ รูปถ่าย ช่องชื่อลูกค้า เลขที่ใบสั่งขาย
ชื่อผู้ออกแบบ/ผู้รับรอง (tools.HIDE)
ไม่ตั้งกุญแจ = ไม่มีอะไรออกจากเครื่อง ส่วนอื่นของโปรแกรมทำงานเหมือนเดิมโดยไม่ต้องมีอินเทอร์เน็ต

โมดูลนี้โหลดได้แม้เครื่องไม่มีแพ็กเกจ anthropic หรือ numpy (โหลดตอนใช้) และไม่ import main — main ส่งตัวล็อกกับฐานข้อมูลมาทาง setup()
"""
from __future__ import annotations

import importlib.util
import os
import sys
import threading

from .. import __version__
from . import engine, store

URL_ENV = "RRS_CAE_AI_URL"      # ที่อยู่บริการแทนค่าปกติ (ชุดทดสอบใช้ชี้ไปเซิร์ฟเวอร์จำลองในเครื่อง)
TEST_TIMEOUT = 20.0


class AiError(ValueError):
    """ข้อผิดพลาดที่บอกผู้ใช้เป็นภาษาไทย · code = รหัส HTTP ที่ main ใช้ตอบ"""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


_deps = {}
_lock = threading.Lock()
_eng = None
_box = None


def setup(con, db_lock, fea_lock, fea_msg) -> None:
    """main เรียกครั้งเดียวตอนโหลด: con = ฟังก์ชันคืนการเชื่อมต่อฐานข้อมูล · ตัวล็อกฐานข้อมูล · ตัวล็อกงานคำนวณ · ตัวแปลข้อผิดพลาด"""
    _deps.update(con=con, db=db_lock, fea=fea_lock, msg=fea_msg)


def _engine():
    """สร้างตัวจัดการบทสนทนาและชุดเครื่องมือเมื่อใช้ครั้งแรก"""
    global _eng, _box
    with _lock:
        if _eng is None:
            from . import prompt, tools
            _box = tools.Toolbox(_deps["con"], _deps["db"], _deps["fea"], _deps["msg"], prompt.build(__version__))
            _eng = engine.Engine(_box, _client)
        return _eng


def _url() -> str:
    return (os.environ.get(URL_ENV) or "").strip()


def _sdk_present() -> bool:
    if "anthropic" in sys.modules:
        return True
    try:
        return importlib.util.find_spec("anthropic") is not None
    except (ImportError, ValueError):
        return False


def _client():
    """client ของ SDK: กุญแจที่บันทึกในโปรแกรมมาก่อน · ไม่มี = ให้ SDK หาเอง (ตัวแปรสภาพแวดล้อม ANTHROPIC_API_KEY หรือการลงชื่อเข้าใช้ด้วย ant)

    ถ้าตั้งที่อยู่บริการเอง (RRS_CAE_AI_URL) ใช้เฉพาะกุญแจที่บันทึกในโปรแกรม — ไม่ส่งกุญแจจากสภาพแวดล้อมของเครื่องไปยังที่อยู่อื่น"""
    anthropic = engine.sdk()
    key, url = store.key(), _url()
    if url:
        if not key:
            raise AiError("ยังไม่ได้ตั้งกุญแจ API")
        return anthropic.Anthropic(api_key=key, base_url=url)
    if key:
        return anthropic.Anthropic(api_key=key)
    return anthropic.Anthropic()


def _source() -> str:
    """ที่มาของสิทธิ์ใช้บริการ: file = กุญแจที่บันทึกในโปรแกรม · env = ตัวแปรสภาพแวดล้อม · profile = ลงชื่อเข้าใช้ด้วย ant · "" = ยังไม่มี"""
    if store.key():
        return "file"
    if _url():
        return ""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "env"
    if engine.sdk() is None:
        return ""
    try:
        client = _client()
        try:
            return "profile" if engine.has_credentials(client) else ""
        finally:
            client.close()
    except Exception:           # โพรไฟล์เสียหรืออ่านไม่ได้ = ถือว่ายังไม่มี (ข้อผิดพลาดจริงจะแจ้งตอนส่งคำถาม)
        return ""


def _prefs() -> tuple:
    p = store.prefs()
    model = p["model"] if engine.model_info(p["model"]) else engine.DEFAULT_MODEL
    effort = p["effort"] if p["effort"] in engine.EFFORTS else engine.EFFORTS[0]
    return model, effort


# ---------- สถานะและการตั้งค่า ----------

def status() -> dict:
    """สถานะของผู้ช่วย (ตอบได้เสมอ ไม่ต่อออกนอกเครื่อง ไม่มีตัวกุญแจ)"""
    info = store.key_info()
    src = _source()
    model, effort = _prefs()
    sdk = _sdk_present()
    mod = sys.modules.get("anthropic")
    cur = _eng.current() if _eng is not None else None
    from . import manual
    return {"sdk": sdk, "sdk_version": getattr(mod, "__version__", None), "configured": bool(sdk and src), "source": src,
            "key_stored": info["stored"], "key_readable": info["readable"], "key_tail": info["tail"],
            "model": model, "effort": effort, "efforts": list(engine.EFFORTS),
            "models": [{"id": m["id"], "name": m["name"], "note": m["note"], "price": list(m["price"][:2])} for m in engine.MODELS],
            "busy": cur is not None, "turn": cur.id if cur else None, "conversation": cur.conv if cur else None,
            "custom_url": bool(_url()), "manual": bool(manual.sections()),
            "manual_books": sorted({s["id"].split("-")[0] for s in manual.sections()}),
            "max_question": engine.MAX_QUESTION_CHARS}


def settings_save(body: dict) -> dict:
    """บันทึกกุญแจ / ลบกุญแจ / เลือกรุ่นโมเดลและระดับการคิด — กุญแจหรือรุ่นเปลี่ยน = เริ่มบทสนทนาใหม่"""
    body = body if isinstance(body, dict) else {}
    old_model, _ = _prefs()
    restart = False
    model, effort = body.get("model"), body.get("effort")
    if model is not None and not engine.model_info(model):
        raise AiError("ไม่รู้จักรุ่นโมเดลนี้")
    if effort is not None and effort not in engine.EFFORTS:
        raise AiError("ระดับการคิดไม่ถูกต้อง")
    changing = "key" in body or body.get("clear_key") or (model is not None and model != old_model)
    if changing and _eng is not None and _eng.busy():
        raise AiError("ผู้ช่วยกำลังตอบอยู่ — รอให้จบหรือกดหยุดก่อนเปลี่ยนกุญแจหรือรุ่นโมเดล", 409)
    if body.get("clear_key"):
        store.key_clear()
        restart = True
    elif "key" in body:
        try:
            store.key_set(body["key"])
        except ValueError as e:
            raise AiError(str(e)) from e
        except OSError as e:
            raise AiError("บันทึกกุญแจไม่ได้ — ระบบเข้ารหัสของ Windows หรือโฟลเดอร์ข้อมูลใช้งานไม่ได้ (%s)" % type(e).__name__, 500) from e
        restart = True
    if model is not None or effort is not None:
        try:
            store.prefs_set(model, effort)
        except OSError as e:
            raise AiError("บันทึกการตั้งค่าไม่ได้ (%s)" % type(e).__name__, 500) from e
        restart = restart or (model is not None and model != old_model)
    if effort is not None and _eng is not None:
        for c in list(_eng.convs.values()):     # ระดับการคิดเปลี่ยนกลางบทสนทนาได้
            c.effort = effort
    if restart and _eng is not None:
        for cid in _eng.reset():
            _box.forget(cid)
    out = status()
    out["restarted"] = bool(restart)
    return out


def test() -> dict:
    """ทดสอบการเชื่อมต่อ: ถามบริการว่ารุ่นที่เลือกใช้ได้กับบัญชีนี้หรือไม่ (ไม่ส่งข้อมูลของแบบ ไม่มีค่าใช้จ่ายโทเคน)"""
    anthropic = engine.sdk()
    if anthropic is None:
        raise AiError("โปรแกรมชุดนี้ยังไม่มีส่วนเชื่อมต่อ Claude (แพ็กเกจ anthropic)")
    model, _ = _prefs()
    try:
        client = _client()
    except AiError:
        raise
    except Exception as e:
        raise AiError("เตรียมการเชื่อมต่อไม่ได้ (%s)" % type(e).__name__) from e
    try:
        if not engine.has_credentials(client):
            raise AiError("ยังไม่ได้ตั้งกุญแจ API หรือลงชื่อเข้าใช้")
        info = client.with_options(timeout=TEST_TIMEOUT, max_retries=0).models.retrieve(model)
        return {"ok": True, "model": model, "name": getattr(info, "display_name", None) or model}
    except anthropic.AuthenticationError as e:
        raise AiError("กุญแจ API หรือการลงชื่อเข้าใช้ไม่ถูกต้องหรือหมดอายุ") from e
    except anthropic.PermissionDeniedError as e:
        raise AiError("บัญชีนี้ไม่มีสิทธิ์ใช้รุ่นหรือบริการนี้") from e
    except anthropic.NotFoundError as e:
        raise AiError("บัญชีนี้ใช้รุ่น %s ไม่ได้ — เลือกรุ่นอื่น" % model) from e
    except anthropic.RateLimitError as e:
        raise AiError("ใช้ถึงขีดจำกัดของบัญชีแล้ว รอสักครู่แล้วลองใหม่", 429) from e
    except anthropic.APIStatusError as e:
        raise AiError("บริการ Claude ตอบผิดปกติ (รหัส %s) ลองใหม่อีกครั้ง" % getattr(e, "status_code", "?"), 502) from e
    except anthropic.APIConnectionError as e:
        raise AiError("ต่อไปยังบริการ Claude ไม่ได้ — ตรวจอินเทอร์เน็ตหรือพร็อกซีของเครื่องนี้", 502) from e
    finally:
        try:
            client.close()
        except Exception:
            pass


# ---------- ถาม–ตอบ ----------

def _context(raw, conv_id: str) -> dict:
    """สิ่งที่หน้าจอส่งมากับคำถาม: แบบที่เปิดอยู่ และผลบนหน้าจอ (ไม่มี mesh) — รูปร่างไม่ถูก = ถือว่าไม่มี"""
    raw = raw if isinstance(raw, dict) else {}
    spec = raw.get("spec") if isinstance(raw.get("spec"), dict) else None
    res = raw.get("res") if isinstance(raw.get("res"), dict) else None
    if res is not None:
        res = {k: v for k, v in res.items() if k != "mesh"}
    mid = raw.get("id")
    return {"conv": conv_id, "spec": spec, "res": res if spec else None, "dirty": bool(raw.get("dirty")),
            "id": mid if isinstance(mid, int) and not isinstance(mid, bool) and mid > 0 else None}


def send(body: dict) -> dict:
    """เริ่มรอบถาม–ตอบ (ทำเบื้องหลัง หน้าจอมาถามความคืบหน้าที่ poll) — เวลานี้เองที่ข้อมูลถูกส่งออกไปยังบริการ Claude"""
    body = body if isinstance(body, dict) else {}
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise AiError("ยังไม่ได้พิมพ์คำถาม")
    text = text.strip()
    if len(text) > engine.MAX_QUESTION_CHARS:
        raise AiError("คำถามยาวเกิน %s ตัวอักษร — ย่อให้สั้นลง" % format(engine.MAX_QUESTION_CHARS, ","))
    if not _sdk_present():
        raise AiError("โปรแกรมชุดนี้ยังไม่มีส่วนเชื่อมต่อ Claude (แพ็กเกจ anthropic) — ติดตั้งด้วยคำสั่ง pip install anthropic")
    if not _source():
        raise AiError("ยังไม่ได้ตั้งกุญแจ API หรือลงชื่อเข้าใช้ — กดปุ่มตั้งค่าในแท็บผู้ช่วย AI")
    eng = _engine()
    cid = body.get("conversation")
    conv = eng.conversation(cid) if isinstance(cid, str) and cid else None
    restarted = bool(cid) and conv is None
    if conv is None:
        if eng.busy():
            raise AiError("ผู้ช่วยกำลังตอบคำถามก่อนหน้าอยู่ — รอให้จบหรือกดหยุดก่อน", 409)
        conv = eng.new_conversation(*_prefs())
    try:
        turn = eng.send(conv, text, _context(body.get("context"), conv.id))
    except RuntimeError as e:
        raise AiError("ผู้ช่วยกำลังตอบคำถามก่อนหน้าอยู่ — รอให้จบหรือกดหยุดก่อน", 409) from e
    return {"turn": turn.id, "conversation": conv.id, "restarted": restarted, "model": conv.model}


def poll(turn_id: str, since=0) -> dict:
    """เหตุการณ์ของรอบถาม–ตอบตั้งแต่ลำดับ since (อ่านซ้ำได้ ไม่ลบ)"""
    turn = _eng.turn(turn_id) if _eng is not None else None
    if turn is None:
        raise AiError("ไม่พบรอบถาม–ตอบนี้ (โปรแกรมอาจถูกปิดแล้วเปิดใหม่)", 404)
    try:
        n = max(0, int(since))
    except (TypeError, ValueError):
        n = 0
    return turn.since(n)


def stop(turn_id: str) -> dict:
    turn = _eng.turn(turn_id) if _eng is not None else None
    if turn is None:
        return {"ok": False, "done": True}
    turn.stop()
    return {"ok": True, "done": turn.done}


def conversation(conv_id: str) -> dict:
    """บทสนทนาที่เก็บไว้ในหน่วยความจำ (ไว้วาดใหม่เมื่อหน้าจอถูกโหลดซ้ำ) — ปิดโปรแกรมแล้วหายไป ไม่บันทึกลงดิสก์"""
    conv = _eng.conversation(conv_id) if _eng is not None and conv_id else None
    if conv is None:
        return {"found": False}
    cur = _eng.current()
    mine = cur is not None and cur.conv == conv.id
    return {"found": True, "id": conv.id, "model": conv.model, "log": list(conv.log), "usage": dict(conv.usage),
            "turn": cur.id if mine else None, "pending_q": cur.q if mine else None}


def drop(conv_id: str) -> dict:
    """ผู้ใช้กด "บทสนทนาใหม่": ทิ้งบทสนทนานี้ (ถ้ากำลังตอบอยู่ให้หยุดก่อน)"""
    if _eng is None or not conv_id:
        return {"ok": True}
    cur = _eng.current()
    if cur is not None and cur.conv == conv_id:
        raise AiError("ผู้ช่วยกำลังตอบอยู่ — กดหยุดก่อนเริ่มบทสนทนาใหม่", 409)
    _eng.drop(conv_id)
    _box.forget(conv_id)
    return {"ok": True}


def apply(body: dict) -> dict:
    """ผู้ใช้กดปุ่มบนการ์ดข้อเสนอ: ใส่ค่าที่เสนอลงในแบบที่หน้าจอส่งมา ตรวจซ้ำ แล้วคืนแบบใหม่ให้หน้าจอ (ไม่คำนวณ ไม่บันทึก)"""
    body = body if isinstance(body, dict) else {}
    _engine()
    from .engine import ToolError
    try:
        spec, changes = _box.apply(body.get("spec"), body.get("changes"))
    except ToolError as e:
        raise AiError(str(e)) from e
    return {"spec": spec, "changes": changes}
