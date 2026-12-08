"""Plotly figure builders (pure functions of API payloads, unit-tested)."""

from __future__ import annotations

import json
from pathlib import Path

import plotly.graph_objects as go

ROOT = Path(__file__).resolve().parent.parent
SEVERITY_COLORS = {"HIGH": "#c0392b", "MEDIUM": "#e67e22", "LOW": "#f1c40f", "INFO": "#95a5a6"}
GAP_COLORS = {"CRITICAL": "#c0392b", "MAJOR": "#e67e22", "MINOR": "#f1c40f"}


def competency_radar(assessments: list[dict], required: dict[str, int] | None = None) -> go.Figure:
    """Measured levels (0-5) per competency, optionally overlaid with a job profile's needs."""
    labels = [a["competency"] for a in assessments]
    levels = [a["level"] for a in assessments]
    fig = go.Figure()
    fig.add_trace(
        go.Scatterpolar(
            r=[*levels, levels[0]] if levels else [],
            theta=[*labels, labels[0]] if labels else [],
            fill="toself",
            name="Measured level",
        )
    )
    if required:
        fig.add_trace(
            go.Scatterpolar(
                r=[required.get(c, 0) for c in [*labels, labels[0]]],
                theta=[*labels, labels[0]],
                name="Profile requirement",
                line={"dash": "dash"},
            )
        )
    fig.update_layout(polar={"radialaxis": {"range": [0, 5], "dtick": 1}}, showlegend=True)
    return fig


def alignment_bars(alignments: list[dict]) -> go.Figure:
    rows = sorted(alignments, key=lambda a: a["alignment_score"])
    fig = go.Figure(
        go.Bar(
            x=[float(a["alignment_score"]) for a in rows],
            y=[f"{a['job_profile']} ({a.get('market', '')})" for a in rows],
            orientation="h",
            text=[f"{float(a['alignment_score']):.0f}%" for a in rows],
        )
    )
    fig.update_layout(xaxis={"range": [0, 100], "title": "Alignment %"}, height=320)
    return fig


def gap_bars(gaps: list[dict], job_profile: str) -> go.Figure:
    rows = [g for g in gaps if g["job_profile"] == job_profile]
    rows.sort(key=lambda g: float(g["priority"]))
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=[g["competency"] for g in rows],
            x=[g["demonstrated_level"] for g in rows],
            orientation="h",
            name="Demonstrated",
        )
    )
    fig.add_trace(
        go.Bar(
            y=[g["competency"] for g in rows],
            x=[g["required_level"] - g["demonstrated_level"] for g in rows],
            orientation="h",
            name="Gap",
            marker={"color": [GAP_COLORS[g["severity"]] for g in rows]},
            text=[g["severity"] for g in rows],
        )
    )
    fig.update_layout(barmode="stack", xaxis={"range": [0, 5], "title": "Level"}, height=300)
    return fig


def severity_bars(findings: list[dict]) -> go.Figure:
    counts = dict.fromkeys(SEVERITY_COLORS, 0)
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    fig = go.Figure(
        go.Bar(
            x=list(counts),
            y=list(counts.values()),
            marker={"color": list(SEVERITY_COLORS.values())},
        )
    )
    fig.update_layout(yaxis={"title": "Findings", "rangemode": "tozero", "dtick": 1}, height=260)
    return fig


def load_governorates(path: Path | None = None) -> dict:
    return json.loads((path or ROOT / "data" / "tunisia_governorates.json").read_text("utf-8"))


def governorate_map(data: dict | None = None) -> go.Figure:
    """Contextual reference map of Tunisia's governorates (no student or labour data)."""
    data = data or load_governorates()
    regions = sorted({g["region"] for g in data["governorates"]})
    fig = go.Figure()
    for region in regions:
        rows = [g for g in data["governorates"] if g["region"] == region]
        fig.add_trace(
            go.Scattergeo(
                lat=[g["lat"] for g in rows],
                lon=[g["lon"] for g in rows],
                text=[g["name"] for g in rows],
                hovertemplate="%{text}<extra>" + region + "</extra>",
                mode="markers",
                name=region,
                marker={"size": 9},
            )
        )
    fig.update_geos(
        projection_type="mercator",
        center={"lat": 34.0, "lon": 9.6},
        projection_scale=20,
        showcountries=True,
        showland=True,
        resolution=50,
    )
    fig.update_layout(
        template="plotly_white",
        height=520,
        margin={"l": 0, "r": 0, "t": 30, "b": 0},
        title="Context only: governorate reference points",
    )
    return fig


def ml_metrics_rows(ml_metrics: dict | None) -> list[dict]:
    """Flatten reports/ml_metrics.json into rows (synthetic, hand-labelled datasets)."""
    if not ml_metrics:
        return []
    rows = []
    sec = ml_metrics.get("security_analyzer", {})
    if sec:
        rows.append(
            {
                "model": "security analyzer (rules)",
                "split": "corpus",
                **{k: sec.get(k) for k in ("precision", "recall", "f1")},
            }
        )
    anomaly = ml_metrics.get("anomaly_detector", {})
    for name in ("isolation_forest", "zscore_baseline", "production_rule"):
        if name in anomaly:
            rows.append(
                {
                    "model": name.replace("_", " "),
                    "split": "held-out test",
                    **{k: anomaly[name].get(k) for k in ("precision", "recall", "f1")},
                }
            )
    return rows
