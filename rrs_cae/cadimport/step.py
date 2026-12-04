"""อ่านไฟล์ STEP (ISO 10303-21, AP203/AP214/AP242) ที่ส่งออกจาก ZW3D — เขียนเอง ใช้ numpy อย่างเดียว

อ่านเฉพาะสิ่งที่ต้องใช้แปลงแบบเป็นโมเดลโครงสร้าง:
  * ชิ้นงานทึบ (MANIFOLD_SOLID_BREP / BREP_WITH_VOIDS) และผิว (SHELL_BASED_SURFACE_MODEL)
  * จุดยอดของแต่ละชิ้น และผิวระนาบ (ทิศตั้งฉาก ตำแหน่ง พื้นที่) — พอสำหรับหาขนาด ความหนา และรูปหน้าตัด
  * โครงสร้างชุดประกอบ (NEXT_ASSEMBLY_USAGE_OCCURRENCE) พร้อมตำแหน่งวางของแต่ละชิ้น และชื่อชิ้นงาน
  * เมื่อขอ faces=True: รูปหลายเหลี่ยมของทุกผิว (ผิวระนาบพร้อมรูเจาะ · ผิวทรงกระบอกแบ่งเป็นแถบ · ผิวโค้งอื่นใช้ขอบผิว)
    และสีที่ตั้งไว้ใน CAD — ใช้วาดภาพ 3 มิติให้เหมือนแบบจริง
ไม่ได้อ่านเลเยอร์ และไม่ได้คำนวณผิวโค้งอิสระอย่างละเอียด
"""
from __future__ import annotations

import math
import re

import numpy as np

_S = r"'(?:[^']|'')*'"            # สตริงของ STEP ('' = เครื่องหมาย ' ในข้อความ)
_R = r"\s*,\s*#(\d+)"


class StepError(ValueError):
    pass


def _ids(text: str) -> list[int]:
    return [int(v) for v in re.findall(r"#(\d+)", text)]


def _name(raw: str) -> str:
    r"""ถอดชื่อชิ้นงาน: \X2\...\X0\ (UTF-16) · \X\hh · ไบต์ภาษาไทย cp874 ที่ ZW3D เขียนตรง ๆ"""
    def x2(m):
        h = m.group(1)
        return "".join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h) - 3, 4))
    s = re.sub(r"\\X2\\([0-9A-Fa-f]*)\\X0\\", x2, raw.replace("''", "'"))
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), s)
    if any(ord(c) > 127 for c in s) and all(ord(c) < 256 for c in s):
        b = s.encode("latin-1")
        for enc in ("utf-8", "cp874"):
            try:
                return b.decode(enc)
            except UnicodeDecodeError:
                continue
    return s


def _frame(loc, axis, ref) -> np.ndarray:
    """เมทริกซ์ 4×4 ของ AXIS2_PLACEMENT_3D (z = axis, x = ref ที่ตั้งฉากแล้ว)"""
    z = np.array([0.0, 0.0, 1.0]) if axis is None else np.asarray(axis, float)
    z = z / (np.linalg.norm(z) or 1.0)
    x = np.array([1.0, 0.0, 0.0]) if ref is None else np.asarray(ref, float)
    x = x - z * float(x @ z)
    if np.linalg.norm(x) < 1e-9:
        x = np.cross([0.0, 1.0, 0.0], z)
        if np.linalg.norm(x) < 1e-9:
            x = np.cross([1.0, 0.0, 0.0], z)
    x = x / np.linalg.norm(x)
    m = np.eye(4)
    y = (z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0])
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, np.asarray(loc, float)
    return m


def _newell(q: np.ndarray) -> np.ndarray:
    """เวกเตอร์พื้นที่ของวงจุด (ทิศ = แนวตั้งฉากตามการเวียน ขนาด = พื้นที่)"""
    r = np.roll(q, -1, axis=0)
    return 0.5 * np.array([float((q[:, 1] * r[:, 2] - q[:, 2] * r[:, 1]).sum()),
                           float((q[:, 2] * r[:, 0] - q[:, 0] * r[:, 2]).sum()),
                           float((q[:, 0] * r[:, 1] - q[:, 1] * r[:, 0]).sum())])


