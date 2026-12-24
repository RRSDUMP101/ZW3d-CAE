"""หน้าตัดเหล็กรูปพรรณและเหล็กพับที่ใช้ทำกระบะ — พื้นที่ โมเมนต์ความเฉื่อย ค่าบิด

แกนของหน้าตัด: y แนวนอน (ความกว้าง b) · z แนวตั้ง (ความลึก h)
Iy = ความเฉื่อยรอบแกน y ใช้กับการดัดในแนวตั้ง (รับน้ำหนักบรรทุก) · Iz = ดัดด้านข้าง
· Iyz = ผลคูณความเฉื่อย (ไม่เป็นศูนย์เมื่อหน้าตัดไม่สมมาตร เช่น เหล็กฉาก หน้าตัดประกอบที่ชิ้นเยื้องข้าง)
คิดรัศมีมุม: เหล็กกล่องมุมนอก 2t มุมใน t (ตรงกับตาราง JIS G3466 เช่น 50×50×2.3 = 4.252 ซม.² 15.86 ซม.⁴)
เขียน 'box 100x50x3 r6' เพื่อกำหนดรัศมีมุมนอกเอง (r0 = มุมฉาก เช่น กล่องเชื่อมจากแผ่น) · เหล็กพับรัศมีในเท่าความหนา
ชิ้นสี่เหลี่ยม (parts) แบ่งตามรูปจริง: ผนังตรง + มุมโค้ง (ก้อนเล็กที่ศูนย์ถ่วงของส่วนโค้ง พื้นที่เท่ากัน)
ค่า A, Iy, Iz, Iyz รวมจากชิ้นเหล่านี้ จึงตรงกับที่ส่งออกไป CalculiX
ศูนย์เฉือน (รุ่น 2.75): จุดที่แรงตามขวางผ่านแล้วหน้าตัดไม่บิด — กล่อง ท่อ ไอ แบน อยู่ที่ศูนย์ถ่วง ·
ราง/C อยู่นอกเอว · ฉากอยู่ที่มุมพับ คิดจากเส้นกึ่งกลางผนังแบบผนังบาง (shear_centre) ·
ตัวยูและหน้าตัดประกอบถือว่าอยู่ที่ศูนย์ถ่วง (ตัวยูเชื่อมปิดกับแผ่นกลายเป็นหน้าตัดปิด — ข้อจำกัดที่บอกไว้ในเอกสาร)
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
    Iyz: float = 0.0    # มม.⁴ ผลคูณความเฉื่อย ∫y·z dA
    draw: list = field(default_factory=list)    # รูปสำหรับวาด (ว่าง = วาดจาก parts) [กว้าง, สูง, y, z, หนาผนัง, กลม]
    ys: float = 0.0     # มม. ศูนย์เฉือนวัดจากศูนย์ถ่วง แนวนอน (2.75)
    zs: float = 0.0     # มม. ศูนย์เฉือนวัดจากศูนย์ถ่วง แนวตั้ง
    ya: float = 0.0     # มม. แนวเอว/ขาตั้ง (แนวที่เชื่อมกับแผ่นด้านบน) วัดจากศูนย์ถ่วง แนวนอน · 0 = ถือว่าเชื่อมตรงแนวศูนย์ถ่วง (2.75)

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
                "A": self.A, "Iy": self.Iy, "Iz": self.Iz, "Iyz": self.Iyz, "J": self.J,
                "Zy": self.Zy, "Zz": self.Zz, "kg_m": self.mass_per_m(),
                "ys": self.ys, "zs": self.zs, "ya": self.ya}


def _compose(name, kind, h, b, t, rects, J, Wt, dims, shear_rects=None, draw=None, sc=None, att=None) -> Section:
    """rects = [(กว้าง y, สูง z, ศูนย์ y, ศูนย์ z)] วัดจากมุมล่างซ้ายของกรอบหน้าตัด

    shear_rects = ชิ้นที่ใช้คิดพื้นที่รับแรงเฉือน (ค่าเดิมแบบมุมฉาก: เอวเต็มระหว่างปีก) ถ้าไม่ให้ใช้ rects
    draw = สี่เหลี่ยมสำหรับวาด (กรอบเดียวกับ rects) ถ้าไม่ให้วาดจาก rects
    att = แนวเอว/ขาตั้งที่เชื่อมกับแผ่นด้านบน (ค่า y ในกรอบเดียวกับ rects) · ไม่ให้ = เชื่อมตรงแนวศูนย์ถ่วง
    sc = ศูนย์เฉือน (y, z) ในกรอบเดียวกับ rects · ไม่ให้ = อยู่ที่ศูนย์ถ่วง (หน้าตัดสมมาตรสองแกน)
    """
    A = sum(w * d for w, d, _, _ in rects)
    yc = sum(w * d * cy for w, d, cy, _ in rects) / A
    zc = sum(w * d * cz for w, d, _, cz in rects) / A
    Iy = sum(w * d ** 3 / 12 + w * d * (cz - zc) ** 2 for w, d, _, cz in rects)
    Iz = sum(d * w ** 3 / 12 + w * d * (cy - yc) ** 2 for w, d, cy, _ in rects)
    Iyz = sum(w * d * (cy - yc) * (cz - zc) for w, d, cy, cz in rects)
    sr = shear_rects or rects
    As = sum(w * d for w, d, _, _ in sr)
    Asz = sum(w * d for w, d, _, _ in sr if d >= w) or As * 5 / 6
    Asy = sum(w * d for w, d, _, _ in sr if w > d) or As * 5 / 6
    top = max(cz + d / 2 for _, d, _, cz in rects)
    bot = min(cz - d / 2 for _, d, _, cz in rects)
    left = min(cy - w / 2 for w, _, cy, _ in rects)
    right = max(cy + w / 2 for w, _, cy, _ in rects)
    if abs(Iyz) < 1e-9 * max(Iy, Iz):
        Iyz = 0.0
    return Section(name, kind, h, b, t, A, Iy, Iz, J, Wt, Asy, Asz,
                   top - zc, zc - bot, max(yc - left, right - yc), dims,
                   [(w, d, cy - yc, cz - zc) for w, d, cy, cz in rects], Iyz,
                   [[w, d, cy - yc, cz - zc, 0.0, 0] for w, d, cy, cz in draw] if draw else [],
                   *((_tidy(sc[0] - yc), _tidy(sc[1] - zc)) if sc else (0.0, 0.0)),
                   _tidy(att - yc) if att is not None else 0.0)


def _tidy(v: float) -> float:
    """ค่าที่ควรเป็นศูนย์จากความสมมาตร (เหลือเศษจากการปัดเลข) ให้เป็นศูนย์จริง"""
    return 0.0 if abs(v) < 1e-9 else float(v)


def shear_centre(pts, t: float) -> tuple[float, float]:
    """ศูนย์เฉือนของหน้าตัดเปิดผนังบาง หนา t สม่ำเสมอ ที่เส้นกึ่งกลางผนังเป็นเส้นหักต่อเนื่อง pts — คืน (y, z) กรอบเดียวกับ pts

    วิธีพิกัดเซกทอเรียล (Vlasov): ω = ∫(y·dz − z·dy) วัดรอบศูนย์ถ่วง แล้วหาจุด S ที่ทำให้ ∫ω_S·y dA = ∫ω_S·z dA = 0
        −Iyz·ys + Iz·zs = −∫ω·y dA      −Iy·ys + Iyz·zs = −∫ω·z dA      (Iy = ∫z² dA · Iz = ∫y² dA)
    เส้นกึ่งกลางคิดเป็นมุมฉาก (ไม่คิดรัศมีพับ — ศูนย์เฉือนของเหล็กพับรัศมีใน = t ต่างจากนี้ไม่ถึง 2 % ของระยะจากเอว)
    ตรวจกับสูตรตำรา: รางไม่มีขอบ e = 3b²/(h + 6b) วัดจากเส้นกึ่งกลางเอวออกไปด้านนอก · ฉาก = จุดตัดเส้นกึ่งกลางขา
    """
    P = [(float(a), float(b)) for a, b in pts]
    seg = [(P[k], P[k + 1]) for k in range(len(P) - 1)]
    L = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in seg]
    A = sum(L) * t
    yc = sum(l * (a[0] + b[0]) / 2 for l, (a, b) in zip(L, seg)) * t / A
    zc = sum(l * (a[1] + b[1]) / 2 for l, (a, b) in zip(L, seg)) * t / A
    Q = [(a - yc, b - zc) for a, b in P]
    om = [0.0]
    for k in range(len(Q) - 1):
        om.append(om[-1] + Q[k][0] * Q[k + 1][1] - Q[k][1] * Q[k + 1][0])

    def lin(f1, f2, g1, g2, l):          # ∫ f·g ตลอดท่อนตรง (f, g เปลี่ยนเชิงเส้น) × ความหนา
        return t * l * ((f1 * g1 + f2 * g2) / 3 + (f1 * g2 + f2 * g1) / 6)

    Iy = Iz = Iyz = Wy = Wz = 0.0
    for k, l in enumerate(L):
        (y1, z1), (y2, z2) = Q[k], Q[k + 1]
        Iy += lin(z1, z2, z1, z2, l)
        Iz += lin(y1, y2, y1, y2, l)
        Iyz += lin(y1, y2, z1, z2, l)
        Wy += lin(om[k], om[k + 1], y1, y2, l)
        Wz += lin(om[k], om[k + 1], z1, z2, l)
    det = Iy * Iz - Iyz * Iyz                 # ดีเทอร์มิแนนต์ของ [[−Iyz, Iz], [−Iy, Iyz]]
    ys = (-Wy * Iyz + Wz * Iz) / det
    zs = (Iyz * Wz - Iy * Wy) / det
    return yc + ys, zc + zs


def _bent(pts, t: float, rc: float, closed: bool = False) -> tuple[list, float, float]:
    """แผ่นหนา t พับตามเส้นกึ่งกลาง pts (เส้นตั้ง/นอนเท่านั้น) รัศมีเส้นกึ่งกลางที่มุมพับ rc

    คืน (ชิ้นสี่เหลี่ยม, ความยาวเส้นกึ่งกลาง, พื้นที่ที่เส้นกึ่งกลางล้อม (เฉพาะรูปปิด))
    ผนังตรงตัดสั้นลงเท่ารัศมีที่ปลายมุมพับ · มุมโค้ง 90° (วงแหวนรัศมีใน rc−t/2 นอก rc+t/2) แทนด้วยก้อนจัตุรัส
    พื้นที่เท่าส่วนโค้ง วางที่ศูนย์ถ่วงของส่วนโค้ง — A ตรง ค่า I ต่างจากรูปโค้งจริงไม่ถึง 0.05 %
    มุมที่รัศมีเล็กกว่า t/2 (หรือขาสั้นเกินรับรัศมี) คิดเป็นมุมฉาก
    """
    P = [tuple(map(float, p)) for p in pts]
    n = len(P)
    segs = [(P[i], P[(i + 1) % n]) for i in range(n if closed else n - 1)]
    seg_len = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in segs]
    corners = range(n) if closed else range(1, n - 1)
    # รัศมีที่มุมนี้รับได้: ไม่เกินครึ่งขาที่มีมุมพับสองปลาย หรือทั้งขาถ้าเป็นขาปลายอิสระ
    def room(k):
        both = closed or (0 < k < len(segs) - 1)
        return seg_len[k] / 2 if both else seg_len[k]
    def unit(p, q):          # ทิศจาก q ไป p (เส้นตั้ง/นอน)
        dx, dy = p[0] - q[0], p[1] - q[1]
        ln = abs(dx) + abs(dy)
        return dx / ln, dy / ln

    rv = {}
    for v in corners:
        k_in, k_out = (v - 1) % len(segs), v % len(segs)
        r = min(rc, room(k_in), room(k_out))
        rv[v] = r if r >= t / 2 + 1e-9 else 0.0
    trim0 = [0.0] * len(segs)
    trim1 = [0.0] * len(segs)
    rects, length, arc_area = [], 0.0, 0.0
    for v in corners:
        k_in, k_out = (v - 1) % len(segs), v % len(segs)
        cut = rv[v] if rv[v] > 0 else t / 2
        trim1[k_in], trim0[k_out] = cut, cut
        if rv[v] > 0:
            r = rv[v]
            ri, ro = r - t / 2, r + t / 2
            vx, vy = P[v]
            u1, u2 = unit(P[(v - 1) % n], P[v]), unit(P[(v + 1) % n], P[v])
            area = math.pi / 4 * (ro * ro - ri * ri)
            ybar = 4 * (ro ** 3 - ri ** 3) / (3 * math.pi * (ro * ro - ri * ri))
            cx, cy_ = vx + (u1[0] + u2[0]) * r, vy + (u1[1] + u2[1]) * r          # ศูนย์ส่วนโค้ง
            sq = math.sqrt(area)
            rects.append((sq, sq, cx - (u1[0] + u2[0]) * ybar, cy_ - (u1[1] + u2[1]) * ybar))
            length += math.pi / 2 * r
            arc_area += (1 - math.pi / 4) * r * r          # เส้นกึ่งกลางโค้งล้อมพื้นที่น้อยกว่ามุมฉาก
        else:
            vx, vy = P[v]
            rects.append((t, t, vx, vy))
            length += t
    for k, (a, b) in enumerate(segs):
        ln = seg_len[k] - trim0[k] - trim1[k]
        if ln <= 1e-9:
            continue
        length += ln
        if abs(b[1] - a[1]) < 1e-12:              # ผนังนอน
            s = 1.0 if b[0] > a[0] else -1.0
            x0 = a[0] + s * trim0[k]
            rects.append((ln, t, x0 + s * ln / 2, a[1]))
        else:                                      # ผนังตั้ง
            s = 1.0 if b[1] > a[1] else -1.0
            y0 = a[1] + s * trim0[k]
            rects.append((t, ln, a[0], y0 + s * ln / 2))
    return rects, length, arc_area


def _ro_box(h: float, b: float, t: float, r) -> float:
    """รัศมีมุมนอกของเหล็กกล่อง: ค่าที่กำหนด หรือ 2t (ไม่เกินครึ่งด้านแคบ)"""
    if r is None:
        return min(2 * t, min(h, b) / 2)
    return float(r)


def box(h: float, b: float, t: float, name: str | None = None, r: float | None = None) -> Section:
    """เหล็กกล่อง h × b × t · r = รัศมีมุมนอก (ไม่ให้ = 2t ตามเหล็กกล่องขึ้นรูปเย็น · 0 = มุมฉาก)"""
    square = [(b, t, b / 2, t / 2), (b, t, b / 2, h - t / 2),
              (t, h - 2 * t, t / 2, h / 2), (t, h - 2 * t, b - t / 2, h / 2)]
    ro = _ro_box(h, b, t, r)
    hm, bm = h - t, b - t
    dims = {"h": h, "b": b, "t": t}
    if r is not None:
        dims["r"] = float(r)
    nm = name or (f"กล่อง {h:g}×{b:g}×{t:g}" + (f" r{float(r):g}" if r is not None else ""))
    if ro <= 0:
        J = 2 * t * hm ** 2 * bm ** 2 / (hm + bm)          # Bredt มุมฉาก
        return _compose(nm, "box", h, b, t, square, J, 2 * hm * bm * t, dims)
    rc = ro - t / 2
    pts = [(t / 2, t / 2), (b - t / 2, t / 2), (b - t / 2, h - t / 2), (t / 2, h - t / 2)]
    rects, perim, _ = _bent(pts, t, rc, closed=True)
    Am = hm * bm - (4 - math.pi) * rc * rc                # พื้นที่ที่เส้นกึ่งกลางผนังล้อม (มุมโค้ง)
    J = 4 * Am * Am * t / perim                           # Bredt
    return _compose(nm, "box", h, b, t, rects, J, 2 * Am * t, dims, shear_rects=square)


def channel(h: float, b: float, t: float, lip: float = 0.0, name: str | None = None) -> Section:
    """เหล็กราง / C พับ h × b × t (lip = ความยาวขอบพับ 0 = ไม่มี) เอวตั้ง · รัศมีพับด้านใน = t"""
    square = [(t, h, t / 2, h / 2),
              (b - t, t, t + (b - t) / 2, t / 2), (b - t, t, t + (b - t) / 2, h - t / 2)]
    if lip > t:
        square += [(t, lip - t, b - t / 2, t + (lip - t) / 2),
                   (t, lip - t, b - t / 2, h - t - (lip - t) / 2)]
        pts = [(b - t / 2, h - lip), (b - t / 2, h - t / 2), (t / 2, h - t / 2), (t / 2, t / 2),
               (b - t / 2, t / 2), (b - t / 2, lip)]
    else:
        pts = [(b, h - t / 2), (t / 2, h - t / 2), (t / 2, t / 2), (b, t / 2)]
    rects, length, _ = _bent(pts, t, 1.5 * t)
    J = length * t ** 3 / 3
    nm = name or (f"C {h:g}×{b:g}×{lip:g}×{t:g}" if lip > t else f"ราง {h:g}×{b:g}×{t:g}")
    return _compose(nm, "channel", h, b, t, rects, J, J / t, {"h": h, "b": b, "t": t, "lip": lip},
                    shear_rects=square, draw=square, sc=(shear_centre(pts, t)[0], h / 2), att=t / 2)


def cee(h: float, b: float, lip: float, t: float, name: str | None = None) -> Section:
    """C พับมีขอบ เรียงค่าแบบที่เรียกกันในโรงงาน h × b × ขอบ × t"""
    return channel(h, b, t, lip, name)


def hat(h: float, b: float, t: float, flange: float = 0.0, name: str | None = None) -> Section:
    """กระดูกพับตัวยู h × b × t ปากหงายขึ้นเชื่อมใต้พื้น (flange = ปีกยื่นออกข้างละ) · รัศมีพับด้านใน = t"""
    square = [(b, t, flange + b / 2, t / 2),
              (t, h - t, flange + t / 2, t + (h - t) / 2),
              (t, h - t, flange + b - t / 2, t + (h - t) / 2)]
    f = flange
    if flange > 0:
        square += [(flange, t, flange / 2, h - t / 2), (flange, t, flange + b + flange / 2, h - t / 2)]
        pts = [(0.0, h - t / 2), (f + t / 2, h - t / 2), (f + t / 2, t / 2), (f + b - t / 2, t / 2),
               (f + b - t / 2, h - t / 2), (2 * f + b, h - t / 2)]
    else:
        pts = [(t / 2, h), (t / 2, t / 2), (b - t / 2, t / 2), (b - t / 2, h)]
    rects, length, _ = _bent(pts, t, 1.5 * t)
    J = length * t ** 3 / 3
    nm = name or (f"ตัวยูมีปีก {h:g}×{b:g}×{t:g} ปีก {flange:g}" if flange > 0 else f"ตัวยู {h:g}×{b:g}×{t:g}")
    return _compose(nm, "hat", h, b + 2 * flange, t, rects, J, J / t,
                    {"h": h, "b": b, "t": t, "flange": flange}, shear_rects=square, draw=square)
    # ศูนย์เฉือน: ถือว่าอยู่ที่ศูนย์ถ่วง — ตัวยูเชื่อมปากกับแผ่นจึงเป็นช่องปิดร่วมกับแผ่น ศูนย์เฉือนของ
    # หน้าตัดเปิด (อยู่ใต้ท้องตัวยู — shear_centre(pts, t)) ไม่ตรงกับสภาพนั้น และแรงแนวตั้งผ่านแกนสมมาตรอยู่แล้ว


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
    """เหล็กฉาก h × b × t (ขาตั้งอยู่ซ้าย ขานอนอยู่ล่าง) · รัศมีด้านใน = t · คิดผลคูณความเฉื่อย Iyz"""
    square = [(t, h, t / 2, h / 2), (b - t, t, t + (b - t) / 2, t / 2)]
    rects, length, _ = _bent([(t / 2, h), (t / 2, t / 2), (b, t / 2)], t, 1.5 * t)
    J = length * t ** 3 / 3
    return _compose(name or f"ฉาก {h:g}×{b:g}×{t:g}", "angle", h, b, t, rects, J, J / t,
                    {"h": h, "b": b, "t": t}, shear_rects=square, draw=square, sc=(t / 2, t / 2), att=t / 2)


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
    if s.draw:
        return [list(r) for r in s.draw]
    if s.kind == "box":
        return [[s.b, s.h, 0.0, 0.0, s.t, 0]]
    if s.kind == "pipe":
        return [[s.b, s.h, 0.0, 0.0, s.t, 1]]
    if s.kind == "link":
        return []
    return [[w, d, cy, cz, 0.0, 0] for w, d, cy, cz in s.parts]


def rotated(s: Section) -> Section:
    """วางหน้าตัดนอน (หมุน 90°) — สลับแกนตั้งกับแกนนอน

    ชิ้นสี่เหลี่ยมสลับ y↔z (เป็นภาพสะท้อนของการหมุน ซึ่งค่า A, I, Iyz และความเค้นสูงสุดเท่ากัน)
    ระยะถึงผิวบน/ล่างคิดจากชิ้นจริง เพื่อให้ผิวบนแนบพื้นพอดีเมื่อหน้าตัดไม่สมมาตร (ฉากวางนอน รางวางนอน)
    """
    parts = [(d, w, cz, cy) for w, d, cy, cz in s.parts]
    if s.kind == "pipe" or not parts:
        zt = zb = s.y_max
        ym = max(s.z_top, s.z_bot)
    else:
        zt = max(cz + d / 2 for _, d, _, cz in parts)
        zb = -min(cz - d / 2 for _, d, _, cz in parts)
        ym = max(max(abs(cy - w / 2), abs(cy + w / 2)) for w, _, cy, _ in parts)
    return Section(s.name + " (นอน)", s.kind, s.b, s.h, s.t, s.A, s.Iz, s.Iy, s.J, s.Wt,
                   s.Asz, s.Asy, zt, zb, ym, dict(s.dims, rot=1), parts, s.Iyz,
                   [[d, w, cz, cy, hol, rnd] for w, d, cy, cz, hol, rnd in s.draw], s.zs, s.ys,
                   s.zs if s.kind == "angle" else 0.0)      # ฉากวางนอนยังเป็นฉาก (ขาสลับกัน) แนวขาตั้งผ่านมุมฉาก · รางวางนอน: สมมาตรซ้าย-ขวา


def flipped(s: Section) -> Section:
    """คว่ำหน้าตัด (กลับบนลง 180°) — ตัวยูปากลง รางหรือฉากที่ขานอนอยู่บน (2.12: '@180')

    สะท้อนชิ้นสี่เหลี่ยมแกน z (cz → −cz) และสลับระยะผิวบน/ล่าง จึงได้ A, Iy, Iz เท่าเดิม แต่ศูนย์ถ่วงอยู่อีกฝั่ง
    ห้ามแทนด้วยหน้าตัดประกอบจากเหล็กแบน: พื้นที่รับแรงเฉือน Asy เปลี่ยนและความเค้นต่างไปราว 45 %
    """
    return Section(s.name + " (คว่ำ)", s.kind, s.h, s.b, s.t, s.A, s.Iy, s.Iz, s.J, s.Wt,
                   s.Asy, s.Asz, s.z_bot, s.z_top, s.y_max, dict(s.dims, flip=1),
                   [(w, d, cy, -cz) for w, d, cy, cz in s.parts], -s.Iyz,
                   [[w, d, cy, -cz, hol, rnd] for w, d, cy, cz, hol, rnd in s.draw], s.ys, -s.zs if s.zs else 0.0, s.ya)


def mirrored(s: Section, name: str | None = None) -> Section:
    """ภาพสะท้อนซ้าย-ขวาของหน้าตัด (กลับด้านแกน y) — รุ่น 2.73

    ใช้สองที่: ผู้ใช้สั่งกลับด้านเองด้วย '@m' (รางหันปากออก ฉากที่ขานอนชี้ออกนอก) และชิ้นฝั่งขวาของกระบะ
    ซึ่งของจริงเป็นภาพสะท้อนของชิ้นฝั่งซ้าย (as_pair — คงชื่อเดิม สองข้างเป็นเหล็กรายการเดียวกัน)
    สะท้อนชิ้นสี่เหลี่ยมแกน y (cy → −cy): A, Iy, Iz, J และระยะถึงผิวเท่าเดิม · ผลคูณความเฉื่อย Iyz กลับเครื่องหมาย
    """
    d = dict(s.dims, mirror=0 if s.dims.get("mirror") else 1)
    if "yc" in d:
        d["yc"] = -d["yc"]
    if d.get("draw"):
        d["draw"] = [[r[0], r[1], -r[2], *r[3:]] for r in d["draw"]]
    if name is None:               # กลับด้านซ้ำ = หน้าตัดเดิม ชื่อก็กลับเป็นชื่อเดิม
        tag = " (กลับด้าน)"
        name = s.name[:-len(tag)] if s.dims.get("mirror") and s.name.endswith(tag) else s.name + tag
    return Section(name, s.kind, s.h, s.b, s.t, s.A, s.Iy, s.Iz, s.J, s.Wt,
                   s.Asy, s.Asz, s.z_top, s.z_bot, s.y_max, d,
                   [(w, dd, -cy, cz) for w, dd, cy, cz in s.parts], -s.Iyz if s.Iyz else 0.0,
                   [[w, dd, -cy, cz, hol, rnd] for w, dd, cy, cz, hol, rnd in s.draw], -s.ys if s.ys else 0.0, s.zs,
                   -s.ya if s.ya else 0.0)


def symmetric(s: Section, axis: str = "y") -> bool:
    """หน้าตัดเหมือนภาพสะท้อนของตัวเองหรือไม่ — axis "y" = ซ้าย-ขวา (กล่อง ท่อ ตัวยู ไอ) · "z" = บน-ล่าง (กล่อง ราง ไอ)"""
    k = 2 if axis == "y" else 3
    a = sorted(tuple(round(v, 4) + 0.0 for v in q) for q in s.parts)
    b = sorted(tuple(round(-v if i == k else v, 4) + 0.0 for i, v in enumerate(q)) for q in s.parts)
    return a == b


def as_pair(s: Section, my: bool, mz: bool) -> Section:
    """หน้าตัดของชิ้นคู่อีกฝั่งของกระบะ: ภาพสะท้อนในแกน y และ/หรือแกน z ของหน้าตัด โดยคงชื่อเดิม (2.73)"""
    out = s
    if my and not symmetric(out, "y"):
        out = mirrored(out, s.name)
    if mz and not symmetric(out, "z"):
        f = flipped(out)
        d = dict(f.dims)
        if "zc" in d:
            d["zc"] = -d["zc"]
        if d.get("draw"):
            d["draw"] = [[r[0], r[1], r[2], -r[3], *r[4:]] for r in d["draw"]]
        f.name, f.dims = s.name, d
        out = f
    return out


def _orient(txt: str) -> tuple[str, bool, bool, bool]:
    """ตัดคำวางท้ายข้อความหน้าตัด: '@90' วางนอน · '@180' คว่ำ · '@m' กลับด้านซ้าย-ขวา → (ข้อความ, นอน, คว่ำ, กลับด้าน)"""
    rot = flip = mir = False
    while True:
        if txt.endswith("@180"):
            txt, flip = txt[:-4].strip(), True
        elif txt.endswith("@90"):
            txt, rot = txt[:-3].strip(), True
        elif txt.endswith("@m"):
            txt, mir = txt[:-2].strip(), True
        else:
            return txt, rot, flip, mir


def compound(items: list, name: str | None = None) -> Section:
    """หน้าตัดประกอบจากหลายชิ้นที่เชื่อมติดกันตลอดแนว — items = [(Section, dy, dz)] วัดจากศูนย์ถ่วงชิ้นแรก"""
    A = sum(s.A for s, _, _ in items)
    yc = sum(s.A * dy for s, dy, _ in items) / A
    zc = sum(s.A * dz for s, _, dz in items) / A
    Iy = sum(s.Iy + s.A * (dz - zc) ** 2 for s, _, dz in items)
    Iz = sum(s.Iz + s.A * (dy - yc) ** 2 for s, dy, _ in items)
    Iyz = sum(s.Iyz + s.A * (dy - yc) * (dz - zc) for s, dy, dz in items)
    if abs(Iyz) < 1e-9 * max(Iy, Iz):
        Iyz = 0.0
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
                   top - zc, zc - bot, max(yc - left, right - yc),
                   {"items": len(items), "yc": yc, "zc": zc, "draw": shapes,
                    "pieces": [q for s, _, _ in items for q in (s.dims.get("pieces") or [(s.kind, s.name, s.dims)])]},
                   parts, Iyz)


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


def with_t(text: str, t=None, r=None) -> str:
    """ข้อความหน้าตัดเดิม โดยเปลี่ยนความหนาผนังเป็นค่าที่วัดจากของจริง (2.12 B6 — เหล็กขาย 2.3 วัดได้ 2.0)

    t = ตัวเลขเดียว (ทุกชิ้น) หรือรายการทีละชิ้นของหน้าตัดประกอบ · r = รัศมีมุมนอกที่วัดได้ (เหล็กกล่องเท่านั้น)
    คงชนิด ขนาด การวาง (@90/@180/@m) และระยะเยื้องของชิ้นประกอบเดิม · เรียกซ้ำด้วยค่าเดิมได้ผลเดิม"""
    items = _split(text) if "+" in str(text) else [(str(text).strip().lower(), 0.0, 0.0)]
    ts = list(t) if isinstance(t, (list, tuple)) else [t] * len(items)
    out = []
    for k, (txt, dy, dz) in enumerate(items):
        tk = ts[k] if k < len(ts) else None
        body_, rot, flip, mir = _orient(" ".join(txt.replace("×", "x").replace("*", "x").split()))
        rr = re.match(r"^(.*?)\s+r\s*([0-9.]+)$", body_)
        rad = float(rr.group(2)) if rr else None
        body_ = rr.group(1).strip() if rr else body_
        m = re.match(r"^([a-z]+)\s*([0-9.x\s]+)$", body_)
        if not m or m.group(1) not in _KINDS:
            raise ValueError(f"ไม่รู้จักหน้าตัด '{text}'")
        kind = m.group(1)
        nums = [v for v in m.group(2).replace(" ", "").split("x") if v]
        keys = _KINDS[kind][1].split()
        if kind == "c" and len(nums) == 3:
            keys = _KINDS["channel"][1].split()
        if kind == "hat" and len(nums) == 4:
            keys = keys + ["flange"]
        if tk not in (None, "") and kind != "ibeam" and "t" in keys:
            nums[keys.index("t")] = f"{float(tk):g}"
        if r not in (None, "") and kind == "box":
            rad = float(r)
        piece = f"{kind} " + "x".join(nums) + (f" r{rad:g}" if rad is not None else "") + \
            (" @90" if rot else "") + (" @180" if flip else "") + (" @m" if mir else "")
        parse(piece)                                   # ความหนาที่วัดได้ต้องยังเป็นหน้าตัดที่มีจริง (ข้อความไทยถ้าไม่ใช่)
        out.append((piece, dy, dz))
    return _join(out) if len(out) > 1 else out[0][0]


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
    rot, flip = _orient(txt)[1:3]
    sec = parse(txt)
    mir = bool(sec.dims.get("mirror"))                 # '@m' กับหน้าตัดที่สมมาตรอยู่แล้วไม่มีผล
    kind = re.match(r"[a-z]+", txt).group(0)
    d = {k: v for k, v in sec.dims.items() if k not in ("rot", "flip", "mirror")}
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
        if kind == "box" and "r" in d:
            size += " มุมฉาก" if d["r"] == 0 else f" มุมนอกรัศมี {g(d['r'])}"
    if kind != "c":
        d.pop("lip", None)
    if not d.get("flange"):
        d.pop("flange", None)
    return {"kind": kind, "dims": d, "rot": rot, "flip": flip, "mir": mir,
            "label": f"{_TH[kind]} {size}" + (" วางนอน" if rot else "") + (" คว่ำ (ปากลง)" if flip else "")
            + (" กลับด้าน" if mir else "")}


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
    elif kind == "box" and d.get("r") is not None and d["r"] != 0 \
            and not (t - 1e-9 <= d["r"] <= min(d["h"], d["b"]) / 2 + 1e-9):
        raise ValueError(f"หน้าตัด '{spec}' เป็นไปไม่ได้: รัศมีมุมนอก r{g(d['r'])} ต้องไม่น้อยกว่าความหนา {g(t)} มม. "
                         f"และไม่เกินครึ่งด้านแคบ {g(min(d['h'], d['b']) / 2)} มม. "
                         "(ไม่ใส่ r = 2 เท่าความหนาตามเหล็กกล่องทั่วไป · r0 = มุมฉาก เช่น กล่องเชื่อมจากแผ่น)")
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

    เติม '@90' ต่อท้ายเพื่อวางนอน · '@180' เพื่อคว่ำ (ตัวยูปากลง) · '@m' เพื่อกลับด้านซ้าย-ขวา (2.73) หรือส่ง dict {"kind": "box", "h": 100, "b": 50, "t": 2.3}
    """
    if isinstance(spec, Section):
        return spec
    if isinstance(spec, dict):
        kind = str(spec.get("kind", "box")).lower()
        fn, keys = _KINDS[kind]
        vals = [float(spec[k]) for k in keys.split()]
        if min(vals) <= 0:
            raise ValueError(f"หน้าตัด '{spec}' มีค่าที่ไม่มากกว่าศูนย์")
        d = dict(zip(keys.split(), vals))
        if kind == "box" and spec.get("r") not in (None, ""):
            d["r"] = float(spec["r"])
        _sane(kind, d, spec)
        s = fn(*vals, r=d["r"]) if "r" in d else fn(*vals)
        s = rotated(s) if spec.get("rot") else s
        s = flipped(s) if spec.get("flip") else s
        return mirrored(s) if spec.get("mirror") and not symmetric(s, "y") else s
    txt = str(spec).strip().lower().replace("×", "x").replace("*", "x")
    if "+" in txt:          # หน้าตัดประกอบ: "box 100x50x3 + box 75x38x3 ^62.5 >44" (^ = สูงขึ้น, > = เยื้องข้าง มม.)
        pieces = _split(txt)
        if abs(pieces[0][1]) > 1e-9 or abs(pieces[0][2]) > 1e-9:
            raise ValueError("ชิ้นแรกของหน้าตัดประกอบเป็นจุดอ้างอิง ใส่ระยะเยื้องได้เฉพาะชิ้นถัดไป")
        return compound([(parse(t), dy, dz) for t, dy, dz in pieces])
    txt, rot, flip, mir = _orient(txt)
    rr = re.match(r"^(.*?)\s+r\s*([0-9.]+)$", txt)        # รัศมีมุมนอกของเหล็กกล่อง: 'box 100x50x3 r6'
    radius = None
    if rr:
        txt = rr.group(1).strip()
        try:
            radius = float(rr.group(2))
        except ValueError:
            raise ValueError(f"หน้าตัด '{spec}': รัศมีมุม r ต้องเป็นตัวเลข เช่น r6") from None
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
    d = dict(zip(keys.split(), nums))
    if radius is not None:
        if kind != "box":
            raise ValueError(f"หน้าตัด '{spec}': กำหนดรัศมีมุม r ได้เฉพาะเหล็กกล่อง (box) — "
                             "เหล็กพับคิดรัศมีด้านในเท่าความหนาให้เอง")
        d["r"] = radius
    _sane(kind, d, spec)
    s = fn(*nums, r=radius) if radius is not None else fn(*nums)
    s = rotated(s) if rot else s
    s = flipped(s) if flip else s
    return mirrored(s) if mir and not symmetric(s, "y") else s      # กล่อง ท่อ ตัวยู: กลับด้านแล้วเหมือนเดิม
