"""ใบสั่งงานช่างที่เก็บกับฉบับ (รุ่น 2.63) — พิมพ์ซ้ำได้ มีเลขรายงาน อยู่ในเอกสารส่งฝ่ายผลิต

ที่มา: ใบสั่งงานช่างเดิมพิมพ์จากหน้าต่างผู้ช่วยแก้แบบในเบราว์เซอร์เท่านั้น — กด "ใช้แบบที่แก้แล้ว" แล้วพิมพ์ซ้ำไม่ได้
และใบนั้นไม่มีเลขรายงาน (เอกสารทิศทาง ข้อ 2.3)

หลักการ
- ข้อความ "สิ่งที่ต้องทำ" มาจากคำแนะนำของผู้ช่วยที่ผู้ใช้กดใช้ (หน้าจอส่งมาตอนบันทึก) — โปรแกรมเก็บเป็นข้อมูลล้วน ไม่เก็บ HTML
- รายการตัดเหล็ก **ไม่เชื่อค่าที่หน้าจอส่งมา**: คิดใหม่ที่เครื่องแม่ข่ายจากแบบก่อนแก้ เทียบกับแบบที่บันทึกจริงของฉบับนั้น
  (assist.worklist ตัวเดียวกับผู้ช่วย) — ถ้าผู้ใช้แก้แบบต่อหลังใช้คำแนะนำ รายการเหล็กยังตรงกับฉบับที่บันทึก และใบบอกว่าแบบถูกแก้ต่อ
- เก็บครั้งเดียวตอนบันทึกฉบับ ไม่มีคำสั่งแก้ทีหลัง (เหมือนฉบับ)
- ภาพตำแหน่งบนโมเดล 3 มิติไม่ได้เก็บ (พิมพ์ได้จากหน้าต่างผู้ช่วยก่อนกดใช้) — ใบนี้มีรูปหน้าตัด รูปย้ายเพลา และผังคานขวาง
- โปรแกรมไม่ได้ตรวจกำลังของรอยเชื่อม · กระดาษหน้างานใช้คำว่า "ตรวจแล้ว"
"""
from __future__ import annotations

from html import escape as e

from . import assist, body

MODES = {"redesign": "แก้แบบก่อนผลิต", "retrofit": "เสริมของที่ผลิตแล้ว"}
MAX_CHANGES = 40
NOT_CHECKED = ("สิ่งที่โปรแกรมไม่ได้ตรวจ: รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะของแผ่นบาง · "
               "ความยาวในรายการตัดเป็นความยาวในโมเดล ยังไม่หักหรือเผื่อรอยต่อ — วัดจากงานจริงก่อนตัด")
SK_CSS = (".sk{width:100%;height:auto;display:block}.sk text{font-size:11px;fill:#16202a;font-family:inherit}"
          ".sk .sk-ink{stroke:#16202a;fill:none}.sk .sk-body{fill:#e8ecf1;stroke:#16202a}"
          ".sk .sk-old{stroke:#86909b;fill:none;stroke-dasharray:5 4}.sk .sk-oldf{fill:#86909b}.sk .sk-new{stroke:#b3261e;fill:#f9e1df}"
          ".sk .sk-newl{stroke:#b3261e;fill:none}.sk .sk-newf{fill:#b3261e;font-weight:700}.sk .sk-dim{stroke:#1667c7;fill:none}"
          ".sk .sk-dimf{fill:#1667c7}.sk .sk-mid{stroke:#55606c;stroke-dasharray:8 3 2 3;fill:none}.sk .sk-hole{fill:#fff;stroke:#16202a}"
          ".sk .sk-okband{fill:#24704a;opacity:.55}.sk .sk-okf{fill:#24704a}")


# ---------------------------------------------------------------- รับข้อมูลจากหน้าจอ: เก็บเฉพาะข้อความและตัวเลข
def _txt(v, n=400) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 1e7:
        return None
    return float(v)


def _nums(v, n=80) -> list:
    return [x for x in (_num(q) for q in (v if isinstance(v, list) else [])[:n]) if x is not None]


