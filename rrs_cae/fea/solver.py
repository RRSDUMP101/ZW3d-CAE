"""ตัวแก้สถิตเชิงเส้น K·u = F

ประกอบเมทริกซ์ความแข็งจากคานและแผ่น เรียงจุดต่อเป็นชั้น (level structure) ให้เมทริกซ์เป็น
บล็อกสามแนวทแยง แล้วแก้ตรงทีละบล็อกด้วย numpy — ไม่ต้องใช้ไลบรารีเมทริกซ์เบาบาง
กรณีโหลดที่ใช้จุดรองรับชุดเดียวกันแก้พร้อมกันในการแยกตัวประกอบครั้งเดียว
"""
from __future__ import annotations

import os

import numpy as np

from . import cancel
from . import elements as el
from . import warp as wp
from .model import Model


class Unstable(Exception):
    """โมเดลไม่มั่นคง (จุดรองรับไม่พอ หรือมีชิ้นส่วนหลุดลอย)"""


# ------------------------------------------------------------------ ประกอบ
def _beam_inner(b, plain: bool) -> tuple:
    """องศาอิสระภายในของคานท่อนนี้ (รุ่น 2.77): (own ปลาย 1, own ปลาย 2, ค่าการบิดงอของหน้าตัด หรือ None)

    plain=True หรือปิดสวิตช์ (elements.LEG_FLEX / WARPING) หรือคานไม่มีเลขชิ้น = ไม่มี — ประกอบแบบรุ่น 2.75 ทุกประการ
    """
    if plain or b.rigid or getattr(b, "mem", -1) < 0:
        return 0, 0, None
    o1, o2 = (int(v) for v in b.own) if el.LEG_FLEX else (0, 0)
    if not b.kth > 0:                              # ไม่มีสปริงยึดมุมบิดของคานเอง = กลไกหมุนอิสระ: ไม่ปล่อยมุมบิด
        o1, o2 = o1 & ~1, o2 & ~1
    return o1, o2, (wp.props(b.sec) if el.WARPING and b.warp else None)


