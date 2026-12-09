"""Generate TuniSkill-DID (Track 06) Defense Presentation (.pptx and .pdf).

Produces both:
  - presentation/TuniSkill_DID_DS2_Defense_Slides.pptx
  - presentation/TuniSkill_DID_DS2_Defense_Slides.pdf

Covers all deliverables required by DS2 Specification (2026-2027) §7.1:
UML Class & Sequence diagrams, 6-Layer Multi-Protocol Architecture diagram,
Protocol Comparison Matrix, Security & Hardening, ML & Security Metrics table,
and End-to-End Demo summary.
"""

from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "presentation"
METRICS_PATH = ROOT / "reports" / "ml_metrics.json"


def _load_metrics() -> dict:
    if METRICS_PATH.exists():
        return json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    return {}


# ---- Colors ----
NAVY = RGBColor(15, 23, 42)
BLUE = RGBColor(37, 99, 235)
TEAL = RGBColor(13, 148, 136)
RED = RGBColor(220, 38, 38)
AMBER = RGBColor(217, 119, 6)
PURPLE = RGBColor(124, 58, 237)
SLATE = RGBColor(71, 85, 105)
LIGHT = RGBColor(248, 250, 252)
WHITE = RGBColor(255, 255, 255)
BORDER = RGBColor(203, 213, 225)


def _bg(slide, color: RGBColor):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _header(slide, title: str, subtitle: str, tag: str = "TRACK 06 · TUNISKILL-DID"):
    _bg(slide, LIGHT)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.15))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()

    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(1.15), Inches(13.333), Inches(0.06))
    accent.fill.solid()
    accent.fill.fore_color.rgb = RED
    accent.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.18), Inches(9.5), Inches(0.85))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(24)
    p.font.bold = True
    p.font.color.rgb = WHITE

    p2 = tf.add_paragraph()
    p2.text = subtitle
    p2.font.size = Pt(12)
    p2.font.color.rgb = RGBColor(148, 163, 184)

    pill = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(10.3), Inches(0.32), Inches(2.55), Inches(0.46))
    pill.fill.solid()
    pill.fill.fore_color.rgb = BLUE
    pill.line.fill.background()
    ptf = pill.text_frame
    ptf.paragraphs[0].text = tag
    ptf.paragraphs[0].alignment = PP_ALIGN.CENTER
    ptf.paragraphs[0].font.size = Pt(10)
    ptf.paragraphs[0].font.bold = True
    ptf.paragraphs[0].font.color.rgb = WHITE


def _card(slide, x, y, w, h, title: str, bullets: list[str], accent: RGBColor = BLUE):
    box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = WHITE
    box.line.color.rgb = BORDER
    box.line.width = Pt(1)

    top = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(0.08))
    top.fill.solid()
    top.fill.fore_color.rgb = accent
    top.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(x + 0.18), Inches(y + 0.16), Inches(w - 0.36), Inches(h - 0.25))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(14)
    p.font.bold = True
    p.font.color.rgb = NAVY
    p.space_after = Pt(6)

    for b in bullets:
        bp = tf.add_paragraph()
        bp.text = f"• {b}"
        bp.font.size = Pt(11.5)
        bp.font.color.rgb = SLATE
        bp.space_after = Pt(4)


def _node_box(slide, x, y, w, h, title: str, sub: str, fill_rgb: RGBColor):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill_rgb
    s.line.fill.background()
    tf = s.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title
    p.alignment = PP_ALIGN.CENTER
    p.font.size = Pt(12)
    p.font.bold = True
    p.font.color.rgb = WHITE
    p2 = tf.add_paragraph()
    p2.text = sub
    p2.alignment = PP_ALIGN.CENTER
    p2.font.size = Pt(10)
    p2.font.color.rgb = RGBColor(226, 232, 240)


