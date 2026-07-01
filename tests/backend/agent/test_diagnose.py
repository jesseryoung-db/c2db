"""The diagnose agent builds a mode-specific prompt, parses the model's reply
into explanation + suggested SQL, and falls back to the right query per mode."""

from types import SimpleNamespace

from databricks.sdk.service.serving import ChatMessageRole

from c2db.backend.agent.diagnose import build_messages, diagnose, parse_reply
from c2db.backend.models import ConvertErrorDetail, ConvertErrorLocation, DiagnoseIn, RuleChange


def _user_text(body: DiagnoseIn) -> str:
    messages = build_messages(body)
    assert messages[0].role == ChatMessageRole.SYSTEM
    assert messages[1].role == ChatMessageRole.USER
    return messages[1].content or ""


# --- build_messages: conversion mode ---------------------------------------


def test_build_messages_conversion_includes_source_and_error_with_locations():
    body = DiagnoseIn(
        failure="conversion",
        source_dialect="oracle",
        source_sql="SELECT * FROM dual WHERE",
        conversion_error=ConvertErrorDetail(
            message="Expected something after WHERE",
            error_type="ParseError",
            stage="transpile",
            source_dialect="oracle",
            sql="SELECT * FROM dual WHERE",
            locations=[ConvertErrorLocation(line=1, col=24, highlight="WHERE")],
        ),
    )
    text = _user_text(body)
    assert "Failure stage: conversion" in text
    assert "SELECT * FROM dual WHERE" in text
    assert "ParseError" in text
    assert "Expected something after WHERE" in text
    assert "line=1, col=24" in text
    # validation-only sections are absent
    assert "Failed Databricks SQL" not in text
    assert "What the converter did" not in text


def test_build_messages_conversion_without_error_or_locations():
    body = DiagnoseIn(
        failure="conversion",
        source_dialect="tsql",
        source_sql="SELECT 1",
    )
    text = _user_text(body)
    assert "SELECT 1" in text
    assert "Converter error" not in text
    assert "  at " not in text


# --- build_messages: validation mode ---------------------------------------


def test_build_messages_validation_includes_converted_sql_and_changelog():
    body = DiagnoseIn(
        failure="validation",
        source_dialect="oracle",
        source_sql="SELECT * FROM sales.cust",
        converted_sql="SELECT * FROM sales.cust",
        validation_error="[TABLE_OR_VIEW_NOT_FOUND] sales.cust cannot be found",
        changes=[RuleChange(rule="remap_identifiers", description="Apply table map", messages=["renamed x"])],
        warnings=["heads up"],
    )
    text = _user_text(body)
    assert "Failure stage: validation" in text
    assert "Failed Databricks SQL" in text
    assert "TABLE_OR_VIEW_NOT_FOUND" in text
    assert "What the converter did" in text
    assert "renamed x" in text
    assert "Converter warnings" in text
    assert "heads up" in text


def test_build_messages_validation_omits_empty_changelog_sections():
    body = DiagnoseIn(
        failure="validation",
        source_dialect="oracle",
        source_sql="",
        converted_sql="SELECT 1",
        validation_error="boom",
    )
    text = _user_text(body)
    assert "What the converter did" not in text
    assert "Converter warnings" not in text
    assert "Original source query" not in text


# --- parse_reply -----------------------------------------------------------


def test_parse_reply_extracts_fenced_block():
    content = "Here is the problem.\n\n```sql\nSELECT 1\n```\n\nDone."
    out = parse_reply(content, fallback_sql="FALLBACK")
    assert out["suggested_sql"] == "SELECT 1"
    assert "Here is the problem." in out["explanation"]
    assert "Done." in out["explanation"]
    assert "```" not in out["explanation"]


def test_parse_reply_falls_back_without_fence():
    out = parse_reply("No code here, sorry.", fallback_sql="FALLBACK")
    assert out["suggested_sql"] == "FALLBACK"
    assert out["explanation"] == "No code here, sorry."


def test_parse_reply_tolerates_uppercase_and_whitespace():
    out = parse_reply("text\n```SQL\n  SELECT 2  \n```", fallback_sql="FB")
    assert out["suggested_sql"] == "SELECT 2"


# --- diagnose (FMAPI call mocked) ------------------------------------------


def _fake_ws(reply: str):
    captured = {}

    def query(*, name, messages, temperature, max_tokens):
        captured["name"] = name
        captured["messages"] = messages
        message = SimpleNamespace(content=reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    ws = SimpleNamespace(serving_endpoints=SimpleNamespace(query=query))
    return ws, captured


def test_diagnose_passes_endpoint_and_reads_reply():
    ws, captured = _fake_ws("explanation\n```sql\nSELECT 9\n```")
    body = DiagnoseIn(failure="validation", source_dialect="oracle", source_sql="s", converted_sql="SELECT 0", validation_error="e")
    out = diagnose(ws, "my-endpoint", body)
    assert captured["name"] == "my-endpoint"
    assert out["suggested_sql"] == "SELECT 9"
    assert out["explanation"] == "explanation"


def test_diagnose_conversion_fallback_is_source_sql():
    ws, _ = _fake_ws("no fence in this reply")
    body = DiagnoseIn(failure="conversion", source_dialect="oracle", source_sql="SELECT src")
    out = diagnose(ws, "ep", body)
    assert out["suggested_sql"] == "SELECT src"


def test_diagnose_validation_fallback_is_converted_sql():
    ws, _ = _fake_ws("no fence")
    body = DiagnoseIn(failure="validation", source_dialect="oracle", source_sql="SELECT src", converted_sql="SELECT conv", validation_error="e")
    out = diagnose(ws, "ep", body)
    assert out["suggested_sql"] == "SELECT conv"
