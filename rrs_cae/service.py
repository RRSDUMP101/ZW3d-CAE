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


# ------------------------------------------------------------------ RRS FEA
def _fea_body():
    """โหลดตัวแก้ตอนใช้งาน — ส่วนอื่นของโปรแกรม (ใบเซอร์ ส่งออก ZW3D) ทำงานได้แม้เครื่องไม่มี numpy"""
    try:
        from .fea import body
    except ImportError as e:
        raise ValueError("RRS FEA ต้องใช้ numpy — ติดตั้งด้วยคำสั่ง pip install numpy") from e
    return body


def fea_materials(con) -> dict:
    """วัสดุสำหรับ FEA: ค่าในตัวโปรแกรม ทับด้วยค่ามาตรฐานรายเกรดในฐานข้อมูล"""
    out = {n: {"E": v[0], "nu": v[1], "density": v[2], "fy": v[3]}
           for n, v in _fea_body().MATERIALS.items()}
    for g in repo.grades_all(con):
        out[g["name"]] = {"E": g["e_mpa"], "nu": g["poisson"], "density": g["density"],
                          "fy": g["ys_min"]}
    return out


def fea_report_no(mid: int | None, rev: int | None) -> str:
    return f"RRS-FEA-{int(mid):04d}-R{int(rev or 1)}" if mid else "ยังไม่ได้บันทึก"


def fea_run(con, spec: dict, mid: int | None = None, save: bool = False, detail: bool = True) -> dict:
    """วิเคราะห์โครงสร้างตามค่าที่กรอก และบันทึกลงทะเบียนแบบถ้าสั่ง"""
    spec = {k: v for k, v in (spec or {}).items() if k != "materials"}
    res = _fea_body().analyze({**spec, "materials": fea_materials(con)}, detail=detail)
    res["spec"].pop("materials", None)
    res["id"], res["rev"] = mid, None
    if save:
        summary = {k: v for k, v in res.items() if k != "mesh"}
        mid = repo.fea_model_save(con, mid, res["name"] or "ไม่มีชื่อ", res["kind"], res["spec"],
                                  res["status"], summary, spec.get("so_no"))
        con.commit()
        row = repo.fea_model_get(con, mid)
        res["id"], res["rev"] = mid, row["rev"]
    res["report_no"] = fea_report_no(res["id"], res["rev"])
    return res


def fea_models(con) -> list[dict]:
    out = []
    for r in repo.fea_models(con):
        sm = r["summary"] or {}
        out.append({"id": r["id"], "name": r["name"], "kind": r["kind"], "status": r["status"],
                    "rev": r["rev"], "so_no": r["so_no"], "updated_at": r["updated_at"],
                    "report_no": fea_report_no(r["id"], r["rev"]),
                    "payload_kg": r["spec"].get("payload_kg"),
                    "body_kg": (sm.get("mass") or {}).get("body_kg"),
                    "min_sf": (sm.get("min_sf") or {}).get("value"),
                    "worst": sm.get("worst")})
    return out


def fea_section(text: str) -> dict:
    from .fea import sections
    return sections.parse(text).to_dict()
