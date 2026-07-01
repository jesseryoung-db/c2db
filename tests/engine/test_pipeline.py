from c2db.backend.engine import available_rules, convert
from c2db.backend.engine.rules import remap_identifiers as remap_mod


def test_pipeline_transpiles_nvl():
    result = convert("SELECT NVL(a, 0) FROM t", "oracle")
    assert "COALESCE" in result["converted_sql"]


def test_pipeline_transpiles_teradata_top():
    result = convert("SELECT TOP 10 a FROM t", "teradata")
    assert "LIMIT" in result["converted_sql"].upper()


def test_pipeline_transpiles_tsql_isnull():
    result = convert("SELECT ISNULL(a, 0) FROM t", "tsql")
    assert "COALESCE" in result["converted_sql"]


def test_pipeline_opens_with_transpile_summary():
    result = convert("SELECT 1 FROM dual", "oracle")
    assert result["changes"][0]["rule"] == "dialect-transpile"
    assert "oracle" in result["changes"][0]["description"]


def test_pipeline_reports_identifier_remap(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    result = convert("SELECT * FROM SALES.CUST", "oracle")
    assert "main.sales.customer" in result["converted_sql"]
    rule_names = [c["rule"] for c in result["changes"]]
    assert "remap_identifiers" in rule_names


def test_pipeline_reports_rules_that_made_no_changes():
    # A rule that runs but changes nothing is still recorded, flagged applied=False,
    # so the changelog can say it found nothing to change (vs. being excluded).
    result = convert("SELECT a FROM t", "oracle")
    remap = next(c for c in result["changes"] if c["rule"] == "remap_identifiers")
    assert remap["applied"] is False
    assert remap["messages"] == []


def test_pipeline_collects_warnings():
    result = convert("CALL my_proc()", "oracle")
    assert result["warnings"]


def test_available_rules_lists_registered_rules():
    rules = available_rules()
    names = [r["name"] for r in rules]
    assert names == ["remap_identifiers", "qualify_columns", "lint_unsupported"]
    assert all(r["description"] for r in rules)
    # The always-on transpile summary is not a registered rule, so it stays
    # off the toggle list (and can't be excluded).
    assert "dialect-transpile" not in names


def test_pipeline_excludes_named_rule(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    result = convert("SELECT * FROM SALES.CUST", "oracle", excluded_rules=["remap_identifiers"])
    assert "main.sales.customer" not in result["converted_sql"]
    rule_names = [c["rule"] for c in result["changes"]]
    assert "remap_identifiers" not in rule_names
