"""เอลิเมนต์ — คาน 3 มิติ และแผ่น Shell 4 จุดต่อ

ลำดับองศาอิสระต่อจุดต่อ: ux uy uz rx ry rz (แกนรวม)
สูตรตามตำรา: คาน Timoshenko (Przemieniecki) · เมมเบรน QM6 (Taylor, Beresford, Wilson 1976)
· แผ่นดัด MITC4 (Bathe, Dvorkin 1985) · ความแข็งหมุนรอบแกนตั้งฉากแผ่นใช้ค่าปรับเล็กน้อย
"""
from __future__ import annotations

import numpy as np

GP = 1.0 / np.sqrt(3.0)
GAUSS = [(-GP, -GP), (GP, -GP), (GP, GP), (-GP, GP)]      # เรียงตามจุดต่อ 1-2-3-4
SHEAR_K = 5.0 / 6.0
DRILL = 1.0e-3
SHEAR_CENTRE = True      # คิดศูนย์เฉือนของหน้าตัดเปิด (2.75) — False = แบบเดิม: แรงเฉือนและการบิดอ้างศูนย์ถ่วง (ใช้เทียบในชุดทดสอบ)


# ------------------------------------------------------------------ คาน
def beam_axes(p1, p2, up=(0.0, 0.0, 1.0)) -> tuple[np.ndarray, float]:
    """แกนเฉพาะที่ของคาน: x ตามแนวคาน · z ชี้ทาง up (แนวเอวหน้าตัด) · y = z × x"""
    d = np.asarray(p2, float) - np.asarray(p1, float)
    L = float(np.linalg.norm(d))
    if L <= 0:
        raise ValueError("คานยาวศูนย์")
    x = d / L
    v = np.asarray(up, float)
    y = np.cross(v, x)
    if np.linalg.norm(y) < 1e-6:                 # คานขนานกับ up — ใช้แกน X รวมแทน
        y = np.cross(np.array([1.0, 0.0, 0.0]), x)
        if np.linalg.norm(y) < 1e-6:
            y = np.cross(np.array([0.0, 1.0, 0.0]), x)
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    return np.vstack([x, y, z]), L


def beam_k_local(L, E, G, A, Iy, Iz, J, Asy, Asz, Iyz=0.0) -> np.ndarray:
    """ความแข็งคาน 12×12 ในแกนเฉพาะที่ รวมการเสียรูปจากแรงเฉือน

    หน้าตัดไม่สมมาตร (Iyz ≠ 0 เช่น เหล็กฉาก หน้าตัดประกอบที่ชิ้นเยื้องข้าง): สร้างความแข็งในแกนหลัก
    ที่เอียง θ = ½·atan2(−2Iyz, Iy−Iz) แล้วหมุนกลับมาแกนเฉพาะที่ — ดัดแนวตั้งจะพาด้านข้างไปด้วยตามจริง
    """
    if abs(Iyz) > 1e-6 * max(Iy, Iz):
        th = 0.5 * np.arctan2(-2.0 * Iyz, Iy - Iz)
        c, s = np.cos(th), np.sin(th)
        Iu = c * c * Iy + s * s * Iz - 2 * c * s * Iyz          # รอบแกนหลักที่หมุนจาก y
        Iv = s * s * Iy + c * c * Iz + 2 * c * s * Iyz          # รอบแกนหลักที่หมุนจาก z
        Asu = 1.0 / (c * c / Asy + s * s / Asz) if Asy > 0 and Asz > 0 else Asy
        Asv = 1.0 / (s * s / Asy + c * c / Asz) if Asy > 0 and Asz > 0 else Asz
        Kp = beam_k_local(L, E, G, A, Iu, Iv, J, Asu, Asv)
        r = np.array([[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]])     # ส่วนประกอบแกนเฉพาะที่ → แกนหลัก
        T = np.kron(np.eye(4), r)
        return T.T @ Kp @ T
    K = np.zeros((12, 12))
    K[0, 0] = K[6, 6] = E * A / L
    K[0, 6] = K[6, 0] = -E * A / L
    K[3, 3] = K[9, 9] = G * J / L
    K[3, 9] = K[9, 3] = -G * J / L

    def bend(EI, GAs, iv, ir, sign):
        phi = 12 * EI / (GAs * L * L) if GAs > 0 else 0.0
        a = 12 * EI / ((1 + phi) * L ** 3)
        b = sign * 6 * EI / ((1 + phi) * L ** 2)
        c = (4 + phi) * EI / ((1 + phi) * L)
        d = (2 - phi) * EI / ((1 + phi) * L)
        v1, r1, v2, r2 = iv, ir, iv + 6, ir + 6
        for (i, j, val) in ((v1, v1, a), (v1, r1, b), (v1, v2, -a), (v1, r2, b),
                            (r1, r1, c), (r1, v2, -b), (r1, r2, d),
                            (v2, v2, a), (v2, r2, -b), (r2, r2, c)):
            K[i, j] = val
            K[j, i] = val

    bend(E * Iz, G * Asy, 1, 5, +1.0)     # ดัดในระนาบ x-y: v กับ rz
    bend(E * Iy, G * Asz, 2, 4, -1.0)     # ดัดในระนาบ x-z: w กับ ry (ry = -dw/dx)
    return K


