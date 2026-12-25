"""บริการเบื้องหลัง — ประกอบข้อมูลจากฐานข้อมูลเข้ากับการคำนวณ"""
from __future__ import annotations

from .calc import chemistry, load, plate
from .db import repo
from . import photos as _photos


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


CAD_KEYS = ("L", "W", "floor", "cross", "rails", "edge", "spine", "front", "sides", "tail", "mounts")
CAD_KEYS_NEW = ("inner", "lower", "ribs", "sub")      # เพิ่มภายหลัง: นับเฉพาะเมื่อมี ลายเซ็นของแบบที่นำเข้าไว้ก่อนหน้าจึงไม่เปลี่ยน


# ค่าตั้งต้นที่รุ่นหลังเติมให้ในหมวดรูปทรง (normalize) — แบบที่นำเข้าก่อนมีค่านี้ ลายเซ็นตอนนำเข้าไม่มีค่านี้
# floor.weld = "continuous" เพิ่มใน 2.12: แบบที่นำเข้าใน 2.11 ไม่ได้แก้อะไรต้องไม่ขึ้นว่า "แก้แบบหลังนำเข้าแล้ว"
SIG_LATER_DEFAULTS = (("weld", "continuous"),)


def cad_changed(spec: dict, sig: str) -> bool:
    """แบบถูกแก้หลังนำเข้าหรือไม่ — เทียบได้ทั้งลายเซ็นของรุ่นนี้ และของรุ่นก่อนที่ยังไม่มีค่าตั้งต้นที่เพิ่มทีหลัง"""
    return sig not in (cad_sig(spec), cad_sig(spec, legacy=True))


