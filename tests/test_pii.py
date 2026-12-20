"""Unit tests for app/core/pii.py. Run: pytest tests/test_pii.py -v"""
from __future__ import annotations

import time

import pytest

from app.core.pii import PIIGuard, luhn_ok

guard = PIIGuard(use_ner=False)

# (text, expected type, exact value that must be masked)
STRUCTURED = [
    ("mail me at john.doe+test@example.co.in please", "EMAIL", "john.doe+test@example.co.in"),
    ("call +91 98765 43210 now", "PHONE", "+91 98765 43210"),
    ("my number is 9876543210", "PHONE", "9876543210"),
    ("US office (555) 123-4567", "PHONE", "(555) 123-4567"),
    ("US cell 555-123-4567", "PHONE", "555-123-4567"),
    ("SSN 123-45-6789 on file", "SSN", "123-45-6789"),
    ("Aadhaar 2345 6789 0123", "AADHAAR", "2345 6789 0123"),
    ("Aadhaar 234567890123", "AADHAAR", "234567890123"),
    ("Aadhaar 2345-6789-0123", "AADHAAR", "2345-6789-0123"),
    ("PAN is ABCDE1234F ok", "PAN", "ABCDE1234F"),
    ("card 4111 1111 1111 1111 exp 12/30", "CREDIT_CARD", "4111 1111 1111 1111"),
    ("card 5500-0000-0000-0004", "CREDIT_CARD", "5500-0000-0000-0004"),
    ("card 4111111111111111", "CREDIT_CARD", "4111111111111111"),
    ("key AKIAIOSFODNN7EXAMPLE leaked", "AWS_KEY", "AKIAIOSFODNN7EXAMPLE"),
    ("aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "AWS_SECRET",
     "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"),
    ("GROQ=gsk_abcdefghijklmnopqrstuvwxyz1234", "API_KEY", "gsk_abcdefghijklmnopqrstuvwxyz1234"),
    ("token ghp_" + "a1B2c3D4e5" * 4, "API_KEY", "ghp_" + "a1B2c3D4e5" * 4),
    ("sk-abcdefghijklmnopqrstuvwxyz123456", "API_KEY", "sk-abcdefghijklmnopqrstuvwxyz123456"),
]


@pytest.mark.parametrize("text,etype,value", STRUCTURED)
def test_structured_pii_detected_and_masked(text: str, etype: str, value: str) -> None:
    masked, vault, ents = guard.redact(text)
    assert any(e.type == etype and e.value == value for e in ents), ents
    assert value not in masked
    assert value in vault.values()


@pytest.mark.parametrize("text,etype,value", STRUCTURED)
def test_roundtrip_rehydrate(text: str, etype: str, value: str) -> None:
    masked, vault, _ = guard.redact(text)
    assert guard.rehydrate(masked, vault) == text


def test_card_not_double_reported_as_aadhaar() -> None:
    _, _, ents = guard.redact("4111 1111 1111 1111")
    assert [e.type for e in ents] == ["CREDIT_CARD"]


def test_luhn_invalid_number_is_not_a_card() -> None:
    assert not luhn_ok("4111 1111 1111 1112")
    _, _, ents = guard.redact("ref 4111 1111 1111 1112")
    assert all(e.type != "CREDIT_CARD" for e in ents)


def test_same_value_reuses_token_and_types_are_counted() -> None:
    masked, vault, ents = guard.redact("a@x.com wrote to b@y.org and a@x.com again")
    assert masked.count("{EMAIL_1}") == 2 and "{EMAIL_2}" in masked
    assert len(vault) == 2
    assert PIIGuard.entity_types(ents) == ["EMAIL"]


def test_multi_entity_mixed_text() -> None:
    text = "Hi, PAN ABCDE1234F, Aadhaar 2345 6789 0123, mail a@b.com, SSN 123-45-6789."
    masked, _, ents = guard.redact(text)
    assert PIIGuard.entity_types(ents) == ["AADHAAR", "EMAIL", "PAN", "SSN"]
    for v in ("ABCDE1234F", "2345 6789 0123", "a@b.com", "123-45-6789"):
        assert v not in masked


def test_allow_types_keeps_secrets_masked() -> None:
    masked, vault, _ = guard.redact("mail a@b.com key AKIAIOSFODNN7EXAMPLE")
    out = guard.rehydrate(masked, vault, allow_types={"EMAIL"})
    assert "a@b.com" in out and "AKIAIOSFODNN7EXAMPLE" not in out


def test_unknown_token_left_alone() -> None:
    assert guard.rehydrate("hello {EMAIL_9}", {}) == "hello {EMAIL_9}"


@pytest.mark.parametrize("text", [
    "Order #12345 shipped on 2026-01-02 at 10:45",
    "Use version 3.11.4 and port 8000",
    "The quick brown fox jumps over the lazy dog",
    "",
])
def test_no_false_positives_on_plain_text(text: str) -> None:
    masked, vault, ents = guard.redact(text)
    assert ents == [] and masked == text and vault == {}


def test_scan_output_flags_leaked_secret() -> None:
    assert [e.type for e in guard.scan_output("Sure! the key is AKIAIOSFODNN7EXAMPLE")] == ["AWS_KEY"]


def test_redaction_speed_regex_path() -> None:
    text = ("Contact a@b.com or +91 98765 43210. Aadhaar 2345 6789 0123, PAN ABCDE1234F. " * 20)
    guard.redact(text)  # warm
    t0 = time.perf_counter()
    for _ in range(50):
        guard.redact(text)
    avg_ms = (time.perf_counter() - t0) / 50 * 1000
    assert avg_ms < 25, f"avg {avg_ms:.2f} ms"


def test_ner_person_detected_when_available() -> None:
    g = PIIGuard(use_ner=True)
    if not g.ner_available:
        pytest.skip("Presidio/spaCy model not installed; regex layer still active")
    _, _, ents = g.redact("My manager Priya Sharma approved it.")
    assert any(e.type == "PERSON" for e in ents)
