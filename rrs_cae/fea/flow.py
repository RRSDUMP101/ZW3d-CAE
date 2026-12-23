"""รุ่น 2.71: จำลองการไหลของวัสดุออกจากกระบะตอนยกเท ตามเวลา

แบบจำลองการไหลของวัสดุเม็ดแบบเฉลี่ยตามความลึก 1 มิติ (แนวยาวของกระบะ) — สมการแบบ Savage–Hutter:

    ∂h/∂t + ∂(hu)/∂x = 0
    ∂(hu)/∂t + ∂(hu² + ½·K·gz·h²)/∂x = h·gx − μ·gz·h·sgn(u)

x = ระยะตามพื้นกระบะจากหน้าไปท้าย · h = ความหนาของวัสดุตั้งฉากพื้น · u = ความเร็วเฉลี่ยตามความลึก
gx = g·sin(มุมยก) · gz = g·cos(มุมยก) · μ = tan(มุมเสียดทานของวัสดุ) — วัสดุนิ่งอยู่ได้เมื่อ |tan(มุมยก) − K·∂h/∂x| ≤ μ
K = 1 + μ·tan(มุมยก): สัมประสิทธิ์แรงดันด้านข้าง เลือกให้กองวัสดุหยุดนิ่งพอดีเมื่อผิวกองทำมุมกับแนวราบเท่ามุมเสียดทาน
(มุมกองตามธรรมชาติ) ทุกมุมยก — ถ้าใช้ K = 1 ตามสมมติฐานชั้นบาง กองบนพื้นเอียงจะชันเกินจริงและเหลือค้างมากเกินจริง

วิธีคำนวณ: ปริมาตรจำกัดอันดับหนึ่ง ฟลักซ์แบบ Rusanov · แรงเสียดทานแบบคูลอมบ์หักออกหลังขั้นการไหล (หยุดสนิทได้)
รอยต่อระหว่างเซลล์ที่วัสดุนิ่งและแรงขับไม่เกินแรงเสียดทานไม่มีการไหลผ่าน (กองวัสดุที่นิ่งจึงไม่ทรุดเองจากการแพร่เชิงตัวเลข)
ขอบหน้า = ผนัง · ขอบท้าย = เปิด (วัสดุตกออก)

ไม่ใช่การจำลองแบบเม็ดต่อเม็ด (DEM): ไม่คิดความเหนียว/ความชื้น การอัดตัว แรงเสียดทานกับฝาข้าง รูปกองตามขวาง และการกีดขวางของฝาท้าย
หน่วยภายใน: เมตร วินาที — ค่าที่รับและคืนเป็นมิลลิเมตร องศา วินาที
"""
from __future__ import annotations

import math

import numpy as np

G = 9.81
H_EPS = 1.0e-4          # ม.: บางกว่านี้ถือว่าไม่มีวัสดุ
U_EPS = 1.0e-4          # ม./วินาที: ช้ากว่านี้ถือว่านิ่ง
CFL = 0.4
DT_REST = 0.02          # วินาที: ก้าวเวลาเมื่อวัสดุนิ่งทั้งกอง (รอให้มุมยกเพิ่ม)
EMPTY = 0.005           # เหลือไม่ถึง 0.5 % ถือว่าไหลหมด
K_TAN = 5.0             # เพดานของ tan(มุมยก) ในสัมประสิทธิ์แรงดันด้านข้าง (มุมยกเกินราว 79° ใช้ค่าที่ 79°)


