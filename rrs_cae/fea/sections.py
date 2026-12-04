"""หน้าตัดเหล็กรูปพรรณและเหล็กพับที่ใช้ทำกระบะ — พื้นที่ โมเมนต์ความเฉื่อย ค่าบิด

แกนของหน้าตัด: y แนวนอน (ความกว้าง b) · z แนวตั้ง (ความลึก h)
Iy = ความเฉื่อยรอบแกน y ใช้กับการดัดในแนวตั้ง (รับน้ำหนักบรรทุก) · Iz = ดัดด้านข้าง
คิดจากผนังบางมุมฉาก ไม่คิดรัศมีพับ พื้นที่จึงต่างจากตารางผู้ผลิตได้ราว 2–4 %
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field


@dataclass
class Section:
    name: str
    kind: str
    h: float            # ความลึกแนวตั้ง มม.
    b: float            # ความกว้างแนวนอน มม.
    t: float            # ความหนาผนัง มม.
    A: float            # มม.²
    Iy: float           # มม.⁴ ดัดแนวตั้ง
    Iz: float           # มม.⁴ ดัดด้านข้าง
    J: float            # มม.⁴ ค่าคงที่การบิด
    Wt: float           # มม.³ โมดูลัสการบิด (ความเค้นเฉือนจากการบิด = T / Wt)
    Asy: float          # พื้นที่รับแรงเฉือนแนวนอน
    Asz: float          # พื้นที่รับแรงเฉือนแนวตั้ง
    z_top: float        # ระยะจากศูนย์ถ่วงถึงผิวบน
    z_bot: float        # ระยะจากศูนย์ถ่วงถึงผิวล่าง
    y_max: float        # ระยะจากศูนย์ถ่วงถึงผิวข้างที่ไกลสุด
    dims: dict = field(default_factory=dict)
    parts: list = field(default_factory=list)   # สี่เหลี่ยมที่ประกอบเป็นหน้าตัด (กว้าง y, สูง z, y, z) วัดจากศูนย์ถ่วง

    @property
    def Zy(self) -> float:
        return self.Iy / max(self.z_top, self.z_bot)

    @property
    def Zz(self) -> float:
        return self.Iz / self.y_max

    def mass_per_m(self, density: float = 7850.0) -> float:
        """กก. ต่อเมตร"""
        return self.A * density / 1e6

    def to_dict(self) -> dict:
        return {"name": self.name, "kind": self.kind, "h": self.h, "b": self.b, "t": self.t,
                "A": self.A, "Iy": self.Iy, "Iz": self.Iz, "J": self.J,
                "Zy": self.Zy, "Zz": self.Zz, "kg_m": self.mass_per_m()}


def _compose(name, kind, h, b, t, rects, J, Wt, dims) -> Section:
    """rects = [(กว้าง y, สูง z, ศูนย์ y, ศูนย์ z)] วัดจากมุมล่างซ้ายของกรอบหน้าตัด"""
    A = sum(w * d for w, d, _, _ in rects)
    yc = sum(w * d * cy for w, d, cy, _ in rects) / A
    zc = sum(w * d * cz for w, d, _, cz in rects) / A
    Iy = sum(w * d ** 3 / 12 + w * d * (cz - zc) ** 2 for w, d, _, cz in rects)
    Iz = sum(d * w ** 3 / 12 + w * d * (cy - yc) ** 2 for w, d, cy, _ in rects)
    Asz = sum(w * d for w, d, _, _ in rects if d >= w) or A * 5 / 6
    Asy = sum(w * d for w, d, _, _ in rects if w > d) or A * 5 / 6
    top = max(cz + d / 2 for _, d, _, cz in rects)
    bot = min(cz - d / 2 for _, d, _, cz in rects)
    left = min(cy - w / 2 for w, _, cy, _ in rects)
    right = max(cy + w / 2 for w, _, cy, _ in rects)
    return Section(name, kind, h, b, t, A, Iy, Iz, J, Wt, Asy, Asz,
                   top - zc, zc - bot, max(yc - left, right - yc), dims,
                   [(w, d, cy - yc, cz - zc) for w, d, cy, cz in rects])


def box(h: float, b: float, t: float, name: str | None = None) -> Section:
    """เหล็กกล่อง h × b × t"""
    rects = [(b, t, b / 2, t / 2), (b, t, b / 2, h - t / 2),
             (t, h - 2 * t, t / 2, h / 2), (t, h - 2 * t, b - t / 2, h / 2)]
    hm, bm = h - t, b - t
    J = 2 * t * hm ** 2 * bm ** 2 / (hm + bm)          # Bredt
    return _compose(name or f"กล่อง {h:g}×{b:g}×{t:g}", "box", h, b, t, rects,
                    J, 2 * hm * bm * t, {"h": h, "b": b, "t": t})


def channel(h: float, b: float, t: float, lip: float = 0.0, name: str | None = None) -> Section:
    """เหล็กราง / C พับ h × b × t (lip = ความยาวขอบพับ 0 = ไม่มี) เอวตั้ง"""
    rects = [(t, h, t / 2, h / 2),
             (b - t, t, t + (b - t) / 2, t / 2), (b - t, t, t + (b - t) / 2, h - t / 2)]
    length = h + 2 * (b - t)
    if lip > t:
        rects += [(t, lip - t, b - t / 2, t + (lip - t) / 2),
                  (t, lip - t, b - t / 2, h - t - (lip - t) / 2)]
        length += 2 * (lip - t)
    J = length * t ** 3 / 3
    nm = name or (f"C {h:g}×{b:g}×{lip:g}×{t:g}" if lip > t else f"ราง {h:g}×{b:g}×{t:g}")
    return _compose(nm, "channel", h, b, t, rects, J, J / t, {"h": h, "b": b, "t": t, "lip": lip})


def cee(h: float, b: float, lip: float, t: float, name: str | None = None) -> Section:
    """C พับมีขอบ เรียงค่าแบบที่เรียกกันในโรงงาน h × b × ขอบ × t"""
    return channel(h, b, t, lip, name)


def hat(h: float, b: float, t: float, flange: float = 0.0, name: str | None = None) -> Section:
    """กระดูกพับตัวยู h × b × t ปากหงายขึ้นเชื่อมใต้พื้น (flange = ปีกยื่นออกข้างละ)"""
    rects = [(b, t, flange + b / 2, t / 2),
             (t, h - t, flange + t / 2, t + (h - t) / 2),
             (t, h - t, flange + b - t / 2, t + (h - t) / 2)]
    length = b + 2 * (h - t)
    if flange > 0:
        rects += [(flange, t, flange / 2, h - t / 2), (flange, t, flange + b + flange / 2, h - t / 2)]
        length += 2 * flange
    J = length * t ** 3 / 3
    nm = name or (f"ตัวยูมีปีก {h:g}×{b:g}×{t:g} ปีก {flange:g}" if flange > 0 else f"ตัวยู {h:g}×{b:g}×{t:g}")
    return _compose(nm, "hat", h, b + 2 * flange, t, rects, J, J / t,
                    {"h": h, "b": b, "t": t, "flange": flange})


def flat(h: float, t: float, name: str | None = None) -> Section:
    """เหล็กแบน / แผ่นตั้ง สูง h หนา t"""
    a, c = max(h, t), min(h, t)
    beta = 1 / 3 - 0.21 * (c / a) * (1 - c ** 4 / (12 * a ** 4))
    J = beta * a * c ** 3
    s = _compose(name or f"แบน {h:g}×{t:g}", "flat", h, t, t, [(t, h, t / 2, h / 2)],
                 J, J / c, {"h": h, "t": t})
    s.Asy = s.Asz = s.A * 5 / 6
    return s


def angle(h: float, b: float, t: float, name: str | None = None) -> Section:
    """เหล็กฉาก h × b × t (แกนหลักเอียงไม่ได้คิด ใช้กับชิ้นรอง)"""
    rects = [(t, h, t / 2, h / 2), (b - t, t, t + (b - t) / 2, t / 2)]
    J = (h + b - t) * t ** 3 / 3
    return _compose(name or f"ฉาก {h:g}×{b:g}×{t:g}", "angle", h, b, t, rects, J, J / t,
                    {"h": h, "b": b, "t": t})


def ibeam(h: float, b: float, tw: float, tf: float, name: str | None = None) -> Section:
    """เหล็กไอ / เอช h × b × tw × tf"""
    rects = [(b, tf, b / 2, tf / 2), (b, tf, b / 2, h - tf / 2), (tw, h - 2 * tf, b / 2, h / 2)]
    J = (2 * b * tf ** 3 + (h - 2 * tf) * tw ** 3) / 3
    return _compose(name or f"ไอ {h:g}×{b:g}×{tw:g}×{tf:g}", "ibeam", h, b, tw, rects, J,
                    J / max(tw, tf), {"h": h, "b": b, "tw": tw, "tf": tf})


def pipe(d: float, t: float, name: str | None = None) -> Section:
    """ท่อกลม เส้นผ่านศูนย์กลางนอก d หนา t"""
    ri = d / 2 - t
    A = math.pi * ((d / 2) ** 2 - ri ** 2)
    I = math.pi * ((d / 2) ** 4 - ri ** 4) / 4
    # ชิ้นส่วนสี่เหลี่ยมเทียบเท่า (กล่องจัตุรัสพื้นที่เท่ากัน) ใช้ตอนส่งออกไปโปรแกรมที่ไม่มีหน้าตัดท่อ
    a = d * 0.886
    te = A / (4 * (a - t))
    eq = [(a, te, 0.0, (a - te) / 2), (a, te, 0.0, -(a - te) / 2),
          (te, a - 2 * te, (a - te) / 2, 0.0), (te, a - 2 * te, -(a - te) / 2, 0.0)]
    return Section(name or f"ท่อ {d:g}×{t:g}", "pipe", d, d, t, A, I, I, 2 * I, 4 * I / d,
                   A / 2, A / 2, d / 2, d / 2, d / 2, {"d": d, "t": t}, eq)


def draw_rects(s: Section) -> list:
    """สี่เหลี่ยมสำหรับวาดหน้าตัดเป็นรูปทรง 3 มิติ: [กว้าง y, สูง z, ศูนย์ y, ศูนย์ z, หนาผนัง (0 = ตัน), กลม 0/1]

    เหล็กกล่องและท่อวาดเป็นก้อนเดียวมีรูกลวง ส่วนเหล็กพับวาดทีละแผ่น (เอว ปีก ขอบ) ตามจริง
    """
    if s.dims.get("draw"):
        return [list(r) for r in s.dims["draw"]]
    if s.kind == "box":
        return [[s.b, s.h, 0.0, 0.0, s.t, 0]]
    if s.kind == "pipe":
        return [[s.b, s.h, 0.0, 0.0, s.t, 1]]
    if s.kind == "link":
        return []
    return [[w, d, cy, cz, 0.0, 0] for w, d, cy, cz in s.parts]


def rotated(s: Section) -> Section:
    """วางหน้าตัดนอน (หมุน 90°) — สลับแกนตั้งกับแกนนอน"""
    return Section(s.name + " (นอน)", s.kind, s.b, s.h, s.t, s.A, s.Iz, s.Iy, s.J, s.Wt,
                   s.Asz, s.Asy, s.y_max, s.y_max, max(s.z_top, s.z_bot), dict(s.dims, rot=1),
                   [(d, w, cz, cy) for w, d, cy, cz in s.parts])


def compound(items: list, name: str | None = None) -> Section:
    """หน้าตัดประกอบจากหลายชิ้นที่เชื่อมติดกันตลอดแนว — items = [(Section, dy, dz)] วัดจากศูนย์ถ่วงชิ้นแรก"""
    A = sum(s.A for s, _, _ in items)
    yc = sum(s.A * dy for s, dy, _ in items) / A
    zc = sum(s.A * dz for s, _, dz in items) / A
    Iy = sum(s.Iy + s.A * (dz - zc) ** 2 for s, _, dz in items)
    Iz = sum(s.Iz + s.A * (dy - yc) ** 2 for s, dy, _ in items)
    J = sum(s.J for s, _, _ in items)
    top = max(dz + s.z_top for s, _, dz in items)
    bot = min(dz - s.z_bot for s, _, dz in items)
    left = min(dy - s.y_max for s, dy, _ in items)
    right = max(dy + s.y_max for s, dy, _ in items)
    parts = [(w, d, cy + dy - yc, cz + dz - zc) for s, dy, dz in items for w, d, cy, cz in s.parts]
    shapes = [[w, d, cy + dy - yc, cz + dz - zc, hol, rnd]
              for s, dy, dz in items for w, d, cy, cz, hol, rnd in draw_rects(s)]
    return Section(name or " + ".join(s.name for s, _, _ in items), "compound", top - bot, right - left,
                   items[0][0].t, A, Iy, Iz, J, J / max(s.J / s.Wt for s, _, _ in items),
                   sum(s.Asy for s, _, _ in items), sum(s.Asz for s, _, _ in items),
                   top - zc, zc - bot, max(yc - left, right - yc), {"items": len(items), "yc": yc, "zc": zc, "draw": shapes},
                   parts)


def _split(text: str) -> list[tuple[str, float, float]]:
    """แยกข้อความหน้าตัดประกอบเป็น [(ชิ้น, dy, dz)]"""
    out = []
    for piece in str(text).strip().lower().replace("×", "x").split("+"):
        m2 = re.match(r"^(.*?)((?:\s*[\^>]\s*-?[0-9.]+)*)\s*$", piece.strip())
        dz = re.search(r"\^\s*(-?[0-9.]+)", m2.group(2))
        dy = re.search(r">\s*(-?[0-9.]+)", m2.group(2))
        out.append((m2.group(1).strip(), float(dy.group(1)) if dy else 0.0, float(dz.group(1)) if dz else 0.0))
    return out


def _join(items) -> str:
    out = [items[0][0]]
    for txt, dy, dz in items[1:]:
        out.append(txt + (f" ^{dz:g}" if abs(dz) > 1e-6 else "") + (f" >{dy:g}" if abs(dy) > 1e-6 else ""))
    return " + ".join(out)


def add_piece(base: str, add: str, where: str = "under") -> str:
    """ประกบชิ้นใหม่เข้ากับหน้าตัดเดิม: under = เชื่อมใต้ท้อง · beside = เชื่อมด้านข้าง"""
    cur, new = parse(base), parse(add)
    zc, yc = float(cur.dims.get("zc", 0.0)), float(cur.dims.get("yc", 0.0))
    items = _split(base)
    if where == "under":
        items.append((add, 0.0, round(zc - cur.z_bot - new.z_top, 2)))
    else:
        items.append((add, round(yc + cur.y_max + new.y_max, 2), 0.0))
    return _join(items)


def replace_first(base: str, new_first: str) -> str:
    """เปลี่ยนชิ้นหลักของหน้าตัดประกอบ โดยชิ้นที่ประกบอยู่ยังชิดผิวเดิม (ผิวบน/ผิวข้าง)"""
    items = _split(base)
    if len(items) == 1:
        return new_first
    old, new = parse(items[0][0]), parse(new_first)
    dh, db = (new.h - old.h) / 2, (new.b - old.b) / 2
    out = [(new_first, 0.0, 0.0)]
    for txt, dy, dz in items[1:]:
        out.append((txt, round(dy + (db if dy > 0 else -db if dy < 0 else 0.0), 2),
                    round(dz + (dh if dz > 0 else -dh if dz < 0 else 0.0), 2)))
    return _join(out)


_KINDS = {
    "box": (box, "h b t"), "channel": (channel, "h b t"), "c": (cee, "h b lip t"),
    "hat": (hat, "h b t"), "flat": (flat, "h t"), "angle": (angle, "h b t"),
    "pipe": (pipe, "d t"), "ibeam": (ibeam, "h b tw tf"),
}

KIND_LABEL = {
    "box": "เหล็กกล่อง", "channel": "เหล็กราง (C ไม่มีขอบ)", "c": "C พับมีขอบ",
    "hat": "กระดูกพับตัวยู", "flat": "เหล็กแบน", "angle": "เหล็กฉาก",
    "pipe": "ท่อกลม", "ibeam": "เหล็กไอ/เอช",
}


_TH = {"box": "เหล็กกล่อง", "channel": "เหล็กราง", "c": "C พับมีขอบ", "hat": "กระดูกพับตัวยู",
       "flat": "เหล็กแบน", "angle": "เหล็กฉาก", "pipe": "ท่อกลม", "ibeam": "เหล็กไอ/เอช"}


def _piece(text: str) -> dict:
    """ชิ้นเดียว → ชนิด ค่าแยกช่อง และคำเรียกภาษาไทย (ใช้กับฟอร์มเลือกหน้าตัด)"""
    txt = " ".join(str(text).strip().lower().replace("×", "x").replace("*", "x").split())
    rot = txt.endswith("@90")
    sec = parse(txt)
    kind = re.match(r"[a-z]+", txt).group(0)
    d = {k: v for k, v in sec.dims.items() if k != "rot"}
    if kind == "c" and not d.get("lip"):
        kind = "channel"
    elif kind in ("channel", "c"):
        kind = "c" if d.get("lip", 0) > d["t"] else "channel"
    g = lambda v: f"{v:g}"
    if kind == "c":
        size = f"{g(d['h'])}×{g(d['b'])} ขอบ {g(d['lip'])} หนา {g(d['t'])} มม."
    elif kind == "flat":
        size = f"{g(d['h'])} หนา {g(d['t'])} มม."
    elif kind == "pipe":
        size = f"Ø{g(d['d'])} หนา {g(d['t'])} มม."
    elif kind == "ibeam":
        size = f"{g(d['h'])}×{g(d['b'])} เอว {g(d['tw'])} ปีก {g(d['tf'])} มม."
    else:
        size = f"{g(d['h'])}×{g(d['b'])} หนา {g(d['t'])} มม." + (f" ปีก {g(d['flange'])}" if d.get("flange") else "")
    if kind != "c":
        d.pop("lip", None)
    if not d.get("flange"):
        d.pop("flange", None)
    return {"kind": kind, "dims": d, "rot": rot, "label": f"{_TH[kind]} {size}" + (" วางนอน" if rot else "")}


def describe(spec) -> dict:
    """คำเรียกภาษาไทยของหน้าตัด และรายการชิ้นที่ประกอบกัน — 'box 100x50x3' → 'เหล็กกล่อง 100×50 หนา 3 มม.'"""
    txt = str(spec).strip()
    pieces = [dict(_piece(t), dy=dy, dz=dz) for t, dy, dz in (_split(txt) if "+" in txt else [(txt, 0.0, 0.0)])]
    label = pieces[0]["label"] if len(pieces) == 1 else \
        f"หน้าตัดประกอบ {len(pieces)} ชิ้นเชื่อมติดกัน: " + " + ".join(q["label"] for q in pieces)
    return {"label": label, "pieces": pieces}


def _sane(kind: str, d: dict, spec) -> None:
    """ผนังที่หนาจนเป็นไปไม่ได้ (พิมพ์ 30 แทน 3.0) ทำให้หน้าตัดแข็งเกินจริง ซึ่งเป็นทางไม่ปลอดภัย — ต้องปฏิเสธ"""
    g = lambda v: f"{v:g}"
    t = d.get("t")
    why = None
    if kind == "box" and 2 * t >= min(d["h"], d["b"]):
        why = f"ผนังหนา {g(t)} มม. สองข้างรวมกันเท่ากับหรือเกินขนาด {g(min(d['h'], d['b']))} มม. (ถ้าเป็นแท่งตันให้ใช้ flat)"
    elif kind == "pipe" and 2 * t >= d["d"]:
        why = f"ผนังหนา {g(t)} มม. สองข้างรวมกันเท่ากับหรือเกินเส้นผ่านศูนย์กลาง {g(d['d'])} มม."
    elif kind in ("channel", "c") and (t >= d["b"] or 2 * t >= d["h"]):
        why = f"ผนังหนา {g(t)} มม. เกินขนาดปีกหรือความสูงของราง"
    elif kind == "c" and not (t < d["lip"] < d["h"] / 2):
        raise ValueError(f"หน้าตัด '{spec}' เป็นไปไม่ได้: ขอบพับ {g(d['lip'])} มม. ต้องยาวกว่าความหนา {g(t)} มม. "
                         "และไม่เกินครึ่งความสูง — ไม่มีขอบพับให้ใช้ channel h×b×t")
    elif kind == "hat" and (2 * t >= d["b"] or t >= d["h"]):
        why = f"ผนังหนา {g(t)} มม. สองข้างรวมกันเท่ากับหรือเกินความกว้าง {g(d['b'])} มม."
    elif kind == "angle" and t >= min(d["h"], d["b"]):
        why = f"ผนังหนา {g(t)} มม. เท่ากับหรือเกินขาฉาก {g(min(d['h'], d['b']))} มม."
    elif kind == "ibeam" and (2 * d["tf"] >= d["h"] or d["tw"] >= d["b"]):
        why = "ปีกหรือเอวหนาเกินขนาดหน้าตัด"
    if why:
        raise ValueError(f"หน้าตัด '{spec}' เป็นไปไม่ได้: {why} — ตรวจว่ากรอกความหนาถูก เช่น 3 ไม่ใช่ 30")


def parse(spec) -> Section:
    """สร้างหน้าตัดจากข้อความ เช่น 'box 100x50x2.3' · 'c 180x70x20x3' · 'hat 60x80x3' · 'flat 50x6'

    เติม '@90' ต่อท้ายเพื่อวางนอน หรือส่ง dict {"kind": "box", "h": 100, "b": 50, "t": 2.3}
    """
    if isinstance(spec, Section):
        return spec
    if isinstance(spec, dict):
        kind = str(spec.get("kind", "box")).lower()
        fn, keys = _KINDS[kind]
        vals = [float(spec[k]) for k in keys.split()]
        if min(vals) <= 0:
            raise ValueError(f"หน้าตัด '{spec}' มีค่าที่ไม่มากกว่าศูนย์")
        _sane(kind, dict(zip(keys.split(), vals)), spec)
        s = fn(*vals)
        return rotated(s) if spec.get("rot") else s
    txt = str(spec).strip().lower().replace("×", "x").replace("*", "x")
    if "+" in txt:          # หน้าตัดประกอบ: "box 100x50x3 + box 75x38x3 ^62.5 >44" (^ = สูงขึ้น, > = เยื้องข้าง มม.)
        pieces = _split(txt)
        if abs(pieces[0][1]) > 1e-9 or abs(pieces[0][2]) > 1e-9:
            raise ValueError("ชิ้นแรกของหน้าตัดประกอบเป็นจุดอ้างอิง ใส่ระยะเยื้องได้เฉพาะชิ้นถัดไป")
        return compound([(parse(t), dy, dz) for t, dy, dz in pieces])
    rot = txt.endswith("@90")
    if rot:
        txt = txt[:-3].strip()
    m = re.match(r"^([a-z]+)\s*([0-9.x\s]+)$", txt)
    if not m or m.group(1) not in _KINDS:
        raise ValueError(f"ไม่รู้จักหน้าตัด '{spec}' — ตัวอย่าง: box 100x50x2.3, c 180x70x20x3, "
                         f"channel 100x50x5, hat 60x80x3, flat 50x6")
    kind = m.group(1)
    nums = [float(v) for v in m.group(2).replace(" ", "").split("x") if v]
    fn, keys = _KINDS[kind]
    if kind == "c" and len(nums) == 3:
        kind, (fn, keys) = "channel", _KINDS["channel"]
    if kind == "hat" and len(nums) == 4:          # ตัวยูมีปีก: hat h×b×t×ปีก
        keys = keys + " flange"
    if len(nums) != len(keys.split()):
        raise ValueError(f"หน้าตัด '{spec}' ต้องมี {len(keys.split())} ค่า ({keys.replace(' ', ' × ')})")
    if min(nums) <= 0:
        raise ValueError(f"หน้าตัด '{spec}' มีค่าที่ไม่มากกว่าศูนย์")
    _sane(kind, dict(zip(keys.split(), nums)), spec)
    s = fn(*nums)
    return rotated(s) if rot else s
