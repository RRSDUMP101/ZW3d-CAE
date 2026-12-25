"""คุณสมบัติการบิดงอ (warping) ของหน้าตัดเปิดผนังบาง — รุ่น 2.77

ใช้เฉพาะ math · หน่วย มม. มม.² มม.⁴ มม.⁶
แกนหน้าตัด: y แนวนอน · z แนวตั้ง (ขึ้น) · x ตามแนวชิ้น · มุมบิด φ = หมุนรอบ +x (กฎมือขวา y ไปหา z)
ข้อตกลงเครื่องหมาย (ใช้เหมือนกันทั้งโปรแกรม)
    dω = (y − ys)·dz − (z − zs)·dy   ไล่ตามเส้นกึ่งกลางผนัง รอบศูนย์เฉือน S = (ys, zs) แล้วปรับให้ ∫ω dA = 0
    การเคลื่อนตามแนวแกนจากการบิดงอ  u_x = −ω·φ′        ความเค้นตั้งฉาก  σ_w = −E·ω·φ″
    ไบโมเมนต์  B := −E·Cw·φ″  ดังนั้น  σ_w = B·ω/Cw      Cw = ∫ω² dA      T = G·J·φ′ − E·Cw·φ‴
    ความเค้นเฉือนจากการบิดงอ  |τ_w| = |T_w|·|S_ω|/(Cw·t)   T_w = −E·Cw·φ‴ = dB/dx   S_ω = ∫ω dA จากปลายอิสระถึงจุดนั้น
ω เป็นฟังก์ชันของรูปหน้าตัดในแกน y–z ปัจจุบันเท่านั้น — หน้าตัดที่ถูกสะท้อน (mirrored, flipped, rotated ซึ่งสลับ y↔z)
ได้ ω กลับเครื่องหมายที่จุดที่ตรงกัน เพราะคิดใหม่จากเส้นกึ่งกลางที่แปลงแล้วด้วยสูตรเดียวกันเสมอ ไม่ต้องจำประวัติการแปลง

ทางเข้า
    warping(walls)                 ผนังตรง [((y1, z1), (y2, z2), t), ...] ต่อกันเป็นต้นไม้ (แตกกิ่งได้: ไอ ตัว T) → Warp
    section_walls(sec)             Section จาก sections.parse (channel มี/ไม่มีขอบ · hat มี/ไม่มีปีก · angle · ibeam
                                   รวมที่ผ่าน rotated / flipped / mirrored / as_pair) → ผนังในแกนศูนย์ถ่วงปัจจุบันของหน้าตัด
    section_warping(sec)           → Warp (ys, zs วัดจากศูนย์ถ่วงของ Section ตรงกับ Section.ys / zs) หรือ None ถ้าไม่ใช่ชนิดที่รองรับ
    omega_fibres(sec)              ω ที่จุดตรวจความเค้นของ solver._fibres (มุมทั้งสี่ของทุกชิ้นใน Section.parts ลำดับเดียวกัน)
    cw_program(sec)                Cw ที่โปรแกรมใช้ (0 สำหรับชนิดที่ไม่คิด — ดู CW_ZERO_KINDS)
    props(sec)                     ค่าที่ตัวแก้ใช้ (เก็บไว้กับ Section): Cw · ω ที่จุดตรวจ · S_ω สูงสุด · ความหนาผนังบางสุด
    leg_flex(sec)                  เอว/ขาตั้งที่เชื่อมกับพื้นและงอได้: ความสูง ความหนา และสัดส่วนค่าบิด J
    warp_length(Cw, J)             a = √(E·Cw/(G·J)) ความยาวลักษณะเฉพาะของการบิดงอ

ทฤษฎี: Vlasov ผนังบาง ω เปลี่ยนเชิงเส้นตลอดผนังตรง อินทิกรัลทุกตัวจึงคิดแบบปิด (ไม่มีความคลาดเคลื่อนจากการแบ่งช่วง)
เส้นกึ่งกลางของ Section คิดมุมพับเป็นมุมฉาก เหมือน sections.shear_centre (ศูนย์เฉือนจึงตรงกับ Section.ys/zs)
— มุมพับโค้งจริงให้ Cw ต่ำกว่านี้ 3–10 % (ลองแล้วตอนศึกษา) ถือเป็นความคลาดเคลื่อนของวิธี
ตรวจกับสูตรปิดของราง ไอ และ C มีขอบ และกับโมเดลแผ่นของโปรแกรมเอง (ดู docs/RRS_FEA.md รุ่น 2.77) — ยังไม่ได้ทวนกับผลวัดจริง
"""
from __future__ import annotations

