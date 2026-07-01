import sqlglot
from sqlglot.errors import SqlglotError

from .errors import ConversionError, conversion_error
from .formatter import format_sql
from .rules import TARGET_DIALECT, registered_rules


def convert(sql: str, source_dialect: str, excluded_rules: list[str] | None = None) -> dict:
    excluded = set(excluded_rules or [])

    try:
        statements = sqlglot.transpile(sql, read=source_dialect, write=TARGET_DIALECT)
    except SqlglotError as e:
        raise conversion_error(e, stage="transpile", source_dialect=source_dialect, sql=sql) from e

    if not statements:
        raise ConversionError(
            "No SQL statement found to convert.",
            error_type="ConversionError",
            stage="transpile",
            source_dialect=source_dialect,
            sql=sql,
        )

    databricks_sql = statements[0]
    try:
        tree = sqlglot.parse_one(databricks_sql, read=TARGET_DIALECT)
    except SqlglotError as e:
        raise conversion_error(e, stage="parse", source_dialect=source_dialect, sql=sql) from e

    changes = [{
        "rule": "dialect-transpile",
        "description": f"Translate {source_dialect} syntax and built-in functions into Databricks SQL.",
        "messages": [],
        "applied": True,
    }]
    warnings: list[str] = []

    # Every rule that runs is recorded — including ones that found nothing to
    # change (applied=False) — so the changelog distinguishes "ran, no change"
    # from "excluded". Excluded rules are skipped entirely.
    for r in registered_rules():
        if r.name in excluded:
            continue
        tree, messages, rule_warnings = r.fn(tree, source_dialect)
        changes.append({
            "rule": r.name,
            "description": r.description,
            "messages": messages,
            "applied": bool(messages),
        })
        warnings.extend(rule_warnings)

    return {
        "converted_sql": format_sql(tree, TARGET_DIALECT),
        "changes": changes,
        "warnings": warnings,
    }
