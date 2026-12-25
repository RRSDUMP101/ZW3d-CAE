"""ผู้ช่วย AI — ตัวเชื่อมกับบริการ Claude ของ Anthropic

หลักที่ต้องรักษา (แก้โค้ดส่วนนี้ต้องอ่านก่อน):
- เรียกผ่าน SDK ทางการ (แพ็กเกจ anthropic) แบบสตรีม แล้ววนเรียกเครื่องมือเองในเครื่องนี้
  เครื่องมือทุกตัวอ่านอย่างเดียวหรือคำนวณบนสำเนา — ไม่มีตัวไหนแก้แบบ ไฟล์ หรือฐานข้อมูลของผู้ใช้
- ประวัติสนทนาเป็นแบบต่อท้ายอย่างเดียว: ข้อความของผู้ช่วยทุกข้อความถูกส่งกลับตามที่ได้รับมาทั้งก้อน
  (รวมบล็อกการคิดที่ว่างเปล่า) ไม่แก้ ไม่ลบกลางทาง บริการจะปฏิเสธคำขอถ้าประวัติถูกแก้
  รอบที่ไม่จบ (ผู้ใช้กดหยุด / ผิดพลาด / ถูกปฏิเสธ) ถูกทิ้งทั้งรอบ = ตัดท้ายออก ซึ่งทำได้
- คำสั่งระบบและรายการเครื่องมือคงที่ตลอดบทสนทนา · เปลี่ยนรุ่นโมเดล = เริ่มบทสนทนาใหม่
- ตรวจ stop_reason ก่อนอ่านเนื้อหาเสมอ · รันเครื่องมือเฉพาะเมื่อ stop_reason == "tool_use"
  และตรวจค่าที่ส่งมาให้เครื่องมือเองทุกครั้งก่อนรัน
- กุญแจ API ไม่ถูกส่งออกไปที่อื่นนอกจากบริการ Claude ไม่ถูกเขียนลง log และไม่อยู่ในเหตุการณ์ที่ส่งให้หน้าจอ
"""
import json
import threading
import time
import uuid

# รุ่นที่เลือกได้ — ราคาเป็นดอลลาร์สหรัฐต่อล้านโทเคน (เข้า / ออก / อ่านแคช) ใช้ประมาณค่าใช้จ่ายให้ผู้ใช้เห็นเท่านั้น
# ยอดจริงดูที่หน้าบัญชีของ Anthropic · effort = ระดับการคิดตั้งต้นที่ผู้ให้บริการแนะนำสำหรับรุ่นนั้น
MODELS = (
    {"id": "claude-fable-5-2", "name": "Claude Fable 5.2", "note": "ฉลาดที่สุด · ราคาสูงสุด",
     "effort": "high", "price": (8.0, 40.0, 0.20)},
    {"id": "claude-opus-5-6", "name": "Claude Opus 5.6", "note": "ฉลาดมาก · ราคาครึ่งหนึ่ง",
     "effort": "medium", "price": (4.0, 20.0, 0.20)},
    {"id": "claude-sonnet-5-6", "name": "Claude Sonnet 5.6", "note": "สมดุล · เร็วขึ้น ถูกลง",
     "effort": "medium", "price": (2.0, 10.0, 0.10)},
    {"id": "claude-haiku-5-5", "name": "Claude Haiku 5.5", "note": "เร็วและถูกที่สุด · งานถามตอบง่าย ๆ",
     "effort": "medium", "price": (0.10, 0.50, 0.01)},
)
DEFAULT_MODEL = MODELS[0]["id"]
RETENTION_MODELS = ("claude-fable-5-2", "claude-opus-5-6")     # ใช้ไม่ได้กับบัญชีที่ตั้งไม่เก็บข้อมูลเลย (zero data retention)
EFFORTS = ("auto", "low", "xhigh")          # auto = ตามค่าแนะนำของรุ่น
MAX_TOKENS = 64000
MAX_STEPS = 12                              # จำนวนรอบเรียกเครื่องมือสูงสุดต่อหนึ่งคำถาม
MAX_QUESTION_CHARS = 20000
MAX_TOOL_CHARS = 30000                      # ผลเครื่องมือที่ยาวกว่านี้ถือว่าเครื่องมือผิด (กันโทเคนบาน)
MAX_CONVERSATIONS = 6
JSON_RETRIES = 2                            # สตรีมที่ SDK อ่าน JSON ของเครื่องมือไม่ได้ ให้ขอรอบนั้นใหม่ได้กี่ครั้ง
BETAS = ("server-side-fallback-2026-07-01",)