import math

E_REF = 205000.0
NU_REF = 0.3

# ชนิดหน้าตัดที่โปรแกรมควรให้ Cw = 0 (เหตุผลอยู่ใน cw_program)
CW_ZERO_KINDS = ("box", "pipe", "flat", "angle", "hat", "compound", "link")
CW_KINDS = ("channel", "ibeam")


class Warp:
    """ผลการคิดคุณสมบัติการบิดงอของหน้าตัดเปิดผนังบาง (พิกัดทั้งหมดอยู่ในกรอบเดียวกับผนังที่ส่งเข้ามา)

    ys, zs      ศูนย์เฉือน (หรือขั้วที่กำหนดเอง)          yc, zc   ศูนย์ถ่วงของเส้นกึ่งกลาง (แบบผนังบาง)
    A, Iy, Iz, Iyz  ของเส้นกึ่งกลางรอบ yc, zc (Iy = ∫z² dA · Iz = ∫y² dA)      J = Σ L·t³/3
    Cw          ค่าคงที่การบิดงอหลัก ∫ω² dA ตามเส้นกึ่งกลาง (มม.⁶) — ค่าที่ใช้
    Cw2         ค่ารอง (อันดับ t³: ω เปลี่ยนตามความหนาผนัง) Σ t³/12·∫r_t² ds — รายงานไว้ ไม่ใช้
    w_max       |ω| สูงสุดบนเส้นกึ่งกลาง (มม.²)           Sw_max  |S_ω| สูงสุด (มม.⁴)
    nodes, om   จุดต่อของผนังและ ω ที่จุดต่อ (ω เชิงเส้นระหว่างจุดต่อ)     edges  [(i, j, t)]
    Sw          ต่อผนัง: {"i", "j", "t", "S_i", "S_j", "S_max", "at"} — S ที่รอยตัด = ∫ω dA ของส่วนที่ยังติดกับจุด j
                (S_i = ตัดชิดจุด i · S_j = ตัดชิดจุด j · S_max = |S| สูงสุดในผนัง ที่ระยะ at·L จากจุด i)
    """

    __slots__ = ("ys", "zs", "yc", "zc", "A", "Iy", "Iz", "Iyz", "J", "Cw", "Cw2", "w_max", "Sw_max",
                 "nodes", "om", "edges", "Sw")

    def omega(self, y: float, z: float, thick: bool = False) -> float:
        """ω ที่จุด (y, z) ใด ๆ: ค่าบนเส้นกึ่งกลางที่จุดใกล้สุด F · thick=True บวกส่วนที่เปลี่ยนตามความหนา

        ส่วนตามความหนา = (F − S) × (P − F) คือไล่อินทิกรัลเซกทอเรียลต่อจาก F ตรงไปถึง P — สำหรับจุดที่ห่างเส้นกึ่งกลาง
        ตั้งฉาก n จะได้ n·r_t (r_t = ระยะตามแนวผนังจากศูนย์เฉือน) ตรงกับฟังก์ชันบิดงอของแถบแคบแบบ Saint-Venant
        จุดที่ห่างสองผนังเท่ากัน (บนเส้นแบ่งครึ่งมุมด้านในของมุมพับ เช่น มุมของก้อนมุมโค้ง) ใช้ค่าเฉลี่ยของจุดใกล้สุด
        ทั้งสองผนัง — ผลจึงไม่ขึ้นกับลำดับผนัง และหน้าตัดที่เป็นภาพสะท้อนกันได้ ω กลับเครื่องหมายพอดีทุกจุด
        """
        cand = []
        for i, j, _t in self.edges:
            (y1, z1), (y2, z2) = self.nodes[i], self.nodes[j]
            dy, dz = y2 - y1, z2 - z1
            s = ((y - y1) * dy + (z - z1) * dz) / (dy * dy + dz * dz)
            s = 0.0 if s < 0.0 else 1.0 if s > 1.0 else s
            fy, fz = y1 + s * dy, z1 + s * dz
            w = self.om[i] + s * (self.om[j] - self.om[i])
            if thick:
                w += (fy - self.ys) * (z - fz) - (fz - self.zs) * (y - fy)
            cand.append((math.hypot(y - fy, z - fz), w))
        dmin = min(c[0] for c in cand)
        near = [w for dd, w in cand if dd <= dmin + 1e-9 * (1.0 + dmin)]
        return sum(near) / len(near)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("ys", "zs", "yc", "zc", "A", "Iy", "Iz", "Iyz", "J",
                                              "Cw", "Cw2", "w_max", "Sw_max")}


