"""Package TuniSkill-DID (Track 06) into the official DS2 submission archive."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_ARCHIVE = "[DS22026-2027-Track#6]TuniSkill-DID-3BIS-Chabbouh_Bchir_Riahi_Naili.zip"
EXCLUDE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "staticfiles",
    "media",
    "node_modules",
    ".idea",
    ".vscode",
}
EXCLUDE_EXTS = {".pyc", ".pyo", ".pyd", ".log", ".tmp"}


def package_submission(archive_name: str = DEFAULT_ARCHIVE) -> Path:
    out_path = ROOT / archive_name
    count = 0
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for name in filenames:
                if name == archive_name or name.endswith(".zip"):
                    continue
                if Path(name).suffix.lower() in EXCLUDE_EXTS:
                    continue
                full = Path(dirpath) / name
                rel = full.relative_to(ROOT)
                zf.write(full, rel)
                count += 1
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Packaged {count} files into {out_path} ({size_mb:.2f} MB)")
    print("Email to: homework.isg@gmail.com")
    print("Subject:  [DS22026-2027-Track#6]TuniSkill-DID-3BIS-Chabbouh_Bchir_Riahi_Naili")
    print("Team:     Mohamed Najib Chabbouh, Emna Bchir, Moemen Riahi, Bilel Naili")
    return out_path


if __name__ == "__main__":
    package_submission()
