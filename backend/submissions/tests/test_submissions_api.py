import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError

from accounts.models import Role
from submissions.models import ProjectSubmission, SourceType, SubmissionStatus
from workflows.models import AgentExecution, ExecutionStatus

pytestmark = pytest.mark.django_db

GOOD_REPO = {"pkg/__init__.py": "", "pkg/core.py": "def add(a, b):\n    return a + b\n"}


def _upload(data: bytes, name="repo.zip"):
    return SimpleUploadedFile(name, data, content_type="application/zip")


def test_student_submits_git_url_and_execution_is_queued(client_for):
    client = client_for(Role.STUDENT)
    resp = client.post(
        "/api/v1/submissions/",
        {"title": "Library API", "repository_url": "https://github.com/acme/library-api"},
        format="json",
    )
    assert resp.status_code == 201, resp.content
    assert resp.data["source_type"] == SourceType.GIT
    assert resp.data["status"] == SubmissionStatus.QUEUED
    assert len(resp.data["evaluation_runs"]) == 1
    run = resp.data["evaluation_runs"][0]
    execution = AgentExecution.objects.get(pk=run["execution_id"])
    assert execution.status == ExecutionStatus.QUEUED

    status = client.get(f"/api/v1/submissions/{resp.data['public_id']}/status/")
    assert status.status_code == 200
    assert status.data["execution_status"] == "QUEUED"


def test_student_uploads_zip_and_hash_is_recorded(client_for, zip_bytes):
    data = zip_bytes(GOOD_REPO)
    client = client_for(Role.STUDENT)
    resp = client.post(
        "/api/v1/submissions/", {"title": "Calc", "archive": _upload(data)}, format="multipart"
    )
    assert resp.status_code == 201, resp.content
    import hashlib

    assert resp.data["archive_sha256"] == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/acme/repo",
        "git@github.com:acme/repo.git",
        "https://user:token@github.com/acme/repo",
        "https://127.0.0.1/acme/repo",
        "https://localhost/acme/repo",
        "https://evil.example.com/acme/repo",
        "https://github.com/acme",
        "https://github.com/acme/repo?x=1",
        "file:///etc/passwd",
    ],
)
def test_invalid_repository_urls_rejected(client_for, url):
    resp = client_for(Role.STUDENT).post(
        "/api/v1/submissions/", {"title": "x", "repository_url": url}, format="json"
    )
    assert resp.status_code == 400
    assert ProjectSubmission.objects.count() == 0


def _zip_with_info(name: str, content: bytes = b"x", symlink: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo(name)
        if symlink:
            info.external_attr = 0o120777 << 16
        zf.writestr(info, content)
        zf.writestr("ok.py", "x = 1\n")
    return buf.getvalue()


@pytest.mark.parametrize(
    "data",
    [
        b"not a zip at all",
        _zip_with_info("../escape.py"),
        _zip_with_info("/abs/path.py"),
        _zip_with_info("link.py", b"/etc/passwd", symlink=True),
    ],
    ids=["not-zip", "traversal", "absolute", "symlink"],
)
def test_unsafe_archives_rejected(client_for, data):
    resp = client_for(Role.STUDENT).post(
        "/api/v1/submissions/", {"title": "x", "archive": _upload(data)}, format="multipart"
    )
    assert resp.status_code == 400, resp.content


def test_archive_without_python_and_oversize_rejected(client_for, zip_bytes, settings):
    client = client_for(Role.STUDENT)
    no_py = zip_bytes({"README.md": "hello"})
    assert (
        client.post(
            "/api/v1/submissions/", {"title": "x", "archive": _upload(no_py)}, format="multipart"
        ).status_code
        == 400
    )
    settings.MAX_ARCHIVE_BYTES = 50
    big = zip_bytes(GOOD_REPO)
    assert (
        client.post(
            "/api/v1/submissions/", {"title": "x", "archive": _upload(big)}, format="multipart"
        ).status_code
        == 400
    )


def test_exactly_one_source_required(client_for, zip_bytes):
    client = client_for(Role.STUDENT)
    assert client.post("/api/v1/submissions/", {"title": "x"}, format="json").status_code == 400
    both = client.post(
        "/api/v1/submissions/",
        {
            "title": "x",
            "repository_url": "https://github.com/a/b",
            "archive": _upload(zip_bytes(GOOD_REPO)),
        },
        format="multipart",
    )
    assert both.status_code == 400


def test_submission_visibility_by_role(client_for, make_user):
    alice, bob = client_for(Role.STUDENT), client_for(Role.STUDENT)
    payload = {"title": "A", "repository_url": "https://github.com/a/b"}
    created = alice.post("/api/v1/submissions/", payload, format="json").data
    detail_url = f"/api/v1/submissions/{created['public_id']}/"

    assert alice.get("/api/v1/submissions/").data["count"] == 1
    assert bob.get("/api/v1/submissions/").data["count"] == 0
    assert bob.get(detail_url).status_code == 404
    assert client_for(Role.REVIEWER).get(detail_url).status_code == 200
    assert client_for(Role.AGENT_SERVICE).get("/api/v1/submissions/").data["count"] == 1

    employer = client_for(Role.EMPLOYER)
    assert employer.get("/api/v1/submissions/").status_code == 403
    assert employer.post("/api/v1/submissions/", payload, format="json").status_code == 403
    assert (
        client_for(Role.REVIEWER).post("/api/v1/submissions/", payload, format="json").status_code
        == 403
    )


def test_reevaluate_creates_new_attempt_for_reviewer_only(client_for):
    student = client_for(Role.STUDENT)
    created = student.post(
        "/api/v1/submissions/",
        {"title": "A", "repository_url": "https://github.com/a/b"},
        format="json",
    ).data
    url = f"/api/v1/submissions/{created['public_id']}/reevaluate/"
    assert student.post(url).status_code == 403
    resp = client_for(Role.AGENT_SERVICE).post(url)
    assert resp.status_code == 202
    sub = ProjectSubmission.objects.get(public_id=created["public_id"])
    assert list(sub.evaluation_runs.values_list("attempt", flat=True).order_by("attempt")) == [1, 2]


def test_submission_source_constraint_in_database(make_user):
    student = make_user(Role.STUDENT).student_profile
    with pytest.raises(IntegrityError):
        ProjectSubmission.objects.create(student=student, title="x", source_type=SourceType.GIT)


def test_unauthenticated_requests_rejected(api_client):
    assert api_client.get("/api/v1/submissions/").status_code == 401
