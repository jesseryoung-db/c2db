import sqlglot

from c2db.backend.engine.rules import TARGET_DIALECT
from c2db.backend.engine.rules.registry import RuleFn


def run_single_rule(fn: RuleFn, sql: str, source_dialect: str = "oracle") -> tuple[str, list[str], list[str]]:
    """Parse Databricks SQL, apply one rule, regenerate — tests rules in isolation."""
    tree = sqlglot.parse_one(sql, read=TARGET_DIALECT)
    out_tree, messages, warnings = fn(tree, source_dialect)
    return out_tree.sql(dialect=TARGET_DIALECT), messages, warnings
