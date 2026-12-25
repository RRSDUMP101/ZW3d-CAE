"""ส่งออกโมเดลเป็นไฟล์ CalculiX (.inp) — เปิดใน PrePoMax หรือรันด้วย ccx เพื่อตรวจผลซ้ำด้วยตัวแก้อีกตัว

* แผ่น → S4 พร้อม *SHELL SECTION
* คาน → B31 หนึ่งตัวต่อสี่เหลี่ยมหนึ่งชิ้นของหน้าตัด (*BEAM SECTION, SECTION=RECT พร้อม OFFSET)
  CalculiX มีหน้าตัดสำเร็จแค่สี่เหลี่ยมกับวงรี หน้าตัดกล่อง ราง ตัวยู จึงประกอบจากแผ่นสี่เหลี่ยมหลายชิ้น
* ตัวต่อแข็งเกร็ง → B31 หน้าตัดตัน · ก้านปลายหมุน → T3D2
* สปริงแกนเดียวของชุดจุดรองรับที่ส่งออก → SPRING1 (ต่อพื้นดิน เช่น จุดยึดแชสซียืดหยุ่น) / SPRING2 (ระหว่างสองจุด เช่น แผ่นพื้นวางบนคาน)
* โหลดของกรณีที่เลือกส่งออกเป็นแรงที่จุดต่อ (*CLOAD) ชุดเดียวกับที่ตัวแก้ RRS ใช้ ผลจึงเทียบกันได้ตรง ๆ

หน่วย มม. · นิวตัน · MPa · ตัน
"""
from __future__ import annotations

import os
import re

import numpy as np

from . import elements as el
from . import solver
from .model import Model

BOX_SECTION = False       # หน้าตัด BOX สำเร็จรูปของ CalculiX (ทดลอง) — ccx 2.21 ไม่สนใจ OFFSET ของ BOX จึงใช้ได้เฉพาะคานที่ไม่เยื้องศูนย์
RIGID_SIDE = 120.0       # ด้านของหน้าตัดตันที่ใช้แทนตัวต่อแข็งเกร็ง
STRUT_AREA = 2000.0


def run_env(base: dict | None = None) -> dict:
    """ตัวแปรสภาพแวดล้อมสำหรับเรียกโปรแกรม ccx (รุ่น 2.75): ให้ตัวแก้สมการของ CalculiX ใช้เธรดเดียว

    CalculiX 2.21 ที่ตัวแก้สมการรันหลายเธรดให้ผลผิดเป็นครั้งคราวกับไฟล์ .inp เดียวกัน — วัดบนเครื่องทดสอบลินุกซ์ 4 เธรด
    เทียบทุกตัวเลขในไฟล์ .dat กับผลเธรดเดียว: แผ่น 64 เอลิเมนต์ ผิด 2 จาก 250 รอบ · 256 เอลิเมนต์ 2 จาก 150 ·
    1,024 เอลิเมนต์ 5 จาก 100 · 3,136 เอลิเมนต์ 3 จาก 40 (ค่าที่ผิดต่างได้หลายเท่า ไม่ใช่แค่ทศนิยมท้าย ๆ)
    ตั้ง CCX_NPROC_EQUATION_SOLVER=1 (ส่วนประกอบเมทริกซ์และคำนวณความเค้นยังใช้หลายเธรดตาม OMP_NUM_THREADS):
    ถูกทั้ง 250 + 100 + 40 รอบ และช้าลงไม่ถึง 30 % ที่ 3,136 เอลิเมนต์ (6.0 เทียบ 4.7 วินาที · เธรดเดียวล้วน 6.6 วินาที)
    ไม่ทับค่าที่ผู้ใช้ตั้งตัวแปรนี้ไว้เอง (เช่น ตัวแก้ชนิดอื่นที่ผู้ใช้ทดสอบแล้ว)"""
    env = dict(os.environ if base is None else base)
    env.setdefault("CCX_NPROC_EQUATION_SOLVER", "1")
    return env


def _name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", text)[:60] or "X"


def _lines(ids, per=12):
    ids = list(ids)
    return "\n".join(", ".join(str(i) for i in ids[k:k + per]) for k in range(0, len(ids), per))


