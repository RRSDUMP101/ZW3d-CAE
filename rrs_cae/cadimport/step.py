"""อ่านไฟล์ STEP (ISO 10303-21, AP203/AP214/AP242) ที่ส่งออกจาก ZW3D — เขียนเอง ใช้ numpy อย่างเดียว

อ่านเฉพาะสิ่งที่ต้องใช้แปลงแบบเป็นโมเดลโครงสร้าง:
  * ชิ้นงานทึบ (MANIFOLD_SOLID_BREP / BREP_WITH_VOIDS) และผิว (SHELL_BASED_SURFACE_MODEL)
  * จุดยอดของแต่ละชิ้น และผิวระนาบ (ทิศตั้งฉาก ตำแหน่ง พื้นที่) — พอสำหรับหาขนาด ความหนา และรูปหน้าตัด
  * โครงสร้างชุดประกอบ (NEXT_ASSEMBLY_USAGE_OCCURRENCE) พร้อมตำแหน่งวางของแต่ละชิ้น และชื่อชิ้นงาน
ไม่ได้อ่านผิวโค้งอิสระ สี หรือเลเยอร์
"""
from __future__ import annotations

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
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, np.cross(z, x), z, np.asarray(loc, float)
    return m


def read(data: bytes | str) -> dict:
    """อ่านไฟล์ STEP คืน {"solids": [...], "unit": มม.ต่อหน่วยไฟล์, "names": จำนวนชื่อ}

    แต่ละ solid = {"name", "path", "pts" (N×3 พิกัดรวม มม.), "planes" (M×14: nx ny nz d พื้นที่ · ศูนย์กลาง xyz · กรอบต่ำสุด xyz · กรอบสูงสุด xyz), "ncurved", "surface"}
    """
    text = data.decode("latin-1") if isinstance(data, (bytes, bytearray)) else data
    if "ISO-10303-21" not in text[:400]:
        raise StepError("ไฟล์นี้ไม่ใช่ STEP (ไม่พบหัวไฟล์ ISO-10303-21)")
    i0 = text.find("DATA;")
    text = text[i0:] if i0 >= 0 else text

    def find(typ: str, pat: str):
        return re.findall(r"#(\d+)\s*=\s*(?:" + typ + r")\s*\(\s*" + pat, text)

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

    def frame(aid: int) -> np.ndarray:
        loc, ax, rf = AX[aid]
        return _frame(P[loc], Dv.get(ax) if ax else None, Dv.get(rf) if rf else None)

    VP = {int(k): int(v) for k, v in find("VERTEX_POINT", _S + _R)}
    EC = {int(k): (int(a), int(b)) for k, a, b in find("EDGE_CURVE", _S + _R + _R)}
    OE = {int(k): (int(e), o == "T") for k, e, o in
          find("ORIENTED_EDGE", _S + r"\s*,\s*\*\s*,\s*\*" + _R + r"\s*,\s*\.([TF])\.")}
    LOOP = {int(k): _ids(v) for k, v in find("EDGE_LOOP", _S + r"\s*,\s*\(([^)]*)\)")}
    BOUND = {int(k): int(v) for k, v in find("FACE_OUTER_BOUND|FACE_BOUND", _S + _R)}
    FACE = {int(k): (_ids(b), int(s)) for k, b, s in
            find("ADVANCED_FACE|FACE_SURFACE", _S + r"\s*,\s*\(([^)]*)\)" + _R)}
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
           find(r"PRODUCT_DEFINITION_FORMATION(?:_WITH_SPECIFIED_SOURCE)?", _S + r"\s*,\s*" + _S + _R)}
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
        planes, ncurved = [], 0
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
                        v1, v2 = EC[e[0]]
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
                    for k, ring in enumerate(polys):         # พื้นที่ = ขอบนอก − รูเจาะ (เส้นโค้งคิดเป็นคอร์ด)
                        if len(ring) >= 3:
                            q = np.asarray(ring)
                            a = abs(float(np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0) @ n)) / 2
                            area += a if k == 0 else -a
                            if k == 0:
                                lo, hi = q.min(axis=0), q.max(axis=0)
                                cen = (lo + hi) / 2
                    planes.append((*n, float(n @ fr[:3, 3]), max(area, 0.0), *cen, *lo, *hi))
                else:
                    ncurved += 1
        out = (np.array(list(pts.values()), float).reshape(-1, 3), np.array(planes, float).reshape(-1, 14),
               ncurved, surf)
        geo_cache[bid] = out
        return out

    solids = []

    def emit(pd: int, m: np.ndarray, path: list, depth: int = 0):
        if depth > 40:
            return
        nm = pd_name.get(pd, "")
        here = path + ([nm] if nm else [])
        for bid in breps_of(pd_rep.get(pd, -1)):
            pts, planes, ncurved, surf = geometry(bid)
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
            solids.append({"name": nm, "path": "/".join(here), "pts": g, "planes": pl, "ncurved": ncurved,
                           "surface": surf})
        for child, t in kids.get(pd, []):
            emit(child, m @ t, here, depth + 1)

    roots = [pd for pd in PD if pd not in has_parent]
    for pd in roots:
        emit(pd, np.eye(4), [])
    if not solids:                               # ไม่มีโครงสร้างผลิตภัณฑ์: เอาทุก brep ตามที่มี
        for bid in BREP:
            pts, planes, ncurved, surf = geometry(bid)
            if len(pts):
                solids.append({"name": "", "path": "", "pts": pts * unit,
                               "planes": planes * np.array([1, 1, 1, unit, unit * unit] + [unit] * 9)
                               if len(planes) else planes,
                               "ncurved": ncurved, "surface": surf})
    if not solids:
        raise StepError("ไฟล์ STEP นี้ไม่มีชิ้นงานทึบหรือผิวที่อ่านได้ — ใน ZW3D ให้ส่งออกเป็น STEP แบบ Solid")
    return {"solids": solids, "unit": unit, "products": len(PROD)}