def _try_faces(solid: dict, faces_of, *args) -> None:
    """ผิวสำหรับวาดภาพเป็นของแถม — ชิ้นที่ผิวอ่านไม่ได้ให้ข้ามภาพของชิ้นนั้น ไม่ให้การนำเข้าทั้งไฟล์ล้ม"""
    try:
        solid["faces"] = faces_of(*args)
    except (KeyError, IndexError, ValueError, TypeError, ZeroDivisionError, FloatingPointError):
        pass


# ชนิดข้อมูลที่อ่าน — ทำดัชนีตำแหน่งครั้งเดียว แล้วอ่านทีละชนิดจากดัชนี (เร็วกว่าไล่ทั้งไฟล์ซ้ำทุกชนิดหลายเท่า)
_TYPES = ("CARTESIAN_POINT", "DIRECTION", "AXIS2_PLACEMENT_3D", "VERTEX_POINT", "EDGE_CURVE", "ORIENTED_EDGE", "EDGE_LOOP",
          "FACE_OUTER_BOUND", "FACE_BOUND", "ADVANCED_FACE", "FACE_SURFACE", "PLANE", "CLOSED_SHELL", "OPEN_SHELL",
          "MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS", "SHELL_BASED_SURFACE_MODEL", "ADVANCED_BREP_SHAPE_REPRESENTATION",
          "MANIFOLD_SURFACE_SHAPE_REPRESENTATION", "FACETED_BREP_SHAPE_REPRESENTATION", "SHAPE_REPRESENTATION",
          "SHAPE_REPRESENTATION_RELATIONSHIP", "PRODUCT", "PRODUCT_DEFINITION_FORMATION",
          "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE", "PRODUCT_DEFINITION", "PRODUCT_DEFINITION_SHAPE",
          "SHAPE_DEFINITION_REPRESENTATION", "NEXT_ASSEMBLY_USAGE_OCCURRENCE", "ITEM_DEFINED_TRANSFORMATION",
          "CONTEXT_DEPENDENT_SHAPE_REPRESENTATION")
_FACE_TYPES = ("CIRCLE", "CYLINDRICAL_SURFACE", "B_SPLINE_CURVE_WITH_KNOTS", "SURFACE_CURVE", "SEAM_CURVE", "TRIMMED_CURVE",
               "PRESENTATION_STYLE_ASSIGNMENT", "SURFACE_STYLE_USAGE", "SURFACE_SIDE_STYLE", "SURFACE_STYLE_FILL_AREA",
               "FILL_AREA_STYLE", "FILL_AREA_STYLE_COLOUR", "COLOUR_RGB", "STYLED_ITEM", "OVER_RIDING_STYLED_ITEM")


