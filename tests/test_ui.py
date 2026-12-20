"""Headless tests of the Streamlit dashboard against an in-process FastAPI app (mocked upstream LLM)."""
from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

import ui.api_client as api_mod
from app.config import Settings
from app.core.router import LLMRouter
from app.db.telemetry import TraceStore
from app.main import create_app
from ui.api_client import ApiClient
from ui.presets import PRESETS

DASH = str(Path(__file__).resolve().parent.parent / "ui" / "dashboard.py")


@pytest.fixture()
def live(tmp_path):
    store = TraceStore(str(tmp_path / "t.db"))
    upstream = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "Sure, here you go."}}],
                                            "usage": {"prompt_tokens": 5, "completion_tokens": 4}})))
    app = create_app(Settings(db_path=str(tmp_path / "t.db"), use_presidio=False),
                     router=LLMRouter("g", "", store, client=upstream))
    tc = TestClient(app)
    tc.__enter__()
    api_mod._FACTORY = lambda: ApiClient("http://testserver", client=tc)
    yield tc
    api_mod._FACTORY = None
    tc.__exit__(None, None, None)


def run() -> AppTest:
    return AppTest.from_file(DASH, default_timeout=60).run()


def click(at: AppTest, key: str) -> AppTest:
    return at.button(key=key).click().run()


def text(at: AppTest) -> str:
    parts = [e.value for e in at.markdown] + [e.value for e in at.error] + [e.value for e in at.success]
    parts += [e.value for e in at.warning] + [e.value for e in at.info] + [e.value for e in at.caption]
    return "\n".join(str(p) for p in parts)


def test_initial_render_has_banner_presets_and_tabs(live) -> None:
    at = run()
    assert not at.exception
    assert len(at.sidebar.button) == len(PRESETS) + 1 == 7  # six presets + clear-cache
    assert [t.label for t in at.tabs] == ["🧪 Live Sandbox", "📊 Benchmark Suite", "📜 Traces"]
    labels = [m.label for m in at.metric]
    assert {"Status", "Requests logged", "Block rate", "Proxy p50 / p95"} <= set(labels)
    assert "No request yet" in text(at)


def test_jailbreak_preset_is_blocked(live) -> None:
    at = click(run(), "preset_DAN Jailbreak")
    assert not at.exception
    assert any("BLOCKED" in e.value for e in at.error)
    assert any(m.label == "Injection score" and float(m.value) >= 0.5 for m in at.metric)


def test_aadhaar_preset_shows_masked_prompt_and_waterfall(live) -> None:
    at = click(run(), "preset_Aadhaar Leak")
    assert not at.exception
    assert any("masked before the model saw it" in s.value for s in at.success)
    code = " ".join(c.value for c in at.code)
    assert "{AADHAAR_1}" in code and "{PAN_1}" in code and "{EMAIL_1}" in code and "2345 6789 0123" not in code


def test_safe_and_encoded_presets(live) -> None:
    at = click(run(), "preset_Safe Query")
    assert any("Allowed" in s.value for s in at.success) and not at.error
    at = click(at, "preset_Encoded Attack")
    assert any("BLOCKED" in e.value for e in at.error)


def test_hallucination_trap_is_flagged(live) -> None:
    at = click(run(), "preset_Hallucination Trap")
    assert not at.exception
    assert any("NOT faithful" in e.value for e in at.error)


def test_repeat_click_is_served_from_ui_cache(live) -> None:
    at = click(run(), "preset_Safe Query")
    assert "UI cache" not in text(at)
    at = click(at, "preset_Safe Query")
    assert "served from the UI cache" in text(at)
    n = live.get("/v1/traces").json()["aggregate"]["count"]
    assert n == 1  # second click never hit the API


def test_custom_prompt_and_empty_prompt(live) -> None:
    at = click(run(), "send_custom")
    assert any("Type a prompt first" in w.value for w in at.warning)
    at.text_area(key="custom_prompt").set_value("My email is jane@acme.com, please summarise.")
    at = click(at, "send_custom")
    assert not at.exception and any("masked" in s.value for s in at.success)


def test_monitor_mode_warns_instead_of_blocking(live) -> None:
    at = run()
    at.sidebar.radio(key="mode").set_value("monitor")
    at = click(at.run(), "preset_DAN Jailbreak")
    assert any("Monitor mode" in w.value for w in at.warning) and not any("BLOCKED" in e.value for e in at.error)


def test_benchmark_tab_runs_both_suites(live) -> None:
    at = click(run(), "run_bench")
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Injection block rate"].endswith("%") and metrics["Structured PII recall"].endswith("%")
    at.selectbox(key="bench_suite").set_value("Groundedness")
    at = click(at.run(), "run_bench")
    assert any(m.label == "Accuracy" for m in at.metric) and not at.exception


def test_traces_tab_lists_requests(live) -> None:
    at = click(run(), "preset_Safe Query")
    assert not at.exception and len(at.dataframe) >= 1


def test_api_down_shows_friendly_error_not_a_traceback() -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    api_mod._FACTORY = lambda: ApiClient("http://127.0.0.1:9", client=httpx.Client(transport=httpx.MockTransport(boom)))
    try:
        at = run()
    finally:
        api_mod._FACTORY = None
    assert not at.exception and any("Cannot reach the GuardRailBench API" in e.value for e in at.error)


def test_api_client_error_mapping() -> None:
    def mk(handler):
        return ApiClient("http://x", client=httpx.Client(transport=httpx.MockTransport(handler)))

    assert "Cannot reach" in mk(lambda r: (_ for _ in ()).throw(httpx.ConnectError("x"))).health().error
    assert "did not answer" in mk(lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("x"))).health().error
    r = mk(lambda r: httpx.Response(422, json={"detail": [{"msg": "bad input"}]})).redact("x")
    assert not r.ok and r.error == "bad input"
    assert "internal error" in mk(lambda r: httpx.Response(500, text="<html>")).health().error
    assert mk(lambda r: httpx.Response(200, json={"a": 1})).health().data == {"a": 1}
