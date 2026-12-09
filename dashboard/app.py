"""TuniSkill-DID Track 06 dashboard (Streamlit + Plotly).

Views by role: STUDENT (submit, live tracking, report, credentials), EMPLOYER (talent search,
credential verification), REVIEWER / AGENT_SERVICE (approval queue, trace viewer, system
status). All data comes from the Django API; live progress uses the SSE endpoint.

Run: streamlit run dashboard/app.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dashboard import charts, voice  # noqa: E402
from dashboard.api import ApiClient, ApiError  # noqa: E402

API_BASE_URL = os.environ.get("API_BASE_URL", "http://localhost:8001")
TERMINAL = {"COMPLETED", "FAILED", "AWAITING_APPROVAL"}

st.set_page_config(page_title="TuniSkill-DID · Track 06", layout="wide")


def api() -> ApiClient:
    return ApiClient(API_BASE_URL, st.session_state.get("token"))


def results(payload) -> list:
    return payload.get("results", payload) if isinstance(payload, dict) else payload


def show_error(exc: ApiError) -> None:
    st.error(f"API error {exc.status}: {exc.detail}")


# ---------------------------------------------------------------------------- sidebar / auth
def sidebar() -> dict | None:
    st.sidebar.title("TuniSkill-DID")
    st.sidebar.caption("Track 06 · competency evidence & verifiable credentials")
    user = st.session_state.get("user")
    if user:
        st.sidebar.success(f"{user['username']} · {user['role']}")
        if user.get("student_profile"):
            st.sidebar.code(user["student_profile"]["did"], language=None)
        if st.sidebar.button("Log out"):
            st.session_state.clear()
            st.rerun()
        return user
    with st.sidebar.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Log in"):
            client = ApiClient(API_BASE_URL)
            try:
                st.session_state["user"] = client.login(username, password)
                st.session_state["token"] = client.token
                st.rerun()
            except ApiError:
                st.sidebar.error("Invalid credentials")
    with st.sidebar.expander("Create a student or employer account"), st.form("register"):
        role = st.selectbox("Role", ["STUDENT", "EMPLOYER"])
        r_user = st.text_input("Username", key="r_user")
        r_mail = st.text_input("Email", key="r_mail")
        r_pass = st.text_input("Password", type="password", key="r_pass")
        company = st.text_input("Company (employers)")
        if st.form_submit_button("Register"):
            body = {"username": r_user, "email": r_mail, "password": r_pass, "role": role}
            if role == "EMPLOYER":
                body["company_name"] = company or "Demo company"
            try:
                ApiClient(API_BASE_URL).post("/api/v1/auth/register/", body)
                st.success("Account created, you can log in.")
            except ApiError as exc:
                show_error(exc)
    return None


# ---------------------------------------------------------------------------- shared widgets
def governorate_map() -> None:
    """Rendered as standalone Plotly HTML: Streamlit's bundled plotly.js ignores geo zoom."""
    html = charts.governorate_map().to_html(include_plotlyjs="cdn", full_html=False)
    components.html(html, height=540)


def live_trace(execution_id: int) -> None:
    """Follow an execution over SSE until it completes or pauses for approval."""
    box = st.status(f"Execution {execution_id}: connecting…", expanded=True)
    final = None
    try:
        for ev in api().stream_execution(execution_id):
            if ev.event == "trace":
                p = ev.data["payload"]
                label = p.get("summary") or p.get("name") or ev.data["event_type"]
                box.write(f"`{ev.data['seq']:>3}` **{ev.data['node']}** · {label}")
            elif ev.event == "status":
                box.update(
                    label=f"Execution {execution_id}: {ev.data['status']} "
                    f"({ev.data['current_node'] or '…'})"
                )
            elif ev.event == "end":
                final = ev.data["status"]
    except ApiError as exc:
        show_error(exc)
        return
    state = "complete" if final in ("COMPLETED", "AWAITING_APPROVAL") else "error"
    box.update(label=f"Execution {execution_id}: {final}", state=state, expanded=False)


def trace_table(events: list[dict]) -> None:
    rows = [
        {
            "seq": e["seq"],
            "node": e["node"],
            "type": e["event_type"],
            "summary": e["payload"].get("summary") or e["payload"].get("name", ""),
            "duration_ms": e["payload"].get("duration_ms"),
        }
        for e in events
    ]
    st.dataframe(rows, hide_index=True, width="stretch")