def _add_table(slide, x, y, w, h, headers: list[str], rows: list[list[str]]):
    tbl_shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w), Inches(h))
    tbl = tbl_shape.table
    for c_idx, head in enumerate(headers):
        cell = tbl.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        p = cell.text_frame.paragraphs[0]
        p.text = head
        p.font.size = Pt(11)
        p.font.bold = True
        p.font.color.rgb = WHITE
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE if r_idx % 2 == 1 else RGBColor(241, 245, 249)
            p = cell.text_frame.paragraphs[0]
            p.text = val
            p.font.size = Pt(10.5)
            p.font.color.rgb = NAVY if c_idx == 0 else SLATE
            if c_idx == 0:
                p.font.bold = True


def build_slides_spec(metrics: dict) -> list[dict]:
    sec = metrics.get("security_analyzer", {})
    anom = metrics.get("anomaly_detector", {})
    if_m = anom.get("isolation_forest", {})
    zs_m = anom.get("zscore_baseline", {})
    pr_m = anom.get("production_rule", {})

    return [
        {
            "kind": "title",
            "title": "TuniSkill-DID (Track 06)",
            "subtitle": "Autonomous University-to-Industry Skills-Mismatch Auditor & Verifiable Micro-Credential Platform",
            "meta": [
                "ISG Tunis — Higher Institute of Management of Tunis (University of Tunis)",
                "Team (3-BIS): Mohamed Najib Chabbouh · Emna Bchir · Moemen Riahi · Bilel Naili",
                "Course: AI Engineering & Software Architecture in Django 6 (3-BI & 3-BIS)",
                "Academic Coordinator: Chaouki Bayoudhi | DS2 Capstone 2026–2027",
                "Stack: Django 6 · DRF · Strawberry GraphQL · gRPC · LangGraph · FastMCP · Solidity/Anvil · Streamlit",
            ],
        },
        {
            "kind": "cards",
            "title": "1. Problem Statement & National Impact (Tunisia / EU)",
            "subtitle": "Closing the graduate-to-industry trust gap without leaking private student code",
            "cards": [
                ("The Skills-Verification Gap", BLUE, [
                    "Paper diplomas do not prove hands-on Django, API, testing, or security mastery.",
                    "Tunisian tech firms & EU remote employers waste weeks re-screening junior candidates.",
                    "Self-reported resumes cannot distinguish copied repos from disciplined engineering.",
                ]),
                ("The TuniSkill-DID Solution", TEAL, [
                    "Students submit a Python ZIP or HTTPS Git URL via REST / Streamlit.",
                    "Isolated gRPC evaluator runs AST metrics, 14 security rules & sandboxed pytest.",
                    "LangGraph + SkillGraphMCP map evidence to 9 competencies & 8 TN/EU job profiles.",
                ]),
                ("Privacy-Preserving Trust", PURPLE, [
                    "Human mentor/reviewer gates issuance via LangGraph interrupt() + oral defense Q&A.",
                    "Issues W3C-VC-shaped JSON signed with EIP-191 (did:pkh issuer, did:tuniskill subject).",
                    "Only a 68-byte salted keccak commitment + schemaHash is anchored on Anvil EVM.",
                ]),
            ],
        },
        {
            "kind": "arch",
            "title": "2. Unified 6-Layer Multi-Protocol Architecture",
            "subtitle": "Each protocol solves a distinct boundary: REST/SSE, GraphQL DataLoader, gRPC, MCP, JSON-RPC",
        },
        {
            "kind": "cards",
            "title": "3. UML Class Diagram & Domain Model (17 Django Models)",
            "subtitle": "Normalized PostgreSQL 16 schema with TextChoices, CheckConstraints, and composite indexes",
            "cards": [
                ("accounts (Custom AbstractUser)", BLUE, [
                    "User: 4 roles (STUDENT, EMPLOYER, REVIEWER, AGENT_SERVICE), DB CHECK on role.",
                    "StudentProfile: pseudonymous did:tuniskill:<hex>, university, program, governorate.",
                    "EmployerProfile: company_name, industry, verified flag.",
                ]),
                ("submissions & competencies", TEAL, [
                    "ProjectSubmission (archive OR git_url constraint) -> EvaluationRun (digest, metrics).",
                    "AnalysisFinding (TSK-S1xx / A2xx / T3xx), TestExecutionSummary, MentorFeedback.",
                    "Competency (9) <-> JobMarketProfile (8 TN/EU) via JobRequirement, CompetencyAssessment, SkillGap.",
                ]),
                ("workflows & credentials", PURPLE, [
                    "AgentExecution (thread_id, status, approval_status, checkpoints in PostgreSQL).",
                    "AgentTraceEvent (seq, node, event_type, payload) streamed over SSE.",
                    "VerifiableCredential (document, commitment, salt, ISSUED/REVOKED) <-> BlockchainReceipt (tx_hash).",
                ]),
            ],
        },
        {
            "kind": "seq",
            "title": "4. UML Sequence Diagram (End-to-End Lifecycle)",
            "subtitle": "From submission to LangGraph PostgresSaver interrupt(), reviewer approval, and Anvil anchoring",
        },
        {
            "kind": "table",
            "title": "5. Multi-Protocol Architecture Comparison Matrix",
            "subtitle": "Why TuniSkill-DID combines REST, Strawberry GraphQL, gRPC, FastMCP, SSE & JSON-RPC",
            "headers": ["Protocol", "Endpoint / Port", "Role in TuniSkill-DID", "Why Not Replace With REST?"],
            "rows": [
                ["REST (DRF + JWT)", "/api/v1/* (:8001)", "Auth, ZIP/Git upload, approvals, revocation, public verify", "Best fit for file uploads, OpenAPI & RBAC CRUD"],
                ["Strawberry GraphQL", "/graphql/ (:8001)", "Nested student->credential->run->gaps + verify", "DjangoOptimizerExtension prevents N+1 queries; QueryDepthLimiter"],
                ["gRPC (proto3)", "evaluator:50051", "Binary archive transfer & isolated AST/pytest RPC", "Strong typed protobuf contract across container isolation boundary"],
                ["FastMCP (MCP)", "mcp:8765/mcp", "4 skillgraph:// resources + 6 Pydantic tools", "Standardized agent-to-skill protocol with Bearer auth"],
                ["SSE (Daphne ASGI)", "/executions/{id}/events/", "Real-time LangGraph node & MCP trace streaming", "Native browser EventSource with Last-Event-ID resume"],
                ["JSON-RPC (Web3.py)", "anvil:8545", "Anchor, verify & revoke commitments on EVM", "Immutable cryptographic audit trail on SkillCredentialRegistry.sol"],
            ],
        },
        {
            "kind": "cards",
            "title": "6. Stateful LangGraph Agent, SkillGraphMCP & 3 Modular Skills",
            "subtitle": "Real cyclic StateGraph with PostgresSaver checkpointing and human-in-the-loop interrupt()",
            "cards": [
                ("Oral-Defense Voice & LangGraph", BLUE, [
                    "10 nodes: intake -> evaluate_repository (retry <=2) -> extract_competencies -> analyze_skill_gaps.",
                    "Oral-defense loop: generate_defense_questions <-> review_defense_questions (<=3 cycles + fallback).",
                    "Voice Q&A (/oral-defense/): Groq Whisper STT + LLM/fallback grading + Web Speech TTS playback.",
                ]),
                ("SkillGraphMCP (FastMCP)", AMBER, [
                    "Resources: skillgraph://competencies, job-profiles, job-profiles/{code}, issuer/did-document.",
                    "Tools: audit_repository, analyze_skill_gaps, prepare_verifiable_credential, issue_verifiable_credential, verify_credential, revoke_verifiable_credential.",
                    "Protected by _BearerAuthMiddleware (MCP_AUTH_TOKEN) over streamable-http.",
                ]),
                ("3 Unit-Tested Track 6 Skills", TEAL, [
                    "PythonASTArchitectureAuditorSkill: gRPC evaluator client + 9-competency weighted scoring.",
                    "JobMarketSkillGapAnalyzerSkill: alignment vs 8 TN/EU profiles + severity-ranked learning plan.",
                    "W3CVerifiableCredentialMinterSkill: eligibility checks, EIP-191 signing, salted keccak anchor & revoke.",
                ]),
            ],
        },
        {
            "kind": "table",
            "title": "7. Static Analysis, ML Anomaly & Security Corpus Metrics",
            "subtitle": "Reproducible benchmarks from scripts/evaluate_models.py (reports/ml_metrics.json)",
            "headers": ["Component / Model", "Dataset & Scope", "Precision", "Recall", "F1-Score"],
            "rows": [
                ["Security Analyser (14 rules)", "38-snippet corpus (TP=22, FP=1, FN=3)", f"{sec.get('precision', 0.9565):.4f}", f"{sec.get('recall', 0.88):.4f}", f"{sec.get('f1', 0.9167):.4f}"],
                ["IsolationForest (n=200, c=0.1)", "132 synthetic held-out samples (10 anomalies)", f"{if_m.get('precision', 0.5556):.4f}", f"{if_m.get('recall', 1.0):.4f}", f"{if_m.get('f1', 0.7143):.4f}"],
                ["Rolling Z-Score Baseline (|z|>4)", "132 synthetic held-out samples (10 anomalies)", f"{zs_m.get('precision', 0.8333):.4f}", f"{zs_m.get('recall', 0.5):.4f}", f"{zs_m.get('f1', 0.625):.4f}"],
                ["Production Rule (IF OR |z|>4)", "Review-only anomaly flag (never alters score)", f"{pr_m.get('precision', 0.5556):.4f}", f"{pr_m.get('recall', 1.0):.4f}", f"{pr_m.get('f1', 0.7143):.4f}"],
            ],
        },
        {
            "kind": "cards",
            "title": "8. Security Architecture & Resolved Audit Hardening",
            "subtitle": "4-Role RBAC + Container Sandbox + Remediation of C1, C2, C3 & H1",
            "cards": [
                ("Container & Process Sandbox", RED, [
                    "Evaluator container: uid 10001, read-only rootfs, cap_drop ALL, internal eval_net only.",
                    "C3 Fixed: init=true, restart=unless-stopped, and TTL job eviction in grpc_server.py.",
                    "ZIP defenses: <=10 MiB, <=50 MiB uncompressed, no symlinks, no path traversal.",
                ]),
                ("Trust-Boundary & Anti-Cheat Fixes", AMBER, [
                    "C1 Fixed: MCP_AUTH_TOKEN bearer middleware blocks unauthenticated calls from eval_net.",
                    "C2 Fixed: Security rule TSK-S114 detects conftest.py hookwrapper/makereport tampering (HIGH).",
                    "Q1 Fixed: worker.claim_next() atomically marks RUNNING inside select_for_update(skip_locked).",
                ]),
                ("API & GraphQL Protection", BLUE, [
                    "H1 Fixed: QueryDepthLimiter(max_depth=7) + MaxTokensLimiter(1200) + backend mem_limit.",
                    "JWT RBAC: privileged roles cannot self-register; object-level 404 prevents ID leaks.",
                    "Revocation: POST /api/v1/credentials/{id}/revoke/ (REVIEWER only) updates chain & DB.",
                ]),
            ],
        },
        {
            "kind": "cards",
            "title": "9. Blockchain, Privacy, Dashboard & n8n Automation",
            "subtitle": "Zero PII on-chain · Real-time SSE cockpit · Boundary choreography",
            "cards": [
                ("SkillCredentialRegistry.sol (Anvil)", PURPLE, [
                    "Solidity ^0.8.24 compiled with Foundry (10/10 Forge tests passing).",
                    "anchor(bytes32 commitment, bytes32 schemaHash): only 68 bytes calldata, zero PII.",
                    "Salt stays off-chain with holder; anyone verifies independently via REST/GraphQL/CLI.",
                ]),
                ("Streamlit + Plotly Cockpit (:8502)", TEAL, [
                    "Student: ZIP/Git upload, live SSE trace, radar, Voice Oral Defense (Whisper + Web Speech TTS), VC.",
                    "Employer: pseudonymous talent search, public verifier, 24-governorate Tunisia map.",
                    "Reviewer: approval queue, multi-lang voice dictation (dashboard/voice.py), revocation, health.",
                ]),
                ("n8n Boundary Workflow", AMBER, [
                    "workflows/tuniskill_n8n_boundary_workflow.json (profile: n8n in docker-compose).",
                    "Inbound: scheduled GitHub metadata sync -> POST /api/v1/submissions/.",
                    "Outbound: Django notifies credential.issued / credential.revoked (IDs only, zero PII).",
                ]),
            ],
        },
        {
            "kind": "cards",
            "title": "10. Live Demo Plan & Verification Evidence",
            "subtitle": "One-command Docker Compose deployment & reproducible test suite",
            "cards": [
                ("One-Command Launch", BLUE, [
                    "docker compose up -d --build --wait (db, anvil, deployer, evaluator, mcp, backend, worker, dashboard).",
                    "python scripts/demo_flow.py (full API walkthrough: submit -> evaluate -> approve -> anchor -> verify).",
                    "python scripts/seed_demo.py (demo-student, demo-employer, reviewer).",
                ]),
                ("Demo Checkpoints (5-10 min Video)", TEAL, [
                    "1. Submit good_library vs vulnerable_app (AST + TSK-S1xx findings + pytest sandbox).",
                    "2. Watch real-time SSE trace pause at LangGraph interrupt() for human approval.",
                    "3. Approve -> Anvil tx mined -> verify valid vs tampered JSON -> revoke & verify fails.",
                ]),
                ("Automated Verification", PURPLE, [
                    "Host & integration pytest suite (REST, GraphQL N+1 & depth limit, gRPC, MCP, Web3).",
                    "Hardened container sandbox suite (non-root, rlimits, network block) + 10 Foundry tests.",
                    "Ruff lint & format clean across all source packages.",
                ]),
            ],
        },
    ]


