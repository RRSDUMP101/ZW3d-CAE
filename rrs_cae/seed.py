"""นำเข้าใบเซอร์ชุดแรกเข้าฐานข้อมูล

รัน:  python -m rrs_cae.seed /path/to/certs/*.pdf
ถ้าไม่ระบุ path จะมองหาใน data/certs/
"""
from __future__ import annotations

import sys
from pathlib import Path

from .db import repo
from . import service


def main(argv: list[str]) -> int:
    paths: list[Path] = []
    for a in argv:
        p = Path(a).expanduser()
        if p.is_dir():
            paths += sorted(p.glob("*.pdf"))
        elif p.is_file():
            paths.append(p)
    if not paths:
        paths = sorted(repo.CERT_DIR.glob("*.pdf"))
    if not paths:
        print("ไม่พบไฟล์ PDF ให้ระบุ path หรือวางไฟล์ไว้ใน", repo.CERT_DIR)
        return 1

    con = repo.connect()
    repo.init(con)

    total_added = total_updated = 0
    problems: list[str] = []
    for p in paths:
        try:
            dest = repo.CERT_DIR / p.name
            if p.resolve() != dest.resolve():
                dest.write_bytes(p.read_bytes())
            r = service.import_pdf(con, str(dest), store_as=str(dest))
        except Exception as e:                        # noqa: BLE001
            problems.append(f"{p.name}: {e}")
            print(f"  ข้าม  {p.name}  —  {e}")
            continue
        total_added += len(r["added"])
        total_updated += len(r["updated"])
        bits = []
        if r["added"]:
            bits.append("เพิ่ม " + ", ".join(r["added"]))
        if r["updated"]:
            bits.append("อัปเดต " + ", ".join(r["updated"]))
        print(f"  {p.name:<22} ใบเซอร์ {r['cert_no']}  {'; '.join(bits)}")
        for w in r["warnings"]:
            print(f"      เตือน: {w}")

    heats = repo.heats_all(con)
    grades = {h.get("grade_name") for h in heats if h.get("grade_name")}
    for g in grades:
        service.ensure_materials(con, g)

    print(f"\nรวมในทะเบียนตอนนี้ {len(heats)} Heat "
          f"(เพิ่มใหม่ {total_added} อัปเดต {total_updated})")
    lo = min((h for h in heats if h.get("ys")), key=lambda h: h["ys"],
             default=None)
    if lo:
        print(f"YS ต่ำสุดในสต็อก {lo['ys']:.0f} MPa  Heat {lo['heat_no']}  "
              f"หนา {lo['thk']:g} มม.")
    for m in repo.materials_all(con):
        print("  วัสดุ:", m["name"])
    if problems:
        print("\nอ่านไม่ได้", len(problems), "ไฟล์:")
        for x in problems:
            print("   ", x)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