def read(data: bytes | str, faces: bool = False) -> dict:
    """อ่านไฟล์ STEP คืน {"solids": [...], "unit": มม.ต่อหน่วยไฟล์, "names": จำนวนชื่อ}

    แต่ละ solid = {"name", "path", "pts" (N×3 พิกัดรวม มม.), "planes" (M×14: nx ny nz d พื้นที่ · ศูนย์กลาง xyz · กรอบต่ำสุด xyz · กรอบสูงสุด xyz), "ncurved", "surface"}
    faces=True เพิ่ม "faces" = {"pts" (K×3 มม.), "rings" [จำนวนจุดของแต่ละวง], "polys" [(จำนวนวง, แนวตั้งฉากชี้ออก, ธง, สี)]}
    ธง: 1 = ผิวโค้ง (ไม่ตีเส้นขอบ) · 2 = ไม่รู้ด้านนอก (วาดทั้งสองด้าน)
    """
    text = data.decode("latin-1") if isinstance(data, (bytes, bytearray)) else data
    if "ISO-10303-21" not in text[:400]:
        raise StepError("ไฟล์นี้ไม่ใช่ STEP (ไม่พบหัวไฟล์ ISO-10303-21)")
    i0 = text.find("DATA;")
    text = text[i0:] if i0 >= 0 else text

    index: dict[str, list] = {}
    names = sorted(_TYPES + (_FACE_TYPES if faces else ()), key=len, reverse=True)
    for mt in re.finditer(r"#(\d+)\s*=\s*(" + "|".join(names) + r")\s*\(\s*", text):
        index.setdefault(mt.group(2), []).append((mt.group(1), mt.end()))

    def find(typ: str, pat: str):
        """รายการ (เลขที่, กลุ่มที่จับได้…) ของข้อมูลชนิด typ (คั่นหลายชนิดด้วย |) ที่ส่วนในวงเล็บตรงกับ pat"""
        match = re.compile(pat).match
        out = []
        for t in typ.split("|"):
            for k, pos in index.get(t, ()):
                mm = match(text, pos)
                if mm:
                    out.append((k, *mm.groups()))
        return out

    # หน่วยความยาว (ZW3D ส่งออกเป็น มม. · เผื่อไฟล์จากโปรแกรมอื่น)
    unit = 1.0
    um = re.search(r"SI_UNIT\s*\(\s*(\.[A-Z]+\.|\$)\s*,\s*\.METRE\.", text)
    if um:
        unit = {".MILLI.": 1.0, ".CENTI.": 10.0, "$": 1000.0, ".MICRO.": 1e-3}.get(um.group(1), 1.0)
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I):
        unit = 25.4

    def vectors(typ: str) -> dict:
        rows = find(typ, _S + r"\s*,\s*\(([^)]*)\)")
        out = {}
        try:
            arr = np.array([r[1].split(",") for r in rows], float)
            if arr.ndim == 2 and arr.shape[1] == 3:
                return dict(zip((int(r[0]) for r in rows), arr))
        except ValueError:
            pass
        for k, v in rows:                       # มีจุด 2 มิติปนอยู่ (เส้นบนผิว): เก็บเฉพาะ 3 มิติ
            c = v.split(",")
            if len(c) == 3:
                out[int(k)] = np.array(c, float)
        return out

    P = vectors("CARTESIAN_POINT")
    Dv = vectors("DIRECTION")
    if not P:
        raise StepError("ไฟล์ STEP นี้ไม่มีข้อมูลรูปทรง")
    AX = {}
    for k, loc, ax, rf in find("AXIS2_PLACEMENT_3D", _S + _R + r"\s*,\s*(#\d+|\$)\s*,\s*(#\d+|\$)"):
        AX[int(k)] = (int(loc), None if ax == "$" else int(ax[1:]), None if rf == "$" else int(rf[1:]))

    frames: dict[int, np.ndarray] = {}

    def frame(aid: int) -> np.ndarray:
        if aid not in frames:
            loc, ax, rf = AX[aid]
            frames[aid] = _frame(P[loc], Dv.get(ax) if ax else None, Dv.get(rf) if rf else None)
        return frames[aid]

    VP = {int(k): int(v) for k, v in find("VERTEX_POINT", _S + _R)}
    EC = {int(k): (int(a), int(b), int(c), sn == "T") for k, a, b, c, sn in
          find("EDGE_CURVE", _S + _R + _R + _R + r"\s*,\s*\.([TF])\.")}
    if not EC:                                  # ไฟล์ที่เขียนขอบแบบย่อ
        EC = {int(k): (int(a), int(b), -1, True) for k, a, b in find("EDGE_CURVE", _S + _R + _R)}
    OE = {int(k): (int(e), o == "T") for k, e, o in
          find("ORIENTED_EDGE", _S + r"\s*,\s*\*\s*,\s*\*" + _R + r"\s*,\s*\.([TF])\.")}
    LOOP = {int(k): _ids(v) for k, v in find("EDGE_LOOP", _S + r"\s*,\s*\(([^)]*)\)")}
    BOUND = {int(k): int(v) for k, v in find("FACE_OUTER_BOUND|FACE_BOUND", _S + _R)}
    FACE = {int(k): (_ids(b), int(s)) for k, b, s in
            find("ADVANCED_FACE|FACE_SURFACE", _S + r"\s*,\s*\(([^)]*)\)" + _R)}
    num = r"\s*,\s*([-+0-9.Ee]+)"
    # ผิวที่แนวตั้งฉากของผิวสวนกับระนาบอ้างอิง (same_sense = .F.) — ใช้คิดปริมาตรด้วยทฤษฎีไดเวอร์เจนซ์ (2.12)
    FREV = {int(k) for k, _b, _s in find("ADVANCED_FACE|FACE_SURFACE", _S + r"\s*,\s*\(([^)]*)\)" + _R + r"\s*,\s*\.F\.")}
    if faces:                                   # ข้อมูลเพิ่มสำหรับวาดภาพ: ทิศของผิวและขอบ เส้นโค้ง ทรงกระบอก สี
        BREV = {int(k) for k, _v in find("FACE_OUTER_BOUND|FACE_BOUND", _S + _R + r"\s*,\s*\.F\.")}
        OUTER = {int(k) for k, _v in find("FACE_OUTER_BOUND", _S + _R)}
        CIRC = {int(k): (int(a), float(r)) for k, a, r in find("CIRCLE", _S + _R + num)}
        CYL = {int(k): (int(a), float(r)) for k, a, r in find("CYLINDRICAL_SURFACE", _S + _R + num)}
        BSP = {int(k): _ids(v) for k, v in find("B_SPLINE_CURVE_WITH_KNOTS", _S + r"\s*,\s*\d+\s*,\s*\(([^)]*)\)")}
        WRAP = {int(k): int(v) for k, v in find("SURFACE_CURVE|SEAM_CURVE|TRIMMED_CURVE", _S + _R)}
        sref = {int(k): _ids(v) for k, v in find(
            "PRESENTATION_STYLE_ASSIGNMENT|SURFACE_STYLE_USAGE|SURFACE_SIDE_STYLE|SURFACE_STYLE_FILL_AREA|"
            "FILL_AREA_STYLE|FILL_AREA_STYLE_COLOUR", r"([^;]*)\)\s*;")}
        RGB = {int(k): (float(r), float(g), float(b)) for k, r, g, b in find("COLOUR_RGB", _S + num + num + num)}
        col_cache: dict[int, tuple | None] = {}

        def colour(i: int, depth: int = 0):
            if i in RGB:
                return RGB[i]
            if i in col_cache or depth > 8:
                return col_cache.get(i)
            col_cache[i] = None
            for j in sref.get(i, ()):
                c = colour(j, depth + 1)
                if c:
                    col_cache[i] = c
                    break
            return col_cache[i]
        COL = {}
        for _k, styles, item in find("STYLED_ITEM|OVER_RIDING_STYLED_ITEM", _S + r"\s*,\s*\(([^)]*)\)" + _R):
            for j in _ids(styles):
                c = colour(j)
                if c:
                    COL[int(item)] = c
                    break
    PLANE = {int(k): int(v) for k, v in find("PLANE", _S + _R)}
    SHELL = {int(k): _ids(v) for k, v in find("CLOSED_SHELL|OPEN_SHELL", _S + r"\s*,\s*\(([^)]*)\)")}
    BREP = {int(k): ([int(v)], False) for k, v in find("MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS", _S + _R)}
    for k, v in find("SHELL_BASED_SURFACE_MODEL", _S + r"\s*,\s*\(([^)]*)\)"):
        BREP[int(k)] = (_ids(v), True)

    # ---- โครงสร้างผลิตภัณฑ์
    REP = {}
    for k, nm, items in find("ADVANCED_BREP_SHAPE_REPRESENTATION|MANIFOLD_SURFACE_SHAPE_REPRESENTATION|"
                             "FACETED_BREP_SHAPE_REPRESENTATION|SHAPE_REPRESENTATION",
                             "(" + _S + r")\s*,\s*\(([^)]*)\)"):
        REP[int(k)] = _ids(items)
    link: dict[int, set] = {}
    for _k, a, b in find("SHAPE_REPRESENTATION_RELATIONSHIP", _S + r"\s*," + r"\s*" + _S + _R + _R):
        link.setdefault(int(a), set()).add(int(b))
        link.setdefault(int(b), set()).add(int(a))
    PROD = {int(k): _name(nm[1:-1]) for k, nm in find("PRODUCT", "(" + _S + r")\s*,")}
    PDF = {int(k): int(v) for k, v in
           find("PRODUCT_DEFINITION_FORMATION|PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE", _S + r"\s*,\s*" + _S + _R)}
    PD = {int(k): int(v) for k, v in find("PRODUCT_DEFINITION", _S + r"\s*,\s*" + _S + _R)}
    PDS = {int(k): int(v) for k, v in find("PRODUCT_DEFINITION_SHAPE", _S + r"\s*,\s*" + _S + _R)}
    SDR = [(int(a), int(b)) for _k, a, b in find("SHAPE_DEFINITION_REPRESENTATION", r"#(\d+)" + _R)]
    NAUO = {int(k): (int(a), int(b)) for k, a, b in
            find("NEXT_ASSEMBLY_USAGE_OCCURRENCE", _S + r"\s*,\s*" + _S + r"\s*,\s*" + _S + _R + _R)}
    IDT = {int(k): (int(a), int(b)) for k, a, b in
           find("ITEM_DEFINED_TRANSFORMATION", _S + r"\s*,\s*" + _S + _R + _R)}
    RRT = {int(k): (int(a), int(b), int(t)) for k, a, b, t in re.findall(
        r"#(\d+)\s*=\s*\(\s*REPRESENTATION_RELATIONSHIP\s*\(\s*" + _S + r"\s*,\s*" + _S + _R + _R +
        r"\s*\)\s*REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION\s*\(\s*#(\d+)\s*\)", text)}
    CDSR = [(int(a), int(b)) for _k, a, b in find("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION", r"#(\d+)" + _R)]

    pd_rep: dict[int, int] = {}
    for pds, rep in SDR:
        if PDS.get(pds) in PD:
            pd_rep[PDS[pds]] = rep
    pd_name = {pd: PROD.get(PDF.get(f, -1), "") for pd, f in PD.items()}
    rep_pd = {rep: pd for pd, rep in pd_rep.items()}

    def breps_of(rep: int) -> list[int]:
        out = [i for i in REP.get(rep, []) if i in BREP]
        for other in link.get(rep, ()):
            out += [i for i in REP.get(other, []) if i in BREP]
        return out

    # ลูกของแต่ละชิ้น: (pd ลูก, เมทริกซ์ ลูก → แม่)
    kids: dict[int, list] = {}
    has_parent = set()
    for rr, pds in CDSR:
        nauo = PDS.get(pds)
        if nauo not in NAUO or rr not in RRT:
            continue
        parent, child = NAUO[nauo]
        r1, r2, tid = RRT[rr]
        if tid not in IDT:
            continue
        a1, a2 = IDT[tid]
        try:
            m1, m2 = frame(a1), frame(a2)
        except KeyError:
            continue
        # ตำแหน่งวางตัวหนึ่งอยู่ในชิ้นลูก อีกตัวอยู่ในชิ้นแม่ — ดูจากรายการของ representation ว่าตัวไหนเป็นของใคร
        crep, prep = pd_rep.get(child), pd_rep.get(parent)
        in_child = a1 in REP.get(crep, []) and a1 not in REP.get(prep, [])
        in_child2 = a2 in REP.get(crep, []) and a2 not in REP.get(prep, [])
        if in_child2 and not in_child:
            t = m1 @ np.linalg.inv(m2)
        else:
            t = m2 @ np.linalg.inv(m1)
        kids.setdefault(parent, []).append((child, t))
        has_parent.add(child)

    # ---- รูปทรงของแต่ละ brep (พิกัดเฉพาะชิ้น)
    geo_cache: dict[int, tuple] = {}

    def geometry(bid: int):
        if bid in geo_cache:
            return geo_cache[bid]
        shells, surf = BREP[bid]
        pts: dict[int, np.ndarray] = {}
        planes, ncurved, vol = [], 0, 0.0
        rings_out: list = []                        # ขอบนอกของผิวระนาบแต่ละผิว (ใช้หากรอบใหม่หลังหมุนแบบให้ตรงแกน)
        for sh in shells:
            for fid in SHELL.get(sh, []):
                f = FACE.get(fid)
                if not f:
                    continue
                bounds, sid = f
                polys = []
                for b in bounds:
                    ring = []
                    for oe in LOOP.get(BOUND.get(b, -1), []):
                        e = OE.get(oe)
                        if not e or e[0] not in EC:
                            continue
                        v1, v2 = EC[e[0]][:2]
                        pid = VP.get(v1 if e[1] else v2)
                        if pid in P:
                            pts[pid] = P[pid]
                            ring.append(P[pid])
                        pid2 = VP.get(v2 if e[1] else v1)
                        if pid2 in P:
                            pts[pid2] = P[pid2]
                    polys.append(ring)
                if sid in PLANE:
                    try:
                        fr = frame(PLANE[sid])
                    except KeyError:
                        continue
                    n = fr[:3, 2]
                    area, cen = 0.0, fr[:3, 3]
                    lo = hi = fr[:3, 3]
                    outer_ring = np.asarray([fr[:3, 3]], float)
                    for k, ring in enumerate(polys):         # พื้นที่ = ขอบนอก − รูเจาะ (เส้นโค้งคิดเป็นคอร์ด)
                        if len(ring) >= 3:
                            q = np.asarray(ring)
                            a = abs(float(_newell(q) @ n))
                            area += a if k == 0 else -a
                            if k == 0:
                                lo, hi = q.min(axis=0), q.max(axis=0)
                                cen = (lo + hi) / 2
                                outer_ring = q
                    planes.append((*n, float(n @ fr[:3, 3]), max(area, 0.0), *cen, *lo, *hi))
                    rings_out.append(outer_ring)
                    # ปริมาตร = Σ (n·p) A / 3 ของผิวปิด (n ชี้ออก) — ถูกต้องพอดีเมื่อทุกผิวเป็นระนาบ
                    vol += (1.0 if fid not in FREV else -1.0) * float(n @ fr[:3, 3]) * max(area, 0.0) / 3
                else:
                    ncurved += 1
        out = (np.array(list(pts.values()), float).reshape(-1, 3), np.array(planes, float).reshape(-1, 14),
               ncurved, surf, abs(vol) if not ncurved and not surf else None, rings_out)
        geo_cache[bid] = out
        return out

    # ---- รูปหลายเหลี่ยมของผิว สำหรับวาดภาพ (พิกัดเฉพาะชิ้น)
    disp_cache: dict[int, tuple] = {}
    mid_cache: dict[int, list] = {}

    def mids(eid: int) -> list:
        """จุดแทรกบนขอบโค้ง เรียงจากจุดเริ่มไปจุดปลายของ EDGE_CURVE (ไม่รวมปลาย)"""
        if eid in mid_cache:
            return mid_cache[eid]
        v1, v2, cid, sense = EC[eid]
        out: list = []
        for _ in range(3):
            cid = WRAP.get(cid, cid)
        p1, p2 = P.get(VP.get(v1)), P.get(VP.get(v2))
        if p1 is not None and p2 is not None:
            if cid in CIRC and CIRC[cid][0] in AX:
                aid, r = CIRC[cid]
                rr = r * unit
                if rr >= 2.5:
                    fr = frame(aid)
                    o, ex, ey = fr[:3, 3], fr[:3, 0], fr[:3, 1]
                    a1 = math.atan2(float((p1 - o) @ ey), float((p1 - o) @ ex))
                    a2 = math.atan2(float((p2 - o) @ ey), float((p2 - o) @ ex))
                    if not sense:
                        a1, a2 = a2, a1
                    span = (a2 - a1) % (2 * math.pi)
                    if v1 == v2 or span < 1e-9:
                        span = 2 * math.pi
                    step = math.pi / 2 if rr < 3.5 else math.pi / 4 if rr < 8 else math.pi / 8 if rr < 80 else math.pi / 12
                    n = max(1, int(math.ceil(span / step - 1e-6)))
                    out = [o + r * (math.cos(a1 + span * k / n) * ex + math.sin(a1 + span * k / n) * ey) for k in range(1, n)]
                    if not sense:
                        out.reverse()
            elif cid in BSP:
                cps = [P[c] for c in BSP[cid] if c in P]
                if len(cps) > 2:
                    if np.linalg.norm(cps[0] - p1) > np.linalg.norm(cps[-1] - p1):
                        cps.reverse()
                    inner = cps[1:-1]
                    if len(inner) > 6:
                        inner = [inner[int(round(i * (len(inner) - 1) / 5))] for i in range(6)]
                    out = inner
        mid_cache[eid] = out
        return out

    newell = _newell

    def display(bid: int):
        if bid in disp_cache:
            return disp_cache[bid]
        shells, surf = BREP[bid]
        bcol = COL.get(bid)
        P3: list = []
        RL: list[int] = []
        PQ: list = []                               # [จำนวนวง, แนวตั้งฉาก, ธง, สี]
        vol = 0.0
        vx, vok = 0.0, not surf                     # ปริมาตรเนื้อเหล็ก (รูเจาะหักออก ผนังรูคิดด้วย) · ผิวโค้งชนิดอื่น = ไม่รู้ปริมาตร

        def add(rings, n, flag, col):
            for q in rings:
                P3.extend(q)
                RL.append(len(q))
            PQ.append([len(rings), np.asarray(n, float), flag, col])

        for sh in shells:
            for fid in SHELL.get(sh, []):
                f = FACE.get(fid)
                if not f:
                    continue
                bounds, sid = f
                sense = fid not in FREV
                col = COL.get(fid) or bcol
                rings, outer_i, full, allp = [], None, False, []
                for b in bounds:
                    ring = []
                    for oe in LOOP.get(BOUND.get(b, -1), []):
                        e = OE.get(oe)
                        if not e or e[0] not in EC:
                            continue
                        v1, v2 = EC[e[0]][:2]
                        full = full or v1 == v2
                        pa = P.get(VP.get(v1 if e[1] else v2))
                        if pa is None:
                            continue
                        ring.append(pa)
                        m = mids(e[0])
                        ring.extend(m if e[1] else m[::-1])
                    allp.extend(ring)
                    if b in BREV:
                        ring.reverse()
                    if len(ring) >= 3:
                        if b in OUTER and outer_i is None:
                            outer_i = len(rings)
                        rings.append(np.asarray(ring, float))
                if sid in CYL and CYL[sid][0] in AX and len(allp) >= 2:
                    aid, r = CYL[sid]
                    rr = r * unit
                    if rr < 1.2:
                        continue
                    fr = frame(aid)
                    o, ex, ey, ez = fr[:3, 3], fr[:3, 0], fr[:3, 1], fr[:3, 2]
                    d = np.asarray(allp, float) - o
                    sc = d @ ez
                    s0, s1 = float(sc.min()), float(sc.max())
                    if s1 - s0 < 1e-6:
                        continue
                    th = np.unique(np.round(np.arctan2(d @ ey, d @ ex) % (2 * math.pi), 4))
                    a0, span = 0.0, 2 * math.pi
                    if not full and len(th) >= 2:
                        gaps = np.diff(np.append(th, th[0] + 2 * math.pi))
                        k = int(gaps.argmax())
                        if gaps[k] >= math.radians(50):
                            a0, span = float(th[(k + 1) % len(th)]), float(2 * math.pi - gaps[k])
                    elif not full:
                        vok = False
                        continue
                    whole = span > 2 * math.pi - 1e-6
                    hole = whole and not sense and rr < 20   # ผนังรูเจาะ — แผ่นวาดทับรูเล็กอยู่แล้ว (ปริมาตรยังต้องคิด)
                    step = math.pi / 2 if rr < 3.5 else math.pi / 4 if rr < 8 else math.pi / 8 if rr < 80 else math.pi / 12
                    n = max(1 if not whole else 4, int(math.ceil(span / step - 1e-6)))
                    for k in range(n):
                        t0, t1 = a0 + span * k / n, a0 + span * (k + 1) / n
                        c0 = o + r * (math.cos(t0) * ex + math.sin(t0) * ey)
                        c1 = o + r * (math.cos(t1) * ex + math.sin(t1) * ey)
                        tm = (t0 + t1) / 2
                        nr = math.cos(tm) * ex + math.sin(tm) * ey
                        q = [c0 + s0 * ez, c1 + s0 * ez, c1 + s1 * ez, c0 + s1 * ez]
                        if not sense:
                            q.reverse()
                            nr = -nr
                        qa = np.asarray(q)
                        dv = float(qa.mean(axis=0) @ nr) * float(np.linalg.norm(newell(qa))) / 3
                        vx += dv
                        if not hole:
                            vol += dv
                            add([qa], nr, 1, col)
                    continue
                if not rings:
                    continue
                if outer_i is None:
                    outer_i = max(range(len(rings)), key=lambda i: float(np.ptp(rings[i], axis=0).max()))
                outer = rings[outer_i]
                nv = newell(outer)
                area = float(np.linalg.norm(nv))
                if area * unit * unit < 1.0:
                    continue
                if sid in PLANE and PLANE[sid] in AX:
                    n = frame(PLANE[sid])[:3, 2] * (1.0 if sense else -1.0)
                    holes = [q for i, q in enumerate(rings) if i != outer_i and float(np.linalg.norm(np.ptp(q, axis=0))) * unit >= 40.0]
                    vol += float(outer.mean(axis=0) @ n) * area / 3
                    net = area - sum(float(np.linalg.norm(newell(q))) for i, q in enumerate(rings) if i != outer_i)
                    vx += float(outer.mean(axis=0) @ n) * net / 3
                    add([outer] + holes, n, 0, col)
                else:
                    vok = False
                    add([outer], nv / area, 3, col)
        if surf:
            for q in PQ:
                q[2] |= 2
        elif vol < 0:                              # ชิ้นที่เขียนทิศผิวกลับด้าน: กลับทั้งชิ้นให้ชี้ออก
            for q in PQ:
                q[1] = -q[1]
        out = (np.asarray(P3, float).reshape(-1, 3), RL, PQ, abs(vx) if vok else None)
        disp_cache[bid] = out
        return out

    def faces_of(bid: int, r=None, t=None) -> dict:
        fp, rl, pq, vx = display(bid)
        v3 = vx * unit ** 3 if vx is not None else None
        if r is None:
            return {"pts": fp * unit, "rings": rl, "polys": [(a, n, fl, c) for a, n, fl, c in pq], "vol": v3}
        return {"pts": (fp @ r.T + t) * unit, "rings": rl, "polys": [(a, r @ n, fl, c) for a, n, fl, c in pq], "vol": v3}

    solids = []

    def emit(pd: int, m: np.ndarray, path: list, depth: int = 0):
        if depth > 40:
            return
        nm = pd_name.get(pd, "")
        here = path + ([nm] if nm else [])
        for bid in breps_of(pd_rep.get(pd, -1)):
            pts, planes, ncurved, surf, vol, prings = geometry(bid)
            if not len(pts):
                continue
            r, t = m[:3, :3], m[:3, 3]
            g = (pts @ r.T + t) * unit
            pl = planes.copy()
            if len(pl):
                n = pl[:, :3] @ r.T
                pl[:, 3] = (pl[:, 3] + n @ t) * unit
                pl[:, :3] = n
                pl[:, 4] *= unit * unit
                pl[:, 5:8] = (pl[:, 5:8] @ r.T + t) * unit
                # กรอบของผิว: หมุนมุมทั้ง 8 ของกล่องแล้วหากรอบใหม่ (ชิ้นที่วางเอียงได้กรอบหลวมขึ้นเล็กน้อย)
                c8 = np.array([[pl[:, 8 + 3 * ((i >> a) & 1) + a] for a in range(3)] for i in range(8)])
                c8 = (np.einsum("kam,ba->kbm", c8, r) + t[None, :, None]) * unit
                pl[:, 8:11], pl[:, 11:14] = c8.min(axis=0).T, c8.max(axis=0).T
            prw = [(q @ r.T + t) * unit for q in prings]
            for k, q in enumerate(prw):             # ชิ้นที่วางเอียงในชุดประกอบ: กรอบของผิวจากขอบจริง (พอดี ไม่หลวม) — 2.12
                if len(q) >= 3:
                    pl[k, 8:11], pl[k, 11:14] = q.min(axis=0), q.max(axis=0)
            solids.append({"name": nm, "path": "/".join(here), "pts": g, "planes": pl, "ncurved": ncurved,
                           "surface": surf, "vol": vol * unit ** 3 if vol is not None else None, "prings": prw})
            if faces:
                _try_faces(solids[-1], faces_of, bid, r, t)
        for child, t in kids.get(pd, []):
            emit(child, m @ t, here, depth + 1)

    roots = [pd for pd in PD if pd not in has_parent]
    for pd in roots:
        emit(pd, np.eye(4), [])
    if not solids:                               # ไม่มีโครงสร้างผลิตภัณฑ์: เอาทุก brep ตามที่มี
        for bid in BREP:
            pts, planes, ncurved, surf, vol, prings = geometry(bid)
            if len(pts):
                solids.append({"name": "", "path": "", "pts": pts * unit,
                               "planes": planes * np.array([1, 1, 1, unit, unit * unit] + [unit] * 9)
                               if len(planes) else planes,
                               "ncurved": ncurved, "surface": surf, "vol": vol * unit ** 3 if vol is not None else None,
                               "prings": [q * unit for q in prings]})
                if faces:
                    _try_faces(solids[-1], faces_of, bid)
    if not solids:
        raise StepError("ไฟล์ STEP นี้ไม่มีชิ้นงานทึบหรือผิวที่อ่านได้ — ใน ZW3D ให้ส่งออกเป็น STEP แบบ Solid")
    return {"solids": solids, "unit": unit, "products": len(PROD)}