def report_view(run_id: int, profiles: list[dict], user: dict | None = None) -> None:
    try:
        report = api().get(f"/api/v1/evaluations/{run_id}/report/")
    except ApiError as exc:
        show_error(exc)
        return
    st.caption(
        f"analyzer {report['analyzer_version']} · taxonomy {report['taxonomy_version']} · "
        f"job dataset {report['dataset_version']} · digest `{report['report_digest'][:16]}…`"
    )
    tests = report["test_summary"]
    anomaly = report.get("anomaly") or {}
    m = st.columns(4)
    m[0].metric("Tests", tests.get("status", "–"), f"{tests.get('passed', 0)} passed")
    m[1].metric("Findings", len(report["findings"]))
    m[2].metric("Lines of code", int(report["metrics"].get("loc", 0)))
    m[3].metric("Anomaly flag", "yes" if anomaly.get("is_anomaly") else "no")
    if anomaly.get("is_anomaly"):
        st.warning(
            "The anomaly detector flagged this metric profile as unusual "
            f"(most unusual feature: {anomaly.get('most_unusual_feature', '–')}). "
            "This is a review signal, not an accusation."
        )

    profile_codes = [a["job_profile"] for a in report["alignments"]]
    chosen = st.selectbox("Compare with job profile", profile_codes, key=f"prof-{run_id}")
    required = {}
    for p in profiles:
        if p["code"] == chosen:
            required = {r["competency"]: r["required_level"] for r in p["requirements"]}
    left, right = st.columns(2)
    left.subheader("Competency levels")
    left.plotly_chart(charts.competency_radar(report["assessments"], required), key=f"r{run_id}")
    right.subheader("Job-market alignment (TN / EU)")
    right.plotly_chart(charts.alignment_bars(report["alignments"]), key=f"a{run_id}")
    st.subheader(f"Skill gaps for {chosen}")
    gaps = [g for g in report["skill_gaps"] if g["job_profile"] == chosen]
    if gaps:
        st.plotly_chart(charts.gap_bars(report["skill_gaps"], chosen), key=f"g{run_id}")
        for g in sorted(gaps, key=lambda g: -float(g["priority"])):
            with st.expander(
                f"{g['severity']} · {g['competency']} "
                f"(level {g['demonstrated_level']} → {g['required_level']})"
            ):
                st.write(g["explanation"])
                for rec in g["recommendations"]:
                    st.markdown(f"- {rec}")
    else:
        st.success("No gaps against this profile.")

    with st.expander("Why these scores? (signal contributions)"):
        for a in report["assessments"]:
            st.markdown(f"**{a['competency_name']}** · score {a['score']} · level {a['level']}")
            st.dataframe(a["explanation"], hide_index=True, width="stretch")
    st.subheader("Architecture & security findings")
    st.plotly_chart(charts.severity_bars(report["findings"]), key=f"s{run_id}")
    st.dataframe(
        [
            {k: f[k] for k in ("severity", "rule_id", "file_path", "line", "description")}
            for f in report["findings"]
        ],
        hide_index=True,
        width="stretch",
    )
    if report["learning_plan"]:
        st.subheader("Suggested learning improvements")
        st.caption("Derived deterministically from the skill gaps, highest priority first.")
        for step in report["learning_plan"][:5]:
            with st.expander(
                f"{step['name']}: level {step['current_level']} → {step['target_level']} "
                f"(priority {step['total_priority']:.2f})"
            ):
                st.write("Needed by: " + ", ".join(step["affected_profiles"]))
                for action in step["actions"]:
                    st.markdown(f"- {action}")
    with st.expander("gRPC communication with the isolated evaluator"):
        st.dataframe(report["grpc_trace"], hide_index=True, width="stretch")
        st.caption(
            f"archive sha256 `{report['archive_sha256']}`, report digest "
            f"`{report['report_digest']}` (same input → same digest)"
        )
    if report["defense_questions"]:
        st.subheader("Oral-defense questions")
        st.caption(
            "Generated content (LLM or deterministic fallback), separate from measured "
            "evidence above."
        )
        for q in report["defense_questions"]:
            st.markdown(
                f"{q['order']}. {q['question']}  \n"
                f"<small>`{q['source']}` · evidence `{q['evidence_ref']}`</small>",
                unsafe_allow_html=True,
            )

    def _render_tts(text: str, button_label: str, *, auto_play: bool = False) -> None:
        import json as _json
        import streamlit.components.v1 as _components

        safe_js_text = (
            _json.dumps(text)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
        )
        safe_btn = _json.dumps(button_label)
        auto_call = "speakText();" if auto_play else ""
        _components.html(
            f"""
            <div style="display:flex;align-items:center;gap:8px;font-family:sans-serif;">
              <button id="tts-btn" onclick="speakText()"
                style="background:#2563eb;color:#fff;border:none;padding:6px 14px;
                       border-radius:6px;cursor:pointer;font-size:13px;font-weight:600;">
                🔊
              </button>
              <span id="tts-status" style="font-size:12px;color:#94a3b8;"></span>
            </div>
            <script>
              const msgText = {safe_js_text};
              document.getElementById("tts-btn").textContent = "🔊 " + {safe_btn};
              function speakText() {{
                const synth = window.speechSynthesis ||
                  (window.parent && window.parent.speechSynthesis);
                const statusEl = document.getElementById("tts-status");
                if (!synth) {{
                  statusEl.textContent = "Web Speech TTS unavailable in this browser.";
                  return;
                }}
                synth.cancel();
                const u = new SpeechSynthesisUtterance(msgText);
                u.lang = "en-US";
                u.rate = 1.0;
                statusEl.textContent = "Speaking...";
                u.onend = () => {{ statusEl.textContent = ""; }};
                synth.speak(u);
              }}
              {auto_call}
            </script>
            """,
            height=44,
        )

    with st.expander("🎙️ Practice Oral Defense (Voice STT + Spoken LLM Feedback)", expanded=False):
        q_options = [q["question"] for q in report.get("defense_questions", [])] or [
            "Explain the architecture and test evidence of your submitted project."
        ]
        selected_q = st.selectbox(
            "Select defense question",
            options=q_options,
            key=f"oral_q_{run_id}",
        )
        _render_tts(selected_q, "Read Question Aloud")
        audio_val = (
            st.audio_input(
                "Record spoken answer (uses Groq Whisper when configured)",
                key=f"oral_rec_{run_id}",
            )
            if hasattr(st, "audio_input")
            else st.file_uploader(
                "Upload spoken answer audio (.wav/.mp3/.webm)",
                type=["wav", "mp3", "webm", "m4a"],
                key=f"oral_rec_{run_id}",
            )
        )
        transcript_input = st.text_area(
            "Spoken answer transcript (auto-filled when Groq Whisper is active, or type/edit)",
            key=f"oral_txt_{run_id}",
            height=90,
        )
        if st.button("Evaluate Oral Answer", key=f"oral_go_{run_id}"):
            if audio_val is None and not transcript_input.strip():
                st.warning("Record audio or enter a transcript first.")
            else:
                payload = {"question": selected_q}
                if transcript_input.strip():
                    payload["transcript"] = transcript_input.strip()
                files = (
                    {
                        "audio": (
                            getattr(audio_val, "name", "answer.wav"),
                            audio_val.getvalue(),
                            "audio/wav",
                        )
                    }
                    if audio_val is not None
                    else None
                )
                try:
                    res = api().post(
                        f"/api/v1/evaluations/{run_id}/oral-defense/",
                        payload=payload,
                        files=files,
                    )
                    st.session_state[f"oral_res_{run_id}"] = res
                except ApiError as exc:
                    msg = (
                        exc.detail.get("detail")
                        if isinstance(exc.detail, dict)
                        else str(exc.detail)
                    )
                    st.error(f"Oral evaluation error: {msg}")

        oral_res = st.session_state.get(f"oral_res_{run_id}")
        if oral_res:
            c1, c2, c3 = st.columns(3)
            c1.metric("Oral score", f"{oral_res['score_0_100']}/100")
            c2.metric("Verdict", oral_res["verdict"])
            c3.metric("Engine", f"{oral_res['evaluator_source']} · {oral_res['stt_source']}")
            st.markdown(f"**Transcript:** {oral_res['transcript']}")
            st.info(f"**Examiner feedback:** {oral_res['spoken_feedback']}")
            st.markdown(f"**Follow-up question:** {oral_res['follow_up_question']}")
            _render_tts(
                f"{oral_res['spoken_feedback']} Follow-up question: {oral_res['follow_up_question']}",
                "Speak Feedback & Follow-up",
                auto_play=True,
            )

    st.subheader("Mentor feedback")
    for fb in report["feedback"]:
        stars = "★" * fb["rating"] + "☆" * (5 - fb["rating"])
        st.markdown(
            f"**{stars}** {fb['comment']}  \n"
            f"<small>{fb['author']} · {fb['created_at'][:10]}</small>",
            unsafe_allow_html=True,
        )
    if not report["feedback"]:
        st.caption("No mentor feedback yet.")
    if user and user["role"] == "REVIEWER":
        with st.form(f"feedback-{run_id}"):
            rating = st.slider("Rating", 1, 5, 4)
            comment = st.text_area("Feedback for the student")
            if st.form_submit_button("Add feedback"):
                try:
                    api().post(
                        f"/api/v1/evaluations/{run_id}/feedback/",
                        {"rating": rating, "comment": comment},
                    )
                    st.success("Feedback saved.")
                except ApiError as exc:
                    show_error(exc)


