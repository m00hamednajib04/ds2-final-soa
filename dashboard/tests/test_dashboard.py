import json

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from dashboard import charts
from dashboard.api import ApiClient, ApiError, parse_sse

ASSESSMENTS = [
    {"competency": "PY_CORE", "level": 3},
    {"competency": "TESTING", "level": 2},
    {"competency": "SECURITY", "level": 1},
]


def test_parse_sse_handles_ids_comments_and_multiline():
    lines = [
        ": keep-alive",
        "id: 4",
        "event: trace",
        'data: {"seq": 4,',
        'data: "node": "intake"}',
        "",
        "event: end",
        'data: {"status": "COMPLETED"}',
        "",
    ]
    events = list(parse_sse(lines))
    assert [(e.event, e.id) for e in events] == [("trace", "4"), ("end", None)]
    assert events[0].data == {"seq": 4, "node": "intake"}


def test_client_login_and_stream_over_mock_transport():
    sse = 'id: 1\nevent: trace\ndata: {"seq": 1}\n\nevent: end\ndata: {"status": "X"}\n\n'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/token/":
            assert json.loads(request.content) == {"username": "u", "password": "p"}
            return httpx.Response(200, json={"access": "T", "refresh": "R"})
        assert request.headers["Authorization"] == "Bearer T"
        if request.url.path == "/api/v1/auth/me/":
            return httpx.Response(200, json={"username": "u", "role": "STUDENT"})
        if request.url.path == "/api/v1/executions/7/events/":
            assert request.headers["Last-Event-ID"] == "3"
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        return httpx.Response(403, json={"detail": "nope"})

    client = ApiClient("http://api.test", transport=httpx.MockTransport(handler))
    assert client.login("u", "p")["role"] == "STUDENT"
    assert [e.event for e in client.stream_execution(7, last_event_id=3)] == ["trace", "end"]
    with pytest.raises(ApiError) as err:
        client.get("/api/v1/system/status/")
    assert err.value.status == 403


def test_radar_overlays_profile_requirement():
    fig = charts.competency_radar(ASSESSMENTS, {"PY_CORE": 3, "TESTING": 3})
    assert len(fig.data) == 2
    assert list(fig.data[0].r) == [3, 2, 1, 3]  # closed polygon
    assert list(fig.data[1].r) == [3, 3, 0, 3]


def test_gap_bars_filter_profile_and_stack_gap():
    gaps = [
        {
            "job_profile": "A",
            "competency": "TESTING",
            "required_level": 4,
            "demonstrated_level": 2,
            "severity": "MAJOR",
            "priority": "1.2",
        },
        {
            "job_profile": "B",
            "competency": "SECURITY",
            "required_level": 3,
            "demonstrated_level": 0,
            "severity": "CRITICAL",
            "priority": "2.0",
        },
    ]
    fig = charts.gap_bars(gaps, "A")
    assert list(fig.data[0].y) == ["TESTING"] and list(fig.data[1].x) == [2]


def test_governorate_map_covers_24_governorates_context_only():
    data = charts.load_governorates()
    assert len(data["governorates"]) == 24
    assert "never student location" in data["note"]
    fig = charts.governorate_map(data)
    assert sum(len(t.lat) for t in fig.data) == 24


def test_ml_metrics_rows_reads_real_report_shape():
    from pathlib import Path

    report = json.loads((Path(charts.ROOT) / "reports" / "ml_metrics.json").read_text())
    rows = charts.ml_metrics_rows(report)
    assert {r["model"] for r in rows} >= {"security analyzer (rules)", "production rule"}
    assert all(0 <= r["f1"] <= 1 for r in rows)
    assert charts.ml_metrics_rows(None) == []


def test_app_renders_public_landing_page():
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value == "TuniSkill-DID · Track 06"
    assert any(b.label == "Verify" for b in at.button)
    assert any(t.label == "Username" for t in at.sidebar.text_input)