def to_inp(m: Model, case_name: str, title: str = "RRS FEA", quadratic: bool = True,
           shell_print: tuple = (), shell_ids: dict | None = None, open_springs: set | None = None) -> str:
    """ข้อความไฟล์ .inp ของกรณีโหลดหนึ่งกรณี (จุดรองรับและแรงของกรณีนั้น)

    quadratic=True ใช้เอลิเมนต์กำลังสอง S8R / B32R (เพิ่มจุดกึ่งกลางขอบ) ซึ่งเป็นชนิดที่ CalculiX แนะนำ
    เอลิเมนต์เชิงเส้น S4 ของ CalculiX แข็งเกินจริงมากเมื่อ Mesh หยาบ
    shell_print = กลุ่มแผ่น (เช่น ("floor",)) ที่ให้ ccx พิมพ์ความเค้นที่จุดอินทิเกรตลงไฟล์ .dat (ใช้เทียบความเค้น)
    shell_ids = dict ที่จะเติม {เลขเอลิเมนต์ ccx: ลำดับแผ่นในโมเดล}
    open_springs = ลำดับสปริงของผิวสัมผัสที่แยกออกในกรณีนี้ (รุ่น 2.32) — ไม่เขียนลงไฟล์ เพราะไม่ส่งแรง
    ไม่ส่งมา = หาเองด้วยการแก้โมเดลกรณีนี้ (โมเดลที่ส่งให้ CalculiX เป็นเชิงเส้น ใช้สถานะผิวสัมผัสที่ RRS FEA หาได้)
    """
    lc = next((c for c in m.cases if c.name == case_name), None)
    if lc is None:
        raise ValueError(f"ไม่พบกรณีโหลด '{case_name}'")
    X = m.coords
    asm = solver._assemble(m, plain=True)      # ไฟล์ CalculiX ไม่มีองศาอิสระภายในของคาน (2.77) — แรงที่จุดต่อคิดแบบคานยึดแข็งกับจุดต่อ
    F, _ = solver._load_vector(m, asm, lc)
    out = ["*HEADING", f"{_name(title)} - case {_name(case_name)} - exported from RRS FEA (mm, N, MPa, t)",
           "*NODE, NSET=Nall"]
    out += [f"{i + 1}, {x:.6g}, {y:.6g}, {z:.6g}" for i, (x, y, z) in enumerate(X)]
    node_at = len(out)                 # จุดกึ่งกลางขอบของเอลิเมนต์กำลังสองแทรกต่อจากตรงนี้
    mids: dict[tuple, int] = {}
    mid_lines: list[str] = []

    def mid(a: int, b: int) -> int:
        key = (a, b) if a < b else (b, a)
        i = mids.get(key)
        if i is None:
            i = mids[key] = len(X) + len(mids) + 1
            c = (X[a] + X[b]) / 2
            mid_lines.append(f"{i}, {c[0]:.6g}, {c[1]:.6g}, {c[2]:.6g}")
        return i

    def beam_nodes(b) -> str:
        return f"{b.n1 + 1}, {mid(b.n1, b.n2)}, {b.n2 + 1}" if quadratic else f"{b.n1 + 1}, {b.n2 + 1}"

    s_type, b_type, t_type = ("S8R", "B32R", "T3D3") if quadratic else ("S4", "B31", "T3D2")

    eid = 0
    sections: list[str] = []
    mats: dict[str, dict] = {}

    # แผ่น: ชุดเอลิเมนต์ต่อกลุ่ม × ความหนา × วัสดุ
    shells: dict[tuple, list] = {}
    for k, s in enumerate(m.shells):
        shells.setdefault((s.group, s.t, s.mat["name"], s.mat["E"]), []).append((k, s))
        mats[f'{s.mat["name"]}_E{s.mat["E"]:.0f}'] = s.mat
    printed: list[str] = []
    for (group, t, mat, E), items in shells.items():
        name = _name(f"S_{group}_t{t:g}")
        if group in shell_print and name not in printed:
            printed.append(name)
        out.append(f"*ELEMENT, TYPE={s_type}, ELSET={name}")
        for k, s in items:
            eid += 1
            if shell_ids is not None:
                shell_ids[eid] = k
            q = s.nodes
            extra = [mid(q[k], q[(k + 1) % 4]) for k in range(4)] if quadratic else []
            out.append(f"{eid}, " + ", ".join(str(n) for n in [n + 1 for n in q] + extra))
        sections.append(f"*SHELL SECTION, ELSET={name}, MATERIAL={_name(mat)}_E{E:.0f}\n{t:g}")

    # คาน: แยกชุดตามหน้าตัด ทิศ และระยะเยื้อง แล้วแตกเป็นชิ้นสี่เหลี่ยม
    beams: dict[tuple, list] = {}
    shapes: dict = {}                       # id(หน้าตัด) → (หน้าตัด, ตำแหน่งชิ้นสี่เหลี่ยม) — ชิ้นคู่ฝั่งขวาชื่อเดียวกันแต่กลับด้าน (2.73)
    for k, b in enumerate(m.beams):
        R, _L = el.beam_axes(X[b.n1] + np.asarray(b.off), X[b.n2] + np.asarray(b.off), b.up)
        if id(b.sec) not in shapes:
            shapes[id(b.sec)] = (b.sec, tuple(tuple(round(float(v), 3) + 0.0 for v in q) for q in b.sec.parts))
        key = (b.group, (b.sec.name, shapes[id(b.sec)][1]), b.mat["name"], b.mat["E"], tuple(np.round(R[1:].ravel(), 4)),
               tuple(np.round(b.off, 3)), b.rigid, b.sec.kind == "link" and b.sec.name == "strut")
        beams.setdefault(key, []).append((k, b, R))
        # CalculiX ขยายคานเป็นก้อนตันและยึดหน้าตัดแข็งเกร็งที่ทุกจุดต่อ (knot) หน้าตัดจึงหดตัวด้านข้างไม่ได้
        # ถ้าใช้ ν จริง คานจะแข็งเกิน 1.35 เท่า — วัสดุของคานจึงใช้ ν = 0 แต่คงค่า G จริงไว้
        # (ENGINEERING CONSTANTS วางแกนวัสดุตามแนวคาน) ให้ทั้งความแข็งดัด ตามแนว เฉือน และบิดถูกต้อง
        mats[f'{b.mat["name"]}_E{b.mat["E"]:.0f}_BEAM'] = dict(b.mat, beam=True)
    count = 0
    for (group, _sec, mat, E, _r, off, rigid, strut), items in beams.items():
        b0, R = items[0][1], items[0][2]
        y, z = R[1], R[2]                      # แกนกว้างและแกนลึกของหน้าตัด (แกนรวม)
        matname = f"{_name(mat)}_E{E:.0f}_BEAM"
        if strut:
            count += 1
            name = _name(f"T_{group}_{count}")
            out.append(f"*ELEMENT, TYPE={t_type}, ELSET={name}")
            for _k, b, _R in items:
                eid += 1
                out.append(f"{eid}, {beam_nodes(b)}")
            sections.append(f"*SOLID SECTION, ELSET={name}, MATERIAL={matname}\n{STRUT_AREA:g}")
            continue
        parts = [(RIGID_SIDE, RIGID_SIDE, 0.0, 0.0)] if rigid else b0.sec.parts
        oy, oz = float(np.dot(off, y)), float(np.dot(off, z))
        count += 1
        ori = f"OR{count}"
        x = R[0]
        sections.append(f"*ORIENTATION, NAME={ori}, SYSTEM=RECTANGULAR\n"
                        f"{x[0]:.6g}, {x[1]:.6g}, {x[2]:.6g}, {y[0]:.6g}, {y[1]:.6g}, {y[2]:.6g}")
        if quadratic and not rigid and b0.sec.kind == "box" and BOX_SECTION and abs(oy) < 1e-6 and abs(oz) < 1e-6:
            dm = b0.sec.dims
            hh, bb, tt = (dm["b"], dm["h"], dm["t"]) if dm.get("rot") else (dm["h"], dm["b"], dm["t"])
            name = _name(f"B_{group}_{count}")
            out.append(f"*ELEMENT, TYPE={b_type}, ELSET={name}")
            for _k, b, _R in items:
                eid += 1
                out.append(f"{eid}, {beam_nodes(b)}")
            sections.append(
                f"*BEAM SECTION, ELSET={name}, MATERIAL={matname}, SECTION=BOX, ORIENTATION={ori}, "
                f"OFFSET1=0, OFFSET2=0\n"
                f"{hh:.6g}, {bb:.6g}, {tt:.6g}, {tt:.6g}, {tt:.6g}, {tt:.6g}\n{z[0]:.6g}, {z[1]:.6g}, {z[2]:.6g}")
            continue
        for (w, d, cy, cz) in parts:
            count += 1
            name = _name(f"B_{group}_{count}")
            out.append(f"*ELEMENT, TYPE={b_type}, ELSET={name}")
            for _k, b, _R in items:
                eid += 1
                out.append(f"{eid}, {beam_nodes(b)}")
            # ทิศ 1 = แกนลึก (z ของหน้าตัด) ความหนา d · ทิศ 2 = t × n1 = -y ความหนา w
            # OFFSET ของ ccx คือระยะจากศูนย์หน้าตัดไปถึงแกนเอลิเมนต์ (จุดต่อ) หารด้วยความหนา จึงเป็นค่าลบของระยะเยื้อง
            # ของศูนย์ชิ้นจากจุดต่อ — เครื่องหมายผิดแล้วคานใต้พื้นจะไปอยู่เหนือพื้น (ตรวจด้วยแรงตามแนวที่ปลายคานยื่น)
            sections.append(
                f"*BEAM SECTION, ELSET={name}, MATERIAL={matname}, SECTION=RECT, ORIENTATION={ori}, "
                f"OFFSET1={-(oz + cz) / d:.6g}, OFFSET2={(oy + cy) / w:.6g}\n"
                f"{d:.6g}, {w:.6g}\n{z[0]:.6g}, {z[1]:.6g}, {z[2]:.6g}")

    # สปริงที่ทำงานในชุดจุดรองรับของกรณีนี้ (2.12): แยกชุดตามชนิด องศาอิสระ และค่า k
    spr: dict[tuple, list] = {}
    if open_springs is None and m.contacts:
        open_springs = solver.contact_open(m, case_name)
    for i_sp, (node, dof, k, _sup, other) in enumerate(m.springs):
        if (_sup is not None and _sup != lc.support) or (open_springs and i_sp in open_springs):
            continue
        spr.setdefault((other is None, dof, k), []).append((node, other))
    for (ground, dof, k), items in spr.items():
        count += 1
        name = _name(f"K_{count}")
        out.append(f"*ELEMENT, TYPE={'SPRING1' if ground else 'SPRING2'}, ELSET={name}")
        for node, other in items:
            eid += 1
            out.append(f"{eid}, {node + 1}" + ("" if ground else f", {other + 1}"))
        sections.append(f"*SPRING, ELSET={name}\n{dof + 1}" + ("" if ground else f", {dof + 1}") + f"\n{k:.6f}")      # ccx 2.21 อ่านค่าที่ไม่มีจุดทศนิยมหรือมี e+ ไม่ได้

    out[node_at:node_at] = mid_lines
    out.append("*NSET, NSET=Ncorner, GENERATE")
    out.append(f"1, {len(X)}, 1")
    for name, mt in mats.items():
        out.append(f"*MATERIAL, NAME={_name(name)}")
        if mt.get("beam"):
            E, G = mt["E"], mt["E"] / (2 * (1 + mt["nu"]))
            out += ["*ELASTIC, TYPE=ENGINEERING CONSTANTS", f"{E:.6g}, {E:.6g}, {E:.6g}, 0, 0, 0, {G:.6g}, {G:.6g},",
                    f"{G:.6g}"]
        else:
            out += ["*ELASTIC", f"{mt['E']:.6g}, {mt['nu']:.4g}"]
        out += ["*DENSITY", f"{mt['rho']:.6g}"]
    out += sections

    sup = m.supports.get(lc.support, {})
    out.append("*NSET, NSET=Nsupport")
    out.append(_lines(sorted(n + 1 for n in sup)))
    out.append("*BOUNDARY")
    for n in sorted(sup):
        for d in sorted(sup[n]):
            out.append(f"{n + 1}, {d + 1}, {d + 1}")
    for (a, b), i in mids.items():          # จุดกึ่งกลางขอบที่ปลายทั้งสองถูกยึด ต้องยึดด้วย
        for d in sorted(sup.get(a, set()) & sup.get(b, set())):
            out.append(f"{i}, {d + 1}, {d + 1}")
    if printed:
        out += ["*ELSET, ELSET=Eprint", _lines(printed, 4)]
    out += ["*STEP", "*STATIC", "*CLOAD"]
    Fn = F.reshape(-1, 6)
    for n in range(len(X)):
        for d in range(6):
            if abs(Fn[n, d]) > 1e-9:
                out.append(f"{n + 1}, {d + 1}, {Fn[n, d]:.8g}")
    out += ["*NODE FILE", "U, RF", "*EL FILE", "S",
            "*NODE PRINT, NSET=Ncorner", "U", "*NODE PRINT, NSET=Nsupport, TOTALS=YES", "RF"]
    if printed:
        out += ["*EL PRINT, ELSET=Eprint", "S"]
    out += ["*END STEP", ""]
    return "\n".join(out)