def _assemble(m: Model, plain: bool = False) -> dict:
    """plain=True: ไม่ใช้องศาอิสระภายในของคาน (ใช้ตอนส่งออกให้ตัวแก้อื่นซึ่งไม่มีองศาอิสระเหล่านี้)"""
    X = m.coords
    nn = len(X)
    rows, cols, vals = [], [], []
    ghosts: dict = {}                              # (เลขชิ้น, จุดต่อ) → เลขจุดภายใน (ต่อท้ายจุดต่อจริง) ช่อง 0 = φ · 1 = ψz · 2 = χ · 3 = ψy

    def inner(mem: int, node: int, slot: int) -> int:
        g = ghosts.get((mem, node))
        if g is None:
            g = ghosts[(mem, node)] = nn + len(ghosts)
        return 6 * g + slot

    # คาน
    bdata = []
    bsc: list = []
    bwarp: list = []
    btw: list = []
    for b in m.beams:
        R, L = el.beam_axes(X[b.n1] + np.asarray(b.off), X[b.n2] + np.asarray(b.off), b.up)
        E = b.mat["E"]
        G = E / (2 * (1 + b.mat["nu"]))
        s = b.sec
        Kl = el.beam_k_local(L, E, G, s.A, s.Iy, s.Iz, s.J, s.Asy, s.Asz, getattr(s, "Iyz", 0.0))
        T = el.beam_transform(R, b.off, b.off)
        # ศูนย์เฉือนไม่อยู่ที่ศูนย์ถ่วง (ราง/C และเหล็กฉาก ที่ผู้สร้างโมเดลกำหนด Beam.sc — รุ่น 2.75): การแอ่นจากแรงเฉือนและการบิด
        # อ้างแกนผ่านศูนย์เฉือน T จึงพาค่าที่จุดต่อไปเป็น (u ที่ศูนย์ถ่วง · v, w ที่ศูนย์เฉือน · มุมหมุน)
        ys, zs = getattr(b, "sc", (0.0, 0.0)) if el.SHEAR_CENTRE and not b.rigid else (0.0, 0.0)
        if ys or zs:
            T = el.beam_sc(ys, zs) @ T
            bsc.append(el.beam_sc(-ys, -zs).T)          # S⁻ᵀ: แรงที่ศูนย์ถ่วง (น้ำหนักตัวเอง แรงแผ่) → แรงในพิกัดเดียวกับ T
        else:
            bsc.append(None)
        dofs = np.r_[6 * b.n1 + np.arange(6), 6 * b.n2 + np.arange(6)]
        o1, o2, wprop = _beam_inner(b, plain)
        bwarp.append(None)
        btw.append(None)
        jt = tuple(getattr(b, "jt", ())) if (o1 | o2) & 1 else ()
        if jt:                                     # ความแข็งบิด St-Venant ส่วนที่ตามมุมบิดของคานเอง (ส่วนที่เหลือเติมด้านล่าง)
            Kl = el.beam_k_local(L, E, G, s.A, s.Iy, s.Iz, jt[2], s.Asy, s.Asz, getattr(s, "Iyz", 0.0))
        if o1 or o2 or wprop:
            # มุมหมุนที่คานใช้ = มุมหมุนของจุดต่อ โดยส่วนรอบแกนคาน (บิต 1) รอบแกน z ของหน้าตัด (บิต 2) และรอบแกน y ของหน้าตัด (บิต 4)
            # แทนด้วยค่าของคานเอง:  θ_คาน = (I − ex·exᵀ − ez·ezᵀ − ey·eyᵀ)·θ_จุดต่อ + ex·φ + ez·ψz + ey·ψy
            #   → คอลัมน์ของ θ ใน T ถูกฉาย และเพิ่มคอลัมน์ของ φ, ψz, ψy
            # (มุมหมุนของหน้าตัดตามทฤษฎีคานอ้างที่ศูนย์เฉือน ≠ ความลาดของแนวที่เชื่อมกับพื้นเมื่ออัตราบิด φ′ ≠ 0 — ผูกไว้ = ฝืนให้เฉือน)
            # สปริงของเอว/ขาตั้ง: ½·(kth·L/2)·(φ − ex·θ_จุดต่อ)² ต่อปลาย (รวมเป็นก้อนที่ปลาย)
            ex, ey, ez = (np.asarray(R[k], float) for k in (0, 1, 2))
            T = T.copy()
            add_cols, add_dofs, ties = [], [], []
            for e, (o, node) in enumerate(((o1, b.n1), (o2, b.n2))):
                C = T[:, 6 * e + 3:6 * e + 6].copy()
                P = np.eye(3)
                if o & 1:
                    P -= np.outer(ex, ex)
                    add_cols.append(C @ ex)
                    add_dofs.append(inner(b.mem, node, 0))
                    ties.append((e, 12 + len(add_cols) - 1))
                if o & 2:
                    P -= np.outer(ez, ez)
                    add_cols.append(C @ ez)
                    add_dofs.append(inner(b.mem, node, 1))
                if o & 4:
                    P -= np.outer(ey, ey)
                    add_cols.append(C @ ey)
                    add_dofs.append(inner(b.mem, node, 3))
                T[:, 6 * e + 3:6 * e + 6] = C @ P
            if add_cols:
                T = np.hstack([T, np.column_stack(add_cols)])
            if wprop:
                # การบิดงอ: χ = dφ/dx ที่ปลายทั้งสอง (ใช้ร่วมกันตลอดชิ้น) · จุดต่อเกาะที่จุดซึ่ง ω = om → u ที่ศูนย์ถ่วง += om·χ
                nc = T.shape[1]
                T14 = np.zeros((14, nc + 2))
                T14[:12, :nc] = T
                T14[12, nc], T14[13, nc + 1] = 1.0, 1.0
                T14[0, nc], T14[6, nc + 1] = b.om, b.om
                T = T14
                add_dofs += [inner(b.mem, b.n1, 2), inner(b.mem, b.n2, 2)]
                GJ, ECw = G * (jt[2] if jt else s.J), E * wprop["Cw"]
                Kl = el.beam_k14(Kl, L, GJ, ECw)
                bwarp[-1] = (GJ, L * L * el.warp_fem(L, GJ, ECw), wprop)
            dofs = np.r_[dofs, np.array(add_dofs, int)]
            Kg = T.T @ Kl @ T
            for e, col in ties:
                g = np.zeros(len(dofs))
                g[col] = 1.0
                g[6 * e + 3:6 * e + 6] = -ex
                Kg += 0.5 * b.kth * L * np.outer(g, g)
            if jt:
                # การบิด St-Venant ของหน้าตัดที่เอว/ขาตั้งงอได้: ชิ้นที่ติดกับพื้น (ปีกบน โคนเอว) บิดตามมุมหมุนของจุดต่อ θ
                # ชิ้นด้านล่างบิดตามมุมบิดของคาน φ → ½·G/L·[Jθθ·Δθ² + 2·Jθφ·Δθ·Δφ + Jφφ·Δφ²]  (Jφφ อยู่ใน Kl แล้ว)
                gt = np.zeros(len(dofs))
                gt[3:6], gt[9:12] = -ex, ex
                gp = np.zeros(len(dofs))
                done = set()
                for e, col in ties:
                    gp[col] = 1.0 if e else -1.0
                    done.add(e)
                for e in (0, 1):
                    if e not in done:              # ปลายที่มุมบิดผูกกับจุดต่อ: φ = ex·θ
                        gp[6 * e + 3:6 * e + 6] += ex if e else -ex
                Kg += G / L * (jt[0] * np.outer(gt, gt) + jt[1] * (np.outer(gt, gp) + np.outer(gp, gt)))
                btw[-1] = (gt / L, G * s.J)
        else:
            Kg = T.T @ Kl @ T
        nd = len(dofs)
        rows.append(np.repeat(dofs, nd))
        cols.append(np.tile(dofs, nd))
        vals.append(Kg.ravel())
        bdata.append((R, L, Kl, T, dofs))

    # รอยต่อที่ชิ้นหนึ่งเชื่อมชนเอว/ขาตั้งของอีกชิ้น (รุ่น 2.77): ½·k·(a·θ_หน้าตัด a − a·θ_หน้าตัด b)²  โดย a = แกนของคาน b
    # มุมหมุนของหน้าตัด = มุมหมุนของจุดต่อ ยกเว้นส่วนที่เป็นของคานเอง (Beam.own) ซึ่งใช้ค่าขององศาอิสระภายใน
    if not plain and el.LEG_FLEX:
        def sect_rot(i: int, node: int, a):
            b = m.beams[i]
            o = _beam_inner(b, plain)[0 if b.n1 == node else 1]
            c, gh = np.array(a, float), []
            for bit, ax, slot in ((1, 0, 0), (2, 2, 1), (4, 1, 3)):
                if o & bit:
                    e = np.asarray(bdata[i][0][ax], float)
                    c = c - float(a @ e) * e
                    gh.append((inner(b.mem, node, slot), float(a @ e)))
            return c, gh

        for node, ia, ib, k in getattr(m, "joints", ()):
            a = np.asarray(bdata[ib][0][0], float)
            ca, ga = sect_rot(ia, node, a)
            cb, gb = sect_rot(ib, node, a)
            dj = np.array([6 * node + 3, 6 * node + 4, 6 * node + 5] + [d for d, _ in ga] + [d for d, _ in gb], int)
            g = np.r_[ca - cb, [v for _, v in ga], [-v for _, v in gb]]
            rows.append(np.repeat(dj, len(dj)))
            cols.append(np.tile(dj, len(dj)))
            vals.append((float(k) * np.outer(g, g)).ravel())

    # แผ่น — เอลิเมนต์ที่รูปร่าง ทิศ ความหนา และวัสดุเหมือนกันใช้เมทริกซ์ชุดเดียว
    # คำนวณแกนเฉพาะที่ของทุกแผ่นพร้อมกัน แล้วจัดกลุ่มด้วยค่าที่ปัดแล้ว
    sgroups: list[dict] = []
    ns = len(m.shells)
    s_conn = np.zeros((ns, 4), int)
    s_ngp = np.zeros((ns, 4))
    s_rho_t = np.zeros(ns)
    if ns:
        s_conn = np.array([s.nodes for s in m.shells])
        thk = np.array([s.t for s in m.shells])
        Em = np.array([s.mat["E"] for s in m.shells])
        num = np.array([s.mat["nu"] for s in m.shells])
        s_rho_t = np.array([s.mat["rho"] for s in m.shells]) * thk
        P = X[s_conn]                                              # (ns,4,3)
        cen = P.mean(axis=1)
        nrm = np.cross(P[:, 2] - P[:, 0], P[:, 3] - P[:, 1])
        nrm /= np.linalg.norm(nrm, axis=1)[:, None]
        e1 = P[:, 1] + P[:, 2] - P[:, 0] - P[:, 3]
        e1 -= (e1 * nrm).sum(axis=1)[:, None] * nrm
        e1 /= np.linalg.norm(e1, axis=1)[:, None]
        e2 = np.cross(nrm, e1)
        Rall = np.stack([e1, e2, nrm], axis=1)                     # (ns,3,3) แถว = e1, e2, n
        xy = np.einsum("sij,skj->ski", Rall, P - cen[:, None, :])[:, :, :2]
        key = np.hstack([np.round(xy.reshape(ns, 8), 4), np.round(Rall.reshape(ns, 9), 6),
                         thk[:, None], Em[:, None], num[:, None]]) + 0.0
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = np.asarray(inv).ravel()
        order = np.argsort(inv, kind="stable")
        bounds = np.flatnonzero(np.diff(inv[order])) + 1
        for idx in np.split(order, bounds):
            i0 = int(idx[0])
            loc = el.shell_k_local(xy[i0], float(Em[i0]), float(num[i0]), float(thk[i0]))
            T = el.shell_transform(Rall[i0])
            dofs = (6 * s_conn[idx][:, :, None] + np.arange(6)[None, None, :]).reshape(len(idx), 24)
            g = {"loc": loc, "T": T, "Kg": T.T @ loc["K"] @ T, "R": Rall[i0], "t": float(thk[i0]),
                 "E": float(Em[i0]), "nu": float(num[i0]), "idx": idx, "dofs": dofs}
            sgroups.append(g)
            s_ngp[idx] = loc["ngp"]
            rows.append(np.repeat(dofs, 24, axis=1).ravel())
            cols.append(np.tile(dofs, (1, 24)).ravel())
            vals.append(np.tile(g["Kg"].ravel(), len(idx)))

    for sp in m.springs:
        if sp[3] is None:                          # สปริงที่ทำงานทุกชุดจุดรองรับ · ที่ทำงานเฉพาะชุดเติมตอนแก้ (solve)
            r_, c_, v_ = _spring_rcv(sp)
            rows.append(r_)
            cols.append(c_)
            vals.append(v_)

    if not rows:
        raise ValueError("โมเดลไม่มีเอลิเมนต์")
    # จุดภายในของคานอยู่ตำแหน่งเดียวกับจุดต่อของมัน (ใช้เรียงชั้นของตัวแก้) — nn รวมจุดภายใน · nn0 = จุดต่อจริงของโมเดล
    Xall = np.vstack([X, X[[node for (_mem, node) in ghosts]]]) if ghosts else X
    return {"nn": nn + len(ghosts), "nn0": nn, "X": Xall, "ghosts": ghosts, "beam_warp": bwarp, "beam_tw": btw,
            "rows": np.concatenate(rows), "cols": np.concatenate(cols),
            "vals": np.concatenate(vals), "beams": bdata, "beam_sc": bsc, "sgroups": sgroups,
            "s_conn": s_conn, "s_ngp": s_ngp, "s_rho_t": s_rho_t,
            "stopo": _shell_topology(m, X)}