def _clean_draw(d):
    """ข้อมูลรูปประกอบ: ตัวเลขล้วน (ชนิดชิ้นเป็นคำสั้น ๆ) — รูปวาดใหม่ที่เครื่องแม่ข่ายจากตัวเลขนี้"""
    if not isinstance(d, dict):
        return None
    t = d.get("type")
    if t == "axle":
        o = {k: _num(d.get(k)) for k in ("L", "xc", "a0", "a1", "dx", "attach", "lo", "hi")}
        return {"type": "axle", **o} if all(o[k] is not None for k in ("L", "xc", "a0", "a1")) and o["L"] - o["xc"] > 1 else None
    if t == "plan":
        o = {k: _num(d.get(k)) for k in ("L", "W", "x0", "x1", "rails")}
        if any(v is None for v in o.values()) or o["L"] <= 1 or o["W"] <= 1:
            return None
        return {"type": "plan", **o, "cross": _nums(d.get("cross")), "new": _nums(d.get("new")), "old": _nums(d.get("old"))}
    if t == "section":
        def pieces(ps):
            out = []
            for q in (ps if isinstance(ps, list) else [])[:12]:
                if not isinstance(q, dict) or not isinstance(q.get("dims"), dict):
                    return None
                dims = {k: _num(v) for k, v in q["dims"].items() if k in ("b", "h", "t", "d", "c", "tw", "tf") and _num(v) is not None}
                kind = "".join(ch for ch in str(q.get("kind") or "") if ch.isalnum())[:12]
                w = dims.get("d") if kind == "pipe" else dims.get("t") if kind == "flat" else dims.get("b", dims.get("h"))
                hh = dims.get("d") if kind == "pipe" else dims.get("h")
                if not w or not hh or w <= 0 or hh <= 0:
                    return None
                out.append({"kind": kind, "dims": dims, "dy": _num(q.get("dy")) or 0.0, "dz": _num(q.get("dz")) or 0.0,
                            "rot": bool(q.get("rot")), "kept": bool(q.get("kept"))})
            return out or None
        old, new = pieces(d.get("old")), pieces(d.get("new"))
        return {"type": "section", "old": old, "new": new} if old and new else None
    return None


def clean(wo) -> dict:
    """ข้อมูลใบสั่งงานจากหน้าจอ → ข้อความและตัวเลขที่เก็บได้ · ไม่ถูกรูป = ValueError ภาษาไทย"""
    if not isinstance(wo, dict):
        raise ValueError("ข้อมูลใบสั่งงานช่างไม่ถูกรูปแบบ")
    ch = wo.get("changes")
    if not isinstance(ch, list) or not ch:
        raise ValueError("ใบสั่งงานช่างไม่มีรายการสิ่งที่ต้องทำ")
    if len(ch) > MAX_CHANGES:
        raise ValueError(f"ใบสั่งงานช่างมีรายการเกิน {MAX_CHANGES} ข้อ")
    out = []
    for c in ch:
        if not isinstance(c, dict):
            raise ValueError("ข้อมูลใบสั่งงานช่างไม่ถูกรูปแบบ")
        d = c.get("detail") if isinstance(c.get("detail"), dict) else {}
        row = {"part": _txt(c.get("part"), 120), "from": _txt(c.get("from"), 200), "to": _txt(c.get("to"), 200),
               "how": _txt(c.get("how"), 120), "what": _txt(d.get("what") or c.get("what"), 400),
               "where": [_txt(w, 400) for w in (d.get("where") if isinstance(d.get("where"), list) else c.get("where")
                                               if isinstance(c.get("where"), list) else [])[:12] if _txt(w)],
               "check": _txt(d.get("check") or c.get("check"), 400), "draw": _clean_draw(d.get("draw") or c.get("draw"))}
        if not row["part"]:
            raise ValueError("ใบสั่งงานช่าง: มีข้อที่ไม่บอกชิ้นส่วน")
        out.append(row)
    lst = lambda k: [_txt(t, 400) for t in (wo.get(k) if isinstance(wo.get(k), list) else [])[:20] if _txt(t)]
    try:
        rounds = max(1, min(20, int(wo.get("rounds") or 1)))
    except (TypeError, ValueError):
        rounds = 1
    return {"v": 1, "mode": wo.get("mode") if wo.get("mode") in MODES else "redesign",
            "focus": "strength" if wo.get("focus") == "strength" else "all", "ball": "info" if wo.get("ball") == "info" else "fix",
            "rounds": rounds, "changes": out, "notes": lst("notes"), "rule_notes": lst("rule_notes"),
            "from_report": _txt(wo.get("from_report"), 40)}