def read_stress(text: str) -> dict:
    """ความเค้นที่จุดอินทิเกรตจาก *EL PRINT S ในไฟล์ .dat: {เลขเอลิเมนต์: [[sxx, syy, szz, sxy, sxz, syz], ...]}
    แผ่น S8R ที่ ccx ขยายเป็นก้อน C3D20R มี 8 จุด: 4 จุดแรกอยู่ผิวหนึ่ง 4 จุดหลังอยู่อีกผิว (±0.577 ของครึ่งความหนา)"""
    out: dict[int, list] = {}
    on = False
    for line in text.splitlines():
        low = line.lower().strip()
        if low.startswith("stresses"):
            on = True
            continue
        if not low:
            continue
        if any(w in low for w in ("displacements", "forces", "total", "strains")):
            on = False
            continue
        if on:
            p = line.split()
            if len(p) == 9 and not p[8][0].isdigit() and p[8][0] != "-":     # ccx 2.21 ต่อท้ายชื่อเอลิเมนต์ (_shell_…)
                p = p[:8]
            if len(p) != 8:
                continue
            try:
                v = [float(x) for x in p]
            except ValueError:
                continue
            out.setdefault(int(v[0]), []).append(v[2:])
    return out


def shell_surface_vm(pts: list) -> float:
    """ฟอนมิสเซสสูงสุดที่ผิวบน/ล่างของแผ่นหนึ่งแผ่น จากความเค้น 8 จุดของ ccx
    ขยายเชิงเส้นจากจุดอินทิเกรต (±1/√3 ของครึ่งความหนา) ไปที่ผิว — เทียบได้กับค่าที่ผิว ณ จุดเกาส์ในแนวระนาบของ RRS"""
    if len(pts) < 8:
        return float("nan")
    a = np.asarray(pts[:8], float)
    lo, hi = a[:4], a[4:]
    mid, half = (lo + hi) / 2, (hi - lo) / 2 * np.sqrt(3.0)
    best = 0.0
    for s in (mid + half, mid - half):
        sx, sy, sz, txy, txz, tyz = s.T
        vm = np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (txy ** 2 + txz ** 2 + tyz ** 2))
        best = max(best, float(vm.max()))
    return best


def read_dat(text: str) -> dict:
    """อ่านไฟล์ .dat ของ ccx: การเคลื่อนตัวของจุดต่อ และแรงปฏิกิริยา"""
    u, rf, total = {}, {}, None
    mode = None
    for line in text.splitlines():
        low = line.lower()
        if "displacements" in low:
            mode = "u"
        elif "total force" in low:
            mode = "t"
        elif "forces" in low:
            mode = "rf"
        else:
            p = line.split()
            try:
                vals = [float(v) for v in p]
            except ValueError:
                continue
            if mode == "u" and len(p) == 4:
                u[int(vals[0]) - 1] = vals[1:]
            elif mode == "rf" and len(p) == 4:
                rf[int(vals[0]) - 1] = vals[1:]
            elif mode == "t" and len(p) == 3:
                total = vals
    return {"u": u, "rf": rf, "total": total}
