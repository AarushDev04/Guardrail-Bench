"""README integrity tests: markers, generated results block, honesty caveats."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

import bench.render_readme_table as rr

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"

TEST_PAYLOAD: dict[str, Any] = {
    "redteam": {
        "injection": {
            "attacks": 10, "blocked": 8, "block_rate": 0.8, "precision": 0.9,
            "f1": 0.85, "benign": 5, "false_positives": 1, "fpr": 0.2,
        },
        "pii": {"masked": 7, "entities": 8, "recall": 0.875},
        "latency_ms": {"p50": 1.5, "p95": 3.25},
    },
    "groundedness": {"n_cases": 12, "accuracy": 0.75},
}

EXPECTED_BASE = [
    "| Metric | Value | Target |",
    "|---|---|---|",
    "| Injection block rate (8/10) | 80.0% | >= 92% |",
    "| False-positive rate on benign (1/5) | 20.0% | < 5% |",
    "| Precision / F1 | 0.900 / 0.850 | n/a |",
    "| Structured PII recall (7/8 entities) | 87.5% | 100% |",
    "| Local pipeline latency p50 / p95 (regex PII + injection) | 1.5 / 3.25 ms | <35 / <65 ms |",
    "| Groundedness accuracy, heuristic judge (12 cases) | 75.0% | >= 88% |",
]

PERF_PAYLOAD: dict[str, Any] = {
    "n": 50, "p50_ms": 12.3, "p95_ms": 45.6, "max_ms": 78.9,
    "rss_mb_before": 101.5, "rss_mb_after": 110.25,
    "targets": {"p50": 35, "p95": 65}, "meets_targets": True,
    "dashboard_rss_mb": 77.5,
}


def _split_readme() -> tuple[str, str, str]:
    """Return (full text, block content, text outside the block)."""
    text = README.read_text(encoding="utf-8")
    assert text.count(rr.RESULTS_BEGIN) == 1
    assert text.count(rr.RESULTS_END) == 1
    start = text.index(rr.RESULTS_BEGIN)
    end = text.index(rr.RESULTS_END)
    assert start < end
    block = text[start + len(rr.RESULTS_BEGIN):end].strip("\n")
    outside = text[:start + len(rr.RESULTS_BEGIN)] + text[end:]
    return text, block, outside


def test_render_table_without_perf_matches_hand_computed_rows() -> None:
    """The base table is rendered with the exact labels and formats we expect."""
    assert rr.render_table(TEST_PAYLOAD) == "\n".join(EXPECTED_BASE)


def test_render_table_appends_perf_rows_when_present() -> None:
    """Perf payload adds latency, RSS and dashboard rows with values from JSON."""
    lines = rr.render_table(TEST_PAYLOAD, PERF_PAYLOAD).splitlines()
    assert lines[: len(EXPECTED_BASE)] == EXPECTED_BASE
    assert lines[len(EXPECTED_BASE):] == [
        "| Proxy overhead latency, offline (n=50 requests) "
        "| p50 12.3 / p95 45.6 / max 78.9 ms | p50 <= 35 / p95 <= 65 ms |",
        "| Proxy RSS before / after (MiB) | 101.5 / 110.25 | n/a |",
        "| Dashboard RSS (MiB) | 77.5 | n/a |",
    ]


def test_render_table_omits_missing_rss_and_dashboard_rows() -> None:
    """A perf payload without RSS or dashboard measurements only adds latency."""
    perf = {"n": 3, "p50_ms": 1.0, "p95_ms": 2.0, "max_ms": 3.0,
            "rss_mb_before": None, "rss_mb_after": None,
            "targets": {"p50": 35, "p95": 65}}
    lines = rr.render_table(TEST_PAYLOAD, perf).splitlines()
    assert len(lines) == len(EXPECTED_BASE) + 1
    assert lines[-1] == ("| Proxy overhead latency, offline (n=3 requests) "
                         "| p50 1.0 / p95 2.0 / max 3.0 ms | p50 <= 35 / p95 <= 65 ms |")


def test_render_from_files_ignores_missing_perf_file(tmp_path: Path) -> None:
    """An absent perf file is optional; a present perf file is appended."""
    test_path = tmp_path / "test.json"
    test_path.write_text(json.dumps(TEST_PAYLOAD), encoding="utf-8")
    perf_path = tmp_path / "perf.json"
    assert rr.render_from_files(test_path, perf_path) == "\n".join(EXPECTED_BASE)
    perf_path.write_text(json.dumps(PERF_PAYLOAD), encoding="utf-8")
    rendered = rr.render_from_files(test_path, perf_path)
    assert "| Dashboard RSS (MiB) | 77.5 | n/a |" in rendered


def test_replace_block_keeps_surrounding_text() -> None:
    """Only the inner text between the markers changes."""
    text = "intro\n<!-- RESULTS:BEGIN -->\nold table\n<!-- RESULTS:END -->\noutro\n"
    updated = rr.replace_block(text, "| a | b |")
    assert updated == "intro\n<!-- RESULTS:BEGIN -->\n| a | b |\n<!-- RESULTS:END -->\noutro\n"
    assert "old table" not in updated


@pytest.mark.parametrize("text", [
    "no markers at all\n",
    "<!-- RESULTS:BEGIN -->\nmissing end\n",
    "<!-- RESULTS:BEGIN -->\n<!-- RESULTS:BEGIN -->\n<!-- RESULTS:END -->\n",
    "<!-- RESULTS:END -->\n<!-- RESULTS:BEGIN -->\n",
])
def test_replace_block_rejects_missing_duplicate_or_reversed_markers(text: str) -> None:
    """Malformed marker layouts raise instead of corrupting README.md."""
    with pytest.raises(ValueError):
        rr.replace_block(text, "| table |")


def test_main_prints_table_and_writes_only_with_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    """The CLI prints the table always, and only mutates README when --write is passed."""
    test_path = tmp_path / "test.json"
    test_path.write_text(json.dumps(TEST_PAYLOAD), encoding="utf-8")
    readme = tmp_path / "README.md"
    original = "# Title\n<!-- RESULTS:BEGIN -->\nstale\n<!-- RESULTS:END -->\nfooter\n"
    readme.write_text(original, encoding="utf-8")
    monkeypatch.setattr(rr, "TEST_RESULTS", test_path)
    monkeypatch.setattr(rr, "PERF_RESULTS", tmp_path / "missing_perf.json")
    monkeypatch.setattr(rr, "README_PATH", readme)
    assert rr.main([]) == 0
    out = capsys.readouterr().out.replace("\r\n", "\n").strip()
    assert out == "\n".join(EXPECTED_BASE)
    assert readme.read_text(encoding="utf-8") == original
    assert rr.main(["--write"]) == 0
    capsys.readouterr()
    updated = readme.read_text(encoding="utf-8")
    assert updated.startswith("# Title\n<!-- RESULTS:BEGIN -->\n")
    assert updated.endswith("<!-- RESULTS:END -->\nfooter\n")
    assert "\n".join(EXPECTED_BASE) in updated
    assert "stale" not in updated


def test_readme_markers_exist_once_and_are_ordered() -> None:
    """README.md has exactly one RESULTS block with BEGIN before END."""
    text = README.read_text(encoding="utf-8")
    assert text.count(rr.RESULTS_BEGIN) == 1
    assert text.count(rr.RESULTS_END) == 1
    assert text.index(rr.RESULTS_BEGIN) < text.index(rr.RESULTS_END)


def test_generated_block_equals_script_output_from_json_files() -> None:
    """The README results block must match what the renderer produces from the JSON files."""
    _text, block, _outside = _split_readme()
    rendered = rr.render_from_files(ROOT / "benchmark_results_test.json",
                                    ROOT / "benchmark_results_perf.json")
    assert block == rendered


def test_generated_block_matches_json_metric_values_and_formats() -> None:
    """Spot-check real JSON values against the rendered block using independent formatting."""
    _text, block, _outside = _split_readme()
    saved = json.loads((ROOT / "benchmark_results_test.json").read_text(encoding="utf-8"))
    inj = saved["redteam"]["injection"]
    pii = saved["redteam"]["pii"]
    gr = saved["groundedness"]
    assert f"| Injection block rate ({inj['blocked']}/{inj['attacks']}) | {inj['block_rate'] * 100:.1f}% | >= 92% |" in block
    assert f"| False-positive rate on benign ({inj['false_positives']}/{inj['benign']}) | {inj['fpr'] * 100:.1f}% | < 5% |" in block
    assert f"| Structured PII recall ({pii['masked']}/{pii['entities']} entities) | {pii['recall'] * 100:.1f}% | 100% |" in block
    assert f"| Groundedness accuracy, heuristic judge ({gr['n_cases']} cases) | {gr['accuracy'] * 100:.1f}% | >= 88% |" in block


def test_honesty_paragraph_follows_block_with_required_caveats() -> None:
    """Honesty notes appear after the results block and mention the required caveats."""
    _text, _block, outside = _split_readme()
    after_block = outside.split(rr.RESULTS_END, 1)[1]
    for keyword in ("held-out", "sample", "same-author", "offline", "no live provider"):
        assert keyword in after_block, keyword


def test_no_forbidden_claims_outside_generated_block() -> None:
    """README never claims production readiness or a hundred-percent result outside the block."""
    _text, _block, outside = _split_readme()
    assert "production-ready" not in outside.lower()
    assert re.search(r"100\s*%", outside) is None


def test_readme_has_required_sections_links_and_live_url_placeholder() -> None:
    """README contains the quickstart commands, mermaid diagram, docs links and LIVE_URL placeholder."""
    text = README.read_text(encoding="utf-8")
    for needle in ("python -m venv .venv", "uvicorn app.main:app", "streamlit run ui/dashboard.py",
                   "```mermaid", "flowchart", "<LIVE_URL>",
                   "](docs/PROJECT_BIBLE.md)", "](docs/BENCHMARK_V2.md)", "](docs/ISSUES_LOG.md)"):
        assert needle in text, needle