def build(wo, saved_spec: dict, mats=None) -> dict:
    """ใบสั่งงานที่จะเก็บกับฉบับ: ข้อความจากผู้ช่วย + รายการตัดเหล็กที่คิดใหม่จาก (แบบก่อนแก้ → แบบที่บันทึก)

    wo["base"] = ค่าแบบก่อนใช้คำแนะนำ · wo["fixed"] = ค่าแบบที่ผู้ช่วยเสนอ (ใช้ดูว่าผู้ใช้แก้ต่อหรือไม่)"""
    data = clean(wo)
    if not isinstance(wo.get("base"), dict):
        raise ValueError("ใบสั่งงานช่าง: ไม่มีค่าแบบก่อนแก้ จึงคิดรายการตัดเหล็กไม่ได้")
    m = {"materials": mats} if mats else {}
    try:
        after = body.normalize({**saved_spec, **m})
        before = body.normalize({**{k: v for k, v in wo["base"].items() if k != "materials"}, **m})
        if before.get("kind") != after.get("kind"):
            raise ValueError("ใบสั่งงานช่าง: แบบก่อนแก้เป็นคนละชนิดงานกับแบบที่บันทึก")
        data["work"] = assist.worklist(before, after)
        data["edited"] = False
        if isinstance(wo.get("fixed"), dict):
            w2 = assist.worklist(body.normalize({**{k: v for k, v in wo["fixed"].items() if k != "materials"}, **m}), after)
            data["edited"] = bool(w2["rows"] or w2["moves"])
    except ValueError:
        raise
    except Exception as ex:                       # ค่าแบบก่อนแก้ใช้ไม่ได้ (เช่น ข้อมูลขาด): ไม่เก็บใบที่รายการเหล็กไม่ครบ
        raise ValueError(f"ใบสั่งงานช่าง: คิดรายการตัดเหล็กจากแบบก่อนแก้ไม่ได้ ({type(ex).__name__})") from ex
    if not (data["work"]["rows"] or data["work"]["moves"]):
        raise ValueError("ใบสั่งงานช่าง: แบบที่บันทึกไม่มีเหล็กหรือตำแหน่งที่ต่างจากแบบก่อนแก้ จึงไม่มีงานให้สั่ง")
    return data


def brief(data: dict | None) -> dict | None:
    """สรุปสั้นสำหรับหน้าจอ"""
    if not data:
        return None
    w = data.get("work") or {}
    return {"mode": data.get("mode"), "n": len(data.get("changes") or []), "rows": len(w.get("rows") or []),
            "total_kg": w.get("total_kg"), "edited": bool(data.get("edited"))}


# ---------------------------------------------------------------- รูปประกอบ (ชุดเดียวกับหน้าต่างผู้ช่วย วาดใหม่จากตัวเลข)
def _n(v, d=0) -> str:
    return f"{float(v):,.{d}f}"


def _arrow(x1, x2, y, cls="sk-dim") -> str:
    d, a = (1 if x2 > x1 else -1), 6
    return (f'<path class="{cls}" stroke-width="1.2" d="M{x1:.1f},{y}H{x2:.1f}M{x1 + d * a:.1f},{y - 3.5}L{x1:.1f},{y}L{x1 + d * a:.1f},{y + 3.5}'
            f'M{x2 - d * a:.1f},{y - 3.5}L{x2:.1f},{y}L{x2 - d * a:.1f},{y + 3.5}"/>')


