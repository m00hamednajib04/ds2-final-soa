"""Fetch submission sources as ZIP bytes for the evaluator.

Git URLs are cloned with a fixed argv (no shell), https only, hooks/symlinks disabled, shallow,
with a timeout; the checkout is re-packed deterministically (``.git`` excluded). Cloning does
not execute repository code. ZIP uploads are read from storage.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings

from submissions.models import ProjectSubmission, SourceType
from submissions.validators import MAX_ARCHIVE_MEMBERS, inspect_archive

GIT_TIMEOUT = 90
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__"}


class FetchError(OSError):
    pass


def git_clone_argv(url: str, dest: Path, ref: str = "", allow_file: bool = False) -> list[str]:
    protocol = "file" if allow_file else "https"
    argv = [
        "git",
        "-c",
        "protocol.allow=never",
        "-c",
        f"protocol.{protocol}.allow=always",
        "-c",
        "core.symlinks=false",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "credential.helper=",
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-tags",
    ]
    if ref:
        argv += ["--branch", ref]
    return [*argv, "--", url, str(dest)]


def pack_directory(root: Path) -> bytes:
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if any(part in SKIP for part in rel.parts) or path.is_symlink() or not path.is_file():
                continue
            count += 1
            if count > MAX_ARCHIVE_MEMBERS:
                raise FetchError("repository has too many files")
            info = zipfile.ZipInfo(rel.as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def fetch_git_archive(url: str, ref: str = "", allow_file: bool = False) -> bytes:
    tmp = Path(tempfile.mkdtemp(prefix="tsk-clone-"))
    try:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": str(tmp),
        }
        try:
            subprocess.run(  # noqa: S603 - fixed argv, URL validated, no shell
                git_clone_argv(url, tmp / "repo", ref, allow_file),
                check=True,
                capture_output=True,
                timeout=GIT_TIMEOUT,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise FetchError("git clone timed out") from exc
        except subprocess.CalledProcessError as exc:
            raise FetchError(f"git clone failed: {exc.stderr.decode()[-300:]}") from exc
        data = pack_directory(tmp / "repo")
        inspect_archive(data, settings.MAX_ARCHIVE_BYTES)
        return data
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_submission_archive(public_id: str) -> bytes:
    submission = ProjectSubmission.objects.get(public_id=public_id)
    if submission.source_type == SourceType.ZIP:
        with submission.archive.open("rb") as fh:
            return fh.read()
    return fetch_git_archive(submission.repository_url, submission.git_ref)
