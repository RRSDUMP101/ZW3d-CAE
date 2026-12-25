"""โมเดลไฟไนต์เอลิเมนต์ — จุดต่อ คาน แผ่น จุดรองรับ และกรณีโหลด"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .sections import Section

DOF = {"x": 0, "y": 1, "z": 2, "rx": 3, "ry": 4, "rz": 5}


def material(name: str, e_mpa: float, nu: float, density_kg_m3: float, fy: float) -> dict:
    """วัสดุในหน่วยของตัวแก้ (ความหนาแน่น t/mm³)"""
    return {"name": name, "E": float(e_mpa), "nu": float(nu),
            "rho": float(density_kg_m3) * 1e-12, "fy": float(fy)}


@dataclass
class Beam:
    n1: int
    n2: int
    sec: Section
    mat: dict
    group: str
    up: tuple = (0.0, 0.0, 1.0)
    off: tuple = (0.0, 0.0, 0.0)      # ระยะเยื้องจากจุดต่อถึงศูนย์ถ่วงหน้าตัด (แกนรวม)
    rigid: bool = False               # ตัวต่อแข็งเกร็ง ไม่คิดน้ำหนักและความเค้น
    sc: tuple = (0.0, 0.0)            # รุ่น 2.75: ศูนย์เฉือนที่ใช้คำนวณ วัดจากศูนย์ถ่วง ตามแกนหน้าตัด (y, z) มม.
    #                                   (0, 0) = แรงเฉือนผ่านศูนย์ถ่วงแบบเดิม · ผู้สร้างโมเดลกำหนดเมื่อรู้แนวที่แรงลงหน้าตัด
    # รุ่น 2.77 — องศาอิสระภายในของคาน (ตัวแก้สร้างให้เอง ไม่เป็นจุดต่อของโมเดล) ใช้ร่วมกันตามเลขชิ้น mem ที่จุดต่อเดียวกัน
    mem: int = -1                     # เลขชิ้น (คานท่อนที่ต่อกันเป็นเส้นตรงหน้าตัดเดียวกันใช้เลขเดียวกัน) · −1 = ไม่มีองศาอิสระภายใน
    own: tuple = (0, 0)               # ต่อปลาย: บิต 1 = มุมบิดเป็นของคานเอง (ไม่ผูกแน่นกับมุมหมุนของจุดต่อ — เอว/ขาตั้งงอได้)
    #                                   บิต 2 / บิต 4 = มุมหมุนรอบแกน z / แกน y ของหน้าตัด (การดัด) เป็นของคานเอง ไม่ผูกกับมุมหมุนของแผ่น
    #                                   (คานที่เชื่อมกับแผ่นตลอดแนว: การเคลื่อนที่ผูกกับแผ่นทุกจุดอยู่แล้ว มุมหมุนของหน้าตัดอ้างที่ศูนย์เฉือน
    #                                    ไม่เท่ากับความลาดของแนวเชื่อมเมื่ออัตราบิดไม่เป็นศูนย์)
    kth: float = 0.0                  # N·มม./เรเดียน ต่อ มม.: สปริงตลอดแนวระหว่างมุมหมุนของจุดต่อรอบแกนคานกับมุมบิดของคาน (ปลายที่ own มีบิต 1)
    warp: bool = False                # คิดความแข็งจากการบิดงอของปีก (หน้าตัดที่ warp.props ให้ Cw > 0 เท่านั้น)
    om: float = 0.0                   # มม.²: ω ของจุดบนหน้าตัดที่จุดต่อเกาะอยู่ (แนวที่เชื่อมกับพื้น) — การบิดงอพาจุดนั้นเคลื่อนตามแนวแกน
    jt: tuple = ()                    # มม.⁴ (Jθθ, Jθφ, Jφφ): แบ่งค่าบิด J ระหว่างมุมหมุนของจุดต่อ θ กับมุมบิดของคาน φ (เมื่อเอว/ขาตั้งงอได้) · ว่าง = J ทั้งหมดตาม φ
    leg: float = 0.0                  # 1/มม.²: 6/t² ของเอว/ขาตั้ง — ความเค้นดัดเฉพาะที่ที่แนวเชื่อม = kth·|θ − φ|·leg (แสดงเป็นข้อมูล)


@dataclass
class Shell:
    nodes: tuple
    t: float
    mat: dict
    group: str


@dataclass
class LoadCase:
    name: str
    support: str = "default"
    title: str = ""
    gravity: tuple | None = None                  # ความเร่ง (มม./วินาที²) คูณมวลของทุกชิ้น
    node_forces: list = field(default_factory=list)      # (node, [6])
    beam_udl: list = field(default_factory=list)         # (beam index, (wx, wy, wz) N/มม. แกนรวม)
    shell_traction: list = field(default_factory=list)   # (shell index, (px, py, pz) MPa แกนรวม)
    info: dict = field(default_factory=dict)

    def force(self, node: int, fx=0.0, fy=0.0, fz=0.0, mx=0.0, my=0.0, mz=0.0):
        self.node_forces.append((node, [fx, fy, fz, mx, my, mz]))


class Model:
    def __init__(self, tol: float = 0.01):
        self.tol = tol
        self.xyz: list[tuple] = []
        self._index: dict[tuple, int] = {}
        self.beams: list[Beam] = []
        self.shells: list[Shell] = []
        self.supports: dict[str, dict[int, set]] = {"default": {}}
        # สปริงแกนเดียว (node, dof, k, support, other): other=None ต่อพื้นดิน · other=จุดต่อ = ต่อระหว่างสองจุด
        # support=None ทำงานทุกชุดจุดรองรับ · ชื่อชุด = ทำงานเฉพาะกรณีโหลดที่ใช้ชุดนั้น (เช่น จุดยึดตอนวิ่ง ไม่ใช่ตอนยกดั้มพ์)
        self.springs: list[tuple] = []
        # ผิวสัมผัสแยกได้ (รุ่น 2.32): ลำดับของสปริงสองจุดใน springs ที่รับแรงกดอย่างเดียว —
        # ทำงานเมื่อ u ของ node − u ของ other ≥ 0 (สองผิวดันเข้าหากัน) · ถูกดึงแยก = ไม่ส่งแรง
        self.contacts: set[int] = set()
        self.cases: list[LoadCase] = []
        self.extra_mass: list[tuple] = []         # (node, ตัน) มวลที่ไม่ใช่โครงสร้าง
        # รุ่น 2.77: องศาอิสระภายในของคานที่ถูกจับไว้ในชุดจุดรองรับนั้น {ชุด: {(mem, จุดต่อ, ช่อง)}} ช่อง 0 = มุมบิดของคานเอง · 2 = การบิดงอ
        self.inner_held: dict[str, set] = {}
        # รุ่น 2.77: รอยต่อที่ชิ้นหนึ่งเชื่อมชนเอว/ขาตั้งของอีกชิ้น (node, คาน a, คาน b, k N·มม./เรเดียน) — สปริงหมุนระหว่าง
        # มุมหมุนของหน้าตัดคาน a กับของคาน b รอบแกนของคาน b ที่จุดต่อนั้น (ผู้สร้างโมเดลเป็นผู้กำหนด: body._joints)
        self.joints: list[tuple] = []

    # ---- จุดต่อ
    def node(self, x: float, y: float, z: float) -> int:
        key = (round(x / self.tol), round(y / self.tol), round(z / self.tol))
        i = self._index.get(key)
        if i is None:
            i = len(self.xyz)
            self._index[key] = i
            self.xyz.append((float(x), float(y), float(z)))
        return i

    def node_new(self, x: float, y: float, z: float) -> int:
        """จุดต่อใหม่ที่ตำแหน่งซ้ำกับจุดเดิมได้ (ไม่ลงทะเบียนให้ find/node หาเจอ) เช่น จุดบนคานใต้แผ่นพื้นที่ไม่ได้เชื่อม"""
        self.xyz.append((float(x), float(y), float(z)))
        return len(self.xyz) - 1

    def find(self, x: float, y: float, z: float) -> int | None:
        return self._index.get((round(x / self.tol), round(y / self.tol), round(z / self.tol)))

    @property
    def coords(self) -> np.ndarray:
        return np.asarray(self.xyz, float)

    # ---- เอลิเมนต์
    def beam(self, n1, n2, sec, mat, group, up=(0.0, 0.0, 1.0), off=(0.0, 0.0, 0.0), sc=(0.0, 0.0)) -> int:
        if n1 == n2:
            raise ValueError("คานต้องมีจุดต่อสองจุดที่ต่างกัน")
        self.beams.append(Beam(n1, n2, sec, mat, group, tuple(up), tuple(off), sc=tuple(float(v) for v in sc)))
        return len(self.beams) - 1

    def link(self, n1, n2, mat, group="link") -> int:
        """ตัวต่อแข็งเกร็งระหว่างสองจุดต่อ (เช่น คานขวางวางบนคานยาว)"""
        from .sections import Section as S
        stiff = S("link", "link", 100, 100, 100, 1e4, 1e8, 1e8, 1e8, 1e6, 1e4, 1e4, 50, 50, 50)
        self.beams.append(Beam(n1, n2, stiff, mat, group, rigid=True))
        return len(self.beams) - 1

    def strut(self, n1, n2, mat, group="link") -> int:
        """ก้านรับแรงตามแนวอย่างเดียว ปลายหมุนได้ (เช่น หูแหนบ)"""
        from .sections import Section as S
        pin = S("strut", "link", 50, 50, 50, 2000.0, 1.0, 1.0, 1.0, 1.0, 2000.0, 2000.0, 25, 25, 25)
        self.beams.append(Beam(n1, n2, pin, mat, group, rigid=True))
        return len(self.beams) - 1

    def shell(self, n1, n2, n3, n4, t, mat, group) -> int:
        self.shells.append(Shell((n1, n2, n3, n4), float(t), mat, group))
        return len(self.shells) - 1

    # ---- จุดรองรับ
    def fix(self, node: int, dofs="x y z", support: str = "default"):
        s = self.supports.setdefault(support, {})
        s.setdefault(node, set()).update(DOF[d] for d in dofs.split())

    def spring(self, node: int, dof: str, k: float, support: str | None = None, other: int | None = None):
        """สปริงแกนเดียว k (นิวตัน/มม.) ที่องศาอิสระ dof — ต่อพื้นดิน หรือต่อกับจุด other (แรงเท่ากันตรงข้าม)"""
        if not k > 0:
            raise ValueError("ค่าความแข็งสปริงต้องมากกว่า 0")
        self.springs.append((int(node), DOF[dof], float(k), support, None if other is None else int(other)))

    def contact(self, node: int, dof: str, k: float, other: int):
        """ผิวสัมผัสแยกได้ระหว่างสองจุด: สปริง k ที่ทำงานเฉพาะตอนสองผิวดันเข้าหากัน (u ของ node − u ของ other ≥ 0 ตามแกน dof)"""
        self.spring(node, dof, k, None, other)
        self.contacts.add(len(self.springs) - 1)

    def hold_twist(self, mem: int, node: int, support: str = "default"):
        """จับมุมบิดของคานชิ้น mem ที่จุดต่อ node ไว้ไม่ให้บิด (เทียบกับพื้นดิน) ในชุดจุดรองรับ support — มีผลเฉพาะปลายที่ Beam.own มีบิต 1"""
        self.inner_held.setdefault(support, set()).add((int(mem), int(node), 0))

    def hold_warp(self, mem: int, node: int, support: str = "default"):
        """ยึดการบิดงอ (warping) ของคานชิ้น mem ที่จุดต่อ node ในชุดจุดรองรับ support เช่น ปลายที่เชื่อมกับแผ่นหนา — มีผลเฉพาะคานที่ Beam.warp · support = "*" = ทุกชุดจุดรองรับ (ชิ้นส่วนที่ยึดการบิดงอเป็นส่วนของโครงเอง เช่น ขายึดที่เชื่อมรอบหน้าตัด)"""
        self.inner_held.setdefault(support, set()).add((int(mem), int(node), 2))

    def springs_for(self, support: str) -> list[tuple]:
        """สปริงที่ทำงานในชุดจุดรองรับนี้"""
        return [s for s in self.springs if s[3] is None or s[3] == support]

    def case(self, name: str, support: str = "default", title: str = "") -> LoadCase:
        lc = LoadCase(name, support, title or name)
        self.cases.append(lc)
        return lc

    # ---- มวล
    def _shell_areas(self, X: np.ndarray) -> np.ndarray:
        if not self.shells:
            return np.zeros(0)
        P = X[np.array([s.nodes for s in self.shells])]
        return 0.5 * np.linalg.norm(np.cross(P[:, 2] - P[:, 0], P[:, 3] - P[:, 1]), axis=1)

    def mass_by_group(self) -> dict[str, float]:
        """มวลของโมเดลแยกกลุ่มชิ้นส่วน (กก.)"""
        X = self.coords
        out: dict[str, float] = {}
        for b in self.beams:
            if b.rigid:
                continue
            L = float(np.linalg.norm(X[b.n2] - X[b.n1]))
            out[b.group] = out.get(b.group, 0.0) + b.sec.A * L * b.mat["rho"] * 1000.0
        for s, a in zip(self.shells, self._shell_areas(X)):
            out[s.group] = out.get(s.group, 0.0) + float(a) * s.t * s.mat["rho"] * 1000.0
        if self.extra_mass:
            out["อุปกรณ์/สี/อื่น ๆ"] = sum(m for _, m in self.extra_mass) * 1000.0
        return out

    def mass_cg(self) -> tuple[float, np.ndarray]:
        """มวลรวม (กก.) และจุดศูนย์ถ่วงของโมเดล"""
        X = self.coords
        tot, mom = 0.0, np.zeros(3)
        for b in self.beams:
            if b.rigid:
                continue
            L = float(np.linalg.norm(X[b.n2] - X[b.n1]))
            kg = b.sec.A * L * b.mat["rho"] * 1000.0
            tot += kg
            mom += kg * ((X[b.n1] + X[b.n2]) / 2 + np.asarray(b.off))
        if self.shells:
            conn = np.array([s.nodes for s in self.shells])
            kg = self._shell_areas(X) * np.array([s.t * s.mat["rho"] for s in self.shells]) * 1000.0
            tot += float(kg.sum())
            mom += (kg[:, None] * X[conn].mean(axis=1)).sum(axis=0)
        for n, t in self.extra_mass:
            tot += t * 1000.0
            mom += t * 1000.0 * X[n]
        return tot, (mom / tot if tot else mom)
