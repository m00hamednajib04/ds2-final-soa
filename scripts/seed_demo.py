"""Seed dashboard demo accounts and submissions through the public API (idempotent).

Creates `demo-student` and `demo-employer` (password from DEMO_PASSWORD), submits the two
fixture repositories as the student and waits for the workflow to pause at the approval gate
or finish. Then log in to the dashboard (http://localhost:8502) as demo-student, reviewer
(approve) and demo-employer (talent search, verification).

Usage: python scripts/seed_demo.py [--api URL]
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dashboard.api import ApiClient, ApiError  # noqa: E402
from tests.fixtures import zip_repository  # noqa: E402

PASSWORD = os.environ.get("DEMO_PASSWORD", "TuniSkill-Demo-2026!")
ACCOUNTS = {
    "demo-student": {
        "role": "STUDENT",
        "university": "Demo University",
        "program": "Software Engineering",
    },
    "demo-employer": {"role": "EMPLOYER", "company_name": "Demo Tunis Software", "market": "TN"},
}


def ensure_account(api: str, username: str, extra: dict) -> ApiClient:
    body = {"username": username, "email": f"{username}@example.test", "password": PASSWORD}
    try:
        ApiClient(api).post("/api/v1/auth/register/", body | extra)
        print(f"created {username}")
    except ApiError as exc:
        if "already" not in str(exc.detail):
            raise
        print(f"{username} already exists")
    client = ApiClient(api)
    client.login(username, PASSWORD)
    return client


def wait(client: ApiClient, public_id: str, timeout: float = 300) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.get(f"/api/v1/submissions/{public_id}/status/")
        if status["status"] in ("COMPLETED", "FAILED", "AWAITING_APPROVAL"):
            return status["status"]
        time.sleep(2)
    return "TIMEOUT"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default=os.environ.get("API_BASE_URL", "http://localhost:8001"))
    args = parser.parse_args()
    student = ensure_account(args.api, "demo-student", ACCOUNTS["demo-student"])
    ensure_account(args.api, "demo-employer", ACCOUNTS["demo-employer"])
    existing = {s["title"] for s in student.get("/api/v1/submissions/")["results"]}
    for repo in ("good_library", "vulnerable_app"):
        title = f"Seed {repo}"
        if title in existing:
            print(f"{title}: already submitted")
            continue
        sub = student.post(
            "/api/v1/submissions/",
            {"title": title},
            files={"archive": (f"{repo}.zip", zip_repository(repo), "application/zip")},
        )
        print(f"{title}: {wait(student, sub['public_id'])}")
    print(
        "\nDashboard: http://localhost:8502\n"
        "  demo-student / demo-employer  (password: DEMO_PASSWORD)\n"
        "  reviewer                      (password: REVIEWER_PASSWORD) approves issuance"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