def _sk_axle(d) -> str:
    pad, W, yF = 70, 720, 96
    sc = (W - 2 * pad) / (d["L"] - d["xc"])
    X = lambda x: pad + (x - d["xc"]) * sc
    a0, a1, dx = d["a0"], d["a1"], d.get("dx") or 0.0
    back, mid = a1 > a0, d["L"] / 2
    off = a1 - mid

    def wheel(x, cls):
        return (f'<circle class="{cls}" cx="{X(x):.1f}" cy="{yF + 42}" r="20" stroke-width="2"/>'
                f'<circle class="{cls}" cx="{X(x):.1f}" cy="{yF + 42}" r="4" stroke-width="1.5"/>'
                f'<path class="{cls}" stroke-width="1.5" d="M{X(x):.1f},{yF + 10}V{yF + 38}"/>')

    def hang(x, cls):
        return "".join(f'<path class="{cls}" stroke-width="1.5" d="M{X(x + k * dx) - 5:.1f},{yF + 10}h10l-5,9z"/>' for k in (-1, 1)) if dx > 0 else ""
    band = ""
    if d.get("lo") is not None and d.get("hi") is not None and d["hi"] >= d["lo"]:
        band = (f'<rect class="sk-okband" x="{X(d["lo"]):.1f}" y="{yF - 9}" width="{max(2, (d["hi"] - d["lo"]) * sc):.1f}" height="7"/>'
                f'<text class="sk-okf" x="{X(d["hi"]) + 5:.1f}" y="{yF - 14}">ช่วงที่แรงกดลูกบอลอยู่ในเกณฑ์ {_n(d["lo"])}–{_n(d["hi"])}</text>')
    offs = (_arrow(X(mid), X(a1), 46) + f'<text class="sk-dimf" x="{max(X(mid), X(a1)) + 6:.1f}" y="50">'
            f'{"หลัง" if off > 0 else "หน้า"}กึ่งกลาง {_n(abs(off))} มม.</text>') if abs(off) > 1 else ""
    return (f'<svg class="sk" viewBox="0 0 {W} 222" role="img" aria-label="ตำแหน่งชุดเพลาเดิมและใหม่ มองจากด้านข้าง">{band}'
            f'<rect class="sk-body" x="{X(0):.1f}" y="{yF}" width="{d["L"] * sc:.1f}" height="10" stroke-width="1.5"/>'
            f'<path class="sk-ink" stroke-width="3" d="M{X(d["xc"]):.1f},{yF + 12}L{X(max(d.get("attach") or 0.0, 0)):.1f},{yF + 8}"/>'
            f'<circle class="sk-body" cx="{X(d["xc"]):.1f}" cy="{yF + 12}" r="6" stroke-width="1.5"/>'
            f'<text x="{X(d["xc"]):.1f}" y="{yF + 34}" text-anchor="middle">ลูกบอลหัวลาก</text>'
            f'<text x="{X(0) + 4:.1f}" y="{yF - 14}">◀ ขอบหน้าพื้น (0)</text>'
            f'<text x="{X(d["L"]):.1f}" y="{yF + 26}" text-anchor="end">ขอบท้าย ({_n(d["L"])}) ▶</text>'
            f'<path class="sk-mid" stroke-width="1" d="M{X(mid):.1f},{yF - 44}V{yF + 22}"/>'
            f'<text x="{X(mid) - 5:.1f}" y="{yF - 36}" text-anchor="end">กึ่งกลางพื้น {_n(mid)}</text>'
            f'{hang(a0, "sk-old")}{wheel(a0, "sk-old")}{hang(a1, "sk-newl")}{wheel(a1, "sk-newl")}'
            f'<text class="sk-oldf" x="{X(a0):.1f}" y="{yF + 80}" text-anchor="middle">เดิม {_n(a0)}</text>'
            f'<text class="sk-newf" x="{X(a1):.1f}" y="{yF + 80}" text-anchor="middle">ใหม่ {_n(a1)}</text>'
            f'{_arrow(X(0), X(a1), 22)}<path class="sk-dim" stroke-width="1" d="M{X(0):.1f},16V{yF}M{X(a1):.1f},16V{yF}"/>'
            f'<text class="sk-dimf" x="{(X(0) + X(a1)) / 2:.1f}" y="16" text-anchor="middle" font-weight="700">'
            f'ศูนย์ชุดเพลาใหม่ห่างขอบหน้าพื้น {_n(a1)} มม.</text>{offs}'
            f'{_arrow(X(a0), X(a1), yF + 104, "sk-newl")}<text class="sk-newf" x="{(X(a0) + X(a1)) / 2:.1f}" y="{yF + 120}" text-anchor="middle">'
            f'ย้าย{"ไปทางท้าย" if back else "มาทางหน้า"} {_n(abs(a1 - a0))} มม. {"▶" if back else "◀"}</text></svg>')


