import os

import sqlglot.expressions as exp

from . import TARGET_DIALECT
from .registry import rule

# The Unity Catalog the demo tables live in. Configurable via env var so the
# target catalog isn't hardcoded; defaults to the demo catalog. The seeding
# notebook/job (spec/04-demo-data.md) use the same env-driven value.
DEMO_CATALOG = os.environ.get("C2DB_DEMO_CATALOG", "c2db_catalog")
DEMO_SCHEMA = "c2db_demo"

# Legacy source table -> Databricks target, keyed by the source-relative name.
# Populated per deployment; the entries below map the demo's legacy `SALES`/`DBO`
# schema onto the seeded demo tables (see spec/04-demo-data.md). Lookups are
# case-insensitive (keys are upper-cased), since source dialects differ on the
# casing of unquoted identifiers.
TABLE_MAP: dict[str, str] = {
    "SALES.CUSTOMER": f"{DEMO_CATALOG}.{DEMO_SCHEMA}.customer",
    "SALES.EMPLOYEE": f"{DEMO_CATALOG}.{DEMO_SCHEMA}.employees",
    "SALES.DEPARTMENT": f"{DEMO_CATALOG}.{DEMO_SCHEMA}.departments",
    "SALES.CUST": f"{DEMO_CATALOG}.{DEMO_SCHEMA}.customer_master",
    "DBO.CUSTOMERS": f"{DEMO_CATALOG}.{DEMO_SCHEMA}.customers",
}

# Per-table column renames: legacy table key -> {legacy column -> new column}.
# Scoping renames to their table means a column rename only fires on references
# to that table, not on any same-named column elsewhere. Seeds the demo column
# rename (CUST_ID -> customer_id) on SALES.CUST only.
COLUMN_MAP: dict[str, dict[str, str]] = {
    "SALES.CUST": {"CUST_ID": "customer_id"},
}


def _table_key(table: exp.Table) -> str:
    return ".".join(p for p in (table.catalog, table.db, table.name) if p)


def _enclosing_select(node: exp.Expression) -> exp.Select | None:
    parent = node.parent
    while parent is not None and not isinstance(parent, exp.Select):
        parent = parent.parent
    return parent


def _select_sources(select: exp.Select) -> dict[str, str]:
    """Map each table source in this SELECT's scope (by alias, else name, lower-cased)
    to its upper-cased legacy table key. Tables nested in a sub-select belong to that
    inner scope and are skipped (matched via the enclosing select, so this is robust
    to sqlglot's clause-arg naming)."""
    sources: dict[str, str] = {}
    for table in select.find_all(exp.Table):
        if _enclosing_select(table) is not select:
            continue
        name = (table.alias or table.name).lower()
        sources[name] = _table_key(table).upper()
    return sources


@rule(order=10)
def remap_identifiers(tree: exp.Expression, source_dialect: str) -> tuple[exp.Expression, list[str], list[str]]:
    """Rename legacy schemas, tables, and columns to their Databricks targets using the migration map."""
    messages: list[str] = []
    table_map = {k.upper(): v for k, v in TABLE_MAP.items()}
    column_map = {
        table_key.upper(): {col.upper(): new for col, new in cols.items()}
        for table_key, cols in COLUMN_MAP.items()
    }

    # Rename columns first, while the legacy table names are still in the tree so
    # each column can be resolved to its source table.
    for column in tree.find_all(exp.Column):
        select = _enclosing_select(column)
        if select is None:
            continue
        sources = _select_sources(select)
        if column.table:
            legacy = sources.get(column.table.lower())
        elif len(sources) == 1:
            legacy = next(iter(sources.values()))
        else:
            legacy = None  # bare column with ambiguous (or no) source — leave it
        if legacy is None:
            continue
        new = column_map.get(legacy, {}).get(column.name.upper())
        if new:
            messages.append(f"renamed column {column.name} → {new}")
            column.set("this", exp.to_identifier(new))

    def visit(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Table):
            key = _table_key(node)
            target = table_map.get(key.upper())
            if target:
                messages.append(f"renamed table {key} → {target}")
                renamed = exp.to_table(target)
                if node.alias:
                    renamed.set("alias", node.args["alias"])
                return renamed
        return node

    return tree.transform(visit), messages, []