# ------------------------------------------------------------------ กราฟผนัง
def _graph(walls) -> tuple[list, list]:
    """รวมจุดปลายที่ซ้ำกัน และแตกผนังที่มีผนังอื่นมาชนกลางช่วง (รอยต่อตัว T) → (จุดต่อ, [(i, j, t)])"""
    W = [((float(a[0]), float(a[1])), (float(b[0]), float(b[1])), float(t)) for a, b, t in walls]
    if not W:
        raise ValueError("ไม่มีผนัง")
    ally = [p[0] for a, b, _ in W for p in (a, b)]
    allz = [p[1] for a, b, _ in W for p in (a, b)]
    tol = 1e-7 * max(max(ally) - min(ally), max(allz) - min(allz), 1e-6)
    nodes: list = []

    def nid(p):
        for k, q in enumerate(nodes):
            if abs(q[0] - p[0]) <= tol and abs(q[1] - p[1]) <= tol:
                return k
        nodes.append(p)
        return len(nodes) - 1

    edges = []
    for a, b, t in W:
        if not t > 0:
            raise ValueError("ความหนาผนังต้องมากกว่า 0")
        i, j = nid(a), nid(b)
        if i != j:
            edges.append((i, j, t))
    again = True
    while again:                                   # จุดต่อที่ตกกลางผนังอื่น → แตกผนังนั้นเป็นสองท่อน
        again = False
        for e, (i, j, t) in enumerate(edges):
            (y1, z1), (y2, z2) = nodes[i], nodes[j]
            dy, dz = y2 - y1, z2 - z1
            ln = math.hypot(dy, dz)
            for k, (y, z) in enumerate(nodes):
                if k == i or k == j:
                    continue
                s = ((y - y1) * dy + (z - z1) * dz) / ln
                if tol < s < ln - tol and abs((y - y1) * dz - (z - z1) * dy) <= tol * ln:
                    edges[e] = (i, k, t)
                    edges.append((k, j, t))
                    again = True
                    break
            if again:
                break
    return nodes, edges