def _sk_section(d) -> str:
    def box(q):
        m = q["dims"]
        w = m["d"] if q["kind"] == "pipe" else m["t"] if q["kind"] == "flat" else m.get("b", m.get("h"))
        hh = m["d"] if q["kind"] == "pipe" else m["h"]
        return {"w": hh, "h": w, "q": q} if q.get("rot") else {"w": w, "h": hh, "q": q}

    def ext(ps):
        b = [box(q) for q in ps]
        return {"b": b, "y0": min(r["q"]["dy"] - r["w"] / 2 for r in b), "y1": max(r["q"]["dy"] + r["w"] / 2 for r in b),
                "z0": min(r["q"]["dz"] - r["h"] / 2 for r in b), "z1": max(r["q"]["dz"] + r["h"] / 2 for r in b)}
    A, B = ext(d["old"]), ext(d["new"])
    sc = 96 / max(A["z1"] - A["z0"], B["z1"] - B["z0"], A["y1"] - A["y0"], B["y1"] - B["y0"], 1)

    def draw(E, cx, is_new):
        out = ""
        for r in E["b"]:
            q = r["q"]
            cls = "sk-new" if is_new and not q.get("kept") else "sk-body"
            t = (q["dims"].get("t") or 3) * sc
            x = cx + (q["dy"] - (E["y0"] + E["y1"]) / 2) * sc - r["w"] * sc / 2
            y = 70 - (q["dz"] - (E["z0"] + E["z1"]) / 2) * sc - r["h"] * sc / 2
            if q["kind"] == "pipe":
                out += f'<circle class="{cls}" cx="{x + r["w"] * sc / 2:.1f}" cy="{y + r["h"] * sc / 2:.1f}" r="{r["w"] * sc / 2:.1f}" stroke-width="1.5"/>'
            else:
                out += f'<rect class="{cls}" x="{x:.1f}" y="{y:.1f}" width="{r["w"] * sc:.1f}" height="{r["h"] * sc:.1f}" stroke-width="1.5"/>'
                if q["kind"] == "box" and r["w"] * sc > 3 * t and r["h"] * sc > 3 * t:
                    out += (f'<rect class="sk-hole" x="{x + t:.1f}" y="{y + t:.1f}" width="{r["w"] * sc - 2 * t:.1f}" '
                            f'height="{r["h"] * sc - 2 * t:.1f}" stroke-width=".8"/>')
        return out

    def depth(E, cx):
        hpx, x = (E["z1"] - E["z0"]) * sc, cx + (E["y1"] - E["y0"]) * sc / 2 + 12
        return (f'<path class="sk-dim" stroke-width="1" d="M{x - 4:.1f},{70 - hpx / 2:.1f}h8M{x - 4:.1f},{70 + hpx / 2:.1f}h8'
                f'M{x:.1f},{70 - hpx / 2:.1f}V{70 + hpx / 2:.1f}"/><text class="sk-dimf" x="{x + 6:.1f}" y="74">ลึก {_n(E["z1"] - E["z0"])}</text>')
    return ('<svg class="sk sk-sec" viewBox="0 0 360 150" role="img" aria-label="หน้าตัดเดิมและหน้าตัดใหม่">'
            '<text x="80" y="12" text-anchor="middle">เดิม</text><text class="sk-newf" x="260" y="12" text-anchor="middle">ใหม่</text>'
            f'{draw(A, 80, False)}{depth(A, 80)}<text x="170" y="76" text-anchor="middle" font-size="18">→</text>{draw(B, 260, True)}{depth(B, 260)}'
            '<text x="180" y="144" text-anchor="middle">มองตามแนวยาวของชิ้น · บน = ด้านพื้น · สีแดง = ชิ้นที่เปลี่ยน/เพิ่ม (มม.)</text></svg>')


def _sk_plan(p, legend=True) -> str:
    sc = 680 / p["L"]
    H = min(150, p["W"] * sc)
    sy = H / p["W"]
    X = lambda x: 20 + x * sc
    new = {round(x) for x in p.get("new") or []}
    cross = [round(x) for x in p.get("cross") or []]
    rails = "".join(f'<path class="sk-ink" stroke-width="3" opacity=".5" d="M{X(p["x0"]):.1f},{60 + (p["W"] + k * p["rails"]) / 2 * sy:.1f}H{X(p["x1"]):.1f}"/>'
                    for k in (-1, 1))
    old = "".join(f'<path class="sk-old" stroke-width="1.2" d="M{X(x):.1f},60V{60 + H:.1f}"/>' for x in p.get("old") or [] if round(x) not in cross)
    lines = "".join(f'<path class="{"sk-newl" if x in new else "sk-ink"}" stroke-width="{2.5 if x in new else 1.3}" d="M{X(x):.1f},60V{60 + H:.1f}"/>'
                    f'<text class="{"sk-newf" if x in new else ""}" transform="translate({X(x) + 4:.1f},54) rotate(-60)">{_n(x)}</text>' for x in cross)
    return (f'<svg class="sk" viewBox="0 0 720 {round(H + 86)}" role="img" aria-label="ผังตำแหน่งคานขวาง มองจากด้านบน">'
            f'<rect class="sk-body" x="20" y="60" width="680" height="{H:.1f}" stroke-width="1.5"/>{rails}{old}{lines}'
            f'<text x="20" y="{H + 76:.1f}">◀ ขอบหน้าพื้น (0)</text><text x="700" y="{H + 76:.1f}" text-anchor="end">ขอบท้าย ({_n(p["L"])}) ▶</text>'
            + (f'<text x="360" y="{H + 76:.1f}" text-anchor="middle">แดง = คานที่เพิ่ม/ตำแหน่งใหม่ · เส้นนอน = คานยาว</text>' if legend else "")
            + "</svg>")


