"""บริการเบื้องหลัง — ประกอบข้อมูลจากฐานข้อมูลเข้ากับการคำนวณ"""
from __future__ import annotations

from .calc import chemistry, load, plate
from .db import repo


def grade_map(con) -> dict[str, dict]:
    return {g["name"]: g for g in repo.grades_all(con)}


def heats(con) -> list[dict]:
    gm = grade_map(con)
    return [chemistry.enrich(h, gm.get(h.get("grade_name")))
            for h in repo.heats_all(con)]


def lowest_heat(con, grade_name: str) -> dict | None:
    mine = [h for h in repo.heats_all(con)
            if h.get("grade_name") == grade_name and h.get("ys")]
    return min(mine, key=lambda h: h["ys"]) if mine else None


def ensure_materials(con, grade_name: str, df_mat: float = 1.5) -> list[dict]:
    """สร้าง Material Card ตั้งต้นให้เกรดนี้ ถ้ายังไม่มี"""
    have = {m["name"] for m in repo.materials_all(con)}
    std = f"{grade_name}_STD_DESIGN"
    if std not in have:
        repo.material_upsert(con, {
            "name": std, "grade_name": grade_name, "src": "STD",
            "heat_id": None, "df_mat": df_mat,
            "note": "ค่าขั้นต่ำตามมาตรฐาน ใช้กับงานออกแบบและขออนุมัติแบบทุกงาน"})
    lo = lowest_heat(con, grade_name)
    if lo:
        nm = f"{grade_name}_CERT_H{lo['heat_no']}"
        if nm not in have:
            repo.material_upsert(con, {
                "name": nm, "grade_name": grade_name, "src": "CERT",
                "heat_id": lo["id"], "df_mat": df_mat,
                "note": f"ล็อตที่ YS ต่ำสุดในสต็อก ({lo['ys']:.0f} MPa) "
                        f"ใช้เช็กกรณีเลวร้ายสุดของเหล็กที่มีจริง"})
    con.commit()
    return repo.materials_all(con)


def design_state(con) -> dict:
    """สถานะการออกแบบปัจจุบัน — โหลด วัสดุ และผลประเมิน"""
    body = repo.body_active(con)
    gm = grade_map(con)
    mats = repo.materials_all(con)
    primary = next((m for m in mats if m["src"] == "STD"), None)
    grade_name = primary["grade_name"] if primary else "SS400"
    grade = gm.get(grade_name) or gm["SS400"]
    df_mat = float(primary["df_mat"]) if primary else 1.5

    summ = load.summary(body)
    p = summ["selected"]["p_design"]
    thk = float(body.get("design_thk") or 2.0)
    span = float(body.get("design_span") or 400)
    return {"body": body, "grade": grade, "materials": mats,
            "df_mat": df_mat, "load": summ,
            "pressure": p, "thk": thk, "span": span,
            "eval": plate.evaluate(p, span, thk, grade, df_mat)}


def matrix_for(con, thk: float, span: float) -> dict:
    body = repo.body_active(con)
    gm = grade_map(con)
    mats = repo.materials_all(con)
    primary = next((m for m in mats if m["src"] == "STD"), None)
    grade = gm.get(primary["grade_name"]) if primary else gm["SS400"]
    df_mat = float(primary["df_mat"]) if primary else 1.5
    summ = load.summary(body)
    p = summ["selected"]["p_design"]
    return {
        "pressure": p,
        "grade": grade,
        "df_mat": df_mat,
        "thicknesses": plate.THICKNESSES,
        "spans": plate.SPANS,
        "cells": plate.matrix(p, grade, df_mat),
        "current": plate.evaluate(p, span, thk, grade, df_mat),
        "suggestions": plate.suggest(p, grade, df_mat)[:4],
    }


def import_pdf(con, path: str, store_as: str | None = None) -> dict:
    """อ่านใบเซอร์ PDF แล้วบันทึกลงฐานข้อมูล"""
    from .parser import base
    res = base.parse_file(path)
    cert = dict(res["cert"])
    if store_as:
        cert["pdf_path"] = store_as
    gm = grade_map(con)
    if cert.get("grade_name") not in gm:
        res["warnings"].append(
            f"ยังไม่รู้จักเกรด {cert.get('grade_name')} ในตารางค่ามาตรฐาน "
            f"ต้องเพิ่มก่อนจึงจะคำนวณ FEA ได้")
        cert["grade_name"] = None

    cert_id = repo.cert_upsert(con, cert)
    added, updated = [], []
    for h in res["heats"]:
        hid, created = repo.heat_upsert(con, cert_id, h)
        (added if created else updated).append(h["heat_no"])
    con.commit()

    checks = []
    for h in res["heats"]:
        ck = chemistry.ce_check(h)
        checks.append({"heat_no": h["heat_no"], "ce_ok": ck["ok"],
                       "ce_calc": ck["calc"], "ce_cert": ck["cert"],
                       "label": ck["label"]})
        if ck["ok"] is False:
            res["warnings"].append(
                f"Heat {h['heat_no']}: CE ที่คำนวณ {ck['calc']:.3f} "
                f"ไม่ตรงกับใบเซอร์ {ck['cert']} — ตรวจค่าที่อ่านได้")
    return {"cert_no": cert["cert_no"], "cert_id": cert_id,
            "added": added, "updated": updated,
            "warnings": res["warnings"], "checks": checks,
            "parser": res.get("parser")}