def warping(walls, pole=None) -> Warp:
    """คุณสมบัติการบิดงอของหน้าตัดเปิดผนังบางจากกราฟผนัง — walls = [((y1, z1), (y2, z2), t), ...]

    ผนังต้องต่อกันเป็นต้นไม้ชิ้นเดียว (แตกกิ่งได้ ห้ามมีวงปิด) · จุดปลายที่ตรงกันถือเป็นจุดต่อเดียว ·
    ผนังที่ไปชนกลางผนังอื่นถูกแตกให้เอง · ความหนาต่างกันได้ทีละผนัง
    pole = (y, z) บังคับขั้วของ ω (เช่น แกนหมุนที่ถูกบังคับ) · ไม่ให้ = ศูนย์เฉือน (ขั้วหลัก ซึ่งทำให้ Cw ต่ำสุด)
    วิธี: ω รอบศูนย์ถ่วงก่อน แล้วหา S จาก ∫ω_S·y dA = ∫ω_S·z dA = 0 (สมการเดียวกับ sections.shear_centre)
        −Iyz·ys + Iz·zs = −∫ω·y dA        −Iy·ys + Iyz·zs = −∫ω·z dA
    """
    nodes, edges = _graph(walls)
    n = len(nodes)
    if len(edges) != n - 1:
        raise ValueError("ผนังต้องต่อกันเป็นหน้าตัดเปิดชิ้นเดียว (พบวงปิดหรือผนังซ้ำ) — หน้าตัดปิดไม่ใช้ทฤษฎีนี้")
    adj: list = [[] for _ in range(n)]
    for e, (i, j, _t) in enumerate(edges):
        adj[i].append((j, e))
        adj[j].append((i, e))
    order, parent = [0], {0: (-1, -1)}
    for i in order:                                # ไล่จากจุดต่อ 0 ออกไปทั้งต้นไม้
        for j, e in adj[i]:
            if j not in parent:
                parent[j] = (i, e)
                order.append(j)
    if len(order) != n:
        raise ValueError("ผนังไม่ต่อเนื่องกันเป็นชิ้นเดียว")

    L = [math.hypot(nodes[j][0] - nodes[i][0], nodes[j][1] - nodes[i][1]) for i, j, _ in edges]
    A = sum(t * l for (_, _, t), l in zip(edges, L))
    yc = sum(t * l * (nodes[i][0] + nodes[j][0]) / 2 for (i, j, t), l in zip(edges, L)) / A
    zc = sum(t * l * (nodes[i][1] + nodes[j][1]) / 2 for (i, j, t), l in zip(edges, L)) / A
    Q = [(y - yc, z - zc) for y, z in nodes]

    def lin(f1, f2, g1, g2, tl):                   # ∫ f·g dA ตลอดผนังตรง (f, g เชิงเส้น)
        return tl * ((f1 * g1 + f2 * g2) / 3 + (f1 * g2 + f2 * g1) / 6)

    Iy = Iz = Iyz = 0.0
    for (i, j, t), l in zip(edges, L):
        (y1, z1), (y2, z2) = Q[i], Q[j]
        Iy += lin(z1, z2, z1, z2, t * l)
        Iz += lin(y1, y2, y1, y2, t * l)
        Iyz += lin(y1, y2, z1, z2, t * l)

    if pole is None:
        oc = [0.0] * n                             # ω รอบศูนย์ถ่วง
        for j in order[1:]:
            i = parent[j][0]
            oc[j] = oc[i] + Q[i][0] * Q[j][1] - Q[i][1] * Q[j][0]
        Wy = Wz = 0.0
        for (i, j, t), l in zip(edges, L):
            Wy += lin(oc[i], oc[j], Q[i][0], Q[j][0], t * l)
            Wz += lin(oc[i], oc[j], Q[i][1], Q[j][1], t * l)
        det = Iy * Iz - Iyz * Iyz
        if det <= 1e-12 * (Iy + Iz) ** 2:          # ผนังทั้งหมดอยู่บนเส้นตรงเดียว (เหล็กแบน): ศูนย์เฉือน = ศูนย์ถ่วง
            ys = zs = 0.0
        else:
            ys = (-Wy * Iyz + Wz * Iz) / det
            zs = (Iyz * Wz - Iy * Wy) / det
    else:
        ys, zs = float(pole[0]) - yc, float(pole[1]) - zc

    om = [0.0] * n                                 # ω รอบ S: dω = (y − ys)·dz − (z − zs)·dy
    for j in order[1:]:
        i = parent[j][0]
        om[j] = om[i] + (Q[i][0] - ys) * (Q[j][1] - Q[i][1]) - (Q[i][1] - zs) * (Q[j][0] - Q[i][0])
    mean = sum(t * l * (om[i] + om[j]) / 2 for (i, j, t), l in zip(edges, L)) / A
    om = [w - mean for w in om]
    scale = max(abs(w) for w in om) or 1.0
    om = [0.0 if abs(w) < 1e-12 * max(scale, A) else w for w in om]

    Cw = sum(lin(om[i], om[j], om[i], om[j], t * l) for (i, j, t), l in zip(edges, L))
    Cw2 = 0.0
    for (i, j, t), l in zip(edges, L):
        r0 = ((Q[i][0] - ys) * (Q[j][0] - Q[i][0]) + (Q[i][1] - zs) * (Q[j][1] - Q[i][1])) / l   # r_t ที่จุด i
        Cw2 += t ** 3 / 12 * ((r0 + l) ** 3 - r0 ** 3) / 3

    # โมเมนต์สถิตเซกทอเรียล: sub[c] = ∫ω dA ของทุกผนังที่อยู่ถัดจากจุด c ออกไปทางปลายอิสระ
    sub = [0.0] * n
    for c in reversed(order[1:]):
        p, e = parent[c]
        sub[p] += sub[c] + edges[e][2] * L[e] * (om[p] + om[c]) / 2
    Sw = []
    for e, (i, j, t) in enumerate(edges):
        c, p = (j, i) if parent[j][1] == e else (i, j)       # c = ปลายด้านลูก (ไกลจากจุดเริ่มไล่)
        s_c, s_p = sub[c], sub[c] + t * L[e] * (om[p] + om[c]) / 2
        cand = [(abs(s_c), 0.0), (abs(s_p), 1.0)]
        if om[c] * om[p] < 0:                                # ω เปลี่ยนเครื่องหมายในผนัง → S สุดขีดที่ ω = 0
            xi = om[c] / (om[c] - om[p])
            cand.append((abs(s_c + t * L[e] * (om[c] * xi + (om[p] - om[c]) * xi * xi / 2)), xi))
        smax, at = max(cand)
        if c == j:                                           # ส่วนที่ติดกับ j = ฝั่งลูก
            S_i, S_j, at_i = s_p, s_c, 1.0 - at
        else:                                                # ส่วนที่ติดกับ j = ฝั่งแม่ = −(ฝั่งลูก) เพราะ ∫ω dA ทั้งหน้าตัด = 0
            S_i, S_j, at_i = -s_c, -s_p, at
        Sw.append({"i": i, "j": j, "t": t, "S_i": S_i, "S_j": S_j, "S_max": smax, "at": at_i})

    r = Warp()
    r.ys, r.zs, r.yc, r.zc = yc + ys, zc + zs, yc, zc
    r.A, r.Iy, r.Iz, r.Iyz = A, Iy, Iz, Iyz
    r.J = sum(l * t ** 3 / 3 for (_, _, t), l in zip(edges, L))
    r.Cw, r.Cw2 = (Cw if Cw > 1e-18 * A ** 3 else 0.0), Cw2
    r.w_max = max(abs(w) for w in om)
    r.Sw, r.Sw_max = Sw, max(q["S_max"] for q in Sw)
    r.nodes, r.om, r.edges = nodes, om, edges
    return r