def verify_widget(prefill: dict | None = None, key: str = "verify") -> None:
    text = st.text_area(
        'Paste a credential package: {"credential": {...}, "salt": "0x…"}',
        value=json.dumps(prefill, indent=2) if prefill else "",
        height=200,
        key=f"{key}-text",
    )
    if st.button("Verify", key=f"{key}-btn"):
        try:
            package = json.loads(text)
            result = ApiClient(API_BASE_URL).post("/api/v1/credentials/verify/", package)
        except json.JSONDecodeError:
            st.error("Not valid JSON")
            return
        except ApiError as exc:
            show_error(exc)
            return
        (st.success if result["valid"] else st.error)(
            "VALID: signature, commitment and on-chain anchor all check out"
            if result["valid"]
            else "NOT VALID"
        )
        c = st.columns(3)
        c[0].metric("Structure", "ok" if result["structure_valid"] else "invalid")
        c[1].metric("Issuer signature", "ok" if result["signature_valid"] else "invalid")
        onchain = result.get("onchain") or {}
        c[2].metric("On-chain", "anchored" if onchain.get("exists") else "not found")
        for err in result["errors"]:
            st.write(f"- {err}")


# ---------------------------------------------------------------------------- role views
def student_view() -> None:
    profiles = results(api().get("/api/v1/job-profiles/"))
    submit, mine, creds = st.tabs(["Submit project", "My evaluations", "My credentials"])
    with submit:
        with st.form("submit"):
            title = st.text_input("Project title")
            upload = st.file_uploader("Repository ZIP", type=["zip"])
            url = st.text_input("…or public HTTPS git URL")
            ref = st.text_input("Branch / tag (optional)")
            if st.form_submit_button("Submit for evaluation"):
                try:
                    if upload:
                        created = api().post(
                            "/api/v1/submissions/",
                            {"title": title},
                            files={"archive": (upload.name, upload.getvalue(), "application/zip")},
                        )
                    else:
                        created = api().post(
                            "/api/v1/submissions/",
                            {"title": title, "repository_url": url, "git_ref": ref},
                        )
                    st.session_state["track"] = created["evaluation_runs"][0]["execution_id"]
                    st.success(f"Submitted {created['public_id']}: queued for evaluation.")
                except ApiError as exc:
                    show_error(exc)
        if st.session_state.get("track"):
            live_trace(st.session_state["track"])
    with mine:
        subs = results(api().get("/api/v1/submissions/"))
        if not subs:
            st.info("No submissions yet.")
        for sub in subs:
            run = sub["evaluation_runs"][-1] if sub["evaluation_runs"] else None
            with st.expander(f"{sub['title']} · {sub['status']} · {sub['created_at'][:16]}"):
                if run is None:
                    continue
                if sub["status"] not in TERMINAL and st.button(
                    "Track live", key=f"track-{run['id']}"
                ):
                    live_trace(run["execution_id"])
                if run["status"] == "COMPLETED":
                    report_view(run["id"], profiles)
                elif run["error"]:
                    st.error(run["error"])
    with creds:
        held = results(api().get("/api/v1/credentials/"))
        if not held:
            st.info(
                "No credentials issued yet. Credentials need an eligible evaluation and "
                "reviewer approval."
            )
        for c in held:
            with st.expander(f"{c['credential_type']} · {c['issued_at'][:10]} · {c['status']}"):
                receipt = c.get("receipt") or {}
                st.write(
                    f"Anchored on chain {receipt.get('chain_id')} in block "
                    f"{receipt.get('block_number')}, tx `{receipt.get('tx_hash')}`"
                )
                st.caption(
                    "Only the salted commitment is on-chain. Keep the salt private and "
                    "share the package below only with verifiers you choose."
                )
                package = {"credential": c["document"], "salt": c["salt"]}
                st.download_button(
                    "Download credential package",
                    json.dumps(package, indent=2),
                    file_name="tuniskill-credential.json",
                    mime="application/json",
                    key=f"dl-{c['credential_id']}",
                )
                st.json(c["document"], expanded=False)