def _spring_rcv(sp) -> tuple:
    """แถว คอลัมน์ ค่า ของสปริงแกนเดียว: ต่อพื้นดิน = k ที่แนวทแยง · ต่อสองจุด = [[k, -k], [-k, k]]"""
    node, dof, k, _sup, other = sp
    a = 6 * node + dof
    if other is None:
        return np.array([a]), np.array([a]), np.array([k])
    b = 6 * other + dof
    return np.array([a, a, b, b]), np.array([a, b, a, b]), np.array([k, -k, -k, k])


def _with_springs(asm: dict, springs: list) -> dict:
    """เมทริกซ์ความแข็งของชุดจุดรองรับหนึ่ง: ของทั้งโมเดล + สปริงที่ทำงานเฉพาะชุดนี้"""
    own = [sp for sp in springs if sp[3] is not None]
    if not own:
        return asm
    parts = [_spring_rcv(sp) for sp in own]
    return dict(asm, rows=np.concatenate([asm["rows"]] + [p[0] for p in parts]),
                cols=np.concatenate([asm["cols"]] + [p[1] for p in parts]),
                vals=np.concatenate([asm["vals"]] + [p[2] for p in parts]))


def _shell_topology(m: Model, X: np.ndarray) -> dict:
    """ต่อกลุ่มแผ่น: รายการเอลิเมนต์ และสามจุดต่อเรียงแนวเดียวกัน (n, a, b) สำหรับขยายค่าความเค้น"""
    out = {}
    kink = {b.n1 for b in m.beams} | {b.n2 for b in m.beams}
    for sup in m.supports.values():
        kink |= set(sup)
    by_group: dict[str, list] = {}
    for i, s in enumerate(m.shells):
        by_group.setdefault(s.group, []).append(i)
    for gname, ids in by_group.items():
        conn = np.array([m.shells[i].nodes for i in ids])
        nbr: dict[int, set] = {}
        for q in conn:
            for k in range(4):
                a, b = int(q[k]), int(q[(k + 1) % 4])
                nbr.setdefault(a, set()).add(b)
                nbr.setdefault(b, set()).add(a)
        # ขยายค่าเฉพาะจุดต่อที่ความเค้นหักมุม: แนวคาน จุดรองรับ และขอบของแผ่น
        count = np.bincount(conn.ravel(), minlength=len(X))
        tn, ta, tb, tr = [], [], [], []
        for n, around in nbr.items():
            if n not in kink and count[n] >= 4:
                continue
            for a in around:
                d1 = X[a] - X[n]
                l1 = np.linalg.norm(d1)
                for b in nbr[a]:
                    if b == n:
                        continue
                    d2 = X[b] - X[a]
                    l2 = np.linalg.norm(d2)
                    if np.dot(d1, d2) > 0.999 * l1 * l2:
                        tn.append(n); ta.append(a); tb.append(b); tr.append(l1 / l2)
                        break
        out[gname] = {"idx": np.asarray(ids), "conn": conn, "n": np.asarray(tn, int),
                      "a": np.asarray(ta, int), "b": np.asarray(tb, int), "ratio": np.asarray(tr)}
    return out


def _load_vector(m: Model, asm: dict, lc) -> tuple[np.ndarray, list]:
    """เวกเตอร์แรงของกรณีโหลด และแรงเทียบเท่าของคานแต่ละตัว (ใช้ถอดแรงภายใน)"""
    X = m.coords
    F = np.zeros(6 * asm["nn"])
    beam_eq = [None] * len(m.beams)

    def add_beam(i, w_global):
        R, L, _Kl, T, dofs = asm["beams"][i]
        f_loc = el.beam_udl_local(L, R @ np.asarray(w_global, float))      # แรงแผ่กระทำที่ศูนย์ถ่วงหน้าตัด
        if asm["beam_sc"][i] is not None:              # ศูนย์เฉือนเยื้องจากศูนย์ถ่วง: แรงที่ศูนย์ถ่วงให้โมเมนต์บิดรอบศูนย์เฉือน
            f_loc = asm["beam_sc"][i] @ f_loc
        if T.shape[0] == 14:                           # คานที่คิดการบิดงอ: โมเมนต์บิดแผ่ m ให้แรงคู่กับ χ ที่ปลาย ±m·L²·c ด้วย
            f14 = np.zeros(14)
            f14[:12] = f_loc
            mt = (f_loc[3] + f_loc[9]) / L
            f14[12], f14[13] = mt * asm["beam_warp"][i][1], -mt * asm["beam_warp"][i][1]
            f_loc = f14
        F[dofs] += T.T @ f_loc
        beam_eq[i] = f_loc if beam_eq[i] is None else beam_eq[i] + f_loc

    F3 = F.reshape(-1, 6)                      # มุมมองเดียวกับ F: แถว = จุดต่อ
    conn, ngp = asm["s_conn"], asm["s_ngp"]

    def add_shells(idx, tractions):
        """แรงแผ่บนแผ่นหลายแผ่นพร้อมกัน — tractions (n,3) MPa แกนรวม"""
        np.add.at(F3, (conn[idx], slice(0, 3)), tractions[:, None, :] * ngp[idx][:, :, None])

    if lc.gravity is not None:
        a = np.asarray(lc.gravity, float)
        for i, b in enumerate(m.beams):
            if not b.rigid:
                add_beam(i, b.mat["rho"] * b.sec.A * a)
        if len(conn):
            add_shells(np.arange(len(conn)), asm["s_rho_t"][:, None] * a[None, :])
        for node, mass in m.extra_mass:
            F3[node, :3] += mass * a
    if lc.shell_traction:
        add_shells(np.array([i for i, _ in lc.shell_traction], int),
                   np.array([p for _, p in lc.shell_traction], float))
    for i, w in lc.beam_udl:
        add_beam(i, w)
    for node, f in lc.node_forces:
        F[6 * node:6 * node + 6] += np.asarray(f, float)
    return F, beam_eq


