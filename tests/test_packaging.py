"""Tests for the runtime/dev requirements split and their pinning rules."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_FILE = ROOT / "requirements.txt"
DEV_FILE = ROOT / "requirements-dev.txt"

RUNTIME_REQUIRED = {
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic-settings",
    "httpx",
    "presidio-analyzer",
    "spacy",
    "opentelemetry-sdk",
    "streamlit",
    "plotly",
    "pandas",
}

PIN_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?P<extras>\[[A-Za-z0-9._,-]+\])?"
    r">=(?P<low>\d+(?:\.\d+)*)"
    r",<(?P<high>\d+(?:\.\d+)*)$"
)
INCLUDE_RE = re.compile(r"^-r\s+(?P<target>\S+)$")


def parse_requirements_text(text: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Parse requirements text into bounded (name, low, high) tuples and include targets.

    Blank lines and full-line ``#`` comments are ignored. Raises ``ValueError`` for any
    other line that is not a ``name[extras]>=X,<Y`` pin or a ``-r <file>`` include.
    """
    reqs: list[tuple[str, str, str]] = []
    includes: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        include = INCLUDE_RE.match(line)
        if include:
            includes.append(include.group("target"))
            continue
        match = PIN_RE.match(line)
        if not match:
            raise ValueError(f"unpinned or malformed requirement line: {line!r}")
        reqs.append((match.group("name").lower(), match.group("low"), match.group("high")))
    return reqs, includes


def test_runtime_requirements_are_pinned_unique_and_complete() -> None:
    """Runtime file has only bounded pins, no duplicates, no pytest, and every required name."""
    text = RUNTIME_FILE.read_text(encoding="utf-8")
    reqs, includes = parse_requirements_text(text)
    names = [name for name, _, _ in reqs]
    assert includes == []
    assert len(names) == len(set(names)), f"duplicate runtime requirements: {names}"
    assert RUNTIME_REQUIRED <= set(names)
    assert "pytest" not in names and "pytest-cov" not in names
    assert "python -m spacy download en_core_web_sm" in text
    assert any(line.startswith("uvicorn[standard]>=") for line in text.splitlines())


def test_every_pin_uses_next_major_upper_bound() -> None:
    """Each lower bound uses major X and its upper bound is the next major X+1."""
    reqs, _ = parse_requirements_text(RUNTIME_FILE.read_text(encoding="utf-8"))
    dev_reqs, _ = parse_requirements_text(DEV_FILE.read_text(encoding="utf-8"))
    for name, low, high in reqs + dev_reqs:
        low_major = int(low.split(".")[0])
        high_major = int(high.split(".")[0])
        assert high_major == low_major + 1, f"{name}: {low} -> {high} is not next-major"


def test_dev_requirements_include_runtime_and_test_tools() -> None:
    """Dev file starts with -r requirements.txt, has unique pins, and adds pytest tools."""
    text = DEV_FILE.read_text(encoding="utf-8")
    assert text.splitlines()[0].strip() == "-r requirements.txt"
    reqs, includes = parse_requirements_text(text)
    assert includes == ["requirements.txt"]
    names = [name for name, _, _ in reqs]
    assert len(names) == len(set(names)), f"duplicate dev requirements: {names}"
    assert {"pytest", "pytest-cov"} <= set(names)

    runtime_names = {name for name, _, _ in parse_requirements_text(RUNTIME_FILE.read_text(encoding="utf-8"))[0]}
    repeated = runtime_names & set(names)
    assert not repeated, f"dev repeats runtime pins instead of relying on -r: {sorted(repeated)}"


@pytest.mark.parametrize(
    "line",
    [
        "pytest",                 # no pins at all
        "pytest>=8",              # lower bound only
        "pytest<9",               # upper bound only
        "pytest==8.3.0",          # exact pin, not a range
        "pytest>=8,<9 # comment",  # trailing comment is not a valid pin
        "pytest >=8,<9",          # internal whitespace
    ],
)
def test_parse_requirements_text_rejects_unpinned_lines(line: str) -> None:
    """Malformed or unbounded lines raise instead of being silently accepted."""
    with pytest.raises(ValueError):
        parse_requirements_text(f"# header\n{line}\n")


def test_parse_requirements_text_accepts_comments_include_and_extras() -> None:
    """Valid bounded pins with extras plus -r include parse, ignoring comments and blanks."""
    text = "# note\n\nuvicorn[standard]>=0.30,<1\n-r other.txt\npydantic>=2.7,<3\n"
    reqs, includes = parse_requirements_text(text)
    assert reqs == [("uvicorn", "0.30", "1"), ("pydantic", "2.7", "3")]
    assert includes == ["other.txt"]