def polyline_walls(pts, t: float) -> list:
    """เส้นหักต่อเนื่อง pts หนา t สม่ำเสมอ → รายการผนัง (รูปแบบเดียวกับที่ sections.shear_centre รับ)"""
    P = [(float(a), float(b)) for a, b in pts]
    return [(P[k], P[k + 1], float(t)) for k in range(len(P) - 1)]


# ------------------------------------------------------------------ Section ของโปรแกรม
def _base_walls(kind: str, d: dict):
    """เส้นกึ่งกลางในกรอบของตัวสร้างหน้าตัด (มุมล่างซ้ายของกรอบ ก่อนวางนอน/คว่ำ/กลับด้าน) → (ผนัง, (กว้าง, สูง) ของกรอบ)

    จุดเดียวกับ pts ใน sections.channel / hat / angle (ศูนย์เฉือนจึงตรงกับ Section.ys/zs) · ibeam: ปีกสองแผ่น + เอว
    """
    poly = polyline_walls

    if kind == "channel":
        h, b, t, lip = d["h"], d["b"], d["t"], d.get("lip", 0.0) or 0.0
        if lip > t:
            pts = [(b - t / 2, h - lip), (b - t / 2, h - t / 2), (t / 2, h - t / 2), (t / 2, t / 2),
                   (b - t / 2, t / 2), (b - t / 2, lip)]
        else:
            pts = [(b, h - t / 2), (t / 2, h - t / 2), (t / 2, t / 2), (b, t / 2)]
        return poly(pts, t), (b, h)
    if kind == "hat":
        h, b, t, f = d["h"], d["b"], d["t"], d.get("flange", 0.0) or 0.0
        if f > 0:
            pts = [(0.0, h - t / 2), (f + t / 2, h - t / 2), (f + t / 2, t / 2), (f + b - t / 2, t / 2),
                   (f + b - t / 2, h - t / 2), (2 * f + b, h - t / 2)]
        else:
            pts = [(t / 2, h), (t / 2, t / 2), (b - t / 2, t / 2), (b - t / 2, h)]
        return poly(pts, t), (b + 2 * f, h)
    if kind == "angle":
        h, b, t = d["h"], d["b"], d["t"]
        return poly([(t / 2, h), (t / 2, t / 2), (b, t / 2)], t), (b, h)
    if kind == "ibeam":
        h, b, tw, tf = d["h"], d["b"], d["tw"], d["tf"]
        zb, zt = tf / 2, h - tf / 2
        return [((0.0, zb), (b / 2, zb), tf), ((b / 2, zb), (b, zb), tf),
                ((0.0, zt), (b / 2, zt), tf), ((b / 2, zt), (b, zt), tf),
                ((b / 2, zb), (b / 2, zt), tw)], (b, h)
    return None


def _seg_dist(y, z, a, b) -> float:
    dy, dz = b[0] - a[0], b[1] - a[1]
    s = ((y - a[0]) * dy + (z - a[1]) * dz) / (dy * dy + dz * dz)
    s = 0.0 if s < 0.0 else 1.0 if s > 1.0 else s
    return math.hypot(y - a[0] - s * dy, z - a[1] - s * dz)