# ------------------------------------------------------------------ เรียงชั้น
def _levels(nn: int, ea: np.ndarray, eb: np.ndarray, active: np.ndarray, start: np.ndarray):
    """แบ่งจุดต่อเป็นชั้นด้วยการค้นตามกว้าง — จุดต่อในชั้น i ต่อกับชั้น i-1, i, i+1 เท่านั้น"""
    level = np.full(nn, -1)
    frontier = np.zeros(nn, bool)
    frontier[start] = True
    level[start] = 0
    k = 0
    remaining = int(active.sum()) - int(frontier.sum())
    while True:
        nxt = np.zeros(nn, bool)
        hit = frontier[ea] & (level[eb] < 0)
        nxt[eb[hit]] = True
        if not nxt.any():
            if remaining <= 0:
                break
            rest = np.flatnonzero(active & (level < 0))     # ชิ้นส่วนที่ไม่ต่อกับส่วนที่ผ่านมา
            nxt[rest[0]] = True
        k += 1
        level[nxt] = k
        remaining -= int(nxt.sum())
        frontier = nxt
    return level


def _best_levels(X, ea, eb, active):
    nn = len(X)
    best, best_cost = None, None
    act = np.flatnonzero(active)
    for axis in range(3):
        c = X[act, axis]
        start = act[c <= c.min() + 1e-6]
        lv = _levels(nn, ea, eb, active, start)
        cost = float((np.bincount(lv[act]).astype(float) ** 3).sum())
        if best_cost is None or cost < best_cost:
            best, best_cost = lv, cost
    return best


# ------------------------------------------------------------------ หน่วยความจำ
# หน่วยความจำสูงสุดจริง ≈ 1.2 × ขนาดบล็อกเมทริกซ์ (D + B + W) + 1.5 GB (ตัวโปรแกรม โมเดล และสำเนาชั่วคราวของ numpy)
# วัดจากกระบะดั้มพ์ Mesh 50/35/30/25/20: จริง 0.5/1.4/2.1/3.2/9.4 GB · ประมาณ 1.7/2.2/2.6/3.2/11.3 GB (ไม่ต่ำกว่าจริง)
MEM_SCALE, MEM_BASE = 1.2, 1.5e9
MEM_SHARE = 0.7         # ใช้ได้ไม่เกินสัดส่วนนี้ของ RAM ในเครื่อง (ที่เหลือให้ระบบและโปรแกรมอื่น)
MEM_LIMIT: float | None = None      # ไบต์ — ตั้งค่าเองได้ (ชุดทดสอบ) · None = คิดจาก RAM ของเครื่อง
LAST_NEED = 0.0                     # หน่วยความจำที่ประมาณไว้ของการแก้ครั้งล่าสุด (ไบต์)


def ram_bytes() -> float | None:
    """RAM ทั้งหมดของเครื่อง (ไบต์) — None ถ้าอ่านไม่ได้"""
    try:
        n = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        if n > 0:
            return float(n)
    except (ValueError, OSError, AttributeError):
        pass
    if os.name == "nt":
        try:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                return float(ms.ullTotalPhys)
        except (OSError, AttributeError, ImportError):
            pass
    return None


def mem_limit() -> float | None:
    if MEM_LIMIT:
        return float(MEM_LIMIT)
    env = os.environ.get("RRS_FEA_MEM_GB")
    if env:
        try:
            return float(env) * 1e9
        except ValueError:
            pass
    ram = ram_bytes()
    return ram * MEM_SHARE if ram else None


def _mem_guard(nD: float, nB: float) -> None:
    """ประมาณหน่วยความจำก่อนจองเมทริกซ์ก้อนใหญ่ — เกินที่เครื่องมี = บอกเป็นภาษาไทยแทนเครื่องค้างหรือ MemoryError"""
    global LAST_NEED
    need = 8.0 * (nD + 2.0 * nB) * MEM_SCALE + MEM_BASE
    LAST_NEED = need
    lim = mem_limit()
    if lim and need > lim:
        raise ValueError(f"Mesh ละเอียดเกินไปสำหรับเครื่องนี้: ต้องใช้หน่วยความจำราว {need / 1e9:.1f} GB "
                         f"แต่ใช้ได้ราว {lim / 1e9:.1f} GB — เพิ่มขนาด Mesh (เช่น 50 มม.) แล้วคำนวณใหม่")


# ------------------------------------------------------------------ แก้สมการ
PIVOT_TOL = 1e-9          # pivot ÷ ค่าทแยงเดิมขององศาอิสระเดียวกัน ต่ำกว่านี้ = โมเดลไม่มั่นคง (ค่าของโปรแกรมเอง)