def beam_udl_local(L, w) -> np.ndarray:
    """แรงที่จุดต่อเทียบเท่าของน้ำหนักแผ่สม่ำเสมอ w = (wx, wy, wz) N/มม. ในแกนเฉพาะที่"""
    wx, wy, wz = w
    f = np.zeros(12)
    f[0] = f[6] = wx * L / 2
    f[1] = f[7] = wy * L / 2
    f[2] = f[8] = wz * L / 2
    f[5], f[11] = wy * L * L / 12, -wy * L * L / 12
    f[4], f[10] = -wz * L * L / 12, wz * L * L / 12
    return f


def skew(e) -> np.ndarray:
    return np.array([[0.0, -e[2], e[1]], [e[2], 0.0, -e[0]], [-e[1], e[0], 0.0]])


def beam_transform(R, off1, off2) -> np.ndarray:
    """T 12×12: ค่าที่จุดต่อ (แกนรวม) → ค่าที่ปลายคาน ณ ศูนย์ถ่วงหน้าตัด (แกนเฉพาะที่)

    ปลายคานอยู่เยื้องจากจุดต่อเป็นเวกเตอร์ off (แกนรวม) ยึดกันแบบแข็งเกร็ง: u_c = u_n + θ × off
    """
    T = np.zeros((12, 12))
    for k, off in ((0, off1), (1, off2)):
        i = 6 * k
        T[i:i + 3, i:i + 3] = R
        T[i:i + 3, i + 3:i + 6] = -R @ skew(off)
        T[i + 3:i + 6, i + 3:i + 6] = R
    return T


def beam_sc(ys: float, zs: float) -> np.ndarray:
    """S 12×12: ค่าที่ปลายคาน ณ ศูนย์ถ่วง → ค่าที่สมการคานใช้เมื่อศูนย์เฉือนไม่อยู่ที่ศูนย์ถ่วง (รุ่น 2.75)

    ทฤษฎีคาน: แรงตามแนวและโมเมนต์ดัดอ้างแกนผ่านศูนย์ถ่วง ส่วนการแอ่นจากแรงเฉือนและการบิดอ้างแกนผ่านศูนย์เฉือน
    (ys, zs วัดจากศูนย์ถ่วงในแกนหน้าตัด) หน้าตัดหมุน θx รอบแกนคาน จุดศูนย์เฉือนจึงเคลื่อน
        v_S = v − zs·θx        w_S = w + ys·θx
    K ที่ศูนย์ถ่วง = Sᵀ·K·S — แรงตามขวางที่ไม่ผ่านศูนย์เฉือนจะบิดคาน และการบิดพาศูนย์ถ่วงเคลื่อนตามจริง
    แรงภายในที่ถอดได้ (K·S·u): N และ My, Mz เหมือนเดิม · Vy, Vz เท่าเดิม · T เป็นโมเมนต์บิดรอบศูนย์เฉือน
    """
    S = np.eye(12)
    for k in (0, 6):
        S[k + 1, k + 3] = -zs
        S[k + 2, k + 3] = ys
    return S