def section_walls(sec, strict: bool = False):
    """เส้นกึ่งกลางผนังของ Section ในแกนศูนย์ถ่วงปัจจุบันของหน้าตัด (กรอบเดียวกับ Section.parts) → รายการผนัง หรือ None

    None = ชนิดที่ไม่รองรับ (box pipe flat compound link) หรือวางเส้นกึ่งกลางให้ตรงกับชิ้นจริงไม่ได้ (strict=True → ValueError)
    การวาง (นอน/คว่ำ/กลับด้าน) หาจากรูปจริงใน Section.parts ไม่เชื่อธง dims["rot"/"flip"/"mirror"] อย่างเดียว:
    as_pair คว่ำหน้าตัดที่คว่ำอยู่แล้วได้ (parts กลับเป็นหงาย แต่ธง flip ยังเป็น 1) — ลองการแปลงทั้ง 8 แบบของ
    (สลับ y↔z, กลับ y, กลับ z) เริ่มจากแบบที่ธงบอก เลือกแบบที่ศูนย์กลางของทุกชิ้นตกบนเส้นกึ่งกลางพอดี
    ตำแหน่ง: จัดกรอบของเส้นกึ่งกลาง (ขนาดจาก dims) ให้ทับกรอบของ parts (ซึ่งวัดจากศูนย์ถ่วงจริงที่คิดมุมโค้ง)
    """
    kind, d, parts = getattr(sec, "kind", None), getattr(sec, "dims", None) or {}, getattr(sec, "parts", None)
    base = _base_walls(kind, d) if parts else None
    if base is None:
        return None
    sharp, (B0, H0) = base
    lo_y = min(cy - w / 2 for w, _, cy, _ in parts)
    hi_y = max(cy + w / 2 for w, _, cy, _ in parts)
    lo_z = min(cz - dd / 2 for _, dd, _, cz in parts)
    hi_z = max(cz + dd / 2 for _, dd, _, cz in parts)
    tol = 1e-6 * max(B0, H0)
    tmax = max(t for _, _, t in sharp)
    g0 = (bool(d.get("rot")), -1.0 if d.get("mirror") else 1.0, -1.0 if d.get("flip") else 1.0)
    cands = [g0] + [(s, a, b) for s in (False, True) for a in (1.0, -1.0) for b in (1.0, -1.0) if (s, a, b) != g0]
    best = None
    for swap, sy, sz in cands:
        gw, gh = (H0, B0) if swap else (B0, H0)
        if abs(gw - (hi_y - lo_y)) > tol or abs(gh - (hi_z - lo_z)) > tol:
            continue
        ty = lo_y - (0.0 if sy > 0 else -gw)
        tz = lo_z - (0.0 if sz > 0 else -gh)

        def f(p, swap=swap, sy=sy, sz=sz, ty=ty, tz=tz):
            return ((p[1] if swap else p[0]) * sy + ty, (p[0] if swap else p[1]) * sz + tz)

        W = [(f(a), f(b)) for a, b, _ in sharp]
        dist = [min(_seg_dist(cy, cz, a, b) for a, b in W) for _, _, cy, cz in parts]
        score = sum(w * dd * q * q for (w, dd, _, _), q in zip(parts, dist))
        if best is None or score < best[0] - 1e-9 * tmax ** 4:
            best = (score, max(dist), f)
    if best is None or best[1] > 0.8 * tmax:       # ก้อนมุมโค้งอยู่ห่างเส้นกึ่งกลางมุมฉากไม่เกิน ~0.51t · ผนังตรงอยู่บนเส้นพอดี
        if strict:
            raise ValueError(f"วางเส้นกึ่งกลางของหน้าตัด '{getattr(sec, 'name', kind)}' ให้ตรงกับชิ้นจริงไม่ได้")
        return None
    f = best[2]
    return [(f(a), f(b), t) for a, b, t in sharp]


def section_warping(sec, pole=None):
    """คุณสมบัติการบิดงอของ Section (หน้าตัดเปิดชนิด channel / C มีขอบ / hat / angle / ibeam) → Warp หรือ None

    Warp.ys, Warp.zs วัดจากศูนย์ถ่วงของ Section ในแกนปัจจุบัน (เทียบกับ Section.ys / zs ได้ตรง ๆ)
    เป็นค่าของหน้าตัดเปิดตามรูปเสมอ — จะใช้ในโปรแกรมหรือไม่ให้ดู cw_program
    pole = (y, z) จากศูนย์ถ่วงของ Section: บังคับขั้วของ ω เช่น (sec.ys, sec.zs) ให้ตรงกับแกนบิดที่คานใช้
        Cw(ขั้ว D) = Cw(S) + Iy·δy² + Iz·δz² − 2·Iyz·δy·δz   (δ = D − S · Iy = ∫z² dA · Iz = ∫y² dA ของเส้นกึ่งกลาง)
    """
    walls = section_walls(sec)
    return warping(walls, pole) if walls else None


