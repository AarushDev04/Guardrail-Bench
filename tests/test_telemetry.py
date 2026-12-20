"""Tests for app/db/telemetry.py. Run: pytest tests/test_telemetry.py -v"""
from __future__ import annotations

from app.db.telemetry import TraceStore, percentile


def _row(i: int, blocked: bool = False, proxy: float = 10.0) -> dict:
    return {"trace_id": f"t{i}", "timestamp": f"2026-01-01T00:00:{i:02d}", "endpoint": "/x", "model": "m",
            "blocked": blocked, "proxy_ms": proxy, "total_tokens": 5, "cost_usd": 0.0, "cache_hit": i % 2 == 0}


def test_log_list_and_blocked_filter(tmp_path) -> None:
    s = TraceStore(str(tmp_path / "t.db"))
    for i in range(5):
        s.log(_row(i, blocked=i in (1, 3)))
    rows = s.list_traces(10)
    assert [r["trace_id"] for r in rows] == ["t4", "t3", "t2", "t1", "t0"]
    assert isinstance(rows[0]["blocked"], bool)
    assert [r["trace_id"] for r in s.list_traces(10, blocked_only=True)] == ["t3", "t1"]
    assert len(s.list_traces(2)) == 2


def test_aggregate_and_percentiles(tmp_path) -> None:
    s = TraceStore(str(tmp_path / "t.db"))
    for i in range(10):
        s.log(_row(i, blocked=i < 2, proxy=float(i + 1)))
    agg = s.aggregate()
    assert agg["count"] == 10 and agg["blocked"] == 2 and agg["block_rate"] == 0.2
    assert agg["proxy_ms_p50"] == 5.0 and agg["proxy_ms_p95"] == 10.0
    assert agg["cache_hit_rate"] == 0.5
    assert percentile([], 95) == 0.0


def test_empty_aggregate_is_safe(tmp_path) -> None:
    assert TraceStore(str(tmp_path / "t.db")).aggregate()["count"] == 0


def test_faithfulness_update_and_wal(tmp_path) -> None:
    s = TraceStore(str(tmp_path / "t.db"))
    s.log(_row(1))
    s.update_faithfulness("t1", 0.9, 120.0)
    r = s.list_traces(1)[0]
    assert r["faithfulness_score"] == 0.9 and r["eval_ms"] == 120.0
    assert s._conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert s.writable()


def test_cache_ttl(tmp_path) -> None:
    s = TraceStore(str(tmp_path / "t.db"))
    s.cache_put("k", {"a": 1}, now=1000.0)
    assert s.cache_get("k", ttl_s=60, now=1030.0) == {"a": 1}
    assert s.cache_get("k", ttl_s=60, now=1100.0) is None
    assert s.cache_get("missing", ttl_s=60) is None
