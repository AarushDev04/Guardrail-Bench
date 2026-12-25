"""Static checks for the single-container deployment files (no Docker daemon needed)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "Dockerfile"
DOCKERIGNORE = ROOT / ".dockerignore"
START_SH = ROOT / "start.sh"

ALLOWED_COPY_SOURCES = {"app/", "ui/", "data/", "start.sh", "requirements.txt"}
REQUIRED_DOCKERIGNORE = {
    ".git", "tests", "docs", ".agent", ".opencode", "scripts",
    "__pycache__", "*.db", ".env", ".venv", "*.zip",
}


def read(path: Path) -> str:
    """Return the file text decoded as UTF-8."""
    return path.read_text(encoding="utf-8")


def dockerfile_instructions(text: str) -> list[tuple[str, str]]:
    """Parse Dockerfile text into ``(INSTRUCTION, argument)`` pairs, joining continuations."""
    logical: list[str] = []
    buf = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            buf += line[:-1].rstrip() + " "
            continue
        logical.append((buf + line).strip())
        buf = ""
    if buf.strip():
        logical.append(buf.strip())
    out: list[tuple[str, str]] = []
    for item in logical:
        head, _, rest = item.partition(" ")
        out.append((head.upper(), rest.strip()))
    return out


def copy_sources(text: str) -> list[str]:
    """Return the source paths of every COPY instruction, ignoring ``--flag`` options."""
    sources: list[str] = []
    for instruction, arg in dockerfile_instructions(text):
        if instruction != "COPY":
            continue
        parts = [part for part in arg.split() if not part.startswith("--")]
        sources.extend(parts[:-1])  # the final token is the destination
    return sources


def test_dockerfile_uses_pinned_minor_base_and_no_latest() -> None:
    """The base image is python:3.11-slim and no line mentions an unpinned tag."""
    text = read(DOCKERFILE)
    assert "latest" not in text.lower()
    assert re.search(r"^FROM\s+python:3\.11-slim\s*$", text, re.M)


def test_dockerfile_runs_as_non_root_user() -> None:
    """A user is created and the final USER instruction is not root."""
    instructions = dockerfile_instructions(read(DOCKERFILE))
    users = [arg.split()[0] for instruction, arg in instructions if instruction == "USER"]
    assert users, "Dockerfile must switch to a USER"
    assert users[-1] not in {"root", "0", "0:0"}
    assert "useradd" in read(DOCKERFILE)


def test_dockerfile_installs_requirements_and_pinned_spacy_wheel() -> None:
    """Dependencies install without cache and the spaCy model comes from its pinned wheel URL."""
    text = read(DOCKERFILE)
    assert "pip install --no-cache-dir -r requirements.txt" in text
    assert ("https://github.com/explosion/spacy-models/releases/download/"
            "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl") in text


def test_dockerfile_copies_only_allowed_paths_and_no_env() -> None:
    """COPY sources are limited to the runtime paths and never include .env."""
    text = read(DOCKERFILE)
    sources = copy_sources(text)
    assert sources, "expected COPY instructions"
    assert set(sources) <= ALLOWED_COPY_SOURCES
    assert ALLOWED_COPY_SOURCES <= set(sources)
    assert not any(".env" in source for source in sources)


def test_copy_sources_rejects_whole_context_and_env() -> None:
    """Edge case: copying the whole build context or .env produces disallowed sources."""
    bad = "FROM python:3.11-slim\nCOPY . /app\nCOPY .env /app/.env\n"
    sources = set(copy_sources(bad))
    assert sources == {".", ".env"}
    assert not sources <= ALLOWED_COPY_SOURCES


def test_dockerfile_exposes_port_and_has_healthcheck() -> None:
    """Port 7860 is exposed and a single HEALTHCHECK probes the Streamlit health endpoint."""
    instructions = dockerfile_instructions(read(DOCKERFILE))
    assert [arg for instruction, arg in instructions if instruction == "EXPOSE"] == ["7860"]
    checks = [arg for instruction, arg in instructions if instruction == "HEALTHCHECK"]
    assert len(checks) == 1
    assert "/_stcore/health" in checks[0]


def test_dockerfile_sets_unbuffered_python_and_cmd() -> None:
    """PYTHONUNBUFFERED=1 is set and the container starts via bash start.sh."""
    instructions = dockerfile_instructions(read(DOCKERFILE))
    envs = " ".join(arg for instruction, arg in instructions if instruction == "ENV")
    assert "PYTHONUNBUFFERED=1" in envs
    assert [arg for instruction, arg in instructions if instruction == "CMD"] == ['["bash", "start.sh"]']


def db_path_value(text: str) -> str | None:
    """Return the ``DB_PATH`` value declared by ENV instructions, or ``None`` if absent."""
    envs = " ".join(arg for instruction, arg in dockerfile_instructions(text) if instruction == "ENV")
    match = re.search(r"\bDB_PATH=(\S+)", envs)
    return match.group(1) if match else None


def test_dockerfile_db_path_is_writable_by_non_root_user() -> None:
    """DB_PATH points into the appuser-owned data/ copy, not root-owned /app."""
    text = read(DOCKERFILE)
    db_path = db_path_value(text)
    assert db_path == "/app/data/traces.db"
    copies = [arg for instruction, arg in dockerfile_instructions(text) if instruction == "COPY"]
    assert any("--chown=appuser:appuser" in arg and arg.split()[-2] == "data/" for arg in copies)


def test_db_path_detection_handles_continuations_and_absence() -> None:
    """Edge case: multi-line ENV is joined; a Dockerfile without DB_PATH yields None."""
    assert db_path_value("FROM python:3.11-slim\nENV A=1 \\\n    DB_PATH=/app/data/x.db\n") == "/app/data/x.db"
    assert db_path_value("FROM python:3.11-slim\nENV A=1\n") is None


def test_dockerignore_excludes_required_paths() -> None:
    """The ignore file lists every required exclusion and never re-includes .env or .git."""
    lines = {line.strip() for line in read(DOCKERIGNORE).splitlines()
             if line.strip() and not line.strip().startswith("#")}
    assert REQUIRED_DOCKERIGNORE <= lines
    assert not any(line.startswith("!") for line in lines)


def test_start_sh_is_valid_bash_syntax() -> None:
    """``bash -n`` accepts start.sh with a zero exit status."""
    result = subprocess.run(["bash", "-n", START_SH.name], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_start_sh_supervises_backend_and_ui() -> None:
    """start.sh waits for /health, traps TERM, then execs Streamlit on ${PORT:-7860}."""
    text = read(START_SH)
    assert "set -euo pipefail" in text
    assert "uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 &" in text
    assert re.search(r"trap\s+\w+\s+.*\bTERM\b", text)
    assert 'urlopen("http://127.0.0.1:8000/health"' in text
    assert "SECONDS + 30" in text
    assert "export GUARDRAIL_API=http://127.0.0.1:8000" in text
    assert 'exec streamlit run ui/dashboard.py --server.port "${PORT:-7860}"' in text
    assert "--server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false" in text
    assert "--reload" not in text