def omega_fibres(sec, warp: Warp | None = None, thick: bool = False):
    """ω (มม.²) ที่จุดตรวจความเค้นของ solver._fibres: มุมทั้งสี่ของทุกชิ้นใน Section.parts ลำดับเดียวกัน

    ลำดับ: ทุกชิ้น (w, d, cy, cz) → sy ∈ (−½, +½) → sz ∈ (−½, +½) → จุด (cy + sy·w, cz + sz·d)
    thick=False (ค่าตั้งต้น ทฤษฎีผนังบาง): ค่าบนเส้นกึ่งกลางที่จุดใกล้สุด — ใช้กับ σ_w = B·ω/Cw
    thick=True: บวกส่วนที่เปลี่ยนตามความหนา (ผิวนอก/ใน) — คู่กับ Cw + Cw2
    คืน None ถ้าหน้าตัดไม่ใช่ชนิดที่รองรับ
    """
    w = warp or section_warping(sec)
    if w is None:
        return None
    out = []
    for wd, dp, cy, cz in sec.parts:
        for sy in (-0.5, 0.5):
            for sz in (-0.5, 0.5):
                out.append(w.omega(cy + sy * wd, cz + sz * dp, thick))
    return out


def warp_length(Cw: float, J: float, E: float = E_REF, nu: float = NU_REF) -> float:
    """a = √(E·Cw/(G·J)) มม. — ระยะที่ผลของการยึดไม่ให้บิดงอจางไป (คานยาว L ≫ a บิดแบบ Saint-Venant ล้วน)"""
    G = E / (2 * (1 + nu))
    return math.sqrt(E * Cw / (G * J)) if Cw > 0 and J > 0 else 0.0


def cw_program(sec, hat_open: bool = False) -> float:
    """Cw (มม.⁶) ที่โปรแกรมควรใช้กับคานหน้าตัดนี้ — 0 = ไม่คิดความแข็งจากการบิดงอ (เท่ากับรุ่น 2.75)

    ได้ค่า: channel (ราง และ C มีขอบ ทุกการวาง) · ibeam
    เป็น 0:
      box, pipe     หน้าตัดปิด — บิดด้วยการไหลของแรงเฉือนรอบช่อง (Bredt) ค่า J ใหญ่กว่าหน้าตัดเปิดเป็นร้อยเท่า
                    a = √(E·Cw/GJ) สั้นกว่าขนาดหน้าตัด ผลการบิดงออยู่ในช่วงปลายที่ทฤษฎีคานไม่ครอบคลุมอยู่แล้ว
      flat          ผนังแผ่นเดียว ω หลัก = 0 ทั้งหน้าตัด เหลือแต่ค่ารองอันดับ t³
      angle         ทุกผนังผ่านศูนย์เฉือน (มุมพับ) ω หลัก = 0 → Cw = 0 พอดี · ค่ารอง t³(b1³ + b2³)/36 ให้ a ≈ 0.4–0.6 เท่า
                    ของความกว้างขา ซึ่งสั้นกว่าขนาดหน้าตัดเอง จึงไม่ใช้
      hat           ตัวยูปากหงายเชื่อมใต้แผ่นพื้นเป็นช่องปิดร่วมกับแผ่น (ไม่ใช่หน้าตัดเปิด) และโปรแกรมให้ศูนย์เฉือนของ
                    ตัวยูอยู่ที่ศูนย์ถ่วง (2.75) ขณะที่ Cw ของหน้าตัดเปิดอ้างศูนย์เฉือนจริงซึ่งอยู่ใต้ท้องตัวยู — ใช้ร่วมกันไม่ได้
                    hat_open=True คืนค่าหน้าตัดเปิดสำหรับผู้ที่ตั้ง Beam.sc เป็นศูนย์เฉือนจริงเอง (ตัวยูคว่ำที่ไม่ได้ปิดช่อง)
      compound      หลายชิ้นเชื่อมติดกัน: ไม่รู้แนวเชื่อม อาจเป็นช่องปิด และศูนย์เฉือนถือว่าอยู่ที่ศูนย์ถ่วง
      link          ตัวต่อแข็งเกร็ง
    """
    kind = getattr(sec, "kind", None)
    if kind not in CW_KINDS and not (kind == "hat" and hat_open):
        return 0.0
    w = section_warping(sec)
    return w.Cw if w is not None else 0.0


