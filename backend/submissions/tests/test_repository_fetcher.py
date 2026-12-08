"""Git fetching with a fixed argv: real `git clone` of a local repository (file protocol is
enabled only for this test; production allows https only)."""

import io
import shutil
import subprocess
import zipfile

import pytest

from submissions.repository_fetcher import (
    FetchError,
    fetch_git_archive,
    git_clone_argv,
    pack_directory,
)

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)  # noqa: S603,S607


@pytest.fixture
def local_repo(tmp_path):
    repo = tmp_path / "src"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "core.py").write_text("def add(a, b):\n    return a + b\n")
    (repo / "test_core.py").write_text(
        "from pkg.core import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init")
    return repo


def test_argv_is_fixed_and_https_only():
    argv = git_clone_argv("https://github.com/a/b.git", "/tmp/x", "main")  # noqa: S108
    assert argv[0] == "git" and "--" in argv and argv[-2] == "https://github.com/a/b.git"
    assert "protocol.allow=never" in argv and "protocol.https.allow=always" in argv
    assert "core.hooksPath=/dev/null" in argv and "--depth" in argv
    # an option-looking URL can never be parsed as a git option (it follows "--")
    assert git_clone_argv("--upload-pack=evil", "/tmp/x")[-3] == "--"  # noqa: S108


def test_clone_local_repo_and_pack_deterministically(local_repo):
    data = fetch_git_archive(local_repo.as_uri(), allow_file=True)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert sorted(names) == ["pkg/__init__.py", "pkg/core.py", "test_core.py"]  # no .git
    assert fetch_git_archive(local_repo.as_uri(), allow_file=True) == data  # reproducible


def test_file_protocol_refused_by_default(local_repo):
    with pytest.raises(FetchError, match="clone failed"):
        fetch_git_archive(local_repo.as_uri())


def test_unknown_ref_fails_cleanly(local_repo):
    with pytest.raises(FetchError):
        fetch_git_archive(local_repo.as_uri(), "no-such-branch", allow_file=True)


def test_pack_skips_vendored_dirs(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("x")
    (tmp_path / "a.py").write_text("a = 1\n")
    names = zipfile.ZipFile(io.BytesIO(pack_directory(tmp_path))).namelist()
    assert names == ["a.py"]