def sketch(d) -> str:
    """รูปประกอบหนึ่งรูปจากตัวเลขที่เก็บไว้ — ข้อมูลไม่ครบ/ผิดรูป = ไม่วาด (ใบยังพิมพ์ได้)"""
    try:
        if not d:
            return ""
        return _sk_axle(d) if d["type"] == "axle" else _sk_section(d) if d["type"] == "section" else _sk_plan(d) if d["type"] == "plan" else ""
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return ""


# ---------------------------------------------------------------- หน้าพิมพ์
def work_table(w: dict) -> str:
    rows = "".join(
        f'<tr><td>{e(str(x.get("part") or ""))}</td><td>{e(str(x.get("action") or ""))}'
        + (f'<br><span class="note">{e(str(x["note"]))}</span>' if x.get("note") else "")
        + f'</td><td><b>{e(str(x.get("sec") or ""))}</b>'
        + (f'<br><code>{e(str(x["code"]))}</code>' if x.get("code") else "")
        + (f'<br><span class="note">หน้าตัดทั้งชุด: <code>{e(str(x["full"]))}</code></span>' if x.get("full") else "")
        + f'</td><td class="r">{int(x.get("qty") or 0)}</td><td class="r">{_n(x.get("len") or 0)}</td><td class="r">{_n(x.get("total_m") or 0, 2)}</td>'
        f'<td class="r">{_n(x.get("kg") or 0, 1)}</td><td>{e(str(x.get("where") or ""))}</td><td class="chk"></td></tr>' for x in w.get("rows") or [])
    moves = "".join(f'<tr><td colspan="8">{e(str(t))}</td><td class="chk"></td></tr>' for t in w.get("moves") or [])
    return ('<table><tr><th>ชิ้นส่วน</th><th>งานที่ทำ</th><th>เหล็กที่ใช้</th><th class="r">จำนวน</th><th class="r">ยาวท่อนละ (มม.)</th>'
            '<th class="r">รวม (ม.)</th><th class="r">กก.</th><th>ตำแหน่ง</th><th>ตรวจแล้ว</th></tr>' + rows + moves + "</table>")


