"""สร้างชุดไฟล์สำหรับนำไปตั้ง Study ใน ZW3D

ไม่มีไฟล์ไหน import เข้า ZW3D ได้โดยตรง เพราะรูปแบบ .Z3 เป็นกรรมสิทธิ์ของ ZWSOFT
ไฟล์เหล่านี้เป็นต้นฉบับให้คีย์ตาม และเป็นหลักฐานว่าวิเคราะห์ด้วยค่าอะไร
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date

from ..calc import load, plate

BOM = "﻿"      # ให้ Excel ภาษาไทยเปิด CSV ได้ถูกต้อง


def _csv(header: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    return BOM + buf.getvalue()


def _fmt(x, nd=0):
    return "" if x is None else f"{x:,.{nd}f}"


# ------------------------------------------------------------- material
def material_csv(materials: list[dict], grades: dict[str, dict]) -> tuple[str, str]:
    head = ["Material Name", "Density (kg/m^3)", "Density (tonne/mm^3)",
            "Young's Modulus (MPa)", "Young's Modulus (Pa)", "Poisson's Ratio",
            "Yield Strength (MPa)", "Tensile Strength (MPa)",
            "Thermal Expansion (1/C)", "Thermal Conductivity (W/m-C)",
            "Source"]
    rows = []
    for m in materials:
        g = grades[m["grade_name"]]
        ys = m.get("heat_ys") if m["src"] == "CERT" else g["ys_min"]
        ts = m.get("heat_ts") if m["src"] == "CERT" else g["ts_min"]
        src = (f"มาตรฐาน {g['standard']}" if m["src"] == "STD"
               else f"ใบเซอร์ Heat {m.get('heat_no')}")
        rows.append([m["name"], f"{g['density']:g}",
                     f"{g['density'] / 1e12:.3e}", f"{g['e_mpa']:g}",
                     f"{g['e_mpa'] * 1e6:.3e}", f"{g['poisson']:g}",
                     f"{ys:g}" if ys else "", f"{ts:g}" if ts else "",
                     f"{g['cte']:.1e}", f"{g['k_cond']:g}", src])
    return "material.csv", _csv(head, rows)


# ------------------------------------------------------------ mill certs
def certs_csv(heats: list[dict]) -> tuple[str, str]:
    from ..calc import chemistry
    head = ["Heat No.", "เกรด", "มาตรฐาน", "ผู้ผลิต", "ผู้ขาย", "เลขที่ใบเซอร์",
            "วันที่ใบเซอร์", "วันที่รับเข้า", "PO ของเรา", "รูปแบบ",
            "หนา (มม.)", "กว้าง (มม.)", "น้ำหนัก (กก.)",
            "C", "Si", "Mn", "P", "S", "Cr", "Mo", "Ni", "Cu", "V",
            "CE คำนวณ", "CE ใบเซอร์", "ตรวจการคีย์",
            "YS (MPa)", "TS (MPa)", "%EL", "ตรวจรับ", "ที่มา", "หมายเหตุ"]
    rows = []
    for h in heats:
        ce = h.get("ce_check") or chemistry.ce_check(h)
        sp = h.get("spec_check") or {}
        rows.append([
            h["heat_no"], h.get("grade_name"), h.get("standard"),
            h.get("mill"), h.get("seller"), h.get("cert_no"),
            h.get("cert_date"), h.get("recv_date"), h.get("po_rrs"),
            h.get("form"), h.get("thk"), h.get("width"),
            _fmt(h.get("mass_kg")),
            *[h.get(k) for k in ("c", "si", "mn", "p", "s", "cr", "mo",
                                 "ni", "cu", "v")],
            f"{ce['calc']:.3f}", h.get("ce_cert"),
            "ตรงกัน" if ce.get("ok") else "ตรวจการคีย์",
            h.get("ys"), h.get("ts"), h.get("el"),
            sp.get("label", ""),
            "อ่านจาก PDF" if h.get("source") == "pdf" else "คีย์มือ",
            h.get("note")])
    return "mill_certs.csv", _csv(head, rows)


# -------------------------------------------------------- traceability
def traceability_csv(studies: list[dict]) -> tuple[str, str]:
    head = ["Study", "ชิ้นส่วน", "SO / Job", "ลูกค้า", "วันที่", "วัสดุ",
            "Pressure (MPa)", "กรณีบรรทุก", "หนา (มม.)", "ระยะคาน (มม.)",
            "คาดหมายต่ำ (MPa)", "คาดหมายสูง (MPa)", "เกณฑ์ (MPa)",
            "ความเค้นจริง (MPa)", "FoS จริง", "ผล", "ไฟล์ .Z3",
            "Heat ที่เกี่ยวข้อง"]
    rows = []
    for s in studies:
        fos = s.get("fos_actual")
        verdict = ("รอผล" if fos is None
                   else ("ผ่าน" if fos >= 1.5 else "ไม่ผ่าน"))
        rows.append([s["name"], s.get("part"), s.get("so_no"),
                     s.get("customer"), (s.get("created_at") or "")[:10],
                     s.get("material_name"), f"{s['pressure']:.5f}",
                     s.get("cargo_name"), s["thk"], f"{s['span']:g}",
                     _fmt(s["exp_lo"]), _fmt(s["exp_hi"]),
                     _fmt(s["allow_mpa"]),
                     _fmt(s.get("stress_actual")),
                     "" if fos is None else f"{fos:.2f}",
                     verdict, s.get("z3_file"), " ".join(s.get("heats", []))])
    return "traceability.csv", _csv(head, rows)


# ----------------------------------------------------------- load case
def loadcase_json(body: dict, grade: dict, material: dict,
                  thk: float, span: float, df_mat: float) -> tuple[str, str]:
    summ = load.summary(body)
    sel = summ["selected"]
    ev = plate.evaluate(sel["p_design"], span, thk, grade, df_mat)
    name = study_name(thk, span)
    doc = {
        "generated": date.today().isoformat(),
        "unitSystem": "mm-N-MPa",
        "body": {
            "length_mm": body["len_mm"], "width_mm": body["wid_mm"],
            "sideHeight_mm": body["ht_mm"],
            "ratedPayload_kg": body["payload_kg"],
            "dynamicFactor": body["df"],
            "floorArea_m2": round(summ["geometry"]["area_m2"], 4),
            "volume_m3": round(summ["geometry"]["volume_m3"], 4),
        },
        "cargoCases": [
            {"name": c["name"], "density_kgm3": c["rho"],
             "mass_kg": round(c["mass_kg"]),
             "pressureRaw_MPa": round(c["p_raw"], 6),
             "pressureDesign_MPa": round(c["p_design"], 6)}
            for c in summ["cases"]],
        "selectedCase": sel["name"],
        "material": {
            "name": material["name"],
            "youngsModulus_MPa": grade["e_mpa"],
            "poisson": grade["poisson"],
            "density_tonne_mm3": float(f"{grade['density'] / 1e12:.4e}"),
            "density_kg_m3": grade["density"],
            "yield_MPa": grade["ys_min"],
            "tensile_MPa": grade["ts_min"],
        },
        "study": {
            "name": name, "elementType": "shell",
            "analysis": ("linear static + large displacement"
                         if ev["large_displacement"] else "linear static"),
            "thickness_mm": thk, "crossMemberSpacing_mm": span,
            "pressure_MPa": round(sel["p_design"], 6),
            "gravity": {"axis": "-Z", "value_mm_s2": load.G_MM,
                        "value_m_s2": load.G},
            "constraint": "weld line to cross members",
            "meshGeneral_mm": [15, 20], "meshRefined_mm": 5,
        },
        "acceptance": {
            "allowable_MPa": round(ev["allow"], 1),
            "expectedStress_MPa": [round(ev["stress_lo"], 1),
                                   round(ev["stress_hi"], 1)],
            "expectedDeflection_mm": [round(ev["defl_lo"], 2),
                                      round(ev["defl_hi"], 2)],
            "expectedFoS": [round(ev["fos_lo"], 2), round(ev["fos_hi"], 2)],
            "verdict": ev["verdict"],
        },
    }
    return f"loadcase_{name}.json", json.dumps(doc, ensure_ascii=False, indent=2)


# ----------------------------------------------------------- setup .md
def study_name(thk: float, span: float) -> str:
    return f"Floor_t{thk:g}_S{span:g}"


def setup_md(body: dict, grade: dict, materials: list[dict],
             thk: float, span: float, df_mat: float,
             heats: list[dict]) -> tuple[str, str]:
    summ = load.summary(body)
    sel = summ["selected"]
    ev = plate.evaluate(sel["p_design"], span, thk, grade, df_mat)
    name = study_name(thk, span)
    m0 = materials[0] if materials else {"name": "-"}
    L = [f"# ใบตั้งค่า Study — {name}", "",
         f"สร้างเมื่อ {date.today().isoformat()} · ระบบหน่วย mm-N-MPa", "",
         "## ค่าที่ต้องกรอกใน ZW3D Simulation", "",
         "| รายการ | ค่า |", "|---|---|"]

    def r(a, b):
        L.append(f"| {a} | {b} |")

    r("ชื่อ Study", name)
    r("ชนิด Element", "Shell (Mid-surface จาก Sheet Metal)")
    r("ประเภทการวิเคราะห์",
      "Linear Static + Large Displacement" if ev["large_displacement"]
      else "Linear Static")
    r("ความหนา Shell", f"{thk:g} มม.")
    r("ระยะห่างคานรองพื้น", f"{span:g} มม.")
    r("ชื่อวัสดุ", m0["name"])
    r("Young's Modulus", f"{grade['e_mpa']:,.0f} MPa")
    r("Poisson's Ratio", f"{grade['poisson']:g}")
    r("Density", f"{grade['density'] / 1e12:.2e} t/mm³ "
                 f"· {grade['density']:,.0f} kg/m³")
    r("Yield Strength", f"{grade['ys_min']:,.0f} MPa")
    r("Pressure บนผิวพื้น", f"**{sel['p_design']:.5f} MPa** ({sel['name']})")
    r("Gravity", "−Z, 9810 mm/s² (ระบบ mm) หรือ 9.81 m/s² (ระบบ SI)")
    r("Constraint", "แนวที่พื้นเชื่อมติดคานรองพื้นทุกตัว")
    r("Symmetry", "ผิวรอยตัดกลางตามแนวยาว ถ้าใช้โมเดลครึ่งเดียว")
    r("Mesh", "15–20 มม. ทั่วไป · 5 มม. ที่แนวเชื่อมและรอยพับ")

    L += ["", "## เกณฑ์ตัดสิน", "",
          f"- ความเค้นที่ยอมรับได้ **{ev['allow']:,.0f} MPa** "
          f"(Yield {grade['ys_min']:,.0f} ÷ {df_mat:g})",
          f"- ความเค้นคาดหมายจากคำนวณมือ "
          f"{ev['stress_lo']:,.0f}–{ev['stress_hi']:,.0f} MPa",
          f"- ระยะยุบคาดหมาย {ev['defl_lo']:.1f}–{ev['defl_hi']:.1f} มม.",
          f"- Factor of Safety คาดหมาย {ev['fos_lo']:.2f}–{ev['fos_hi']:.2f}",
          "- ถ้าผล FEA สูงกว่าขอบบน แปลว่าตั้ง Constraint หรือทิศ Pressure ผิด "
          "ให้ตรวจก่อนเชื่อผล",
          f"- ผลประเมินเบื้องต้น: **{ev['label']}**"]

    if ev["large_displacement"]:
        L += ["", f"> ระยะยุบคาดหมาย {ev['defl_hi']:.1f} มม. เกินสองเท่าของความหนา "
                  f"{thk:g} มม. แผ่นจะเกิด Membrane Action ทำให้ Linear Static "
                  "ให้ระยะยุบสูงเกินจริง ควรรัน Large Displacement เทียบด้วย"]

    L += ["", "## ที่มาของค่าวัสดุ", "",
          "| Material | ที่มา | Yield | Tensile |", "|---|---|---|---|"]
    for m in materials:
        if m["src"] == "STD":
            src = f"มาตรฐาน {grade['standard']}"
            ys, ts = grade["ys_min"], grade["ts_min"]
        else:
            src = f"ใบเซอร์ Heat {m.get('heat_no')}"
            ys, ts = m.get("heat_ys"), m.get("heat_ts")
        L.append(f"| {m['name']} | {src} | {ys:,.0f} | {ts:,.0f} |")

    if heats:
        lo = min(heats, key=lambda h: h["ys"] or 1e9)
        L += ["", f"ใบเซอร์ในทะเบียน {len(heats)} Heat · "
                  f"YS ต่ำสุด {lo['ys']:,.0f} MPa (Heat {lo['heat_no']})"]

    L += ["", "> ค่า E, Poisson และ Density ไม่ได้มาจากใบเซอร์ "
              "ใบเซอร์ให้เฉพาะ YS, TS, %EL และส่วนผสมทางเคมี"]
    return f"study_setup_{name}.md", "\n".join(L)
