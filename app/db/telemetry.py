"""Thread-safe SQLite (WAL) trace store, response cache and metrics aggregator.

Raw prompts/completions are never stored: only metadata, scores and timings.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from typing import Any, Optional

COLUMNS: list[tuple[str, str]] = [
    ("trace_id", "TEXT PRIMARY KEY"), ("timestamp", "TEXT"), ("endpoint", "TEXT"), ("model", "TEXT"),
    ("pii_entities_found", "INT"), ("injection_score", "REAL"), ("blocked", "BOOL"),
    ("proxy_ms", "REAL"), ("llm_ms", "REAL"), ("total_tokens", "INT"), ("cost_usd", "REAL"),
    ("faithfulness_score", "REAL"), ("status_code", "INT"),
    # extras for the waterfall view
    ("pii_ms", "REAL"), ("guard_ms", "REAL"), ("guard_remote_ms", "REAL"), ("output_ms", "REAL"),
    ("total_ms", "REAL"), ("eval_ms", "REAL"), ("cache_hit", "BOOL"), ("would_block", "BOOL"),
    ("provider", "TEXT"), ("block_reason", "TEXT"), ("mode", "TEXT"),
]
_BOOLS = {"blocked", "cache_hit", "would_block"}
_SCHEMA = "CREATE TABLE IF NOT EXISTS traces (" + ", ".join(f"{n} {t}" for n, t in COLUMNS) + ")"


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile (0 for empty input)."""
    if not values:
        return 0.0
    s = sorted(values)
    return s[max(0, min(len(s) - 1, math.ceil(pct / 100.0 * len(s)) - 1))]


class TraceStore:
    """SQLite-backed trace log + normalized-prompt response cache."""

    def __init__(self, path: str, max_traces: int = 50_000, max_cache: int = 5_000) -> None:
        self.max_traces, self.max_cache = max_traces, max_cache
        self._n_logs = self._n_puts = 0
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(_SCHEMA)
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_traces_ts ON traces(timestamp)")
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, payload TEXT, created REAL)")

    def close(self) -> None:
        """Close the connection."""
        with self._lock:
            self._conn.close()

    def writable(self) -> bool:
        """True if a write transaction can be opened."""
        try:
            with self._lock:
                self._conn.execute("BEGIN IMMEDIATE")
                self._conn.execute("ROLLBACK")
            return True
        except sqlite3.Error:
            return False

    # ---- traces ---------------------------------------------------------
    def log(self, row: dict[str, Any]) -> None:
        """Insert (or replace) one trace row. Unknown keys are ignored."""
        vals = {n: row.get(n) for n, _ in COLUMNS}
        for b in _BOOLS:
            if vals[b] is not None:
                vals[b] = int(bool(vals[b]))
        cols = ", ".join(vals)
        marks = ", ".join(f":{k}" for k in vals)
        with self._lock:
            self._conn.execute(f"INSERT OR REPLACE INTO traces ({cols}) VALUES ({marks})", vals)
            self._n_logs += 1
        if self._n_logs % 200 == 0:
            self.trim()

    def trim(self, now: Optional[float] = None) -> None:
        """Enforce retention: newest ``max_traces`` traces, newest ``max_cache`` fresh (<7d) cache rows."""
        cutoff = (now if now is not None else time.time()) - 7 * 86400
        with self._lock:
            self._conn.execute("DELETE FROM traces WHERE rowid <= (SELECT MAX(rowid) FROM traces) - ?",
                               (self.max_traces,))
            self._conn.execute("DELETE FROM cache WHERE created < ?", (cutoff,))
            self._conn.execute("DELETE FROM cache WHERE key IN (SELECT key FROM cache ORDER BY created DESC "
                               "LIMIT -1 OFFSET ?)", (self.max_cache,))

    def update_faithfulness(self, trace_id: str, score: float, eval_ms: float) -> None:
        """Attach a background faithfulness score to an existing trace."""
        with self._lock:
            self._conn.execute("UPDATE traces SET faithfulness_score=?, eval_ms=? WHERE trace_id=?",
                               (score, eval_ms, trace_id))

    @staticmethod
    def _to_dict(r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        for b in _BOOLS:
            if d.get(b) is not None:
                d[b] = bool(d[b])
        return d

    def list_traces(self, limit: int = 50, blocked_only: bool = False, offset: int = 0) -> list[dict[str, Any]]:
        """Newest-first traces."""
        sql = "SELECT * FROM traces" + (" WHERE blocked=1" if blocked_only else "")
        sql += " ORDER BY timestamp DESC, rowid DESC LIMIT ? OFFSET ?"
        with self._lock:
            rows = self._conn.execute(sql, (limit, offset)).fetchall()
        return [self._to_dict(r) for r in rows]

    def aggregate(self, window: int = 1000) -> dict[str, Any]:
        """Aggregate metrics over the most recent ``window`` traces."""
        rows = self.list_traces(window)
        n = len(rows)
        proxy = [r["proxy_ms"] for r in rows if r["proxy_ms"] is not None]
        return {
            "count": n,
            "blocked": sum(1 for r in rows if r["blocked"]),
            "block_rate": round(sum(1 for r in rows if r["blocked"]) / n, 4) if n else 0.0,
            "cache_hit_rate": round(sum(1 for r in rows if r["cache_hit"]) / n, 4) if n else 0.0,
            "proxy_ms_p50": round(percentile(proxy, 50), 3),
            "proxy_ms_p95": round(percentile(proxy, 95), 3),
            "total_tokens": sum(r["total_tokens"] or 0 for r in rows),
            "total_cost_usd": round(sum(r["cost_usd"] or 0.0 for r in rows), 6),
        }

    # ---- response cache -------------------------------------------------
    def cache_get(self, key: str, ttl_s: float, now: Optional[float] = None) -> Optional[dict[str, Any]]:
        """Return a cached payload if fresher than ``ttl_s``."""
        with self._lock:
            r = self._conn.execute("SELECT payload, created FROM cache WHERE key=?", (key,)).fetchone()
        if r is None or (now if now is not None else time.time()) - r["created"] > ttl_s:
            return None
        return json.loads(r["payload"])

    def cache_put(self, key: str, payload: dict[str, Any], now: Optional[float] = None) -> None:
        """Store a payload under ``key``."""
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO cache (key, payload, created) VALUES (?,?,?)",
                               (key, json.dumps(payload), now if now is not None else time.time()))
            self._n_puts += 1
        if self._n_puts % 100 == 0:
            self.trim(now)