def employer_view() -> None:
    profiles = results(api().get("/api/v1/job-profiles/"))
    comps = results(api().get("/api/v1/competencies/"))
    search, verify, context = st.tabs(["Talent search", "Verify a credential", "Tunisia context"])
    with search:
        c = st.columns(3)
        comp = c[0].selectbox("Competency", ["", *[x["code"] for x in comps]])
        min_level = c[1].slider("Minimum level", 0, 5, 0)
        profile = c[2].selectbox("Rank by job profile", ["", *[p["code"] for p in profiles]])
        try:
            found = api().get(
                "/api/v1/talent/", competency=comp, min_level=min_level, job_profile=profile
            )
        except ApiError as exc:
            show_error(exc)
            return
        st.caption(f"{found['count']} credentialed candidates (pseudonymous DIDs only).")
        for cand in found["results"]:
            best = max(cand["job_alignment"].items(), key=lambda kv: kv[1], default=("–", 0))
            with st.expander(f"{cand['subject_did']} · best match {best[0]} {best[1]:.0f}%"):
                st.write(f"{cand['program'] or '–'} · {cand['university'] or '–'}")
                assessments = [
                    {"competency": k, "level": v["level"]} for k, v in cand["competencies"].items()
                ]
                st.plotly_chart(charts.competency_radar(assessments), key=cand["credential_id"])
                for fb in cand.get("mentor_feedback", []):
                    st.markdown(f"Mentor feedback {'★' * fb['rating']}: {fb['comment']}")
    with verify:
        verify_widget(key="employer")
    with context:
        governorate_map()
        st.caption(charts.load_governorates()["note"])


