import hashlib
import io
import zipfile

import pytest

from evaluator.repository_loader import ArchiveError, safe_extract
from tests.fixtures import zip_repository


def _zip(entries: dict[str, bytes], symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = 0o120777 << 16
            zf.writestr(info, "/etc/passwd")
    return buf.getvalue()


def test_extracts_and_strips_single_top_directory(tmp_path):
    data = zip_repository("good_library", prefix="good_library-main/")
    repo = safe_extract(data, tmp_path / "x", hashlib.sha256(data).hexdigest())
    assert "library/service.py" in repo.files
    assert (repo.root / "library" / "service.py").exists()
    assert repo.devops_flags() == {
        "has_ci": 1,
        "has_compose": 0,
        "has_dependency_manifest": 1,
        "has_dockerfile": 1,
        "has_task_runner": 0,
    }


@pytest.mark.parametrize(
    "entries",
    [{"../evil.py": b"x"}, {"/abs.py": b"x"}, {"C:/win.py": b"x"}, {"a/../../evil.py": b"x"}],
)
def test_path_traversal_rejected(tmp_path, entries):
    with pytest.raises(ArchiveError):
        safe_extract(_zip(entries), tmp_path / "x")
    assert not (tmp_path / "evil.py").exists()


def test_symlink_rejected(tmp_path):
    with pytest.raises(ArchiveError, match="symbolic link"):
        safe_extract(_zip({"a.py": b"x"}, symlink="link.py"), tmp_path / "x")


def test_sha_mismatch_and_garbage_rejected(tmp_path):
    with pytest.raises(ArchiveError, match="SHA-256"):
        safe_extract(_zip({"a.py": b"x"}), tmp_path / "x", "0" * 64)
    with pytest.raises(ArchiveError):
        safe_extract(b"PK-not-really", tmp_path / "y")


def test_zip_bomb_ratio_rejected(tmp_path):
    with pytest.raises(ArchiveError, match="compression ratio"):
        safe_extract(_zip({"bomb.py": b"0" * 4_000_000}), tmp_path / "x")


def test_vendor_directories_skipped(tmp_path):
    data = _zip({"app.py": b"x = 1\n", ".venv/lib/site.py": b"y", "node_modules/a.py": b"z"})
    repo = safe_extract(data, tmp_path / "x")
    assert repo.files == ("app.py",)