def cad_sig(spec: dict, legacy: bool = False) -> str:
    """ลายเซ็นของรูปทรงโครงสร้างตอนนำเข้าจากไฟล์แบบ — ใช้บอกว่าแบบถูกแก้หลังนำเข้าหรือยัง (ภาพจาก CAD จะไม่ตรงกับที่คำนวณ)
    legacy = ลายเซ็นแบบรุ่นก่อน 2.12 (ไม่นับค่าตั้งต้นใน SIG_LATER_DEFAULTS)"""
    import hashlib
    import json
    try:
        s = _fea_body().normalize({k: v for k, v in (spec or {}).items() if k not in ("cad", "materials")})
    except (ValueError, KeyError, TypeError):
        return ""
    def canon(v):                               # ตัวเลขผ่านเบราว์เซอร์แล้ว 2.0 กลายเป็น 2 — เทียบเป็นทศนิยมเสมอ
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return v
        if isinstance(v, (int, float)):
            return round(float(v), 4)
        if isinstance(v, dict):                 # structural = True เป็นค่าตั้งต้น ฟอร์มเติมให้เอง ไม่ถือว่าแก้แบบ
            return {k: canon(x) for k, x in v.items() if not (k == "structural" and x is True)
                    and not (k == "between_rails" and x is False)
                    and not (legacy and (k, x) in SIG_LATER_DEFAULTS)}
        if isinstance(v, (list, tuple)):
            return [canon(x) for x in v]
        return str(v)
    keys = {**{k: s.get(k) for k in CAD_KEYS}, **{k: s[k] for k in CAD_KEYS_NEW if s.get(k) is not None}}
    text = json.dumps(canon(keys), sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _nolock():
    import contextlib
    return contextlib.nullcontext()


def fea_run(con, spec: dict, mid: int | None = None, save: bool = False, detail: bool = True, db=None,
            progress=None, workorder=None) -> dict:
    """วิเคราะห์โครงสร้างตามค่าที่กรอก และบันทึกลงทะเบียนแบบถ้าสั่ง

    progress(ร้อยละ, ข้อความ, ร้อยละเมื่อจบขั้น): ความคืบหน้าสำหรับหน้าต่างสถานะ (รุ่น 2.16)

    db = ตัวล็อกฐานข้อมูล (ถือเฉพาะตอนอ่าน/เขียนฐานข้อมูล ไม่ถือระหว่างคำนวณ ให้หน้าจออื่นใช้งานได้)"""
    db = db or _nolock()
    spec = {k: v for k, v in (spec or {}).items() if k != "materials"}
    with db:
        mats = fea_materials(con)
    res = _fea_body().analyze({**spec, "materials": mats}, detail=detail, progress=progress)
    res["spec"].pop("materials", None)
    from .fea import assist
    if progress:
        progress(98.0, "สรุปคำตอบเป็นภาษาคน" + (" และบันทึกลงทะเบียนแบบ" if save else ""), 99.5)
    res["answers"] = assist.answers(res)
    cad = res["spec"].get("cad")
    if isinstance(cad, dict) and cad.get("sig"):
        res["cad_changed"] = cad_changed(res["spec"], cad["sig"])
    res["pending"] = fea_pending(res)
    res["example"] = _fea_body().is_example(res["spec"])
    res["tomeasure"] = fea_tomeasure(con, res, mid)            # รุ่น 2.66: ค่าที่ต้องวัดจริง (รายการ ไม่ใช่ผลตัดสิน ไม่อยู่ในลายเซ็นผล)       # ค่าตัวอย่างของโปรแกรม: รายงานต้องประทับว่าห้ามใช้ผลิต
    with db:
        return _fea_run_db(con, res, spec, mid, save, workorder, mats)


def _fea_run_db(con, res: dict, spec: dict, mid: int | None, save: bool, workorder=None, mats=None) -> dict:
    res["offstock"] = fea_offstock(con, res)
    res["ready"] = fea_ready(res)
    row = repo.fea_model_get(con, mid) if mid else None
    # ไม่ได้สั่งบันทึก: เลขรายงานที่ส่งกลับคือฉบับล่าสุดในทะเบียน และบอกว่าผลบนจอตรงกับฉบับนั้นหรือไม่
    res["id"], res["rev"] = (mid, row["rev"]) if row else (None, None)
    res["saved"] = (bool(row) and _spec_sig(row["spec"]) == _spec_sig(res["spec"])
                    and _res_sig(row["summary"] or {}) == _res_sig(res))
    if save and row and row["kind"] != res["kind"]:
        # รุ่น 2.70: เลขแบบที่หน้าจอส่งมาไม่ใช่แบบเดียวกันแล้ว (เช่นค้างจากข้อมูลชุดก่อนกู้คืน) — ไม่เขียนฉบับใหม่ทับแบบคนละชนิด
        raise ValueError(f'บันทึกทับ "{row["name"]}" ไม่ได้: แบบในทะเบียนเป็นคนละชนิดกับแบบบนจอ — ใช้ "บันทึกเป็นแบบใหม่" แทน')
    if save:
        summary = {k: v for k, v in res.items() if k != "mesh"}
        mid = repo.fea_model_save(con, mid if row else None, res["name"] or "ไม่มีชื่อ", res["kind"], res["spec"],
                                  res["status"], summary, spec.get("so_no"))
        con.commit()
        row = repo.fea_model_get(con, mid)
        res["id"], res["rev"], res["saved"] = mid, row["rev"], True
        if workorder:
            # ใบสั่งงานช่างของผู้ช่วยแก้แบบ (2.63): เก็บกับฉบับที่เพิ่งบันทึก — ข้อมูลใช้ไม่ได้ไม่ทำให้การบันทึกฉบับล้ม แต่บอกเหตุกลับไป
            from .fea import workorder as wo_
            try:
                data = wo_.build(workorder, res["spec"], mats)
                repo.fea_work_add(con, mid, row["rev"], data)
                con.commit()
                res["workorder"] = wo_.brief(data)
            except ValueError as ex:
                res["workorder_err"] = str(ex)
    res["report_no"] = fea_report_no(res["id"], res["rev"])
    # รุ่น 2.61: การรับรองมาจากบันทึกเท่านั้น — ไม่อยู่ในผลที่เก็บกับฉบับ และไม่อยู่ในลายเซ็นผล
    res["approval"] = fea_approval(con, res["id"]) if res["id"] else None
    return res


def _lim_txt(v) -> str:
    """ค่าข้อกำหนดในข้อความ: จำนวนเต็มพิมพ์เต็ม ค่าที่โปรแกรมคิดเอง (เช่นแรงที่กระบอกดันได้) ปัดหนึ่งตำแหน่ง — เดิมพิมพ์ 12,809.75598"""
    v = float(v)
    return f"{v:,.0f}" if abs(v - round(v)) < 1e-6 else f"{v:,.1f}"


def _res_sig(r: dict) -> tuple:
    """ลายเซ็นของผล: รายงานในทะเบียนพิมพ์จากผลที่เก็บไว้ ถ้าผลบนจอต่างไป (โปรแกรมรุ่นใหม่คำนวณต่าง สต็อกเปลี่ยน) ต้องบันทึกใหม่"""
    return (r.get("status"), round(float((r.get("worst") or {}).get("util") or 0), 3),
            round(float((r.get("min_sf") or {}).get("value") or 0), 3),
            tuple(p.get("text") for p in r.get("pending") or []), tuple(r.get("offstock") or []))


def _spec_sig(spec: dict) -> str:
    """ลายเซ็นของค่าทั้งแบบ (ตัวเลขผ่านเบราว์เซอร์แล้ว 2.0 กลายเป็น 2 จึงเทียบเป็นทศนิยมเสมอ)"""
    import json

    def canon(v):
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return v
        if isinstance(v, (int, float)):
            return round(float(v), 4)
        if isinstance(v, dict):
            return {k: canon(x) for k, x in v.items() if k != "materials"}
        if isinstance(v, (list, tuple)):
            return [canon(x) for x in v]
        return str(v)
    # "v" = รุ่นของรูปแบบค่าแบบ ไม่ใช่ค่าของแบบ
    return json.dumps(canon({k: x for k, x in (spec or {}).items() if k != "v"}), sort_keys=True, ensure_ascii=False)


def fea_pending(res: dict) -> list:
    """สิ่งที่ยังไม่ได้ตรวจ ทำให้ "ผ่าน" ยังไม่ใช่คำตอบสุดท้าย: ค่าตั้งต้นที่ไม่ได้มาจากแบบ · น้ำหนักลงเพลารถ"""
    s = res["spec"]
    out = [{"key": "assumed", "text": str(a.get("t", "")), "p": list(a.get("p") or [])}
           for a in (s.get("assumed") or []) if isinstance(a, dict) and a.get("t")]
    if res["kind"] != "trailer" and not _fea_body().vehicle_ready(s.get("vehicle")):
        out.append({"key": "vehicle", "p": ["vehicle.wheelbase"],
                    "text": "น้ำหนักลงเพลารถยังไม่ได้ตรวจ — กรอกฐานล้อ ระยะหน้ากระบะ และน้ำหนักรถเปล่าในหัวข้อ \"รถที่ติดตั้ง\""})
    return out


def fea_tomeasure(con, res: dict, mid: int | None = None) -> dict:
    """ค่าที่ต้องวัดจริง (รุ่น 2.66): รายการแยกตามผู้วัด จากค่าของแบบและผลที่มีอยู่ · นับผลวัดที่บันทึกแล้วของแบบนี้ตามชนิด"""
    from . import fea_docs
    from .fea import tomeasure
    done = {}
    if mid and con is not None:
        try:
            for r in repo.fea_measures(con, int(mid)):
                kinds = {p.get("type") or r.get("type") for p in (r.get("points") or []) if isinstance(p, dict)} or {r.get("type")}
                for k in kinds:
                    if k:
                        done[k] = done.get(k, 0) + 1
        except Exception:                                      # ตารางผลวัดอ่านไม่ได้ = ไม่นับ (รายการยังออกได้)
            done = {}
    return tomeasure.build(res, fea_docs.label, done)


STAGES = {"new": "งานใหม่ ยังไม่ผลิต", "built": "คันที่ผลิตแล้ว"}


def fea_stage(spec: dict | None) -> str | None:
    """สถานะงาน: new = ยังไม่ผลิต (แก้แบบได้) · built = ผลิตแล้ว (เสริมได้อย่างเดียว) · None = ยังไม่ตอบ โปรแกรมไม่เดาให้"""
    v = (spec or {}).get("stage")
    return v if v in STAGES else None


def ready_state(items: list) -> str:
    """คำตัดสินของการ์ดสถานะงาน คิดจากรายการเท่านั้น (หน้าจอคิดซ้ำเองได้เมื่อผู้ใช้ตอบเรื่องค้าง โดยไม่ต้องวิเคราะห์ใหม่)"""
    sev = {i.get("sev") for i in items or []}
    return "nodata" if "nodata" in sev else "fail" if "block" in sev else "open" if "open" in sev else "pass"


def fea_ready(res: dict) -> dict:
    """การ์ดสถานะงาน (รุ่น 2.20): "งานนี้ส่งวิศวกรรับรองเพื่อสั่งผลิตได้หรือยัง — ถ้ายัง ต้องทำอะไรต่อ"

    รายการเดียวใช้ทุกที่ (การ์ดบนจอ · รายงาน) — sev: nodata = ยังเป็นค่าตัวอย่าง · block = ขวาง · open = ค้าง · note = หมายเหตุ
    act = คำสั่งบนหน้าจอที่พาไปทำต่อ: fix (แก้แบบ/เสริม ตามสถานะงาน) · prop (ลดพิกัด/ขอปรับเกณฑ์) · edit · editat · stage ·
    meas · see (ดูบนภาพ)   โปรแกรมไม่พูดคำว่า "พร้อมผลิต" เอง: สูงสุดคือ "ผ่านการคำนวณ ส่งวิศวกรรับรอง"
    ไม่อยู่ในลายเซ็นผล (_res_sig) จึงไม่ทำให้งานที่บันทึกไว้กลายเป็น "ยังไม่ได้บันทึก" """
    from .fea import criteria
    body = _fea_body()
    s = res["spec"]
    kind, stage = res["kind"], fea_stage(s)
    items = []

    def add(k, sev, text, act="", p=None, **kw):
        items.append({"k": k, "sev": sev, "text": text, "act": act, "p": list(p or []), **kw})

    if res.get("example"):
        add("example", "nodata", "ค่าในแบบยังเป็นค่าตัวอย่างของโปรแกรม — ผลนี้ยังใช้ตัดสินงานจริงไม่ได้ แก้ค่าให้ตรงแบบที่จะผลิตก่อน", "edit")
    title = {c["key"]: c["title"] for c in res.get("cases") or []}
    judged = [k for c in res.get("cases") or [] if not c.get("advisory") for k in c.get("checks") or []]
    rules = list(res.get("rules") or [])
    # --- ขวาง: โครงสร้างไม่ผ่าน (รวมตามชิ้นส่วน เอาข้อที่หนักที่สุดของแต่ละชิ้น) ---
    by_part = {}
    for k in judged:
        if k["status"] == "fail" and (k["label"] not in by_part or k["util"] > by_part[k["label"]]["util"]):
            by_part[k["label"]] = k
    worst = sorted(by_part.values(), key=lambda k: -k["util"])
    for k in worst[:3]:
        add("struct", "block", f'{k["label"]}: {k["what"]} เกินเกณฑ์ ({body.pct(k["util"])} % ของเกณฑ์) — กรณี{title.get(k["case"], "")}',
            "fix", case=k["case"])
    if len(worst) > 3:
        add("struct", "block", f"และอีก {len(worst) - 3} ชิ้นส่วนที่ยังไม่ผ่าน (ดูตารางผลด้านล่าง)", "fix")
    # --- ขวาง: ข้อกำหนดน้ำหนัก / พิกัดรถ / พิกัดกระบอก ---
    rfail = [r for r in rules if r["status"] == "fail"]
    balls = [r for r in rfail if kind == "trailer" and str(r.get("key") or "").startswith("ball")]
    if balls:                                                  # แรงกดลูกบอล: เกณฑ์เดียว หลายกรณี — แสดงเป็นเรื่องเดียว แก้ที่แบบ (ตำแหน่งเพลา)
        w = max(balls, key=lambda r: r["util"])
        add("rule", "block", f'แรงกดลูกบอลไม่อยู่ในข้อกำหนด {w.get("lower") or 0:g}–{w["limit"]:g} % ({len(balls)} กรณี) — '
            f'{w["what"].split(" — ")[-1]} {w["value"]:,.1f} %' + (" หัวลากถูกยก" if w["value"] < 0 else ""), "fix", rule="ball")
    for r in [r for r in rfail if r not in balls][:4]:
        add("rule", "block", f'{r["what"]}: {r["value"]:,.1f} {r.get("unit") or ""} — ข้อกำหนด ไม่เกิน {_lim_txt(r["limit"])} {r.get("unit") or ""}'.rstrip(),
            "prop", rule=r.get("key") or "")
    # --- ค้าง ---
    if not stage:
        add("stage", "open", "ยังไม่ได้ระบุว่างานนี้ผลิตไปแล้วหรือยัง — โปรแกรมใช้เลือกวิธีแก้ให้ถูก (เปลี่ยนขนาดเหล็ก หรือ เสริมโดยไม่รื้อของเดิม)",
            "stage", p=["stage"])
    for q in res.get("pending") or []:
        add(q.get("key") or "pending", "open", q.get("text") or "", "editat", p=q.get("p"))
    if res.get("mesh_note"):
        add("mesh", "open", res["mesh_note"], "editat", p=["mesh"])
    elif res.get("floor_mesh_note") or res.get("weld_mesh_note"):       # รุ่น 2.70: คำเตือน Mesh ของแผ่นพื้นต้องขึ้นในรายการงานค้างด้วย
        add("mesh", "open", res.get("floor_mesh_note") or res["weld_mesh_note"], "editat", p=["mesh"])
    for w in res.get("hoist_warn") or []:       # ช่วงยกของชุดยก (2.41): คำเตือน ไม่ใช่ผลตัดสิน — ค้างให้ตรวจกับของจริงก่อนส่งรับรอง
        add("hoist", "open", "ชุดยก: " + str(w.get("t") or ""), "editat", p=["lift.cyl_min" if w.get("k") == "fit" else "lift.cyl_max"])
    for w in res.get("hoist_check") or []:      # กำลัง/การชนของชุดยก (2.46): สูตรมือและรูปทั่วไป — ค้างให้ตรวจกับของจริงก่อนส่งรับรอง
        add("hoist_parts", "open", "ชุดยก: " + str(w.get("t") or ""), "editat",
            p=["lift.tilt_want" if w.get("k") == "stroke" else "lift.cyl_rod" if w.get("k") == "rod" else "lift.parts.pin_d"])
    off = res.get("offstock") or []
    if off:
        add("offstock", "open", f'คำนวณด้วยเหล็ก {", ".join(off)} ซึ่งไม่มีในสต็อก — เปลี่ยนเป็นเหล็กในสต็อก หรือสั่งเหล็กเกรดนี้มาผลิตจริง', "edit")
    marg = sorted([k for k in judged + rules if k["status"] == "marginal"], key=lambda k: -k["util"])
    if marg:
        m = marg[0]
        add("marginal", "open", f'ผ่านแบบเฉียดเกณฑ์ {len(marg)} ข้อ — มากสุด {m["label"]}: {m["what"]} {body.pct(m["util"])} % ของเกณฑ์ '
            "· ให้วิศวกรพิจารณาก่อนรับรอง", "see", case=m["case"] if m["case"] in title else "")
    est = any(str(r.get("basis") or "").startswith("ประมาณ") for r in rules)
    if est and stage == "built":
        add("weigh", "open", "คันนี้ผลิตแล้วแต่น้ำหนักยังเป็นค่าประมาณ — ชั่งคันจริงแล้วบันทึกในผลวัดจริง", "meas")
    # --- หมายเหตุ (พิมพ์เสมอ ไม่กันสถานะผ่าน) ---
    if est and stage != "built":
        add("est", "note", "น้ำหนักเป็นค่าประมาณจากโมเดล (ยังไม่มีของให้ชั่ง) — ชั่งคันแรกแล้วเทียบอีกครั้ง")
    for d in criteria.deviations(s):
        add("crit", "note", "เกณฑ์ที่แก้ต่างจากค่าตั้งต้น — " + d)
    for n in criteria.unchecked_rules(s):
        add("skip", "note", f"{n}: ไม่ได้ตรวจ (ไม่ได้กรอกเกณฑ์ข้อนี้)")
    return {"state": ready_state(items), "items": items, "stage": stage, "basis": criteria.basis(s),
            "unchecked": criteria.UNCHECKED, "scope": criteria.SCOPE, "criteria": criteria.rows(s)}


def fea_offstock(con, res: dict) -> list:
    """เกรดเหล็กที่แบบใช้แต่ไม่มีในสต็อก — ผลผ่านด้วยเหล็กเกรดสูงใช้ไม่ได้ถ้าผลิตด้วยเหล็กในสต็อก"""
    have = set(fea_stock(con)["stock"]["grades"])
    return sorted(g for g in (res.get("materials") or {}) if g not in have)


NEW_METHODS = (2, 12)     # รุ่นที่วิธีคิดเปลี่ยน (รัศมีมุม จุดยึดยุบได้ แผ่นพื้นยุบมาก) — ผลที่บันทึกก่อนนี้ต้องวิเคราะห์ใหม่ก่อนใช้


def fea_prog_version(sm: dict | None) -> tuple:
    """รุ่นโปรแกรมที่คำนวณผลที่บันทึกไว้ — ผลที่บันทึกก่อน 2.12 ไม่มีเลขรุ่น = (0,)"""
    try:
        return tuple(int(x) for x in str((sm or {}).get("program_version") or "0").split(".")[:2])
    except ValueError:
        return (0,)


def fea_workorder(con, mid: int, rev: int | None = None) -> dict | None:
    """ใบสั่งงานช่างที่เก็บกับฉบับ (ไม่มี = None)"""
    row = repo.fea_model_get(con, mid)
    return repo.fea_work_get(con, mid, int(rev or row["rev"])) if row else None


def fea_workorder_last(con, mid: int, upto: int | None = None) -> int | None:
    """ฉบับล่าสุด (ไม่เกิน upto) ที่มีใบสั่งงานช่าง — ใช้บอกทางในเอกสารของฉบับที่ไม่มีใบของตัวเอง"""
    revs = [r for (_m, r) in repo.fea_work_revs(con, mid) if upto is None or r <= upto]
    return max(revs) if revs else None


def fea_old_method(sm: dict | None) -> bool:
    """ผลที่บันทึกนี้คำนวณด้วยวิธีของโปรแกรมรุ่นก่อน 2.12 (ทะเบียนแบบ ประวัติ และการเทียบต้องบอก ไม่ใช่เฉพาะรายงาน)"""
    return bool(sm) and fea_prog_version(sm) < NEW_METHODS


# ------------------------------------------------ บันทึกผู้รับรอง ผูกกับฉบับ (รุ่น 2.61)
EVENT_TYPES = {"approve": "รับรอง", "withdraw": "ถอนการรับรอง"}
APPROVE_NAME = (2, 80)        # ความยาวชื่อที่พิมพ์
APPROVE_NOTE_MIN = 5          # เหตุผลขั้นต่ำเมื่อรับรองทั้งที่ยังมีเรื่องค้าง / เมื่อถอนการรับรอง


def _event_view(mid: int, ev: dict) -> dict:
    return {"id": ev["id"], "rev": ev["rev"], "type": ev["type"], "type_label": EVENT_TYPES.get(ev["type"], ev["type"]),
            "by": ev["by_name"], "date": ev["date"], "note": ev.get("note") or "", "state": ev.get("state") or "",
            "at": ev["created_at"], "report_no": fea_report_no(mid, ev["rev"])}


def _approval_of(mid: int, events: list) -> dict | None:
    """การรับรองที่มีผลอยู่ = เหตุการณ์ล่าสุดของแบบ ถ้าเป็นการรับรอง (ถอนแล้ว = ไม่มี)"""
    last = events[-1] if events else None
    return _event_view(mid, last) if last and last["type"] == "approve" else None


def fea_approval(con, mid: int) -> dict | None:
    return _approval_of(mid, repo.fea_events(con, mid))


def fea_events(con, mid: int) -> dict:
    ev = repo.fea_events(con, mid)
    return {"events": [_event_view(mid, x) for x in reversed(ev)], "approval": _approval_of(mid, ev)}


def _typed(v, label: str, lo: int, hi: int) -> str:
    t = " ".join(str(v or "").split())
    if len(t) < lo:
        raise ValueError(f"{label}: ยังไม่ได้กรอก" if not t else f"{label}สั้นเกินไป (อย่างน้อย {lo} ตัวอักษร)")
    if len(t) > hi:
        raise ValueError(f"{label}ยาวเกินไป (ไม่เกิน {hi} ตัวอักษร)")
    return t


def _event_date(v, saved_at: str | None) -> str:
    from datetime import date, datetime, timedelta
    try:
        d = datetime.strptime(str(v or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("วันที่รับรองไม่ถูกต้อง — ใช้รูปแบบ ปี-เดือน-วัน เช่น 2026-12-18") from None
    if d > date.today() + timedelta(days=1):
        raise ValueError(f"วันที่รับรอง ({d.isoformat()}) เป็นวันในอนาคต")
    sv = str(saved_at or "")[:10]
    if sv and d.isoformat() < sv:
        raise ValueError(f"วันที่รับรอง ({d.isoformat()}) ก่อนวันที่บันทึกฉบับนี้ ({sv}) — รับรองก่อนมีฉบับไม่ได้")
    return d.isoformat()


def fea_approve(con, data: dict) -> dict:
    """บันทึกการรับรองของฉบับล่าสุด ด้วยชื่อที่พิมพ์ — เพิ่มแถวในบันทึกเหตุการณ์ ไม่แตะค่าแบบและเลขรายงาน

    รับรองไม่ได้: ยังเป็นค่าตัวอย่าง · ไม่ผ่าน · คำนวณด้วยรุ่นเก่า · ไม่ใช่ฉบับล่าสุด · ฉบับนี้รับรองไว้แล้ว
    ยังมีเรื่องค้าง: รับรองได้เมื่อผู้รับรองพิมพ์เหตุผล (พิมพ์ในเอกสารส่งฝ่ายผลิตด้วย)
    โปรแกรมไม่ได้ตัดสินว่า "พร้อมผลิต": บันทึกนี้คือคำของผู้รับรอง หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ"""
    mid = _int((data or {}).get("id"), "เลขที่แบบ")
    row = repo.fea_model_get(con, mid)
    if not row:
        raise ValueError("ไม่พบแบบนี้ในทะเบียน")
    rev = int(data.get("rev") or row["rev"])
    if rev != row["rev"]:
        raise ValueError(f"รับรองได้เฉพาะฉบับล่าสุดที่บันทึกไว้ (R{row['rev']}) — ฉบับ R{rev} ไม่ใช่ฉบับล่าสุด")
    sm = row["summary"] or {}
    rd = sm.get("ready") or {}
    if not sm or not rd:
        raise ValueError("ฉบับนี้ยังไม่มีรายการสถานะงาน (ยังไม่ได้วิเคราะห์ หรือบันทึกด้วยโปรแกรมรุ่นก่อน 2.20) — วิเคราะห์และบันทึกใหม่ก่อนรับรอง")
    if fea_old_method(sm):
        raise ValueError("ฉบับนี้คำนวณด้วยวิธีของโปรแกรมรุ่นก่อน 2.12 — วิเคราะห์และบันทึกใหม่ก่อนรับรอง")
    items = rd.get("items") or []
    state = ready_state(items)
    if sm.get("example") or state == "nodata":
        raise ValueError(f"ฉบับ R{rev} ยังรับรองไม่ได้ — ค่าในแบบยังเป็นค่าตัวอย่างของโปรแกรม")
    if state == "fail" or sm.get("status") == "fail":
        nb = sum(1 for i in items if i.get("sev") == "block")
        raise ValueError(f"ฉบับ R{rev} ยังรับรองไม่ได้ — ไม่ผ่าน {nb} เรื่อง (ดูการ์ดสถานะงาน)" if nb else f"ฉบับ R{rev} ยังรับรองไม่ได้ — ผลไม่ผ่าน")
    ev = repo.fea_events(con, mid)
    cur = _approval_of(mid, ev)
    if cur and cur["rev"] == rev:
        raise ValueError(f"ฉบับ R{rev} รับรองไว้แล้ว โดย {cur['by']} วันที่ {cur['date']} — ถ้าจะเปลี่ยน ให้ถอนการรับรองก่อน")
    by = _typed(data.get("by"), "ชื่อผู้รับรอง", *APPROVE_NAME)
    saved_at = (repo.fea_rev_get(con, mid, rev) or {}).get("saved_at")
    day = _event_date(data.get("date"), saved_at)
    note = " ".join(str(data.get("note") or "").split())[:500]
    n_open = sum(1 for i in items if i.get("sev") == "open")
    if state == "open" and len(note) < APPROVE_NOTE_MIN:
        raise ValueError(f"ฉบับนี้ยังมีเรื่องค้าง {n_open} เรื่อง — ผู้รับรองต้องพิมพ์เหตุผลที่รับรองทั้งที่ยังค้าง ในช่องเหตุผล/หมายเหตุ")
    repo.fea_event_add(con, mid, rev, "approve", by, day, note, state)
    con.commit()
    return fea_events(con, mid)


def fea_withdraw(con, data: dict) -> dict:
    """ถอนการรับรองที่มีผลอยู่ — เพิ่มแถวใหม่ (แถวรับรองเดิมยังอยู่ในประวัติ) ต้องพิมพ์ชื่อและเหตุผล"""
    mid = _int((data or {}).get("id"), "เลขที่แบบ")
    if not repo.fea_model_get(con, mid):
        raise ValueError("ไม่พบแบบนี้ในทะเบียน")
    cur = fea_approval(con, mid)
    if not cur:
        raise ValueError("แบบนี้ไม่มีการรับรองที่มีผลอยู่ จึงไม่มีอะไรให้ถอน")
    by = _typed(data.get("by"), "ชื่อผู้ถอนการรับรอง", *APPROVE_NAME)
    note = _typed(data.get("note"), "เหตุผลที่ถอนการรับรอง", APPROVE_NOTE_MIN, 500)
    from datetime import date
    repo.fea_event_add(con, mid, cur["rev"], "withdraw", by, date.today().isoformat(), note, None)
    con.commit()
    return fea_events(con, mid)


def fea_models(con) -> list[dict]:
    out = []
    evs = {}
    for x in repo.fea_events(con):
        evs.setdefault(x["model_id"], []).append(x)
    for r in repo.fea_models(con):
        sm = r["summary"] or {}
        ap = _approval_of(r["id"], evs.get(r["id"]) or [])
        out.append({"id": r["id"], "name": r["name"], "kind": r["kind"], "status": r["status"],
                    "rev": r["rev"], "so_no": r["so_no"], "updated_at": r["updated_at"],
                    "customer": r["spec"].get("customer") or "", "cad_file": (r["spec"].get("cad") or {}).get("file") or "",
                    "report_no": fea_report_no(r["id"], r["rev"]),
                    "pending": len(sm.get("pending") or []), "offstock": sm.get("offstock") or [],
                    "payload_kg": r["spec"].get("payload_kg"),
                    "body_kg": (sm.get("mass") or {}).get("body_kg"),
                    "min_sf": (sm.get("min_sf") or {}).get("value"),
                    "worst": sm.get("worst"), "old_method": fea_old_method(sm),
                    "program_version": sm.get("program_version"),
                    "ready": (sm.get("ready") or {}).get("state"),
                    "approval": ap and {**ap, "current": ap["rev"] == r["rev"]}})
    return out


def fea_section(text: str, con=None) -> dict:
    """คุณสมบัติหน้าตัด + คำเรียกภาษาไทย · ส่ง con มาด้วย = บอกว่าเป็นเหล็กที่มีในสต็อกหรือไม่"""
    from .fea import sections
    out = {**sections.parse(text).to_dict(), **sections.describe(text)}
    if con is not None:
        out.update(_section_stock(out["pieces"], fea_stock(con)["stock"]))
    return out


def _section_stock(pieces: list, stock: dict) -> dict:
    """หน้าตัดนี้ทำจากเหล็กในสต็อกได้หรือไม่: เหล็กกล่อง/ท่อ = ต้องมีขนาดนั้น · ชิ้นพับและเหล็กแบน = ต้องมีแผ่นหนาเท่านั้น"""
    from .fea import assist, sections
    tubes = []
    for t in stock["tubes"]:
        q = sections.describe(t)["pieces"][0]
        tubes.append((q["kind"], tuple(sorted(v for k, v in q["dims"].items() if k != "t")), q["dims"]["t"]))
    missing = []
    for q in pieces:
        d, kind = q["dims"], q["kind"]
        if kind in ("box", "pipe"):
            key = (kind, tuple(sorted(v for k, v in d.items() if k not in ("t", "r"))), d["t"])   # รัศมีมุมที่วัดได้ไม่ใช่ขนาดใหม่
            ok = any(k == key[0] and s == key[1] and abs(t - key[2]) < 0.011 for k, s, t in tubes)
            why = "ไม่มีขนาดนี้ในรายการท่อ/เหล็กกล่อง"
        elif kind in assist.BENT or kind == "flat":
            ok = any(abs(float(p) - d["t"]) < 0.011 for p in stock["plates"])
            why = f"ไม่มีเหล็กแผ่นหนา {d['t']:g} มม."
        else:
            ok, why = False, "ไม่อยู่ในรายการสต็อก"
        if not ok:
            missing.append(f"{q['label']} — {why}")
    return {"stock": not missing, "stock_note": " · ".join(missing)}


def _fea_spec(con, spec: dict) -> dict:
    return {**{k: v for k, v in (spec or {}).items() if k != "materials"}, "materials": fea_materials(con)}


def fea_capacity(con, spec: dict, db=None, progress=None) -> dict:
    _fea_body()
    from .fea import assist
    with db or _nolock():
        full = _fea_spec(con, spec)
    return assist.capacity(full, progress=progress)


def fea_mount(con, spec: dict, opts=None, db=None) -> dict:
    """รุ่น 2.68: แนะนำตำแหน่งจุดติดตั้งชุดยก (หูยก · จุดหมุนบนเฟรมล่าง · บานพับ) — ข้อมูลช่วยตัดสินใจ ไม่บันทึกอะไร"""
    _fea_body()
    from .fea import mountfit
    with db or _nolock():
        full = _fea_spec(con, spec)
    return mountfit.run(full, opts)


# ------------------------------------------------------------ รุ่น 2.57: คลังชุดยก · คลังกระบอก · ไฟล์งาน
LIB_KEY = "fea_lib"
LIB_KINDS = {"kit": "kits", "cyl": "cyls"}
JOBFILE = "rrs-cae-job"
JOBFILE_V = 1


def fea_lib(con) -> dict:
    """คลังชุดยกและคลังกระบอกของเครื่องนี้ (เก็บในตาราง setting — สำรอง/กู้คืนไปพร้อมฐานข้อมูล)"""
    import json
    raw = repo.setting_get(con, LIB_KEY, "")
    try:
        d = json.loads(raw) if raw else {}
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    return {v: [it for it in (d.get(v) or []) if isinstance(it, dict) and it.get("name")] for v in LIB_KINDS.values()}


def _lib_store(con, lib: dict) -> dict:
    import json
    for v in LIB_KINDS.values():
        lib[v] = sorted(lib.get(v) or [], key=lambda it: str(it["name"]).lower())
    repo.setting_set(con, LIB_KEY, json.dumps(lib, ensure_ascii=False))
    con.commit()
    return fea_lib(con)


def fea_lib_save(con, data: dict) -> dict:
    """บันทึกชุดยกหรือกระบอกของคันบนจอเข้าคลัง (ชื่อซ้ำ = แทนรายการเดิม) — data: kind · name · lift (ค่าชุดยกจากฟอร์ม)"""
    body = _fea_body()
    kind = (data or {}).get("kind")
    if kind not in LIB_KINDS:
        raise ValueError("คลัง: ไม่รู้จักชนิดรายการ (ใช้ kit = ชุดยก · cyl = กระบอก)")
    lift = data.get("lift") if isinstance(data.get("lift"), dict) else {}
    if kind == "kit":
        item = body.kit_item_from(lift, data.get("name"))
    else:
        src = data.get("item") if isinstance(data.get("item"), dict) else {k: lift.get(p) for k, p in body.CYL_TO_LIFT.items()}
        item = body.cyl_item_clean(src, data.get("name") if data.get("name") is not None else lift.get("cyl_name"))
    lib = fea_lib(con)
    rows = [it for it in lib[LIB_KINDS[kind]] if str(it["name"]).strip().lower() != item["name"].lower()]
    replaced = len(rows) != len(lib[LIB_KINDS[kind]])
    lib[LIB_KINDS[kind]] = rows + [item]
    return {**_lib_store(con, lib), "saved": item["name"], "replaced": replaced}


def fea_lib_delete(con, kind: str, name: str) -> dict:
    if kind not in LIB_KINDS:
        raise ValueError("คลัง: ไม่รู้จักชนิดรายการ (ใช้ kit = ชุดยก · cyl = กระบอก)")
    lib = fea_lib(con)
    key = str(name or "").strip().lower()
    rows = [it for it in lib[LIB_KINDS[kind]] if str(it["name"]).strip().lower() != key]
    if len(rows) == len(lib[LIB_KINDS[kind]]):
        raise ValueError(f"คลัง: ไม่พบรายการชื่อ \"{name}\"")
    lib[LIB_KINDS[kind]] = rows
    return _lib_store(con, lib)


def _mats_used(v, out: set) -> set:
    if isinstance(v, dict):
        for k, x in v.items():
            if k in ("mat", "pin_mat") and isinstance(x, str) and x:
                out.add(x)
            else:
                _mats_used(x, out)
    elif isinstance(v, list):
        for x in v:
            _mats_used(x, out)
    return out


def fea_jobfile_export(con, spec: dict) -> dict:
    """ไฟล์งาน: แบบบนจอเป็นไฟล์เดียว ส่งให้เครื่องอื่นเปิดได้ (ไม่มีผลคำนวณ ภาพแบบ ZW3D รูปถ่าย หรือผลวัด — เครื่องปลายทางวิเคราะห์เอง)"""
    import copy
    import datetime
    import re
    from . import __version__
    from .fea.specver import SPEC_VERSION
    body = _fea_body()
    mats = fea_materials(con)
    src = {k: v for k, v in (spec or {}).items() if k not in ("materials", "cad", "id", "rev")}
    try:
        norm = body.normalize({**copy.deepcopy(src), "materials": mats})
    except (ValueError, KeyError, TypeError) as ex:
        raise ValueError(f"ส่งออกไม่ได้ — แบบนี้ยังมีค่าที่ผิด แก้ในฟอร์มก่อน: {ex}") from None
    for k in ("materials", "cad", "id", "rev"):
        norm.pop(k, None)
    norm["v"] = SPEC_VERSION
    name = str(norm.get("name") or "").strip() or "งานไม่มีชื่อ"
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("._")[:60] or "rrs_job"
    used = sorted(_mats_used(norm, set()))
    return {"filename": f"{safe}.rrsjob.json",
            "file": {"format": JOBFILE, "format_v": JOBFILE_V, "app": __version__,
                     "exported": datetime.datetime.now().isoformat(timespec="seconds"), "name": name, "kind": norm.get("kind"),
                     "cad_file": ((spec or {}).get("cad") or {}).get("file") or "",
                     "materials": {m: mats[m] for m in used if m in mats}, "spec": norm}}


def fea_jobfile_import(con, data) -> dict:
    """อ่านไฟล์งานจากเครื่องอื่น → ค่าแบบที่ผ่านการตรวจของโปรแกรมรุ่นนี้ (ยังไม่บันทึกลงทะเบียน ผู้ใช้วิเคราะห์และบันทึกเอง)"""
    import copy
    from .fea.specver import SPEC_VERSION, migrate_saved, version_of
    body = _fea_body()
    if not isinstance(data, dict) or data.get("format") != JOBFILE or not isinstance(data.get("spec"), dict):
        raise ValueError("ไฟล์นี้ไม่ใช่ไฟล์งานของ RRS CAE — ใช้ไฟล์ .rrsjob.json ที่ได้จากปุ่ม \"ส่งออกงาน\"")
    try:
        fv = int(data.get("format_v") or 0)
    except (TypeError, ValueError):
        fv = 0
    spec = copy.deepcopy(data["spec"])
    app = str(data.get("app") or "")
    if fv > JOBFILE_V or version_of(spec) > SPEC_VERSION:
        raise ValueError(f"ไฟล์งานนี้สร้างจากโปรแกรมรุ่นใหม่กว่าเครื่องนี้ (รุ่น {app or 'ไม่ทราบ'}) — อัปเดตโปรแกรมบนเครื่องนี้ก่อนแล้วนำเข้าใหม่")
    if spec.get("kind") not in ("dump", "flat", "trailer"):
        raise ValueError("ไฟล์งานนี้ไม่มีชนิดของแบบ (กระบะดั้มพ์ / พื้นเรียบ / หางลาก) — ไฟล์อาจเสียหรือถูกแก้ด้วยมือ")
    spec = migrate_saved(spec)
    for k in ("materials", "cad", "id", "rev"):
        spec.pop(k, None)
    mats = fea_materials(con)
    miss = sorted(m for m in _mats_used(spec, set()) if m not in mats)
    if miss:
        fm = data.get("materials") if isinstance(data.get("materials"), dict) else {}
        txt = ", ".join(f"{m}" + (f" (จุดคราก {fm[m].get('fy'):g} MPa)" if isinstance(fm.get(m), dict) and fm[m].get("fy") else "") for m in miss)
        raise ValueError(f"นำเข้าไม่ได้ — เครื่องนี้ยังไม่มีเกรดเหล็กที่แบบนี้ใช้: {txt} · เพิ่มเกรดนี้ในหน้า \"ใบเซอร์ / วัสดุ\" ของเครื่องนี้ก่อน แล้วนำเข้าใหม่")
    try:
        norm = body.normalize({**spec, "materials": mats})
    except (ValueError, KeyError, TypeError) as ex:
        raise ValueError(f"นำเข้าไม่ได้ — ค่าในไฟล์ไม่ผ่านการตรวจของโปรแกรมรุ่นนี้: {ex}") from None
    norm.pop("materials", None)
    notes = []
    if data.get("cad_file"):
        notes.append(f"ภาพแบบจาก ZW3D ({data['cad_file']}) ไม่ได้ติดมากับไฟล์งาน — ผลคำนวณไม่เปลี่ยน แต่ภาพ 3 มิติจะเป็นภาพจากโมเดลคำนวณ")
    return {"spec": norm, "name": norm.get("name") or data.get("name") or "", "app": app,
            "exported": str(data.get("exported") or ""), "notes": notes}


def fea_stock(con) -> dict:
    """เหล็กที่มีในสต็อกสำหรับผู้ช่วยแก้แบบ: ค่าที่ผู้ใช้บันทึกไว้ หรือค่าตั้งต้น + ความหนาแผ่นจากทะเบียนใบเซอร์"""
    import json
    _fea_body()
    from .fea import assist
    cert = sorted({float(r["thk"]) for r in con.execute("SELECT DISTINCT thk FROM cert WHERE thk > 0")})
    raw = repo.setting_get(con, "fea_stock", "")
    saved = None
    if raw:
        try:
            saved = json.loads(raw)
        except ValueError:
            saved = None
    if saved:
        stock = assist.stock_of(saved)
    else:
        stock = assist.stock_of({"plates": sorted(set(assist.DEFAULT_STOCK["plates"]) | set(cert))})
    return {"stock": stock, "saved": bool(saved), "cert_plates": cert, "default": assist.stock_of(None)}


def fea_stock_save(con, data: dict) -> dict:
    """บันทึกรายการสต็อก — ข้อความขนาดท่อที่อ่านไม่ออกจะถูกแจ้งกลับ ไม่บันทึกแบบเงียบ ๆ"""
    import json
    _fea_body()
    from .fea import assist, sections
    if data.get("reset"):
        repo.setting_set(con, "fea_stock", "")
        con.commit()
        return fea_stock(con)
    bad = []
    for t in data.get("tubes") or []:
        try:
            sections.parse(str(t))
        except (ValueError, IndexError, AttributeError):
            bad.append(str(t))
    if bad:
        raise ValueError("อ่านขนาดเหล็กไม่ออก: " + ", ".join(bad) + " — ตัวอย่างที่ถูก: box 100x50x3")
    plates = []
    for v in data.get("plates") or []:
        try:
            plates.append(float(v))
        except (TypeError, ValueError):
            raise ValueError(f"ความหนาแผ่น '{v}' ไม่ใช่ตัวเลข") from None
    if not plates:
        raise ValueError("ต้องมีความหนาเหล็กแผ่นอย่างน้อยหนึ่งค่า")
    known = {k.lower(): k for k in fea_materials(con)}
    grades = [str(g).strip() for g in data.get("grades") or [] if str(g).strip()]
    unknown = [g for g in grades if g.lower() not in known]
    if unknown:
        raise ValueError("ไม่รู้จักเกรดเหล็ก: " + ", ".join(unknown) + " — เกรดที่โปรแกรมมี: " + ", ".join(known.values()))
    grades = list(dict.fromkeys(known[g.lower()] for g in grades))
    stock = assist.stock_of({"plates": plates, "tubes": data.get("tubes") or [], "grades": grades,
                             "brake_len": data.get("brake_len"), "bend_t": data.get("bend_t")})
    repo.setting_set(con, "fea_stock", json.dumps(stock, ensure_ascii=False))
    con.commit()
    return fea_stock(con)


def fea_proposal(con, spec: dict, db=None, progress=None) -> dict:
    """ข้อเสนอทางเลือกของแบบบนจอ (ยังไม่ผ่านผู้ช่วยแก้แบบ): น้ำหนักบรรทุกที่แนะนำและเกณฑ์ที่ต้องขอปรับ

    คืน {"proposal": dict | None, "rated": น้ำหนักบรรทุกพิกัด} — proposal เป็น None เมื่อแบบผ่านทุกข้อที่พิกัดเดิม"""
    _fea_body()
    from .fea import assist, body
    with db or _nolock():
        full = _fea_spec(con, spec)
    rated = float(body.normalize(full)["payload_kg"])
    if rated <= 0:
        raise ValueError("ต้องกรอกน้ำหนักบรรทุกพิกัดมากกว่า 0 ก่อนขอข้อเสนอทางเลือก")
    pr = assist.proposal(full, progress=progress)
    return {"proposal": pr, "rated": rated}


def fea_advise_job(con, spec: dict, mode: str = "redesign", focus: str = "all", ball: str = "fix"):
    """เตรียมงานแก้แบบ: คืนฟังก์ชันที่รันได้นอกเธรดฐานข้อมูล (รับ progress callback)"""
    _fea_body()
    from .fea import assist
    full = _fea_spec(con, spec)
    stock = fea_stock(con)["stock"]
    mode = "retrofit" if mode == "retrofit" else "redesign"
    focus = "strength" if focus == "strength" else "all"
    ball = "info" if ball == "info" and focus == "strength" else "fix"

    def work(progress=None) -> dict:
        out = assist.advise(full, stock=stock, mode=mode, progress=progress, focus=focus, ball=ball)
        if out.get("spec"):
            out["spec"].pop("materials", None)
        return out
    return work


def fea_advise(con, spec: dict, mode: str = "redesign") -> dict:
    return fea_advise_job(con, spec, mode)()


# ------------------------------------------------- ตรวจผลซ้ำด้วย CalculiX
def ccx_find(con) -> str | None:
    """หาตัวแก้ CalculiX: ค่าที่ตั้งไว้ → ตัวแปร RRS_CCX → PATH · รับได้ทั้งไฟล์และโฟลเดอร์ (เช่น โฟลเดอร์ PrePoMax)"""
    import os
    import shutil
    from pathlib import Path
    names = ("ccx_dynamic.exe", "ccx_static.exe", "ccx.exe", "ccx", "ccx_dynamic", "ccx_static")
    for cand in (repo.setting_get(con, "ccx_path"), os.environ.get("RRS_CCX")):
        if not cand:
            continue
        p = Path(cand.strip().strip('"')).expanduser()
        if p.is_file():
            return str(p)
        if p.is_dir():
            for sub in ("", "Solver", "solver", "bin"):
                for n in names:
                    if (p / sub / n).is_file():
                        return str(p / sub / n)
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    return None


def fea_inp(con, spec: dict, case: str) -> dict:
    """ไฟล์ CalculiX .inp ของกรณีโหลดที่เลือก"""
    import re
    body = _fea_body()
    from .fea import calculix
    m, meta = body.build(_fea_spec(con, spec), inner_dofs=False)     # 2.77: ไฟล์ CalculiX แทนได้เฉพาะโมเดลคานแบบไม่มีองศาอิสระภายใน
    name = re.sub(r"[^A-Za-z0-9_-]", "_", f"rrs_fea_{meta['spec']['kind']}_{case}")
    return {"name": name + ".inp", "text": calculix.to_inp(m, case, name)}


def fea_ccx(con, spec: dict, case: str, timeout: int = 600, db=None, progress=None) -> dict:
    """แก้โมเดลเดียวกันด้วย CalculiX แล้วเทียบกับผลของ RRS FEA: แรงที่จุดรองรับและระยะเคลื่อนตัว"""
    import os
    import re
    import subprocess
    import time
    import numpy as np
    with db or _nolock():
        exe = ccx_find(con)
        full = _fea_spec(con, spec) if exe else None
    if not exe:
        raise ValueError("ยังไม่พบตัวแก้ CalculiX — ใส่ตำแหน่งโฟลเดอร์ PrePoMax หรือไฟล์ ccx ในช่องตั้งค่าก่อน")
    body = _fea_body()
    from .fea import calculix, solver
    say = progress or (lambda *_a: None)
    say(3.0, "สร้าง Mesh ของแบบนี้", 8.0)
    # 2.77: เทียบบนโมเดลแบบเดียวกัน — CalculiX ไม่มีกติกาเอว/ขาตั้งงอได้และการบิดงอของปีก จึงสร้างโมเดลแบบไม่มีองศาอิสระภายในของคาน
    # (inner_dofs=False = โมเดลแบบรุ่น 2.75) ทั้งฝั่ง RRS และไฟล์ .inp · ผลของโมเดลเต็มแสดงเป็นแถวข้อมูลท้ายตาราง
    m, meta = body.build(full, inner_dofs=False)
    lc = next((c for c in m.cases if c.name == case), None)
    if lc is None:
        raise ValueError(f"ไม่พบกรณีโหลด '{case}'")
    t_rrs = "แก้สมการด้วย RRS FEA (ผลที่จะใช้เทียบ)"
    say(8.0, t_rrs, 10.0)
    r = solver.solve(m, (lambda q, q2: say(8.0 + 37.0 * q, t_rrs, 8.0 + 37.0 * q2)) if progress else None)[case]
    say(45.0, "เขียนไฟล์ .inp ส่งให้ CalculiX", 50.0)
    work = repo.DATA_DIR / "ccx"
    work.mkdir(parents=True, exist_ok=True)
    job = re.sub(r"[^A-Za-z0-9_]", "_", f"rrs_{meta['spec']['kind']}_{case}")
    for ext in ("inp", "dat", "frd", "sta", "cvg", "12d"):
        (work / f"{job}.{ext}").unlink(missing_ok=True)
    sids: dict = {}
    (work / f"{job}.inp").write_text(calculix.to_inp(m, case, job, shell_print=("floor",), shell_ids=sids,
                                                     open_springs=set((r.get("contact") or {}).get("open") or ())),
                                     encoding="ascii")
    t0 = time.time()
    say(50.0, f"CalculiX กำลังแก้โมเดลเดียวกัน ({len(m.xyz):,} จุด) — โปรแกรมภายนอก ไม่รายงานความคืบหน้าระหว่างทาง", 90.0)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    from .fea import cancel
    from types import SimpleNamespace
    try:
        proc = subprocess.Popen([exe, job], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                creationflags=flags, errors="replace",
                                env=calculix.run_env())   # 2.75: ตัวแก้สมการของ CalculiX เธรดเดียว (หลายเธรดผิดเป็นครั้งคราว)
    except OSError as e:
        raise ValueError(f"เรียก CalculiX ไม่ได้: {e}") from e
    try:
        while True:                                  # รอเป็นช่วงสั้น ๆ: งานถูกยกเลิก (2.73) หรือเกินเวลา = หยุดโปรแกรมภายนอกด้วย
            try:
                so, se = proc.communicate(timeout=0.3)
                break
            except subprocess.TimeoutExpired:
                cancel.check()
                if time.time() - t0 > timeout:
                    raise ValueError(f"CalculiX ใช้เวลาเกิน {timeout} วินาที — ลองเพิ่มขนาด Mesh") from None
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        proc.communicate()
        raise
    p = SimpleNamespace(stdout=so, stderr=se)
    secs = round(time.time() - t0, 1)                # เวลาของ CalculiX อย่างเดียว (ไม่รวมการแก้โมเดลเต็มของ RRS ข้างล่าง)
    say(90.0, "อ่านผลของ CalculiX และเทียบกับ RRS FEA", 99.0)
    dat = work / f"{job}.dat"
    d = calculix.read_dat(dat.read_text(errors="replace")) if dat.is_file() else {"u": {}, "rf": {}}
    if not d["u"]:
        tail = " ".join((p.stdout or "").split()[-40:])
        raise ValueError(f"CalculiX ไม่ได้ผลลัพธ์ — {tail or p.stderr}")
    gf = lc.info["gf"]
    labels = meta["sup"][lc.support]["labels"]
    rows = []
    nr = body._node_reac(r, labels)                  # จุดตรึง + สปริงของจุดยึด/แชสซี (2.12)
    # CalculiX: แรงที่จุดตรึงจาก RF · จุดที่ยึดด้วยสปริง = -k × (ระยะเคลื่อนของจุดนี้ - ปลายอีกข้าง) จากผลของ ccx เอง
    cz = {n: d["rf"].get(n, [0, 0, 0])[2] for n in labels if 2 in m.supports.get(lc.support, {}).get(n, ())}
    for node, dof, k, _sup, other in m.springs_for(lc.support):
        if dof == 2 and node in labels and node in d["u"] and (other is None or other in d["u"]):
            cz[node] = cz.get(node, 0.0) - k * (d["u"][node][2] - (d["u"][other][2] if other is not None else 0.0))
    for lab in sorted(set(labels.values())):
        ns = [n for n, l in labels.items() if l == lab]
        a = sum(nr.get(n, 0.0) for n in ns) / body.G * 1000 / gf
        b = sum(cz.get(n, 0.0) for n in ns) / body.G * 1000 / gf
        rows.append({"what": f"น้ำหนักลง{lab}", "unit": "กก.", "rrs": a, "ccx": b})
    ids = np.array(sorted(d["u"]))
    uc = np.array([d["u"][i] for i in ids])
    ur = r["u"][ids, :3]
    k = int(np.abs(ur[:, 2]).argmax())
    rows.append({"what": "ระยะยุบที่จุดยุบมากสุด", "unit": "มม.", "rrs": float(-ur[k, 2]) / gf,
                 "ccx": float(-uc[k, 2]) / gf})
    rows.append({"what": "ระยะเคลื่อนตัวสูงสุดทั้งโมเดล", "unit": "มม.", "rrs": float(np.abs(ur).max()) / gf,
                 "ccx": float(np.abs(uc).max()) / gf})
    rows += _ccx_floor_rows(m, meta, lc, r, calculix.read_stress(dat.read_text(errors="replace")), sids, gf)
    note = ""
    mf, metaf = body.build(full)
    inn = metaf.get("inner") or {}
    if inn.get("leg") or inn.get("warp"):
        rf = solver.solve(mf)[case]
        rows.append({"what": "ระยะเคลื่อนตัวสูงสุด — โมเดลเต็มของ RRS (เอว/ขาตั้งงอได้ · การบิดงอของปีก) เทียบค่า CalculiX ข้างบน",
                     "unit": "มม.", "rrs": float(np.abs(rf["u"][:, :3]).max()) / gf, "ccx": float(np.abs(uc).max()) / gf, "info": True})
        note = ("การเทียบนี้ใช้โมเดลคานแบบที่ CalculiX แทนได้ (หน้าตัดหมุนตามจุดต่อทั้งก้อน ไม่คิดเอว/ขาตั้งงอและการบิดงอของปีก) "
                "ทั้งสองโปรแกรม จึงเป็นการตรวจตัวแก้สมการ ไม่ได้ตรวจกติกาคานของรุ่น 2.77 — ผลในตารางตรวจของงานใช้โมเดลเต็ม "
                "ซึ่งต่างจากค่าที่เทียบตรงนี้ได้ (ดูแถวข้อมูลท้ายตาราง)")
    for row in rows:
        ref = max(abs(row["rrs"]), abs(row["ccx"]))
        row["diff_pct"] = 100 * (row["ccx"] - row["rrs"]) / ref if ref > 1e-9 else 0.0
    rms = float(np.sqrt((uc[:, 2] ** 2).mean() / max((ur[:, 2] ** 2).mean(), 1e-30)))
    worst = max(abs(x["diff_pct"]) for x in rows if not x.get("info"))
    return {"case": case, "title": lc.title, "rows": rows, "shape_ratio": rms, "max_diff_pct": worst,
            "agree": "good" if worst <= 5 else "fair" if worst <= 15 else "poor",
            "exe": exe, "seconds": secs, "file": str(work / f"{job}.inp"),
            "nodes": len(m.xyz), "note": note}


CCX_HOT_R = 100.0       # มม. — รัศมีรอบจุดต่อแข็งเกร็งและจุดรองรับที่ความเค้นแผ่นขึ้นกับ Mesh (ยอดเฉพาะจุด) ไม่นำมาเทียบ


def _ccx_floor_rows(m, meta, lc, r, S: dict, sids: dict, gf: float) -> list:
    """เทียบความเค้นแผ่นพื้น RRS กับ CalculiX ที่ผิวแผ่น ณ จุดเกาส์ — นอกรัศมี 100 มม. จากตัวต่อและจุดรองรับ
    (ที่จุดต่อ ความเค้นโตขึ้นเรื่อย ๆ เมื่อ Mesh ละเอียดขึ้น ทั้งสองโปรแกรม จึงแสดงเป็นข้อมูลแยก ไม่นำมาตัดสินว่าตรงกัน)"""
    import numpy as np
    from .fea import calculix
    X = m.coords
    floor = [(e, k) for e, k in sids.items() if m.shells[k].group == "floor" and e in S]
    if not floor:
        return []
    hot = set(m.supports.get(lc.support, {})) | set(meta.get("hot") or [])
    hot |= {n for b in m.beams if b.rigid for n in (b.n1, b.n2)} | set(meta.get("weld_nodes") or [])
    hot |= {n for n, _f in lc.node_forces}
    H = X[sorted(hot)] if hot else np.zeros((0, 3))
    conn = np.array([m.shells[k].nodes for _e, k in floor])
    if len(H):
        P = X[conn.ravel()]
        d = np.full(len(P), np.inf)
        for a in range(0, len(H), 256):                      # ทีละชุด ไม่จองเมทริกซ์ระยะทั้งก้อน
            d = np.minimum(d, np.linalg.norm(P[:, None, :] - H[None, a:a + 256, :], axis=2).min(axis=1))
        near = (d.reshape(conn.shape) < CCX_HOT_R).any(axis=1)
    else:
        near = np.zeros(len(floor), bool)
    rv = np.array([float(r["shell_vm"][k]) for _e, k in floor])
    cv = np.array([calculix.shell_surface_vm(S[e]) for e, _k in floor])
    unit = "MPa" + (f" (× {gf:g})" if abs(gf - 1) > 1e-9 else "")
    out = []
    if (~near).any():
        out.append({"what": f"ความเค้นแผ่นพื้นสูงสุด (ห่างจุดต่อ/จุดรองรับเกิน {CCX_HOT_R:g} มม.)", "unit": unit,
                    "rrs": float(rv[~near].max()), "ccx": float(np.nanmax(cv[~near])), "key": "floor_vm"})
    if near.any():
        out.append({"what": "ยอดความเค้นแผ่นพื้นที่จุดต่อ (ขึ้นกับขนาด Mesh — แสดงเป็นข้อมูล ไม่นำมาเทียบ)", "unit": unit,
                    "rrs": float(rv[near].max()), "ccx": float(np.nanmax(cv[near])), "key": "floor_vm_hot", "info": True})
    return out


# ------------------------------------------------------------ ผลวัดจริง (2.12 B1–B5)
def _measure_mod():
    _fea_body()
    from .fea import measure
    return measure


def fea_measure_meta() -> dict:
    m = _measure_mod()
    return {"types": m.TYPES, "refs": m.REFS, "supports": m.SUPPORTS, "faces": m.FACES, "members": m.MEMBERS,
            "params": m.PARAMS, "tol": {k: list(v) for k, v in m.TOL.items()}}


def _measure_view(row: dict) -> dict:
    m = _measure_mod()
    row = dict(row)
    row["no"] = m.mno(row["id"])
    row["type_label"] = m.TYPES.get(row["type"], {}).get("label", row["type"])
    row["photos"] = _photos.norm(row.get("photos"))
    return row


def fea_measures(con, mid: int) -> dict:
    if not repo.fea_model_get(con, mid):
        raise ValueError("ไม่พบแบบนี้ในทะเบียน — บันทึกผลวิเคราะห์ก่อน แล้วจึงบันทึกผลวัด")
    return {"measures": [_measure_view(r) for r in repo.fea_measures(con, mid)], **fea_measure_meta()}


def _model_spec(con, mid: int, spec: dict | None) -> tuple[dict, dict]:
    row = repo.fea_model_get(con, mid)
    if not row:
        raise ValueError("ไม่พบแบบนี้ในทะเบียน — บันทึกผลวิเคราะห์ก่อน แล้วจึงบันทึกผลวัด")
    return row, _fea_spec(con, spec or row["spec"])


def _int(v, label: str) -> int:
    try:
        return int(str(v).strip()) if v not in (None, "") else 0
    except ValueError:
        raise ValueError(f"{label}ไม่ถูกต้อง ('{str(v)[:20]}') — ต้องเป็นตัวเลข") from None


def fea_measure_save(con, data: dict) -> dict:
    """บันทึกผลวัด 1 ชุดของแบบในทะเบียน (ตรวจค่าก่อน ข้อความไทยบอกช่องที่ผิด)"""
    m = _measure_mod()
    if not isinstance(data, dict):
        raise ValueError("ข้อมูลผลวัดไม่ถูกต้อง — กรอกผ่านแบบฟอร์มผลวัด")
    mid = _int(data.get("model_id"), "เลขที่แบบ")
    row, full = _model_spec(con, mid, data.get("spec"))
    meas_id = _int(data.get("id"), "เลขที่ผลวัด") or None
    if meas_id:                                  # แก้ผลวัดเดิม: ต้องเป็นของแบบนี้ (ตรวจก่อนตรวจค่า ข้อความจะได้ตรงเรื่อง)
        old = repo.fea_measure_get(con, meas_id)
        if not old:
            raise ValueError("ไม่พบผลวัดที่จะแก้ (อาจถูกลบไปแล้ว) — บันทึกเป็นผลวัดใหม่")
        if int(old["model_id"]) != mid:
            raise ValueError("ผลวัดนี้เป็นของแบบอื่น แก้จากแบบนี้ไม่ได้ — เปิดแบบที่บันทึกผลวัดนี้ไว้")
    raw = data.get("rec") or {}
    rec = m.clean(raw, full)
    rec["rev"] = _int(data.get("rev"), "ฉบับของแบบ") or row["rev"]
    # รูปถ่ายจัดการผ่านปลายทางรูปเท่านั้น (2.13): แก้ผลวัดแล้วรูปเดิมยังอยู่ ฟอร์มที่เปิดค้างไว้ส่งรายการเก่ามาก็ไม่ทับรูปใหม่
    rec["photos"] = (old or {}).get("photos") if meas_id else None
    meas_id = repo.fea_measure_save(con, mid, rec, meas_id)
    con.commit()
    return {"measure": _measure_view(repo.fea_measure_get(con, meas_id))}


def fea_measure_delete(con, meas_id: int) -> dict:
    repo.fea_measure_delete(con, meas_id)
    con.commit()
    _photos.remove_all(meas_id)
    return {"ok": True}


def fea_model_delete(con, mid: int) -> dict:
    ap = fea_approval(con, mid)
    if ap:                                   # รุ่น 2.61: แบบที่รับรองแล้วลบทิ้งไม่ได้ — ถอนการรับรองก่อน (มีชื่อและเหตุผลในบันทึก)
        nm = (repo.fea_model_get(con, mid) or {}).get("name") or ""
        raise ValueError(f'แบบ "{nm}" มีฉบับที่รับรองแล้ว ({ap["report_no"]} โดย {ap["by"]} วันที่ {ap["date"]}) จึงลบไม่ได้ '
                         "— ถ้าต้องลบจริง ให้ถอนการรับรองก่อน")
    ids = [r["id"] for r in repo.fea_measures(con, mid)]
    repo.fea_model_delete(con, mid)
    con.commit()
    for i in ids:
        _photos.remove_all(i)
    return {"ok": True}


# ------------------------------------------------------------ รูปถ่ายประกอบผลวัด (2.13 ขั้น 3)
def _photo_owner(con, mid: int, meas_id: int) -> dict:
    """ผลวัดต้องมีอยู่และเป็นของแบบที่เปิดอยู่ — ตรวจแบบเดียวกับการแก้ผลวัด"""
    if not meas_id:
        raise ValueError("บันทึกผลวัดก่อน แล้วจึงเพิ่มรูปถ่าย")
    row = repo.fea_measure_get(con, meas_id)
    if not row:
        raise ValueError("ไม่พบผลวัดนี้ (อาจถูกลบไปแล้ว) — เปิดรายการผลวัดใหม่")
    if int(row["model_id"]) != int(mid):
        raise ValueError("ผลวัดนี้เป็นของแบบอื่น จัดการรูปจากแบบนี้ไม่ได้ — เปิดแบบที่บันทึกผลวัดนี้ไว้")
    return row


def _photo_find(row: dict, f: str) -> tuple[list, int]:
    ps = _photos.norm(row.get("photos"))
    i = next((k for k, p in enumerate(ps) if p.get("f") and p["f"] == f), -1)
    if i < 0:
        raise ValueError("ไม่พบรูปนี้ในผลวัดนี้ (อาจถูกลบไปแล้ว)")
    return ps, i


def fea_measure_photos(con, mid: int, meas_id: int) -> dict:
    row = _photo_owner(con, mid, meas_id)
    return {"photos": _photos.norm(row.get("photos")), "max_n": _photos.MAX_N, "max_mb": _photos.MAX_MB}


def fea_measure_photo_add(con, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("ข้อมูลรูปไม่ถูกต้อง — เพิ่มรูปจากหน้าผลวัดจริง")
    mid = _int(data.get("model_id"), "เลขที่แบบ")
    meas_id = _int(data.get("id"), "เลขที่ผลวัด")
    row = _photo_owner(con, mid, meas_id)
    ps = _photos.norm(row.get("photos"))
    if sum(1 for p in ps if p.get("f")) >= _photos.MAX_N:
        raise ValueError(f"ผลวัดชุดนี้มีรูปครบ {_photos.MAX_N} รูปแล้ว — ลบรูปที่ไม่ใช้ก่อน หรือแยกเป็นผลวัดอีกชุด")
    img = _photos.decode(data.get("data"))
    th = None
    if data.get("thumb"):
        try:
            th = _photos.decode(data.get("thumb"), "ภาพย่อ")
        except ValueError:
            th = None
    p = _photos.store(meas_id, img, th, str(data.get("name") or ""), data.get("caption"))
    ps.append(p)
    try:
        repo.fea_measure_photos_set(con, meas_id, ps)
        con.commit()
    except Exception:
        _photos.remove(meas_id, p)
        raise
    return {"photo": p, "photos": ps}


def fea_measure_photo_caption(con, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("ข้อมูลรูปไม่ถูกต้อง")
    mid = _int(data.get("model_id"), "เลขที่แบบ")
    meas_id = _int(data.get("id"), "เลขที่ผลวัด")
    row = _photo_owner(con, mid, meas_id)
    ps, i = _photo_find(row, str(data.get("f") or ""))
    ps[i] = {**ps[i], "caption": _photos.caption(data.get("caption"))}
    repo.fea_measure_photos_set(con, meas_id, ps)
    con.commit()
    return {"photo": ps[i], "photos": ps}


def fea_measure_photo_delete(con, mid: int, meas_id: int, f: str) -> dict:
    row = _photo_owner(con, mid, meas_id)
    ps, i = _photo_find(row, f)
    p = ps.pop(i)
    repo.fea_measure_photos_set(con, meas_id, ps)
    con.commit()
    _photos.remove(meas_id, p)
    return {"ok": True, "photos": ps}


def fea_measure_photo_file(con, mid: int, meas_id: int, f: str, thumb: bool = False) -> tuple[bytes, str]:
    """ไฟล์รูป (หรือภาพย่อ) — ต้องเป็นรูปในรายการของผลวัดนี้ และผลวัดเป็นของแบบนี้"""
    row = _photo_owner(con, mid, meas_id)
    ps, i = _photo_find(row, f)
    name = (ps[i].get("t") or ps[i]["f"]) if thumb else ps[i]["f"]
    try:
        return _photos.read(meas_id, name)
    except FileNotFoundError:
        raise ValueError("ไฟล์รูปนี้หายจากโฟลเดอร์ข้อมูล (อาจกู้คืนข้อมูลที่ไม่มีรูปมา) — ลบรายการรูปนี้แล้วเพิ่มใหม่") from None


def fea_measure_photos_report(con, row: dict) -> list[dict]:
    """รูปของผลวัด 1 ชุดสำหรับรายงาน: ภาพฝังในหน้า + คำอธิบาย (ไฟล์หาย = บอกว่าหาย ไม่ล่ม)"""
    out = []
    for k, p in enumerate(_photos.norm(row.get("photos")), 1):
        src, why = _photos.embed(row["id"], p) if p.get("f") else (None, None)
        out.append({"i": k, "src": src, "caption": p.get("caption") or "", "file": bool(p.get("f")), "why": why})
    return out


def _measure_load(con, meas_id: int, spec: dict | None):
    row = repo.fea_measure_get(con, meas_id)
    if not row:
        raise ValueError("ไม่พบผลวัดนี้")
    model, full = _model_spec(con, row["model_id"], spec)
    return row, model, full


def fea_measure_compare(con, meas_id: int, spec: dict | None = None, db=None, progress=None) -> dict:
    """เทียบผลวัดกับโมเดล (แบบที่ส่งมา หรือฉบับล่าสุดในทะเบียน) แล้วเก็บผลไว้พิมพ์ในรายงาน"""
    m = _measure_mod()
    with db or _nolock():
        row, model, full = _measure_load(con, meas_id, spec)
    with m.reporting(progress, 2, "คำนวณโมเดลตามการทดสอบ"):
        out = m.compare(full, row)
    if progress:
        progress(97.0, "เทียบค่าที่วัดกับค่าของโมเดลทุกจุด", 99.0)
    out.update(no=m.mno(meas_id), date=row["date"], serial_no=row.get("serial_no"), id=meas_id,
               model_rev=model["rev"], from_saved=spec is None, type_label=m.TYPES[row["type"]]["label"],
               params=m.params_for(full, row), instrument=row.get("instrument"), cal_cert=row.get("cal_cert"),
               operator=row.get("operator"), load_desc=row.get("load_desc"))
    with db or _nolock():
        if spec is None:                       # เก็บเฉพาะผลที่เทียบกับฉบับในทะเบียน (รายงานพิมพ์จากฉบับนั้น)
            repo.fea_measure_result(con, meas_id, out, model["rev"])
            con.commit()
    return out


def fea_measure_calibrate(con, meas_id: int, param: str, spec: dict | None = None, db=None, progress=None) -> dict:
    """ปรับเทียบทีละเรื่องจากผลวัดชุดนี้ — คืนแบบที่ปรับแล้ว (ยังไม่บันทึก ผู้ใช้ตรวจแล้วกดวิเคราะห์/บันทึกเอง)"""
    m = _measure_mod()
    with db or _nolock():
        row, model, full = _measure_load(con, meas_id, spec)
    with m.reporting(progress, m.CAL_RUNS.get(param, 3), "ปรับค่าแล้วคำนวณโมเดลตามการทดสอบ"):
        out = m.calibrate(full, row, param, mid=meas_id)
    if progress:
        progress(97.0, "สรุปค่าที่ปรับเทียบ", 99.0)
    if out.get("spec"):
        out["spec"].pop("materials", None)
        out["spec"].pop("test", None)
    out["no"] = m.mno(meas_id)
    return out


def fea_fy_certs(con, spec: dict) -> dict:
    """กำลังครากจากใบเซอร์ในทะเบียนของเหล็กแต่ละชิ้นส่วน (ตามเกรดและความหนา) — ข้อมูลประกอบ ไม่เปลี่ยนค่าที่ใช้คำนวณ
    ไม่มีใบเซอร์ = เตือน · ใบเซอร์ต่ำกว่าค่าที่ใช้คำนวณ = แบบกับของจริงไม่ตรงกัน ให้ตรวจ"""
    m = _measure_mod()
    body = _fea_body()
    s = body.normalize(_fea_spec(con, spec))
    mats = fea_materials(con)
    heats_ = [h for h in repo.heats_all(con) if h.get("ys")]
    rows = []
    for g, lab in m.MEMBERS.items():
        path = (body.ASBUILT_PATHS.get(g) or [""])[0].split(".")[0]
        grp = s.get(path) if path else None
        if not isinstance(grp, dict) or not (grp.get("sec") or grp.get("t")):
            continue
        t = m.nominal_t(s, g)
        mat = grp.get("mat") or "SS400"
        used = float((mats.get(mat) or {}).get("fy") or 0)
        cand = [h for h in heats_ if h.get("grade_name") == mat and (t is None or h.get("thk") is None
                                                                      or abs(float(h["thk"]) - t) <= 0.3)]
        lo = min(cand, key=lambda h: h["ys"]) if cand else None
        st = "none" if not lo else ("fail" if float(lo["ys"]) < used else "pass")
        rows.append({"g": g, "label": lab, "mat": mat, "t": t, "fy_used": used,
                     "fy_cert": float(lo["ys"]) if lo else None, "heat": lo["heat_no"] if lo else None,
                     "cert": lo["cert_no"] if lo else None, "n": len(cand), "status": st,
                     "text": (f"ไม่มีใบเซอร์ของ {mat} หนา {t:g} มม. ในทะเบียน — ใช้ค่าขั้นต่ำตามมาตรฐาน {used:g} MPa" if not lo else
                              f"ใบเซอร์ {lo['cert_no']} Heat {lo['heat_no']}: {float(lo['ys']):g} MPa "
                              + ("ต่ำกว่าค่าที่ใช้คำนวณ — แบบกับของจริงไม่ตรงกัน ให้ตรวจ" if st == "fail" else
                                 f"≥ ค่าที่ใช้คำนวณ {used:g} MPa"))})
    return {"rows": rows}
