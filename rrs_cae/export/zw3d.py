"""แพ็กเกจสำหรับ ZW3D WuKong 2027 และรายงานที่ add-on ส่งกลับ

ขอบเขตตามคู่มือ API ของ ZW3D WuKong 2027 (ZWSOFT):
  - ทำอัตโนมัติได้: สร้างวัสดุในไลบรารี (ZwMaterialLibraryMaterialCreate),
    ใส่ค่าคุณสมบัติ (ZwMaterialGeneralPropertyListSet), กำหนดวัสดุให้ชิ้นงาน
    (ZwEntityMaterialSet), อ่านความหนา Sheet Metal (ZwSheetMetalAttributeGet)
    และมวลของชิ้นงาน (ZwPhysicalAttributeGet)
  - API ไม่มีฟังก์ชันของโมดูล Simulation: Study, Shell, Constraint, Pressure,
    Gravity, Mesh, การรัน และการอ่านผล ยังต้องคีย์ตามใบตั้งค่า

แพ็กเกจเขียนเป็นไฟล์ INI ตัวอักษร ASCII ล้วน เพื่อให้ add-on ภาษา C++
อ่านได้โดยไม่ต้องพึ่งไลบรารี JSON และไม่มีปัญหาเรื่องรหัสอักขระบน Windows
ค่าคุณสมบัติวัสดุทุกตัวเป็นหน่วย SI (ZW_UNIT_SYSTEM_SI) เพราะไม่กำกวม
"""
from __future__ import annotations

import re
from datetime import datetime

from ..calc import load, plate

SCHEMA = "rrs-zw3d/1"
REPORT_SCHEMA = "rrs-zw3d-report/1"
LIBRARY = "RRS CAE"
INI_NAME = "rrs_zw3d.ini"
REPORT_NAME = "rrs_zw3d_report.ini"
THK_TOL_MM = 0.05          # ความหนาในโมเดลต่างจากแบบได้ไม่เกินนี้
PROP_REL_TOL = 1e-3        # ค่าที่อ่านกลับจาก ZW3D ต่างจากที่ส่งไปได้ไม่เกิน 0.1%

# คีย์ใน INI → (ชื่อพร็อพเพอร์ตีใน API, คำอธิบาย)
PROPS = [
    ("density_kg_m3", "ZW_MATERIAL_PROPERTY_DENSITY", "Density"),
    ("elastic_modulus_pa", "ZW_MATERIAL_PROPERTY_ELASTIC_MODULUS", "Young's Modulus"),
    ("poisson_ratio", "ZW_MATERIAL_PROPERTY_POISSON_RATIO", "Poisson's Ratio"),
    ("yield_strength_pa", "ZW_MATERIAL_PROPERTY_YIELD_STRENGTH", "Yield Strength"),
    ("tensile_strength_pa", "ZW_MATERIAL_PROPERTY_TENSILE_STRENGTH", "Tensile Strength"),
    ("thermal_expansion_1_k", "ZW_MATERIAL_PROPERTY_THERMAL_EXPANSION_COEFFICIEN", "Thermal Expansion"),
    ("thermal_conductivity_w_mk", "ZW_MATERIAL_PROPERTY_THERMAL_CONDUCTICITY", "Thermal Conductivity"),
    ("specific_heat_j_kgk", "ZW_MATERIAL_PROPERTY_SPECIFIC_HEAT_CAPACITY", "Specific Heat"),
]

# ขั้นตอนใน ZW3D: ทำโดย add-on (auto) หรือคีย์เอง (manual)
STEP_AUTO, STEP_MANUAL = "auto", "manual"


def _ascii(s: str) -> bool:
    return all(32 <= ord(c) < 127 for c in s)


def _num(x) -> str:
    """ตัวเลขแบบที่ C++ strtod อ่านได้ ไม่มีตัวคั่นหลักพัน"""
    return f"{float(x):.10g}"


