"""สร้างไฟล์ STEP (AP214) ของกระบะพื้นเรียบสมมุติ ไว้ทดสอบการนำเข้าแบบโดยไม่ต้องใช้ไฟล์ของลูกค้า

โครงสร้างไฟล์เลียนแบบที่ ZW3D ส่งออก: ชุดประกอบหนึ่งชั้น ชิ้นงานแต่ละชิ้นเป็น MANIFOLD_SOLID_BREP ในพิกัดของตัวเอง
วางเข้าชุดประกอบด้วย ITEM_DEFINED_TRANSFORMATION ชื่อชิ้นงานภาษาไทยเข้ารหัสแบบ \\X2\\…\\X0\\
แกนของแบบ: Y ชี้ขึ้น X ตามยาว หน้ากระบะอยู่ทาง +X (ตรงข้ามกับค่าตั้งต้นของโปรแกรม เพื่อทดสอบการหาทิศ)
"""
from __future__ import annotations

SPEC = {"L": 3000.0, "W": 1800.0, "floor_t": 3.0, "cross_x": [150, 750, 1350, 1950, 2550],
        "cross": (60.0, 50.0, 2.0, 20.0), "rail": (100.0, 50.0, 3.0), "rail_spacing": 900.0,
        "edge": (60.0, 40.0, 3.0), "front_h": 400.0, "front_t": 2.0, "mount_x": [300, 1500, 2700]}


def rect(w, h):
    return [[(0, 0), (w, 0), (w, h), (0, h)]]


def box(h, b, t):
    return [[(0, 0), (b, 0), (b, h), (0, h)], [(t, t), (t, h - t), (b - t, h - t), (b - t, t)]]


def channel(h, b, t):
    """เอวอยู่ทาง x = 0 ปีกยื่นไปทาง +x"""
    return [[(0, 0), (b, 0), (b, t), (t, t), (t, h - t), (b, h - t), (b, h), (0, h)]]


def hat(h, b, t, fl):
    """ท้องอยู่ล่าง ปีกอยู่บน (แนบใต้พื้น)"""
    return [[(fl, 0), (fl + b, 0), (fl + b, h - t), (2 * fl + b, h - t), (2 * fl + b, h), (fl + b - t, h),
             (fl + b - t, t), (fl + t, t), (fl + t, h), (0, h), (0, h - t), (fl, h - t)]]


def flip(loops, h):
    """กลับรูปหน้าตัดบนลง (ตัวยูคว่ำ) — สะท้อนแล้วเรียงจุดย้อนกลับให้ขอบนอกยังเวียนทวนเข็ม"""
    return [[(x, h - y) for x, y in lp][::-1] for lp in loops]


def _turn(v, yaw: float, tilt: float):
    """หมุนเวกเตอร์รอบแกน Y (ตั้ง) yaw องศา แล้วรอบแกน X (ตามยาว) tilt องศา — ทดสอบแบบที่วางไม่ตรงแกน"""
    import math
    a, b = math.radians(yaw), math.radians(tilt)
    x, y, z = v
    x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    y, z = y * math.cos(b) - z * math.sin(b), y * math.sin(b) + z * math.cos(b)
    return (x, y, z)


