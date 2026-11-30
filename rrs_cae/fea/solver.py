"""ตัวแก้สถิตเชิงเส้น K·u = F

ประกอบเมทริกซ์ความแข็งจากคานและแผ่น เรียงจุดต่อเป็นชั้น (level structure) ให้เมทริกซ์เป็น
บล็อกสามแนวทแยง แล้วแก้ตรงทีละบล็อกด้วย numpy — ไม่ต้องใช้ไลบรารีเมทริกซ์เบาบาง
กรณีโหลดที่ใช้จุดรองรับชุดเดียวกันแก้พร้อมกันในการแยกตัวประกอบครั้งเดียว
"""
from __future__ import annotations

import numpy as np

from . import elements as el
from .model import Model


class Unstable(Exception):
    """โมเดลไม่มั่นคง (จุดรองรับไม่พอ หรือมีชิ้นส่วนหลุดลอย)"""


# ------------------------------------------------------------------ ประกอบ
def _assemble(m: Model) -> dict:
    X = m.coords
    nn = len(X)
    rows, cols, vals = [], [], []

    # คาน
    bdata = []
    for b in m.beams:
        R, L = el.beam_axes(X[b.n1] + np.asarray(b.off), X[b.n2] + np.asarray(b.off), b.up)
        E = b.mat["E"]
        G = E / (2 * (1 + b.mat["nu"]))
        s = b.sec
        Kl = el.beam_k_local(L, E, G, s.A, s.Iy, s.Iz, s.J, s.Asy, s.Asz)
        T = el.beam_transform(R, b.off, b.off)
        Kg = T.T @ Kl @ T
        dofs = np.r_[6 * b.n1 + np.arange(6), 6 * b.n2 + np.arange(6)]
        rows.append(np.repeat(dofs, 12))
        cols.append(np.tile(dofs, 12))
        vals.append(Kg.ravel())
        bdata.append((R, L, Kl, T, dofs))

    # แผ่น — เอลิเมนต์ที่รูปร่าง ทิศ ความหนา และวัสดุเหมือนกันใช้เมทริกซ์ชุดเดียว
    sgroups: dict[tuple, dict] = {}
    for i, s in enumerate(m.shells):
        p = X[list(s.nodes)]
        R, xy = el.shell_axes(p)
        key = (tuple(np.round(xy.ravel(), 4)), tuple(np.round(R.ravel(), 6)),
               s.t, s.mat["E"], s.mat["nu"])
        g = sgroups.get(key)
        if g is None:
            loc = el.shell_k_local(xy, s.mat["E"], s.mat["nu"], s.t)
            T = el.shell_transform(R)
            g = sgroups[key] = {"loc": loc, "T": T, "Kg": T.T @ loc["K"] @ T, "R": R,
                                "t": s.t, "E": s.mat["E"], "nu": s.mat["nu"], "idx": []}
        g["idx"].append(i)
    for g in sgroups.values():
        idx = np.asarray(g["idx"])
        conn = np.array([m.shells[i].nodes for i in idx])                 # (ne,4)
        dofs = (6 * conn[:, :, None] + np.arange(6)[None, None, :]).reshape(len(idx), 24)
        g["idx"], g["dofs"] = idx, dofs
        rows.append(np.repeat(dofs, 24, axis=1).ravel())
        cols.append(np.tile(dofs, (1, 24)).ravel())
        vals.append(np.tile(g["Kg"].ravel(), len(idx)))

    for node, dof, k in m.springs:
        rows.append(np.array([6 * node + dof]))
        cols.append(np.array([6 * node + dof]))
        vals.append(np.array([float(k)]))

    if not rows:
        raise ValueError("โมเดลไม่มีเอลิเมนต์")
    return {"nn": nn, "rows": np.concatenate(rows), "cols": np.concatenate(cols),
            "vals": np.concatenate(vals), "beams": bdata, "sgroups": list(sgroups.values()),
            "stopo": _shell_topology(m, X)}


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
        f_loc = el.beam_udl_local(L, R @ np.asarray(w_global, float))
        F[dofs] += T.T @ f_loc
        beam_eq[i] = f_loc if beam_eq[i] is None else beam_eq[i] + f_loc

    def add_shell(i, traction):
        s = m.shells[i]
        loc = shell_loc[i]
        for k, n in enumerate(s.nodes):
            F[6 * n:6 * n + 3] += np.asarray(traction, float) * loc["ngp"][k]

    shell_loc = {}
    for g in asm["sgroups"]:
        for i in g["idx"]:
            shell_loc[int(i)] = g["loc"]

    if lc.gravity is not None:
        a = np.asarray(lc.gravity, float)
        for i, b in enumerate(m.beams):
            if not b.rigid:
                add_beam(i, b.mat["rho"] * b.sec.A * a)
        for i, s in enumerate(m.shells):
            add_shell(i, s.mat["rho"] * s.t * a)
        for node, mass in m.extra_mass:
            F[6 * node:6 * node + 3] += mass * a
    for i, w in lc.beam_udl:
        add_beam(i, w)
    for i, p in lc.shell_traction:
        add_shell(i, p)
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


