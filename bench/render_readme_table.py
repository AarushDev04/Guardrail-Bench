"""Render the README results table from benchmark JSON files.

Reads ``benchmark_results_test.json`` and, when present,
``benchmark_results_perf.json`` and prints a markdown table. With ``--write``
it replaces the text between ``<!-- RESULTS:BEGIN -->`` and
``<!-- RESULTS:END -->`` in README.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bench import to_markdown  # noqa: E402

RESULTS_BEGIN = "<!-- RESULTS:BEGIN -->"
RESULTS_END = "<!-- RESULTS:END -->"
TEST_RESULTS = REPO_ROOT / "benchmark_results_test.json"
PERF_RESULTS = REPO_ROOT / "benchmark_results_perf.json"
README_PATH = REPO_ROOT / "README.md"


def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON object from ``path``."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return data


def _perf_rows(perf: dict[str, Any]) -> list[str]:
    """Return markdown table rows for the optional resource measurements."""
    target = perf.get("targets") or {}
    rows = [
        f"| Proxy overhead latency, offline (n={perf.get('n', 0)} requests) "
        f"| p50 {perf.get('p50_ms')} / p95 {perf.get('p95_ms')} / max {perf.get('max_ms')} ms "
        f"| p50 <= {target.get('p50')} / p95 <= {target.get('p95')} ms |"
    ]
    before, after = perf.get("rss_mb_before"), perf.get("rss_mb_after")
    if before is not None or after is not None:
        rows.append(f"| Proxy RSS before / after (MiB) | {before} / {after} | n/a |")
    if perf.get("dashboard_rss_mb") is not None:
        rows.append(f"| Dashboard RSS (MiB) | {perf['dashboard_rss_mb']} | n/a |")
    return rows


def render_table(test_results: dict[str, Any], perf_results: Optional[dict[str, Any]] = None) -> str:
    """Render the markdown results table from parsed benchmark JSON payloads."""
    lines = to_markdown(test_results.get("redteam"), test_results.get("groundedness")).splitlines()
    if perf_results is not None:
        lines.extend(_perf_rows(perf_results))
    return "\n".join(lines)


def render_from_files(test_path: Path = TEST_RESULTS,
                      perf_path: Path = PERF_RESULTS) -> str:
    """Render the table from JSON files; ``perf_path`` is optional."""
    test_results = load_json(test_path)
    perf_results = load_json(perf_path) if Path(perf_path).exists() else None
    return render_table(test_results, perf_results)


def replace_block(readme_text: str, table: str) -> str:
    """Return ``readme_text`` with the text between the RESULTS markers replaced by ``table``."""
    if readme_text.count(RESULTS_BEGIN) != 1 or readme_text.count(RESULTS_END) != 1:
        raise ValueError("README.md must contain each RESULTS marker exactly once")
    start = readme_text.index(RESULTS_BEGIN)
    end = readme_text.index(RESULTS_END)
    if end < start:
        raise ValueError("RESULTS:END appears before RESULTS:BEGIN")
    return f"{readme_text[:start + len(RESULTS_BEGIN)]}\n{table}\n{readme_text[end:]}"


def update_readme(table: str, readme_path: Optional[Path] = None) -> None:
    """Replace the RESULTS block in ``readme_path`` (defaults to README.md)."""
    path = Path(README_PATH if readme_path is None else readme_path)
    text = path.read_text(encoding="utf-8")
    path.write_text(replace_block(text, table), encoding="utf-8")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Print the rendered table and optionally write it into README.md."""
    parser = argparse.ArgumentParser(description="Render README results table from benchmark JSON")
    parser.add_argument("--write", action="store_true",
                        help="replace the RESULTS block in README.md")
    args = parser.parse_args(argv)
    table = render_from_files(TEST_RESULTS, PERF_RESULTS)
    if args.write:
        update_readme(table, README_PATH)
    print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
