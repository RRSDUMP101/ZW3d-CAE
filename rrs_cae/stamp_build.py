"""เขียน _build.py ก่อนแพ็กโปรแกรม: เวลาของ commit (UTC) และรหัส commit

รุ่นใหม่ใช้ค่านี้ตัดสินว่าตัวที่ค้างรันอยู่เก่ากว่าหรือไม่เมื่อเลขรุ่นเท่ากัน
รัน: python rrs_cae/stamp_build.py
"""
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


ts = git("show", "-s", "--format=%ct", "HEAD")
when = datetime.fromtimestamp(int(ts), timezone.utc) if ts.isdigit() else datetime.now(timezone.utc)
build = when.strftime("%Y-%m-%dT%H:%M:%SZ")
sha = git("rev-parse", "--short=7", "HEAD")
(HERE / "_build.py").write_text(f'BUILD = "{build}"\nSHA = "{sha}"\n', encoding="utf-8")
print("build", build, sha)