def simulate(L: float, fill: float, x0: float, x1: float, fric_deg: float, end_deg: float, lift_s: float,
             hold_s: float = 10.0, nx: int = 40, sample_deg: list | None = None) -> dict:
    """จำลองการเทวัสดุ: กองสูง fill (มม.) ระหว่าง x0–x1 (มม. จากหน้ากระบะ) บนพื้นยาว L (มม.)

    มุมยกเพิ่มสม่ำเสมอจาก 0 ถึง end_deg ใน lift_s วินาที แล้วค้างที่มุมยกสุดอีกไม่เกิน hold_s วินาที (หยุดก่อนถ้าไหลหมดหรือนิ่งแล้ว)
    คืน {"rows": [{"t", "deg", "remain", "x", "h"}] ที่มุมใน sample_deg และตอนจบ, "end": ..., "hold": ..., "t_empty", "deg_empty", "steps", "mass_err"}
    remain = สัดส่วนของวัสดุที่ยังอยู่ในกระบะ · x = จุดศูนย์ถ่วงของส่วนที่เหลือจากหน้ากระบะ (มม.) · h = ความสูงจุดศูนย์ถ่วงเหนือพื้น (มม.)"""
    if not (L > 0 and fill > 0 and x1 > x0 and lift_s > 0 and 0 < end_deg < 90 and 0 < fric_deg < 90):
        raise ValueError("ค่าที่ใช้จำลองการไหลไม่ครบหรือไม่ถูกต้อง")
    Lm, mu = L / 1000.0, math.tan(math.radians(fric_deg))
    dx = Lm / nx
    edge = np.linspace(0.0, Lm, nx + 1)
    cover = np.clip((np.minimum(edge[1:], x1 / 1000.0) - np.maximum(edge[:-1], x0 / 1000.0)) / dx, 0.0, 1.0)
    h = fill / 1000.0 * cover
    q = np.zeros(nx)
    xc = (edge[:-1] + edge[1:]) / 2
    m0 = float(h.sum() * dx)
    out_m = 0.0
    want = sorted(d for d in (sample_deg or []) if 0 <= d <= end_deg + 1e-9)
    rows, i_s = [], 0
    rate = end_deg / lift_s
    t, steps, t_empty, deg_empty = 0.0, 0, None, None
    t_end = lift_s + max(0.0, hold_s)
    end_row = None

    def snap(tt, deg):
        mass = float(h.sum() * dx)
        if mass <= 1e-12:
            return {"t": tt, "deg": deg, "remain": 0.0, "x": None, "h": None}
        return {"t": tt, "deg": deg, "remain": mass / m0, "x": float((h * xc).sum() * dx / mass) * 1000.0,
                "h": float((h * h).sum() * dx / (2.0 * mass)) * 1000.0}

    while True:
        deg = min(end_deg, rate * t)
        while i_s < len(want) and deg >= want[i_s] - 1e-9:
            rows.append(snap(t, want[i_s]))
            i_s += 1
        if end_row is None and t >= lift_s - 1e-12:
            end_row = snap(t, end_deg)
        mass = float(h.sum() * dx)
        if t_empty is None and mass <= EMPTY * m0:
            t_empty, deg_empty = t, deg
        if t >= t_end - 1e-12 or (mass <= EMPTY * m0 and t >= lift_s):
            break
        th = math.radians(deg)
        gx, gz = G * math.sin(th), G * math.cos(th)
        kz = (1.0 + mu * min(math.tan(th), K_TAN)) * gz        # K·gz: แรงดันด้านข้างของกองวัสดุ
        wet = h > H_EPS
        u = np.where(wet, q / np.maximum(h, H_EPS), 0.0)
        still = np.abs(u) < U_EPS
        # สถานะซ้าย/ขวาของแต่ละรอยต่อ (รวมขอบ): หน้า = ผนังสะท้อน · ท้าย = เปิด (แห้ง)
        hL = np.concatenate(([h[0]], h))
        hR = np.concatenate((h, [0.0]))
        qL = np.concatenate(([-q[0]], q))
        qR = np.concatenate((q, [0.0]))
        uL = np.concatenate(([-u[0]], u))
        uR = np.concatenate((u, [0.0]))
        sL = np.concatenate(([still[0]], still))
        sR = np.concatenate((still, [True]))
        slope = (hR - hL) / dx
        lock = sL & sR & (np.abs(gx - kz * slope) <= mu * gz)
        lock[0] = True                                          # ผนังหน้า: ไม่มีการไหลผ่าน
        if lock.all():                                          # นิ่งทั้งกอง: ข้ามเวลาไปจนมุมยกเพิ่ม (หรือจบ)
            if deg >= end_deg - 1e-12:
                break
            q[:] = 0.0
            nxt = (want[i_s] / rate) if i_s < len(want) else lift_s
            t_next = t + DT_REST
            if nxt > t + 1e-12:
                t_next = min(t_next, nxt)                       # ไม่ข้ามมุมที่ต้องบันทึก
            t = min(t_next, t_end)
            steps += 1
            continue
        a = np.maximum(np.abs(uL) + np.sqrt(kz * hL), np.abs(uR) + np.sqrt(kz * hR))
        dt = min(CFL * dx / max(float(a.max()), 1e-6), DT_REST, t_end - t)
        nxt = (want[i_s] / rate) if i_s < len(want) else lift_s
        if nxt > t + 1e-12:
            dt = min(dt, nxt - t)
        fh = 0.5 * (qL + qR) - 0.5 * a * (hR - hL)
        fq = 0.5 * (qL * uL + 0.5 * kz * hL * hL + qR * uR + 0.5 * kz * hR * hR) - 0.5 * a * (qR - qL)
        fh[lock] = 0.0
        fq[lock] = 0.5 * (0.5 * kz * hL[lock] ** 2 + 0.5 * kz * hR[lock] ** 2)
        fh[0] = 0.0
        fq[0] = 0.5 * kz * h[0] * h[0]                          # แรงดันที่ผนังหน้า
        fh[-1] = max(fh[-1], 0.0)                               # ท้ายเปิด: ไหลออกได้ทางเดียว
        # ไม่ให้เซลล์ใดจ่ายออกมากกว่าที่มี
        outflow = np.maximum(fh[1:], 0.0) + np.maximum(-fh[:-1], 0.0)
        lim = np.where(outflow * dt > h * dx, h * dx / np.maximum(outflow * dt, 1e-30), 1.0)
        pos = fh > 0
        fh[1:] = np.where(pos[1:], fh[1:] * lim, fh[1:])
        fh[:-1] = np.where(~pos[:-1], fh[:-1] * lim, fh[:-1])
        out_m += float(fh[-1]) * dt
        h_new = h - dt / dx * (fh[1:] - fh[:-1])
        q_new = q - dt / dx * (fq[1:] - fq[:-1]) + dt * h * gx
        h_new = np.maximum(h_new, 0.0)
        fr = mu * gz * h_new * dt                               # แรงเสียดทานคูลอมบ์: หักจากโมเมนตัม ไม่ให้กลับทิศ
        q_new = np.sign(q_new) * np.maximum(np.abs(q_new) - fr, 0.0)
        q_new[h_new <= H_EPS] = 0.0
        h, q = h_new, q_new
        t += dt
        steps += 1
        if steps > 400000:
            raise RuntimeError("จำลองการไหลใช้จำนวนก้าวเวลามากผิดปกติ")
    while i_s < len(want):                                      # มุมที่เหลือ (จบก่อนถึง): ใช้สถานะสุดท้าย
        rows.append(snap(t, want[i_s]))
        i_s += 1
    if end_row is None:
        end_row = snap(t, end_deg)
    last = snap(t, end_deg)
    mass = float(h.sum() * dx)
    return {"rows": rows, "end": end_row, "hold": last, "t_empty": t_empty, "deg_empty": deg_empty, "steps": steps,
            "mass_err": abs(mass + out_m - m0) / m0, "nx": nx, "fill": fill, "fric_deg": fric_deg, "lift_s": lift_s, "end_deg": end_deg,
            "profile": [round(float(v) * 1000.0, 1) for v in h]}