# ------------------------------------------------------------------ Shell
def shell_axes(xyz: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """แกนเฉพาะที่ของแผ่น (แถว = e1, e2, n) และพิกัดจุดต่อในระนาบแผ่น (4×2)"""
    c = xyz.mean(axis=0)
    n = np.cross(xyz[2] - xyz[0], xyz[3] - xyz[1])
    n /= np.linalg.norm(n)
    e1 = xyz[1] + xyz[2] - xyz[0] - xyz[3]
    e1 = e1 - np.dot(e1, n) * n
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    R = np.vstack([e1, e2, n])
    return R, ((xyz - c) @ R.T)[:, :2]


def _shape(xi, eta):
    N = 0.25 * np.array([(1 - xi) * (1 - eta), (1 + xi) * (1 - eta),
                         (1 + xi) * (1 + eta), (1 - xi) * (1 + eta)])
    dN = 0.25 * np.array([[-(1 - eta), (1 - eta), (1 + eta), -(1 + eta)],
                          [-(1 - xi), -(1 + xi), (1 + xi), (1 - xi)]])
    return N, dN


def plane_stress(E, nu) -> np.ndarray:
    return E / (1 - nu * nu) * np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])


def shell_k_local(xy: np.ndarray, E: float, nu: float, t: float) -> dict:
    """ความแข็ง Shell 24×24 ในแกนเฉพาะที่ พร้อมเมทริกซ์ถอดความเครียดที่จุดเกาส์ 4 จุด

    คืน {"K", "Bm" (4,3,8), "Bb" (4,3,12), "area", "ngp" (4,) น้ำหนักจุดต่อสำหรับแรงแผ่}
    """
    Dm = plane_stress(E, nu)
    Db = Dm * t ** 3 / 12.0
    Gs = SHEAR_K * E / (2 * (1 + nu)) * t

    _, dN0 = _shape(0.0, 0.0)
    J0 = dN0 @ xy
    detJ0 = np.linalg.det(J0)
    J0inv = np.linalg.inv(J0)

    x, y = xy[:, 0], xy[:, 1]
    # ความเครียดเฉือนแบบโคแวเรียนต์ที่จุดผูก (MITC4) — องศาอิสระต่อจุดต่อ: w, rx, ry
    def tie(i, j):
        r = np.zeros(12)
        r[3 * i], r[3 * j] = -0.5, 0.5
        dx, dy = (x[j] - x[i]) / 2, (y[j] - y[i]) / 2
        for k in (i, j):
            r[3 * k + 2] += dx / 2          # βx = ry
            r[3 * k + 1] += -dy / 2         # βy = -rx
        return r
    gA, gC, gD, gB = tie(0, 1), tie(3, 2), tie(0, 3), tie(1, 2)

    Kuu, Kua, Kaa = np.zeros((8, 8)), np.zeros((8, 4)), np.zeros((4, 4))
    Kp = np.zeros((12, 12))
    Bm_all, Ba_all, Bb_all = [], [], []
    area = 0.0
    ngp = np.zeros(4)
    for xi, eta in GAUSS:
        N, dN = _shape(xi, eta)
        J = dN @ xy
        detJ = np.linalg.det(J)
        if detJ <= 0:
            raise ValueError("เอลิเมนต์แผ่นบิดเบี้ยวหรือเรียงจุดต่อผิดทิศ")
        Jinv = np.linalg.inv(J)
        dNx = Jinv @ dN                      # (2,4)
        area += detJ
        ngp += N * detJ

        Bm = np.zeros((3, 8))
        Bm[0, 0::2] = dNx[0]
        Bm[1, 1::2] = dNx[1]
        Bm[2, 0::2] = dNx[1]
        Bm[2, 1::2] = dNx[0]
        dNa = (detJ0 / detJ) * (J0inv @ np.array([[-2 * xi, 0.0], [0.0, -2 * eta]]))
        Ba = np.zeros((3, 4))
        Ba[0, 0::2] = dNa[0]
        Ba[1, 1::2] = dNa[1]
        Ba[2, 0::2] = dNa[1]
        Ba[2, 1::2] = dNa[0]
        Kuu += Bm.T @ Dm @ Bm * (t * detJ)
        Kua += Bm.T @ Dm @ Ba * (t * detJ)
        Kaa += Ba.T @ Dm @ Ba * (t * detJ)

        Bb = np.zeros((3, 12))
        Bb[0, 2::3] = dNx[0]                 # κx  = ∂ry/∂x
        Bb[1, 1::3] = -dNx[1]                # κy  = -∂rx/∂y
        Bb[2, 2::3] = dNx[1]                 # κxy = ∂ry/∂y - ∂rx/∂x
        Bb[2, 1::3] = -dNx[0]
        gcov = np.vstack([0.5 * (1 - eta) * gA + 0.5 * (1 + eta) * gC,
                          0.5 * (1 - xi) * gD + 0.5 * (1 + xi) * gB])
        Bs = Jinv @ gcov
        Kp += (Bb.T @ Db @ Bb + Gs * (Bs.T @ Bs)) * detJ
        Bm_all.append(Bm)
        Ba_all.append(Ba)
        Bb_all.append(Bb)

    cond = np.linalg.solve(Kaa, Kua.T)       # α = -cond · u
    Km = Kuu - Kua @ cond
    Bm_eff = np.array([Bm_all[g] - Ba_all[g] @ cond for g in range(4)])

    K = np.zeros((24, 24))
    im = np.array([0, 1, 6, 7, 12, 13, 18, 19])
    ip = np.array([2, 3, 4, 8, 9, 10, 14, 15, 16, 20, 21, 22])
    K[np.ix_(im, im)] = Km
    K[np.ix_(ip, ip)] = Kp
    # การหมุนรอบแกนตั้งฉากแผ่น: ผูกมุมหมุนที่จุดต่อกับการหมุนในระนาบของเอลิเมนต์ ω = ½(∂v/∂x − ∂u/∂y)
    # ผูกกับ ω (ไม่ใช่ตรึงกับศูนย์) แผ่นจึงหมุนทั้งชิ้นได้โดยไม่เกิดแรงต้านปลอม
    dN0x = J0inv @ dN0
    kd = DRILL * E / (2 * (1 + nu)) * t * area
    for i in range(4):
        g = np.zeros(24)
        g[6 * i + 5] = 1.0
        g[im[0::2]] += 0.5 * dN0x[1]
        g[im[1::2]] -= 0.5 * dN0x[0]
        K += kd * np.outer(g, g)
    return {"K": K, "Bm": Bm_eff, "Bb": np.array(Bb_all), "area": area, "ngp": ngp,
            "im": im, "ip": ip}


def shell_transform(R: np.ndarray) -> np.ndarray:
    T = np.zeros((24, 24))
    for i in range(8):
        T[3 * i:3 * i + 3, 3 * i:3 * i + 3] = R
    return T


# น้ำหนักต่อจุดเกาส์สำหรับขยายค่าจากจุดเกาส์ไปยังจุดต่อ (แถว = จุดต่อ, คอลัมน์ = จุดเกาส์)
_r3 = np.sqrt(3.0)
EXTRAP = np.array([[_shape(sx * _r3, sy * _r3)[0][g] for g in range(4)]
                   for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def von_mises(s: np.ndarray) -> np.ndarray:
    """ความเค้นฟอนมิสเซสในระนาบ — s[..., 3] = σx, σy, τxy"""
    return np.sqrt(s[..., 0] ** 2 - s[..., 0] * s[..., 1] + s[..., 1] ** 2 + 3 * s[..., 2] ** 2)