def body_html(data: dict, kind: str | None = None) -> str:
    """เนื้อใบสั่งงาน (ไม่รวมหัวกระดาษ แถบสถานะ และท้ายกระดาษ) — ใช้ทั้งหน้าเดี่ยวและในเอกสารส่งฝ่ายผลิต"""
    w = data.get("work") or {}
    front = "หัวลาก" if kind == "trailer" else "หัวรถ"
    warn = []
    if data.get("edited"):
        warn.append("<b>แบบถูกแก้ต่อหลังใช้คำแนะนำของผู้ช่วย</b> — ตาราง “สิ่งที่ต้องทำ” เป็นคำแนะนำของผู้ช่วย "
                    "ส่วนรายการตัดเหล็กคิดจากแบบที่บันทึกจริงของฉบับนี้ ถ้าสองส่วนไม่ตรงกันให้ยึดรายการตัดเหล็กและแบบของฉบับนี้ แล้วถามผู้สั่งงาน")
    if data.get("focus") == "strength":
        warn.append("ใบนี้มาจากผู้ช่วยความแข็งแรง — ไม่ได้ตรวจข้อกำหนดน้ำหนัก"
                    + ("และแรงกดลูกบอล (คงตำแหน่งชุดเพลา)" if data.get("ball") == "info" else ""))
    if data.get("rounds", 1) > 1:
        warn.append(f"ใบนี้รวมคำแนะนำของผู้ช่วย {int(data['rounds'])} รอบ ก่อนบันทึกฉบับนี้ — ชิ้นเดียวกันอาจมีมากกว่าหนึ่งข้อ ให้ยึดข้อหลังสุดและรายการตัดเหล็ก")
    if data.get("notes"):
        warn.append("ยังเหลือที่เหล็กในสต็อกแก้ไม่ได้: " + e(" · ".join(data["notes"])))
    if data.get("rule_notes"):
        warn.append("ข้อกำหนดน้ำหนัก (แยกจากการแก้ความแข็งแรง): " + e(" · ".join(data["rule_notes"])))
    rows = ""
    for i, c in enumerate(data.get("changes") or [], 1):
        dr = c.get("draw") or {}
        sk = sketch(dr)
        rows += (f'<tr><td>{i}</td><td><b>{e(c.get("part") or "")}</b><br><span class="note">เดิม: {e(c.get("from") or "")}</span></td>'
                 f'<td><b>{e(c.get("what") or (((c.get("how") or "เปลี่ยนเป็น") + " " + (c.get("to") or "")).strip()))}</b>'
                 + ("<ul>" + "".join(f"<li>{e(t)}</li>" for t in c["where"]) + "</ul>" if c.get("where") else "")
                 + (f'<div style="max-width:300px">{sk}</div>' if sk and dr.get("type") == "section" else "")
                 + f'</td><td>{e(c.get("check") or "")}</td><td class="chk"></td></tr>')
        if sk and dr.get("type") in ("axle", "plan"):
            cap = "มองจากด้านข้าง" if dr["type"] == "axle" else "มองจากด้านบน ระยะจากขอบหน้าพื้น"
            rows += f'<tr><td></td><td colspan="4"><span class="note">รูปข้อ {i} — {cap} (หน่วย มม.)</span>{sk}</td></tr>'
    sec1 = ('<h2>1. สิ่งที่ต้องทำ</h2>'
            f'<p class="note">ระยะตามยาววัดจากขอบหน้าของพื้น (ด้าน{front}) ไปทางท้าย หน่วย มม.</p>'
            '<table><tr><th>ข้อ</th><th style="width:15%">ชิ้นส่วน</th><th style="width:46%">สิ่งที่ต้องทำ และตำแหน่ง</th><th>วิธีตรวจหลังทำ</th><th>ตรวจแล้ว</th></tr>' + rows + "</table>")
    tot = (f'รวมราว {_n(w.get("total_kg") or 0)} กก.' + (f' · {int(w["pieces"])} ชิ้น' if w.get("pieces") else "")
           + (f' · รอยเชื่อมตลอดแนวราว {_n(w["weld_m"], 1)} ม. (สองข้างของชิ้นเสริม ไม่รวมรอยเชื่อมปลายชิ้น)' if w.get("weld_m") else ""))
    sec2 = (f'<h2>2. รายการตัดเหล็ก ({tot})</h2>'
            '<p class="note">รายการนี้โปรแกรมคิดจากแบบก่อนแก้ เทียบกับ<b>แบบที่บันทึกของฉบับนี้</b> · ความยาวเป็นความยาวในโมเดล '
            'ยังไม่หักหรือเผื่อรอยต่อ — วัดจากงานจริงก่อนตัด · ระยะ “จากหน้า” วัดจากขอบหน้าของพื้น</p>' + work_table(w))
    p = w.get("plan") or {}
    plan = sketch({"type": "plan", **p}) if p else ""
    sec3 = ""
    if plan:
        n_new = len(p.get("new") or [])
        sec3 = ('<h2>3. ผังตำแหน่งคานขวางของแบบที่บันทึก (มองจากด้านบน ระยะจากหน้า มม.)</h2>' + plan
                + f'<p class="note">เส้นตั้ง = คานขวาง {len(p.get("cross") or [])} เส้น'
                + (f' · <b style="color:#b3261e">เส้นแดง = คานที่ต้องเพิ่ม/ตำแหน่งใหม่ {n_new} เส้น</b>' if n_new else "") + " · เส้นนอนหนา = คานยาว</p>")
    sec4 = (f'<h2>{4 if plan else 3}. ข้อกำหนดงานเชื่อม</h2><p>ชิ้นเสริมต้องเชื่อมตลอดแนวทั้งสองข้างให้เป็นเนื้อเดียวกับชิ้นเดิม · ขัดสีและสนิมออกก่อนเชื่อม · '
            'ใช้เหล็กตามขนาดและความหนาในรายการ ถ้าไม่มีในสต็อกให้แจ้งผู้สั่งงาน ห้ามใช้ขนาดอื่นแทนเอง · <b>โปรแกรมไม่ได้ตรวจกำลังของรอยเชื่อม</b></p>'
            '<p class="note">ภาพตำแหน่งบนโมเดล 3 มิติของแต่ละข้อไม่ได้เก็บกับฉบับ — ใบนี้ให้ยึดตัวเลขในตารางและรูปประกอบ</p>')
    src = (f'ที่มา: คำแนะนำของผู้ช่วยแก้แบบ ({MODES.get(data.get("mode"), "")})'
           + (f' จากแบบเดิม {e(data["from_report"])}' if data.get("from_report") else " จากแบบที่ยังไม่ได้บันทึก"))
    return (f'<p class="note">{src}</p>' + "".join(f'<p class="warn2">{t}</p>' for t in warn) + sec1 + sec2 + sec3 + sec4
            + '<div class="sign"><div>ผู้สั่งงาน</div><div>ช่างผู้ทำ</div><div>ผู้ตรวจงาน</div></div>')


