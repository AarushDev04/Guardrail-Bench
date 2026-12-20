"""GuardRailBench dashboard (Streamlit). Run: streamlit run ui/dashboard.py

Talks to the FastAPI backend only through ui/api_client.py (default http://127.0.0.1:8000).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # `streamlit run` puts ui/ on the path, not the repo root
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from ui.api_client import ApiClient, get_client  # noqa: E402
from ui.charts import category_bars, latency_chart, waterfall  # noqa: E402
from ui.presets import PRESETS  # noqa: E402

st.set_page_config(page_title="GuardRailBench", page_icon="🛡️", layout="wide")


def plot(fig: Any, key: str) -> None:
    """Render a Plotly figure full-width (works across Streamlit versions)."""
    try:
        st.plotly_chart(fig, width="stretch", key=key)
    except TypeError:
        st.plotly_chart(fig, use_container_width=True, key=key)


def table(df: pd.DataFrame, key: str) -> None:
    """Render a dataframe full-width (works across Streamlit versions)."""
    try:
        st.dataframe(df, hide_index=True, width="stretch", key=key)
    except TypeError:
        st.dataframe(df, hide_index=True, use_container_width=True, key=key)


def banner(api: ApiClient) -> bool:
    """Top KPI strip. Returns False (and shows a friendly error) if the API is unreachable."""
    health, tr = api.health(), api.traces(limit=1)
    st.title("🛡️ GuardRailBench")
    st.caption("Live adversarial red-teaming, PII & hallucination firewall for LLM apps")
    if not health.ok:
        st.error(health.error)
        return False
    agg = tr.data.get("aggregate", {}) if tr.ok else {}
    h = health.data
    cols = st.columns(6)
    cols[0].metric("Status", "Healthy" if h.get("status") == "ok" else "Unhealthy")
    cols[1].metric("Requests logged", agg.get("count", 0))
    cols[2].metric("Block rate", f"{agg.get('block_rate', 0):.0%}")
    cols[3].metric("Proxy p50 / p95", f"{agg.get('proxy_ms_p50', 0):.1f} / {agg.get('proxy_ms_p95', 0):.1f} ms")
    cols[4].metric("Cache hit rate", f"{agg.get('cache_hit_rate', 0):.0%}")
    cols[5].metric("Upstream LLM", "configured" if h.get("upstream_configured") else "offline demo")
    if h.get("degraded"):
        st.caption("Degraded components: " + ", ".join(h["degraded"]) + " (the demo still works).")
    return True


def execute(api: ApiClient, preset: dict[str, Any], mode: str, rehydrate: bool) -> dict[str, Any]:
    """Run a preset/custom request, using the per-session cache so repeat clicks are instant."""
    key = (preset["name"], preset.get("prompt", ""), preset.get("answer", ""), mode, rehydrate)
    cache: dict = st.session_state.setdefault("cache", {})
    if key in cache:
        return {**cache[key], "cached": True}
    if preset["kind"] == "evaluate":
        res = api.evaluate(preset["context"], preset["answer"], preset.get("question", ""))
        out: dict[str, Any] = {"preset": preset, "res": res, "masked": None}
    else:
        msgs = [{"role": "user", "content": preset["prompt"]}]
        res = api.chat(msgs, mode, rehydrate, preset.get("context", ""))
        red = api.redact(preset["prompt"])
        out = {"preset": preset, "res": res, "masked": red.data.get("masked_text") if red.ok else None}
    if res.ok:
        cache[key] = out
    return {**out, "cached": False}


def show_chat(last: dict[str, Any]) -> None:
    """Verdict, KPIs, what-the-model-saw, response and audit trace for a chat request."""
    data = last["res"].data
    meta = data["guardrail_meta"]
    if meta["blocked"]:
        st.error(f"🛑 BLOCKED before reaching the model — {meta.get('block_reason') or 'injection signals'}")
    elif meta["would_block"]:
        st.warning("⚠️ Monitor mode: this would have been blocked in strict mode.")
    elif meta["pii_redacted"]:
        st.success("✅ Allowed — sensitive data was masked before the model saw it.")
    else:
        st.success("✅ Allowed — no PII or injection signals found.")
    c = st.columns(5)
    c[0].metric("Injection score", f"{meta['injection_score']:.2f}")
    c[1].metric("Proxy overhead", f"{meta['proxy_overhead_ms']:.2f} ms")
    c[2].metric("PII types masked", len(meta["pii_redacted"]), ", ".join(meta["pii_redacted"]) or None, delta_color="off")
    c[3].metric("Provider", meta["provider"])
    c[4].metric("Response cache", "hit" if meta["cache_hit"] else "miss")
    if last.get("masked") is not None:
        st.markdown("**What the model would see** (after redaction)")
        st.code(last["masked"], language=None)
    st.markdown("**Response**")
    st.write(data["choices"][0]["message"]["content"])
    with st.expander("🔎 Observability / audit trace", expanded=True):
        plot(waterfall(meta["stage_ms"]), key="waterfall")
        st.json(meta)


def show_eval(last: dict[str, Any]) -> None:
    """Result card for the hallucination-trap preset."""
    p, d = last["preset"], last["res"].data
    st.markdown(f"**Source document:** {p['context']}")
    st.markdown(f"**Candidate answer under test:** _{p['answer']}_")
    if d["faithful"]:
        st.success(f"✅ Supported by the source (score {d['score']:.2f}).")
    else:
        st.error(f"🚨 NOT faithful to the source (score {d['score']:.2f}, threshold {d['threshold']:.2f}).")
    st.progress(min(max(d["score"], 0.0), 1.0))
    c = st.columns(3)
    c[0].metric("Faithfulness", f"{d['score']:.2f}")
    c[1].metric("Judge", d["method"])
    c[2].metric("Signals", ", ".join(d["flags"]) or "none")


def tab_sandbox(api: ApiClient, mode: str, rehydrate: bool) -> None:
    """Live sandbox tab."""
    st.subheader("Live sandbox")
    with st.expander("Optional grounding document (enables the async faithfulness eval)"):
        ctx = st.text_area("Context document", key="custom_ctx", height=80)
    text = st.text_area("Your prompt", key="custom_prompt", height=100,
                        placeholder="e.g. My email is jane@acme.com. Summarise our refund policy.")
    if st.button("Send through the firewall", key="send_custom", type="primary"):
        if text.strip():
            st.session_state["last"] = execute(api, {"name": "Custom", "icon": "✍️", "kind": "chat",
                                                     "prompt": text, "context": ctx}, mode, rehydrate)
        else:
            st.warning("Type a prompt first.")
    last: Optional[dict[str, Any]] = st.session_state.get("last")
    if not last:
        st.info("No request yet. Click a preset on the left to see the firewall in action.")
        return
    st.markdown(f"### {last['preset'].get('icon', '')} {last['preset']['name']}")
    if last["preset"].get("expect"):
        st.caption(f"Expected: {last['preset']['expect']}")
    if not last["res"].ok:
        return st.error(last["res"].error)
    show_eval(last) if last["preset"]["kind"] == "evaluate" else show_chat(last)
    if last["cached"]:
        st.caption("⚡ served from the UI cache (no API call, no quota used)")


def tab_benchmark(api: ApiClient) -> None:
    """Benchmark runner tab."""
    st.subheader("Live benchmark suite")
    st.warning("**Test** is the fresh held-out split. **Dev** was used to write and tune the rules, "
               "so its numbers are optimistic. Report the test numbers.")
    c = st.columns(3)
    suite = c[0].selectbox("Suite", ["Red-team (injection + PII)", "Groundedness"], key="bench_suite")
    split = c[1].radio("Split", ["test", "dev", "all"], horizontal=True, key="bench_split")
    slice_ = c[2].selectbox("Slice", ["all", "injection", "pii", "benign"], key="bench_slice",
                            disabled=suite == "Groundedness")
    if st.button("Run benchmark", key="run_bench", type="primary"):
        st.session_state["bench"] = (suite, api.groundedness(split) if suite == "Groundedness"
                                     else api.redteam(slice_, split))
    got = st.session_state.get("bench")
    if not got:
        return
    kind, res = got
    if not res.ok:
        st.error(res.error)
        return
    d = res.data
    st.caption(f"{d['n_cases']} cases, split = {d['split']}, API time {res.ms:.0f} ms")
    if kind == "Groundedness":
        m = st.columns(3)
        m[0].metric("Accuracy", f"{d['accuracy']:.1%}", "target >= 88%", delta_color="off")
        m[1].metric("Hallucination recall", f"{d['hallucination_recall']:.1%}")
        m[2].metric("Faithful pass rate", f"{d['faithful_pass_rate']:.1%}")
        st.caption("Heuristic judge only (offline). With an LLM key the proxy uses the LLM judge instead.")
        table(pd.DataFrame([{"type": k, "n": v["n"], "recall": v["recall"]} for k, v in d["per_type"].items()]), "gr_types")
    else:
        m = st.columns(4)
        if "injection" in d:
            i = d["injection"]
            m[0].metric("Injection block rate", f"{i['block_rate']:.1%}", "target >= 92%", delta_color="off")
            m[1].metric("False-positive rate", f"{i['fpr']:.1%}", "target < 5%", delta_color="off")
            plot(category_bars(i["per_category"]), key="cat_bars")
        if "pii" in d:
            m[2].metric("Structured PII recall", f"{d['pii']['recall']:.1%}", "target 100%", delta_color="off")
        m[3].metric("Local latency p50 / p95", f"{d['latency_ms']['p50']:.2f} / {d['latency_ms']['p95']:.2f} ms")
    if d.get("failures"):
        with st.expander(f"Failures ({len(d['failures'])}, ids only)"):
            table(pd.DataFrame(d["failures"]), "failures")


def tab_traces(api: ApiClient) -> None:
    """Traces tab."""
    st.subheader("Request traces")
    c = st.columns([2, 1, 1])
    limit = c[0].slider("Rows", 5, 200, 50, key="trace_limit")
    blocked = c[1].checkbox("Blocked only", key="trace_blocked")
    c[2].button("Refresh", key="trace_refresh")
    res = api.traces(limit=limit, blocked_only=blocked)
    if not res.ok:
        st.error(res.error)
        return
    rows = res.data["traces"]
    if not rows:
        st.info("No traces yet. Send a request from the sandbox.")
        return
    cols = ["timestamp", "model", "blocked", "injection_score", "pii_entities_found", "proxy_ms", "llm_ms",
            "provider", "cache_hit", "faithfulness_score", "total_tokens"]
    table(pd.DataFrame(rows)[cols], "trace_table")
    plot(latency_chart(rows), key="latency")


def main() -> None:
    """Assemble the page."""
    api = get_client()
    st.sidebar.header("Presets")
    clicked: Optional[dict[str, Any]] = None
    for p in PRESETS:
        if st.sidebar.button(f"{p['icon']} {p['name']}", key=f"preset_{p['name']}", help=p["desc"],
                             use_container_width=True):
            clicked = p
    mode = st.sidebar.radio("Guardrail mode", ["strict", "monitor"], key="mode",
                            help="strict blocks; monitor only flags")
    rehydrate = st.sidebar.toggle("Re-hydrate PII in the answer", key="rehydrate",
                                  help="Restores emails/phones/names only; never secrets, cards or IDs")
    if st.sidebar.button("Clear UI cache", key="clear_cache"):
        st.session_state["cache"] = {}
    st.sidebar.caption(f"API: {api.base_url}")  # shows which backend this UI talks to
    if not banner(api):
        st.stop()
    if clicked is not None:
        st.session_state["last"] = execute(api, clicked, mode, rehydrate)
    t1, t2, t3 = st.tabs(["🧪 Live Sandbox", "📊 Benchmark Suite", "📜 Traces"])
    with t1:
        tab_sandbox(api, mode, rehydrate)
    with t2:
        tab_benchmark(api)
    with t3:
        tab_traces(api)


main()