def material_values(m: dict, grade: dict) -> dict:
    """ค่าคุณสมบัติหน่วย SI ของ Material Card หนึ่งใบ"""
    cert = m["src"] == "CERT"
    ys = m.get("heat_ys") if cert else grade["ys_min"]
    ts = m.get("heat_ts") if cert else grade["ts_min"]
    out = {
        "density_kg_m3": grade["density"],
        "elastic_modulus_pa": grade["e_mpa"] * 1e6,
        "poisson_ratio": grade["poisson"],
        "yield_strength_pa": ys * 1e6 if ys else None,
        "tensile_strength_pa": ts * 1e6 if ts else None,
        "thermal_expansion_1_k": grade.get("cte"),
        "thermal_conductivity_w_mk": grade.get("k_cond"),
        "specific_heat_j_kgk": grade.get("cp"),
    }
    return {k: v for k, v in out.items() if v not in (None, "")}


def package(state: dict, grade_map: dict) -> dict:
    """แพ็กเกจทั้งหมดที่ ZW3D ต้องใช้ — แหล่งเดียวของทั้ง INI และหน้าจอ"""
    body, ev = state["body"], state["eval"]
    sel = state["load"]["selected"]
    thk, span = float(state["thk"]), float(state["span"])
    name = f"Floor_t{thk:g}_S{span:g}"
    mats = state["materials"]
    primary = next((m for m in mats if m["src"] == "STD"), mats[0] if mats else None)
    n_members = int(-(-(float(body["len_mm"]) - 40) // span)) + 1

    materials, problems = [], []
    for m in mats:
        g = grade_map.get(m["grade_name"])
        if not g:
            problems.append(f"ไม่รู้จักเกรด {m['grade_name']} ของวัสดุ {m['name']}")
            continue
        if not _ascii(m["name"]) or not _ascii(m["grade_name"]):
            problems.append(f"ชื่อวัสดุ {m['name']} ต้องเป็นตัวอักษรอังกฤษ ตัวเลข หรือ _ เท่านั้น")
            continue
        materials.append({"name": m["name"], "category": m["grade_name"],
                          "source": m["src"], "heat_no": m.get("heat_no"),
                          "values": material_values(m, g)})

    study = {
        "name": name,
        "analysis": "linear static + large displacement" if ev["large_displacement"]
        else "linear static",
        "element": "shell",
        "thickness_mm": thk,
        "cross_member_spacing_mm": span,
        "cross_members": n_members,
        "pressure_mpa": sel["p_design"],
        "cargo_key": sel["key"],
        "gravity_mm_s2": load.G_MM,
        "mesh_general_mm": "15-20",
        "mesh_refined_mm": 5,
        "allow_mpa": ev["allow"],
        "stress_lo_mpa": ev["stress_lo"], "stress_hi_mpa": ev["stress_hi"],
        "defl_lo_mm": ev["defl_lo"], "defl_hi_mm": ev["defl_hi"],
    }
    return {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "library": LIBRARY,
        "assign": primary["name"] if primary else None,
        "study": study,
        "materials": materials,
        "checks": {"thickness_mm": thk, "thickness_tol_mm": THK_TOL_MM},
        "steps": steps(study, primary["name"] if primary else "-", sel["name"]),
        "problems": problems,
    }


def steps(study: dict, material: str, cargo_name: str) -> list[dict]:
    """ลำดับงานใน ZW3D WuKong 2027 — ใครทำ และค่าที่ต้องใช้"""
    s = study
    return [
        {"key": "material", "mode": STEP_AUTO, "title": "สร้างวัสดุในไลบรารี",
         "value": f"ไลบรารี {LIBRARY} · {material}",
         "how": "คำสั่ง RRSMaterialSync สร้างวัสดุและใส่ค่าทุกตัว"},
        {"key": "assign", "mode": STEP_AUTO, "title": "กำหนดวัสดุให้ชิ้นงาน",
         "value": material, "how": "RRSMaterialSync กำหนดให้ทุก Shape ของ Part ที่เปิดอยู่"},
        {"key": "thickness", "mode": STEP_AUTO, "title": "ตรวจความหนา Sheet Metal",
         "value": f"{s['thickness_mm']:g} mm (±{THK_TOL_MM:g})",
         "how": "RRSModelCheck อ่านค่าจาก Sheet Metal แล้วเทียบกับแบบ"},
        {"key": "mass", "mode": STEP_AUTO, "title": "บันทึกมวลชิ้นงาน",
         "value": "จากโมเดล (kg)", "how": "RRSModelCheck คำนวณ Physical Attribute แล้วเขียนลงรายงาน"},
        {"key": "study", "mode": STEP_MANUAL, "title": "สร้าง Study",
         "value": f"{s['name']} · {s['analysis']}", "copy": s["name"],
         "how": "API ไม่มีคำสั่ง Simulation — สร้างเองใน ZW3D"},
        {"key": "shell", "mode": STEP_MANUAL, "title": "ความหนา Shell",
         "value": f"{s['thickness_mm']:g} mm", "copy": f"{s['thickness_mm']:g}",
         "how": "ใช้ค่าเดียวกับ Sheet Metal ที่ตรวจแล้ว"},
        {"key": "constraint", "mode": STEP_MANUAL, "title": "Constraint แบบ Fixed",
         "value": f"แนวเชื่อมคานรองพื้น {s['cross_members']} เส้น @ {s['cross_member_spacing_mm']:g} mm",
         "copy": f"{s['cross_member_spacing_mm']:g}", "how": "เลือกทุกแนวใน Constraint เดียว"},
        {"key": "pressure", "mode": STEP_MANUAL, "title": "Pressure บนผิวพื้น",
         "value": f"{s['pressure_mpa']:.5f} MPa", "copy": f"{s['pressure_mpa']:.6g}",
         "how": f"{cargo_name} · ทิศลง (−Z)"},
        {"key": "gravity", "mode": STEP_MANUAL, "title": "Gravity",
         "value": f"−Z · {s['gravity_mm_s2']:g} mm/s²", "copy": f"{s['gravity_mm_s2']:g}",
         "how": "ระบบหน่วย mm-N-MPa"},
        {"key": "mesh", "mode": STEP_MANUAL, "title": "Mesh",
         "value": f"{s['mesh_general_mm']} mm · {s['mesh_refined_mm']:g} mm ที่แนวเชื่อม",
         "copy": f"{s['mesh_refined_mm']:g}",
         "how": "รันซ้ำด้วย Mesh ครึ่งหนึ่ง ต่างไม่เกิน 5%"},
        {"key": "run", "mode": STEP_MANUAL, "title": "รันและอ่านผล",
         "value": f"คาดหมาย {s['stress_lo_mpa']:.0f}–{s['stress_hi_mpa']:.0f} MPa · เกณฑ์ {s['allow_mpa']:.0f} MPa",
         "how": "API อ่านผล FEA ไม่ได้ — กรอกความเค้นและ FoS กลับในหน้า Study"},
    ]


def ini_text(pkg: dict) -> str:
    """แพ็กเกจในรูป INI ASCII สำหรับ add-on"""
    if pkg["problems"]:
        raise ValueError(" · ".join(pkg["problems"]))
    if not pkg["materials"] or not pkg["assign"]:
        raise ValueError("ยังไม่มี Material Card ให้ส่งไป ZW3D")
    s = pkg["study"]
    L = ["; RRS CAE -> ZW3D WuKong 2027 (rrs_zw3d.ini)",
         "; Read by the RRSZW3D add-on. Material values are SI units (ZW_UNIT_SYSTEM_SI).",
         "; Simulation settings are for reference only: the ZW3D 2027 API has no Simulation functions.",
         "", "[package]",
         f"schema={SCHEMA}",
         f"generated={pkg['generated']}",
         f"study={s['name']}",
         f"library={pkg['library']}",
         f"assign={pkg['assign']}",
         f"material_count={len(pkg['materials'])}",
         f"thickness_mm={_num(s['thickness_mm'])}",
         f"thickness_tol_mm={_num(pkg['checks']['thickness_tol_mm'])}",
         "", "[simulation]",
         f"analysis={s['analysis']}",
         f"element={s['element']}",
         f"shell_thickness_mm={_num(s['thickness_mm'])}",
         f"cross_member_spacing_mm={_num(s['cross_member_spacing_mm'])}",
         f"cross_members={s['cross_members']}",
         f"pressure_mpa={_num(s['pressure_mpa'])}",
         f"cargo_key={s['cargo_key']}",
         f"gravity_mm_s2={_num(s['gravity_mm_s2'])}",
         f"mesh_general_mm={s['mesh_general_mm']}",
         f"mesh_refined_mm={_num(s['mesh_refined_mm'])}",
         f"allow_mpa={_num(s['allow_mpa'])}",
         f"expected_stress_mpa={_num(s['stress_lo_mpa'])}-{_num(s['stress_hi_mpa'])}",
         f"expected_deflection_mm={_num(s['defl_lo_mm'])}-{_num(s['defl_hi_mm'])}"]
    for i, m in enumerate(pkg["materials"], 1):
        L += ["", f"[material.{i}]", f"name={m['name']}", f"category={m['category']}",
              f"source={m['source']}"]
        L += [f"{k}={_num(v)}" for k, v in m["values"].items()]
    text = "\r\n".join(L) + "\r\n"
    assert _ascii(text.replace("\r\n", "")), "INI must be ASCII"
    return text


# ----------------------------------------------------------------- INI
def parse_ini(text: str) -> dict[str, dict[str, str]]:
    """อ่าน INI แบบเดียวกับที่ add-on ใช้: [section] key=value, ; หรือ # เป็นหมายเหตุ"""
    out: dict[str, dict[str, str]] = {}
    sec = ""
    for raw in text.replace("﻿", "").splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("[") and line.endswith("]"):
            sec = line[1:-1].strip()
            out.setdefault(sec, {})
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            out.setdefault(sec, {})[k.strip()] = v.strip()
    return out


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# หน่วยที่ ZwMaterialGeneralPropertyGet อาจคืนมา → ตัวคูณไปเป็น SI
UNIT_TO_SI = {
    "pa": 1.0, "n/m^2": 1.0, "n/m2": 1.0, "kpa": 1e3, "mpa": 1e6, "n/mm^2": 1e6,
    "n/mm2": 1e6, "gpa": 1e9,
    "kg/m^3": 1.0, "kg/m3": 1.0, "g/cm^3": 1e3, "g/cm3": 1e3, "kg/mm^3": 1e9,
    "kg/mm3": 1e9, "g/mm^3": 1e6, "t/mm^3": 1e12,
    "1/k": 1.0, "1/c": 1.0, "1/°c": 1.0, "/k": 1.0,
    "w/(m*k)": 1.0, "w/(m·k)": 1.0, "w/m-k": 1.0, "w/(m.k)": 1.0, "w/m/k": 1.0, "w/(m*c)": 1.0,
    "j/(kg*k)": 1.0, "j/(kg·k)": 1.0, "j/kg-k": 1.0, "j/(kg.k)": 1.0, "j/kg/k": 1.0, "j/(kg*c)": 1.0,
    "": 1.0,
}


def evaluate_report(text: str, pkg: dict | None = None) -> dict:
    """ตรวจรายงานจาก add-on เทียบกับแพ็กเกจที่ส่งไป"""
    ini = parse_ini(text)
    rep = ini.get("report")
    if not rep:
        raise ValueError("ไม่ใช่ไฟล์รายงานจาก add-on RRSZW3D (ไม่มีหัวข้อ [report])")
    if rep.get("schema") != REPORT_SCHEMA:
        raise ValueError(f"รูปแบบรายงานไม่รองรับ: {rep.get('schema')!r}")

    checks: list[dict] = []

    def ck(key, ok, label, detail=""):
        checks.append({"key": key, "ok": ok, "label": label, "detail": detail})

    if pkg and rep.get("study") and rep["study"] != pkg["study"]["name"]:
        ck("study", False, "Study ไม่ตรงกัน",
           f"รายงานเป็นของ {rep['study']} แต่ค่าปัจจุบันคือ {pkg['study']['name']}")

    # วัสดุที่สร้างและค่าที่อ่านกลับ
    sent = {m["name"]: m for m in (pkg or {}).get("materials", [])}
    mats = []
    for sec, kv in sorted(ini.items()):
        if not sec.startswith("material."):
            continue
        name = kv.get("name", "?")
        st = kv.get("status", "")
        row = {"name": name, "status": st, "diffs": []}
        ok = not st.startswith("error")
        if name in sent:
            for key, _api, label in PROPS:
                want = sent[name]["values"].get(key)
                got = _f(kv.get(key))
                if want is None or got is None:
                    continue
                unit = kv.get(key + "_unit", "").strip().lower().replace(" ", "")
                factor = UNIT_TO_SI.get(unit)
                if factor is None:
                    row["diffs"].append(f"{label}: หน่วย {kv.get(key + '_unit')} ไม่รู้จัก")
                    continue
                got_si = got * factor
                if abs(got_si - want) > PROP_REL_TOL * max(abs(want), 1e-12):
                    ok = False
                    row["diffs"].append(f"{label}: ส่งไป {want:g} ได้กลับ {got_si:g}")
        row["ok"] = ok
        mats.append(row)
        ck(f"material:{name}", ok, f"วัสดุ {name}",
           st if ok else (st if st.startswith("error") else " · ".join(row["diffs"])))
    if pkg and mats:
        missing = [n for n in sent if n not in {m["name"] for m in mats}]
        if missing:
            ck("material:missing", False, "วัสดุที่ไม่ได้สร้าง", ", ".join(missing))

    assigned = rep.get("assigned")
    if assigned is not None:
        want = (pkg or {}).get("assign")
        ok = assigned != "" and rep.get("assign_status", "ok") == "ok" and (want is None or assigned == want)
        ck("assign", ok, "กำหนดวัสดุให้ชิ้นงาน",
           assigned if ok else f"{assigned or '-'} ({rep.get('assign_status', '')})")

    thk = _f(rep.get("sheet_metal_thickness_mm"))
    if thk is not None:
        want = (pkg or {}).get("study", {}).get("thickness_mm")
        if want is not None:
            ok = abs(thk - want) <= THK_TOL_MM
            ck("thickness", ok, "ความหนา Sheet Metal",
               f"โมเดล {thk:g} mm · แบบ {want:g} mm" + ("" if ok else " — ต้องแก้โมเดลหรือแบบให้ตรงกัน"))
    elif "sheet_metal_status" in rep:
        ck("thickness", None, "ความหนา Sheet Metal", rep.get("sheet_metal_status", ""))

    mass = _f(rep.get("mass_kg"))
    if mass is not None:
        ck("mass", mass > 0, "มวลชิ้นงาน", f"{mass:.3f} kg")

    oks = [c["ok"] for c in checks if c["ok"] is not None]
    return {
        "study": rep.get("study"), "zw3d_file": rep.get("zw3d_file"),
        "command": rep.get("command"), "addon_version": rep.get("addon_version"),
        "created_at": rep.get("created_at"),
        "mass_kg": mass, "sheet_metal_thickness_mm": thk,
        "materials": mats, "checks": checks,
        "ok": bool(oks) and all(oks),
    }