def voice_notes(execution_id: int, comment_key: str) -> None:
    """Oral defense: reviewer records spoken notes and Groq Whisper transcribes them."""
    with st.container(border=True):
        st.markdown("🎙️ **Oral defense: dictate the answers or reviewer notes**")
        if not voice.stt_available():
            st.caption("Voice dictation needs GROQ_API_KEY on the dashboard. Typing still works.")
            return
        label = st.selectbox("Spoken language", list(voice.LANGUAGES), key=f"l-{execution_id}")
        clip = st.audio_input("Record", key=f"a-{execution_id}")
        if clip is not None and st.button("Transcribe", key=f"t-{execution_id}"):
            try:
                text = voice.transcribe(clip.getvalue(), voice.LANGUAGES[label])
            except Exception as exc:  # network, quota or API error: never break the page
                st.error(f"Transcription failed: {exc}")
            else:
                previous = st.session_state.get(comment_key, "")
                st.session_state[comment_key] = f"{previous}\n{text}".strip()


def admin_view(user: dict) -> None:
    queue, all_exec, chain, system = st.tabs(
        ["Approval queue", "Executions & traces", "Credentials & transactions", "System"]
    )
    with queue:
        pending = results(api().get("/api/v1/executions/", status="AWAITING_APPROVAL"))
        if not pending:
            st.info("Nothing awaiting approval.")
        for ex in pending:
            with st.expander(f"#{ex['id']} · {ex['submission_title']} · {ex['student_did']}"):
                detail = api().get(f"/api/v1/executions/{ex['id']}/")
                eligibility = [
                    e
                    for e in detail["events"]
                    if e["node"] == "check_eligibility" and e["event_type"] == "node"
                ]
                if eligibility:
                    st.info(eligibility[-1]["payload"].get("summary"))
                report_view(
                    detail["evaluation_run"], results(api().get("/api/v1/job-profiles/")), user
                )
                if user["role"] == "REVIEWER":
                    voice_notes(ex["id"], f"c-{ex['id']}")
                    comment = st.text_area("Oral-defense notes / comment", key=f"c-{ex['id']}")
                    a, r = st.columns(2)
                    for col, decision in ((a, "APPROVE"), (r, "REJECT")):
                        if col.button(decision.title(), key=f"{decision}-{ex['id']}"):
                            try:
                                api().post(
                                    f"/api/v1/executions/{ex['id']}/approval/",
                                    {"decision": decision, "comment": comment},
                                )
                                st.success(f"{decision} recorded: the worker resumes the thread.")
                                st.session_state["track"] = ex["id"]
                            except ApiError as exc:
                                show_error(exc)
                else:
                    st.caption("Only REVIEWER accounts can decide.")
        if st.session_state.get("track"):
            live_trace(st.session_state["track"])
    with all_exec:
        execs = results(api().get("/api/v1/executions/"))
        if execs:
            chosen = st.selectbox(
                "Execution",
                [e["id"] for e in execs],
                format_func=lambda i: next(
                    f"#{e['id']} {e['submission_title']} · {e['status']}"
                    for e in execs
                    if e["id"] == i
                ),
            )
            detail = api().get(f"/api/v1/executions/{chosen}/")
            st.write(
                f"Status **{detail['status']}** · node `{detail['current_node']}` · "
                f"LLM provider `{detail['llm_provider'] or '–'}` · "
                f"approval {detail['approval_status']}"
            )
            if detail["error"]:
                st.error(detail["error"])
            trace_table(detail["events"])
            if detail["final_report"]:
                st.json(detail["final_report"], expanded=False)
            measured = detail["final_report"].get("measured", {}) if detail["final_report"] else {}
            if measured.get("report_digest") and st.toggle("Show evaluation report"):
                report_view(
                    detail["evaluation_run"], results(api().get("/api/v1/job-profiles/")), user
                )
    with chain:
        issued = results(api().get("/api/v1/credentials/"))
        st.caption("Salts are never shown here: only the holder receives them.")
        st.dataframe(
            [
                {
                    "credential": c["credential_id"],
                    "subject": c["subject_did"],
                    "status": c["status"],
                    "commitment": c["commitment"],
                    "tx_hash": (c.get("receipt") or {}).get("tx_hash"),
                    "block": (c.get("receipt") or {}).get("block_number"),
                }
                for c in issued
            ],
            hide_index=True,
            width="stretch",
        )
        if user["role"] == "REVIEWER":
            active = [c["credential_id"] for c in issued if c["status"] == "ISSUED"]
            if active:
                target_cred = st.selectbox("Revoke an issued credential", active, key="rev-select")
                if st.button("Revoke on-chain", key="rev-btn"):
                    try:
                        res = api().post(f"/api/v1/credentials/{target_cred}/revoke/")
                        st.warning(f"Revoked {res['credential_id']} in tx {res['tx_hash']}")
                    except ApiError as exc:
                        show_error(exc)
    with system:
        status = api().get("/api/v1/system/status/")
        cols = st.columns(3)
        for col, (name, svc) in zip(cols, status["services"].items(), strict=False):
            col.metric(
                name, "up" if svc.get("ok") else "down", svc.get("error") or svc.get("block") or ""
            )
        st.write("Counts", status["counts"])
        st.write(f"LLM provider: `{status['llm_provider']}`")
        rows = charts.ml_metrics_rows(status.get("ml_metrics"))
        if rows:
            st.subheader("Model evaluation (synthetic labelled data)")
            st.dataframe(rows, hide_index=True, width="stretch")
        governorate_map()
        st.caption(charts.load_governorates()["note"])


def main() -> None:
    user = sidebar()
    st.title("TuniSkill-DID · Track 06")
    if not user:
        st.write(
            "Project-based competency evaluation: AST & security audit in an isolated "
            "evaluator, explainable competency scores, TN/EU job-profile gap analysis, "
            "human-approved credentials anchored as salted commitments on a local chain."
        )
        st.subheader("Verify a credential (no account needed)")
        verify_widget(key="public")
        return
    role = user["role"]
    if role == "STUDENT":
        student_view()
    elif role == "EMPLOYER":
        employer_view()
    else:
        admin_view(user)


main()