def write_pptx(specs: list[dict], out_path: Path) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    for spec in specs:
        slide = prs.slides.add_slide(blank)
        kind = spec["kind"]
        if kind == "title":
            _bg(slide, NAVY)
            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.25), Inches(7.5))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RED
            bar.line.fill.background()

            tb = slide.shapes.add_textbox(Inches(0.9), Inches(1.4), Inches(11.5), Inches(4.8))
            tf = tb.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = spec["title"]
            p.font.size = Pt(44)
            p.font.bold = True
            p.font.color.rgb = WHITE
            p.space_after = Pt(12)

            p2 = tf.add_paragraph()
            p2.text = spec["subtitle"]
            p2.font.size = Pt(20)
            p2.font.color.rgb = RGBColor(147, 197, 253)
            p2.space_after = Pt(28)

            for m in spec["meta"]:
                pm = tf.add_paragraph()
                pm.text = m
                pm.font.size = Pt(14)
                pm.font.color.rgb = RGBColor(203, 213, 225)
                pm.space_after = Pt(8)

        elif kind == "cards":
            _header(slide, spec["title"], spec["subtitle"])
            cards = spec["cards"]
            w = 3.85
            gap = 0.29
            start_x = 0.6
            for idx, (ctitle, accent, bullets) in enumerate(cards):
                _card(slide, start_x + idx * (w + gap), 1.5, w, 5.5, ctitle, bullets, accent)

        elif kind == "table":
            _header(slide, spec["title"], spec["subtitle"])
            _add_table(slide, 0.6, 1.55, 12.133, 5.2, spec["headers"], spec["rows"])

        elif kind == "arch":
            _header(slide, spec["title"], spec["subtitle"])
            _node_box(slide, 0.55, 1.6, 2.5, 1.25, "Streamlit Dashboard", "REST + SSE (:8502)\nPlotly Geo & Charts", TEAL)
            _node_box(slide, 3.65, 1.6, 3.1, 1.25, "Django 6 + Daphne ASGI", "REST · GraphQL · SSE (:8001)\nJWT RBAC + DepthLimiter", BLUE)
            _node_box(slide, 7.35, 1.6, 2.5, 1.25, "PostgreSQL 16", "17 Domain Models\n+ LangGraph Checkpoints", NAVY)
            _node_box(slide, 10.4, 1.6, 2.4, 1.25, "n8n Boundary", "Inbound Sync &\nOutbound Alerts", AMBER)
            _node_box(slide, 3.65, 3.5, 3.1, 1.3, "LangGraph Worker", "Cyclic StateGraph + interrupt()\nGroq / Ollama / Fallback", PURPLE)
            _node_box(slide, 7.35, 3.5, 2.5, 1.3, "SkillGraphMCP", "FastMCP + Bearer Auth\n4 Resources · 6 Tools · 3 Skills", AMBER)
            _node_box(slide, 3.65, 5.4, 3.1, 1.35, "Evaluator Sandbox", "gRPC (:50051) · Non-Root\nAST + 14 Rules + pytest", RED)
            _node_box(slide, 7.35, 5.4, 2.5, 1.35, "Foundry Anvil EVM", "SkillCredentialRegistry.sol\n68B Commitment + Revoke", NAVY)
            _card(slide, 10.2, 3.5, 2.6, 3.25, "Trust Boundaries", [
                "eval_net is internal-only.",
                "MCP requires Bearer token.",
                "No PII leaves to Anvil.",
                "Dashboard is API-only.",
            ], RED)

        elif kind == "seq":
            _header(slide, spec["title"], spec["subtitle"])
            steps = [
                ("1. Student -> REST", "POST /api/v1/submissions/ (ZIP or HTTPS Git URL) -> creates EvaluationRun & QUEUED execution."),
                ("2. Worker -> LangGraph", "claim_next() atomically locks execution (SKIP LOCKED + RUNNING) & starts PostgresSaver thread."),
                ("3. MCP -> gRPC Evaluator", "audit_repository calls EvaluationService: safe extract -> AST + TSK-S1xx + sandboxed pytest."),
                ("4. Competencies & Gaps", "SkillGraphMCP maps metrics to 9 competencies & 8 TN/EU job profiles; IsolationForest flags outliers."),
                ("5. Oral Defense & Interrupt", "LLM/fallback generates defense questions; review loop checks citations; interrupt() awaits REVIEWER."),
                ("6. Approve & Anchor", "Reviewer POST /approval/ -> worker resumes -> EIP-191 sign + salted commitment anchored on Anvil."),
                ("7. Verify or Revoke", "Employer verifies {credential, salt} publicly (REST/GraphQL/CLI); Reviewer can revoke on-chain."),
            ]
            y = 1.45
            for idx, (label, desc) in enumerate(steps):
                box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), Inches(y), Inches(12.13), Inches(0.68))
                box.fill.solid()
                box.fill.fore_color.rgb = WHITE
                box.line.color.rgb = BORDER
                tb = slide.shapes.add_textbox(Inches(0.75), Inches(y + 0.08), Inches(11.8), Inches(0.55))
                tf = tb.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                r1 = p.add_run()
                r1.text = f"{label}:  "
                r1.font.bold = True
                r1.font.size = Pt(12)
                r1.font.color.rgb = BLUE if idx % 2 == 0 else PURPLE
                r2 = p.add_run()
                r2.text = desc
                r2.font.size = Pt(11.5)
                r2.font.color.rgb = NAVY
                y += 0.78

    prs.save(str(out_path))


