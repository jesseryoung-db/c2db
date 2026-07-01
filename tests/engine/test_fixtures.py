"""Fixture-driven conversion tests.

Every ``.sql`` file under ``fixtures/`` is a single test case. A header block of
``-- key: value`` comment lines configures the run; a sibling file holds the
expectation:

    -- dialect: oracle          (required) source dialect passed to convert()
    -- table_map: A.B=main.a.b  (optional, repeatable) TABLE_MAP entry
    -- column_map: X=y          (optional, repeatable) COLUMN_MAP entry
    -- exclude: qualify_columns (optional) comma-separated excluded_rules
    -- note: ...                (optional) free-text description, ignored

Expectation (exactly one must exist next to ``<stem>.sql``):

    <stem>.expected.sql   golden Databricks output; engine must match it.
                          An optional <stem>.warning asserts warning substrings
                          (one per line) are present.
    <stem>.error          engine must raise; each non-blank line is a substring
                          that must appear in "<ExcType>: <message>".

This validates the two contractual outcomes: a correct conversion, or a clear
error explaining why the conversion is impossible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from c2db.backend.engine import ConversionError, convert
from c2db.backend.engine.rules import remap_identifiers as remap_mod

FIXTURES = Path(__file__).parent / "fixtures"


@dataclass
class Fixture:
    source: Path
    sql: str
    dialect: str
    table_map: dict[str, str] = field(default_factory=dict)
    column_map: dict[str, dict[str, str]] = field(default_factory=dict)
    excluded_rules: list[str] = field(default_factory=list)
    expected_sql: str | None = None
    expected_warnings: list[str] = field(default_factory=list)
    expected_error: list[str] | None = None
    xfail_reason: str | None = None

    @property
    def id(self) -> str:
        return str(self.source.relative_to(FIXTURES).with_suffix(""))


def _normalize(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def _parse_directives(sql: str) -> dict[str, list[str]]:
    """Collect ``-- key: value`` directives from the leading comment block."""
    directives: dict[str, list[str]] = {}
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("--"):
            break
        body = stripped[2:].strip()
        if ":" not in body:
            continue
        key, _, value = body.partition(":")
        directives.setdefault(key.strip(), []).append(value.strip())
    return directives


def _parse_pairs(values: list[str]) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for value in values:
        key, _, target = value.partition("=")
        pairs[key.strip()] = target.strip()
    return pairs


def _parse_column_map(values: list[str]) -> dict[str, dict[str, str]]:
    """Parse per-table column renames: ``TABLE.COLUMN=new`` -> {TABLE: {COLUMN: new}}.

    The table key may itself be dotted (``SALES.CUST``), so the column is the
    segment after the final dot."""
    column_map: dict[str, dict[str, str]] = {}
    for value in values:
        lhs, _, target = value.partition("=")
        table_key, _, column = lhs.strip().rpartition(".")
        column_map.setdefault(table_key, {})[column] = target.strip()
    return column_map


def _strip_header(sql: str) -> str:
    """Drop the leading ``--`` directive/comment block, returning the query body."""
    lines = sql.splitlines()
    start = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            start = i + 1
            continue
        break
    return "\n".join(lines[start:]).strip()


def _load_fixtures() -> list[Fixture]:
    fixtures: list[Fixture] = []
    for source in sorted(FIXTURES.rglob("*.sql")):
        if source.name.endswith(".expected.sql"):
            continue
        sql = source.read_text()
        directives = _parse_directives(sql)

        dialect_values = directives.get("dialect")
        if not dialect_values:
            raise ValueError(f"{source}: missing required `-- dialect:` header")

        fixture = Fixture(
            source=source,
            sql=_strip_header(sql),
            dialect=dialect_values[0],
            table_map=_parse_pairs(directives.get("table_map", [])),
            column_map=_parse_column_map(directives.get("column_map", [])),
            excluded_rules=[
                name.strip()
                for value in directives.get("exclude", [])
                for name in value.split(",")
                if name.strip()
            ],
            xfail_reason=(directives.get("xfail") or [None])[0],
        )

        expected = source.with_suffix(".expected.sql")
        error = source.with_suffix(".error")
        if expected.exists() and error.exists():
            raise ValueError(f"{source}: has both .expected.sql and .error")
        if expected.exists():
            fixture.expected_sql = _normalize(expected.read_text())
            warning = source.with_suffix(".warning")
            if warning.exists():
                fixture.expected_warnings = [
                    line.strip()
                    for line in warning.read_text().splitlines()
                    if line.strip()
                ]
        elif error.exists():
            fixture.expected_error = [
                line.strip() for line in error.read_text().splitlines() if line.strip()
            ]
        else:
            raise ValueError(f"{source}: needs a .expected.sql or .error sibling")

        fixtures.append(fixture)
    return fixtures


FIXTURE_CASES = _load_fixtures()


def _param(fixture: Fixture):
    marks = (
        [pytest.mark.xfail(reason=fixture.xfail_reason, strict=False)]
        if fixture.xfail_reason
        else []
    )
    return pytest.param(fixture, id=fixture.id, marks=marks)


def test_fixtures_were_discovered():
    assert FIXTURE_CASES, f"no fixtures found under {FIXTURES}"


@pytest.mark.parametrize("fixture", [_param(f) for f in FIXTURE_CASES])
def test_fixture(fixture: Fixture, monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", fixture.table_map)
    monkeypatch.setattr(remap_mod, "COLUMN_MAP", fixture.column_map)

    if fixture.expected_error is not None:
        with pytest.raises(ConversionError) as excinfo:
            convert(fixture.sql, fixture.dialect, excluded_rules=fixture.excluded_rules)
        err = excinfo.value
        # Structured detail must be populated so the UI can show it and a later
        # diagnose step can feed the specifics to an LLM.
        assert err.message
        assert err.error_type
        assert err.stage in {"transpile", "parse"}
        assert err.source_dialect == fixture.dialect
        assert err.sql == fixture.sql
        for needle in fixture.expected_error:
            assert needle in err.message, (
                f"expected error message to contain {needle!r}, got: {err.message}"
            )
        return

    result = convert(
        fixture.sql, fixture.dialect, excluded_rules=fixture.excluded_rules
    )
    assert _normalize(result["converted_sql"]) == fixture.expected_sql

    warnings_blob = "\n".join(result["warnings"])
    for needle in fixture.expected_warnings:
        assert needle in warnings_blob, (
            f"expected a warning containing {needle!r}, got: {result['warnings']}"
        )
