"""Safe extraction of submitted ZIP archives (defence in depth: Django validates too)."""

from __future__ import annotations

import hashlib
import io
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_MEMBERS = 2000
MAX_TOTAL_UNCOMPRESSED = 50 * 1024 * 1024
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "build",
    "dist",
}

NOTABLE_FILES = {
    "dockerfile": "has_dockerfile",
    "docker-compose.yml": "has_compose",
    "docker-compose.yaml": "has_compose",
    "compose.yml": "has_compose",
    "compose.yaml": "has_compose",
    "requirements.txt": "has_dependency_manifest",
    "pyproject.toml": "has_dependency_manifest",
    "setup.py": "has_dependency_manifest",
    "setup.cfg": "has_dependency_manifest",
    "pipfile": "has_dependency_manifest",
    "makefile": "has_task_runner",
    "tox.ini": "has_task_runner",
    "noxfile.py": "has_task_runner",
    ".gitlab-ci.yml": "has_ci",
    ".pre-commit-config.yaml": "has_ci",
}


class ArchiveError(ValueError):
    """Raised for archives that violate the safety limits."""


@dataclass(frozen=True)
class ExtractedRepository:
    root: Path
    sha256: str
    files: tuple[str, ...]  # POSIX relative paths, sorted

    @property
    def python_files(self) -> list[str]:
        return [f for f in self.files if f.endswith(".py")]

    def devops_flags(self) -> dict[str, int]:
        flags = dict.fromkeys(sorted(set(NOTABLE_FILES.values())), 0)
        for rel in self.files:
            parts = PurePosixPath(rel).parts
            name = parts[-1].lower()
            if name in NOTABLE_FILES:
                flags[NOTABLE_FILES[name]] = 1
            if name.startswith("requirements") and name.endswith(".txt"):
                flags["has_dependency_manifest"] = 1
            if ".github" in parts and "workflows" in parts and name.endswith((".yml", ".yaml")):
                flags["has_ci"] = 1
        return flags


def _safe_member_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
        raise ArchiveError(f"unsafe path in archive: {name!r}")
    return path


def safe_extract(data: bytes, dest: Path, expected_sha256: str = "") -> ExtractedRepository:
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ArchiveError("archive too large")
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 and expected_sha256.lower() != digest:
        raise ArchiveError("archive SHA-256 mismatch")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ArchiveError("not a valid ZIP archive") from exc

    files: list[str] = []
    total = 0
    with zf:
        members = zf.infolist()
        if len(members) > MAX_MEMBERS:
            raise ArchiveError("too many archive entries")
        dest_resolved = dest.resolve()
        for info in members:
            rel = _safe_member_path(info.filename)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ArchiveError(f"symbolic link not allowed: {info.filename!r}")
            if info.is_dir() or any(p in SKIP_DIRS for p in rel.parts):
                continue
            if info.file_size > MAX_FILE_BYTES:
                continue  # large files (datasets, binaries) are ignored, not executed
            if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
                raise ArchiveError(f"suspicious compression ratio: {info.filename!r}")
            total += info.file_size
            if total > MAX_TOTAL_UNCOMPRESSED:
                raise ArchiveError("archive expands beyond the size limit")
            target = (dest / Path(*rel.parts)).resolve()
            if dest_resolved not in target.parents:
                raise ArchiveError(f"path escapes workspace: {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src:
                content = src.read(MAX_FILE_BYTES + 1)
            if len(content) > MAX_FILE_BYTES:
                raise ArchiveError("member larger than declared")
            target.write_bytes(content)
            target.chmod(0o640)
            files.append(rel.as_posix())
    root = _strip_single_top_dir(dest, files)
    prefix = root.relative_to(dest).as_posix()
    if prefix != ".":
        files = [f[len(prefix) + 1 :] for f in files]
    return ExtractedRepository(root=root, sha256=digest, files=tuple(sorted(files)))


def _strip_single_top_dir(dest: Path, files: list[str]) -> Path:
    """GitHub-style archives wrap everything in one folder; analyse from inside it."""
    tops = {f.split("/", 1)[0] for f in files}
    if len(tops) == 1 and all("/" in f for f in files):
        return dest / tops.pop()
    return dest