# ------------------------------------------------------------------ แก้สมการ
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
    lv = _best_levels(X, na[off], nb[off], active)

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
    scale = np.abs(flatD).max() if flatD.size else 1.0
    for i in range(nblk):
        try:
            Lc = np.linalg.cholesky(S)
        except np.linalg.LinAlgError as e:
            raise Unstable("โมเดลไม่มั่นคง: จุดรองรับไม่พอ หรือมีชิ้นส่วนที่ไม่ได้ยึดกับโครง") from e
        if Lc.diagonal().min() ** 2 < 1e-13 * scale:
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


def solve(m: Model) -> dict:
    """แก้ทุกกรณีโหลดของโมเดล คืน {ชื่อกรณี: ผล}"""
    asm = _assemble(m)
    X = m.coords
    ndof = 6 * asm["nn"]
    out = {}
    by_support: dict[str, list] = {}
    for lc in m.cases:
        by_support.setdefault(lc.support, []).append(lc)
    for sup, cases in by_support.items():
        fixed = np.zeros(ndof, bool)
        for node, dofs in m.supports.get(sup, {}).items():
            for d in dofs:
                fixed[6 * node + d] = True
        loads = [_load_vector(m, asm, lc) for lc in cases]
        F = np.column_stack([f for f, _ in loads])
        U = _solve_block(asm, X, fixed, F)
        Rf = np.zeros_like(U)                      # K·u ทั้งระบบ ใช้หาแรงปฏิกิริยา
        for k in range(U.shape[1]):
            Rf[:, k] = np.bincount(asm["rows"], weights=asm["vals"] * U[asm["cols"], k],
                                   minlength=ndof)
        for k, lc in enumerate(cases):
            out[lc.name] = _post(m, asm, lc, U[:, k], Rf[:, k] - F[:, k], fixed, F[:, k], loads[k][1])
    return out


# ------------------------------------------------------------------ ถอดผล
def _post(m: Model, asm: dict, lc, u, resid, fixed, F, beam_eq) -> dict:
    nn = asm["nn"]
    X = m.coords
    reactions = {}
    for node in m.supports.get(lc.support, {}):
        r = np.where(fixed[6 * node:6 * node + 6], resid[6 * node:6 * node + 6], 0.0)
        reactions[node] = r
    free = ~fixed
    unbalance = float(np.abs(resid[free]).max()) if free.any() else 0.0

    # คาน: แรงที่ปลายในแกนเฉพาะที่ และความเค้นรวมสูงสุด
    nb = len(m.beams)
    bforce = np.zeros((nb, 12))
    bstress = np.zeros(nb)
    butil = np.zeros(nb)
    for i, b in enumerate(m.beams):
        R, L, Kl, T, dofs = asm["beams"][i]
        f = Kl @ (T @ u[dofs])
        if beam_eq[i] is not None:
            f = f - beam_eq[i]
        bforce[i] = f
        if b.rigid:
            continue
        s = b.sec
        worst = 0.0
        for e in (0, 6):
            sig = abs(f[e]) / s.A + abs(f[e + 4]) / s.Zy + abs(f[e + 5]) / s.Zz
            tau = abs(f[e + 3]) / s.Wt + abs(f[e + 2]) / s.Asz + abs(f[e + 1]) / s.Asy
            worst = max(worst, float(np.sqrt(sig * sig + 3 * tau * tau)))
        bstress[i] = worst
        butil[i] = worst / b.mat["fy"]

    # แผ่น: ฟอนมิสเซสที่ผิวบน/ล่าง ณ จุดเกาส์ แล้วเฉลี่ยลงจุดต่อภายในกลุ่มชิ้นส่วนเดียวกัน
    ns = len(m.shells)
    svm = np.zeros(ns)                 # ค่าสูงสุดของเอลิเมนต์ (จุดเกาส์)
    snode = np.zeros((ns, 4))          # ค่าที่จุดต่อของเอลิเมนต์ (ขยายจากจุดเกาส์)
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

    return {"case": lc, "u": u.reshape(nn, 6), "reactions": reactions,
            "applied": F.reshape(nn, 6)[:, :3].sum(axis=0),
            "unbalance": unbalance, "beam_force": bforce, "beam_stress": bstress,
            "beam_util": butil, "shell_vm": svm, "node_vm": node_vm, "group_node_vm": gvm,
            "X": X}