CSS = '''body{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:12.5px;color:#16202a;max-width:190mm;margin:12mm auto;line-height:1.5}
h1{font-size:18px;margin:0} h2{font-size:14px;margin:16px 0 6px;border-bottom:1.5px solid #1e3a55;padding-bottom:2px}
p{margin:4px 0} ul{margin:3px 0 0;padding-left:16px} .note{color:#55606c;font-size:11.5px} .k{font-size:11px;color:#55606c;letter-spacing:.04em}
code{font-size:11px;color:#55606c}
table{border-collapse:collapse;width:100%;margin:5px 0;font-size:11.5px} th,td{border:1px solid #c3cad3;padding:3px 6px;text-align:left;vertical-align:top}
th{background:#eef1f5;font-weight:600} .r{text-align:right;white-space:nowrap} .chk{width:54px}
.head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px;gap:12px}
.band{font-size:14px;padding:8px 12px;margin:10px 0;border-left:6px solid} .band.stop{background:#f9e1df;border-color:#9c1f18;color:#7c1812}
.band.ok{background:#dff0e6;border-color:#1d5c3c;color:#174a31} .band.wait{background:#fbefd9;border-color:#8a5505;color:#6d4304}
.warn2{background:#fbefd9;border-left:5px solid #8a5505;padding:6px 10px}
.sign{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:26px} .sign div{border-top:1px solid #16202a;padding-top:4px;text-align:center;margin-top:34px}
.foot{margin-top:18px;border:1px solid #c3cad3;padding:6px 10px;font-size:11px;color:#3b4652}
tr{break-inside:avoid} @media print{body{margin:0 auto} .noprint{display:none}}
''' + SK_CSS


def title(data: dict) -> str:
    return f'ใบสั่งงานช่าง — {MODES.get(data.get("mode"), MODES["redesign"])}'


def _html(summary: dict, meta: dict, data: dict, band: str = "") -> str:
    """หน้าเดี่ยวของใบสั่งงานช่างของฉบับ — meta: report_no, date, so_no, customer, by, rev, latest, id · band = แถบสถานะ (HTML จาก pack)"""
    sp = summary.get("spec") or {}
    kind = summary.get("kind") or sp.get("kind")
    head = (f'<div class="head"><div><div class="k">RRS CAE · ใบสั่งงานช่าง</div><h1>{e(title(data))}</h1>'
            f'<div>{e(summary.get("name") or "")}</div></div>'
            f'<div style="text-align:right">เลขรายงาน <b>{e(meta.get("report_no") or "—")}</b><br>บันทึกฉบับเมื่อ {e(meta.get("date") or "—")}'
            + "".join(f"<br>{k} <b>{e(str(meta[m]))}</b>" for m, k in (("customer", "ลูกค้า"), ("so_no", "เลขที่งาน / SO"), ("by", "ผู้คำนวณ")) if meta.get(m))
            + "</div></div>")
    back = (f' &nbsp; <a href="/api/fea/pack?id={int(meta["id"])}&rev={int(meta.get("rev") or 0)}">◀ เอกสารส่งฝ่ายผลิตของฉบับนี้</a>'
            if meta.get("id") else "")
    return (f'<!DOCTYPE html><html lang="th"><head><meta charset="utf-8"><title>{e(meta.get("report_no") or "")} — ใบสั่งงานช่าง — '
            f'{e(summary.get("name") or "")}</title><style>{CSS}</style></head><body>'
            f'<p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button>{back}</p>'
            f'{head}{band}{body_html(data, kind)}<div class="foot">{e(NOT_CHECKED)}</div></body></html>')


def html(summary: dict, meta: dict, data: dict, band: str = "") -> str:
    """หน้าเอกสารพร้อมพิมพ์ — เนื้อหาจาก _html() แล้วเติมส่วนพิมพ์ร่วมของทุกใบ (sheet.finish)"""
    from . import sheet
    ident = " · ".join(str(x) for x in ((meta or {}).get("report_no"), summary.get("name")) if x)
    return sheet.finish(_html(summary, meta, data, band), ident, summary.get("program_version"))
