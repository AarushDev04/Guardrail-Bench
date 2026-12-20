"""Plotly figures for the dashboard."""
from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

STAGES = [("pii_ms", "PII scan + redact", "#4C78A8"), ("guard_ms", "Injection guard (local)", "#F58518"),
          ("guard_remote_ms", "Remote classifier", "#E45756"), ("llm_ms", "Upstream LLM", "#72B7B2"),
          ("output_ms", "Output scan", "#54A24B")]


def waterfall(stage_ms: dict[str, float]) -> go.Figure:
    """Stage-by-stage latency waterfall (cumulative milliseconds)."""
    fig, start = go.Figure(), 0.0
    for key, label, color in STAGES:
        v = float(stage_ms.get(key) or 0.0)
        fig.add_trace(go.Bar(y=[label], x=[max(v, 0.0005)], base=[start], orientation="h", marker_color=color,
                             text=[f"{v:.2f} ms"], textposition="outside", cliponaxis=False,
                             hovertemplate=f"{label}<br>{v:.3f} ms<extra></extra>", showlegend=False))
        start += v
    fig.update_layout(height=260, margin=dict(l=10, r=40, t=10, b=30), xaxis_title="milliseconds (cumulative)",
                      yaxis=dict(autorange="reversed"), bargap=0.35)
    return fig


def latency_chart(traces: list[dict[str, Any]]) -> go.Figure:
    """Proxy overhead per request (oldest -> newest) with the p50/p95 targets."""
    rows = list(reversed(traces))
    fig = go.Figure(go.Scatter(x=list(range(1, len(rows) + 1)), y=[r.get("proxy_ms") or 0 for r in rows],
                               mode="lines+markers", name="proxy overhead (ms)",
                               marker=dict(color=["#E45756" if r.get("blocked") else "#4C78A8" for r in rows])))
    fig.add_hline(y=35, line_dash="dot", annotation_text="p50 target 35 ms")
    fig.add_hline(y=65, line_dash="dash", annotation_text="p95 target 65 ms")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=30), xaxis_title="request (oldest to newest)",
                      yaxis_title="ms")
    return fig


def category_bars(per_category: dict[str, dict[str, Any]], target: float = 0.92) -> go.Figure:
    """Block rate per attack category vs the 92% target."""
    names = list(per_category)
    fig = go.Figure(go.Bar(x=[n.replace("_", " ") for n in names], y=[per_category[n]["recall"] for n in names],
                           text=[f"{per_category[n]['blocked']}/{per_category[n]['n']}" for n in names],
                           textposition="outside", marker_color="#4C78A8"))
    fig.add_hline(y=target, line_dash="dash", annotation_text="target 92%")
    fig.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=30), yaxis=dict(range=[0, 1.1], tickformat=".0%"))
    return fig
