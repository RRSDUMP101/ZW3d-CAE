"""ดึง header ของ ZW3D WuKong 2027 API จาก Reference Manual (CHM) ของ ZWSOFT

ใช้ตรวจว่า add-on คอมไพล์ผ่านกับ header จริงของรุ่น 2027 บนเครื่องที่ไม่มี ZW3D
(เช่น CI บน Linux) ไม่ได้ใช้ตอน build จริง — ตอน build บน Windows ให้ใช้โฟลเดอร์ api
ที่มากับ ZW3D ตามคู่มือ API Introduction

    python tools/zw3d_headers.py <โฟลเดอร์ปลายทาง>

ต้องมีคำสั่ง 7z (แพ็กเกจ p7zip-full) สำหรับแตกไฟล์ CHM
header เป็นลิขสิทธิ์ของ ZWSOFT จึงดาวน์โหลดใหม่ทุกครั้ง ไม่เก็บไว้ใน repo
"""
from __future__ import annotations

import glob
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

CHM_URL = ("https://dl.zwsoft.com/market/website_file/ZW3D/"
           "ZW3D_Reference_Manual_2027.chm")
# dl.zwsoft.com ปฏิเสธคำขอที่ไม่ได้มาจากหน้าดาวน์โหลด (Referer ACL)
REFERER = "https://www.zwsoft.com/support/zw3d-devdoc"


def download(dest: str) -> None:
    req = urllib.request.Request(CHM_URL, headers={
        "Referer": REFERER, "User-Agent": "Mozilla/5.0 (RRS CAE header check)"})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    with open(dest, "rb") as f:
        if f.read(4) != b"ITSF":
            raise SystemExit("ไฟล์ที่ได้ไม่ใช่ CHM — ZWSOFT อาจย้ายลิงก์ ตรวจที่ " + REFERER)


def rebuild(src: str, out: str) -> int:
    """แปลงหน้า *_8h_source.html (doxygen) กลับเป็นไฟล์ .h"""
    os.makedirs(out, exist_ok=True)
    names = []
    for f in glob.glob(os.path.join(src, "*_8h_source.html")):
        t = open(f, encoding="utf-8", errors="replace").read()
        m = re.search(r'<div class="title">([^<]+)</div>', t)
        if not m:
            continue
        name = m.group(1).strip()
        lines: dict[int, str] = {}
        for s in t.split('<div class="line">')[1:]:
            s = re.split(r'<div class="ttc"|<!-- fragment -->|<hr class="footer"|<!-- start footer', s)[0]
            no = re.search(r'<span class="lineno">(.*?)</span>', s, re.S)
            if not no:
                continue
            num = re.sub(r"<[^>]+>", "", no.group(1)).strip()
            if not num.isdigit():
                continue
            code = re.sub(r"<[^>]+>", "", s[no.end():])
            lines[int(num)] = html.unescape(code).replace("\xa0", " ")
        if lines:
            body = "\n".join(lines.get(i, "") for i in range(1, max(lines) + 1))
            with open(os.path.join(out, name), "w", encoding="utf-8") as fh:
                fh.write(body + "\n")
            names.append(name)
    # VXApi.h ตัวจริงมากับ ZW3D และรวม header ทั้งหมด ทำตัวแทนแบบเดียวกัน
    with open(os.path.join(out, "VXApi.h"), "w", encoding="utf-8") as fh:
        fh.write("#pragma once\n")
        fh.writelines(f'#include "{n}"\n' for n in sorted(names) if n.startswith("zwapi_"))
    return len(names)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    out = os.path.abspath(argv[0])
    if not shutil.which("7z"):
        raise SystemExit("ต้องติดตั้ง 7z ก่อน (เช่น apt-get install p7zip-full)")
    with tempfile.TemporaryDirectory() as tmp:
        chm = os.path.join(tmp, "ref.chm")
        download(chm)
        subprocess.run(["7z", "x", "-y", f"-o{tmp}/chm", chm], check=True,
                       stdout=subprocess.DEVNULL)
        n = rebuild(os.path.join(tmp, "chm"), out)
    print(f"{n} headers -> {out}")
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
