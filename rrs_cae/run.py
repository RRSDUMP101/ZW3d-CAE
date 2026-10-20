"""จุดเริ่มสำหรับ PyInstaller — รองรับทั้งรันจากซอร์สและจากไฟล์ .exe"""
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(sys._MEIPASS)))
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rrs_cae.main import main   # noqa: E402

if __name__ == "__main__":
    main()