def _wrap(text: str, max_chars: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= max_chars:
            cur = f"{cur} {w}".strip()
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def write_pdf(specs: list[dict], out_path: Path) -> None:
    page_size = landscape((960, 540))  # 16:9 points
    W, H = page_size
    c = canvas.Canvas(str(out_path), pagesize=page_size)

    C_NAVY = colors.HexColor("#0F172A")
    C_BLUE = colors.HexColor("#2563EB")
    C_RED = colors.HexColor("#DC2626")
    C_SLATE = colors.HexColor("#475569")
    C_LIGHT = colors.HexColor("#F8FAFC")
    C_BORDER = colors.HexColor("#CBD5E1")

    for spec in specs:
        kind = spec["kind"]
        if kind == "title":
            c.setFillColor(C_NAVY)
            c.rect(0, 0, W, H, fill=1, stroke=0)
            c.setFillColor(C_RED)
            c.rect(0, 0, 18, H, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 34)
            c.drawString(64, H - 140, spec["title"])
            c.setFillColor(colors.HexColor("#93C5FD"))
            c.setFont("Helvetica", 15)
            y = H - 180
            for ln in _wrap(spec["subtitle"], 75):
                c.drawString(64, y, ln)
                y -= 22
            c.setFillColor(colors.HexColor("#CBD5E1"))
            c.setFont("Helvetica", 12)
            y -= 20
            for m in spec["meta"]:
                c.drawString(64, y, m)
                y -= 24
        else:
            c.setFillColor(C_LIGHT)
            c.rect(0, 0, W, H, fill=1, stroke=0)
            c.setFillColor(C_NAVY)
            c.rect(0, H - 82, W, 82, fill=1, stroke=0)
            c.setFillColor(C_RED)
            c.rect(0, H - 86, W, 4, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 19)
            c.drawString(40, H - 40, spec["title"])
            c.setFillColor(colors.HexColor("#94A3B8"))
            c.setFont("Helvetica", 10.5)
            c.drawString(40, H - 62, spec["subtitle"])

            if kind == "cards":
                cards = spec["cards"]
                cw, gap = 276, 22
                sx = 40
                for idx, (ctitle, _, bullets) in enumerate(cards):
                    x = sx + idx * (cw + gap)
                    c.setFillColor(colors.white)
                    c.setStrokeColor(C_BORDER)
                    c.roundRect(x, 42, cw, H - 155, 8, fill=1, stroke=1)
                    c.setFillColor(C_BLUE)
                    c.rect(x, H - 118, cw, 5, fill=1, stroke=0)
                    c.setFillColor(C_NAVY)
                    c.setFont("Helvetica-Bold", 12)
                    c.drawString(x + 14, H - 142, ctitle[:38])
                    c.setFillColor(C_SLATE)
                    c.setFont("Helvetica", 10)
                    by = H - 170
                    for b in bullets:
                        for j, ln in enumerate(_wrap(b, 42)):
                            prefix = "• " if j == 0 else "  "
                            c.drawString(x + 14, by, prefix + ln)
                            by -= 15
                        by -= 8

            elif kind == "table":
                headers = spec["headers"]
                rows = spec["rows"]
                col_w = (W - 80) / len(headers)
                y = H - 135
                c.setFillColor(C_NAVY)
                c.rect(40, y - 24, W - 80, 26, fill=1, stroke=0)
                c.setFillColor(colors.white)
                c.setFont("Helvetica-Bold", 10)
                for i, h in enumerate(headers):
                    c.drawString(48 + i * col_w, y - 15, h[:28])
                y -= 26
                for r_idx, row in enumerate(rows):
                    rh = 42
                    c.setFillColor(colors.white if r_idx % 2 == 0 else colors.HexColor("#F1F5F9"))
                    c.setStrokeColor(C_BORDER)
                    c.rect(40, y - rh, W - 80, rh, fill=1, stroke=1)
                    for i, val in enumerate(row):
                        c.setFillColor(C_NAVY if i == 0 else C_SLATE)
                        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 9.2)
                        ty = y - 14
                        for ln in _wrap(val, int(col_w / 5.4))[:2]:
                            c.drawString(48 + i * col_w, ty, ln)
                            ty -= 13
                    y -= rh

            elif kind == "arch":
                boxes = [
                    (40, H - 205, 195, 85, "Streamlit Dashboard", "REST + SSE (:8502)", "#0D9488"),
                    (260, H - 205, 225, 85, "Django 6 + Daphne", "REST · GraphQL · SSE (:8001)", "#2563EB"),
                    (510, H - 205, 195, 85, "PostgreSQL 16", "17 Models + Checkpoints", "#0F172A"),
                    (730, H - 205, 190, 85, "n8n Boundary", "Cron Sync & Alerts", "#D97706"),
                    (260, H - 325, 225, 85, "LangGraph Worker", "StateGraph + interrupt()", "#7C3AED"),
                    (510, H - 325, 195, 85, "SkillGraphMCP", "Bearer Auth · 3 Skills", "#D97706"),
                    (260, H - 445, 225, 85, "Evaluator Sandbox", "gRPC (:50051) · Non-Root", "#DC2626"),
                    (510, H - 445, 195, 85, "Foundry Anvil EVM", "SkillCredentialRegistry.sol", "#0F172A"),
                ]
                for x, y, w, h, t, s, col in boxes:
                    c.setFillColor(colors.HexColor(col))
                    c.roundRect(x, y, w, h, 8, fill=1, stroke=0)
                    c.setFillColor(colors.white)
                    c.setFont("Helvetica-Bold", 11)
                    c.drawCentredString(x + w / 2, y + h - 30, t)
                    c.setFont("Helvetica", 9.5)
                    c.drawCentredString(x + w / 2, y + h - 50, s)

            elif kind == "seq":
                steps = [
                    "1. Student -> REST: POST /api/v1/submissions/ (ZIP or HTTPS Git URL)",
                    "2. Worker -> LangGraph: claim_next() locks row atomically & resumes/starts PostgresSaver thread",
                    "3. MCP -> gRPC Evaluator: isolated AST, 14 security rules (incl. TSK-S114), sandboxed pytest",
                    "4. Competencies & Gaps: 9 competencies, 8 TN/EU profiles, IsolationForest anomaly flag",
                    "5. Oral Defense & Interrupt: LLM/fallback questions + review loop -> interrupt() AWAITING_APPROVAL",
                    "6. Reviewer Approve -> Anvil: EIP-191 signature + 68B salted commitment anchored on-chain",
                    "7. Verify or Revoke: public REST/GraphQL/CLI verification; reviewer on-chain revocation",
                ]
                y = H - 140
                for s in steps:
                    c.setFillColor(colors.white)
                    c.setStrokeColor(C_BORDER)
                    c.roundRect(40, y - 28, W - 80, 38, 6, fill=1, stroke=1)
                    c.setFillColor(C_NAVY)
                    c.setFont("Helvetica-Bold", 10.5)
                    c.drawString(56, y - 13, s)
                    y -= 50

        c.showPage()
    c.save()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    specs = build_slides_spec(_load_metrics())
    pptx_path = OUT_DIR / "TuniSkill_DID_DS2_Defense_Slides.pptx"
    pdf_path = OUT_DIR / "TuniSkill_DID_DS2_Defense_Slides.pdf"
    write_pptx(specs, pptx_path)
    write_pdf(specs, pdf_path)
    print(f"Generated {pptx_path} and {pdf_path}")


if __name__ == "__main__":
    main()