def props(sec) -> dict | None:
    """ค่าการบิดงอที่ตัวแก้ใช้กับคานหน้าตัดนี้ — None = ไม่คิด (Cw = 0 หรือชนิดที่ไม่รองรับ) · เก็บผลไว้กับ Section

    {"Cw": มม.⁶ · "om": ω ที่จุดตรวจความเค้น (ลำดับเดียวกับ solver._fibres) · "Sw": |S_ω| สูงสุด มม.⁴ · "t": ความหนาผนังบางสุด
     · "warp": Warp (ใช้หา ω ของจุดอื่น เช่น แนวที่เชื่อมกับพื้น)}
    """
    d = getattr(sec, "__dict__", None)
    if d is not None and "_warp" in d:
        return d["_warp"]
    out = None
    if getattr(sec, "kind", None) in CW_KINDS:
        w = section_warping(sec)
        if w is not None and w.Cw > 0:
            out = {"Cw": w.Cw, "om": omega_fibres(sec, w), "Sw": w.Sw_max, "t": min(t for _, _, t in w.edges), "warp": w}
    if d is not None:
        d["_warp"] = out
    return out


# ------------------------------------------------------------------ เอว/ขาตั้งที่เชื่อมกับพื้น และงอได้
def leg_flex(sec):
    """ค่าของเอว/ขาตั้งที่เชื่อมกับพื้นซึ่งงอออกนอกระนาบได้ (รุ่น 2.77) — None = หน้าตัดนี้ไม่ใช้ · เก็บผลไว้กับ Section

    ใช้กับหน้าตัดเปิดที่มีผนังตั้งแผ่นเดียวขึ้นไปชนพื้นที่แนว Section.ya และมีปีก/ขานอนอยู่ที่ปลายล่างของผนังนั้น
    (ราง C และเหล็กฉากที่ขานอนอยู่ล่าง) — ของจริงพื้นหมุนที่แนวเชื่อม แต่ปีกล่างถูกความแข็งดัดด้านข้างของตัวเองรั้งไว้
    เอว/ขาตั้งจึงงอแบบคานยื่นจากรอยเชื่อม หน้าตัดไม่ได้หมุนไปกับพื้นทั้งก้อนอย่างที่โมเดลคานทั่วไปถือ
    {"hw": ความสูงเอว/ขาตั้งตามเส้นกึ่งกลาง (มม.) · "t": ความหนา · "za": ระดับปลายบนของเอว (จากศูนย์ถ่วง)
     · "jt": สัดส่วน (Jθθ, Jθφ, Jφφ)/J ของค่าบิด St-Venant: ชิ้นบน (ปีกบนของราง) บิดตามมุมหมุนของพื้น θ ·
       ปีกล่าง/ขานอนบิดตามมุมหมุนที่ปลายเอว 1.5φ − 0.5θ · เอวบิดไล่จาก θ ถึงค่านั้นตามรูปคานยื่น (φ = มุมบิดของคาน = มุมของเส้นเชื่อมหัว-ท้ายเอว)}
    สปริงต่อความยาวระหว่าง θ กับ φ: k = 3·D/hw โดย D = E·t³/(12(1−ν²))  (คานยื่นรับแรงที่ปลาย: δ = F·hw³/3D, M = F·hw)
    """
    d = getattr(sec, "__dict__", None)
    if d is not None and "_legflex" in d:
        return d["_legflex"]
    out = None
    ya = float(getattr(sec, "ya", 0.0) or 0.0)
    walls = section_walls(sec) if ya and getattr(sec, "kind", None) in ("channel", "angle") else None
    if walls:
        tol = 1e-6 * max(float(sec.h), float(sec.b), 1.0)
        web = [(a, b, t) for a, b, t in walls if abs(a[0] - ya) < tol and abs(b[0] - ya) < tol]
        if web:
            z_hi = max(max(a[1], b[1]) for a, b, _ in web)
            z_lo = min(min(a[1], b[1]) for a, b, _ in web)
            tw = web[0][2]
            hw = z_hi - z_lo
            zm = 0.5 * (z_hi + z_lo)
            lt3 = {"w": hw * tw ** 3, "t": 0.0, "b": 0.0}
            for a, b, t in walls:
                if (a, b, t) in web:
                    continue
                lt3["t" if 0.5 * (a[1] + b[1]) > zm else "b"] += math.hypot(b[0] - a[0], b[1] - a[1]) * t ** 3
            tot = sum(lt3.values())
            # เอวต้องขึ้นถึงผิวบนของหน้าตัด (ชนพื้น) และมีชิ้นอยู่ที่ปลายล่าง
            if hw > 2 * tw and lt3["b"] > 0 and z_hi >= float(sec.z_top) - 0.75 * tw - tol and tot > 0:
                jw, jf, jb = (lt3[k] / tot for k in ("w", "t", "b"))
                out = {"hw": hw, "t": tw, "za": z_hi,
                       "jt": (jf + 0.2 * jw + 0.25 * jb, -(0.2 * jw + 0.75 * jb), 1.2 * jw + 2.25 * jb)}
    if d is not None:
        d["_legflex"] = out
    return out
