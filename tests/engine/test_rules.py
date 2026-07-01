from conftest import run_single_rule

from c2db.backend.engine.rules import remap_identifiers as remap_mod
from c2db.backend.engine.rules.lint_unsupported import lint_unsupported
from c2db.backend.engine.rules.qualify_columns import qualify_columns
from c2db.backend.engine.rules.remap_identifiers import remap_identifiers


def test_remap_tables(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT * FROM SALES.CUST")
    assert "main.sales.customer" in out
    assert msgs
    assert warns == []


def test_remap_tables_preserves_alias(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT c.id FROM SALES.CUST AS c")
    assert "main.sales.customer AS c" in out
    assert msgs


def test_remap_tables_noop_when_unmapped(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT * FROM other.thing")
    assert "other.thing" in out
    assert msgs == []


def test_remap_columns(monkeypatch):
    monkeypatch.setattr(remap_mod, "COLUMN_MAP", {"T": {"CUST_ID": "customer_id"}})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT CUST_ID FROM t")
    assert "customer_id" in out
    assert msgs


def test_remap_columns_scoped_to_table(monkeypatch):
    # The map renames CUST_ID only on SALES.CUST; a same-named column on another
    # table is left alone.
    monkeypatch.setattr(remap_mod, "COLUMN_MAP", {"SALES.CUST": {"CUST_ID": "customer_id"}})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT CUST_ID FROM other.thing")
    assert "customer_id" not in out
    assert msgs == []


def test_remap_tables_and_columns_together(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    monkeypatch.setattr(remap_mod, "COLUMN_MAP", {"SALES.CUST": {"CUST_ID": "customer_id"}})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT CUST_ID FROM SALES.CUST")
    assert "customer_id" in out
    assert "main.sales.customer" in out
    assert len(msgs) == 2


def test_remap_tables_case_insensitive(monkeypatch):
    # Map keyed in one case still matches a reference written in another, since
    # source dialects disagree on the casing of unquoted identifiers.
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUSTOMER": "main.demo.customer"})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT 1 FROM sales.customer")
    assert "main.demo.customer" in out
    assert msgs


def test_qualify_columns_resolves_single_table():
    out, msgs, warns = run_single_rule(qualify_columns, "SELECT a, b FROM t")
    assert "t.a" in out and "t.b" in out
    assert msgs


def test_qualify_columns_noop_when_already_qualified():
    # Cosmetic normalization (added AS aliases) must NOT be reported as a change —
    # only newly-qualified columns count.
    out, msgs, warns = run_single_rule(qualify_columns, "SELECT t.a FROM t")
    assert msgs == []


def test_lint_unsupported_warns_on_command():
    # CALL falls back to an exp.Command in the Databricks dialect.
    out, msgs, warns = run_single_rule(lint_unsupported, "CALL my_proc()")
    assert msgs == []
    assert warns
    assert "review manually" in warns[0]


def test_lint_unsupported_warns_on_rownum():
    out, msgs, warns = run_single_rule(lint_unsupported, "SELECT a FROM t WHERE ROWNUM <= 10")
    assert msgs == []
    assert warns
    assert "ROWNUM" in warns[0]


def test_lint_unsupported_warns_on_teradata_olap():
    # CSUM passes through transpilation as an unknown function — flag it.
    out, msgs, warns = run_single_rule(lint_unsupported, "SELECT CSUM(balance, cust_id) FROM t")
    assert msgs == []
    assert warns
    assert "CSUM" in warns[0]
