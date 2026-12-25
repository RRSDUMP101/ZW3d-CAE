"""เซิร์ฟเวอร์ Claude จำลองสำหรับชุดทดสอบผู้ช่วย AI (รุ่น 2.76) — ไม่ต่ออินเทอร์เน็ต ไม่ใช้กุญแจจริง ไม่มีค่าใช้จ่าย

โปรแกรมถูกชี้มาที่นี่ด้วยตัวแปร RRS_CAE_AI_URL · ตอบ POST /v1/messages แบบสตรีม (SSE) ตามบทที่กำหนดด้วยคำในข้อความล่าสุดของผู้ใช้:
  [tool]      เรียกเครื่องมือ get_design หนึ่งครั้ง แล้วตอบเป็นข้อความเมื่อได้ผลเครื่องมือ (สะท้อนผลเครื่องมือ 160 ตัวอักษรแรกกลับมา)
  [results]   เรียก get_results          [stock]  เรียก list_stock          [manual]  เรียก search_manual
  [whatif]    เรียก try_change (ลดน้ำหนักบรรทุกเป็น 1,500 กก.)
  [card]      เรียก try_change แล้ว propose_change (การ์ดข้อเสนอ) แล้วตอบ
  [badtool]   เรียก try_change ด้วยทางที่ไม่อยู่ในรายการ      [twotools]  เรียกสองเครื่องมือในรอบเดียว
  [loop]      เรียกเครื่องมือทุกรอบไม่หยุด                  [badjson]   ส่งค่าเครื่องมือที่อ่านเป็น JSON ไม่ได้
  [cuttool]   คำตอบถูกตัดกลางคำสั่งเครื่องมือ               [maxtok]    คำตอบถูกตัดท้าย
  [fallback]  บริการสลับไปรุ่นสำรองกลางคำตอบ               [refuse]    จบด้วย stop_reason = refusal
  [slow]      ส่งข้อความช้า ๆ (ทดสอบปุ่มหยุด)              [err529]    ตอบ 529     [streamerr]  ส่ง error กลางสตรีม
  อื่น ๆ       ตอบข้อความธรรมดา (ANSWER)
กุญแจ "bad-key" ได้ 401 เสมอ · GET /v1/models/<id> ใช้ทดสอบการเชื่อมต่อ
GET /_requests คืนคำขอ /v1/messages ที่ได้รับทั้งหมด (ให้ชุดทดสอบตรวจสิ่งที่โปรแกรมส่งออกจริง)

ใช้ในชุดทดสอบ: srv, url = fake_claude.start()  ·  รันเป็นโปรแกรม: python -m rrs_cae.tests.fake_claude 8743
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _sse(event, data):
    return ("event: %s\ndata: %s\n\n" % (event, json.dumps(data, ensure_ascii=False))).encode("utf-8")


def _last_user_text(body):
    """ข้อความล่าสุดที่ผู้ใช้พิมพ์ (ข้ามข้อความที่มีแต่ผลเครื่องมือ)"""
    for m in reversed(body.get("messages") or []):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            return c
        texts = [b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text"]
        if texts:
            return " ".join(texts)
    return ""


def _rounds(body):
    """จำนวนรอบที่ผู้ช่วยตอบไปแล้วหลังคำถามล่าสุดของผู้ใช้ (0 = เพิ่งได้คำถาม)"""
    n = 0
    for m in reversed(body.get("messages") or []):
        if m.get("role") == "assistant":
            n += 1
            continue
        c = m.get("content")
        if isinstance(c, str) or any(isinstance(b, dict) and b.get("type") == "text" for b in c or []):
            break
    return n


ANSWER = "สวัสดีครับ นี่คือคำตอบจำลอง **ตัวหนา** และตาราง\n\n| ก | ข |\n|---|---|\n| 1 | 2 |\n"


def _pending_tool_results(body):
    """ผลเครื่องมือในข้อความสุดท้าย (ถ้าข้อความสุดท้ายเป็นผลเครื่องมือ)"""
    msgs = body.get("messages") or []
    if not msgs or msgs[-1].get("role") != "user" or isinstance(msgs[-1].get("content"), str):
        return []
    return [b for b in msgs[-1].get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_result"]


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # ---------- ตัวช่วย ----------
    def _json(self, status, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.send_header("request-id", "req_fake")
        self.end_headers()
        self.wfile.write(raw)

    def _error(self, status, typ, msg):
        self._json(status, {"type": "error", "error": {"type": typ, "message": msg}})

    def _auth_ok(self):
        key = self.headers.get("x-api-key") or ""
        auth = self.headers.get("authorization") or ""
        if not key and auth.lower().startswith("bearer "):
            key = auth[7:].strip()
        self.key_seen = {"tail": key[-4:], "len": len(key)}
        if not key or key == "bad-key":
            self._error(401, "authentication_error", "invalid x-api-key")
            return False
        return True

    # ---------- GET ----------
    def do_GET(self):
        srv = self.server
        if self.path.startswith("/_requests"):
            with srv.lock:
                return self._json(200, {"requests": list(srv.requests)})
        if self.path.startswith("/v1/models/"):
            if not self._auth_ok():
                return
            mid = self.path.split("/v1/models/", 1)[1].split("?")[0]
            if mid == "no-such-model":
                return self._error(404, "not_found_error", "model: " + mid)
            return self._json(200, {"type": "model", "id": mid, "display_name": mid,
                                    "created_at": "2026-01-01T00:00:00Z"})
        self._error(404, "not_found_error", self.path)

    # ---------- POST ----------
    def do_POST(self):
        srv = self.server
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        if not self.path.startswith("/v1/messages"):
            return self._error(404, "not_found_error", self.path)
        if not self._auth_ok():
            return
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            return self._error(400, "invalid_request_error", "bad json")
        with srv.lock:
            srv.requests.append({"path": self.path, "beta": self.headers.get("anthropic-beta") or "",
                                 "key": self.key_seen, "body": body})
        text = _last_user_text(body)
        results = _pending_tool_results(body)
        if "[err529]" in text:
            return self._error(529, "overloaded_error", "Overloaded")
        if not body.get("stream"):
            return self._error(400, "invalid_request_error", "fake server: stream only")

        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.send_header("request-id", "req_fake")
        self.send_header("connection", "close")
        self.end_headers()
        self.close_connection = True
        w = self.wfile

        def send(event, data):
            w.write(_sse(event, data))
            w.flush()

        model = body.get("model") or "claude-fake"
        with srv.lock:
            srv.count += 1
            mid = "msg_fake_%04d" % srv.count
        send("message_start", {"type": "message_start", "message": {
            "id": mid, "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 1,
                      "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}})
        idx = [0]

        def thinking(txt):
            i = idx[0]
            idx[0] += 1
            send("content_block_start", {"type": "content_block_start", "index": i,
                                         "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
            send("content_block_delta", {"type": "content_block_delta", "index": i,
                                         "delta": {"type": "thinking_delta", "thinking": txt}})
            send("content_block_delta", {"type": "content_block_delta", "index": i,
                                         "delta": {"type": "signature_delta", "signature": "sig-" + mid}})
            send("content_block_stop", {"type": "content_block_stop", "index": i})

        def say(parts, delay=0.0):
            i = idx[0]
            idx[0] += 1
            send("content_block_start", {"type": "content_block_start", "index": i,
                                         "content_block": {"type": "text", "text": ""}})
            for p in parts:
                if delay:
                    time.sleep(delay)
                send("content_block_delta", {"type": "content_block_delta", "index": i,
                                             "delta": {"type": "text_delta", "text": p}})
            send("content_block_stop", {"type": "content_block_stop", "index": i})

        def tool(name, args):
            i = idx[0]
            idx[0] += 1
            send("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                "type": "tool_use", "id": "toolu_fake_%s_%d" % (mid[-4:], i), "name": name, "input": {}}})
            js = json.dumps(args, ensure_ascii=False)
            half = max(1, len(js) // 2)
            for piece in (js[:half], js[half:]):
                if piece:
                    send("content_block_delta", {"type": "content_block_delta", "index": i,
                                                 "delta": {"type": "input_json_delta", "partial_json": piece}})
            send("content_block_stop", {"type": "content_block_stop", "index": i})

        def finish(reason, extra=None):
            delta = {"stop_reason": reason, "stop_sequence": None}
            if extra:
                delta.update(extra)
            send("message_delta", {"type": "message_delta", "delta": delta,
                                   "usage": {"output_tokens": 42}})
            send("message_stop", {"type": "message_stop"})

        try:
            if results and "[loop]" in text:
                tool("get_design", {})
                finish("tool_use")
            elif results and "[card]" in text and _rounds(body) == 1 and not results[0].get("is_error"):
                tool("propose_change", {"variant": "v1", "title": "ลดน้ำหนักบรรทุกพิกัดเป็น 1,500 กก."})
                finish("tool_use")
            elif results:
                # รอบที่สอง: ได้ผลเครื่องมือแล้ว ตอบเป็นข้อความ พร้อมสะท้อนผลบางส่วนกลับ
                first = results[0].get("content")
                if isinstance(first, list):
                    first = " ".join(b.get("text", "") for b in first if isinstance(b, dict))
                flag = "ผิดพลาด" if results[0].get("is_error") else "สำเร็จ"
                say(["ได้ผลจากเครื่องมือแล้ว (%s): " % flag, str(first)[:160]])
                finish("end_turn")
            elif "[tool]" in text:
                thinking("ต้องดูแบบปัจจุบันก่อน")
                tool("get_design", {})
                finish("tool_use")
            elif "[whatif]" in text or "[card]" in text:
                thinking("ลองลดน้ำหนักบรรทุก")
                tool("try_change", {"changes": [{"path": "payload_kg", "value": 1500}]})
                finish("tool_use")
            elif "[results]" in text:
                tool("get_results", {"view": "summary"})
                finish("tool_use")
            elif "[stock]" in text:
                tool("list_stock", {})
                finish("tool_use")
            elif "[manual]" in text:
                tool("search_manual", {"query": "ข้อจำกัด"})
                finish("tool_use")
            elif "[badtool]" in text:
                tool("try_change", {"changes": [{"path": "__class__", "value": 1}]})
                finish("tool_use")
            elif "[twotools]" in text:
                tool("get_design", {})
                tool("search_manual", {"query": "ศูนย์เฉือน"})
                finish("tool_use")
            elif "[loop]" in text:
                tool("get_design", {})
                finish("tool_use")
            elif "[badjson]" in text:
                i = idx[0]
                idx[0] += 1
                send("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                    "type": "tool_use", "id": "toolu_fake_bad", "name": "get_design", "input": {}}})
                send("content_block_delta", {"type": "content_block_delta", "index": i,
                                             "delta": {"type": "input_json_delta", "partial_json": "][ nonsense"}})
                send("content_block_stop", {"type": "content_block_stop", "index": i})
                finish("tool_use")
            elif "[cuttool]" in text:
                tool("get_design", {})
                finish("max_tokens")
            elif "[maxtok]" in text:
                say(["คำตอบที่ถูกตัด"])
                finish("max_tokens")
            elif "[fallback]" in text:
                thinking("รุ่นหลักคิด")
                say(["ข้อความจากรุ่นหลัก "])
                i = idx[0]
                idx[0] += 1
                send("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                    "type": "fallback", "from": {"model": model}, "to": {"model": "claude-opus-4-8"},
                    "trigger": {"type": "refusal", "category": None}}})
                send("content_block_stop", {"type": "content_block_stop", "index": i})
                thinking("รุ่นสำรองคิด")
                say(["ข้อความจากรุ่นสำรอง"])
                finish("end_turn")
            elif "[refuse]" in text:
                finish("refusal", {"stop_details": {"type": "refusal", "category": "general_harms",
                                                    "explanation": "declined (fake)"}})
            elif "[slow]" in text:
                say(["ช้า "] * 200, delay=0.05)
                finish("end_turn")
            elif "[streamerr]" in text:
                say(["เริ่มตอบ "])
                send("error", {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
            else:
                thinking("คิดสั้น ๆ")
                say([ANSWER[i:i + 9] for i in range(0, len(ANSWER), 9)], delay=0.03)
                finish("end_turn")
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass


def start(port=0):
    """เปิดเซิร์ฟเวอร์จำลองบนพอร์ตว่าง คืน (server, base_url) · ปิดด้วย server.shutdown()"""
    srv = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    srv.daemon_threads = True
    srv.lock = threading.Lock()
    srv.requests = []
    srv.count = 0
    t = threading.Thread(target=srv.serve_forever, name="fake-claude", daemon=True)
    t.start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


if __name__ == "__main__":
    import sys
    s, url = start(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print(url, flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        s.shutdown()
