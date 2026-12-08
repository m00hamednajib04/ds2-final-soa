import pytest
from django.db import IntegrityError
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from accounts.models import Role, StudentProfile, User
from accounts.permissions import IsAgentService, IsEmployer, IsReviewer, IsStudent

pytestmark = pytest.mark.django_db


def test_student_registration_login_refresh_and_me(api_client):
    payload = {
        "username": "amira",
        "email": "Amira@Example.test",
        "password": "Tun1sk1ll-pass!",
        "role": "STUDENT",
        "university": "ESPRIT",
    }
    resp = api_client.post("/api/v1/auth/register/", payload, format="json")
    assert resp.status_code == 201, resp.content
    assert resp.data["role"] == "STUDENT"
    assert resp.data["email"] == "amira@example.test"
    assert resp.data["student_profile"]["did"].startswith("did:tuniskill:")
    assert "password" not in resp.data

    tok = api_client.post(
        "/api/v1/auth/token/", {"username": "amira", "password": "Tun1sk1ll-pass!"}, format="json"
    )
    assert tok.status_code == 200
    assert {"access", "refresh"} <= set(tok.data)

    refreshed = api_client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tok.data["refresh"]}, format="json"
    )
    assert refreshed.status_code == 200 and "access" in refreshed.data

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}")
    me = api_client.get("/api/v1/auth/me/")
    assert me.status_code == 200 and me.data["username"] == "amira"


def test_employer_registration_requires_company(api_client):
    payload = {"username": "acme", "email": "hr@acme.test", "password": "Tun1sk1ll-pass!"}
    resp = api_client.post("/api/v1/auth/register/", {**payload, "role": "EMPLOYER"}, format="json")
    assert resp.status_code == 400 and "company_name" in resp.data
    resp = api_client.post(
        "/api/v1/auth/register/",
        {**payload, "role": "EMPLOYER", "company_name": "ACME", "market": "EU"},
        format="json",
    )
    assert resp.status_code == 201
    assert resp.data["employer_profile"]["market"] == "EU"


@pytest.mark.parametrize("role", ["REVIEWER", "AGENT_SERVICE", "ADMIN"])
def test_privileged_roles_cannot_self_register(api_client, role):
    resp = api_client.post(
        "/api/v1/auth/register/",
        {"username": "x", "email": "x@x.test", "password": "Tun1sk1ll-pass!", "role": role},
        format="json",
    )
    assert resp.status_code == 400
    assert not User.objects.filter(username="x").exists()


def test_weak_password_and_duplicate_email_rejected(api_client, make_user):
    make_user(Role.STUDENT, email="dup@example.test")
    resp = api_client.post(
        "/api/v1/auth/register/",
        {"username": "y", "email": "dup@example.test", "password": "123", "role": "STUDENT"},
        format="json",
    )
    assert resp.status_code == 400
    assert "email" in resp.data or "password" in resp.data


def test_bad_credentials_and_missing_token(api_client, make_user):
    make_user(Role.STUDENT, username="bob")
    bad = api_client.post("/api/v1/auth/token/", {"username": "bob", "password": "nope"})
    assert bad.status_code == 401
    assert api_client.get("/api/v1/auth/me/").status_code == 401
    api_client.credentials(HTTP_AUTHORIZATION="Bearer not-a-jwt")
    assert api_client.get("/api/v1/auth/me/").status_code == 401


class _Probe(APIView):
    def get(self, request):
        return Response({"ok": True})


@pytest.mark.parametrize(
    ("permission", "allowed"),
    [
        (IsStudent, {Role.STUDENT}),
        (IsEmployer, {Role.EMPLOYER}),
        (IsReviewer, {Role.REVIEWER}),
        (IsAgentService, {Role.AGENT_SERVICE}),
    ],
)
def test_role_permission_matrix(make_user, permission, allowed):
    factory = APIRequestFactory()
    view = _Probe.as_view(permission_classes=[permission])
    for role in Role.values:
        request = factory.get("/probe")
        force_authenticate(request, user=make_user(role))
        expected = 200 if role in allowed else 403
        assert view(request).status_code == expected, (permission.__name__, role)


def test_role_constraint_enforced_in_database(make_user):
    user = make_user(Role.STUDENT)
    with pytest.raises(IntegrityError):
        User.objects.filter(pk=user.pk).update(role="ADMIN")


def test_student_did_constraint(make_user):
    user = make_user(Role.STUDENT)
    with pytest.raises(IntegrityError):
        StudentProfile.objects.filter(user=user).update(did="did:web:example.com")
