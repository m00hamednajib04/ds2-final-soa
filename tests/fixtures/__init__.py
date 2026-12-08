"""Shared test fixtures (fixture repositories are zipped on demand)."""

import io
import zipfile
from pathlib import Path

REPOS = Path(__file__).resolve().parent / "repos"


def zip_repository(name: str, prefix: str = "") -> bytes:
    """Zip tests/fixtures/repos/<name> deterministically (sorted, fixed timestamps)."""
    root = REPOS / name
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            if "__pycache__" in path.parts:
                continue
            rel = path.relative_to(root).as_posix()
            info = zipfile.ZipInfo(f"{prefix}{rel}", date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED)
    return buf.getvalue()