class Writer:
    def __init__(self):
        self.rows: list[str] = []
        self.ctx = self.add("(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNIT_ASSIGNED_CONTEXT((#2,#3,#4))"
                            "REPRESENTATION_CONTEXT('',''))")
        self.add("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
        self.add("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
        self.add("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
        app = self.add("APPLICATION_CONTEXT('automotive design')")
        self.pctx = self.add(f"PRODUCT_CONTEXT('',#{app},'mechanical')")
        self.dctx = self.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app},'design')")

    def add(self, text: str) -> int:
        self.rows.append(text)
        return len(self.rows)

    @staticmethod
    def name(text: str) -> str:
        if all(ord(c) < 128 for c in text):
            return text.replace("'", "''")
        return "".join(c if ord(c) < 128 else f"\\X2\\{ord(c):04X}\\X0\\" for c in text)

    def pt(self, p):
        return self.add("CARTESIAN_POINT('',(%.6f,%.6f,%.6f))" % tuple(p))

    def dr(self, d):
        return self.add("DIRECTION('',(%.6f,%.6f,%.6f))" % tuple(d))

    def axis(self, o=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0)):
        return self.add(f"AXIS2_PLACEMENT_3D('',#{self.pt(o)},#{self.dr(z)},#{self.dr(x)})")

    def solid(self, name: str, loops: list, length: float) -> int:
        """แท่งที่ได้จากการยืดรูปหน้าตัด (ระนาบ XY ของชิ้น) ไปตามแกน Z ของชิ้น — loops[0] ขอบนอก ที่เหลือเป็นรู"""
        vert, edge = {}, {}

        def v(p):
            if p not in vert:
                vert[p] = self.add(f"VERTEX_POINT('',#{self.pt(p)})")
            return vert[p]

        def oe(a, b):
            if (a, b) in edge:
                return self.add(f"ORIENTED_EDGE('',*,*,#{edge[(a, b)]},.T.)")
            if (b, a) in edge:
                return self.add(f"ORIENTED_EDGE('',*,*,#{edge[(b, a)]},.F.)")
            d = [b[i] - a[i] for i in range(3)]
            ln = sum(c * c for c in d) ** 0.5
            vec = self.add(f"VECTOR('',#{self.dr([c / ln for c in d])},{ln:.6f})")
            line = self.add(f"LINE('',#{self.pt(a)},#{vec})")
            edge[(a, b)] = self.add(f"EDGE_CURVE('',#{v(a)},#{v(b)},#{line},.T.)")
            return self.add(f"ORIENTED_EDGE('',*,*,#{edge[(a, b)]},.T.)")

        def bound(ring, outer):
            ids = ",".join(f"#{oe(ring[i], ring[(i + 1) % len(ring)])}" for i in range(len(ring)))
            loop = self.add(f"EDGE_LOOP('',({ids}))")
            return self.add(f"{'FACE_OUTER_BOUND' if outer else 'FACE_BOUND'}('',#{loop},.T.)")

        def face(rings, origin, normal, xdir):
            b = ",".join(f"#{bound(r, i == 0)}" for i, r in enumerate(rings))
            plane = self.add(f"PLANE('',#{self.axis(origin, normal, xdir)})")
            return self.add(f"ADVANCED_FACE('',({b}),#{plane},.T.)")

        faces = []
        lo = [[(x, y, 0.0) for x, y in lp] for lp in loops]
        hi = [[(x, y, float(length)) for x, y in lp] for lp in loops]
        faces.append(face([r[::-1] for r in lo], lo[0][0], (0, 0, -1), (1, 0, 0)))
        faces.append(face(hi, hi[0][0], (0, 0, 1), (1, 0, 0)))
        for k, lp in enumerate(loops):
            n = len(lp)
            for i in range(n):
                a, b = lp[i], lp[(i + 1) % n]
                dx, dy = b[0] - a[0], b[1] - a[1]
                ln = (dx * dx + dy * dy) ** 0.5
                sgn = 1                                        # ขอบนอกเวียนทวนเข็ม รูเวียนตามเข็ม: ด้านนอกเนื้อเหล็กอยู่ทางขวาของทิศเดินเสมอ
                faces.append(face([[lo[k][i], lo[k][(i + 1) % n], hi[k][(i + 1) % n], hi[k][i]]],
                                  lo[k][i], (sgn * dy / ln, -sgn * dx / ln, 0), (dx / ln, dy / ln, 0)))
        shell = self.add("CLOSED_SHELL('',(%s))" % ",".join(f"#{f}" for f in faces))
        return self.add(f"MANIFOLD_SOLID_BREP('{self.name(name)}',#{shell})")

    def product(self, name: str, items: list[int], brep: bool, linked: bool = False) -> tuple[int, int]:
        """คืน (PRODUCT_DEFINITION, representation) — linked = เก็บก้อนทึบไว้ใน representation แยก แบบที่ ZW3D ทำ"""
        nm = self.name(name)
        prod = self.add(f"PRODUCT('{nm}','{nm}','',(#{self.pctx}))")
        pdf = self.add(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
        pd = self.add(f"PRODUCT_DEFINITION('design','',#{pdf},#{self.dctx})")
        pds = self.add(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")
        lst = ",".join(f"#{i}" for i in items)
        if brep and linked:
            rep = self.add(f"SHAPE_REPRESENTATION('{nm}',(#{items[-1]}),#{self.ctx})")
            geo = self.add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{nm}',({lst}),#{self.ctx})")
            self.add(f"SHAPE_REPRESENTATION_RELATIONSHIP('','',#{rep},#{geo})")
        else:
            kind = "ADVANCED_BREP_SHAPE_REPRESENTATION" if brep else "SHAPE_REPRESENTATION"
            rep = self.add(f"{kind}('{nm}',({lst}),#{self.ctx})")
        self.add(f"SHAPE_DEFINITION_REPRESENTATION(#{pds},#{rep})")
        return pd, rep

    def text(self) -> bytes:
        body = "\n".join(f"#{i + 1}={row};" for i, row in enumerate(self.rows))
        head = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\n"
                "FILE_NAME('flat_tray.stp','2026-12-02T00:00:00',(''),(''),'ZW3D STEP Interface translator','ZW3D','');\n"
                "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n")
        return (head + body + "\nENDSEC;\nEND-ISO-10303-21;\n").encode("ascii")


def flat_tray(spec: dict | None = None, names: bool = True) -> bytes:
    """ไฟล์ STEP ของกระบะพื้นเรียบตาม SPEC · names=False ตั้งชื่อชิ้นเป็น Part1, Part2 … (ไม่มีคำบอกหน้า-ท้าย)"""
    s = {**SPEC, **(spec or {})}
    L, W, tf = s["L"], s["W"], s["floor_t"]
    w = Writer()
    parts = []                                   # (ชื่อ, หน้าตัด, ยาว, จุดวาง, แกน z ของชิ้น, แกน x ของชิ้น)
    ACROSS = ((0, 0, 1), (1, 0, 0))              # ชิ้นวางขวาง: ยืดไปตามแกน Z ของแบบ
    ALONG = ((1, 0, 0), (0, 0, -1))              # ชิ้นวางตามยาว: ยืดไปตามแกน X ของแบบ
    h, b, t, fl = s["cross"]
    eh, eb, et = s["edge"]
    rh, rb, rt = s["rail"]
    xf = lambda x: L - x                         # ระยะจากหน้ากระบะ → พิกัด X ของแบบ
    parts.append(("พื้น", rect(L, tf), W, (0, -tf, -W / 2), *ACROSS))
    for k, x in enumerate(s["cross_x"]):
        ch, cb, ct, cf = (s.get("cross_list") or {}).get(k, (h, b, t, fl))     # ขนาดรายตัว (ทดสอบคานขวางหลายขนาด)
        loops = flip(hat(ch, cb, ct, cf), ch) if s.get("cross_down") else hat(ch, cb, ct, cf)
        parts.append(("คานขวางพื้น", loops, W - 2 * eb, (xf(x) - cb / 2 - cf, -tf - ch, -W / 2 + eb), *ACROSS))
    parts.append(("คานขอบหน้า", channel(eh, eb, et), W, (L - eb, -tf - eh, -W / 2), *ACROSS))
    parts.append(("คานขอบท้าย", channel(eh, eb, et), W, (0, -tf - eh, -W / 2), *ACROSS))
    # คานขอบข้าง: เอวอยู่ริมนอก (แกน x ของชิ้นชี้ −Z ของแบบ จึงวางที่ z = +W/2 สำหรับข้างหนึ่ง และกลับด้านอีกข้าง)
    parts.append(("คานขอบข้าง ซ้าย", channel(eh, eb, et), L - 2 * eb, (eb, -tf - eh, W / 2), *ALONG))
    parts.append(("คานขอบข้าง ขวา", channel(eh, eb, et), L - 2 * eb, (L - eb, -tf - eh, -W / 2), (-1, 0, 0), (0, 0, 1)))
    for side in (-1, 1):
        z = side * s["rail_spacing"] / 2 + rb / 2
        n_p, gp = s.get("rail_pieces", 1), 2.0                 # คานยาวที่วาดเป็นหลายท่อนต่อกัน (ห่างกัน 2 มม.) · 0 = ไม่มีคานยาว
        seg = (L - 100 - gp * (n_p - 1)) / max(n_p, 1)
        for k in range(n_p):
            parts.append(("โครงล่าง คานยาว", box(rh, rb, rt), seg, (50 + k * (seg + gp), -tf - h - rh, z), *ALONG))
    for x in s["mount_x"]:
        parts.append(("ฐานรองแชสซี", box(50, 50, 3), 1100, (xf(x) - 25, -tf - h - rh - 50, -550), *ACROSS))
    if s["front_h"]:                             # 0 = ไม่มีฝาหน้า (เช่น หางลากตู้ทึบ ใช้ผนังตู้แทน)
        parts.append(("ฝาหน้า", rect(s["front_t"], s["front_h"]), W, (L - s["front_t"], 0, -W / 2), *ACROSS))
    parts.append(("กล่องเครื่องมือ", box(300, 400, 2), 500, (900, -tf - h - rh - 380, W / 2 - 520), *ACROSS))
    parts.append(("แผ่นกันโคลน", rect(5, 250), 300, (400, -350, -W / 2 + 20), *ACROSS))
    parts.extend(s.get("extra", []))             # ชิ้นเพิ่มของชุดทดสอบ: (ชื่อ, หน้าตัด, ยาว, จุดวาง, แกน z, แกน x)
    if s.get("turn"):                            # ทั้งแบบหมุนในแปลน/เอียง: (องศารอบแกนตั้ง, องศารอบแกนยาว)
        yaw, tilt = s["turn"]
        parts = [(nm, lp, ln, _turn(o, yaw, tilt), _turn(zd, yaw, tilt), _turn(xd, yaw, tilt))
                 for nm, lp, ln, o, zd, xd in parts]

    root_axes, kids = [w.axis()], []
    for i, (name, loops, length, origin, zdir, xdir) in enumerate(parts):
        nm = name if names else f"Part{i + 1}"
        local = w.axis()
        pd, rep = w.product(nm, [w.solid(nm, loops, length), local], brep=True, linked=i % 2 == 0)
        placed = w.axis(origin, zdir, xdir)
        root_axes.append(placed)
        kids.append((nm, pd, rep, local, placed))
    root_pd, root_rep = w.product("กระบะพื้นเรียบทดสอบ" if names else "ASM1", root_axes, brep=False)
    for nm, pd, rep, local, placed in kids:
        idt = w.add(f"ITEM_DEFINED_TRANSFORMATION('','',#{local},#{placed})")
        rr = w.add(f"(REPRESENTATION_RELATIONSHIP('','',#{rep},#{root_rep})"
                   f"REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#{idt})SHAPE_REPRESENTATION_RELATIONSHIP())")
        nauo = w.add(f"NEXT_ASSEMBLY_USAGE_OCCURRENCE('{pd}','{w.name(nm)}','',#{root_pd},#{pd},$)")
        pds = w.add(f"PRODUCT_DEFINITION_SHAPE('','',#{nauo})")
        w.add(f"CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#{rr},#{pds})")
    return w.text()


BOX = {"H": 2000.0, "skin": 0.7, "post": (40.0, 40.0, 1.5), "post_x": [0, 600, 1200, 1800, 2400, 2960]}


def box_parts(spec: dict | None = None, cab: dict | None = None) -> list:
    """ชิ้นของตู้ทึบบนพื้น (หางลากตู้ทึบ): ผิวผนังสองข้าง หลังคา ผนังหน้า-ท้าย หนา 0.7 มม. เสา และขอบบน

    ผิวผนังสองข้างรวมกัน (2 × L × H) กว้างกว่าพื้นกับหลังคา และหลังคาใหญ่กว่าแผ่นพื้นเล็กน้อย —
    แบบนี้รุ่น 2.12 เลือกผิวตู้ 0.7 มม. เป็นแผ่นพื้นแล้ววิเคราะห์ไม่ได้ (รายงานจากโรงงาน 2.13)
    """
    s, b = {**SPEC, **(spec or {})}, {**BOX, **(cab or {})}
    L, W, H, t = s["L"], s["W"], b["H"], b["skin"]
    ph, pb, pt = b["post"]
    ACROSS, ALONG, UP = ((0, 0, 1), (1, 0, 0)), ((1, 0, 0), (0, 0, -1)), ((0, 1, 0), (1, 0, 0))
    out = [("ผนังตู้ ซ้าย", rect(L, H), t, (0, 0, W / 2), *ACROSS),
           ("ผนังตู้ ขวา", rect(L, H), t, (0, 0, -W / 2 - t), *ACROSS),
           ("หลังคาตู้", rect(L + 20, t), W + 2 * t, (-10, H, -W / 2 - t), *ACROSS),
           ("ผนังตู้ หน้า", rect(W, H), t, (L, 0, W / 2), *ALONG),
           ("ประตูตู้ ท้าย", rect(W, H), t, (-t, 0, W / 2), *ALONG)]
    for x in b["post_x"]:
        out += [("เสาตู้", box(ph, pb, pt), H, (x, 0, W / 2), *UP), ("เสาตู้", box(ph, pb, pt), H, (x, 0, -W / 2 + ph), *UP)]
    out += [("ขอบบนตู้", box(ph, pb, pt), L, (0, H - ph, W / 2), *ALONG),
            ("ขอบบนตู้", box(ph, pb, pt), L, (0, H - ph, -W / 2 + pb), *ALONG)]
    return out


def box_trailer(spec: dict | None = None, cab: dict | None = None) -> bytes:
    """ไฟล์ STEP ของโครงพื้นตาม SPEC (ไม่มีฝาหน้า) พร้อมตู้ทึบตาม BOX"""
    s = {**(spec or {})}
    s["extra"] = list(s.get("extra", [])) + box_parts(spec, cab)
    s.setdefault("front_h", 0)
    return flat_tray(s)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "flat_tray_test.stp"
    with open(out, "wb") as fh:
        fh.write(flat_tray())
    print("เขียน", out)