def _solve_block(asm: dict, X, fixed: np.ndarray, F: np.ndarray) -> np.ndarray:
    """แก้ K u = F (F มีหลายคอลัมน์ได้) โดยตรึงองศาอิสระใน fixed เป็นศูนย์"""
    nn = asm["nn"]
    ndof = 6 * nn
    rows, cols, vals = asm["rows"], asm["cols"], asm["vals"]
    diag = np.bincount(rows[rows == cols], weights=vals[rows == cols], minlength=ndof)
    free = (~fixed) & (diag > 0)
    active = np.zeros(nn, bool)
    active[np.unique(rows // 6)] = True

    na, nb = rows // 6, cols // 6
    off = na != nb
    pairs = np.unique(na[off].astype(np.int64) * nn + nb[off])      # คู่จุดต่อที่เชื่อมกัน ไม่ซ้ำ
    lv = _best_levels(X, pairs // nn, pairs % nn, active)

    fd = np.flatnonzero(free)
    order = fd[np.argsort(lv[fd // 6], kind="stable")]
    blk_of = lv[order // 6]
    _, starts, counts = np.unique(blk_of, return_index=True, return_counts=True)
    nblk = len(counts)
    blk = np.full(ndof, -1)
    loc = np.zeros(ndof, int)
    blk[order] = np.repeat(np.arange(nblk), counts)
    loc[order] = np.arange(len(order)) - np.repeat(starts, counts)

    keep = free[rows] & free[cols]
    r, c, v = rows[keep], cols[keep], vals[keep]
    br, bc = blk[r], blk[c]
    n = counts.astype(np.int64)
    offD = np.concatenate([[0], np.cumsum(n * n)])
    offB = np.concatenate([[0], np.cumsum(n[1:] * n[:-1])]) if nblk > 1 else np.array([0, 0])
    _mem_guard(float(offD[-1]), float(offB[-1]))
    same = br == bc
    flatD = np.bincount(offD[br[same]] + loc[r[same]] * n[br[same]] + loc[c[same]],
                        weights=v[same], minlength=int(offD[-1]))
    low = br == bc + 1
    flatB = np.bincount(offB[bc[low]] + loc[r[low]] * n[bc[low]] + loc[c[low]],
                        weights=v[low], minlength=int(offB[-1]))
    if np.any((br - bc > 1) | (bc - br > 1)):
        raise RuntimeError("การเรียงชั้นผิดพลาด: พบการเชื่อมข้ามชั้น")

    ncase = F.shape[1]
    G = F[order]                                  # (nfree, ncase)
    W, Z = [None] * nblk, [None] * nblk
    S = flatD[offD[0]:offD[1]].reshape(n[0], n[0]).copy()
    g = G[starts[0]:starts[0] + n[0]].copy()
    dref = diag[order]                            # ค่าทแยงเดิมขององศาอิสระแต่ละตัว (เรียงตามชั้น) — ตัวเทียบของ pivot
    for i in range(nblk):
        try:
            Lc = np.linalg.cholesky(S)
        except np.linalg.LinAlgError as e:
            raise Unstable("โมเดลไม่มั่นคง: จุดรองรับไม่พอ หรือมีชิ้นส่วนที่ไม่ได้ยึดกับโครง") from e
        # รุ่น 2.77: เทียบ pivot กับค่าทแยงเดิมขององศาอิสระตัวเดียวกัน (ไม่ใช่ค่าสูงสุดของทั้งเมทริกซ์ ซึ่งปนหน่วยแรงกับโมเมนต์:
        # ความแข็งจากการบิดงอของท่อนสั้น ๆ มีค่า N·มม. ใหญ่กว่าความแข็งตามแนว N/มม. ของจุดอ่อน ๆ ถึง 10¹³ เท่าโดยไม่ได้ผิดอะไร)
        # โมเดลปกติ: อัตราส่วนต่ำสุด 10⁻⁵ ขึ้นไป · โมเดลที่ขยับได้อิสระจริง: 10⁻¹³ ลงมา (หรือแยกตัวประกอบไม่ได้)
        if float((Lc.diagonal() ** 2 / dref[starts[i]:starts[i] + n[i]]).min()) < PIVOT_TOL:
            raise Unstable("โมเดลไม่มั่นคง: จุดรองรับไม่พอ หรือมีชิ้นส่วนที่ไม่ได้ยึดกับโครง")
        if i < nblk - 1:
            B = flatB[offB[i]:offB[i + 1]].reshape(n[i + 1], n[i])
            sol = np.linalg.solve(S, np.hstack([B.T, g]))
            W[i], Z[i] = sol[:, :n[i + 1]], sol[:, n[i + 1]:]
            S = flatD[offD[i + 1]:offD[i + 2]].reshape(n[i + 1], n[i + 1]) - B @ W[i]
            S = 0.5 * (S + S.T)
            g = G[starts[i + 1]:starts[i + 1] + n[i + 1]] - B @ Z[i]
        else:
            Z[i] = np.linalg.solve(S, g)
    xs = [None] * nblk
    xs[-1] = Z[-1]
    for i in range(nblk - 2, -1, -1):
        xs[i] = Z[i] - W[i] @ xs[i + 1]
    U = np.zeros((ndof, ncase))
    U[order] = np.vstack(xs)
    return U


CONTACT_MAX_ITER = 60


def _solve_contact(m: Model, asm_s: dict, X, fixed: np.ndarray, F: np.ndarray, cont: list) -> tuple:
    """แก้ K u = F เมื่อมีผิวสัมผัสแยกได้ (สปริงรับแรงกดอย่างเดียว) — วนหาสถานะเปิด/ปิดของแต่ละผิวต่อกรณีโหลด (รุ่น 2.32)

    แยกตัวประกอบครั้งเดียวที่สถานะ "ปิดทุกจุด" แล้วแก้เพิ่มหนึ่งคอลัมน์ต่อผิวสัมผัส (แรงคู่หนึ่งหน่วยที่ผิวนั้น)
    การเปิดผิวชุด O = หักความแข็งของสปริงชุดนั้นออก ซึ่งได้คำตอบจากสมการขนาด |O| (สูตรของ Woodbury) ไม่ต้องแยกตัวประกอบใหม่:
        u = u0 + V_O·y   โดย (1/k_O − G_OO)·y = d0_O ,  G = Bᵀ K⁻¹ B ,  d = Bᵀu = ระยะที่สองผิวเคลื่อนเข้าหากัน
    เงื่อนไข: ผิวที่ปิดต้อง d ≥ 0 (กดกัน) · ผิวที่เปิดต้อง d ≤ 0 (แยกจากกัน ไม่ทะลุ)
    คืน (U, แรงของสปริงที่เปิดซึ่งต้องหักออกจาก K·u, [สถานะต่อกรณี {ลำดับสปริง: ระยะแยก}])"""
    ndof, ncase, nc = F.shape[0], F.shape[1], len(cont)
    B = np.zeros((ndof, nc))
    kk = np.zeros(nc)
    for j, i in enumerate(cont):
        node, dof, k, _sup, other = m.springs[i]
        B[6 * node + dof, j], B[6 * other + dof, j], kk[j] = 1.0, -1.0, k
    B[fixed] = 0.0
    sol = _solve_block(asm_s, X, fixed, np.hstack([F, B]))
    U0, V = sol[:, :ncase], sol[:, ncase:]
    G = B.T @ V
    G = 0.5 * (G + G.T)
    D0 = B.T @ U0
    U = U0.copy()
    Rf_open = np.zeros_like(U0)
    states = []
    for c in range(ncase):
        d0 = D0[:, c]
        ftol = 1e-9 * max(float(np.abs(kk * d0).max()), float(np.abs(F[:, c]).max()), 1e-9)   # นิวตัน
        open_ = np.zeros(nc, bool)
        seen = set()
        one_by_one = False
        y = np.zeros(0)
        for _it in range(CONTACT_MAX_ITER):
            cancel.check()
            o = np.flatnonzero(open_)
            if len(o):
                A = np.diag(1.0 / kk[o]) - G[np.ix_(o, o)]
                ev = np.linalg.eigvalsh(0.5 * (A + A.T))
                if ev[0] <= 1e-10 * ev[-1]:                     # เปิดชุดนี้แล้วชิ้นส่วนลอย (ไม่มีอะไรยึดพอ)
                    raise Unstable("โมเดลไม่มั่นคง: ผิวสัมผัสของรอยต่อคันลากแยกออกจนโครงคันลากไม่มีอะไรยึดพอ — เพิ่มแผ่นประกบ")
                y = np.linalg.solve(A, d0[o])
                d = d0 + G[:, o] @ y
            else:
                y, d = np.zeros(0), d0
            bad_closed = (~open_) & (kk * d < -ftol)            # ปิดอยู่แต่ถูกดึง → ต้องเปิด
            bad_open = open_ & (kk * d > ftol)                  # เปิดอยู่แต่ทะลุกัน → ต้องปิด
            if not (bad_closed.any() or bad_open.any()):
                break
            key = open_.tobytes()
            if key in seen:
                one_by_one = True                               # วนกลับสถานะเดิม: เปลี่ยนทีละจุดที่ผิดมากที่สุด
            seen.add(key)
            if one_by_one:
                viol = np.where(bad_closed | bad_open, np.abs(kk * d), 0.0)
                j = int(viol.argmax())
                open_[j] = not open_[j]
            else:
                open_ = (open_ | bad_closed) & ~bad_open
        else:
            raise Unstable("หาสถานะผิวสัมผัสของรอยต่อคันลากไม่ลงตัว — ตรวจตำแหน่งแผ่นประกบ")
        o = np.flatnonzero(open_)
        if len(o):
            U[:, c] = U0[:, c] + V[:, o] @ y
            Rf_open[:, c] = B[:, o] @ (kk[o] * d[o])
        states.append({cont[j]: float(-d[j]) for j in o})
    return U, Rf_open, states


def _mark_contact(m: Model, lc, res: dict, cont: list, opened: dict) -> None:
    """ผลของกรณีโหลด: ผิวสัมผัสที่แยกออกไม่ส่งแรง (แรงสปริง = 0) และบันทึกสถานะไว้ใช้รายงาน"""
    pos = {}
    k = 0
    for i, sp in enumerate(m.springs):
        if sp[3] is None or sp[3] == lc.support:
            pos[i] = k
            k += 1
    for i in cont:
        q = res["springs"][pos[i]]
        q["contact"] = True
        if i in opened:
            q["force"], q["open"], q["gap"] = 0.0, True, opened[i]
    res["contact"] = {"n": len(cont), "open": sorted(opened)}


def solve(m: Model, progress=None) -> dict:
    """แก้ทุกกรณีโหลดของโมเดล คืน {ชื่อกรณี: ผล}

    progress(ส่วนที่เสร็จ 0–1, ส่วนที่จะเสร็จเมื่อจบขั้นถัดไป): เรียกหลังประกอบสมการ และหลังแก้การรองรับแต่ละแบบ
    (หน้าต่างสถานะ รุ่น 2.16)"""
    cancel.check()                 # จุดพักที่ยกเลิกงานได้ (2.73) — ไม่มีผลกับการเรียกที่ไม่ได้เป็นงานเบื้องหลัง
    asm = _assemble(m)
    cancel.check()
    n_sup = len({lc.support for lc in m.cases})
    if progress:
        progress(0.06, 0.06 + 0.94 / max(1, n_sup))
    X = asm["X"]                       # จุดต่อของโมเดล + จุดภายในของคาน (2.77)
    ndof = 6 * asm["nn"]
    out = {}
    by_support: dict[str, list] = {}
    for lc in m.cases:
        by_support.setdefault(lc.support, []).append(lc)
    for i_sup, (sup, cases) in enumerate(by_support.items()):
        cancel.check()
        fixed = np.zeros(ndof, bool)
        for node, dofs in m.supports.get(sup, {}).items():
            for d in dofs:
                fixed[6 * node + d] = True
        held = getattr(m, "inner_held", {})
        for mem, node, slot in list(held.get(sup, ())) + list(held.get("*", ())):   # มุมบิดของคานเอง/การบิดงอที่ถูกจับไว้ (2.77) · "*" = ทุกชุดจุดรองรับ
            g = asm["ghosts"].get((mem, node))
            if g is not None:
                fixed[6 * g + slot] = True
        loads = [_load_vector(m, asm, lc) for lc in cases]
        F = np.column_stack([f for f, _ in loads])
        asm_s = _with_springs(asm, m.springs_for(sup))
        cont = [i for i in sorted(m.contacts) if m.springs[i][3] is None or m.springs[i][3] == sup]
        opened: list[dict] = [{} for _ in cases]
        if cont:
            U, Rf_open, opened = _solve_contact(m, asm_s, X, fixed, F, cont)
        else:
            U = _solve_block(asm_s, X, fixed, F)
        Rf = np.zeros_like(U)                      # K·u ทั้งระบบ ใช้หาแรงปฏิกิริยา
        for k in range(U.shape[1]):
            Rf[:, k] = np.bincount(asm_s["rows"], weights=asm_s["vals"] * U[asm_s["cols"], k],
                                   minlength=ndof)
        if cont:
            Rf -= Rf_open                          # ผิวสัมผัสที่แยกออกไม่ส่งแรง
        for k, lc in enumerate(cases):
            cancel.check()
            out[lc.name] = _post(m, asm, lc, U[:, k], Rf[:, k] - F[:, k], fixed, F[:, k], loads[k][1])
            if cont:
                _mark_contact(m, lc, out[lc.name], cont, opened[k])
        if progress:
            progress(0.06 + 0.94 * (i_sup + 1) / len(by_support), 0.06 + 0.94 * min(1.0, (i_sup + 2) / len(by_support)))
    return out


def contact_open(m: Model, case_name: str) -> set:
    """ลำดับสปริงของผิวสัมผัสที่แยกออกในกรณีโหลดนี้ (ใช้ตอนส่งโมเดลให้ตัวแก้อื่นที่เป็นเชิงเส้น)"""
    if not m.contacts:
        return set()
    import copy
    one = copy.copy(m)
    one.cases = [lc for lc in m.cases if lc.name == case_name]
    return set(solve(one)[case_name]["contact"]["open"]) if one.cases else set()


# ------------------------------------------------------------------ ถอดผล
def _fibres(sec) -> dict:
    """จุดตรวจความเค้นของหน้าตัด = มุมของชิ้นสี่เหลี่ยมทุกชิ้น (วัดจากศูนย์ถ่วง) พร้อมชนิดชิ้น

    เอว (ชิ้นตั้ง) รับแรงเฉือนแนวตั้ง · ปีก (ชิ้นนอน) รับแรงเฉือนแนวนอน · ก้อนมุมโค้ง (จัตุรัส) รับค่าที่มากกว่า
    หน้าตัดที่ไม่มีชิ้นนอน (เหล็กแบน) ชิ้นตั้งรับทั้งสองทิศ และกลับกัน
    """
    Y, Z, web, fl = [], [], [], []
    for w, d, cy, cz in sec.parts:
        for sy in (-0.5, 0.5):
            for sz in (-0.5, 0.5):
                Y.append(cy + sy * w)
                Z.append(cz + sz * d)
                web.append(d > w)
                fl.append(w > d)
    web, fl = np.array(web), np.array(fl)
    corner = ~web & ~fl
    if not fl.any():
        fl = np.ones_like(fl)
    if not web.any():
        web = np.ones_like(web)
    return {"y": np.array(Y), "z": np.array(Z), "web": web, "fl": fl, "corner": corner}


def beam_fibre_stress(s, f, cache: dict | None = None, warp: tuple | None = None) -> float:
    """ความเค้นรวมฟอนมิสเซสสูงสุดของคาน 1 ท่อน จากแรงที่ปลาย f (12 ค่า แกนเฉพาะที่)

    แรงภายในหน้าตัด: −f ที่ปลาย 1 · +f ที่ปลาย 2 · ความเค้นตั้งฉากคิดมีเครื่องหมายที่มุมของทุกชิ้น
    σ = N/A + a·y + b·z  โดย [[Iyz, Iy], [Iz, Iyz]]·[a, b] = [My, −Mz]  (ดัดไม่สมมาตร รวม Iyz)
    — ผิวที่ถูกดึงจากแรงตามแนว (ทำงานร่วมกับพื้น) กับผิวที่ถูกกดจากโมเมนต์ไม่บวกกันผิดที่อีกต่อไป
    แรงเฉือนคิดที่จุดเดียวกัน: บิด T/Wt ทุกจุด + Vz/Asz ที่เอว หรือ Vy/Asy ที่ปีก แล้วรวม √(σ² + 3τ²)
    ท่อกลมใช้สูตรเดิม (ชิ้นสี่เหลี่ยมของท่อเป็นกล่องเทียบเท่า ไม่ใช่ผิวจริง)
    warp (รุ่น 2.77 คานที่คิดการบิดงอ) = (B ที่ปลายทั้งสอง, T_sv ที่ปลายทั้งสอง, T_w ที่ปลายทั้งสอง, warp.props ของหน้าตัด):
      σ เพิ่ม B·ω/Cw ที่จุดเดียวกัน (มีเครื่องหมาย) · แรงเฉือนจากการบิดใช้เฉพาะส่วน St-Venant |T_sv|/Wt
      บวกแรงเฉือนจากการบิดงอ |T_w|·S_ω,max/(Cw·t) ทุกจุด (ค่าสูงสุดของหน้าตัด คิดเผื่อ)
    ชิ้นซ้าย-ขวาของกระบะจริงเป็นภาพสะท้อนกัน — ตั้งแต่รุ่น 2.73 โมเดลวางหน้าตัดของชิ้นคู่เป็นภาพสะท้อนกันจริง
    (body._face_out) ความเค้นจึงคิดตามหน้าตัดที่วางอยู่ ส่วนที่ยังคิดเผื่อไว้:
    - หน้าตัดที่ Iyz = 0 (กล่อง ตัวยู ราง): โมเมนต์ด้านข้าง Mz ไม่ได้เกิดจากหน้าตัดเอง จึงคิดเผื่อทั้งสองทิศ
      (ภาพสะท้อน y → −y ที่รับแรงชุดเดียวกัน) เท่ากับขอบเขต |Mz| แบบเดิม — ผลของหน้าตัดกลุ่มนี้จึงไม่ขึ้นกับ
      ทิศที่หัน (รางที่กลับด้านได้ค่าเท่าเดิม) · คานขวางที่ไม่มีด้านนอก-ด้านในก็ครอบทั้งสองทิศด้วยวิธีนี้
    - หน้าตัดที่ Iyz ≠ 0 (ฉาก หน้าตัดประกอบเยื้องข้าง): Mz ส่วนใหญ่เกิดจากพื้นยึดไม่ให้คานเบี่ยงข้าง ซึ่งกลับทิศ
      ไปพร้อมกับหน้าตัด การสะท้อนโดยใช้แรงชุดเดิมจึงไม่ถูก (เกินจริง 15–40 % เทียบ CalculiX) — คิดตามที่วาง
      (ก่อนรุ่น 2.73 คานคู่วางทิศเดียวกันทั้งสองข้าง โมเดลที่ควรสมมาตรจึงแอ่นซ้าย-ขวาไม่เท่ากัน)
    """
    if s.kind == "pipe" or not s.parts:
        worst = 0.0
        for e in (0, 6):
            sig = abs(f[e]) / s.A + abs(f[e + 4]) / s.Zy + abs(f[e + 5]) / s.Zz
            tau = abs(f[e + 3]) / s.Wt + abs(f[e + 2]) / s.Asz + abs(f[e + 1]) / s.Asy
            worst = max(worst, float(np.sqrt(sig * sig + 3 * tau * tau)))
        return worst
    key = id(s)
    fb = cache.get(key) if cache is not None else None
    if fb is None:
        fb = _fibres(s)
        if cache is not None:
            cache[key] = fb
    Iy, Iz, Iyz = s.Iy, s.Iz, getattr(s, "Iyz", 0.0)
    det = Iy * Iz - Iyz * Iyz
    worst = 0.0
    for e, sg in ((0, -1.0), (6, 1.0)):
        N, My, Mz = sg * f[e], sg * f[e + 4], sg * f[e + 5]
        tq = abs(f[e + 3]) / s.Wt
        sw = 0.0
        if warp is not None:
            k, wq = e // 6, warp[3]
            tq = abs(warp[1][k]) / s.Wt + abs(warp[2][k]) * wq["Sw"] / (wq["Cw"] * wq["t"])
            sw = warp[0][k] * wq["om_a"] / wq["Cw"]
        tz, ty = abs(f[e + 2]) / s.Asz, abs(f[e + 1]) / s.Asy
        tau = tq + np.where(fb["corner"], max(tz, ty), np.where(fb["web"], tz, 0.0) + np.where(fb["fl"], ty, 0.0))
        for mir in ((1.0,) if Iyz else (1.0, -1.0)):
            yz = mir * Iyz
            a = -(Iy * Mz + yz * My) / det
            b = (Iz * My + yz * Mz) / det
            sig = N / s.A + a * (mir * fb["y"]) + b * fb["z"] + sw
            worst = max(worst, float(np.sqrt(sig * sig + 3 * tau * tau).max()))
    return worst


def _twist_rate(th: float, ph: float) -> float:
    """อัตราบิดที่ใช้คิดความเค้นเฉือนจากการบิดของคานที่เอว/ขาตั้งงอได้ — th = θ′ ของจุดต่อ · ph = φ′ ของคาน

    ใช้อัตราบิดของคานเอง φ′ (ค่าเฉลี่ยของเอว) · การบิดเฉพาะที่ของหัวเอว/ปีกบนตามพื้น (θ′ ซึ่งแกว่งแรงตรงจุดที่คานขวางจับพื้น)
    เป็นความเค้นเฉพาะที่ชนิดเดียวกับการดัดของเอวที่แนวเชื่อม — ไม่รวมในความเค้นของคาน (ดู beam_leg)
    """
    return abs(ph)


def _post(m: Model, asm: dict, lc, u, resid, fixed, F, beam_eq) -> dict:
    nn = asm["nn0"]                    # จุดต่อจริงของโมเดล — ผลที่คืนไม่รวมจุดภายในของคาน
    X = m.coords
    reactions = {}
    for node in m.supports.get(lc.support, {}):
        r = np.where(fixed[6 * node:6 * node + 6], resid[6 * node:6 * node + 6], 0.0)
        reactions[node] = r
    # สปริง: แรงที่สปริงกระทำต่อโครง = -k·(u ของจุดนี้ - u ของปลายอีกข้าง) · สปริงต่อพื้นดินนับเป็นแรงปฏิกิริยา (2.12)
    springs = []
    for node, dof, k, _sup, other in m.springs_for(lc.support):
        du = u[6 * node + dof] - (u[6 * other + dof] if other is not None else 0.0)
        springs.append({"node": node, "other": other, "dof": dof, "k": k, "force": float(-k * du)})
        if other is None:
            r = reactions.setdefault(node, np.zeros(6))
            r[dof] += -k * du
    free = ~fixed[:6 * nn]             # เฉพาะจุดต่อจริง — องศาอิสระภายในของคาน (ไบโมเมนต์ N·มม.²) หน่วยต่างกัน
    unbalance = float(np.abs(resid[:6 * nn][free]).max()) if free.any() else 0.0

    # คาน: แรงที่ปลายในแกนเฉพาะที่ และความเค้นรวมสูงสุด
    nb = len(m.beams)
    fibres: dict = {}
    bforce = np.zeros((nb, 12))
    bstress = np.zeros(nb)
    butil = np.zeros(nb)
    btwist = np.zeros((nb, 2))         # มุมบิดที่คานใช้ ณ ปลายทั้งสอง (เรเดียน รอบแกนคาน) — ของคานเองเมื่อเอว/ขาตั้งงอได้ (2.77)
    bbim = np.zeros((nb, 2))           # ไบโมเมนต์ที่ปลายทั้งสอง (N·มม.²) ของคานที่คิดการบิดงอ
    bleg = np.zeros((nb, 2))           # ความเค้นดัดเฉพาะที่ของเอว/ขาตั้งที่แนวเชื่อมกับพื้น ณ ปลายทั้งสอง (MPa) = kth·|θ − φ|·6/t² — ข้อมูล ไม่รวมใน beam_stress
    for i, b in enumerate(m.beams):
        R, L, Kl, T, dofs = asm["beams"][i]
        ul = T @ u[dofs]
        f = Kl @ ul
        if beam_eq[i] is not None:
            f = f - beam_eq[i]
        bforce[i] = f[:12]
        btwist[i] = ul[3], ul[9]
        if b.rigid:
            continue
        if b.kth > 0 and getattr(b, "leg", 0.0) > 0:
            ex = np.asarray(R[0], float)
            bleg[i] = [b.kth * b.leg * abs(float(u[6 * n + 3:6 * n + 6] @ ex) - ph) for n, ph in ((b.n1, ul[3]), (b.n2, ul[9]))]
        wd = asm["beam_warp"][i]
        tw = asm["beam_tw"][i]
        winfo = None
        if wd is not None:
            # F = [−T1, +B1, +T2, −B2] ที่ตำแหน่ง (3, 12, 9, 13) · T_sv = G·J·χ · T_w = T − T_sv
            bbim[i] = f[12], -f[13]
            tsv = (wd[0] * ul[12], wd[0] * ul[13])
            wq = wd[2]
            if "om_a" not in wq:
                wq["om_a"] = np.asarray(wq["om"], float)
            twm = (-f[3] - tsv[0], f[9] - tsv[1])
            if tw is not None:                     # เอว/ขาตั้งงอได้: ความเค้นเฉือนจากการบิดคิดจากอัตราบิดของคานเอง (_twist_rate)
                th = float(tw[0] @ u[dofs])
                tsv = tuple(tw[1] * _twist_rate(th, c) for c in (ul[12], ul[13]))
            winfo = (bbim[i], tsv, twm, wq)
        elif tw is not None:
            th, ph = float(tw[0] @ u[dofs]), (ul[9] - ul[3]) / L
            f = f.copy()
            f[3] = f[9] = tw[1] * _twist_rate(th, ph)
        worst = beam_fibre_stress(b.sec, f, fibres, winfo)
        bstress[i] = worst
        butil[i] = worst / b.mat["fy"]

    # แผ่น: ฟอนมิสเซสที่ผิวบน/ล่าง ณ จุดเกาส์ แล้วเฉลี่ยลงจุดต่อภายในกลุ่มชิ้นส่วนเดียวกัน
    ns = len(m.shells)
    svm = np.zeros(ns)                 # ค่าสูงสุดของเอลิเมนต์ (จุดเกาส์)
    snode = np.zeros((ns, 4))          # ค่าที่จุดต่อของเอลิเมนต์ (ขยายจากจุดเกาส์)
    seps = np.zeros((ns, 2, 3))        # ความเครียดที่ผิวบน/ล่าง กลางเอลิเมนต์ [εx, εy, γxy] แกนเฉพาะที่ (เทียบ Strain gauge 2.12 B3)
    saxes = np.zeros((ns, 3, 3))       # แกนเฉพาะที่ของแผ่น (แถว = e1, e2, n) · ผิวบน = ด้าน +n
    for g in asm["sgroups"]:
        loc = g["loc"]
        d = u[g["dofs"]] @ g["T"].T                              # (ne,24) แกนเฉพาะที่
        em = np.einsum("gij,ej->egi", loc["Bm"], d[:, loc["im"]])   # (ne,4,3)
        kp = np.einsum("gij,ej->egi", loc["Bb"], d[:, loc["ip"]])
        D = el.plane_stress(g["E"], g["nu"])
        top = (em + 0.5 * g["t"] * kp) @ D.T
        bot = (em - 0.5 * g["t"] * kp) @ D.T
        vm = np.maximum(el.von_mises(top), el.von_mises(bot))    # (ne,4)
        svm[g["idx"]] = vm.max(axis=1)
        seps[g["idx"], 0] = (em + 0.5 * g["t"] * kp).mean(axis=1)
        seps[g["idx"], 1] = (em - 0.5 * g["t"] * kp).mean(axis=1)
        saxes[g["idx"]] = g["R"]
        snode[g["idx"]] = np.maximum(vm @ el.EXTRAP.T, 0.0)

    node_vm = np.zeros(nn)
    gvm = {}
    for gname, topo in asm["stopo"].items():
        idx, conn = topo["idx"], topo["conn"]
        acc = np.bincount(conn.ravel(), weights=snode[idx].ravel(), minlength=nn)
        cnt = np.bincount(conn.ravel(), minlength=nn)
        avg = np.divide(acc, cnt, out=np.zeros(nn), where=cnt > 0)
        # ค่าที่จุดต่อบนแนวคานหรือขอบยึดได้จากกึ่งกลางเอลิเมนต์ข้างเคียงจึงต่ำกว่ายอดจริง
        # ขยายเชิงเส้นจากจุดต่อสองจุดถัดไปในแนวเดียวกัน แล้วใช้ค่าที่สูงกว่า
        peak = avg.copy()
        if len(topo["n"]):
            ext = avg[topo["a"]] + (avg[topo["a"]] - avg[topo["b"]]) * topo["ratio"]
            np.maximum.at(peak, topo["n"], ext)
        node_vm = np.maximum(node_vm, peak)
        gvm[gname] = peak

    return {"case": lc, "u": u.reshape(-1, 6)[:nn], "reactions": reactions, "springs": springs,
            "applied": F.reshape(-1, 6)[:nn, :3].sum(axis=0),
            "unbalance": unbalance, "beam_force": bforce, "beam_stress": bstress,
            "beam_twist": btwist, "beam_bimoment": bbim, "beam_leg": bleg,
            "beam_util": butil, "shell_vm": svm, "node_vm": node_vm, "group_node_vm": gvm,
            "shell_eps": seps, "shell_axes": saxes,
            "X": X}
