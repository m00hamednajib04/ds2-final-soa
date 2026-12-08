import json

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from accounts.models import Role

pytestmark = pytest.mark.django_db

NESTED_QUERY = """
query Talent($competency: String) {
  students(competency: $competency) {
    did
    university
    credentials {
      credentialId
      issuerDid
      status
      receipt { txHash blockNumber }
      evaluationRun {
        attempt
        assessments {
          score
          level
          competency {
            code
            name
            requirements { requiredLevel weight profile { code title market } }
          }
        }
        skillGaps {
          severity requiredLevel demonstratedLevel competency { code } jobProfile { code }
        }
        alignments { alignmentScore jobProfile { code } }
      }
    }
  }
}
"""


def _gql(client, query, variables=None):
    resp = client.post(
        "/graphql/",
        data=json.dumps({"query": query, "variables": variables or {}}),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    return resp.json()


def _students(n, completed_run, issue_fake_credential):
    for _ in range(n):
        issue_fake_credential(completed_run())


def test_nested_query_returns_competency_graph(client_for, completed_run, issue_fake_credential):
    _students(1, completed_run, issue_fake_credential)
    body = _gql(client_for(Role.EMPLOYER), NESTED_QUERY, {"competency": "PY_CORE"})
    assert "errors" not in body, body
    student = body["data"]["students"][0]
    cred = student["credentials"][0]
    assert cred["receipt"]["blockNumber"] == 5
    assessment = cred["evaluationRun"]["assessments"][0]
    assert assessment["competency"]["code"] == "PY_CORE"
    profiles = {r["profile"]["code"] for r in assessment["competency"]["requirements"]}
    assert "TN-JR-PY-BACKEND" in profiles and "EU-BACKEND-SE" in profiles
    gap = cred["evaluationRun"]["skillGaps"][0]
    assert gap["competency"]["code"] == "TESTING" and gap["severity"] == "MAJOR"


def test_query_count_is_constant_no_n_plus_one(client_for, completed_run, issue_fake_credential):
    client = client_for(Role.REVIEWER)
    _students(2, completed_run, issue_fake_credential)
    with CaptureQueriesContext(connection) as small:
        body = _gql(client, NESTED_QUERY)
    assert len(body["data"]["students"]) == 2
    _students(4, completed_run, issue_fake_credential)
    with CaptureQueriesContext(connection) as large:
        body = _gql(client, NESTED_QUERY)
    assert len(body["data"]["students"]) == 6
    # Fixed number of batched queries regardless of the number of students.
    assert len(large.captured_queries) == len(small.captured_queries)
    n_small, n_large = len(small.captured_queries), len(large.captured_queries)
    print(f"queries: 2 students={n_small} 6 students={n_large}")
    assert len(large.captured_queries) <= 15


def test_graphql_requires_jwt(api_client):
    body = _gql(api_client, "{ competencies { code } }")
    assert body["data"] is None and "Authentication required" in body["errors"][0]["message"]


def test_role_scoping(client_for, make_user, completed_run, issue_fake_credential):
    owner = make_user(Role.STUDENT)
    issue_fake_credential(completed_run(owner))
    completed_run()  # uncredentialed student
    employer_view = _gql(client_for(Role.EMPLOYER), "{ students { did } }")["data"]["students"]
    assert len(employer_view) == 1
    reviewer_view = _gql(client_for(Role.REVIEWER), "{ students { did } }")["data"]["students"]
    assert len(reviewer_view) == 2
    own = _gql(client_for(user=owner), "{ students { did } }")["data"]["students"]
    assert [s["did"] for s in own] == [owner.student_profile.did]


def test_job_profiles_by_market(client_for, seeded_taxonomy):
    body = _gql(
        client_for(Role.STUDENT),
        '{ jobProfiles(market: "EU") { code requirements { requiredLevel competency { code } } } }',
    )
    codes = [p["code"] for p in body["data"]["jobProfiles"]]
    assert codes and all(c.startswith("EU-") for c in codes)


def test_graphql_depth_limiter_blocks_deep_cyclic_query(client_for):
    deep_query = """
    query {
      competencies {
        requirements {
          profile {
            requirements {
              competency {
                requirements {
                  profile {
                    requirements {
                      competency { code }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
    """
    body = _gql(client_for(Role.EMPLOYER), deep_query)
    assert body.get("errors"), "Expected QueryDepthLimiter error for depth > 7"
