"""End-to-end demo against a running stack (docker compose up), through the public API only.

1. registers a demo student and employer          5. reviewer approves (human gate)
2. student submits a repository ZIP               6. worker resumes → credential anchored
3. follows the LangGraph execution live over SSE  7. employer verifies the shared package
4. prints measured evidence                       8. a tampered copy is rejected

Usage: python scripts/demo_flow.py [--repo good_library|vulnerable_app] [--api URL]
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dashboard.api import ApiClient, ApiError  # noqa: E402
from tests.fixtures import zip_repository  # noqa: E402


def follow(client: ApiClient, execution_id: int, after: int = 0) -> tuple[str, int]:
    final, last = "?", after
    for ev in client.stream_execution(execution_id, last_event_id=after):
        if ev.event == "trace":
            p = ev.data["payload"]
            text = (
                p.get("summary")
                or f"MCP {p.get('kind')} {p.get('name') or p.get('uri')} "
                f"({p.get('duration_ms')} ms)"
            )
            print(f"  [{ev.data['seq']:>3}] {ev.data['node']:<28} {text}")
            last = ev.data["seq"]
        elif ev.event == "end":
            final = ev.data["status"]
    return final, last


def register_and_login(api: str, role: str, suffix: str) -> ApiClient:
    username = f"demo-{role.lower()}-{suffix}"
    password = f"Tk!{uuid.uuid4().hex[:12]}"  # throwaway local demo account
    body = {
        "username": username,
        "email": f"{username}@example.test",
        "password": password,
        "role": role,
    }
    if role == "EMPLOYER":
        body |= {"company_name": "Demo Tunis Software", "market": "TN"}
    else:
        body |= {"university": "Demo University", "program": "Software Engineering"}
    ApiClient(api).post("/api/v1/auth/register/", body)
    client = ApiClient(api)
    client.login(username, password)
    return client


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default="good_library")
    parser.add_argument("--api", default=os.environ.get("API_BASE_URL", "http://localhost:8001"))
    parser.add_argument("--reject", action="store_true", help="reviewer rejects instead")
    args = parser.parse_args()
    suffix = uuid.uuid4().hex[:6]

    student = register_and_login(args.api, "STUDENT", suffix)
    employer = register_and_login(args.api, "EMPLOYER", suffix)
    reviewer = ApiClient(args.api)
    reviewer.login("reviewer", os.environ.get("REVIEWER_PASSWORD", "reviewer-demo-pass"))
    print(f"student DID: {student.get('/api/v1/auth/me/')['student_profile']['did']}")

    sub = student.post(
        "/api/v1/submissions/",
        {"title": f"Demo {args.repo}"},
        files={"archive": (f"{args.repo}.zip", zip_repository(args.repo), "application/zip")},
    )
    run = sub["evaluation_runs"][0]
    print(f"\nsubmitted {sub['public_id']} -> execution {run['execution_id']} (live SSE):")
    status, seen = follow(student, run["execution_id"])
    print(f"-> {status}")

    report = student.get(f"/api/v1/evaluations/{run['id']}/report/")
    print(
        f"\nmeasured: tests {report['test_summary'].get('status')}, "
        f"{len(report['findings'])} findings, anomaly={report['anomaly'].get('is_anomaly')}"
    )
    for a in sorted(report["assessments"], key=lambda a: -float(a["score"]))[:5]:
        print(f"  {a['competency']:<9} level {a['level']}  score {a['score']}")
    best = max(report["alignments"], key=lambda a: float(a["alignment_score"]))
    print(f"  best job profile: {best['job_profile']} {best['alignment_score']}%")
    print(
        f"  {len(report['skill_gaps'])} skill gaps, "
        f"{len(report['defense_questions'])} defense questions"
    )

    if status != "AWAITING_APPROVAL":
        print("\nnot eligible for a credential: workflow ended without the approval gate")
        return 0

    decision = "REJECT" if args.reject else "APPROVE"
    reviewer.post(
        f"/api/v1/executions/{run['execution_id']}/approval/",
        {"decision": decision, "comment": "oral defense held (demo)"},
    )
    print(f"\nreviewer {decision} -> worker resumes the checkpointed thread:")
    time.sleep(0.5)
    print(f"-> {follow(student, run['execution_id'], seen)[0]}")
    if args.reject:
        return 0

    held = student.get("/api/v1/credentials/")["results"][0]
    receipt = held["receipt"]
    print(
        f"\ncredential {held['credential_id']}\n  anchored: block {receipt['block_number']}, "
        f"tx {receipt['tx_hash']}\n  commitment {held['commitment']}"
    )
    package = {"credential": held["document"], "salt": held["salt"]}
    out = ROOT / "reports" / "demo-credential-package.tmp.json"
    out.write_text(json.dumps({**package, "tx_hash": receipt["tx_hash"]}, indent=2), "utf-8")
    print(f"  holder package written to {out.relative_to(ROOT)}")

    ok = employer.post("/api/v1/credentials/verify/", package)
    print(f"\nemployer verification: valid={ok['valid']} errors={ok['errors']}")
    forged = copy.deepcopy(package)
    forged["credential"]["credentialSubject"]["competencies"][0]["level"] = 5
    bad = employer.post("/api/v1/credentials/verify/", forged)
    print(f"tampered copy:         valid={bad['valid']} errors={bad['errors'][:2]}")
    talent = employer.get("/api/v1/talent/")
    print(f"talent search sees {talent['count']} credentialed (pseudonymous) candidates")
    return 0 if ok["valid"] and not bad["valid"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as exc:
        print(f"API error: {exc}", file=sys.stderr)
        sys.exit(2)