_sdk_cache = []


def sdk():
    """โมดูล anthropic หรือ None ถ้ายังไม่ได้ติดตั้ง (นำเข้าเมื่อใช้ครั้งแรก — โปรแกรมส่วนอื่นไม่ต้องพึ่ง)"""
    if not _sdk_cache:
        try:
            import anthropic
            _sdk_cache.append(anthropic)
        except Exception:                   # ไม่มีแพ็กเกจ หรือแพ็กเกจเสีย: แท็บผู้ช่วยแจ้งผู้ใช้ ส่วนอื่นทำงานปกติ
            _sdk_cache.append(None)
    return _sdk_cache[0]


def has_credentials(client):
    """client นี้มีกุญแจ โทเคน หรือการลงชื่อเข้าใช้ (โปรไฟล์ของ ant) ให้ใช้หรือไม่"""
    return bool(getattr(client, "api_key", None) or getattr(client, "auth_token", None)
                or getattr(client, "credentials", None))


def model_info(model_id):
    for m in MODELS:
        if m["id"] == model_id:
            return m
    return None


def effort_for(model_id, effort):
    if effort in ("low", "xhigh"):
        return effort
    info = model_info(model_id)
    return info["effort"] if info else "high"


def estimate_usd(model_id, usage):
    """ประมาณค่าใช้จ่ายจากจำนวนโทเคน (ไม่ใช่ยอดเรียกเก็บจริง) · คืน None ถ้าไม่รู้ราคาของรุ่นที่ตอบ"""
    info = model_info(model_id)
    if not info:
        return None
    p_in, p_out, p_read = info["price"]
    return (usage.get("in", 0) * p_in + usage.get("out", 0) * p_out
            + usage.get("cache_read", 0) * p_read + usage.get("cache_write", 0) * p_in * 1.25) / 1e6


# ---------- ตรวจค่าที่ส่งให้เครื่องมือ (ส่วนย่อยของ JSON Schema ที่เครื่องมือของเราใช้) ----------

def check_input(value, schema, path="ค่า"):
    """คืนข้อความบอกจุดผิด หรือ None ถ้าถูกต้อง

    สตรีมแบบส่งค่าทันที (eager) ไม่ได้ตรวจค่าที่ฝั่งบริการ และตัวอ่าน JSON ของ SDK ทนต่อข้อความที่ถูกตัด
    จึงอาจได้วัตถุที่ขาดช่องโดยไม่มีข้อผิดพลาด — ต้องตรวจเองก่อนรันทุกครั้ง
    """
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict):
            return "%s ต้องเป็นวัตถุ" % path
        props = schema.get("properties") or {}
        for k in schema.get("required") or ():
            if k not in value:
                return "%s ขาดช่อง %s" % (path, k)
        for k, v in value.items():
            if k not in props:
                if schema.get("additionalProperties") is False:
                    return "%s มีช่องที่ไม่รู้จัก: %s" % (path, k)
                continue
            err = check_input(v, props[k], "%s.%s" % (path, k))
            if err:
                return err
        return None
    if t == "array":
        if not isinstance(value, list):
            return "%s ต้องเป็นรายการ" % path
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return "%s มีได้ไม่เกิน %d รายการ" % (path, schema["maxItems"])
        if "minItems" in schema and len(value) < schema["minItems"]:
            return "%s ต้องมีอย่างน้อย %d รายการ" % (path, schema["minItems"])
        item = schema.get("items")
        if item:
            for i, v in enumerate(value):
                err = check_input(v, item, "%s[%d]" % (path, i))
                if err:
                    return err
        return None
    if t == "string":
        if not isinstance(value, str):
            return "%s ต้องเป็นข้อความ" % path
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return "%s ยาวเกิน %d ตัวอักษร" % (path, schema["maxLength"])
    elif t == "boolean":
        if not isinstance(value, bool):
            return "%s ต้องเป็น true/false" % path
    elif t in ("number", "integer"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "%s ต้องเป็นตัวเลข" % path
        if value != value or value in (float("inf"), float("-inf")):
            return "%s ต้องเป็นตัวเลขจำกัด" % path
        if t == "integer" and int(value) != value:
            return "%s ต้องเป็นจำนวนเต็ม" % path
        if "minimum" in schema and value < schema["minimum"]:
            return "%s ต้องไม่น้อยกว่า %s" % (path, schema["minimum"])
        if "maximum" in schema and value > schema["maximum"]:
            return "%s ต้องไม่เกิน %s" % (path, schema["maximum"])
    elif isinstance(t, list):               # เช่น ["number", "string", "boolean"]
        errs = [check_input(value, dict(schema, type=one), path) for one in t]
        if all(errs):
            return "%s ชนิดไม่ถูกต้อง (ต้องเป็น %s)" % (path, " หรือ ".join(t))
    if "enum" in schema and value not in schema["enum"]:
        return "%s ต้องเป็นหนึ่งใน %s" % (path, ", ".join(str(x) for x in schema["enum"]))
    return None


# ---------- สถานะของรอบถาม–ตอบ และบทสนทนา ----------

class Turn:
    """หนึ่งรอบถาม–ตอบ: เก็บเหตุการณ์ให้หน้าจอมาอ่านเป็นช่วง ๆ (เหตุการณ์ถูกต่อท้ายอย่างเดียว)"""

    def __init__(self, conv="", q=""):
        self.id = uuid.uuid4().hex
        self.conv = conv                    # รหัสบทสนทนาของรอบนี้
        self.q = q                          # คำถามของรอบนี้ (หน้าจอที่โหลดใหม่กลางรอบใช้วาด)
        self.events = []
        self.done = False
        self.cancel = False
        self.stream = None
        self.lock = threading.Lock()

    def emit(self, kind, **data):
        data["t"] = kind
        with self.lock:
            self.events.append(data)

    def since(self, n):
        """เหตุการณ์ตั้งแต่ลำดับ n · ข้อความ/การคิดที่ติดกันรวมเป็นก้อนเดียว (ลดจำนวนที่หน้าจอต้องวาด)"""
        with self.lock:
            raw = self.events[max(0, int(n)):]
            nxt, done = len(self.events), self.done
        out = []
        for ev in raw:
            if out and ev["t"] in ("text", "think") and out[-1]["t"] == ev["t"]:
                out[-1] = dict(out[-1], d=out[-1]["d"] + ev["d"])
            else:
                out.append(dict(ev))
        return {"events": out, "next": nxt, "done": done}

    def stop(self):
        """ผู้ใช้กดหยุด: ตั้งธงแล้วปิดสตรีมที่เปิดอยู่ (รอบนี้จะถูกทิ้งทั้งรอบ)"""
        self.cancel = True
        st = self.stream
        if st is not None:
            try:
                st.close()
            except Exception:
                pass


class Conversation:
    def __init__(self, model, effort):
        self.id = uuid.uuid4().hex
        self.model = model
        self.effort = effort
        self.messages = []                  # ประวัติที่ส่งให้บริการ — ต่อท้ายอย่างเดียว
        self.log = []                       # สิ่งที่แสดงบนจอ (ไว้วาดใหม่หลังโหลดหน้าซ้ำ)
        self.usage = {"in": 0, "out": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "usd_known": True}
        self.used = time.time()


class Engine:
    """ตัวจัดการบทสนทนา · toolbox ต้องมี specs() system_prompt() context_line(ctx) label(name, args) run(name, args, ctx, ui)"""

    def __init__(self, toolbox, make_client):
        self.toolbox = toolbox
        self.make_client = make_client      # ฟังก์ชันคืน client ของ SDK (อ่านกุญแจตอนเรียก ไม่เก็บไว้ที่นี่)
        self.lock = threading.Lock()
        self.convs = {}
        self.turns = {}
        self.running = None                 # รอบที่กำลังทำ (ทั้งโปรแกรมทำทีละรอบ)

    # ----- บทสนทนา -----
    def conversation(self, cid):
        with self.lock:
            return self.convs.get(cid)

    def new_conversation(self, model, effort):
        conv = Conversation(model, effort)
        with self.lock:
            self.convs[conv.id] = conv
            while len(self.convs) > MAX_CONVERSATIONS:
                old = min(self.convs.values(), key=lambda c: c.used)
                if old is conv:
                    break
                del self.convs[old.id]
        return conv

    def drop(self, cid):
        with self.lock:
            self.convs.pop(cid, None)

    def busy(self):
        with self.lock:
            return self.running is not None and not self.running.done

    def turn(self, tid):
        with self.lock:
            return self.turns.get(tid)

    def current(self):
        """รอบที่กำลังทำอยู่ (หรือ None)"""
        with self.lock:
            t = self.running
            return t if t is not None and not t.done else None

    def reset(self):
        """ทิ้งทุกบทสนทนา (กุญแจหรือรุ่นโมเดลเปลี่ยน: ประวัติเดิมผูกกับบัญชีและรุ่นเดิม ใช้ต่อไม่ได้)"""
        with self.lock:
            ids = list(self.convs)
            self.convs.clear()
        return ids

    # ----- เริ่มรอบถาม–ตอบ -----
    def send(self, conv, text, ctx):
        """เริ่มรอบใหม่ในเธรดเบื้องหลัง คืน Turn · ยก RuntimeError ถ้ายังมีรอบที่ทำอยู่"""
        turn = Turn(conv.id, text)
        with self.lock:
            if self.running is not None and not self.running.done:
                raise RuntimeError("busy")
            self.running = turn
            self.turns[turn.id] = turn
            for old in [k for k, v in self.turns.items() if v.done and v is not turn][:-8]:
                del self.turns[old]
        conv.used = time.time()
        th = threading.Thread(target=self._run, args=(conv, turn, text, ctx), name="ai-turn", daemon=True)
        th.start()
        return turn

    def _run(self, conv, turn, text, ctx):
        from ..fea import cancel            # โมดูลเล็ก ไม่โหลดตัวคำนวณ
        entry = {"q": text, "a": "", "think": "", "tools": [], "notes": [], "cards": [], "stop": "", "usage": None}
        # เครื่องมือที่สั่งคำนวณหยุดได้ที่จุดพักของตัวคำนวณเมื่อผู้ใช้กดหยุด (เหมือนงานคำนวณของหน้าวิเคราะห์)
        cancel.watch(lambda: turn.cancel)
        try:
            stop = self._loop(conv, turn, text, ctx, entry)
        except cancel.Cancelled:            # สืบจาก BaseException จึงต้องดักแยก
            stop = "cancel"
        except Exception as exc:            # กันเธรดตายเงียบ: แจ้งหน้าจอแล้วจบรอบ
            stop = "error"
            self._fail(turn, entry, "internal", "ข้อผิดพลาดภายในของผู้ช่วย: %s" % type(exc).__name__)
        finally:
            cancel.watch(None)
        entry["stop"] = stop
        conv.log.append(entry)
        turn.emit("done", stop=stop)
        turn.stream = None
        with turn.lock:
            turn.done = True

    def _fail(self, turn, entry, code, msg):
        entry["notes"].append({"kind": "error", "code": code, "d": msg})
        turn.emit("error", code=code, d=msg)

    def _note(self, turn, entry, msg):
        entry["notes"].append({"kind": "notice", "d": msg})
        turn.emit("notice", d=msg)

    def _params(self, conv, msgs):
        return dict(
            model=conv.model,
            max_tokens=MAX_TOKENS,
            # คำสั่งระบบและเครื่องมือคงที่ → แคชได้ทั้งก้อน · ท้ายบทสนทนาแคชอัตโนมัติด้วย cache_control ระดับบน
            system=[{"type": "text", "text": self.toolbox.system_prompt(),
                     "cache_control": {"type": "ephemeral"}}],
            tools=self.toolbox.specs(),
            messages=msgs,
            thinking={"type": "adaptive", "display": "summarized"},
            output_config={"effort": effort_for(conv.model, conv.effort)},
            cache_control={"type": "ephemeral"},
            # ถ้ารุ่นหลักปฏิเสธคำขอด้วยตัวกรองความปลอดภัย ให้บริการลองรุ่นสำรองที่กำหนดไว้ให้เอง
            betas=list(BETAS),
            fallbacks="default",
        )

    def _loop(self, conv, turn, text, ctx, entry):
        anthropic = sdk()
        if anthropic is None:
            self._fail(turn, entry, "sdk", "โปรแกรมชุดนี้ยังไม่มีส่วนเชื่อมต่อ Claude (แพ็กเกจ anthropic)")
            return "error"
        try:
            client = self.make_client()
        except Exception as exc:
            self._fail(turn, entry, "auth", "เตรียมการเชื่อมต่อไม่ได้: %s" % type(exc).__name__)
            return "error"
        try:
            if not has_credentials(client):
                self._fail(turn, entry, "auth", "ยังไม่ได้ตั้งกุญแจ API หรือลงชื่อเข้าใช้ — กดปุ่มตั้งค่า")
                return "error"
            return self._steps(anthropic, client, conv, turn, text, ctx, entry)
        finally:
            try:
                client.close()
            except Exception:
                pass

    def _steps(self, anthropic, client, conv, turn, text, ctx, entry):
        specs = {t["name"]: t for t in self.toolbox.specs()}
        # ทำงานบนสำเนา แล้วค่อยบันทึกเข้าบทสนทนาเมื่อรอบนี้จบสมบูรณ์เท่านั้น
        msgs = list(conv.messages)
        head = self.toolbox.context_line(ctx)
        content = ([{"type": "text", "text": head}] if head else []) + [{"type": "text", "text": text}]
        msgs.append({"role": "user", "content": content})
        used = {"in": 0, "out": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "usd_known": True}
        json_fail = 0
        step = 0
        while True:
            if turn.cancel:
                return "cancel"
            resp = None
            mark = len(entry["a"])          # ข้อความของรอบย่อยก่อนหน้า (ก่อนเรียกเครื่องมือ) คงไว้เมื่อต้องขอรอบย่อยนี้ใหม่
            try:
                with client.beta.messages.stream(**self._params(conv, msgs)) as stream:
                    turn.stream = stream
                    for ev in stream:
                        if turn.cancel:
                            break
                        self._on_event(ev, turn, entry)
                    if not turn.cancel:
                        resp = stream.get_final_message()
            except ValueError:
                # SDK อ่าน JSON ของค่าที่ส่งให้เครื่องมือไม่ได้เลย: ยังไม่มีบล็อกให้ตอบ จึงขอรอบนี้ใหม่
                turn.stream = None
                if turn.cancel:
                    return "cancel"
                json_fail += 1
                if json_fail > JSON_RETRIES:
                    self._fail(turn, entry, "tool_json", "ผู้ช่วยส่งคำสั่งเครื่องมือที่อ่านไม่ได้ซ้ำหลายครั้ง ลองถามใหม่อีกครั้ง")
                    return "error"
                entry["a"] = entry["a"][:mark]
                turn.emit("retry", keep=mark)
                continue
            except anthropic.AuthenticationError:
                return self._api_fail(turn, entry, "auth",
                                      "กุญแจ API หรือการลงชื่อเข้าใช้ไม่ถูกต้องหรือหมดอายุ — ตรวจที่ปุ่มตั้งค่า")
            except anthropic.PermissionDeniedError as exc:
                return self._api_fail(turn, entry, "permission", "บัญชีนี้ไม่มีสิทธิ์ใช้รุ่นหรือบริการนี้", exc)
            except anthropic.NotFoundError as exc:
                return self._api_fail(turn, entry, "model", "ไม่พบรุ่นโมเดลนี้ในบัญชี — เลือกรุ่นอื่นที่ปุ่มตั้งค่า", exc)
            except anthropic.RateLimitError as exc:
                return self._api_fail(turn, entry, "rate",
                                      "ใช้ถึงขีดจำกัดของบัญชีแล้ว (อัตราการใช้หรือวงเงิน) รอสักครู่แล้วลองใหม่", exc)
            except anthropic.BadRequestError as exc:
                # รุ่นที่บริการกำหนดให้เก็บข้อมูล 30 วัน ถูกปฏิเสธด้วย 400 ในบัญชีที่ตั้งไม่เก็บข้อมูลเลย — บอกทางแก้ไว้ด้วย
                hint = (" · ถ้าบัญชีของโรงงานตั้งไม่เก็บข้อมูลเลย (zero data retention) รุ่นนี้ใช้ไม่ได้ ให้เลือกรุ่นอื่นที่ปุ่มตั้งค่า"
                        if conv.model in RETENTION_MODELS else "")
                return self._api_fail(turn, entry, "request",
                                      "บริการไม่รับคำขอนี้ — ถ้าเกิดซ้ำให้กด “บทสนทนาใหม่”" + hint, exc)
            except anthropic.APIStatusError as exc:
                return self._api_fail(turn, entry, "service",
                                      "บริการ Claude ขัดข้องหรือหนาแน่นชั่วคราว ลองใหม่อีกครั้ง", exc)
            except anthropic.APIConnectionError:
                return self._api_fail(turn, entry, "network",
                                      "ต่อไปยังบริการ Claude ไม่ได้ — ตรวจอินเทอร์เน็ตหรือพร็อกซีของเครื่องนี้")
            finally:
                turn.stream = None
            if turn.cancel or resp is None:
                return "cancel"

            self._count(conv, resp, used, turn, entry)
            reason = resp.stop_reason
            if reason == "refusal":
                # เนื้อหาอาจว่างหรือค้างครึ่งทาง: ทิ้งทั้งรอบ ไม่บันทึกเข้าบทสนทนา
                det = getattr(resp, "stop_details", None)
                cat = getattr(det, "category", None)
                self._fail(turn, entry, "refusal",
                           "ระบบความปลอดภัยของ Claude ไม่ตอบคำขอนี้%s — ข้อความที่ค้างอยู่ด้านบนไม่ถูกใช้ต่อ ลองถามใหม่ด้วยถ้อยคำอื่น"
                           % ((" (หมวด %s)" % cat) if cat else ""))
                return "refusal"
            kept = _echo(resp.content)
            calls = [b for b in kept if b.type == "tool_use"]
            if reason == "pause_turn":
                msgs.append({"role": "assistant", "content": kept})
                step += 1
                if step >= MAX_STEPS:
                    self._fail(turn, entry, "steps", "ผู้ช่วยทำงานต่อเนื่องนานเกินกำหนด จึงหยุดรอบนี้")
                    return "error"
                continue
            if reason == "tool_use" and calls:
                step += 1
                if step > MAX_STEPS:
                    self._fail(turn, entry, "steps",
                               "ผู้ช่วยเรียกเครื่องมือเกิน %d รอบในคำถามเดียว จึงหยุดไว้ ลองถามให้แคบลง" % MAX_STEPS)
                    return "error"
                msgs.append({"role": "assistant", "content": kept})
                results = []
                for b in calls:
                    results.append(self._call(b, specs, ctx, turn, entry))
                msgs.append({"role": "user", "content": results})
                continue
            if calls:
                # หยุดด้วยเหตุอื่น (เช่นคำตอบยาวเกิน) ขณะมีคำสั่งเครื่องมือค้าง: ค่าที่ส่งมาอาจถูกตัด ห้ามรัน
                self._fail(turn, entry, "cut", "คำตอบถูกตัดกลางคำสั่งเครื่องมือ จึงทิ้งรอบนี้ ลองถามใหม่ให้สั้นลง")
                return "error"
            if not kept:
                self._fail(turn, entry, "empty", "ไม่ได้รับคำตอบจากบริการ ลองถามใหม่อีกครั้ง")
                return "error"
            if reason == "max_tokens":
                self._note(turn, entry, "คำตอบยาวเกินขีดจำกัดจึงถูกตัดท้าย — ขอให้ผู้ช่วยตอบต่อได้")
            elif reason not in ("end_turn", "stop_sequence"):
                self._note(turn, entry, "บริการจบคำตอบด้วยเหตุ: %s" % reason)
            msgs.append({"role": "assistant", "content": kept})
            conv.messages = msgs            # รอบจบสมบูรณ์: บันทึกเข้าบทสนทนา
            return "end"

    def _api_fail(self, turn, entry, code, msg, exc=None):
        if turn.cancel:
            return "cancel"                 # การปิดสตรีมตอนกดหยุดทำให้เกิดข้อผิดพลาดการเชื่อมต่อ ซึ่งไม่ใช่ความผิดพลาดจริง
        detail = ""
        if exc is not None:
            raw = getattr(exc, "message", None) or ""
            detail = str(raw)[:300]
        self._fail(turn, entry, code, msg + ((" · รายละเอียดจากบริการ: " + detail) if detail else ""))
        return "error"

    def _on_event(self, ev, turn, entry):
        kind = ev.type
        if kind == "content_block_delta":
            d = ev.delta
            if d.type == "text_delta" and d.text:
                entry["a"] += d.text
                turn.emit("text", d=d.text)
            elif d.type == "thinking_delta" and d.thinking:
                entry["think"] += d.thinking
                turn.emit("think", d=d.thinking)
        elif kind == "content_block_start":
            b = ev.content_block
            if b.type == "thinking":
                gap = "\n\n" if entry["think"] and not entry["think"].endswith("\n") else ""
                entry["think"] += gap
                turn.emit("think", d=gap)
            elif b.type == "text":
                # ข้อความก่อนและหลังการเรียกเครื่องมือเป็นคนละย่อหน้า
                if entry["a"] and not entry["a"].endswith("\n"):
                    entry["a"] += "\n\n"
                    turn.emit("text", d="\n\n")
            elif b.type == "fallback":
                # รุ่นหลักปฏิเสธ บริการสลับไปรุ่นสำรอง: ข้อความก่อนหน้านี้ในรอบเดียวกันยังใช้ได้ตามที่ได้รับ
                to = getattr(getattr(b, "to", None), "model", "") or "รุ่นสำรอง"
                self._note(turn, entry, "รุ่นที่เลือกไม่ตอบคำขอนี้ บริการจึงสลับไปใช้ %s ให้อัตโนมัติ" % to)

    def _count(self, conv, resp, used, turn, entry):
        u = resp.usage
        one = {"in": u.input_tokens or 0, "out": u.output_tokens or 0,
               "cache_read": getattr(u, "cache_read_input_tokens", None) or 0,
               "cache_write": getattr(u, "cache_creation_input_tokens", None) or 0}
        usd = estimate_usd(resp.model, one)
        for target in (used, conv.usage):
            for k, v in one.items():
                target[k] += v
            if usd is None:
                target["usd_known"] = False
            else:
                target["usd"] += usd
        if resp.model != conv.model and not any(n.get("served") == resp.model for n in entry["notes"]):
            entry["notes"].append({"kind": "served", "served": resp.model,
                                   "d": "คำตอบรอบนี้มาจากรุ่น %s" % resp.model})
            turn.emit("notice", d="คำตอบรอบนี้มาจากรุ่น %s" % resp.model)
        entry["usage"] = dict(used, context=one["in"] + one["cache_read"] + one["cache_write"])
        turn.emit("usage", turn=entry["usage"], total=dict(conv.usage))

    def _call(self, block, specs, ctx, turn, entry):
        """รันเครื่องมือหนึ่งตัว คืนบล็อก tool_result (ผิดพลาดก็ต้องคืน เพื่อให้ผู้ช่วยแก้ตัวเองได้)"""
        name, args = block.name, block.input
        label = self.toolbox.label(name, args if isinstance(args, dict) else {})
        rec = {"id": block.id, "name": name, "label": label, "ok": None, "note": ""}
        entry["tools"].append(rec)
        turn.emit("tool", id=block.id, name=name, label=label)
        spec = specs.get(name)
        err = None
        if spec is None:
            err = "ไม่มีเครื่องมือชื่อ %s" % name
        elif turn.cancel:
            err = "ผู้ใช้กดหยุด"
        else:
            err = check_input(args, spec["input_schema"])
            if err:
                # รูปแบบเดียวกับที่คู่มือของบริการกำหนดสำหรับค่าที่อ่านไม่ได้: ส่งของที่ได้รับกลับไปให้ผู้ช่วยแก้
                err = json.dumps({"INVALID_JSON": json.dumps(args, ensure_ascii=False, default=str)[:2000],
                                  "problem": err}, ensure_ascii=False)
        if err is None:
            try:
                out, note = self.toolbox.run(name, args, ctx, _Ui(turn, entry, block.id))
                body = json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
                if len(body) > MAX_TOOL_CHARS:
                    err = "ผลของเครื่องมือยาวเกินขีดจำกัด (%d ตัวอักษร) — ขอให้แคบลง" % len(body)
            except ToolError as exc:
                err = str(exc)
            except Exception as exc:
                err = "เครื่องมือทำงานผิดพลาด: %s" % type(exc).__name__
        if err is not None:
            rec["ok"], rec["note"] = False, err[:200] if not err.startswith("{") else "ค่าที่ส่งมาไม่ถูกต้อง"
            turn.emit("tool_done", id=block.id, ok=False, note=rec["note"])
            return {"type": "tool_result", "tool_use_id": block.id, "content": err, "is_error": True}
        rec["ok"], rec["note"] = True, note or ""
        turn.emit("tool_done", id=block.id, ok=True, note=rec["note"])
        return {"type": "tool_result", "tool_use_id": block.id, "content": body}


class _Ui:
    """สิ่งที่เครื่องมือบอกหน้าจอได้ระหว่างทำงาน: ความคืบหน้า และการ์ดข้อเสนอที่ผู้ใช้กดเอง"""

    def __init__(self, turn, entry, block_id):
        self.turn, self.entry, self.id = turn, entry, block_id
        self.last = None

    def note(self, text):
        text = str(text)[:200]
        if text != self.last:               # ตัวคำนวณแจ้งข้อความเดิมซ้ำหลายครั้งระหว่างขั้น
            self.last = text
            self.turn.emit("tool_note", id=self.id, d=text)

    def card(self, card):
        self.entry["cards"].append(card)
        self.turn.emit("card", card=card)


class ToolError(Exception):
    """ข้อผิดพลาดที่เครื่องมือตั้งใจบอกผู้ช่วย (ข้อความถูกส่งกลับเป็นผลเครื่องมือแบบ is_error)"""


def _echo(content):
    """เนื้อหาของผู้ช่วยที่จะส่งกลับในคำขอถัดไป

    ปกติส่งกลับทั้งหมดตามที่ได้รับ · ถ้ารอบนั้นมีการสลับรุ่นกลางคำตอบ (บล็อก fallback) ให้ตัดบล็อกภายในของรุ่นที่ปฏิเสธ
    ซึ่งอยู่ก่อนบล็อก fallback ตัวสุดท้ายออก (การคิดและคำสั่งเครื่องมือ) คงข้อความและบล็อก fallback ไว้ที่เดิม
    ตามกติกาของบริการ
    """
    last = -1
    for i, b in enumerate(content):
        if b.type == "fallback":
            last = i
    if last < 0:
        return list(content)
    return [b for i, b in enumerate(content) if i >= last or b.type in ("text", "fallback")]
